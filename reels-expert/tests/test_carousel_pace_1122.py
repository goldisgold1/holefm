"""Task 14 (positioning cards plan, Nov 22): carousel Production pace (R-CAROUSEL-PACE) and window (R-CAROUSEL-PROD).

Vincent Nov 22: ONE carousel per cluster lane per account per release batch (Mon + Thu), so at most 2 a week per lane
(was 3 a week); the Production window is 6 posts (was 9). The carousel Test stays 1 post. Both apply Mon 2026-11-22T23:00Z
(carousel_flow.PACE_FROM); before that the old pace and window stay. Pure: no live store is read or written."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "core"
sys.path.insert(0, str(CORE))

import carousel_flow as CF  # noqa: E402
import carousel_plan as CPL  # noqa: E402
import carousel_post as CPOST  # noqa: E402

UTC = timezone.utc
AFTER = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)     # Mon 07:00 ICT release, after the switch
BEFORE = datetime(2026, 11, 19, 1, 0, tzinfo=UTC)    # Thu batch, before the switch


def window_test(n_posts, read=True, tid="w1", pid="p1", cid="CC4"):
    posts = [{"id": f"P{i}", "posted_at": f"2026-11-0{1 + i}T00:00:00Z", "read_age_days": 8 if read else 2, "reach": 1000,
              "us_pct": 40, "profile_visits": 30} for i in range(n_posts)]
    return {"id": tid, "ofm_stage": "production", "profile_id": pid, "evidence_domain": "carousel",
            "strategy_cluster": {"id": cid}, "created": "2026-11-01T00:00:00Z",
            "ofm_metrics": {"posts": posts, "baseline_posts": [500]}}


class Pace(unittest.TestCase):
    def test_switch_time(self):
        self.assertEqual(CF.PACE_FROM, datetime(2026, 11, 22, 23, 0, tzinfo=UTC))

    def test_old_three_a_week_key_is_gone(self):
        self.assertNotIn("prod_per_week_per_lane", CF.RULES)
        self.assertEqual(CF.RULES["prod_per_batch_per_lane"], 1)
        self.assertEqual(CF.RULES["posts"], 1)                     # a Test stays 1 post
        self.assertEqual(CF.RULES["max_open_tests"], 3)
        self.assertEqual(CF.RULES["prod_window_posts"], 6)

    def test_one_carousel_per_lane_per_batch(self):
        lanes = {"p1": {"account": "@a", "lanes": [{"cluster_id": "CC4", "stage": "production", "test_id": "t1",
                                                    "count": CF.RULES["prod_per_batch_per_lane"]}]}}
        bts = CF.batches(lanes, [], AFTER, horizon_days=7)
        self.assertEqual({b["count"] for b in bts}, {1})
        self.assertEqual(len(bts), 2)                               # Mon + Thu = 2 a week
        self.assertEqual(sum(b["count"] for b in CF.batches(lanes, [], AFTER, horizon_days=14)), 4)

    def test_batches_before_the_switch_keep_the_old_pace(self):
        lanes = {"p1": {"account": "@a", "lanes": [{"cluster_id": "CC4", "stage": "production", "test_id": "t1", "count": 1}]}}
        bts = CF.batches(lanes, [], BEFORE, horizon_days=7)
        self.assertEqual(bts[0]["count"], 2)                        # Thu Nov 19 batch: the old 3-a-week share
        self.assertEqual([b["count"] for b in bts if CF._ts(b["start"]) >= CF.PACE_FROM], [1, 1])   # Mon Nov 23 + Thu Nov 26

    def test_plan_lanes_carry_one_per_batch(self):
        stage_a = {"id": "s1", "ofm_stage": "stage_a", "profile_id": "p1", "strategy_cluster": {"id": "CC4"}, "created": "2026-11-01",
                   "ofm_validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
                   "ofm_metrics": {"posts": [{"id": "x", "posted_at": "2026-11-01T00:00:00Z", "read_age_days": 8, "reach": 1000,
                                              "us_pct": 40, "profile_visits": 30}], "baseline_posts": [500]}}
        orig = CF.ranked_clusters
        CF.ranked_clusters = lambda assume=False: ([], {"proposed": 0, "confirmed": 0})
        try:
            p = CF.plan(now=AFTER, tests=[stage_a], accounts=[{"profile_id": "p1", "account": "@a", "stage": "qualified"}])
        finally:
            CF.ranked_clusters = orig
        prod = [ln for ln in p["lanes"]["p1"]["lanes"] if ln["stage"] == "production"]
        self.assertEqual([ln["count"] for ln in prod], [1])

    def test_second_carousel_same_lane_same_batch_is_refused(self):
        s, e = datetime(2026, 11, 23, tzinfo=UTC), datetime(2026, 11, 26, tzinfo=UTC)
        posts = [{"account": "@a", "cluster_id": "CC4", "posted_at": "2026-11-24T00:00:00Z", "stage": "production"}]
        self.assertIn("R-CAROUSEL-PACE", CPOST.batch_blocker(posts, "@a", "CC4", s, e))
        self.assertIsNone(CPOST.batch_blocker(posts, "@a", "CC5", s, e))                       # another lane
        self.assertIsNone(CPOST.batch_blocker(posts, "@b", "CC4", s, e))                       # another account
        self.assertIsNone(CPOST.batch_blocker(posts, "@a", "CC4", e, e + timedelta(days=4)))   # next batch
        tst = [{"account": "@a", "cluster_id": "CC4", "posted_at": "2026-11-24T00:00:00Z", "stage": "stage_a"}]
        self.assertIsNone(CPOST.batch_blocker(tst, "@a", "CC4", s, e))                         # a Test post is not Production pace

    def test_post_gate_rows_two_batches_two_posts(self):
        tests = [window_test(0, tid="w1"), {"id": "s1", "ofm_stage": "stage_a", "profile_id": "p1", "strategy_cluster": {"id": "CC4"}}]
        queued = [{"request_id": "r1", "profile_id": "p1", "test_id": "w1", "status": "queued", "scheduled_for": "2026-11-23T23:45:00Z"}]
        prod = tests[0]
        # same batch (Mon Nov 23 -> Thu Nov 26): refused
        self.assertTrue(any("R-CAROUSEL-PACE" in b for b in CPOST.pace_blockers(queued, tests, prod, datetime(2026, 11, 24, 23, 45, tzinfo=UTC))))
        # next batch (Thu Nov 26 -> Mon Nov 30): allowed, so 2 batches = 2 posts
        self.assertEqual(CPOST.pace_blockers(queued, tests, prod, datetime(2026, 11, 26, 23, 45, tzinfo=UTC)), [])
        # a failed post does not count; the posting request itself does not count
        self.assertEqual(CPOST.pace_blockers([{**queued[0], "status": "failed"}], tests, prod, datetime(2026, 11, 24, 23, 45, tzinfo=UTC)), [])
        self.assertEqual(CPOST.pace_blockers(queued, tests, prod, datetime(2026, 11, 24, 23, 45, tzinfo=UTC), request_id="r1"), [])
        # a one-post Test is never held by the Production pace
        self.assertEqual(CPOST.pace_blockers(queued, tests, tests[1], datetime(2026, 11, 24, 23, 45, tzinfo=UTC)), [])
        # before the switch the batch pace is not enforced
        early = [{**queued[0], "scheduled_for": "2026-11-19T23:45:00Z"}]
        self.assertEqual(CPOST.pace_blockers(early, tests, prod, datetime(2026, 11, 20, 23, 45, tzinfo=UTC)), [])

    def test_weekly_plan_gives_a_production_lane_two(self):
        orig = CF.plan_lanes
        CF.plan_lanes = lambda now=None: {"p1": {"account": "@a", "lanes": [
            {"cluster_id": "CC4", "stage": "production", "test_id": "w1", "count": 1},
            {"cluster_id": "CC5", "stage": "stage_a", "test_id": "s1", "count": 1}]}}
        try:
            ranked = [{"cluster_id": "CC4"}, {"cluster_id": "CC5"}]
            inp = {"acc": {"active": [{"profile_id": "p1", "account": "@a"}]}}
            after = CPL._flow_orders(ranked, inp, now=AFTER + timedelta(hours=1))
            before = CPL._flow_orders(ranked, inp, now=BEFORE)
        finally:
            CF.plan_lanes = orig
        ids = [r["cluster_id"] for r in after["orders"]["p1"]]
        self.assertEqual(ids.count("CC4"), 2)                       # 1 per batch x Mon + Thu
        self.assertEqual(ids.count("CC5"), 1)                       # the Test stays 1 post
        self.assertEqual([r["cluster_id"] for r in before["orders"]["p1"]].count("CC4"), 3)

    def test_no_three_a_week_wording_left(self):
        for f in ("carousel_flow.py", "carousel_plan.py"):
            self.assertNotRegex((CORE / f).read_text(), r"3 a week per (carousel Production )?lane|9 posts, 3 a week|its 3 a week")


class Window(unittest.TestCase):
    def test_window_verdict_uses_six_posts(self):
        now = AFTER + timedelta(hours=1)
        self.assertEqual(CF.window_posts(now), 6)
        self.assertEqual(CF.window_posts(BEFORE), 9)
        self.assertEqual(CF.decide(window_test(6), now=now)["code"], "WINDOW_OK")
        d5 = CF.decide(window_test(5), now=now)
        self.assertEqual(d5["code"], "WAIT"); self.assertIn("5/6", d5["next"])
        self.assertEqual(CF.decide(window_test(6), now=BEFORE)["code"], "WAIT")   # before the switch: 9

    def test_two_weak_six_post_windows_are_a_review(self):
        now = AFTER + timedelta(hours=1)
        w1, w2 = window_test(6, tid="w1"), window_test(6, tid="w2")
        w2["created"] = "2026-11-10T00:00:00Z"
        for w in (w1, w2):
            w["ofm_metrics"]["baseline_posts"] = [5000]               # 0.2x: weak attention
        self.assertEqual(CF.decide(w2, [w1, w2], now=now)["code"], "REVIEW")

    def test_overlay_replaces_the_pinned_nine_post_words_for_windows(self):
        orig = CF._now
        CF._now = lambda: AFTER + timedelta(hours=1)
        try:
            t = window_test(6)
            v = CF.overlay_verdicts({"w1": {"gate_status": "WAIT", "reason": "The nine-post carousel batch or its 7-day read is incomplete."}}, [t])
            self.assertEqual(v["w1"]["gate_status"], "WINDOW_OK")
            self.assertNotIn("nine", v["w1"]["reason"])
            t5 = window_test(5)
            v5 = CF.overlay_verdicts({"w1": {"gate_status": "WAIT", "reason": "nine-post"}}, [t5])
            self.assertEqual(v5["w1"]["gate_status"], "WAIT"); self.assertIn("6", v5["w1"]["flow_next"])
        finally:
            CF._now = orig


if __name__ == "__main__":
    unittest.main()
