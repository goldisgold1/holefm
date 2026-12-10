"""ap1128 builder A: the daily log reads two per-day stores straight from their files.
  state/link_daily.json     {"days": {UTC day: {account: {visits, clicks, us_clicks}}}}  -> link_visits_utc / link_clicks_utc / link_us_clicks_utc
  state/phone_metrics.json  {"days": {ICT day: {account: {profile_visits, us_pct, read_at, reels}}}} -> profile_visits / us_pct
Missing file, half-written file, missing day/account/key = empty (None), never an invented 0. The log stays a pure rebuild:
writing a day twice gives the same bytes. Stubs and temp dirs only, never live state.
Run: .venv/bin/python -m unittest tests.test_daily_log_sources_1128   (or python3 tests/test_daily_log_sources_1128.py [daily_log.py])"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if __name__ == "__main__" and len(sys.argv) > 1 else ROOT / "core" / "daily_log.py"
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("dl_sources_under_test", SRC)
DL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DL)

LINK = {"2026-11-20": {"ig_a": {"visits": 40, "clicks": 9, "us_clicks": 4}, "ig_b": {"visits": 7}}}
PHONE = {"2026-11-20": {"ig_a": {"profile_visits": 31, "us_pct": 37.5, "read_at": "2026-11-20T10:00:00+07:00", "reels": {"X": {}}},
                        "ig_b": {"profile_visits": None, "us_pct": None, "read_at": "2026-11-20T10:00:00+07:00"}}}


def rows(day, **extra):
    src = {"accounts": ["ig_a", "ig_b", "ig_c"], "posts": [], **extra}
    return {r.get("account"): r for r in DL.build_day(day, src) if r.get("account")}


class LinkColumns(unittest.TestCase):
    def test_columns_from_the_same_calendar_date(self):
        r = rows("2026-11-20", link=LINK)
        self.assertEqual((r["ig_a"]["link_visits_utc"], r["ig_a"]["link_clicks_utc"], r["ig_a"]["link_us_clicks_utc"]), (40, 9, 4))

    def test_missing_key_or_account_stays_empty(self):
        r = rows("2026-11-20", link=LINK)
        self.assertEqual(r["ig_b"]["link_visits_utc"], 7)
        self.assertIsNone(r["ig_b"]["link_clicks_utc"])
        self.assertIsNone(r["ig_b"]["link_us_clicks_utc"])
        for k in ("link_visits_utc", "link_clicks_utc", "link_us_clicks_utc"):
            self.assertIn(k, r["ig_c"])
            self.assertIsNone(r["ig_c"][k])

    def test_other_day_is_not_shifted_in(self):
        r = rows("2026-11-21", link=LINK)   # no UTC-to-ICT shifting: Nov 21 has no link row
        self.assertIsNone(r["ig_a"]["link_visits_utc"])

    def test_junk_values_are_not_numbers(self):
        r = rows("2026-11-20", link={"2026-11-20": {"ig_a": {"visits": "x", "clicks": True, "us_clicks": -1}, "ig_b": "bad"}})
        self.assertIsNone(r["ig_a"]["link_visits_utc"])
        self.assertIsNone(r["ig_a"]["link_clicks_utc"])
        self.assertIsNone(r["ig_a"]["link_us_clicks_utc"])
        self.assertIsNone(r["ig_b"]["link_visits_utc"])

    def test_real_zero_is_kept(self):
        r = rows("2026-11-20", link={"2026-11-20": {"ig_a": {"visits": 0, "clicks": 0, "us_clicks": 0}}})
        self.assertEqual(r["ig_a"]["link_visits_utc"], 0)


class PhoneColumns(unittest.TestCase):
    def test_profile_visits_and_us_share(self):
        r = rows("2026-11-20", phone=PHONE)
        self.assertEqual(r["ig_a"]["profile_visits"], 31)
        self.assertEqual(r["ig_a"]["us_pct"], 37.5)

    def test_null_and_missing_stay_empty(self):
        r = rows("2026-11-20", phone=PHONE)
        for acc in ("ig_b", "ig_c"):
            self.assertIn("profile_visits", r[acc])
            self.assertIsNone(r[acc]["profile_visits"])
            self.assertIn("us_pct", r[acc])
            self.assertIsNone(r[acc]["us_pct"])

    def test_no_stores_at_all_still_builds(self):
        r = rows("2026-11-20")
        self.assertEqual(r["ig_a"]["posts"], 0)


class ArchivedAccounts(unittest.TestCase):
    """A rebuild must not drop the Reels of an account archived later: it keeps a row on the days it published."""
    POSTS = [{"profile_id": "ig_old", "status": "published", "published_at": "2026-11-10T03:00:00Z", "post_url": "https://www.instagram.com/reel/OLD/"}]

    def test_archived_account_keeps_its_publish_days(self):
        src = {"accounts": ["ig_a"], "accounts_archived": ["ig_old"], "posts": self.POSTS}
        r = {x.get("account"): x for x in DL.build_day("2026-11-10", src) if x.get("account")}
        self.assertEqual(r["ig_old"]["posts"], 1)
        self.assertEqual(r["ig_a"]["posts"], 0)

    def test_archived_account_has_no_empty_rows(self):
        src = {"accounts": ["ig_a"], "accounts_archived": ["ig_old"], "posts": self.POSTS}
        r = {x.get("account") for x in DL.build_day("2026-11-11", src) if x.get("account")}
        self.assertEqual(r, {"ig_a"})


class StoreFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._state = DL.STATE
        DL.STATE = self.tmp

    def tearDown(self):
        DL.STATE = self._state

    def test_missing_files(self):
        self.assertEqual(DL._days("link_daily.json"), {})
        self.assertEqual(DL._days("phone_metrics.json"), {})

    def test_half_written_and_wrong_shape(self):
        (self.tmp / "link_daily.json").write_text('{"days": {"2026-11-20": {"ig_a": {"vis', encoding="utf-8")
        (self.tmp / "phone_metrics.json").write_text('{"days": []}', encoding="utf-8")
        self.assertEqual(DL._days("link_daily.json"), {})
        self.assertEqual(DL._days("phone_metrics.json"), {})
        (self.tmp / "phone_metrics.json").write_text('[1, 2]', encoding="utf-8")
        self.assertEqual(DL._days("phone_metrics.json"), {})

    def test_reads_the_days(self):
        (self.tmp / "link_daily.json").write_text(json.dumps({"days": LINK}), encoding="utf-8")
        self.assertEqual(DL._days("link_daily.json"), LINK)

    def test_same_bytes_on_rewrite(self):
        src = {"accounts": ["ig_a", "ig_b"], "posts": [], "link": LINK, "phone": PHONE}
        out = self.tmp / "out"
        a = DL.write_day("2026-11-20", src, out_dir=out).read_bytes()
        b = DL.write_day("2026-11-20", src, out_dir=out).read_bytes()
        self.assertEqual(a, b)
        self.assertIn(b'"link_visits_utc": 40', a)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
