"""arrivals-1123 (Vincent Nov 23: "a supply line widget to see if supplies are coming in"): the supply lines carry, for the last 7
New York days, how many source Reels were FOUND (queued_at) and ACCEPTED as usable (accepted_at), from state/source_filter_queue.json."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import chain_view as CV  # noqa: E402

NOW = datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc)   # Mon 10:00 NY


class Arrivals(unittest.TestCase):
    def test_counts_per_day(self):
        items = [
            {"queued_at": "2026-11-23T14:00:00Z", "accepted_at": "2026-11-23T14:30:00Z", "status": "accepted"},
            {"queued_at": "2026-11-22T18:00:00Z", "status": "rejected"},
            {"queued_at": "2026-11-22T19:00:00Z", "accepted_at": "2026-11-22T20:00:00Z", "status": "accepted"},
            {"queued_at": "2026-11-10T19:00:00Z", "accepted_at": "2026-11-10T20:00:00Z", "status": "accepted"},   # too old
        ]
        a = CV.arrivals(items, NOW)
        self.assertEqual(len(a["days"]), 7)
        self.assertEqual(a["days"][-1], "2026-11-23")
        self.assertEqual(a["found"][-1], 1)
        self.assertEqual(a["accepted"][-1], 1)
        self.assertEqual(a["found"][-2], 2)
        self.assertEqual(a["accepted"][-2], 1)
        self.assertEqual(sum(a["found"]), 3)

    def test_empty(self):
        a = CV.arrivals([], NOW)
        self.assertEqual(a["found"], [0] * 7)


if __name__ == "__main__":
    unittest.main()
