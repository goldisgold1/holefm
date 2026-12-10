"""wrapup2-1202 WR-4: while R-LAUNCH-HOLD holds production (wake_dispatch.launch_hold, the one hold check the Reel-making nudges use:
state/production_autorelease.json on false and batch_mode false, or unreadable), the redo wakes of the Producer (a Review send-back,
an OK'd remake, a Fix, and their reminders: each one paid render) are held with the reason, never sent, and go by themselves when
production is back on. A "-test" send-back (no job), other one-offs and other bots are never held by it. Temp files only.
Run: .venv/bin/python -m unittest tests.test_wrapup2_redo_launch_hold_1202"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="wr4-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

WD.AUTORELEASE = TMP / "production_autorelease.json"
NOW = datetime(2026, 12, 2, 6, 30, tzinfo=timezone.utc)
REDOS = ["oneoff:review-C2-EC1-RV1-1", "oneoff:remake-ok-EC2-1", "oneoff:remake-fix-EC3-1", "oneoff:remake-ok-EC4-1-r1"]


def cand(key, bot="producer", event="oneoff_task"):
    return {"key": key, "bot": bot, "event": event}


class RedoLaunchHold(unittest.TestCase):
    def setUp(self):
        js = types.ModuleType("job_starter")
        js.credit_room = lambda now=None: {"n": None}          # no credit limit on record: only the launch hold can hold
        for p in (mock.patch.dict(sys.modules, {"job_starter": js}), mock.patch.object(WD, "stopped_bots", lambda: {})):
            p.start()
            self.addCleanup(p.stop)

    def production(self, on):
        WD.AUTORELEASE.write_text(json.dumps({"on": on, "batch_mode": False}) if on is not None else "not json")

    def test_redo_wakes_are_held_during_the_hold(self):
        self.production(False)
        out = WD.hold_rules([cand(k) for k in REDOS], {})
        for c in out:
            self.assertIn("R-LAUNCH-HOLD", c.get("held", ""), c["key"])
            self.assertIn("goes by itself", c["held"])

    def test_an_unreadable_switch_file_holds_too(self):
        self.production(None)
        self.assertIn("R-LAUNCH-HOLD", WD.hold_rules([cand(REDOS[0])], {})[0].get("held", ""))

    def test_production_on_lets_them_go(self):
        self.production(True)
        self.assertTrue(all("held" not in c for c in WD.hold_rules([cand(k) for k in REDOS], {})))

    def test_others_are_never_held_by_it(self):
        self.production(False)
        extra = [cand("oneoff:review-C2-EC1-RV1-2-test"), cand("oneoff:other-task"), cand("oneoff:review-x-1", bot="analyst"),
                 cand("oneoff:remake-ok-EC5-1", bot="coder"), cand("batch:2026-W49:p1:C2:1", event="reel_job_ready")]
        out = WD.hold_rules([dict(c) for c in extra], {})
        self.assertTrue(all("held" not in c for c in out if c["bot"] != "coder"), out)
        self.assertEqual([c["held"] for c in out if c["bot"] == "coder"], [WD.CODE_TO_CLAUDE])   # codefaults-1203, not the redo rule

    def test_held_item_goes_by_itself_when_the_hold_lifts(self):
        d = {"items": {}}
        cfg = dict(WD.DEFAULT_CONFIG) if hasattr(WD, "DEFAULT_CONFIG") else {"max_attempts": 3}
        self.production(False)
        WD.reconcile(d, WD.hold_rules([cand(REDOS[1])], d["items"]), NOW, cfg)
        it = d["items"][WE.item_id(REDOS[1])]
        self.assertEqual(it["state"], "held")
        self.assertIn("R-LAUNCH-HOLD", it["held_reason"])
        self.production(True)
        WD.reconcile(d, WD.hold_rules([cand(REDOS[1])], d["items"]), NOW + timedelta(minutes=5), cfg)
        self.assertIn(it["state"], ("ready", "queued"))
        self.assertFalse(it.get("held_reason"))


if __name__ == "__main__":
    unittest.main()
