"""Production-boundary, attribution and cache contracts; synthetic sources only."""
import copy
import json
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import funnel_period as FP
import business_view as BV
import funnels as F

NOW = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)


def profile(pid="one", **kw):
    return {"id": pid, "ig_handle": pid, "zernio_account_id": "z-" + pid, "stacked_link_match": ["IG " + pid], **kw}


def production(pid="one", **kw):
    return {"id": "prod-" + pid, "profile_id": pid, "ofm_stage": "production", "protected_production": True,
            "production_source_test_id": "passed-a-" + pid, "strategy_cluster": "C5", "format": "Talking head",
            "created": "2026-10-12T12:00:00Z", "qualification_read": {"rows": [
                {"post_id": "reel-" + pid, "published_at": "2026-10-13T10:00:00Z", "views": 10000, "reach": 5000, "profile_visits": 150}]}, **kw}


def sources(profiles=None, campaigns=None, **over):
    calls = []
    src = {"profiles": profiles if profiles is not None else [profile()],
           "campaigns": campaigns if campaigns is not None else [production()],
           "trial_ids": set(), "evaluate": lambda c: c.get("decision", c),
           "link_taps": lambda acct, a, b: calls.append(("taps", acct, a, b)) or 40,
           "bridge": lambda pid, a, b: calls.append(("bridge", pid, a, b)) or {"visits": 100, "clicks": 90},
           "chat": lambda a, b: calls.append(("chat", a, b)) or {"links": [
               {"name": "IG one", "code": "one", "uniqueVisitors": 80, "subscriptions": 10, "firstBuyers": 2, "netUnitAmount": 2500}]}}
    src.update(over)
    return src, calls


def not_counted(t, acc):
    """Pre-Production (owner 2026-10-16): provider reads may feed the greyed preview, but nothing is counted or scored."""
    t.assertFalse(acc["applicable"])
    t.assertTrue(all(st["value"] is None and not st["applicable"] for st in acc["steps"]))
    t.assertTrue(all(c["status"] == "not_applicable" for c in acc["checks"]))
    t.assertTrue(all(c["status"] == "not_applicable" for c in acc["preview"]["checks"]))
    t.assertTrue(all(not st["applicable"] for st in acc["preview"]["steps"]))


def by(items, key):
    return next(x for x in items if x["key"] == key)


