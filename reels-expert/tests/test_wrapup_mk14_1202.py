"""wrapup-1202 C-MK14: the redo path (Review send-back and OK'd remake / Fix wakes of the Producer) reads the job starter's credit room
like the batch path (C-MK12). Redo wakes beyond today's room are held with the reason and go by themselves once there is room; a "-test"
send-back, other one-offs and other bots are never held by it; an unreadable credit cap holds the redos (fail closed). Temp files only."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="mk14-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402


def cand(key, bot="producer", event="oneoff_task"):
    return {"key": key, "bot": bot, "event": event}


REDOS = ["oneoff:review-C2-EC1-RV1-1", "oneoff:remake-ok-EC2-1", "oneoff:remake-fix-EC3-1", "oneoff:remake-ok-EC4-1-r1"]


class RedoCreditRoom(unittest.TestCase):
    def setUp(self):
        self.room = {"n": 0, "why": "credit cap: 150 of 150 Higgsfield credits used today (UTC)"}
        self.calls = 0
        js = types.ModuleType("job_starter")

        def credit_room(now=None):
            self.calls += 1
            if isinstance(self.room, Exception):
                raise self.room
            return dict(self.room)
        js.credit_room = credit_room
        for p in (mock.patch.dict(sys.modules, {"job_starter": js}), mock.patch.object(WD, "stopped_bots", lambda: {}),
                  mock.patch.object(WD, "launch_hold", lambda: None)):
            p.start()
            self.addCleanup(p.stop)

    def run_rules(self, keys, items=None, extra=()):
        cands = [cand(k) for k in keys] + [dict(c) for c in extra]
        return WD.hold_rules(cands, items)

    def test_no_room_holds_every_redo_with_the_reason(self):
        out = self.run_rules(REDOS)
        for c in out:
            self.assertIn("credit", c.get("held", ""), c["key"])
            self.assertIn("150 of 150", c["held"])

    def test_others_are_never_held_by_it(self):
        extra = [cand("oneoff:review-C2-EC1-RV1-2-test"), cand("oneoff:other-task"), cand("oneoff:review-x-1", bot="analyst"),
                 cand("batch:2026-W49:p1:C2:1", event="reel_job_ready")]
        out = self.run_rules([], extra=extra)
        self.assertTrue(all("held" not in c for c in out), out)
        self.assertEqual(self.calls, 0)   # no redo: the credit room is not even read

    def test_room_left_lets_the_oldest_through(self):
        self.room = {"n": 3, "why": None}
        woken_key = "oneoff:remake-ok-EC9-1"
        items = {WE.item_id(woken_key): {"key": woken_key, "state": "woken"},
                 WE.item_id("oneoff:drain-producer-x"): {"key": "oneoff:drain-producer-x", "state": "woken"}}
        out = self.run_rules(REDOS + [woken_key], items)
        held = [c["key"] for c in out if c.get("held")]
        self.assertEqual(held, REDOS[2:])          # 3 of room - 1 redo already woken = 2 more go, oldest first
        self.assertNotIn("held", out[-1])          # a woken redo is never held

    def test_no_credit_limit_on_record(self):
        self.room = {"n": None}
        self.assertTrue(all("held" not in c for c in self.run_rules(REDOS)))

    def test_unreadable_cap_holds(self):
        self.room = RuntimeError("ledger unreadable")
        out = self.run_rules(REDOS[:1])
        self.assertIn("unreadable", out[0]["held"])

    def test_a_stop_or_launch_hold_wins(self):
        with mock.patch.object(WD, "stopped_bots", lambda: {"producer": {"by": "Vincent", "words": "stop"}}):
            out = self.run_rules(REDOS[:1])
        self.assertIn("stopped", out[0]["held"])

    def test_detect_passes_the_items(self):
        seen = {}
        with mock.patch.object(WD, "_detect_all", lambda d, sn, cfg, now: [cand(REDOS[0])]), \
                mock.patch.object(WD, "hold_rules", lambda cands, items=None: seen.update(items=items) or cands):
            WD._detect({"items": {"wi_x": {"state": "woken"}}}, {}, {}, None)
        self.assertEqual(seen.get("items"), {"wi_x": {"state": "woken"}})


if __name__ == "__main__":
    unittest.main()
