"""money2-1202 C-MN06: NET per model for PAST calendar months (not only the current one). Same rule as the current month and
unit_money: a model's NET = the NET credited to HER accounts (state/stacked_net.json by_month, ICT calendar month, R-NET).
Stub context and a temp stacked_net file only."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import goal_models as GM  # noqa: E402

ICT = ZoneInfo("Asia/Bangkok")
MS = [{"id": "m1", "name": "Scarlett", "launched": True, "accounts": [{"id": "a1"}, {"id": "a2"}]}]


class Ctx:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=ICT)

    def model_net(self, model_id):
        return 99.0


def sn_file(by_month, at="2026-12-10T04:00:00Z"):
    p = Path(tempfile.mkdtemp(prefix="gm1202-")) / "stacked_net.json"
    p.write_text(json.dumps({"at": at, "by_month": by_month}))
    return p


class PastMonths(unittest.TestCase):
    def val(self, s, e, by_month, at="2026-12-10T04:00:00Z"):
        with mock.patch.object(GM, "SN_PATH", sn_file(by_month, at)):
            return GM.value(Ctx(), "net", s, e, "m1", MS)

    def test_a_past_month_is_her_accounts_net_that_month(self):
        v, note = self.val(datetime(2026, 11, 1, tzinfo=ICT), datetime(2026, 12, 1, tzinfo=ICT),
                           {"2026-11": {"by_account": {"a1": 100.0, "a2": 20.5, "other": 5.0}}})
        self.assertEqual(120.5, v)
        self.assertIn("her accounts", note)

    def test_a_past_month_the_read_covers_with_no_sale_is_zero(self):
        v, _ = self.val(datetime(2026, 10, 1, tzinfo=ICT), datetime(2026, 11, 1, tzinfo=ICT),
                        {"2026-09": {"by_account": {"a1": 1.0}}, "2026-11": {"by_account": {"a1": 3.0}}})
        self.assertEqual(0.0, v)

    def test_a_month_the_read_never_reached_is_unknown(self):
        v, note = self.val(datetime(2026, 11, 1, tzinfo=ICT), datetime(2026, 12, 1, tzinfo=ICT), {}, at=None)
        self.assertIsNone(v)
        self.assertIn("not read", note)

    def test_the_current_month_still_reads_the_hourly_number(self):
        v, _ = self.val(datetime(2026, 12, 1, tzinfo=ICT), datetime(2027, 1, 1, tzinfo=ICT), {})
        self.assertEqual(99.0, v)

    def test_a_part_of_a_past_month_is_not_split(self):
        v, note = self.val(datetime(2026, 11, 5, tzinfo=ICT), datetime(2026, 11, 12, tzinfo=ICT),
                           {"2026-11": {"by_account": {"a1": 100.0}}})
        self.assertIsNone(v)
        self.assertIn("whole", note)


if __name__ == "__main__":
    unittest.main()
