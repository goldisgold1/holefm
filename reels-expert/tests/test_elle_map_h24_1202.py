"""lights2-1202 H24-fix (staged with patch_elle_map_h24.py): Elle's HUD map carries no money; Vincent's map is unchanged. Pure.
Run: .venv/bin/python -m unittest tests.test_elle_map_h24_1202"""
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import game_events as GE  # noqa: E402

MAP = {"districts": [{"id": "model", "name": "Scarlett", "line": "2 accounts working"},
                     {"id": "bank", "name": "Bank", "line": "December $0 of $7,000"}],
       "properties": [{"id": "bank:gemini", "label": "Gemini", "sub": "out of credit", "district": "bank"},
                      {"id": "bank:net", "label": "NET", "sub": "$120 today", "district": "bank"}]}


class ElleMap(unittest.TestCase):
    def test_no_money_in_her_map(self):
        m = GE.coo_map(json.loads(json.dumps(MAP)))
        self.assertFalse(re.search(r"\$\s?\d|\bNET\b", json.dumps(m)), m)
        self.assertEqual(m["districts"][1]["line"], "Vincent's view")
        self.assertEqual([p["id"] for p in m["properties"]], ["bank:gemini"])

    def test_his_map_untouched_and_none_safe(self):
        self.assertIsNone(GE.coo_map(None))
        self.assertEqual(MAP["districts"][1]["line"], "December $0 of $7,000")


if __name__ == "__main__":
    unittest.main()
