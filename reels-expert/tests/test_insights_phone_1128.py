"""Builder H, Nov 28 (autopilot wiring Task 1.3): the Insights reader takes US share and profile visits from the phone
reader's store (core/phone_metrics.for_day) where Zernio gives none.

Rules proven: a Zernio number is never replaced (the phone number is only added under "phone"); when Zernio is not
measurable / errors, us_pct_est = the phone's US share with basis "phone_reel_reads" and "at" = the phone read time,
the Zernio answer kept under "zernio"; today's ICT phone day first, else yesterday's, older reads are not used;
running twice gives the same result; a test gets the summed latest running totals of its own Reels.
Pure: temp files only; nothing live is read or written."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import insights_reader as IR  # noqa: E402
import phone_metrics as PM  # noqa: E402

TOKEN = "t0k-test-only"
NOT_MEAS = {"us_pct_est": None, "basis": "not_measurable", "why": "Instagram needs 100+ engagements this week", "ts": 1.0,
            "at": "2026-11-28T01:00:00Z"}


def rd(**kw):
    r = {"account": "ig_19", "reel": "R1", "read_at": "2026-11-28T05:00:00+00:00", "exit_country": "US",
         "profile_visits": 10, "link_clicks": None, "us_pct": 40.0, "views": 1000}
    r.update(kw)
    return r


class InsightsPhone(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "phone_metrics.json"
        (self.tmp / "tok").write_text(TOKEN)
        (self.tmp / "acc.json").write_text(json.dumps({"profiles": [{"id": a, "platform": "instagram"} for a in ("ig_19", "ig_20")]}))

    def send(self, reads):
        d, c = PM.ingest(TOKEN, json.dumps({"reads": reads}).encode(), store=self.store, token_file=self.tmp / "tok",
                         accounts_file=self.tmp / "acc.json")
        self.assertEqual(c, 200)

    def fill(self, d, today="2026-11-28", camps=()):
        return IR.apply_phone(d, today, store=self.store, campaigns=list(camps))

    def test_fills_us_share_where_zernio_has_none(self):
        self.send([rd(), rd(reel="R2", us_pct=20.0, views=1000, profile_visits=4)])
        d = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}})
        a = d["accounts"]["ig_19"]
        self.assertEqual((a["us_pct_est"], a["basis"]), (30.0, "phone_reel_reads"))
        self.assertEqual(a["at"], "2026-11-28T05:00:00Z")
        self.assertEqual(a["zernio"]["basis"], "not_measurable")
        self.assertEqual(a["phone"], {"day": "2026-11-28", "us_pct": 30.0, "us_pct_basis": "views_weighted",
                                      "profile_visits": 14, "read_at": "2026-11-28T05:00:00+00:00"})
        self.assertEqual(a["profile_visits"], 14)

    def test_zernio_number_is_never_replaced(self):
        z = {"us_pct_est": 55.0, "basis": "account_engaged_audience_7d", "engaged_total": 300, "ts": 1.0, "at": "2026-11-28T01:00:00Z"}
        self.send([rd()])
        a = self.fill({"accounts": {"ig_19": dict(z)}, "tests": {}})["accounts"]["ig_19"]
        self.assertEqual((a["us_pct_est"], a["basis"], a["at"]), (55.0, "account_engaged_audience_7d", "2026-11-28T01:00:00Z"))
        self.assertEqual(a["phone"]["us_pct"], 40.0)
        self.assertEqual(a["profile_visits"], 10)

    def test_yesterday_used_when_today_empty_older_not(self):
        self.send([rd(read_at="2026-11-27T05:00:00+00:00")])
        a = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}})["accounts"]["ig_19"]
        self.assertEqual((a["us_pct_est"], a["phone"]["day"]), (40.0, "2026-11-27"))
        a = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}}, today="2026-11-30")["accounts"]["ig_19"]
        self.assertIsNone(a["us_pct_est"])
        self.assertEqual(a["basis"], "not_measurable")
        self.assertNotIn("phone", a)

    def test_phone_only_account_is_added(self):
        self.send([rd(account="ig_20")])
        a = self.fill({"accounts": {}, "tests": {}})["accounts"]["ig_20"]
        self.assertEqual((a["us_pct_est"], a["basis"]), (40.0, "phone_reel_reads"))
        self.assertIsNone(a["zernio"]["us_pct_est"])

    def test_no_phone_us_share_keeps_not_measurable(self):
        self.send([rd(us_pct=None)])
        a = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}})["accounts"]["ig_19"]
        self.assertEqual((a["us_pct_est"], a["basis"]), (None, "not_measurable"))
        self.assertEqual(a["profile_visits"], 10)

    def test_twice_and_after_phone_goes_stale_restores_zernio(self):
        self.send([rd()])
        d = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}})
        once = json.dumps(d, sort_keys=True)
        self.assertEqual(json.dumps(self.fill(json.loads(once)), sort_keys=True), once)
        a = self.fill(json.loads(once), today="2026-12-05")["accounts"]["ig_19"]
        self.assertEqual((a["us_pct_est"], a["basis"], a["at"]), (None, "not_measurable", "2026-11-28T01:00:00Z"))
        self.assertNotIn("zernio", a)

    def test_test_gets_its_reels_latest_running_totals(self):
        self.send([rd(read_at="2026-11-27T05:00:00+00:00", profile_visits=6), rd(profile_visits=10),
                   rd(reel="R2", profile_visits=3), rd(reel="R9", profile_visits=99)])
        camps = [{"id": "camp_1", "profile_id": "ig_19", "qualification_read": {"rows": [
            {"reel_url": "https://www.instagram.com/reel/R1/"}, {"reel_url": "https://www.instagram.com/reel/R2/?x=1"},
            {"reel_url": "https://www.instagram.com/reel/R3/"}, {"reel_url": "https://www.instagram.com/reel/R9/", "status": "removed"}]}},
                 {"id": "camp_2", "profile_id": "ig_19", "archived": True, "qualification_read": {"rows": [{"reel_url": ".../reel/R1/"}]}}]
        d = self.fill({"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {"camp_1": {"reach": 5}}}, camps=camps)
        t = d["tests"]["camp_1"]
        self.assertEqual((t["profile_visits_phone"], t["phone_reels_read"]), (13, 2))
        self.assertEqual(t["reach"], 5)
        self.assertNotIn("camp_2", d["tests"])

    def test_missing_store_changes_nothing(self):
        d = {"accounts": {"ig_19": dict(NOT_MEAS)}, "tests": {}}
        self.assertEqual(self.fill(json.loads(json.dumps(d))), d)


if __name__ == "__main__":
    unittest.main()
