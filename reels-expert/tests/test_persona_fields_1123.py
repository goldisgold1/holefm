"""personafields-1123: the Persona step holds wardrobe, hairstyle and the profile layer; a new model's Persona is done only with a
wardrobe and a bio; the first model may fill her Persona step (and nothing else) in the studio."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import market_workshop as MW  # noqa: E402

FIRST = {"id": "M1", "offer_source": "business_state", "workshop": {}}
NEW = {"id": "M2", "workshop": {}}
NOW = "2026-11-23T05:00:00Z"


class Persona(unittest.TestCase):
    def test_fields_exist(self):
        for k in ("wardrobe", "hairstyle", "bio", "bio_cta", "avatar", "highlights", "grid", "pinned", "stories"):
            self.assertIn(k, MW.FIELDS["persona"])

    def test_done_needs_wardrobe_and_bio(self):
        self.assertFalse(MW.done({"persona": {"job": "nurse"}})["persona"])
        self.assertFalse(MW.done({"persona": {"job": "nurse", "wardrobe": "LK-217fdb356c"}})["persona"])
        self.assertTrue(MW.done({"persona": {"job": "nurse", "wardrobe": "LK-217fdb356c", "bio": "hi"}})["persona"])

    def test_first_model_persona_only(self):
        out = MW.plan_save(FIRST, "persona", {"wardrobe": "LK-217fdb356c", "bio": "hey"}, {}, "Vincent", NOW)
        self.assertEqual(out["workshop"]["persona"]["wardrobe"], "LK-217fdb356c")
        self.assertNotIn("offer", out)
        with self.assertRaises(ValueError):
            MW.plan_save(FIRST, "position", {"remembered_for": "x"}, {}, "Vincent", NOW)

    def test_unknown_field_refused(self):
        with self.assertRaises(ValueError):
            MW.plan_save(NEW, "persona", {"shoe_size": "8"}, {}, "Vincent", NOW)


if __name__ == "__main__":
    unittest.main()
