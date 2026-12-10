"""Owner money (Dec 1 2026, Vincent: "the guess are enough, we just need rough estimates"): core/owner_pnl.py.
Each rule fails on a stub that breaks it. Temp folders only; never live state.
  P1 revenue = Stacked NET this ICT month (stacked_month); the Telegram channel row is shown apart, as an estimate, inside NET
  P2 fixed tools from costs.json; the label job's own line there is usage (Gemini), never counted twice; unknown prices stay unknown
  P3 usage per service from the logs; a service whose spend is not logged says "not logged", never 0; a missing store is unknown
  P4 profit so far and a straight-line month-end estimate, labelled as an estimate; per model from unit_money
  P5 runway from owner_finance.json: money out, break-even NET, NET to also clear the card, gap, months at the current pace
  P6 seed writes his Dec 1 numbers ONCE (as told Dec 1), root-only 0600, and never overwrites his edits
  P7 owner only: owner_pnl.json is 0600, the timer prints no money, and nothing in core/ or dashboard/ reads either file
  P8 the old per-Reel tracer is retired: stacked_net.compare skips a gone or stale old file, so the doctor's money cause clears;
     autoloop's hourly block no longer calls it but still stamps the hour for the Insights reader
Run: .venv/bin/python -m unittest tests.test_owner_pnl_1201
"""
import ast
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import owner_pnl as OP  # noqa: E402

NOW = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)          # Dec 11 12:00 ICT: 10.5 of 31 days gone
FACTOR = 31 / 10.5
_TMPS: list = []


def _mkdtemp(prefix: str) -> str:
    d = tempfile.mkdtemp(prefix=prefix)
    _TMPS.append(d)
    return d


def tearDownModule():
    for d in _TMPS:
        shutil.rmtree(d, ignore_errors=True)


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_state(d: Path, finance: bool = True) -> Path:
    j = lambda n, o: (d / n).write_text(json.dumps(o), encoding="utf-8")      # noqa: E731
    jl = lambda n, rows: (d / n).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")   # noqa: E731
    j("stacked_month.json", {"read_at": _iso(NOW - timedelta(minutes=30)), "read_ict": "Dec 11 11:30 ICT",
                             "months": {"2026-12": {"net": 300.0, "count": 5, "complete": False},
                                        "2026-11": {"net": 1260.0, "count": 25, "complete": True}},
                             "rolling_30d": {"net": 1200.0, "count": 20}})
    j("stacked_net.json", {"at": _iso(NOW - timedelta(minutes=30)),
                           "by_account": [{"account_id": "channel_telegram", "account": "Telegram channel", "net": 40.0}],
                           "by_month": {"2026-12": {"net": 300.0, "by_account": {"channel_telegram": 40.0, "acct_1": 260.0}}}})
    j("unit_money.json", {"built_at": (NOW - timedelta(minutes=5)).isoformat(),
                          "months": [{"month": "2026-12", "spend_partial": False, "missing": [],
                                      "models": [{"model_id": "M1", "name": "Scarlett", "net": 260.0, "spend": 10.0,
                                                  "net_minus_spend": 250.0}],
                                      "not_traced": {"net": 40.0, "spend": 0.0, "net_minus_spend": 40.0},
                                      "business": {"net": 300.0, "spend": 10.0, "net_minus_spend": 290.0}}]})
    j("costs.json", {"items": [{"name": "Zernios", "usd_month": 15.0, "kind": "tools"},
                               {"name": "Claude (bots)", "usd_month": 200.0, "kind": "tools"},
                               {"name": OP.LABELS_ITEM, "usd_month": 0.5, "kind": "tools"}],
                     "unknown_items": [{"name": "Phone plan", "note": "price unknown"}]})
    j("reel_labels.json", {"spend": {"2026-12-01": 0.2, "2026-12-02": 0.3, "2026-11-30": 5.0}})
    j("reel_compare.json", {"reads": {"a|b": {"ok": True, "at": "2026-12-02T10:00:00Z", "usage": {"costUsd": 0.01}},
                                      "c|d": {"ok": True, "at": "2026-11-20T10:00:00Z", "usage": {"costUsd": 3.0}}}})
    j("reel_observations.json", {"records": {"r1": {"analyzed_at": "2026-12-03T01:00:00Z", "cost_usd": 0.05},
                                             "r2": {"analyzed_at": "2026-11-03T01:00:00Z", "cost_usd": 9.0}}})
    jl("gemini_fallback_log.jsonl", [{"at": "2026-12-04T01:00:00+00:00", "cost_usd": 0.4},
                                     {"at": "2026-11-29T01:00:00+00:00", "cost_usd": 7.0}])
    jl("asr_hosted_log.jsonl", [{"at": "2026-12-05T01:00:00+00:00", "cost_usd": 0.001}])
    j("apify_usage.json", {"days": {"2026-12-01": {"usd": 1.0}, "2026-11-30": {"usd": 5.0}}})
    j("rv_upscale.json", {"log": [{"at": "2026-12-06T01:00:00+00:00", "status": "upscaled", "cost_usd_est": 0.0072},
                                  {"at": "2026-12-06T02:00:00+00:00", "status": "error", "cost_usd_est": None},
                                  {"at": "2026-11-29T01:00:00+00:00", "status": "upscaled", "cost_usd_est": 0.0072}]})
    j("caps.json", {"at": "2026-12-11T04:59:00Z", "higgsfield": {"month_credits": 24.0, "today_credits": 0.0}})   # lights3-1202 C-MN15
    jl("higgsfield_ledger_mirror.jsonl", [
        {"at": "2026-12-07T01:00:00Z", "kind": "attached", "higgsfield_job_id": "h1", "credits_used": 24.0},
        {"at": "2026-12-07T01:05:00Z", "kind": "attached", "higgsfield_job_id": "h1", "credits_used": 24.0},
        {"at": "2026-11-07T01:00:00Z", "kind": "attached", "higgsfield_job_id": "h0", "credits_used": 500.0}])
    if finance:
        OP.seed(d / "owner_finance.json", now=NOW)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(_mkdtemp(prefix="opnl_"))
        self.state = make_state(self.tmp)

    def doc(self, state=None):
        return OP.build(NOW, OP.load_sources(NOW, state or self.state))

    def row(self, doc, rid):
        return next(r for r in doc["usage"]["rows"] if r["id"] == rid)


