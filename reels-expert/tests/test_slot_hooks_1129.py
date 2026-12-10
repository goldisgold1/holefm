"""ap1129 SLOT: the thin hooks that make making and posting follow the slot plan. Stubs and temp files only; no live state is read or
written (every module-level store a hook could touch is pointed at a temp dir or replaced by a recorder).
 HA1 autopost: no lane cap (switch off) = the slot pick as today
 HA2 autopost: a Test at its lane cap for the day moves to the next day
 HA3 autopost: a slot closer than spill_h may be taken by any lane (no slot stays empty)
 HA4 autopost.next_slot asks the slot plan; None = today's pick, a cap = HA2
 HB1 production_batches._weekly: switch off = the weekly number; on = the plan's number; a plan error = the weekly number
 HC1 portfolio hook: off = plan unchanged; on = her accounts leave "one Stage A per account" and her lanes are listed; no plan inside a plan
 HD1 auto_tests lanes: a second Stage A on one account waits for the re-pin of test_reels (plain error, nothing opened)
 HD2 with the re-pin flag the lane opens through the existing Stage A starter (cluster from the plan)
 HD3 a lane whose cluster already runs on the account is skipped quietly; a decided PASS on it is refused
 HD4 dry = listed, nothing opened
 HD5 change 1 confirm: without funnels.start_production_from_model = plain error; with it = called once; an existing one = skipped
 HE1 look arms: several looks at once balance per account; Stage A wears the current look; once per audit
 HE2 every open look keeps its own current-look comparison Reels (stamps per version)
 HE3 switch off: today's one-arm test (new / current only)
 HF1 qual_flow: switch off = Elle's default batch unchanged; master ids resolve to nothing
Usage: python tests/test_slot_hooks_1129.py [core_dir]
"""
import argparse
import io
import json
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="sph-"))
os.environ["SLOT_PLAN_STATE_DIR"] = str(TMP)
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["LOOK_STAMPS_FILE"] = str(TMP / "look_stamps.json")
(TMP / "upstream.json").write_text(json.dumps({"switches": {"look_arm": True}}))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def stub(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


from zoneinfo import ZoneInfo  # noqa: E402
NY = ZoneInfo("America/New_York")
POSTS = []
stub("reel_post", _read=lambda: {"posts": POSTS})
import autopost as AP  # noqa: E402
import slot_plan as SP  # noqa: E402

NOW = [datetime(2026, 11, 30, 12, 0, tzinfo=NY)]
AP._now = lambda: NOW[0]
C = {"slots_et": ["18:15", "21:15", "19:45", "22:45"], "per_test_per_day": 2, "lead_min": 10, "days_ahead": 3, "per_account_day": 4}
taken = [{"scheduled_for": datetime(2026, 11, 30, 18, 15, tzinfo=NY).isoformat(), "test_id": "T", "profile_id": "A"}]
base = AP._slot_pick("A", "T", dict(C), list(taken))
check("HA1 no lane cap = today's pick (same day, next free slot)", base == datetime(2026, 11, 30, 21, 15, tzinfo=NY).isoformat(), base)
capd = AP._slot_pick("A", "T", dict(C, lane_cap=lambda d: 1, spill_h=3), list(taken))
check("HA2 a Test at its lane cap (1) moves to the next day", capd == datetime(2026, 12, 1, 18, 15, tzinfo=NY).isoformat(), capd)
NOW[0] = datetime(2026, 11, 30, 19, 0, tzinfo=NY)
sp = AP._slot_pick("A", "T", dict(C, lane_cap=lambda d: 1, spill_h=3), list(taken))
check("HA3 a slot under spill_h away is taken by any lane (21:15, 2.25 h away)", sp == datetime(2026, 11, 30, 21, 15, tzinfo=NY).isoformat(), sp)
NOW[0] = datetime(2026, 11, 30, 12, 0, tzinfo=NY)
nolane = AP._slot_pick("A", "T", dict(C, lane_cap=lambda d: None, spill_h=3), list(taken))
check("HA6 a day the plan has no lane rule for (None) = today's pick", nolane == base, nolane)
calls = []
SP.lane_cap_for = lambda pid, tid, **k: calls.append((pid, tid)) or None
AP.post_cap = lambda: 4
off = AP.next_slot("A", "T", dict(C), list(taken))
SP.lane_cap_for = lambda pid, tid, **k: (lambda d: 1)
SP.spill_h = lambda *a: 3.0
onn = AP.next_slot("A", "T", dict(C), list(taken))
check("HA4 next_slot asks the plan: None = today's pick, a cap = the lane rule", calls == [("A", "T")] and off == base and onn == capd, (calls, off, onn))
POSTS[:] = [{"request_id": "autopost-r1", "status": "queued", "kind": "reel", "profile_id": "A", "test_id": "T",
             "scheduled_for": datetime(2026, 12, 2, 18, 15, tzinfo=NY).isoformat()},
            {"request_id": "autopost-r2", "status": "queued", "kind": "reel", "profile_id": "A", "test_id": "T",
             "scheduled_for": datetime(2026, 12, 2, 21, 15, tzinfo=NY).isoformat()},
            {"request_id": "x-pub", "status": "published", "kind": "reel", "profile_id": "A", "test_id": "T",
             "scheduled_for": datetime(2026, 11, 30, 18, 15, tzinfo=NY).isoformat()}]
SP.lane_cap_for = lambda pid, tid, **k: None
mv_off = AP.reslot(dict(C), dry=True)["moved"]
SP.lane_cap_for = lambda pid, tid, **k: (lambda d: 1)
mv_on = AP.reslot(dict(C), dry=True)["moved"]
POSTS[:] = []
days_off = sorted(m["to"][:10] for m in mv_off)
days_on = sorted(m["to"][:10] for m in mv_on)
check("HA5 reslot (queued posts moving earlier) keeps to the lane too: without a lane both land on Nov 30 (3 that day), with lane 1 a day "
      "one moves to Dec 1 and one stays on Dec 2 (an earlier slot of the same day)",
      days_off == ["2026-11-30", "2026-11-30"] and days_on == ["2026-12-01", "2026-12-02"], (mv_off, mv_on))

# ------------------------------------------------------------------ HB production_batches
stub("weekly_number", weekly=lambda pid, cid: {"n": 14})
import production_batches as PB  # noqa: E402
SP.weekly_for = lambda pid, cid, **k: None
w_off = PB._weekly({"profile_id": "A", "cluster_id": "C2"})
SP.weekly_for = lambda pid, cid, **k: 21
w_on = PB._weekly({"profile_id": "A", "cluster_id": "C2"})


def boom(*a, **k):
    raise RuntimeError("plan unreadable")


SP.weekly_for = boom
w_err = PB._weekly({"profile_id": "A", "cluster_id": "C2"})
check("HB1 weekly: off = 14 (the weekly number), on = 21 (the plan), error = 14", (w_off, w_on, w_err) == (14, 21, 14), (w_off, w_on, w_err))

# ------------------------------------------------------------------ HC portfolio hook (pure part)
import importlib  # noqa: E402
importlib.reload(SP)
SP.ledger_read = lambda: {}
pe_plan = {"stage_a": ["A", "B"], "qualification": []}
same = SP.portfolio_apply(json.loads(json.dumps(pe_plan)), {"A": "M1", "B": "M2"}, sw={})
fake = {"M1": {"accounts": [{"profile_id": "A", "handle": "@a", "lanes": [{"kind": "stage_a", "cluster": "NC13", "status": "to_open", "why": "w"},
                                                                         {"kind": "stage_a", "cluster": "NC9", "status": "running", "why": "r"},
                                                                         {"kind": "proven", "cluster": "C2", "status": "to_open", "confirm": 9, "why": "c"}]}]}}
onp = SP.portfolio_apply(json.loads(json.dumps(pe_plan)), {"A": "M1", "B": "M2"}, sw={"models": {"M1": {"on": True}}}, plans=fake)
SP._BUILDING.append("M1")
inside = SP.portfolio_apply(json.loads(json.dumps(pe_plan)), {"A": "M1", "B": "M2"}, sw={"models": {"M1": {"on": True}}}, plans=fake)
SP._BUILDING.pop()
check("HC1 off = unchanged; on = A leaves stage_a, lanes NC13 + confirm C2 listed; inside a plan build = unchanged",
      same == pe_plan and onp["stage_a"] == ["B"] and [(l["cluster_id"], l["kind"]) for l in onp["slot_lanes"]] == [("NC13", "stage_a"), ("C2", "confirm")]
      and inside == pe_plan, (same, onp, inside))

# ------------------------------------------------------------------ HD auto_tests lanes
CAMPS = {}
stub("state", get_campaign=lambda tid: CAMPS.get(tid), get_campaigns=lambda: list(CAMPS.values()), upsert_campaign=lambda c: c)
TR = stub("test_reels", SLOT_SEVERAL_STAGE_A=False)
TRCALLS = []


def cmd_stage_a(a):
    TRCALLS.append((a.account, a.cluster))
    tid = f"camp_new{len(TRCALLS)}"
    CAMPS[tid] = {"id": tid, "profile_id": a.account, "ofm_stage": "stage_a", "strategy_cluster": {"id": a.cluster}}
    print(json.dumps({"test": tid}))


TR.cmd_stage_a = cmd_stage_a
FN = stub("funnels")
import auto_tests as AT  # noqa: E402
AT.LOG = TMP / "auto_tests.json"
AT.EXPLORE_LOG = TMP / "exploration.json"
REC = []
AT._record_auto_picks = lambda tid, top: REC.append(("pick", tid, top["cluster_id"]))
AT.record_stage_a_pick = lambda tid, top, ex: REC.append(("rec", tid))
AT.stamp_new = lambda *a, **k: None
running = {"id": "camp_9", "profile_id": "A", "ofm_stage": "stage_a", "strategy_cluster": {"id": "NC9"}}
passed = {"id": "camp_5", "profile_id": "A", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C5"},
          "qualification_read": {"decision": {"value": "PASS", "by": "rule"}}}
lanes = [{"profile_id": "A", "cluster_id": "NC13", "kind": "stage_a", "why": "w"}]


def run(lanes, tests, dry=False):
    out, log = {"created": [], "errors": []}, {"created": []}
    AT._slot_lanes(lanes, list(tests), {"A": {"handle": "@a"}}, out, log, dry)
    return out


o1 = run(lanes, [running])
check("HD1 a second Stage A on one account waits for the test_reels re-pin (plain error, nothing opened)",
      not TRCALLS and not o1["created"] and "re-pin" in (o1["errors"] or [{}])[0].get("error", ""), o1)
TR.SLOT_SEVERAL_STAGE_A = True
o2 = run(lanes, [running])
check("HD2 with the re-pin flag the lane opens through the Stage A starter, cluster from the plan",
      TRCALLS == [("A", "NC13")] and o2["created"] and o2["created"][0].get("test_id") == "camp_new1", (TRCALLS, o2))
o3 = run([{"profile_id": "A", "cluster_id": "NC9", "kind": "stage_a"}], [running])
o3b = run([{"profile_id": "A", "cluster_id": "C5", "kind": "stage_a"}], [passed])
check("HD3 a running cluster is skipped quietly; a decided PASS is refused", not o3["created"] and not o3["errors"] and len(TRCALLS) == 1
      and "already passed" in (o3b["errors"] or [{}])[0].get("error", ""), (o3, o3b))
o4 = run([{"profile_id": "A", "cluster_id": "NC20", "kind": "stage_a"}], [running], dry=True)
check("HD4 dry: listed, nothing opened", o4["created"] and len(TRCALLS) == 1, (o4, TRCALLS))
conf = [{"profile_id": "A", "cluster_id": "C2", "kind": "confirm", "confirm": 9}]
o5 = run(conf, [])
STARTS = []
FN.start_production_from_model = lambda pid, cid, confirm=9, by="": STARTS.append((pid, cid, confirm)) or {"id": "camp_p9", "profile_id": pid}
o6 = run(conf, [])
o7 = run(conf, [{"id": "camp_px", "profile_id": "A", "ofm_stage": "production", "strategy_cluster": {"id": "C2"}}])
check("HD5 confirm: no re-pin = plain error; with it = called once with 9; an existing Production on C2 = skipped",
      "re-pin" in (o5["errors"] or [{}])[0].get("error", "") and STARTS == [("A", "C2", 9)] and o6["created"] and not o7["created"] and not o7["errors"],
      (o5, o6, o7, STARTS))

# ------------------------------------------------------------------ HE look arms
import persona_reads as PR  # noqa: E402
MODELS = {"accounts": {"A": {"model": "M1"}, "B": {"model": "M1"}, "C": {"model": "M1"}},
          "models": {"M1": {"workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {"wardrobe": "w1"}},
                                                              {"n": 2, "half": "reel", "read": True, "fields": {"wardrobe": "w2"}},
                                                              {"n": 3, "half": "reel", "fields": {"wardrobe": "w3"}},
                                                              {"n": 4, "half": "reel", "fields": {"wardrobe": "w4"}}]}}}}


