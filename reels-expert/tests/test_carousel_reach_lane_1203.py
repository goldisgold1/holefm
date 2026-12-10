"""storycar-1203 carousels part 2 + 3: the reach lane, judged by reach.
  R1 a reach-lane carousel is read at 7 days: 1.5x the account's earlier carousels' median reach = win, under = lose;
     under 7 days or no read = not measured; the account's first carousel = no baseline (never a fail)
  R2 the weekly plan: 2 slots per account; 3 once a vertical has a win; winners first, then the least-tested verticals
  R3 a vertical read LOSE_AFTER times with no win drops out
  R4 link-tap judging stays with the grid (no reach verdict for grid posts)
Run: python3 -m unittest tests.test_carousel_reach_lane_1203"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import carousel_reach_lane as RL  # noqa: E402

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
V = [{"id": "CC1", "name": "Selfie dumps"}, {"id": "CC2", "name": "Mirror selfies"}, {"id": "CC3", "name": "Photo dumps"},
     {"id": "CC4", "name": "Multi-photo dumps"}]


def post(code, vertical, days_ago, reach, lane="reach", acc="a1"):
    return {"code": code, "account": acc, "lane": lane, "vertical": vertical,
            "posted_at": (NOW - timedelta(days=days_ago)).isoformat(), "reach_7d": reach}


class Reads(unittest.TestCase):
    def test_r1_verdicts(self):
        ps = [post("g1", "CC4", 30, 1000, lane="grid"), post("g2", "CC4", 28, 1200, lane="grid"),
              post("r1", "CC1", 20, 2000), post("r2", "CC2", 15, 900), post("r3", "CC3", 3, 5000), post("r4", "CC3", 10, None)]
        r = RL.results(ps, NOW)["a1"]
        self.assertEqual(r["CC1"]["wins"], 1)                    # 2000 vs median(1000, 1200) = 1100 -> 1.82x
        self.assertEqual(r["CC2"]["losses"], 1)
        self.assertEqual([v["verdict"] for v in r["CC3"]["verdicts"]], ["not measured", "not measured"])
        self.assertNotIn("CC4", r)                                # R4: grid posts get no reach verdict
        first = RL.results([post("r0", "CC1", 20, 50)], NOW)["a1"]["CC1"]["verdicts"][0]
        self.assertEqual(first["verdict"], "no baseline")


class Plan(unittest.TestCase):
    def test_r2_slots_and_winners_first(self):
        p = RL.weekly_plan(["a1", "a2"], V, {}, NOW)
        self.assertEqual([s["vertical"] for s in p["accounts"]["a1"]], ["CC1", "CC2"])
        res = {"a1": {"CC3": {"tests": 1, "wins": 1, "losses": 0}, "CC1": {"tests": 1, "wins": 0, "losses": 1}}}
        a1 = RL.weekly_plan(["a1"], V, res, NOW)["accounts"]["a1"]
        self.assertEqual(len(a1), 3)
        self.assertEqual(a1[0]["vertical"], "CC3")
        self.assertEqual([s["vertical"] for s in a1[1:]], ["CC2", "CC4"])   # never-read verticals before a read one

    def test_r3_dropout(self):
        res = {"a1": {"CC1": {"tests": 3, "wins": 0, "losses": 3}}}
        p = RL.weekly_plan(["a1"], V, res, NOW)
        self.assertNotIn("CC1", [s["vertical"] for s in p["accounts"]["a1"]])
        self.assertIn("CC1", p["dropped"])


if __name__ == "__main__":
    unittest.main()
