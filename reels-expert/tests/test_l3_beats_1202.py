"""lights3-1202 C-LH24 + bot drill BOT-3: real bot heartbeats. Each bot's light is its last real answer in the wake store
(core/bot_beats), never old grok request ids; "silent" = a delivered (200) wake with no answer in 45 min. The Image Producer of the
Dec 2 drill (woken 00:12 UTC, no answer) shows silent; a stopped bot shows stopped; the live dashboard's bot rows and the tracker's
wake box (part E) read it. Temp folders only.
Run: .venv/bin/python -m unittest tests.test_l3_beats_1202"""
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import bot_beats as BB  # noqa: E402

NOW = datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)


def iso(m):
    return (NOW - timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")


def store():
    items = {
        "c1": {"bot": "chief", "state": "done", "last_ack": {"at": iso(106), "state": "done"}},
        "i1": {"bot": "image_producer", "state": "woken"},
        "i0": {"bot": "image_producer", "state": "done", "last_ack": {"at": iso(4 * 1440), "state": "done"}},
        "p1": {"bot": "producer", "state": "woken"},
        "g1": {"bot": "growth", "state": "woken"},
    }
    wakes = {"w1": {"bot": "chief", "ok": True, "sent_at": iso(108)}, "w2": {"bot": "image_producer", "ok": True, "sent_at": iso(108)},
             "w3": {"bot": "producer", "ok": True, "sent_at": iso(10)}, "w4": {"bot": "growth", "ok": True, "sent_at": iso(300)},
             "w5": {"bot": "publisher", "ok": False, "sent_at": iso(30), "code": 500}}
    bots = {"publisher": {"failing": True, "last_error_code": 500, "last_error_at": iso(30)}}
    return {"items": items, "wakes": wakes, "bots": bots}


STOP = {"growth": {"by": "Vincent", "at": "2026-11-08", "words": "stop the growth bot"}}


class Beats(unittest.TestCase):
    def test_states(self):
        b = BB.beats(store(), STOP, NOW)
        self.assertEqual(b["image_producer"]["state"], "silent")
        self.assertEqual(b["image_producer"]["colour"], "red")
        self.assertEqual(b["chief"]["state"], "answering")
        self.assertEqual(b["producer"]["state"], "waiting")
        self.assertEqual(b["growth"]["state"], "stopped")
        self.assertEqual(b["publisher"]["state"], "not delivered")
        self.assertEqual(b["coder"]["state"], "never woken")
        self.assertEqual(set(b), set(BB.BOTS))

    def test_unreadable_is_never_green(self):
        b = BB.beats(None, {}, NOW)
        self.assertEqual({r["colour"] for r in b.values()}, {"grey"})

    def test_silent_threshold(self):
        s = store()
        s["wakes"]["w2"]["sent_at"] = iso(44)
        self.assertEqual(BB.beats(s, STOP, NOW)["image_producer"]["state"], "waiting")
        s["wakes"]["w2"]["sent_at"] = iso(46)
        self.assertEqual(BB.beats(s, STOP, NOW)["image_producer"]["state"], "silent")


def tmpstate():
    d = Path(tempfile.mkdtemp(prefix="l3beats-"))
    (d / "wake_items.json").write_text(json.dumps(store()))   # times before NOW: the image producer is silent on any later clock
    (d / "push_config.json").write_text(json.dumps({"stopped_bots": STOP}))
    return d


class Readers(unittest.TestCase):
    def test_dashboard_rows_read_beats(self):
        import dash_live as DL
        DL.STATE = tmpstate()
        p = DL.panel_bots({}, {}, [], None, {})
        rows = {r["bot"]: r for r in p["bots"]}
        self.assertEqual(rows["image_producer"]["state"], "silent")
        self.assertEqual(rows["image_producer"]["colour"], "red")
        self.assertEqual(rows["growth"]["state"], "stopped")
        self.assertNotIn("grok", p["note"])
        c, reason, _ = DL._bot_row("chief", p)
        self.assertIn("answered", reason)

    def test_tracker_wake_box_red_on_silent(self):
        spec = importlib.util.spec_from_file_location("st_l3_beats", ROOT / "core" / "system_tracker.py")
        ST = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ST)
        ST.STATE = tmpstate()
        r = ST.CHECKS["wake_system"](ST.Ctx(), {"red_stuck_h": 1000, "yellow_ready_h": 1000})
        self.assertEqual(r["status"], "red", r)
        self.assertIn("Image Producer", r["face"])
        self.assertNotIn("Growth", r["face"].split("·")[0])   # a stopped bot is not called silent


if __name__ == "__main__":
    unittest.main()