class Periods(unittest.TestCase):
    def test_dates_inclusive_and_all_has_no_invented_historical_start(self):
        t = NOW.date()
        self.assertEqual(("2026-10-10", "2026-10-16", 7), tuple(FP.period("7", today=t)[k] for k in ("from", "to", "days")))
        self.assertEqual("2026-09-17", FP.period("30", today=t)["from"])
        self.assertIsNone(FP.period("all", today=t)["from"])
        for bad in (("2026-10-05", "2026-10-01"), ("2026-10-01", "2026-10-30"), ("2026-02-30", "2026-03-01"),
                    ("20261001", "20261002"), ("2025-01-01", "2026-10-01")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                FP.period("custom", *bad, today=t)


class ProductionBoundary(unittest.TestCase):
    def test_setup_failed_and_inactive_production_accounts_have_no_funnel_or_provider_reads(self):
        ps = [profile("setup"), profile("failed"), profile("paused")]
        cs = [{"id": "failed-q", "profile_id": "failed", "ofm_stage": "account_qualification", "failed": {"reason": "Stopped"}},
              production("paused", active=False)]
        src, calls = sources(ps, cs)
        result = FP.build("30", sources=src, now=NOW)
        self.assertEqual([], result["accounts"])
        self.assertEqual(0, result["summary"]["accounts"])
        self.assertEqual([], calls)

    def test_only_qualification_and_later_stages_appear_without_counting_preproduction(self):
        ps = [profile("setup"), profile("qual"), profile("healthy"), profile("a"), profile("failed")]
        cs = [{"id": "q1", "profile_id": "qual", "ofm_stage": "account_qualification"},
              {"id": "q2", "profile_id": "healthy", "ofm_stage": "account_qualification", "decision": {"gate_status": "PASS"}},
              {"id": "a1", "profile_id": "a", "ofm_stage": "stage_a"},
              {"id": "f1", "profile_id": "failed", "ofm_stage": "account_qualification", "failed": {"reason": "Too low"}}]
        src, calls = sources(ps, cs)
        before = copy.deepcopy(cs)
        result = FP.build("7", sources=src, now=NOW)
        for acc in result["accounts"]:
            not_counted(self, acc)
        self.assertEqual(["qualifying", "qualified", "stage_a"], [a["stage"]["key"] for a in result["accounts"]])
        self.assertEqual(3, result["summary"]["accounts"])
        self.assertFalse(any(c[0] in {"taps", "bridge"} and c[1] in {"setup", "failed", "z-setup", "z-failed"} for c in calls))
        self.assertEqual(0, result["summary"]["production"])
        self.assertIsNone(result["total"]["values"]["views"])
        self.assertTrue(all(c["status"] == "not_applicable" for a in result["accounts"] for c in a["checks"]))
        self.assertEqual(before, cs)

    def test_role_stage_b_and_unprotected_label_do_not_start_funnel(self):
        for c in (production(protected_production=False), production(ofm_stage="stage_b"), production(production_source_test_id=None),
                  production(format=None), production(evidence_domain="carousel")):
            src, calls = sources([profile(account_role="production")], [c])
            result = FP.build(sources=src, now=NOW)
            self.assertEqual(0, result["summary"]["production"])
            if result["accounts"]:
                not_counted(self, result["accounts"][0])
            else:
                self.assertEqual(0, result["summary"]["accounts"])

    def test_stage_a_pass_still_needs_the_linked_production_record(self):
        src, calls = sources(campaigns=[{"profile_id": "one", "ofm_stage": "stage_a", "evidence_result": "A_PASS"}])
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual("production_setup", a["stage"]["key"])
        not_counted(self, a)

    def test_period_before_production_does_not_query_or_backfill(self):
        src, calls = sources()
        a = FP.build("custom", "2026-10-01", "2026-10-05", sources=src, now=NOW)["accounts"][0]
        self.assertEqual("outside_period", a["production"]["state"])
        not_counted(self, a)
        self.assertEqual(0, a["preview"]["posts"])  # the Production Reel is outside this period
        self.assertIsNone(by(a["steps"], "views")["value"])

    def test_intraday_promotion_excludes_earlier_hours_and_day_based_events(self):
        c = production()
        c["qualification_read"]["rows"] += [
            {"post_id": "before", "published_at": "2026-10-12T10:00:00Z", "views": 999999},
            {"post_id": "after", "published_at": "2026-10-12T13:00:00Z", "views": 123}]
        src, calls = sources(campaigns=[c])
        a = FP.build("all", sources=src, now=NOW)["accounts"][0]
        self.assertEqual(10123, a["values"]["views"])
        self.assertEqual("2026-10-12", a["production"]["from"])
        self.assertEqual("2026-10-13", a["production"]["activity_from"])
        self.assertTrue(all(call[-2:] == ("2026-10-13", "2026-10-16") for call in calls))

    def test_today_promotion_has_content_but_no_false_zero_day_activity(self):
        src, calls = sources(campaigns=[production(created="2026-10-16T10:00:00Z")])
        a = FP.build("7", sources=src, now=NOW)["accounts"][0]
        self.assertEqual([], calls)
        self.assertIsNone(by(a["steps"], "bridge_visits")["value"])

    def test_missing_start_is_withheld_not_filled_from_first_test_or_role(self):
        src, calls = sources(campaigns=[production(created=None)])
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual("start_missing", a["production"]["state"])
        not_counted(self, a)

    def test_legacy_server_time_is_converted_before_comparing_utc_provider_events(self):
        c = production(created="2026-10-12T12:00:00")
        c["qualification_read"]["rows"] = [{"post_id": "after", "published_at": "2026-10-12T11:00:00Z", "views": 123}]
        src, _ = sources(campaigns=[c], record_timezone=timezone(timedelta(hours=2)))
        a = FP.build("all", sources=src, now=NOW)["accounts"][0]
        self.assertEqual("2026-10-12T10:00:00+00:00", a["production"]["started_at"])
        self.assertEqual(123, a["values"]["views"])

    def test_production_versions_pool_without_reset_or_duplicate_reels(self):
        old = production(archived=True)
        new = production(id="prod-v2", created="2026-10-15T00:00:00Z")
        src, _ = sources(campaigns=[old, new])
        a = FP.build("all", sources=src, now=NOW)["accounts"][0]
        self.assertEqual("2026-10-12T12:00:00+00:00", a["production"]["started_at"])
        self.assertEqual(10000, a["values"]["views"])
        self.assertEqual(1, a["posts"])

    def test_formal_tests_trials_boosts_removed_and_pre_production_rows_stay_out(self):
        c = production()
        c["qualification_read"]["rows"] += [
            {"post_id": "trial", "published_at": "2026-10-13T10:00:00Z", "views": 99999},
            {"post_id": "boost", "published_at": "2026-10-13T10:00:00Z", "views": 99999, "boosted": True},
            {"post_id": "removed", "published_at": "2026-10-13T10:00:00Z", "views": 99999, "status": "removed"}]
        src, _ = sources(campaigns=[c, production(id="b-test", ofm_stage="stage_b")], trial_ids={"trial"})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual((10000, 1), (a["values"]["views"], a["posts"]))

    def test_mixed_stage_total_only_counts_production(self):
        src, _ = sources([profile(), profile("tester")], [production(), {"profile_id": "tester", "ofm_stage": "stage_a"}])
        r = FP.build(sources=src, now=NOW)
        self.assertEqual((2, 1, 1), (r["summary"]["accounts"], r["summary"]["production"], r["summary"]["pre_production"]))
        self.assertEqual(10000, r["total"]["values"]["views"])
        self.assertEqual(1, r["total"]["coverage"]["views"]["eligible"])


class Evidence(unittest.TestCase):
    def test_missing_is_not_zero_and_no_rate_skips_a_gap(self):
        c = production()
        c["qualification_read"]["rows"][0]["profile_visits"] = None
        src, _ = sources(campaigns=[c])
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertIsNone(by(a["steps"], "profile_visits")["value"])
        self.assertIsNone(by(a["steps"], "link_taps")["rate"])
        self.assertEqual("unscored", by(a["checks"], "bio_link")["status"])
        self.assertIsNone(by(a["steps"], "first_buyers")["rate"])

    def test_large_activity_never_awards_buyer_or_subscriber_pass(self):
        src, _ = sources()
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertTrue(all(c["status"] not in {"pass", "below_target"} for c in a["checks"]))
        self.assertIsNone(by(a["checks"], "first_buyer_cvr")["value"])
        self.assertIsNone(by(a["checks"], "net_per_1m")["value"])

    def test_repeat_buyers_from_chatting_matured_cohort_only(self):
        # Owner 2026-10-19: repeat buyers come from the Chatting API; the rate counts only first buyers whose 14 days passed.
        src, _ = sources(chat=lambda *_: {"links": [
            {"name": "IG one", "code": "one", "uniqueVisitors": 800, "subscriptions": 100, "firstBuyers": 250,
             "repeatBuyers": 90, "firstBuyersMatured14d": 200, "repeatBuyersMatured14d": 70, "netUnitAmount": 2500}]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual(90, by(a["steps"], "repeat_buyers")["value"])
        rbr = by(a["checks"], "repeat_buyer_cvr")
        self.assertEqual(35.0, rbr["value"])
        self.assertEqual({"value": 200, "required": 160}, rbr["sample"])
        self.assertNotIn(rbr["status"], {"pass", "below_target"})
        self.assertIsNone(by(a["checks"], "first_buyer_cvr")["value"])   # FBR stays cohort-only

    def test_first_ppv_buyers_from_chatting_matured_cohort(self):
        # Owner 2026-10-19: FBR = first PPV within 7 days among new subscribers whose 7 days have passed (Chatting API).
        link = {"name": "IG one", "code": "one", "uniqueVisitors": 900, "subscriptions": 500, "newSubscribersTx": 480,
                "subscribersMatured7d": 420, "firstPpvBuyersMatured7d": 63, "firstBuyers": 70}
        src, _ = sources(chat=lambda *_: {"links": [link]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        fbr = by(a["checks"], "first_buyer_cvr")
        self.assertEqual(15.0, fbr["value"])
        self.assertEqual({"value": 420, "required": 400}, fbr["sample"])
        self.assertNotIn(fbr["status"], {"pass", "below_target"})
        # free subscriptions without a transaction: the cohort is incomplete, so FBR is withheld
        src, _ = sources(chat=lambda *_: {"links": [{**link, "newSubscribersTx": 100}]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertIsNone(by(a["checks"], "first_buyer_cvr")["value"])

    def test_partial_total_discloses_missing_accounts_and_has_no_conversion(self):
        src, _ = sources([profile(), profile("two")], [production(), production("two")],
                         bridge=lambda pid, a, b: {"visits": 100, "clicks": 90} if pid == "one" else None)
        r = FP.build(sources=src, now=NOW)
        st = by(r["total"]["steps"], "bridge_clicks")
        self.assertEqual(90, st["value"])
        self.assertTrue(st["partial"])
        self.assertEqual({"known": 1, "eligible": 2, "unit": "accounts"}, st["coverage"])
        self.assertIsNone(st["rate"])
        self.assertEqual("by_account", by(r["total"]["checks"], "platform_card")["status"])

    def test_provider_failure_null_fields_and_shared_mapping_not_double_credited(self):
        def boom(*_):
            raise RuntimeError("private provider diagnostic must not be exposed")
        src, _ = sources(link_taps=boom, chat=boom)
        r = FP.build(sources=src, now=NOW)
        self.assertIsNone(r["accounts"][0]["values"].get("subscribers"))
        self.assertNotIn("private provider", json.dumps(r))
        src, _ = sources([profile(), profile("two", stacked_link_match=["IG one"])], [production(), production("two")])
        r = FP.build(sources=src, now=NOW)
        self.assertIsNone(r["total"]["values"]["subscribers"])

    def test_missing_metric_is_not_zero_and_truncated_buyers_are_withheld(self):
        src, _ = sources(chat=lambda *_: {"transactionsCapped": True, "links": [
            {"name": "IG one", "uniqueVisitors": None, "subscriptions": 0, "firstBuyers": 9}]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertIsNone(a["values"].get("stacked_visitors"))
        self.assertEqual(0, a["values"]["subscribers"])
        self.assertIsNone(a["values"].get("first_buyers"))
        self.assertIsNone(a["values"].get("net"))

    def test_saved_cohort_verdict_used_without_pooling_across_accounts(self):
        cs = [production(), {"id": "cohort-test", "profile_ids": ["one"], "evidence_domain": "funnel",
                             "created": "2026-10-14T00:00:00Z", "start": "2026-10-14", "decision": {"gate": 7, "accounts": [
                                 {"profile_id": "one", "status": "WAIT", "cvr": 20, "subscribers_per_million": 600,
                                  "primary_window_id": "still-open", "yield_validation": {"status": "WAIT"}}]}}]
        src, _ = sources(campaigns=cs)
        r = FP.build(sources=src, now=NOW)
        check = by(r["accounts"][0]["checks"], "subscriber_cvr")
        self.assertEqual((20, "wait", "cohort-test"), (check["value"], check["status"], check["source_test_id"]))
        self.assertEqual("by_account", by(r["total"]["checks"], "subscriber_cvr")["status"])

    def test_completed_production_window_can_advance_current_step(self):
        src, _ = sources(production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [
            {"kpis": {"pvr": {"verdict": "within", "value": 3}, "usr": {"verdict": "within", "value": 36, "target": 30},
                      "attention": {"verdict": "within", "views_ratio": 1.3, "reach_ratio": .8, "kpi": "either", "min_ratio": 1}}}]}]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual("pass", by(a["checks"], "pvr")["status"])
        self.assertEqual("Bio-link conversion", a["current_step"])

    def test_content_checks_reuse_policy_and_completed_window_instead_of_activity(self):
        src, _ = sources(production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [
            {"kpis": {"usr": {"verdict": "within", "value": 36, "target": 35},
                      "attention": {"verdict": "within", "views_ratio": .8, "reach_ratio": 1.4, "kpi": "either", "min_ratio": 1.2}}}]}]})
        checks = FP.build(sources=src, now=NOW)["accounts"][0]["checks"]
        self.assertEqual((1.4, 1.2, "pass"), tuple(by(checks, "attention")[k] for k in ("value", "target", "status")))
        self.assertEqual((36, 35, "pass"), tuple(by(checks, "usr")[k] for k in ("value", "target", "status")))

    def test_content_missing_or_immature_reading_cannot_get_a_verdict(self):
        for kpis in ({}, {"attention": {"verdict": "within", "min_ratio": 1}, "usr": {"verdict": "below", "value": None}}):
            with self.subTest(kpis=kpis):
                src, _ = sources(production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [{"kpis": kpis}]}]})
                checks = FP.build(sources=src, now=NOW)["accounts"][0]["checks"]
                for key in ("attention", "usr"):
                    self.assertIsNone(by(checks, key)["value"])
                    self.assertNotIn(by(checks, key)["status"], ("pass", "below_target"))

    def test_content_check_does_not_hide_a_weak_cluster_with_a_strong_average(self):
        groups = [{"profile_id": "one", "protected": True, "windows": [{"kpis": {
            "usr": {"verdict": verdict, "value": value, "target": 30}}}]} for value, verdict in [(60, "within"), (20, "below")]]
        src, _ = sources(production_health={"groups": groups})
        check = by(FP.build(sources=src, now=NOW)["accounts"][0]["checks"], "usr")
        self.assertEqual((20, "below_target"), (check["value"], check["status"]))

    def test_content_checks_never_apply_to_pre_production_accounts(self):
        src, _ = sources(campaigns=[{"id": "q", "profile_id": "one", "ofm_stage": "account_qualification"}], production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [
            {"kpis": {"usr": {"verdict": "below", "value": 10}}}]}]})
        checks = FP.build(sources=src, now=NOW)["accounts"][0]["checks"]
        self.assertTrue(all(c["status"] == "not_applicable" for c in checks))

    def test_weakest_content_read_keeps_its_own_saved_target(self):
        groups = [{"profile_id": "one", "protected": True, "windows": [{"kpis": {
            "usr": {"verdict": verdict, "value": value, "target": target}}}]} for value, target, verdict in
                  [(35, 30, "within"), (40, 50, "below")]]
        src, _ = sources(production_health={"groups": groups})
        check = by(FP.build(sources=src, now=NOW)["accounts"][0]["checks"], "usr")
        self.assertEqual((40, 50, "below_target"), (check["value"], check["target"], check["status"]))

    def test_policy_without_attention_verdict_does_not_block_the_next_gate(self):
        src, _ = sources(production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [
            {"kpis": {"attention": {"verdict": "n/a"}, "usr": {"verdict": "within", "value": 35},
                      "pvr": {"verdict": "within", "value": 3}}}]}]})
        self.assertEqual("Bio-link conversion", FP.build(sources=src, now=NOW)["accounts"][0]["current_step"])

    def test_test_creation_after_production_cannot_validate_a_pre_production_cohort(self):
        cohort = {"id": "later-test", "profile_id": "one", "evidence_domain": "funnel", "start": "2026-10-01",
                  "created": "2026-10-15T00:00:00Z", "decision": {"gate": 7, "accounts": [
                      {"profile_id": "one", "status": "PASS", "cvr": 20, "subscribers_per_million": 600}]}}
        src, _ = sources(campaigns=[production(), cohort])
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertIsNone(by(a["checks"], "subscriber_cvr")["source_test_id"])

    def test_pvr_value_and_verdict_use_the_same_frozen_production_window(self):
        src, _ = sources(production_health={"groups": [{"profile_id": "one", "protected": True, "windows": [
            {"kpis": {"pvr": {"verdict": "below", "value": 2, "numerator": 200, "denominator": 10000}}}]}]})
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual(3, by(a["steps"], "profile_visits")["rate"])
        self.assertEqual((2, "below_target"), tuple(by(a["checks"], "pvr")[k] for k in ("value", "status")))

    def test_real_gate7_evaluator_keeps_initial_pass_distinct_from_yield_confirmation(self):
        c = {"id": "gate7-version", "profile_id": "one", "evidence_domain": "funnel", "created": "2026-10-14T00:00:00Z",
             "start": "2026-10-14", "funnel_scope": {"changed_step": "subs", "changed_variable": "banner", "destination_id": "demo"},
             "ofm_validation": {"tracking_valid": True, "fixed_conditions_valid": True},
             "funnel_evidence_by_account": {"one": {"primary_window_id": "window-1", "acquisition_windows": [
                 {"id": "window-1", "version_id": "gate7-version", "start_at": "2026-10-14T00:00:00Z",
                  "end_at": "2026-10-15T00:00:00Z", "read_window_complete": True, "attribution_valid": True,
                  "instagram_views": 250000, "platform_visits": 500, "subscribers": 100}]}}}
        src, _ = sources(campaigns=[production(), c], evaluate=F.evaluate_funnel_campaign)
        a = FP.build(sources=src, now=NOW)["accounts"][0]
        self.assertEqual((20, "pass"), tuple(by(a["checks"], "subscriber_cvr")[k] for k in ("value", "status")))
        self.assertEqual("WAIT", by(a["checks"], "subs_per_1m")["validation"]["status"])


