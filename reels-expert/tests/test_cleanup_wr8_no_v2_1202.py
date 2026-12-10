"""cleanup-1202 WR-8: while R-QUAL-NO-V2 is in the rule table, nothing offers a second qualification version (V2), and nothing offers a
background change with it.

Rule R-QUAL-NO-V2 (in force): "A Qualification fail swaps the stage's one lever, the account: no second qualification version. A failed
read is replaced by the machine with Elle's card (R-REPLACE-PROPOSAL); it never happens without a US reading (R-REPLACE-NEEDS-US)."
Vincent Dec 1 2026: "Its not suppose to ask me, if it pass it pass, and if it fail, it prompt elle to remove it from zernios and shit,
and tell her to make new account base on the goals". Vincent Nov 25 (R-FIX-SIZE): "I don't think we should do background changes at
all, just add new outfits (rated) and add US cues to the background and make it obvious".
core/autoloop already turns QUALIFICATION_V2 into REPLACE while the rule is in force; these checks hold the readers people and bots see:
 W1 next_test: a qualification US miss (owner review, RUN_US_SIGNAL_V2, RUN_US_SIGNAL_V2_OR_REPLACE, RUN_ACCOUNT_QUALIFICATION_V2) is
    REPLACE_ACCOUNT with no question for Vincent; no QUALIFICATION_V2 step, no "V2", no Background.
 W2 next_test: the owner options of a passing, inconclusive or unproven qualification name no V2.
 W3 portfolio_engine: a failed qualification step offers replace or keep, never a retest V2 with Background.
 W4 the rule is read from the table: in it = no V2; readable table without it = the old V2 path (the table stays the switch);
    unreadable = no V2 (never offer what the current rule forbids).
Pure: stubs only; the rule table, campaigns and accounts are never read or written.
Run: .venv/bin/python -m unittest tests.test_cleanup_wr8_no_v2_1202"""
from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import next_test as NT  # noqa: E402
import portfolio_engine as PE  # noqa: E402

QUAL = {"id": "q", "profile_id": "acct", "ofm_stage": "account_qualification", "qualification_read": {}}
US_MISS = [{"gate_status": "BELOW_TARGET", "next_action": "OWNER_REVIEW_REQUIRED", "first_failed_kpi": "USR",
            "reason": "Organic US 21% is under 30%."},
           {"gate_status": "BELOW_TARGET", "next_action": "RUN_US_SIGNAL_V2"},
           {"gate_status": "BELOW_TARGET", "next_action": "RUN_US_SIGNAL_V2_OR_REPLACE"},
           {"gate_status": "BELOW_TARGET", "next_action": "RUN_ACCOUNT_QUALIFICATION_V2"},
           {"gate_status": "BELOW_TARGET", "next_action": "REPLACE_ACCOUNT", "first_failed_kpi": "USR",
            "reason": "The matched V2 also stayed under the organic-US threshold."}]


def run(test, verdict):
    return NT.guide_test(test, [test], verdict=verdict, gate1={"accounts": [], "tests": []}, lessons=set(),
                         observed_ecs=set(), clusters={"clusters": []}, feeds={"acct": {"updated_at": "2026-10-19T10:00:00", "reels": []}})


def words(step):
    """The words a person or bot reads, without the rule id itself (R-QUAL-NO-V2 names no V2 offer)."""
    return json.dumps({k: step.get(k) for k in ("code", "title", "why", "needs_owner", "proposal")}).replace("R-QUAL-NO-V2", "")


class Base(unittest.TestCase):
    in_force = True

    def setUp(self):
        for obj, name, val in ((NT, "us_package_suggestion", lambda *a, **k: {"source": "library", "change": NT.US_PACKAGE_FIELDS}),
                               (NT, "_cfg", lambda k, d: d), (NT, "NO_V2_HOOK", lambda: self.in_force)):
            p = mock.patch.object(obj, name, val, create=(name == "NO_V2_HOOK"))   # create: the red run on the old code
            p.start()
            self.addCleanup(p.stop)
        import cluster_choice as CC
        for name in ("check", "usr_check"):
            m = mock.patch.object(CC, name, return_value={"applies": True, "confirmed": True})
            m.start()
            self.addCleanup(m.stop)