class Revenue(Base):
    def test_p1_net_this_month_and_telegram_apart(self):
        d = self.doc()
        self.assertEqual("2026-12", d["month"])
        self.assertEqual(300.0, d["revenue"]["net"])
        t = d["revenue"]["telegram_channel"]
        self.assertEqual(40.0, t["net"])
        self.assertIn("estimate", t["label"])
        self.assertIn("inside", t["label"])       # already in NET, never added on top
        self.assertEqual(300.0, d["profit"]["net_so_far"])

    def test_p1_month_not_read_is_unknown(self):
        (self.state / "stacked_month.json").write_text(json.dumps({"months": {"2026-11": {"net": 9.0}}}), encoding="utf-8")
        d = self.doc()
        self.assertIsNone(d["revenue"]["net"])
        self.assertIsNone(d["profit"]["so_far"])


class Costs(Base):
    def test_p2_fixed_excludes_label_line_and_keeps_unknown_prices(self):
        d = self.doc()
        names = [r["name"] for r in d["fixed"]["rows"]]
        self.assertNotIn(OP.LABELS_ITEM, names)
        self.assertEqual(215.0, d["fixed"]["total"])
        unk = [r for r in d["fixed"]["rows"] if r["name"] == "Phone plan"][0]
        self.assertIsNone(unk["usd"])

    def test_p3_usage_per_service(self):
        d = self.doc()
        self.assertEqual(10.0, self.row(d, "generation")["usd"])
        g = self.row(d, "gemini")
        self.assertAlmostEqual(0.56, g["usd"], places=6)      # larger of callers 0.5 + 0.01 + 0.05 + 0 and the fallback log 0.4
        self.assertAlmostEqual(0.001, self.row(d, "speech")["usd"], places=6)
        self.assertEqual(1.0, self.row(d, "apify")["usd"])
        self.assertAlmostEqual(0.0072, self.row(d, "upscale")["usd"], places=6)
        h = self.row(d, "higgsfield")
        self.assertIsNone(h["usd"])
        self.assertEqual(24.0, h["credits"])
        self.assertEqual("in a plan", h["status"])
        self.assertAlmostEqual(11.5682, d["usage"]["total"], places=4)

    def test_p3_fallback_bigger_wins(self):
        (self.state / "gemini_fallback_log.jsonl").write_text(json.dumps({"at": "2026-12-04T01:00:00+00:00", "cost_usd": 2.0}) + "\n",
                                                               encoding="utf-8")
        self.assertAlmostEqual(2.0, self.row(self.doc(), "gemini")["usd"], places=6)

    def test_p3_not_logged_is_never_zero(self):
        d = self.doc()
        chat = self.row(d, "chat_ai")
        self.assertIsNone(chat["usd"])
        self.assertEqual("not logged", chat["status"])
        self.assertIn(chat["name"], d["usage"]["not_logged"])
        empty = Path(_mkdtemp(prefix="opnl_empty_"))
        e = self.doc(empty)
        for rid in ("generation", "apify", "upscale"):
            self.assertIsNone(self.row(e, rid)["usd"], rid)
            self.assertEqual("not logged", self.row(e, rid)["status"], rid)
        self.assertIsNone(e["revenue"]["net"])
        self.assertIsNone(e["fixed"]["total"])
        self.assertIsNone(e["profit"]["so_far"])
        self.assertIsNone(self.row(e, "gemini")["usd"])          # no caller store and no fallback row: unknown, not $0
        self.assertEqual("not logged", self.row(e, "gemini")["status"])

    def test_p3_gemini_callers_unreadable_keeps_the_fallback_floor(self):
        for n in ("reel_labels.json", "reel_compare.json", "reel_observations.json"):
            os.remove(self.state / n)
        g = self.row(self.doc(), "gemini")
        self.assertAlmostEqual(0.4, g["usd"], places=6)
        self.assertTrue(g["partial"])

    def test_p3_higgsfield_credits_come_from_the_one_source(self):   # lights3-1202 C-MN15: the ledger mirror is no longer read
        with open(self.state / "higgsfield_ledger_mirror.jsonl", "a", encoding="utf-8") as h:
            for t in ("2026-12-08T01:00:00Z", "2026-12-08T02:00:00Z"):
                h.write(json.dumps({"at": t, "kind": "attached", "credits_used": 5.0}) + "\n")
        self.assertEqual(24.0, self.row(self.doc(), "higgsfield")["credits"])


