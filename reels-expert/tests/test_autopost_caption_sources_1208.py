import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import autopost as AP


class CaptionFallbackAndSpans(unittest.TestCase):
    def test_stored_source_caption_prefers_hosted_over_local(self):
        tmp = Path(tempfile.mkdtemp(prefix="apcapsrc_"))
        sourcing = tmp / "sourcing.json"
        prepub = tmp / "prepub.json"
        svf = tmp / "svf.json"
        sourcing.write_text(json.dumps({"reels": {"DfVmO4_BTzI": {"caption": ""}}}))
        prepub.write_text(json.dumps({
            "sources": {
                "ig:DfVmO4_BTzI|sha1": {"text": "noisy local base.en words"},
                "ig:DfVmO4_BTzI|sha1|hosted": {
                    "text": "Clean hosted whisper words.",
                    "engine": "openai/whisper-large-v3 (OpenRouter)",
                },
            }
        }))
        svf.write_text(json.dumps({"records": {}}))
        with mock.patch.object(AP, "SOURCING", sourcing), \
                mock.patch.object(AP, "PREPUB", prepub), \
                mock.patch.object(AP, "STATE", tmp):
            text, where = AP.stored_source_caption("https://www.instagram.com/reel/DfVmO4_BTzI/")
        self.assertEqual(text, "Clean hosted whisper words.")
        self.assertIn("prepub transcript", where)

    def test_stored_source_caption_prefers_svf_over_prepub(self):
        tmp = Path(tempfile.mkdtemp(prefix="apcapsvf_"))
        sourcing = tmp / "sourcing.json"
        prepub = tmp / "prepub.json"
        svf = tmp / "source_video_fit.json"
        sourcing.write_text(json.dumps({"reels": {"DfVmO4_BTzI": {"caption": ""}}}))
        prepub.write_text(json.dumps({
            "sources": {
                "ig:DfVmO4_BTzI|sha1|hosted": {
                    "text": "Hosted whisper words.",
                    "engine": "openai/whisper-large-v3 (OpenRouter)",
                },
            }
        }))
        svf.write_text(json.dumps({
            "records": {
                "DfVmO4_BTzI": {
                    "transcript": [{"start": 0, "end": 8, "text": "Analyst source line."}]
                }
            }
        }))
        with mock.patch.object(AP, "SOURCING", sourcing), \
                mock.patch.object(AP, "PREPUB", prepub), \
                mock.patch.object(AP, "STATE", tmp):
            text, _ = AP.stored_source_caption("https://www.instagram.com/reel/DfVmO4_BTzI/")
        self.assertEqual(text, "Analyst source line.")

    def test_align_transcript_recovers_missed_tail_segments(self):
        asr_partial = {
            "language": "en",
            "segments": [{
                "start": 0.11, "end": 7.24, "text": "garbled first half",
                "words": [{"word": "garbled", "start": 0.11, "end": 7.24}],
            }],
        }
        fb_segs = [
            {"start": 0.0, "end": 8.0, "text": "Okay, so how about this? You close your eyes, and I will stay right here until you fall asleep. Deal?"},
            {"start": 8.0, "end": 16.96, "text": "Okay, no peeking. Close your eyes. That is it, good."},
        ]
        txt = " ".join(s["text"] for s in fb_segs)
        aligned = AP._align_transcript(txt, fb_segs, asr_partial)
        words = aligned["segments"][0]["words"]
        self.assertGreater(words[-1]["end"], 13.0)
        self.assertLess(words[0]["start"], 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
