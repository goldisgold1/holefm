"""lights2-1202 (C-LH42, C-LH43): two tracker lights that read old stores.
  C-LH42 the Stage A readiness light (and the Board's Reserves box, which reads its value) counted the old cluster stores, so the
         approved vertical V-1 (94 usable Reels) was invisible: in verticals mode it counts what the Stage A picker itself offers per
         live model; stale bank = not measured; unreadable = not measured; outside verticals mode the old light stands.
  C-LH43 "Step 2 Positioning" showed done from the pinned operating_state journey while Scarlett's first position is still on test:
         done only when every live model's position passed.
Temp folders and hooks only; nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_lights2_tracker_1202"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("st_lights2_under_test", ROOT / "core" / "system_tracker.py")
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)

NAMES = {"V-1": "Talking · Says it raw", "C2": "Talking · Near-stranger", "C5": "Talking · Direct address"}
PROD = [{"vertical": "C2", "why": "passed or in Production for her"}, {"vertical": "C5", "why": "passed or in Production for her"}]


def vin(*models):
    return {"names": NAMES, "per": {mid: {"name": nm, "ready": ready, "skipped": sk} for mid, nm, ready, sk in models}}


def tmp_state(bank_age_h=0.5):
    d = Path(tempfile.mkdtemp(prefix="lights2_st_"))
    f = d / "source_clusters.json"
    f.write_text(json.dumps({"discovered": {"NC9": {"live": True}}, "archived": {}}))
    (d / "source_supply.json").write_text(json.dumps({"clusters": {"NC9": {"usable": 0, "in_use": 0, "threshold": 14}}}))
    (d / "stage_a_hold.json").write_text(json.dumps({"keep": [], "old": []}))
    t = time.time() - bank_age_h * 3600
    os.utime(f, (t, t))
    return d


class StageAReadyVerticals(unittest.TestCase):
    def setUp(self):
        self._st, self._hook = ST.STATE, ST.STAGEA_VERT_HOOK

    def tearDown(self):
        ST.STATE, ST.STAGEA_VERT_HOOK = self._st, self._hook

    def run_check(self, hook, bank_age_h=0.5):
        ST.STATE = tmp_state(bank_age_h)
        ST.STAGEA_VERT_HOOK = hook
        return ST.CHECKS["stagea_ready"](ST.Ctx(), {"green_at": 2})

    def test_v1_ready_is_counted(self):
        r = self.run_check(lambda: vin(("M1", "Scarlett", [("V-1", 94)], PROD)))
        self.assertEqual((r["status"], r["value"]), ("yellow", 1), r)
        self.assertIn("Talking · Says it raw 94 usable", r["face"])
        self.assertIn("in Production for her", r["face"])
        self.assertNotIn("NC9", r["face"])   # the old cluster store is not read

    def test_none_ready_is_red_and_says_why(self):
        sk = PROD + [{"vertical": "V-1", "why": "failed for her"}]
        r = self.run_check(lambda: vin(("M1", "Scarlett", [], sk)))
        self.assertEqual((r["status"], r["value"]), ("red", 0), r)
        self.assertIn("Talking · Says it raw: failed for her", r["face"])

    def test_two_ready_is_green(self):
        r = self.run_check(lambda: vin(("M1", "Scarlett", [("V-1", 94), ("V-2", 40)], PROD)))
        self.assertEqual((r["status"], r["value"]), ("green", 2), r)

    def test_the_model_that_runs_out_first_sets_the_light(self):
        r = self.run_check(lambda: vin(("M1", "Scarlett", [("V-1", 94), ("V-2", 40)], []), ("M3", "Vivian", [], PROD)))
        self.assertEqual((r["status"], r["value"]), ("red", 0), r)
        self.assertIn("Vivian: 0", r["face"])

    def test_stale_bank_is_not_measured_never_green(self):
        r = self.run_check(lambda: vin(("M1", "Scarlett", [("V-1", 94), ("V-2", 40)], [])), bank_age_h=9)
        self.assertEqual(r["status"], "grey", r)
        self.assertEqual(r.get("status_raw"), "green")
        self.assertIn("not measured", r["face"])

    def test_no_live_model_is_grey(self):
        r = self.run_check(lambda: {"names": NAMES, "per": {}})
        self.assertEqual(r["status"], "grey", r)

    def test_unreadable_is_grey_never_the_old_store(self):
        def boom():
            raise ValueError("bank unreadable")
        r = self.run_check(boom)
        self.assertEqual(r["status"], "grey", r)
        self.assertIn("not measured", r["face"])

    def test_outside_verticals_mode_the_old_light_stands(self):
        r = self.run_check(lambda: None)
        self.assertEqual(r["status"], "red", r)
        self.assertIn("NC9 0/14", r["face"])


class Step2Positioning(unittest.TestCase):
    def setUp(self):
        self._hook, self._biz, self._note = ST.POS_HOOK, ST.biz, ST._cache_note
        journey = {"journey": [{"n": 2, "name": "Positioning", "state": "done", "progress": {}}]}
        ST.biz = lambda cx: journey
        ST._cache_note = lambda cx: ("hole.fm operating state read 1 min ago", None)

    def tearDown(self):
        ST.POS_HOOK, ST.biz, ST._cache_note = self._hook, self._biz, self._note

    def box(self, hook):
        ST.POS_HOOK = hook
        return ST.ladder_step(ST.Ctx(), {"params": {"step": "2"}})

    def test_journey_done_but_position_on_test_is_not_done(self):
        r = self.box(lambda: {"live": ["Scarlett"], "positions": [{"model": "Scarlett", "pos": "POS-01", "status": "testing"}]})
        self.assertEqual(r["status"], "yellow", r)
        self.assertNotIn("done", r["face"])
        self.assertNotIn("POS-01", r["face"])   # no codes on screen

    def test_every_live_position_passed_is_done(self):
        r = self.box(lambda: {"live": ["Scarlett"], "positions": [{"model": "Scarlett", "status": "passed"}]})
        self.assertEqual(r["status"], "green", r)
        self.assertTrue(r["face"].startswith("done"))

    def test_one_live_model_without_a_passed_position_holds_it(self):
        r = self.box(lambda: {"live": ["Scarlett", "Vivian"], "positions": [{"model": "Scarlett", "status": "passed"}]})
        self.assertEqual(r["status"], "red", r)
        self.assertIn("Vivian: position not set", r["face"])

    def test_failed_position_is_red(self):
        r = self.box(lambda: {"live": ["Scarlett"], "positions": [{"model": "Scarlett", "status": "failed"}]})
        self.assertEqual(r["status"], "red", r)

    def test_unreadable_is_grey(self):
        def boom():
            raise OSError("flight unreadable")
        r = self.box(boom)
        self.assertEqual(r["status"], "grey", r)

    def test_other_steps_unchanged(self):
        ST.POS_HOOK = lambda: (_ for _ in ()).throw(AssertionError("step 3 must not read positions"))
        ST.biz = lambda cx: {"journey": [{"n": 3, "name": "Qualify", "state": "done", "progress": {"done": 1}}]}
        r = ST.ladder_step(ST.Ctx(), {"params": {"step": "3"}})
        self.assertEqual(r["status"], "green", r)


if __name__ == "__main__":
    unittest.main()
