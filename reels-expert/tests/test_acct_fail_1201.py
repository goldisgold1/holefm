"""acctfail-1201: a failed account test records itself, Elle gets ONE card, Vincent gets none.

Vincent, Dec 1 2026 (his newest words; they override R-REPLACE-PROPOSAL, whose text PC Claude files separately): "Its not suppose to
ask me, if it pass it pass, and if it fail, it prompt elle to remove it from zernios and shit, and tell her to make new account base
on the goals".
Rules, each broken once here:
 F1 a PASS records QUALIFY and nothing else: no card for anyone.
 F2 every replace path (48-hour fail, no-V2 fail, REPLACE_ACCOUNT, REPLACE_ACCOUNT_USR) plans the replace itself, never a proposal
    card for Vincent, even with R-REPLACE-PROPOSAL still in the rule table.
 F3 R-REPLACE-NEEDS-US first: no measured US share = never a replace (the hold question, unchanged), proposal rule or not.
 F4 an Autopilot-mode run acts on the replace itself and opens no question.
 F5 Elle's card: one per account (request id acctfail-<profile id>), owner coo, a title her own views show her (step "accounts"),
    (a) remove @handle from Zernio and from posting, (b) make a new account for <model> with the goal numbers from the one
    account-demand store, (c) the setup checklist pointer; no % number; numbers that cannot be read are never guessed.
 F6 R3 (no Test verdict exists) archives the account on Accounts once, after the card; R1 leaves the archive to the verdict follow-on.
 F7 the R-ACCOUNT-RETIRE sweep leaves Elle's card open (it still closes every other item about the account).
 F8 the verdict follow-on finds Elle's card and adds no second Elle item (no COO problem beside it).
 F9 the spare pool adds no second Elle card ("set up the next spare") beside hers; its COS card stays.
Every state path is a temp dir; live state/ writes are refused (the guard of tests/test_autoloop_k_1128).
Run: .venv/bin/python -m unittest tests.test_acct_fail_1201
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import autopilot_scope as AS  # noqa: E402
from tests import test_autoloop_k_1128 as K  # noqa: E402

setUpModule, tearDownModule = K.setUpModule, K.tearDownModule
guide, table = K.guide, K.table
LIVE = ({"id": A.REPLACE_PROPOSAL_RULE}, {"id": A.NO_V2_RULE}, {"id": A.NO_REPAIR_RULE})   # all three in force, as live today


def _paths():
    """(name, group, step, kind, value) for every replace path in autoloop.plan."""
    q = {"test_id": "camp_1", "stage": "account_qualification", "account": "ig_9", "steps": [{"code": "POST_MORE_OR_REVIEW_ACCOUNT"}]}
    return [
        ("48h_fail", q, {"code": "POST_MORE_OR_REVIEW_ACCOUNT", "title": "t", "why": "short of 100-view Reels"}, "decide", "REPLACE"),
        ("no_v2", {"test_id": "camp_1", "stage": "account_qualification", "account": "ig_9"},
         {"code": "QUALIFICATION_V2", "title": "t", "why": "V1 under 30%"}, "decide", "REPLACE"),
        ("replace_qual", {"test_id": "camp_1", "stage": "account_qualification", "account": "ig_9"},
         {"code": "REPLACE_ACCOUNT", "title": "t", "why": "V2 also under 30%"}, "decide", "REPLACE"),
        ("replace_other", {"test_id": "camp_2", "stage": "stage_a", "account": "ig_9"},
         {"code": "REPLACE_ACCOUNT", "title": "t", "why": "replace"}, "operator", None),
        ("replace_usr", {"test_id": "camp_2", "stage": "usr_repair", "account": "ig_9"},
         {"code": "REPLACE_ACCOUNT_USR", "title": "t", "why": "two clusters missed USR"}, "operator", None),
    ]


class Plans(K.Base):
    def setUp(self):
        super().setUp()
        self.us = 22.0
        import auto_verdict as AV
        self.q = [mock.patch.object(A, "_table_rule", table(*LIVE)), mock.patch.object(A, "us_guard_on", lambda: True),
                  mock.patch.object(A, "_us_measured", lambda group: self.us),
                  mock.patch.object(A, "_qual_read_due", lambda tid: (True, "the last Reel is 60 h old (read at 48 h)")),
                  mock.patch.object(AV, "decide_hold", lambda tid: None)]
        for x in self.q:
            x.start()

    def tearDown(self):
        for x in self.q:
            x.stop()
        super().tearDown()

    def test_f1_pass_records_and_makes_no_card(self):
        a = A.plan({"test_id": "camp_1", "stage": "account_qualification", "account": "ig_9"},
                   {"code": "QUALIFY_READY", "title": "t", "why": "passes"}, A.DEFAULT_RULES)
        self.assertEqual(("decide", "QUALIFY", "R1"), (a["kind"], a["value"], a["rule"]))
        import problems as PB
        made = []
        self.x.stop()
        try:
            with mock.patch.object(A, "_decide", lambda *a, **k: "camp_1: decision QUALIFY"), \
                    mock.patch.object(A, "_operator_card", lambda a: made.append(("elle", a)) or "card"), \
                    mock.patch.object(A, "_archive_failed", lambda a: made.append(("archive", a)) or "archived", create=True), \
                    mock.patch.object(PB, "log", lambda **k: made.append(("problem", k)) or {"problem": {"id": "PB-X"}}):
                out = A.execute(a)
        finally:
            self.x.start()
        self.assertEqual("camp_1: decision QUALIFY", out)
        self.assertEqual([], made, "a pass is recorded and nothing else: no card, no problem, no archive")

    def test_f2_every_replace_path_replaces_itself(self):
        for name, g, s, kind, value in _paths():
            with self.subTest(name):
                a = A.plan(g, s, A.DEFAULT_RULES)
                self.assertEqual(kind, a["kind"], f"{name}: {a}")
                self.assertFalse(a.get("always_proposal"), name)
                self.assertNotIn("proposal", a, name)
                self.assertFalse(str(a["id"]).endswith(":PROPOSAL"), name)
                if value:
                    self.assertEqual(value, a["value"], name)

    def test_f3_no_us_reading_never_replaces(self):
        """verdicts5 (Vincent 2026-12-01): no US reading = a wait ("waiting for the phone read"), no question (was: the hold question)."""
        self.us = None
        for name, g, s, _kind, _value in _paths():
            with self.subTest(name):
                a = A.plan(g, s, A.DEFAULT_RULES)
                self.assertEqual("wait", a["kind"], f"{name}: {a}")
                self.assertTrue(a.get("us_wait"), name)
                self.assertTrue(a["id"].endswith(":US_WAIT"), name)
                self.x.stop()
                try:
                    with self.assertRaises(ValueError):
                        A.execute(a)
                finally:
                    self.x.start()

    def test_f4_autopilot_run_acts_without_asking(self):
        self.away()
        r = self.run_with(guide(("camp_1", "account_qualification", "REPLACE_ACCOUNT", None),
                                ("camp_2", "usr_repair", "REPLACE_ACCOUNT_USR", None)))
        self.assertEqual(["camp_1:REPLACE_ACCOUNT", "acct:REPLACE_ACCOUNT_USR"], self.ran)
        self.assertEqual([], r["open_exceptions"], "nothing is asked")
        self.run_with(guide(("camp_1", "account_qualification", "REPLACE_ACCOUNT", None)))
        self.assertEqual(2, len(self.ran), "never twice")


class ElleBase(K.NoLiveWrites):
    """_operator_card on a fake board, a fake account list and a temp account-demand store (fixtures only, no tests)."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.created, self.conflict = [], False
        import account_demand as AD
        import funnels as F
        import models as M
        import state as S
        import work_planning as WP
        self.rows = {"ig_9": {"id": "ig_9", "label": "IG9 scarlett_9_rosie", "ig_handle": "scarlett_9_rosie", "platform": "instagram"}}
        self.snapshot = {"at": "2026-12-01T13:00:38Z", "models": [
            {"model": "M1", "name": "Scarlett", "target": 7, "qualified": 2, "on_way": 0, "need": 5, "make": 35,
             "rate": {"pct": 14}, "pace": {"label": "Dec 31"}}]}

        def apply(action, patch=None, expected_revision=None, request_id=None, reason=None, **k):
            if self.conflict:
                raise WP.WorkPlanningError("the request id was used for another change", "request_conflict", 409)
            self.created.append({"action": action, "patch": patch, "request_id": request_id})
            return {"task": {"id": f"wp_{len(self.created)}"}}

        self.p = [mock.patch.dict(os.environ, {"ACCOUNT_DEMAND_STATE_DIR": str(self.d)}),
                  mock.patch.object(WP, "view", lambda **k: {"revision": 1}), mock.patch.object(WP, "apply", apply),
                  mock.patch.object(S, "get_campaign", lambda tid: {"id": tid, "profile_id": "ig_9", "name": "IG9 qualification"}),
                  mock.patch.object(F, "profiles", lambda **k: list(self.rows.values())),
                  mock.patch.object(M, "of_account", lambda pid, d=None: "M1" if pid == "ig_9" else None),
                  mock.patch.object(M, "load", lambda: {"models": {"M1": {"name": "Scarlett", "status": "live"}}, "accounts": {}})]
        for x in self.p:
            x.start()
        self.write_snapshot(self.snapshot)
        self.AD = AD

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def write_snapshot(self, snap):
        (self.d / "account_demand.json").write_text(json.dumps({"snapshot": snap}))

    def card(self, **a):
        base = {"test_id": "camp_1", "code": "REPLACE_ACCOUNT", "account": "ig_9", "rule": "R1", "value": "REPLACE", "kind": "decide",
                "summary": "record REPLACE; operator prepares a new account", "why": "V2 also under 30%"}
        return A._operator_card({**base, **a})


