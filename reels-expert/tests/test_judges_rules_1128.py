"""ap1128 builder J: the test judges follow R-US-GATE and R-KPI-GUIDE (both filed Nov 28, in force from 2026-11-29T23:00Z).
Until a rule is in the rule table's "rules" (a pending proposal never counts) every verdict is exactly as before.
  R-US-GATE   US share under 30% or unknown = the batch is not judged (fix the US cues or the account first); 30-40% judge as
              normal; 40%+ judge as normal and record "excellent" with the cues and the account that produced it.
  R-KPI-GUIDE subs and money at target = no step fails; a clear miss (under half the target, no subs) fails; a near miss holds
              and keeps posting until the try's profile-visit limit, then fails with no subs; visits unknown = the hold stays open.
Every test runs on stubs and temp data, never live state.
Run: .venv/bin/python -m unittest tests.test_judges_rules_1128
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import persona_reads as PR  # noqa: E402

US_GATE = {"id": "R-US-GATE", "value": None,
           "text": "US share is a gate, not a persuasion lever. Under 30% or unknown: the batch is not judged; fix the US cues or the "
                   "account first. 30% to 40%: OK, judge as normal. 40% and up: excellent, and record which cues and account produced it."}
KPI = {"id": "R-KPI-GUIDE", "value": None,
       "text": "Step targets are guides, not hard gates. ... No pass or fail on a try before 3,000 views on it. After that: under half the "
               "target with no subs coming in is a clear miss and fails; between half and the target is a near miss, which holds and keeps "
               "posting until 300 profile visits on that try, and fails then if no subs have come in. The three numbers ..."}
LINES = {"rule": "R-US-GATE", "low": 30.0, "excellent": 40.0}
CFG = {"rule": "R-KPI-GUIDE", "clear_miss_share": 0.5, "min_views": 3000, "hold_visits": 300}


def table(*rows):
    d = {r["id"]: r for r in rows}
    return lambda rid: d.get(rid)


class UsGate(unittest.TestCase):
    def test_lines_band(self):
        g = PR.us_gate(None, LINES)
        self.assertFalse(g["judged"])
        self.assertIn("US share unknown", g["reason"])
        self.assertIn("fix the US cues or the account first", g["next"])
        g = PR.us_gate(29.9, LINES)
        self.assertFalse(g["judged"])
        self.assertIn("US share too low", g["reason"])
        self.assertEqual(("ok", True), (PR.us_gate(30, LINES)["status"], PR.us_gate(30, LINES)["judged"]))
        self.assertEqual("ok", PR.us_gate(39.9, LINES)["status"])
        self.assertEqual(("excellent", True), (PR.us_gate(40, LINES)["status"], PR.us_gate(40, LINES)["judged"]))

    def test_unreadable_lines_hold(self):
        self.assertFalse(PR.us_gate(50, {"why": "cannot be read"})["judged"])

    def test_switch_reads_the_rule_table(self):
        with mock.patch.object(A, "_table_rule", table()):
            self.assertIsNone(A.us_gate_lines(), "not in force = off (today's verdicts)")
            self.assertIsNone(A.kpi_guide_cfg())
        with mock.patch.object(A, "_table_rule", table(US_GATE, KPI)):
            self.assertEqual((30.0, 40.0), (A.us_gate_lines()["low"], A.us_gate_lines()["excellent"]))
            c = A.kpi_guide_cfg()
            self.assertEqual((0.5, 3000, 300), (c["clear_miss_share"], c["min_views"], c["hold_visits"]))
        with mock.patch.object(A, "_table_rule", table({"id": "R-US-GATE", "text": "words"}, {"id": "R-KPI-GUIDE", "text": "words"})):
            self.assertIn("why", A.us_gate_lines(), "in force but unreadable = not judged (hold)")
            self.assertEqual(A.KPI_GUIDE_DEFAULTS["hold_visits"], A.kpi_guide_cfg()["hold_visits"], "no number in the words = the default")
            self.assertEqual(A.KPI_GUIDE_DEFAULTS["min_views"], A.kpi_guide_cfg()["min_views"])


class KpiGuide(unittest.TestCase):
    def k(self, raw="fail", rate=0.02, line=0.025, visits=100, subs=False, at=None, views=5000):
        return A.kpi_guide(raw, rate, line, visits, {"subs_in": subs, "at_target": at, "why": "stub"}, CFG, views=views)

    def test_2999_views_too_early(self):
        r = self.k(rate=0.001, visits=40, views=2999)
        self.assertIsNone(r["verdict"], "no pass or fail before 3,000 views, even on a clear miss")
        self.assertIn("too early", r["why"])
        self.assertEqual("fail", self.k(rate=0.001, visits=40, views=3000)["verdict"])

    def test_views_unknown_hold(self):
        r = self.k(rate=0.001, views=None)
        self.assertIsNone(r["verdict"])
        self.assertIn("unknown", r["why"])

    def test_miss_size_field(self):
        self.assertEqual("near", self.k(rate=0.02)["miss"])
        self.assertEqual("clear", self.k(rate=0.012)["miss"])
        self.assertEqual("clear", self.k(rate=0.012, views=10)["miss"], "the size is known even while too early")
        self.assertIsNone(self.k(raw="pass", rate=0.03)["miss"])

    def test_near_miss_299_visits_no_subs_holds(self):
        r = self.k(visits=299)
        self.assertIsNone(r["verdict"])
        self.assertIn("keep posting", r["why"])

    def test_near_miss_300_visits_no_subs_fails(self):
        self.assertEqual("fail", self.k(visits=300)["verdict"])

    def test_300_visits_subs_at_target_passes(self):
        self.assertEqual("pass", self.k(visits=300, subs=True, at=True)["verdict"])
        self.assertEqual("pass", self.k(rate=0.001, visits=300, subs=True, at=True)["verdict"], "money at target: no step fails")

    def test_visits_unknown_holds_with_reason(self):
        r = self.k(visits=None)
        self.assertIsNone(r["verdict"])
        self.assertIn("unknown", r["why"])
        r = self.k(visits=None, subs=False, rate=None)
        self.assertIsNone(r["verdict"], "unknown visits are never 0")

    def test_clear_miss_no_subs_fails_before_the_limit(self):
        r = self.k(rate=0.012, visits=40)
        self.assertEqual("fail", r["verdict"])
        self.assertIn("half", r["why"])

    def test_clear_miss_with_subs_coming_in_holds(self):
        self.assertIsNone(self.k(rate=0.012, visits=40, subs=True)["verdict"])

    def test_subs_coming_in_at_the_limit_hold(self):
        self.assertIsNone(self.k(visits=300, subs=True, at=False)["verdict"])

    def test_pass_stays_pass(self):
        self.assertEqual("pass", self.k(raw="pass", rate=0.03)["verdict"])

    def test_no_verdict_stays_no_verdict(self):
        self.assertIsNone(self.k(raw=None)["verdict"])


def look_fixture(new_us, new_pv=50, cur_us=40, cur_pv=30, cues=True):
    m = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {}}, {"n": 2, "half": "reel", "fields": {}}]}}
    stamps, lineage, ev = {"stamps": {}}, [], {}

    def reel(i, arm, us, pv):
        aid = f"au{arm}{i}"
        stamps["stamps"][aid] = {"model": "M1", "test_version": 2, "arm": arm, "cluster": "C2", "ec_id": aid, "test_id": "t1",
                                 "at": "2026-11-20T00:00:00Z"}
        lineage.append({"execution_concept_id": aid, "test_id": "t1", "reel_url": f"https://www.instagram.com/reel/{aid}/"})
        ev[aid] = {"profile_id": "ig_a", "us_cues": [{"cue": "Target bag"}] if cues and arm == "new" else [],
                   "readings": [{"us_pct": us, "profile_visits": pv, "reach": 1000, "views": 1500, "read_age_hours": 80, "status": "current"}]}
    for i in range(9):
        reel(i, "current", cur_us, cur_pv)
        reel(i, "new", new_us, new_pv)
    return m, ev, dict(stamps=stamps, lineage=lineage, served={}, today="2026-11-28")


class LookGate(unittest.TestCase):
    def test_off_is_today(self):
        m, ev, kw = look_fixture(31)
        self.assertEqual("fail", PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, **kw)["verdict"],
                         "today: 31% vs 40% on the current look = US share did not hold")

    def test_30_to_40_judged_on_profile_visits_not_us(self):
        m, ev, kw = look_fixture(31)
        tr = PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, us_gate_lines=LINES, **kw)
        self.assertEqual("pass", tr["verdict"], "US share is a gate, not a lever: 31% passes the gate, PVR decides")
        self.assertEqual("ok", tr["us_gate"]["status"])

    def test_under_30_not_judged(self):
        m, ev, kw = look_fixture(25)
        tr = PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, us_gate_lines=LINES, **kw)
        self.assertIsNone(tr["verdict"])
        self.assertIn("US share too low", tr["note"])
        self.assertIn("fix the US cues or the account first", tr["note"])

    def test_unknown_not_judged(self):
        m, ev, kw = look_fixture(None)
        tr = PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, us_gate_lines=LINES, **kw)
        self.assertIsNone(tr["verdict"])
        self.assertIn("US share unknown", tr["note"])

    def test_excellent_records_cues_and_account(self):
        m, ev, kw = look_fixture(45)
        tr = PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, us_gate_lines=LINES, **kw)
        self.assertEqual("pass", tr["verdict"])
        self.assertEqual("excellent", tr["us_gate"]["status"])
        self.assertEqual(["Target bag"], tr["us_gate"]["cues"])
        self.assertEqual(["ig_a"], tr["us_gate"]["accounts"])

    def test_try_visits_counted_per_try(self):
        m, ev, kw = look_fixture(31)
        tr = PR.look_verdict("M1", m, 30, 9, 72, evidence=ev, us_gate_lines=LINES, **kw)
        self.assertEqual(450, tr["try_visits"], "9 new-look Reels x 50 visits")
        self.assertEqual(13500, tr["try_views"])


class Road(unittest.TestCase):
    """The hourly road: the gate and the guide sit between each verdict and its plan step."""
    def setUp(self):
        self.win = {"n": 1, "verdict": "fail", "rate": 0.02, "reach": 9000, "profile_visits": 180, "codes": ["c1"], "why": "",
                    "test_id": "camp_9", "account": "ig_a", "key": "camp_9:w1", "evidence": {"rate": 0.02, "line": 0.025},
                    "kpi_in": {"rate": 0.02, "line": 0.025, "visits": 180, "views": 9000, "tests": ["camp_9"], "accounts": ["ig_a"]}}
        self.us = 35.0
        th = {"look": {"why": "off"}, "profile": {"why": "off"},
              "production": {"rule": "R-PROD", "window": 9, "wait_h": 72, "max_h": 96, "line": 0.025}}
        self.p = [mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"status": "live", "name": "Scarlett"}}}),
                  mock.patch.object(A, "_ladder_nodes", lambda: {"M1": "cluster"}),
                  mock.patch.object(A, "thresholds", lambda s: th[s]),
                  mock.patch.object(A, "production_verdicts", lambda mid, t: [dict(self.win)]),
                  mock.patch.object(A, "_window_us", lambda test_id, codes: {"us": self.us, "accounts": ["ig_a"], "cues": ["flag"]}),
                  mock.patch.object(A, "_downstream", lambda *a, **k: {"subs_in": False, "at_target": None, "why": "stub"})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def groups(self, *rules):
        """verdicts5 (Vincent 2026-12-01): Production windows left the hourly road (volume, not a test: no window verdict), so the gate
        and the guide are checked here on _road_rules itself with the same window; it still sits between the Look and Profile verdicts
        and their plan. The road itself makes no Production group (test_verdicts5_1201.ProductionNotJudged)."""
        with mock.patch.object(A, "_table_rule", table(*rules)):
            w = A._road_rules("production", "M1", dict(self.win), {"models": {"M1": {"status": "live"}}}, A.us_gate_lines(), A.kpi_guide_cfg())
        rep = {"M1": {"production": {"windows": [{k: w.get(k) for k in ("key", "verdict", "why", "miss", "us_gate")
                                                  if k in ("key", "verdict", "why") or w.get(k)}]}}}
        return ([{"steps": [{"code": "PRODUCTION_WINDOW", "verdict": w}]}] if w.get("verdict") in ("pass", "fail") else []), rep

    def test_rules_off_today(self):
        g, rep = self.groups()
        self.assertEqual(["fail"], [x["steps"][0]["verdict"]["verdict"] for x in g])

    def test_near_miss_holds_when_guide_live(self):
        g, rep = self.groups(US_GATE, KPI)
        self.assertEqual([], g, "near miss under 300 visits: hold, no change")
        self.assertIn("keep posting", rep["M1"]["production"]["windows"][0]["why"])
        self.assertEqual("near", rep["M1"]["production"]["windows"][0]["miss"])

    def test_near_miss_at_300_visits_no_subs_fails_on_the_road(self):
        self.win["kpi_in"]["visits"] = 300
        g, rep = self.groups(US_GATE, KPI)
        v = g[0]["steps"][0]["verdict"]
        self.assertEqual(("fail", "near"), (v["verdict"], v["miss"]))
        self.assertNotIn("kpi_in", v, "the try's inputs stay out of the plan")

    def test_visits_unknown_on_the_road_holds(self):
        self.win["kpi_in"]["visits"], self.win["kpi_in"]["visits_partial"] = 120, True
        g, rep = self.groups(KPI)
        self.assertEqual([], g)
        self.assertIn("unknown", rep["M1"]["production"]["windows"][0]["why"])

    def test_us_under_30_not_judged(self):
        self.us = 20.0
        g, rep = self.groups(US_GATE)
        self.assertEqual([], g)
        self.assertIn("US share too low", rep["M1"]["production"]["windows"][0]["why"])

    def test_us_unknown_not_judged(self):
        self.us = None
        g, rep = self.groups(US_GATE)
        self.assertEqual([], g)
        self.assertIn("US share unknown", rep["M1"]["production"]["windows"][0]["why"])

    def test_excellent_recorded_in_evidence(self):
        self.us = 44.0
        g, rep = self.groups(US_GATE)
        ev = g[0]["steps"][0]["verdict"]["evidence"]
        self.assertEqual("excellent", ev["us_gate"]["status"])
        self.assertEqual((["flag"], ["ig_a"]), (ev["us_gate"]["cues"], ev["us_gate"]["accounts"]))


# ---------------------------------------------------------------- the one-thing pickers (builder I, core/iterate_view) wired in
import iterate_view as IV  # noqa: E402

SUBS_LEVERS = {"id": "R-SUBS-LEVERS", "value": None, "text": "When subs are too low, in order: ..."}


def road_step(stage, verdict, **v):
    code = {"look": "LOOK_VERDICT", "profile": "PROFILE_VERDICT", "production": "PRODUCTION_WINDOW", "subs": "SUBS_VERDICT"}[stage]
    g = {"test_id": f"road:M1:{stage}", "stage": stage, "model": "M1", "account": None,
         "steps": [{"code": code, "verdict": {"verdict": verdict, "key": v.pop("key", "v2"), **v}, "why": "read"}]}
    return g, g["steps"][0]


class Pickers(unittest.TestCase):
    CARD = {"kind": "proposal", "always_proposal": True, "summary": "propose: persona try 1, change outfit only",
            "proposal": {"key": "pick-persona-M1-t1-outfit-x", "title": "Scarlett: persona try 1 of 3", "option": "Test outfit x", "details": "d"}}

    def setUp(self):
        self.calls, self.iv_live = [], False
        self.p = [mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"status": "live", "name": "Scarlett"}}}),
                  mock.patch.object(A, "_table_rule", table()),
                  mock.patch.object(IV, "rule_live", lambda rid: self.iv_live)]   # the picker's own switch
        for x in self.p:
            x.start()
        A._no_option_log.clear()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def plan(self, stage, verdict, **v):
        g, step = road_step(stage, verdict, **v)
        return A.plan(g, step, {})

    def fake(self, live, action=None, no_option=None, **extra):
        self.iv_live = live

        def fn(mid, **kw):
            self.calls.append((mid, kw))
            return {"model": mid, "rule_live": live, "action": action, "no_option": no_option, "option": {"x": 1} if action else None,
                    **extra}   # ap1129 TR: extra = the real pick's own fields (step, waiting), so a fake cannot dodge stuck_action
        return fn

    def test_look_fail_live_uses_the_persona_pick_with_the_miss(self):
        with mock.patch.object(IV, "persona_pick", self.fake(True, self.CARD)):
            a = self.plan("look", "fail", version=2, miss="clear", key="v2")
        self.assertEqual("pick-persona-M1-t1-outfit-x", a["proposal"]["key"])
        self.assertEqual({"current_version": 2, "verdict_key": "v2", "miss": "clear"}, self.calls[0][1])
        self.assertTrue(a["pick"]["rule_live"])

    def test_look_fail_live_no_option_makes_no_card(self):
        # ap1129 TR: the real persona_pick marks this no option as a wait with its own clock (waiting=True, step persona): no card
        with mock.patch.object(IV, "persona_pick", self.fake(True, None, "persona try 2 is still being judged", step="persona", waiting=True)):
            self.assertIsNone(self.plan("look", "fail", version=2))
        self.assertEqual(["no option: persona try 2 is still being judged"], [r["outcome"] for r in A._no_option_log])

    def test_look_fail_not_live_is_today(self):
        with mock.patch.object(IV, "persona_pick", self.fake(False)):
            a = self.plan("look", "fail", version=2, key="v2")
        self.assertEqual("autoloop-look-new-M1-v2", a["proposal"]["key"], "the old card, unchanged")
        self.assertNotIn("pick", a)

    def test_profile_fail_live_uses_the_profile_pick(self):
        item = {"kind": "coo_item", "summary": "her profile did not pass: Elle changes the grid next",
                "item": {"key": "pick-profile-M1-from-x", "title": "Change Scarlett's profile: the grid", "details": "d"}}
        with mock.patch.object(IV, "profile_pick", self.fake(True, item)):
            a = self.plan("profile", "fail", fails_before=0, order=["grid", "bio"], key="from-x")
        self.assertEqual(("coo_item", "pick-profile-M1-from-x"), (a["kind"], a["item"]["key"]))
        self.assertEqual({"fails_before": 0, "verdict_key": "from-x", "order": ["grid", "bio"]}, self.calls[0][1])

    def test_profile_fail_not_live_is_today(self):
        with mock.patch.object(IV, "profile_pick", self.fake(False)):
            a = self.plan("profile", "fail", fails_before=0, order=["grid", "bio"], key="from-x")
        self.assertEqual("autoloop-profile-M1-from-x", a["item"]["key"])

    def test_profile_pass_text_follows_subs_levers(self):
        self.assertIn("her desire (positioning) is next", self.plan("profile", "pass")["summary"])
        with mock.patch.object(A, "_table_rule", table(SUBS_LEVERS)):
            self.assertIn("her Stacked page (subs) is next", self.plan("profile", "pass")["summary"])

    def test_subs_fail_uses_the_subs_pick(self):
        card = dict(self.CARD, proposal=dict(self.CARD["proposal"], key="pick-subs-M1-profilepicture-v3"))
        with mock.patch.object(A, "_table_rule", table(SUBS_LEVERS)), mock.patch.object(IV, "subs_pick", self.fake(True, card)):
            a = self.plan("subs", "fail", key="v3")
        self.assertEqual("pick-subs-M1-profilepicture-v3", a["proposal"]["key"])
        # ap1129 TR (settled with FX1): "traffic cannot be checked" is a dead end, not a wait with its own clock. R-SUBS-LEVERS makes the
        # traffic check step 1 of the ladder and R-KPI-GUIDE says a failed step triggers a change, and no rule says a failed step may sit
        # unseen, so Vincent is told ONCE (one stuck card, its own id, default keep as is). This test used to expect no card: its fake
        # left out the pick's "step", which is the only reason it still passed after FX1.
        with mock.patch.object(A, "_table_rule", table(SUBS_LEVERS)), \
                mock.patch.object(IV, "subs_pick", self.fake(True, None, "traffic cannot be checked", step="subs")):
            a = self.plan("subs", "fail", key="v3")
        self.assertTrue(a and a["id"].endswith(":stuck"), a)
        self.assertTrue(a["proposal"]["key"].startswith("pick-stuck-M1-subs-"), a)
        self.assertTrue(any(r["outcome"].startswith("no option: traffic cannot be checked") and "told once" in r["outcome"]
                            for r in A._no_option_log), A._no_option_log)

    def test_record_only_after_the_card_is_written(self):
        rec = []
        with mock.patch.object(IV, "record", lambda pk: rec.append(pk) or {"written": True}), \
                mock.patch.object(A, "_owner_proposal", lambda a: "card 1"), mock.patch.object(A, "_coo_item", lambda a: "item 1"):
            A.execute({**self.CARD, "id": "x", "test_id": "road:M1:look", "code": "LOOK_VERDICT", "pick": {"rule_live": True, "k": 1}})
            A.execute({**self.CARD, "id": "y", "test_id": "road:M1:look", "code": "LOOK_VERDICT"})
        self.assertEqual([{"rule_live": True, "k": 1}], rec)
        rec.clear()
        with mock.patch.object(IV, "record", lambda pk: rec.append(pk)), \
                mock.patch.object(A, "_owner_proposal", mock.Mock(side_effect=RuntimeError("down"))):
            with self.assertRaises(RuntimeError):
                A.execute({**self.CARD, "id": "z", "test_id": "road:M1:look", "code": "LOOK_VERDICT", "pick": {"rule_live": True}})
        self.assertEqual([], rec, "a card that was not written records no try")


class SubsRoad(unittest.TestCase):
    def setUp(self):
        th = {"look": {"why": "off"}, "profile": {"why": "off"}, "production": {"why": "off"}}
        self.p = [mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"status": "live", "name": "Scarlett"}}}),
                  mock.patch.object(A, "_ladder_nodes", lambda: {"M1": "desire"}),
                  mock.patch.object(A, "thresholds", lambda s: th[s])]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_no_subs_verdict_until_the_rule_is_live(self):
        with mock.patch.object(A, "_table_rule", table()), \
                mock.patch.object(A, "_subs_read", lambda mid: {"verdict": "fail", "key": "v3", "why": "x"}):
            g, rep = A._road_groups({})
        self.assertEqual([], g)
        self.assertNotIn("subs", rep["M1"])

    def test_subs_verdict_when_live(self):
        with mock.patch.object(A, "_table_rule", table(SUBS_LEVERS)), \
                mock.patch.object(A, "_subs_read", lambda mid: {"verdict": "fail", "key": "v3", "why": "x"}):
            g, rep = A._road_groups({})
        self.assertEqual(["SUBS_VERDICT"], [x["steps"][0]["code"] for x in g])

    def test_subs_read_from_the_stored_persona_reads(self):
        import persona_reads as PR
        store = {"models": {"M1": {"guard": {}, "2": {"read": {"next_gates": [{"name": "subscribers per arrival", "verdict": "pass", "value": 0.2}]}},
                                   "3": {"read": {"next_gates": [{"name": "subscribers per arrival", "verdict": "fail", "value": 0.05,
                                                                  "line": 0.12, "n": 600}]}}}}}
        with mock.patch.object(PR, "load_store", lambda: store):
            r = A._subs_read("M1")
        self.assertEqual(("fail", "v3"), (r["verdict"], r["key"]))
        with mock.patch.object(PR, "load_store", lambda: {}):
            self.assertIsNone(A._subs_read("M1")["verdict"])


if __name__ == "__main__":
    unittest.main()
