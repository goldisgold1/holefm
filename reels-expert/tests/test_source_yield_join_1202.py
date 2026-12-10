"""sourcing2-1202 H17-fix: each posted Reel joins its source Reel through every recorded route (the post record, the card's own
source_url / source_references, the render record's source, a remake of our own Reel), so picks can learn from results.
Pure: every input is passed in; nothing live is read or written."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import source_yield as SY  # noqa: E402


def test_(rows, tid="t1"):
    return [{"id": tid, "ofm_metrics": {"attention_baseline": {"views_median": 100}}, "qualification_read": {"rows": rows}}]


def row(n, sc, **kw):
    return dict({"n": n, "reel_url": f"https://www.instagram.com/reel/{sc}/", "views": 200, "skip_pct": 30, "reach": 100,
                 "us_pct": 40}, **kw)


class Join(unittest.TestCase):
    def run_(self, tests, cards, posts=(), renders=None, reels=None):
        return SY.build(tests=tests, cards=cards, lineage=[], posts=list(posts), renders=renders or {}, reels=reels or {}, detail=True)

    def test_post_record_gives_the_card(self):
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}}]
        posts = [{"ec_id": "EC1", "zernio_post_id": "P1", "post_url": "https://www.instagram.com/reel/OWN1/"}]
        out = self.run_(test_([row(1, "OWN1", post_id="P1")]), cards, posts)
        self.assertEqual([c["creator"] for c in out["creators"]], ["annie"])
        self.assertEqual(out["unmapped_reels"], 0)

    def test_post_record_by_shortcode(self):
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}}]
        posts = [{"ec_id": "EC1", "post_url": "https://www.instagram.com/reel/OWN1/"}]
        out = self.run_(test_([row(1, "OWN1")]), cards, posts)
        self.assertEqual(out["creators"][0]["creator"], "annie")

    def test_card_top_level_source_without_handle_uses_the_scraped_reel(self):
        cards = [{"id": "EC1", "source_url": "https://www.instagram.com/reel/S9", "workspace": {}}]
        out = self.run_(test_([row(1, "OWN1", ec_id="EC1")]), cards, reels={"S9": {"creator": "Bella"}})
        self.assertEqual(out["creators"][0]["creator"], "bella")

    def test_source_references_primary(self):
        cards = [{"id": "EC1", "workspace": {}, "source_references": [
            {"role": "primary", "url": "https://www.instagram.com/cara/reel/S2/"}]}]
        out = self.run_(test_([row(1, "OWN1", ec_id="EC1")]), cards)
        self.assertEqual(out["creators"][0]["creator"], "cara")

    def test_render_record_source_wins(self):
        """The ledger's own source record (what was actually rendered) beats the card's intended source."""
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}}]
        renders = {"job|EC1": {"ec_id": "EC1", "source": {"code": "S7", "url": "https://www.instagram.com/reel/S7/",
                                                           "path": "/x/competitors/dora/videos/S7.mp4"}}}
        out = self.run_(test_([row(1, "OWN1", ec_id="EC1")]), cards, renders=renders)
        self.assertEqual(out["creators"][0]["creator"], "dora")

    def test_remake_of_our_own_reel_follows_to_its_source(self):
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}},
                 {"id": "EC2", "source_url": "https://www.instagram.com/reel/OWN1", "workspace": {}}]
        tests = test_([row(1, "OWN1", ec_id="EC1")]) + test_([row(1, "OWN2", ec_id="EC2")], tid="t2")
        out = self.run_(tests, cards)
        self.assertEqual(out["creators"][0]["creator"], "annie")
        self.assertEqual(out["creators"][0]["reels"], 2)

    def test_remake_loop_never_hangs(self):
        cards = [{"id": "EC2", "source_url": "https://www.instagram.com/reel/OWN2", "workspace": {}}]
        out = self.run_(test_([row(1, "OWN2", ec_id="EC2")]), cards)
        self.assertEqual(out["unmapped_reels"], 1)
        self.assertIn("our own Reel", out["unmapped"][0]["why"])

    def test_nothing_is_guessed(self):
        out = self.run_(test_([row(1, "OWN9")]), [])
        self.assertEqual(out["unmapped_reels"], 1)
        self.assertEqual(out["creators"], [])

    def test_coverage_is_counted_with_its_n(self):
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}}]
        out = self.run_(test_([row(1, "OWN1", ec_id="EC1"), row(2, "OWN9")]), cards)
        self.assertEqual(out["coverage"]["rows"], 2)
        self.assertEqual(out["coverage"]["mapped"], 1)
        self.assertEqual(out["coverage"]["queue_rows"], 1)
        self.assertEqual(out["coverage"]["queue_mapped"], 1)


class CreatorUS(unittest.TestCase):
    def test_only_creators_with_three_us_reads(self):
        data = {"creators": [{"creator": "a", "usr_pct": 40.0, "us_reels": 3}, {"creator": "b", "usr_pct": 90.0, "us_reels": 1},
                             {"creator": "c", "usr_pct": None, "us_reels": 0}]}
        self.assertEqual(SY.creator_us(data), {"a": {"usr_pct": 40.0, "us_reels": 3}})

    def test_us_reels_counted(self):
        cards = [{"id": "EC1", "workspace": {"source_url": "https://www.instagram.com/annie/reel/S1/"}}]
        rows = [row(1, "O1", ec_id="EC1"), row(2, "O2", ec_id="EC1"), row(3, "O3", ec_id="EC1", us_pct=None)]
        out = SY.build(tests=test_(rows), cards=cards, lineage=[], posts=[], renders={}, reels={})
        self.assertEqual(out["creators"][0]["us_reels"], 2)


if __name__ == "__main__":
    unittest.main()
