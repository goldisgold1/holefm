"""Production health acceptance checks (owner request 2026-10-16) on synthetic fixtures only: no live state, no providers.

The policy numbers below are FIXTURE values chosen to exercise the code. They are not a proposal for the real policy,
which the owner has not approved yet (production_health.OPEN_DECISIONS)."""
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

CORE = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(CORE))
import production_health as PH  # noqa: E402

NOW = datetime(2026, 10, 16, 12, 0, tzinfo=timezone.utc)
FIXTURE_POLICY = {"version": "pm-fixture", "approved_by": "fixture", "approved_at": "2026-10-16T00:00:00Z", "basis": "test fixture",
                  "window_reels": 3, "age_tolerance_hours": 2,
                  "attention": {"rule": "window_median_ratio", "kpi": "either", "min_ratio": 1.0},
                  "review_trigger": {"consecutive_windows": 2, "kpis": ["usr", "pvr", "attention"]}}
BASELINE = {"frozen": True, "frozen_at": "2026-10-01T10:00:00", "reels": 9, "views_median": 1000, "reach_median": 800,
            "source": "preceding nine: camp_q qualification Reels at 72 hours", "reels_detail": []}


def iso(d):
    return d.isoformat().replace("+00:00", "Z")


def row(n, hours_ago, views=1200, reach=1000, us=35, pv=40, obs_age=72.4, **extra):
    pub = NOW - timedelta(hours=hours_ago)
    r = {"n": n, "post_id": f"post{n}", "reel_url": f"https://www.instagram.com/reel/R{n}/", "published_at": iso(pub),
         "ec_id": f"EC{n}", "rv_id": f"RV{n}"}
    if hours_ago >= 72:
        r.update(locked_at=iso(pub + timedelta(hours=obs_age)), read_age_hours=obs_age,
                 zernio_updated_at=(pub + timedelta(hours=obs_age)).strftime("%Y-%m-%d %H:%M:%S"))
    for k, v in (("views", views), ("reach", reach), ("us_pct", us), ("profile_visits", pv)):
        if v is not None:
            r[k] = v
    r.update(extra)
    return r


def campaigns(rows, *, baseline=True, protected=True, extra=()):
    a = {"id": "camp_A", "profile_id": "acct1", "ofm_stage": "stage_a", "evidence_result": "A_PASS", "gate_status": "PASS",
         "strategy_cluster": {"id": "c2", "label": "C2"}, "format": {"id": "th", "label": "Talking Head"},
         "ofm_metrics": {"attention_baseline": copy.deepcopy(BASELINE)} if baseline else {}, "created": "2026-10-01T10:00:00"}
    p = {"id": "camp_P", "profile_id": "acct1", "ofm_stage": "production", "protected_production": protected,
         "production_source_test_id": "camp_A", "strategy_cluster": {"id": "c2", "label": "C2"},
         "format": {"id": "th", "label": "Talking Head"}, "created": "2026-10-05T10:00:00",
         "qualification_read": {"rows": rows, "recorded_at": iso(NOW - timedelta(hours=3))}}
    return [a, p, *extra]


def sources(camps, trial_ids=()):
    return {"campaigns": camps, "profiles": {"acct1": {"id": "acct1", "ig_handle": "scarlett.test"}},
            "cards": [], "trial_ids": set(trial_ids), "errors": {}}


def build(camps, policy=FIXTURE_POLICY, **kw):
    pol = {"configured": True, "policy": policy, "history": []} if policy else {"configured": False, "reason": "No policy", "history": []}
    return PH.build(now=NOW, sources=sources(camps, **kw), policy_state=pol)


def group(r):
    assert len(r["groups"]) == 1, r["groups"]
    return r["groups"][0]


