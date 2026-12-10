"""ap1129 BACKLOG 1: the old remix lane (core/winners.py, Nov 6 build b15) is retired. Vincent dropped "remix" as a
category (a remix is winner milking, core/winner_milk.py). The hourly Autopilot must get no REMIX_WINNER to-do; the
winners list itself (history, read by review_queue) still writes."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import winners as WN  # noqa: E402

FAKE = [{"profile_id": "p1", "url": "u", "views": 9000, "account_median": 100, "x_median": 90.0, "published_at": "x",
         "ec_id": "EC1", "rv_id": "EC1-RV1", "test_id": "camp_1", "finished_remixes": 0, "needs_remix": True}]


class RetiredLane(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.p = [mock.patch.object(WN, "STATE", d), mock.patch.object(WN, "OUT", d / "winners.json"),
                  mock.patch.object(WN, "find", lambda now=None: [dict(x) for x in FAKE])]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.tmp.cleanup()

    def test_no_remix_todo_while_retired(self):
        self.assertEqual(WN.bot_tasks(), [])

    def test_result_is_a_list_callers_can_extend(self):
        out = []
        out += WN.bot_tasks()
        self.assertIsInstance(out, list)

    def test_winners_file_still_written_and_says_retired(self):
        WN.bot_tasks()
        d = json.loads(WN.OUT.read_text(encoding="utf-8"))
        self.assertEqual(len(d["winners"]), 1)
        self.assertIn("retired", d.get("lane", ""))

    def test_switch_back_on_gives_the_old_todo(self):     # healthy case: rollback path still works
        with mock.patch.object(WN, "REMIX_LANE_ON", True):
            t = WN.bot_tasks()
        self.assertEqual([x["code"] for x in t], ["REMIX_WINNER"])


if __name__ == "__main__":
    unittest.main()
