"""BIRTHGATE (Vincent Nov 29-30): no more micro-cluster births; the level is a VERTICAL (format + desire + concept), a closed list.
Rules proved here (each test watches behaviour on temp state, never live files):
 V1  gate mode: a group that passes the old 5 / 3 bar but not the volume gate is WATCHING, not born; one that passes the gate is born
 V2  verticals mode: a group whose Reels sit in a vertical's format + desire JOINS it; open ground is WATCHING; NEVER born
 V3  verticals mode: open ground that passes the test minimum leaves ONE proposal row for Vincent (no cluster)
 V4  label_clusters.run in verticals mode makes no cluster and pays for no check; joins are decided as that vertical
 V5  label_clusters.run with the switch off runs as before (it still creates)
 V6  source_video_fit.discover in verticals mode makes no cluster
 V7  _create refuses at the write point in verticals mode (belt and braces)
 V8  fold_plan never moves C2, C5 or a cluster in a running test; a fold into C2 / C5 is marked production_pool
 V9  fold(apply=True) refuses unless the verticals switch is on
 V10 supply_need: a candidate that is not a vertical needs nothing and gets no card in verticals mode; production still does
 V11 the old rule reading keeps working with the new rule value shape (birth_bar -> (5, 3)); the switch is off by default
 V12 a watching pattern is recorded once per run (one write), re-checked next run, and leaves when it joins
 V14 the carousel write point refuses a new carousel cluster in verticals mode (CC1-CC6 untouched)
 V15 A2: in gate mode the weekly batch makes a row only for a pattern that passes the volume gate
 V16 A4: the label job records watching in ITS OWN state dir, never this module's (live) one
 V17 A4: the same for the Analyst's discover (the dir of its cluster file)
 V13 the weekly pattern batch makes no new cluster row in verticals mode (it still does with the switch off), and A3: it never
     writes state/verticals.json (it runs under the MCP write guard, which allows only its grant's files)
Usage: python -m unittest tests.test_verticals_1130"""
import json
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="vt-"))
for k in ("UPBANK_STATE_DIR", "LABEL_CLUSTERS_STATE_DIR", "VERTICALS_STATE_DIR", "FORMAT_LEVEL_STATE_DIR"):
    os.environ[k] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import upstream_switches as US  # noqa: E402

US.RULES = TMP / "rules_of_record.json"
US.STATE = TMP
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
SKIT_CHOSEN = {"format": "pov_skit", "desire": "chosen_by_a_woman_who_makes_the_first_move"}
TALK_TEASE = {"format": "talking_to_camera", "desire": "playful_double_meaning_tease"}


def rules(rows):
    US.RULES.write_text(json.dumps({"rules": rows}))
    US.forget()


def labels_for(codes, base, key="new_bit"):
    return {c: {**base, "v": 3, "cluster_guess": "new", "new_pattern": {"key": key, "name": key, "situation": "s", "central_action": "a"}}
            for c in codes}


def inputs(n, creators, weeks=4, per_week=None, us=80):
    """n Reels by `creators` creators, spread over the last `weeks` complete weeks (all judged, US `us`, 10 s)."""
    import cluster_bank as CB
    recs, reels = {}, {}
    ws = CB._weeks_back(NOW, weeks)
    for i in range(n):
        code = f"r{i:03d}"
        wk = ws[i % len(ws)]
        y, w = wk.split("-W")
        day = datetime.fromisocalendar(int(y), int(w), 3).replace(tzinfo=timezone.utc) - timedelta(hours=7)
        recs[code] = {"status": "judged", "us": {"score": us}, "judged_at": day.strftime("%Y-%m-%dT%H:%M:%SZ"), "fits": {}}
        reels[code] = {"creator": f"girl{i % creators}", "posted_at": day.strftime("%Y-%m-%dT%H:%M:%SZ"), "duration": 10}
    return {"recs": recs, "reels": reels, "dead": frozenset(), "supply": {}, "picks": {}, "camps": [], "hold": {}, "accounts": [],
            "st": {"discovered": {}, "merged": {}, "archived": {}}}