class AcceptanceChecks(unittest.TestCase):
    # 1. An immature Reel stays waiting.
    def test_1_immature_reel_stays_waiting(self):
        g = group(build(campaigns([row(1, 30, views=50000, reach=40000, us=None, pv=None)])))
        self.assertEqual("waiting", g["status"])
        self.assertEqual("waiting", g["reels"][0]["state"])
        self.assertEqual(0, g["counts"]["mature"])
        self.assertEqual([], g["windows"])
        self.assertIsNotNone(g["reels"][0]["matures_at"])
        # Its young (bigger or smaller) numbers never enter a window or a verdict.
        g2 = group(build(campaigns([row(1, 200), row(2, 200), row(3, 200), row(4, 10, views=1, reach=1)])))
        self.assertEqual(1, len(g2["windows"]))
        self.assertNotIn("camp_P#4", g2["windows"][0]["reels"])

    # 2. Missing geography stays UNSCORED (never zero, never PASS).
    def test_2_missing_geography_stays_unscored(self):
        g = group(build(campaigns([row(1, 200), row(2, 200, us=None), row(3, 200)])))
        usr = g["windows"][0]["kpis"]["usr"]
        self.assertEqual("unscored", usr["verdict"])
        self.assertIsNone(usr["value"])
        self.assertEqual(["#2"], usr["missing"])
        self.assertEqual("unscored", g["status"])
        self.assertIn("organic US (owner, Insights)", g["reels"][1]["missing"])
        self.assertEqual(1, g["counts"]["awaiting_readings"])
        self.assertEqual([], build(campaigns([row(1, 200), row(2, 200, us=None), row(3, 200)]))["tasks"])

    # 3. No baseline means no baseline verdict.
    def test_3_no_baseline_no_baseline_verdict(self):
        g = group(build(campaigns([row(1, 200), row(2, 200), row(3, 200)], baseline=False)))
        att = g["windows"][0]["kpis"]["attention"]
        self.assertEqual("not_configured", att["verdict"])
        self.assertIsNone(att["views_ratio"])
        self.assertIsNone(g["reels"][0]["views_vs_baseline"])
        self.assertFalse(g["baseline"]["configured"])
        self.assertEqual("not_configured", g["status"])  # USR/PVR fine, attention cannot be judged
        # A weak USR is still reported as below even without a baseline; the baseline part stays unjudged.
        g2 = group(build(campaigns([row(1, 200, us=10), row(2, 200, us=10), row(3, 200, us=10)], baseline=False)))
        self.assertEqual("below", g2["status"])
        self.assertEqual(["usr"], g2["windows"][0]["below_on"])
        # Recent Production numbers never become the baseline.
        self.assertIsNone(g2["baseline"]["views_median"])

    def test_3b_no_policy_means_no_verdict_and_no_task(self):
        r = build(campaigns([row(i, 200, us=5) for i in range(1, 7)]), policy=None)
        g = group(r)
        self.assertEqual("not_configured", g["status"])
        self.assertEqual([], g["windows"])
        self.assertEqual([], r["tasks"])
        self.assertEqual(4, len(r["open_decisions"]))
        self.assertIsNotNone(g["informational"]["usr"])  # shown as information only

    # 4. Comparable mature results use the saved targets and the approved calculations.
    def test_4_correct_targets_and_calculations(self):
        rows = [row(1, 200, views=1200, reach=1000, us=40, pv=30), row(2, 199, views=900, reach=2000, us=20, pv=40),
                row(3, 198, views=1500, reach=1000, us=30, pv=20)]
        g = group(build(campaigns(rows)))
        k = g["windows"][0]["kpis"]
        self.assertEqual((30.0, 2.5), (g["targets"]["usr"], g["targets"]["pvr"]))
        # Reach-weighted: (400 + 400 + 300) / 4000 = 27.5%, not the 30% mean of per-Reel percentages.
        self.assertEqual(27.5, k["usr"]["value"])
        self.assertEqual((1100.0, 4000.0), (k["usr"]["numerator"], k["usr"]["denominator"]))
        self.assertEqual("below", k["usr"]["verdict"])
        # PVR = 90 / 4000 = 2.25%, not the 2.33% mean.
        self.assertEqual(2.25, k["pvr"]["value"])
        self.assertEqual("below", k["pvr"]["verdict"])
        # Views and reach stay separate, by median against the baseline medians.
        self.assertEqual((1200, 1000), (k["attention"]["views_median"], k["attention"]["reach_median"]))
        self.assertEqual((1.2, 1.25), (k["attention"]["views_ratio"], k["attention"]["reach_ratio"]))
        self.assertEqual("within", k["attention"]["verdict"])
        self.assertEqual("pm-fixture", g["policy_version"])
        self.assertEqual("camp_A@2026-10-01T10:00:00", g["baseline"]["version"])
        good = group(build(campaigns([row(i, 200) for i in (1, 2, 3)])))
        self.assertEqual("within", good["status"])
        self.assertIsNone(good["next_action"])

    def test_4b_late_observation_is_not_compared_with_the_baseline(self):
        g = group(build(campaigns([row(1, 300, obs_age=150), row(2, 300), row(3, 300)])))
        self.assertFalse(g["reels"][0]["comparable_age"])
        self.assertEqual("unscored", g["windows"][0]["kpis"]["attention"]["verdict"])
        self.assertIn("150", g["windows"][0]["kpis"]["attention"]["why"])

    def test_4c_trial_boosted_removed_and_tests_stay_separate(self):
        stage_b = {"id": "camp_B", "profile_id": "acct1", "ofm_stage": "stage_b", "strategy_cluster": {"label": "C2"},
                   "qualification_read": {"rows": [row(9, 200, us=1)]}}
        rows = [row(1, 200), row(2, 200, boosted=True), row(3, 200, status="removed"), row(4, 200), row(5, 200, post_id="trial5"),
                row(6, 200)]
        g = group(build(campaigns(rows, extra=[stage_b]), trial_ids={"trial5"}))
        self.assertEqual(3, g["counts"]["excluded"])
        self.assertEqual(["camp_P#1", "camp_P#4", "camp_P#6"], g["windows"][0]["reels"])
        self.assertEqual(["camp_B"], g["experimental_tests"])
        self.assertNotIn("camp_B", g["production_test_ids"])

    def test_4d_single_weak_reel_does_not_trigger_review(self):
        rows = [row(1, 300), row(2, 299), row(3, 298, us=0, views=10, reach=10, pv=0), row(4, 200), row(5, 199), row(6, 198)]
        r = build(campaigns(rows))
        self.assertEqual([], r["tasks"])
        self.assertIsNone(group(r)["review"])

    def test_4e_unprotected_or_missing_production_record_is_unscored(self):
        g = group(build(campaigns([row(1, 200)], protected=False)))
        self.assertEqual("unscored", g["status"])
        only_a = [c for c in campaigns([]) if c["id"] == "camp_A"]
        g2 = group(build(only_a))
        self.assertEqual("unscored", g2["status"])
        self.assertIn("start_production_from_a", g2["next_action"])


