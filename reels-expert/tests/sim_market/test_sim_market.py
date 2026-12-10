"""Self-checks for the market simulator (script-style unittest; no live state is written).

  cd tests/sim_market && ../../.venv/bin/python -m unittest test_sim_market -v
needs market_data.json (collect.py) at MKT_DATA or /tmp/mkt_sim/market_data.json.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E      # noqa: E402
import policy as P      # noqa: E402
import portfolio as PF  # noqa: E402
import world as W       # noqa: E402

DATA = os.environ.get("MKT_DATA", "/tmp/mkt_sim/market_data.json")
MK = W.load_market(DATA)


class RealRules(unittest.TestCase):
    def test_real_lines_parsed_from_rule_words(self):
        self.assertEqual((P.US_LINES["low"], P.US_LINES["excellent"]), (30.0, 40.0))
        self.assertEqual((P.KPI_CFG["min_views"], P.KPI_CFG["hold_visits"], P.KPI_CFG["clear_miss_share"]), (3000, 300, 0.5))
        self.assertEqual((P.PROFILE_LINE, P.PROFILE_NEED), (0.30, 200))

    def test_kpi_guide_holds_any_sub(self):
        # the real rule: a clear miss with any sub coming in holds (never fails)
        r = P.kpi("fail", 0.005, 0.025, 1000, True, False, 50000, P.kpi_cfg())
        self.assertIsNone(r["verdict"])
        r = P.kpi("fail", 0.005, 0.025, 1000, False, False, 50000, P.kpi_cfg())
        self.assertEqual(r["verdict"], "fail")

    def test_kpi_guide_pass_before_min_views(self):
        # the real rule: a step pass stays a pass even under 3,000 views
        self.assertEqual(P.kpi("pass", 0.03, 0.025, 5, True, False, 400, P.kpi_cfg())["verdict"], "pass")


class CanShowFailure(unittest.TestCase):
    def test_no_viable_model_never_reaches_the_goal(self):
        a = W.assume("base", pvr_today=0.0002, appeal_sd=0.0, look_sd=0.0, base_views=146.5)
        for s in range(15):
            p = PF.Portfolio(s, MK, a, E.Cfg(), horizon_days=364).run()
            self.assertNotIn(200000, p.reached)
            self.assertLess(max(r["net"] for r in p.month_res), 5000)

    def test_viable_world_can_be_found(self):
        a = W.assume("base", base_views=3194)
        found = sum(1 for s in range(40) if E.run_pmf(s, MK, a, E.Cfg(), viable=True)["fit_day"] is not None)
        self.assertGreater(found, 5)


class MonthOneSanity(unittest.TestCase):
    def test_month_one_looks_like_november(self):
        a = W.assume("base")
        p = [PF.Portfolio(s, MK, a, E.Cfg(), constrained=True, horizon_days=35).run().month_res[0] for s in range(30)]
        reels = float(np.median([r["reels_day"] * 30 for r in p]))
        self.assertTrue(15 <= reels <= 70, reels)      # measured: 36 published in the last 30 days


if __name__ == "__main__":
    unittest.main()
