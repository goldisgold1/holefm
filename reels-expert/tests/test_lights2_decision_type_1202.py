"""lights2-1202 E22 (decision A61, Dec 2: "The COS owns caps that spend nothing (wake, queue, run caps); money caps stay his"):
R-DECISION-TYPE's "caps" are money caps. Pure; the doctor is loaded on a temp state folder.
Run: .venv/bin/python -m unittest tests.test_lights2_decision_type_1202"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import decision_type as DT  # noqa: E402

os.environ["DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="dt-doc-")
spec = importlib.util.spec_from_file_location("dr_dt", ROOT / "core" / "doctor.py")
DR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DR)


class MoneyCaps(unittest.TestCase):
    def test_wake_cap_question_is_the_cos(self):
        t, how = DT.infer({"title": "Raise the Producer's wake cap from 8 to 10?"}, "ceo")
        self.assertEqual((t, how), ("ops", "words"))
        self.assertEqual(DT.level(t, "ceo")[0], "low")

    def test_hit_its_wake_cap_is_the_cos(self):
        self.assertEqual(DT.infer({"title": "The Analyst hit its daily wake cap"}, "ceo")[0], "ops")

    def test_queue_and_run_caps_are_the_cos(self):
        self.assertEqual(DT.infer({"title": "Change the queue cap for Story jobs?"}, "ceo")[0], "ops")
        self.assertEqual(DT.infer({"title": "Keep the run caps on the nightly batch?"}, "ceo")[0], "ops")

    def test_money_cap_is_vincents(self):
        t, _ = DT.infer({"title": "Raise the spend cap to $80 a day?"}, "ceo")
        self.assertIn(t, ("caps", "money"))
        self.assertEqual(DT.level(t, "ceo")[0], "high")
        self.assertEqual(DT.infer({"title": "Raise the Higgsfield credit cap to 200 a day?"}, "ceo")[0], "caps")

    def test_stated_types(self):
        self.assertEqual(DT.stated("Bottleneck: S5\nType: wake_cap"), "ops")
        self.assertEqual(DT.stated("Type: caps"), "caps")
        self.assertEqual(DT.level("caps", "ceo"), ("high", "a money cap: only Vincent decides"))

    def test_doctor_wake_cap_cause_is_the_cos(self):
        c = DR.classify("wake cap hit: producer 8/day, 3 waiting")
        self.assertEqual((c["id"], c["owner"]), ("wake_cap", "chief"))


if __name__ == "__main__":
    unittest.main()