def below_rows(windows, start=1, hours=400):
    rows, n = [], start
    for w in range(windows):
        for _ in range(3):
            rows.append(row(n, hours - n, us=10))
            n += 1
    return rows


SHIPPED = Path(__file__).resolve().parents[1] / "production_monitoring.policy.json"


def shipped_policy():
    body = json.loads(SHIPPED.read_text(encoding="utf-8"))
    return {**body, "version": "pm-001", "approved_by": "owner (delegated)", "approved_at": "2026-10-16T00:00:00Z", "basis": "test"}


class DecidedPolicy(unittest.TestCase):
    """The 2026-10-16 decisions (production_monitoring.policy.json) validate and behave as written."""
    def test_shipped_policy_validates_and_saves_as_pm_001(self):
        with tempfile.TemporaryDirectory() as d:
            body = json.loads(SHIPPED.read_text(encoding="utf-8"))
            p = PH.approve_policy(body, by="owner (delegated to Claude)", basis="decisions D1-D8", now=NOW,
                                  path=Path(d) / "production_monitoring.json")
            self.assertEqual(("pm-001", 9, 24), (p["version"], p["window_reels"], p["age_tolerance_hours"]))

    def test_nine_reel_windows_watch_then_one_review(self):
        nine = lambda start, us: [row(n, 600 - n, us=us) for n in range(start, start + 9)]
        r1 = build(campaigns(nine(1, 10)), policy=shipped_policy())
        self.assertEqual(("below", []), (group(r1)["status"], r1["tasks"]))
        r2 = build(campaigns(nine(1, 10) + nine(10, 10)), policy=shipped_policy())
        self.assertEqual(1, len(r2["tasks"]))
        r3 = build(campaigns(nine(1, 10) + nine(10, 35)), policy=shipped_policy())
        self.assertEqual([], r3["tasks"])  # recovered window breaks the run

    def test_attention_is_a_floor_on_views_or_reach(self):
        hold = [row(n, 600 - n, views=1000, reach=700) for n in range(1, 10)]   # views at the baseline median
        drop = [row(n, 600 - n, views=900, reach=700) for n in range(1, 10)]    # both under the baseline
        self.assertEqual("within", group(build(campaigns(hold), policy=shipped_policy()))["windows"][0]["kpis"]["attention"]["verdict"])
        self.assertEqual("below", group(build(campaigns(drop), policy=shipped_policy()))["windows"][0]["kpis"]["attention"]["verdict"])

    def test_age_band_72_to_96_hours_by_the_freeze(self):
        rows = [row(1, 600, obs_age=95.5), row(2, 600, obs_age=97)]
        g = group(build(campaigns(rows), policy=shipped_policy()))
        self.assertEqual([True, False], [r["comparable_age"] for r in g["reels"]])
        # Frozen at 72.5 h but Zernio last refreshed at 66 h: the dashboard's equal-age freeze decides, both times shown.
        r = row(3, 600, obs_age=72.5)
        r["zernio_updated_at"] = (datetime.fromisoformat(r["published_at"].replace("Z", "+00:00")) + timedelta(hours=66)).strftime("%Y-%m-%d %H:%M:%S")
        x = group(build(campaigns([r]), policy=shipped_policy()))["reels"][0]
        self.assertEqual((72.5, True, "frozen by read sync"), (x["observation_age_hours"], x["comparable_age"], x["observation_source"]))
        self.assertIsNotNone(x["provider_observed_at"])


