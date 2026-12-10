"""AUDIT_ENG fix 2 (Nov 30): the Reel market map never compares across input types (behind a setting, off = as before).

 H1 setting off: every Reel with any half is mapped, the input mix is counted (report only)
 H2 setting on: only Reels with both a picture and a text fingerprint are mapped; the others are kept out and counted
 H3 the setting is read from upstream.json settings.market_map_both_halves (absent = off)
Temp folders only (MARKET_SPACE_STATE_DIR).
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="ae2-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT / "core"))
import market_space as MS  # noqa: E402

STORE = {"a": {"img": [1.0, 0.0], "txt": [0.0, 1.0]}, "b": {"img": [1.0, 0.0]}, "c": {"txt": [0.0, 1.0]},
         "d": {}, "x": {"img": [1.0, 0.0], "txt": [1.0, 0.0]}}
REELS = {"a": {"creator": "A"}, "b": {"creator": "B"}, "c": {"creator": "C"}, "d": {"creator": "D"}}


class Halves(unittest.TestCase):
    def test_h1_off_maps_all_counts_mix(self):
        ids, rows, cr, inp = MS._reel_rows(STORE, REELS, False)
        self.assertEqual(sorted(ids), ["a", "b", "c"])
        self.assertEqual((inp["both"], inp["pictures_only"], inp["text_only"], inp["kept_out"]), (1, 1, 1, 0))

    def test_h2_on_both_only(self):
        ids, rows, cr, inp = MS._reel_rows(STORE, REELS, True)
        self.assertEqual(ids, ["a"])
        self.assertEqual(inp["kept_out"], 2)

    def test_h3_setting(self):
        p = TMP / "upstream.json"
        if p.exists():
            p.unlink()
        self.assertFalse(MS.both_halves_only())
        p.write_text(json.dumps({"settings": {"market_map_both_halves": True}}))
        self.assertTrue(MS.both_halves_only())
        p.unlink()


if __name__ == "__main__":
    unittest.main()