class PreProductionPreview(unittest.TestCase):
    """Greyed pre-Production funnel: all the account's Reels plus its account readings, with values and rates for context,
    never counted in the total and never scored."""
    def test_preview_uses_all_reels_and_stays_out_of_counts(self):
        q = {"id": "q1", "profile_id": "one", "ofm_stage": "account_qualification", "qualification_read": {"rows": [
            {"post_id": "q-a", "published_at": "2026-10-11T10:00:00Z", "views": 4000, "reach": 2000, "profile_visits": 60},
            {"post_id": "q-b", "published_at": "2026-10-12T10:00:00Z", "views": 1000, "reach": 500, "profile_visits": None},
            {"post_id": "q-trial", "published_at": "2026-10-12T11:00:00Z", "views": 99999, "delivery": "trial"},
            {"post_id": "q-old", "published_at": "2026-09-01T10:00:00Z", "views": 77777}]}}
        src, calls = sources(campaigns=[q])
        r = FP.build("7", sources=src, now=NOW)
        a = r["accounts"][0]
        not_counted(self, a)
        pv = a["preview"]
        self.assertEqual("Pre-Production activity · not counted", pv["label"])
        self.assertEqual((2, 5000, 2500), (pv["posts"], by(pv["steps"], "views")["value"], by(pv["steps"], "reach")["value"]))
        visits = by(pv["steps"], "profile_visits")
        self.assertEqual((60, True), (visits["value"], visits["partial"]))   # 1 of 2 Reels read: partial, never a rate
        self.assertIsNone(visits["rate"])
        self.assertEqual(50.0, by(pv["steps"], "reach")["rate"])
        self.assertEqual(40, by(pv["steps"], "link_taps")["value"])
        self.assertIsNone(r["total"]["values"]["views"])                      # nothing reaches the counted total
        self.assertEqual(0, r["summary"]["counting"])
        self.assertTrue(all(c[-2:] == ("2026-10-10", "2026-10-16") for c in calls))

    def test_production_accounts_have_no_preview(self):
        src, _ = sources()
        a = FP.build("all", sources=src, now=NOW)["accounts"][0]
        self.assertTrue(a["applicable"])
        self.assertIsNone(a["preview"])


