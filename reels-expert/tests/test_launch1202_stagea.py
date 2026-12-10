"""launch1202 (Stage A, verdicts, sourcing; Vincent Dec 2 2026 delegation + his ~04:20 ICT correction). Pure: temp state dirs, hooks.
  1 a pile that passes the birth gate approves itself; Vincent's Undo archives it with his name and it never comes back by itself
  2 an approved vertical (V-1) is measured by the bank, offered by the Stage A ranking, and ordered by usable Reels (C-VD01)
  3 a Stage A US miss with attention passed follows R-FIX-SIZE (repair sized to the miss), never the swap (setting stagea_fix_size)
  4 the funnel doctor's sample is R-KPI-GUIDE's (3,000 views, 300 profile visits), not 30
  5 desire is a note only: the 2:1 desire mix steps aside while the usable order is on"""
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
import verticals as V  # noqa: E402
import cluster_bank as CB  # noqa: E402
import next_test as NT  # noqa: E402

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)
PILE = "talking|uninhibited_sexual_candour"


class _Dir(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(V, "FILE", self.dir / "verticals.json"), mock.patch.object(V, "LOCK", self.dir / ".verticals.lock"),
                  mock.patch.object(V, "STATE", self.dir)]
        for p in self.p:
            p.start()
        d = V.load()
        d["proposals"][PILE] = {"at": "2026-12-01T10:27:35Z", "status": "for Vincent", "volume": {"usable": 84, "creators": 25}}
        d["proposals"]["skit|tease"] = {"at": "2026-12-01T10:27:35Z", "status": "withdrawn by Vincent", "volume": {"usable": 30}}
        V._save(d)
        self.bank = []
        self.hk = mock.patch.object(V, "BANK_HOOK", lambda kind, vid, entry: self.bank.append((kind, vid, entry)))
        self.hk.start()

    def tearDown(self):
        self.hk.stop()
        for p in self.p:
            p.stop()


class SelfApprove(_Dir):
    def test_a_passing_waiting_pile_becomes_a_vertical_by_itself(self):
        out = V.self_approve([PILE, "skit|tease"], NOW)
        self.assertEqual([r["pile"] for r in out], [PILE], "a withdrawn proposal never approves itself")
        vid = out[0]["id"]
        row = V.verticals()[vid]
        self.assertEqual((row["format"], row["desire"], row["by"]), ("talking", "uninhibited_sexual_candour", V.BY_SELF))
        self.assertEqual(V.load()["proposals"][PILE]["status"], "approved by itself")
        self.assertEqual([(k, v) for k, v, _ in self.bank], [("vertical_added", vid)], "one notice + bank entry, with Undo")
        self.assertEqual(V.display_name(vid), "Talking to camera · She talks openly about sex", "no name said twice")   # labeller-1202: plain names
        self.assertEqual(V.self_approve([PILE], NOW), [], "twice = once")

    def test_dry_run_writes_nothing(self):
        before = V.FILE.read_text(encoding="utf-8")
        out = V.self_approve([PILE], NOW, dry=True)
        self.assertEqual((out[0]["pile"], out[0]["id"], out[0]["usable"]), (PILE, None, 84))
        self.assertEqual(V.FILE.read_text(encoding="utf-8"), before)
        self.assertEqual(self.bank, [])

    def test_a_pile_that_no_longer_passes_is_not_approved(self):
        self.assertEqual(V.self_approve([], NOW), [])
        self.assertEqual(V.load()["approved"], {})

    def test_vincent_undo_archives_with_his_name_and_it_never_comes_back_by_itself(self):
        vid = V.self_approve([PILE], NOW)[0]["id"]
        with self.assertRaises(PermissionError):
            V.undo_vertical(vid, "Elle", NOW)
        self.assertTrue(V.undo_vertical(vid, "Vincent", NOW)["changed"])
        d = V.load()
        self.assertNotIn(vid, V.verticals())
        self.assertEqual(d["archived_verticals"][vid]["undone_by"], "Vincent")
        self.assertEqual(d["proposals"][PILE]["status"], "undone by Vincent")
        self.assertEqual(V.self_approve([PILE], NOW), [], "his Undo wins over the gate")
        self.assertEqual(V.approve_pile(PILE, "Vincent", "back in please")["id"], "V-2", "his own hand still can; the old id is never reused")

    def test_sweep_approves_only_with_the_setting_on(self):
        labels = {f"A{i}": {"cell": "open:" + PILE} for i in range(3)}
        vol = {"all": 137, "usable": 84, "creators": 25, "creators_all": 31, "weeks": [11, 12, 16, 5], "test_gate": True,
               "test_miss": [], "good": True, "good_target": 80}
        common = [mock.patch.object(V, "mode", lambda: "verticals"),
                  mock.patch.object(V, "assign", lambda lab, code=None, vlist=None: lab["cell"]),
                  mock.patch.object(V, "volume", lambda codes, inp, now, extra_rows=None: vol)]
        for p in common:
            p.start()
        try:
            with mock.patch.object(V, "FINISH_HOOK", lambda name: False):
                out = V.sweep_piles(labels, {"reels": {}}, NOW, state_dir=self.dir)
            self.assertNotIn("self_approve", out)
            self.assertEqual(V.load()["approved"], {})
            with mock.patch.object(V, "FINISH_HOOK", lambda name: name == V.SELF_SETTING):
                out = V.sweep_piles(labels, {"reels": {}}, NOW, state_dir=self.dir)
            self.assertEqual([r["pile"] for r in out["self_approve"]], [PILE])
            self.assertEqual(len(V.load()["approved"]), 1)
        finally:
            for p in common:
                p.stop()