import verticals as VT  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        rules([])
        US.forget()
        VT.MODE_HOOK = None
        VT.ON_HOOK = None
        # A4: never the live file, even when another suite imported core/verticals first in this process
        VT.STATE, VT.FILE, VT.LOCK = TMP, TMP / "verticals.json", TMP / ".verticals.lock"
        for f in ("verticals.json", "label_clusters.json", "upstream.json"):
            try:
                (TMP / f).unlink()
            except FileNotFoundError:
                pass

    def tearDown(self):
        VT.MODE_HOOK = None
        VT.ON_HOOK = None


class GateMode(Base):
    def test_v1_gate_watching_then_born(self):
        VT.MODE_HOOK = lambda: "gate"
        small = inputs(6, 3)      # passes 5 Reels / 3 creators, fails 18 / 5 / 4 a week
        codes = sorted(small["recs"])
        r = VT.birth("k", codes, ["a", "b", "c"], labels_for(codes, TALK_TEASE), small, NOW, dry=True)
        self.assertEqual(r["verdict"], "watching", r)
        big = inputs(24, 6)       # 6 a week for 4 weeks, 6 creators, 24 usable
        codes = sorted(big["recs"])
        r = VT.birth("k", codes, [f"girl{i}" for i in range(6)], labels_for(codes, TALK_TEASE), big, NOW, dry=True)
        self.assertEqual(r["verdict"], "born", r)

    def test_v11_old_reading_and_default_off(self):
        rules([{"id": "R-CLUSTER-BIRTH", "value": {"min_reels": 5, "min_creators": 3, "gate": "R-BANK-GATE", "vertical_reels": 80}}])
        self.assertEqual(US.birth_bar((3, 2)), (5, 3))
        self.assertIn("verticals", US.GATES)
        self.assertFalse(US.on("verticals"))
        self.assertEqual(VT.mode(), "gate")
        self.assertEqual(VT.bars()["vertical_reels"], 80)
        rules([])
        self.assertIsNone(VT.mode())


class VerticalsMode(Base):
    def test_v2_join_watch_never_born(self):
        VT.MODE_HOOK = lambda: "verticals"
        big = inputs(24, 6)
        codes = sorted(big["recs"])
        r = VT.birth("k1", codes, ["x"], labels_for(codes, SKIT_CHOSEN), big, NOW, dry=True)
        self.assertEqual((r["verdict"], r["vertical"]), ("join", "C2"), r)
        r = VT.birth("k2", codes, ["x"], labels_for(codes, TALK_TEASE), big, NOW, dry=True)
        self.assertEqual(r["verdict"], "watching", r)
        self.assertNotEqual(r["verdict"], "born")

    def test_v3_open_ground_proposal(self):
        VT.MODE_HOOK = lambda: "verticals"
        big = inputs(24, 6)
        codes = sorted(big["recs"])
        VT.birth("k2", codes, ["x"], labels_for(codes, TALK_TEASE), big, NOW, dry=False)
        d = VT.load()
        self.assertIn("talking|playful_double_meaning_tease", d["proposals"])
        self.assertIn("k2", d["watching"])
        small = inputs(6, 3)
        sc = sorted(small["recs"])
        VT.birth("k3", sc, ["x"], labels_for(sc, {**TALK_TEASE, "desire": "uninhibited_sexual_candour"}), small, NOW, dry=False)
        self.assertNotIn("talking|uninhibited_sexual_candour", VT.load()["proposals"])

    def test_v12_watching_recorded_rechecked_then_joins(self):
        VT.MODE_HOOK = lambda: "verticals"
        small = inputs(6, 3)
        sc = sorted(small["recs"])
        res = VT.birth("k4", sc, ["x"], labels_for(sc, TALK_TEASE), small, NOW, dry=True)
        VT.record_many([("k4", res, 6, 3, "labels")], NOW)
        VT.record_many([("k4", res, 6, 3, "labels")], NOW)
        self.assertEqual(VT.load()["watching"]["k4"]["checks"], 2)
        res2 = VT.birth("k4", sc, ["x"], labels_for(sc, SKIT_CHOSEN), small, NOW, dry=True)
        new = VT.record_many([("k4", res2, 6, 3, "labels")], NOW)
        d = VT.load()
        self.assertEqual(new, ["k4"])
        self.assertNotIn("k4", d["watching"])
        self.assertEqual(d["joins"]["k4"]["vertical"], "C2")


