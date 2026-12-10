"""fix1201 (owner Dec 1 2026, "yes"): a conquest cell that rests on a single creator is marked "thin" and is never "attack".
Measured Dec 1: 28 of 36 cells are one creator, and the only attack cell rests on 1 creator and 4 Reels.
 H1 a strong, open desire in a one-creator cell: thin, and "watch" instead of "attack"
 H2 the same desire with two creators in the cell: not thin, "attack" as before
 H3 her own pass on a thin cell is not "attack for her" either (the cell keeps its global verdict)
 H4 the grid says how many cells are thin
Temp dirs and hooks only, never live state.
Usage: .venv/bin/python -m unittest tests.test_conquest_thin_1201"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="thin1201-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import conquest as CQ  # noqa: E402

# ann alone in look ML1; bea + cat together in look ML2; all three in persona MC1; desire "warm" is strong (every Reel an outlier),
# "dull" is weak and steady, so the market's outlier rate sits well under warm's.
REELS = {"w1": "ann", "w2": "ann", "w3": "bea", "w4": "bea", "w5": "cat", "w6": "cat",
         "d1": "dee", "d2": "dee", "d3": "eve", "d4": "eve", "d5": "fay", "d6": "fay", "d7": "dee", "d8": "eve"}


def build(our=None):
    (TMP / "market_space.json").write_text(json.dumps({
        "reel": {"groups": {}},
        "look": {"groups": {"ML1": {"level": "fine", "status": "live", "members": ["ann"]},
                            "ML2": {"level": "fine", "status": "live", "members": ["bea", "cat"]}}},
        "creator": {"groups": {"MC1": {"level": "fine", "status": "live", "members": ["ann", "bea", "cat"]}}}}))
    (TMP / "desire_map.json").write_text(json.dumps({"desires": [
        {"key": "warm", "name": "Warm", "members": [c for c in REELS if c.startswith("w")], "outlier_rate": 1.0, "trend": "rising",
         "demand": 900},
        {"key": "dull", "name": "Dull", "members": [c for c in REELS if c.startswith("d")], "outlier_rate": 0.0, "trend": "steady",
         "demand": 100}], "emerging": []}))
    CQ.REELS_HOOK = lambda: {c: {"creator": h, "views": 1000} for c, h in REELS.items()}
    CQ.CREATORS_HOOK = lambda: ["ann", "bea", "cat", "dee", "eve", "fay"]
    CQ.CAPACITY_HOOK = lambda: {}
    CQ.TARGETS_HOOK = lambda: {}
    CQ.NOW_HOOK = lambda: "2026-12-01T12:00:00Z"
    CQ.OUR_PROOF_HOOK = (lambda cell: our) if our else (lambda cell: None)
    out = CQ.build()
    return out, {(c["look"], c["persona"], c["desire"]): c for c in out["cells"]}


class Thin(unittest.TestCase):
    def test_h1_a_one_creator_cell_is_thin_and_never_attack(self):
        _out, cells = build()
        c = cells[("ML1", "MC1", "warm")]
        self.assertEqual(c["creators"], ["ann"])
        self.assertTrue(c.get("thin"), c)
        self.assertEqual(c["verdict"], "watch", c)

    def test_h2_two_creators_are_not_thin(self):
        _out, cells = build()
        c = cells[("ML2", "MC1", "warm")]
        self.assertFalse(c.get("thin"), c)
        self.assertEqual(c["verdict"], "attack", c)

    def test_h3_her_pass_on_a_thin_cell_is_not_attack_for_her(self):
        _out, cells = build(our={"Scarlett": {"tested": 1, "passed": 1, "failed": 0}})
        self.assertEqual(cells[("ML1", "MC1", "warm")]["verdict_for"], {"Scarlett": "watch"})
        self.assertEqual(cells[("ML2", "MC1", "warm")]["verdict_for"], {"Scarlett": "attack"})

    def test_h4_the_grid_counts_thin_cells(self):
        out, cells = build()
        self.assertEqual(out.get("thin"), sum(1 for c in cells.values() if len(c["creators"]) == 1))
        self.assertGreater(out["thin"], 0)


if __name__ == "__main__":
    unittest.main()