class CacheAndProjection(unittest.TestCase):
    def test_old_schema_expired_and_changed_stage_caches_are_rejected(self):
        src, calls = sources(campaigns=[{"id": "q", "profile_id": "one", "ofm_stage": "account_qualification"}])
        with tempfile.TemporaryDirectory() as td, patch.object(FP, "SHARED", Path(td)/"cache.json"), patch.object(FP, "_default_sources", return_value=src):
            FP._CACHE.clear()
            r = FP.build("7", now=NOW)
            not_counted(self, r["accounts"][0])
            fp = FP._fingerprint(src)
            self.assertTrue(FP._valid_hit((time.time(), r), fp, NOW, 30))
            for bad in ({**r, "schema_version": "funnel-period.v1"}, {**r, "fingerprint": "old"}):
                self.assertFalse(FP._valid_hit((time.time(), bad), fp, NOW, 30))
            self.assertFalse(FP._valid_hit((time.time()-4000, r), fp, NOW, 3900))
            src["campaigns"].append(production())
            self.assertFalse(FP._valid_hit((time.time(), r), FP._fingerprint(src), NOW, 30))
            FP._CACHE.clear()

    def test_business_projection_preserves_applicability_and_excludes_private_fields(self):
        src, _ = sources(campaigns=[{"id": "q", "profile_id": "one", "ofm_stage": "account_qualification"}])
        r = FP.build(sources=src, now=NOW)
        r["accounts"][0]["secret"] = "private"
        with patch.object(FP, "cached", return_value=r):
            out = BV._funnel()["7"]
        self.assertEqual("funnel-period.v2", out["schema_version"])
        self.assertEqual("Pre-Production activity · not counted", out["accounts"][0]["preview"]["label"])
        self.assertTrue(all(c["status"] == "not_applicable" for c in out["accounts"][0]["preview"]["checks"]))
        self.assertEqual(0, out["summary"]["production"])
        self.assertEqual("qualifying", out["accounts"][0]["stage"]["key"])
        self.assertEqual("not_applicable", out["accounts"][0]["checks"][0]["status"])
        self.assertNotIn("private", json.dumps(out))

    def test_self_polaris_does_not_reintroduce_pre_production_or_calendar_event_verdicts(self):
        src, _ = sources(campaigns=[])
        empty = FP.build(sources=src, now=NOW)
        p = BV._production_polaris({"30": empty})
        self.assertTrue(all(r["value"] is None and r["status"] == "NOT_APPLICABLE" for r in p["rows"]))
        src, _ = sources()
        active = FP.build(sources=src, now=NOW)
        p = BV._production_polaris({"30": active})
        self.assertTrue(all(r["value"] is None and r["status"] == "UNSCORED" for r in p["rows"]))


if __name__ == "__main__":
    unittest.main()
