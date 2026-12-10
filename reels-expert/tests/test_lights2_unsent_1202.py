"""lights2-1202 C-LH07: a wake held on purpose (gold check, launch hold), one already closed, or a COS digest wait under 12 h is not
"never sent (route or cap)"; a ready item stuck with no rule holding it still is. Temp folders only.
Run: .venv/bin/python -m unittest tests.test_lights2_unsent_1202"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
os.environ["DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="unsent-")
spec = importlib.util.spec_from_file_location("dr_unsent", REPO / "core" / "doctor.py")
DR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DR)
NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)


class Unsent(unittest.TestCase):
    def test_pure_rule(self):
        a = {"kind": "waiting to be sent", "age_h": 28}
        self.assertFalse(DR.unsent_fault(a, {"state": "held", "held_reason": "waits: the gold check is under the bar"}, {}))
        self.assertFalse(DR.unsent_fault(a, {"state": "cancelled"}, {}))
        self.assertTrue(DR.unsent_fault(a, {"state": "ready"}, {}))
        self.assertTrue(DR.unsent_fault(a, None, {}), "no item on record stays a fault")
        self.assertFalse(DR.unsent_fault({"age_h": 5}, {"state": "ready"}, {"would": {"why": "digest"}}))
        self.assertTrue(DR.unsent_fault({"age_h": 20}, {"state": "ready"}, {"would": {"why": "digest"}}))

    def test_collect_drops_held_keeps_stuck(self):
        live = Path(tempfile.mkdtemp(prefix="unsent-live-"))
        (live / "stuck_watch.json").write_text(json.dumps({"asks": [
            {"bot": "market", "key": "market:card:1", "kind": "waiting to be sent", "age_h": 30},
            {"bot": "producer", "key": "make:2", "kind": "waiting to be sent", "age_h": 9}]}))
        (live / "wake_items.json").write_text(json.dumps({"bots": {}, "items": {
            "1": {"key": "market:card:1", "bot": "market", "state": "held", "held_reason": "waits: the gold check"},
            "2": {"key": "make:2", "bot": "producer", "state": "ready"}}}))
        saved, DR.LIVE = DR.LIVE, live
        saved_q, DR.QUEUE_URI = DR.QUEUE_URI, "file:" + str(live / "none.sqlite") + "?mode=ro"
        try:
            items = DR.collect(NOW)
        finally:
            DR.LIVE, DR.QUEUE_URI = saved, saved_q
        self.assertEqual([(i["bot"], i["text"]) for i in items], [("producer", "waiting to be sent")])


if __name__ == "__main__":
    unittest.main()