class BankWiring(_Dir):
    def test_bank_undo_of_a_self_approved_vertical_archives_it(self):
        vid = V.self_approve([PILE], NOW)[0]["id"]
        act = {"id": f"vertical-{vid}", "kind": "vertical_added", "cluster": vid, "applied": True, "undone": None}
        moved = []
        with mock.patch.object(CB, "_log", lambda: {"actions": [act]}), \
                mock.patch.object(CB, "_log_write", lambda entry=None, update=None: update), \
                mock.patch.object(CB, "_do", lambda kind, cid, to, by, why, ev, now, words=None: moved.append((kind, cid, to, by))):
            r = CB.undo(act["id"], "Vincent", NOW)
            with self.assertRaises(PermissionError):
                CB.undo(act["id"], "Elle", NOW)
        self.assertTrue(r["changed"])
        self.assertNotIn(vid, V.verticals())
        self.assertEqual(moved, [("retire", vid, "archived", "Vincent")])

    def test_the_bank_measures_an_approved_vertical(self):
        vid = V.self_approve([PILE], NOW)[0]["id"]
        with mock.patch.object(V, "mode", lambda: "verticals"):
            self.assertIn(vid, CB.tracked({"discovered": {}, "merged": {}, "archived": {}}, {"C2", "C5"}))
        with mock.patch.object(V, "mode", lambda: "gate"):
            self.assertNotIn(vid, CB.tracked({"discovered": {}, "merged": {}, "archived": {}}, {"C2", "C5"}))

    def test_notice_title(self):
        n = CB._notice({"id": "vertical-V-1", "kind": "vertical_added", "cluster": "V-1", "title_text": "New vertical added by itself: X",
                        "applied": True}, {})
        self.assertEqual((n["title"], n["can_undo"]), ("New vertical added by itself: X", True))


def bank_st(rows):
    return {"discovered": {}, "merged": {}, "archived": {},
            "catalog_bank": {c: {"state": "bank", "have": {"usable": u, "creators": 9}, "weeks": w} for c, (u, w) in rows.items()}}


