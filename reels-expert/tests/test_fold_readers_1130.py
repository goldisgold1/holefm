"""BIRTHGATE C1: a folded (merged) id never makes Reels vanish; they count under the vertical it was folded into.
 F1 source_bank: the bank counts and the Reel list of C5 include the rows of NC8 once NC8 is merged into C5; NC8 has no row of its own
 F2 sourcing.clusters(): C5's Reel count includes NC8's once NC8 is merged into C5
 F3 the healthy case: with nothing merged, each id keeps its own count
Usage: python -m unittest tests.test_fold_readers_1130"""
import sys
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import source_bank as SB  # noqa: E402
import sourcing as SR  # noqa: E402

ROW = lambda code: {"code": code, "status": {"key": "ready"}, "posted_at": None}   # noqa: E731


def cx():
    return {"banks": {"C5": [ROW("a"), ROW("b")], "NC8": [ROW("c")]}, "labels": {"C5": "Direct address", "NC8": "Poll"},
            "alloc": {"C5": {"status": "production"}}, "need": {"NC8": {"kind": "candidate"}}, "tags": {}, "fresh_only": set(), "us_min": {}}


class Bank(unittest.TestCase):
    def setUp(self):
        self.saved = (SB.ctx, SB._read)

    def tearDown(self):
        SB.ctx, SB._read = self.saved

    def _merged(self, m):
        SB.ctx = lambda *a, **k: cx()
        SB._read = lambda p, default: {"merged": m} if str(p).endswith("source_clusters.json") else default

    def test_f1_bank(self):
        self._merged({"NC8": {"into": "C5"}})
        v = {r["id"]: r for r in SB.clusters_view()["clusters"]}
        self.assertNotIn("NC8", v)
        self.assertEqual(v["C5"]["total"], 3)
        self.assertEqual(SB.reels_view("C5")["total"], 3)

    def test_f3_healthy(self):
        self._merged({})
        v = {r["id"]: r for r in SB.clusters_view()["clusters"]}
        self.assertEqual((v["C5"]["total"], v["NC8"]["total"]), (2, 1))


class Sourcing(unittest.TestCase):
    def setUp(self):
        self.saved = (SR._ci, SR._read, SR._cached)

    def tearDown(self):
        SR._ci, SR._read, SR._cached = self.saved

    def test_f2_sourcing(self):
        ds = {"clusters": [{"id": "C5", "label": "Direct address", "reel_count": 10}, {"id": "NC8", "label": "Poll", "reel_count": 3}]}
        SR._ci = lambda: types.SimpleNamespace(dataset=lambda: ds, OVERRIDES_PATH="/nonexistent/o", REPORT_PATH="/nonexistent/r")
        SR._cached = lambda key, paths, build, *a, **k: build()
        SR._read = lambda p, default: ({"merged": {"NC8": {"into": "C5"}}, "discovered": {}, "archived": {}}
                                       if p == SR.SOURCE_CLUSTERS else default)
        rows = {r["id"]: r for r in SR.clusters()}
        self.assertNotIn("NC8", rows)
        self.assertEqual(rows["C5"]["reels"], 13)
        SR._read = lambda p, default: {"merged": {}, "discovered": {}, "archived": {}} if p == SR.SOURCE_CLUSTERS else default
        rows = {r["id"]: r for r in SR.clusters()}
        self.assertEqual((rows["C5"]["reels"], rows["NC8"]["reels"]), (10, 3))


if __name__ == "__main__":
    unittest.main()
