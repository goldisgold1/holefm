"""money2-1202 C-MN07: the Morning Report reads NET from the one money store (state/stacked_month.json: R-NET, Stacked, ICT
calendar month and the week range it caches). A week the money store has not read is "not read" (None), never a second home's
number (week_scorecard sums revenue_daily's UTC days). The target stays the goal's (goals_plan net-YYYY-MM). Temp state only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import morning_report as MR  # noqa: E402

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)


def state(ranges):
    d = Path(tempfile.mkdtemp(prefix="mr1202-"))
    (d / "stacked_month.json").write_text(json.dumps({"read_at": (NOW - timedelta(minutes=20)).isoformat(), "read_ict": "x",
                                                      "months": {"2026-12": {"net": 45.0}}, "ranges": ranges}))
    (d / "week_scorecard.json").write_text(json.dumps({"outputs": [{"key": "net", "value": 999.0}]}))
    (d / "goals_plan.json").write_text(json.dumps({"goals": [{"id": "net-2026-12", "target": 7000}]}))
    return d


class OneMoneyStore(unittest.TestCase):
    def net(self, ranges):
        with mock.patch.object(MR, "STATE", state(ranges)):
            return MR._net(NOW)

    def test_month_and_target(self):
        n = self.net({})
        self.assertEqual(45.0, n["month"])
        self.assertEqual(7000.0, n["target_month"])

    def test_a_week_the_money_store_has_not_read_is_not_read(self):
        n = self.net({})
        self.assertIsNone(n["week"], "never the week_scorecard UTC-day sum")

    def test_the_cached_week_range_is_used(self):
        wk = MR._week(NOW)
        key = f"{wk['start'].astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}|{wk['end'].astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        self.assertEqual(12.5, self.net({key: {"net": 12.5, "t": 0}})["week"])


if __name__ == "__main__":
    unittest.main()
