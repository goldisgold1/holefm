"""Market Machine Plan 1, Task 1 (Vincent Nov 26 "Yes, plan and build"): the daily reading budget goes to outliers first.
reel_labels.todo() ordered by priority, Analyst queue, has-format, has-error and then newest; it ignored x (views / her median),
so a 6x outlier waited behind ordinary Reels. Now x sorts before age, inside the same priority bands, for both the live-link rows
and the expired-link (late) rows. Priority Reels and the outage share (upstream-1126) are unchanged.
Run: python3 -m unittest tests/test_label_outliers_first_mm1.py"""
import sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import reel_labels as RL  # noqa: E402

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
S = {"label_max_age_days": 60, "label_spend_cap_usd_day": 1.0, "label_max_per_day": 300, "label_max_per_run": 6,
     "label_link_fetch_per_day": 10, "label_outage_link_share": 0.5}


def reel(code, x, posted_h=24, live=True):
    return {"creator": "a", "posted_at": iso(posted_h), "x": x, "url": f"https://www.instagram.com/a/reel/{code}/",
            "media": {"video": "https://cdn/x.mp4", "expires_ts": NOW.timestamp() + (7200 if live else -60)}}


class OutliersFirst(unittest.TestCase):
    def setUp(self):
        self._aq, self._pr = RL._analyst_codes, RL.priority_codes
        RL._analyst_codes = lambda: set()
        RL.priority_codes = lambda: set()

    def tearDown(self):
        RL._analyst_codes, RL.priority_codes = self._aq, self._pr

    def order(self, reels, labels=None):
        return [c for c, _ in RL.todo({"handles": {"a": {}}, "reels": reels}, {"labels": labels or {}}, S, NOW)]

    def test_live_link_outlier_goes_before_an_ordinary_reel_of_the_same_age(self):
        got = self.order({"low": reel("low", 1.2, 24), "big": reel("big", 6.0, 24)})
        self.assertEqual(got, ["big", "low"])

    def test_outlier_beats_a_newer_ordinary_reel(self):
        got = self.order({"new": reel("new", 1.0, 2), "big": reel("big", 6.0, 30)})
        self.assertEqual(got[0], "big")

    def test_expired_link_rows_also_go_outliers_first(self):
        got = self.order({"lo": reel("lo", 1.1, 100, live=False), "hi": reel("hi", 9.0, 100, live=False)})
        self.assertEqual(got, ["hi", "lo"])

    def test_missing_x_counts_as_zero_not_an_error(self):
        r = reel("nox", None, 24)
        got = self.order({"nox": r, "big": reel("big", 4.0, 24)})
        self.assertEqual(got, ["big", "nox"])

    def test_priority_reel_still_comes_first(self):
        RL.priority_codes = lambda: {"pri"}
        got = self.order({"pri": reel("pri", 1.0, 24), "big": reel("big", 8.0, 24)})
        self.assertEqual(got[0], "pri")


if __name__ == "__main__":
    unittest.main()
