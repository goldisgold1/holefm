"""wrapup-1202 C-MN13: the money report's Gemini line counts every production Google call from state/gemini_spend.jsonl (glitch, body,
variables card, code US-fit ... by caller) from the log's first row on; before it, the callers' own stores as before. Test runs
(state/gemini_test_spend.jsonl) are their own line. Temp state only (the fixture of tests/test_owner_pnl_1201)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

from tests.test_owner_pnl_1201 import Base  # noqa: E402

LOG = [  # the log starts Dec 2 22:00 UTC = Dec 3 05:00 ICT
    {"at": "2026-12-02T22:00:00+00:00", "model": "gemini-3.1-pro-preview", "status": 200, "cost_usd": 0.3, "caller": "reel_flaws._call"},
    {"at": "2026-12-04T01:00:00+00:00", "model": "gemini-3.1-flash-lite", "status": 200, "cost_usd": 0.2, "caller": "reel_vars._call"},
    {"at": "2026-12-05T01:00:00+00:00", "model": "gemini-3.1-pro-preview", "status": 200, "cost_usd": 0.1, "caller": "face_gemini._call"},
    {"at": "2026-12-06T01:00:00+00:00", "model": "gemini-3.1-flash-lite", "status": 200, "cost_usd": 0.05, "caller": "reel_labels.gemini"},
    {"at": "2026-12-06T02:00:00+00:00", "model": "gemini-3.1-flash-lite", "status": 200, "cost_usd": 0.02, "caller": "us_fit_code._call"},
    {"at": "2026-12-06T03:00:00+00:00", "model": "gemini-3.1-pro-preview", "status": 503, "cost_usd": 0.0, "caller": "reel_compare._call"},
]
TESTS = [{"at": "2026-12-03T01:00:00+00:00", "run": "posmap-2", "cost_usd": 0.5},
         {"at": "2026-12-03T02:00:00+00:00", "run": "review2-score", "cost_usd": 0.27},
         {"at": "2026-11-20T02:00:00+00:00", "run": "old", "cost_usd": 9.0}]


class GeminiLine(Base):
    def put(self, name, rows):
        (self.state / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def test_without_the_spend_log_nothing_changes(self):
        self.assertAlmostEqual(0.56, self.row(self.doc(), "gemini")["usd"], places=6)
        t = self.row(self.doc(), "gemini_test")
        self.assertEqual((t["usd"], t["status"]), (0.0, "logged"))   # no test-run log yet = no test runs

    def test_every_caller_counts_from_the_log_on(self):
        self.put("gemini_spend.jsonl", LOG + [{"at": "2027-01-02T01:00:00+00:00", "cost_usd": 5.0, "caller": "reel_flaws._call"}])
        g = self.row(self.doc(), "gemini")
        # before the log (Dec 1-2 labels 0.5 + compare read Dec 2 0.01; the observation of Dec 3 08:00 ICT is after it) = 0.51
        # + Google from the log 0.67 + the fallback answer of Dec 4 (after the log) 0.4
        self.assertAlmostEqual(1.58, g["usd"], places=6)
        names = {p["name"]: p["usd"] for p in g["parts"]}
        for n, v in (("Glitch check", 0.3), ("Variables card", 0.2), ("Face and body check", 0.1), ("US-fit read (code)", 0.02),
                     ("Reel labels", 0.05)):
            self.assertAlmostEqual(v, names[n], places=4, msg=n)
        self.assertIn("gemini_spend.jsonl", g["how"])
        self.assertFalse(g["partial"])

    def test_test_runs_are_their_own_line_and_count_in_usage(self):
        before = self.doc()["usage"]["total"]
        self.put("gemini_test_spend.jsonl", TESTS)
        d = self.doc()
        t = self.row(d, "gemini_test")
        self.assertAlmostEqual(0.77, t["usd"], places=6)
        self.assertEqual([p["name"] for p in t["parts"]], ["posmap-2", "review2-score"])
        self.assertAlmostEqual(0.56, self.row(d, "gemini")["usd"], places=6)   # never mixed into the production line
        self.assertAlmostEqual(before + 0.77, d["usage"]["total"], places=4)

    def test_unreadable_test_log_is_not_logged_never_zero(self):
        (self.state / "gemini_test_spend.jsonl").mkdir()
        t = self.row(self.doc(), "gemini_test")
        self.assertIsNone(t["usd"])
        self.assertEqual("not logged", t["status"])


if __name__ == "__main__":
    unittest.main()