class UsableOrder(unittest.TestCase):
    def setUp(self):
        self.vl = {"C2": {}, "C5": {}, "V-1": {}, "V-2": {}, "V-3": {}}
        self.p = mock.patch.object(V, "verticals", lambda: self.vl)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_most_usable_first_failed_and_hers_skipped_floor_kept_ties_on_growth(self):
        wk = {w: 5 for w in CB._weeks_back(NOW, 4)}
        st = bank_st({"C2": (81, wk), "C5": (454, wk), "V-1": (84, {w: 1 for w in wk}), "V-2": (10, wk), "V-3": (84, wk)})
        rows = [{"cluster_id": c, "score": s, "rank_close": rc} for c, s, rc in
                (("C5", 49, 0.9), ("C2", 40, 0.5), ("NC9", 99, 1.0), ("V-1", 0, 0.0), ("V-2", 0, 0.0), ("V-3", 0, 0.0))]
        tests = [{"id": "t1", "profile_id": "a2", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}}]
        accts = [{"profile_id": "a1", "model": "M1"}, {"profile_id": "a2", "model": "M1"}]
        out = NT.usable_order(rows, "M1", tests, st=st, now=NOW, failed={"C2"}, accounts=accts)
        self.assertEqual([x["cluster_id"] for x in out], ["V-3", "V-1"], "84 = 84: the faster 4-week growth first")
        self.assertEqual((out[0]["usable"], out[0]["growth_4w"]), (84, 20))
        why = {s["vertical"]: s["why"] for s in NT.RANK_SKIPPED}
        self.assertEqual(why["C2"], "failed for her")
        self.assertEqual(why["C5"], "passed or in Production for her")
        self.assertIn("not a vertical", why["NC9"])
        self.assertIn("under the 18 floor", why["V-2"])

    def test_looks_never_order_it(self):
        wk = {w: 5 for w in CB._weeks_back(NOW, 4)}
        st = bank_st({"V-1": (30, wk), "V-3": (90, wk)})
        out = NT.usable_order([{"cluster_id": "V-1", "rank_close": 1.0, "score": 99}, {"cluster_id": "V-3", "rank_close": 0.0, "score": 0}],
                              "M1", [], st=st, now=NOW, failed=set(), accounts=[])
        self.assertEqual([x["cluster_id"] for x in out], ["V-3", "V-1"])

    def test_rank_offers_an_approved_vertical_and_uses_the_usable_order(self):
        seen = {}

        def fake_order(rows, model, tests):
            seen["ids"] = [r["cluster_id"] for r in rows]
            return rows
        ci = type(sys)("cluster_intelligence")
        ci.dataset = lambda: {"clusters": [{"id": "C5", "label": "x", "evidence_level": "TESTING"}]}
        pv = [mock.patch.dict(sys.modules, {"cluster_intelligence": ci}), mock.patch.object(NT, "USABLE_HOOK", lambda: True),
              mock.patch.object(NT, "usable_order", fake_order), mock.patch.object(NT, "_hold_old", lambda m=None: set()),
              mock.patch.object(CB, "bank_on", lambda: False), mock.patch.object(CB, "model_of_account", lambda pid, accounts=None: "M1")]
        import upstream_switches as US
        import pos_confirm as PCF
        import sheet_picks as SP
        pv += [mock.patch.object(US, "on_strict", lambda name, state_dir=None: False), mock.patch.object(PCF, "not_held_for", lambda m: set()),
               mock.patch.object(SP, "annotate_rank", lambda out, m, t: None), mock.patch.object(V, "finish_on", lambda n: False),
               mock.patch.object(V, "display_name", lambda vid, vlist=None, desire=True: vid)]
        for p in pv:
            p.start()
        try:
            NT.rank_clusters("a1", [], None, set())
            self.assertIn("V-1", seen["ids"], "an approved vertical with no cluster row is offered")
            with mock.patch.object(NT, "USABLE_HOOK", lambda: False):
                seen.clear()
                r = NT.rank_clusters("a1", [], None, set())
            self.assertEqual(seen, {}, "setting off: the old order, no new rows")
            self.assertEqual([x["cluster_id"] for x in r], ["C5"])
        finally:
            for p in pv:
                p.stop()


CLUSTERS = {"clusters": [{"id": "C2", "label": "B", "evidence_level": "TESTING"}]}


class FixSize(unittest.TestCase):
    def setUp(self):
        import cluster_choice as CC
        self.p = [mock.patch.object(NT, "us_package_suggestion", return_value={"source": "library"}),
                  mock.patch.object(NT, "_cfg", side_effect=lambda k, d: d), mock.patch.object(NT, "_stagea_swap", lambda: True),
                  mock.patch.object(CC, "check", return_value={"applies": True, "confirmed": True}),
                  mock.patch.object(CC, "usr_check", return_value={"applies": True, "confirmed": True}),
                  mock.patch.object(NT, "rank_clusters", lambda *a, **k: [])]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def guide(self):
        t = {"id": "camp_9", "profile_id": "acct", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"},
             "test_design": {"passing_rvs_per_strong_ec": 1}, "variables": [{"name": "x", "role": "changed"}],
             "ofm_metrics": {"attention_baseline": {"views_median": 100}},
             "qualification_read": {"rows": [{"ec_id": "EC1", "views": 200}, {"ec_id": "EC2", "views": 200}]}}
        g = NT.guide_test(t, [t], verdict={"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"},
                          gate1={"accounts": [], "tests": []}, lessons=set(), observed_ecs=set(), clusters=CLUSTERS,
                          feeds={"acct": {"updated_at": "2026-10-19T10:00:00", "reels": []}})
        return [s["code"] for s in g["steps"]]

    def test_us_miss_with_attention_passed_gets_the_repair(self):
        with mock.patch.object(NT, "FIX_SIZE_HOOK", lambda: True):
            self.assertEqual(self.guide()[0], "USR_REPAIR")
        with mock.patch.object(NT, "FIX_SIZE_HOOK", lambda: False):
            self.assertEqual(self.guide()[0], "PARK_AND_NEXT_CLUSTER", "setting off: as before")

    def test_autoloop_sizes_it_while_the_no_repair_rule_is_live(self):
        import autoloop as A
        base = {"test_id": "camp_9", "stage": "stage_a", "account": "acct"}
        with mock.patch.object(A, "_live", lambda rid: True), \
                mock.patch.object(A, "_fix_size", lambda tid: {"size": "one_part", "part": "setting_background", "why": "27%: cue repair"}):
            with mock.patch.object(NT, "FIX_SIZE_HOOK", lambda: True):
                p = A.plan(base, {"code": "USR_REPAIR", "proposal": {"draft": {"rvs": [{"change": {"outfit": "x"}}]}}}, A.DEFAULT_RULES)
                self.assertEqual((p["kind"], p["repair"], p["fix_size"]["size"]), ("repair", "usr_repair", "one_part"))
                self.assertEqual(p["draft"]["rvs"][0]["change"], {"us_cues": "one more US cue from Brand Core"}, "cue repair: the look stays")
            with mock.patch.object(A, "_fix_size", lambda tid: {"size": "close", "why": "9%: under 12%"}), \
                    mock.patch.object(NT, "FIX_SIZE_HOOK", lambda: True):
                self.assertEqual(A.plan(base, {"code": "USR_REPAIR", "proposal": {}}, A.DEFAULT_RULES)["kind"], "park", "under 12% closes")
            with mock.patch.object(NT, "FIX_SIZE_HOOK", lambda: False):
                self.assertEqual(A.plan(base, {"code": "USR_REPAIR", "proposal": {}}, A.DEFAULT_RULES)["kind"], "park", "off: as before")


