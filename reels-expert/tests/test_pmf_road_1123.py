"""pmfroad-1123 (Vincent Nov 23: "why is stage A showing 1 posted? ... 1 yes 1 no is weird"): the PMF road is the REEL road.
Carousel tests (CC*) never stand in for Stage A or Production; a model with a cluster in Production has passed Stage A (green);
Views fit counts what the positioning read counts (not a recount of every cluster) and names each cluster."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import pmf_ladder as P  # noqa: E402

M = {"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state"}
POS = {"model": "Scarlett", "pos": "POS-01", "status": "testing", "rule": {"clusters": 2, "pvr": 2.5},
       "plain": "testing: PVR read on 0 passing cluster(s) (0 at 2.5%+, 0 under); needs 2 either way",
       "clusters": [{"id": "C1", "pvr": 3.28, "attention": True}, {"id": "C2", "pvr": 0.13, "attention": True}, {"id": "C5", "pvr": None}]}


def flight(sa, pr):
    return {"accounts": {"rows": []}, "stage_a": sa, "production": pr, "positioning": [POS]}


def step(out, key):
    return next(s for s in out["steps"] if s["key"] == key)


class Road(unittest.TestCase):
    def test_carousel_stage_a_is_not_the_reel_stage_a(self):
        out = P.ladder(M, {}, flight([{"model": "M1", "cluster": "CC4", "posted": 1, "total": 6, "stuck": True}],
                                     [{"model": "M1", "cluster": "C2", "mature": 3, "mature_total": 9, "pvr": 1.2}]), [], {}, "Vincent")
        sa = step(out, "stage_a")
        self.assertEqual(sa["state"], "done", sa)
        self.assertNotIn("CC4", sa["value"] + sa["sub"])
        self.assertFalse(any("CC4" in w for w in out["in_the_way"]))

    def test_carousel_production_row_ignored(self):
        out = P.ladder(M, {}, flight([], [{"model": "M1", "cluster": "CC4", "mature": 3, "mature_total": 9}]), [], {}, "Vincent")
        self.assertNotIn("CC4", step(out, "production")["value"] + step(out, "production")["sub"])

    def test_views_fit_counts_like_the_read_and_names_clusters(self):
        out = P.ladder(M, {}, flight([], [{"model": "M1", "cluster": "C2", "mature": 3, "mature_total": 9}]), [], {}, "Vincent")
        v = step(out, "position")
        self.assertEqual(v["value"], "0 of 2 reads", v)
        self.assertEqual([c["id"] for c in out["pos_clusters"]], ["C1", "C2", "C5"])
        self.assertEqual(out["pos_clusters"][0]["pvr"], 3.28)

    def test_each_cluster_says_if_it_counts(self):   # poscount-1123
        orig = P._confirm
        P._confirm = lambda cid: {"C1": "pending", "C2": "not_held", "C5": "confirmed"}[cid]
        try:
            out = P.ladder(M, {}, flight([], [{"model": "M1", "cluster": "C2", "mature": 3, "mature_total": 9}]), [], {}, "Vincent")
        finally:
            P._confirm = orig
        self.assertEqual([c["confirm"] for c in out["pos_clusters"]], ["pending", "not_held", "confirmed"])


if __name__ == "__main__":
    unittest.main()
