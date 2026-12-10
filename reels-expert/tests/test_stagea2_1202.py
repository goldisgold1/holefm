"""stagea2-1202 (launch Dec 2, parts 5 / 11 / 12): truthful Stage A and verdict views, the stall-void fix owner card, the PMF ladder's
rule words and failed-position history, the goal loop's owner and link-visits target. Every test runs on stubs or a temp folder;
nothing here reads or writes live state files (except read-only module imports)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))

NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)


def _camp(tid, stage, decision=None, **kw):
    c = {"id": tid, "ofm_stage": stage, "profile_id": "acct1", "strategy_cluster": {"id": kw.pop("cluster", "NC9")}}
    if decision:
        c["qualification_read"] = {"decision": {"value": decision, "by": "rule R2", "at": "2026-12-01T07:22:23+00:00"}}
    c.update(kw)
    return c


class TimelineDecided(unittest.TestCase):
    """Part 11 light: decided tests and the plans of decided tests never read as planned / past decide-by."""

    def setUp(self):
        import test_timeline as TT
        self.TT = TT
        self._v = TT._verdicts

    def tearDown(self):
        self.TT._verdicts = self._v

    def test_decided_status_mapping(self):
        ds = self.TT.decided_status
        self.assertEqual(ds("NO_RESULT"), "decided")
        self.assertEqual(ds("FAIL"), "failed")
        self.assertEqual(ds("PASS"), "passed")
        self.assertIsNone(ds("PASS", "failed"))
        self.assertIsNone(ds(""))

    def test_plan_of_decided_test_is_not_planned(self):
        self.TT._verdicts = lambda: {"camp_0010": {"decision": "FAIL"}, "camp_0011": {"decision": "PASS"}}
        p10 = {"id": "tl_a", "test_id": "camp_0010", "stage": "stage_a", "start": "2026-10-20"}
        p11 = {"id": "tl_b", "test_id": "camp_0011", "stage": "stage_a", "start": "2026-10-22"}
        p_new = {"id": "tl_c", "test_id": None, "stage": "stage_a", "start": "2026-12-06"}
        self.assertEqual(self.TT._plan_item(p10, NOW)["status"], "failed")
        self.assertEqual(self.TT._plan_item(p11, NOW)["status"], "passed")
        self.assertFalse(self.TT._plan_item(p10, NOW)["resizable"])
        self.assertEqual(self.TT._plan_item(p_new, NOW)["status"], "planned")

    def test_no_result_test_is_decided(self):
        self.TT._verdicts = lambda: {}
        t = {"id": "camp_0029", "stage": "stage_a", "start": "2026-11-29T00:00:00+00:00", "posts": [],
             "read": {"decision": {"value": "NO_RESULT"}}}
        self.assertEqual(self.TT._test_item(t, None, NOW)["status"], "decided")


class BattlefieldClosedStageA(unittest.TestCase):
    """Parts 5 + 11: a decided Stage A test is history on the battlefield lanes."""

    def test_closed_a(self):
        import tests_board as TB
        self.assertTrue(TB._closed_a(_camp("camp_0029", "stage_a", "NO_RESULT")))
        self.assertTrue(TB._closed_a(_camp("camp_0011", "stage_a", "PASS")))
        self.assertFalse(TB._closed_a(_camp("camp_0030", "stage_a")))
        self.assertFalse(TB._closed_a(_camp("camp_0015", "production")))
        self.assertFalse(TB._closed_a(_camp("camp_0004", "account_qualification", "QUALIFY")))

    def test_person_can_pick_a_live_vertical(self):
        import tests_board as TB
        old = lambda v: "C2" if str(v).upper().startswith("C2") else None   # noqa: E731  cluster_choice.cluster_id (old ids only)
        known = lambda: {"C2": {}}   # noqa: E731
        vert = lambda v: v == "V-1"   # noqa: E731
        self.assertEqual(TB.pick_id("V-1", old, known, vert), "V-1")
        self.assertEqual(TB.pick_id({"id": "v-1"}, old, known, vert), "V-1")
        self.assertEqual(TB.pick_id("C2", old, known, vert), "C2")
        self.assertIsNone(TB.pick_id("V-9", old, known, vert))
        self.assertIsNone(TB.pick_id("NC9", lambda v: "NC9", known, vert))


class PickerSlots(unittest.TestCase):
    """Part 5: a decided test frees its Stage A slot; the guide's own live dataset ranks as live."""

    def test_decided_test_frees_slot(self):
        import next_test as NT
        mine = [_camp("camp_0029", "stage_a", "NO_RESULT"), _camp("camp_0004", "account_qualification", "QUALIFY", cluster="C2")]
        self.assertEqual(NT._slots_free(mine), 3)
        self.assertEqual(NT._slots_free(mine + [_camp("camp_0030", "stage_a", cluster="V-1")]), 0)   # a running challenger: no slot
        self.assertEqual(NT._slots_free([_camp("camp_0015", "production", cluster="C2")]), 2)

    def test_guide_dataset_is_live(self):
        import next_test as NT
        d = {"clusters": []}
        keep = list(NT._LIVE_DATA)
        try:
            NT._LIVE_DATA[:] = [d]
            self.assertTrue(NT._is_live_data(None))
            self.assertTrue(NT._is_live_data(d))
            self.assertFalse(NT._is_live_data({"clusters": []}))
        finally:
            NT._LIVE_DATA[:] = keep


