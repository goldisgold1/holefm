"""money2-1202 (Part 15 Money tracing + Part N Telegram selling), stacked_net per-fan read:
  C-MN02  a same-day TEST join makes the signup match "low" (the signup may be the test member's).
  C-MN01  a Stacked paid-link sale (the Telegram seller's "For cutie" links) goes to a "Telegram seller" row, never to the account
          the fan came in through (R-WHALE "one number everywhere (... Telegram seller ...)").
  C-MN11  (decision A46, Vincent Dec 1 "the guess are enough, we just need rough estimates") money split by visitor share is labelled
          "estimate (visitor share), low": it stays at account level (by_account, model NET), is never shown as traced, and never
          reaches a Test, a cluster or a Reel.
Stubs only; never live state."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import stacked_net as SN  # noqa: E402

NOW = datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc)
LINKS = [{"code": "AAA", "name": "IG1", "createdAt": "2026-10-01T00:00:00Z",
          "series": [{"day": "2026-11-10", "signups": 1}, {"day": "2026-11-12", "signups": 2},
                     {"day": "2026-11-20", "unique": 3}]},
         {"code": "BBB", "name": "FB1", "createdAt": "2026-10-01T00:00:00Z",
          "series": [{"day": "2026-11-20", "unique": 1}]}]
PROFILES = [{"id": "acct_A", "stacked_link_match": ["IG1"]}, {"id": "acct_B", "stacked_link_match": ["FB1"]}]
TESTS = [{"id": "camp_1", "profile_id": "acct_A", "created": "2026-11-01T00:00:00", "evidence_domain": "reel",
          "strategy_cluster": {"id": "C5", "label": "Direct"},
          "qualification_read": {"rows": [{"post_id": "p1", "views": 1000000}]}}]
POSTS = [{"test_id": "camp_1", "rv_id": "RV1", "zernio_post_id": "p1", "published_at": "2026-11-09T10:00:00Z"}]


def ledger(extra_members=(), extra_tx=()):
    m = [{"fan": "f1", "joinedAt": "2026-11-10T08:00:00Z"},                     # alone on IG1's signup day -> medium
         {"fan": "f2", "joinedAt": "2026-11-12T08:00:00Z"},                     # same day as a TEST member -> low
         {"fan": "t1", "joinedAt": "2026-11-12T09:00:00Z", "tier": "Test"},
         *extra_members]
    tx = [{"fan": "f1", "at": "2026-11-11T00:00:00Z", "net": 100.0, "type": "ppv_message"},
          {"fan": "f1", "at": "2026-11-13T00:00:00Z", "net": 50.0, "type": "ppv_message", "paid_link": True},
          {"fan": "f2", "at": "2026-11-13T00:00:00Z", "net": 20.0, "type": "tip"},
          {"fan": "f9", "at": "2026-11-20T10:00:00Z", "net": 40.0, "type": "ppv_message", "paid_link": True},  # non-member buyer
          *extra_tx]
    return {"creators": [{"links": LINKS, "members": m, "transactions": tx}]}


def build(**kw):
    return SN.build(ledger(**kw), PROFILES, {}, TESTS, {}, None, now=NOW, posts=POSTS)


def fan(out, fid):
    return next(r for r in out["fans"] if r["fan"] == fid)


class SameDayTestJoin(unittest.TestCase):
    def test_alone_on_the_signup_day_stays_medium(self):
        self.assertEqual("medium", fan(build(), "f1")["confidence"])

    def test_a_test_member_joining_the_same_day_makes_it_low(self):
        r = fan(build(), "f2")
        self.assertEqual("stacked_signup", r["method"])
        self.assertEqual("low", r["confidence"])
        self.assertIn("test member", r["confidence_why"])

    def test_the_test_member_itself_is_unchanged(self):
        self.assertTrue(fan(build(), "t1")["test_member"])


class PaidLinkSeller(unittest.TestCase):
    def test_paid_link_money_goes_to_the_telegram_seller_row(self):
        out = build()
        acc = {r["account_id"]: r for r in out["by_account"]}
        self.assertIn(SN.SELLER_ID, acc)
        self.assertEqual(90.0, acc[SN.SELLER_ID]["net"], "f1's $50 paid link + f9's $40 paid link")
        self.assertEqual("Telegram seller (Stacked paid links)", acc[SN.SELLER_ID]["account"])

    def test_the_entry_account_keeps_only_the_fans_other_spend(self):
        acc = {r["account_id"]: r["net"] for r in build()["by_account"]}
        self.assertEqual(120.0, acc["acct_A"], "f1 $100 chat PPV + f2 $20 tip; f1's $50 paid link is the seller's")

    def test_month_block_and_coverage_carry_the_seller(self):
        out = build()
        nov = out["by_month"]["2026-11"]
        self.assertEqual(90.0, nov["by_account"][SN.SELLER_ID])
        self.assertEqual(90.0, nov["by_basis"]["paid_link"])
        self.assertEqual(90.0, out["coverage"]["by_basis"]["paid_link"])

    def test_a_paid_link_sale_never_reaches_a_test_or_reel(self):
        out = build()
        self.assertEqual(120.0, out["by_test"]["camp_1"]["net"], "f1's chat PPV + f2's tip while camp_1 was live, no paid link")
        self.assertEqual({"RV1": 120.0}, out["by_reel"])

    def test_fan_row_says_how_much_went_through_paid_links(self):
        self.assertEqual(50.0, fan(build(), "f1")["paid_link_net"])


class VisitorShareEstimate(unittest.TestCase):
    def setUp(self):
        # f5: not a member, buys by chat on a day with link visitors only -> split by visitor share (stacked_click, low)
        self.out = build(extra_tx=[{"fan": "f5", "at": "2026-11-20T12:00:00Z", "net": 80.0, "type": "ppv_message"}])
        self.f5 = fan(self.out, "f5")

    def test_split_by_visitor_share_is_labelled_estimate_low(self):
        self.assertEqual("stacked_click", self.f5["method"])
        self.assertEqual("estimate (visitor share), low", self.f5["basis_label"])

    def test_it_stays_at_account_level(self):
        acc = {r["account_id"]: r for r in self.out["by_account"]}
        self.assertEqual(60.0, acc["acct_A"]["estimate_net"], "3 of 4 visitors on IG1")
        self.assertEqual(180.0, acc["acct_A"]["net"], "account NET keeps the estimate (A46: stays at account level)")
        self.assertEqual(180.0, self.out["by_month"]["2026-11"]["by_account"]["acct_A"], "model NET reads by_account")

    def test_it_is_never_shown_as_traced(self):
        nov = self.out["by_month"]["2026-11"]
        self.assertEqual(80.0, nov["estimate_account"])
        self.assertEqual(nov["credited_account"] - 80.0, nov["traced_account"])
        cov = self.out["coverage"]
        self.assertEqual(80.0, cov["net_estimate_account"])
        self.assertEqual(round(100 * cov["net_traced_account"] / cov["net_total"], 1), cov["traced_account_pct"])
        self.assertEqual(80.0, cov["by_basis"]["visitor_estimate"])
        for w in (self.out["coverage_month"], self.out["coverage_since_links"]):
            self.assertEqual(80.0, w["estimate_account"])
            self.assertEqual(w["credited_account"] - 80.0, w["traced_account"])

    def test_it_never_reaches_a_test_cluster_or_reel(self):
        t = self.out["by_test"]["camp_1"]
        self.assertEqual(120.0, t["net"])
        self.assertEqual(60.0, t["estimate_net"])
        self.assertEqual({"RV1": 120.0}, self.out["by_reel"])
        cl = {r["cluster"]: r["net"] for r in self.out["by_cluster"]}
        self.assertEqual(120.0, cl["C5 Direct"])

    def test_weekly_traced_share_leaves_the_estimate_out(self):
        wk = {w["week_of"]: w for w in self.out["weeks"]}["2026-11-16"]
        self.assertEqual(80.0, wk["estimate_account"])
        self.assertEqual(40.0, wk["traced_account"], "the week's only traced sale is f9's paid link")


class Labels(unittest.TestCase):
    def test_every_basis_has_a_plain_label(self):
        for k in ("exact", "paid_link", "signup_guess", "visitor_estimate", "not_traced"):
            self.assertIn(k, SN.BASIS_LABEL)


if __name__ == "__main__":
    unittest.main()