class NextTestInForce(Base):
    def test_w1_us_miss_replaces_the_account_and_offers_no_v2(self):
        for v in US_MISS:
            with self.subTest(v["next_action"]):
                g = run(QUAL, v)
                first = g["steps"][0]
                self.assertEqual("REPLACE_ACCOUNT", first["code"])
                self.assertNotIn("QUALIFICATION_V2", [s["code"] for s in g["steps"]])
                self.assertNotIn("V2", words(first))
                self.assertNotIn("ackground", words(first))
                self.assertIn("R-QUAL-NO-V2", first["why"])
                self.assertIsNone(first["needs_owner"], "no question for Vincent (Dec 1: 'Its not suppose to ask me')")

    def test_w2_owner_options_name_no_v2(self):
        ready = run(QUAL, {"gate_status": "OWNER_REVIEW_REQUIRED", "evidence_result": "QUALIFY_READY", "next_action": "OWNER_REVIEW_REQUIRED"})
        inc = run(QUAL, {"gate_status": "UNSCORED", "evidence_result": "INCONCLUSIVE", "next_action": "OWNER_REVIEW_REQUIRED"})
        unp = run(QUAL, {"gate_status": "UNPROVEN", "next_action": "UNPROVEN"})
        for g, code in ((ready, "QUALIFY_READY"), (inc, "QUALIFICATION_INCONCLUSIVE"), (unp, "UNPROVEN_RETIRE")):
            with self.subTest(code):
                s = next(x for x in g["steps"] if x["code"] == code)
                self.assertNotIn("V2", str(s["needs_owner"]))
                self.assertIn("REPLACE", str(s["needs_owner"]).upper())


class NextTestNotInForce(Base):
    in_force = False

    def test_w4_readable_table_without_the_rule_keeps_the_old_v2_path(self):
        self.assertEqual("QUALIFICATION_V2", run(QUAL, US_MISS[1])["steps"][0]["code"])
        old = run(QUAL, US_MISS[-1])["steps"][0]
        self.assertEqual(("REPLACE_ACCOUNT", "confirm the replacement"), (old["code"], old["needs_owner"]))


class RuleRead(unittest.TestCase):
    def read(self, load):
        import rules_of_record as RR
        with mock.patch.object(NT, "NO_V2_HOOK", None), mock.patch.object(RR, "load", load):
            return NT.qual_no_v2()

    def test_w4_rule_in_the_table_means_no_v2(self):
        self.assertTrue(self.read(lambda: {"rules": [{"id": "R-QUAL-NO-V2"}, {"id": "R-REPAIR"}]}))

    def test_w4_table_without_the_rule_means_the_old_path(self):
        self.assertFalse(self.read(lambda: {"rules": [{"id": "R-REPAIR"}]}))

    def test_w4_unreadable_table_never_offers_a_v2(self):
        self.assertTrue(self.read(lambda: None))

        def boom():
            raise OSError("half-written")
        self.assertTrue(self.read(boom))


class Portfolio(unittest.TestCase):
    def step(self, in_force):
        F = types.ModuleType("funnels")
        F.profiles = lambda include_archived=False: [{"id": "ig_f", "platform": "instagram"}]
        F.fresh_setup_summary = lambda pid: {}
        AST = types.ModuleType("account_stage")
        AST._overrides = lambda: {}
        AST.classify = lambda p, tests, verdicts, groups, ov: {
            "stage": "failed_qualification", "handle": "@f", "qualified_ever": False, "via": None, "replaced": False,
            "replace_test": None, "override_cluster_ids": [], "qualifying_test": None, "qual_test": "camp_q", "stage_a_test": None,
            "stage_a_cluster": None, "production_clusters": 0, "production_cluster_ids": [], "last_test": "camp_q"}
        SP = types.ModuleType("slot_plan")
        SP.any_on = lambda: False
        with mock.patch.dict(sys.modules, {"funnels": F, "account_stage": AST, "slot_plan": SP}), \
                mock.patch.object(PE, "okr_target", lambda now=None: {"target": 1, "source": "test"}), \
                mock.patch.object(PE, "mode_settings", lambda: {"pool_target": 1}), \
                mock.patch.object(PE, "_model_split", lambda a, t: None), \
                mock.patch.object(NT, "NO_V2_HOOK", lambda: in_force, create=True):
            out = PE.build(tests=[], verdicts={}, ph={})
        return next(s for s in out["steps"] if s["code"] == "QUALIFICATION_FAILED")

    def test_w3_failed_qualification_offers_replace_or_keep_only(self):
        s = self.step(True)
        text = json.dumps({k: s.get(k) for k in ("title", "why", "needs_owner")}).replace("R-QUAL-NO-V2", "")
        for word in ("V2", "ackground", "etest"):
            self.assertNotIn(word, text)
        self.assertIn("R-QUAL-NO-V2", s["why"])
        self.assertEqual("replace or keep", s["needs_owner"])
        self.assertEqual("failed_qual", s["action"]["kind"])

    def test_w4_without_the_rule_the_old_words_stay(self):
        self.assertIn("V2", self.step(False)["why"])


if __name__ == "__main__":
    unittest.main()