class AccumulatedTotals(unittest.TestCase):
    """Views and profile visits to date per pair: only Reels with a number count, and the counts say how many."""
    def test_totals_skip_missing_and_excluded(self):
        rows = [row(1, 200, views=1000, pv=30), row(2, 200, views=500, pv=None), row(3, 30, views=200, us=None, pv=None),
                row(4, 200, views=9999, pv=99, status="removed"), {"n": 5, "post_id": "s5", "scheduled_for": "2026-10-20T00:00:00Z"}]
        t = group(build(campaigns(rows)))["totals"]
        self.assertEqual((3, 1700.0, 3), (t["published"], t["views"], t["views_reels"]))
        self.assertEqual((30.0, 1), (t["profile_visits"], t["profile_visits_reels"]))
        none = group(build(campaigns([row(1, 30, views=None, reach=None, us=None, pv=None)])))["totals"]
        self.assertEqual((None, 0, None, 0), (none["views"], none["views_reels"], none["profile_visits"], none["profile_visits_reels"]))


class Lift(unittest.TestCase):
    """Baseline average views per Reel vs Production's comparable Reels, and the extra views gained."""
    def test_lift_uses_comparable_reels_and_baseline_average(self):
        camps = campaigns([row(1, 300, views=1500), row(2, 300, views=900), row(3, 300, views=2100, obs_age=150), row(4, 30, views=50)])
        camps[0]["ofm_metrics"]["attention_baseline"]["reels_detail"] = [{"views": v} for v in (800, 1000, 1200, 900, 1100, 1000, 950, 1050, 1000)]
        lift = group(build(camps))["lift"]
        self.assertEqual(1000.0, lift["baseline_avg_views"])
        self.assertIn("average of 9 frozen Reels at 72 h", lift["baseline_basis"])
        self.assertEqual((2, 1200.0, 400, 20.0), (lift["reels"], lift["production_avg_views"], lift["extra_views"], lift["uplift_pct"]))

    def test_lift_falls_back_to_median_and_needs_a_baseline(self):
        lift = group(build(campaigns([row(1, 300, views=1100)])))["lift"]
        self.assertEqual((1000, 100), (lift["baseline_avg_views"], lift["extra_views"]))
        self.assertIn("median", lift["baseline_basis"])
        none = group(build(campaigns([row(1, 300, views=1100)], baseline=False)))["lift"]
        self.assertEqual((None, None, None), (none["baseline_avg_views"], none["extra_views"], none["uplift_pct"]))


