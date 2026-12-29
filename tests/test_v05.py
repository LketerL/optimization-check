"""Regression tests for the v0.5 offline detector."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compare", ROOT / "skills/optimization-check/scripts/compare.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class NewChecks(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/cache.json").read_text("utf-8"))
        self.new = self.data["candidates"]["B"]

    def status(self, expected, assets=None):
        result = c.evaluate(self.data, "B", assets)
        self.assertEqual(result["status"], expected, result)
        return result

    def test_single_bad_generation(self):
        case = self.new["target"]
        case["runs"] = [{"output": case["output"], "correct": True} for _ in case["ms"]]
        case["runs"][2]["output"] = "甲.md:3"
        self.assertEqual(self.status("FAIL")["target"]["quality_status"], "FAIL")

    def test_incomplete_runs_cannot_pass(self):
        self.new["target"]["runs"] = [{"output": self.new["target"]["output"], "correct": True}]
        self.status("WARN")

    def test_sample_quality_is_required(self):
        case = self.new["target"]
        case["runs"] = [{"output": case["output"], "correct": True} for _ in case["ms"]]
        del case["runs"][2]["output"]
        self.status("WARN")

    def test_one_bad_run_beats_incomplete_evidence(self):
        self.new["target"]["runs"] = [{"output": "wrong", "correct": False}]
        self.status("FAIL")

    def test_overlap_and_tiny_gain_are_not_proven_speedups(self):
        self.new["target"]["ms"] = [80, 90, 100, 2000, 2500]
        self.status("WARN")
        self.new["target"]["ms"] = [874, 875, 876, 877, 878]
        self.data["limits_ms"]["target"] = 1000
        self.status("WARN")
        self.data["min_gain_ratio"] = 0.01
        self.status("PASS")

    def test_hard_single_sample_limit_even_when_median_passes(self):
        self.data["limits_max_ms"] = {"target": 350}
        self.new["target"]["ms"][-1] = 351
        result = self.status("FAIL")
        self.assertEqual(result["target"]["quality_status"], "PASS")

    def test_token_goal_not_speed_goal(self):
        self.data["token_mode"] = "measured"
        self.data["goal"] = "tokens"
        self.new["target"]["ms"] = [920] * 5
        self.data["limits_ms"]["target"] = 1000
        for key in c.CASES:
            self.data["before"][key]["tokens"] = [100] * 5
            self.new[key]["tokens"] = [80] * 5
        self.status("PASS")
        self.data["goal"] = "speed"
        self.status("WARN")

    def test_token_goal_requires_measured_stable_savings(self):
        self.data["goal"] = "tokens"
        self.status("WARN")
        self.data["token_mode"] = "measured"
        for key in c.CASES:
            self.data["before"][key]["tokens"] = [100] * 5
            self.new[key]["tokens"] = [100] * 5
        self.status("WARN")
        self.new["target"]["tokens"] = [10, 20, 30, 200, 300]
        self.status("WARN")

    def test_missing_declared_reference_blocks_literal_pass(self):
        self.data["references"] = {"target": {"artifact": "reference"}}
        self.status("WARN")
        self.status("PASS", {"reference": "a"*64})

    def test_reference_gap_does_not_hide_failure(self):
        self.data["references"] = {"target": {"artifact": "reference"}}
        self.new["target"]["output"] = "wrong"
        self.status("FAIL")

    def test_each_rubric_run_is_independently_reviewed(self):
        case = self.new["target"]
        self.data["checks"]["target"]["detail"] = {"rubric": "1完整，0缺失", "min": 1}
        case["runs"] = [{"output": case["output"], "correct": True} for _ in case["ms"]]
        forms = c.requests(self.data, ["B"], {})
        self.assertEqual(len(forms), len(case["ms"]) + 1)
        self.assertEqual([f.get("sample") for f in forms], [None, 1, 2, 3, 4, 5])
        for f in forms:
            f.update(score=0 if f.get("sample") == 3 else 1, evidence="fixture")
        c.record(self.data, forms, ["B"], {})
        self.status("FAIL")

    def test_sample_rating_binds_to_actual_sample(self):
        case = self.new["target"]
        self.data["checks"]["target"] = {"有序命中列表": {"contains": "甲.md:3"}}
        self.data["checks"]["target"]["detail"] = {"rubric": "1完整，0缺失", "min": 1}
        case["runs"] = [{"output": case["output"], "correct": True} for _ in case["ms"]]
        forms = c.requests(self.data, ["B"], {})
        for f in forms:
            f.update(score=1, evidence="fixture")
        c.record(self.data, forms, ["B"], {})
        self.status("PASS")
        case["runs"][2]["output"] += " "
        self.status("WARN")


if __name__ == "__main__":
    unittest.main()
