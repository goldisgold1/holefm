"""upbank-1125 Task 2.3 + Owner answer 2: weekly flow, the gate, the watch list, AUTOMATIC bank entry and exits with Undo / Override.
Stubs + temp dirs only (G11 reads copies of today's live files, read-only).
 G1 17 usable -> miss "needs 1 more source"            G2 18 usable, 4 creators -> miss creators
 G3 weeks [4,4,3,5] -> miss (one week under 4)          G4 [4,5,4,6], 18, 5 -> pass
 G5 only 3 weeks of history -> miss "needs 1 more week"
 G6 enter by Elle or a bot -> PermissionError           G7 enter twice -> the second is a no-op
 G8 a passing watch row is entered by the server automatically, exactly once (one audit line; same key on a second run)
 G9 switch on: test_plan.refuse refuses a watch-list cluster and allows a bank cluster; tests_board.pick refuses it too
 G10 a low-US Reel does not count as usable           G12 a person's pick counts in usable but not in new-per-week or creators
 G11 on copies of today's files: C2 and C5 pass on stock and are in the bank after the first run, no new cluster is
 G13 switch on: next_test.rank_clusters returns only bank (or main-posting) clusters
 G14 backfill gives a pattern with usable Reels posted over 5 past weeks its 4 weeks at once
 G15 a bank cluster with weeks [1,1,0,1] leaves the bank by itself ("drying"), logged, and Undo puts it back
 G16 supply_need with the switch on: the "6 once for the next first test" need is gone, 14 / 6 weekly needs unchanged
 A1 Undo (Vincent) of an automatic entry restores the watch state and the rule does not enter it again for 4 weeks
 A2 Undo or Override by Elle is refused                A3 Override pins the state: the automatic run leaves it alone
 A4 every action has one audit line with before, after, by, why and the gate evidence
 A5 switch off: the run changes nothing (it only lists what it would do)
 A6 retire: failed with 3 model-positions and passed with none -> archived by itself; one pass anywhere -> stays
Usage: python tests/test_bank_gate_1125.py [core_dir]
"""
import copy
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)
LIVE = Path(HERE).parent / "state"
TMP = Path(tempfile.mkdtemp(prefix="bg-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def sw(on: bool):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"bank_gate": on}}))
    import upstream_switches as US
    US.forget()


sw(True)
import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "source_clusters.log"
import cluster_bank as CB  # noqa: E402

NOW = datetime(2026, 11, 26, 5, 0, tzinfo=timezone.utc)   # Thursday, ISO week 48 (ICT)


def wk(n_back: int) -> str:
    return CB.week_key(NOW - timedelta(days=7 * n_back))


def bank(weeks: list, usable=18, creators=5, first_back=None):
    ws = {wk(len(weeks) - i): n for i, n in enumerate(weeks)}
    return {"bank": {"weeks": ws, "have": {"usable": usable, "creators": creators}, "first_week": wk(first_back or len(weeks))}}


def miss(row):
    return CB.gate(row, now=NOW)


g1 = miss(bank([4, 5, 4, 6], usable=17))
check("G1 17 usable -> misses: needs 1 more source", not g1["pass"] and any("1 more source" in m for m in g1["miss"]), g1)
g2 = miss(bank([4, 5, 4, 6], creators=4))
check("G2 18 usable, 4 creators -> misses creators", not g2["pass"] and any("creator" in m for m in g2["miss"]), g2)
g3 = miss(bank([4, 4, 3, 5]))
check("G3 weeks 4,4,3,5 -> misses (one week under 4)", not g3["pass"] and any("a week" in m for m in g3["miss"]), g3)
g4 = miss(bank([4, 5, 4, 6]))
check("G4 4,5,4,6 + 18 + 5 creators -> passes", g4["pass"] and not g4["miss"], g4)
g5 = miss(bank([5, 5, 5], first_back=3))
check("G5 only 3 weeks of history -> needs 1 more week", not g5["pass"] and any("1 more week" in m for m in g5["miss"]), g5)

# ---- inputs: fit records, Reels, supply, picks
def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def rec(cid, fit=80, us=70):
    return {"status": "judged", "reader": SVF.READER, "fits": {cid: fit}, "us": {"score": us}}


REELS, RECS = {}, {}
n = 0
for back in range(1, 6):            # NC40: 5 past weeks, 5 usable a week, 6 creators
    for j in range(5):
        n += 1
        code = f"A{n:03d}"
        REELS[code] = {"code": code, "creator": f"c{n % 6}", "posted_at": iso(NOW - timedelta(days=7 * back)), "duration": 12}
        RECS[code] = rec("NC40")
REELS["LOWUS"] = {"code": "LOWUS", "creator": "z", "posted_at": iso(NOW - timedelta(days=8)), "duration": 10}
RECS["LOWUS"] = rec("NC41", us=40)
REELS["LONG"] = {"code": "LONG", "creator": "z", "posted_at": iso(NOW - timedelta(days=8)), "duration": 45}
RECS["LONG"] = rec("NC41")
REELS["PICK1"] = {"code": "PICK1", "creator": "p", "posted_at": iso(NOW - timedelta(days=8)), "duration": 10}
RECS["PICK1"] = rec("NC41", us=30)
ST = {"discovered": {"NC40": {"id": "NC40", "name": "kitchen_taste", "live": False, "bank": {"state": "watch"},
                              "dna": {"situation": "kitchen", "central_action": "taste"}},
                     "NC41": {"id": "NC41", "name": "car_song", "live": False, "bank": {"state": "watch"}},
                     "NC42": {"id": "NC42", "name": "gym", "live": True,
                              "bank": {"state": "bank", "weeks": {wk(4): 1, wk(3): 1, wk(2): 0, wk(1): 1}, "have": {"usable": 20, "creators": 6},
                                       "first_week": wk(8)}}},
      "merged": {}, "archived": {}}


def inputs(st=None, picks=None, camps=None):
    return {"recs": RECS, "reels": REELS, "supply": {}, "picks": picks or {}, "st": copy.deepcopy(st or ST), "camps": camps or [],
            "accounts": [], "dead": frozenset(), "hold": {"keep": []}}


inp = inputs(picks={"PICK1": {"cluster": "NC41", "by": "Elle"}})
r41 = CB.week_row("NC41", inp, NOW)
check("G10 a low-US Reel and a 45 s Reel do not count as usable", r41["usable"] == 1, r41)
check("G12 a person's pick counts in usable, not in new-per-week or creators", r41["usable"] == 1 and r41["creators"] == 0
      and sum(CB.flow("NC41", inp, NOW).values()) == 0, (r41, CB.flow("NC41", inp, NOW)))
fl = CB.flow("NC40", inputs(), NOW)
check("G14 backfill: 5 past weeks of usable Reels -> 4 complete weeks of flow at once", [fl.get(wk(b)) for b in (4, 3, 2, 1)] == [5, 5, 5, 5], fl)

# ---- G8 + A4: automatic entry
(TMP / "source_clusters.json").write_text(json.dumps(ST))
try:
    out1 = CB.auto_run(now=NOW, inputs=inputs(st=json.loads((TMP / "source_clusters.json").read_text())))
    st1 = CB.load()
    out2 = CB.auto_run(now=NOW, inputs=inputs(st=CB.load()))
    acts = CB.actions()
except Exception as e:  # noqa: BLE001
    out1, out2, acts, st1 = {"error": repr(e)}, {}, [], {}
ent = [a for a in acts if a.get("kind") == "enter" and a.get("cluster") == "NC40"]
check("G8 a passing watch row enters the bank by itself, once (second run adds nothing)",
      CB.state_of("NC40", st1) == "bank" and len(ent) == 1 and not [a for a in (out2.get("done") or []) if a.get("cluster") == "NC40"], (out1, out2, ent))
a = ent[0] if ent else {}
check("A4 the action has one audit line: before, after, by, why, gate evidence", a.get("before") == "watch" and a.get("after") == "bank"
      and a.get("by") and a.get("why") and (a.get("evidence") or {}).get("gate", {}).get("pass") is True, a)
check("G15 a bank cluster with weeks 1,1,0,1 leaves the bank by itself (drying)", CB.state_of("NC42", st1) == "watch"
      and any(x.get("kind") == "drying" and x.get("cluster") == "NC42" for x in acts), [x for x in acts if x.get("cluster") == "NC42"])

# ---- A2, A1, G15 undo, A3
try:
    CB.undo(a.get("id"), "Elle")
    a2 = False
except PermissionError:
    a2 = True
except Exception as e:  # noqa: BLE001
    a2 = repr(e)
try:
    CB.override("NC41", "bank", "Elle", "because I want it")
    a2b = False
except PermissionError:
    a2b = True
except Exception as e:  # noqa: BLE001
    a2b = repr(e)
check("A2 Undo and Override by Elle are refused", a2 is True and a2b is True, (a2, a2b))
try:
    u = CB.undo(a.get("id"), "Vincent")
    st_u = CB.load()
    CB.auto_run(now=NOW + timedelta(hours=1), inputs=inputs(st=CB.load()))   # same week: the gate still passes
    st_u2 = CB.load()
    a1 = (CB.state_of("NC40", st_u), CB.state_of("NC40", st_u2))
except Exception as e:  # noqa: BLE001
    a1 = repr(e)
check("A1 Undo restores the watch state; the rule does not enter it again within 4 weeks", a1 == ("watch", "watch"), a1)
dry_id = next((x["id"] for x in CB.actions() if x.get("kind") == "drying" and x.get("cluster") == "NC42"), None)
try:
    CB.undo(dry_id, "Vincent")
    g15u = CB.state_of("NC42", CB.load())
except Exception as e:  # noqa: BLE001
    g15u = repr(e)
check("G15b Undo of drying puts it back in the bank", g15u == "bank", g15u)
try:
    CB.override("NC41", "bank", "Vincent", "I want this one tested now")
    CB.auto_run(now=NOW + timedelta(days=14), inputs=inputs(st=CB.load()))
    a3 = CB.state_of("NC41", CB.load())
    ov = [x for x in CB.actions() if x.get("kind") == "override" and x.get("cluster") == "NC41"]
except Exception as e:  # noqa: BLE001
    a3, ov = repr(e), []
check("A3 Override pins the state; the automatic run leaves it alone (and it is logged)", a3 == "bank" and len(ov) == 1, (a3, ov))

# ---- G6, G7
try:
    CB.enter("NC41", "Elle")
    g6 = False
except PermissionError:
    g6 = True
try:
    CB.enter("NC41", "strategist")
    g6b = False
except PermissionError:
    g6b = True
check("G6 enter by Elle or a bot is refused", g6 and g6b)
try:
    e1 = CB.enter("NC40", "Vincent", why="test")
    e2 = CB.enter("NC40", "Vincent", why="test")
    g7 = (e1.get("changed"), e2.get("changed"))
except Exception as e:  # noqa: BLE001
    g7 = repr(e)
check("G7 enter twice: the second is a no-op", g7 == (True, False), g7)

# ---- A5: switch off
sw(False)
(TMP / "source_clusters.json").write_text(json.dumps(ST))
before = (TMP / "source_clusters.json").read_text()
n_before = len(CB.actions())
try:
    o5 = CB.auto_run(now=NOW, inputs=inputs(st=json.loads(before)))
    a5 = ((TMP / "source_clusters.json").read_text() == before, len(CB.actions()) == n_before, bool(o5.get("would")))
except Exception as e:  # noqa: BLE001
    a5 = repr(e)
check("A5 switch off: nothing changes, the run lists what it would do", a5 == (True, True, True), a5)
sw(True)

# ---- A6 retire
CAMPS = [{"id": f"t{i}", "profile_id": f"p{i}", "strategy_cluster": {"id": "NC43"}, "ofm_stage": "stage_a", "failed": {"at": "x"},
          "position": pos} for i, pos in enumerate(["POS-01", "POS-02", "POS-01"])]
ACCS = [{"profile_id": "p0", "model": "M1"}, {"profile_id": "p1", "model": "M1"}, {"profile_id": "p2", "model": "M2"}]
st6 = {"discovered": {"NC43": {"id": "NC43", "name": "x", "live": True, "bank": {"state": "bank", "weeks": {wk(b): 5 for b in (1, 2, 3, 4)},
                                                                                   "have": {"usable": 30, "creators": 6}, "first_week": wk(6)}}},
       "merged": {}, "archived": {}}
(TMP / "source_clusters.json").write_text(json.dumps(st6))
try:
    i6 = inputs(st=st6, camps=CAMPS)
    i6["accounts"] = ACCS
    CB.auto_run(now=NOW, inputs=i6)
    a6 = CB.state_of("NC43", CB.load())
    st6b = copy.deepcopy(st6)
    (TMP / "source_clusters.json").write_text(json.dumps(st6b))
    camps_b = CAMPS + [{"id": "t9", "profile_id": "p2", "strategy_cluster": {"id": "NC43"}, "ofm_stage": "production"}]
    i6b = inputs(st=st6b, camps=camps_b)
    i6b["accounts"] = ACCS
    CB.auto_run(now=NOW, inputs=i6b)
    a6b = CB.state_of("NC43", CB.load())
except Exception as e:  # noqa: BLE001
    a6, a6b = repr(e), None
check("A6 failed with 3 model-positions and passed with none -> retired by itself; one pass -> stays", a6 == "archived" and a6b == "bank", (a6, a6b))

# ---- G9 test_plan.refuse + tests_board.pick
import test_plan as TP  # noqa: E402
st9 = {"discovered": {"NC50": {"live": True, "name": "watch_one", "bank": {"state": "watch", "have": {"usable": 15, "creators": 3}}},
                      "NC51": {"live": True, "name": "bank_one", "bank": {"state": "bank"}}}, "archived": {}, "merged": {}}
pool = TP.pool({"source_clusters": st9, "source_supply": {"NC50": {"usable": 20}, "NC51": {"usable": 20}}, "stage_a_hold": {}}, set())
o50 = next((o for o in pool if o["cluster"] == "NC50"), None)
o51 = next((o for o in pool if o["cluster"] == "NC51"), None)
r50 = TP.refuse("stage_a", "Vincent", o50)
r51 = TP.refuse("stage_a", "Vincent", o51)
check("G9 switch on: a watch-list cluster is refused for a first test, a bank cluster is allowed", bool(r50) and "bank" in r50 and r51 is None, (r50, r51, o50))
import tests_board as TB  # noqa: E402
import models as M  # noqa: E402
import cluster_choice as CC  # noqa: E402
import job_exclusions as JX  # noqa: E402
M.load = lambda: {"models": {"M1": {"status": "live"}}, "accounts": {}}
M.accounts = lambda d=None, include_archived=False: [{"profile_id": "p1", "model": "M1"}]
CC.cluster_id = lambda c: str(c).upper()
CC._clusters = lambda: {"NC50": {"label": "watch one"}}
JX.check = lambda cid: None
CB.load = lambda: copy.deepcopy(st9)
CC._write = lambda d: (_ for _ in ()).throw(AssertionError("wrote a pick"))
try:
    TB.pick("M1", "p1", "NC50", "Vincent")
    g9b = "picked"
except ValueError as e:
    g9b = str(e)
except Exception as e:  # noqa: BLE001
    g9b = f"{type(e).__name__}: {e}"
check("G9b tests_board.pick refuses a first test on a watch-list cluster (nothing written)", "bank" in g9b and not g9b.startswith("AssertionError"), g9b)

# ---- G13 rank_clusters
import next_test as NT  # noqa: E402
data = {"clusters": [{"id": "NC50", "evidence_level": "Signal"}, {"id": "NC51", "evidence_level": "Signal"}, {"id": "C5", "evidence_level": "Signal"}]}
CB.main_posting = lambda hold=None, camps=None: {"C5"}
try:
    ranked = [x["cluster_id"] for x in NT.rank_clusters("acct", [], data=data, limit=5)]
except Exception as e:  # noqa: BLE001
    ranked = repr(e)
check("G13 switch on: rank_clusters ranks only bank / main-posting clusters", isinstance(ranked, list) and "NC50" not in ranked and "NC51" in ranked, ranked)

# ---- G16 supply_need
import supply_need as SN  # noqa: E402
sn = TMP / "sn"
sn.mkdir()
(sn / "source_supply.json").write_text(json.dumps({"clusters": {"C5": {"usable": 20, "in_use": 0}, "NC50": {"usable": 3, "in_use": 0},
                                                                 "NC60": {"usable": 10, "in_use": 0}}}))
(sn / "campaigns.json").write_text(json.dumps({"campaigns": [{"id": "x", "ofm_stage": "production", "strategy_cluster": {"id": "C5"}},
                                                              {"id": "y", "ofm_stage": "stage_a", "strategy_cluster": {"id": "NC60"}}]}))
(sn / "system_tracker_os.json").write_text(json.dumps({"tests": [{"id": "y", "phase": "in_progress", "stage": "stage_a"}]}))
SN.STATE = sn
try:
    rows = SN.compute(NOW)["clusters"]
    g16 = (rows["C5"]["need_week"], rows["NC60"]["need_week"], rows["NC50"]["need_week"], rows["NC50"]["low"], "6 once" in SN.compute(NOW)["rule"])
except Exception as e:  # noqa: BLE001
    g16 = repr(e)
check("G16 supply_need: 14 and 6 a week unchanged, the 'once for the next first test' need is gone", g16 == (14, 6, 0, False, False), g16)

# ---- G11 on copies of today's live files (read-only)
try:
    st11 = json.loads((LIVE / "source_clusters.json").read_text())
    (TMP / "source_clusters.json").write_text(json.dumps(st11))
    i11 = {"recs": json.loads((LIVE / "source_video_fit.json").read_text())["records"],
           "reels": json.loads((LIVE / "sourcing.json").read_text())["reels"],
           "supply": json.loads((LIVE / "source_supply.json").read_text())["clusters"], "picks": {}, "st": st11,
           "camps": json.loads((LIVE / "campaigns.json").read_text())["campaigns"], "accounts": [], "dead": frozenset(),
           "hold": json.loads((LIVE / "stage_a_hold.json").read_text())}
    CB.main_posting = lambda hold=None, camps=None: {"C2", "C5"}
    CB.auto_run(now=datetime.now(timezone.utc), inputs=i11)
    after = CB.load() if not callable(getattr(CB.load, "__wrapped__", None)) else None
    after = json.loads((TMP / "source_clusters.json").read_text())
    inb = sorted(c for c in ["C2", "C5"] + list(after.get("discovered") or {}) if CB.state_of(c, after) == "bank")
    g11 = inb
except Exception as e:  # noqa: BLE001
    g11 = repr(e)
check("G11 today's files: C2 and C5 enter the bank (founding, on stock); no new cluster does", g11 == ["C2", "C5"], g11)

shutil.rmtree(TMP, ignore_errors=True)
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
