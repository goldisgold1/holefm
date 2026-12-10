"""lang-1201 (Vincent Dec 1 2026: "remove that US thingy to be a good stage a, thats only for qualifcations if its a new and we
dont have qualifcations bank"; "we always use the subtle cue anyway"). A Stage A / production source needs English or no speech
(the language part of the US read, 18 of 30 or more); the full US 60+ stays only for a new model's Qualification with an empty
bank. Pure: no live state is read or written."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import cluster_bank as CB  # noqa: E402
import source_supply as SS  # noqa: E402
import verticals as V  # noqa: E402

ENGLISH_PARK = {"score": 59, "parts": {"language": 22, "cultural_specificity": 14, "non_primitive_hook": 8}}
OTHER_TONGUE = {"score": 61, "parts": {"language": 8, "cultural_specificity": 25, "non_primitive_hook": 20}}


class TheBar(unittest.TestCase):
    def test_english_source_under_60_passes_for_stage_a(self):
        self.assertTrue(CB.source_us_ok(ENGLISH_PARK))

    def test_another_language_fails_even_at_us_61(self):
        self.assertFalse(CB.source_us_ok(OTHER_TONGUE))

    def test_qualification_keeps_us_60(self):
        self.assertFalse(CB.source_us_ok(ENGLISH_PARK, purpose="qual"))
        self.assertTrue(CB.source_us_ok({"score": 60, "parts": {"language": 10}}, purpose="qual"))

    def test_an_old_read_without_parts_keeps_the_old_bar(self):
        self.assertTrue(CB.source_us_ok({"score": 65}))
        self.assertFalse(CB.source_us_ok({"score": 50}))
        self.assertFalse(CB.source_us_ok(None))

    def test_the_line_is_18(self):
        self.assertEqual(CB.LANG_MIN, 18)
        self.assertTrue(CB.source_us_ok({"score": 40, "parts": {"language": 18}}))
        self.assertFalse(CB.source_us_ok({"score": 40, "parts": {"language": 17}}))


class WhereItIsUsed(unittest.TestCase):
    def inp(self, us):
        return {"recs": {"ABC": {"status": "judged", "us": us, "fits": {"C2": 70}}}, "reels": {"ABC": {"duration": 20}},
                "dead": frozenset(), "st": {}, "supply": {}, "picks": {},
                "label_vertical": {"ABC": "C2"}}   # vert-labels-1201: in C2 by its labels too, so the language bar is the subject

    def test_vertical_volume_counts_an_english_source_under_60(self):
        self.assertTrue(V._usable("ABC", self.inp(ENGLISH_PARK)))
        self.assertFalse(V._usable("ABC", self.inp(OTHER_TONGUE)))

    def test_cluster_sources_take_an_english_source_under_60(self):
        with mock.patch.object(CB, "_resolver", lambda st: (lambda c: str(c or "").upper())):
            got = {r["code"] if isinstance(r, dict) else r for r in CB.sources("C2", self.inp(ENGLISH_PARK))}
            self.assertIn("ABC", got)
            got = {r["code"] if isinstance(r, dict) else r for r in CB.sources("C2", self.inp(OTHER_TONGUE))}
            self.assertNotIn("ABC", got)

    def test_library_supply_reads_the_language_of_the_analyst_read(self):
        row = {"url": "https://www.instagram.com/reel/ABC/", "content_id": "ig:ABC", "normalized_cluster_id": "C2", "us_fit_score": 59}
        with mock.patch.object(SS, "flagged", lambda r: False), mock.patch.object(SS, "dead_codes", lambda: frozenset()), \
                mock.patch.object(SS, "person_picks", lambda: {}), mock.patch.object(SS, "_resolver", lambda: (lambda c: c)), \
                mock.patch.object(SS.CC, "code", lambda u: "ABC"):
            with mock.patch.object(SS, "_analyst_rec", lambda c: {"us": ENGLISH_PARK}):
                self.assertEqual(SS.supply("C2", [row], "", 60)["usable_ids"], ["ABC"])
            with mock.patch.object(SS, "_analyst_rec", lambda c: {"us": OTHER_TONGUE}):
                self.assertEqual(SS.supply("C2", [dict(row, us_fit_score=61)], "", 60)["usable_ids"], [])
            with mock.patch.object(SS, "_analyst_rec", lambda c: None):   # no Analyst read: the library score and the old bar
                self.assertEqual(SS.supply("C2", [row], "", 60)["usable_ids"], [])


class NoSpeech(unittest.TestCase):
    """lang-1201b: the rule is "English OR no speech"; the Analyst scores silent Reels low on language."""
    SILENT = {"score": 30, "parts": {"language": 5}}

    def test_a_silent_reel_passes_for_stage_a(self):
        self.assertTrue(CB.source_us_ok(self.SILENT, media={"transcription_status": "no_speech"}))

    def test_speech_in_another_language_still_fails(self):
        self.assertFalse(CB.source_us_ok(self.SILENT, media={"transcription_status": "ok"}))
        self.assertFalse(CB.source_us_ok(self.SILENT))

    def test_qualification_keeps_us_60_even_when_silent(self):
        self.assertFalse(CB.source_us_ok(self.SILENT, purpose="qual", media={"transcription_status": "no_speech"}))

    def test_vertical_volume_and_library_count_a_silent_reel(self):
        inp = {"recs": {"S": {"status": "judged", "us": self.SILENT, "media": {"transcription_status": "no_speech"}}},
               "reels": {"S": {"duration": 12}}, "dead": frozenset()}
        self.assertTrue(V._usable("S", inp))
        row = {"url": "x", "content_id": "ig:S", "normalized_cluster_id": "C2", "us_fit_score": 30}
        with mock.patch.object(SS, "flagged", lambda r: False), mock.patch.object(SS, "dead_codes", lambda: frozenset()),                 mock.patch.object(SS, "person_picks", lambda: {}), mock.patch.object(SS, "_resolver", lambda: (lambda c: c)),                 mock.patch.object(SS.CC, "code", lambda u: "S"),                 mock.patch.object(SS, "_analyst_rec", lambda c: {"us": self.SILENT, "media": {"transcription_status": "no_speech"}}):
            self.assertEqual(SS.supply("C2", [row], "", 60)["usable_ids"], ["S"])


if __name__ == "__main__":
    unittest.main()
