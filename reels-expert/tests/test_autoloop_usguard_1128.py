"""Task 0.1 (autopilot wiring, Nov 28): no account replace while US share is not measurable.

Every autoloop path that ends in an account replace: _plan_48h_fail (Qualification failed at the 48-hour read), _plan_act
REPLACE_ACCOUNT (Qualification: record REPLACE; other stages: operator card) and REPLACE_ACCOUNT_USR (operator card).
With the owner's rule live (R-REPLACE-NEEDS-US in the rules of record) and no US reading, each becomes ONE question to
Vincent, "Replace, or wait for the phone read?", default hold. With a US reading the plan is unchanged. With the rule not
live (the default) nothing changes at all.
verdicts5 (Vincent 2026-12-01 "Ok i approve"): the question is gone. Unknown US share = a wait ("waiting for the phone read"): no
verdict, no question, re-checked every hourly run, whether or not the rule is in the table. Tests marked verdicts5 check that.
Run: .venv/bin/python -m unittest tests.test_autoloop_usguard_1128
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
from tests import test_autoloop as TA  # noqa: E402

guide = TA.guide

Q = "Replace, or wait for the phone read?"


def _paths():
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


class Base(unittest.TestCase):
    def setUp(self):
        self.on, self.us = False, None
        self.p = [mock.patch.object(A, "us_guard_on", lambda: self.on),
                  mock.patch.object(A, "_us_measured", lambda group: self.us),
                  mock.patch.object(A, "_qual_read_due", lambda tid: (True, "the last Reel is 60 h old (read at 48 h)")),
                  mock.patch.object(A, "_short_of_reels", lambda tid: False)]
        import auto_verdict as AV
        self.p.append(mock.patch.object(AV, "decide_hold", lambda tid: None))
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def plan(self, g, s):
        return A.plan(g, s, A.DEFAULT_RULES)


class PlanGuard(Base):
    def test_rule_not_live_still_waits(self):
        """verdicts5: the wait does not depend on R-REPLACE-NEEDS-US being in the table (was: rule off = replace)."""
        for name, g, s in _paths():
            self.on, self.us = False, None
            a = self.plan(g, s)
            self.assertEqual("wait", a["kind"], name)
            self.assertNotEqual(Q, a.get("title"), name)

    def test_not_measurable_is_a_wait_not_a_question(self):
        """verdicts5 (was: one question to Vincent with a hold default)."""
        for name, g, s in _paths():
            self.on, self.us = False, 34.5
            before = self.plan(g, s)
            self.on, self.us = True, None
            a = self.plan(g, s)
            self.assertEqual("wait", a["kind"], name)
            self.assertTrue(a.get("us_wait"), name)
            self.assertEqual("waiting for the phone read", a["summary"], name)
            self.assertFalse(str(a.get("title") or "").startswith(Q), name)
            for k in ("value", "by", "basis", "fail_48h", "autopilot_only", "owner_call", "recommend", "us_hold"):
                self.assertNotIn(k, a, f"{name}: {k} must not survive into the wait")
            self.assertEqual(before["id"] + ":US_WAIT", a["id"], name)
            self.assertEqual(s["code"], a["code"], name)

    def test_us_reading_present_is_unchanged(self):
        for name, g, s in _paths():
            self.on, self.us = False, 34.5
            before = self.plan(g, s)
            self.on = True
            self.assertEqual(before, self.plan(g, s), name)

    def test_other_plans_untouched(self):
        self.on, self.us = True, None
        g = {"test_id": "camp_q", "stage": "account_qualification", "account": "acct"}
        a = self.plan(g, {"code": "QUALIFY_READY"})
        self.assertEqual(("decide", "QUALIFY"), (a["kind"], a["value"]))
        v2 = self.plan(g, {"code": "QUALIFICATION_V2"})
        self.assertEqual("v2", v2["kind"])

    def test_execute_refuses_a_held_replace(self):
        """Belt and braces: even if a held item reached execute(), no REPLACE is recorded."""
        self.on, self.us = True, None
        g, s = _paths()[1][1], _paths()[1][2]
        a = self.plan(g, s)
        with self.assertRaises(ValueError):
            A.execute(a)


class Measured(unittest.TestCase):
    """_us_measured reads the read summary's reach-weighted US share (the same number the verdict uses)."""

    def _camp(self, us):
        rows = [{"n": i, "published_at": "2026-11-20T10:00:00Z", "reach": 500, "views": 400, "us_pct": us} for i in range(1, 7)]
        return {"id": "camp_q", "ofm_stage": "account_qualification", "profile_id": "p1",
                "qualification_read": {"rows": rows}}

    def test_none_without_us_pct_and_number_with_it(self):
        import state as S
        for us, want_none in ((None, True), (40, False)):
            camp = self._camp(us)
            with mock.patch.object(S, "get_campaign", lambda tid, c=camp: c), \
                    mock.patch.object(S, "get_campaigns", lambda c=camp: [c]):
                got = A._us_measured({"test_id": "camp_q", "account": "p1"})
            self.assertEqual(want_none, got is None, (us, got))

    def test_unreadable_is_not_measurable(self):
        import state as S
        with mock.patch.object(S, "get_campaign", side_effect=RuntimeError("boom")):
            self.assertIsNone(A._us_measured({"test_id": "camp_q"}))

    def test_usr_path_needs_every_open_test_on_the_account(self):
        import state as S
        a, b = self._camp(40), self._camp(None)
        a["id"], b["id"] = "camp_s", "camp_t"
        a["ofm_stage"] = b["ofm_stage"] = "stage_a"
        with mock.patch.object(S, "get_campaign", lambda tid: {"camp_s": a, "camp_t": b}.get(tid)), \
                mock.patch.object(S, "get_campaigns", lambda: [a, b]):
            self.assertIsNone(A._us_measured({"test_id": "camp_s", "account": "p1", "code": "REPLACE_ACCOUNT_USR"}))
            self.assertIsNotNone(A._us_measured({"test_id": "camp_s", "account": "p1"}))


