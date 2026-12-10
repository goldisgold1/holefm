"""judge-1203 part 2: every verdict writes ONE verdict card (state/verdict_cards.json) and each reader reads it:
the Strategist's pick (next_test.usable_order), the market map's trust (market_scores.build), the Scraper (sourcing.due_handles).
Stubs and temp dirs only. Run: .venv/bin/python -m unittest tests.test_judge_cards_1203"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import judge as J  # noqa: E402

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def camp(tid, value, lane="V-1", stage="stage_a", by="rule R2", at=None, views=(900, 50, 400, 30), pv=None):
    rows = [{"n": i, "reel_url": f"https://www.instagram.com/reel/CODE{tid}{i}/", "published_at": "2026-11-30T10:00:00Z",
             "views": v, "reach": v * 0.8, "us_pct": 40, **({"profile_visits": pv} if pv is not None else {})}
            for i, v in enumerate(views, 1)]
    return {"id": tid, "ofm_stage": stage, "profile_id": "acct1", "strategy_cluster": {"id": lane},
            "qualification_read": {"rows": rows, "decision": {"value": value, "by": by, "at": at or iso(NOW), "basis": "rule basis"}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.store = {"cards": {}}
        self.meta = {"model": "M1", "look_version": "L1"}
        self.p = [mock.patch.object(J, "CARDS_HOOK", self.store),
                  mock.patch.object(J, "_sources_by_code", lambda: {"CODEcamp_p1": {"url": "https://www.instagram.com/reel/SRC1/",
                                                                               "creator": "winnergirl"}}),
                  mock.patch.object(J, "_prediction", lambda lane: {"source": "market_scores", "median_x": 2.0, "call": "strong"}),
                  mock.patch.object(J, "_current_look", lambda model, cs: self.look)]
        import test_meta as TM
        self.p.append(mock.patch.object(TM, "of", lambda tid: dict(self.meta)))
        self.look = "L1"
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()


class Cards(Base):
    def test_one_card_per_verdict_with_every_field(self):
        r = J.write_cards([camp("camp_p", "PASS"), {"id": "camp_open", "qualification_read": {"rows": []}}],
                          {"camp_p:QUALIFY_READY": {"test_id": "camp_p", "verdict_at": "a", "overrule_by": "b", "applied_at": "c"}})
        self.assertEqual({"written": 1, "kept": 0}, r)
        c = self.store["cards"]["camp_p"]
        for k in ("lane", "account", "look", "result", "numbers", "winning_reels", "losing_reels", "prediction", "prediction_hit",
                  "verdict_at", "overrule_by", "applied_at", "next"):
            self.assertIn(k, c, k)
        self.assertEqual(("V-1", "acct1", "L1", "M1", "pass"), (c["lane"], c["account"], c["look"], c["model"], c["result"]))
        self.assertEqual(4, c["numbers"]["reels"])
        self.assertEqual(900, c["winning_reels"][0]["views"])
        self.assertEqual("winnergirl", c["winning_reels"][0]["source_creator"])
        self.assertEqual(30, c["losing_reels"][-1]["views"])
        self.assertTrue(c["prediction_hit"], "strong call + pass = the map was right")
        self.assertEqual(("a", "b", "c"), (c["verdict_at"], c["overrule_by"], c["applied_at"]))
        self.assertEqual({"written": 0, "kept": 1}, J.write_cards([camp("camp_p", "PASS")]), "never rewritten unchanged")

    def test_results_map(self):
        J.write_cards([camp("c1", "FAIL"), camp("c2", "V2", stage="account_qualification"), camp("c3", "NO_RESULT")])
        self.assertEqual(["fail", "iterate", "no_result"], [self.store["cards"][t]["result"] for t in ("c1", "c2", "c3")])
        self.assertIsNone(self.store["cards"]["c3"]["prediction_hit"], "no result never scores the map")


class Readers(Base):
    def test_strategist_fail_drops_the_lane_for_her_look_only(self):
        J.write_cards([camp("c1", "FAIL", lane="V-7"), camp("c2", "PASS", lane="V-8"), camp("c3", "NO_RESULT", lane="V-9"),
                       camp("c4", "REPLACE", lane="V-6", stage="account_qualification")])
        self.assertEqual({"V-7"}, J.dropped_lanes("M1"))
        self.assertEqual({"V-8"}, J.passed_lanes("M1"))
        self.look = "L2"
        self.assertEqual(set(), J.dropped_lanes("M1"), "a new look reopens the lane")
        self.assertEqual(set(), J.dropped_lanes("M2"), "another model keeps it")

    def test_usable_order_reads_the_cards(self):
        import next_test as NT
        import cluster_bank as CB
        import sheet_picks as SP
        import verticals as V
        J.write_cards([camp("c1", "FAIL", lane="V-1"), camp("c2", "PASS", lane="V-2")])
        wk = {w: 5 for w in CB._weeks_back(NOW, 4)}
        st = {"discovered": {}, "merged": {}, "archived": {},
              "catalog_bank": {c: {"state": "bank", "have": {"usable": 50, "creators": 9}, "weeks": wk} for c in ("V-1", "V-2", "V-3")}}
        rows = [{"cluster_id": c} for c in ("V-1", "V-2", "V-3")]
        with mock.patch.object(V, "verticals", lambda: {"V-1": {}, "V-2": {}, "V-3": {}}), \
                mock.patch.object(SP, "_failed", lambda mid, global_=False: set()):
            out = NT.usable_order(rows, "M1", [], st=st, now=NOW, accounts=[])
        self.assertEqual(["V-3"], [x["cluster_id"] for x in out])
        why = {s["vertical"]: s["why"] for s in NT.RANK_SKIPPED}
        self.assertEqual("failed for her", why["V-1"])
        self.assertEqual("passed or in Production for her", why["V-2"])

    def test_scraper_scrapes_winning_creators_first(self):
        J.write_cards([camp("camp_p", "PASS", at=iso(datetime.now(timezone.utc)))])
        self.assertEqual(["winnergirl"], J.winning_creators())
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"SOURCING_STATE_DIR": str(tmp), "UPBANK_STATE_DIR": str(tmp)}):
            import sourcing as SO
            now = datetime.now(timezone.utc)
            d = SO._empty()
            for h in ("aaa", "winnergirl", "zzz"):
                d["handles"][h] = {"handle": h, "added_by": "Vincent", "added_at": iso(now - timedelta(days=60)), "status": "ok",
                                   "last_scrape": iso(now - timedelta(days=20 if h != "winnergirl" else 4))}
            with mock.patch.object(SO, "upstream_switch", lambda name: False):
                due = SO.due_handles(d, now)
        self.assertEqual("winnergirl", due[0], due)

    def test_market_map_trust(self):
        J.write_cards([camp("c1", "PASS", lane="V-1"), camp("c2", "FAIL", lane="V-2"), camp("c3", "NO_RESULT", lane="V-3")])
        t = J.map_trust()
        self.assertEqual((2, 1, 0.5), (t["n"], t["hits"], t["rate"]))
        import market_scores as MS
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(MS, "STATE", tmp), \
                mock.patch.object(MS, "_inputs", lambda: ({}, {}, NOW.timestamp(), iso(NOW), {})):
            out = MS.build()
        self.assertEqual(0.5, out["map_trust"]["rate"])
        self.assertEqual(0.5, json.loads((tmp / "market_scores.json").read_text())["map_trust"]["rate"])


class Writer(unittest.TestCase):
    def test_auto_verdict_writes_the_cards_hourly(self):
        import auto_verdict as AV
        import state as S
        seen = []
        with mock.patch.object(S, "get_campaigns", lambda *a, **k: [camp("c9", "FAIL")]), \
                mock.patch.object(J, "write_cards", lambda camps, recs=None, now=None: seen.append([c["id"] for c in camps]) or {}), \
                mock.patch.object(AV, "_card", lambda *a, **k: None), mock.patch.object(AV, "_next_clusters", lambda c: []):
            AV.follow_ons(True, {"held": [], "errors": [], "archived": []}, {"tests": {}})
        self.assertEqual([["c9"]], seen)


if __name__ == "__main__":
    unittest.main()
