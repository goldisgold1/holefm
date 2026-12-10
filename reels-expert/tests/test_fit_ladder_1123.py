"""fitladder-1123 (Vincent Nov 23: "Ok i approve" the PMF fit ladder mockup v1; "build a-d and implement all now"):
5 gates top-down (cluster, POS, profile, desire, money) + a plumbing row that never judges her. HERE = the first gate not
passed; only HERE (and upstream) may be changed; downstream is measured but frozen; a broken-link restore is always allowed
(R-CHANGE-GATE a). Each gate passes only on its mark AND its sample (funnel_period KPI_SPECS), and only after every gate above."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import fit_ladder as FL  # noqa: E402


def road(stage_a="done", position="active", money="todo", pos_val="0 of 2 reads", money_val="3 fans · $125 · 1 bought"):
    return {"stage_a": {"state": stage_a, "value": "passed", "sub": "C2 in Production"},
            "position": {"state": position, "value": pos_val, "sub": "0 at 2.5%+"},
            "money": {"state": money, "value": money_val, "sub": "0/50 fans past their 30 days"}}


LIVE = {"views": 10629, "reach": 5795, "profile_visits": 69, "link_taps": 22, "bridge_visits": 10, "bridge_clicks": 8,
        "stacked_visitors": 8, "subscribers": 0}


def g(out, k):
    return next(x for x in out["gates"] if x["key"] == k)


class Ladder(unittest.TestCase):
    def test_scarlett_today_here_is_pos(self):
        out = FL.gates(road(), LIVE, "since POS-01 went live")
        self.assertEqual(out["here"], "pos")
        self.assertEqual([x["state"] for x in out["gates"]], ["done", "here", "locked", "plumbing", "locked", "locked", "locked", "locked"])
        p = g(out, "profile")
        self.assertEqual(p["value"], "32%")
        self.assertIn("22 of 69", p["sub"])
        self.assertIn("watch only", p["sub"])
        self.assertIn("10 of 22", g(out, "plumbing")["value"])
        self.assertIn("outfit wardrobe"," ".join(out["change_now"]))
        self.assertIn("Grid", " ".join(out["frozen"]))

    def test_downstream_never_passes_before_upstream(self):
        strong = dict(LIVE, profile_visits=400, link_taps=200, stacked_visitors=600, subscribers=100)
        out = FL.gates(road(), strong, "")
        self.assertEqual((g(out, "profile")["state"], g(out, "desire")["state"]), ("locked", "locked"))

    def test_profile_needs_its_sample_after_pos(self):
        out = FL.gates(road(position="done"), LIVE, "")     # 69 visits < 200 sample: still HERE, not passed
        self.assertEqual(out["here"], "profile")
        self.assertIn("69 of 200", g(out, "profile")["sub"])
        big = dict(LIVE, profile_visits=250, link_taps=80)  # 32% on 250: passes, desire is next
        out = FL.gates(road(position="done"), big, "")
        self.assertEqual((g(out, "profile")["state"], out["here"]), ("done", "desire"))

    def test_failed_pos_is_here_and_asks(self):
        out = FL.gates(road(position="ask", pos_val="POS-01 failed"), LIVE, "")
        self.assertEqual(out["here"], "pos")
        self.assertIn("failed", g(out, "pos")["value"])

    def test_not_started_before_stage_a(self):
        out = FL.gates(road(stage_a="todo", position="todo"), None, "")
        self.assertIsNone(out["here"])
        self.assertTrue(all(x["state"] in ("locked", "plumbing") for x in out["gates"]))

    def test_unknown_numbers_stay_unknown(self):
        out = FL.gates(road(), None, "funnel not read")
        self.assertEqual(g(out, "profile")["value"], "not measured")   # judge-1203 part 4 (Vincent Dec 3 "ok"): red "not measured"
        self.assertEqual(out["funnel_note"], "funnel not read")


class Lock(unittest.TestCase):
    def test_only_here_and_upstream_may_change(self):
        out = FL.gates(road(), LIVE, "")
        self.assertTrue(FL.allowed(out, "pos")[0])
        self.assertTrue(FL.allowed(out, "cluster")[0])
        ok, why = FL.allowed(out, "profile")
        self.assertFalse(ok)
        self.assertIn("POS fit", why)
        self.assertFalse(FL.allowed(out, "plumbing")[0])
        self.assertFalse(FL.allowed(out, "money")[0])

    def test_broken_link_restore_always_allowed(self):
        out = FL.gates(road(), LIVE, "")
        self.assertTrue(FL.allowed(out, "plumbing", restore=True)[0])

    def test_plumbing_opens_after_profile(self):
        big = dict(LIVE, profile_visits=250, link_taps=80)
        out = FL.gates(road(position="done"), big, "")
        self.assertTrue(FL.allowed(out, "plumbing")[0])
        self.assertTrue(FL.allowed(out, "desire")[0])
        self.assertFalse(FL.allowed(out, "money")[0])

    def test_unknown_gate_refused(self):
        self.assertFalse(FL.allowed(FL.gates(road(), LIVE, ""), "nonsense")[0])


if __name__ == "__main__":
    unittest.main()
