"""Unit tests for Track 3 (DEV-05 + DEV-06):
- hole-cos MCP tool_day_shift_wake 5-arg week_clock.api fix
- Bird's-Eye SteerMap (core/chain_view.py + dashboard/assets/hole/birdseye.html)
- Daily auto-MIT duplicate overdue clone prevention (core/daily_mits.py)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, "/opt/hole-assistant-mcp")

import chain_view as CV
import daily_mits as DM


class TestDayShiftWakeFix(unittest.TestCase):
    def test_set_wake_calls_week_clock_api_with_five_args(self):
        import assistant_mcp as AM

        calls = []

        def fake_api(method, path, q, body, person):
            calls.append((method, path, q, body, person))
            return {"ok": True, "date": body.get("date"), "wake": body.get("time")}, 200

        with mock.patch("week_clock.api", side_effect=fake_api), \
             mock.patch.object(AM, "_audit"), \
             mock.patch.object(AM, "_bump_hud_refresh"):
            res = AM.tool_day_shift_wake("ceo", "Vincent", {"mode": "set_wake", "wake_time": "08:30"})

        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("wake_time"), "08:30")
        self.assertEqual(len(calls), 1)
        method, path, q, body, person = calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/api/week-clock")
        self.assertEqual(q, {})
        self.assertEqual(body.get("op"), "wake")
        self.assertEqual(body.get("time"), "08:30")
        self.assertEqual(person, "Vincent")


class TestChainViewUpgrades(unittest.TestCase):
    def _sample_src(self):
        return {
            "stats": {
                "lines": {"M1": [{"key": "sources", "value": None, "state": "red"}, {"key": "pvr", "value": None, "state": "red"}]},
                "gold": {"done": 2, "target": 12},
            },
            "scorecard": {
                "scorecard": [
                    {"key": "new_creators", "value": 0, "value_label": "0 this week", "status": "red"},
                    {"key": "accounts", "value": 0, "value_label": "2 live · 0/2 spares", "status": "red"},
                    {"key": "reels", "value": 36, "value_label": "8 of 40 (36% of due)", "status": "red"},
                    {"key": "posts", "value": 50, "value_label": "1 of 2 on time", "status": "red"},
                    {"key": "tests", "value": None, "value_label": "Not measured", "status": "grey"},
                    {"key": "questions", "value": 21, "value_label": "6 of 29 on time", "status": "red"},
                ],
            },
            "tracker": {
                "boxes": {
                    "labels_health": {"status": "yellow", "face": "Gemini paused by the owner (state/.gemini_paused): Reel descriptions wait"},
                    "stagea_ready": {"status": "green", "value": 5},
                    "source_supply": {"status": "green", "face": "38 fresh C5 source Reels left, 30 needed this week", "value": 126.7},
                    "autopilot_questions": {"status": "red", "value": 2, "face": "2 waiting on you: Facebook trials FB2, FB3"},
                    "stories": {"status": "yellow", "value": 7.3, "face": "7 days of Stories ready (target 14) · result: 0.0"},
                    "carousels": {"status": "yellow", "value": 3, "face": "3 posted in 7 days (target 6) · result: C3"},
                }
            },
            "labeller": {"agent_on": True, "live_on": True, "labels_count": 2880, "queue_batches": 43},
            "creators_14d": {"added_14d": 0, "total": 49},
            "stories_data": {"approved": 71, "waiting_review": 6, "min_days_left": 7.3, "target_days": 14},
            "carousels_data": {"queued": 3, "waiting_review": 3},
            "plan": {"blocks": {}, "rolled": {}},
        }

    def test_stations_upgraded_fields(self):
        now = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
        out = CV.build("Vincent", self._sample_src(), now=now)
        by_key = {s["key"]: s for s in out["stations"]}

        # 1. Stories & Carousels stations exist
        self.assertIn("stories", by_key)
        self.assertEqual(by_key["stories"]["label"], "Stories")
        self.assertEqual(by_key["stories"]["n"], "71")
        self.assertIn("14d picker", by_key["stories"]["sub"])

        self.assertIn("carousels", by_key)
        self.assertEqual(by_key["carousels"]["label"], "Carousels")
        self.assertEqual(by_key["carousels"]["n"], "3")
        self.assertEqual(by_key["carousels"]["unit"], "queued")

        # 2. Scoring shows live HoleBot Labeller, never stale Gemini paused
        self.assertEqual(by_key["scoring"]["state"], "ok")
        self.assertIn("Labeller", by_key["scoring"]["sub"])
        self.assertNotIn("gemini", by_key["scoring"]["sub"].lower())

        # 3. Clusters renamed to Verticals
        self.assertEqual(by_key["clusters"]["label"], "Verticals")

        # 4. Sources & Decisions have real counts (not "?" / "not on record")
        self.assertEqual(by_key["sources"]["n"], "38")
        self.assertEqual(by_key["sources"]["unit"], "of 30")
        self.assertNotEqual(by_key["sources"]["sub"], CV.NA)

        self.assertEqual(by_key["decisions"]["n"], "2")
        self.assertEqual(by_key["decisions"]["unit"], "waiting")
        self.assertNotEqual(by_key["decisions"]["sub"], CV.NA)

        # 5. Creators uses biweekly 14-day cadence (not false red on 7-day 20-creator target)
        self.assertIn("14d", by_key["creators"]["sub"])
        self.assertIn("biweekly", by_key["creators"]["sub"])
        self.assertNotEqual(by_key["creators"]["state"], "red")


class TestBirdseyeHtml(unittest.TestCase):
    def test_html_contains_stories_carousels_and_zoom_v3_and_valid_js(self):
        html = (ROOT / "dashboard" / "assets" / "hole" / "birdseye.html").read_text(encoding="utf-8")
        self.assertIn("birdseye-zoom-v3", html)
        self.assertIn("mode = 'fit'", html)
        self.assertIn("x.key === 'stories' || x.key === 'carousels'", html)
        self.assertNotIn("All 12 steps and every number", html)

        scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertGreaterEqual(len(scripts), 3)
        for js in scripts:
            fd, tmp = tempfile.mkstemp(suffix=".js")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(js)
            try:
                r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"node --check failed: {r.stderr}")
            finally:
                os.unlink(tmp)


class TestDailyMitsAntiClone(unittest.TestCase):
    def test_bad_text_blocks_retired_20_creators_rule(self):
        reason = DM.bad_text("Add 20 new creators on Sourcing (0 of 20 added this week)", "2026-12-07")
        self.assertIsNotNone(reason)
        self.assertIn("biweekly", reason.lower())

    def test_auto_set_retires_prior_day_unedited_bot_clones(self):
        archived_ids = []
        saved_calls = []

        class FakeWM:
            def day_mit_tasks(self, person, day):
                return []

            def prior_bot_mit_tasks(self, person, day):
                return [
                    {
                        "id": "old-clone-1",
                        "title": "Get the reads back with Elle: no test can be judged until the Pixel reads return",
                        "holefmMitBy": "COS",
                        "holefmMitText": "Get the reads back with Elle: no test can be judged until the Pixel reads return",
                        "scheduledStart": "2026-12-06",
                        "status": "Scheduled",
                        "priority": "mit",
                    },
                    {
                        "id": "manual-keep-1",
                        "title": "Get the reads back with Elle: no test can be judged until the Pixel reads return",
                        "holefmMitBy": "",
                        "scheduledStart": "2026-12-06",
                        "status": "Scheduled",
                        "priority": "mit",
                    },
                ]

            def archive_mit_task(self, person, task):
                archived_ids.append(task["id"])

            def bot_mit_save(self, person, day, text, by, why, slot, cur):
                saved_calls.append((person, day, text, slot))
                return "new-id-1"

        old_mod = DM._WM["mod"]
        DM._WM["mod"] = FakeWM()
        try:
            d = {}
            res = DM._set(
                "Vincent",
                "2026-12-07",
                {1: {"text": "Get the reads back with Elle: no test can be judged until the Pixel reads return", "why": "test"}},
                "auto",
                d,
                dry=False,
            )
        finally:
            DM._WM["mod"] = old_mod

        self.assertEqual(archived_ids, ["old-clone-1"])
        self.assertEqual(len(saved_calls), 1)
        self.assertEqual(len(res["saved"]), 1)


if __name__ == "__main__":
    unittest.main()
