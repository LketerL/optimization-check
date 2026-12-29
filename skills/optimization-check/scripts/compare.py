"""Compare declared, local before/after measurements. Never executes the measured task."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys

CASES = {"ordinary": "普通任务", "target": "目标任务"}
CODES = {"PASS": 0, "FAIL": 1, "WARN": 3}


def unique_keys(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("JSON 字段重复")
        obj[key] = value
    return obj


def mapping(obj, allowed=None):
    if not isinstance(obj, dict) or (allowed is not None and obj.keys() - set(allowed)):
        raise ValueError("对象结构或字段名有误，请对照示例")
    return obj


def number(value, counts=False):
    if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
            or (counts and type(value) is not int)):
        raise ValueError("耗时和预算须为非负有限数，Token 须为非负整数")
    return value


def samples(case, metric):
    values = case.get(metric, [])
    if not isinstance(values, list):
        raise ValueError("每个指标须提供采样数组")
    return [number(v, metric == "tokens") for v in values]


def match(a, b):
    return isinstance(a, str) and bool(a.strip()) and a == b


def present(value):
    return isinstance(value, str) and bool(value.strip())


def grade_score(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError("质量分和底线须为非负有限数，未知请留空或填 null")
    return value


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_assets(pairs):
    """Only the caller names local files. An identifier inside a report never opens a path."""
    assets = {}
    for arg in pairs:
        name, sep, value = arg.partition("=")
        if not sep or not present(name) or name in assets:
            raise ValueError("--asset 需使用不重复的 标识=文件路径")
        path = Path(value)
        if not path.is_file():
            raise ValueError("--asset 需要可读的普通文件")
        checksum = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(131072), b""):
                checksum.update(chunk)
        assets[name] = checksum.hexdigest()
    return assets


def run_cases(case):
    """A legacy result represents identical output across all measurements.
    Explicit runs hold one independently checked output per measurement.
    """
    if "runs" not in case:
        return None
    if not isinstance(case["runs"], list):
        raise ValueError("runs 须为逐次成品数组")
    return [mapping(item, ("correct", "output", "review", "artifact")) for item in case["runs"]]


def sample_case(case, sample):
    if sample is None:
        return case
    return dict(case["runs"][sample - 1], input=case.get("input"))


def subject(data, run, key, assets, sample=None):
    """Identify a snapshot. Costs are not part of the work under review."""
    case = sample_case(run.get(key, {}), sample)
    rules = data.get("checks", {}).get(key, {})
    ref = mapping(data.get("references", {}).get(key, {}), ("text", "artifact"))
    if "text" in ref and not present(ref["text"]):
        raise ValueError("参考文本不能为空")
    if ("artifact" in ref and not present(ref["artifact"])) or (
            "artifact" in case and case["artifact"] is not None and not present(case["artifact"])):
        raise ValueError("成品或参考文件须使用非空标识")
    if not present(run.get("conditions")) or not present(case.get("input")):
        return None
    if not present(case.get("output")) and not present(case.get("artifact")):
        return None
    ids = [obj["artifact"] for obj in (case, ref) if obj.get("artifact") is not None]
    if any(name not in assets for name in ids):
        return None
    parts = ["optimization-check/v1", key, run["conditions"], case["input"], rules,
             case.get("output"), case.get("artifact"), ref, {i: assets[i] for i in ids}]
    if sample is not None:
        parts.extend(["sample", sample])
    return digest(parts)


def binding(snapshot, label, score, evidence):
    return digest([snapshot, label, score, evidence])


def grade(case, label, kind, spec, snapshot):
    """An expired grade can neither approve nor reject changed work."""
    output = case.get("output")
    if kind == "rubric":
        review = mapping(case.get("review", {}).get(label, {}), ("score", "evidence", "binding"))
        score, evidence = review.get("score"), review.get("evidence")
        if score is not None:
            grade_score(score)
        if score is None or not present(evidence) or snapshot is None:
            return None
        if review.get("binding") != binding(snapshot, label, score, evidence):
            return None
        return score
    if output is None:
        return None
    expected = spec[kind]
    if kind == "equals":
        return int(output == expected)
    return int(expected in output if kind == "contains" else expected not in output)


def requests(data, names, assets):
    """Only blank forms for missing or stale grades. Never copy old scores or comments."""
    forms = []
    for name in [None, *names]:
        run = data.get("before", {}) if name is None else data["candidates"][name]
        for key in CASES:
            case = run.get(key, {})
            runs = run_cases(case)
            for sample in ([None] if runs is None else range(1, len(runs) + 1)):
                item = sample_case(case, sample)
                for label, spec in data.get("checks", {}).get(key, {}).items():
                    if "rubric" not in spec:
                        continue
                    snap = subject(data, run, key, assets, sample)
                    if not snap:
                        raise ValueError("请先补齐条件、输入、成品和 --asset 文件")
                    if grade(item, label, "rubric", spec, snap) is None:
                        form = dict(candidate=name, task=key, criterion=label,
                                    subject=snap, score=None, evidence="")
                        if sample is not None:
                            form["sample"] = sample
                        forms.append(form)
    return forms


def record(data, forms, names, assets):
    pending = {(i["candidate"], i["task"], i["criterion"], i.get("sample")): i["subject"]
               for i in requests(data, names, assets)}
    if not isinstance(forms, list) or not forms:
        raise ValueError("需提供非空的复评表数组")
    changes = []
    for form in forms:
        mapping(form, ("candidate", "task", "criterion", "subject", "score", "evidence", "sample"))
        if "candidate" not in form:
            raise ValueError("缺少 candidate，旧版应为 null")
        name, task, label = form["candidate"], form.get("task"), form.get("criterion")
        if (name is not None and not present(name)) or not present(task) or not present(label):
            raise ValueError("复评项标识错误")
        sample = form.get("sample")
        if sample is not None and (type(sample) is not int or sample < 1):
            raise ValueError("sample 须为从 1 开始的整数")
        snap = pending.pop((name, task, label, sample), None)
        if not snap or form.get("subject") != snap:
            raise ValueError("复评表已过期、重复或不在待评范围，请按当前成品重新评审")
        score, evidence = grade_score(form.get("score")), form.get("evidence")
        if not present(evidence):
            raise ValueError("复评须提供当前成品的具体依据")
        run = data["before"] if name is None else data["candidates"][name]
        case = run[task] if sample is None else run[task]["runs"][sample - 1]
        changes.append((case, label, dict(score=score, evidence=evidence,
                                              binding=binding(snap, label, score, evidence))))
    for case, label, review in changes:
        case.setdefault("review", {})[label] = review


def product(case, assets):
    """Only identical delivered content, including any attachment, is the same product."""
    return case.get("output"), assets.get(case.get("artifact"))


def assess_quality(pair, rules, comparable, snapshots, assets):
    """Each criterion is binding. A faster result cannot offset a worse deliverable."""
    a, b = pair
    fails, gaps, details = [], [], {}
    if any(c.get("correct") is not None and type(c["correct"]) is not bool for c in pair):
        raise ValueError("correct 只接受 true、false 或 null")
    if b.get("correct") is False:
        fails.append("新版输出错误")
    if a.get("correct") is not True or b.get("correct") is None:
        gaps.append("缺少通过的正确性对照")
    if not comparable:
        gaps.append("环境或输入不同或缺失，不计算差值")
    for case in pair:
        if any(case.get(k) is not None and not isinstance(case[k], str) for k in ("output", "artifact")):
            raise ValueError("output 和 artifact 须为文本")
        if mapping(case.get("review", {})).keys() - rules.keys():
            gaps.append("有未对应到判据的评审项")
    if a.get("output") is not None and not present(a["output"]):
        gaps.append("旧版成品为空")
    if b.get("output") is not None and not present(b["output"]):
        fails.append("新版成品为空")
    if not rules:
        gaps.append("缺少成品质量判据，correct 不能独立证明质量")
    positive, improved = False, False
    for label, spec in rules.items():
        mapping(spec)
        if not present(label):
            raise ValueError("请给质量判据命名")
        if spec.keys() == {"rubric", "min"}:
            kind, floor = "rubric", grade_score(spec["min"])
        elif len(spec) == 1 and set(spec) <= {"equals", "contains", "excludes"}:
            kind, floor = next(iter(spec)), 1
            if any(label in c.get("review", {}) for c in pair):
                raise ValueError("文本检查由脚本直接核对，无需另给分数")
        else:
            raise ValueError("质量判据应为 equals、contains、excludes 之一，或同时给出 rubric 和 min")
        if not present(spec[kind]):
            raise ValueError("成品判据不能为空")
        if kind != "excludes":
            positive = True
        before, after = (grade(case, label, kind, spec, snap) for case, snap in zip(pair, snapshots))
        status = "PASS"
        if after is not None and after < floor:
            status = "FAIL"
            fails.append(f"{label} 未达底线 {floor}")
        elif comparable and before is not None and after is not None:
            # A new rating of the same deliverable cannot prove a change in quality.
            if kind == "rubric" and before != after and product(a, assets) == product(b, assets):
                status = "WARN"
                gaps.append(f"{label} 相同成品评分不一致，请复核")
            elif after < before:
                status = "FAIL"
                fails.append(f"{label} 退化（{before} → {after}）")
            elif after > before:
                improved = True
        else:
            status = "WARN"
            if before is None or after is None:
                gaps.append(f"{label} 缺成品或评审证据")
                if kind == "rubric":
                    missing = "、".join(v for v, g in zip(("旧版", "新版"), (before, after)) if g is None)
                    gaps.append(f"{label} {missing}未绑定、证据过期或缺文件，请核对 --asset 并用 --request 复评")
        details[label] = dict(kind=kind, before=before, after=after, min=floor, status=status)
    if rules and not positive:
        gaps.append("仅检查禁用内容不足以证明完成任务")
    return details, improved, fails, gaps


def assess_runs(data, versions, key, pair, rules, comparable, assets):
    """Assess each known sample, never hiding a failure behind missing samples."""
    declared = [run_cases(c) for c in pair]
    repeated = any(items is not None for items in declared)
    count = max(1, *(len(items) if items is not None else 0 for items in declared),
                *(len(samples(c, "ms")) for c in pair)) if repeated else 1
    rows, fails, gaps = [], [], []
    improved = False
    for side, (case, items) in enumerate(zip(pair, declared)):
        if items is not None and len(items) != len(samples(case, "ms")):
            gaps.append("逐次成品数量与耗时样本不匹配")
        if items is not None and case.get("correct") is False:
            (fails if side else gaps).append("已声明存在错误成品")
    for i in range(1, count + 1):
        cases, snaps = [], []
        for version, case, items in zip(versions, pair, declared):
            sample = i if items is not None else None
            if items is not None and i > len(items):
                cases.append({})
                snaps.append(None)
            else:
                cases.append(sample_case(case, sample))
                snaps.append(subject(data, version, key, assets, sample))
        row, gain, bad, missing = assess_quality(cases, rules, comparable, snaps, assets)
        prefix = f"第 {i} 次：" if repeated else ""
        fails.extend(prefix + msg for msg in bad)
        gaps.extend(prefix + msg for msg in missing)
        improved |= gain
        for case in cases:
            if case.get("artifact") is not None and not any("rubric" in r for r in rules.values()):
                gaps.append(prefix + "文件成品需要对应的评审判据和证据")
        rows.append(row)
    # Retain every row; the legacy aggregate is the worst documented score.
    details = {}
    for label in rules:
        entries = [row[label] for row in rows]
        details[label] = dict(entries[0])
        for side in ("before", "after"):
            values = [entry[side] for entry in entries]
            details[label][side] = None if None in values else min(values)
        details[label]["status"] = verdict({entry["status"] for entry in entries})
    return details, improved, fails, gaps, rows if repeated else None


def stable_gain(x, y, minimum):
    """Conservative observed-sample gate, not statistical significance."""
    first, last = median(x), median(y)
    return first > 0 and last < first and (first - last) / first >= minimum and max(y) < min(x)


def _evaluate(data, name, assets):
    mapping(data, ("before", "candidates", "limits_ms", "limits_tokens", "token_mode", "checks", "goal", "references", "limits_max_ms", "min_gain_ratio"))
    mapping(data.get("references", {}), CASES)
    checks = mapping(data.get("checks", {}), CASES)
    goal = data.get("goal", "quality_first")
    if goal not in ("quality_first", "speed", "quality", "tokens"):
        raise ValueError("goal 仅支持 quality_first、quality、speed 或 tokens")
    minimum = number(data.get("min_gain_ratio", 0.05))
    if minimum > 1:
        raise ValueError("min_gain_ratio 须在 0 到 1 之间")
    max_limits = mapping(data.get("limits_max_ms", {}), CASES)
    versions = mapping(data.get("candidates"))
    if not isinstance(name, str) or not name.strip() or name not in versions:
        raise ValueError("未找到指定方案")
    old, new = [mapping(run, ["conditions", *CASES]) for run in (data.get("before", {}), versions[name])]
    same = match(old.get("conditions"), new.get("conditions"))
    mode = data.get("token_mode")
    report = {}
    statuses = set()
    for key in CASES:
        fields = ("input", "correct", "ms", "tokens", "output", "review", "artifact", "runs")
        pair = [mapping(run.get(key, {}), fields) for run in (old, new)]
        comparable = same and match(pair[0].get("input"), pair[1].get("input"))
        rules = mapping(checks.get(key, {}))
        details, improved, fails, gaps, rows = assess_runs(data, (old, new), key, pair,
                                                            rules, comparable, assets)
        ref = data.get("references", {}).get(key, {})
        if ref.get("artifact") is not None and ref["artifact"] not in assets:
            gaps.append("缺少已声明的参考文件，请提供 --asset")
        result = dict(quality=details, quality_status="FAIL" if fails else "WARN" if gaps else "PASS",
                      comparable=comparable)
        if rows is not None:
            result["quality_samples"] = rows
        if key == "target" and goal == "quality" and not improved:
            gaps.append("未证实目标成品质量提升")
        if mode not in ("measured", "not_applicable"):
            gaps.append("未说明是否适用 Token 计量")
        if key == "target" and goal == "tokens" and mode != "measured":
            gaps.append("Token 优化目标需要实测 Token")
        max_cap = max_limits.get(key)
        if max_cap is not None:
            number(max_cap)
            times = samples(pair[1], "ms")
            if times and max(times) > max_cap:
                fails.append(f"单次最高 ms 超过预算 {max_cap}")
        for metric in ("ms", "tokens"):
            cap = mapping(data.get("limits_" + metric, {}), CASES).get(key)
            if cap is not None:
                number(cap, metric == "tokens")
            x, y = (samples(c, metric) for c in pair)
            if metric == "tokens" and mode == "not_applicable":
                if x or y or cap is not None:
                    gaps.append("Token 数据与不适用声明冲突")
                continue
            # A declared absolute cap still applies when a relative gain is unknown.
            if y and cap is not None and median(y) > cap:
                fails.append(f"{metric} 超过预算 {cap}")
            if not comparable:
                continue
            if metric == "ms" and cap is None:
                gaps.append("缺少耗时预算")
            if len(x) < 2 or len(x) != len(y):
                gaps.append(f"{metric} 样本缺失、不足两次或数量不同")
                continue
            if metric == "tokens" and any(len(c.get("ms", [])) != len(x) for c in pair):
                gaps.append("Token 与耗时样本数不匹配")
                continue
            first, last = median(x), median(y)
            if not math.isfinite(first) or not math.isfinite(last):
                raise ValueError("中位数超出数值范围")
            result[metric] = [first, last]
            result[metric + "_n"] = len(x)
            if metric == "ms":
                result["max_ms"] = [max(x), max(y)]
            need_speed = goal == "speed" or (goal == "quality_first" and not improved)
            need_gain = (need_speed and metric == "ms") or (goal == "tokens" and metric == "tokens")
            if key == "target" and need_gain and not stable_gain(x, y, minimum):
                gaps.append(f"目标 {metric} 收益未达阈值或样本波动重叠，需复测")
            if metric == "tokens" and last > first and cap is None:
                gaps.append("Token 增加，未给出可接受预算")
        status = "FAIL" if fails else "WARN" if gaps else "PASS"
        statuses.add(status)
        report[key] = dict(result, status=status, reasons=fails + gaps)
    report["quality_status"] = verdict({report[k]["quality_status"] for k in CASES})
    report["status"] = verdict(statuses)
    return report


def verdict(statuses):
    return "FAIL" if "FAIL" in statuses else "WARN" if "WARN" in statuses else "PASS"


PREFERENCES = {
    "preferred": "质量优先，全部约定项均居最优",
    "lower": "有成品质量更好的合格方案",
    "equal": "成品质量相当，可比较效率与成本",
    "tradeoff": "质量各有长短，需按任务要求复核，不能凭速度决定",
}


def check_peer_reviews(data, results, assets):
    """The same work under the same conditions must not win on rating noise."""
    for key in CASES:
        groups = {}
        for name, report in results.items():
            if not report[key]["comparable"]:
                continue
            case = data["candidates"][name][key]
            rows = report[key].get("quality_samples", [report[key]["quality"]])
            repeated = "quality_samples" in report[key]
            items = run_cases(case)
            for index, row in enumerate(rows, 1):
                if items is not None and index > len(items):
                    continue
                delivered = sample_case(case, index if items is not None else None)
                for label, item in row.items():
                    if item["kind"] != "rubric" or item["after"] is None:
                        continue
                    group = groups.setdefault((product(delivered, assets), label), [])
                    group.append((name, index if repeated else None, item["after"]))
        for (_, label), scores in groups.items():
            if len({score for _, _, score in scores}) < 2:
                continue
            for name, index, _ in scores:
                report = results[name]
                row = report[key]
                item = row["quality"][label]
                if index is not None:
                    sample = row["quality_samples"][index - 1][label]
                    if sample["status"] == "PASS":
                        sample["status"] = "WARN"
                if item["status"] == "PASS":
                    item["status"] = "WARN"
                    row["reasons"].append(f"{label} 候选方案的相同成品评分不一致，请复核")
                    for obj in (row, report):
                        for status in ("quality_status", "status"):
                            if obj[status] == "PASS":
                                obj[status] = "WARN"


def _compare(data, names, assets):
    """Compare passing candidates on the same checks. Never add up unlike scores."""
    results = {name: _evaluate(data, name, assets) for name in names}
    check_peer_reviews(data, results, assets)
    passing = {name: report for name, report in results.items() if report["status"] == "PASS"}
    if len(passing) < 2:
        return results
    # A leader must tie or beat all peers on every ordinary and target criterion.
    leaders = set(passing)
    for key in CASES:
        for label in data["checks"][key]:
            series = {n: [row[label]["after"] for row in r[key].get("quality_samples", [r[key]["quality"]])]
                      for n, r in passing.items()}
            count = max(map(len, series.values()))
            if any(len(values) not in (1, count) for values in series.values()):
                leaders.clear()
                continue
            for i in range(count):
                scores = {n: values[0 if len(values) == 1 else i] for n, values in series.items()}
                best = max(scores.values())
                leaders.intersection_update(n for n, score in scores.items() if score == best)
    for name, report in passing.items():
        if not leaders:
            preference = "tradeoff"
        elif len(leaders) == len(passing):
            preference = "equal"
        else:
            preference = "preferred" if name in leaders else "lower"
        report["quality_preference"] = preference
    return results


class SelfTestFailure(RuntimeError):
    pass


def self_test():
    """Exercise the real comparison route with fixed, previously reviewed examples."""
    base = {"input": "lookup", "output": "ID=7", "correct": True, "ms": [2, 2]}
    target = dict(base, review={"id": dict(score=2, evidence="7", binding="sha256:e3f66836720665920cbe4e7489307d91d34bc28e43a3a0b8033d2a427567beef")})
    trial = dict(target, ms=[1, 1])
    data = {"limits_ms": {"ordinary": 3, "target": 3}, "token_mode": "not_applicable",
            "checks": {"ordinary": {"count": {"equals": "ID=7"}},
                       "target": {"id": {"rubric": "id 7", "min": 1}}},
            "before": {"conditions": "local", "ordinary": base, "target": target},
            "candidates": {"v": {"conditions": "local", "ordinary": dict(base), "target": trial}}}
    passed = []

    def expect(label, expected):
        try:
            result = _compare(data, ["v"], {})["v"]
            if (result["status"], result["quality_status"]) != (expected, expected):
                raise SelfTestFailure(label)
        except Exception as exc:
            raise SelfTestFailure(label) from exc
        passed.append(label)

    expect("正确成品及仅改耗时", "PASS")
    trial["output"] = "ID=8"
    expect("同格式错误沿用旧评语", "WARN")
    trial.pop("review")
    expect("无证据", "WARN")
    trial["review"] = {"id": dict(score=0, evidence="8", binding="sha256:3fb0d34f959be78f270a797e2364c863700ee4db3efd1e54bf6478b6272e1c6e")}
    expect("重评不合格", "FAIL")
    trial["output"] = target["output"]
    trial["review"] = {"id": dict(target["review"]["id"], score=3)}
    expect("改分未复核", "WARN")
    trial["review"] = target["review"]
    data["checks"]["target"]["id"]["rubric"] = "id 8"
    expect("判据变动", "WARN")
    data["candidates"]["v"]["ordinary"]["output"] = "ID=0"
    expect("确错优先", "FAIL")
    if (product({"output": "a", "artifact": "x"}, {"x": "1"}) ==
            product({"output": "a", "artifact": "y"}, {"y": "2"})):
        raise SelfTestFailure("同文不同附件")
    passed.append("同文不同附件")

    # Fixed v0.5 controls through the same evaluator used by CLI and API.
    baseline = dict(base, ms=[100, 100, 100], tokens=[100, 100, 100])
    latest = dict(baseline, ms=[50, 50, 50], tokens=[80, 80, 80])
    data = {"limits_ms": {"ordinary": 200, "target": 200},
            "token_mode": "measured",
            "checks": {key: {"id": {"equals": "ID=7"}} for key in CASES},
            "before": {"conditions": "local", "ordinary": baseline, "target": baseline},
            "candidates": {"v": {"conditions": "local", "ordinary": dict(baseline), "target": latest}}}

    def expect_combined(label, expected, quality="PASS"):
        try:
            result = _compare(data, ["v"], {})["v"]
            if (result["status"], result["quality_status"]) != (expected, quality):
                raise SelfTestFailure(label)
        except Exception as exc:
            raise SelfTestFailure(label) from exc
        passed.append(label)

    latest["runs"] = [dict(output="ID=7", correct=True) for _ in range(3)]
    expect_combined("逐次成品完整", "PASS")
    latest["runs"][1]["output"] = "ID=0"
    expect_combined("单次成品退化", "FAIL", "FAIL")
    latest["runs"][1]["output"] = "ID=7"
    latest["runs"].pop()
    expect_combined("缺逐次成品", "WARN", "WARN")
    latest.pop("runs")
    latest["ms"] = [30, 40, 150]
    expect_combined("表面提速但样本重叠", "WARN")
    data["limits_max_ms"] = {"target": 100}
    expect_combined("单次耗时超预算", "FAIL")
    data.pop("limits_max_ms")
    latest["ms"] = [110, 110, 110]
    data["goal"] = "tokens"
    expect_combined("独立 Token 收益", "PASS")
    data["references"] = {"target": {"artifact": "spec"}}
    expect_combined("声明参考文件缺失", "WARN", "WARN")
    return passed


def evaluate(data, name, assets=None):
    self_test()
    return _compare(data, [name], assets or {})[name]


def compare_candidates(data, names, assets=None):
    self_test()
    return _compare(data, names, assets or {})


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys,
                      parse_constant=reject_constant)


def reject_constant(_):
    raise ValueError("JSON 不允许非有限数")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="先核对两类任务的最终成品，再比较耗时中位数和可选 Token 数据",
        epilog=("输入 JSON 含 before、candidates、checks、limits_ms 和 token_mode。"
                "每版含 conditions 标识与 ordinary、target 两项任务。每项含 input 标识、"
                "correct、output、可选 review、ms 采样数组。checks 按场景列出成品要求。"
                "每项用 equals、contains、excludes 之一检查文本，或给 rubric 和最低分 min。"
                "评审在每版 review 中按同名项提供 score、evidence 和 binding，需有 output 或成品标识 artifact。复评先 --request，再 --record 表 --out 新文件。"
                "确认任何一项质量退化即失败。只有 correct 不能通过。"
                "runs 可逐次提供 correct、output、review、artifact；复评表 sample 从 1 开始。"
                "goal 默认 quality_first，也可指定 quality、speed 或 tokens。limits_ms 是中位数上限，limits_max_ms 是单次上限。"
                "min_gain_ratio 默认 0.05，要求目标中位数下降且采样范围不重叠。"
                "token_mode 为 measured 时各任务还需等长 tokens 数组，可给 limits_tokens。"
                "无模型用量时填 not_applicable。退出码 0 通过、1 失败、2 输入错误、3 警告。")
    )
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--candidate", help="只核算指定方案，默认核算全部")
    parser.add_argument("--json", action="store_true", help="输出结构化结果")
    parser.add_argument("--asset", action="append", default=[], metavar="ID=PATH",
                        help="显式指定成品或参考文件，每次从内容重新计算摘要")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--self-test", action="store_true", help="单独运行内置正反例，每次核算也会自动运行")
    mode.add_argument("--request", action="store_true", help="只输出待复评的空表 JSON")
    mode.add_argument("--record", type=Path, metavar="FORM", help="核对复评表并用 --out 新建数据副本")
    parser.add_argument("--out", type=Path, help="复评后的新 JSON 路径，不覆盖文件")
    args = parser.parse_args(argv)
    try:
        tested = self_test()
        if args.self_test:
            if args.file or args.out or args.asset or args.candidate is not None:
                parser.error("--self-test 请单独使用")
            print(json.dumps(dict(status="PASS", checks=tested), ensure_ascii=False) if args.json
                  else f"自检 PASS · {len(tested)} 项")
            return 0
        if not args.file or bool(args.record) != bool(args.out):
            parser.error("需要输入数据，--record 与 --out 必须一起使用")
        data = mapping(read_json(args.file))
        choices = mapping(data.get("candidates"))
        if not choices:
            raise ValueError("至少提供一个候选方案")
        names = [args.candidate] if args.candidate is not None else choices
        assets = read_assets(args.asset)
        results = _compare(data, names, assets)
        if args.request:
            print(json.dumps(requests(data, names, assets), ensure_ascii=False, indent=2))
            return 0
        if args.record:
            record(data, read_json(args.record), names, assets)
            body = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
            with args.out.open("x", encoding="utf-8", newline="\n") as out:
                out.write(body + "\n")
            print("已新建复评副本，请对新文件运行核算。", file=sys.stderr)
            return 0
    except SelfTestFailure as exc:
        if args.json:
            print(json.dumps(dict(status="FAIL", self_test=str(exc)), ensure_ascii=False))
        print(f"检测器自检失败，已停止核算和写入（{exc}）", file=sys.stderr)
        return 1
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    else:
        for name, result in results.items():
            print(f"{name} · {result['status']}（成品质量 {result['quality_status']}，限所给证据）")
            if "quality_preference" in result:
                print("  " + PREFERENCES[result["quality_preference"]])
            for key, label in CASES.items():
                row = result[key]
                print(f"  {label} · {row['status']} · 成品质量 {row['quality_status']}")
                for criterion, entry in row["quality"].items():
                    x, y = (entry[k] if entry[k] is not None else "未验" for k in ("before", "after"))
                    grades = f"{x} → {y}" if row["comparable"] else f"新版 {y}，不可对照"
                    print(f"    {criterion} · {grades} · 底线 {entry['min']} · {entry['status']}")
                if "quality_samples" in row:
                    for i, sample in enumerate(row["quality_samples"], 1):
                        print(f"    第 {i} 次成品 · " + "、".join(f"{label}: {item['status']}" for label, item in sample.items()))
                for reason in row["reasons"]:
                    print(f"    {reason}")
                for metric in ("ms", "tokens"):
                    if metric in row:
                        x, y = row[metric]
                        print(f"    {x} → {y} {metric}（各 {row[metric + '_n']} 次）")
                if "max_ms" in row:
                    print(f"    单次最高耗时 {row['max_ms'][0]} → {row['max_ms'][1]} ms")
    return CODES[verdict({r["status"] for r in results.values()})]


if __name__ == "__main__":
    sys.exit(main())
