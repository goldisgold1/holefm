"""funnel-split-1118 (Vincent 2026-11-18: "lets do 30 ... we have to catch things early", after the replay scan).
Rules:
  1. Made (started -> finished) is judged on its last 30 Reels: the window widens from 7 days up to 21 until 30 Reels started;
     fewer than 30 in 21 days = Made is not judged.
  2. Review and Posting keep the 5-Reel minimum (catch early) and say "early read" while under 30.
  3. Posting's input leaves out approved Reels whose latest post row was CANCELLED on purpose (re-approved old drafts never post),
     so they cannot show a false 0%. A FAILED post still counts: that is a real posting problem.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
import job_failures as J  # noqa: E402

DAY = 86400
NOW = 2_000_000_000.0


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


def jobs(n, age_days, done=True, tag="r"):
    return [(f"{tag}{age_days}-{i}", "completed" if done else "failed", NOW - age_days * DAY, "") for i in range(n)]


MADE = "started -> finished (the Producer and the render)"
REVIEW = "decided -> approved (Review)"
POSTED = "approved -> posted (posting)"


class MadeLast30(unittest.TestCase):
    def test_made_widens_to_reach_30(self):
        js = jobs(20, 3) + jobs(15, 10, done=False, tag="old")      # 20 in 7 days, 35 in 14 days
        f = J.funnel_counts(js, [], [], NOW)
        self.assertIn(MADE, f["rates"])
        self.assertGreaterEqual(f["made_n"], 30)
        self.assertGreater(f["made_days"], 7)
        self.assertLessEqual(f["made_days"], 21)
        self.assertEqual(f["rates"][MADE], round(100 * 20 / f["made_n"]))

    def test_made_not_judged_under_30_in_21_days(self):
        f = J.funnel_counts(jobs(12, 3) + jobs(8, 15, tag="o"), [], [], NOW)
        self.assertNotIn(MADE, f["rates"])
        self.assertNotEqual(f["tightest"], MADE)

    def test_counts_shown_stay_7_days(self):
        f = J.funnel_counts(jobs(20, 3) + jobs(15, 10, tag="old"), [], [], NOW)
        self.assertEqual(f["started"], 20)                           # the week's counts on screen do not change


class ReviewPostingEarly(unittest.TestCase):
    def rv(self, n_dec, n_ok, age=2):
        rows = []
        for i in range(n_dec):
            rows.append({"decision": "approved" if i < n_ok else "rejected", "at": iso(NOW - age * DAY), "ec_id": f"EC{i}", "rv_id": "RV1"})
        return rows

    def test_review_judged_from_5_and_flagged_early(self):
        f = J.funnel_counts([], self.rv(6, 3), [], NOW)
        self.assertEqual(f["rates"][REVIEW], 50)
        self.assertEqual(f["early"].get("review"), 6)

    def test_review_not_early_at_30(self):
        f = J.funnel_counts([], self.rv(30, 20), [], NOW)
        self.assertNotIn("review", f["early"])

    def test_cancelled_redraft_does_not_count_for_posting(self):
        rows = self.rv(6, 6)
        posts = [{"ec_id": f"EC{i}", "rv_id": "RV1", "status": "cancelled", "at": iso(NOW - 20 * DAY)} for i in range(5)]
        f = J.funnel_counts([], rows, posts, NOW)
        self.assertEqual(f["approved"], 6)                           # Review still saw 6 approvals
        self.assertEqual(f["postable"], 1)
        self.assertNotIn(POSTED, f["rates"])                         # 1 Reel is too few: no false 0%

    def test_failed_post_still_counts(self):
        rows = self.rv(6, 6)
        posts = [{"ec_id": f"EC{i}", "rv_id": "RV1", "status": "failed", "at": iso(NOW - 1 * DAY)} for i in range(6)]
        f = J.funnel_counts([], rows, posts, NOW)
        self.assertEqual(f["postable"], 6)
        self.assertEqual(f["rates"][POSTED], 0)                      # a real posting failure must show
        self.assertEqual(f["tightest"], POSTED)


if __name__ == "__main__":
    unittest.main()
