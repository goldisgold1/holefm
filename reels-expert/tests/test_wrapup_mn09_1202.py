"""wrapup-1202 C-MN09: the station quotas have one home each. The per-account Reel limits (made / posted) come from core/steer.LIMITS
(R-PACE / R-POST-CAP = 4, Nov 29), never the Business Map's own copy (6, Nov 18, drifted); every other station quota stays the map's."""
import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import business_map as BM  # noqa: E402
import steer as ST  # noqa: E402


class OneHome(unittest.TestCase):
    def setUp(self):
        self.bm = copy.deepcopy(BM.DEFAULT)   # the map as written Nov 18: 6 a day per account

    def test_reel_limits_come_from_steer(self):
        for st in ("made", "posted"):
            q = BM.quota(self.bm, "M1", st)
            self.assertEqual(q["per_account_day"], ST.LIMITS["prod_reels_per_account_day"], st)
            self.assertEqual(q["trials_per_account_day"], ST.LIMITS["trial_reels_per_account_day"], st)
        self.assertEqual(BM.quota(self.bm, "M1", "posted")["per_account_day"], 6)   # picker-1202: Vincent Dec 2, 6 normal

    def test_a_change_in_the_one_home_reaches_the_page(self):
        with mock.patch.dict(ST.LIMITS, {"prod_reels_per_account_day": 5}):
            self.assertEqual(BM.quota(self.bm, "M1", "posted")["per_account_day"], 5)

    def test_other_quotas_stay_the_maps(self):
        self.assertEqual(BM.quota(self.bm, "M1", "views"), {"per_reel": 1167})
        self.assertEqual(BM.quota(self.bm, "M1", "review"), {"decide_within_h": 24})
        self.assertEqual(BM.quota(self.bm, "M1", "pvr"), {"rate_pct": 2.5})
        self.assertEqual(BM.quota(self.bm, "M1", "sources"), {"stock_weeks": 2, "per_cluster": 14})

    def test_steer_unreadable_keeps_the_maps_number(self):
        with mock.patch.dict(sys.modules, {"steer": None}):
            self.assertEqual(BM.quota(self.bm, "M1", "posted")["per_account_day"], 6)

    def test_no_station_no_quota(self):
        self.assertEqual(BM.quota(self.bm, "M2", "posted"), {})


if __name__ == "__main__":
    unittest.main()
