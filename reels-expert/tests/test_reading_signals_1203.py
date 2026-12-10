"""making2-1202 C-RR01 + C-RR02 (part 10, reading results). The phone is offline (since Nov 28), so this is built against the
stored reader format: the numbers below are the ones on the stored Insights screens of the PC reader
(.holefm/pixel_reader/fixtures: phone_now_engagement.xml "Profile visits 16 / Bio link taps 2"; audience_opened_n2.xml
"Followers 1.0% / Non-followers 99.0%").
C-RR01 (plans row 17: "Taps = website clicks once the phone sends them"): the phone's per-Reel "Bio link taps" are running totals
like profile visits; the store keeps each day's growth as link_taps (same base rules), sums it per account-day, and the daily log
carries it next to profile_visits, so the profile step (R-FIT-LADDER 3: bio-link taps per profile visit) has a reading.
C-RR02 (R-REEL-SIGNALS: "non-follower share of reach 60%+ ... Also read watch time and replays"): the phone's per-Reel
non-follower share and replays are accepted and stored; the Production stats tiles "Non-followers" and "Replays" read them.
Temp files only; nothing live is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_reading_signals_1203"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import phone_metrics as PM  # noqa: E402

TOKEN = "t0k-test-only"
CODE = "DflYt1zDHaT"


def read(**kw):
    r = {"account": "ig_19", "reel": CODE, "read_at": "2026-11-28T08:00:00+00:00", "exit_country": "US",
         "profile_visits": 16, "link_clicks": 2, "us_pct": 61.0, "views": 1000}
    r.update(kw)
    return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "phone_metrics.json"
        self.tok = self.tmp / "ingest.token"
        self.tok.write_text(TOKEN + "\n")
        self.acc = self.tmp / "accounts.json"
        self.acc.write_text(json.dumps({"profiles": [{"id": "ig_19", "platform": "instagram"}]}))

    def send(self, reads):
        return PM.ingest(TOKEN, json.dumps({"reads": reads}).encode(), store=self.store, token_file=self.tok,
                         accounts_file=self.acc)

    def day(self, d):
        return json.loads(self.store.read_text())["days"][d]["ig_19"]


class LinkTaps(Base):
    """C-RR01: Bio link taps per day from running totals, like profile visits."""

    def test_first_read_is_the_full_total(self):
        self.send([read()])
        d = self.day("2026-11-28")
        self.assertEqual(d["reels"][CODE]["link_taps"], 2)
        self.assertEqual(d["link_taps"], 2)
        self.assertEqual(d["profile_visits"], 16)

    def test_next_day_is_the_growth(self):
        self.send([read(), read(read_at="2026-11-29T08:00:00+00:00", profile_visits=40, link_clicks=7)])
        d = self.day("2026-11-29")
        self.assertEqual(d["reels"][CODE]["link_taps"], 5)
        self.assertEqual(d["reels"][CODE]["link_clicks_total"], 7)
        self.assertEqual(d["link_taps"], 5)

    def test_lower_total_is_never_subtracted(self):
        self.send([read(link_clicks=7), read(read_at="2026-11-29T08:00:00+00:00", link_clicks=3)])
        e = self.day("2026-11-29")["reels"][CODE]
        self.assertIsNone(e["link_taps"])
        self.assertTrue(e["link_total_dropped"])

    def test_not_read_stays_null(self):
        self.send([read(link_clicks=None)])
        d = self.day("2026-11-28")
        self.assertIsNone(d["reels"][CODE]["link_taps"])
        self.assertIsNone(d["link_taps"])

    def test_daily_log_carries_the_phone_link_taps(self):
        import daily_log as DL
        self.send([read()])
        src = {"phone": {"2026-11-28": json.loads(self.store.read_text())["days"]["2026-11-28"]}, "link": {}}
        cols = DL._store_cols("2026-11-28", "ig_19", src)
        self.assertEqual(cols.get("link_taps"), 2)
        self.assertEqual(cols.get("profile_visits"), 16)
        self.assertNotIn("link_taps", DL._store_cols("2026-11-27", "ig_19", src), "missing is missing, never 0")


class ReelSignals(Base):
    """C-RR02: non-follower share and replays per Reel."""

    def test_accepted_and_stored(self):
        out, code = self.send([read(non_follower_pct=99.0, replays=41)])
        self.assertEqual((code, out["accepted"]), (200, 1), out)
        e = self.day("2026-11-28")["reels"][CODE]
        self.assertEqual(e["non_follower_pct"], 99.0)
        self.assertEqual(e["replays"], 41)

    def test_bad_values_are_rejected(self):
        for bad in ({"non_follower_pct": 120}, {"non_follower_pct": "99%"}, {"replays": -1}, {"replays": 2.5}):
            out, code = self.send([read(read_at="2026-11-28T09:00:00+00:00", **bad)])
            self.assertEqual(out["accepted"], 0, bad)
            self.assertTrue(out["rejected"], bad)

    def test_older_reads_without_the_new_fields_still_load(self):
        self.send([read()])
        e = self.day("2026-11-28")["reels"][CODE]
        self.assertIsNone(e.get("non_follower_pct"))
        self.assertIsNone(e.get("replays"))

    def test_production_tiles_read_the_phone(self):
        import prod_stats as PS
        self.send([read(non_follower_pct=99.0, replays=41, views=1000),
                   read(reel="DfLNSzLCsnP", non_follower_pct=59.0, replays=9, views=1000, profile_visits=1, link_clicks=0)])
        saved = (PS.STATE, PS._metrics, PS._pixel)
        PS.STATE = self.tmp
        PS._metrics = lambda pid: {}
        PS._pixel = lambda tids: {}
        try:
            pub = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
            g = {"profile_id": "ig_19", "production_test_ids": [], "informational": {}, "next_window": {"of": 9},
                 "counts": {"mature": 2}, "queue": {}, "baseline": {},
                 "reels": [{"post_id": "p1", "reel_url": f"https://www.instagram.com/reel/{CODE}/", "published_at": pub,
                            "reach": 300, "views": 1000},
                           {"post_id": "p2", "reel_url": "https://www.instagram.com/reel/DfLNSzLCsnP/", "published_at": pub,
                            "reach": 100, "views": 1000}]}
            rec = PS.group(g, [], None, datetime.now(timezone.utc))
        finally:
            PS.STATE, PS._metrics, PS._pixel = saved
        tiles = {t["key"]: t for t in rec["signals"]}
        self.assertIn("non_followers", tiles, rec["not_read"])
        self.assertAlmostEqual(tiles["non_followers"]["value"], (99.0 * 300 + 59.0 * 100) / 400, places=1)   # weighted by reach
        self.assertAlmostEqual(tiles["replays"]["value"], (41 + 9) / 2000 * 1000, places=1)                 # per 1K views
        self.assertNotIn("Non-followers (target 60%)", rec["not_read"])


if __name__ == "__main__":
    unittest.main()
