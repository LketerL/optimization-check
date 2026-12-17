import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/optimization-check/scripts/compare.py"
spec = importlib.util.spec_from_file_location("compare", SCRIPT)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class BindingChecks(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/quality.json").read_text("utf-8"))
        self.name = "complete"
        self.label = "停笔信息"
        self.new = self.data["candidates"][self.name]["target"]
        self.old = self.data["before"]["target"]

    def result(self):
        return c.evaluate(self.data, self.name)

    def test_legacy_is_not_silently_renewed(self):
        for item in [self.new, self.old]:
            del item["review"][self.label]["binding"]
        prior = copy.deepcopy(self.data)
        self.assertEqual(self.result()["status"], "WARN")
        forms = c.requests(self.data, [self.name], {})
        self.assertEqual(len(forms), 2)
        self.assertTrue(all(r["score"] is None and r["evidence"] == "" for r in forms))
        self.assertEqual(prior, self.data)

    def test_original_three_misses_and_good_paraphrase(self):
        for text, grade, why, expected in [
                ("第13行。", 0, "只剩行号", "FAIL"),
                ("第13行，阿禾举票对着灯，已经认清了字。", 0, "写反认知", "FAIL"),
                ("第13行，阿禾举票对着灯。", 1, "动作在，限制丢失", "FAIL"),
                ("第13行，她把票举到灯光下，还是认不出字。", 2, "动作和认知均在", "PASS")]:
            with self.subTest(text=text):
                self.new["output"] = text
                result = self.result()
                self.assertEqual(result["quality_status"], "WARN")
                self.assertEqual(result["ordinary"]["status"], "PASS")
                self.assertIsNone(result["target"]["quality"][self.label]["after"])
                form, = c.requests(self.data, [self.name], {})
                form.update(score=grade, evidence=why)
                c.record(self.data, [form], [self.name], {})
                self.assertEqual(self.result()["status"], expected)

    def test_edit_snapshot_both_sides(self):
        for case in (self.old, self.new):
            for key in ("input", "output"):
                value = case[key]
                case[key] += "\n"
                self.assertEqual(self.result()["quality_status"], "WARN")
                case[key] = value
        for run in [self.data["before"], self.data["candidates"][self.name]]:
            run["conditions"] += "x"
        self.assertEqual(self.result()["quality_status"], "WARN")

    def test_reference_rules_and_context_expire_even_if_both_runs_changed(self):
        for obj, field in [(self.data["references"]["target"], "text"),
                           (self.data["checks"]["target"][self.label], "rubric")]:
            obj[field] += "!"
            self.assertEqual(self.result()["status"], "WARN")
            obj[field] = obj[field][:-1]
        self.data["checks"]["target"]["new"] = {"contains": "第13行"}
        self.assertEqual(self.result()["status"], "WARN")

    def test_moved_or_modified_reviews_are_not_valid(self):
        row = self.new["review"][self.label]
        for field, value in (("score", 3), ("evidence", "new"), ("binding", "bad")):
            old = row[field]
            row[field] = value
            self.assertEqual(self.result()["status"], "WARN")
            row[field] = old
        self.new["review"] = copy.deepcopy(self.old["review"])
        self.assertEqual(self.result()["status"], "WARN")

    def test_unchanged_result_different_costs(self):
        self.new["ms"] = [410, 400, 390]
        self.data["limits_ms"]["target"] = 410
        self.data["checks"]["target"] = dict(reversed(list(self.data["checks"]["target"].items())))
        self.assertEqual(c.requests(self.data, [self.name], {}), [])
        self.assertEqual(self.result()["status"], "PASS")
        self.data["limits_ms"]["target"] = 399
        self.assertEqual(self.result()["status"], "FAIL")

    def test_no_partial_record_or_unreviewed_acceptance(self):
        del self.new["review"]
        form, = c.requests(self.data, [self.name], {})
        valid = dict(form, score=2, evidence="重新核对当前输出")
        for bad in (form, dict(valid, score=True), dict(valid, score=None), dict(valid, evidence=" "),
                    dict(valid, subject="stale"), dict(valid, candidate="missing"),
                    dict(valid, score=1, extra=True), dict(valid, task="ordinary")):
            with self.assertRaises(ValueError):
                c.record(self.data, [bad], [self.name], {})
        with self.assertRaises(ValueError):
            c.record(self.data, [valid, valid], [self.name], {})
        self.assertNotIn("review", self.new)
        self.new["output"] += "!"
        with self.assertRaises(ValueError):
            c.record(self.data, [valid], [self.name], {})

    def test_unrelated_ordinary_is_not_invalidated(self):
        self.new["output"] += "x"
        self.data["candidates"][self.name]["ordinary"]["output"] = "0"
        result = self.result()
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["target"]["quality_status"], "WARN")

    def test_no_unverified_peer_can_win(self):
        self.new["output"] += "x"
        results = c.compare_candidates(self.data, self.data["candidates"])
        self.assertEqual(results[self.name]["status"], "WARN")
        self.assertNotIn("quality_preference", results[self.name])

    def test_repeated_and_injected_failures(self):
        with patch.object(c, "self_test", wraps=c.self_test) as guard:
            for n in range(2):
                self.assertEqual(self.result()["status"], "PASS")
                self.assertEqual(guard.call_count, n + 1)
        with patch.object(c, "binding", return_value=self.old["review"][self.label]["binding"]):
            with self.assertRaises(c.SelfTestFailure):
                self.result()

    def cli(self, code, *args, script=SCRIPT):
        z = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script), *map(str, args)],
                           capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(z.returncode, code, z.stderr + z.stdout[:200])
        self.assertNotIn("Traceback", z.stderr)
        return z.stdout

    def test_mutations_break_the_detector_and_block_writes(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            path = t / "broken.py"
            new = t / "never.json"
            text = SCRIPT.read_text("utf-8")
            for old, bug in [
                    ('if review.get("binding") != binding(snapshot, label, score, evidence):', 'if False:'),
                    ('return score\n    if output is None:', 'return 2\n    if output is None:'),
                    ('return int(output == expected)', 'return 1'),
                    ('return "FAIL" if "FAIL" in statuses', 'return "PASS" if "FAIL" in statuses')]:
                self.assertEqual(text.count(old), 1)
                path.write_text(text.replace(old, bug), encoding="utf-8")
                for args in (["--self-test"], [ROOT / "examples/cache.json", "--candidate", "B"],
                             [ROOT / "examples/quality.json", "--record", "missing", "--out", new]):
                    err = json.loads(self.cli(1, *args, "--json", script=path))
                    self.assertEqual(err["status"], "FAIL")
                    self.assertIn("self_test", err)
                    self.assertFalse(new.exists())

    def test_artifact_files_inline_and_external_reference(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            artifact, source = t / "成品.bin", t / "依据.txt"
            artifact.write_bytes(b"\x00aa")
            source.write_bytes(b"spec1")
            src, form, out = t / "src.json", t / "form.json", t / "out.json"
            self.new["artifact"] = "package"
            self.data["references"]["target"]["artifact"] = "spec"
            src.write_text(json.dumps(self.data), encoding="utf-8")
            common = ["--candidate", self.name]
            flags = [*common, "--asset", f"package={artifact}", "--asset", f"spec={source}"]
            self.cli(3, src, *common)
            self.cli(2, src, *common, "--request")
            forms = json.loads(self.cli(0, src, *flags, "--request"))
            self.assertEqual(len(forms), 2)
            for entry in forms:
                entry.update(score=2, evidence="重新核对过原件和依据")
            form.write_text(json.dumps(forms), encoding="utf-8")
            artifact.write_bytes(b"\x00ab")
            self.cli(2, src, *flags, "--record", form, "--out", out)
            self.assertFalse(out.exists())
            artifact.write_bytes(b"\x00aa")
            self.cli(0, src, *flags, "--record", form, "--out", out)
            saved = out.read_bytes()
            self.cli(2, src, *flags, "--record", form, "--out", out)
            self.cli(0, out, *flags)
            self.cli(3, out, *common)
            self.cli(2, out, *flags, "--asset", f"spec={source}")
            source.write_bytes(b"spec2")
            self.cli(3, out, *flags)
            source.write_bytes(b"spec1")
            artifact.write_bytes(b"\x00ab")
            self.cli(3, out, *flags)
            self.assertEqual(out.read_bytes(), saved)
            self.assertEqual(json.loads(src.read_text("utf8")), self.data)

    def test_same_cover_changed_attachment_or_changed_cover_same_attachment(self):
        for same_cover in (True, False):
            self.data = json.loads((ROOT / "examples/quality.json").read_text("utf-8"))
            for name, run in [("first", self.data["before"]), ("second", self.data["candidates"][self.name])]:
                unit = run["target"]
                unit.pop("review")
                unit["artifact"] = name
                if same_cover:
                    unit["output"] = "第13行，详见附件"
            assets = {"first": "a"*64, "second": ("b" if same_cover else "a")*64}
            forms = c.requests(self.data, [self.name], assets)
            for item in forms:
                item.update(score=1 if item["candidate"] else 2, evidence="逐项核对后的本次评分")
            c.record(self.data, forms, [self.name], assets)
            self.assertEqual(c.evaluate(self.data, self.name, assets)["status"], "FAIL")

    def test_reference_does_not_implicitly_open_files(self):
        self.new["artifact"] = str(SCRIPT)
        self.assertEqual(self.result()["quality_status"], "WARN")
        self.data["references"]["target"] = {"artifact": 42}
        with self.assertRaises(ValueError):
            self.result()


if __name__ == "__main__":
    unittest.main()
