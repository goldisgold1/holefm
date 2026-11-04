"""Insights reader (core/insights_reader.py): account US share from Zernio demographics, not-measurable below Instagram's floor."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import insights_reader as IR  # noqa: E402


class UsShare(unittest.TestCase):
    def test_map_answer(self):
        r = IR.us_share("z1", lambda args: {"data": {"country": {"US": 60, "CA": 20, "GB": 20}}})
        self.assertEqual(60.0, r["us_pct_est"])
        self.assertEqual("account_engaged_audience_7d", r["basis"])

    def test_rows_answer(self):
        r = IR.us_share("z1", lambda args: {"results": [{"dimension_value": "US", "value": 30}, {"dimension_value": "BR", "value": 70}]})
        self.assertEqual(30.0, r["us_pct_est"])

    def test_not_enough_users_is_not_zero(self):
        def boom(args):
            raise RuntimeError("400 Not enough users")
        r = IR.us_share("z1", boom)
        self.assertIsNone(r["us_pct_est"])
        self.assertEqual("not_measurable", r["basis"])


if __name__ == "__main__":
    unittest.main()