class SlotWaitWords(unittest.TestCase):
    def test_decided_test_is_not_called_running(self):
        import auto_tests as AT
        w = AT.slot_wait_words("V-1", _camp("camp_0029", "stage_a", "NO_RESULT"))
        self.assertIn(" waits:", w)
        self.assertIn("is decided (NO_RESULT, 2026-12-01)", w)
        self.assertIn("F02", w)
        self.assertNotIn("runs on this account", w)
        r = AT.slot_wait_words("V-1", _camp("camp_0030", "stage_a"))
        self.assertIn("runs on this account", r)


class NoTesterWords(unittest.TestCase):
    """C-BT02 (R-TESTER: no account roles)."""

    def test_glossary(self):
        import how_we_work as HW
        words = " ".join(f"{a} {b}" for a, b in HW.GLOSSARY).lower()
        self.assertNotIn("tester account", words)
        self.assertIn("1.5x her normal views", words)

    def test_persona_refusal_words(self):
        import models as M
        import upstream_switches as US
        keep = US.on
        try:
            US.on = lambda name, *a, **k: False
            d = {"models": {"M1": {"id": "M1"}}, "accounts": {"acct1": {"model": "M1", "role": "main"}}}
            ok, why = M.check_test({"profile_id": "acct1", "variables": ["outfit"], "variables_declared": True}, d)
        finally:
            US.on = keep
        if not ok and "persona" in why:
            self.assertNotIn("tester", why)


class StallFixOwnerCard(unittest.TestCase):
    """C-VD02: a voided test names its fix owner with ONE card (per ISO week), the ready message and no numbers."""

    def test_card(self):
        import autoloop as AL
        got = []
        a = {"fix_owner": dict(AL.STALL_FIX), "test_id": "camp_0099"}
        out = AL._fix_owner_card(a, card=lambda owner, t, d, k: got.append((owner, t, d, k)) or {"id": "wp_1"}, now=NOW)
        self.assertEqual(got[0][0], "coo")
        self.assertEqual(got[0][3], "stallvoid-phone-2026-W49")
        self.assertIn(AL.STALL_FIX["message"], got[0][2])
        self.assertNotIn("%", got[0][2])
        self.assertIn("wp_1", out)
        AL._fix_owner_card(a, card=lambda owner, t, d, k: got.append((owner, t, d, k)) or {"id": "wp_1"}, now=NOW)
        self.assertEqual(got[1][3], got[0][3])   # same week = same key = one card on the board

    def test_execute_writes_card_on_void(self):
        import autoloop as AL
        keep = (AL._decide, AL._fix_owner_card)
        calls = []
        try:
            AL._decide = lambda tid, value, rule, basis, by=None: f"{tid}: {value}"
            AL._fix_owner_card = lambda a, **k: calls.append(a) or "Elle (COO) card wp_9"
            out = AL.execute({"kind": "decide", "test_id": "camp_0099", "value": "NO_RESULT", "rule": "R2", "basis": "x",
                              "fix_owner": dict(AL.STALL_FIX)})
            self.assertIn("wp_9", out)
            out2 = AL.execute({"kind": "decide", "test_id": "camp_0098", "value": "NO_RESULT", "rule": "R2", "basis": "x"})
            self.assertEqual(len(calls), 1)
            self.assertNotIn("card", out2)
        finally:
            AL._decide, AL._fix_owner_card = keep