class Profit(Base):
    def test_p4_so_far_and_straight_line_estimate(self):
        p = self.doc()["profit"]
        self.assertAlmostEqual(300 - 215 - 11.5682, p["so_far"], places=2)
        self.assertAlmostEqual(300 * FACTOR, p["month_end_estimate"]["net"], places=2)
        self.assertAlmostEqual(11.5682 * FACTOR, p["month_end_estimate"]["usage"], places=2)
        self.assertAlmostEqual(300 * FACTOR - 215 - 11.5682 * FACTOR, p["month_end_estimate"]["profit"], places=2)
        self.assertIn("estimate", p["month_end_estimate"]["label"])

    def test_p4_under_a_day_draws_no_straight_line(self):
        early = datetime(2026, 11, 30, 22, 0, tzinfo=timezone.utc)      # Dec 1 05:00 ICT: 5 hours into the month
        d = OP.build(early, OP.load_sources(early, self.state))
        e = d["profit"]["month_end_estimate"]
        self.assertIsNone(e["net"])
        self.assertIsNone(e["usage"])
        self.assertIn("under a day", e["label"])
        inst, land = 1538 / 6, 5_000_000 / 25_400        # break-even then uses usage so far (a floor), never a x100 line
        self.assertAlmostEqual(600 + inst + land + 215 + 11.5682, d["runway"]["money_out"]["total"], places=2)

    def test_p4_per_model_from_unit_money(self):
        m = self.doc()["models"]
        self.assertEqual([("Scarlett", 260.0, 10.0, 250.0)], [(r["name"], r["net"], r["spend"], r["net_minus_spend"]) for r in m["rows"]])


