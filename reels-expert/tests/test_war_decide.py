"""war-room v5 (Nov 15, Vincent: grilled Q1-Q3 "implement now"): the Decide button on a test that is ready to judge.
Rules (each broken on purpose before the code went green):
  1. Elle decides qualifying tests only; Vincent decides every stage; anyone else is refused
  2. each outcome calls exactly ONE existing write (qualifying: pass=QUALIFY, iterate=V2, fail=REPLACE; Stage A: pass=start
     Production, fail=fail the test; later stages: fail=fail the test, pass/iterate = logged only)
  3. a write that fails logs nothing as decided
  4. the same test + outcome twice within 10 minutes is refused
  5. iterate needs a size (slight / moderate / complete); fail needs a reason
"""
import json
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import war_decide as WD  # noqa: E402

NOW = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
CAMPS = {"q1": {"id": "q1", "profile_id": "ig_17", "ofm_stage": "account_qualification", "strategy_cluster": {"id": "C2"}},
         "a1": {"id": "a1", "profile_id": "ig_x", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C3"}},
         "p1": {"id": "p1", "profile_id": "ig_y", "ofm_stage": "production", "strategy_cluster": {"id": "CC4"}}}


class Base(unittest.TestCase):
    def setUp(self):
        WD._default_ready = lambda camp: None   # freeze-1115: never read live War Room readiness in a test (test_decide_ready covers it)
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "warroom_decisions.json"
        self.calls = []
        self.fail_write = False

        def w(name):
            def f(*a):
                if self.fail_write:
                    raise ValueError("write refused")
                self.calls.append((name,) + a)
                return {"ok": True}
            return f
        self.writers = {k: w(k) for k in ("qual_decision", "fail_test", "start_production")}

    def tearDown(self):
        self.tmp.cleanup()

    def d(self, person, tid, outcome, size="", reason="", now=NOW):
        return WD.decide(person, tid, outcome, size=size, reason=reason, numbers={"why": "6 of 6"}, now=now,
                         writers=self.writers, get_campaign=CAMPS.get, path=self.log)


class Permission(Base):
    def test_elle_decides_qualifying(self):
        self.d("Elle", "q1", "pass")
        self.assertEqual(self.calls[0][:3], ("qual_decision", "q1", "QUALIFY"))

    def test_elle_refused_on_stage_a_and_production(self):
        for tid in ("a1", "p1"):
            with self.assertRaises(PermissionError):
                self.d("Elle", tid, "fail", reason="x")
        self.assertEqual(self.calls, [])

    def test_vincent_decides_every_stage(self):
        self.d("Vincent", "a1", "pass")
        self.d("Vincent", "p1", "fail", reason="under target")
        self.assertEqual([c[0] for c in self.calls], ["start_production", "fail_test"])

    def test_stranger_refused(self):
        with self.assertRaises(PermissionError):
            self.d(None, "q1", "pass")


class OneWrite(Base):
    def test_qualifying_map(self):
        self.d("Vincent", "q1", "iterate", size="slight", now=NOW)
        self.d("Vincent", "q1", "fail", reason="no reach", now=NOW + timedelta(minutes=11))
        self.assertEqual([c[2] for c in self.calls], ["V2", "REPLACE"])

    def test_stage_a_fail_fails_the_test(self):
        self.d("Vincent", "a1", "fail", reason="views under target")
        self.assertEqual(self.calls, [("fail_test", "a1", "views under target")])

    def test_production_pass_and_iterate_only_logged(self):
        self.d("Vincent", "p1", "pass")
        self.d("Vincent", "p1", "iterate", size="moderate", now=NOW + timedelta(minutes=1))
        self.assertEqual(self.calls, [])
        log = json.loads(self.log.read_text())["decisions"]
        self.assertEqual([x["write"] for x in log], [None, None])
        self.assertEqual(log[-1]["size"], "moderate")
        self.assertEqual(log[-1]["by"], "Vincent")
        self.assertEqual(log[-1]["numbers"], {"why": "6 of 6"})


class Safety(Base):
    def test_failed_write_logs_nothing(self):
        self.fail_write = True
        with self.assertRaises(ValueError):
            self.d("Vincent", "a1", "pass")
        self.assertFalse(self.log.exists() and json.loads(self.log.read_text()).get("decisions"))

    def test_twice_in_ten_minutes_refused(self):
        self.d("Vincent", "a1", "fail", reason="x")
        with self.assertRaises(ValueError):
            self.d("Vincent", "a1", "fail", reason="x", now=NOW + timedelta(minutes=5))
        self.assertEqual(len(self.calls), 1)
        self.d("Vincent", "a1", "fail", reason="x", now=NOW + timedelta(minutes=11))   # healthy case: later is allowed
        self.assertEqual(len(self.calls), 2)

    def test_iterate_needs_size_and_fail_needs_reason(self):
        with self.assertRaises(ValueError):
            self.d("Vincent", "q1", "iterate")
        with self.assertRaises(ValueError):
            self.d("Vincent", "q1", "fail")
        with self.assertRaises(ValueError):
            self.d("Vincent", "q1", "maybe")
        self.assertEqual(self.calls, [])

    def test_two_at_once_write_once(self):
        def slow(*a):
            time.sleep(0.3); self.calls.append(("fail_test",) + a)
        self.writers["fail_test"] = slow
        errs = []
        def go():
            try: self.d("Vincent", "a1", "fail", reason="x")
            except ValueError as e: errs.append(e)
        th = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in th]; [t.join() for t in th]
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(errs), 1)
        self.assertEqual(len(json.loads(self.log.read_text())["decisions"]), 1)

    def test_unknown_test_refused(self):
        with self.assertRaises(ValueError):
            self.d("Vincent", "nope", "pass")


class Declare(Base):
    def setUp(self):
        super().setUp()
        self.decl = []
        self.fn = lambda tid, **kw: self.decl.append((tid, kw)) or {"ok": True}

    def test_vincent_declares_with_his_name(self):
        WD.declare("Vincent", "a1", ["caption_presentation"], "keep the EC, change captions", get_campaign=CAMPS.get, declare_fn=self.fn)
        self.assertEqual(self.decl, [("a1", {"owner": "Vincent", "changed": ["caption_presentation"], "hypothesis": "keep the EC, change captions"})])

    def test_elle_cannot_declare_a_stage_a_test(self):
        with self.assertRaises(PermissionError):
            WD.declare("Elle", "a1", ["caption_presentation"], "", get_campaign=CAMPS.get, declare_fn=self.fn)
        self.assertEqual(self.decl, [])

    def test_production_may_declare_nothing_changes(self):
        WD.declare("Vincent", "p1", [], "volume run: same recipe", get_campaign=CAMPS.get, declare_fn=self.fn)
        self.assertEqual(self.decl[0][1]["changed"], [])

    def test_needs_a_changed_field(self):
        with self.assertRaises(ValueError):
            WD.declare("Vincent", "a1", [], "", get_campaign=CAMPS.get, declare_fn=self.fn)
        self.assertEqual(self.decl, [])


if __name__ == "__main__":
    unittest.main()
