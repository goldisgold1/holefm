"""stagea-1120: the Stage A decide page (core/stagea_page.py). Pure parts only; no live state is read or written."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import stagea_page as SP  # noqa: E402

LIVE = {"C2", "C5", "NC9", "NC11"}
ANALYST = {"a1": "C2", "a2": "", "a3": "NC9"}
LABELS = {"a1": {"v": 3, "cluster_guess": "C5"}, "l1": {"v": 3, "cluster_guess": "C5"}, "l2": {"cluster_guess": "C5"},
          "l3": {"v": 3, "cluster_guess": "new", "new_pattern": {"name": "Club flirt"}}, "l4": {"v": 3, "cluster_guess": "C3"},
          "e1": {"error": "RuntimeError: Gemini 402", "tries": 3, "at": "2026-11-17T06:27:46Z"}}
REELS = {c: {"code": c, "creator": "cr" + c, "views": i * 100, "x": float(i), "url": "u" + c} for i, c in
         enumerate(["a1", "a2", "a3", "l1", "l2", "l3", "l4", "e1", "u1"], 1)}


class Bucket(unittest.TestCase):
    def test_analyst_read_wins_over_the_label(self):
        self.assertEqual(SP.bucket("a1", LABELS["a1"], ANALYST, LIVE), "C2")

    def test_analyst_read_with_no_cluster_is_none(self):
        self.assertEqual(SP.bucket("a2", None, ANALYST, LIVE), "none")

    def test_strict_label_counts_only_v2_plus_and_a_live_cluster(self):
        self.assertEqual(SP.bucket("l1", LABELS["l1"], ANALYST, LIVE), "C5")
        self.assertEqual(SP.bucket("l2", LABELS["l2"], ANALYST, LIVE), "none")   # an old v1 guess never counts
        self.assertEqual(SP.bucket("l4", LABELS["l4"], ANALYST, LIVE), "none")   # C3 is not a live cluster

    def test_new_pattern_failed_and_unsorted(self):
        self.assertEqual(SP.bucket("l3", LABELS["l3"], ANALYST, LIVE), "new")
        self.assertEqual(SP.bucket("e1", LABELS["e1"], ANALYST, LIVE), "failed")
        self.assertEqual(SP.bucket("u1", None, ANALYST, LIVE), "unsorted")

    def test_same_answer_as_the_one_cluster_truth(self):
        """The page must never disagree with market_trends.cluster_truth (fixall-1113) on a Reel's cluster."""
        import market_trends as MT
        import source_video_fit as SVF
        old_ac, old_j = dict(MT._AC), SVF.judge_ids
        MT._AC.update(v=dict(ANALYST), at=10 ** 12)
        SVF.judge_ids = lambda: sorted(LIVE)
        try:
            for code in REELS:
                got = SP.bucket(code, LABELS.get(code), ANALYST, LIVE)
                self.assertEqual(got if got in LIVE else None, MT.cluster_truth(code, LABELS.get(code)), code)
        finally:
            MT._AC.clear()
            MT._AC.update(old_ac)
            SVF.judge_ids = old_j


class Chips(unittest.TestCase):
    def setUp(self):
        self.states = {"C2": "live", "C5": "live", "NC9": "planned", "NC11": "untested"}
        self.c = SP.chips(REELS, LABELS, ANALYST, LIVE, self.states)

    def test_production_first_then_planned_then_the_rest_then_pools(self):
        self.assertEqual([c["id"] for c in self.c], ["C2", "C5", "NC9", "NC11", "new", "none", "failed", "unsorted"])

    def test_a_live_cluster_with_no_source_still_shows_zero(self):
        self.assertEqual(next(c for c in self.c if c["id"] == "NC11")["count"], 0)

    def test_counts_add_up_to_every_scraped_reel(self):
        self.assertEqual(sum(c["count"] for c in self.c), len(REELS))

    def test_production_chip_says_so(self):
        self.assertEqual((self.c[0]["state"], self.c[0]["label"]), ("live", "C2"))


class Sources(unittest.TestCase):
    def test_best_outlier_first_and_only_that_bucket(self):
        reels = dict(REELS, a9={"code": "a9", "creator": "x", "views": 5, "x": 99.0, "url": "u"})
        out = SP.sources("C2", reels, LABELS, dict(ANALYST, a9="C2"), LIVE, now=0)
        self.assertEqual([r["code"] for r in out["reels"]], ["a9", "a1"])
        self.assertEqual(out["total"], 2)

    def test_unknown_bucket_is_refused(self):
        for bad in ("../etc", "C3", "", "c2"):
            with self.assertRaises(ValueError):
                SP.sources(bad, REELS, LABELS, ANALYST, LIVE, now=0)

    def test_limit_caps_the_list_but_not_the_total(self):
        many = {f"r{i}": {"code": f"r{i}", "creator": "c", "views": i, "x": 1.0, "url": "u"} for i in range(350)}
        out = SP.sources("unsorted", many, {}, {}, LIVE, now=0)
        self.assertEqual((len(out["reels"]), out["total"]), (SP.LIMIT, 350))

    def test_pattern_name_comes_from_the_label(self):
        out = SP.sources("new", REELS, LABELS, ANALYST, LIVE, now=0)
        self.assertEqual(out["reels"][0]["pattern"], "Club flirt")


class Columns(unittest.TestCase):
    def test_clusters_land_in_their_state_column(self):
        cl = [{"id": "C2", "label": "x", "state": "live"}, {"id": "NC9", "label": "y", "state": "planned", "next_for": ["@a"]},
              {"id": "C3", "label": "z", "state": "failed"}, {"id": "CC4", "label": "CC4", "state": "testing", "kind": "carousel"},
              {"id": "NC8", "label": "q", "state": "untested"}, {"id": "C7", "label": "p", "state": "passed"}]
        cols = SP.columns(cl, {"C2": 37})
        self.assertEqual([c["key"] for c in cols], ["production", "testing", "planned", "untested", "failed"])
        by = {c["key"]: [x["id"] for x in c["clusters"]] for c in cols}
        self.assertEqual(by, {"production": ["C2"], "testing": ["CC4"], "planned": ["NC9"], "untested": ["NC8", "C7"], "failed": ["C3"]})
        self.assertEqual(cols[0]["clusters"][0]["sources"], 37)
        self.assertEqual(cols[2]["clusters"][0]["sources"], 0)

    def test_accounts_show_as_handles_never_as_profile_ids(self):
        cl = [{"id": "C2", "label": "x", "state": "live", "accounts": ["ig_1", "ig_9"]}]
        cols = SP.columns(cl, {}, {"ig_1": "@scarlett.isz.rose"})
        self.assertEqual(cols[0]["clusters"][0]["accounts"], ["@scarlett.isz.rose"])

    def test_waiting_counts_only_bot_picks_a_person_can_change(self):
        lanes = [{"next": "NC9", "next_source": "strategist", "can_pick": True}, {"next": "NC8", "next_source": "person", "can_pick": True},
                 {"next": None, "next_source": None, "can_pick": False}]
        self.assertEqual(SP.waiting(lanes), 1)


class Health(unittest.TestCase):
    def test_failed_and_unsorted_are_counted_with_the_newest_failure(self):
        h = SP.label_health(REELS, LABELS, ANALYST, LIVE)
        self.assertEqual((h["scraped"], h["failed"], h["unsorted"], h["sorted"]), (9, 1, 1, 7))
        self.assertEqual(h["failed_last"], "2026-11-17T06:27:46Z")


if __name__ == "__main__":
    unittest.main()