class Daily(unittest.TestCase):
    """Views per Reel by publish day for the Conquer chart: maturing and unread Reels are counted, never drawn as zero."""
    def test_daily_series_keeps_waiting_and_unread_apart(self):
        rows = [row(1, 300, views=1500), row(2, 300, views=900), row(3, 300, views=2100, obs_age=150), row(4, 30, views=50),
                row(5, 200, views=9999, status="removed")]
        days = group(build(campaigns(rows)))["daily"]
        self.assertEqual(sum(d["reels"] for d in days), 4)
        old = next(d for d in days if d["read"])
        self.assertEqual((3, 2, 1, 1200.0, 2400, 2000.0), (old["reels"], old["read"], old["unread"], old["views_avg"], old["views_sum"], old["baseline_sum"]))
        young = next(d for d in days if d["waiting"])
        self.assertEqual((1, 0, None, None), (young["waiting"], young["read"], young["views_avg"], young["baseline_sum"]))
        self.assertEqual(days, sorted(days, key=lambda d: d["date"]))

    def test_daily_has_no_baseline_sum_without_a_baseline(self):
        days = group(build(campaigns([row(1, 300, views=1100)], baseline=False)))["daily"]
        self.assertEqual((1100.0, None), (days[0]["views_avg"], days[0]["baseline_sum"]))


class MultiCluster(unittest.TestCase):
    """One account, several Production clusters: each its own row, windows, KPIs, verdict and review task."""
    def test_two_clusters_are_scored_independently(self):
        weak, strong = campaigns(below_rows(2)), copy.deepcopy(campaigns([row(n, 400 - n) for n in range(1, 7)]))
        for c in strong:
            c["id"] += "_c5"; c["strategy_cluster"] = {"label": "C5"}
        strong[1]["production_source_test_id"] = "camp_A_c5"
        r = build(weak + strong)
        by = {g["cluster"]: g for g in r["groups"]}
        self.assertEqual({"C2": "below", "C5": "within"}, {k: g["status"] for k, g in by.items()})
        self.assertEqual((10.0, 35.0), (by["C2"]["windows"][-1]["kpis"]["usr"]["value"], by["C5"]["windows"][-1]["kpis"]["usr"]["value"]))
        self.assertEqual(1, len(r["tasks"]))
        self.assertIn(":c2:", r["tasks"][0]["id"])
        acct = r["accounts"][0]
        self.assertEqual(("acct1", 2, 2, 3, "below"), (acct["profile_id"], acct["production_clusters"], acct["slots_used"], acct["slot_limit"], acct["worst"]))


class BusinessViewProjection(unittest.TestCase):
    """The Self / Transcendence Conquer HUD gets a compact copy: no Reel rows, UNSCORED flagged, review id passed through."""
    def test_compact_projection(self):
        import business_view as BV
        p = BV._production(build(campaigns(below_rows(2))))
        g = p["groups"][0]
        self.assertEqual("pm-fixture", p["policy"])
        self.assertEqual((3, 1.0, "either"), (p["window_reels"], p["attention_target"], p["attention_kpi"]))
        self.assertNotIn("reels", g)
        self.assertEqual("acct1", g["profile_id"])
        self.assertTrue(g["daily"] and all("views_avg" in d for d in g["daily"]))
        self.assertEqual(6, g["totals"]["views_reels"])
        self.assertEqual(("below", 10.0, False), (g["status"], g["usr"], g["usr_unscored"]))
        self.assertTrue(g["review_task_id"].startswith("prod-review:"))
        u = BV._production(build(campaigns([row(1, 200), row(2, 200, us=None), row(3, 200)])))["groups"][0]
        self.assertEqual((None, True), (u["usr"], u["usr_unscored"]))
        n = BV._production(build(campaigns([row(1, 200)]), policy=None))
        self.assertIsNone(n["policy"])
        self.assertTrue(n["policy_reason"])
        self.assertEqual("All mature Reels, no verdict", n["groups"][0]["basis"])
        self.assertEqual({"error": "x", "groups": []}, BV._production({"error": "x"}))


