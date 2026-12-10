"""ap1128 builder K: the hourly autopilot (core/autoloop.py) per model and per stage, its shadow record, and the road's new verdict
steps (Look, Profile, Production). Rules K1-K5 are in the autoloop section "ap1128 builder K". Each is broken once here.
Run: .venv/bin/python -m unittest tests.test_autoloop_k_1128
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import autopilot_scope as SC  # noqa: E402
import autopilot_shadow as SH  # noqa: E402
import change_log as CL  # noqa: E402
import iterate_view as IV  # noqa: E402
import test_meta as TM  # noqa: E402
from tests import test_autoloop as TA  # noqa: E402

sys.path.insert(0, str(ROOT / "core"))   # modules that put their own core/ first must not shadow this tree's (staging copies)
guide = TA.guide
REAL_MODEL_OF = A._model_of

R_PROD = {"id": "R-PROD", "value": 72, "text": "Production / Stage B: volume. 9-Reel windows read at 72-96 h; profile-visit rate 2.5%+ is "
                                              "the positioning test."}
R_FIT = {"id": "R-FIT-LADDER", "value": None, "text": "PMF ... 3 Profile fit (bio-link taps 30%+ of profile visits on 200+ visits; "
                                                       "variables in order: profile grid, highlights, bio CTA, avatar, Stories, pinned Reels); 4 Desire"}
R_PERSONA = {"id": "R-PERSONA-TEST", "value": {"usr_line": 30, "cell_need": 9}, "text": "..."}


# fix1201: on Nov 30 05:20 UTC this file wrote two fake verdicts into the LIVE state/iteration_tries.json (A.run -> _close_tries ->
# iterate_view.close_try kept its real STATE). Every state path these tests reach now points at a temp dir (Base.setUp), and while this
# module runs any open-for-write, os.open-for-write, replace or rename under the real state/ is refused and recorded: the test that
# tried it fails in tearDown, so a new code path that reaches live state is caught the first time, never written.
LIVE_STATE = (ROOT / "state").resolve()
_GUARD, LIVE_WRITES = [], []


def _is_live(path) -> bool:
    try:
        p = Path(os.fsdecode(path)).resolve()
    except (TypeError, ValueError, OSError):
        return False
    return p == LIVE_STATE or LIVE_STATE in p.parents


def setUpModule():
    import builtins
    real_open, real_os_open, real_replace, real_rename = builtins.open, os.open, os.replace, os.rename
    wflags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def refuse(what, path):
        LIVE_WRITES.append(f"{what} {path}")
        raise PermissionError(f"test tried to write live state: {what} {path}")

    def g_open(file, mode="r", *a, **k):
        if isinstance(file, (str, bytes, os.PathLike)) and set(str(mode)) & set("wax+") and _is_live(file):
            refuse(f"open({mode!r})", file)
        return real_open(file, mode, *a, **k)

    def g_os_open(path, flags, *a, **k):
        if flags & wflags and _is_live(path):
            refuse("os.open", path)
        return real_os_open(path, flags, *a, **k)

    def g_move(fn, name):
        def inner(src, dst, *a, **k):
            if _is_live(dst) or _is_live(src):
                refuse(name, dst)
            return fn(src, dst, *a, **k)
        return inner
    _GUARD[:] = [mock.patch("builtins.open", g_open), mock.patch("io.open", g_open), mock.patch("os.open", g_os_open),
                 mock.patch("os.replace", g_move(real_replace, "os.replace")), mock.patch("os.rename", g_move(real_rename, "os.rename"))]
    for x in _GUARD:
        x.start()


def tearDownModule():
    for x in reversed(_GUARD):
        x.stop()


class NoLiveWrites(unittest.TestCase):
    def tearDown(self):
        hit, LIVE_WRITES[:] = list(LIVE_WRITES), []
        super().tearDown()
        self.assertEqual([], hit, "a test reached the LIVE state/ directory (refused, not written)")


def table(*extra):
    rows = {r["id"]: r for r in (R_PROD, R_FIT) + tuple(extra)}
    return lambda rid: rows.get(rid)


class Base(NoLiveWrites):
    """test_autoloop's fixtures (borrowed, not its tests), plus: a real test_meta, a real scope file and a real shadow file, all in
    a temp dir (fix1201: and the iteration tries file of iterate_view, which A.run reaches through _close_tries / _record_pick)."""
    run_with = TA.Autoloop.run_with

    def setUp(self):
        TA.Autoloop.setUp(self)
        self.d = Path(tempfile.mkdtemp())
        (self.d / "models.json").write_text(json.dumps({"models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live"},
                                                                   "M2": {"id": "M2", "name": "Vivian", "status": "live"}}}))
        self.road_writes = []
        self.k = [mock.patch.object(SC, "STATE", self.d), mock.patch.object(SH, "STATE", self.d), mock.patch.object(TM, "STATE", self.d),
                  mock.patch.object(IV, "STATE", self.d), mock.patch.object(CL, "STATE", self.d),
                  # SC.set_mode logs a change row whose metric read (job_failures.funnel -> review_queue.build) rebuilds the LIVE
                  # review queue cache under its lock and reads the live bridge queue: no metric on these rows
                  mock.patch.object(CL, "read", lambda metric: (None, None)),
                  mock.patch.object(A, "_model_of", REAL_MODEL_OF),
                  mock.patch.object(A, "_real_run", lambda: True),
                  mock.patch.object(A, "_road_write", lambda: self.road_writes.append(1)),
                  mock.patch.object(A, "_sweep_meta", lambda: None),
                  mock.patch.object(A, "_table_rule", table()),
                  mock.patch.object(A, "us_guard_on", lambda: False),
                  # verdicts5 (Dec 1): an unknown US share is now always a wait, so these replace flows get a measured share
                  # (the wait has its own tests: test_verdicts5_1201, test_autoloop_usguard_1128)
                  mock.patch.object(A, "_us_measured", lambda group: 25.0)]
        for x in self.k:
            x.start()
        for t in ("camp_1", "camp_2", "camp_3"):
            TM.stamp(t, model="M1", by="test")

    def tearDown(self):
        for x in self.k:
            x.stop()
        TA.Autoloop.tearDown(self)
        super().tearDown()

    def shadow(self):
        return [json.loads(x) for x in (self.d / "autopilot_shadow.jsonl").read_text().splitlines()] \
            if (self.d / "autopilot_shadow.jsonl").exists() else []

    def away(self):
        A.sign({}, by="Vincent")
        A.set_mode(True, by="Vincent")


class Scope(Base):
    def test_k1_default_scope_acts_as_today(self):
        self.away()
        self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None), ("camp_2", "stage_a", "QUALIFY_READY", None)))
        self.assertEqual(["camp_1:QUALIFY_READY", "camp_2:QUALIFY_READY"], self.ran)

    def test_k1_unknown_model_is_manual(self):
        self.away()
        r = self.run_with(guide(("camp_9", "stage_a", "QUALIFY_READY", None)))   # camp_9 has no test_meta row
        self.assertEqual([], self.ran, "a test with no model never acts")
        q = next(e for e in r["open_exceptions"] if e["id"] == "camp_9:QUALIFY_READY")
        self.assertIn("stage_a is manual for an unknown model", q["question"])

    def test_k1_manual_cell_asks_and_his_yes_acts(self):
        self.away()
        SC.set_mode("M1", "stage_a", "manual", "Vincent")
        g = guide(("camp_2", "stage_a", "QUALIFY_READY", None))
        r = self.run_with(g)
        self.assertEqual([], self.ran)
        q = next(e for e in r["open_exceptions"] if e["id"] == "camp_2:QUALIFY_READY")
        self.assertEqual("yes = record PASS", q["recommendation"])
        A.answer(q["n"], "yes", by="owner (dashboard)")
        self.run_with(g)
        self.assertEqual(["camp_2:QUALIFY_READY"], self.ran, "Vincent's own yes carries it out")

    def test_k1_shadow_cell_asks_too(self):
        self.away()
        SC.set_mode("M1", "qualification", "shadow", "Vincent")
        self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None)))
        self.assertEqual([], self.ran)

    def test_k1_scope_is_per_model(self):
        self.away()
        TM.stamp("camp_3", model="M1", by="test")
        TM.stamp("camp_4", model="M2", by="test")
        SC.set_mode("M2", "stage_a", "manual", "Vincent")
        self.run_with(guide(("camp_3", "stage_a", "QUALIFY_READY", None), ("camp_4", "stage_a", "QUALIFY_READY", None)))
        self.assertEqual(["camp_3:QUALIFY_READY"], self.ran)

    def test_k1_r6_production_keeps_running_until_vincent_sets_the_cell(self):
        self.away()
        g = guide(("camp_2", "production_usr_repair", "PROD_USR_REPAIR", {"draft": {}}))
        self.run_with(g)
        self.assertEqual(["camp_2:PROD_USR_REPAIR"], self.ran, "signed R6 at the default scope: as today")
        SC.set_mode("M1", "production", "manual", "Vincent")
        st = A._load(A.STATUS, {}); st["done"] = {}; A._save(A.STATUS, st)
        self.ran.clear()
        self.run_with(g)
        self.assertEqual([], self.ran, "once Vincent sets the production cell, his setting wins")

    def test_k1_signed_steps_at_a_production_stage_stay_as_today(self):
        self.away()
        TM.stamp("camp_5", model="M1", by="test")
        TM.stamp("camp_6", model="M1", by="test")
        self.run_with(guide(("camp_5", "production", "REPLACE_ACCOUNT", None), ("camp_6", "stage_b", "CHOOSE_CLUSTER", None)))
        self.assertEqual(["camp_5:REPLACE_ACCOUNT", "camp_6:CHOOSE_CLUSTER"], self.ran)

    def test_k1_effective_carries_the_scope(self):
        eff = A.write_effective()
        self.assertEqual("manual", eff["scope"]["unknown"])
        self.assertEqual("auto", eff["scope"]["models"]["M1"]["stage_a"]["mode"])
        self.assertEqual("manual", eff["scope"]["models"]["M1"]["look"]["mode"])


class Shadow(Base):
    def test_k2_one_line_per_decision_acted_or_asked(self):
        self.away()
        SC.set_mode("M1", "stage_a", "manual", "Vincent")
        g = guide(("camp_1", "account_qualification", "QUALIFY_READY", None), ("camp_2", "stage_a", "QUALIFY_READY", None))
        self.run_with(g)
        self.run_with(g)
        lines = self.shadow()
        self.assertEqual(2, len(lines), lines)
        acted = next(x for x in lines if x["stage"] == "qualification")
        asked = next(x for x in lines if x["stage"] == "stage_a")
        self.assertTrue(acted["agree"])
        self.assertEqual(("decide:QUALIFY", "decide:QUALIFY"), (acted["would_do"], acted["did"]))
        self.assertTrue(asked["did"].startswith("asked Vincent (Q"))
        self.assertEqual("manual", asked["evidence"]["mode"])
        self.assertEqual("because", asked["evidence"]["why"])

    def test_k2_dry_run_writes_no_line(self):
        self.away()
        import next_test as NT
        with mock.patch.object(NT, "guide", lambda: guide(("camp_1", "account_qualification", "QUALIFY_READY", None))):
            A.run(dry=True)
        self.assertEqual([], self.shadow())
        self.assertEqual([], self.road_writes, "the road copy is written by real runs only")

    def test_road_copy_written_each_real_run(self):
        self.run_with(guide())
        self.assertEqual([1], self.road_writes)


class Thresholds(Base):
    def test_k3_numbers_come_from_the_rule_table(self):
        self.assertEqual({"rule": "R-PROD", "window": 9, "wait_h": 72, "max_h": 96, "line": 0.025}, A.thresholds("production"))
        p = A.thresholds("profile")
        self.assertEqual((0.30, 200), (p["line"], p["need"]))
        self.assertEqual("profile grid", p["order"][0])
        self.assertIn("not in force", A.thresholds("look")["why"], "R-PERSONA-TEST is pending: the Look step holds")
        with mock.patch.object(A, "_table_rule", table(R_PERSONA)):
            self.assertEqual({"rule": "R-PERSONA-TEST", "line": 30.0, "need": 9, "wait_h": 72}, A.thresholds("look"))

    def test_k3_unreadable_rule_words_hold(self):
        bad = dict(R_PROD, text="Production: volume.")
        with mock.patch.object(A, "_table_rule", lambda rid: bad if rid == "R-PROD" else None):
            self.assertIn("why", A.thresholds("production"))
            self.assertIn("why", A.thresholds("profile"))



class Reads(unittest.TestCase):
    def test_k3_profile_needs_its_sample_and_both_numbers(self):
        rows = [{"profile_visits": 120, "link_visits_utc": 30}, {"profile_visits": None, "link_visits_utc": 500},
                {"profile_visits": 70, "link_visits_utc": None}]
        r = A.profile_read(rows, 0.30, 200)
        self.assertIsNone(r["verdict"], "120 joined visits < 200: no verdict")
        rows.append({"profile_visits": 100, "link_visits_utc": 70})
        self.assertEqual("pass", A.profile_read(rows, 0.30, 200)["verdict"])   # 100 / 220
        rows.append({"profile_visits": 300, "link_visits_utc": 0})
        self.assertEqual("fail", A.profile_read(rows, 0.30, 200)["verdict"])

    def test_k3_production_only_complete_read_windows(self):
        good = [{"code": f"c{i}", "reach": 1000, "profile_visits": 30} for i in range(9)]
        self.assertEqual(["pass"], [w["verdict"] for w in A.prod_window_read(good, 9, 0.025)])
        self.assertEqual([], A.prod_window_read(good[:8], 9, 0.025), "8 Reels: no window yet")
        unread = good[:8] + [{"code": "c8", "reach": 1000, "profile_visits": None}]
        self.assertEqual([None], [w["verdict"] for w in A.prod_window_read(unread, 9, 0.025)])
        low = [dict(r, profile_visits=10) for r in good]
        self.assertEqual(["fail"], [w["verdict"] for w in A.prod_window_read(low, 9, 0.025)])

    def test_k3_look_waits_for_its_sample_and_its_read_age(self):
        import persona_reads as PR
        m = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {}}, {"n": 2, "half": "reel", "fields": {}}]}}
        stamps, lineage, ev = {"stamps": {}}, [], {}

        def reel(i, arm, us, pv, age):
            aid = f"au{arm}{i}"
            stamps["stamps"][aid] = {"model": "M1", "test_version": 2, "arm": arm, "cluster": "C2", "ec_id": aid, "test_id": "t", "at": "2026-11-20T00:00:00Z"}
            lineage.append({"execution_concept_id": aid, "test_id": "t", "reel_url": f"https://www.instagram.com/reel/{aid}/"})
            ev[aid] = {"readings": [{"us_pct": us, "profile_visits": pv, "reach": 1000, "read_age_hours": age, "status": "current"}]}
        for i in range(9):
            reel(i, "current", 40, 30, 80)
            reel(i, "new", 31, 50, 80)
        kw = dict(stamps=stamps, lineage=lineage, served={}, today="2026-11-28")
        self.assertEqual("fail", PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, **kw)["verdict"], "US share of the new look did not hold")
        ev2 = {k: {"readings": [dict(v["readings"][0], read_age_hours=50)]} for k, v in ev.items()}
        self.assertIsNone(PR.look_verdict("M1", m, 30, 9, 72, evidence=ev2, **kw)["verdict"], "reads younger than 72 h do not count")
        self.assertIsNone(PR.look_verdict("M1", m, 30, 10, 72, evidence=ev, **kw)["verdict"], "9 of 10: no verdict")


def road(stage, verdict, **v):
    code = {"look": "LOOK_VERDICT", "profile": "PROFILE_VERDICT", "production": "PRODUCTION_WINDOW"}[stage]
    return {"test_id": f"road:M1:{stage}", "stage": stage, "model": "M1", "account": v.get("account"),
            "steps": [{"code": code, "verdict": {"verdict": verdict, "key": v.pop("key", "v2"), **v}, "why": "read"}]}


class RoadPlan(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"name": "Scarlett"}}})
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def plan(self, g):
        return A.plan(g, g["steps"][0], A.DEFAULT_RULES)

    def test_moves(self):
        self.assertEqual("road_pass", self.plan(road("look", "pass"))["kind"])
        sw = self.plan(road("look", "fail", swap_to=1, version=2))
        self.assertEqual(("look_swap", 1), (sw["kind"], sw["to_version"]))
        new = self.plan(road("look", "fail", swap_to=None, version=2))
        self.assertEqual("proposal", new["kind"])
        self.assertTrue(new["always_proposal"])
        prof = self.plan(road("profile", "fail", key="from-2026-11-01", order=["profile grid", "highlights"], fails_before=1))
        self.assertEqual("coo_item", prof["kind"])
        self.assertIn("highlights", prof["item"]["title"], "the second fail changes the next lever in the rule's order")
        txt = prof["item"]["title"] + prof["item"]["details"]
        self.assertFalse(any(ch.isdigit() for ch in txt) or "%" in txt, "Elle's item carries no numbers")
        kill = self.plan(road("production", "fail", key="camp_15:w1", test_id="camp_15", account="ig_x", n=1,
                              evidence={"rate": 0.01, "line": 0.025, "rule": "R-PROD"}))
        self.assertEqual("proposal", kill["kind"])
        self.assertEqual("road:M1:production:camp_15:w1:fail", kill["id"])
        self.assertEqual("road_pass", self.plan(road("production", "pass", key="camp_15:w1"))["kind"])
        self.assertIsNone(self.plan(road("profile", None)), "no verdict = no step")


class RoadRun(Base):
    def setUp(self):
        super().setUp()
        self.cards = {}

        def fake_log(**kw):   # problems.log's own rule: one problem per key forever
            hit = self.cards.get(kw["key"])
            if hit:
                return {"problem": hit, "existing": True}
            self.cards[kw["key"]] = {"id": f"p{len(self.cards) + 1}", **kw}
            return {"problem": self.cards[kw["key"]]}
        import problems as P
        self.k2 = [mock.patch.object(P, "log", fake_log), mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"name": "Scarlett"}}})]
        for x in self.k2:
            x.start()
        self.x.stop()   # the real execute for the road kinds
        self.x = mock.patch.object(A, "execute", self.exec_)
        self.x.start()

    def exec_(self, a):
        self.ran.append(a["id"])
        if a["kind"] in ("proposal", "coo_item", "road_pass"):
            return A._owner_proposal(a) if a["kind"] == "proposal" else (A._coo_item(a) if a["kind"] == "coo_item" else "pass")
        return "ok"

    def tearDown(self):
        for x in self.k2:
            x.stop()
        super().tearDown()

    def run_road(self, *groups):
        with mock.patch.object(A, "_road_groups", lambda st=None: (list(groups), {})):
            return self.run_with(guide())

    def test_look_fail_swap_waits_for_the_look_cell(self):
        self.away()
        r = self.run_road(road("look", "fail", swap_to=1, version=2))
        self.assertEqual([], self.ran, "look is manual by default: the swap is Vincent's question")
        self.assertTrue(any("switch Scarlett back" in e["question"] for e in r["open_exceptions"]))
        SC.set_mode("M1", "look", "auto", "Vincent", override="test")
        self.run_road(road("look", "fail", swap_to=1, version=2))
        self.assertEqual(["road:M1:look:v2:fail"], self.ran)

    def test_k4_proposals_go_out_in_every_mode_once(self):
        self.away()
        # verdicts5 (Vincent 2026-12-01): a Production window is never judged, so it makes no "stop this line?" card any more
        p = road("production", "fail", key="camp_15:w1", test_id="camp_15", account="ig_x", n=1, evidence={"rate": 0.01, "line": 0.025})
        self.run_road(p)
        self.assertEqual({}, self.cards, "verdicts5: no stop-line card")
        # the proposal under test is now the look's: no approved look left to switch back to (the old way, picker rule off)
        g = road("look", "fail", version=2)
        with mock.patch.object(A, "_pick", lambda stage, mid, v: {"rule_live": False}):
            self.run_road(g)
            self.run_road(g)
        self.assertEqual(1, len(self.cards), "K5: one card")
        c = next(iter(self.cards.values()))
        self.assertEqual(("ceo", "decision"), (c["owner"], c["kind"]))
        self.assertIn("Default: keep as is (hold) by", c["details"])
        self.assertTrue(c["asks_for"][-1].lower().startswith("keep as is"))

    def test_k5_no_double_verdict(self):
        self.away()
        SC.set_mode("M1", "look", "auto", "Vincent", override="test")
        g = road("look", "fail", swap_to=1, version=2)
        for _ in range(3):
            self.run_road(g)
        self.assertEqual(["road:M1:look:v2:fail"], self.ran, "three runs, one verdict acted on")

    def test_k5_no_double_card_even_if_the_run_forgets_it_did_it(self):
        self.away()
        g = road("look", "fail", version=2)   # verdicts5: was a Production window fail (no longer judged); a look proposal card now
        with mock.patch.object(A, "_pick", lambda stage, mid, v: {"rule_live": False}):
            self.run_road(g)
            st = A._load(A.STATUS, {}); st["done"] = {}; A._save(A.STATUS, st)   # a restart lost the run's memory
            self.run_road(g)
        self.assertEqual(2, len(self.ran))
        self.assertEqual(1, len(self.cards), "the card key holds even when the run's own memory is gone")

    def test_fix1201_tries_land_in_the_temp_state_dir(self):
        self.away()
        SC.set_mode("M1", "profile", "auto", "Vincent", override="test")
        with mock.patch.object(IV, "RULE_HOOK", lambda rid: {"id": rid}):   # the step's rule in force: close_try writes
            self.run_road(road("profile", "fail", key="from-2026-11-01", order=["profile grid"], fails_before=0))
        v = json.loads((self.d / "iteration_tries.json").read_text())["verdicts"]
        self.assertEqual(["M1:profile:from-2026-11-01"], list(v), "the judge's verdict went to the temp state dir")

    def test_profile_fail_is_one_item_for_elle(self):
        self.away()
        SC.set_mode("M1", "profile", "auto", "Vincent", override="test")
        self.run_road(road("profile", "fail", key="from-2026-11-01", order=["profile grid"], fails_before=0))
        c = next(iter(self.cards.values()))
        self.assertEqual("coo", c["owner"])


class Rules(Base):
    def test_rules_not_in_force_change_nothing(self):
        plan = lambda code, stage, prop=None: A.plan({"test_id": "camp_2", "stage": stage, "account": "a"},
                                                     {"code": code, "proposal": prop or {}}, A.DEFAULT_RULES)
        with mock.patch.object(A, "_fix_size", lambda tid: None):
            self.assertEqual("repair", plan("USR_REPAIR", "stage_a")["kind"])
        self.assertEqual("v2", plan("QUALIFICATION_V2", "account_qualification")["kind"])
        self.assertEqual(("decide", "REPLACE"), tuple(plan("REPLACE_ACCOUNT", "account_qualification")[k] for k in ("kind", "value")))

    def test_d5_rules_in_force(self):
        live = table({"id": A.NO_REPAIR_RULE}, {"id": A.NO_V2_RULE}, {"id": A.REPLACE_PROPOSAL_RULE})
        plan = lambda code, stage: A.plan({"test_id": "camp_2", "stage": stage, "account": "a"}, {"code": code, "proposal": {}}, A.DEFAULT_RULES)
        with mock.patch.object(A, "_table_rule", live):
            self.assertEqual("park", plan("USR_REPAIR", "stage_a")["kind"], "a Stage A fail swaps the cluster")
            # acctfail-1201 (Vincent 2026-12-01 "Its not suppose to ask me ... if it fail, it prompt elle"): no V2, and the replace
            # records itself even with R-REPLACE-PROPOSAL in the table (the new rules: tests/test_acct_fail_1201.py)
            v2 = plan("QUALIFICATION_V2", "account_qualification")
            self.assertEqual(("decide", "REPLACE"), (v2["kind"], v2["value"]), "no V2: the replace records itself")
            rp = plan("REPLACE_ACCOUNT", "account_qualification")
            self.assertEqual(("decide", "REPLACE"), (rp["kind"], rp["value"]))
            self.assertEqual("operator", plan("REPLACE_ACCOUNT_USR", "usr_repair")["kind"])

    def test_replace_in_autopilot_mode_records_itself(self):   # acctfail-1201: was ..._proposal_..._never_replaces (rule overridden)
        self.away()
        with mock.patch.object(A, "_table_rule", table({"id": A.REPLACE_PROPOSAL_RULE})):
            self.run_with(guide(("camp_1", "account_qualification", "REPLACE_ACCOUNT", None)))
        self.assertEqual(["camp_1:REPLACE_ACCOUNT"], self.ran)


class Stamp(NoLiveWrites):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(TM, "STATE", self.d)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def test_k5_new_test_stamped_once_with_its_source_model(self):
        import auto_tests as AT
        import rules_of_record as RR
        import state as S
        TM.stamp("camp_10", model="M1", by="test")
        self.p.append(mock.patch.object(RR, "load", lambda: {"version": "test-v"}))
        self.p[-1].start()
        camp = {"id": "camp_11", "ofm_stage": "stage_a", "test_design": {"reels": 6}}
        with mock.patch.object(S, "get_campaign", lambda tid: camp if tid == "camp_11" else None):
            AT.stamp_new("camp_11", "autoloop", "camp_10")
            AT.stamp_new("camp_11", "autoloop", "camp_10")
        row = json.loads((self.d / "test_meta.json").read_text())["tests"]["camp_11"]
        self.assertEqual(("M1", 6, 48.0), (row["model"], row["sample"], row["wait_h"]))
        self.assertFalse(row.get("log"), "the second stamp changed nothing")

    def test_unknown_model_stays_unstamped(self):
        import auto_tests as AT
        import cluster_bank as CB
        import state as S
        with mock.patch.object(S, "get_campaign", lambda tid: {"id": tid, "ofm_stage": "stage_a"}), \
                mock.patch.object(CB, "model_of_test", lambda t, accs: None):
            self.assertIsNone(AT.stamp_new("camp_12", "autoloop"))
        self.assertEqual({"model": None}, TM.of("camp_12"))

    def test_k5_v2_twice_is_one_test(self):
        import funnels as F
        import state as S
        made = []
        camps = []
        with mock.patch.object(S, "get_campaigns", lambda: camps), \
                mock.patch.object(F, "create_campaign_version", lambda tid, b: made.append(tid) or camps.append({"id": "camp_v2", "supersedes_test_id": tid}) or {"id": "camp_v2"}), \
                mock.patch.object(S, "upsert_campaign", lambda c: None), mock.patch.object(A, "_stamp_new", lambda *a: None):
            import next_test as NT
            with mock.patch.object(NT, "us_package_suggestion", lambda c: {}):
                A._v2("camp_1", "C2")
                A._v2("camp_1", "C2")
        self.assertEqual(["camp_1"], made)


if __name__ == "__main__":
    unittest.main()
