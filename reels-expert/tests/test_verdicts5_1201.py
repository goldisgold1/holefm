"""verdicts5 (Dec 1 2026): the test-verdict changes Vincent approved ("Ok i approve"; changes 6-7: "Aight implement the fix").
 1  unknown US share = wait, never ask: no verdict, no question, recorded as "waiting for the phone read", re-checked every run
 3a Production is volume: no per-window pass / fail, no "stop this line?" card
 3b the one-time Production check (core/pos_confirm) acts: a vertical that did not hold for her model is never her Stage A pick again
 3c the one automatic Production repair: US under 30% in 2 windows of 9 in a row; every other pm-001 outcome is a note only
 3d views falling 2 windows in a row is recorded as a signal (nothing acts on it yet)
 4  a persona try changes ONE thing (the fallback card too)
 6  POS fit counts only verticals that held in Production (core/pos_confirm)
 7  the ladder card: the posting Production test, its own read and the real post count; the road's since / gate from records
Everything runs on stubs and temp dirs; nothing reads or writes live decisions.
Run: .venv/bin/python -m unittest tests.test_verdicts5_1201"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import next_test as NT  # noqa: E402
import persona_reads as PR  # noqa: E402
import pos_confirm as PC  # noqa: E402
import tests_board as TB  # noqa: E402
import model_road as MR  # noqa: E402
import pmf_ladder as PL  # noqa: E402
import test_meta as TM  # noqa: E402
from tests import test_autoloop as TA  # noqa: E402
from tests import test_model_road_1128 as TMR  # noqa: E402

WAIT = "waiting for the phone read"


def replace_paths():
    """(name, group, step) for every replace path in autoloop.plan."""
    q = {"test_id": "camp_q", "stage": "account_qualification", "account": "acct",
         "steps": [{"code": "POST_MORE_OR_REVIEW_ACCOUNT"}]}
    return [
        ("48h_fail", q, {"code": "POST_MORE_OR_REVIEW_ACCOUNT", "title": "t", "why": "short of 100-view Reels"}),
        ("replace_qual", {"test_id": "camp_q", "stage": "account_qualification", "account": "acct"},
         {"code": "REPLACE_ACCOUNT", "title": "t", "why": "V2 also under 30%"}),
        ("replace_other", {"test_id": "camp_s", "stage": "stage_a", "account": "acct"},
         {"code": "REPLACE_ACCOUNT", "title": "t", "why": "replace"}),
        ("replace_usr", {"test_id": "camp_s", "stage": "usr_repair", "account": "acct"},
         {"code": "REPLACE_ACCOUNT_USR", "title": "t", "why": "two clusters missed USR"}),
    ]


# ------------------------------------------------------------------ change 1: unknown US share = wait
class USWait(unittest.TestCase):
    def setUp(self):
        self.us = None
        import auto_verdict as AV
        self.p = [mock.patch.object(A, "_us_measured", lambda group: self.us),
                  mock.patch.object(A, "_qual_read_due", lambda tid: (True, "the last Reel is 60 h old (read at 48 h)")),
                  mock.patch.object(A, "_short_of_reels", lambda tid: False),
                  mock.patch.object(AV, "decide_hold", lambda tid: None)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_unknown_us_is_a_wait_never_a_question(self):
        for on in (True, False):   # with or without R-REPLACE-NEEDS-US in the rule table
            with mock.patch.object(A, "us_guard_on", lambda on=on: on):
                for name, g, s in replace_paths():
                    a = A.plan(g, s, A.DEFAULT_RULES)
                    self.assertEqual("wait", a["kind"], (name, on, a))
                    self.assertEqual(WAIT, a["summary"], name)
                    self.assertTrue(a["id"].endswith(":US_WAIT"), a["id"])
                    for k in ("value", "by", "basis", "owner_call", "recommend", "us_hold", "fail_48h"):
                        self.assertNotIn(k, a, f"{name}: {k}")

    def test_with_a_reading_the_plan_is_unchanged(self):
        self.us = 22.0
        for name, g, s in replace_paths():
            a = A.plan(g, s, A.DEFAULT_RULES)
            self.assertIn(a["kind"], ("decide", "operator"), name)

    def test_execute_refuses_a_wait(self):
        name, g, s = replace_paths()[1]
        a = A.plan(g, s, A.DEFAULT_RULES)
        with self.assertRaises(ValueError):
            A.execute(a)

    def test_stage_a_past_due_with_only_us_missing_waits_instead_of_no_result(self):
        g, s = {"test_id": "camp_sa", "stage": "stage_a", "account": "acct"}, {"code": "ENTER_READINGS", "title": "t", "why": "US% missing"}
        with mock.patch.object(A, "_hours_past_due", lambda tid: 30.0), mock.patch.object(A, "_us_unreadable", lambda tid: True, create=True):
            a = A.plan(g, s, A.DEFAULT_RULES)
        self.assertEqual("wait", a["kind"], a)
        with mock.patch.object(A, "_hours_past_due", lambda tid: 30.0), mock.patch.object(A, "_us_unreadable", lambda tid: False, create=True):
            a = A.plan(g, s, A.DEFAULT_RULES)
        self.assertEqual(("decide", "NO_RESULT"), (a["kind"], a.get("value")), "missing views: R-NORESULT as before")


class USUnreadable(unittest.TestCase):
    def camp(self, us=None, views=400, reach=500):
        rows = [{"n": i, "published_at": "2026-11-20T10:00:00Z", "post_id": f"p{i}", "reach": reach, "views": views, "us_pct": us}
                for i in range(1, 7)]
        return {"id": "camp_q", "ofm_stage": "account_qualification", "profile_id": "p1", "qualification_read": {"rows": rows},
                "test_design": {"reels": 6}}

    def test_only_us_missing(self):
        self.assertTrue(NT.us_unreadable(self.camp()))
        self.assertFalse(NT.us_unreadable(self.camp(us=40)), "a US reading")
        self.assertFalse(NT.us_unreadable(self.camp(views=None, reach=None)), "views missing too: not a US-only wait")
        self.assertFalse(NT.us_unreadable({"id": "x"}), "no posted Reel")


class GuideWait(unittest.TestCase):
    camp = USUnreadable.camp

    def guide(self, t, verdict, **patches):
        ps = [mock.patch.object(NT, "unconfirmed_rows", lambda test: [])] + [mock.patch.object(NT, k, v) for k, v in patches.items()]
        for x in ps:
            x.start()
        try:
            return NT.guide_test(t, [t], verdict=verdict, lessons=set())
        finally:
            for x in ps:
                x.stop()

    def test_geo_hidden_is_a_wait_not_an_owner_call(self):
        g = self.guide(self.camp(), {"gate_status": "UNSCORED", "next_action": "RESTORE_US_GEOGRAPHY_METRIC", "first_failed_kpi": "USR"},
                       _geo_not_measurable=lambda test: True)
        codes = [s["code"] for s in g["steps"]]
        self.assertNotIn("OWNER_CALL_NOT_MEASURABLE", codes)
        self.assertIn("WAIT_PHONE_READ", codes)
        w = next(s for s in g["steps"] if s["code"] == "WAIT_PHONE_READ")
        self.assertFalse(w.get("needs_owner"))
        self.assertEqual("wait", NT.step_lane(w))

    def test_day5_with_only_us_missing_waits_and_keeps_the_read(self):
        v = {"gate_status": "WAIT", "next_action": "ENTER_MISSING_READINGS", "reason": "US% missing on 6 Reels"}
        kw = dict(_day5_due=lambda test: True, _geo_not_measurable=lambda test: False, _geo_owner_call_ready=lambda test: False)
        codes = [s["code"] for s in self.guide(self.camp(), v, **kw)["steps"]]
        self.assertNotIn("DECISION_DUE", codes)
        self.assertEqual(["WAIT_PHONE_READ", "ENTER_READINGS"], codes)
        codes = [s["code"] for s in self.guide(self.camp(views=None, reach=None), v, **kw)["steps"]]
        self.assertIn("DECISION_DUE", codes, "other numbers missing: today's owner call stays")


class RunWait(TA.Autoloop):
    """Through A.run(): Autopilot mode, no US reading -> nothing executed, no question, on record; the reading arrives -> it acts."""

    def go(self, g, us):
        self.x.stop()
        seen = []
        try:
            with mock.patch.object(A, "execute", lambda a: seen.append(a) or "ok"), \
                    mock.patch.object(A, "_qual_read_due", lambda tid: (True, "the last Reel is 60 h old (read at 48 h)")), \
                    mock.patch.object(A, "_us_measured", lambda group: us):
                r = self.run_with(g)
        finally:
            self.x.start()
        return r, seen

    def test_waits_without_asking_then_acts_on_the_reading(self):
        A.sign({}, by="Vincent")
        A.set_mode(True)
        st = A._load(A.STATUS, {"actions": [], "exceptions": {}, "seen": {}, "done": {}})
        st.setdefault("exceptions", {})["camp_r:REPLACE_ACCOUNT:US_HOLD"] = {"n": 7, "id": "camp_r:REPLACE_ACCOUNT:US_HOLD", "test_id": "camp_r",
                                                                             "code": "REPLACE_ACCOUNT", "status": "open", "since": "2026-11-30T00:00:00Z",
                                                                             "question": "Replace, or wait for the phone read? camp_r"}
        A._save(A.STATUS, st)
        mine = ("camp_q", "camp_r", "camp_s")
        g = TA.guide(("camp_q", "account_qualification", "POST_MORE_OR_REVIEW_ACCOUNT", None),
                     ("camp_r", "account_qualification", "REPLACE_ACCOUNT", None),
                     ("camp_s", "usr_repair", "REPLACE_ACCOUNT_USR", None))
        g["production_notes"] = [{"kind": "views_falling", "group": "g1", "acts": "nothing"}]
        r, seen = self.go(g, None)
        self.assertEqual([], seen, "nothing replaced")
        self.assertEqual([], [q for q in r["open_exceptions"] if q.get("test_id") in mine], "no question")
        st = A._load(A.STATUS, {})
        self.assertEqual({"camp_q", "camp_r", "camp_s"}, {w["test_id"] for w in st["waiting"].values()})
        self.assertEqual("resolved", st["exceptions"]["camp_r:REPLACE_ACCOUNT:US_HOLD"]["status"], "the old question closes itself")
        self.assertEqual([{"kind": "views_falling", "group": "g1", "acts": "nothing"}], st["production_notes"]["notes"])
        since = {k: v["since"] for k, v in st["waiting"].items()}
        r, seen = self.go(g, None)   # the next hour: re-checked, still waiting, since kept
        st = A._load(A.STATUS, {})
        self.assertEqual([], seen)
        self.assertEqual(since, {k: v["since"] for k, v in st["waiting"].items()})
        r, seen = self.go(g, 22.0)   # the phone read arrives
        self.assertEqual({"camp_q", "camp_r", "camp_s"}, {a["test_id"] for a in seen})
        self.assertEqual({}, A._load(A.STATUS, {})["waiting"])


# ------------------------------------------------------------------ change 3a: Production windows are not judged
FAIL_WINDOW = {"n": 1, "verdict": "fail", "rate": 0.01, "reach": 9000, "profile_visits": 90, "codes": list("abcdefghi"), "why": "",
               "test_id": "camp_p", "account": "acct", "key": "camp_p:w1", "evidence": {"rule": "R-PROD", "rate": 0.01, "line": 0.025}}


class ProductionNotJudged(unittest.TestCase):
    def test_no_window_verdict_and_no_stop_line_card(self):
        th = {"look": {"why": "x"}, "profile": {"why": "x"}, "production": {"rule": "R-PROD", "window": 9, "wait_h": 72, "max_h": 96, "line": 0.025}}
        with mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"status": "live", "name": "Scarlett"}}}), \
                mock.patch.object(A, "_ladder_nodes", lambda: {"M1": "reel_persona"}), \
                mock.patch.object(A, "thresholds", lambda s: th[s]), mock.patch.object(A, "us_gate_lines", lambda: None), \
                mock.patch.object(A, "kpi_guide_cfg", lambda: None), mock.patch.object(A, "_live", lambda rid: False), \
                mock.patch.object(A, "production_verdicts", lambda mid, t: [dict(FAIL_WINDOW)]):
            groups, report = A._road_groups({})
            self.assertEqual([], [x for x in groups if x.get("stage") == "production"])
            self.assertIsNone(report["M1"]["production"].get("verdict"))
            self.assertIn("volume", report["M1"]["production"]["why"])
            a = A._plan_road({"id": "x", "test_id": "road:M1:production:camp_p", "code": "PRODUCTION_WINDOW"}, {"model": "M1"},
                             {"code": "PRODUCTION_WINDOW", "verdict": dict(FAIL_WINDOW)})
        self.assertIsNone(a, "a stale window verdict never becomes a 'stop this line?' card")


# ------------------------------------------------------------------ change 3c / 3d: one automatic repair, the rest notes
def win(i, below):
    return {"id": f"w{i}", "index": i, "below_on": below, "reels": [], "status": "below" if below else "within", "kpis": {}}


def grp(key, windows):
    return {"key": key, "profile_id": "acct", "handle": "@h", "cluster": "C2", "format": "skit", "windows": windows,
            "review": {"run": 2, "task_id": "t"}, "production_test_ids": ["camp_p"], "reels": []}


PH = {"groups": [grp("g_us", [win(1, ["usr"]), win(2, ["usr"])]), grp("g_mixed", [win(1, ["pvr"]), win(2, ["usr"])]),
                 grp("g_att", [win(1, ["attention"]), win(2, ["attention"])]), grp("g_pvr", [win(1, ["pvr"]), win(2, ["pvr"])])]}


class ProductionSteps(unittest.TestCase):
    def setUp(self):
        self.p = [mock.patch.object(NT, "repair_draft", lambda *a, **k: {"repair_test": {"supersedes_test_id": "camp_p", "profile_id": "acct"}}),
                  mock.patch.object(NT, "us_package_suggestion", lambda c: {}), mock.patch.object(NT, "_desire_of", lambda: {}),
                  mock.patch.object(NT, "pull_ladder", lambda *a, **k: {"review": False, "move_off": []})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_only_the_us_repair_and_only_after_two_us_windows_in_a_row(self):
        self.assertEqual([("PROD_USR_REPAIR", "g_us")], [(s["code"], s.get("group")) for s in NT.production_steps(PH)])

    def test_the_other_outcomes_are_notes_and_views_falling_is_recorded(self):
        notes = NT.production_notes(PH)
        self.assertEqual({("views_falling", "g_att"), ("pvr_low", "g_pvr")}, {(n["kind"], n["group"]) for n in notes})
        for n in notes:
            for k in ("code", "needs_owner", "owner", "bot", "proposal"):
                self.assertNotIn(k, n)

    def test_the_repair_runs_by_itself(self):
        step = NT.production_steps(PH)[0]
        a = A.plan({"test_id": "camp_p", "stage": "production", "account": None, "steps": [step]}, step, A.DEFAULT_RULES)
        self.assertEqual(("repair", "R6", "production_usr_repair"), (a["kind"], a["rule"], a["repair"]))
        self.assertFalse(a.get("owner_call"))


# ------------------------------------------------------------------ change 3b: the one-time check acts
def _state(d: Path, m2_views=2000):
    now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    old = lambda k: (now - timedelta(days=20 - k)).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
    camps = [{"id": "camp_a", "profile_id": "pA", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"}, "baseline": {"median_views": 1500},
              "qualification_read": {"decision": {"value": "PASS"}}, "created": "2026-10-14T13:47:16"},
             {"id": "camp_p", "profile_id": "pA", "ofm_stage": "production", "strategy_cluster": {"id": "C2"}, "created": "2026-10-26T12:46:46",
              "start": "2026-10-26"},
             {"id": "camp_o", "profile_id": "pA", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}, "created": "2026-10-20T10:00:00",
              "production_provenance": "owner_override"},
             {"id": "camp_b", "profile_id": "pB", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"}, "baseline": {"median_views": 1000},
              "qualification_read": {"decision": {"value": "PASS"}}},
             {"id": "camp_q", "profile_id": "pB", "ofm_stage": "production", "strategy_cluster": {"id": "C2"}, "created": "2026-11-01T00:00:00"}]
    posts, reads = [], {"pA": {}, "pB": {}}
    for k in range(12):
        posts.append({"test_id": "camp_p", "profile_id": "pA", "status": "published", "zernio_post_id": f"a{k}", "published_at": old(k)})
        reads["pA"][f"a{k}"] = {"latest": {"views": 131}}
        posts.append({"test_id": "camp_q", "profile_id": "pB", "status": "published", "zernio_post_id": f"b{k}", "published_at": old(k)})
        reads["pB"][f"b{k}"] = {"latest": {"views": m2_views}}
    posts.append({"test_id": "camp_p", "profile_id": "pA", "status": "cancelled", "zernio_post_id": "c1", "published_at": old(13)})
    (d / "campaigns.json").write_text(json.dumps({"campaigns": camps}))
    (d / "reel_posts.json").write_text(json.dumps({"posts": posts}))
    (d / "zernio_reel_reads.json").write_text(json.dumps(reads))
    (d / "models.json").write_text(json.dumps({"accounts": {"pA": {"model": "M1"}, "pB": {"model": "M2"}}}))
    return now, posts


class NotHeld(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.now, _ = _state(self.d)
        self.p = mock.patch.object(PC, "STATE", self.d)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_not_held_is_per_model(self):
        self.assertEqual(["C2"], PC.not_held_for("M1", now=self.now))
        self.assertEqual([], PC.held_for("M1", now=self.now))
        self.assertEqual([], PC.not_held_for("M2", now=self.now), "another model's C2 held: it stays open for her (R-CLUSTER-PER-MODEL)")
        self.assertEqual(["C2"], PC.held_for("M2", now=self.now))
        self.assertEqual([], PC.not_held_for(None, now=self.now))

    def test_rank_never_offers_her_vertical_that_did_not_hold(self):
        import cluster_bank as CB
        import cluster_intelligence as CI
        import job_exclusions as JX
        import market_desire as MD
        import market_trends as MT
        import sheet_picks as SP
        import upstream_switches as UP
        import verticals as V
        data = {"clusters": [{"id": "C2", "evidence_level": "TESTING", "primary_role": "Character"},
                             {"id": "C5", "evidence_level": "MARKET VALIDATED", "primary_role": "Character"}]}
        model = ["M1"]
        held = {"fn": lambda m, now=None: ["C2"] if m == "M1" else []}
        ps = [mock.patch.object(CI, "dataset", lambda: data), mock.patch.object(CB, "model_of_account", lambda pid: model[0]),
              mock.patch.object(CB, "bank_on", lambda: False), mock.patch.object(UP, "on_strict", lambda *a, **k: False),
              mock.patch.object(JX, "clusters", lambda: []), mock.patch.object(NT, "_hold_old", lambda m=None: set()),
              mock.patch.object(V, "finish_on", lambda name: False), mock.patch.object(MD, "annotate", lambda out: None),
              mock.patch.object(MT, "annotate_heat", lambda out: None), mock.patch.object(SP, "annotate_rank", lambda *a, **k: None),
              mock.patch.object(PC, "not_held_for", lambda m, now=None: held["fn"](m, now), create=True)]
        for x in ps:
            x.start()
        try:
            ids = [x["cluster_id"] for x in NT.rank_clusters("pX", [], None, set())]
            self.assertEqual(["C5"], ids, "C2 did not hold for M1: never her Stage A pick again")
            model[0] = "M2"
            self.assertEqual({"C2", "C5"}, {x["cluster_id"] for x in NT.rank_clusters("pX", [], None, set())})

            def boom(m, now=None):
                raise OSError("unreadable")
            held["fn"], model[0] = boom, "M1"
            self.assertEqual([], NT.rank_clusters("pX", [], None, set()), "unreadable check = hold, never a re-test")
            self.assertIn("pos_confirm", NT.RANK_HOLD or "")
        finally:
            for x in ps:
                x.stop()


# ------------------------------------------------------------------ change 6: POS fit counts only verticals that held
def rs(cluster, version, n, pvr, us=40, read72=True):
    return [{"cluster": cluster, "version": version, "us_pct": us, "reach": 1000, "profile_visits": round(pvr * 1000), "read_72h": read72}
            for _ in range(n)]


class PosFit(unittest.TestCase):
    def test_only_held_verticals_count(self):
        g = PR.diag_grid(rs("C5", 1, 9, 0.03) + rs("C2", 1, 9, 0.03))
        self.assertEqual("fits", PR.diagnose(g, [1])["verdict"], "no held list = as before")
        d = PR.diagnose(g, [1], held={"C5"})
        self.assertEqual(("wait", ["C2"]), (d["verdict"], d.get("not_counted")))
        d = PR.diagnose(g, [1], held=set())
        self.assertEqual("wait", d["verdict"])
        self.assertIn("did not hold", d["why"])
        self.assertEqual("fits", PR.diagnose(g, [1], held={"C2", "C5"})["verdict"])
        low = PR.diag_grid(rs("C5", 1, 9, 0.03) + rs("C2", 1, 9, 0.01))
        self.assertNotEqual("fits", PR.diagnose(low, [1], held={"C2", "C5"})["verdict"], "still needs profile visits 2.5%+ (R-FIT-LADDER)")

    def test_diag_live_reads_the_production_check(self):
        m = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "accounts": [{"profile_id": "A", "from_day": "2026-10-01", "until_day": None}]}]}}
        lin = [{"profile_id": "A", "reel_url": f"https://www.instagram.com/reel/R{i}/", "strategy_cluster_id": "C5" if i % 2 else "C2",
                "published_at": f"2026-11-{1 + i:02d}T00:00:00Z"} for i in range(18)]
        ev = {f"R{i}": {"readings": [{"us_pct": 35, "profile_visits": 30, "reach": 1000, "status": "current"}]} for i in range(18)}
        with mock.patch.object(PC, "held_for", lambda mid, now=None: ["C5"], create=True):
            out = PR.diag_live("M1", m, ["A"], {"C5", "C2"}, lineage=lin, evidence=ev, today="2026-11-30")
        self.assertEqual("wait", out["diagnosis"]["verdict"], out["diagnosis"])
        self.assertEqual(["C2"], out["diagnosis"].get("not_counted"))
        with mock.patch.object(PC, "held_for", lambda mid, now=None: ["C2", "C5"], create=True):
            out = PR.diag_live("M1", m, ["A"], {"C5", "C2"}, lineage=lin, evidence=ev, today="2026-11-30")
        self.assertEqual("fits", out["diagnosis"]["verdict"], out["diagnosis"])


# ------------------------------------------------------------------ change 7: the card shows the posting test and real posts
CARD_TESTS = [{"id": "camp_0011", "profile_id": "P", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"}, "created": "2026-11-30T00:00:00",
               "qualification_read": {"decision": {"value": "PASS"}}},
              {"id": "camp_0015", "profile_id": "P", "ofm_stage": "production", "strategy_cluster": {"id": "C2"}, "created": "2026-10-26T12:46:46"},
              {"id": "camp_0016", "profile_id": "P", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}, "created": "2026-10-27T17:03:12"}]
CARD_POSTS = ([{"test_id": "camp_0015", "status": "published", "published_at": f"2026-11-{d:02d}T23:15:00Z"} for d in (27, 28, 29, 30)]
              + [{"test_id": "camp_0015", "status": "cancelled", "published_at": "2026-11-30T23:59:00Z"},
                 {"test_id": "camp_0015", "status": "published", "kind": "bonus", "published_at": "2026-12-01T00:10:00Z"},
                 {"test_id": "camp_0016", "status": "published", "published_at": "2026-11-29T00:46:19Z"}])
CARD_ROWS = [{"id": "camp_0015", "profile_id": "P", "window": "day 32 of posting · health window 3 of 9 Reels mature", "why": "Waiting to mature: 3 of 9",
              "verdict_word": "Not yet"},
             {"id": "camp_0016", "profile_id": "P", "window": "day 3 of posting · health window 0 of 9 Reels mature", "why": "Waiting to mature: 0 of 9",
              "verdict_word": "Not yet"}]


class BoardCard(unittest.TestCase):
    def test_the_production_card_is_the_posting_test_with_its_own_read_and_real_posts(self):
        import cluster_choice as CC
        import conquer_view as CV
        import market_bot as MB
        import market_desire as MD
        import models as M
        import state as S
        files = {"reel_posts.json": {"posts": CARD_POSTS}}
        ps = [mock.patch.object(M, "load", lambda: {}),
              mock.patch.object(M, "accounts", lambda d=None: [{"profile_id": "P", "handle": "scarlett.isz.rose", "model": "M1", "platform": "instagram"}]),
              mock.patch.object(CV, "stage_board", lambda now=None: {"columns": [{"key": "production", "items": [{"ref": "P"}]}]}),
              mock.patch.object(S, "get_campaigns", lambda: [dict(t) for t in CARD_TESTS]), mock.patch.object(CC, "_read", lambda: {}),
              mock.patch.object(CC, "_clusters", lambda: {}), mock.patch.object(MB, "view", lambda: {"bets": []}),
              mock.patch.object(MD, "desire_rows", lambda: {}), mock.patch.object(TB, "_tests_report", lambda: {"ongoing": CARD_ROWS}),
              mock.patch.object(TB, "_load", lambda name, default: files.get(name, default))]
        for x in ps:
            x.start()
        try:
            lane = TB.build("M1")["lanes"][0]
        finally:
            for x in ps:
                x.stop()
        t = lane["test"]
        self.assertEqual("camp_0015", t["id"], "the Production test that is posting, not the passed Stage A test")
        self.assertIn("day 32 of posting", t["window"], "its own read, never camp_0016's")
        self.assertNotIn("day 3 of posting", t["window"])
        self.assertTrue(t["window"].startswith("4 Reels posted, last 11-30"), t["window"])
        self.assertEqual({"n": 4, "last": "2026-11-30"}, t["posted"])

    def test_the_ladder_shows_the_posts(self):
        flight = {"production": [{"model": "M1", "name": "Scarlett", "cluster": "C2", "mature": 3, "mature_total": 9, "us": 25.5, "pvr": 1.4,
                                  "window": "19 Reels posted, last 11-30 · day 32 of posting · health window 3 of 9 Reels mature"}],
                  "stage_a": [], "accounts": {"rows": []}, "positioning": []}
        lad = PL.ladder({"id": "M1", "name": "Scarlett", "status": "live", "offer_source": "business_state"}, {}, flight, [], {}, "Vincent")
        prod = next(s for s in lad["steps"] if s["key"] == "production")
        self.assertIn("19 Reels posted", prod["sub"])


# campaign "created" stamps carry no offset: host-local time (campaign creation writes time.strftime)
LOCAL_START = datetime(2026, 10, 26, 12, 46, 46).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RoadRecords(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.now, self.posts = _state(self.d)
        self.lads = [TMR.lad("M1", TMR.PROD, flow={"node": "reel_persona", "strip": "pos", "ladder": "position"})]
        self.ps = [mock.patch.object(MR, "STATE", self.d), mock.patch.object(TM, "STATE", self.d), mock.patch.object(PC, "STATE", self.d),
                   mock.patch.object(MR, "_now", lambda: self.now), mock.patch.object(MR, "_ladders", lambda: self.lads)]
        for x in self.ps:
            x.start()
        PC._MODEL_CACHE.clear() if hasattr(PC, "_MODEL_CACHE") else None

    def tearDown(self):
        for x in self.ps:
            x.stop()
        self.tmp.cleanup()

    def test_since_is_the_day_she_reached_the_step(self):
        r = MR.build()["models"]["M1"]
        self.assertEqual((LOCAL_START, "entered"), (r["since"], r["since_is"]), "her first Production test (an override does not count)")

    def test_a_first_seen_record_gets_the_real_date(self):
        (self.d / "model_road.json").write_text(json.dumps({"models": {"M1": {"step": "reel_persona", "since": "2026-11-28T09:55:40Z",
                                                                                "since_is": "first seen"}}}))
        r = MR.build()["models"]["M1"]
        self.assertEqual((LOCAL_START, "entered"), (r["since"], r["since_is"]))

    def test_gate_linked_to_her_posting_production_test(self):
        g = MR.build()["models"]["M1"]["gate"]
        ninth = sorted(p["published_at"] for p in self.posts if p["test_id"] == "camp_p" and p["status"] == "published")[8]
        want = (datetime.strptime(ninth, "%Y-%m-%dT%H:%M:%SZ") + timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(("camp_p", want), (g.get("test"), g["date"]))
        self.assertIn("did not hold", g["why"])

    def test_no_records_no_change(self):
        for f in ("campaigns.json", "reel_posts.json", "models.json"):
            (self.d / f).unlink()
        r = MR.build()["models"]["M1"]
        self.assertEqual((r["since"], r["since_is"]), ("2026-12-01T12:00:00Z", "first seen"))
        self.assertIsNone(r["gate"]["date"])
        self.assertNotIn("test", r["gate"])


# ------------------------------------------------------------------ change 4: one change per persona try (the fallback card too)
class LookOneChange(unittest.TestCase):
    def test_the_fallback_card_asks_for_one_change(self):
        v = {"verdict": "fail", "key": "v3", "version": 3, "why": "x", "evidence": {"rule": "R-PERSONA-TEST"}}
        with mock.patch.object(A, "_pick", lambda stage, mid, v: {"rule_live": False}), \
                mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"name": "Scarlett"}}}):
            a = A._plan_road({"id": "x", "test_id": "road:M1:look", "code": "LOOK_VERDICT"}, {"model": "M1"},
                             {"code": "LOOK_VERDICT", "verdict": v})
        opt = a["proposal"]["option"]
        self.assertIn("ONE change", opt)
        self.assertNotIn("outfit and hair", opt)
        self.assertIn("never both", a["proposal"]["details"])


def load_tests(loader, tests, pattern):
    """Only this file's tests (RunWait borrows test_autoloop's fixture, not its tests)."""
    suite = unittest.TestSuite()
    for cls in (USWait, USUnreadable, GuideWait, ProductionNotJudged, ProductionSteps, NotHeld, PosFit, BoardCard, RoadRecords, LookOneChange):
        suite.addTests(loader.loadTestsFromTestCase(cls))
    for name in sorted(n for n in RunWait.__dict__ if n.startswith("test_")):
        suite.addTest(RunWait(name))
    return suite


if __name__ == "__main__":
    unittest.main()
