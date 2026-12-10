"""labeller-1202 (Vincent Dec 2 2026, approved plan: "Paid Whisper / speech reading is removed from labelling"): the label path
(core/reel_labels.label_one) never calls speech-to-text, hosted or local. The US-fit read (core/usfit_read) keeps its own call
through transcribe_locked: only the label path changes. Pure: every outside part is stubbed."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import reel_labels as RL  # noqa: E402

ANSWER = {"format": "talking", "place": "car", "with_man": False, "hook": "question", "desire_read": "he feels picked",
          "desire_evidence": ["2s: she points at the camera"], "new_pattern": {"situation": "car", "central_action": "talks",
                                                                                "payoff": "a line"},
          "cluster_guess": "new", "cluster_fits": [], "conf": {"format": 0.9, "desire": 0.8, "bit": 0.7}, "positioning_cue": "x",
          "us_cues": [], "what_happened": "she talks", "actions": [], "on_screen_text": [], "frames_seen": ["1 @0s: car"],
          "sound_type": "talking"}


class NoSpeechReadInLabels(unittest.TestCase):
    def test_label_one_never_transcribes(self):
        def boom(*a, **k):
            raise AssertionError("speech-to-text was called on the label path")

        def fetch(r, dest, now=None):
            Path(dest).write_bytes(b"\0" * 10)

        v = {"formats": list(RL.FORMATS), "hooks": list(RL.HOOKS), "sounds": list(RL.SOUNDS), "bank": [], "groups": [],
             "clusters": [], "verticals": {}, "reader": RL.LV}
        s = {"label_model": "m", "label_price_in_per_m": 0.1, "label_price_out_per_m": 0.4}
        with mock.patch.object(RL, "transcribe_locked", boom), mock.patch.object(RL, "transcribe", boom), \
                mock.patch.object(RL, "fetch_video", fetch), mock.patch.object(RL, "frames_all", lambda p: [(0.0, b"jpg")]), \
                mock.patch.object(RL, "video_on", lambda: False), mock.patch.object(RL, "_analyst_codes", lambda: set()), \
                mock.patch.object(RL, "GEMINI_HOOK", lambda text, images, **k: (json.dumps(ANSWER), {"promptTokenCount": 10})):
            lab = RL.label_one("DgAQ1l_lJZH", {"media": {"video": "https://x/v.mp4"}, "creator": "@a"}, s, v)
        self.assertEqual(lab["transcript"], "")
        self.assertNotIn("asr_fallback", lab)
        self.assertEqual(lab.get("speech"), "none: the label path reads no speech (labeller-1202)")

    def test_the_usfit_read_keeps_its_own_speech_call(self):
        self.assertTrue(callable(RL.transcribe_locked))


if __name__ == "__main__":
    unittest.main()