class Writers(Base):
    def _run(self, mode):
        import label_clusters as LC
        VT.MODE_HOOK = (lambda: mode) if mode else (lambda: None)
        made, checks = [], []
        LC.CREATE_HOOK = lambda cid, c: made.append(cid)
        LC.CONFIRM_HOOK = lambda prompt: checks.append(1) or {"same_as": "none", "name": "n", "dna": {}, "guardrail": ""}
        LC.SECOND_READ_HOOK = lambda key, cand, ans: {"same_as": "none"}
        LC.AUTO_ON_HOOK = lambda: True
        LC.FORMAT_ON_HOOK = lambda: False
        VT.INPUTS_HOOK = lambda: inputs(24, 6)
        LC.FAMILY_HOOK = lambda: {}   # VIDEO Nov 30: open-ground groups = cell, then fingerprint family (none here: "unmapped")
        inp = inputs(24, 6)
        codes = sorted(inp["recs"])
        lab = labels_for(codes[:12], SKIT_CHOSEN, "skit_bit")
        lab.update(labels_for(codes[12:], TALK_TEASE, "tease_bit"))
        reels = inp["reels"]
        try:
            out = LC.run(dry=False, labels=lab, reels=reels, known=[{"id": "C2", "name": "C2", "pattern": "p", "dna": {}},
                                                                {"id": "C5", "name": "C5", "pattern": "p", "dna": {}}], map_groups=[],
                         now=NOW)
        finally:
            VT.INPUTS_HOOK = None
            LC.FAMILY_HOOK = None
        return out, made, checks

    def test_v4_label_writer_makes_nothing(self):
        out, made, checks = self._run("verticals")
        self.assertEqual(made, [], out)
        self.assertEqual(checks, [], out)
        import label_clusters as LC
        dec = LC.load()["decided"]
        # VIDEO Nov 30: in verticals mode the Reels already in a vertical (skit + chosen = C2) form no group at all; open ground
        # groups by its cell (format x desire) then family, never by the free-text key
        self.assertEqual(dec, {}, dec)
        w = VT.load(LC.STATE)["watching"]   # A4: the label job writes its own state dir
        self.assertIn("cell:talking|playful_double_meaning_tease:unmapped", w)
        self.assertNotIn("tease_bit", w)

    def test_v5_switch_off_runs_as_before(self):
        out, made, checks = self._run(None)
        self.assertTrue(made, out)

    def test_v7_create_refuses(self):
        import label_clusters as LC
        made = []
        LC.CREATE_HOOK = lambda cid, c: made.append(cid)   # never the live cluster file, even on a red run
        VT.MODE_HOOK = lambda: "verticals"
        with self.assertRaises(ValueError):
            LC._create({"key": "x", "codes": ["a"], "handles": ["h"]}, {"name": "n", "dna": {}}, log=lambda *a: None, now=NOW)
        self.assertEqual(made, [])
        VT.MODE_HOOK = lambda: None
        LC._create({"key": "x", "codes": ["a"], "handles": ["h"]}, {"name": "n", "dna": {}}, log=lambda *a: None, now=NOW)
        self.assertEqual(len(made), 1)   # healthy case: off = the hook (the old create path) is reached

    def test_v6_discover_makes_nothing(self):
        import source_video_fit as SVF
        saved = (SVF.load, SVF._read, SVF.is_grok, SVF.cluster_state)
        sys.modules.setdefault("cluster_merge", types.SimpleNamespace(similar_new=lambda key, st: None))
        recs, items = {}, []
        for i in range(8):
            code = f"d{i}"
            recs[code] = {"complete": True, "new_pattern": {"key": "mirror outfit reveal", "label": "Mirror reveal"},
                          "dna": {"situation": "mirror", "central_action": "reveal"}, "fits": {}, "judged_against": []}
            items.append({"content_id": f"ig:{code}", "handle": f"h{i % 4}"})
        try:
            SVF.load = lambda: {"records": recs}
            SVF._read = lambda p, default=None: {"items": items}
            SVF.is_grok = lambda r: True
            SVF.cluster_state = lambda: {"discovered": {}, "merged": {}, "archived": {}}
            VT.MODE_HOOK = lambda: None
            self.assertEqual(len(SVF.discover(log=lambda *a: None, dry=True)), 1)
            VT.MODE_HOOK = lambda: "verticals"
            VT.INPUTS_HOOK = lambda: inputs(1, 1)
            self.assertEqual(SVF.discover(log=lambda *a: None, dry=True), [])
        finally:
            SVF.load, SVF._read, SVF.is_grok, SVF.cluster_state = saved
            VT.INPUTS_HOOK = None


