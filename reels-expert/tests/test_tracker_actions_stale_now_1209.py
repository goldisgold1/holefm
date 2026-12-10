"""Regression tests for stale card['now'] on System Tracker cards when a check turns red again."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))


def _load_ta(state_dir: Path):
    old_root = os.environ.get("ST_ROOT")
    old_state = os.environ.get("ST_STATE_DIR")
    os.environ["ST_ROOT"] = str(ROOT)
    os.environ["ST_STATE_DIR"] = str(state_dir)
    try:
        spec = importlib.util.spec_from_file_location("ta_stale_now_test", ROOT / "core" / "tracker_actions.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if old_root is None:
            os.environ.pop("ST_ROOT", None)
        else:
            os.environ["ST_ROOT"] = old_root
        if old_state is None:
            os.environ.pop("ST_STATE_DIR", None)
        else:
            os.environ["ST_STATE_DIR"] = old_state


def _box(status: str, face: str, since: str = "2026-12-09T01:00:00+00:00"):
    return {
        "label": "Analyst reads",
        "owner": "Analyst",
        "status": status,
        "face": face,
        "since": since,
        "since_ict": "Dec 9 08:00",
        "evidence": {"n": 27},
        "runbook": "Do reads",
    }


class TestTrackerActionsStaleNow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ta_now_1209_"))
        self.TA = _load_ta(self.tmp)
        self.t0 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)

    def test_1_red_after_grey_clears_stale_now(self):
        self.TA.run({"analyst_reads": _box("red", "10 due today, last read 5 h ago")}, now=self.t0)
        s_grey = self.TA.run(
            {"analyst_reads": _box("grey", "not measured: the reads-due list is 10 h old")},
            now=self.t0 + timedelta(minutes=5),
        )
        c_grey = {c["check"]: c for c in s_grey["cards"]}["analyst_reads"]
        self.assertEqual(c_grey["now"], {"status": "grey", "face": "not measured: the reads-due list is 10 h old"})

        s_red = self.TA.run(
            {"analyst_reads": _box("red", "27 due today, last read 15 h ago")},
            now=self.t0 + timedelta(minutes=10),
        )
        c_red = {c["check"]: c for c in s_red["cards"]}["analyst_reads"]
        self.assertEqual(c_red["face"], "27 due today, last read 15 h ago")
        self.assertIsNone(c_red["now"])

    def test_2_yellow_and_green_keep_now_until_closed(self):
        self.TA.run({"analyst_reads": _box("red", "10 due today")}, now=self.t0)
        s_y = self.TA.run({"analyst_reads": _box("yellow", "1 due today")}, now=self.t0 + timedelta(minutes=5))
        self.assertEqual(s_y["cards"][0]["now"], {"status": "yellow", "face": "1 due today"})
        self.assertEqual(s_y["cards"][0]["greens"], 0)

        s_g1 = self.TA.run({"analyst_reads": _box("green", "0 due")}, now=self.t0 + timedelta(minutes=10))
        self.assertEqual(s_g1["cards"][0]["now"], {"status": "green", "face": "0 due"})
        self.assertEqual(s_g1["cards"][0]["greens"], 1)

        s_g2 = self.TA.run({"analyst_reads": _box("green", "0 due")}, now=self.t0 + timedelta(minutes=15))
        self.assertEqual(s_g2["cards"], [])
        raw = json.loads((self.tmp / "system_tracker_actions.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["cards"]["analyst_reads"]["state"], "closed")
        self.assertIsNone(raw["cards"]["analyst_reads"].get("now"))

    def test_3_preexisting_stale_now_in_store_cleared_on_red_run(self):
        store = {
            "v": 1,
            "cards": {
                "analyst_reads": {
                    "id": "TR-analyst_reads",
                    "check": "analyst_reads",
                    "state": "open",
                    "opened_at": "2026-12-09T01:00:00+00:00",
                    "acks": [],
                    "now": {"status": "grey", "face": "not measured: the reads-due list is 10 h old"},
                }
            },
            "wakes": [],
            "acks": [],
        }
        (self.tmp / "system_tracker_actions.json").write_text(json.dumps(store), encoding="utf-8")
        s = self.TA.run({"analyst_reads": _box("red", "27 due today, last read 15 h ago")}, now=self.t0)
        self.assertIsNone(s["cards"][0]["now"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
