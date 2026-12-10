"""org-1203 Strategist parts 1-2: the test picker (one slot per account, Stage A under 3 fortresses, then the first funnel step under
its band top-down) and the persona tests (only with a lane in Production; visits side first: outfit, then hair, up to 3; link taps
only after visits are verified). Pure functions, stub data. Run: .venv/bin/python -m unittest tests.test_test_picker_1203"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import test_picker as TP  # noqa: E402


def card(lane, result, at, acct="A"):
    return {"account": acct, "lane": lane, "result": result, "verdict_at": at}


FORTS = [card("V1", "pass", "2026-11-01"), card("V2", "pass", "2026-11-02"), card("V3", "pass", "2026-11-03")]
GOOD = {"reach": 10000, "profile_visits": 260, "link_taps": 90, "bridge_visits": 150, "bridge_clicks": 140, "stacked_visitors": 600,
        "subscribers": 80}


def acct(values=None, running=None, lanes=("V1",)):
    return {"profile_id": "A", "handle": "@a", "values": dict(GOOD, **(values or {})), "running_test": running,
            "production_lanes": list(lanes)}


class Picker(unittest.TestCase):
    def test_one_slot_per_account(self):
        p = TP.pick(acct(running="camp_9"), FORTS)
        self.assertEqual((p["pick"], p["test"]), ("busy", "camp_9"))
        self.assertIn("new account", p["why"])

    def test_under_three_stable_fortresses_is_stage_a(self):
        cards = FORTS[:2] + [card("V3", "pass", "2026-11-03"), card("V3", "fail", "2026-11-20")]
        self.assertEqual(TP.fortresses(cards, "A"), ["V1", "V2"])
        self.assertEqual(TP.pick(acct(), cards)["pick"], "stage_a")

    def test_top_down_first_step_under_band(self):
        self.assertEqual(TP.pick(acct({"profile_visits": 100}), FORTS)["step"], "visits")          # 1.0% = problem
        p = TP.pick(acct({"link_taps": 30}), FORTS)                                                 # 30/260 = 11.5% < 30%
        self.assertEqual((p["pick"], p["step"]), ("test_step", "link_taps"))
        self.assertEqual(TP.pick(acct({"bridge_clicks": 100}), FORTS)["step"], "bridge")
        self.assertEqual(TP.pick(acct({"subscribers": 20}), FORTS)["step"], "chat")
        self.assertEqual(TP.pick(acct(), FORTS)["pick"], "stage_a_or_milker")

    def test_short_sample_is_read_first_never_a_pass(self):
        p = TP.pick(acct({"reach": 2000}), FORTS)
        self.assertEqual((p["pick"], p["step"]), ("read_first", "visits"))

    def test_watch_band_runs_no_test_and_link_taps_wait(self):
        p = TP.pick(acct({"profile_visits": 170, "link_taps": 1}), FORTS)    # 1.7% = watch
        self.assertEqual((p["pick"], p["step"]), ("watch", "visits"))
        self.assertNotIn("persona", p)


class Persona(unittest.TestCase):
    def test_visits_side_first_outfit_then_hair_up_to_three(self):
        lo = acct({"profile_visits": 100})
        self.assertEqual(TP.pick(lo, FORTS, 0)["persona"]["change"], "outfit")
        self.assertEqual(TP.pick(lo, FORTS, 1)["persona"]["change"], "hair")
        p3 = TP.pick(lo, FORTS, 3)["persona"]
        self.assertIsNone(p3["change"])
        self.assertIn("Vincent decides", p3["next"])

    def test_only_with_a_lane_in_production(self):
        p = TP.pick(acct({"profile_visits": 100}, lanes=()), FORTS, 0)
        self.assertNotIn("persona", p)
        self.assertIn("no lane in Production", p["why"])

    def test_link_taps_side_only_after_visits_verified(self):
        p = TP.pick(acct({"link_taps": 30}), FORTS, 0)
        self.assertEqual(p["persona"]["side"], "link_taps")
        p = TP.pick(acct({"profile_visits": 100, "link_taps": 30}), FORTS, 0)
        self.assertEqual(p["persona"]["side"], "visits")


if __name__ == "__main__":
    unittest.main()
