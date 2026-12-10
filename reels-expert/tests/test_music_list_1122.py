"""COO HUD plan Task 18 (Nov 22): the music list (R-MUSIC-LIST, pending).

Vincent Nov 22: "a list of carousel music that we type exact name into that the automations automatically pick music and
search up thbe name of music and pick it , this matter alot this overlaps with stories music".
Exact track names typed by Vincent or Elle; one pick per account per day; never yesterday's track on the same account;
3 misses on the phone = "not found" and no longer picked. Pure: every test writes a temp store, never state/music_list.json."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import music_list as ML  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "music_list.json"

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, *a, **kw):
        return ML.add(*a, store=self.store, **kw)

    def test_add_keeps_exact_name_and_refuses_duplicate(self):
        r = self.add("Elle", "  Come Here ", "Room.")
        self.assertEqual((r["track"], r["artist"]), ("Come Here", "Room."))   # outer spaces only; case kept
        with self.assertRaises(ValueError):
            self.add("Vincent", "come here", "room.")                          # same track + artist twice
        self.add("Vincent", "Come Here", "Other Artist")                       # another artist is another track
        self.assertEqual(len(ML.view(store=self.store)), 2)

    def test_only_vincent_or_elle(self):
        with self.assertRaises(PermissionError):
            self.add("Rosie", "Come Here")
        with self.assertRaises(PermissionError):
            ML.remove("Rosie", "x", store=self.store)

    def test_track_length(self):
        for bad in ("a", "x" * 81, "   "):
            with self.assertRaises(ValueError):
                self.add("Elle", bad)

    def test_remove(self):
        r = self.add("Elle", "Come Here", "Room.")
        ML.remove("Vincent", r["id"], store=self.store)
        self.assertIsNone(ML.pick("story", "acc1", "2026-11-23", store=self.store))
        self.assertFalse(ML.view(store=self.store)[0]["active"])
        with self.assertRaises(KeyError):
            ML.remove("Elle", "nope", store=self.store)
        self.add("Elle", "Come Here", "Room.")                                  # re-adding a removed track works
        self.assertEqual(ML.pick("story", "acc1", "2026-11-23", store=self.store)["track"], "Come Here")

    def test_empty_list_gives_none(self):
        self.assertIsNone(ML.pick("story", "acc1", "2026-11-23", store=self.store))

    def test_rotation_over_three_days_never_repeats_yesterday(self):
        for t in ("Come Here", "Pink Sky Drive", "Only You"):
            self.add("Elle", t, "Room.")
        seen, prev = [], None
        for day in ("2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26"):
            p = ML.pick("story", "acc1", day, store=self.store)
            self.assertEqual(p, ML.pick("story", "acc1", day, store=self.store))   # same input, same pick
            self.assertNotEqual(p["id"], prev)
            ML.result(p["id"], "acc1", day, True, store=self.store)
            seen.append(p["track"])
            prev = p["id"]
        self.assertEqual(len(set(seen[:3])), 3)                                    # 3 days = 3 different tracks

    def test_kind_and_model_filter(self):
        self.add("Elle", "Carousel Only", use=("carousel",))
        self.assertIsNone(ML.pick("story", "acc1", "2026-11-23", store=self.store))
        self.assertEqual(ML.pick("carousel", "acc1", "2026-11-23", store=self.store)["track"], "Carousel Only")
        self.add("Elle", "Scarlett Song", model="scarlett")
        self.assertIsNone(ML.pick("story", "acc1", "2026-11-23", model="other", store=self.store))
        self.assertEqual(ML.pick("story", "acc1", "2026-11-23", model="scarlett", store=self.store)["track"], "Scarlett Song")
        with self.assertRaises(ValueError):
            ML.pick("reel", "acc1", "2026-11-23", store=self.store)

    def test_three_misses_stop_picks_and_found_brings_it_back(self):
        r = self.add("Elle", "Come Here", "Room.")
        for i in range(2):
            ML.result(r["id"], "acc1", "2026-11-2%d" % i, False, store=self.store)
            self.assertIsNotNone(ML.pick("story", "acc1", "2026-11-23", store=self.store))
        ML.result(r["id"], "acc1", "2026-11-22", False, store=self.store)
        self.assertIsNone(ML.pick("story", "acc1", "2026-11-23", store=self.store))
        self.assertEqual(ML.view(store=self.store)[0]["state"], "not found")
        ML.result(r["id"], "acc2", "2026-11-23", True, store=self.store)                # found later (other account)
        self.assertEqual(ML.view(store=self.store)[0]["state"], "found")
        self.assertIsNotNone(ML.pick("story", "acc1", "2026-11-24", store=self.store))

    def test_found_without_use_does_not_touch_rotation(self):   # a dry run finds the track but posts nothing
        r = self.add("Elle", "Come Here", "Room.")
        ML.result(r["id"], "acc1", "2026-11-23", True, used=False, store=self.store)
        self.assertEqual(json.loads(self.store.read_text())["tracks"][r["id"]]["last_used"], {})
        self.assertIsNotNone(ML.pick("story", "acc1", "2026-11-24", store=self.store))

    def test_api(self):
        self.assertEqual(ML.api_get("Rosie", store=self.store)[0], 403)
        code, out = ML.api_post("Elle", {"do": "add", "track": "Come Here", "artist": "Room.", "use": ["story"]}, store=self.store)
        self.assertEqual((code, out["track"]["use"]), (200, ["story"]))
        self.assertEqual(ML.api_post("Elle", {"do": "add", "track": "Come Here", "artist": "Room."}, store=self.store)[0], 400)
        self.assertEqual(ML.api_post("Rosie", {"do": "add", "track": "X Y"}, store=self.store)[0], 403)
        self.assertEqual(ML.api_post("Elle", {"do": "remove", "id": out["track"]["id"]}, store=self.store)[0], 200)
        code, out = ML.api_get("Vincent", store=self.store)
        self.assertEqual((code, out["tracks"][0]["active"]), (200, False))

    def test_log_records_who(self):
        self.add("Elle", "Come Here", "Room.")
        d = json.loads(self.store.read_text())
        self.assertEqual(d["log"][-1]["by"], "Elle")
        self.assertEqual(d["tracks"][next(iter(d["tracks"]))]["by"], "Elle")


if __name__ == "__main__":
    unittest.main()
