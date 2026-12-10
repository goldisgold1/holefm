"""judge-1203 part 1: a code verdict stands unless Vincent overrules it within 24 h (Vincent Dec 3: "yes the code should be that").
Runs on the autoloop test harness (temp policy / status, stubbed guide, execute recorded, never the live board or wakes).
Run: .venv/bin/python -m unittest tests.test_judge_1203"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import autoloop as A  # noqa: E402
import judge as J  # noqa: E402
import state as S  # noqa: E402
from tests import test_autoloop as TA  # noqa: E402

QUAL = ("camp_1", "account_qualification", "QUALIFY_READY", None)   # a code verdict the autopilot records itself (R1)
STAGEA = ("camp_3", "stage_a", "QUALIFY_READY", None)               # an owner_call verdict: Vincent's question outside Autopilot mode


def _z(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


class Window(unittest.TestCase):
    run_with = TA.Autoloop.run_with   # the autoloop harness, without re-running its own tests

    def setUp(self):
        TA.Autoloop.setUp(self)
        self.camps = []
        self.cp = mock.patch.object(S, "get_campaigns", lambda *a, **k: list(self.camps))
        self.cp.start()
        A.sign({}, by="Vincent", words="go")

    def tearDown(self):
        self.cp.stop()
        TA.Autoloop.tearDown(self)

    def on(self, h=24):
        A.set_verdict_window(h, by="owner (test)", words=J.WORDS)

    def age(self, aid, hours):
        """Move a recorded verdict back in time."""
        st = A._load(A.STATUS, {})
        r = st["verdict_window"][aid]
        t = datetime.now(timezone.utc) - timedelta(hours=hours)
        r["verdict_at"], r["overrule_by"] = _z(t), _z(t + timedelta(hours=24))
        A._save(A.STATUS, st)

    def test_off_acts_at_once_as_before(self):
        self.run_with(TA.guide(QUAL))
        self.assertEqual(["camp_1:QUALIFY_READY"], self.ran)

    def test_waits_24h_then_applies_without_a_click(self):
        self.on()
        self.run_with(TA.guide(QUAL))
        self.assertEqual([], self.ran, "a code verdict waits for the window")
        st = A._load(A.STATUS, {})
        rec = st["verdict_window"]["camp_1:QUALIFY_READY"]
        self.assertEqual("QUALIFY", rec["value"])
        self.assertIsNone(rec["applied_at"])
        self.assertAlmostEqual(24 * 3600, (J._dt(rec["overrule_by"]) - J._dt(rec["verdict_at"])).total_seconds(), delta=2)
        self.assertIn("unless Vincent overrules", st["waiting"]["camp_1:QUALIFY_READY"]["why"])
        self.run_with(TA.guide(QUAL))
        self.assertEqual([], self.ran, "still inside 24 h")
        self.age("camp_1:QUALIFY_READY", 25)
        self.run_with(TA.guide(QUAL))
        self.assertEqual(["camp_1:QUALIFY_READY"], self.ran, "after 24 h it applies by itself")
        rec = A._load(A.STATUS, {})["verdict_window"]["camp_1:QUALIFY_READY"]
        self.assertTrue(rec["applied_at"])
        self.run_with(TA.guide(QUAL))
        self.assertEqual(1, len(self.ran), "never twice")

    def test_overrule_inside_24h_stops_it(self):
        self.on()
        self.run_with(TA.guide(QUAL))
        with self.assertRaises(ValueError):
            J.overrule("camp_1", by="grok-chief", words="no")
        J.overrule("camp_1", by="owner (dashboard)", words="no, keep it running")
        self.age("camp_1:QUALIFY_READY", 30)
        self.run_with(TA.guide(QUAL))
        self.assertEqual([], self.ran, "an overruled verdict never applies")
        rec = A._load(A.STATUS, {})["verdict_window"]["camp_1:QUALIFY_READY"]
        self.assertEqual("owner (dashboard)", rec["overruled"]["by"])
        self.assertIsNone(rec["applied_at"])

    def test_owner_decision_on_the_test_is_an_overrule(self):
        self.on()
        self.run_with(TA.guide(QUAL))
        later = _z(datetime.now(timezone.utc) + timedelta(minutes=1))
        self.camps = [{"id": "camp_1", "qualification_read": {"decision": {"value": "V2", "by": "owner (Tests page)", "at": later}}}]
        self.age("camp_1:QUALIFY_READY", 0)
        st = A._load(A.STATUS, {}); r = st["verdict_window"]["camp_1:QUALIFY_READY"]
        r["overrule_by"] = _z(datetime.now(timezone.utc) - timedelta(hours=1)); A._save(A.STATUS, st)
        self.run_with(TA.guide(QUAL))
        self.assertEqual([], self.ran)
        self.assertEqual("V2", A._load(A.STATUS, {})["verdict_window"]["camp_1:QUALIFY_READY"]["overruled"]["value"])

    def test_unanswered_question_applies_after_24h(self):
        self.on()
        r = self.run_with(TA.guide(STAGEA))
        self.assertEqual([], self.ran)
        q = r["open_exceptions"][0]
        st = A._load(A.STATUS, {})
        st["exceptions"][q["id"]]["since"] = _z(datetime.now(timezone.utc) - timedelta(hours=25))
        A._save(A.STATUS, st)
        self.run_with(TA.guide(STAGEA))
        self.assertEqual(["camp_3:QUALIFY_READY:record"] if q["id"].endswith(":record") else [q["id"]], self.ran)
        st = A._load(A.STATUS, {})
        self.assertEqual("done", st["exceptions"][q["id"]]["status"])
        self.assertTrue(st["verdict_window"][q["id"]]["applied_at"])

    def test_answered_no_is_an_overrule(self):
        self.on()
        r = self.run_with(TA.guide(STAGEA))
        q = r["open_exceptions"][0]
        A.answer(q["n"], "no", by="owner (dashboard)")
        st = A._load(A.STATUS, {})
        st["exceptions"][q["id"]]["since"] = _z(datetime.now(timezone.utc) - timedelta(hours=25))
        A._save(A.STATUS, st)
        self.run_with(TA.guide(STAGEA))
        self.assertEqual([], self.ran, "Vincent said no: it never applies")


if __name__ == "__main__":
    unittest.main()
