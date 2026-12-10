"""upstream-1126 (Vincent Nov 26 "Yes, plan and build"): 612 Reels failed on Gemini 402 (credit ran out Nov 14-16). The retry rule
re-opens them, but 507 have expired preview links, and newer expired Reels used up all 100 link fetches every day, so the old ones
never got a turn. Rule: outage-failed Reels get their own share of the daily link fetches (setting label_outage_link_share, 0.5,
a GUESS); a share the outage rows cannot fill goes back to fresh Reels and the other way round; priority Reels still come first.
Run: python3 -m unittest tests/test_reel_labels_outage_share_1126.py"""
import sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import reel_labels as RL  # noqa: E402

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
S = {"label_max_age_days": 60, "label_spend_cap_usd_day": 1.0, "label_max_per_day": 300, "label_max_per_run": 6,
     "label_link_fetch_per_day": 4, "label_outage_link_share": 0.5}
ERR = {"error": "Gemini 402: Your prepayment credits are depleted", "tries": 0, "at": iso(24 * 10)}


def reel(code, posted_h):
    return {"creator": "a", "posted_at": iso(posted_h), "url": f"https://www.instagram.com/a/reel/{code}/",
            "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() - 60}}


class OutageShare(unittest.TestCase):
    def setUp(self):
        self._aq, self._pr = RL._analyst_codes, RL.priority_codes
        RL._analyst_codes = lambda: set()
        RL.priority_codes = lambda: set()

    def tearDown(self):
        RL._analyst_codes, RL.priority_codes = self._aq, self._pr

    def run_todo(self, n_out, n_new, s=S):
        reels = {f"o{i}": reel(f"o{i}", 24 * 20 + i) for i in range(n_out)}
        reels.update({f"n{i}": reel(f"n{i}", 48 + i) for i in range(n_new)})
        labels = {f"o{i}": dict(ERR) for i in range(n_out)}
        got = [c for c, _ in RL.todo({"handles": {"a": {}}, "reels": reels}, {"labels": labels}, s, NOW)]
        return [c for c in got if c.startswith("o")], [c for c in got if c.startswith("n")]

    def test_outage_rows_get_their_share_when_fresh_reels_would_fill_the_day(self):
        o, n = self.run_todo(5, 5)
        self.assertEqual((len(o), len(n)), (2, 2))

    def test_an_unused_fresh_share_goes_to_outage_rows(self):
        o, n = self.run_todo(5, 1)
        self.assertEqual((len(o), len(n)), (3, 1))

    def test_an_unused_outage_share_goes_to_fresh_reels(self):
        o, n = self.run_todo(1, 5)
        self.assertEqual((len(o), len(n)), (1, 3))

    def test_no_outage_rows_keeps_the_old_order(self):
        o, n = self.run_todo(0, 5)
        self.assertEqual(n, ["n0", "n1", "n2", "n3"])

    def test_never_more_than_the_daily_limit(self):
        o, n = self.run_todo(9, 9)
        self.assertEqual(len(o) + len(n), 4)

    def test_priority_reels_still_come_first(self):
        RL.priority_codes = lambda: {"n4"}
        reels = {f"o{i}": reel(f"o{i}", 24 * 20 + i) for i in range(5)}
        reels.update({f"n{i}": reel(f"n{i}", 48 + i) for i in range(5)})
        labels = {f"o{i}": dict(ERR) for i in range(5)}
        got = [c for c, _ in RL.todo({"handles": {"a": {}}, "reels": reels}, {"labels": labels}, S, NOW)]
        self.assertEqual(got[0], "n4")
        self.assertEqual(len(got), 4)


if __name__ == "__main__":
    unittest.main()
