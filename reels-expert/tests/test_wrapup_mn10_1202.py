"""wrapup-1202 C-MN10: the doctor's Sales section (owner-only). Each row reads its one home; missing = grey "not read", never 0 or
green; the file is written 0600 and never into doctor.json; the chat app's rows stay grey unless the doctor hands its card in.
Temp state only; the chat app is never opened here."""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import doctor_sales as DS  # noqa: E402

NOW = datetime(2026, 12, 15, 5, 0, tzinfo=timezone.utc)   # Dec 15 12:00 ICT: 15 of 31 days


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def src(net=3000.0, read_h=0.5, health_ok=True, unread=0, goal=5000.0):
    return {"stacked_month.json": {"read_at": iso(NOW - timedelta(hours=read_h)), "months": {"2026-12": {"net": net}}},
            "stacked_net_health.json": {"at": iso(NOW - timedelta(hours=read_h)), "ok": health_ok, "unread_links": unread},
            "stacked_net.json": {"coverage_month": {"by_basis": {"exact": 100.0, "paid_link": 50.0, "visitor_estimate": 539.1, "not_traced": 0.0}},
                                 "by_month": {"2026-12": {"net": net, "by_account": {"telegram_seller": 300.0}}}},
            "models.json": {"models": {"M1": {"status": "live", "goal_month_usd": goal}, "M2": {"status": "draft", "goal_month_usd": 5000.0}}},
            "pmf_money_gate.json": {"fans_min": 50, "window_days": 30, "per_fan_usd": 20}}


def row(doc, rid):
    return next(r for r in doc["rows"] if r["id"] == rid)


class Sales(unittest.TestCase):
    def test_net_against_her_goal_pro_rata(self):
        d = DS.build(src(), NOW)
        r = row(d, "net")
        self.assertEqual((r["state"], r["goal"], r["pace"]), ("ok", 5000.0, round(5000 * 15 / 31)))   # draft Vivian not counted
        self.assertEqual(row(DS.build(src(net=1000.0), NOW), "net")["state"], "red")

    def test_missing_or_old_is_grey_never_green_or_zero(self):
        d = DS.build({}, NOW)
        for r in d["rows"]:
            self.assertEqual(r["state"], "grey", r)
            self.assertIsNone(r["value"], r)
        old = DS.build(src(read_h=5), NOW)
        self.assertEqual(row(old, "health")["state"], "grey")
        self.assertEqual(row(old, "net")["state"], "grey")
        self.assertEqual(old["first_problem"], "health")   # the doctor's order: the outside read first

    def test_unread_links_are_red_first(self):
        d = DS.build(src(unread=2), NOW)
        self.assertEqual(row(d, "health")["state"], "red")
        self.assertEqual(d["first_problem"], "health")

    def test_words_only_rows(self):
        d = DS.build(src(), NOW)
        self.assertIn("estimate (visitor share), low", row(d, "traced")["line"])
        self.assertEqual(row(d, "traced")["state"], "info")
        self.assertIn("(10%)", row(d, "telegram")["line"])

    def test_chat_rows_grey_until_the_doctor_hands_the_card_in(self):
        d = DS.build(src(), NOW, chat=None)
        for rid in ("first_ppv", "repeat", "money_fit", "ai_today"):
            self.assertEqual(row(d, rid)["state"], "grey")
        card = {"models": [{"model": "M1", "first_ppv": {"n": 10, "d": 100, "rate": 0.10, "state": "ok"},
                            "repeat": {"all": {"n": 4, "d": 10, "rate": 0.4, "state": "ok"}},
                            "money_fit": {"verdict": "pass", "level": "buyer_fit", "text": "P2 buyer fit"}}]}
        d = DS.build(src(), NOW, chat=card)
        self.assertEqual(row(d, "first_ppv")["state"], "red")      # 10% under the 12% mark
        self.assertEqual(row(d, "repeat")["state"], "ok")
        self.assertEqual((row(d, "money_fit")["state"], row(d, "money_fit")["value"]), ("ok", "buyer_fit"))

    def test_written_owner_only_and_never_into_doctor_json(self):
        tmp = Path(tempfile.mkdtemp(prefix="mn10_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        out = tmp / "doctor_sales.json"
        orig = DS.load_sources
        DS.load_sources = lambda state=None: src()
        try:
            DS.write(NOW, out, chat={})
            self.assertIsNone(DS.maybe_write(NOW, out))   # fresh: not rebuilt
        finally:
            DS.load_sources = orig
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        self.assertFalse((tmp / "doctor.json").exists())
        self.assertEqual(json.loads(out.read_text())["owner_only"], DS.OWNER_ONLY)

    def test_policy_lists_it_owner_only(self):
        p = ROOT / "state" / "read_access_policy.json"
        if p.exists():
            self.assertIn("doctor_sales.json", json.loads(p.read_text())["owner_only"]["files"])


if __name__ == "__main__":
    unittest.main()
