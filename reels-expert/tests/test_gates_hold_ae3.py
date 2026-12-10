"""AUDIT_ENG fixes3 #1 (Nov 30): a gate on a decision path must HOLD with a plain reason when its input cannot be read, never
switch itself off. Each test injects the error (a half-written rule table, a module that throws) and checks the decision holds.
Temp files only; nothing live is read or written."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT))
import autoloop as A  # noqa: E402
import rules_of_record as RR  # noqa: E402
import upstream_switches as UP  # noqa: E402


class BrokenTable:
    """The rule table file is half-written: upstream_switches reads it from RULES, rules_of_record.load() returns None."""
    def __enter__(self):
        self.d = Path(tempfile.mkdtemp())
        f = self.d / "rules.json"
        f.write_text("{not json", encoding="utf-8")
        self.p = [mock.patch.object(UP, "RULES", f), mock.patch.object(RR, "TABLE", f)]
        for x in self.p:
            x.start()
        UP.forget()
        return self

    def __exit__(self, *a):
        for x in self.p:
            x.stop()
        UP.forget()


def good_table(rules):
    f = Path(tempfile.mkdtemp()) / "rules.json"
    f.write_text(json.dumps({"version": "t", "rules": rules}), encoding="utf-8")
    return f


class AutoloopRuleTable(unittest.TestCase):
    def test_g1_us_gate_and_kpi_guide_hold_on_an_unreadable_table(self):
        with BrokenTable():
            with self.assertRaises(A.RuleTableUnreadable):   # red: None = "not in force" = the gate silently off
                A.us_gate_lines()
            with self.assertRaises(A.RuleTableUnreadable):
                A.kpi_guide_cfg()

    def test_g1_road_verdicts_hold_with_the_reason(self):
        with BrokenTable(), mock.patch.object(A, "_models_live", lambda: {"models": {"M1": {"status": "live"}}}), \
                mock.patch.object(A, "_ladder_nodes", lambda: {"M1": "pos"}):
            with self.assertRaises(A.RuleTableUnreadable) as cm:
                A._road_groups({})
        self.assertIn("rule table", str(cm.exception))

    def test_g1_a_rule_switch_in_a_plan_holds(self):
        base = {"id": "camp_t:QUALIFICATION_V2", "test_id": "camp_t", "code": "QUALIFICATION_V2", "stage": "account_qualification"}
        with BrokenTable():
            with self.assertRaises(A.RuleTableUnreadable):   # red: NO_V2_RULE read as off -> a V2 test is planned
                A._plan_act(base, "QUALIFICATION_V2", "account_qualification", {}, {})

    def test_g1_readable_table_is_as_before(self):
        with mock.patch.object(RR, "TABLE", good_table([{"id": "R-QUAL", "text": "x"}])):
            self.assertIsNone(A.us_gate_lines(), "rule absent = not in force, exactly as before")


class ReplaceGuard(unittest.TestCase):
    def test_g2_us_guard_holds_on_an_unreadable_table(self):
        with BrokenTable():
            self.assertTrue(A.us_guard_on(), "red: unreadable table = guard off = a replace goes without a US reading")

    def test_g2_unreadable_table_still_waits(self):
        """verdicts5 (Vincent 2026-12-01): no question any more; with no US reading the replace waits whatever the rule table says."""
        a = {"id": "camp_t:REPLACE_ACCOUNT", "kind": "decide", "value": "REPLACE", "code": "REPLACE_ACCOUNT", "test_id": "camp_t",
             "account": "ig_t", "summary": "record REPLACE"}
        with BrokenTable(), mock.patch.object(A, "_us_measured", lambda g: None):
            q = A._us_hold(a, {"test_id": "camp_t", "account": "ig_t"})
        self.assertEqual("wait", q["kind"], q)
        self.assertNotIn("value", q)

    def test_g2_readable_absent_rule_is_off_as_before(self):
        with mock.patch.object(UP, "RULES", good_table([{"id": "R-QUAL"}])):
            UP.forget()
            self.assertFalse(A.us_guard_on())
        UP.forget()


class MoneyGuard(unittest.TestCase):
    def test_g3_money_guard_holds_on_an_unreadable_switch(self):
        import persona_reads as PRD
        with BrokenTable():
            self.assertTrue(PRD.guard_on(), "red: the money guard turned itself off on an unreadable rule table")
            self.assertIn("rule table", PRD.GUARD_WHY or "")
        with mock.patch.object(UP, "RULES", good_table([{"id": "R-QUAL"}])):
            UP.forget()
            self.assertFalse(PRD.guard_on(), "readable table without R-MONEY-GUARD = off, as before")
            self.assertIsNone(PRD.GUARD_WHY)
        UP.forget()

    def test_g3_pmf_ladder_guard_holds_on_any_error(self):
        import pmf_ladder as PL
        import persona_reads as PRD
        with mock.patch.object(PRD, "guard_on", mock.Mock(side_effect=RuntimeError("boom"))):
            self.assertTrue(PL._guard_on(), "red: any error = money guard off")

    def test_g3_ladder_ask_is_optional_and_says_why(self):
        import pmf_ladder as PL
        import persona_reads as PRD
        with mock.patch.object(PRD, "guard_on", mock.Mock(side_effect=RuntimeError("boom"))):
            out = PL.persona_ask("M1", {"here": "pos"}, "ask", None, False, guard={"protected": True, "note": "n"})
        self.assertTrue(out.get("optional"), out)
        self.assertIn("could not be read", out.get("guard_note") or "")

    def test_g3_look_diagnosis_holds_when_the_persona_rule_cannot_be_read(self):
        import persona_reads as PRD
        cell = {"enough": True, "pvr": 0.001}
        grid = {"C1": {"V1": cell, "V2": cell, "V3": cell}, "C2": {"V1": cell, "V2": cell, "V3": cell}}
        with mock.patch.object(PRD, "RULE_HOOK", None), BrokenTable():
            d = PRD.diagnose(grid, ["V1", "V2", "V3"], guard=None, n_drop=3)
        self.assertEqual("wait", d["verdict"], d)   # red: "drop her" on an unreadable R-PERSONA-ONE
        self.assertIn("rule table", d["why"])


class BankGate(unittest.TestCase):
    DATA = {"clusters": [{"id": "C9", "label": "nine", "evidence_level": "", "primary_role": "Reach"}]}

    def test_g4_stage_a_ranking_holds_when_the_bank_gate_cannot_be_read(self):
        import next_test as NT
        with BrokenTable(), mock.patch.dict("sys.modules", {"market_desire": None}):
            got = NT.rank_clusters("ig_t", [], dict(self.DATA))
        self.assertEqual([], got, "red: the bank gate error removed the gate and C9 was offered")
        self.assertIn("bank gate", getattr(NT, "RANK_HOLD", None) or "")

    def test_g4_readable_off_switch_ranks_as_before(self):
        import next_test as NT
        with mock.patch.object(UP, "RULES", good_table([{"id": "R-QUAL"}])), mock.patch.dict("sys.modules", {"market_desire": None}):
            UP.forget()
            got = NT.rank_clusters("ig_t", [], dict(self.DATA))
        UP.forget()
        self.assertEqual(["C9"], [x["cluster_id"] for x in got])
        self.assertIsNone(getattr(NT, "RANK_HOLD", None))


from tests.test_reel_post_links import Links as _Links  # noqa: E402


class ModelCheck(_Links):
    def test_g5_post_holds_when_the_model_check_throws(self):
        import model_iso as MI
        import reel_post as RP
        self.host(48)
        with mock.patch.object(MI, "post_problem", mock.Mock(side_effect=RuntimeError("boom"))):
            c = RP.check("EC-T", "EC-T-RV1")
        self.assertFalse(c["ok"], "red: the model check error was swallowed and the Reel may post")
        self.assertTrue(any("model check could not run" in b for b in c["blockers"]), c["blockers"])


# only the new test above runs from this module (the imported Links tests run in their own file)
for _n in [n for n in dir(ModelCheck) if n.startswith("test_") and not n.startswith("test_g5")]:
    setattr(ModelCheck, _n, None)
del _Links

if __name__ == "__main__":
    unittest.main()
