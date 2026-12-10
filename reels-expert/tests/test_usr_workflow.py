import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from core import usr_workflow as U, usr_worker as W, funnels as F
from core import reel_workspace as RW, iterative_ofm as OFM, sync as SYNC


NOW = datetime(2030, 1, 4, 12, tzinfo=timezone.utc)


def campaign(profile="account-a", test="test-a", count=9):
    return {"id": test, "profile_id": profile, "test_version": 1,
            "ofm_stage": "account_qualification", "evidence_domain": "reel",
            "qualification_rules_version": U.QUALIFICATION_RULES,
            "measurement_policy": {"schema_version": U.POLICY, "min_age_hours": 72, "max_age_hours": 73},
            "test_timezone": "Asia/Bangkok", "target_reel_count": 9,
            "qualification_window": {"day1": "2030-01-01", "deadline": "2030-01-05", "phase": "v1"},
            "variants": [{"version": "V1", "reels": [f"https://www.instagram.com/reel/{test}-{i}" for i in range(count)]}],
            "ofm_validation": {"tracking_valid": True, "account_healthy": True, "fixed_conditions_valid": True}}


def lineage(camp, age=72.5):
    return [{"test_id": camp["id"], "test_version": camp["test_version"], "profile_id": camp["profile_id"],
             "reel_url": url, "published_at": U.stamp(NOW - timedelta(hours=age)),
             "creative_revision": 1, "creative_digest": "frozen-creative",
             "execution_concept_id": f"EC{i//3}", "reel_variant_id": f"RV{i}",
             "position_id": "POS1", "brand_core_id": "BC1", "strategy_cluster_id": "C5", "format_id": "talking_head",
             "delivery_mode": "normal_reel", "paid": False}
            for i, url in enumerate(camp["variants"][0]["reels"])]


def measurement(at=NOW, reach=500, pct=45, **extra):
    return {"captured_at": U.stamp(at), "status": "COMPLETE", "scope": "per_reel",
            "audience_basis": "accounts_reached", "accounts_reached": reach, "organic_us_pct": pct, **extra}


class UsrTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for module in (U, F.U):
            p = patch.object(module, "STORE", root / "usr_workflow.json")
            p.start(); self.addCleanup(p.stop)
        for module, key, name in [(F.S, "CAMPAIGNS", "campaigns.json"), (RW.S, "CAMPAIGNS", "campaigns.json"),
                                  (RW, "CARDS", "episode_cards.json"), (RW, "LOCK", ".cards.lock")]:
            p = patch.object(module, key, root / name); p.start(); self.addCleanup(p.stop)

        # 1115t: create/upsert_campaign now run fresh_accounts.require_campaign_ready; these tests are about USR, not account setup,
        # so the fixture accounts count as ready (the readiness rule has its own tests)
        p = patch.object(F.FA, "require_campaign_ready", lambda camp: None)
        p.start(); self.addCleanup(p.stop)

    def jobs(self, camp=None):
        camp = camp or campaign()
        return U.prepare_jobs(camp, lineage(camp))

    def test_shared_draft_is_unbound_and_versioned(self):
        p = U.save_package({"thesis": "Reach US adults", "ec_assignments": {"EC1": {"background": "home"}, "EC2": {"background": "car"}}})
        self.assertEqual([], U.read()["bindings"])
        with self.assertRaises(U.Conflict):
            U.save_package({"thesis": "stale"}, package_id=p["id"], expected_revision=0)
        q = U.save_package({"thesis": "US adults V2"}, package_id=p["id"], expected_revision=1, new_version=True)
        self.assertEqual(2, q["version"])
        self.assertEqual("Reach US adults", U.package({"id": p["id"], "version": 1})["spec"]["thesis"])

    def test_freezes_recipe_and_separates_qa_from_approval(self):
        p = U.save_package({"thesis": "US thesis"}); ref = {"id": p["id"], "version": 1}
        card = RW.save_card({"id": "EC-USR", "usr_package": ref, "dna": {"payoff": "stay"},
                             "variants": [{"id": "RV1"}], "workspace": {"production": {"outfit": "O1", "background": "BG1"}}})
        creative = RW.creative_digest(card)
        out = RW.attach_output(card["id"], "RV1", output="/api/reel-workspace/media/" + "a"*32 + ".mp4",
                               qa_status="needs_review", expected_revision=1)
        self.assertEqual(creative, RW.creative_digest(out))
        produced = U.read()["produced"][0]
        self.assertEqual("BG1", produced["recipe"]["production"]["background"])
        with self.assertRaises(U.Conflict):
            U.save_package({"thesis": "overwrite"}, package_id=p["id"], expected_revision=1)
        RW.attach_output(card["id"], "RV1", output=out["variants"][0]["output"], qa_status="passed", expected_revision=2)
        self.assertEqual(1, len(U.read()["produced"]))
        self.assertEqual(2, len(U.read()["observations"]))

    def test_real_test_binding_immutable_and_independent_accounts(self):
        p = U.save_package({"thesis": "shared"}); ref = {"id": p["id"], "version": 1}
        for i in range(5):
            c = campaign(f"account-{i}", f"test-{i}")
            F.S.upsert_campaign(c)   # 1115t: bind_test revalidates against the stored Test, so it must exist in the store
            U.bind_test(c, ref)
        self.assertEqual(5, len(U.read()["bindings"]))
        bad = campaign(); bad["profile_id"] = None
        with self.assertRaises(ValueError): U.bind_test(bad, ref)
        c = campaign("account-0", "test-0"); c["profile_id"] = "other"
        with self.assertRaises(U.Conflict): U.bind_test(c, ref)

    def test_read_boundaries_early_inside_late(self):
        for age, expected in [(71.99, False), (72, True), (72.5, True), (73, True), (73.01, False)]:
            with self.subTest(age=age):
                c = campaign(test=f"age-{age}", count=1)
                job = U.prepare_jobs(c, lineage(c, age))[0]
                s = U.snapshot(job["id"], measurement())
                self.assertEqual(expected, s["eligible"])
                self.assertAlmostEqual(age, s["age_hours"])

    def test_missing_geography_and_reach_are_unknown(self):
        for override in [{"organic_us_pct": None}, {"accounts_reached": None}, {"status": "US_NOT_LISTED"},
                         {"audience_basis": "followers"}, {"organic_us_pct": float("inf")}, {"accounts_reached": True}]:
            c = campaign(test="bad-" + str(len(U.read()["jobs"])), count=1)
            j = self.jobs(c)[0]
            m = measurement(**override)
            # Non-finite numbers are rejected before any malformed JSON is committed.
            if override.get("organic_us_pct") == float("inf"):
                with self.assertRaises(ValueError): U.snapshot(j["id"], m)
            else:
                self.assertFalse(U.snapshot(j["id"], m)["eligible"])

    def test_weighted_usr_and_manual_completion_cannot_pass(self):
        c = campaign(); c["ofm_sample"] = {"reels": 99, "combined_reach": 9000, "sample_complete": True, "equal_age_complete": True}
        c["ofm_metrics"] = {"usr": 100, "usr_numerator": 9000, "usr_denominator": 9000}
        self.assertFalse(U.evidence(c)["sample"]["sample_complete"])
        jobs = self.jobs(c)
        for i,j in enumerate(jobs):
            U.snapshot(j["id"], measurement(reach=1000 if i==0 else 250, pct=80 if i==0 else 20))
        e = U.evidence(c)
        self.assertEqual(3000, e["sample"]["combined_reach"])
        self.assertEqual(40, e["metrics"]["usr"])
        p = F.iterative_campaign_payload(c)
        self.assertEqual(40, p["metrics"]["usr"])
        self.assertTrue(p["sample"]["sample_complete"])
        self.assertEqual("PASS", OFM.evaluate(p)["gate_status"])

    def test_snapshot_refresh_dedup_and_store_restart(self):
        j = self.jobs()[0]
        first = U.snapshot(j["id"], measurement())
        second = U.snapshot(j["id"], measurement(at=NOW+timedelta(days=2), pct=90))
        self.assertEqual(first, second)
        self.assertEqual(1, len(U.read()["snapshots"]))
        self.assertEqual(9, len(self.jobs()))
        self.assertEqual(9, len(U.read()["jobs"]))
        self.assertNotIn(j["id"], {job["id"] for job in U.due_jobs(NOW)})

    def test_login_pause_resume_retry_limit_and_expiry(self):
        c = campaign(count=2); jobs = self.jobs(c)
        U.snapshot(jobs[0]["id"], measurement(status="LOGIN_REQUIRED"))
        self.assertEqual([], U.due_jobs(NOW))
        U.resume(c["profile_id"])
        self.assertEqual(1, len(U.due_jobs(NOW)))
        U.snapshot(jobs[0]["id"], measurement(at=NOW+timedelta(minutes=1), status="COUNTRY_NOT_AVAILABLE"))
        U.snapshot(jobs[0]["id"], measurement(at=NOW+timedelta(minutes=2), status="COUNTRY_NOT_AVAILABLE"))
        self.assertEqual("failed", U.read()["jobs"][0]["status"])
        self.assertEqual([], U.due_jobs(NOW+timedelta(hours=2)))
        self.assertEqual("expired", U.read()["jobs"][1]["status"])

    def test_only_one_account_version_scores_and_missing_jobs_block(self):
        c = campaign(); a = self.jobs(c)
        other = campaign("account-b", "test-b"); b=self.jobs(other)
        for j in a: U.snapshot(j["id"], measurement(pct=30))
        for j in b: U.snapshot(j["id"], measurement(pct=80))
        self.assertEqual(30, U.evidence(c)["metrics"]["usr"])
        self.assertEqual(80, U.evidence(other)["metrics"]["usr"])
        c["variants"][0]["reels"].append("https://www.instagram.com/reel/unlinked")
        self.assertFalse(U.evidence(c)["sample"]["sample_complete"])
        self.assertIn("missing_job:https://www.instagram.com/reel/unlinked", U.evidence(c)["missing"])

    def test_paid_or_unverified_normal_delivery_does_not_score(self):
        for paid, mode in [(True,"normal_reel"),(None,"normal_reel"),(False,"trial_reel")]:
            c=campaign(test=f"delivery-{paid}-{mode}",count=1); rows=lineage(c)
            rows[0].update(paid=paid,delivery_mode=mode)
            job=U.prepare_jobs(c,rows)[0]
            self.assertFalse(U.snapshot(job["id"],measurement())["eligible"])

    def test_deadline_and_v2_feasibility(self):
        c = campaign()
        self.assertEqual("2030-01-05T17:00:00+00:00", U.stamp(U.deadline(c)))
        self.assertTrue(U.v2_availability(c, datetime(2030,1,2,tzinfo=timezone.utc))["available"])
        # Owner 2026-10-19: a V2 has its own clock (72 h after its own last Reel), not the end of V1's window.
        self.assertTrue(U.v2_availability(c, NOW)["available"])
        c["test_version"]=2
        self.assertFalse(U.v2_availability(c,datetime(2030,1,2,tzinfo=timezone.utc))["available"])
        job=self.jobs(c)[0]
        self.assertFalse(U.snapshot(job["id"],measurement(at=U.deadline(c)))["eligible"])

    def test_new_tests_start_clock_on_first_publication(self):
        c=F.create_campaign({"name":"Qualification","profile_id":"account-a"})
        self.assertIsNone(c["qualification_window"]["day1"])
        self.assertEqual(U.QUALIFICATION_RULES,c["qualification_rules_version"])
        c["variants"]=[{"version":"V1","reels":campaign(count=1)["variants"][0]["reels"]}]
        rows=lineage(c); rows[0]["published_at"]="2030-01-01T23:30:00+00:00"
        c=F.activate_qualification_clock(c,rows)
        self.assertEqual("2030-01-02",c["qualification_window"]["day1"])
        self.assertEqual("2030-01-05",c["qualification_window"]["deadline"])   # 1115t: last Reel day + 3 (owner 2026-10-20)
        with self.assertRaises(ValueError): F.update_campaign(c["id"],{"qualification_window":{"day1":"2030-01-03"}})

    def test_current_v2_requires_nine_and_legacy_policy_remains_readable(self):
        p={"stage":"account_qualification","qualification_rules_version":U.QUALIFICATION_RULES,
           "qualification_window":{"day1":"2030-01-01","deadline":"2030-01-05","phase":"v2","matched_retest":True},
           "validation":campaign()["ofm_validation"],
           "sample":{"reels":3,"combined_reach":3000,"sample_complete":True,"equal_age_complete":True},
           "metrics":{"usr_numerator":1500,"usr_denominator":3000}}
        result=OFM.evaluate(p); self.assertEqual("WAIT",result["gate_status"]);self.assertEqual(9,result["required"]["reels"])
        p.pop("qualification_rules_version");p["qualification_window"]["deadline"]="2030-01-07"
        self.assertEqual("PASS",OFM.evaluate(p)["gate_status"])

    def test_worker_uses_persistent_due_jobs_without_live_calls(self):
        jobs=self.jobs(campaign(count=1)); calls=[]
        results=W.tick(lambda job: (calls.append(job["id"]) or measurement()),NOW)
        self.assertEqual(1,len(results));self.assertEqual([jobs[0]["id"]],calls)
        self.assertEqual([],W.tick(lambda _: self.fail("duplicate collection"),NOW))

    def test_login_pause_stops_remaining_account_jobs_in_same_tick(self):
        self.jobs(campaign(count=3)); self.jobs(campaign("account-b", "test-b", count=1))
        calls=[]
        def collector(job):
            calls.append(job["profile_id"])
            return measurement(status="LOGIN_REQUIRED" if job["profile_id"]=="account-a" else "COMPLETE")
        results=W.tick(collector,NOW)
        self.assertEqual(["account-a","account-b"],calls)
        self.assertEqual(2,len(results))
        self.assertIn("account-a",U.read()["paused"])

    def test_comparison_no_causal_claim_and_stale_sync_cannot_overwrite(self):
        a=U.save_package({"thesis":"US","families":{"language":"L1"}})
        b=U.save_package({"thesis":"US","families":{"language":"L2"}},package_id=a["id"],expected_revision=1,new_version=True)
        result=U.comparison({"id":a["id"],"version":1},{"id":b["id"],"version":2})
        self.assertEqual("families.language",result["changes"][0]["field"])
        self.assertIsNone(result["causal_conclusion"])
        remote=U.read()
        self.assertEqual(remote,SYNC._merge_json("state/usr_workflow.json",remote,{"packages":[]}))
        self.assertIn("state/usr_workflow.json",SYNC._push_exclude())


if __name__ == "__main__":
    unittest.main()
