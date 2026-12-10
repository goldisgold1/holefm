"""AUDIT_ENG fix 3 (Nov 30): Whisper never forces English.

 L1 speech detected as Spanish is transcribed in Spanish by the multilingual model; chunks carry lang; language + probability kept
 L2 English speech runs exactly as before (base.en, language="en"), no lang mark
 L3 detection that cannot run -> "language not detected" (language None, never "en")
 L4 low-probability detection -> "unsure", English path, not marked foreign
FINISH_PATH = path of the finish.py to test (pinned: the patched copy is staged). Fakes only: no model, no ffmpeg, no files.
"""
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
CALLS = []


class _W:
    def __init__(self, word, start, end):
        self.word, self.start, self.end = word, start, end


class _Seg:
    def __init__(self, words):
        self.words = words


class FakeModel:
    def __init__(self, name, **kw):
        self.name = name

    def transcribe(self, audio, language=None, **kw):
        CALLS.append((self.name, language))
        return [_Seg([_W("hola", 0.0, 0.4), _W("amigo", 0.4, 0.8)])], None


def _load(detect):
    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = FakeModel
    sys.modules["faster_whisper"] = fw
    path = os.environ.get("FINISH_PATH") or str(ROOT / "core" / "finish.py")
    spec = importlib.util.spec_from_file_location("finish_under_test", path)
    F = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(F)
    F.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout=np.zeros(32000, np.int16).tobytes()))
    F.ffmpeg_bin = lambda: "ffmpeg"
    F.DETECT_HOOK = detect
    CALLS.clear()
    return F


class Lang(unittest.TestCase):
    def test_l1_spanish(self):
        F = _load(lambda a: ("es", 0.93))
        ch = F._whisper_chunks("x.mp4", 3)
        self.assertEqual(CALLS, [(F.FOREIGN_MODEL, "es")])
        self.assertEqual(ch[0].get("lang"), "es")
        self.assertEqual((F.LAST_LANGUAGE["language"], F.LAST_LANGUAGE["language_probability"]), ("es", 0.93))

    def test_l2_english_as_before(self):
        F = _load(lambda a: ("en", 0.98))
        ch = F._whisper_chunks("x.mp4", 3)
        self.assertEqual(CALLS, [("base.en", "en")])
        self.assertNotIn("lang", ch[0])
        self.assertEqual(F.LAST_LANGUAGE["language"], "en")

    def test_l3_not_detected(self):
        def boom(a):
            raise RuntimeError("model missing")
        F = _load(boom)
        F._whisper_chunks("x.mp4", 3)
        self.assertIsNone(F.LAST_LANGUAGE["language"])
        self.assertEqual(F.LAST_LANGUAGE["status"], "language not detected")

    def test_l4_unsure(self):
        F = _load(lambda a: ("es", 0.3))
        ch = F._whisper_chunks("x.mp4", 3)
        self.assertEqual(CALLS, [("base.en", "en")])
        self.assertEqual(F.LAST_LANGUAGE["status"], "unsure")
        self.assertNotIn("lang", ch[0])


if __name__ == "__main__":
    unittest.main()