class ElleCard(ElleBase):
    def test_f5_one_card_for_elle_with_the_three_parts(self):
        out = self.card(fail_48h=True)
        self.assertEqual(1, len(self.created))
        c = self.created[0]
        p, title, details = c["patch"], c["patch"]["title"], c["patch"]["details"]
        self.assertEqual("acctfail-ig_9", c["request_id"], "one card per account")
        self.assertEqual("create", c["action"])
        self.assertEqual("coo", p["owner"])
        self.assertEqual("accounts", AS.step_of(title), f"Elle's views must show it to her: {title}")
        self.assertIn("@scarlett_9_rosie", title)
        self.assertIn("Zernio", title)
        self.assertIn("new account for Scarlett", title)
        self.assertIn("Remove @scarlett_9_rosie from Zernio and from posting", details)
        self.assertIn("Make a new account for Scarlett", details)
        self.assertIn("5 more qualified accounts", details)
        self.assertIn("2 of 7 qualified", details)
        self.assertIn("about 35", details)
        self.assertIn("Make new accounts", details)
        self.assertIn("setup checklist", details)
        self.assertIn("R-NEW-ACCOUNTS", details)
        self.assertIn("100 views by the 48-hour read", details)
        self.assertNotIn("%", title + details, "Elle sees no US share or other positioning numbers")
        self.assertNotIn("$", title + details, "nor money numbers")
        self.assertEqual({}, p["links"], "no Test link: the Test page shows US share numbers")
        self.assertIn("wp_1", out)

    def test_f5_same_account_never_twice(self):
        self.card()
        self.card(test_id="camp_2", code="REPLACE_ACCOUNT_USR", kind="operator", rule="R3", value=None)
        self.assertEqual({"acctfail-ig_9"}, {c["request_id"] for c in self.created}, "the R3 path keys the same card")
        self.conflict = True
        self.assertIn("already", self.card())

    def test_f5_unreadable_goal_numbers_are_never_guessed(self):
        self.write_snapshot(None)
        self.card()
        details = self.created[0]["patch"]["details"]
        self.assertNotIn("more qualified", details)
        self.assertIn("Make new accounts", details)
        self.assertIn("could not be read", details)

    def test_f5_goal_already_met_says_so(self):
        self.write_snapshot({"models": [{"model": "M1", "name": "Scarlett", "target": 2, "qualified": 2, "need": 0, "make": 0}]})
        self.card()
        details = self.created[0]["patch"]["details"]
        self.assertIn("2 of 2 qualified", details)
        self.assertNotIn("more qualified", details)


