"""edit-sound-1202 (C-RV06): the Review editor's AI gets the whole video WITH its sound (one inline call; the File API upload stays
off, v201), so it can hear a wrong word or a sound glitch. Only when the small copy is still too big for one inline call does it
fall back to the old still frames, and then its question says plainly that it has no sound.
Stubs only: ffmpeg, the model client and the config are fakes; nothing is sent and nothing live is read or written.
Run: .venv/bin/python -m unittest tests.test_reel_edit_sound_1202"""
import base64
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import reel_edit as RE  # noqa: E402


class Fake:
    def __init__(self, video_bytes=b"V" * 100):
        self.cmds, self.parts, self.video_bytes = [], None, video_bytes

    def run(self, cmd, check=True, timeout=None, **kw):
        self.cmds.append(cmd)
        out = Path(cmd[-1])
        if "%04d" in out.name:
            for i in range(1, 9):
                out.with_name("f_%04d.jpg" % i).write_bytes(b"jpg")
        else:
            out.write_bytes(self.video_bytes)
        return types.SimpleNamespace(returncode=0)

    def modules(self):
        fake = self

        class Client:
            def __init__(self, model=None):
                self.model = model

            def generate(self, parts, json_out=False):
                fake.parts = parts
                return '{"cuts": [], "crop": null, "did": [], "cannot": "ok"}'
        return {"gemini_client": types.SimpleNamespace(GeminiClient=Client),
                "config_loader": types.SimpleNamespace(get=lambda k, d=None: d)}


PROMPT = RE.AI_PROMPT.format(step="<STEP>", dur=12.0, text="cut the part where she says the wrong word", max_cuts=6,
                             min_crop=0.3, min_keep=3.0, already="none")


class Sound(unittest.TestCase):
    def watch(self, fake):
        with mock.patch.object(RE.subprocess, "run", fake.run), mock.patch.dict(sys.modules, fake.modules()), \
                mock.patch.object(RE, "probe", lambda p: {"dur": 12.0, "w": 1080, "h": 1920}):
            return RE._watch("/x/clean.mp4", PROMPT)

    def test_the_whole_video_with_its_sound_in_one_inline_part(self):
        f = Fake()
        self.watch(f)
        vids = [p for p in f.parts if "inlineData" in p]
        self.assertEqual(len(vids), 1)
        self.assertEqual(vids[0]["inlineData"]["mimeType"], "video/mp4")
        self.assertEqual(base64.b64decode(vids[0]["inlineData"]["data"]), f.video_bytes)
        cmd = f.cmds[0]
        self.assertNotIn("-an", cmd)          # the sound is kept
        self.assertIn("-c:a", cmd)
        text = f.parts[0]["text"]
        self.assertIn("with its sound", text)
        self.assertNotIn("no sound", text)
        self.assertNotIn("<HOW>", text)
        self.assertNotIn("<SOUND>", text)
        self.assertNotIn("<EDGE>", text)

    def test_too_big_even_small_falls_back_to_frames_and_says_no_sound(self):
        f = Fake(video_bytes=b"V" * (RE.INLINE_MAX + 1))
        self.watch(f)
        kinds = {p["inlineData"]["mimeType"] for p in f.parts if "inlineData" in p}
        self.assertEqual(kinds, {"image/jpeg"})
        text = f.parts[0]["text"]
        self.assertIn("no sound", text)
        self.assertNotIn("<STEP>", text)
        self.assertNotIn("<HOW>", text)

    def test_the_ask_is_unchanged_otherwise(self):
        for w in ("cuts", "crop", "At least 3 seconds must stay", "cannot", "cut the part where she says the wrong word"):
            self.assertIn(w, PROMPT)


if __name__ == "__main__":
    unittest.main()
