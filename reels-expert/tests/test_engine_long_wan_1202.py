"""launch1202 making C-MK03: R-ENGINE-WAN also locks Reels of 16-30 s once Wan makes them (state/higgsfield_step.json config
wan_max_s 30 since 2026-11-30T09:42:56Z; Vincent Nov 30 "wan 3.0 can make video mroe than 15 second now"). Before: over 16 s
"today's choice is kept, no lock", so a bot's video_model wish or a Kling render attached unchecked.
Stubs only: no render, no credits, no live state.
Run: .venv/bin/python -m unittest tests.test_engine_long_wan_1202"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import engine_rule as ER        # noqa: E402
import higgsfield_step as HS    # noqa: E402

LIVE = {"rules": [{"id": "R-ENGINE-WAN"}], "pending": []}
OFF = {"rules": [], "pending": []}
CFG30 = HS.config({"config": {"wan_max_s": 30}})
CFG15 = HS.config({})
NAMES = {"M1": "Scarlett", "M2": "Vivian"}
OK = {"by": "Vincent", "words": "ok Kling for this one, the dance needs it", "model": "kling4_0"}


def pick(dur, cfg=CFG30, ov=None, ok=None, mid="M1", table=LIVE):
    with mock.patch.object(ER, "_model_name", NAMES.get):
        return ER.choose(dur, cfg, ov, model_id=mid, ok=ok, table=table)


class LongWan(unittest.TestCase):
    def test_config_is_30(self):
        self.assertEqual(float(CFG30["wan_max_s"]), 30.0)

    def test_16_to_30_s_render_on_wan_locked(self):
        for d in (16.4, 21.0, 25.5, 29.6, 30.0, 30.4):
            p = pick(d)
            self.assertEqual(p["model"], "wan3_0", d)
            self.assertIsNone(p["trim_to"], d)
            self.assertEqual((p["lock"] or {}).get("allowed"), ["wan3_0"], d)

    def test_bot_wish_for_kling_on_a_long_source_is_refused(self):
        for ov in ("kling4_0", "motion_control"):
            p = pick(22.0, ov=ov)
            self.assertEqual(p["model"], "wan3_0", ov)
            self.assertIn("no person OK", p["why"])

    def test_person_ok_allows_kling_on_a_long_source(self):
        p = pick(22.0, ok=OK)
        self.assertEqual(p["model"], "kling4_0")
        self.assertEqual(p["lock"]["allowed"], ["kling4_0", "wan3_0"])

    def test_kling_render_of_a_long_wan_row_is_not_attached(self):
        p = pick(24.0)
        self.assertIsNotNone(ER.attach_problem("kling4_0", p["lock"]))
        self.assertIsNone(ER.attach_problem("wan3_0", p["lock"]))

    def test_beyond_wans_limit_keeps_todays_choice(self):
        p = pick(31.0)
        self.assertEqual((p["model"], p["why"].split(" (R-ENGINE-WAN")[0]), HS.choose_model(31.0, CFG30, None))
        self.assertIsNone(p["lock"])

    def test_wan_limit_15_keeps_the_old_reading(self):
        p = pick(16.4, cfg=CFG15)
        self.assertIsNone(p["lock"])
        self.assertTrue(p["over_16"])

    def test_other_model_and_rule_off_unchanged(self):
        for kw in ({"mid": "M2"}, {"table": OFF}):
            p = pick(22.0, ov="kling4_0", **kw)
            self.assertEqual((p["model"], p["why"]), HS.choose_model(22.0, CFG30, "kling4_0"), kw)
            self.assertIsNone(p["lock"])


if __name__ == "__main__":
    unittest.main()