class Archive(K.NoLiveWrites):
    """F6 on a fake account list; the archive call and its audit line are captured."""

    def setUp(self):
        import auto_verdict as AV
        import funnels as F
        self.rows = {"ig_9": {"id": "ig_9", "label": "IG9 scarlett_9_rosie", "ig_handle": "scarlett_9_rosie", "platform": "instagram"}}
        self.archived, self.audits, self.order = [], [], []

        def arch(pid, on):
            self.archived.append((pid, on))
            self.order.append("archive")
            self.rows[pid]["archived"] = True
        self.p = [mock.patch.object(F, "profiles", lambda **k: [dict(r) for r in self.rows.values()]),
                  mock.patch.object(F, "archive_profile", arch),
                  mock.patch.object(AV, "audit", lambda *a, **k: self.audits.append(a) or {}),
                  mock.patch.object(A, "_operator_card", lambda a: self.order.append("card") or "Elle (COO) card wp_1")]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def test_f6_r3_archives_once_after_the_card(self):
        a = {"kind": "operator", "code": "REPLACE_ACCOUNT_USR", "id": "ig_9:REPLACE_ACCOUNT_USR", "test_id": "camp_2", "account": "ig_9",
             "rule": "R3", "summary": "two clusters missed USR on this account: operator prepares a replacement", "why": "2 misses"}
        out = A.execute(a)
        self.assertEqual([("ig_9", True)], self.archived)
        self.assertEqual(["card", "archive"], self.order, "the card first: a failed archive is retried, the card is never lost")
        self.assertEqual(1, len(self.audits))
        self.assertIn("archived", out)
        out2 = A.execute(a)
        self.assertEqual(1, len(self.archived), "already archived: left alone")
        self.assertIn("already archived", out2)

    def test_f6_account_not_on_accounts_is_said_not_raised(self):
        out = A.execute({"kind": "operator", "code": "REPLACE_ACCOUNT_USR", "id": "ig_77:REPLACE_ACCOUNT_USR", "test_id": "camp_2",
                         "account": "ig_77", "rule": "R3", "summary": "s"})
        self.assertEqual([], self.archived)
        self.assertIn("not on Accounts", out)

    def test_f6_r1_leaves_the_archive_to_the_verdict_follow_on(self):
        with mock.patch.object(A, "_decide", lambda *a, **k: "camp_1: decision REPLACE"):
            out = A.execute({"kind": "decide", "test_id": "camp_1", "value": "REPLACE", "rule": "R1", "code": "REPLACE_ACCOUNT",
                             "account": "ig_9"})
        self.assertEqual([], self.archived)
        self.assertIn("card wp_1", out)

    def test_f6_r1_card_failure_keeps_the_verdict_and_says_so(self):
        with mock.patch.object(A, "_decide", lambda *a, **k: "camp_1: decision REPLACE"), \
                mock.patch.object(A, "_operator_card", mock.Mock(side_effect=RuntimeError("board down"))):
            out = A.execute({"kind": "decide", "test_id": "camp_1", "value": "REPLACE", "rule": "R1", "code": "REPLACE_ACCOUNT"})
        self.assertIn("decision REPLACE", out)
        self.assertIn("NOT written", out)
        self.assertIn("board down", out)


