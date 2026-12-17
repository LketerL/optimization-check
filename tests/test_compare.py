"""Offline checks. No model, telemetry service or project files required."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/optimization-check/scripts/compare.py"
SAMPLE = ROOT / "examples/cache.json"
spec = importlib.util.spec_from_file_location("compare", SCRIPT)
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class Checks(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(SAMPLE.read_text(encoding="utf-8"))
        self.after = self.data["candidates"]["B"]

    def check(self, expected):
        report = compare.evaluate(self.data, "B")
        self.assertEqual(report["status"], expected, report)
        return report

    def test_known_results_and_no_averaging(self):
        self.assertEqual(compare.evaluate(self.data, "A")["status"], "FAIL")
        out = self.check("PASS")
        self.assertEqual(out["ordinary"]["ms"], [80, 81])
        self.assertEqual(out["target"]["ms"], [900, 320])

    def test_mismatched_environment_has_no_delta(self):
        self.after["conditions"] = "另一台机器"
        report = self.check("WARN")
        self.assertNotIn("ms", report["target"])

    def test_mismatched_input(self):
        self.after["target"]["input"] = "只有一个文件"
        self.assertNotIn("ms", self.check("WARN")["target"])

    def test_missing_ordinary_task(self):
        del self.after["ordinary"]
        self.check("WARN")

    def test_missing_baseline_is_not_zero(self):
        del self.data["before"]
        self.assertNotIn("ms", self.check("WARN")["ordinary"])

    def test_failure_beats_missing(self):
        del self.data["before"]["target"]
        self.after["ordinary"]["correct"] = False
        self.check("FAIL")

    def test_missing_quality_or_limit(self):
        del self.after["target"]["correct"]
        self.check("WARN")
        self.after["target"]["correct"] = True
        del self.data["limits_ms"]["target"]
        self.check("WARN")

    def test_no_gain_inside_budget(self):
        self.data["before"]["target"]["ms"] = [300] * 5
        self.check("WARN")

    def test_unequal_samples_or_only_one_pair(self):
        self.after["target"]["ms"] = [12]
        self.check("WARN")
        self.data["before"]["target"]["ms"] = [18]
        self.check("WARN")

    def test_missing_token_stats_and_cost_increase(self):
        self.data["token_mode"] = "measured"
        self.check("WARN")
        for case in ("ordinary", "target"):
            self.data["before"][case]["tokens"] = [10] * 5
            self.after[case]["tokens"] = [15] * 5
        self.check("WARN")
        self.data["limits_tokens"] = {"ordinary": 16, "target": 15}
        self.check("PASS")
        self.data["limits_tokens"]["target"] = 14
        self.check("FAIL")

    def test_no_token_waiver_when_measurements_present(self):
        self.after["target"]["tokens"] = [32] * 5
        self.check("WARN")

    def test_absolute_budget_still_applies_without_baseline(self):
        del self.data["before"]
        out = compare.evaluate(self.data, "A")
        self.assertEqual(out["ordinary"]["status"], "FAIL")
        self.assertNotIn("ms", out["ordinary"])
        self.assertEqual(out["status"], "FAIL")

    def test_threshold_inclusive_and_no_token_substitution(self):
        self.data["limits_ms"] = {"ordinary": 81, "target": 320}
        self.check("PASS")
        self.data["token_mode"] = "measured"
        for case in ("ordinary", "target"):
            self.data["before"][case]["tokens"] = [10] * 5
            self.after[case]["tokens"] = [10] * 4
        self.assertNotIn("tokens", self.check("WARN")["target"])

    def test_not_a_number_or_negative(self):
        for value in (-1, True, float("nan"), float("inf"), None, "10"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.after["target"]["ms"] = [value] * 5
                compare.evaluate(self.data, "B")

    def test_missing_values_are_not_validated_as_success(self):
        self.after["ordinary"]["ms"] = []
        self.check("WARN")
        self.after["target"]["correct"] = "false"
        with self.assertRaises(ValueError):
            compare.evaluate(self.data, "B")

    def test_cli_status_and_no_writeback(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "report.json"

            def run(code, *args):
                before = path.read_bytes()
                result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT),
                                         str(path), "--json", *args], capture_output=True, encoding="utf-8")
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(before, path.read_bytes())
                self.assertEqual(list(Path(td).iterdir()), [path])
                return result.stdout

            path.write_text(json.dumps(self.data), encoding="utf-8")
            self.assertEqual(json.loads(run(1))["B"]["status"], "PASS")
            run(0, "--candidate", "B")
            run(2, "--candidate", "unknown")
            del self.data["before"]
            path.write_text(json.dumps(self.data), encoding="utf-8")
            run(3, "--candidate", "B")
            for bad in ["[]", "{}", "{", '{"before": {}, "before": {}}']:
                path.write_text(bad, encoding="utf-8")
                run(2)


class FinalQuality(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/quality.json").read_text(encoding="utf-8"))
        self.old = self.data["before"]["target"]
        self.new = self.data["candidates"]["complete"]["target"]

    def fresh(self, *names, assets=None):
        """Fixture only: simulate a new review after deliberately changing a test case."""
        assets = assets or {}
        for name in (None, *names):
            run = self.data["before"] if name is None else self.data["candidates"][name]
            subject = compare.subject(self.data, run, "target", assets)
            for label, review in run["target"].get("review", {}).items():
                review["binding"] = compare.binding(subject, label, review["score"], review["evidence"])

    def check(self, status, name="complete", assets=None):
        report = compare.evaluate(self.data, name, assets)
        self.assertEqual(report["status"], status, report)
        return report

    def test_tenfold_speedup_cannot_buy_one_lost_detail(self):
        report = self.check("FAIL", "fast")
        self.assertEqual(report["target"]["ms"], [900, 90])
        self.assertEqual(report["quality_status"], "FAIL")
        row = report["target"]["quality"]["停笔信息"]
        self.assertEqual((row["before"], row["after"], row["min"]), (2, 1, 1))
        self.assertIn("退化", " ".join(report["target"]["reasons"]))

    def test_equivalent_paraphrase_and_faster(self):
        self.assertNotEqual(self.old["output"], self.new["output"])
        self.assertEqual(self.check("PASS")["quality_status"], "PASS")

    def test_missing_review_is_not_same_quality(self):
        self.check("WARN", "unreviewed")
        self.new["review"]["停笔信息"]["evidence"] = "  "
        self.check("WARN")
        del self.new["review"]["停笔信息"]["evidence"]
        self.check("WARN")

    def test_lost_ordinary_result_overrides_faster_target(self):
        self.data["candidates"]["complete"]["ordinary"]["output"] = "2"
        report = self.check("FAIL")
        self.assertEqual(report["ordinary"]["quality_status"], "FAIL")
        self.assertEqual(report["target"]["quality_status"], "PASS")

    def test_output_checked_not_just_correct_flag(self):
        for output in ("她把票举到灯下。", "第13行揭示了返程", ""):
            with self.subTest(output=output):
                self.new["output"] = output
                self.check("FAIL")

    def test_both_sides_below_min_still_fail(self):
        self.data["checks"]["target"]["停笔信息"]["min"] = 3
        self.check("WARN")
        self.fresh("complete")
        self.check("FAIL")

    def test_do_not_compare_unmatched_grades(self):
        fast = self.data["candidates"]["fast"]
        fast["conditions"] = "不同版本"
        row = self.check("WARN", "fast")["target"]
        self.assertNotIn("ms", row)
        self.assertNotIn("退化", " ".join(row["reasons"]))
        self.data["checks"]["target"]["停笔信息"]["min"] = 2
        self.fresh("fast")
        self.check("FAIL", "fast")

    def test_missing_before_does_not_hide_absolute_failure(self):
        del self.data["before"]
        self.check("WARN")
        self.new["output"] += "返程"
        self.check("FAIL")

    def test_no_scores_or_boolean_only_is_not_proof(self):
        self.data.pop("checks")
        for run in (self.data["before"], self.data["candidates"]["complete"]):
            for key in compare.CASES:
                run[key].pop("review", None)
                run[key].pop("output", None)
        self.assertEqual(self.check("WARN")["quality_status"], "WARN")
        self.new["correct"] = False
        self.check("FAIL")

    def test_component_gain_does_not_offset_drop(self):
        self.data["checks"]["target"]["表达"] = {"rubric": "1 待精简，2 表达紧凑", "min": 1}
        self.old["review"]["表达"] = {"score": 1, "evidence": "原句中有可省的字"}
        fast = self.data["candidates"]["fast"]["target"]
        fast["review"]["表达"] = {"score": 2, "evidence": "改句更加紧凑"}
        self.fresh("fast")
        self.check("FAIL", "fast")

    def test_quality_goal_respects_limits_but_need_not_be_faster(self):
        self.data["goal"] = "quality"
        self.new["ms"] = [940, 950, 960]
        self.check("WARN")
        fast = self.data["candidates"]["fast"]["target"]
        self.old.update(output=fast["output"], review=fast["review"])
        self.check("PASS")
        self.data["limits_ms"]["target"] = 920
        self.assertEqual(self.check("FAIL")["quality_status"], "PASS")

    def test_only_a_negative_assertion_cannot_certify_an_output(self):
        self.data["checks"]["ordinary"] = {"没乱码": {"excludes": "�"}}
        self.check("WARN")

    def test_unseen_artifact_cannot_pass(self):
        del self.new["output"]
        self.check("WARN")
        self.data["checks"]["target"] = {"停笔信息": self.data["checks"]["target"]["停笔信息"]}
        self.check("WARN")
        self.new["artifact"] = "审阅记录中对应的成品 B"
        self.check("WARN")
        assets = {self.new["artifact"]: "a"*64}
        self.fresh("complete", assets=assets)
        self.check("PASS", assets=assets)
        self.check("WARN")

    def test_same_text_different_ratings_do_not_prove_improvement(self):
        self.data["goal"] = "quality"
        self.new["output"] = self.old["output"]
        self.old["review"]["停笔信息"]["score"] = 1
        self.fresh("complete")
        report = self.check("WARN")
        self.assertEqual(report["quality_status"], "WARN")

    def test_identical_artifact_id_with_different_ratings_needs_review(self):
        self.data["goal"] = "quality"
        self.data["checks"]["target"] = {"停笔信息": self.data["checks"]["target"]["停笔信息"]}
        for case in (self.old, self.new):
            del case["output"]
            case["artifact"] = "候船回顾截图 v1"
        self.old["review"]["停笔信息"] = {"score": 1, "evidence": "图中仅提到举票"}
        assets = {self.old["artifact"]: "a"*64, "候船回顾截图 v2": "b"*64}
        self.fresh("complete", assets=assets)
        self.assertEqual(self.check("WARN", assets=assets)["quality_status"], "WARN")
        self.new["artifact"] = "候船回顾截图 v2"
        self.check("WARN", assets=assets)
        self.fresh("complete", assets=assets)
        self.assertEqual(self.check("PASS", assets=assets)["quality_status"], "PASS")

    def test_mismatched_review_name_cannot_pass(self):
        review = self.new["review"]
        review["另一个维度"] = review.pop("停笔信息")
        self.check("WARN")

    def test_score_without_time_budget_never_hides_quality_loss(self):
        del self.data["limits_ms"]
        self.check("FAIL", "fast")
        result = self.check("WARN")
        self.assertEqual(result["quality_status"], "PASS")

    def test_reference_can_prove_quality_improvement_without_a_speedup(self):
        self.data["goal"] = "quality"
        self.data["checks"]["target"] = {"按要求附引用": {"contains": "第13行"}}
        self.old.pop("review")
        self.new.pop("review")
        self.old["output"] = "她把船票举到灯下，仍没认出字。"
        self.new["ms"] = [925, 950, 940]
        self.assertEqual(self.check("PASS")["quality_status"], "PASS")

    def test_invalid_criteria_scores_and_goal(self):
        for value in (-1, True, "2", float("nan"), float("inf")):
            with self.subTest(score=value), self.assertRaises(ValueError):
                self.new["review"]["停笔信息"]["score"] = value
                compare.evaluate(self.data, "complete")
        self.new["review"]["停笔信息"]["score"] = 2
        for check in ({"typo": "a"}, {"contains": ""}, {"rubric": "无底线"}, {"equals": "X", "min": 1}):
            with self.subTest(check=check), self.assertRaises(ValueError):
                self.data["checks"]["target"]["引用行号"] = check
                compare.evaluate(self.data, "complete")
        self.data["checks"]["target"]["引用行号"] = {"contains": "第13行"}
        self.data["goal"] = "anything"
        with self.assertRaises(ValueError):
            compare.evaluate(self.data, "complete")

    def prepare_choice(self):
        del self.data["goal"]
        self.old.update(output="第13行，她手举船票。",
                        review={"停笔信息": {"score": 1, "evidence": "只提举票"}})
        self.fresh("complete", "fast")
        self.new["ms"] = [940, 950, 960]

    def choices(self):
        return compare.compare_candidates(self.data, self.data["candidates"])

    def test_default_prefers_better_deliverable_over_faster_peer(self):
        self.prepare_choice()
        reports = self.choices()
        self.assertEqual(reports["complete"]["status"], "PASS")
        self.assertEqual(reports["fast"]["status"], "PASS")
        self.assertEqual(reports["complete"]["quality_preference"], "preferred")
        self.assertEqual(reports["fast"]["quality_preference"], "lower")
        self.assertNotIn("quality_preference", reports["unreviewed"])
        self.data["limits_ms"]["target"] = 920
        reports = self.choices()
        self.assertEqual(reports["complete"]["status"], "FAIL")
        self.assertNotIn("quality_preference", reports["fast"])

    def test_explicit_speed_goal_still_needs_evidence(self):
        self.prepare_choice()
        self.data["goal"] = "speed"
        self.assertEqual(self.check("WARN")["quality_status"], "PASS")

    def test_equal_peers_can_compare_costs_but_tradeoffs_need_review(self):
        self.prepare_choice()
        self.new["ms"] = [299, 300, 301]
        fast = self.data["candidates"]["fast"]["target"]
        fast["output"] = "第13行，她举起船票仍没看清字。"
        fast["review"]["停笔信息"] = {"score": 2, "evidence": "同时提到动作和未读清"}
        self.fresh("fast")
        self.assertEqual(self.choices()["complete"]["quality_preference"], "equal")
        fast["output"] = "第13行，她把船票举到灯下。"
        fast["review"]["停笔信息"] = {"score": 1, "evidence": "只交代动作"}
        self.data["checks"]["target"]["光源"] = {"rubric": "1 没提灯，2 提灯", "min": 1}
        for case in (self.old, self.new):
            case["review"]["光源"] = {"score": 1, "evidence": "只交代举票"}
        self.new.update(output="第13行，阿禾举票，依然看不清字。")
        fast["review"]["光源"] = {"score": 2, "evidence": "明确提到灯下"}
        self.fresh("fast", "complete")
        results = self.choices()
        for key in ("fast", "complete"):
            self.assertEqual(results[key]["quality_preference"], "tradeoff")

    def test_peers_cannot_win_on_different_ratings_of_the_same_work(self):
        self.prepare_choice()
        fast = self.data["candidates"]["fast"]["target"]
        fast["output"] = self.new["output"]
        self.fresh("fast")
        results = self.choices()
        for key in ("fast", "complete"):
            self.assertEqual(results[key]["status"], "WARN")
            self.assertEqual(results[key]["target"]["quality"]["停笔信息"]["status"], "WARN")
            self.assertNotIn("quality_preference", results[key])
        fast["correct"] = False
        self.assertEqual(self.choices()["fast"]["status"], "FAIL")

    def test_installed_help_identifies_evidence_fields(self):
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT), "--help"],
                                capture_output=True, encoding="utf-8", check=True)
        for field in ("checks", "output", "equals", "contains", "excludes", "rubric", "min",
                      "artifact", "score", "evidence"):
            self.assertIn(field, result.stdout)

    def test_cli_reports_quality_first_and_does_not_echo_output(self):
        path = ROOT / "examples/quality.json"
        before = path.read_bytes()
        for name, code in [("fast", 1), ("complete", 0), ("unreviewed", 3)]:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT),
                                     str(path), "--candidate", name], capture_output=True, encoding="utf-8")
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertLess(result.stdout.index("成品质量"), result.stdout.index(" ms"))
            self.assertIn("停笔信息", result.stdout)
            self.assertNotIn(self.data["candidates"][name]["target"]["output"], result.stdout)
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
