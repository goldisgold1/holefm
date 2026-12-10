"""moneywin-1123: a model's first (adopted) position counts all her fans in money fit; a later version counts from its go-live day."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import chat_loop_view as CLV  # noqa: E402

LINE = {"set": False, "window_days": 30, "fans_min": 50}
SUM = {"fanRows": [{"arrived": "2026-10-05", "u30": 200}, {"arrived": "2026-10-20", "u30": 50}, {"arrived": "2026-11-16", "u30": 125}]}
NOW = datetime(2026, 11, 23, tzinfo=timezone.utc)


class Window(unittest.TestCase):
    def test_first_position_counts_all_fans(self):
        out = CLV.money_fit(SUM, {"pos": "POS-01", "live_at": "2026-11-15", "first": True}, LINE, NOW)
        self.assertEqual(out["so_far"]["fans"], 3)
        self.assertEqual(out["so_far"]["usd"], 375)
        self.assertIn("first position", out["since"])

    def test_later_version_counts_from_go_live(self):
        out = CLV.money_fit(SUM, {"pos": "POS-02", "live_at": "2026-11-15"}, LINE, NOW)
        self.assertEqual((out["so_far"]["fans"], out["so_far"]["usd"]), (1, 125))


if __name__ == "__main__":
    unittest.main()
