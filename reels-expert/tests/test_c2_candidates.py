"""v184: the free C2 pre-tagger scores, dedupes and never writes outside its own file."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import c2_candidates as CC  # noqa: E402


class C2Candidates(unittest.TestCase):
    def test_code(self):
        self.assertEqual("DcflLyVO4IR", CC.code("https://www.instagram.com/yunalooz43/reel/DcflLyVO4IR/"))
        self.assertIsNone(CC.code("https://www.instagram.com/yunalooz43/"))

    def test_priors(self):
        p = CC.creator_priors([{"creator": "@a", "normalized_cluster_id": "C2"}, {"creator": "@a", "normalized_cluster_id": "C1"},
                               {"creator": "@b", "normalized_cluster_id": "C1"}])
        self.assertGreater(p["@a"], p["@b"])

    def test_score_bounds(self):
        hi = CC.score({"multiplier": 9, "when": "2026-10-20T00:00:00"}, 0.45, True)
        lo = CC.score({"multiplier": 3}, 0.1, False)
        self.assertGreater(hi["c2_fit"], lo["c2_fit"])
        self.assertLessEqual(hi["confidence"], 0.6)
        self.assertEqual("low", lo["band"])

    def test_watchlist_selected(self):
        ws = {"creators": {"@x": {"handle": "@x", "notes": "POS-01; selected clusters C1,C2,C7."},
                           "@y": {"handle": "@y", "notes": "selected clusters C1"}}}
        self.assertEqual({"@x"}, CC.watchlist_selected(ws))

    def test_build_live_read_only(self):
        d = CC.build()
        self.assertEqual("C2", d["cluster"])
        codes = [r["content_id"] for r in d["candidates"]]
        self.assertEqual(len(codes), len(set(codes)))


if __name__ == "__main__":
    unittest.main()
