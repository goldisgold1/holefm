"""AUDIT_ENG fix 4 (Nov 30): an unknown Reel length is "not known", not usable for making, behind the setting
upstream.json settings.unknown_length_not_usable (absent = off = as before).

 U1 off: an unknown length still counts as usable (no live change), in the cluster bank, the vertical volume and the supply holds
 U2 on: the cluster bank leaves an unknown-length source out
 U3 on: the vertical volume check says not usable for an unknown length
 U4 on: the supply holds mark an unknown length "length_unknown" (not usable until measured); a known over-30 s stays "too_long"
Temp folders only (cluster_bank.STATE is pointed at a temp folder; source_holds runs with live=False).
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import cluster_bank as CB  # noqa: E402
import verticals as V  # noqa: E402
import source_supply as SS  # noqa: E402

NOW = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)
REC = {"status": "judged", "fits": {"C5": 80}, "us": {"score": 80}}


def inp(dur=None):
    return {"st": {}, "recs": {"A1": dict(REC)}, "reels": {"A1": ({"duration": dur} if dur is not None else {})},
            "label_vertical": {"A1": "C5"}}   # vert-labels-1201: in C5 by its labels too, so the length is the subject


class UnknownLength(unittest.TestCase):
    def setUp(self):
        self._state = CB.STATE
        self.tmp = Path(tempfile.mkdtemp(prefix="ae4-"))
        CB.STATE = self.tmp

    def tearDown(self):
        CB.STATE = self._state

    def _on(self):
        (self.tmp / "upstream.json").write_text(json.dumps({"settings": {"unknown_length_not_usable": True}}))

    def test_u1_off_as_before(self):
        self.assertTrue(V._usable("A1", inp()))
        self.assertEqual({}, SS.source_holds([], {"A1": None}, {}, [], False, NOW))
        self.assertTrue(any("A1" in json.dumps(r) for r in CB.sources("C5", inp())))

    def test_u2_on_bank_leaves_unknown_out(self):
        self._on()
        self.assertFalse(any("A1" in json.dumps(r) for r in CB.sources("C5", inp())))
        self.assertTrue(any("A1" in json.dumps(r) for r in CB.sources("C5", inp(12))))

    def test_u3_on_vertical_not_usable(self):
        self._on()
        self.assertFalse(V._usable("A1", inp()))
        self.assertTrue(V._usable("A1", inp(12)))

    def test_u4_on_holds(self):
        self._on()
        h = SS.source_holds([], {"A1": None, "B2": 40.0, "C3": 12.0}, {}, [], False, NOW)
        self.assertEqual(h.get("A1"), {"kind": "length_unknown"})
        self.assertEqual(h["B2"]["kind"], "too_long")
        self.assertNotIn("C3", h)


if __name__ == "__main__":
    unittest.main()
