"""fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 1: "ok"): a market trend only on fully scraped weeks, else "unknown", never "fading".
Competitor scraping is off since Dec 1 (state/upstream.json market_scrape false): new Reels come only from capped rounds, so the weekly
counts drop. The map must not read that as the market fading.
 T1 a week (ISO week, ICT, as the bank's volume gate) is fully scraped only when every creator in the panel had a read (Reels
    returned) at or after the week's end that reached back to the week's start; the read record is the one sourcing.json keeps (each
    read stamps the Reels it returned with the same time); a shallow read after the week (only her newest Reels) does not count
 T2 the panel: watched (not removed), readable (last read did not fail), not dropped, with Reels on record, and stored Reels that reach
    back to the first of the four weeks (a pinned old Reel is not depth); everyone else is left out of both windows
 T3 market_scores: thin scraping -> "unknown" (the old code said "fading"); four fully scraped weeks -> the last two complete weeks vs
    the two before, panel creators only; the basis is saved in market_scores.json for every reader
 T4 desire_map reads the saved basis: not fully scraped -> "unknown"
 T5 market_space_report desires read the saved basis: not fully scraped -> "unknown"; fully scraped -> rising
 T6 conquest never marks a cell "avoid" on an unknown trend
 T7 the windows end at Monday 00:00 ICT: a Reel one minute before counts, one minute after (the week in progress) does not;
    fewer Reels on fully scraped weeks is a real "fading"
 T8 a group with no Reel from a panel creator has no trend ("unknown")
 T9 a saved basis from another week is not used (desire_map, report): "unknown"
Temp dirs and hooks only, never live state.
Usage: .venv/bin/python -m unittest tests.test_trend_scraped_1201"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="trend1201-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import market_scores as SC  # noqa: E402
import desire_map as DM  # noqa: E402
import market_space_report as R  # noqa: E402
import conquest as CQ  # noqa: E402

NOW = "2026-12-01T12:00:00Z"          # Tuesday; the last complete ICT week ends Monday Nov 30 00:00 ICT = Nov 29 17:00 UTC
READ_OK = "2026-11-30T05:00:00Z"      # after that end
READ_OLD = "2026-11-21T00:00:00Z"     # before it: the last week was never read for this creator


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def rl(cr, posted, read, x=1.0, pinned=False, views=1000):
    return {"creator": cr, "posted_at": posted, "first_seen_at": read, "history": [{"at": read, "views": views}],
            "pinned": pinned, "x": x, "views": views}


def world(bea_read=READ_OK):
    """ann + bea are the panel. cat (removed), dee (last read failed), eve (dropped) and fay (stored Reels too shallow: her only old
    Reel is pinned) must not count."""
    reels = {
        "a1": rl("ann", "2026-11-25T12:00:00Z", READ_OK), "a2": rl("ann", "2026-11-20T12:00:00Z", READ_OK),
        "a3": rl("ann", "2026-11-12T12:00:00Z", READ_OK), "a0": rl("ann", "2026-10-20T12:00:00Z", READ_OK),
        "b2": rl("bea", "2026-11-05T12:00:00Z", bea_read), "b0": rl("bea", "2026-10-10T12:00:00Z", bea_read),
        "c1": rl("cat", "2026-11-04T12:00:00Z", "2026-11-07T00:00:00Z"), "c2": rl("cat", "2026-11-06T12:00:00Z", "2026-11-07T00:00:00Z"),
        "d1": rl("dee", "2026-11-03T12:00:00Z", "2026-11-09T00:00:00Z"), "d2": rl("dee", "2026-11-08T12:00:00Z", "2026-11-09T00:00:00Z"),
        "e1": rl("eve", "2026-11-09T12:00:00Z", "2026-11-09T20:00:00Z"),
        "f1": rl("fay", "2026-11-20T12:00:00Z", READ_OK), "f2": rl("fay", "2026-11-21T12:00:00Z", READ_OK),
        "f9": rl("fay", "2025-01-01T12:00:00Z", READ_OK, pinned=True),
    }
    if bea_read == READ_OK:   # bea's newest Reel exists only once she was read after it
        reels["b1"] = rl("bea", "2026-11-27T12:00:00Z", READ_OK)
    handles = {"ann": {"handle": "ann", "status": "ok", "last_scrape": READ_OK},
               "bea": {"handle": "bea", "status": "ok", "last_scrape": bea_read},
               "cat": {"handle": "cat", "status": "ok", "last_scrape": "2026-11-07T00:00:00Z", "removed_at": "2026-11-08T00:00:00Z"},
               "dee": {"handle": "dee", "status": "empty", "last_scrape": "2026-11-09T00:00:00Z"},
               "eve": {"handle": "eve", "status": "ok", "last_scrape": "2026-11-09T20:00:00Z", "life": {"state": "dropped"}},
               "fay": {"handle": "fay", "status": "ok", "last_scrape": READ_OK}}
    return reels, handles


def build_scores(reels, handles):
    (TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": {
        "MR1": {"level": "fine", "status": "live", "members": sorted(reels), "creators": 6}}}, "creator": {"groups": {}}}))
    SC.REELS_HOOK = lambda: reels
    SC.CREATORS_HOOK = lambda: [h for h, r in handles.items() if not r.get("removed_at")]
    SC.HANDLES_HOOK = lambda: handles
    SC.NOW_HOOK = lambda: NOW
    SC.OUR_PROOF_HOOK = lambda gid: None
    return SC.build()


class Coverage(unittest.TestCase):
    def test_t1_a_week_counts_only_when_every_panel_creator_was_read_after_it(self):
        reels, handles = world()
        b = SC.coverage(reels, handles, ts(NOW))
        self.assertTrue(b["full"], b)
        self.assertEqual(len(b["weeks"]), 4)
        reels, handles = world(bea_read=READ_OLD)
        b = SC.coverage(reels, handles, ts(NOW))
        self.assertFalse(b["full"], b)
        newest = b["weeks"][0]
        self.assertFalse(newest["full"])
        self.assertEqual((newest["covered"], newest["of"]), (1, 2), newest)
        self.assertIn("bea", newest["missing"])

    def test_t2_the_panel_leaves_out_removed_unreadable_dropped_and_shallow_creators(self):
        reels, handles = world()
        self.assertEqual(SC.coverage(reels, handles, ts(NOW))["panel"], ["ann", "bea"])

    def test_t2_no_panel_is_never_full(self):
        self.assertFalse(SC.coverage({}, {}, ts(NOW))["full"])

    def test_t1_a_shallow_read_after_the_week_does_not_count(self):
        """bea was read fully on Nov 10; the read after the last week (Nov 30) returned only her newest Reel, so her Nov 24 and Nov 26
        Reels were never seen. Counting would say fading (3 vs 4): the week is not fully scraped -> unknown."""
        reels, handles = world()
        for c in ("b2", "b0"):
            reels[c] = rl("bea", reels[c]["posted_at"], "2026-11-10T00:00:00Z")
        reels["a4"] = rl("ann", "2026-11-03T12:00:00Z", READ_OK)
        reels["a5"] = rl("ann", "2026-11-04T12:00:00Z", READ_OK)
        b = SC.coverage(reels, handles, ts(NOW))
        self.assertFalse(b["full"], b)
        self.assertIn("bea", b["weeks"][0]["missing"])
        self.assertEqual(build_scores(reels, handles)["reel"]["MR1"]["trend"], "unknown")


class Edges(unittest.TestCase):
    FULL = {"full": True, "end": "2026-11-29T17:00:00Z", "panel": ["ann"]}

    def test_t7_the_windows_end_at_monday_ict(self):
        self.assertEqual(SC.coverage({}, {}, ts(NOW))["end"], "2026-11-29T17:00:00Z")
        before = [rl("ann", "2026-11-10T12:00:00Z", READ_OK), rl("ann", "2026-11-29T16:59:00Z", READ_OK)]
        after = [rl("ann", "2026-11-10T12:00:00Z", READ_OK), rl("ann", "2026-11-29T17:01:00Z", READ_OK)]
        self.assertEqual(SC.trend_of(before, self.FULL), "steady")
        self.assertEqual(SC.trend_of(after, self.FULL), "fading")   # fully scraped and fewer Reels: a real fade

    def test_t8_no_panel_reel_is_unknown(self):
        self.assertEqual(SC.trend_of([rl("zoe", "2026-11-10T12:00:00Z", READ_OK)], self.FULL), "unknown")

    def test_t9_a_basis_from_another_week_is_not_used(self):
        reels, handles = world()
        build_scores(reels, handles)
        DM.LABELS_HOOK = lambda: {c: {"desire": "tease"} for c in reels}
        DM.REELS_HOOK = lambda: reels
        DM.NOW_HOOK = lambda: "2026-12-08T12:00:00Z"     # a week later; tonight's scores did not run
        d = {x["key"]: x for x in DM.build()["desires"]}
        self.assertEqual(d["tease"]["trend"], "unknown", d["tease"])
        R.REEL_HOOK = lambda c: reels.get(c)
        R.NOW_HOOK = lambda: "2026-12-08T12:00:00Z"
        des, _pos = R._desires_positions({"MRF1": {"status": "live", "creators": 6, "members": sorted(reels)}}, {})
        self.assertEqual(des[0]["trend"], "unknown", des)
        DM.NOW_HOOK = R.NOW_HOOK = lambda: NOW


class Scores(unittest.TestCase):
    def test_t3_thin_scraping_is_unknown_never_fading(self):
        reels, handles = world(bea_read=READ_OLD)
        g = build_scores(reels, handles)["reel"]["MR1"]
        self.assertEqual(g["trend"], "unknown", g)

    def test_t3_four_fully_scraped_weeks_give_a_trend_on_the_panel_only(self):
        reels, handles = world()
        out = build_scores(reels, handles)
        # recent (Nov 15-29 ICT weeks): a1, a2, b1 = 3; before (Nov 1-15): a3, b2 = 2 -> rising (cat/dee/eve/fay left out)
        self.assertEqual(out["reel"]["MR1"]["trend"], "rising", out["reel"]["MR1"])
        saved = json.loads((TMP / "market_scores.json").read_text())
        self.assertTrue(saved["trend_basis"]["full"])
        self.assertEqual(saved["trend_basis"]["panel"], ["ann", "bea"])

    def test_t3_score_without_a_basis_is_unknown(self):
        reels, _h = world()
        s = SC.score(sorted(reels), reels, 6, ts(NOW))
        self.assertEqual(s["trend"], "unknown")


class Readers(unittest.TestCase):
    def test_t4_desire_map_takes_the_saved_basis(self):
        reels, handles = world(bea_read=READ_OLD)
        build_scores(reels, handles)
        DM.LABELS_HOOK = lambda: {c: {"desire": "tease"} for c in reels}
        DM.REELS_HOOK = lambda: reels
        DM.NOW_HOOK = lambda: NOW
        d = {x["key"]: x for x in DM.build()["desires"]}
        self.assertEqual(d["tease"]["trend"], "unknown", d["tease"])
        reels, handles = world()
        build_scores(reels, handles)
        DM.REELS_HOOK = lambda: reels
        DM.LABELS_HOOK = lambda: {c: {"desire": "tease"} for c in reels}
        d = {x["key"]: x for x in DM.build()["desires"]}
        self.assertEqual(d["tease"]["trend"], "rising", d["tease"])

    def test_t5_the_report_desires_take_the_saved_basis(self):
        reels, handles = world(bea_read=READ_OLD)
        build_scores(reels, handles)
        R.REEL_HOOK = lambda c: reels.get(c)
        R.NOW_HOOK = lambda: NOW
        fam = {"MRF1": {"status": "live", "creators": 6, "members": sorted(reels), "name": "tease"}}
        des, _pos = R._desires_positions(fam, {})
        self.assertEqual(des[0]["trend"], "unknown", des)
        reels, handles = world()
        build_scores(reels, handles)
        R.REEL_HOOK = lambda c: reels.get(c)
        fam = {"MRF1": {"status": "live", "creators": 6, "members": sorted(reels), "name": "tease"}}
        des, _pos = R._desires_positions(fam, {})
        self.assertEqual(des[0]["trend"], "rising", des)

    def test_t6_conquest_never_avoids_on_an_unknown_trend(self):
        reels, handles = world(bea_read=READ_OLD)
        reels["g1"] = rl("ann", "2026-11-10T12:00:00Z", READ_OK, x=5.0)
        reels["g2"] = rl("bea", "2026-11-19T12:00:00Z", READ_OLD, x=5.0)
        build_scores(reels, handles)
        DM.LABELS_HOOK = lambda: {c: {"desire": "girlfriend" if c.startswith("g") else "tease"} for c in reels}
        DM.REELS_HOOK = lambda: reels
        DM.NOW_HOOK = lambda: NOW
        DM.build()
        CQ.REELS_HOOK = lambda: reels
        CQ.CREATORS_HOOK = lambda: ["ann", "bea", "dee", "fay"]
        CQ.CAPACITY_HOOK = lambda: {}
        CQ.TARGETS_HOOK = lambda: {}
        CQ.NOW_HOOK = lambda: NOW
        CQ.OUR_PROOF_HOOK = lambda cell: None
        out = CQ.build()
        self.assertTrue(out["cells"])
        self.assertFalse([c for c in out["cells"] if c["verdict"] == "avoid"], out["cells"])
        self.assertEqual({c["trend"] for c in out["cells"]}, {"unknown"})


if __name__ == "__main__":
    unittest.main()
