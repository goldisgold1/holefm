"""ap1128 Task 3.2: core/autopilot_shadow.py, what the machine would do next to what the person did.
 S1 one line per key: the same key again (also from a fresh import, as after a restart) adds nothing
 S2 agree = would_do == did; agreement counts only the last `days` days, per model and stage
 S3 ready needs BOTH 7 days since the first line AND 10 decisions; unknown stage or model is never ready
 S4 a half-written or junk line is skipped, never fatal; the next append starts on its own line
 S5 a decision with no record of what the person did is refused (not shadowed, never guessed)
All paths are temp. AP1128_CORE (optional) puts a copy of core first (red proofs)."""
import importlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [p for p in (os.environ.get("AP1128_CORE"), str(ROOT / "core")) if p]
import autopilot_shadow as SH  # noqa: E402

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.p = mock.patch.object(SH, "STATE", self.state)
        self.p.start()
        self.clock = [T0]
        self.c = mock.patch.object(SH, "_now", lambda: self.clock[0])
        self.c.start()

    def tearDown(self):
        self.c.stop()
        self.p.stop()
        self.tmp.cleanup()

    def lines(self):
        return (self.state / "autopilot_shadow.jsonl").read_text(encoding="utf-8").splitlines()

    def rec(self, n, model="M1", stage="look", agree=True, start=0):
        for i in range(start, start + n):
            SH.record(model, stage, "keep", "keep" if agree else "change", {"read": i}, f"{model}:{stage}:{i}")


class S1OneLinePerKey(Base):
    def test_same_key_once(self):
        self.assertTrue(SH.record("M1", "look", "keep", "keep", {"a": 1}, "k1"))
        self.assertFalse(SH.record("M1", "look", "change", "keep", {"a": 2}, "k1"))
        self.assertEqual(len(self.lines()), 1)
        row = json.loads(self.lines()[0])
        self.assertEqual({k: row[k] for k in ("model", "stage", "would_do", "did", "agree", "evidence", "key")},
                         {"model": "M1", "stage": "look", "would_do": "keep", "did": "keep", "agree": True, "evidence": {"a": 1}, "key": "k1"})

    def test_same_key_after_restart(self):
        SH.record("M1", "look", "keep", "keep", {}, "k1")
        spec = importlib.util.spec_from_file_location("autopilot_shadow_restarted", SH.__file__)   # a second, fresh copy of the
        fresh = importlib.util.module_from_spec(spec)                                               # same code: nothing in memory
        spec.loader.exec_module(fresh)
        with mock.patch.object(fresh, "STATE", self.state):
            self.assertFalse(fresh.record("M1", "look", "keep", "keep", {}, "k1"))
        self.assertEqual(len(self.lines()), 1)


class S2Agreement(Base):
    def test_agree_and_window(self):
        self.rec(3, agree=True)
        self.rec(2, agree=False, start=3)
        self.rec(4, model="M2", agree=True)
        self.rec(1, stage="profile", agree=False)
        self.assertEqual(SH.agreement("M1", "look"), {"n": 5, "agree": 3})
        self.assertEqual(SH.agreement("M2", "look"), {"n": 4, "agree": 4})
        self.assertEqual(SH.agreement("M1", "profile"), {"n": 1, "agree": 0})
        self.clock[0] = T0 + timedelta(days=10)
        self.rec(1, agree=False, start=50)
        self.assertEqual(SH.agreement("M1", "look", days=14), {"n": 6, "agree": 3})
        self.assertEqual(SH.agreement("M1", "look", days=5), {"n": 1, "agree": 0})
        self.clock[0] = T0 + timedelta(days=15)
        self.assertEqual(SH.agreement("M1", "look"), {"n": 1, "agree": 0})

    def test_dict_decisions(self):
        SH.record("M1", "stage_a", {"verdict": "pass"}, {"verdict": "pass"}, {}, "d1")
        SH.record("M1", "stage_a", {"verdict": "pass"}, {"verdict": "fail"}, {}, "d2")
        self.assertEqual(SH.agreement("M1", "stage_a"), {"n": 2, "agree": 1})


class S3Ready(Base):
    def test_needs_both(self):
        self.rec(10)
        self.clock[0] = T0 + timedelta(days=6, hours=23)
        self.assertFalse(SH.ready("M1", "look"))            # 10 decisions, under 7 days
        self.clock[0] = T0 + timedelta(days=7)
        self.assertTrue(SH.ready("M1", "look"))

    def test_nine_decisions_not_ready(self):
        self.rec(9)
        self.clock[0] = T0 + timedelta(days=30)
        self.assertFalse(SH.ready("M1", "look"))            # 30 days, 9 decisions
        self.rec(1, start=9)
        self.assertTrue(SH.ready("M1", "look"))

    def test_unknown_never_ready(self):
        self.rec(12)
        self.clock[0] = T0 + timedelta(days=30)
        self.assertFalse(SH.ready("M9", "look"))
        self.assertFalse(SH.ready("M1", "stage_b"))
        self.assertFalse(SH.ready("M1", "profile"))
        with self.assertRaises(ValueError):
            SH.record("M1", "stage_b", "x", "x", {}, "kx")


class S4HalfWritten(Base):
    def test_junk_skipped_and_new_line(self):
        SH.record("M1", "look", "keep", "keep", {}, "k1")
        with open(self.state / "autopilot_shadow.jsonl", "a", encoding="utf-8") as fh:
            fh.write('not json\n{"at": "2026-11-01T12:00:00Z", "model": "M1", "stage": "look", "key": "k2", "would_')
        self.assertEqual(SH.agreement("M1", "look"), {"n": 1, "agree": 1})
        self.assertTrue(SH.record("M1", "look", "keep", "change", {}, "k2"))   # the broken k2 never counted
        self.assertEqual(SH.agreement("M1", "look"), {"n": 2, "agree": 1})
        self.assertEqual(json.loads(self.lines()[-1])["key"], "k2")

    def test_missing_file(self):
        self.assertEqual(SH.agreement("M1", "look"), {"n": 0, "agree": 0})
        self.assertFalse(SH.ready("M1", "look"))


class S5NoGuess(Base):
    def test_did_required(self):
        with self.assertRaises(ValueError):
            SH.record("M1", "look", "keep", None, {}, "k1")
        with self.assertRaises(ValueError):
            SH.record("M1", "look", "keep", "keep", {}, "")
        self.assertFalse((self.state / "autopilot_shadow.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
