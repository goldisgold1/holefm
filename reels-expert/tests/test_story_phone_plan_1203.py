"""storycar-1203 part 5 (Vincent Dec 3 2026: Stories post by phone only, with music Elle picks weekly; CTA Stories carry the
account's bridge link with the sticker where the source's sticker was).
  M1 Elle sets the week's track; every account's Story pick that week is that track; another week falls back to the rotation
  M2 only a listed, active track for that kind can be the week's track; only Vincent / Elle set it; the API takes do=week
  M3 a week track the phone could not find (3 misses) is not used
  S1 the sticker spot is the middle of the source CTA box; a bad or missing box gives None
  S2 the plan never routes a Story to Zernio: a non-CTA slot is a phone row while phone publishing is on
Run: python3 -m unittest tests.test_story_phone_plan_1203"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="spp1203_"))
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import music_list as ML  # noqa: E402

STORE = TMP / "music.json"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Week(unittest.TestCase):
    def setUp(self):
        if STORE.exists():
            STORE.unlink()
        self.a = ML.add("Elle", "Espresso", "Sabrina Carpenter", store=STORE)["id"]
        self.b = ML.add("Elle", "Birds of a Feather", "Billie Eilish", store=STORE)["id"]

    def test_m1_week_track_for_every_account(self):
        ML.set_week("Elle", self.b, "story", "2026-W50", store=STORE)
        for acc in ("acc1", "acc2", "acc3"):
            p = ML.pick("story", acc, "2026-12-08", store=STORE)
            self.assertEqual(p["id"], self.b)
            self.assertEqual(p["week"], "2026-W50")
        self.assertNotIn("week", ML.pick("story", "acc1", "2026-12-15", store=STORE) or {})

    def test_m2_only_listed_tracks_and_people(self):
        with self.assertRaises(ValueError):
            ML.set_week("Elle", "nope", "story", "2026-W50", store=STORE)
        with self.assertRaises(PermissionError):
            ML.set_week("Rosie", self.a, "story", "2026-W50", store=STORE)
        code, body = ML.api_post("Elle", {"do": "week", "id": self.a, "kind": "story", "week": "2026-W50"}, store=STORE)
        self.assertEqual(code, 200, body)
        self.assertEqual(ML.pick("story", "x", "2026-12-09", store=STORE)["id"], self.a)

    def test_m3_not_found_track_not_used(self):
        ML.set_week("Elle", self.a, "story", "2026-W50", store=STORE)
        for _ in range(ML.MAX_MISSES):
            ML.result(self.a, "acc1", "2026-12-08", False, store=STORE)
        p = ML.pick("story", "acc1", "2026-12-08", store=STORE)
        self.assertNotEqual((p or {}).get("id"), self.a)


class Sticker(unittest.TestCase):
    def test_s1_sticker_from_box(self):
        import pixel_stories as PS
        self.assertEqual(PS.sticker_at({"x": 0.1, "y": 0.6, "w": 0.5, "h": 0.1}), {"cx": 0.35, "cy": 0.65, "from": "source CTA box"})
        self.assertIsNone(PS.sticker_at(None))
        self.assertIsNone(PS.sticker_at({"x": 0.8, "y": 0.1, "w": 0.5, "h": 0.1}))

    def test_s2_no_zernio_route(self):
        import pixel_stories as PS
        settings = {"story_times_ny": ["09:00", "13:00", "19:00"], "cta_slot": 2, "strength": 1}
        with mock.patch.object(PS, "_phone_only", return_value=True), \
                mock.patch.object(PS.RPL, "settings", return_value=settings), \
                mock.patch.object(PS.RPL, "hold", return_value={"on": True}), \
                mock.patch.object(PS.RPL, "accounts", return_value={"instagram_stories": [{"id": "acc1", "label": "One", "link": "https://bridge/x"}],
                                                                     "facebook": []}), \
                mock.patch.object(PS.RPL, "_read", return_value={"stories": {}, "story_masters": {}}), \
                mock.patch.object(PS.RPL, "story_ready", return_value={"masters": []}), \
                mock.patch.object(PS.RPL, "_slot_time", return_value="2026-12-08T14:00:00Z"), \
                mock.patch.object(PS.RPL, "no_story_msg", return_value="no master"), \
                mock.patch.object(PS, "_music", return_value={"id": "t1", "track": "Espresso"}), \
                mock.patch.object(PS, "_ps") as ps:
            ps.return_value.gate_rows = lambda rows: rows
            out = PS.plan(1, "2026-12-08")
            self.assertNotIn("route", out)
            self.assertEqual(len(out["slots"]), 1)
            self.assertEqual(out["slots"][0]["route"], "phone")
            self.assertIsNone(out["slots"][0]["link"])
            cta = PS.plan(2, "2026-12-08")["slots"][0]
            self.assertEqual(cta["link"], "https://bridge/x")
            self.assertIn("sticker", cta)


if __name__ == "__main__":
    unittest.main()
