"""lights2-1202 patch C on the System Tracker. Temp folders only; nothing live is read or written.
  C-LH16 burners: red under 2 burners that can work (cooling down / needs sign-in do not count); a stale list with 2+ is not measured
  C-LH03 part lights: 29 audit parts, each its one number; unmapped = grey with why; never green without a number
  C-LH05 the tracker's bottleneck is the doctor's field; no step named says why; the old queue pick is kept aside
Run: .venv/bin/python -m unittest tests.test_lights2_tracker_c_1202"""
import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("st_lights2c_under_test", ROOT / "core" / "system_tracker.py")
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)


def pool(status, listed_h=0.1, n=None):
    d = Path(tempfile.mkdtemp(prefix="lights2c_"))
    ids = list(status)[: n] if n else list(status)
    (d / "burner_pool.json").write_text(json.dumps({"profiles": [{"id": i, "name": f"Burner {i}"} for i in ids],
                                                    "status": status, "listed_at": time.time() - listed_h * 3600}))
    return d


class Burners(unittest.TestCase):
    def setUp(self):
        self._st = ST.STATE

    def tearDown(self):
        ST.STATE = self._st

    def box(self, d):
        ST.STATE = d
        return ST.CHECKS["burners"](ST.Ctx(), {})

    def test_one_burner_is_red(self):
        r = self.box(pool({"a": {"used_at": 1}}))
        self.assertEqual((r["status"], r["value"]), ("red", 1), r)
        self.assertIn("1 of 1 burner(s) can work (need 2)", r["face"])

    def test_two_ready_is_green(self):
        r = self.box(pool({"a": {}, "b": {}}))
        self.assertEqual((r["status"], r["value"]), ("green", 2), r)

    def test_blocked_and_cooling_do_not_count(self):
        now = time.time()
        r = self.box(pool({"a": {}, "b": {"blocked": {"at": now - 60, "reason": "login_required"}}, "c": {"cooldown_until": now + 600}}))
        self.assertEqual((r["status"], r["value"]), ("red", 1), r)
        self.assertIn("needs sign-in", r["face"])
        self.assertIn("cooling down", r["face"])

    def test_stale_list_with_two_is_not_measured(self):
        r = self.box(pool({"a": {}, "b": {}}, listed_h=30))
        self.assertEqual(r["status"], "grey", r)

    def test_no_file_is_red(self):
        ST.STATE = Path(tempfile.mkdtemp())
        r = ST.CHECKS["burners"](ST.Ctx(), {})
        self.assertEqual(r["status"], "red", r)


class PartLights(unittest.TestCase):
    def test_29_parts_one_row_each(self):
        rows = ST.part_lights({})
        self.assertEqual(len(rows), 29)
        self.assertEqual(len({r["part"] for r in rows}), 29)

    def test_never_green_without_a_number(self):
        boxes = {"ig_posting": {"status": "green", "value": None, "face": "x"},
                 "upstream": {"status": "green", "value": 3, "face": "y", "since": "2026-12-01T00:00:00+00:00"},
                 "results_feed": {"status": "grey", "value": 24, "face": "stale", "phase": "stale_input"}}
        rows = {r["part"]: r for r in ST.part_lights(boxes, None)}
        self.assertEqual(rows["9"]["status"], "grey")
        self.assertEqual((rows["1"]["status"], rows["1"]["number"]), ("green", 3))
        self.assertEqual(rows["10"]["status"], "grey")
        self.assertEqual(rows["2"]["status"], "grey")        # its box did not run
        self.assertEqual(rows["6"]["status"], "grey")        # no render on record
        self.assertTrue(rows["4"]["face"].startswith("no output number yet"))
        self.assertFalse([r for r in rows.values() if r["status"] == "green" and r["number"] is None])

    def test_a_yellow_box_without_a_number_is_grey_a_red_stays_red(self):
        rows = {r["part"]: r for r in ST.part_lights({"holefm_tools": {"status": "yellow", "value": None, "face": "up"},
                                                       "pixel_phone": {"status": "red", "value": None, "face": "not confirmed"}})}
        self.assertEqual((rows["G"]["status"], rows["H"]["status"]), ("grey", "red"))

    def test_part_d_counts_the_parts_with_a_number(self):
        rows = {r["part"]: r for r in ST.part_lights({"upstream": {"status": "red", "value": 1, "face": "x"}})}
        self.assertEqual((rows["D"]["status"], rows["D"]["number"]), ("red", 1))
        self.assertIn("1 of 28", rows["D"]["face"])

    def test_overstating_boxes_are_not_mapped(self):
        src = {r["source"] for r in ST.part_lights({})}
        # lights3-1202 C-LH46: traced_sales left this list: it now splits traced exactly / guessed / estimate (tests.test_l3_tracker_1202 T1)
        for b in ("publisher", "gen_tools", "prepub_audit", "market_store", "chatbot", "margin", "spend_caps", "adspower", "sale_feed", "doctor_alive"):
            self.assertNotIn(b, src)

    def test_render_light(self):
        rows = {r["part"]: r for r in ST.part_lights({}, time.time() - 60 * 3600)}
        self.assertEqual(rows["6"]["status"], "red")
        rows = {r["part"]: r for r in ST.part_lights({}, time.time() - 3600)}
        self.assertEqual(rows["6"]["status"], "green")


class Bottleneck(unittest.TestCase):
    def test_doctor_field_in_the_page_shape(self):
        b = ST.doctor_bottleneck({"bottleneck": {"step": "posted", "title": "Reels posted", "text": "2 of 21", "owner": "publisher",
                                                  "at": "2026-12-02T00:00:00+00:00", "model": "M1"}})
        self.assertEqual((b["label"], b["face"], b["owner"], b["source"]), ("Reels posted", "2 of 21", "publisher", "doctor"))
        self.assertEqual(b["path"], [])

    def test_no_step_says_why(self):
        b = ST.doctor_bottleneck({"bottleneck": {"step": None, "why": "the goal loop has not recorded a tightest step yet"}})
        self.assertEqual(b["label"], "Not named yet")
        self.assertIn("not recorded", b["face"])
        self.assertEqual(ST.doctor_bottleneck(None)["label"], "Not named yet")


if __name__ == "__main__":
    unittest.main()
