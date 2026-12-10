"""ap1129 BACKLOG 3: re-sort the reader's "other" pile into the closed format list (R-FORMAT-LEVEL), free pass first.

Rules proved here:
  R1 only the closed list (Talking to camera, Skit, Mirror selfie, Dance or lip-sync) is ever written; the proposed body-led formats
     (pose, walk, outfit, activity, captions) stay "other" = does not fit.
  R2 the free pass is strict: dance words -> dance; her own speech (sound "talking", 12+ words) -> talking or skit; a voice-over is
     not "to camera" and stays other.
  R3 the reader's label is never changed; the re-sort lives in its own file and counts only while the label it was made from is
     still the label (a new read wins).
  R4 the format level reads it: format_of_label / format_of_codes count the re-sorted format.
  R5 safe to run twice.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import format_level as FL  # noqa: E402
import format_resort as FR  # noqa: E402

TALK = "so i told him that if he wants to date me he has to cook for me every single night and he said yes"


def lab(fmt="other", at="2026-11-20T10:00:00Z", sound="trending_song", transcript="", action="", v=3):
    return {"format": fmt, "at": at, "sound_type": sound, "transcript": transcript, "v": v,
            "new_pattern": {"central_action": action}, "facts": {"what_happened": action, "on_screen_text": []}}


LABELS = {
    "D1": lab(action="she dances to a trending song in her kitchen"),
    "T1": lab(sound="talking", transcript=TALK.replace("him", "the camera").replace("he ", "you ")),
    "S1": lab(sound="talking", transcript=TALK, action="she tells her boyfriend the rules"),
    "V1": lab(sound="voice_over", transcript=TALK),                  # voice-over: not to camera
    "W1": lab(action="she walks away and glances back over her shoulder"),   # walk: proposed, not on the list
    "P1": lab(action="she poses and shows off her figure"),
    "X1": lab(fmt="talking_to_camera", sound="talking", transcript=TALK),    # not "other": never touched
    "O1": lab(fmt="other", at=None, v=None) | {"new_pattern": {}, "facts": {}},   # too thin
}


class Resort(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(FL, "STATE", Path(self.tmp.name))
        self.p.start()
        FL._RESORT_CACHE.clear() if hasattr(FL, "_RESORT_CACHE") else None

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_free_pass_moves_only_into_the_closed_list(self):
        rows = FR.free_pass(LABELS)
        got = {c: r["format"] for c, r in rows.items()}
        self.assertEqual(got.get("D1"), "dance")
        self.assertIn(got.get("T1"), ("talking", "skit"))
        self.assertEqual(got.get("S1"), "skit")
        for c in ("V1", "W1", "P1", "X1", "O1"):
            self.assertNotIn(c, got, c)
        for r in rows.values():
            self.assertIn(r["format"], FL.FORMATS)
            self.assertEqual(r["how"], "free")

    def test_writer_refuses_a_format_not_on_the_list(self):
        with self.assertRaises(ValueError):
            FR.write({"W1": {"format": "walk", "how": "free", "label_at": "x"}})

    def test_label_untouched_and_format_level_reads_it(self):
        before = json.dumps(LABELS, sort_keys=True)
        FR.write(FR.free_pass(LABELS))
        self.assertEqual(json.dumps(LABELS, sort_keys=True), before)
        self.assertEqual(FL.format_of_label(LABELS["D1"], "D1"), "dance")
        self.assertEqual(FL.format_of_label(LABELS["W1"], "W1"), FL.DOES_NOT_FIT)
        self.assertEqual(FL.format_of_label(LABELS["D1"]), FL.DOES_NOT_FIT)       # no code = the old answer
        info = FL.format_of_codes(["D1"], LABELS)
        self.assertEqual(info.get("format"), "dance")

    def test_new_read_wins(self):
        FR.write(FR.free_pass(LABELS))
        newer = dict(LABELS["D1"], at="2026-11-30T00:00:00Z")
        self.assertEqual(FL.format_of_label(newer, "D1"), FL.DOES_NOT_FIT)

    def test_twice_is_one_result(self):
        FR.write(FR.free_pass(LABELS))
        a = (Path(self.tmp.name) / "format_resort.json").read_text()
        FR.write(FR.free_pass(LABELS))
        b = (Path(self.tmp.name) / "format_resort.json").read_text()
        self.assertEqual(json.loads(a)["rows"], json.loads(b)["rows"])

    def test_counts_before_after(self):
        FR.write(FR.free_pass(LABELS))
        c = FR.counts(LABELS)
        self.assertEqual(c["before"].get(FL.DOES_NOT_FIT), 7)       # 7 "other" labels
        self.assertEqual(c["after"].get("dance"), 1)
        self.assertEqual(c["after"].get(FL.DOES_NOT_FIT), 7 - len(FR.free_pass(LABELS)))


if __name__ == "__main__":
    unittest.main()
