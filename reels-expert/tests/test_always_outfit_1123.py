"""outfit-1123 (Vincent Nov 23: "Swap starts now", "Dont drop add 2-3 us cues"): a kept frame wears a persona-wardrobe outfit
(image 4) and keeps its US cues; no ready outfit = source outfit stays, flagged; the switch off = today's keep."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import usr_frame as UF  # noqa: E402

CUES = [{"family": "us_cue", "label": "DoorDash bag", "prompt": "a DoorDash bag on the counter", "refs": []},
        {"family": "us_cue", "label": "US plate", "prompt": "a US license plate", "refs": []}]
OUTFIT = {"id": "LK-217fdb356c", "tag": "Gray off-shoulder jersey + white shorts", "description": "gray off-shoulder jersey, white shorts"}


class Outfit(unittest.TestCase):
    def setUp(self):
        self.orig = (UF.build_audit, UF._queue_edit, UF._wardrobe_pick, UF.config, UF._source_us)
        UF.build_audit = lambda card, d, **k: {"keep": [{"family": "outfit", "label": "the source's own outfit"}, {"family": "background", "label": "scene"}],
                                               "changes": list(CUES), "picks": {}}
        UF._queue_edit = lambda au, d: None
        UF._source_us = lambda card: (80, 75)
        self.cfg = {"always_outfit": True, "swap_image_model": "nano_banana_2_1"}
        UF.config = lambda d=None: self.cfg

    def tearDown(self):
        UF.build_audit, UF._queue_edit, UF._wardrobe_pick, UF.config, UF._source_us = self.orig

    def run_keep(self):
        au = {"audit_id": "A1", "flags": []}
        UF._skill_keep(au, {"log": []}, {"profile_id": "p"}, 80)
        return au

    def test_kept_frame_wears_persona_outfit_and_keeps_cues(self):
        UF._wardrobe_pick = lambda card: OUTFIT
        au = self.run_keep()
        a = au["audit"]
        fams = [c["family"] for c in a["changes"]]
        self.assertEqual(fams, ["outfit", "us_cue", "us_cue"])
        self.assertEqual(a["picks"]["outfit"], "LK-217fdb356c")
        self.assertNotIn("outfit", [k["family"] for k in a["keep"]])
        self.assertIn("background", [k["family"] for k in a["keep"]])
        self.assertEqual(a["policy"], "persona_outfit_keep_scene_add_cues")
        prompt = UF._skill_swap_prompt_m1(a, [])
        self.assertIn("Dress her in the outfit from image 4", prompt)
        self.assertIn("DoorDash", prompt)
        self.assertIn("scene and lighting exactly as in image 1", prompt)

    def test_no_ready_outfit_keeps_source_and_flags(self):
        UF._wardrobe_pick = lambda card: None
        au = self.run_keep()
        self.assertIn("usr_no_persona_outfit", au["flags"])
        self.assertEqual(au["audit"]["policy"], "skill_flow_keep_add_cues")

    def test_switch_off_is_todays_keep(self):
        self.cfg["always_outfit"] = False
        UF._wardrobe_pick = lambda card: OUTFIT
        au = self.run_keep()
        self.assertEqual([c["family"] for c in au["audit"]["changes"]], ["us_cue", "us_cue"])


if __name__ == "__main__":
    unittest.main()