class Fold(Base):
    def test_v8_protected_and_production_pool(self):
        import cluster_bank as CB
        inp = inputs(4, 2)
        codes = sorted(inp["recs"])
        lab = labels_for(codes[:2], {**SKIT_CHOSEN})
        lab.update(labels_for(codes[2:], {**TALK_TEASE}))
        for c in codes[:2]:
            lab[c]["cluster_guess"] = "NC11"
        for c in codes[2:]:
            lab[c]["cluster_guess"] = "NC21"
        st = {"discovered": {"NC11": {"name": "a", "live": True, "examples": []}, "NC21": {"name": "b", "live": True, "examples": []},
                             "NC9": {"name": "c", "live": True, "examples": []}}, "merged": {}, "archived": {}}
        inp["st"] = st
        inp["camps"] = [{"id": "t1", "strategy_cluster": "NC9", "ofm_stage": "stage_a"},
                        {"id": "t2", "strategy_cluster": "C2", "ofm_stage": "production"},
                        {"id": "t3", "strategy_cluster": "C5", "ofm_stage": "production"}]
        saved = CB.kept
        try:
            plan = {r["cluster"]: r for r in VT.fold_plan(st, lab, inp, NOW)}
        finally:
            CB.kept = saved
        self.assertEqual(plan["C2"]["verdict"], "vertical")
        self.assertEqual(plan["C5"]["verdict"], "vertical")
        self.assertEqual(plan["NC9"]["verdict"], "untouched")
        self.assertEqual((plan["NC11"]["verdict"], plan["NC11"]["into"]), ("variation", "C2"))
        self.assertTrue(plan["NC11"]["production_pool"])
        self.assertEqual(plan["NC21"]["verdict"], "watching")

    def test_v9_fold_refuses_when_off(self):
        VT.MODE_HOOK = lambda: None
        inp = inputs(2, 1)
        out = VT.fold(apply=True, now=NOW, inputs=inp, labels={})
        self.assertIn("refused", out)
        self.assertEqual(out["applied"], [])