class Sweep(K.NoLiveWrites):
    """F7: account_retire.sweep (dry) on a temp board with one archived account."""

    def setUp(self):
        import account_retire as AR
        import funnels as F
        import problems as PB
        self.d = Path(tempfile.mkdtemp())
        rows = [{"id": "ig_9", "label": "IG9 scarlett_9_rosie", "ig_handle": "scarlett_9_rosie", "archived": True, "platform": "instagram"},
                {"id": "ig_19", "label": "IG19 scarlett_19_rosie", "ig_handle": "scarlett_19_rosie", "platform": "instagram"}]
        tasks = [{"id": "wp_elle", "status": "planned", "owner": "coo", "source_key": "manual:acctfail-ig_9",
                  "title": "@scarlett_9_rosie failed: remove it from Zernio and make a new account for Scarlett", "links": {"test_id": "camp_1"}},
                 {"id": "wp_old", "status": "planned", "owner": "coo", "source_key": "manual:wk-warmup-ig_9",
                  "title": "Warm up @scarlett_9_rosie today", "links": {}},
                 {"id": "wp_live", "status": "planned", "owner": "coo", "source_key": "manual:wk-warmup-ig_19",
                  "title": "Warm up @scarlett_19_rosie today", "links": {}}]
        (self.d / "work_planning.json").write_text(json.dumps({"tasks": tasks}))
        # the later steps read the live day planner, warm-up, Qualification bank and flow stores: kept out (an import that fails
        # is one error line in the sweep's report, which is all this test needs from them)
        self.p = [mock.patch.object(AR, "STATE", self.d), mock.patch.object(F, "profiles", lambda **k: [dict(r) for r in rows]),
                  mock.patch.object(PB, "_read", lambda: {"problems": []}),
                  mock.patch.dict(sys.modules, {"day_planner": None, "warmup": None, "qual_bank": None, "qual_flow": None})]
        for x in self.p:
            x.start()
        self.AR = AR

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def test_f7_sweep_keeps_elles_card_open(self):
        out = self.AR.sweep(dry=True, only="ig_9")
        closed = [c["id"] for c in out["closed"].get("cards") or []]
        self.assertEqual(["wp_old"], closed, "every other item about the account still closes")
        self.assertIn("wp_elle", [k["id"] for k in out.get("kept") or []])