class Runway(Base):
    def test_p5_runway_on_the_dec_1_numbers(self):
        d = self.doc()
        r = d["runway"]
        inst, land = 1538 / 6, 5_000_000 / 25_400
        usage_est = 11.5682 * FACTOR
        out = 600 + inst + land + 215 + usage_est
        self.assertAlmostEqual(out, r["money_out"]["total"], places=2)
        self.assertAlmostEqual(out, r["break_even_net"], places=2)
        self.assertAlmostEqual(out + 1538 - inst, r["clear_card_net"], places=2)
        self.assertAlmostEqual(out - 300, r["gap_to_break_even"], places=2)
        self.assertAlmostEqual(2300 / (out - 1200), r["runway_months"], places=1)
        self.assertEqual(25_400, r["vnd_per_usd"]["value"])
        self.assertEqual("ASSUMPTION", r["vnd_per_usd"]["label"])

    def test_p5_cash_not_shrinking_and_bad_input(self):
        sm = json.loads((self.state / "stacked_month.json").read_text())
        sm["rolling_30d"]["net"] = 5000.0
        (self.state / "stacked_month.json").write_text(json.dumps(sm), encoding="utf-8")
        r = self.doc()["runway"]
        self.assertIsNone(r["runway_months"])
        self.assertIn("does not shrink", r["runway_note"])
        f = json.loads((self.state / "owner_finance.json").read_text())
        f["cash_usd"]["value"] = "abc"
        (self.state / "owner_finance.json").write_text(json.dumps(f), encoding="utf-8")
        r = self.doc()["runway"]
        self.assertIsNone(r["cash_usd"])
        self.assertIsNone(r["runway_months"])
        self.assertTrue(any("cash" in p for p in r["problems"]))

    def test_p5_month_without_a_landlord_payment_counts_none_and_says_so(self):
        f = json.loads((self.state / "owner_finance.json").read_text())
        f["landlord"]["paying_month"] = "2026-11"
        (self.state / "owner_finance.json").write_text(json.dumps(f), encoding="utf-8")
        r = self.doc()["runway"]
        self.assertEqual(0.0, r["money_out"]["landlord"])
        self.assertIsNotNone(r["break_even_net"])
        self.assertTrue(any("landlord" in p for p in r["problems"]))

    def test_p5_show_never_crashes_and_names_the_gaps(self):
        text = "\n".join(OP.summary_lines(self.doc()))
        self.assertIn("Phone plan", text)                 # a bill with no price is named, not hidden
        self.assertIn("24", text)                         # Higgsfield credits used, inside the plan
        self.assertIn("as told", text)
        f = json.loads((self.state / "owner_finance.json").read_text())
        f["vnd_per_usd"]["value"] = "abc"
        (self.state / "owner_finance.json").write_text(json.dumps(f), encoding="utf-8")
        text = "\n".join(OP.summary_lines(self.doc()))
        self.assertIn("VND per USD", text)

    def test_p5_no_finance_file_says_so(self):
        os.remove(self.state / "owner_finance.json")
        r = self.doc()["runway"]
        self.assertIsNone(r["break_even_net"])
        self.assertIn("owner_finance.json", r["missing"])


class Seed(unittest.TestCase):
    def test_p6_seed_once_as_told(self):
        p = Path(_mkdtemp(prefix="opnl_seed_")) / "owner_finance.json"
        OP.seed(p, now=NOW)
        f = json.loads(p.read_text())
        self.assertEqual(0o600, stat.S_IMODE(p.stat().st_mode))
        self.assertEqual(2300, f["cash_usd"]["value"])
        self.assertEqual(1700, f["debt_total_usd"]["value"])
        self.assertEqual((1538, 6), (f["card"]["balance_usd"], f["card"]["installments_left"]))
        self.assertEqual((600, 9_000_000), (f["personal_usd_month"]["value"], f["personal_usd_month"]["rent_vnd"]))
        self.assertEqual((7_000_000, 5_000_000, "2026-12"),
                         (f["landlord"]["owed_vnd"], f["landlord"]["paying_vnd"], f["landlord"]["paying_month"]))
        self.assertEqual(25_400, f["vnd_per_usd"]["value"])
        self.assertIn("as told Dec 1", json.dumps(f))
        f["cash_usd"]["value"] = 1999
        p.write_text(json.dumps(f), encoding="utf-8")
        with self.assertRaises(OP.Refused):
            OP.seed(p, now=NOW)
        self.assertEqual(1999, json.loads(p.read_text())["cash_usd"]["value"])