class Supply(Base):
    def test_v10_supply_need(self):
        import supply_need as SN
        SN.STATE = TMP
        (TMP / "source_supply.json").write_text(json.dumps({"clusters": {"NC21": {"usable": 1, "in_use": 0}, "C5": {"usable": 10, "in_use": 0}}}))
        (TMP / "campaigns.json").write_text(json.dumps({"campaigns": [{"id": "t", "strategy_cluster": "C5", "ofm_stage": "production"}]}))
        VT.MODE_HOOK = lambda: None
        before = SN.compute(NOW)["clusters"]
        self.assertGreater(before["NC21"]["need_week"] + before["NC21"]["handles_needed"], 0, before)
        VT.MODE_HOOK = lambda: "verticals"
        after = SN.compute(NOW)["clusters"]
        self.assertEqual(after["NC21"]["kind"], "not_a_vertical", after)
        self.assertEqual((after["NC21"]["need_week"], after["NC21"]["handles_needed"], after["NC21"]["low"]), (0, 0, False))
        self.assertEqual(after["C5"]["kind"], "production")
        self.assertTrue(after["C5"]["low"])


class Batch(Base):
    def test_v13_pattern_batch(self):
        import contextlib
        import pattern_batch as PB
        import source_video_fit as SVF
        saved = (SVF.cluster_state, SVF._dump, SVF._StoreLock, SVF._log_cluster)
        dumps = []
        try:
            SVF.cluster_state = lambda: {"discovered": {}, "merged": {}, "archived": {}}
            SVF._dump = lambda p, d: dumps.append(d)
            SVF._StoreLock = contextlib.nullcontext
            SVF._log_cluster = lambda line: None
            news = {"P1": {"name": "new bit", "situation": "s", "central_action": "a", "format": "skit"}}
            rows = [{"code": "r1", "pattern": "P1"}, {"code": "r2", "pattern": "P1"}]
            VT.MODE_HOOK = lambda: "verticals"
            self.assertEqual(PB._new_rows(news, rows, "req1", "Analyst", NOW), {})
            self.assertEqual(dumps, [])
            self.assertFalse(VT.FILE.exists(), "A3: the batch never writes verticals.json (MCP write guard)")
            VT.MODE_HOOK = lambda: None
            ids = PB._new_rows(news, rows, "req1", "Analyst", NOW)
            self.assertEqual(list(ids), ["P1"])
            self.assertEqual(len(dumps), 1)
        finally:
            SVF.cluster_state, SVF._dump, SVF._StoreLock, SVF._log_cluster = saved


class Carousel(Base):
    def test_v14_carousel_write_point(self):
        import carousel_plan as CP
        called = []
        saved = CP._locked
        CP._locked = lambda: (_ for _ in ()).throw(AssertionError("reached the registry"))   # never the live registry
        try:
            VT.MODE_HOOK = lambda: "verticals"
            with self.assertRaises(CP.Refused):
                CP.auto_create_cluster({"name": "x", "format": "car_selfies"}, second=None, now=NOW)
            VT.MODE_HOOK = lambda: None
            with self.assertRaises(AssertionError):   # healthy case: off = the old path goes on to the registry
                CP.auto_create_cluster({"name": "x", "format": "car_selfies"}, second=None, now=NOW)
        finally:
            CP._locked = saved


class BatchGate(Base):
    def test_v15_pattern_batch_gate_mode(self):
        """A2: in GATE mode the weekly batch makes a row only for a pattern whose own Reels pass the volume gate."""
        import contextlib
        import pattern_batch as PB
        import source_video_fit as SVF
        saved = (SVF.cluster_state, SVF._dump, SVF._StoreLock, SVF._log_cluster)
        dumps = []
        big = inputs(24, 6)
        try:
            SVF.cluster_state = lambda: {"discovered": {}, "merged": {}, "archived": {}}
            SVF._dump = lambda p, d: dumps.append(d)
            SVF._StoreLock = contextlib.nullcontext
            SVF._log_cluster = lambda line: None
            VT.INPUTS_HOOK = lambda: big
            VT.LABELS_HOOK = lambda: {}
            VT.MODE_HOOK = lambda: "gate"
            news = {"P1": {"name": "thin bit", "situation": "s", "central_action": "a", "format": "skit"},
                    "P2": {"name": "big bit", "situation": "s2", "central_action": "a2", "format": "skit"}}
            rows = [{"code": "x1", "pattern": "P1"}, {"code": "x2", "pattern": "P1"}] + [{"code": c, "pattern": "P2"} for c in sorted(big["recs"])]
            ids = PB._new_rows(news, rows, "req2", "Analyst", NOW)
            self.assertEqual(list(ids), ["P2"], ids)
            self.assertFalse(VT.FILE.exists(), "A3: the batch never writes verticals.json (MCP write guard)")
            self.assertEqual(len(dumps), 1)
            self.assertEqual(len(dumps[0]["discovered"]), 1)
        finally:
            SVF.cluster_state, SVF._dump, SVF._StoreLock, SVF._log_cluster = saved
            VT.INPUTS_HOOK = VT.LABELS_HOOK = None


