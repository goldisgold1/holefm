"""v152 carousel testing (owner 2026-10-25, guide section 5): post rows, 7-day read, frozen 9-post baseline,
KPI read, attention before UNSCORED, baseline is not a PASS, V2-V4 packages, slide map, full_ref."""
from __future__ import annotations

import unittest

from core import carousel_ofm as CO
from core import carousel_intelligence as CI
from tests.test_carousel_intelligence import CarouselIntelligenceTests


def post(n, reach=600, us=35, visits=18, age=7.2, **kw):
    return {"id": f"P{n}", "ec_id": f"EC-{n}", "reach": reach, "views": reach * 2, "read_age_days": age,
            "us_pct": us, "profile_visits": visits, "non_follower_reach": reach * .7, "sends": 4, "saves": 5,
            "follows": 2, "organic": True, **kw}


def pilot(stage="stage_a", posts=None, baseline=None, **metrics):
    return {"stage": stage,
            "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
            "metrics": {"posts": posts if posts is not None else [post(n) for n in range(1, 10)],
                        "baseline_posts": baseline if baseline is not None else [300] * 9, **metrics}}


class CarouselV152(unittest.TestCase):
    def test_rows_compute_sample_baseline_and_kpis(self):
        r = CO.evaluate(pilot())
        self.assertEqual("PASS", r["gate_status"])
        m = r["measurements"]
        self.assertEqual(9, m["posts"]); self.assertEqual(5400, m["combined_reach"])
        self.assertEqual(300, m["frozen_baseline_median_reach"]); self.assertEqual(2.0, m["attention_ratio"])
        self.assertEqual(35.0, m["usr"]); self.assertEqual(3.0, m["pvr"])
        k = m["kpi_read"]
        self.assertEqual("AT_TARGET", k["nf_share_pct"]["status"])
        self.assertEqual("BELOW_TARGET", k["saves_per_1k"]["status"])   # 5 saves / 600 reach = 8.3 per 1k < 10
        self.assertIn(k["follows_per_visit_pct"]["status"], ("AT_TARGET", "BELOW_TARGET", "ABOVE_RANGE"))

    def test_seven_day_read_gate(self):
        rows = [post(n) for n in range(1, 10)]; rows[0]["read_age_days"] = 5
        r = CO.evaluate(pilot(posts=rows))
        self.assertEqual("WAIT", r["gate_status"])
        self.assertIn("equal-age 7-day read", r["missing"])
        rows[0]["read_age_days"] = 11
        self.assertEqual("WAIT", CO.evaluate(pilot(posts=rows))["gate_status"])

    def test_nine_distinct_ecs(self):
        rows = [post(n) for n in range(1, 10)]; rows[8]["ec_id"] = "EC-1"
        self.assertEqual("WAIT", CO.evaluate(pilot(posts=rows))["gate_status"])

    def test_baseline_needs_nine_posts_and_is_never_a_pass(self):
        r = CO.evaluate(pilot(baseline=[300] * 5))
        self.assertEqual("UNSCORED", r["gate_status"])
        self.assertEqual("RESTORE_FROZEN_CAROUSEL_BASELINE", r["next_action"])
        b = CO.evaluate(pilot("baseline", baseline=[]))
        self.assertEqual("BASELINE", b["gate_status"])
        self.assertEqual(600, b["measurements"]["frozen_baseline_median_reach"])

    def test_attention_is_checked_before_missing_usr(self):
        rows = [post(n, reach=400, us=None) for n in range(1, 10)]
        r = CO.evaluate(pilot(posts=rows))
        self.assertEqual("BELOW_TARGET", r["gate_status"]); self.assertEqual("ATTENTION", r["first_failed_kpi"])
        self.assertEqual("V2", r["next_package"]["version"])
        rows = [post(n, us=None) for n in range(1, 10)]
        r = CO.evaluate(pilot(posts=rows))
        self.assertEqual("UNSCORED", r["gate_status"]); self.assertEqual("RESTORE_POST_US_REACH", r["next_action"])

    def test_small_posts_have_no_measurable_us(self):
        rows = [post(n) for n in range(1, 10)] + []
        rows[0].update(reach=80, us_pct=None)
        rows[1:] = [post(n, reach=700) for n in range(2, 10)]
        r = CO.evaluate(pilot(posts=rows))
        self.assertNotEqual("UNSCORED", r["gate_status"])
        self.assertEqual(sum(x["reach"] for x in rows[1:]), r["measurements"]["usr_denominator"])

    def test_us_and_pvr_packages(self):
        r = CO.evaluate(pilot(posts=[post(n, us=20) for n in range(1, 10)]))
        self.assertEqual("USR", r["first_failed_kpi"]); self.assertEqual("V3", r["next_package"]["version"])
        self.assertEqual(["S", "L", "O", "M"], r["next_package"]["change"])
        r = CO.evaluate(pilot(posts=[post(n, visits=6) for n in range(1, 10)]))
        # F19 (release4-1202), R-REPAIR "No PVR repair" (Vincent 2026-10-28): a PVR miss gets the lesson path, never a V4 package
        self.assertEqual("PVR", r["first_failed_kpi"]); self.assertIsNone(r["next_package"]["version"])
        self.assertIn("lesson", r["next_package"]["kind"])

    def test_package_that_breaks_an_earlier_kpi_is_rejected(self):
        r = CO.evaluate(pilot(posts=[post(n, us=20) for n in range(1, 10)], package_kpi="PVR"))
        self.assertEqual("REJECT_CAROUSEL_PACKAGE", r["next_action"])

    def test_aggregate_metrics_still_score(self):
        p = {"stage": "stage_a", "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True},
             "sample": {"posts": 9, "combined_reach": 5000, "read_age_days": 7, "equal_age_complete": True, "sample_complete": True},
             "metrics": {"frozen_baseline_median_reach": 1000, "batch_median_reach": 1200}}
        self.assertEqual("ATTENTION", CO.evaluate(p)["first_failed_kpi"])  # was UNSCORED before attention (v151)


    def test_apply_post_builds_rows_and_age(self):
        m = {}
        for n in range(1, 10):
            m = CO.apply_post(m, {"ec_id": f"EC-{n}", "post_url": f"https://www.instagram.com/p/x{n}",
                                  "posted_at": "2026-10-01T10:00:00Z", "read_at": "2026-10-08T12:00:00Z",
                                  "reach": 600, "us_pct": 35, "profile_visits": 18, "organic": True})
        m = CO.apply_post(m, baseline_posts=[300] * 9)
        self.assertEqual(9, len(m["posts"])); self.assertEqual(7.08, m["posts"][0]["read_age_days"])
        m = CO.apply_post(m, {"ec_id": "EC-1", "post_url": "https://www.instagram.com/p/x1", "reach": 650})
        self.assertEqual(9, len(m["posts"])); self.assertEqual(650, m["posts"][0]["reach"])
        r = CO.evaluate({"stage": "stage_a", "metrics": m,
                         "validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True}})
        self.assertEqual("PASS", r["gate_status"])
        with self.assertRaises(ValueError):
            CO.apply_post(m, {"ec_id": "EC-1", "id": "p", "skip_pct": 40})
        self.assertEqual(8, len(CO.apply_post(m, remove_id=m["posts"][0]["id"])["posts"]))


class SlideMapAndModes(unittest.TestCase):
    card = CarouselIntelligenceTests.card

    def test_four_and_five_slide_maps(self):
        four = CI.build_slide_storyboard(self.card(), slide_count=4)
        self.assertEqual(["cover", "context", "pattern_break", "payoff"], [s["role"] for s in four["slides"]])
        five = CI.build_slide_storyboard(self.card())
        self.assertEqual(["cover", "context", "escalation", "pattern_break", "payoff"], [s["role"] for s in five["slides"]])
        with self.assertRaises(ValueError):
            CI.build_slide_storyboard(self.card(), slide_count=6)   # no CTA, no extras: no filler

    def test_full_ref_needs_pose_outfit_and_setting(self):
        sb = CI.build_slide_storyboard(self.card())
        ready = {"status": "ready", "resolved": {"identity": [{"id": "id-1"}], "pose": [{"id": "src-1"}]}}
        with self.assertRaisesRegex(ValueError, "outfit and a setting"):
            CI.build_image_pack(sb, ready, settings={"carousel_mode": "full_ref"})
        ready["resolved"].update(outfit=[{"id": "fit-1"}], setting=[{"id": "loc-1"}])
        pack = CI.build_image_pack(sb, ready, settings={"carousel_mode": "full_ref"})
        self.assertIn("MODE: FULL REFERENCE", pack["jobs"][0]["prompt"])
        pack = CI.build_image_pack(sb, ready, settings={"carousel_mode": "direct"})
        self.assertIn("MODE: DIRECT REPLACEMENT", pack["jobs"][0]["prompt"])


if __name__ == "__main__":
    unittest.main()