def au(i, pid="A", stage="production"):
    return {"audit_id": f"au{pid}{i}", "profile_id": pid, "stage": stage, "cluster": "C2", "test_id": "T", "ec_id": f"E{i}"}


SP.on = lambda mid, sw=None: mid == "M1"
SP.plan_for = lambda mid, **k: {"arms": ["current", "v3", "v4"]}
got = [PR.arm_for(au(i), models=MODELS) for i in range(6)]
d = json.loads((TMP / "look_stamps.json").read_text())["stamps"]
arms = [("current" if g["arm"] == "current" else f"v{g['version']}") for g in got]
check("HE1a three looks at once balance per account: 2 + 2 + 2", sorted(arms) == ["current", "current", "v3", "v3", "v4", "v4"], arms)
sa = PR.arm_for(au(9, stage="stage_a"), models=MODELS)
again = PR.arm_for(au(0), models=MODELS)
check("HE1b Stage A wears the current look; the same audit gets the same stamp", sa["arm"] == "current" and again == got[0], (sa, again, got[0]))
first_c = PR.arm_for(au(0, pid="C"), models=MODELS)
sa_c = PR.arm_for(au(1, pid="C", stage="stage_a"), models=MODELS)
check("HE1c a Stage A Reel wears the current look even when a new look is due on that account", first_c["arm"] == "current" and sa_c["arm"] == "current",
      (first_c, sa_c))
cur_tv = sorted(s["test_version"] for k, s in d.items() if s["arm"] == "current" and not s["stage_a"] and s["profile_id"] == "A")
check("HE2 each open look keeps its own current-look comparison Reels", cur_tv == [3, 4], cur_tv)
SP.on = lambda mid, sw=None: False
(TMP / "look_stamps.json").unlink()
off = [PR.arm_for(au(i, pid="B"), models=MODELS) for i in range(4)]
check("HE3 switch off: today's one-arm test (new look v4 against the version before it)", sorted({(o["arm"], o["version"]) for o in off}) == [("current", 3), ("new", 4)], off)

# ------------------------------------------------------------------ HF qual_flow hook (switch part)
importlib.reload(SP)
dflt = {"items": ["qb1", "qb2"], "by": "Elle"}
check("HF1 switch off: Elle's default batch unchanged; a master id resolves to nothing",
      SP.qual_batch_for("A", dflt, acct_model={"A": "M1"}, sw={}) is dflt and SP.master_item_live("QM-M1-EC-1-RV1") is None)

print(f"\n{len(fails)} failed" if fails else "\nALL OK")
sys.exit(1 if fails else 0)
