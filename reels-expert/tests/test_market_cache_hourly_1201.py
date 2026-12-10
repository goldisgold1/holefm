"""fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 5: "ok"): the Market page data (reels-market-cache.timer) is rebuilt hourly, not every
15 minutes (measured: about 4.5 CPU hours a day). The live map's timer check must expect an hourly run, else the map node shows late
for most of every hour.
 H1 a market cache run 50 minutes ago is on time
 H2 silent past twice the hour (+3 min) is late, as for every other timer
Usage: .venv/bin/python -m unittest tests.test_market_cache_hourly_1201"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import livemap_feed as LF  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
U = "reels-market-cache"


def state(minutes_ago):
    return LF.timer_state(NOW, {U: {"last": NOW - timedelta(minutes=minutes_ago), "ok": True}}, [U])[0]


class Hourly(unittest.TestCase):
    def test_h1_fifty_minutes_is_on_time(self):
        self.assertEqual(state(50), "ok")

    def test_h2_past_two_hours_is_late(self):
        self.assertEqual(state(130), "late")


if __name__ == "__main__":
    unittest.main()
