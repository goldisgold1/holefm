"""lights3-1202 tracker lights.
  T1 (C-LH46) traced sales: the face splits traced exactly / guessed (join-day signup) / estimate and never says "100%" when most
     is guessed; the number is the exactly traced share; the colour follows R-NET-TRACE (guesses count as traced)
  T2 a Stacked read whose links did not answer (stacked_net_health ok false) = grey, not measured
  T3 part 15 (Money tracing) reads the traced-sales box
  R1 (BOT-4) the bots' rules copy: same version + a pull 3 min ago = green; a pull 70 min ago = red; no pull in 3 h = red; the
     staged copy on an older version for 30 min = red; the journal unreadable = grey
Temp folders and hooks only. Run: .venv/bin/python -m unittest tests.test_l3_tracker_1202"""
import importlib.util
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("st_l3_under_test", ROOT / "core" / "system_tracker.py")
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)

SINCE = {"label": "since the first per-account Stacked link", "net": 1802.7, "traced_account_pct": 100.0,
         "by_basis": {"exact": 0.0, "paid_link": 772.2, "signup_guess": 1030.5, "visitor_estimate": 0.0, "not_traced": 0.0}}


def state(**files):
    d = Path(tempfile.mkdtemp(prefix="l3trk-"))
    for name, obj in files.items():
        (d / f"{name}.json").write_text(json.dumps(obj))
    return d


class Traced(unittest.TestCase):
    def run_box(self, **files):
        ST.STATE = state(**files)
        return ST.CHECKS["traced_sales"](ST.Ctx(), {"yellow_below_pct": 80})

    def test_t1_split(self):
        r = self.run_box(stacked_net={"coverage_month": {"net": 0}, "coverage_since_links": SINCE, "coverage": {}},
                         stacked_net_health={"ok": True})
        self.assertNotIn("100%", r["face"])
        self.assertIn("43% traced exactly", r["face"])
        self.assertIn("57% guessed", r["face"])
        self.assertAlmostEqual(r["value"], 42.8, places=1)
        self.assertEqual(r["status"], "green")

    def test_t1_yellow_when_much_is_untraced(self):
        w = dict(SINCE, by_basis={"exact": 0, "paid_link": 300, "signup_guess": 300, "visitor_estimate": 600, "not_traced": 602.7})
        r = self.run_box(stacked_net={"coverage_since_links": w}, stacked_net_health={"ok": True})
        self.assertEqual(r["status"], "yellow")
        self.assertIn("estimate", r["face"])

    def test_t2_failed_read_is_grey(self):
        r = self.run_box(stacked_net={"coverage_since_links": SINCE}, stacked_net_health={"ok": False, "unread_links": 2})
        self.assertEqual(r["status"], "grey")

    def test_t3_part_15_mapped(self):
        rows = {r["part"]: r for r in ST.part_lights({"traced_sales": {"status": "green", "value": 42.8, "face": "x"}})}
        self.assertEqual(rows["15"]["source"], "traced_sales")
        self.assertEqual(rows["15"]["number"], 42.8)


class RulesSync(unittest.TestCase):
    C = {"yellow_over_min": 15, "red_over_min": 60, "stage_red_min": 20}

    def run_box(self, staged="2026.12.02-10", pull=3, table_age_min=1):
        d = state(rules_of_record={"version": "2026.12.02-10"})
        t = time.time() - table_age_min * 60
        os.utime(d / "rules_of_record.json", (t, t))
        f = d / "rules_of_record.md"
        f.write_text(f"# Rules of record — version {staged}\n" if staged else "")
        ST.STATE, ST.RULES_STAGED = d, f
        ST.RULES_PULL_HOOK = (lambda: pull) if pull in (None, "unreadable") else \
            (lambda: datetime.now(timezone.utc) - timedelta(minutes=pull))
        return ST.CHECKS["rules_sync"](ST.Ctx(), self.C)

    def tearDown(self):
        ST.RULES_PULL_HOOK = None

    def test_r1_green(self):
        r = self.run_box()
        self.assertEqual(r["status"], "green", r)
        self.assertIn("2026.12.02-10", r["face"])

    def test_r1_old_pull_red(self):
        self.assertEqual(self.run_box(pull=70)["status"], "red")

    def test_r1_no_pull_red(self):
        self.assertEqual(self.run_box(pull=None)["status"], "red")

    def test_r1_old_staged_red(self):
        r = self.run_box(staged="2026.12.02-9", table_age_min=30)
        self.assertEqual(r["status"], "red")
        self.assertIn("2026.12.02-9", r["face"])

    def test_r1_old_staged_fresh_table_yellow(self):
        self.assertEqual(self.run_box(staged="2026.12.02-9", table_age_min=5)["status"], "yellow")

    def test_r1_unreadable_grey(self):
        self.assertEqual(self.run_box(pull="unreadable")["status"], "grey")


if __name__ == "__main__":
    unittest.main()
