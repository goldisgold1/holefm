from __future__ import annotations

import unittest

from core import production_router as router


class ProductionRouterTests(unittest.TestCase):
    def test_dance_routes_to_scail(self):
        r = router.route_job({"format": "dance", "source_video": "dance.mp4", "character_profile": "AMA"})
        self.assertEqual(("scail2", "scail_first_frame_motion"), (r["engine"], r["method"]))
        self.assertEqual([], r["route_audit"])

    def test_source_talking_head_routes_to_kling_motion_control(self):
        r = router.route_job({"format": "talking head", "source_video": "source.mp4", "character_profile": "AMA"})
        self.assertEqual("kling_mc", r["engine"])
        self.assertEqual("1080p", r["settings"]["resolution"])
        self.assertEqual("match_source", r["settings"]["aspect_ratio"])
        self.assertEqual("ready_to_plan", r["status"])
        self.assertEqual([], r["route_audit"])
        self.assertTrue(r["decision_trace"]["per_job_plan_approval_required"])

    def test_talking_head_without_driving_video_still_routes_to_kling_and_exposes_missing_input(self):
        r = router.route_job({"format": "talking_head", "intent": "original_creative", "character_profile": "AMA"})
        self.assertEqual("kling_mc", r["engine"])
        self.assertIn("driving_video", r["missing_inputs"])

    def test_complex_two_person_storyboard_routes_to_seedance(self):
        r = router.route_job({"format": "two_person_skit", "method": "storyboard", "characters": 2,
                              "character_profile": "AMA", "reel_dna": {k: "x" for k in
                              ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")}})
        self.assertEqual("seedance_storyboard", r["method"])
        self.assertEqual([], r["route_audit"])

    def test_volume_storyboard_routes_to_wan(self):
        r = router.route_job({"format": "skit", "method": "storyboard", "volume_priority": True,
                              "character_profile": "AMA", "reel_dna": {k: "x" for k in
                              ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")}})
        self.assertEqual(("wan3", "wan_storyboard"), (r["engine"], r["method"]))
        self.assertEqual([], r["route_audit"])

    def test_simple_one_to_one_copy_routes_to_wan_storyboard_without_wan_seedance_audit(self):
        r = router.route_job({"format": "skit", "source_video": "source.mp4",
                              "characters": 1, "scene_count": 1, "character_profile": "AMA"})
        self.assertEqual(("wan3", "wan_storyboard"), (r["engine"], r["method"]))
        self.assertFalse(r["video_input"]["provider_input"])
        self.assertNotIn("RA-01", [item["id"] for item in r["route_audit"]])
        self.assertEqual([], r["route_audit"])

    def test_auto_complex_direct_copy_is_a_per_job_seedance_recommendation(self):
        r = router.route_job({"format": "two_person_skit", "source_video": "source.mp4",
                              "characters": 2, "scene_count": 2, "character_profile": "AMA",
                              "reel_dna": {k: "x" for k in
                              ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")}})
        self.assertEqual(("seedance", "seedance_storyboard"), (r["engine"], r["method"]))
        self.assertFalse(r["video_input"]["provider_input"])
        self.assertEqual([], r["route_audit"])
        self.assertEqual("review_required", r["status"])
        self.assertTrue(any("Storyboard generation" in warning for warning in r["warnings"]))

    def test_seedance_defaults_to_storyboard_but_can_deliberately_use_video_input(self):
        base = {"format": "two_person_skit", "source_video": "source.mp4", "characters": 2,
                "scene_count": 2, "character_profile": "AMA", "reel_dna": {k: "x" for k in
                ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")}}
        default = router.route_job(base)
        self.assertEqual("seedance_storyboard", default["method"])
        self.assertEqual("without_video", default["video_input"]["selection"])

        with_video = router.route_job({**base, "video_input_mode": "with_video"})
        self.assertEqual("seedance_driving_video", with_video["method"])
        self.assertEqual("with_video", with_video["video_input"]["selection"])

    def test_wan_direct_copy_defaults_to_storyboard_but_can_deliberately_use_video_or_first_frame(self):
        base = {"format": "skit", "source_video": "source.mp4", "characters": 1,
                "scene_count": 1, "character_profile": "AMA"}
        default = router.route_job(base)
        self.assertEqual("wan_storyboard", default["method"])
        with_video = router.route_job({**base, "video_input_mode": "with_video"})
        self.assertEqual("wan_reference_video", with_video["method"])
        self.assertEqual("input_plus_output", with_video["settings"]["billing_basis"])
        first_frame = router.route_job({**base, "method": "first_frame"})
        self.assertEqual("wan_first_frame", first_frame["method"])

    def test_operator_lock_wins_and_missing_inputs_are_visible(self):
        r = router.route_job({"format": "dance", "engine_preference": "seedance",
                              "engine_policy": "locked", "method": "storyboard"})
        self.assertEqual("seedance", r["engine"])
        self.assertEqual("operator-locked engine", r["reason"])
        self.assertIn("identity_reference", r["missing_inputs"])
        self.assertEqual([], r["route_audit"])

    def test_explicit_preference_resolves_auto_route_audit(self):
        r = router.route_job({"format": "talking_head", "source_video": "source.mp4",
                              "engine_preference": "wan3", "character_profile": "AMA"})
        self.assertEqual("wan3", r["engine"])
        self.assertEqual([], r["route_audit"])
        self.assertFalse(r["decision_trace"]["audit_pending"])

    def test_audit_registry_exposes_confirmed_and_pending_joint_decisions(self):
        self.assertEqual(["RA-01", "RA-02", "RA-03"],
                         [item["id"] for item in router.audit_registry()])
        self.assertEqual("confirmed_operator_rule", router.audit_registry()[0]["status"])
        self.assertEqual("confirmed_operator_rule", router.audit_registry()[1]["status"])
        self.assertEqual("confirmed_operator_rule", router.audit_registry()[2]["status"])

    def test_qualification_and_stage_a_block_without_replacement_outfit_and_background(self):
        for stage in ("account_qualification", "stage_a"):
            base = {
                "ofm_stage": stage, "intent": "direct_copy", "format": "skit",
                "source_video": "source.mp4", "character_profile": "AMA",
            }
            blocked = router.route_job(base)
            self.assertIn("replacement_outfit", blocked["missing_inputs"])
            self.assertIn("replacement_background", blocked["missing_inputs"])
            self.assertEqual("missing_inputs", blocked["status"])

            ready = router.route_job({
                **base,
                "outfit_reference": "new-outfit.png",
                "setting_reference": "new-background.png",
            })
            self.assertNotIn("replacement_outfit", ready["missing_inputs"])
            self.assertNotIn("replacement_background", ready["missing_inputs"])


if __name__ == "__main__":
    unittest.main()