class FollowOn(K.NoLiveWrites):
    """F8: auto_verdict._replace with Elle's card already on a fake board."""

    def setUp(self):
        import account_stage as AST
        import auto_verdict as AV
        import funnels as F
        import problems as PB
        self.problems, self.made, self.archived = [], [], []
        self.tasks = {"wp_elle": {"id": "wp_elle", "status": "planned", "owner": "coo", "source_key": "manual:acctfail-ig_9",
                                  "scheduled_date": "2026-12-01",
                                  "title": "@scarlett_9_rosie failed: remove it from Zernio and make a new account for Scarlett"}}
        self.p = [mock.patch.object(F, "profiles", lambda **k: [{"id": "ig_9", "label": "IG9 scarlett_9_rosie"}]),
                  mock.patch.object(F, "archive_profile", lambda pid, on: self.archived.append(pid)),
                  mock.patch.object(AV, "_board", lambda: (None, 1, dict(self.tasks))),
                  mock.patch.object(AV, "audit", lambda *a, **k: {}),
                  mock.patch.object(PB, "log", lambda **k: self.problems.append(k) or {"problem": {"id": "PB-1"}}),
                  mock.patch.object(AST, "accounts", lambda include_archived=False: [
                      {"profile_id": "ig_9", "archived": False, "qualified_ever": False, "stage": "failed_qualification"}]),
                  mock.patch.object(A, "_operator_card", lambda a: self.made.append(a) or "made")]
        for x in self.p:
            x.start()
        self.AV = AV

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def test_f8_follow_on_finds_the_card_and_adds_no_second_item(self):
        rec, report = {}, {"held": [], "archived": [], "errors": []}
        c = {"id": "camp_1", "profile_id": "ig_9", "name": "IG9 qualification", "ofm_stage": "account_qualification"}
        d = {"value": "REPLACE", "by": "rule R1 (Autopilot mode)", "at": "2026-12-01T13:10:00+00:00", "basis": "b"}
        self.AV._replace(c, d, True, rec, report)
        self.assertEqual("wp_elle", (rec.get("card") or {}).get("id"), "her card is found by its key")
        self.assertEqual([], self.made, "no second card")
        self.assertEqual([], self.problems, "no COO problem beside her card")
        self.assertEqual(["ig_9"], self.archived, "the account still leaves Accounts (the existing path)")