class LadderWordsAndHistory(unittest.TestCase):
    """E06/E07 code match on the PMF ladder; C-VD08 failed-position history."""

    def test_step_words_match_dec1_bar(self):
        import pmf_ladder as PL
        dec = {k: d for k, _n, d in PL.STEPS}
        self.assertIn("1.5x her normal views", dec["stage_a"])
        self.assertIn("3,000 combined reach", dec["stage_a"])
        self.assertNotIn("baseline", dec["stage_a"])
        self.assertNotIn("profile visits 2.5%", dec["production"])
        self.assertIn("Volume, not a test", dec["production"])

    def test_history_records_once_and_counts(self):
        import pmf_ladder as PL
        with tempfile.TemporaryDirectory() as tmp:
            keep = PL.HISTORY
            try:
                PL.HISTORY = Path(tmp) / "pmf_pos_history.json"
                self.assertEqual(PL.position_history("M1"), [])
                PL.record_failed("M1", [("POS-01", "views")], NOW)
                PL.record_failed("M1", [("POS-01", "views"), ("POS-01", "money")], NOW)
                h = PL.position_history("M1")
                self.assertEqual([(x["pos"], x["kind"]) for x in h], [("POS-01", "views"), ("POS-01", "money")])
                stt, val, sub = PL._keep([], h, False)
                self.assertEqual(val, "1 failed on record")   # one position, failed twice (views and money)
                stt2, val2, _ = PL._keep(["POS-02 views"], h, False)
                self.assertEqual(val2, "2 failed on record")
                self.assertEqual(PL._keep([], [], False)[0], "todo")
            finally:
                PL.HISTORY = keep


class GoalLoopOwners(unittest.TestCase):
    """C-LH34: the subscribers (buyers) step is Vincent's, not held; C-VD07: link visits carry a target worked back from money."""

    def _pic(self, step):
        return {"fix": {"step": step, "title": "t", "text": "x"}, "blocks": [{"steps": [{"key": step, "big": "3"}]}]}

    def test_buyers_owner_is_vincent(self):
        import goal_loop as GL
        st = {}
        acts = GL.step(st, "M1", "Scarlett", self._pic("buyers"), NOW, {}, NOW.isoformat())
        self.assertEqual(acts[-1]["do"], "owner")
        self.assertEqual(acts[-1]["who"], "Vincent")
        self.assertTrue(st["models"]["M1"]["status"].startswith("owner Vincent"))
        self.assertNotIn("held", st["models"]["M1"]["status"])

    def test_clicks_carry_target(self):
        import goal_loop as GL
        import views_target as VT
        keep = VT.link_target
        try:
            VT.link_target = lambda model: {"need": 2572, "goal": 5000.0, "kind": "assumed", "week": "2026-W49"}
            st = {}
            acts = GL.step(st, "M1", "Scarlett", self._pic("clicks"), NOW, {}, NOW.isoformat())
            self.assertIn("2,572", acts[-1]["why"])
            VT.link_target = lambda model: None
            acts = GL.step({}, "M1", "Scarlett", self._pic("clicks"), NOW, {}, NOW.isoformat())
            self.assertIn("no monthly money goal", acts[-1]["why"])
        finally:
            VT.link_target = keep


class ViewsTargetNeeded(unittest.TestCase):
    def _inp(self, goal):
        return {"name": "Scarlett", "goal_usd": goal, "per_sub_usd": 20, "accounts_prod": 1, "pace": 4, "days": 30, "month": "2026-12",
                "targets": {"reach": 0.65, "visits": 0.025, "taps": 0.3, "cards": 0.9, "platform": 0.9, "subs": 0.12}, "readings": {}}

    def test_link_taps_worked_back_from_money(self):
        import views_target as VT
        out = VT.compute("M1", self._inp(5000))
        self.assertEqual(out["needed"]["new subs"], 250)
        self.assertEqual(out["needed"]["link taps"], round(250 / 0.12 / 0.9 / 0.9))
        self.assertNotIn("needed", VT.compute("M1", self._inp(None)))

    def test_link_target_reads_snapshot(self):
        import views_target as VT
        with tempfile.TemporaryDirectory() as tmp:
            keep = VT.STATE
            try:
                VT.STATE = Path(tmp)
                self.assertIsNone(VT.link_target("M1"))
                row = {**VT.compute("M1", self._inp(5000))}
                (Path(tmp) / VT.OUT_NAME).write_text(json.dumps({"latest": "2026-W49", "weeks": {"2026-W49": {"models": {"M1": row}}}}))
                t = VT.link_target("M1")
                self.assertEqual(t["need"], round(250 / 0.12 / 0.9 / 0.9))
                self.assertEqual(t["goal"], 5000.0)
            finally:
                VT.STATE = keep


if __name__ == "__main__":
    unittest.main()