class OwnerOnly(Base):
    def test_p7_written_0600_and_timer_prints_no_money(self):
        out = self.tmp / "owner_pnl.json"
        buf = io.StringIO()
        with mock.patch.object(OP, "STATE", self.state), redirect_stdout(buf):
            self.assertEqual(0, OP.main(["write", "--out", str(out)]))
        self.assertEqual(0o600, stat.S_IMODE(out.stat().st_mode))
        doc = json.loads(out.read_text())
        self.assertIn("owner_only", doc)
        self.assertNotIn("$", buf.getvalue())

    def test_p7_a_planted_link_is_never_followed(self):
        """state/ is world-writable: a link planted where a temp file would go must not receive the money."""
        out, bait = self.tmp / "owner_pnl.json", self.tmp / "bait.txt"
        bait.write_text("", encoding="utf-8")
        for pid in (os.getpid(),):
            os.symlink(bait, self.tmp / f".owner_pnl.json.{pid}.tmp")
        OP.write(now=NOW, path=out, state=self.state)
        self.assertEqual("", bait.read_text(encoding="utf-8"))
        self.assertIn("owner_only", json.loads(out.read_text()))

    def test_p7_no_reader_in_core_or_dashboard(self):
        """A reader names the file or imports the module; a bare mention (the store register, a note) is not a read."""
        rx = re.compile(rb"owner_pnl\.json|owner_finance\.json|import\s+owner_pnl|from\s+owner_pnl|core\.owner_pnl|owner_pnl\s+as\b"
                        rb"|import_module\(\s*['\"](?:core\.)?owner_pnl")
        hits = []
        for top in ("core", "dashboard"):
            for dp, dn, fn in os.walk(ROOT / top):
                dn[:] = [x for x in dn if x not in ("__pycache__", "node_modules")]
                for n in fn:
                    p = Path(dp) / n
                    if ".bak" in n or p == ROOT / "core" / "owner_pnl.py":
                        continue
                    try:
                        b = p.read_bytes()
                    except OSError:
                        continue
                    if rx.search(b):
                        hits.append(str(p.relative_to(ROOT)))
        self.assertEqual([], hits)
        probe = Path(_mkdtemp(prefix="opnl_probe_")) / "x.py"     # break-test: the scan catches a real reader
        probe.write_text('d = json.load(open(STATE / "owner_pnl.json"))\n', encoding="utf-8")
        self.assertTrue(rx.search(probe.read_bytes()))


class RetiredTracer(unittest.TestCase):
    def setUp(self):
        import stacked_net as SN
        self.SN = SN
        self.sn = {"at": "2026-12-01T15:12:00Z", "coverage": {"net_traced_account": 1500.0, "net_total": 1600.0},
                   "by_account": [{"account_id": "a1", "net": 1500.0}]}

    def na(self, at):
        return {"at": at, "coverage": {"net_total": 1600.0, "net_attributed": 1000.0}, "by_account": {"a1": 1000.0}}

    RD = {"days": [{"usd": 1.0}]}        # a ledger present, so only the old file decides whether there is something to compare

    def test_p8_fresh_old_file_still_compares(self):
        import doctor as DR
        r = self.SN.compare(self.na("2026-12-01T14:37:00Z"), self.sn, self.RD)
        self.assertTrue(r["over_10pct"])
        self.assertEqual([], r["missing"])
        self.assertEqual(["money_disagree"], [c["id"] for c in DR.money_compare_causes(r, NOW)])

    def test_p8_stale_or_gone_old_file_is_skipped_and_the_doctor_clears(self):
        import doctor as DR
        for na in (self.na("2026-12-01T12:37:00Z"), {}, {"coverage": {"net_total": 1.0, "net_attributed": 1.0}}):
            r = self.SN.compare(na, self.sn, self.RD)
            self.assertEqual(["net_attribution"], r["missing"], na)
            self.assertFalse(r["over_10pct"], na)
            self.assertIn("net_attribution", r["missing"], na)
            self.assertIn("retired", r["skipped"], na)
            self.assertEqual([], DR.money_compare_causes(r, NOW), na)

    def test_p8_compare_reading_files_skips_when_the_old_file_is_gone(self):
        d = Path(_mkdtemp(prefix="opnl_sn_"))
        (d / "stacked_net.json").write_text(json.dumps(self.sn), encoding="utf-8")
        with mock.patch.object(self.SN, "STATE", d), mock.patch.object(self.SN, "OUT", d / "stacked_net.json"), \
                mock.patch.object(self.SN, "DAILY", d / "revenue_daily.json"):
            r = self.SN.compare()
        self.assertIn("retired", r["skipped"])
        self.assertFalse(r["over_10pct"])

    def test_p8_autoloop_no_longer_runs_the_old_tracer(self):
        """Reads the code (the hourly block sits deep in autoloop.run and a live run would act); the live proof is that
        state/net_attribution.json stops changing after the next hourly autoloop run."""
        tree = ast.parse((ROOT / "core" / "autoloop.py").read_text(encoding="utf-8"))
        run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run")
        imports = [a.name for n in ast.walk(run) if isinstance(n, (ast.Import, ast.ImportFrom))
                   for a in n.names] + [n.module for n in ast.walk(run) if isinstance(n, ast.ImportFrom)]
        self.assertNotIn("net_attribution", imports)
        self.assertIn("insights_reader", imports)          # the Insights reader still runs in the same hourly block
        stamps = [n for n in ast.walk(run) if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "attribution" for t in n.targets)]
        self.assertTrue(stamps, "the hourly stamp st['attribution'] must stay, or the Insights reader runs every autoloop run")


if __name__ == "__main__":
    unittest.main()
