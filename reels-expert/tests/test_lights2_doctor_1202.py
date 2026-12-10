"""lights2-1202, doctor part (patch B). Stubs and temp folders only; nothing live is read or written.
  R1 C-LH18: the re-check of the credit-floor cause is named for what it reads (a render attached in 24 h), never "credits_ok"
  B1 C-LH05 (A35): doctor.json "bottleneck" = the goal loop's ONE tightest-step mark; no mark / stale mark = step None with the reason
  B2 C-LH31 (A36): the red list folds causes first seen 14+ days ago into one "known since" row, owners kept; cleared causes leave it
  B3 C-LH10: the doctor names a stopped System Tracker (one code cause); a fresh tracker = nothing
  B4 a doctor run on a temp state writes both fields and never reads the live tracker
Run: .venv/bin/python -m unittest tests.test_lights2_doctor_1202"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
TMP = Path(tempfile.mkdtemp(prefix="doc-lights2-"))
_saved = os.environ.get("DOCTOR_STATE_DIR")
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
try:
    spec = importlib.util.spec_from_file_location("dr_lights2", REPO / "core" / "doctor.py")
    DR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(DR)
finally:
    if _saved is None:
        os.environ.pop("DOCTOR_STATE_DIR", None)
    else:
        os.environ["DOCTOR_STATE_DIR"] = _saved
NOW = datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc)


def iso(h):
    return (NOW - timedelta(hours=h)).isoformat()


class Rename(unittest.TestCase):
    def test_r1_credit_floor_recheck_is_named_for_what_it_reads(self):
        c = next(x for x in DR.CAUSES if x["id"] == "credits_floor")
        self.assertEqual(c["recheck"], "render_attached_24h")
        src = (REPO / "core" / "doctor.py").read_text(encoding="utf-8")
        self.assertNotIn('"credits_ok"', src)


class Bottleneck(unittest.TestCase):
    def gl(self, *rows):
        return {"models": {mid: {"order": {"step": "review"}, "tight": t} for mid, t in rows}}

    def test_b1_the_goal_loop_mark_is_the_one_bottleneck(self):
        b = DR.bottleneck_from(self.gl(("M1", {"step": "posted", "title": "Reels posted", "text": "2 of 21 this week", "name": "Scarlett",
                                                "at": iso(0.5)})), NOW)
        self.assertEqual((b["step"], b["model"], b["title"]), ("posted", "M1", "Reels posted"))
        self.assertTrue(b["fresh"])

    def test_b1_no_mark_names_no_step(self):
        b = DR.bottleneck_from(self.gl(("M1", None)), NOW)
        self.assertIsNone(b["step"])
        self.assertIn("not recorded", b["why"])
        self.assertIsNone(DR.bottleneck_from({}, NOW)["step"])

    def test_b1_stale_mark_names_no_step(self):
        b = DR.bottleneck_from(self.gl(("M1", {"step": "views", "title": "Views", "at": iso(5)})), NOW)
        self.assertIsNone(b["step"])
        self.assertEqual(b["stale_step"], "views")
        self.assertIn("older than", b["why"])

    def test_b1_first_model_named_every_model_listed(self):
        b = DR.bottleneck_from(self.gl(("M2", {"step": "sources", "at": iso(1)}), ("M1", {"step": "posted", "at": iso(1)})), NOW)
        self.assertEqual(b["model"], "M1")
        self.assertEqual(set(b["models"]), {"M1", "M2"})


class RedList(unittest.TestCase):
    def test_b2_old_reds_fold_into_one_known_since_row(self):
        cs = [{"id": "a", "owner": "Elle", "n": 2, "first_seen": iso(24 * 20), "label": "x"},
              {"id": "b", "owner": "code", "n": 1, "first_seen": iso(24 * 15), "label": "y"},
              {"id": "c", "owner": "producer", "n": 3, "first_seen": iso(24 * 2), "label": "z"},
              {"id": "d", "owner": "Vincent", "n": 1, "first_seen": iso(24 * 30), "label": "w", "cleared": True}]
        rows = DR.red_list(cs, NOW)
        self.assertEqual([r["id"] for r in rows], ["c", "known_since"])
        fold = rows[-1]
        self.assertEqual(fold["owners"], ["Elle", "code"])
        self.assertEqual(fold["ids"], ["a", "b"])
        self.assertTrue(fold["label"].startswith("2 known reds since"))
        self.assertEqual(fold["n"], 3)

    def test_b2_nothing_old_no_fold(self):
        rows = DR.red_list([{"id": "c", "owner": "producer", "first_seen": iso(5)}], NOW)
        self.assertEqual([r["id"] for r in rows], ["c"])


class PaidHoldOwner(unittest.TestCase):
    def test_h05_the_analysts_pre_publish_read_still_wakes_during_a_payment_pause(self):
        now = NOW
        items = [{"source": "ask", "ref": "r1", "bot": "analyst", "age_h": 9, "text": "No read saved for the final", "model": "M1"},
                 {"source": "ask", "ref": "r2", "bot": "publisher", "age_h": 9, "text": "queued, waiting", "model": "M1"}]
        cs = DR.group(items, now)
        woken = []
        fns = {"wake": lambda key, bot, ref, note: woken.append(bot) or True, "card": lambda *a: True, "now": now}
        DR.route(cs, {"paid_paused": ["zernio"]}, {}, fns)
        self.assertIn("analyst", woken)
        self.assertNotIn("publisher", woken)
        self.assertEqual({c["id"] for c in cs if c.get("held_for_payment")}, {"parked:publisher"})


class TrackerWatch(unittest.TestCase):
    def test_b3_stopped_tracker_is_one_code_cause(self):
        cs = DR.tracker_watch({"generated_at": iso(2)}, NOW)
        self.assertEqual([(c["id"], c["owner"]) for c in cs], [("tracker_stale", "code")])
        self.assertIn("120 min", cs[0]["label"])
        self.assertEqual(DR.tracker_watch(None, NOW)[0]["id"], "tracker_stale")

    def test_b3_fresh_tracker_is_quiet(self):
        self.assertEqual(DR.tracker_watch({"generated_at": iso(0.1)}, NOW), [])

    def test_b4_stub_run_reads_no_live_tracker(self):
        self.assertEqual(DR.tracker_watch_causes(NOW), [])


if __name__ == "__main__":
    unittest.main()
