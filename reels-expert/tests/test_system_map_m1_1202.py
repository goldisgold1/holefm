"""cleanup-1202 C-LH23 (freeze-audit-1115 row 182, "the scraper box reads the wrong file"): the System Tracker's scraper box (system_map
m1) reads the Sourcing store (state/sourcing.json, core/sourcing: the one list of watched creators) and the competitor-scraping switch
(core/apify_intake.scrape_on, switches.market_scrape in upstream.json), never research_workspace.json (the old watchlist, retired
with the Add-sources box Nov 7). A switched-off scraper is "hold" with the reason, never "broken" (Vincent Dec 1: competitor scraping
on monthly rounds + triggers only).
 (1) 3 watched, newest read 1 h ago, switch on -> working, names 3 creators
 (2) newest read 6 days ago, switch on -> broken
 (3) switch off -> hold, "switched off"
 (4) a fresh research_workspace.json beside a stale sourcing.json -> still broken (the old file is not read)
 (5) removed and suggested creators are not counted as watched
Pure: a temp state folder (SM.STATE patched); nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_system_map_m1_1202"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import apify_intake as AI  # noqa: E402
import system_map as SM  # noqa: E402


def iso(hours_ago):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class M1(unittest.TestCase):
    def box(self, handles, switch_on=True, research=None):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d)
            (st / "sourcing.json").write_text(json.dumps({"handles": handles, "scraper": {"last_run_at": iso(2)}}), encoding="utf-8")
            (st / "upstream.json").write_text(json.dumps({"switches": {"market_scrape": switch_on}}), encoding="utf-8")
            if research is not None:
                (st / "research_workspace.json").write_text(json.dumps(research), encoding="utf-8")
            with mock.patch.object(SM, "STATE", st), mock.patch.object(AI, "SWITCH_HOOK", None), mock.patch.object(AI, "STATE", st):
                return SM.m1(SM.Ctx())

    @staticmethod
    def watched(*hours):
        return {f"h{i}": {"handle": f"h{i}", "status": "ok", "last_scrape": iso(h)} for i, h in enumerate(hours)}

    def test_1_fresh_reads_are_working(self):
        r = self.box(self.watched(1, 30, 50))
        self.assertEqual("working", r["status"])
        self.assertIn("3 creators", r["text"])

    def test_2_stale_reads_are_broken(self):
        self.assertEqual("broken", self.box(self.watched(6 * 24, 7 * 24))["status"])

    def test_3_switch_off_is_hold_not_broken(self):
        r = self.box(self.watched(6 * 24), switch_on=False)
        self.assertEqual("hold", r["status"])
        self.assertIn("switched off", r["text"])

    def test_4_old_watchlist_file_is_not_read(self):
        research = {"creators": {"a": {"last_scraped_at": iso(1)}, "b": {"last_scraped_at": iso(1)}}}
        self.assertEqual("broken", self.box(self.watched(6 * 24), research=research)["status"])

    def test_5_removed_and_suggested_creators_are_not_watched(self):
        hs = self.watched(1, 2)
        hs["gone"] = {"handle": "gone", "status": "ok", "last_scrape": iso(1), "removed_at": iso(3)}
        hs["idea"] = {"handle": "idea", "status": "suggested", "last_scrape": iso(1)}
        self.assertIn("2 creators", self.box(hs)["text"])


if __name__ == "__main__":
    unittest.main()
