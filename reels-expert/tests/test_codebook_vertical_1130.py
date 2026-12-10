"""BIRTHGATE: the generated codebook (state/playbooks/codebook.md) puts Format above vertical and no longer shows the old birth bar as live.
 K1 the hierarchy line reads ... Format -> Vertical ..., with no "Strategy Cluster" and Format before Vertical
 K2 the bank heading is "Vertical bank"; the bank text names the closed list
 K3 the old birth bar rows are marked ended (keys and values kept: code reads cluster_min_reels / cluster_max)
Usage: python -m unittest tests.test_codebook_vertical_1130"""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import positioning_codebook as PC  # noqa: E402


class Codebook(unittest.TestCase):
    def setUp(self):
        self.md = PC.render_md(PC.load(), {})

    def test_k1_hierarchy(self):
        line = next(l for l in self.md.splitlines() if l.startswith("Hierarchy: "))
        self.assertNotIn("Strategy Cluster", line)
        self.assertLess(line.index("Format"), line.index("Vertical"))

    def test_k2_bank(self):
        self.assertIn("## Vertical bank", self.md)
        self.assertNotIn("## Cluster bank", self.md)
        self.assertIn("closed list", self.md)

    def test_k3_old_bar_ended(self):
        rows = [l for l in self.md.splitlines() if l.startswith("| new_cluster_min_")]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("ended" in r for r in rows), rows)
        self.assertEqual(PC.rule(PC.load(), "cluster_min_reels"), 3)


if __name__ == "__main__":
    unittest.main()
