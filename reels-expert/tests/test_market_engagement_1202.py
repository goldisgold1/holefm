"""sourcing2-1202 C-SL13: market proof carries engagement intensity (likes + comments per view, median of the group's Reels, with the
count it rests on). It weighs no pick until it is shown to predict our own results (decision A30's bar: 10 tests). Stubs only."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
os.environ.setdefault("MARKET_SPACE_STATE_DIR", tempfile.mkdtemp(prefix="eng-"))
import market_scores as SC  # noqa: E402

SC.OUR_PROOF_HOOK = lambda gid: None


class Engagement(unittest.TestCase):
    def test_median_likes_and_comments_per_view_with_its_count(self):
        reels = {"a": {"views": 1000, "likes": 90, "comments": 10}, "b": {"views": 2000, "likes": 30, "comments": 10},
                 "c": {"views": 500, "likes": 40, "comments": 10}, "d": {"views": 0, "likes": 5, "comments": 1}, "e": {"views": 300}}
        s = SC.score(list(reels), reels, 10, 0.0, "g1")
        self.assertEqual(s["engagement"], 0.1)        # per-Reel 0.10, 0.02, 0.10 -> median 0.10
        self.assertEqual(s["engagement_n"], 3)        # no views or no counts = not measured, never 0

    def test_missing_counts_are_missing(self):
        s = SC.score(["x"], {"x": {"views": 100}}, 10, 0.0, "g1")
        self.assertIsNone(s["engagement"])
        self.assertEqual(s["engagement_n"], 0)


if __name__ == "__main__":
    unittest.main()