class DoctorSample(unittest.TestCase):
    def read(self, reach, visits, taps):
        import failure_log as FL
        c = {"funnel-period.v2|30|x": [0, {"total": {"values": {"reach": reach, "profile_visits": visits, "link_taps": taps,
                                                                 "views": reach, "posts": 9}}}]}
        with mock.patch.object(FL, "_load", lambda p, d: c):
            return FL.funnel_read()

    def test_no_step_judged_under_3000_views(self):
        r = self.read(2000, 20, 0)
        self.assertIsNone(r["tight"], r["text"])
        self.assertIn("3,000 views", r["text"])

    def test_profile_visits_judged_at_3000(self):
        self.assertEqual(self.read(3000, 30, 30)["tight"], "Profile visits")

    def test_link_taps_need_300_visits(self):
        self.assertIsNone(self.read(10000, 299, 0)["tight"])
        self.assertEqual(self.read(10000, 300, 0)["tight"], "Link taps")


class DesireIsANote(unittest.TestCase):
    def test_the_desire_mix_steps_aside(self):
        import tests_board as TB
        import market_desire as MD
        asked = []

        def rows():
            asked.append(1)
            raise RuntimeError("the desire mix ran")
        with mock.patch.object(TB, "_load", lambda name, d: {"on": True, "from": "2026-11-15T23:00:00Z"} if name == "stage_a_mix.json" else d), \
                mock.patch.object(MD, "desire_rows", rows), mock.patch.object(NT, "USABLE_HOOK", lambda: True):
            self.assertIsNone(TB.mix_pick("a1", [], None, NOW))
        self.assertEqual(asked, [], "desire never picks while the usable order is on")


