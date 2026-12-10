"""personalooks-1123: persona cues + hairstyle picture on the first frame; images numbered once (refs and prompt agree); the hair
look's words become her identity hair words."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import usr_frame as UF  # noqa: E402
import reel_factory as RF  # noqa: E402
import higgsfield_step as HS  # noqa: E402

TMP = Path(tempfile.mkdtemp())
for n in ("o.jpg", "h.jpg", "c.jpg"):
    (TMP / n).write_bytes(b"x")
LIB = {"entries": {
    "LK-aaaaaa0001": {"id": "LK-aaaaaa0001", "family": "outfit", "tag": "Gray jersey", "description": "gray jersey", "status": "active", "image": {"path": str(TMP / "o.jpg")}, "usr": {"uses": []}},
    "LK-aaaaaa0002": {"id": "LK-aaaaaa0002", "family": "hair", "tag": "Curtain bangs", "description": "long honey-brown waves with curtain bangs", "status": "active", "image": {"path": str(TMP / "h.jpg")}, "usr": {"uses": []}},
    "LK-aaaaaa0003": {"id": "LK-aaaaaa0003", "family": "us_item", "tag": "DoorDash bag", "description": "a DoorDash bag on the counter", "status": "active", "image": {"path": str(TMP / "c.jpg")}, "usr": {"uses": [1, 2]}},
    "LK-aaaaaa0004": {"id": "LK-aaaaaa0004", "family": "us_item", "tag": "US plate", "description": "a US license plate", "status": "active", "image": None, "usr": {"uses": []}},
    "LK-aaaaaa0005": {"id": "LK-aaaaaa0005", "family": "us_item", "tag": "Flag", "description": "a small US flag", "status": "active", "image": None, "usr": {"uses": [1, 2, 3, 4]}},
}}
PERSONA = {"wardrobe": "LK-aaaaaa0001", "hair_ref": "LK-aaaaaa0002", "cues": "LK-aaaaaa0003 LK-aaaaaa0004 LK-aaaaaa0005"}


class Looks(unittest.TestCase):
    def setUp(self):
        self.orig = (RF._lib, UF._persona, UF.config)
        RF._lib = lambda: LIB
        UF._persona = lambda card: PERSONA
        UF.config = lambda d=None: {"max_cues": 3, "always_outfit": True}

    def tearDown(self):
        RF._lib, UF._persona, UF.config = self.orig

    def audit(self):
        a = {"keep": [], "picks": {"outfit": "LK-aaaaaa0001"},
             "changes": [{"family": "outfit", "label": "Gray jersey", "library_id": "LK-aaaaaa0001", "prompt": "gray jersey"},
                         {"family": "us_cue", "label": "old cue", "prompt": "old cue"}, {"family": "us_cue", "label": "old 2", "prompt": "old 2"}]}
        return UF._with_persona_looks(a, {}, {})

    def test_persona_cues_replace_store_cues_least_used_first(self):
        a = self.audit()
        cues = [c["label"] for c in a["changes"] if c["family"] == "us_cue"]
        self.assertEqual(cues, ["US plate", "DoorDash bag"])   # 2 slots (the frame had 2), least used first; Flag waits
        self.assertNotIn("old cue", cues)

    def test_images_numbered_once_refs_and_prompt_agree(self):
        a = self.audit()
        keys = [k for k, _i, _e in UF.pick_images(a)]
        self.assertEqual(keys, ["outfit", "hair", "cue2"])   # US plate has no picture: words only
        p = UF._skill_swap_prompt_m1(a, [])
        self.assertIn("Dress her in the outfit from image 4", p)
        self.assertIn("Style her hair exactly like image 5", p)
        self.assertIn("DoorDash bag on the counter (as shown in image 6)", p)
        self.assertIn("a US license plate", p)
        self.assertNotIn("Copy the hair colour of image 2", p)

    def test_no_persona_looks_keeps_todays_prompt(self):
        UF._persona = lambda card: {}
        a = self.audit()
        p = UF._skill_swap_prompt_m1(a, [])
        self.assertIn("Copy the hair colour of image 2", p)
        self.assertIn("old cue", p)


class HairWords(unittest.TestCase):
    def test_persona_hair_becomes_identity_hair_words(self):
        orig = HS._persona_hair
        HS._persona_hair = lambda mid: "long honey-brown waves with curtain bangs"
        try:
            self.assertEqual(HS.brand_core()["hair"], "long honey-brown waves with curtain bangs")
        finally:
            HS._persona_hair = orig

    def test_no_hair_pick_keeps_bc01_words(self):
        orig = HS._persona_hair
        HS._persona_hair = lambda mid: None
        try:
            self.assertEqual(HS.brand_core()["hair"], HS._brand_core()["hair"])
        finally:
            HS._persona_hair = orig


if __name__ == "__main__":
    unittest.main()
