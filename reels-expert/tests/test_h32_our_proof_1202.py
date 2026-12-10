"""sourcing2-1202 H32-fix: our own results go back onto the market groups our Reels came from (each posted Reel -> its exact source
Reel, core/source_yield -> every market group holding that source Reel), per model (a fail is that model's only, Vincent Nov 25), and
the Stage A candidate ranking (market_space_report.gate_rank) weighs them for the model it ranks for, from 3+ judged Reels only.
Pure functions on stubs; nothing live is read or written."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
os.environ.setdefault("MARKET_SPACE_STATE_DIR", tempfile.mkdtemp(prefix="h32-"))
import our_proof as OP  # noqa: E402
import market_space_report as R  # noqa: E402

GROUPS = {"g1": {"members": ["S1", "S2"], "level": "fine"}, "f1": {"members": ["S1", "S2", "S3"], "level": "family"},
          "g2": {"members": ["S3"], "level": "fine"}}
META = {"t1": "M1", "t2": "M2"}


def row(test, src, att, us=None):
    return {"test_id": test, "source_code": src, "attention": att, "us_pct": us, "reach": 100 if us is not None else None}


class ReelResults(unittest.TestCase):
    def test_results_land_on_every_group_holding_the_source(self):
        rows = [row("t1", "S1", True, 40), row("t1", "S2", False, 20), row("t1", "S3", None)]
        out = OP.reel_results(rows, GROUPS, lambda t: META.get(t))
        self.assertEqual(out["M1"]["g1"], {"reels": 2, "tested": 2, "passed": 1, "failed": 1, "us_reads": 2, "usr_pct": 30.0})
        self.assertEqual(out["M1"]["f1"]["reels"], 3)
        self.assertEqual(out["M1"]["f1"]["tested"], 2)   # an unjudged Reel is a Reel, never a pass or a fail
        self.assertEqual(out["M1"]["g2"], {"reels": 1, "tested": 0, "passed": 0, "failed": 0, "us_reads": 0, "usr_pct": None})

    def test_never_global(self):
        rows = [row("t1", "S1", True), row("t2", "S1", False)]
        out = OP.reel_results(rows, GROUPS, lambda t: META.get(t))
        self.assertEqual(out["M1"]["g1"]["passed"], 1)
        self.assertEqual(out["M2"]["g1"]["failed"], 1)
        self.assertEqual(out["M1"]["g1"]["failed"], 0)

    def test_a_test_without_a_model_counts_nowhere(self):
        out = OP.reel_results([row("t9", "S1", True)], GROUPS, lambda t: None)
        self.assertEqual(out, {})


def cand(g, rate=0.5):
    return {"group": g, "size": 30, "creators": 8, "outlier_rate": rate, "covered": 0.0}


class GateRank(unittest.TestCase):
    CFG = {"usable": 18, "new_per_week": 4, "creators": 5}

    def scores(self, proof):
        base = {"weekly_supply": 6, "trend": "steady"}
        return {"a": dict(base, our_proof=proof), "b": dict(base, our_proof=None)}

    def test_her_passes_lift_the_group_for_her(self):
        sc = self.scores({"Scarlett": {"tested": 3, "passed": 3, "failed": 0}})
        out = R.gate_rank([cand("b"), cand("a")], sc, watched=200, cfg=self.CFG, model="Scarlett")
        self.assertEqual([c["group"] for c in out], ["a", "b"])
        self.assertEqual(out[0]["our_factor"], 1.5)

    def test_her_fails_drop_the_group_for_her_only(self):
        sc = self.scores({"Scarlett": {"tested": 3, "passed": 0, "failed": 3}})
        mine = R.gate_rank([cand("a"), cand("b")], sc, watched=200, cfg=self.CFG, model="Scarlett")
        self.assertEqual([c["group"] for c in mine], ["b", "a"])
        other = R.gate_rank([cand("a"), cand("b")], sc, watched=200, cfg=self.CFG, model="Vivian")
        self.assertEqual([c["group"] for c in other], ["a", "b"])

    def test_under_three_judged_reels_change_nothing(self):
        sc = self.scores({"Scarlett": {"tested": 2, "passed": 0, "failed": 2}})
        out = R.gate_rank([cand("a"), cand("b")], sc, watched=200, cfg=self.CFG, model="Scarlett")
        self.assertEqual([c["group"] for c in out], ["a", "b"])
        self.assertEqual(out[0]["our_factor"], 1.0)

    def test_market_order_shows_our_proof_but_does_not_weigh_it(self):
        sc = self.scores({"Scarlett": {"tested": 3, "passed": 0, "failed": 3}})
        out = R.gate_rank([cand("a"), cand("b")], sc, watched=200, cfg=self.CFG)
        self.assertEqual([c["group"] for c in out], ["a", "b"])
        self.assertEqual(out[0]["our_proof"], {"Scarlett": {"tested": 3, "passed": 0, "failed": 3}})


if __name__ == "__main__":
    unittest.main()
