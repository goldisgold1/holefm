"""Autopilot wiring Task 1.3 (Nov 28): profile visits and US share per account per day from the phone reader.

The PC phone reader (.holefm/pixel_reader/to_holefm.py) posts per-Reel Insights reads to
POST /api/dash/v1/ingest/phone-metrics -> core/phone_metrics.ingest -> state/phone_metrics.json.
Rules proven here: same token check as the pixel-reader ingest; confirmed US exit only; known accounts only;
the same read twice changes nothing; ICT day of the read; Insights per-Reel profile visits are RUNNING TOTALS:
every raw read is kept, a Reel's day value = its latest total that day minus its latest total on the most recent earlier
day it was read (first read = full total, flagged first_read; a lower later total is kept raw, flagged, never subtracted);
account profile_visits = sum of those day values;
us_pct views-weighted when every US-read Reel has views, else plain mean; missing stays null; atomic writes.
Pure: temp files only; nothing live is read or written."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))

import phone_metrics as PM  # noqa: E402

TOKEN = "t0k-test-only"


def read(**kw):
    r = {"account": "ig_19", "reel": "DflYt1zDHaT", "read_at": "2026-11-28T08:00:00+00:00", "exit_country": "US",
         "profile_visits": 12, "link_clicks": 2, "us_pct": 30.0, "views": 1000}
    r.update(kw)
    return r


class PhoneMetrics(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "phone_metrics.json"
        self.tok = self.tmp / "ingest.token"
        self.tok.write_text(TOKEN + "\n")
        self.acc = self.tmp / "accounts.json"
        self.acc.write_text(json.dumps({"profiles": [
            {"id": "ig_19", "platform": "instagram"}, {"id": "ig_20", "platform": "instagram", "archived": True},
            {"id": "fb_1", "platform": "facebook"}]}))

    def send(self, reads, token=TOKEN, extra=None):
        body = {"reads": reads, **(extra or {})}
        return PM.ingest(token, json.dumps(body).encode(), store=self.store, token_file=self.tok, accounts_file=self.acc)

    def data(self):
        return json.loads(self.store.read_text())

    # --- auth: copy of dash_live.ingest
    def test_wrong_or_missing_token_is_403_and_never_echoed(self):
        for t in ("", "nope"):
            d, c = self.send([read()], token=t)
            self.assertEqual(c, 403)
            self.assertNotIn(TOKEN, json.dumps(d))
        self.assertFalse(self.store.exists())

    def test_no_token_file_is_503(self):
        self.tok.unlink()
        d, c = self.send([read()])
        self.assertEqual(c, 503)

    def test_default_token_file_is_the_pixel_reader_ingest_one(self):
        import dash_live as DL
        self.assertEqual(PM._token_file(), DL.INGEST_TOKEN)

    # --- gates
    def test_rejects_read_without_confirmed_us_exit(self):
        for ec in (None, "", "unknown", "DE", "us?"):
            r = read(exit_country=ec)
            if ec is None:
                r.pop("exit_country")
            d, c = self.send([r])
            self.assertEqual(c, 200)
            self.assertEqual(d["accepted"], 0, ec)
            self.assertIn("exit", d["rejected"][0]["why"])
        self.assertFalse(self.store.exists())

    def test_rejects_unknown_account_and_non_instagram(self):
        d, c = self.send([read(account="ig_999"), read(account="fb_1")])
        self.assertEqual(d["accepted"], 0)
        self.assertEqual([x["why"] for x in d["rejected"]], ["unknown account", "unknown account"])

    def test_archived_known_account_is_accepted(self):
        d, c = self.send([read(account="ig_20")])
        self.assertEqual(d["accepted"], 1)

    def test_bad_shapes(self):
        self.assertEqual(self.send([read()], extra={"lines": []})[1], 400)
        self.assertEqual(PM.ingest(TOKEN, b"{not json", store=self.store, token_file=self.tok, accounts_file=self.acc)[1], 400)
        d, c = self.send([read(screens=["x.png"]), read(profile_visits=-1), read(us_pct=140), read(read_at="yesterday"),
                          read(reel="../x"), read(profile_visits=True)])
        self.assertEqual(c, 200)
        self.assertEqual(d["accepted"], 0)
        self.assertEqual(len(d["rejected"]), 6)

    # --- store shape and sums
    def test_store_shape_sum_and_weighted_us(self):
        d, c = self.send([read(), read(reel="R2", profile_visits=8, link_clicks=None, us_pct=10.0, views=3000,
                                       read_at="2026-11-28T09:00:00+00:00")])
        self.assertEqual((c, d["accepted"]), (200, 2))
        s = self.data()
        self.assertEqual(set(s), {"days", "updated_at"})
        a = s["days"]["2026-11-28"]["ig_19"]
        self.assertEqual(a["profile_visits"], 20)
        self.assertAlmostEqual(a["us_pct"], (30 * 1000 + 10 * 3000) / 4000)
        self.assertEqual(a["us_pct_basis"], "views_weighted")
        self.assertEqual(a["read_at"], "2026-11-28T09:00:00+00:00")
        r2 = a["reels"]["R2"]
        for k, v in {"profile_visits": 8, "profile_visits_total": 8, "first_read": True, "link_clicks": None, "us_pct": 10.0,
                     "views": 3000, "read_at": "2026-11-28T09:00:00+00:00"}.items():
            self.assertEqual(r2[k], v, k)
        self.assertEqual(r2["reads"], [{"profile_visits": 8, "link_clicks": None, "us_pct": 10.0, "views": 3000,
                                        "read_at": "2026-11-28T09:00:00+00:00"}])
        self.assertEqual(sorted(a["first_read_reels"]), ["DflYt1zDHaT", "R2"])
        self.assertEqual(PM.for_day("2026-11-28", store=self.store)["ig_19"]["profile_visits"], 20)
        self.assertEqual(PM.for_day("2026-01-01", store=self.store), {})

    def test_plain_mean_when_a_view_count_is_missing(self):
        self.send([read(), read(reel="R2", us_pct=10.0, views=None)])
        a = self.data()["days"]["2026-11-28"]["ig_19"]
        self.assertAlmostEqual(a["us_pct"], 20.0)
        self.assertEqual(a["us_pct_basis"], "mean")

    def test_missing_stays_null_never_zero(self):
        self.send([read(profile_visits=None, us_pct=None, link_clicks=None, views=None)])
        a = self.data()["days"]["2026-11-28"]["ig_19"]
        self.assertIsNone(a["profile_visits"])
        self.assertIsNone(a["us_pct"])
        self.assertIsNone(a["us_pct_basis"])
        self.assertIsNone(a["reels"]["DflYt1zDHaT"]["link_clicks"])

    def test_partial_profile_visits_sums_what_was_read(self):
        self.send([read(), read(reel="R2", profile_visits=None)])
        self.assertEqual(self.data()["days"]["2026-11-28"]["ig_19"]["profile_visits"], 12)

    def test_ict_day_of_the_read(self):
        self.send([read(read_at="2026-11-28T18:30:00+00:00")])
        self.assertIn("2026-11-29", self.data()["days"])
        self.assertNotIn("2026-11-28", self.data()["days"])

    # --- twice-safe
    def test_same_read_twice_changes_nothing(self):
        self.send([read()])
        before = self.store.read_bytes()
        d, c = self.send([read()])
        self.assertEqual((d["accepted"], d["duplicates"]), (0, 1))
        self.assertEqual(self.store.read_bytes(), before)

    def test_newer_read_of_same_reel_replaces_older_is_ignored(self):
        self.send([read(read_at="2026-11-28T08:00:00+00:00", profile_visits=5)])
        self.send([read(read_at="2026-11-28T10:00:00+00:00", profile_visits=9)])
        d, _ = self.send([read(read_at="2026-11-28T09:00:00+00:00", profile_visits=7)])
        self.assertEqual(d["older"], 1)
        a = self.data()["days"]["2026-11-28"]["ig_19"]
        r = a["reels"]["DflYt1zDHaT"]
        self.assertEqual(r["profile_visits"], 9)     # same day re-read: the latest total, not 5 + 9 + 7
        self.assertEqual(a["profile_visits"], 9)
        self.assertEqual([x["profile_visits"] for x in r["reads"]], [5, 7, 9])   # every raw read kept, in time order

    # --- running totals across days (Insights per-Reel profile visits = the Reel's total so far)
    def day(self, d, acc="ig_19"):
        return self.data()["days"][d][acc]

    def test_next_day_counts_only_the_growth(self):
        self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10)])
        self.send([read(read_at="2026-11-28T05:00:00+00:00", profile_visits=15)])
        self.assertEqual(self.day("2026-11-27")["profile_visits"], 10)
        r = self.day("2026-11-28")["reels"]["DflYt1zDHaT"]
        self.assertEqual((r["profile_visits"], r["profile_visits_total"], r["first_read"]), (5, 15, False))
        self.assertEqual((r["base_total"], r["base_day"]), (10, "2026-11-27"))
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 5)
        self.assertEqual(self.day("2026-11-28")["first_read_reels"], [])

    def test_same_reel_re_read_same_day_takes_latest_total_against_earlier_day(self):
        self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10)])
        self.send([read(read_at="2026-11-28T02:00:00+00:00", profile_visits=12)])
        self.send([read(read_at="2026-11-28T09:00:00+00:00", profile_visits=15)])
        a = self.day("2026-11-28")
        self.assertEqual(a["profile_visits"], 5)
        self.assertEqual(len(a["reels"]["DflYt1zDHaT"]["reads"]), 2)

    def test_read_arriving_out_of_order_recomputes_the_later_day(self):
        self.send([read(read_at="2026-11-28T05:00:00+00:00", profile_visits=15)])
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 15)
        self.assertTrue(self.day("2026-11-28")["reels"]["DflYt1zDHaT"]["first_read"])
        d, _ = self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10)])
        self.assertEqual(d["accepted"], 1)
        self.assertEqual(self.day("2026-11-27")["profile_visits"], 10)
        self.assertTrue(self.day("2026-11-27")["reels"]["DflYt1zDHaT"]["first_read"])
        r = self.day("2026-11-28")["reels"]["DflYt1zDHaT"]
        self.assertEqual((r["profile_visits"], r["first_read"]), (5, False))
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 5)

    def test_gap_day_uses_most_recent_earlier_read_day(self):
        self.send([read(read_at="2026-11-25T05:00:00+00:00", profile_visits=4),
                   read(read_at="2026-11-26T05:00:00+00:00", profile_visits=10),
                   read(read_at="2026-11-28T05:00:00+00:00", profile_visits=14)])
        r = self.day("2026-11-28")["reels"]["DflYt1zDHaT"]
        self.assertEqual((r["profile_visits"], r["base_day"]), (4, "2026-11-26"))

    def test_earlier_day_without_a_number_is_skipped_for_the_base(self):
        self.send([read(read_at="2026-11-26T05:00:00+00:00", profile_visits=10),
                   read(read_at="2026-11-27T05:00:00+00:00", profile_visits=None),
                   read(read_at="2026-11-28T05:00:00+00:00", profile_visits=13)])
        self.assertIsNone(self.day("2026-11-27")["profile_visits"])
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 3)

    def test_lower_later_total_is_kept_raw_flagged_never_negative(self):
        self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10),
                   read(reel="R2", read_at="2026-11-27T05:00:00+00:00", profile_visits=3)])
        self.send([read(read_at="2026-11-28T05:00:00+00:00", profile_visits=8),
                   read(reel="R2", read_at="2026-11-28T05:00:00+00:00", profile_visits=7)])
        a = self.day("2026-11-28")
        r = a["reels"]["DflYt1zDHaT"]
        self.assertEqual((r["profile_visits"], r["profile_visits_total"], r["total_dropped"]), (None, 8, True))
        self.assertEqual(a["profile_visits"], 4)          # R2 grew by 4; the dropped Reel adds nothing, never -2
        self.assertEqual(a["dropped_reels"], ["DflYt1zDHaT"])
        self.send([read(account="ig_20", read_at="2026-11-27T05:00:00+00:00", profile_visits=10),
                   read(account="ig_20", read_at="2026-11-28T05:00:00+00:00", profile_visits=9)])
        self.assertIsNone(self.day("2026-11-28", "ig_20")["profile_visits"])   # the drop alone: null, not 0, not negative

    def test_two_accounts_and_reels_sum_their_own_growth(self):
        self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10),
                   read(reel="R2", read_at="2026-11-28T05:00:00+00:00", profile_visits=6),
                   read(read_at="2026-11-28T05:00:00+00:00", profile_visits=11),
                   read(account="ig_20", read_at="2026-11-28T05:00:00+00:00", profile_visits=50)])
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 7)   # 1 growth + 6 first read
        self.assertEqual(self.day("2026-11-28")["first_read_reels"], ["R2"])
        self.assertEqual(self.day("2026-11-28", "ig_20")["profile_visits"], 50)

    def test_whole_history_sent_twice_or_reversed_ends_the_same(self):
        reads = [read(read_at=f"2026-11-{d}T05:00:00+00:00", profile_visits=v) for d, v in ((25, 2), (26, 9), (27, 9), (28, 20))]
        self.send(reads)
        a = self.data()["days"]
        self.send(reads)
        self.assertEqual(self.data()["days"], a)
        other = Path(tempfile.mkdtemp()) / "pm.json"
        for r in reversed(reads):
            PM.ingest(TOKEN, json.dumps({"reads": [r]}).encode(), store=other, token_file=self.tok, accounts_file=self.acc)
        b = json.loads(other.read_text())["days"]
        self.assertEqual(b, a)
        self.assertEqual([a[f"2026-11-{d}"]["ig_19"]["profile_visits"] for d in (25, 26, 27, 28)], [2, 7, 0, 11])

    def test_old_shape_entry_without_reads_list_is_tolerated(self):
        self.store.write_text(json.dumps({"days": {"2026-11-27": {"ig_19": {"profile_visits": 10, "us_pct": None, "us_pct_basis": None,
            "read_at": "2026-11-27T05:00:00+00:00", "reels": {"DflYt1zDHaT": {"profile_visits": 10, "link_clicks": None,
            "us_pct": None, "views": None, "read_at": "2026-11-27T05:00:00+00:00"}}}}}, "updated_at": None}))
        self.send([read(read_at="2026-11-28T05:00:00+00:00", profile_visits=13)])
        self.assertEqual(self.day("2026-11-28")["profile_visits"], 3)
        self.assertEqual(self.day("2026-11-27")["profile_visits"], 10)

    def test_daily_log_reads_the_account_number(self):
        self.send([read(read_at="2026-11-27T05:00:00+00:00", profile_visits=10)])
        self.send([read(read_at="2026-11-28T05:00:00+00:00", profile_visits=15, us_pct=40.0)])
        import daily_log as DLG
        src = {"phone": self.data()["days"], "link": {}}
        cols = DLG._store_cols("2026-11-28", "ig_19", src)
        self.assertEqual((cols["profile_visits"], cols["us_pct"]), (5, 40.0))

    # --- files
    def test_half_written_store_is_kept_aside_and_writes_are_atomic(self):
        self.store.write_text('{"days": {"2026-11-27": ')
        d, c = self.send([read()])
        self.assertEqual(c, 200)
        self.assertIn("2026-11-28", self.data()["days"])
        self.assertTrue(list(self.tmp.glob("phone_metrics.json.corrupt-*")))
        self.assertFalse([p for p in self.tmp.iterdir() if p.name.endswith(".tmp")])

    def test_route_is_wired_in_app(self):
        src = (ROOT / "dashboard" / "app.py").read_text(encoding="utf-8")
        i = src.find('"/api/dash/v1/ingest/phone-metrics"')
        self.assertGreater(i, 0)
        block = src[i:i + 600]
        self.assertIn("phone_metrics", block)
        self.assertIn('X-Ingest-Token', block)


if __name__ == "__main__":
    unittest.main()