class ReviewTasks(unittest.TestCase):
    # 5. A triggered issue produces only one review task (also while the issue keeps going).
    def test_5_one_task_per_unresolved_issue(self):
        r = build(campaigns(below_rows(1)))
        self.assertEqual([], r["tasks"])  # one below window: watch, no review yet
        self.assertIn("Watch", group(r)["next_action"])
        r2 = build(campaigns(below_rows(2)))
        self.assertEqual(1, len(r2["tasks"]))
        t = r2["tasks"][0]
        self.assertEqual("Review Production performance", group(r2)["next_action"])
        self.assertEqual({"profile_id": "acct1", "test_id": "camp_P"}, t["links"])
        r3 = build(campaigns(below_rows(4)))  # the same unbroken run, two more windows later
        self.assertEqual([t["id"]], [x["id"] for x in r3["tasks"]])
        self.assertEqual(4, group(r3)["review"]["run"])

    def test_5b_a_new_issue_after_recovery_is_a_new_task(self):
        first = build(campaigns(below_rows(2)))["tasks"][0]["id"]
        good = [row(n, 400 - n) for n in range(7, 10)]
        again = below_rows(2, start=10)
        r = build(campaigns(below_rows(2) + good + again))
        self.assertEqual(1, len(r["tasks"]))
        self.assertNotEqual(first, r["tasks"][0]["id"])


class ExistingTaskLifecycle(unittest.TestCase):
    """6. Resolving follows work_planning: one projected task, done needs evidence + checks, done never resurrects."""
    def setUp(self):
        import state as S
        import fresh_accounts as FA
        import work_planning as WP
        self.WP = WP
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent, prefix="prod-health-fixture-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = root / "state"
        self.store.mkdir()
        self.rules = {"tasks": [], "accounts": [], "tests": [], "reads": [], "generated_at": iso(NOW)}
        for m, n, v in [(WP, "ROOT", root), (WP, "STATE", self.store), (WP, "STORE", self.store / "work_planning.json"),
                        (FA, "ROOT", root), (S, "CAMPAIGNS", self.store / "campaigns.json"),
                        (S, "BUSINESS_STATE", self.store / "business_state.json")]:
            c = patch.object(m, n, v); c.start(); self.addCleanup(c.stop)
        c = patch.object(WP, "rule_snapshot", side_effect=lambda: copy.deepcopy(self.rules)); c.start(); self.addCleanup(c.stop)
        c = patch.object(FA, "_fallback_profiles", return_value=[]); c.start(); self.addCleanup(c.stop)
        self.camps = campaigns(below_rows(2))
        self.put("accounts.json", {"profiles": [{"id": "acct1", "platform": "instagram", "label": "@scarlett.test"}]})
        self.put("campaigns.json", {"campaigns": self.camps})
        self.put("episode_cards.json", {"cards": []})
        self.put("usr_workflow.json", {"reel_schedule_batches": []})
        self.put("team.json", {"members": [], "ai": {}})
        self.seq = 0

    def put(self, name, value):
        (self.store / name).write_text(json.dumps(value), encoding="utf-8")

    def rules_from(self, rows):
        self.rules["tasks"] = build(campaigns(rows))["tasks"]

    def view(self):
        return self.WP.view(now=iso(NOW), include_all=True)

    def status(self, task_id, patch_):
        self.seq += 1
        return self.WP.apply("status", task_id=task_id, patch=patch_, request_id=f"req-{self.seq}",
                             expected_revision=self.view()["revision"], reason="Owner reviewed", now=iso(NOW))

    def review_tasks(self):
        return [t for t in self.view()["all_tasks"] if t["kind"] == "production_review"]

    def test_6_resolution_follows_existing_lifecycle(self):
        self.rules_from(below_rows(2))
        inbox = [t for t in self.view()["unscheduled"] if t["kind"] == "production_review"]
        self.assertEqual(1, len(inbox))
        task = inbox[0]
        self.assertTrue(task["source_key"].startswith("rule:prod-review:"))
        self.assertEqual({"profile_id": "acct1", "test_id": "camp_P"}, task["links"])
        self.rules_from(below_rows(3))  # refresh with the issue still open: still one
        self.assertEqual([task["id"]], [t["id"] for t in self.review_tasks()])
        with self.assertRaises(self.WP.WorkPlanningError):  # done needs completion evidence
            self.status(task["id"], {"status": "done"})
        with self.assertRaises(self.WP.WorkPlanningError):  # and every done check
            self.status(task["id"], {"status": "done", "done_evidence": "Approved a USR repair camp_R"})
        checks = [{**c, "done": True} for c in task["done_checks"]]
        done = self.status(task["id"], {"status": "done", "done_evidence": "Approved a USR repair camp_R", "done_checks": checks})
        self.assertEqual("done", done["task"]["status"])
        self.rules_from(below_rows(4))  # same unresolved run: the done task does not come back as new work
        self.assertEqual([], [t for t in self.view()["unscheduled"] if t["kind"] == "production_review"])
        self.assertEqual(["done"], [t["status"] for t in self.review_tasks()])
        # Recovery clears the trigger; the done record is history and nothing new is created.
        self.rules_from(below_rows(2) + [row(n, 400 - n) for n in range(7, 10)])
        self.assertEqual([], [t for t in self.view()["unscheduled"] if t["kind"] == "production_review"])

    def test_6b_reading_never_writes_the_planning_store(self):
        self.rules_from(below_rows(2))
        self.view()
        self.assertFalse((self.store / "work_planning.json").exists())


