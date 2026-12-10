"""wrapup-1202 C-MN09 (Z-Z feed): the review station's "decide within N h" comes from the Business Map, not a literal."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import business_map as BM  # noqa: E402
import game_events as GE  # noqa: E402


class ReviewHours(unittest.TestCase):
    def line(self, hrs):
        bm = copy.deepcopy(BM.DEFAULT)
        bm["businesses"]["M1"]["stations"]["review"]["quota"]["decide_within_h"] = hrs
        rows = GE.build_line(bm, "M1", supply=None, causes=[], review_waiting=3, posted_today=None, accounts_working=None, readings={})
        return next(r for r in rows if r["id"] == "review")

    def test_hours_follow_the_map(self):
        self.assertIn("decide within 12 h", self.line(12)["sub"])
        self.assertIn("decide within 24 h", self.line(24)["sub"])


if __name__ == "__main__":
    unittest.main()
