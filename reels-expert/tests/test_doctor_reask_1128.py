"""ap1128 builder O, doctor part: display-only alarms (same pattern as builder D's Task 0.4), each ONE cause with a count.
  - Reels the Analyst was asked about more than the 12 h service time ago (autopost analyst_waits[].over_service_time)
  - a Reel waiting to post for more than 48 h now carries its one reason (autopost waiting[].reason), counted by reason
  - wake items failed by the ack timeout / listed for a person by it (wake_items.json ack_timeout)
  - Analyst post-gate asks that need a person: asked twice with no read, read under the bar, job running (wake_items.json analyst_reask)
Display-only: no bot wake, no card, no HUD text. Stubs only.
Run: .venv/bin/python -m unittest tests.test_doctor_reask_1128"""
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="docreask1128-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import doctor as D  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
CODE = re.compile(r"_|\b[A-Z]{1,4}-?\d|\bEC\b|\bRV\b")


def iso(h):
    return (NOW - timedelta(hours=h)).isoformat().replace("+00:00", "Z")


class AnalystService(unittest.TestCase):
    def ap(self):
        return {"last": {"analyst_waits": [
            {"rv_id": "a", "reason": "Analyst read", "asked_at": iso(14), "age_h": 14.0, "over_service_time": True, "wake_state": "failed",
             "bot_answer": ""},
            {"rv_id": "b", "reason": "transcript check", "asked_at": iso(30), "age_h": 30.0, "over_service_time": True,
             "wake_state": "done", "bot_answer": "Re-saved with transcript-ok"},
            {"rv_id": "c", "reason": "Analyst read", "asked_at": iso(2), "age_h": 2.0, "over_service_time": False}]}}

    def test_over_service_time_is_one_cause(self):
        cs = D.analyst_wait_causes(self.ap(), NOW)
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c["id"], c["n"], c["oldest_h"], c["refs"]), ("analyst_over_service", 2, 30, ["b", "a"]))
        self.assertTrue(c["display"])
        self.assertIn("12 hours", c["label"])
        self.assertFalse(CODE.search(c["label"]), c["label"])
        self.assertIn("done", c["sample"])

    def test_none_over_is_no_cause(self):
        self.assertEqual(D.analyst_wait_causes({"last": {"analyst_waits": [{"rv_id": "c", "over_service_time": False}]}}, NOW), [])
        self.assertEqual(D.analyst_wait_causes({}, NOW), [])
        self.assertEqual(D.analyst_wait_causes(None, NOW), [])
        self.assertEqual(D.analyst_wait_causes({"last": {"analyst_waits": ["junk", None]}}, NOW), [])


class HoldReasons(unittest.TestCase):
    def test_each_old_hold_carries_its_one_reason(self):
        ap = {"last": {"waiting": [{"rv_id": "a", "why": "long text", "reason": "transcript check"},
                                   {"rv_id": "b", "why": "long text", "reason": "transcript check"},
                                   {"rv_id": "c", "why": "no BOTH", "reason": "media gate"},
                                   {"rv_id": "d", "why": "x"},
                                   {"rv_id": "e", "why": "y", "reason": "Analyst read"}]},
              "rvs": {"a": {"waiting_at": iso(50)}, "b": {"waiting_at": iso(60)}, "c": {"waiting_at": iso(100)},
                      "d": {"waiting_at": iso(70)}, "e": {"waiting_at": iso(10)}}}
        c = D.hold_causes(ap, NOW)[0]
        self.assertEqual((c["id"], c["n"]), ("hold_48h", 4))
        self.assertEqual(c["reasons"], {"transcript check": 2, "media gate": 1, "other": 1})
        self.assertEqual([(r["rv_id"], r["reason"]) for r in c["per_reel"]], [("c", "media gate"), ("d", "other"), ("b", "transcript check"),
                                                                             ("a", "transcript check")])
        self.assertIn("transcript check 2", c["sample"])
        self.assertFalse(CODE.search(c["label"]), c["label"])