class Pool(K.NoLiveWrites):
    """F9: account_pool.run on temp state; the cards it would write are captured."""

    def setUp(self):
        import account_pool as AP
        import auto_verdict as AV
        self.d = Path(tempfile.mkdtemp())
        (self.d / "accounts.json").write_text(json.dumps({"profiles": [
            {"id": "ig_9", "label": "IG9 scarlett_9_rosie", "platform": "instagram", "archived": True},
            {"id": "ig_19", "label": "IG19 scarlett_19_rosie", "platform": "instagram"}]}))
        (self.d / "campaigns.json").write_text(json.dumps({"campaigns": []}))
        (self.d / "account_pool.json").write_text(json.dumps({
            "known_failed": {}, "assigned": {}, "cards": {}, "spares": [],
            "accounts": [{"profile_id": "ig_9", "label": "IG9 scarlett_9_rosie"}],
            "tests_by_account": {"ig_9": [{"id": "camp_1", "stage": "account_qualification", "cluster": None}]}}))
        self.tasks = [{"id": "wp_elle", "status": "planned", "owner": "coo", "source_key": "manual:acctfail-ig_9",
                       "title": "@scarlett_9_rosie failed: remove it from Zernio and make a new account for Scarlett"}]
        (self.d / "work_planning.json").write_text(json.dumps({"tasks": self.tasks}))
        self.cards = []
        fake_ca = mock.Mock()
        fake_ca.cached_all = lambda: {"accounts": []}
        self.p = [mock.patch.object(AP, "STATE", self.d), mock.patch.object(AP, "OUT", self.d / "account_pool.json"),
                  mock.patch.dict(sys.modules, {"checklist_auto": fake_ca}),
                  mock.patch.object(AV, "_card", lambda kind, owner, title, details, tid, key, live, **k:
                                    self.cards.append((owner, key, title)) or {"id": f"wp_{key}"})]
        for x in self.p:
            x.start()
        self.AP = AP

    def tearDown(self):
        for x in self.p:
            x.stop()
        super().tearDown()

    def test_f9_pool_adds_no_second_elle_card(self):
        out = self.AP.run(dry=False, now=datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc))
        keys = [k for _o, k, _t in self.cards]
        self.assertIn("pool-failed-ig_9", keys, "the COS card about the slot stays")
        self.assertNotIn("pool-next-spare-ig_9", keys, "Elle already has her one card for this account")
        self.assertIn("wp_elle", str(out["cards"].get("next-spare-ig_9")))

    def test_f9_without_her_card_the_pool_card_still_comes(self):
        (self.d / "work_planning.json").write_text(json.dumps({"tasks": []}))
        self.AP.run(dry=False, now=datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc))
        self.assertIn("pool-next-spare-ig_9", [k for _o, k, _t in self.cards])


