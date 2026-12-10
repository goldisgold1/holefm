"""vert_finish (Nov 30): three verticals-mode leftovers, each behind its own setting in state/upstream.json (default off).
  vert_supply_scrape   source_supply: a scraped cluster that is not a vertical and not in a running test gets no Production scraping
                       and no low-supply card (R-SOURCE-RESULTS / R-CLUSTER-BIRTH "never a supply card")
  vert_feeders         supply_refill: open-ground clusters are not "next Stage A" clusters (no founding-creator re-scrapes)
  vert_bank_entry      cluster_bank: only a vertical enters (or comes back to) the bank by the rule (R-BANK-GATE "A vertical enters")
Runs on stubs and temp folders only."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(HERE))
TMP = tempfile.mkdtemp(prefix="vert_finish_")
os.environ["VERTICALS_STATE_DIR"] = TMP
import verticals as VT  # noqa: E402
import source_supply as SS  # noqa: E402
import supply_refill as SR  # noqa: E402
import cluster_bank as CB  # noqa: E402

NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)


def settings(d: dict) -> None:
    Path(TMP, "upstream.json").write_text(json.dumps({"switches": {}, "settings": d}), encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        Path(TMP, "verticals.json").write_text(json.dumps({"approved": {}, "watching": {}, "joins": {}, "proposals": {}, "log": []}))
        VT.MODE_HOOK = lambda: "verticals"
        VT._MEMO.clear()
        settings({})

    def tearDown(self):
        VT.MODE_HOOK = None


class Switch(Base):
    def test_off_by_default_and_only_in_verticals_mode(self):
        self.assertFalse(VT.finish_on("vert_supply_scrape"))
        settings({"vert_supply_scrape": True})
        self.assertTrue(VT.finish_on("vert_supply_scrape"))
        VT.MODE_HOOK = lambda: None
        self.assertFalse(VT.finish_on("vert_supply_scrape"))
        VT.MODE_HOOK = lambda: "verticals"
        settings({"vert_supply_scrape": "yes"})
        self.assertFalse(VT.finish_on("vert_supply_scrape"))   # only exactly true

    def test_is_vertical_follows_the_merge_alias(self):
        st = {"merged": {"NC15": {"into": "C5"}}}
        self.assertTrue(VT.is_vertical("c5", st))
        self.assertTrue(VT.is_vertical("NC15", st))
        self.assertFalse(VT.is_vertical("C1", st))


class Supply(Base):
    def test_demoted_only_when_on_not_vertical_and_not_in_a_running_test(self):
        st = {"merged": {}}
        self.assertFalse(SS._demoted("C1", True, set(), st))           # off = as before
        settings({"vert_supply_scrape": True})
        self.assertTrue(SS._demoted("C1", True, set(), st))
        self.assertFalse(SS._demoted("C5", True, set(), st))           # a vertical
        self.assertFalse(SS._demoted("NC9", True, {"NC9"}, st))        # a running test is never touched
        self.assertFalse(SS._demoted("NC13", False, set(), st))        # not scraped anyway

    def test_no_low_supply_card_for_a_demoted_cluster(self):
        status = {"clusters": {"C3": {"low": True, "production": False, "not_vertical": True, "usable": 3, "threshold": 14},
                               "C5": {"low": True, "production": True, "usable": 3, "threshold": 14}}}
        ids = [t["id"] for t in SS.bot_tasks(status)]
        self.assertIn("sources:C5:SOURCE_SUPPLY_LOW", ids)
        self.assertNotIn("sources:C3:SOURCE_SUPPLY_LOW", ids)


class Feeders(Base):
    SRC = {"source_clusters": {"discovered": {"NC13": {"live": True, "examples": [{"handle": "@a"}]},
                                              "NC15": {"live": True, "examples": [{"handle": "@b"}]}},
                               "merged": {"NC15": {"into": "C5"}}, "archived": {}},
           "source_supply": {}, "stage_a_hold": {}, "workspace": {"a": {}, "b": {}}}

    def test_open_ground_is_no_next_stage_a_cluster_when_on(self):
        self.assertEqual([s["cluster"] for s in SR.next_short(self.SRC)], ["NC13", "NC15"])   # off = as before
        settings({"vert_feeders": True})
        self.assertEqual([s["cluster"] for s in SR.next_short(self.SRC)], [])
        self.assertEqual(SR.feeders(self.SRC), [])


class Bank(Base):
    def _plan(self):
        m = {c: {"bank": {"weeks": {}, "have": {"usable": 30}}, "gate": {"pass": True, "miss": []}, "state": "watch"} for c in ("NC13", "C9")}
        o_m, o_c, o_main = CB.measure, getattr(CB, "comeback_moves", None), CB.main_posting
        CB.measure = lambda st, inp, now, main: m
        CB.main_posting = lambda *a, **k: {"C2", "C5"}
        CB.comeback_moves = lambda st, inp, now, mm, main: [{"kind": "revive", "cluster": "C9", "to": "bank", "why": "x", "evidence": {}}]
        try:
            _, moves = CB.plan_moves({"merged": {}}, {}, NOW)
        finally:
            CB.measure, CB.main_posting = o_m, o_main
            if o_c is not None:
                CB.comeback_moves = o_c
        return moves

    def test_only_verticals_enter_the_bank_when_on(self):
        self.assertEqual(sorted(m["cluster"] for m in self._plan() if m["to"] == "bank"), ["C9", "C9", "NC13"])   # off = as before: enter + revive
        settings({"vert_bank_entry": True})
        self.assertEqual([m for m in self._plan() if m["to"] == "bank"], [])


if __name__ == "__main__":
    unittest.main()