class ExistingRecordsUntouched(unittest.TestCase):
    """7. Tests, decisions and owner exceptions stay intact; monitoring never calls providers or writes state."""
    def test_7_build_is_pure_and_never_touches_providers(self):
        stage_b = {"id": "camp_B", "profile_id": "acct1", "ofm_stage": "stage_b", "gate_status": "PASS", "evidence_result": "B_PASS",
                   "strategy_cluster": {"label": "C2"},
                   "qualification_read": {"rows": [row(9, 200)], "decision": {"value": "PASS", "by": "owner"},
                                          "override": {"usr": 31, "basis": "owner exception"}}}
        q = {"id": "camp_q", "profile_id": "acct1", "ofm_stage": "account_qualification",
             "qualification_read": {"rows": [], "decision": {"value": "QUALIFY", "by": "owner"}}}
        camps = campaigns(below_rows(2), extra=[stage_b, q])
        before = json.dumps(camps, sort_keys=True)
        boom = type(sys)("zernio_insights")
        boom.__getattr__ = lambda name: (_ for _ in ()).throw(AssertionError(f"provider call: zernio_insights.{name}"))
        notify = type(sys)("notify")
        notify.__getattr__ = lambda name: (_ for _ in ()).throw(AssertionError(f"push: notify.{name}"))
        with patch.dict(sys.modules, {"zernio_insights": boom, "notify": notify}):
            r = build(camps)
        self.assertEqual(before, json.dumps(camps, sort_keys=True))
        g = group(r)
        self.assertEqual(["camp_B"], g["experimental_tests"])
        self.assertEqual(["camp_P"], g["production_test_ids"])
        self.assertNotIn("camp_B#9", [x for w in g["windows"] for x in w["reels"]])

    def test_7b_policy_versions_are_append_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "production_monitoring.json"
            self.assertFalse(PH.load_policy(path)["configured"])
            body = {k: FIXTURE_POLICY[k] for k in ("window_reels", "age_tolerance_hours", "attention", "review_trigger")}
            with self.assertRaises(ValueError):
                PH.approve_policy({**body, "window_reels": 0}, by="owner", basis="x", path=path)
            p1 = PH.approve_policy(body, by="owner", basis="first", now=NOW, path=path)
            p2 = PH.approve_policy({**body, "window_reels": 9}, by="owner", basis="second", now=NOW, path=path)
            st = PH.load_policy(path)
            self.assertEqual(("pm-001", "pm-002"), (p1["version"], p2["version"]))
            self.assertEqual("pm-002", st["policy"]["version"])
            self.assertEqual(["pm-001", "pm-002"], [h["version"] for h in st["history"]])
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(3, data["policies"][0]["window_reels"])  # the earlier version is unchanged

    def test_7c_operating_state_failure_isolated(self):
        import operating_state as OS
        with patch.object(PH, "build", side_effect=RuntimeError("fixture failure")), \
             patch.object(OS, "_sources", return_value={"control": {}, "camps": {}, "ws": {}}), \
             patch.object(OS, "_goal_tasks", return_value=[]):
            s = OS.build(include_work_plan=False)
        self.assertIn("fixture failure", s["production_health"]["error"])
        self.assertNotIn("production_health", s["errors"])  # the planner keeps working


if __name__ == "__main__":
    unittest.main()