class OwnDir(Base):
    """A4: the watching record follows the writer's state dir."""
    def _dirs(self):
        import tempfile
        a, b = Path(tempfile.mkdtemp(prefix="vt-own-")), Path(tempfile.mkdtemp(prefix="vt-live-"))
        VT.STATE, VT.FILE, VT.LOCK = b, b / "verticals.json", b / ".verticals.lock"   # stands in for the live file
        return a, b

    def test_v16_label_job_own_dir(self):
        import label_clusters as LC
        a, b = self._dirs()
        saved = (LC.STATE, LC.FILE, LC.LOCK)
        LC.STATE, LC.FILE, LC.LOCK = a, a / "label_clusters.json", a / ".label_clusters.lock"
        VT.MODE_HOOK = lambda: "gate"
        VT.INPUTS_HOOK = lambda: inputs(4, 2)
        try:
            inp = inputs(4, 2)
            codes = sorted(inp["recs"])
            LC.run(dry=False, labels=labels_for(codes, TALK_TEASE, "thin_bit"), reels=inp["reels"],
                   known=[{"id": "C5", "name": "C5", "pattern": "p", "dna": {}}], map_groups=[], now=NOW)
        finally:
            LC.STATE, LC.FILE, LC.LOCK = saved
            VT.INPUTS_HOOK = None
        self.assertTrue((a / "verticals.json").exists())
        self.assertIn("thin_bit", VT.load(a)["watching"])
        self.assertFalse((b / "verticals.json").exists(), "A4: the module's (live) file was written")

    def test_v17_discover_own_dir(self):
        import source_video_fit as SVF
        a, b = self._dirs()
        saved = (SVF.load, SVF._read, SVF.is_grok, SVF.cluster_state, SVF.CLUSTERS)
        sys.modules.setdefault("cluster_merge", types.SimpleNamespace(similar_new=lambda key, st: None))
        recs, items = {}, []
        for i in range(6):
            code = f"o{i}"
            recs[code] = {"complete": True, "new_pattern": {"key": "own dir bit", "label": "Own"}, "dna": {"situation": "s", "central_action": "a"},
                          "fits": {}, "judged_against": []}
            items.append({"content_id": f"ig:{code}", "handle": f"h{i % 3}"})
        try:
            SVF.load = lambda: {"records": recs}
            SVF._read = lambda p, default=None: {"items": items}
            SVF.is_grok = lambda r: True
            SVF.cluster_state = lambda: {"discovered": {}, "merged": {}, "archived": {}}
            SVF.CLUSTERS = a / "source_clusters.json"
            VT.MODE_HOOK = lambda: "gate"
            VT.INPUTS_HOOK = lambda: inputs(1, 1)
            VT.LABELS_HOOK = lambda: {}
            self.assertEqual(SVF.discover(log=lambda *x: None, dry=False), [])
        finally:
            SVF.load, SVF._read, SVF.is_grok, SVF.cluster_state, SVF.CLUSTERS = saved
            VT.INPUTS_HOOK = VT.LABELS_HOOK = None
        self.assertTrue((a / "verticals.json").exists())
        self.assertFalse((b / "verticals.json").exists(), "A4: the module's (live) file was written")


if __name__ == "__main__":
    unittest.main()
