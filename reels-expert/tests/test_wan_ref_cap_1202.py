"""audit1-1202 (PC Claude decision under Vincent's Dec 2 delegation; ledger: 93 of 93 Wan reference renders of 15 s or less attached,
the only one asked over 15 s, a 16.79 s source rendered at 17 s with first frame + identity images + source video, failed twice on
Higgsfield): config wan_ref_max_s caps every Wan 3.0 reference render by cutting the source window to its first wan_ref_max_s
seconds. Wan stays (Vincent Nov 30: "wan 3.0 can make video mroe than 15 second now so we dont have to route to kling4.0 anymore");
wan_max_s is untouched. Absent / None = off (today's reading). Stubs and temp files only: no render, no credits, no live state.
Run: .venv/bin/python -m unittest tests.test_wan_ref_cap_1202"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import engine_rule as ER        # noqa: E402
import higgsfield_step as HS    # noqa: E402
from tests.test_engine_wan_1128 import make_clip  # noqa: E402

LIVE = {"rules": [{"id": "R-ENGINE-WAN"}], "pending": []}
CAP = HS.config({"config": {"wan_max_s": 30, "wan_ref_max_s": 15}})
NOCAP = HS.config({"config": {"wan_max_s": 30}})
NAMES = {"M1": "Scarlett", "M2": "Vivian"}
OK_WAN = {"by": "Vincent", "words": "ok Wan for this one", "model": "wan3_0"}
OK_KLING = {"by": "Vincent", "words": "ok Kling for this one, the dance needs it", "model": "kling4_0"}


def pick(dur, cfg=CAP, ov=None, ok=None, mid="M1"):
    with mock.patch.object(ER, "_model_name", NAMES.get):
        return ER.choose(dur, cfg, ov, model_id=mid, ok=ok, table=LIVE)


class RefCap(unittest.TestCase):
    def test_setting_sits_next_to_wan_max_s_and_is_off_by_default(self):
        self.assertIn("wan_ref_max_s", HS.DEFAULTS)
        self.assertIsNone(HS.DEFAULTS["wan_ref_max_s"])
        self.assertEqual(HS.DEFAULTS["wan_max_s"], 15)
        self.assertEqual(float(CAP["wan_max_s"]), 30.0)

    def test_the_failed_16_79_s_source_is_cut_to_15_on_wan(self):
        p = pick(16.79)
        self.assertEqual(p["model"], "wan3_0")
        self.assertEqual(p["trim_to"], 15.0)
        self.assertEqual((p["lock"] or {}).get("allowed"), ["wan3_0"])
        self.assertIn("trimmed to 15", p["why"])

    def test_every_source_over_15_on_wan_is_cut(self):
        for d in (15.4, 15.9, 21.0, 29.6, 30.4):
            p = pick(d)
            self.assertEqual((p["model"], p["trim_to"]), ("wan3_0", 15.0), d)

    def test_15_s_or_less_is_not_cut(self):
        for d in (7.0, 14.9, 15.0):
            self.assertIsNone(pick(d)["trim_to"], d)

    def test_a_person_ok_for_wan_is_cut_too_and_kling_is_not(self):
        self.assertEqual(pick(20.0, ok=OK_WAN)["trim_to"], 15.0)
        p = pick(20.0, ok=OK_KLING)
        self.assertEqual(p["model"], "kling4_0")
        self.assertIsNone(p["trim_to"])

    def test_beyond_wans_limit_keeps_todays_choice(self):
        p = pick(40.0)
        self.assertNotEqual(p["model"], "wan3_0")
        self.assertIsNone(p["trim_to"])

    def test_without_the_setting_long_wan_is_not_cut(self):
        self.assertIsNone(pick(16.79, cfg=NOCAP)["trim_to"])

    def test_render_source_makes_a_15_s_clip_for_the_16_79_s_source(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            make_clip(src, 16.79)
            with mock.patch.object(HS, "CLIPS", Path(td) / "clips"), mock.patch.object(HS, "OUT_DIR", Path(td)), \
                    mock.patch.object(HS, "_pack_captions", lambda code: []), mock.patch.object(ER, "_model_name", NAMES.get), \
                    mock.patch.object(ER, "_table", lambda: LIVE):
                r = HS._render_source(src, "job-x|EC-1", "ABCDE", CAP, None, "M1", None)
                self.assertEqual(r["model"], "wan3_0")
                self.assertEqual(r["duration"], 15)
                self.assertAlmostEqual(r["info"]["duration_s"], 15.0, delta=0.12)
                self.assertAlmostEqual(r["info"]["original_duration_s"], 16.79, delta=0.12)
                self.assertAlmostEqual(HS.ffprobe(src)["duration_s"], 16.79, delta=0.12)   # the original is kept


if __name__ == "__main__":
    unittest.main()
