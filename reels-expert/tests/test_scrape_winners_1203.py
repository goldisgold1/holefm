"""org-1203 Strategist part 3: creators whose copies win in Production are scraped first too (the Judge build's verdict-card reader
covered passed verdicts only). Temp files and stubs. Run: .venv/bin/python -m unittest tests.test_scrape_winners_1203"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import judge as J  # noqa: E402


class ProductionWinners(unittest.TestCase):
    def test_winning_copy_creator_is_a_scrape_priority(self):
        tmp = Path(tempfile.mkdtemp()) / "winners.json"
        tmp.write_text(json.dumps({"winners": [{"url": "https://www.instagram.com/reel/ABC123/"},
                                               {"url": "https://www.instagram.com/reel/NOSRC/"}]}))
        srcs = {"ABC123": {"url": "https://www.instagram.com/reel/SRC/", "creator": "@HotCreator"}}
        with mock.patch.object(J, "WINNERS", tmp), mock.patch.object(J, "_sources_by_code", return_value=srcs), \
                mock.patch.object(J, "load_cards", return_value={"cards": {}}):
            self.assertEqual(J.production_winner_creators(), ["hotcreator"])
            self.assertEqual(J.winning_creators(), ["hotcreator"])


if __name__ == "__main__":
    unittest.main()
