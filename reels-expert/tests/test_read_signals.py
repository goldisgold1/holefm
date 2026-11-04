"""Creative signals on a Test read and the owner's skip-based retention rule (2026-10-19)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import iterative_ofm as IO  # noqa: E402
import reel_schedule as RS  # noqa: E402


class CreativeSignals(unittest.TestCase):
    def test_per_thousand_keeps_raw_counts(self):
        rows = [{"reach": 1000, "shares": 4, "saves": 12, "replays": 30, "non_follower_reach": 700},
                {"reach": 3000, "shares": 20, "saves": 20},
                {"reach": None, "shares": 9}]
        s = RS.creative_signals(rows)
        self.assertEqual(s["sends_per_1000"]["numerator"], 24)
        self.assertEqual(s["sends_per_1000"]["denominator"], 4000)
        self.assertEqual(s["sends_per_1000"]["value"], 6.0)
        self.assertTrue(s["sends_per_1000"]["meets"])
        self.assertEqual(s["saves_per_1000"]["value"], 8.0)
        self.assertFalse(s["saves_per_1000"]["meets"])
        self.assertEqual(s["replays_per_1000"]["value"], 30.0)
        self.assertIsNone(s["replays_per_1000"]["meets"])
        self.assertEqual(s["non_follower_share_pct"]["value"], 70.0)
        self.assertTrue(s["non_follower_share_pct"]["meets"])

    def test_missing_counts_are_not_zero(self):
        s = RS.creative_signals([{"reach": 500}])
        self.assertIsNone(s["sends_per_1000"]["value"])
        self.assertEqual(s["sends_per_1000"]["reels"], 0)

    def test_zernio_replays_are_read(self):
        row = RS.zernio_row({"id": "p1", "metrics": {"reach": 100, "views": 150, "replays": 7}})
        self.assertEqual(row["replays"], 7)

    def test_three_second_watch_is_not_typed_any_more(self):
        self.assertNotIn("three_second_watch_pct", RS.LATER_FIELDS["manual"])


class SkipBasedRetention(unittest.TestCase):
    def test_typed_watch_wins(self):
        self.assertEqual(IO._watch_from_skip(55.0, 30.0), (55.0, "typed"))

    def test_derived_from_skip(self):
        self.assertEqual(IO._watch_from_skip(None, 35.0), (65.0, "derived_from_skip"))

    def test_nothing_to_derive(self):
        self.assertEqual(IO._watch_from_skip(None, None), (None, None))
        self.assertEqual(IO._watch_from_skip(None, 140.0), (None, None))


if __name__ == "__main__":
    unittest.main()
