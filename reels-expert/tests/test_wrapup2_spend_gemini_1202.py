"""wrapup2-1202 WR-2: the #money/spend page's Gemini row reads every caller from the one spend log (state/gemini_spend.jsonl, written
by clients/gemini_route for every production Google call; the same log the $5 a day cap and the owner P&L read), plus the
OpenRouter fallback answers, per UTC day like the caps. Before the log's first day: the label runs or the fallback log, the larger
per day (both see the same fallback answers). With no spend log at all the page is exactly as before. Stubs only, temp state.
Run: .venv/bin/python -m unittest tests.test_wrapup2_spend_gemini_1202"""
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import money_views as MV  # noqa: E402

NOW = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)
LABEL_ITEM = "Gemini labels (Sourcing, month to date)"


def _rows(p, rows):
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class SpendGemini(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="wr2_"))
        (self.d / "reel_labels.json").write_text(json.dumps({"spend": {"2026-11-30": 0.9, "2026-12-01": 0.10, "2026-12-02": 0.16}}))
        (self.d / "costs.json").write_text(json.dumps({"items": [{"name": LABEL_ITEM, "usd_month": 0.26, "kind": "tools"},
                                                                 {"name": "Zernio", "usd_month": 30.0, "kind": "tools"}]}))
        _rows(self.d / "gemini_fallback_log.jsonl", [
            {"at": "2026-11-30T10:00:00+00:00", "cost_usd": 0.5, "why": "x"},          # last month: never counted
            {"at": "2026-12-01T10:00:00+00:00", "cost_usd": 0.20, "why": "x"},
            {"at": "2026-12-02T01:30:00+00:00", "cost_usd": 0.01, "why": "x"}])
        self.log = [
            {"at": "2026-12-01T22:00:53+00:00", "model": "m", "status": 200, "cost_usd": 0.02, "caller": "reel_compare._call"},
            {"at": "2026-12-02T01:00:00+00:00", "model": "m", "status": 200, "cost_usd": 0.05, "caller": "reel_labels._gemini"},
            {"at": "2026-12-02T02:00:00+00:00", "model": "m", "status": 200, "cost_usd": 0.03, "caller": "face_gemini._call"},
            {"at": "2026-12-02T03:00:00+00:00", "model": "m", "status": 503, "cost_usd": 0.0, "caller": "reel_flaws._call"}]
        self.p = [mock.patch.object(MV, "STATE", self.d), mock.patch.object(MV, "_capcheck", lambda: None),
                  mock.patch.object(MV, "_charges", lambda since: (None, [])), mock.patch.object(MV, "_ledger_days", lambda m: None),
                  mock.patch.object(MV, "_kling_days", lambda m, u: {}), mock.patch.object(MV, "_chat_ai_days", lambda m0: None),
                  mock.patch.object(MV, "_finished_reels", lambda s: None),
                  mock.patch.object(MV, "_net_month", lambda now: {"net": 100.0, "label": "NET Dec 2026", "read": None})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def _gem(self, out):
        return next(s for s in out["services"] if s["id"] == "gemini")

    def test_every_caller_counts_per_utc_day(self):
        _rows(self.d / "gemini_spend.jsonl", self.log)
        out = MV.build_spend(NOW)
        days = {x["day"]: x["gemini"] for x in out["days"]}
        self.assertEqual(days["2026-12-01"], 0.22)        # the log's first day: the log (0.02) + the fallback answers (0.20)
        self.assertEqual(days["2026-12-02"], 0.09)        # 0.05 labels + 0.03 face + 0.0 glitch + 0.01 fallback
        g = self._gem(out)
        self.assertEqual(g["usd"], 0.31)
        self.assertIn("gemini_spend.jsonl", g["how"])
        names = {p["name"]: p["usd"] for p in g["parts"]}
        self.assertEqual(names.get("Reel compare"), 0.02)
        self.assertEqual(names.get("Face gemini"), 0.03)
        self.assertEqual(names.get("OpenRouter fallback answers"), 0.21)
        self.assertNotIn("trend labels on Sourcing Reels", g["what"])

    def test_profit_counts_gemini_once(self):
        _rows(self.d / "gemini_spend.jsonl", self.log)
        out = MV.build_spend(NOW)
        pr = out["profit"]
        self.assertEqual(pr["spend"], 30.31)              # 30 Zernio + 0.31 Gemini; the label bill line is not added twice
        self.assertEqual(pr["profit"], 69.69)
        row = next(b for b in out["bills"]["items"] if b["name"] == LABEL_ITEM)
        self.assertIn("not added twice", row["note"])

    def test_days_before_the_log_take_the_larger_of_labels_and_fallback(self):
        rows = [dict(r, at=r["at"].replace("2026-12-01T22", "2026-12-02T00")) for r in self.log]   # log starts Dec 2
        _rows(self.d / "gemini_spend.jsonl", rows)
        out = MV.build_spend(NOW)
        days = {x["day"]: x["gemini"] for x in out["days"]}
        self.assertEqual(days["2026-12-01"], 0.20)        # before the log: max(labels 0.10, fallback 0.20)
        self.assertTrue(self._gem(out).get("partial"))

    def test_no_spend_log_keeps_the_page_as_it_was(self):
        out = MV.build_spend(NOW)
        days = {x["day"]: x["gemini"] for x in out["days"]}
        self.assertEqual((days["2026-12-01"], days["2026-12-02"]), (0.10, 0.16))
        self.assertEqual(self._gem(out)["usd"], 0.26)
        self.assertEqual(out["profit"]["spend"], 30.26)

    def test_last_month_rows_never_count(self):
        _rows(self.d / "gemini_spend.jsonl", [{"at": "2026-11-30T23:00:00+00:00", "cost_usd": 9.0, "caller": "reel_compare._call"}] + self.log)
        self.assertEqual(self._gem(MV.build_spend(NOW))["usd"], 0.31)


if __name__ == "__main__":
    unittest.main()