class RoundTrip(ElleBase):
    """F5/F7/F8/F9 on ONE board: the card is written through a board that keeps work_planning.apply's receipt rules (core/
    work_planning.py: source_key = "manual:" + request id; the same request id with the same edit replays, with a different edit is
    request_conflict), then every reader finds it by the key the writer used, so the four modules cannot drift apart unseen."""

    def setUp(self):
        super().setUp()
        import work_planning as WP
        self.board = self.d / "work_planning.json"
        self.board.write_text(json.dumps({"tasks": [
            {"id": "wp_other", "status": "planned", "owner": "coo", "source_key": "manual:wk-warmup-ig_9",
             "title": "Warm up @scarlett_9_rosie today", "links": {}}], "receipts": []}))

        def apply(action, patch=None, expected_revision=None, request_id=None, reason=None, **k):
            b = json.loads(self.board.read_text())
            fp = json.dumps({"action": action, "patch": patch, "reason": reason}, sort_keys=True)
            rc = next((r for r in b["receipts"] if r["request_id"] == request_id), None)
            if rc:
                if rc["fingerprint"] != fp:
                    raise WP.WorkPlanningError("Request ID was already used for a different edit", "request_conflict", 409)
                return {"task": next(t for t in b["tasks"] if t["id"] == rc["task_id"]), "replayed": True}
            t = {"id": f"wp_{len(b['tasks']) + 1}", "source_key": "manual:" + request_id, "status": "planned", **patch}
            b["tasks"].append(t)
            b["receipts"].append({"request_id": request_id, "fingerprint": fp, "task_id": t["id"]})
            self.board.write_text(json.dumps(b))
            return {"task": t}
        self.rt = mock.patch.object(WP, "apply", apply)
        self.rt.start()

    def tearDown(self):
        self.rt.stop()
        super().tearDown()

    def elle(self):
        return [t for t in json.loads(self.board.read_text())["tasks"] if t["owner"] == "coo" and t["id"] != "wp_other"]

    def test_one_card_on_the_board_and_every_reader_finds_it(self):
        self.card(fail_48h=True)
        self.card(fail_48h=True)                                                         # the same hour again: replayed
        self.snapshot["models"][0]["need"] = 4
        self.write_snapshot(self.snapshot)
        out = self.card(test_id="camp_2", code="REPLACE_ACCOUNT_USR", kind="operator", rule="R3", value=None)   # other words
        self.assertIn("already", out)
        cards = self.elle()
        self.assertEqual(1, len(cards), "one card on the board, whatever path or hour")
        sk = cards[0]["source_key"]
        import account_pool as AP
        import account_retire as AR
        import auto_verdict as AV
        import problems as PB
        # F8: the verdict follow-on finds it by the account
        tasks = {t["id"]: t for t in json.loads(self.board.read_text())["tasks"]}
        self.assertEqual(cards[0]["id"], (AV._find_card(tasks, "camp_9", ["IG9"], "ig_9") or {}).get("id"))
        # F9: the pool sees it
        with mock.patch.object(AP, "STATE", self.d):
            self.assertEqual(cards[0]["id"], AP._elle_card("ig_9"))
        # F7: the hourly sweep and retire() both leave it open, and still close the other card about the account
        self.rows["ig_9"]["archived"] = True
        with mock.patch.object(AR, "STATE", self.d), mock.patch.object(PB, "_read", lambda: {"problems": []}), \
                mock.patch.dict(sys.modules, {"day_planner": None, "warmup": None, "qual_bank": None, "qual_flow": None}):
            out = AR.sweep(dry=True, only="ig_9")
            ret = AR._retire_planning("ig_9", "scarlett_9_rosie", "IG9", {"reason": "test", "at": "2026-12-01T14:00:00Z"}, True)
        self.assertEqual(["wp_other"], [c["id"] for c in out["closed"].get("cards") or []])
        self.assertEqual([cards[0]["id"]], [k["id"] for k in out.get("kept") or []], sk)
        self.assertEqual(["wp_other"], [c["id"] for c in ret["cards"]], "retire() leaves her card open too")


if __name__ == "__main__":
    unittest.main()
