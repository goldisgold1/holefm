"""framing-counts-1202 (Vincent Dec 2 2026, audit Part 6: a first frame much wider than its source is redone before the paid render;
"Aight inapprove ... i approve the rest").
Before: framing-1130 measured the camera distance and only recorded it (a lips close-up became a head-and-chest shot and rendered).
 C1 a first frame much wider than the source (ratio under FRAMING_MIN) FAILS the free check, with "framing" named
 C2 the same distance passes; a slightly wider one (0.69) passes
 C3 no measurable face = never a framing fail (unverified stays unverified)
 C4 the fail tells the Producer to make a new, closer first frame, and says the numbers
 C5 switch prerender_framing_counts off = recorded only (the old way)
 C6 a person's override still lets the row through
Stubs and temp files only: no model, no live state.
Usage (repo root): .venv/bin/python -m unittest tests.test_framing_counts_1202 -v"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="framing-counts-"))
os.environ["HF_STATE_DIR"] = str(TMP)
SETTINGS = TMP / "factory_settings.json"
os.environ["FACTORY_SETTINGS"] = str(SETTINGS)
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import prerender_check as PC  # noqa: E402

BOX = {"src": (0, 100, 300, 600), "same": (0, 120, 300, 620), "wide": (0, 100, 150, 340), "bitwide": (0, 100, 200, 445),
       "none": None}


def faces(path):
    b = BOX[Path(path).stem]
    return {"size": (720, 1000), "rects": [b] if b else [], "emb": None, "embs": []}


class FramingCounts(unittest.TestCase):
    def setUp(self):
        SETTINGS.unlink(missing_ok=True)
        for n in ("same.png", "wide.png", "bitwide.png", "none.png", "src.jpg"):
            (TMP / n).write_bytes(b"x")
        for name, val in (("faces", faces),
                          ("check_face", lambda ref, src=None: {"distance": 0.2, "faces": 1, "ok": True}),
                          ("check_setting", lambda ref, src: {"ok": True, "ncc": 0.9, "dE": 1.0})):
            p = mock.patch.object(PC, name, val)
            p.start()
            self.addCleanup(p.stop)

    def run_check(self, frame, override=None):
        return PC.check(str(TMP / frame), str(TMP / "src.jpg"), "keep", override)

    def test_c1_much_wider_fails(self):
        r = self.run_check("wide.png")
        self.assertEqual(r["verdict"], "fail", r)
        self.assertIn("framing", r["failed"])

    def test_c2_same_or_slightly_wider_passes(self):
        self.assertEqual(self.run_check("same.png")["verdict"], "pass")
        r = self.run_check("bitwide.png")
        self.assertGreaterEqual(r["framing"]["ratio"], PC.FRAMING_MIN, r["framing"])
        self.assertEqual(r["verdict"], "pass", r)

    def test_c3_no_face_is_never_a_framing_fail(self):
        r = self.run_check("none.png")
        self.assertNotIn("framing", r["failed"])

    def test_c4_message_tells_the_producer(self):
        m = PC.fail_message(self.run_check("wide.png"))
        self.assertIn("framing", m)
        self.assertIn("closer", m.lower())
        self.assertIn("new first frame", m.lower())
        self.assertIn("0.48", m)

    def test_c5_switch_off_is_record_only(self):
        SETTINGS.write_text(json.dumps({"prerender_framing_counts": False}))
        r = self.run_check("wide.png")
        self.assertEqual(r["verdict"], "pass", r)
        self.assertEqual(r["framing"]["would"], "fail")

    def test_c6_override_lets_it_through(self):
        r = self.run_check("wide.png", override={"by": "Vincent", "words": "keep this one"})
        self.assertEqual(r["verdict"], "override", r)


if __name__ == "__main__":
    unittest.main()
