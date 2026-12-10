"""ladsplit-1124 (Vincent Nov 24 "Yes"): Money fit split into First PPV fit, Repeat fit, Money fit (funnel doc Gate 8 + R-FUNNEL marks).
 S1 seven judged gates in order + plumbing; Desire fit's variables are the Stacked page (no face/body/persona there)
 S2 First PPV reads the chat app's per-position first_ppv: passes only at 12%+ once its sample is read, and only after Desire fit
 S3 Repeat (30% of first buyers) only after First PPV passed; Money last
 S4 no chat read -> 'not read', never 0 or a pass
 S5 a change to First PPV variables is frozen while an upper gate is HERE
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import fit_ladder as FL  # noqa: E402

PASS_ALL = {"stage_a": {"state": "done"}, "position": {"state": "done"}, "money": {"state": "todo", "value": "1 of 11 bought"}}
F = {"profile_visits": 250, "link_taps": 80, "stacked_visitors": 600, "subscribers": 80}   # profile 32%, desire 13%


def g(out, k):
    return next(x for x in out["gates"] if x["key"] == k)


class Split(unittest.TestCase):
    def test_order_and_variables(self):
        out = FL.gates(PASS_ALL, F, "")
        self.assertEqual([x["key"] for x in out["gates"]], ["cluster", "pos", "profile", "plumbing", "desire", "first_ppv", "repeat", "money"])
        self.assertNotIn("Persona", g(out, "desire")["variables"])
        self.assertIn("Banner", g(out, "desire")["variables"])
        self.assertIn("Welcome sequence", g(out, "first_ppv")["variables"])

    def test_first_ppv_passes_at_12_when_read(self):
        road = dict(PASS_ALL, first_ppv={"n": 7, "d": 50, "need": 50, "rate": 0.14, "state": "read"})
        out = FL.gates(road, F, "")
        self.assertEqual(g(out, "first_ppv")["state"], "done")
        self.assertEqual(out["here"], "repeat")

    def test_first_ppv_collecting_does_not_pass(self):
        road = dict(PASS_ALL, first_ppv={"n": 3, "d": 22, "need": 50, "state": "collecting"})
        out = FL.gates(road, F, "")
        self.assertEqual(out["here"], "first_ppv")
        self.assertIn("collecting 22/50", g(out, "first_ppv")["sub"])

    def test_under_12_fails(self):
        road = dict(PASS_ALL, first_ppv={"n": 5, "d": 50, "need": 50, "rate": 0.10, "state": "read"})
        self.assertEqual(FL.gates(road, F, "")["here"], "first_ppv")

    def test_repeat_only_after_first_ppv(self):
        road = dict(PASS_ALL, first_ppv={"n": 3, "d": 22, "need": 50, "state": "collecting"},
                    repeat={"n": 1, "d": 1, "need": 1, "rate": 1.0, "state": "read"})
        out = FL.gates(road, F, "")
        self.assertNotEqual(g(out, "repeat")["state"], "done")
        self.assertIn("watch only", g(out, "repeat")["sub"])

    def test_not_read(self):
        out = FL.gates(PASS_ALL, F, "")
        self.assertEqual(g(out, "first_ppv")["value"], "not read")
        self.assertEqual(out["here"], "first_ppv")

    def test_frozen_downstream(self):
        road = {"stage_a": {"state": "done"}, "position": {"state": "active"}, "money": {"state": "todo"}}
        out = FL.gates(road, F, "")
        self.assertEqual(out["here"], "pos")
        self.assertFalse(FL.allowed(out, "first_ppv")[0])
        self.assertFalse(FL.allowed(out, "repeat")[0])


if __name__ == "__main__":
    unittest.main()
