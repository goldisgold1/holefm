"""Autopilot loop (core/autoloop.py): preview until signed, rules map steps to actions, owner calls become questions,
failures become questions, nothing runs twice, the R1 wait before asking."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402


def guide(*steps):
    return {"tests": [{"test_id": tid, "stage": stage, "account": "acct", "cluster": "C2",
                       "steps": [{"code": code, "title": f"{code} title", "why": "because", "proposal": prop or {}}]}
                      for tid, stage, code, prop in steps]}


class Autoloop(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        import money as MO
        self.month = {"month": "2026-10", "net": 1000.0, "generation": 50.0, "fixed_total": 100.0, "margin_pct": 85.0,
                      "cost_per_net": 0.15}
        self.offers = []
        self.p = [mock.patch.object(A, "POLICY", d / "p.json"), mock.patch.object(A, "STATUS", d / "s.json"),
                  mock.patch.object(A, "LOCK", d / ".l"), mock.patch.object(A, "watchdog", lambda g, r: []),
                  mock.patch.object(A, "_notify", lambda lines: False), mock.patch.object(A, "PAUSE", d / "pause.json"),
                  mock.patch.object(MO, "month", lambda: dict(self.month)), mock.patch.object(MO, "prices", lambda days=7: self.offers),
                  mock.patch.object(A, "_scale_up", lambda n: f"target {n}"),
                  mock.patch.object(A, "SLACK", d / "slack.json"), mock.patch.object(A, "INBOX", d / "inbox.json"),
                  mock.patch.object(A, "OUTBOX", d / "outbox.json"), mock.patch.object(A, "QUEUE_DB", str(d / "queue.sqlite")),
                  mock.patch.object(MO, "day", lambda: {"day": "2026-10-25", "generation": self.today}),
                  mock.patch.object(A, "_slack_send", lambda text: self.slack.append(text)),
                  mock.patch.object(A, "EFFECTIVE", d / "eff.json")]
        import funnel_tests as FT
        self.p.append(mock.patch.object(FT, "FILE", d / "ft.json"))
        self.p.append(mock.patch.object(FT, "_fit_lock", lambda acct, hyp: None))   # fitladder-1123: these test the mechanics, not R-FIT-LADDER
        import net_attribution as NA
        self.p += [mock.patch.object(NA, "run", lambda: {"coverage": {}}), mock.patch.object(NA, "OUT", d / "na.json")]
        import insights_reader as IR
        self.p += [mock.patch.object(IR, "run", lambda: {}), mock.patch.object(IR, "OUT", d / "ir.json")]
        # 1115t (flaky cause): A.run() ends with auto_verdict.run -> follow_ons -> work_planning.view -> operating_state.build, which reads the
        # LIVE state (1.9 MB campaigns.json and more) over and over: minutes per run, and the result changes with live data and the clock.
        # None of these tests checks it, so it is stubbed; the tests now run in seconds and no longer read live state.
        import auto_verdict as AV
        self.p.append(mock.patch.object(AV, "run", lambda **kw: {}))
        self.p.append(mock.patch.object(A, "_prod_zero_cards", lambda live: []))   # same: it builds the live operating state
        # 1115t (the flaky one): A.plan reads _short_of_reels("camp_2") = the LIVE campaign camp_2 (state/campaigns.json), so the answer
        # changed whenever live camp_2 changed. Pinned here: the fixture Test has all its Reels (covered).
        self.short = False
        self.p.append(mock.patch.object(A, "_short_of_reels", lambda tid: self.short))
        # 1115t: A.run() adds WAKE_STUCK / WAKE_CAP Chief of Staff tasks from the LIVE wake store (wake_dispatch.from_autoloop); stubbed.
        import wake_dispatch as WD
        self.p.append(mock.patch.object(WD, "from_autoloop", lambda *a, **k: []))
        # ap1128 K: the scope wiring. These fixtures' Tests belong to model M1 and the scope file is empty (= today's defaults),
        # so every test here proves the plan is unchanged at the default scope. No live road reads, no live shadow / scope files.
        import autopilot_scope as SC
        import autopilot_shadow as SH
        (d / "models.json").write_text('{"models": {"M1": {"id": "M1", "status": "live"}}}')
        self.p += [mock.patch.object(SC, "STATE", d), mock.patch.object(SH, "STATE", d),
                   mock.patch.object(A, "_model_of", lambda a: str(a.get("model") or "M1")),
                   mock.patch.object(A, "_road_groups", lambda st=None: ([], {}))]
        self.today, self.slack = 0.0, []
        for x in self.p:
            x.start()
        self.ran = []
        self.x = mock.patch.object(A, "execute", lambda a: self.ran.append(a["id"]) or "ok")
        self.x.start()

    def tearDown(self):
        for x in self.p + [self.x]:
            x.stop()

    def run_with(self, g):
        import next_test as NT
        with mock.patch.object(NT, "guide", lambda: g):
            return A.run()

    def test_preview_until_signed(self):
        r = self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None)))
        self.assertEqual("preview", r["mode"])
        self.assertEqual([], self.ran)
        self.assertEqual("R1", r["would"][0]["rule"])
        A.sign({}, by="Vincent", words="go")
        r = self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None)))
        self.assertEqual("live", r["mode"])
        self.assertEqual(["camp_1:QUALIFY_READY"], self.ran)
        self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None)))
        self.assertEqual(1, len(self.ran), "never twice")

    def test_v179_plan_crash_and_alerts_never_stop_the_run(self):
        A.sign({}, by="Vincent")
        g = guide(("camp_1", "usr_repair", "REPLACE_ACCOUNT_USR", None), ("camp_2", "stage_a", "ACCOUNT_RESTRICTED", None),
                  ("camp_3", "stage_a", "QUALIFY_READY", None))
        real = A.plan
        def boom(gr, st, rules):
            if gr["test_id"] == "camp_3":
                raise KeyError("broken fixture")
            return real(gr, st, rules)
        with mock.patch.object(A, "plan", boom):
            r = self.run_with(g)
        self.assertIn("acct:REPLACE_ACCOUNT_USR", self.ran)
        qs = {e["code"]: e for e in r["open_exceptions"]}
        self.assertIn("could not plan QUALIFY_READY", qs["QUALIFY_READY"]["question"])
        self.assertEqual(["Elle", "Vincent"], qs["ACCOUNT_RESTRICTED"]["route"])
        self.assertTrue(qs["ACCOUNT_RESTRICTED"]["question"].startswith("ALERT FOR ELLE"))
        self.assertTrue(any(a.get("owner") == "Elle" and a.get("level") == "critical" for a in A.status().get("alerts") or []))

    def test_v179_relayed_answer_is_not_vincents(self):
        A.sign({}, by="Vincent")
        g = guide(("camp_3", "stage_a", "QUALIFY_READY", None))
        r = self.run_with(g)
        q = r["open_exceptions"][0]
        st = A._load(A.STATUS, {}); st["exceptions"][q["id"]].update(status="answered", answer="yes", answered_by="grok-chief"); A._save(A.STATUS, st)
        self.run_with(g)
        self.assertEqual([], self.ran, "an answer a bot recorded never counts")
        A.answer(q["n"], "yes but not today", by="owner (dashboard)")
        self.run_with(g)
        self.assertEqual([], self.ran, "a hedged yes is not a yes")
        A.answer(q["n"], "yes", by="owner (dashboard)")
        self.run_with(g)
        self.assertEqual(["camp_3:QUALIFY_READY"], self.ran)

    def test_changed_rules_need_a_new_signature(self):
        A.sign({}, by="Vincent")
        p = A._load(A.POLICY, {}); p["rules"]["R1"]["incomplete_wait_days"] = 1; A._save(A.POLICY, p)
        self.assertFalse(A.policy()["live"])
        with self.assertRaises(ValueError):
            A.sign({"R1": {"on": "yes"}})
        with self.assertRaises(ValueError):
            A.sign({"R99": {}})

    def test_step_mapping(self):
        plan = lambda code, stage="stage_a", prop=None: A.plan({"test_id": "camp_2", "stage": stage, "account": "a"},
                                                                {"code": code, "proposal": prop or {}}, A.DEFAULT_RULES)
        self.assertEqual(("decide", "PASS", "R2"), (plan("QUALIFY_READY")["kind"], plan("QUALIFY_READY")["value"], plan("QUALIFY_READY")["rule"]))
        self.assertEqual("QUALIFY", plan("QUALIFY_READY", "account_qualification")["value"])
        self.assertIsNone(plan("A_PASS_PENDING_PVR"), "v180: A_PASS_PENDING_PVR is retired (PVR is not a Stage A KPI)")
        self.assertEqual("exception", plan("POST_MORE_OR_REVIEW_ACCOUNT", "account_qualification")["kind"])
        # v180b + v221 (Vincent 2026-10-28: no PVR repairs): the PVR repair codes are never planned, at any stage
        for c in ("RUN_PVR_REPAIR", "PVR_REPAIR", "PVR_PENDING", "PROD_PVR_PACKAGE", "CAROUSEL_PVR_REPAIR"):
            for s in ("stage_a", "usr_repair", "stage_b", "production"):
                self.assertIsNone(plan(c, s), (c, s))
        self.assertEqual(("bot", "Strategist"), tuple(plan("PVR_MISS", "stage_b").get(k) for k in ("kind", "bot")))
        self.assertEqual(("bot", "Strategist"), tuple(plan("PROD_PVR_MISS", "production").get(k) for k in ("kind", "bot")))
        with self.assertRaises(ValueError):
            A._repair("camp_2", {"repair_test": {"ofm_stage": "pvr_repair", "profile_id": "a"}}, "pvr_repair")
        self.assertEqual("usr_repair", plan("USR_REPAIR")["repair"])
        self.assertEqual("park", plan("PARK_AND_NEXT_CLUSTER")["kind"])
        self.assertEqual(("decide", "PASS", "R2", True), tuple(plan("PRODUCTION_STAGE_B").get(k) for k in ("kind", "value", "rule", "owner_call")),
                         "v179: an unrecorded Stage A pass is the R2 call first")
        done = A.plan({"test_id": "camp_2", "stage": "stage_a", "account": "a", "status": "done", "verdict": "PASS"},
                      {"code": "PRODUCTION_STAGE_B"}, A.DEFAULT_RULES)
        self.assertEqual(("production", "R6"), (done["kind"], done["rule"]))
        warn = A.plan({"test_id": "camp_2", "stage": "stage_a", "account": "a", "status": "done", "verdict": "PASS",
                       "steps": [{"code": "CHECK_ACCOUNT_STATUS"}, {"code": "PRODUCTION_STAGE_B"}]}, {"code": "PRODUCTION_STAGE_B"}, A.DEFAULT_RULES)
        self.assertIsNone(warn, "v179: Production waits while Gate 2 is WARN")
        rau = A.plan({"test_id": "camp_2", "stage": "usr_repair", "account": "a"}, {"code": "REPLACE_ACCOUNT_USR"}, A.DEFAULT_RULES)
        self.assertEqual("a:REPLACE_ACCOUNT_USR", rau["id"])
        for code in ("ACCOUNT_RESTRICTED", "RECONNECT_OR_RETIRE", "FIX_TRACKING"):
            al = plan(code)
            self.assertEqual(("exception", ["Elle", "Vincent"]), (al["kind"], al["route"]))
            self.assertTrue(al["title"].startswith("ALERT FOR ELLE"))
        self.assertEqual("REPLACE", plan("REPLACE_ACCOUNT", "account_qualification")["value"])
        self.assertEqual("exception", plan("POSITIONING_REVIEW")["kind"])
        self.assertIsNone(plan("FINISH_SAMPLE"), "a Test with all its Reels posted is only waiting for the read: nothing to plan")
        self.short = True   # 2026-11-06 rule: a Stage A Test still short of Reels is Producer work (bot task), not a missing read
        mk = plan("FINISH_SAMPLE")
        self.assertEqual(("bot", "Producer", "MAKE_REELS"), (mk["kind"], mk["bot"], mk["code"]))
        self.short = False
        self.assertIsNone(plan("WRITE_LESSON"))

    def test_owner_calls_become_numbered_questions_and_resolve(self):
        A.sign({}, by="Vincent")
        r = self.run_with(guide(("camp_3", "stage_a", "POSITIONING_REVIEW", None), ("camp_4", "stage_a", "OWNER_DECISION", None)))
        self.assertEqual([1, 2], [e["n"] for e in r["open_exceptions"]])
        r = self.run_with(guide(("camp_4", "stage_a", "OWNER_DECISION", None)))
        self.assertEqual(["camp_4:OWNER_DECISION"], [e["id"] for e in r["open_exceptions"]])
        A.answer(2, "B")
        self.assertEqual([], A.status()["exceptions"][1:] if False else [e for e in A.status()["exceptions"] if e["status"] == "open"])

    def test_v180b_stale_pvr_questions_are_superseded(self):
        st = {"exceptions": {
            "camp_0011:PVR_REPAIR": {"n": 12, "code": "PVR_REPAIR", "test_id": "camp_0011", "status": "open"},
            "camp_9:A_PASS_PENDING_PVR": {"n": 5, "code": "A_PASS_PENDING_PVR", "test_id": "camp_9", "status": "open"},
            "camp_b:PVR_REPAIR": {"n": 6, "code": "PVR_REPAIR", "test_id": "camp_b", "status": "open"},
            "bot:x": {"n": 7, "code": "BOT_QUESTION", "status": "open"}}}
        tests = {"camp_0011": {"ofm_stage": "stage_a"}, "camp_9": {"ofm_stage": "stage_a"}, "camp_b": {"ofm_stage": "stage_b"}}
        self.assertEqual([12, 5, 6], A._supersede_retired(st, "t", tests))   # v221: Stage B PVR repairs are retired too
        ex = st["exceptions"]
        self.assertEqual(("resolved", "superseded"), (ex["camp_0011:PVR_REPAIR"]["status"], ex["camp_0011:PVR_REPAIR"]["resolution"]))
        self.assertEqual("resolved", ex["camp_b:PVR_REPAIR"]["status"]); self.assertEqual("open", ex["bot:x"]["status"])

    def test_inconclusive_waits_before_asking(self):
        r = self.run_with(guide(("camp_5", "account_qualification", "QUALIFICATION_INCONCLUSIVE", None)))
        self.assertEqual([], r["open_exceptions"], "R1: wait before asking")
        st = A._load(A.STATUS, {}); st["seen"]["camp_5:QUALIFICATION_INCONCLUSIVE"] = "2020-01-01T00:00:00Z"; A._save(A.STATUS, st)
        r = self.run_with(guide(("camp_5", "account_qualification", "QUALIFICATION_INCONCLUSIVE", None)))
        self.assertEqual(1, len(r["open_exceptions"]))

    def test_a_failed_action_becomes_a_question(self):
        A.sign({}, by="Vincent")
        self.x.stop()
        with mock.patch.object(A, "execute", side_effect=ValueError("map the source EC ids first")):
            r = self.run_with(guide(("camp_6", "stage_b", "USR_REPAIR", None)))
        self.x.start()
        self.assertIn("map the source EC ids", r["open_exceptions"][0]["question"])
        self.assertIn("error", r["did"][0])

    def test_rule_switched_off_asks_instead(self):
        A.sign({"R6": {"on": False}}, by="Vincent")
        r = self.run_with(guide(("camp_7", "stage_a", "PRODUCTION_STAGE_B", None)))
        self.assertEqual([], self.ran)
        self.assertEqual(1, len(r["open_exceptions"]))


class Money(Autoloop):
    def test_spend_cap_pauses_and_resumes_paid_jobs(self):
        A.sign({"R4": {"generation_month_usd": 40}}, by="Vincent")
        r = self.run_with(guide())
        self.assertTrue(A.PAUSE.exists(), "generation $50 >= $40 cap: paid jobs paused")
        self.assertTrue(any(a["id"] == "spend_cap" for a in r["alerts"]))
        A.sign({"R4": {"generation_month_usd": 100}}, by="Vincent")
        self.run_with(guide())
        self.assertFalse(A.PAUSE.exists(), "under the raised cap: resumed")

    def test_preview_never_pauses(self):
        p = A._load(A.POLICY, {}); A._save(A.POLICY, {"rules": {"R4": {"on": True, "generation_month_usd": 40}}})
        r = self.run_with(guide())
        self.assertFalse(A.PAUSE.exists())
        self.assertIn("would pause", [a for a in r["alerts"] if a["id"] == "spend_cap"][0]["title"])

    def test_blank_money_rules_do_nothing(self):
        A.sign({}, by="Vincent")
        self.offers = [{"usd": 500.0, "where": "chat", "origin": "chatbot"}]
        r = self.run_with(guide())
        self.assertEqual([], r["alerts"])
        self.assertFalse(A.PAUSE.exists())
        self.assertIn("___", A.policy()["text"]["R4"])

    def test_price_band(self):
        A.sign({"R5": {"ppv_min_usd": 10, "ppv_max_usd": 80}}, by="Vincent")
        self.offers = [{"usd": 60.0, "where": "chat", "origin": "chatbot"}, {"usd": 120.0, "where": "stacked link", "origin": "chatbot"}]
        r = self.run_with(guide())
        self.assertIn("1 PPV offer", [a for a in r["alerts"] if a["id"] == "price_band"][0]["title"])
        with self.assertRaises(ValueError):
            A.sign({"R5": {"ppv_min_usd": 90, "ppv_max_usd": 80}})

    def test_scale_up_when_stable_and_margin_holds(self):
        A.sign({"R7": {"margin_min_pct": 40, "cost_per_net_max_cents": 50, "accounts_max": 8}}, by="Vincent")
        g = guide(); g["engine"] = {"mode": "scale", "target": 5, "qualified": 5, "full_stable": True}
        r = self.run_with(g)
        self.assertEqual("target 6", [d for d in r["did"] if d["code"] == "SCALE_UP"][0]["result"])
        r = self.run_with(g)
        self.assertEqual([], [d for d in r["did"] if d["code"] == "SCALE_UP"], "at most once in 30 days")

    def test_margin_below_floor_blocks_scale_and_asks(self):
        A.sign({"R7": {"margin_min_pct": 90, "cost_per_net_max_cents": 50, "accounts_max": 8}}, by="Vincent")
        g = guide(); g["engine"] = {"mode": "scale", "target": 5, "qualified": 5, "full_stable": True}
        r = self.run_with(g)
        self.assertEqual([], [d for d in r["did"] if d["code"] == "SCALE_UP"])
        self.assertEqual([], [e["code"] for e in r["open_exceptions"]], "v179: no scale step taken, nothing to roll back")
        st = A._load(A.STATUS, {}); st["last_scale"] = {"at": "2026-10-01T00:00:00Z", "target": 5}; A._save(A.STATUS, st)
        r = self.run_with(g)
        self.assertEqual(["SCALE_ROLLBACK"], [e["code"] for e in r["open_exceptions"]])
        r = self.run_with(g)
        self.assertEqual(1, len(r["open_exceptions"]), "asked once, not every hour")


class AutopilotMode(Autoloop):
    """Owner 2026-10-25: Autopilot mode only messages him in Slack, and only for edge cases."""

    def raise_q(self, rid, q, bot="Producer", **kw):
        box = A._load(A.INBOX, {"items": []})
        box["items"].append({"request_id": rid, "bot": bot, "question": q, "at": A._now(), **kw})
        A._save(A.INBOX, box)

    def test_needs_signed_rules(self):
        with self.assertRaises(ValueError):
            A.set_mode(True)
        A.sign({}, by="Vincent")
        self.assertTrue(A.set_mode(True, daily_spend_usd=30)["on"])
        self.assertEqual(30, A.mode()["daily_spend_usd"])
        A.sign({"R4": {"generation_month_usd": 400}}, by="Vincent")
        self.assertTrue(A.mode()["on"], "re-signing keeps the mode")
        A.unsign()
        self.assertFalse(A.mode()["on"], "back to preview turns Autopilot mode off")

    def test_slack_gets_edge_cases_only(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        A.set_slack("https://hooks.slack.com/services/T/B/x")
        with mock.patch.object(A, "watchdog", lambda g, r: [
                {"id": "worker_down", "level": "critical", "title": "Reels worker is failed", "owner": "Chief of Staff"},
                {"id": "reads_due", "level": "warning", "title": "2 Test(s) have readings due", "owner": "Analyst"}]):
            self.run_with(guide(("camp_1", "stage_a", "OWNER_DECISION", None), ("camp_2", "stage_b", "USR_REPAIR", None)))
        A.relay()
        self.assertEqual(2, len(self.slack), self.slack)
        self.assertTrue(any("Q1" in m and "camp_1" in m for m in self.slack))
        self.assertTrue(any("Reels worker is failed" in m for m in self.slack))
        self.assertFalse(any("readings due" in m for m in self.slack), "warnings stay on the dashboard")
        with mock.patch.object(A, "watchdog", lambda g, r: [
                {"id": "worker_down", "level": "critical", "title": "Reels worker is failed", "owner": "Chief of Staff"}]):
            self.run_with(guide(("camp_1", "stage_a", "OWNER_DECISION", None)))
        A.relay()
        self.assertEqual(2, len(self.slack), "nothing twice")

    def test_mode_off_sends_nothing_to_slack(self):
        A.sign({}, by="Vincent")
        A.set_slack("https://hooks.slack.com/services/T/B/x")
        self.run_with(guide(("camp_1", "stage_a", "OWNER_DECISION", None)))
        self.raise_q("r1", "Which hook?")
        A.relay()
        self.assertEqual([], self.slack)
        self.assertEqual(2, len(A.status()["exceptions"]), "still on the dashboard")

    def test_bot_question_once_and_answer_visible(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        A.set_slack("https://hooks.slack.com/services/T/B/x")
        self.raise_q("grok-producer-1", "Redo gate 2 a third time?", options=["Redo", "Park"], recommendation="Park",
                     evidence="two redos failed", test_id="camp_9")
        self.raise_q("grok-producer-2", "redo gate 2 a third time?")
        A.relay()
        self.assertEqual(1, len(self.slack))
        self.assertIn("A. Redo", self.slack[0]); self.assertIn("Recommended: Park", self.slack[0]); self.assertIn("(Producer)", self.slack[0])
        self.run_with(guide())
        ex = [e for e in A.status()["exceptions"] if e.get("raised_by")]
        self.assertEqual(["open"], [e["status"] for e in ex], "an hourly run never closes a bot's question")
        A.answer(ex[0]["n"], "B, park it")
        self.assertEqual("B, park it", [e for e in A.status()["exceptions"] if e.get("raised_by")][0]["answer"])

    def test_waits_for_slack_then_sends(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        A.set_slack("https://hooks.slack.com/services/T/B/x")   # 1115t: ctrlfix-1107: with no webhook set nothing queues at all
        self.slack_send = mock.patch.object(A, "_slack_send", lambda t: "Slack not connected"); self.slack_send.start()
        self.raise_q("r1", "Which hook?")
        A.relay(); A.relay()
        self.slack_send.stop()
        self.assertEqual(0, A._load(A.OUTBOX, {})["messages"][0]["tries"], "waiting for the webhook uses no tries")
        A.relay()
        self.assertEqual(1, len(self.slack))
        self.assertTrue(A.status()["autopilot_mode"]["slack"]["last"][0]["sent_at"])
        self.assertNotIn("hooks.slack.com", str(A.status()), "the webhook never leaves the server")

    def test_bad_webhook_refused(self):
        with self.assertRaises(ValueError):
            A.set_slack("https://example.com/hook")

    def test_day_guard_pauses_and_resumes(self):
        A.sign({}, by="Vincent"); A.set_mode(True, daily_spend_usd=20)
        self.today = 25.0
        r = self.run_with(guide())
        self.assertTrue(A.PAUSE.exists())
        self.assertEqual("autopilot mode", A._load(A.PAUSE, {})["by"])
        self.assertEqual("warning", [a for a in r["alerts"] if a["id"].startswith("day_guard")][0]["level"], "routine: no Slack")
        self.today = 0.0
        self.run_with(guide())
        self.assertFalse(A.PAUSE.exists(), "new day: resumed")
        self.today = 25.0
        self.run_with(guide()); A.set_mode(False); self.run_with(guide())
        self.assertFalse(A.PAUSE.exists(), "mode off lifts its own pause")

    def test_r4_pause_is_not_lifted_by_the_mode(self):
        A.sign({"R4": {"generation_month_usd": 40}}, by="Vincent"); A.set_mode(True, daily_spend_usd=0, jobs_per_day=0)
        self.run_with(guide())
        self.assertEqual("autopilot rule R4", A._load(A.PAUSE, {})["by"])


class Stages(Autoloop):
    """Owner 2026-10-25: Qualification on its own, Stage A on autopilot only while he is away, Stage B by itself."""

    def test_qualification_decides_itself(self):
        A.sign({}, by="Vincent")
        r = self.run_with(guide(("camp_1", "account_qualification", "QUALIFY_READY", None)))
        self.assertEqual(["camp_1:QUALIFY_READY"], self.ran)
        self.assertEqual([], r["open_exceptions"])

    def test_stage_a_asks_while_here_with_a_recommendation(self):
        A.sign({}, by="Vincent")
        r = self.run_with(guide(("camp_2", "stage_a", "QUALIFY_READY", None)))
        self.assertEqual([], self.ran)
        q = r["open_exceptions"][0]
        self.assertIn("recommended, record PASS", q["question"])
        self.assertEqual("yes = record PASS", q["recommendation"])

    def test_owner_yes_carries_out_the_recommendation(self):
        A.sign({}, by="Vincent")
        self.x.stop()
        seen = []
        with mock.patch.object(A, "execute", lambda a: seen.append(a) or "ok"):
            r = self.run_with(guide(("camp_2", "stage_a", "QUALIFY_READY", None)))
            n = r["open_exceptions"][0]["n"]
            A.answer(n, "no, wait for more reads")
            self.run_with(guide(("camp_2", "stage_a", "QUALIFY_READY", None)))
            self.assertEqual([], seen, "a no is never carried out")
            A.answer(n, f"{n} yes")
            self.run_with(guide(("camp_2", "stage_a", "QUALIFY_READY", None)))
        self.x.start()
        self.assertEqual(1, len(seen))
        self.assertEqual(f"owner (answer to Q{n})", seen[0]["by"])
        self.assertEqual("done", [e for e in A.status()["exceptions"] if e["n"] == n][0]["status"])

    def test_answer_words(self):
        a = {"value": "PASS"}
        self.assertTrue(A._approved("yes", a)); self.assertTrue(A._approved("Q4 ok", a)); self.assertTrue(A._approved("pass", a))
        self.assertFalse(A._approved("no", a)); self.assertFalse(A._approved("fail it", a)); self.assertFalse(A._approved("", a))

    def test_stage_a_decides_itself_in_autopilot_mode(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        r = self.run_with(guide(("camp_2", "stage_a", "QUALIFY_READY", None), ("camp_3", "usr_repair", "PARK_AND_NEXT_CLUSTER", None)))
        self.assertEqual(["camp_2:QUALIFY_READY", "camp_3:PARK_AND_NEXT_CLUSTER"], self.ran)
        self.assertEqual([], r["open_exceptions"])

    def test_stage_b_and_production_by_themselves(self):
        A.sign({}, by="Vincent")
        g = guide(("camp_4", "stage_a", "PRODUCTION_STAGE_B", None), ("camp_5", "stage_b", "QUALIFY_READY", None),
                  ("camp_6", "stage_b", "B_PASS_KEEP_EPISODES", None))
        g["tests"][0].update(status="done", verdict="PASS")   # v179: R6 only on a recorded Stage A pass
        g["production"] = [{"code": "PROD_USR_REPAIR", "title": "Production USR repair", "group": "acct|C2",
                            "proposal": {"draft": {"repair_test": {"supersedes_test_id": "camp_9", "ofm_stage": "usr_repair"}}}}]
        r = self.run_with(g)
        self.assertEqual(["camp_4:PRODUCTION_STAGE_B", "camp_5:QUALIFY_READY", "camp_9:PROD_USR_REPAIR"], self.ran)
        self.assertEqual([], r["open_exceptions"])
        self.assertEqual(["Producer"], [t["bot"] for t in A.status()["bot_tasks"]], "Stage B work goes to the bots")


class AutopilotOnlyRules(Autoloop):
    """Owner 2026-10-25: R9-R13 apply only in Autopilot mode; in Approval mode they stay his."""

    def test_next_cluster_asks_then_acts_in_autopilot_mode(self):
        A.sign({}, by="Vincent")
        g = guide(); g["portfolio"] = [{"code": "START_NEXT_CLUSTER", "title": "@a: stable - next cluster", "test_id": "camp_7"}]
        r = self.run_with(g)
        self.assertEqual([], self.ran)
        self.assertIn("recommended, start the next-ranked cluster", r["open_exceptions"][0]["question"])
        A.set_mode(True)
        self.run_with(g)
        self.assertEqual(["camp_7:START_NEXT_CLUSTER"], self.ran)

    def test_guard_approval_mode_needs_owner_words(self):
        A.sign({"R5": {"ppv_min_usd": 10, "ppv_max_usd": 80}}, by="Vincent")
        self.assertEqual("not a bot call", A.guard("R13", "dash-1", prices=[500]))
        with self.assertRaises(ValueError) as e:
            A.guard("R13", "grok-growth-price-20261025-1", prices=[20])
        self.assertIn("Approval mode", str(e.exception))
        with self.assertRaises(ValueError):   # v179: words in owner_instruction (relayed by a bot) never count
            A.guard("R13", "grok-growth-x", owner_instruction="yes set 25", prices=[25])
        st = A._load(A.STATUS, {"exceptions": {}}); st.setdefault("exceptions", {})
        st["exceptions"]["x"] = {"n": 7, "id": "x", "status": "answered", "answer": "yes", "answered_by": "owner (dashboard)"}
        st["exceptions"]["y"] = {"n": 8, "id": "y", "status": "answered", "answer": "yes", "answered_by": "grok-producer"}
        st["exceptions"]["z"] = {"n": 9, "id": "z", "status": "answered", "answer": "ok wait for Elle first", "answered_by": "owner (dashboard)"}
        A._save(A.STATUS, st)
        self.assertEqual("owner (answer to Q7)", A.guard("R13", "grok-growth-x", owner_instruction="Q7", prices=[25]))
        for q in ("Q8", "Q9"):
            with self.assertRaises(ValueError):
                A.guard("R13", "grok-growth-x", owner_instruction=q, prices=[25])
        for ans, ok in (("yes", True), ("4 yes", True), ("Q4 go ahead", True), ("PASS", True), ("ok wait for Elle first", False),
                        ("okay hold off", False), ("yes but not today", False), ("go ahead? no", False), ("no", False), ("Q5 no", False)):
            self.assertEqual(ok, A._approved(ans, {"value": "PASS"}), ans)

    def test_guard_price_band_in_autopilot_mode(self):
        A.sign({"R5": {"ppv_min_usd": 10, "ppv_max_usd": 80}}, by="Vincent"); A.set_mode(True)
        self.assertEqual("autopilot rule R13", A.guard("R13", "grok-growth-1", prices=[10, 80]))
        with self.assertRaises(ValueError) as e:
            A.guard("R13", "grok-growth-2", prices=[95])
        self.assertIn("outside the R5 band", str(e.exception))

    def test_guard_no_band_no_price_change(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        with self.assertRaises(ValueError) as e:
            A.guard("R13", "grok-growth-3", prices=[20])
        self.assertIn("no R5 price band", str(e.exception))

    def test_rule_switched_off_refuses(self):
        A.sign({"R12": {"on": False}}, by="Vincent"); A.set_mode(True)
        with self.assertRaises(ValueError):
            A.guard("R12", "grok-growth-4")

    def test_one_funnel_test_at_a_time_and_rollback(self):
        import funnel_tests as FT
        A.sign({}, by="Vincent"); A.set_mode(True)
        with self.assertRaises(ValueError) as e:   # v179 (Vincent 2026-10-26): funnel work stays human
            A.guard("R12", "grok-growth-5")
        self.assertIn("funnel work stays human", str(e.exception))
        self.assertFalse(A.write_effective()["rules"]["R12"] if isinstance(A.write_effective(), dict) else False)
        before = {"bio": "old", "links": [{"id": "l1", "destination_url": "https://a"}]}
        after = {"bio": "old", "links": [{"id": "l1", "destination_url": "https://b"}]}
        # 1115t: funnelsample-1112 rules - judged only on a Production account (live tests_board_cache decided that, so it is stubbed),
        # on buyers per link visit with >= 100 visits per side (visits_per_side floor), over full UTC days. The fixture starts 5 days ago
        # and carries its own paying fans, so the verdict no longer depends on today's date, live accounts or live fans.
        self.pa = mock.patch.object(FT, "production_accounts", lambda: {"acct": "acct"}); self.pa.start(); self.addCleanup(self.pa.stop)
        t = FT.start(test_id="ft1", page_id="pg", account_id="acct", before=before, after=after, hypothesis="new link", by="grok",
                     visits_per_side=100)
        self.assertEqual(["links"], t["change"])
        A.write_effective()
        with self.assertRaises(ValueError) as e:
            A.guard("R12", "grok-growth-6")
        self.assertIn("funnel work stays human", str(e.exception))
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        _st = _dt.now(_tz.utc) - _td(days=5)
        d = FT._load(); d["tests"][0].update(started_at=_st.strftime("%Y-%m-%dT%H:%M:%SZ"), ends_at="2020-01-01T00:00:00Z"); FT._save(d)
        _day = lambda n: (_st + _td(days=n)).strftime("%Y-%m-%d")
        _fans = [{"account_ids": {"acct": 1.0}, "net": 10, "joined": _day(-1)} for _ in range(3)] + \
                [{"account_ids": {"acct": 1.0}, "net": 10, "joined": _day(1)}]   # 3 buyers before the change, 1 after
        self.fm = mock.patch.object(FT, "_fans", lambda: _fans); self.fm.start(); self.addCleanup(self.fm.stop)
        stats = lambda acct, a, b: {"visits": 100, "clicks": 40} if b < "2026" and False else None
        days = {}
        def stats(acct, f, to):  # before: 40% click rate, after: 20%
            return {"visits": 100, "clicks": 40 if to < t["started_at"][:10] else 20}
        with mock.patch.object(FT, "rollback", lambda x: "rolled back links"):
            out = FT.evaluate(True, stats=stats)
        self.assertEqual("rolled_back", out[0]["status"])
        self.assertEqual("worse", out[0]["result"]["verdict"])

    def test_funnel_inconclusive_keeps(self):
        import funnel_tests as FT
        FT.start(test_id="ft2", page_id="pg", account_id="acct", before={"bio": "a"}, after={"bio": "b"}, hypothesis="h", by="g")
        d = FT._load(); d["tests"][0]["ends_at"] = "2020-01-01T00:00:00Z"; FT._save(d)
        out = FT.evaluate(True, stats=lambda acct, f, to: {"visits": 5, "clicks": 1})
        self.assertEqual("inconclusive", out[0]["status"])

    def test_lessons_to_review_only_while_autopilot_mode(self):
        import json, tempfile
        A.sign({}, by="Vincent"); A.set_mode(True)
        root = Path(tempfile.mkdtemp()); (root / "state").mkdir()
        (root / "state" / "test_learnings.json").write_text(json.dumps({"camp_1": [
            {"learned": "before", "at": "2020-01-01T00:00:00Z"}, {"learned": "during", "at": "2999-01-01T00:00:00Z"}]}))
        with mock.patch.object(A, "ROOT", root):
            self.assertEqual(["during"], [x["learned"] for x in A.lessons_to_review()["lessons"]])
            A.lessons_reviewed()
            p = A._load(A.POLICY, {}); p["lessons_reviewed"]["at"] = "2999-06-01T00:00:00Z"; A._save(A.POLICY, p)
            self.assertEqual(0, A.lessons_to_review()["count"], "reviewed: cleared")

class Values(Autoloop):
    """Owner 2026-10-25: rule values save without a signature; costs are read live."""

    def test_save_values_unsigned_stays_preview(self):
        p = A.save_rules({"R4": {"tools_month_usd": 450}})
        self.assertEqual(450, A.policy()["rules"]["R4"]["tools_month_usd"])
        self.assertFalse(p["live"]); self.assertTrue(p["needs_signature"])

    def test_changing_signed_rules_needs_a_new_signature(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        self.assertTrue(A.policy()["live"])
        p = A.save_rules({"R4": {"tools_month_usd": 450}})
        self.assertFalse(p["live"], "signature no longer matches: preview until signed again")
        self.assertTrue(A.mode()["on"], "the mode switch itself is untouched")
        self.assertFalse(A.write_effective()["autopilot_mode"], "but nothing acts while unsigned")
        A.sign({}, by="Vincent")
        self.assertEqual(450, A.policy()["rules"]["R4"]["tools_month_usd"])
        self.assertTrue(A.policy()["live"])

    def test_bad_value_refused(self):
        with self.assertRaises(ValueError):
            A.save_rules({"R4": {"tools_month_usd": -1}})

    def test_live_money_reads_the_cost_list(self):
        import money as MO
        with mock.patch.object(MO, "costs", lambda: {"items": [{"name": "Grok", "usd_month": 200, "kind": "tools"},
                                                                {"name": "VPS", "usd_month": 12, "kind": "tools"}], "updated": "x"}):
            m = A.live_money({"net": 1000.0, "generation": 50.0, "fixed_total": 0, "fixed_items": 0})
        self.assertEqual((212.0, 2), (m["fixed_total"], m["fixed_items"]))
        self.assertEqual(73.8, m["margin_pct"])
        self.assertEqual(738.0, m["profit"])


class FailAt48hRead(Autoloop):
    """v182 (Vincent 2026-10-26 17:36 ICT: "if it after 48 hours failed , when i switch on autopilot u better failed them
    immedeityly"): Autopilot mode fails a Qualification read still short at its 48-hour read; Approval mode still asks."""

    def g(self, *extra):
        g = guide(("camp_q", "account_qualification", "POST_MORE_OR_REVIEW_ACCOUNT", None))
        g["tests"][0]["steps"] += [{"code": c, "title": c, "why": "", "proposal": {}} for c in extra]
        return g

    def go(self, g, due=True):
        self.x.stop()
        seen = []
        try:
            with mock.patch.object(A, "execute", lambda a: seen.append(a) or "ok"), \
                    mock.patch.object(A, "_qual_read_due", lambda tid: (due, "the last Reel is 60 h old (read at 48 h)")):
                r = self.run_with(g)
        finally:
            self.x.start()
        return r, seen

    def test_approval_mode_still_asks(self):
        A.sign({}, by="Vincent")
        r, seen = self.go(self.g())
        self.assertEqual([], seen)
        q = r["open_exceptions"][0]
        self.assertEqual("camp_q:POST_MORE_OR_REVIEW_ACCOUNT", q["id"])
        self.assertEqual("POST_MORE_OR_REVIEW_ACCOUNT title", q["question"])
        self.assertFalse(q.get("recommendation"))

    def test_autopilot_mode_fails_and_replaces_without_asking(self):
        A.sign({}, by="Vincent")
        r, _ = self.go(self.g())                       # asked while Vincent was here
        self.assertEqual(1, len(r["open_exceptions"]))
        A.set_mode(True)
        r, seen = self.go(self.g())
        self.assertEqual(1, len(seen))
        a = seen[0]
        self.assertEqual(("decide", "REPLACE", "R1", "rule R1 (Autopilot mode)"), (a["kind"], a["value"], a["rule"], a["by"]))
        self.assertIn("48-hour read", a["basis"])
        self.assertEqual([], r["open_exceptions"], "no question in Autopilot mode")
        ex = A.status()["exceptions"]
        self.assertEqual("done", [e for e in ex if e["id"] == "camp_q:POST_MORE_OR_REVIEW_ACCOUNT"][0]["status"])
        r, seen = self.go(self.g())
        self.assertEqual([], seen, "never twice")

    def test_autopilot_mode_before_the_48_hour_read_asks(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        r, seen = self.go(self.g(), due=False)
        self.assertEqual([], seen)
        self.assertEqual("camp_q:POST_MORE_OR_REVIEW_ACCOUNT", r["open_exceptions"][0]["id"])

    def test_r1_off_or_broken_tracking_asks(self):
        A.sign({"R1": {"on": False}}, by="Vincent"); A.set_mode(True)
        r, seen = self.go(self.g())
        self.assertEqual([], seen)
        A.sign({"R1": {"on": True}}, by="Vincent"); A.set_mode(True)
        r, seen = self.go(self.g("FIX_TRACKING"))
        self.assertEqual([], seen)
        self.assertIn("camp_q:POST_MORE_OR_REVIEW_ACCOUNT", [q["id"] for q in r["open_exceptions"]])

    def test_replace_makes_the_coo_card(self):
        self.x.stop()
        try:
            with mock.patch.object(A, "_decide", lambda *a, **k: "camp_q: decision REPLACE"), \
                    mock.patch.object(A, "_operator_card", lambda a: "Elle (COO) task wp_x: prepare a replacement account"):
                out = A.execute({"kind": "decide", "test_id": "camp_q", "value": "REPLACE", "rule": "R1"})
        finally:
            self.x.start()
        self.assertIn("Elle (COO) task wp_x", out)


if __name__ == "__main__":
    unittest.main()
