"""subsweek-1201 (Vincent Dec 1, approved): per account per ICT week (Mon-Sun) in the daily log: link clicks, new subscribers traced
to the account (with Stacked's confidence label kept) and NET. Rules proven here (temp folders only, never live state):
 W1 link visits / clicks per account per week = the UTC link days with the same calendar dates Mon-Sun; the days found are counted;
    no stored day = None, never 0
 W2 new subscribers = real members (no internal Test tier, current members only) by the ICT day they joined, split over accounts
    the way the NET trace splits the fan, kept per confidence; the label is the weakest confidence that counted
 W3 NET per account per week = each traced fan's NET that week x the fan's account share, per confidence; it adds up to the
    NET trace's own weekly traced total
 W4 no NET trace on file = subscribers and NET are None (missing), never 0; the link numbers still land
 W5 one week row per week: all new members, the traced part, the untraced rest, NET all / traced; the running week is not complete
 W6 the weeks go to <daily log>/weeks/<Monday>.jsonl, the same bytes twice; the day files and their rows are unchanged
 W7 run() writes the day files and the weeks
Run: .venv/bin/python -m unittest tests.test_daily_log_weeks_1201
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "core" / "daily_log.py"
spec = importlib.util.spec_from_file_location("dl_weeks_under_test", SRC)
DL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DL)

LINK = {  # UTC link days -> account -> counts
    "2026-11-23": {"ig_a": {"visits": 5, "clicks": 2, "us_clicks": 1}},              # Mon, week of 11-23
    "2026-11-29": {"ig_a": {"visits": 3, "clicks": 1, "us_clicks": 0},               # Sun, same week
                   "ig_b": {"visits": 4, "clicks": 0, "us_clicks": 0}},
    "2026-11-30": {"ig_a": {"visits": 7, "clicks": 3, "us_clicks": 1}},              # Mon, week of 11-30
}
FANS = [
    # joined Sun 29 Nov 10:00 UTC = Sun 17:00 ICT -> week of 11-23; exact link code
    {"fan": "f1", "member": True, "test_member": False, "joined": "2026-11-29T10:00:00Z", "confidence": "high", "method": "exact",
     "account_ids": {"ig_a": 1.0}, "net": 30.0, "net_by_week": {"2026-11-23": 10.0, "2026-11-30": 20.0}},
    # joined Sun 29 Nov 23:36 UTC = Mon 30 Nov 06:36 ICT -> week of 11-30; Stacked signup, one link
    {"fan": "f2", "member": True, "test_member": False, "joined": "2026-11-29T23:36:25Z", "confidence": "medium", "method": "stacked_signup",
     "account_ids": {"ig_a": 1.0}, "net": 9.0, "net_by_week": {"2026-11-30": 9.0}},
    # joined week of 11-23, clicks only, split over two accounts
    {"fan": "f3", "member": True, "test_member": False, "joined": "2026-11-24T05:00:00Z", "confidence": "low", "method": "stacked_click",
     "account_ids": {"ig_a": 0.5, "ig_b": 0.5}, "net": 4.0, "net_by_week": {"2026-11-23": 4.0}},
    # the internal Test tier: never a subscriber
    {"fan": "f4", "member": True, "test_member": True, "joined": "2026-11-24T05:00:00Z", "confidence": "medium", "method": "stacked_signup",
     "account_ids": {"ig_a": 1.0}, "net": 0.0, "net_by_week": {}},
    # no longer a member (no join day): its NET still counts, never a new subscriber
    {"fan": "f5", "member": False, "test_member": False, "joined": None, "confidence": "low", "method": "stacked_click",
     "account_ids": {"ig_b": 1.0}, "net": 8.0, "net_by_week": {"2026-11-23": 6.0, "2026-11-30": 2.0}},
    # joined, no signal: not traced to any account
    {"fan": "f6", "member": True, "test_member": False, "joined": "2026-11-25T05:00:00Z", "confidence": None, "method": "none",
     "account_ids": {}, "net": 2.0, "net_by_week": {"2026-11-23": 2.0}},
]
SN = {"at": "2026-12-01T15:12:02Z", "fans": FANS,
      "weeks": [{"week_of": "2026-11-23", "net": 25.0, "traced_account": 20.0},
                {"week_of": "2026-11-30", "net": 33.0, "traced_account": 31.0}]}
TODAY = "2026-12-01"   # ICT; the week of 11-30 is still running


def src(**kw):
    return {"accounts": ["ig_a", "ig_b"], "posts": [], "link": LINK, "sn": SN, **kw}


class Weeks(unittest.TestCase):
    def setUp(self):
        self.w = DL.build_weeks(src(), TODAY)
        self.acc = {(wk, r["account"]): r for wk, rows in self.w.items() for r in rows if r.get("row") == "account_week"}
        self.tot = {wk: r for wk, rows in self.w.items() for r in rows if r.get("row") == "week"}

    def test_w1_link_per_week(self):
        a = self.acc[("2026-11-23", "ig_a")]
        self.assertEqual((a["link_visits_utc"], a["link_clicks_utc"], a["link_days"]), (8, 3, 2))
        b = self.acc[("2026-11-23", "ig_b")]
        self.assertEqual((b["link_visits_utc"], b["link_clicks_utc"], b["link_days"]), (4, 0, 1))
        self.assertEqual(self.acc[("2026-11-30", "ig_a")]["link_clicks_utc"], 3)

    def test_w1_no_link_day_is_none(self):
        b = self.acc[("2026-11-30", "ig_b")]          # NET only that week, no link row stored
        self.assertIsNone(b.get("link_clicks_utc"))
        self.assertIsNone(b.get("link_visits_utc"))
        self.assertEqual(b["link_days"], 0)

    def test_w2_subs_by_ict_join_week_and_confidence(self):
        a = self.acc[("2026-11-23", "ig_a")]
        self.assertEqual(a["subs_new"], 1.5)
        self.assertEqual(a["subs_by_confidence"], {"high": 1.0, "low": 0.5})
        self.assertEqual(a["subs_confidence"], "low")
        a2 = self.acc[("2026-11-30", "ig_a")]          # the 23:36 UTC Sunday join is a Monday in ICT
        self.assertEqual((a2["subs_new"], a2["subs_confidence"]), (1.0, "medium"))
        b = self.acc[("2026-11-23", "ig_b")]
        self.assertEqual((b["subs_new"], b["subs_confidence"]), (0.5, "low"))

    def test_w2_zero_traced_is_zero_without_a_label(self):
        b = self.acc[("2026-11-30", "ig_b")]
        self.assertEqual((b["subs_new"], b["subs_confidence"]), (0.0, None))

    def test_w3_net_per_account_and_confidence(self):
        a = self.acc[("2026-11-23", "ig_a")]
        self.assertEqual(a["net_usd"], 12.0)
        self.assertEqual(a["net_by_confidence"], {"high": 10.0, "low": 2.0})
        self.assertEqual(a["net_confidence"], "low")
        b = self.acc[("2026-11-23", "ig_b")]
        self.assertEqual((b["net_usd"], b["net_by_confidence"]), (8.0, {"low": 8.0}))
        traced = sum(r["net_usd"] for (wk, _), r in self.acc.items() if wk == "2026-11-23")
        self.assertEqual(traced, SN["weeks"][0]["traced_account"])

    def test_w5_week_row(self):
        t = self.tot["2026-11-23"]
        self.assertEqual((t["subs_new_all"], t["subs_traced"], t["subs_not_traced"]), (3, 2.0, 1.0))
        self.assertEqual((t["net_usd_all"], t["net_usd_traced"]), (25.0, 20.0))
        self.assertTrue(t["complete"])
        self.assertEqual(t["week_end"], "2026-11-29")
        self.assertFalse(self.tot["2026-11-30"]["complete"])
        self.assertEqual(self.tot["2026-11-30"]["subs_new_all"], 1)

    def test_w2_no_future_week(self):
        w = DL.build_weeks(src(), "2026-11-25")
        self.assertNotIn("2026-11-30", w)


class Missing(unittest.TestCase):
    def test_w4_no_trace_is_missing_not_zero(self):
        for sn in ({}, None, {"at": "x"}):
            w = DL.build_weeks(src(sn=sn), TODAY)
            a = next(r for r in w["2026-11-23"] if r.get("account") == "ig_a")
            self.assertEqual(a["link_clicks_utc"], 3)
            for k in ("subs_new", "net_usd", "subs_confidence", "net_confidence"):
                self.assertIsNone(a[k], (sn, k))
            t = next(r for r in w["2026-11-23"] if r.get("row") == "week")
            self.assertIsNone(t["subs_new_all"])
            self.assertIsNone(t["net_usd_all"])


class Files(unittest.TestCase):
    def test_w6_weeks_folder_same_bytes_days_unchanged(self):
        out = Path(tempfile.mkdtemp(prefix="dlw-"))
        day_before = DL.build_day("2026-11-29", src())
        p = DL.write_day("2026-11-29", src(), out_dir=out)
        paths = DL.write_weeks(src(), TODAY, out_dir=out)
        self.assertEqual(sorted(x.name for x in paths), ["2026-11-23.jsonl", "2026-11-30.jsonl"])
        self.assertTrue(all(x.parent == out / "weeks" for x in paths))
        a = (out / "weeks" / "2026-11-23.jsonl").read_bytes()
        DL.write_weeks(src(), TODAY, out_dir=out)
        self.assertEqual((out / "weeks" / "2026-11-23.jsonl").read_bytes(), a)
        rows = [json.loads(x) for x in a.decode().splitlines()]
        self.assertEqual(rows[0]["row"], "week")
        self.assertEqual(DL.build_day("2026-11-29", src()), day_before)
        self.assertEqual(sorted(x.name for x in out.glob("*.jsonl")), [p.name], "no week file among the day files")

    def test_w7_run_writes_days_and_weeks(self):
        out = Path(tempfile.mkdtemp(prefix="dlr-"))
        saved = (DL.OUT, DL.load_sources)
        DL.OUT, DL.load_sources = out, (lambda: src())
        try:
            paths = DL.run("2026-11-30", 1)
        finally:
            DL.OUT, DL.load_sources = saved
        self.assertTrue((out / "2026-11-30.jsonl").exists() and (out / "2026-11-29.jsonl").exists())
        self.assertTrue((out / "weeks" / "2026-11-23.jsonl").exists())
        self.assertIn(str(out / "weeks" / "2026-11-30.jsonl"), paths)


if __name__ == "__main__":
    unittest.main()