class VerticalSupply(unittest.TestCase):
    """H01: an approved vertical with no library rows gets a supply row (usable_ids) from the bank's sources, so Making finds them."""
    def setUp(self):
        import source_supply as SS
        self.SS = SS
        self.p = mock.patch.object(SS, "person_picks", lambda: {"CODEP": {"cluster": "V-1"}})
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_usable_used_dead_held(self):
        rows = [{"code": c, "posted": i, "bars": b} for i, (c, b) in enumerate((("CODEA", True), ("CODEB", True), ("CODEC", False),
                                                                                ("CODED", True), ("CODEE", True), ("CODEP", True)))]
        texts = [("EC1", "x CODEB y"), ("EC2", "CODEA")]
        r = self.SS.vertical_supply("V-1", rows, texts, holds={"CODEE": {"kind": "too_long"}}, max_uses=1,
                                    dead=frozenset({"CODED"}), on_disk=lambda c: False)
        self.assertEqual(r["usable_ids"], ["CODEP"], "picks first; used-up, failed-bars, dead and held never usable")
        self.assertEqual((r["used"], r["too_long_ids"], r["usable"]), (2, ["CODEE"], 1))
        r = self.SS.vertical_supply("V-1", rows, texts, max_uses=4, dead=frozenset(), on_disk=lambda c: False)
        self.assertEqual(r["usable_ids"], ["CODEP", "CODEE", "CODED", "CODEB", "CODEA"], "newest first after picks")
        self.assertEqual(r["uses"]["CODEB"]["uses_remaining"], 3)

    def test_only_uncovered_verticals_and_only_in_verticals_mode(self):
        import cluster_bank as CBm
        rows = [{"code": "CODEA", "posted": 1, "bars": True}]
        seen = {}
        with mock.patch.object(V, "mode", lambda: "verticals"), mock.patch.object(V, "verticals", lambda: {"C2": {}, "C5": {}, "V-1": {}}), \
                mock.patch.object(CBm, "_live_inputs", lambda: {"supply": {"V-1": {"usable_ids": ["OLD"]}}, "dead": frozenset()}), \
                mock.patch.object(CBm, "sources", lambda v, inp: seen.setdefault(v, inp["supply"]) is not None and rows), \
                mock.patch.object(self.SS, "dead_codes", lambda: frozenset()):
            out = self.SS._new_vertical_rows({"C2": 1, "C5": 1}, [], {})
        self.assertEqual(list(out), ["V-1"])
        self.assertEqual(out["V-1"]["usable_ids"], ["CODEA"])
        self.assertEqual(seen["V-1"], {}, "never fed its own last answer")
        with mock.patch.object(V, "mode", lambda: "gate"):
            self.assertEqual(self.SS._new_vertical_rows({}, [], {}), {})


class StallVoid(unittest.TestCase):
    """C-VD02: the wait for the phone read ends after 7 days with under 3 US reads: NO RESULT (never a fail) + who owns the fix."""
    def plan(self, late, n_us, on=True):
        import autoloop as A
        import state as S
        import test_close as TC
        rows = [{"published_at": "2026-11-20T10:00:00Z", "views": 500, **({"us_pct": 31} if i < n_us else {})} for i in range(6)]
        base = {"test_id": "camp_9", "stage": "stage_a", "account": "acct"}
        with mock.patch.object(TC, "on", lambda name, state_dir=None: on and name == "stall_void"), \
                mock.patch.object(S, "get_campaign", lambda tid: {"id": tid, "qualification_read": {"rows": rows}}), \
                mock.patch.object(A, "_short_of_reels", lambda tid: False), mock.patch.object(A, "_hours_past_due", lambda tid: late), \
                mock.patch.object(A, "_us_unreadable", lambda tid: True):
            return A.plan(base, {"code": "ENTER_READINGS", "proposal": {}}, A.DEFAULT_RULES)

    def test_seven_days_without_the_phone_read_voids_it_and_names_the_fix_owner(self):
        p = self.plan(7 * 24 + 1, 1)
        self.assertEqual((p["kind"], p["value"]), ("decide", "NO_RESULT"))
        self.assertEqual(p["fix_owner"]["who"], "Elle")
        self.assertIn("Hi Elle", p["fix_owner"]["message"])
        self.assertIn("not a fail", p["basis"])

    def test_before_seven_days_or_with_three_reads_it_still_waits(self):
        self.assertEqual(self.plan(6 * 24, 0)["kind"], "wait")
        self.assertEqual(self.plan(10 * 24, 3)["kind"], "wait")

    def test_setting_off_is_the_wait_as_before(self):
        self.assertEqual(self.plan(30 * 24, 0, on=False)["kind"], "wait")


class AutoDeclare(unittest.TestCase):
    """C-VD05: a Stage A the machine opens declares its variables itself; an error never blocks the opening."""
    def test_declares_what_changes_and_names_the_vertical(self):
        import auto_tests as AT
        calls = []
        tv = type(sys)("tv")
        tv.propose = lambda tid: {"changed": ["caption_presentation"], "fixed": ["hook", "outfit"], "cluster": "V-1"}
        tv.declare = lambda tid, **kw: calls.append((tid, kw)) or {"test_id": tid}
        AT.auto_declare("camp_40", {"cluster_id": "V-1", "label": "Talking"}, TV=tv)
        tid, kw = calls[0]
        self.assertEqual((tid, kw["changed"], kw["fixed"]), ("camp_40", ["caption_presentation"], ["hook", "outfit"]))
        self.assertTrue(kw["owner"].startswith("auto"))
        self.assertIn("Talking", kw["hypothesis"])

    def test_an_error_never_blocks(self):
        import auto_tests as AT
        tv = type(sys)("tv")
        tv.propose = lambda tid: (_ for _ in ()).throw(ValueError("test not found"))
        self.assertIsNone(AT.auto_declare("camp_40", None, TV=tv))


if __name__ == "__main__":
    unittest.main()