class Switch(unittest.TestCase):
    def test_off_unless_the_rule_is_in_the_table(self):
        import upstream_switches as UP
        d = Path(tempfile.mkdtemp())
        f = d / "rules.json"
        with mock.patch.object(UP, "RULES", f):
            UP.forget()
            self.assertTrue(A.us_guard_on(), "missing table = the guard holds (AUDIT_ENG fixes3 #1, was: off)")
            f.write_text("{not json", encoding="utf-8")
            UP.forget()
            self.assertTrue(A.us_guard_on(), "half-written table = the guard holds (AUDIT_ENG fixes3 #1, was: off)")
            f.write_text(json.dumps({"rules": [{"id": "R-QUAL"}]}), encoding="utf-8")
            UP.forget()
            self.assertFalse(A.us_guard_on(), "rule absent = off")
            f.write_text(json.dumps({"rules": [{"id": A.US_GUARD_RULE, "text": "x"}]}), encoding="utf-8")
            UP.forget()
            self.assertTrue(A.us_guard_on(), "rule live = on")
        UP.forget()


class Defaults(Base):
    """The question's default is 'hold' in both default readers, so the Chief of Staff can only ever keep it as is."""

    def test_no_question_left_to_default(self):
        """verdicts5: there is no question any more, so no default reader can ever turn it into a replace (was: both readers read hold)."""
        self.on, self.us = True, None
        for name, g, s in _paths():
            a = self.plan(g, s)
            self.assertEqual("wait", a["kind"], name)
            self.assertNotIn("recommend", a, name)
            self.assertNotIn("value", a, name)


class RunGuard(TA.Autoloop):
    """Through A.run(): Autopilot mode, rule live, no US reading -> one question, nothing executed, never twice."""

    def go(self, g, us):
        self.x.stop()
        seen = []
        try:
            with mock.patch.object(A, "execute", lambda a: seen.append(a) or "ok"), \
                    mock.patch.object(A, "_qual_read_due", lambda tid: (True, "the last Reel is 60 h old (read at 48 h)")), \
                    mock.patch.object(A, "us_guard_on", lambda: True), \
                    mock.patch.object(A, "_us_measured", lambda group: us):
                r = self.run_with(g)
        finally:
            self.x.start()
        return r, seen

    def test_autopilot_mode_waits_instead_of_replacing(self):
        """verdicts5 (was: asks instead of replacing)."""
        A.sign({}, by="Vincent"); A.set_mode(True)
        g = guide(("camp_q", "account_qualification", "POST_MORE_OR_REVIEW_ACCOUNT", None),
                  ("camp_r", "account_qualification", "REPLACE_ACCOUNT", None),
                  ("camp_s", "usr_repair", "REPLACE_ACCOUNT_USR", None))
        r, seen = self.go(g, None)
        self.assertEqual([], seen, "no replace executed")
        self.assertEqual([], [q for q in r["open_exceptions"] if q["id"].endswith((":US_HOLD", ":US_WAIT"))], "no question")
        self.assertEqual(3, len(A._load(A.STATUS, {}).get("waiting") or {}))
        r, seen = self.go(g, None)
        self.assertEqual([], seen)
        self.assertEqual(3, len(A._load(A.STATUS, {}).get("waiting") or {}), "still waiting the next hour, never a question")

    def test_autopilot_mode_with_a_reading_replaces_as_before(self):
        A.sign({}, by="Vincent"); A.set_mode(True)
        g = guide(("camp_q", "account_qualification", "POST_MORE_OR_REVIEW_ACCOUNT", None))
        r, seen = self.go(g, 22.0)
        self.assertEqual(1, len(seen))
        self.assertEqual(("decide", "REPLACE"), (seen[0]["kind"], seen[0]["value"]))


def load_tests(loader, tests, pattern):
    """Only this file's tests (RunGuard borrows test_autoloop's fixture, not its tests)."""
    suite = unittest.TestSuite()
    for cls in (PlanGuard, Measured, Switch, Defaults):
        suite.addTests(loader.loadTestsFromTestCase(cls))
    for name in sorted(n for n in RunGuard.__dict__ if n.startswith("test_")):
        suite.addTest(RunGuard(name))
    return suite


if __name__ == "__main__":
    unittest.main()
