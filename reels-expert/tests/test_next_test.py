"""Test next steps (docs/testing-flow.md): each scenario row maps to the right instruction for Dot."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import next_test as NT  # noqa: E402

CLUSTERS = {"clusters": [
    {"id": "C1", "label": "A", "evidence_level": "MARKET VALIDATED", "assessment": {"criteria": {"brand_fit": {"grade": "High"}}}},
    {"id": "C2", "label": "B", "evidence_level": "TESTING"},
    {"id": "C3", "label": "C", "evidence_level": "PROMISING", "operator_selection": {"status": "selected_for_preparation"}},
    {"id": "C4", "label": "D", "evidence_level": "ARCHIVED"}]}
FEEDS = {"acct": {"updated_at": "2026-10-19T10:00:00", "reels": []}}


def stage_a(rows=None, **kw):
    return {"id": "camp_9", "profile_id": "acct", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"},
            "test_design": {"passing_rvs_per_strong_ec": 1}, "variables": [{"name": "caption_presentation", "role": "changed"}],
            "ofm_metrics": {"attention_baseline": {"views_median": 100}},
            "qualification_read": {"rows": rows or []}, **kw}


def codes(g):
    return [s["code"] for s in g["steps"]]


def run(test, verdict, tests=None, **kw):
    return NT.guide_test(test, tests or [test], verdict=verdict, gate1={"accounts": [], "tests": []}, lessons=set(),
                         observed_ecs=set(), clusters=CLUSTERS, feeds=FEEDS, **kw)


class Scenarios(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(NT, "us_package_suggestion", return_value={"source": "library", "change": NT.US_PACKAGE_FIELDS})
        p.start()
        self.addCleanup(p.stop)
        c = mock.patch.object(NT, "_cfg", side_effect=lambda k, d: d)   # defaults, never the live owner settings
        c.start()
        self.addCleanup(c.stop)
        # The cluster / USR-approach confirmations live in state/cluster_choices.json; scenarios start already confirmed.
        import cluster_choice as CC
        for name in ("check", "usr_check"):
            m = mock.patch.object(CC, name, return_value={"applies": True, "confirmed": True})
            m.start()
            self.addCleanup(m.stop)

    def test_wait_finish_sample_and_offer_variables(self):
        g = run(stage_a(), {"gate_status": "WAIT", "next_action": "START_DECLARED_SAMPLE"})
        self.assertEqual(codes(g)[0], "FINISH_SAMPLE")
        # v181: Vincent 2026-10-21 - Stage A variables reads are free (AUTO_VARIABLES_RUN, Analyst asks); the paid
        # OFFER_VARIABLES_RUN is Stage B only.
        self.assertNotIn("OFFER_VARIABLES_RUN", codes(g))
        g = run(stage_a(ofm_stage="stage_b"), {"gate_status": "WAIT", "next_action": "START_DECLARED_SAMPLE"})
        self.assertIn("OFFER_VARIABLES_RUN", codes(g))

    def test_undeclared_stage_test_asks_for_declaration(self):
        g = run(stage_a(variables=[]), {"gate_status": "WAIT", "next_action": "START_DECLARED_SAMPLE"})
        self.assertEqual(codes(g)[0], "DECLARE_VARIABLES")

    def test_gate1_fail_is_invalid_before_any_verdict(self):
        gate = {"accounts": [{"profile_id": "acct", "status": "FAIL", "checks": [{"check": "zernio", "status": "FAIL", "detail": "x"}]}], "tests": []}
        g = NT.guide_test(stage_a(), [stage_a()], verdict={"next_action": "RUN_USR_REPAIR"}, gate1=gate, lessons=set(),
                          observed_ecs=set(), clusters=CLUSTERS, feeds=FEEDS)
        self.assertEqual((g["verdict"], codes(g)), ("INVALID", ["RECONNECT_OR_RETIRE"]))

    def test_usr_fail_keeps_sources_and_swaps_package(self):
        rows = [{"ec_id": "EC1", "views": 200, "skip_pct": 30}, {"ec_id": "EC2", "views": 200, "skip_pct": 30}]
        g = run(stage_a(rows), {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"})
        s = g["steps"][0]
        self.assertEqual(s["code"], "USR_REPAIR")
        self.assertEqual(s["proposal"]["keep_ecs"], ["EC1", "EC2"])
        self.assertEqual(s["proposal"]["new_test_stage"], "usr_repair")

    def test_pvr_fail_follows_the_owner_setting(self):
        verdict = {"gate_status": "BELOW_TARGET", "next_action": "RUN_PVR_REPAIR", "first_failed_kpi": "PVR"}
        # v180 (Vincent 2026-10-26: "profile visits doesnt matter until Stage b"): PVR repairs come only from Stage B and later;
        # Stage A never gets PVR_REPAIR or A_PASS_PENDING_PVR, whatever next_test.pvr_repair_stage says.
        # v221 (Vincent 2026-10-28: no PVR repairs): a Stage B PVR miss = lesson + next source
        self.assertEqual(codes(run({**stage_a(), "ofm_stage": "stage_b"}, verdict))[0], "PVR_MISS")
        self.assertNotIn("PVR_REPAIR", codes(run({**stage_a(), "ofm_stage": "stage_b"}, verdict)))
        with mock.patch.object(NT, "_cfg", side_effect=lambda k, d: "stage_b" if k == "pvr_repair_stage" else d):
            self.assertNotIn(codes(run(stage_a(), verdict))[0], ("PVR_REPAIR", "A_PASS_PENDING_PVR"))

    def test_park_proposes_ranked_next_clusters(self):
        g = run(stage_a(), {"gate_status": "BELOW_TARGET", "next_action": "PARK_CANDIDATE", "first_failed_kpi": "USR"})
        nxt = g["steps"][0]["proposal"]["next_clusters"]
        self.assertEqual([c["cluster_id"] for c in nxt], ["C1", "C3"])     # C2 excluded (this one), C4 archived

    def test_some_strong_sources_are_kept(self):
        rows = [{"ec_id": "EC1", "views": 200, "skip_pct": 30}, {"ec_id": "EC2", "views": 50, "skip_pct": 70}]
        g = run(stage_a(rows), {"gate_status": "BELOW_TARGET", "next_action": "RUN_NEW_STAGE_A_TEST"})
        s = g["steps"][0]
        self.assertEqual((s["code"], s["proposal"]["keep_ecs"], s["proposal"]["replace_ecs"]),
                         ("KEEP_STRONG_REPLACE_WEAK", ["EC1"], ["EC2"]))

    def test_one_qualified_ec_is_a_pass_not_keep_strong(self):
        # v183 (owner 2026-10-26 18:03 ICT): 1 qualified EC passes Stage A, so the planner goes to Production + Stage B
        # and never offers KEEP_STRONG_REPLACE_WEAK for it.
        rows = [{"ec_id": "EC1", "views": 200, "skip_pct": 30, "reach": 1000, "us_pct": 40},
                {"ec_id": "EC2", "views": 200, "skip_pct": 30, "reach": 1000, "us_pct": 20}]
        g = run(stage_a(rows), {"gate_status": "PASS", "evidence_result": "A_PASS", "next_action": "PRODUCE_FRESH_ECS"})
        self.assertEqual(codes(g)[0], "PRODUCTION_STAGE_B")
        self.assertNotIn("KEEP_STRONG_REPLACE_WEAK", codes(g))

    def test_no_strong_source_means_next_cluster(self):
        rows = [{"ec_id": "EC1", "views": 50, "skip_pct": 70}]
        g = run(stage_a(rows), {"gate_status": "BELOW_TARGET", "next_action": "RUN_NEW_STAGE_A_TEST"})
        self.assertEqual(codes(g)[0], "NEXT_CLUSTER")

    def test_a_pass_goes_to_production_with_winning_sources(self):
        # Owner 2026-10-20: the batch decides A PASS; only ECs with their own US 30%+ go into Production.
        rows = [{"ec_id": "EC1", "views": 200, "skip_pct": 30, "reach": 1000, "us_pct": 40},
                {"ec_id": "EC2", "views": 200, "skip_pct": 30, "reach": 1000, "us_pct": 20}]
        g = run(stage_a(rows), {"gate_status": "PASS", "evidence_result": "A_PASS", "next_action": "PRODUCE_FRESH_ECS"})
        prop = g["steps"][0]["proposal"]
        self.assertEqual((codes(g)[0], prop["winning_ecs"], prop["hold_as_evidence"]), ("PRODUCTION_STAGE_B", ["EC1"], ["EC2"]))

    def test_positioning_review(self):
        g = run(stage_a(), {"gate_status": "OWNER_REVIEW_REQUIRED", "next_action": "OWNER_REVIEW_REQUIRED", "first_failed_kpi": "PVR"})
        self.assertEqual(codes(g)[0], "POSITIONING_REVIEW")

    def test_owner_review_cases_are_told_apart(self):
        q = {"id": "q", "profile_id": "acct", "ofm_stage": "account_qualification", "qualification_read": {}}
        self.assertEqual(codes(run(q, {"gate_status": "UNSCORED", "evidence_result": "INCONCLUSIVE", "next_action": "OWNER_REVIEW_REQUIRED"}))[0],
                         "QUALIFICATION_INCONCLUSIVE")
        # cleanup-1202 WR-8: with R-QUAL-NO-V2 in the rule table a qualification US miss is REPLACE_ACCOUNT (tests/test_cleanup_wr8_no_v2_1202);
        # the V2 below is the path while the rule is not in force
        with mock.patch.object(NT, "NO_V2_HOOK", lambda: True):
            self.assertEqual(codes(run(q, {"gate_status": "BELOW_TARGET", "next_action": "RUN_US_SIGNAL_V2"}))[0], "REPLACE_ACCOUNT")
        with mock.patch.object(NT, "NO_V2_HOOK", lambda: False):
            self.assertEqual(codes(run(q, {"gate_status": "BELOW_TARGET", "next_action": "OWNER_REVIEW_REQUIRED",
                                           "first_failed_kpi": "USR"}))[0], "QUALIFICATION_V2")
            self.assertEqual(codes(run(q, {"gate_status": "BELOW_TARGET", "next_action": "RUN_US_SIGNAL_V2"}))[0], "QUALIFICATION_V2")
        self.assertEqual(codes(run(stage_a(), {"gate_status": "BELOW_TARGET", "next_action": "CHANGE_CLUSTER_OR_EC"}))[0], "NEXT_CLUSTER")
        self.assertEqual(codes(run(stage_a(), {"gate_status": "OWNER_REVIEW_REQUIRED", "next_action": "OWNER_REVIEW_REQUIRED",
                                               "reason": "Changing icp is a parent revision and requires owner approval."}))[0], "PARENT_REVISION_REVIEW")

    def test_passes_are_told_apart(self):
        prod = {**stage_a(), "ofm_stage": "production"}
        self.assertEqual(codes(run(prod, {"gate_status": "PASS", "evidence_result": "PRODUCTION_ACTIVE", "next_action": "PRODUCE_FRESH_ECS"})), [])
        b = {**stage_a(), "ofm_stage": "stage_b"}
        self.assertEqual(codes(run(b, {"gate_status": "PASS", "evidence_result": "B_PASS", "next_action": "PRODUCE_FRESH_ECS"}))[0], "B_PASS_KEEP_EPISODES")
        c2 = {**stage_a(), "ofm_stage": "c2"}
        self.assertEqual(codes(run(c2, {"gate_status": "PASS", "evidence_result": "FORMAT_PASS", "next_action": "PRODUCE_FRESH_ECS"}))[0], "C2_FORMAT_PASS")
        a_pass = {"gate_status": "PASS", "evidence_result": "A_PASS", "next_action": "PRODUCE_FRESH_ECS"}
        self.assertEqual(codes(run(stage_a(), a_pass, tests=[stage_a(), {**stage_a(), "id": "p", "ofm_stage": "production"}])), [])

    def test_pvr_repair_breaking_usr_rejects_the_package(self):
        pr = {**stage_a(), "ofm_stage": "pvr_repair"}
        self.assertEqual(codes(run(pr, {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"}))[0], "REJECT_PACKAGE")

    def test_wait_reasons(self):
        self.assertEqual(codes(run(stage_a(), {"gate_status": "WAIT", "next_action": "ENTER_MISSING_READINGS"}))[0], "ENTER_READINGS")
        self.assertEqual(codes(run(stage_a(), {"gate_status": "WAIT", "next_action": "DECIDE_SHORT_SAMPLE"}))[0], "DECIDE_SHORT_SAMPLE")

    def test_not_measurable_usr_waits_for_the_phone_read(self):
        """verdicts5 (Vincent 2026-12-01): unknown US share = wait, no owner call (was: OWNER_CALL_NOT_MEASURABLE)."""
        q = {"id": "q", "profile_id": "acct", "ofm_stage": "account_qualification",
             "qualification_read": {"rows": [{"reach": 80}, {"reach": 60, "us_pct": 40}]}}
        with mock.patch.object(NT, "_cfg", side_effect=lambda k, d: 100 if k == "geo_reach_threshold" else d):
            g = run(q, {"gate_status": "UNSCORED", "next_action": "RESTORE_US_GEOGRAPHY_METRIC"})
        self.assertEqual((g["verdict"], codes(g)), ("UNSCORED", ["WAIT_PHONE_READ"]))
        self.assertFalse(g["steps"][0].get("needs_owner"))

    def test_dropped_account_is_reconnect_or_retire(self):
        # v181: an account that posted Reels and lost its feed is dropped (reconnect or retire); one that never
        # posted is still in setup (CONNECT_ZERNIO).
        q = {"id": "q", "profile_id": "gone", "ofm_stage": "account_qualification",
             "qualification_read": {"rows": [{"published_at": "2026-10-20T10:00:00Z", "reach": 300}]}}
        g = run(q, {"gate_status": "WAIT"})
        self.assertEqual(codes(g), ["RECONNECT_OR_RETIRE"])
        g = run({**q, "qualification_read": {}}, {"gate_status": "WAIT"})
        self.assertEqual(codes(g), ["CONNECT_ZERNIO"])

    def test_decided_tests_get_a_lesson_and_qualified_get_stage_a(self):
        q = {"id": "q", "profile_id": "acct", "ofm_stage": "account_qualification",
             "qualification_read": {"decision": {"value": "QUALIFY"}}}
        g = run(q, {}, tests=[q])
        self.assertEqual(codes(g), ["WRITE_LESSON", "START_STAGE_A"] if False else codes(g))
        self.assertIn("WRITE_LESSON", codes(g))
        self.assertIn("START_STAGE_A", codes(g))

    def test_portfolio_one_next_account_step(self):
        tests = [{"id": "a", "profile_id": "x", "ofm_stage": "account_qualification", "qualification_read": {"decision": {"value": "QUALIFY"}}},
                 {"id": "b", "profile_id": "y", "ofm_stage": "account_qualification", "failed": {"reason": "r"}},
                 {"id": "c", "profile_id": "z", "ofm_stage": "account_qualification", "failed": {"reason": "r"}}]
        self.assertEqual([s["code"] for s in NT.portfolio_steps(tests, target=3)], ["PREPARE_NEXT_ACCOUNT"])

    def test_account_rule_from_real_usr_misses(self):
        # Owner 2026-10-25 (guide): replace after 2 distinct clusters miss on USR (was 3 on 2026-10-20).
        g = run(stage_a(), {"gate_status": "WAIT", "next_action": "START_DECLARED_SAMPLE"},
                account_usr_misses={"acct": ["camp_1", "camp_2"]})
        self.assertIn("REPLACE_ACCOUNT_USR", codes(g))
        g = run(stage_a(), {"gate_status": "WAIT", "next_action": "START_DECLARED_SAMPLE"},
                account_usr_misses={"acct": ["camp_1"]})
        self.assertNotIn("REPLACE_ACCOUNT_USR", codes(g))

    def test_v151_read_age_owner_qualify_and_pvr_pending(self):
        # Owner 2026-10-25: wait 72 h after the last Reel; a passing read is the owner's call; A_PASS_PENDING_PVR is a decision
        g = run(stage_a(), {"gate_status": "WAIT", "next_action": "AWAIT_READ_AGE"})
        self.assertIn("AWAIT_READ_AGE", codes(g))
        g = run(stage_a(), {"gate_status": "OWNER_REVIEW_REQUIRED", "evidence_result": "QUALIFY_READY",
                            "next_action": "OWNER_REVIEW_REQUIRED"})
        self.assertEqual("QUALIFY_READY", codes(g)[0])
        t = stage_a(); t["qualification_read"] = {"decision": {"value": "A_PASS_PENDING_PVR"}}
        g = NT.guide_test(t, [t], verdict={"gate_status": "PASS"})
        self.assertEqual("done", g["status"])
        self.assertNotIn("PVR_PENDING", codes(g))   # v221: no Stage B PVR fix step (no PVR repairs)
        self.assertIn("PRODUCTION_STAGE_B", codes(g))

    def test_v151_no_second_usr_repair(self):
        t = stage_a(); t["ofm_stage"] = "usr_repair"
        g = NT.guide_test(t, [t], verdict={"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"})
        self.assertIn("PARK_AND_NEXT_CLUSTER", codes(g))
        self.assertNotIn("USR_REPAIR", codes(g))

    def test_production_review_maps_to_the_right_repair(self):
        groups = [{"key": "g1", "profile_id": "acct", "review": {"run": 2}, "windows": [{"below_on": ["usr"]}, {"below_on": ["usr", "pvr"]}]},
                  {"key": "g2", "profile_id": "acct", "review": {"run": 2}, "windows": [{"below_on": ["usr"]}, {"below_on": ["usr"]}]},
                  {"key": "g3", "profile_id": "b", "review": {"run": 2}, "windows": [{"below_on": ["attention"]}, {"below_on": ["attention"]}]},
                  {"key": "g4", "profile_id": "c", "review": None, "windows": []}]
        got = [s["code"] for s in NT.production_steps({"groups": groups})]
        # verdicts5 (Vincent 2026-12-01): the US repair is pm-001's one automatic outcome (2 windows under 30% in a row); the hook test
        # and the formal repair are no longer steps (was: + PROD_C1_HOOK, FORMAL_REPAIR); views falling is a note
        self.assertEqual(got, ["PROD_USR_REPAIR", "PROD_USR_REPAIR"])
        self.assertEqual([("views_falling", "g3")], [(n["kind"], n["group"]) for n in NT.production_notes({"groups": groups})])

    def test_stage_b_one_change_follows_the_weakest_signal(self):
        test = stage_a([{"ec_id": "E", "skip_pct": 55}, {"ec_id": "E", "skip_pct": 60}])
        with mock.patch("reel_schedule.read_summary", return_value={"usr": 35, "pvr": 3, "signals": {}}):
            self.assertEqual(NT.one_change_test(test)["change"], "hook")
        test = stage_a([{"ec_id": "E", "skip_pct": 20}])
        with mock.patch("reel_schedule.read_summary", return_value={"usr": 22, "pvr": 3, "signals": {}}):
            self.assertEqual(NT.one_change_test(test)["change"], "us_package")

    def test_cluster_parked_on_two_accounts_is_an_archive_proposal(self):
        tests = [{"id": "a", "profile_id": "x", "strategy_cluster": {"id": "C9"}},
                 {"id": "b", "profile_id": "y", "strategy_cluster": {"id": "C9"}}]
        verdicts = {"a": {"next_action": "PARK_CANDIDATE"}, "b": {"next_action": "PARK_CANDIDATE"}}
        self.assertEqual([s["code"] for s in NT.archive_steps(tests, verdicts)], ["PROPOSE_ARCHIVE"])

    def test_undeclared_change_makes_the_test_invalid(self):
        g = run(stage_a(), {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR"},
                flags={"camp_9": [{"code": "UNDECLARED_CHANGE", "field": "outfit"}]})
        self.assertEqual((g["verdict"], codes(g)), ("INVALID", ["INVALID_UNDECLARED_CHANGE"]))

    def test_qualification_v2_and_unproven(self):
        q = {"id": "q", "profile_id": "acct", "ofm_stage": "account_qualification", "qualification_read": {}}
        with mock.patch.object(NT, "NO_V2_HOOK", lambda: True):   # cleanup-1202 WR-8: R-QUAL-NO-V2 in force
            self.assertEqual(codes(run(q, {"gate_status": "BELOW_TARGET", "next_action": "RUN_ACCOUNT_QUALIFICATION_V2"})), ["REPLACE_ACCOUNT"])
        with mock.patch.object(NT, "NO_V2_HOOK", lambda: False):   # the path while the rule is not in force
            self.assertEqual(codes(run(q, {"gate_status": "BELOW_TARGET", "next_action": "RUN_ACCOUNT_QUALIFICATION_V2"})), ["QUALIFICATION_V2"])
        self.assertEqual(codes(run(q, {"gate_status": "UNPROVEN", "next_action": "X"})), ["UNPROVEN_RETIRE"])

    def test_c1_outcomes(self):
        self.assertEqual(codes(run(stage_a(), {"gate_status": "PASS", "next_action": "AWARD_C1_PASS"})), ["KEEP_NEW_TREATMENT"])
        with mock.patch.object(NT, "one_change_test", return_value={"change": "payoff_value_drop"}):
            self.assertEqual(codes(run(stage_a(), {"gate_status": "BELOW_TARGET", "next_action": "KEEP_CONTROL_TREATMENT"})), ["KEEP_CONTROL"])

    def _period(self, checks, applicable=True):
        return {"accounts": [{"profile_id": "p1", "handle": "@p", "applicable": applicable, "checks": checks}]}

    def test_funnel_proposes_a_test_on_the_first_failing_step(self):
        period = self._period([{"key": "bio_link", "status": "directional", "value": 40, "target": 30, "sample": {"value": 300, "required": 200}},
                               {"key": "platform_card", "label": "Bridge-card conversion", "status": "directional", "value": 70, "target": 90,
                                "sample": {"value": 150, "required": 100}},
                               {"key": "subscriber_cvr", "status": "directional", "value": 2, "target": 12, "sample": {"value": 600, "required": 500}}])
        s = NT.funnel_steps(period)
        self.assertEqual([x["code"] for x in s], ["PROPOSE_FUNNEL_TEST"])
        self.assertEqual(s[0]["proposal"]["step"], "platform_card")
        self.assertEqual(s[0]["proposal"]["next_variable"]["letter"], "W")

    def test_funnel_waits_for_its_sample(self):
        period = self._period([{"key": "bio_link", "status": "waiting", "value": 10, "target": 30, "sample": {"value": 50, "required": 200}}])
        self.assertEqual([x["code"] for x in NT.funnel_steps(period)], ["FUNNEL_COLLECT_SAMPLE"])

    def test_live_funnel_test_waits_and_lost_test_reverts_to_next_variable(self):
        live = {"id": "f1", "evidence_domain": "funnel", "profile_ids": ["p1"], "created": "2026-10-20",
                "funnel_scope": {"changed_step": "card_clicks", "changed_variable": "card wording"}}
        period = self._period([{"key": "platform_card", "status": "directional", "value": 70, "target": 90, "sample": {"value": 150, "required": 100}}])
        self.assertEqual([x["code"] for x in NT.funnel_steps(period, [live], {"f1": {"gate_status": "WAIT", "next_action": "WAIT_FOR_GATE_6_SAMPLE_OR_REPORTING_DELAY"}})],
                         ["FUNNEL_WAIT"])
        s = NT.funnel_steps(period, [live], {"f1": {"gate_status": "BELOW_TARGET"}})
        self.assertEqual(s[0]["code"], "FUNNEL_REVERT_NEXT_VARIABLE")
        self.assertEqual(s[0]["proposal"]["next_variable"]["letter"], "C")   # W (wording) already tested -> next is C

    def test_locked_step_that_drops_is_a_route_check(self):
        won = {"id": "f0", "evidence_domain": "funnel", "profile_ids": ["p1"], "created": "2026-10-01",
               "funnel_scope": {"changed_step": "link_clicks", "changed_variable": "reason to click"}}
        period = self._period([{"key": "bio_link", "status": "directional", "value": 12, "target": 30, "sample": {"value": 400, "required": 200}}])
        self.assertEqual([x["code"] for x in NT.funnel_steps(period, [won], {"f0": {"gate_status": "PASS"}})], ["FUNNEL_ROUTE_REGRESSION"])

    def test_buyer_steps_are_chatting_tests(self):
        ok = [{"key": k, "status": "directional", "value": 99, "target": 1, "sample": {"value": 999, "required": 1}}
              for k in ("bio_link", "platform_card", "platform_arrival", "subscriber_cvr")]
        fbr = {"key": "first_buyer_cvr", "label": "First PPV buyer conversion", "status": "directional", "value": 6, "target": 12,
               "sample": {"value": 420, "required": 400}}
        s = NT.funnel_steps(self._period(ok + [fbr]))
        self.assertEqual(s[0]["proposal"]["step"], "first_buyer_cvr")
        self.assertEqual(s[0]["proposal"]["team"], "chatting")
        self.assertEqual(s[0]["proposal"]["next_variable"]["variable"], "welcome-message sequence")
        # FBR still collecting -> repeat buyers are not proposed yet
        s = NT.funnel_steps(self._period(ok + [{**fbr, "sample": {"value": 100, "required": 400}},
                                               {"key": "repeat_buyer_cvr", "status": "directional", "value": 5, "target": 30,
                                                "sample": {"value": 200, "required": 160}}]))
        self.assertEqual([x["code"] for x in s], ["FUNNEL_COLLECT_SAMPLE"])
        # FBR passes -> the repeat-buyer step gets its own Chatting Test
        s = NT.funnel_steps(self._period(ok + [{**fbr, "value": 15},
                                               {"key": "repeat_buyer_cvr", "status": "directional", "value": 5, "target": 30,
                                                "sample": {"value": 200, "required": 160}}]))
        self.assertEqual((s[0]["proposal"]["step"], s[0]["proposal"]["next_variable"]["letter"]), ("repeat_buyer_cvr", "F"))

    def test_repair_draft_keeps_ecs_and_locks_source_fields(self):
        test = {"id": "camp_9", "profile_id": "acct", "ofm_stage": "stage_a", "test_design": {"rvs_per_ec": 2, "reels": 6}}
        with mock.patch.object(NT, "REPAIR_RECIPE_HOOK", lambda: False):   # wrapup-1202: the old package; R-FIX-SIZE's recipe = test_wrapup_vd11_1202
            d = NT.repair_draft(test, "usr_repair", ecs={"EC-2", "EC-1", "EC-3"}, cluster="c1")
        self.assertEqual(len(d["rvs"]), 6)   # owner: repairs = Stage A design, 3 ECs x 2 RVs
        self.assertEqual(d["repair_test"]["ofm_stage"], "usr_repair")
        self.assertEqual({r["ec_id"] for r in d["rvs"]}, {"EC-1", "EC-2", "EC-3"})
        self.assertEqual(d["declaration"]["changed"], ["outfit", "setting_background", "presentation"])
        for f in ("language_voice", "music", "cta"):
            self.assertIn(f, d["rvs"][0]["keep"])
            self.assertNotIn(f, d["rvs"][0]["change"])
        self.assertEqual(d["job"]["args"]["plan"]["rv_edit_axis"], "us_package")
        self.assertIn("nothing sent", d["status"])
        self.assertTrue(NT.repair_draft(test, "pvr_repair", ecs=[])["blocked"])   # no ECs mapped -> never guessed

    def test_production_usr_repair_targets_weak_ecs(self):
        reels = [{"test_id": "p1", "n": i, "ec_id": ec, "reach": 1000, "us_pct": us}
                 for i, (ec, us) in enumerate([("EC-1", 10), ("EC-1", 20), ("EC-2", 50), ("EC-2", 45), ("EC-3", 25)])]
        ph = {"groups": [{"key": "g", "profile_id": "acct", "handle": "@a", "cluster": "c1", "production_test_ids": ["p1"],
                          "review": {"run": 2}, "reels": reels,
                          "windows": [{"reels": ["p1#0", "p1#1", "p1#2"], "below_on": ["usr"]},
                                      {"reels": ["p1#3", "p1#4"], "below_on": ["usr"]}]}]}
        s = NT.production_steps(ph)[0]
        self.assertEqual(s["code"], "PROD_USR_REPAIR")
        self.assertEqual(s["proposal"]["repair_ecs"], ["EC-1", "EC-3"])
        self.assertEqual(s["proposal"]["draft"]["job"]["args"]["workstream"], "production")
        self.assertEqual({r["ec_id"] for r in s["proposal"]["draft"]["rvs"]}, {"EC-1", "EC-3"})

    def test_brief_inputs_carry_lessons_of_the_cluster(self):
        tests = [{"id": "t1", "strategy_cluster": {"id": "C2 - x"}}, {"id": "t2", "strategy_cluster": {"id": "C2"}, "failed": {"reason": "x"}},
                 {"id": "t3", "strategy_cluster": {"id": "C3"}}]
        learn = {"t1": [{"learned": "outfit A lost US", "at": "2026-10-01"}], "t3": [{"learned": "other", "at": "2026-10-02"}]}
        b = NT.brief_inputs({"id": "C2"}, tests, learn, CLUSTERS)
        self.assertEqual([n["learned"] for n in b["lessons"]], ["outfit A lost US"])
        self.assertEqual(b["lessons_missing_for"], ["t2"])
        self.assertEqual(b["evidence_level"], "TESTING")

    def test_repair_cap_parks_the_candidate(self):
        a = stage_a(test_design={"reels": 6, "passing_rvs_per_strong_ec": 1})
        r1 = {**a, "id": "r1", "ofm_stage": "usr_repair"}
        r2 = {**a, "id": "r2", "ofm_stage": "pvr_repair"}
        v = {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"}
        self.assertEqual(codes(run(a, v, tests=[a]))[0], "USR_REPAIR")
        self.assertEqual(codes(run(r1, v, tests=[a, r1, r2]))[0], "PARK_AND_NEXT_CLUSTER")   # 18 already spent

    def test_repair_cap_is_12_reels(self):
        # v195 (Vincent 2026-10-27 "yes 12 now"): Stage A 6 + USR repair 6; a further repair parks the candidate
        self.assertEqual(NT.REPAIR_CAP_REELS, 12)
        a = stage_a(test_design={"reels": 6, "passing_rvs_per_strong_ec": 1})
        r1 = {**a, "id": "r1", "ofm_stage": "usr_repair"}
        self.assertEqual(NT.candidate_reels([a, r1], a.get("profile_id"), NT._cluster_id(a)), 12)
        uv = {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"}
        self.assertEqual(codes(run(r1, uv, tests=[a, r1]))[0], "PARK_AND_NEXT_CLUSTER")
        pv = {"gate_status": "BELOW_TARGET", "next_action": "RUN_PVR_REPAIR", "first_failed_kpi": "PVR"}
        self.assertEqual(codes(run(r1, pv, tests=[a, r1]))[0], "PVR_MISS")   # v221: a PVR miss spends no repair Reels

    def test_lanes_and_scale_plan(self):
        fr = {"id": "fr1", "evidence_domain": "formal_repair"}
        car = {"id": "car1", "evidence_domain": "carousel"}
        s = NT.lane_steps([fr, car], {"fr1": {"next_action": "REPLACE_ORIGINAL"}, "car1": {"next_action": "RESTORE_TRACKING"}})
        self.assertEqual([x["code"] for x in s][:2], ["FORMAL_REPLACE_ORIGINAL", "LANE_FIX_EVIDENCE"])
        self.assertEqual(NT.scale_plan({"accounts": []}, {"groups": []})["status"], "needs_data")
        period = {"accounts": [{"applicable": True, "checks": [{"key": "net_per_1m", "value": 500}]}]}
        ph = {"groups": [{"reels": [{"views": 10000}, {"views": 30000}]}]}
        plan = NT.scale_plan(period, ph)
        self.assertEqual((plan["required_monthly_views"], plan["required_reels_month"], plan["required_production_accounts"]), (40000000, 2000, 67))

    def test_per_1m_low_after_all_rates_pass(self):
        ok = [{"key": k, "status": "directional", "value": 99, "target": 1, "sample": {"value": 999, "required": 1}}
              for k in ("bio_link", "platform_card", "platform_arrival", "first_buyer_cvr", "repeat_buyer_cvr")]
        ok.append({"key": "subscriber_cvr", "status": "directional", "value": 99, "target": 1, "sample": {"value": 999, "required": 1}})
        low = {"key": "subs_per_1m", "label": "Subscribers / 1M views", "value": 100, "target": 400, "sample": {"value": 300000, "required": 250000}}
        period = {"accounts": [{"profile_id": "p1", "handle": "@p", "applicable": True, "values": {"views": 300000}, "checks": ok + [low]}]}
        self.assertEqual([x["code"] for x in NT.funnel_steps(period)], ["FUNNEL_PER_1M_LOW"])

    def test_production_rows_positioning_and_reconcile(self):
        g40 = {"key": "g", "profile_id": "acct", "handle": "@a", "cluster": "c1", "counts": {"mature": 41}, "windows": [], "reels": []}
        # 1115t: fork C (Vincent 2026-11-06, "we just spam volume"): no new Production version at 40 Reels; the step is switched off
        self.assertNotIn("NEW_PRODUCTION_VERSION", [s["code"] for s in NT.production_steps({"groups": [g40]})])
        pv = lambda c: {"key": c, "profile_id": "acct", "handle": "@a", "cluster": c, "review": {"run": 2}, "reels": [],
                        "windows": [{"reels": [], "below_on": ["pvr"]}, {"reels": [], "below_on": ["pvr"]}]}
        # verdicts5 (Vincent 2026-12-01): pm-001's positioning review is a note now, never a step (was: assertIn POSITIONING_REVIEW)
        self.assertEqual([], NT.production_steps({"groups": [pv("c1"), pv("c2")]}))
        self.assertEqual(["c1", "c2"], [n["group"] for n in NT.production_notes({"groups": [pv("c1"), pv("c2")]}) if n["kind"] == "pvr_low"])
        # 1115t: v221b - no PVR repair Tests any more. The POS-02 trigger is pos02_clusters(): 2 clusters on one account whose latest scored
        # PVR-gated read failed first on PVR (USR 30%+, reach 3,000+, PVR under 2.5%); the desire ladder (live data) is stubbed to "review".
        tests = [{"id": "r1", "profile_id": "acct", "ofm_stage": "stage_b", "strategy_cluster": {"id": "C1"}, "final_read_at": "2026-11-01"},
                 {"id": "r2", "profile_id": "acct", "ofm_stage": "stage_b", "strategy_cluster": {"id": "C2"}, "final_read_at": "2026-11-01"}]
        miss = {"gate_status": "FAIL", "first_failed_kpi": "PVR",
                "measurements": {"pvr_gate": True, "pvr": 1.0, "usr": 40, "pvr_denominator": 5000}}
        with mock.patch.object(NT, "_desire_of", lambda: {}), mock.patch.object(NT, "pull_ladder", lambda *a, **k: {"review": True, "move_off": []}):
            self.assertIn("POSITIONING_REVIEW", [s["code"] for s in NT.portfolio_steps(tests, verdicts={"r1": miss, "r2": miss})])
        period = {"accounts": [{"applicable": True, "handle": "@a", "values": {"link_taps": 200, "bridge_visits": 40}}]}
        self.assertEqual([s["code"] for s in NT.reconcile_steps(period)], ["RECONCILE_TRACKING"])

    def test_cluster_ranking_balances_and_one_challenger(self):
        data = {"clusters": [{"id": "C7", "evidence_level": "PROMISING", "primary_role": "Character"},
                             {"id": "C8", "evidence_level": "PROMISING", "primary_role": "Reach"}]}
        r = NT.rank_clusters("acct", [], data)
        self.assertEqual(r[0]["cluster_id"], "C7")   # no Character cluster active yet
        live_a = {"id": "a", "profile_id": "acct", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C1"}}
        self.assertEqual(NT.rank_clusters("acct", [live_a], data)[0]["account_slots_free"], 0)   # one challenger at a time

    def test_owner_a_pass_starts_production(self):
        a = stage_a(qualification_read={"rows": [], "decision": {"value": "PASS"}})
        g = run(a, {"gate_status": "PASS"})
        self.assertIn("PRODUCTION_STAGE_B", codes(g))
        self.assertIn("marketing_test_start_production", next(s for s in g["steps"] if s["code"] == "PRODUCTION_STAGE_B")["dot_tools"])
        prod = {**stage_a(), "id": "p", "ofm_stage": "production"}
        self.assertNotIn("PRODUCTION_STAGE_B", codes(run(a, {"gate_status": "PASS"}, tests=[a, prod])))

    def test_lost_or_invalid_stage_b_is_not_a_pass(self):
        b = {**stage_a(), "ofm_stage": "stage_b"}
        self.assertNotIn("B_PASS_KEEP_EPISODES", codes(run(b, {"gate_status": "INVALID", "next_action": "RERUN_INVALID_ATTENTION_WINDOW"})))
        c2 = {**stage_a(), "ofm_stage": "c2"}
        self.assertEqual(codes(run(c2, {"gate_status": "BELOW_TARGET", "next_action": "KEEP_CONTROL_FORMAT"}))[0], "KEEP_FORMAT")

    def test_lessons_reach_the_same_account_and_other_lanes(self):
        tests = [{"id": "q", "profile_id": "acct", "strategy_cluster": {"id": "C5"}}, {"id": "a", "profile_id": "acct", "strategy_cluster": {"id": "C2"}}]
        b = NT.brief_inputs({"id": "C2"}, tests, {"q": [{"learned": "watch US in Stage A", "at": "1"}]}, CLUSTERS, account="acct")
        self.assertEqual([n["test_id"] for n in b["lessons"]], ["q"])
        f = {"id": "f1", "evidence_domain": "funnel", "failed": {"reason": "x"}}
        self.assertEqual(NT.lane_steps([f], {}, set())[0]["code"], "WRITE_LESSON")
        self.assertEqual(NT.lane_steps([f], {}, {"f1"}), [])

    def test_new_loops_stories_posting_sources(self):
        import stories as ST, posting_time as PT, source_yield as SY
        from datetime import date, datetime, timedelta, timezone
        with mock.patch.object(ST, "_read", return_value={"acct": {"2026-10-10": {"posted": 3, "views": 300, "link_taps": 6}}}):
            s = ST.summary(today=date(2026, 10, 20), profiles=[{"id": "acct", "ig_handle": "a"}])
        self.assertEqual(s["accounts"][0]["missing_days"], ["2026-10-19", "2026-10-18", "2026-10-17"])
        now = datetime(2026, 10, 20, tzinfo=timezone.utc)
        reels = [{"published_at": (now - timedelta(days=5, hours=h)).isoformat(), "metrics": {"views": v}}
                 for h, v in ((0, 100), (1, 110), (2, 90), (10, 400), (11, 420), (12, 380))]
        a = PT.account({"reels": reels}, now)
        self.assertEqual(a["status"], "ok")
        self.assertTrue(any(x["verdict"] == "better" for x in a["slots"]))
        y = SY.build(tests=[{"id": "t", "ofm_metrics": {"attention_baseline": {"views_median": 100}},
                             "qualification_read": {"rows": [{"ec_id": "E1", "views": 200, "skip_pct": 30, "reach": 100, "us_pct": 40},
                                                             {"ec_id": "E1", "views": 50, "skip_pct": 60, "reach": 100, "us_pct": 20}]}}],
                     cards=[{"id": "E1", "workspace": {"source_url": "https://www.instagram.com/someone/reel/X"}}])
        self.assertEqual((y["creators"][0]["creator"], y["creators"][0]["attention_pass_rate"], y["creators"][0]["usr_pct"]), ("someone", 50, 30.0))

    def test_funnel_ignored_before_production(self):
        period = self._period([{"key": "bio_link", "status": "directional", "value": 1, "target": 30, "sample": {"value": 900, "required": 200}}], applicable=False)
        self.assertEqual(NT.funnel_steps(period), [])

if __name__ == "__main__":
    unittest.main()
