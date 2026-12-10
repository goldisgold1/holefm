"""judge-1203 part 4 (Vincent Dec 3 "ok"): the PMF ladder is a scoreboard. A missing read shows red "not measured"; the money guard
fails closed; the ladder decides nothing (no asks from a failed position or money line; the Strategist acts through the verdict cards).
Pure / stubbed. Run: .venv/bin/python -m unittest tests.test_ladder_scoreboard_1203"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import fit_ladder as FL  # noqa: E402
import persona_reads as PR  # noqa: E402
import pmf_ladder as PL  # noqa: E402
from tests import test_pmf_ladder_1121 as T  # noqa: E402


def build(**kw):
    return T.Ladder.build(None, **kw)


class Missing(unittest.TestCase):
    def test_fit_gate_without_numbers_is_red_not_measured(self):
        road = {"stage_a": {"state": "done"}, "position": {"state": "done"}}
        out = FL.gates(road, None, "funnel not read")
        g = next(x for x in out["gates"] if x["key"] == "profile")
        self.assertEqual(("not measured", False, "red"), (g["value"], g["measured"], g.get("tone")))

    def test_money_after_the_views_verdict_without_a_read_is_red(self):
        fl = dict(T.FLIGHT, positioning=[dict(T.FLIGHT["positioning"][0], status="passed")])
        s = T.step(build(flight=fl)["M1"], "money")
        self.assertEqual(("warn", "not measured"), (s["state"], s["value"]))

    def test_mature_production_with_no_visits_read_is_red(self):
        fl = dict(T.FLIGHT, production=[dict(T.FLIGHT["production"][0], cluster="V-1", pvr=None)])
        s = T.step(build(flight=fl)["M1"], "production")
        self.assertEqual("warn", s["state"])
        self.assertIn("not measured", s["sub"])


class DecidesNothing(unittest.TestCase):
    def test_failed_position_asks_nobody_and_names_the_strategist(self):
        fl = dict(T.FLIGHT, positioning=[dict(T.FLIGHT["positioning"][0], status="failed")])
        lad = build(flight=fl)["M1"]
        self.assertIsNone(lad["ask"])
        s = T.step(lad, "position")
        self.assertEqual("warn", s["state"])
        self.assertIsNone(s["ask"])
        self.assertIn("Strategist", s["sub"])

    def test_money_fail_asks_nobody(self):
        fl = dict(T.FLIGHT, positioning=[dict(T.FLIGHT["positioning"][0], status="passed")])
        mf = {"M1": {"pos": "POS-01", "verdict": "fail", "matured": 60, "first_ppv": {"n": 2, "d": 60}, "text": "POS-01 missed"}}
        lad = build(flight=fl, money=mf)["M1"]
        self.assertIsNone(lad["ask"])
        self.assertEqual("warn", T.step(lad, "money")["state"])

    def test_persona_signal_is_the_strategists_and_decides_nothing(self):
        a = PL.persona_ask("M1", {"here": "pos"}, "ask", None, False)
        self.assertEqual(("strategist", False), (a["owner"], a["decides"]))


class GuardFailsClosed(unittest.TestCase):
    def test_unreadable_money_protects(self):
        import money_views as MV
        models = {"models": {"M1": {"id": "M1", "offer_source": "business_state", "goal_month_usd": 5000}}}
        with mock.patch.object(MV, "_net_month", side_effect=RuntimeError("down")), \
                mock.patch.object(PL, "_money", side_effect=RuntimeError("down")):
            g = PR.live_money_guard("M1", models)
        self.assertTrue(g["protected"])
        self.assertIn("fails closed", g["why"])

    def test_readable_money_off_path_is_not_protected(self):
        import money_views as MV
        models = {"models": {"M1": {"id": "M1", "offer_source": "business_state", "goal_month_usd": 5000}}}
        with mock.patch.object(MV, "_net_month", lambda now: {"net": 0}), mock.patch.object(PL, "_money", lambda fl: {}), \
                mock.patch.object(PL, "_flight", lambda who: {}):
            g = PR.live_money_guard("M1", models)
        self.assertFalse(g["protected"])

    def test_ladder_guard_store_unreadable_holds(self):
        seen = []
        with mock.patch.object(PR, "load_store", side_effect=OSError("gone")), \
                mock.patch.object(PL, "persona_ask", lambda *a, **k: seen.append(k.get("guard")) or None):
            build()
        self.assertTrue(seen and seen[0] and seen[0]["protected"], seen)


if __name__ == "__main__":
    unittest.main()