class WakeMisses(unittest.TestCase):
    def wi(self):
        return {"items": {
            "w1": {"bot": "producer", "state": "failed", "cause": "ack_timeout", "blocked_at": iso(8)},
            "w2": {"bot": "analyst", "state": "failed", "cause": "ack_timeout", "blocked_at": iso(3)},
            "w3": {"bot": "producer", "state": "cancelled", "cause": "ack_timeout", "blocked_at": iso(90)},
            "w4": {"bot": "producer", "state": "acked", "ackto_person": {"at": iso(5)}},
            "w5": {"bot": "rosie", "state": "failed", "blocked_at": iso(9)}},
            "ack_timeout": {"person_list": [{"id": "w4", "bot": "producer", "acked_h": 12, "jobs": [{"job_id": "job-1"}]},
                                            {"id": "gone", "bot": "producer", "acked_h": 40}]},
            "analyst_reask": {"person_list": [
                {"id": "a1", "rv_id": "r1", "cause": "analyst_second_miss", "at": iso(4), "why": "asked twice"},
                {"id": "a2", "rv_id": "r2", "cause": "analyst_under_bar", "at": iso(6), "why": "read saved, US fit 62 under 70"},
                {"id": "a3", "rv_id": "r3", "cause": "analyst_job_running", "at": iso(1), "why": "job running"}]}}

    def test_ack_timeout_items_are_one_cause(self):
        cs = {c["id"]: c for c in D.wake_miss_causes(self.wi(), NOW)}
        c = cs["wake_ack_timeout"]
        self.assertEqual((c["n"], c["oldest_h"]), (3, 12))           # w1, w2 failed + w4 for a person (acked 12 h); closed w3 and gone rows not counted
        self.assertIn("failed 2", c["sample"])
        self.assertIn("job running 1", c["sample"])
        self.assertFalse(CODE.search(c["label"]), c["label"])

    def test_analyst_asks_for_a_person_are_one_cause(self):
        c = {c["id"]: c for c in D.wake_miss_causes(self.wi(), NOW)}["analyst_second_miss"]
        self.assertEqual((c["n"], c["oldest_h"], c["refs"]), (3, 6, ["r2", "r1", "r3"]))
        self.assertIn("asked twice 1", c["sample"])
        self.assertIn("under the bar 1", c["sample"])
        self.assertFalse(CODE.search(c["label"]), c["label"])

    def test_nothing_is_no_cause_and_junk_is_tolerated(self):
        self.assertEqual(D.wake_miss_causes({}, NOW), [])
        self.assertEqual(D.wake_miss_causes(None, NOW), [])
        self.assertEqual(D.wake_miss_causes({"items": ["junk"], "ack_timeout": {"person_list": ["x"]},
                                             "analyst_reask": {"person_list": [None]}}, NOW), [])


class DisplayOnly(unittest.TestCase):
    def test_no_wake_no_card_no_text(self):
        cs = D.analyst_wait_causes(AnalystService().ap(), NOW) + D.wake_miss_causes(WakeMisses().wi(), NOW)
        self.assertEqual(len(cs), 3)
        self.assertTrue(all(c["display"] is True for c in cs))
        D.stamp_due(cs, {}, NOW - timedelta(days=30))
        D.stamp_due(cs, {}, NOW)
        wakes, cards = [], []
        acts = D.route(cs, {}, {}, {"now": NOW, "wake": lambda *a: wakes.append(a), "card": lambda *a: cards.append(a)})
        self.assertEqual((acts, wakes, cards), ([], [], []))
        for p in ("Vincent", "Elle"):
            self.assertEqual(D.texts_for(p, cs, NOW), [])


class Wired(unittest.TestCase):
    def test_run_adds_the_new_causes_once(self):
        import types
        from unittest import mock
        ap = {**AnalystService().ap(), "rvs": {}}
        st, ds = types.ModuleType("steer"), types.ModuleType("day_shape")
        st.view = lambda: {"lamps": []}
        ds.doctor_causes = lambda now: []
        with mock.patch.dict(sys.modules, {"steer": st, "day_shape": ds}), mock.patch.object(D, "collect", lambda now: []), \
                mock.patch.object(D, "probes", lambda now, items: {}), \
                mock.patch.object(D, "_live_fns", lambda dry: {"now": NOW, "wake": lambda *a: None, "card": lambda *a: None}), \
                mock.patch.object(D, "stale_inputs", lambda: (ap, WakeMisses().wi(), [])), \
                mock.patch.object(D, "nightly_record", lambda: None), mock.patch.object(D, "_now", lambda: NOW), \
                mock.patch.object(D, "loop_ages", lambda now: {}), mock.patch.object(D, "goal_causes", lambda now: []):
            out = D.run(dry=True)
        ids = [c["id"] for c in out["causes"]]
        for cid in ("analyst_over_service", "wake_ack_timeout", "analyst_second_miss"):
            self.assertEqual(ids.count(cid), 1, ids)


if __name__ == "__main__":
    unittest.main()
