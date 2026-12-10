"""v186 scraper rules: only Reels posted in the last 90 days (v201) (date must be read), never duplicates, skip reposts."""
import calendar
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import browser_scan as B  # noqa: E402
import scan_dedupe as SD  # noqa: E402

NOW = calendar.timegm(time.strptime("2026-10-26T12:00:00", "%Y-%m-%dT%H:%M:%S"))


class Keep(unittest.TestCase):
    def test_only_dated_last_90_days(self):
        rows = [{"url": "fresh_outlier", "multiplier": 4.0, "created_at": "2026-10-20T10:00:00.000Z"},
                {"url": "old_outlier", "multiplier": 9.0, "created_at": "2026-07-01T10:00:00.000Z"},
                {"url": "fresh_perf", "multiplier": 1.6, "created_at": "2026-09-28T10:00:00.000Z"},
                {"url": "undated", "multiplier": 5.0}]
        self.assertEqual(["fresh_outlier", "fresh_perf"], [p["url"] for p in B.keep_set(rows, now=NOW)])

    def test_cap(self):
        rows = [{"url": str(i), "multiplier": 3 + i, "created_at": "2026-10-20T10:00:00Z"} for i in range(60)]
        k = B.keep_set(rows, now=NOW)
        self.assertEqual(40, len(k)); self.assertEqual("59", k[0]["url"])


class Dedupe(unittest.TestCase):
    def test_known_codes_from_any_state_file(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a.json"; a.write_text(json.dumps({"x": "https://www.instagram.com/u/reel/DcflLyVO4IR/"}))
            b = Path(d) / "b.json"; b.write_text(json.dumps({"content_id": "ig:DdM0NeStnCD"}))
            self.assertEqual({"DcflLyVO4IR", "DdM0NeStnCD"}, SD.known_codes([a, b, Path(d) / "missing.json"]))

    def test_live_sources_cover_library_and_uncategorized(self):
        k = SD.known_codes()
        for c in ("DcflLyVO4IR", "Dc4WtijROLT", "DciT8W7o5AD"):   # EC-used, C5, C1 (library)
            self.assertIn(c, k)

    def test_date_fallback_and_caption(self):
        og = '1,234 likes, 5 comments - kittybread on October 20, 2026: "when the neighbor finally says hi". '
        self.assertEqual(calendar.timegm((2026, 10, 20, 0, 0, 0)), SD.parse_date("", og))
        self.assertIsNone(SD.parse_date("", "no date here"))
        self.assertEqual("when the neighbor finally says hi", SD.caption(og))
        self.assertTrue(SD.is_recent(SD.parse_date("", og), NOW))
        self.assertFalse(SD.is_recent(None, NOW))

    def test_repost_keys(self):
        k = SD.caption_key("@a", "When the neighbor finally says HI!")
        self.assertEqual(k, SD.caption_key("a", "when the neighbor finally says hi"))
        self.assertIsNone(SD.caption_key("a", "hi"))
        seen = {"reels": {"X": {"handle": "a", "caption_key": k, "posted_ts": NOW - 86400}}}
        self.assertEqual({k}, SD.repost_keys(seen, "@a", NOW))
        self.assertEqual(set(), SD.repost_keys(seen, "@b", NOW))

    def test_record_roundtrip(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(SD, "SEEN", Path(d) / "seen.json"):
            SD.record("@a", [{"url": "/a/reel/ABCDEFG1/", "decision": "old", "posted_ts": 1}])
            self.assertIn("ABCDEFG1", SD.known_codes([SD.SEEN]))


if __name__ == "__main__":
    unittest.main()
