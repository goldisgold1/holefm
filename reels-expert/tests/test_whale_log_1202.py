"""money2-1202 C-MN04, R-WHALE-LOG ("Vincent logs each whale sale made on the other platform by hand, one row a day (date, platform,
amount, source account if known), so NET can be checked against the real money. NET itself stays Stacked-only."): the store, its
checks, and the owner P&L line beside NET (never inside it). Temp state only."""
import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import owner_pnl as OP  # noqa: E402
import whale_log as WL  # noqa: E402

NOW = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)


class Store(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="wl1202-")) / "whale_log.jsonl"

    def add(self, **kw):
        a = {"date": "2026-12-09", "platform": "OnlyFans", "usd": 350.0, "account": "@scarlett", "now": NOW, "path": self.p, **kw}
        return WL.add(**a)

    def test_a_row_is_kept_owner_only(self):
        r = self.add()
        self.assertEqual(350.0, r["usd"])
        self.assertEqual("0o600", oct(stat.S_IMODE(os.stat(self.p).st_mode)))
        self.assertEqual([r["id"]], [x["id"] for x in WL.rows(self.p)])

    def test_the_same_sale_twice_is_one_row(self):
        self.add()
        with self.assertRaises(WL.Refused):
            self.add()
        self.assertEqual(1, len(WL.rows(self.p)))

    def test_bad_input_is_refused(self):
        for kw in ({"usd": 0}, {"usd": -5}, {"usd": "abc"}, {"date": "2026-13-01"}, {"date": "2026-12-11"}, {"platform": ""}):
            with self.assertRaises(WL.Refused, msg=str(kw)):
                self.add(**kw)
        self.assertEqual([], WL.rows(self.p))

    def test_remove_keeps_the_record(self):
        r = self.add()
        WL.remove(r["id"], now=NOW, path=self.p)
        self.assertEqual([], WL.rows(self.p))
        self.assertEqual(2, len(self.p.read_text().splitlines()), "removal is a row, nothing deleted")

    def test_month_total(self):
        self.add()
        self.add(date="2026-11-30", usd=100.0)
        m = WL.month(self.p, "2026-12")
        self.assertEqual((350.0, 1), (m["usd"], m["rows"]))


class OwnerBook(unittest.TestCase):
    def test_pnl_shows_the_log_beside_net_never_inside(self):
        d = Path(tempfile.mkdtemp(prefix="wlpnl-"))
        (d / "stacked_month.json").write_text(json.dumps({"months": {"2026-12": {"net": 300.0, "count": 3}}, "read_at": NOW.isoformat()}))
        WL.add(date="2026-12-09", platform="OnlyFans", usd=350.0, now=NOW, path=d / "whale_log.jsonl")
        doc = OP.build(NOW, OP.load_sources(NOW, d))
        self.assertEqual(300.0, doc["revenue"]["net"], "NET stays Stacked-only")
        self.assertEqual(350.0, doc["revenue"]["off_platform_whales"]["usd"])
        self.assertIn("not in NET", doc["revenue"]["off_platform_whales"]["label"])
        self.assertTrue(any("other platform" in x for x in OP.summary_lines(doc)))

    def test_no_log_yet_is_none_logged(self):
        d = Path(tempfile.mkdtemp(prefix="wlpnl-"))
        doc = OP.build(NOW, OP.load_sources(NOW, d))
        self.assertEqual(0, doc["revenue"]["off_platform_whales"]["rows"])


class NotForTheCoo(unittest.TestCase):
    def test_no_page_feed_or_api_reads_the_log(self):
        hits = []
        for base in ("core", "dashboard"):
            for f in (ROOT / base).rglob("*.py"):
                if f.name in ("whale_log.py", "owner_pnl.py") or ".bak" in f.name:
                    continue
                try:
                    if "whale_log" in f.read_text(encoding="utf-8", errors="ignore"):
                        hits.append(str(f))
                except OSError:
                    pass
        self.assertEqual([], hits)


if __name__ == "__main__":
    unittest.main()
