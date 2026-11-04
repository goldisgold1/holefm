from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import reel_insights_collector as collector


class ReelInsightsParserTests(unittest.TestCase):
    def test_parses_country_rows_rendered_on_one_line(self):
        text = """Reel insights
Accounts reached
4,000
Top countries
United States 42.5%
Canada 8.1%
Age range
25-34 55%
"""
        parsed = collector.parse_insights_text(text)
        self.assertEqual(4000, parsed["accounts_reached"])
        self.assertEqual(42.5, parsed["us_pct"])
        self.assertEqual("United States", parsed["countries"][0]["name"])

    def test_parses_split_country_name_and_percentage_lines(self):
        text = """Countries
United States
61.2%
United Kingdom
9.4%
Gender
Women
70%
"""
        parsed = collector.parse_insights_text(text)
        self.assertEqual(61.2, parsed["us_pct"])
        self.assertEqual(2, len(parsed["countries"]))

    def test_missing_us_is_unknown_not_zero(self):
        parsed = collector.parse_insights_text("Countries\nCanada 20%\nMexico 10%\nAge range")
        self.assertIsNone(parsed["us_pct"])


if __name__ == "__main__":
    unittest.main()
