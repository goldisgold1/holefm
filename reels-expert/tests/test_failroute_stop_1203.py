"""failroute-1203 part 1: a bot on Vincent's stop list (state/push_config.json stopped_bots) gets no wake on ANY path.

Measured Dec 3: Growth (stopped Nov 8) was woken 8 times in 7 days, last 2026-12-02 00:37 UTC. Before lights3-1202 BOT-6 the dispatcher
never read the stop list; BOT-6 holds only the detector candidates, so items set back to "ready" after reconcile (the ctrlfix re-wakes
of an unanswered or acked item) and the 07:00 ICT safety sweep still reached a stopped bot. The gate now sits where the wakes are
built (plan_wakes, sweep_wakes). Temp data only; no file is read or written.
Run: .venv/bin/python -m unittest tests.test_failroute_stop_1203"""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 12, 3, 0, 30, tzinfo=timezone.utc)          # 07:30 ICT: inside the safety-sweep hour
STOP = {"growth": {"by": "Vincent", "at": "2026-11-08", "words": "stop growth"}}
EP = {b: {"url": "https://example.invalid/hook", "key": "x", "enabled": True} for b in WD.BOTS}


def cfg():
    c = json.loads(json.dumps(WD.DEFAULTS))
    c["pace_bots"] = []
    return c


def item(iid, bot, state, **kw):
    return {"id": iid, "key": f"k:{iid}", "bot": bot, "event": "oneoff_task", "state": state, "attempts": 1, **kw}


def store(*items):
    return {"items": {i["id"]: i for i in items}, "bots": {b: {} for b in WD.BOTS}}


class StoppedBotNeverWoken(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(WD, "stopped_bots", lambda: dict(STOP))
        p.start()
        self.addCleanup(p.stop)

    def sent_bots(self, d):
        send, _notes = WD.plan_wakes(d, cfg(), NOW, EP, (True, "on"))
        return [w["bot"] for w in send]

    def test_a_ready_item_of_a_stopped_bot_is_not_sent(self):
        old = WD._iso(NOW - timedelta(hours=2))
        d = store(item("g1", "growth", "ready", ready_since=old, urgent=True),
                  item("a1", "analyst", "ready", ready_since=old, urgent=True))
        bots = self.sent_bots(d)
        self.assertIn("analyst", bots)          # the other bots still go
        self.assertNotIn("growth", bots)
        self.assertIn("stopped", d["bots"]["growth"]["would"]["why"])

    def test_the_noanswer_rewake_path_never_reaches_a_stopped_bot(self):
        woke = WD._iso(NOW - timedelta(hours=30))
        d = store(item("g2", "growth", "woken", woken_at=woke), item("a2", "analyst", "woken", woken_at=woke))
        WD._ctrlfix_rearm(d, NOW)               # the path that let Growth through after BOT-6: woken, no answer -> ready
        self.assertEqual(d["items"]["g2"]["state"], "ready")
        d["items"]["g2"]["urgent"] = d["items"]["a2"]["urgent"] = True
        bots = self.sent_bots(d)
        self.assertIn("analyst", bots)
        self.assertNotIn("growth", bots)

    def test_the_safety_sweep_skips_a_stopped_bot(self):
        woke = WD._iso(NOW - timedelta(hours=30))
        d = store(item("g3", "growth", "woken", woken_at=woke), item("a3", "analyst", "woken", woken_at=woke))
        d["sweep_day"] = None
        out = WD.sweep_wakes(d, cfg(), NOW, EP, (True, "on"), ["growth_funnel_check"])   # even when its detector errored
        bots = [w["bot"] for w in out]
        self.assertIn("analyst", bots)
        self.assertNotIn("growth", bots)

    def test_a_bot_off_the_list_is_woken_as_before(self):
        old = WD._iso(NOW - timedelta(hours=2))
        with mock.patch.object(WD, "stopped_bots", lambda: {}):
            d = store(item("g4", "growth", "ready", ready_since=old, urgent=True))
            self.assertIn("growth", self.sent_bots(d))

    def test_an_unreadable_stop_list_stops_no_one(self):
        old = WD._iso(NOW - timedelta(hours=2))

        def boom():
            raise OSError("unreadable")
        with mock.patch.object(WD, "stopped_bots", boom):
            d = store(item("a5", "analyst", "ready", ready_since=old, urgent=True))
            self.assertIn("analyst", self.sent_bots(d))


if __name__ == "__main__":
    unittest.main()
