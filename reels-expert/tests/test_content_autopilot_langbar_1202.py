"""carousel2-1202 C-CS05 (decision A31): carousel creators use the production bar of R-SOURCE-US, English or no speech
(cluster_bank.source_us_ok: the language part LANG_MIN of 30; a no-speech Reel passes), NOT the whole US 60.

Vincent Dec 1: "remove that US thingy to be a good stage a, thats only for qualifcations if its a new and we dont have qualifcations
bank"; "we always use the subtle cue anyway". A31 (Dec 2 delegation): "Carousel creators use the production bar (English or no
speech), not US 60. This was a code bug behind R-SOURCE-US."
MEASURED Dec 2: her first grid was held since Nov 29 on creators reading US 59 / 56 / 57.5 (median of the whole score).
A creator is eligible when at least half of her judged source Reels pass the production bar (decided by goal: a girl who speaks
English, or does not speak, in most of her Reels reads American enough; we add the subtle US cue ourselves, R-USR).
No reading stored or the bar unreadable = not eligible (never guessed). The switch stays where it is (held under R-LAUNCH-HOLD).
Pure: stub modules and temp state only.   Run: sudo -u admin python3 -m unittest tests.test_content_autopilot_langbar_1202"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = tempfile.mkdtemp(prefix="capl-")
_spec = importlib.util.spec_from_file_location("content_autopilot_langbar", ROOT / "core" / "content_autopilot.py")
CA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CA)
import cluster_bank as CB  # noqa: E402  (pure functions only: source_us_ok, LANG_MIN)


def rec(score, lang, speech="completed"):
    return {"status": "judged", "us": {"score": score, "parts": {"language": lang, "cultural_specificity": 10, "non_primitive_hook": 8}},
            "media": {"transcription_status": speech}}


class Stubs:
    """source_video_fit + iterate_view stubs for _creator_us (the only live reads)."""

    def __init__(self, records, creators):
        self.records, self.creators = records, creators
        self.saved = {}

    def __enter__(self):
        for name in ("source_video_fit", "iterate_view"):
            self.saved[name] = sys.modules.get(name)
        svf = types.ModuleType("source_video_fit")
        svf.load = lambda: {"records": self.records}
        iv = types.ModuleType("iterate_view")
        iv._read = lambda name, default=None: {"reels": {c: {"creator": h} for c, h in self.creators.items()}} if name == "sourcing.json" else default
        iv.rule_live = lambda r: False
        sys.modules["source_video_fit"], sys.modules["iterate_view"] = svf, iv
        return self

    def __exit__(self, *a):
        for name, mod in self.saved.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod


class ProductionBar(unittest.TestCase):
    def creator(self, records, creators, handle):
        with Stubs(records, creators):
            car = {"us_bar": CA._us_bar(), "creator_us": CA._creator_us({})}
        return car, CA.us_eligible(car, handle)

    def test_bar_is_the_language_bar_read_live(self):
        self.assertEqual(CA._us_bar(), CB.LANG_MIN)

    def test_english_creator_under_us_60_is_eligible(self):
        # the Dec 2 case: whole US score 56-59 (under 60), English dialogue (language 22 of 30)
        recs = {f"r{i}": rec(56 + i % 4, 22) for i in range(8)}
        car, (ok, why) = self.creator(recs, {c: "girl" for c in recs}, "girl")
        self.assertTrue(ok, why)
        self.assertIn("English or no speech", why)
        self.assertEqual(car["creator_us"]["girl"]["pass"], 8)

    def test_no_speech_reels_pass(self):
        recs = {f"r{i}": rec(30, 5, speech="no_speech") for i in range(4)}
        _, (ok, why) = self.creator(recs, {c: "quiet" for c in recs}, "quiet")
        self.assertTrue(ok, why)

    def test_non_english_creator_is_not_eligible_even_with_a_high_score(self):
        recs = {f"r{i}": rec(70, 8) for i in range(6)}            # high whole score, but almost no English
        _, (ok, why) = self.creator(recs, {c: "far" for c in recs}, "far")
        self.assertFalse(ok, why)
        self.assertIn("0 of 6", why)

    def test_half_passes_is_eligible_under_half_is_not(self):
        half = {"a1": rec(50, 22), "a2": rec(50, 8)}
        _, (ok, _w) = self.creator(half, {c: "half" for c in half}, "half")
        self.assertTrue(ok)
        third = {"b1": rec(50, 22), "b2": rec(50, 8), "b3": rec(50, 8)}
        _, (ok2, why2) = self.creator(third, {c: "third" for c in third}, "third")
        self.assertFalse(ok2, why2)

    def test_no_reading_or_no_bar_is_never_eligible(self):
        _, (ok, why) = self.creator({}, {}, "nobody")
        self.assertFalse(ok, why)
        self.assertFalse(CA.us_eligible({"us_bar": None, "creator_us": {"x": {"n": 5, "pass": 5, "median": 70}}}, "x")[0])

    def test_switch_untouched_and_still_held(self):
        # C-CS05 changes the bar only; the send switch is read as off for anything but an exact true (R-LAUNCH-HOLD holds it)
        self.assertEqual(CA.switch(Path(tempfile.mkdtemp()) / "missing.json"), {"on": False, "carousels": False, "stories": False, "persona_grid": False})   # storycar-1203: + persona_grid (off)


if __name__ == "__main__":
    unittest.main()
