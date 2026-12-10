import json, sys, tempfile, unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, "/home/admin/reels-expert/core")
import war_map as WM
import week_targets as WT


class TestWarMapFiveRocks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_file = WM.FILE
        self.orig_lock = WM.LOCK
        self.orig_memo = dict(WM._MEMO)
        WM.FILE = Path(self.tmp.name) / "war_map.json"
        WM.LOCK = Path(self.tmp.name) / "war_map.lock"
        WM.FILE.write_text(json.dumps({"v": 1, "weeks": {}}), encoding="utf-8")
        WM._MEMO["data"] = None
        WM._MEMO["mt"] = None
        self.today = date(2026, 12, 4)
        self.week = "2026-11-30"

    def tearDown(self):
        WM.FILE = self.orig_file
        WM.LOCK = self.orig_lock
        WM._MEMO.update(self.orig_memo)
        self.tmp.cleanup()

    def test_five_rocks_and_youtube_okr(self):
        self.assertEqual(WT.MAX_TARGETS, 5)
        okrs = WT.okr_titles(date(2026, 11, 30))
        self.assertIn("YouTube Business Launch", okrs)
        targets = [
            {"text": f"Rock {i+1}", "owner": "Vincent", "okr": "YouTube Business Launch", "kpi": "manual"}
            for i in range(5)
        ]
        res = WT.save("Vincent", {"op": "targets", "week": self.week, "targets": targets}, today=self.today)
        self.assertEqual(res["targets"], 5)
        v = WT.view("Vincent", today=self.today)
        self.assertEqual(len(v["targets"]), 5)
        self.assertEqual(v["max_targets"], 5)
        self.assertFalse(v["targets"][0]["done"])

    def test_oneoff_rock_tick_and_person_tasks(self):
        WT.save("Vincent", {"op": "add_target", "week": self.week, "text": "Send Stacked webhook secret", "owner": "Vincent"}, today=self.today)
        WT.save("Vincent", {"op": "add_target", "week": self.week, "text": "Launch YouTube Business", "owner": "Vincent", "okr": "YouTube Business Launch"}, today=self.today)
        # One-off rock with 0 subtasks appears in person_tasks for YOUR 3 TODAY
        pts = WT.person_tasks("Vincent", self.today.isoformat())
        self.assertTrue(any(p["text"] == "Send Stacked webhook secret" for p in pts), pts)
        # 1-click tick_target completes it cleanly
        WT.save("Vincent", {"op": "tick_target", "week": self.week, "i": 0, "done": True}, today=self.today)
        v = WT.view("Vincent", today=self.today)
        self.assertTrue(v["targets"][0]["done"])
        pts2 = WT.person_tasks("Vincent", self.today.isoformat())
        self.assertFalse(any(p["text"] == "Send Stacked webhook secret" for p in pts2), pts2)
        # Remove rock re-indexes cleanly
        WT.save("Vincent", {"op": "remove_target", "week": self.week, "i": 0}, today=self.today)
        v2 = WT.view("Vincent", today=self.today)
        self.assertEqual(len(v2["targets"]), 1)
        self.assertEqual(v2["targets"][0]["text"], "Launch YouTube Business")


if __name__ == "__main__":
    unittest.main()
