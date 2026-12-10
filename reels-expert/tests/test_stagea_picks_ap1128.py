"""ap1128 G1, Phase 6 Tasks 6.1 + 6.2 (plan docs/superpowers/plans/2026-11-28-autopilot-wiring.md): the sourcing machine's Stage A
picks become real clusters, per model, and enter the real picker.
 P1  the pick switches exist, all off with nothing set; the dead market_space gate is gone
 P2  a pick asks the sourcing scope: switch off = off; on + scope auto = act; on + shadow/manual (or unknown model) = record
 P3  set_switch writes atomically, keeps the other keys, and twice is one change
 P4  the volume gate numbers come from the rule table (cluster_bank.gate_cfg), not the module
 P5  candidates per model: gate passers only; never a duplicate of a bank cluster (home group, or decided same_as); never a born
     cluster that failed for her (per model once R-CLUSTER-PER-MODEL is live, any model before) or that she holds; her look
     neighbourhood orders the list
 P6  births: act = handed to the birth bar (fix1201: her line is written by the label step after its answer,
     tests/test_map_birth_outcome_1201.py); record = one shadow line (twice = one line), never born; dry = nothing written
 P7  label_clusters: a map group goes through the existing birth bar and duplicate checks (dry run never creates)
 P8  next_test.rank_clusters calls the hook: a cluster failed for her model is never re-offered; a machine-born one is marked
 P9  D5: a Stage A USR miss = swap the cluster, only while R-STAGEA-SWAP is live; the repair path stays until then
Usage: python tests/test_stagea_picks_ap1128.py"""
import json, os, sys, tempfile, types
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="g1-"))
for k in ("UPBANK_STATE_DIR", "LABEL_CLUSTERS_STATE_DIR", "MARKET_SPACE_STATE_DIR", "AUTOPILOT_SHADOW_STATE_DIR", "AUTOPILOT_SCOPE_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "core")
sys.path[:0] = [os.path.join(HERE, ".."), CORE]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import upstream_switches as US  # noqa: E402
RULES = TMP / "rules_of_record.json"
US.RULES = RULES


def rules(rows):
    RULES.write_text(json.dumps({"rules": rows}))
    US.forget()


def sw(d):
    (TMP / "upstream.json").write_text(json.dumps({"switches": d, "settings": {"keep": 1}}))
    US.forget()


rules([])
sw({})
PICKS = ("picks_stage_a", "picks_look", "picks_profile", "picks_model")
check("P1 the four pick switches exist", all(p in US.GATES for p in PICKS), sorted(US.GATES))
check("P1 all off with nothing set", not any(US.on(p) for p in PICKS))
check("P1 the dead market_space gate is gone", "market_space" not in US.GATES)

MODE = {"M1": "auto", "M2": "shadow"}
US.SCOPE_HOOK = lambda m, s: MODE.get(m, "manual") if s == "sourcing" else "manual"
check("P2 switch off -> off", US.pick_mode("picks_stage_a", "M1") == "off")
sw({"picks_stage_a": True})
check("P2 on + scope auto -> act", US.pick_mode("picks_stage_a", "M1") == "act")
check("P2 on + scope shadow -> record", US.pick_mode("picks_stage_a", "M2") == "record")
check("P2 on + unknown model -> record (manual)", US.pick_mode("picks_stage_a", "M9") == "record")
check("P2 another pick's switch stays off", US.pick_mode("picks_look", "M1") == "off")
US.SCOPE_HOOK = lambda m, s: 1 / 0
check("P2 a scope that cannot be read = record, never act", US.pick_mode("picks_stage_a", "M1") == "record")
US.SCOPE_HOOK = lambda m, s: MODE.get(m, "manual") if s == "sourcing" else "manual"

sw({})
r1 = US.set_switch("picks_look", True, by="test", why="t")
d = json.loads((TMP / "upstream.json").read_text())
check("P3 set_switch turns it on and keeps the other keys", US.on("picks_look") and d.get("settings") == {"keep": 1}, d)
r2 = US.set_switch("picks_look", True, by="test", why="t")
d2 = json.loads((TMP / "upstream.json").read_text())
check("P3 twice = one change", r1.get("changed") is True and r2.get("changed") is False and len(d2.get("switch_log") or []) == 1, (r1, r2, d2))
try:
    US.set_switch("not_a_gate", True, by="test", why="t")
    check("P3 an unknown switch name is refused", False)
except ValueError:
    check("P3 an unknown switch name is refused", True)
sw({})

import market_space_report as R  # noqa: E402
cands = [{"group": "G12", "size": 12, "creators": 4, "outlier_rate": 0.3, "covered": 0.0}]
scores = {"G12": {"weekly_supply": 3, "trend": "steady"}}
got = R.gate_rank(cands, scores, watched=200, cfg={"usable": 10, "new_per_week": 2, "weeks": 4, "creators": 3})
check("P4 the gate follows the numbers it is given (rule table)", got[0]["gate"] is True and got[0]["why"] == "passes the volume gate", got)
got = R.gate_rank(cands, scores, watched=200)
check("P4 default numbers come from cluster_bank.gate_cfg (18 / 4 / 5 today)", got[0]["gate"] is False and "18+" in got[0]["why"], got)
import cluster_bank as CB  # noqa: E402
_gc = CB.gate_cfg
CB.gate_cfg = lambda: {"usable": 12, "new_per_week": 3, "weeks": 4, "creators": 4}
got = R.gate_rank(cands, scores, watched=200)
check("P4 a live rule value moves the gate (no number in market_space_report)", got[0]["gate"] is True, got)
CB.gate_cfg = _gc

import sheet_picks as SP  # noqa: E402
SP.CANDS_HOOK = lambda: [
    {"group": "MA", "name": "restaurant banter", "gate": True, "score": 0.30, "home_of": []},
    {"group": "MB", "name": "girlfriend pov", "gate": True, "score": 0.40, "home_of": ["C2", "C5"]},
    {"group": "MC", "name": "direct address", "gate": True, "score": 0.20, "home_of": []},
    {"group": "MD", "name": "outfit reveal", "gate": False, "score": 0.50, "home_of": []},
    {"group": "ME", "name": "gym tease", "gate": True, "score": 0.25, "home_of": []},
    {"group": "MF", "name": "car talk", "gate": True, "score": 0.10, "home_of": []}]
MEM = {"MA": ["a1", "a2", "a3"], "MB": ["b1"], "MC": ["c1", "c2"], "ME": ["e1"], "MF": ["f1"]}
CRE = {"a1": "zed", "a2": "yan", "a3": "xia", "c1": "ann", "c2": "bea", "e1": "ann", "f1": "ann"}
SP.MEMBERS_HOOK = lambda g: MEM.get(g, [])
SP.CREATOR_HOOK = lambda code: CRE.get(code)
SP.LOOKS_HOOK = lambda: [{"id": "ML1", "look": "x", "build": "slim", "members": ["ann", "bea"]},
                         {"id": "ML2", "look": "y", "build": "slim", "members": ["cat"]},
                         {"id": "ML3", "look": "z", "build": "curvy", "members": ["zed"]}]
SP.HER_HOOK = lambda mid, looks: looks[0] if mid == "M1" else None
SP.MODELS_HOOK = lambda: [{"id": "M1", "name": "Scarlett", "status": "live"}, {"id": "M2", "name": "Vivian", "status": "live"},
                          {"id": "M3", "name": "Draft", "status": "draft"}]
DECIDED = {"map:MC": {"result": "created", "id": "NC30"}, "map:ME": {"result": "created", "id": "NC31"},
           "map:MF": {"result": "same_as", "id": "C9"}}
SP.DECIDED_HOOK = lambda: DECIDED
FAILED = {"M1": {"NC31"}, "M2": set()}
SP.FAILED_HOOK = lambda mid, global_=False: set().union(*FAILED.values()) if global_ else FAILED.get(mid, set())
SP.HELD_HOOK = lambda mid: set()
SP.LABELS_HOOK = lambda: {}
CB_per = CB.per_model_on
CB.per_model_on = lambda: True
c1 = SP.stage_a_candidates("M1")
ids = [c["group"] for c in c1]
check("P5 gate passers only", "MD" not in ids, ids)
check("P5 never a duplicate of a bank cluster (home group, or decided same_as)", "MB" not in ids and "MF" not in ids, ids)
check("P5 never a born cluster that failed for her", "ME" not in ids, ids)
check("P5 her look neighbourhood orders the list (MC: her look group, before the higher-scored MA)", ids == ["MC", "MA"], c1)
check("P5 a born candidate says which cluster it is", next((c for c in c1 if c["group"] == "MC"), {}).get("born") == "NC30", c1)
c2 = [c["group"] for c in SP.stage_a_candidates("M2")]
check("P5 a fail is per model: M2 still gets the cluster M1 failed (rule live)", "ME" in c2, c2)
CB.per_model_on = lambda: False
c2 = [c["group"] for c in SP.stage_a_candidates("M2")]
check("P5 before R-CLUSTER-PER-MODEL is live a fail counts for every model", "ME" not in c2, c2)
CB.per_model_on = lambda: True
SP.HELD_HOOK = lambda mid: {"NC30"} if mid == "M1" else set()
check("P5 a cluster held for her is not offered to her", "MC" not in [c["group"] for c in SP.stage_a_candidates("M1")])
SP.HELD_HOOK = lambda mid: set()
C5FIT = [{"id": "C5", "fit": 70, "matched": ["situation", "central_action"]}]
MEM["MA"] = [f"a{i}" for i in range(1, 12)]
SP.LABELS_HOOK = lambda: {f"a{i}": {"v": 3, "cluster_guess": "C5", "cluster_fits": C5FIT} for i in range(1, 7)}
check("P5 a group whose labelled Reels mostly fit a bank cluster is that cluster, not a pick", "MA" not in [c["group"] for c in SP.stage_a_candidates("M1")])
SP.LABELS_HOOK = lambda: {}
MEM["MA"] = ["a1", "a2", "a3"]

sw({})
b = SP.stage_a_births(dry=False)
check("P6 switch off: nothing to birth, nothing recorded", b["birth"] == [] and not (TMP / "autopilot_shadow.jsonl").exists(), b)
sw({"picks_stage_a": True})
b = SP.stage_a_births(dry=True)
check("P6 dry: lists what it would do (an already-born cluster is not born again), writes nothing",
      [x["group"] for x in b["birth"]] == ["MA"] and not (TMP / "autopilot_shadow.jsonl").exists(), b)
b = SP.stage_a_births(dry=False)
check("P6 act (M1 auto): her unborn candidates go to the birth bar", [x["group"] for x in b["birth"]] == ["MA"] and b["birth"][0]["models"] == ["M1"], b)
lines = [json.loads(x) for x in (TMP / "autopilot_shadow.jsonl").read_text().splitlines()] if (TMP / "autopilot_shadow.jsonl").exists() else []
by = {x["model"]: x for x in lines}
check("P6 record (M2 shadow): her line says not acted, nothing is born for her; M1 (act) has no line before the label step answers"
      " (fix1201)", len(lines) == 1 and by["M2"]["did"].startswith("not acted") and "M1" not in by
      and all("M2" not in x["models"] for x in b["birth"]), lines)
SP.stage_a_births(dry=False)
check("P6 twice = one shadow line per model a day", len((TMP / "autopilot_shadow.jsonl").read_text().splitlines()) == 1)
check("P6 a draft model is never picked for", all("M3" not in x["models"] for x in b["birth"]), b)

import label_clusters as LC  # noqa: E402
rules([{"id": "R-CLUSTER-BIRTH", "value": {"min_reels": 5, "min_creators": 3}}])
sw({"cluster_birth": True})
labs = {f"r{i}": {"v": 3, "cluster_guess": "new", "cluster_fits": [],
                  "new_pattern": {"key": "server_tease", "name": "Server tease", "situation": "a waitress at a table",
                                  "central_action": "she teases the seated man"}} for i in range(6)}
cre = {f"r{i}": h for i, h in enumerate(["a", "b", "c", "a", "b", "c"])}
g = LC.map_group("MA", "restaurant banter", list(labs), labs, cre.get)
check("P7 a map group becomes one birth group keyed by its map id", g["key"] == "map:MA" and len(g["codes"]) == 6 and g["handles"] == ["a", "b", "c"], g)
known = [{"id": "C2", "dna": {"situation": "girlfriend on the couch", "central_action": "she asks him a question"}}]
out = LC.run(dry=True, labels=labs, reels={}, known=known, map_groups=[g])
check("P7 a ready map group goes to the duplicate checks (dry: would check, nothing created)",
      out["created"] and out["created"][0].get("would_check") and out["created"][0]["key"] == "map:MA" and not LC.load()["decided"], out)
small = LC.map_group("MS", "tiny", ["r0", "r1", "r2"], labs, cre.get)
out = LC.run(dry=True, labels=labs, reels={}, known=known, map_groups=[small])
check("P7 the existing birth bar holds a small map group (5 Reels, 3 creators)", any(w["key"] == "map:MS" for w in out["waiting"]) and not out["created"], out)
dupknown = [{"id": "NC23", "dna": {"situation": "a waitress at a table", "central_action": "she teases the seated man"}}]
out = LC.run(dry=True, labels=labs, reels={}, known=dupknown, map_groups=[g])
check("P7 a map group with a bank cluster's DNA is that cluster, never a new one", out["same_as"] and out["same_as"][0]["id"] == "NC23" and not out["created"], out)

big = {f"u{i}": "" for i in range(40)}
bcre = {f"u{i}": "abcdef"[i % 6] for i in range(40)}
blabs = {f"u{i}": {"v": 3, "cluster_guess": "C5", "cluster_fits": C5FIT} for i in range(4)}
gb = LC.map_group("MB2", "pov lifestyle", list(big), blabs, bcre.get)
out = LC.run(dry=True, labels=blabs, reels={}, known=known, map_groups=[gb])
check("P7 a big map group with fewer labelled Reels than the bar waits for labels (never born on thin evidence)",
      any(w["key"] == "map:MB2" and "labelled" in w.get("why", "") for w in out["waiting"]) and not out["created"], out)
blabs = {f"u{i}": {"v": 3, "cluster_guess": "C5", "cluster_fits": C5FIT} for i in range(6)}
blabs.update({f"u{i}": {"v": 3, "cluster_guess": "new", "cluster_fits": []} for i in range(6, 9)})
out = LC.run(dry=True, labels=blabs, reels={}, known=known, map_groups=[LC.map_group("MB2", "pov lifestyle", list(big), blabs, bcre.get)])
check("P7 6 of its 9 labelled Reels fit C5 -> it is C5, though 31 Reels are unlabelled", out["same_as"] and out["same_as"][0]["id"] == "C5"
      and out["same_as"][0]["by"] == "map_dup" and not out["created"], out)

ci = types.ModuleType("cluster_intelligence")
ci.dataset = lambda: {"clusters": [{"id": "NC30", "label": "a", "evidence_level": "UNPROVEN"}, {"id": "NC31", "label": "b", "evidence_level": "UNPROVEN"},
                                   {"id": "C8", "label": "c", "evidence_level": "PROMISING"}]}
sys.modules["cluster_intelligence"] = ci
for name in ("market_desire", "market_trends", "job_exclusions"):
    m = types.ModuleType(name)
    m.annotate = m.annotate_heat = lambda out: None
    m.clusters = lambda: set()
    sys.modules[name] = m
import next_test as NT  # noqa: E402
NT.HOLD_FILE = TMP / "no_hold.json"
CB.model_of_account = lambda pid, accounts=None: "M1"
CB.bank_on = lambda: False
sw({"picks_stage_a": True})
got = [x["cluster_id"] for x in NT.rank_clusters("acct", [], limit=5)]
check("P8 the hook in rank_clusters: a cluster failed for her model is never re-offered", "NC31" not in got and "NC30" in got, got)
mp = next((x for x in NT.rank_clusters("acct", [], limit=5) if x["cluster_id"] == "NC30"), {})
check("P8 a machine-born cluster enters ranking and says where it came from", (mp.get("machine_pick") or {}).get("group") == "MC", mp)
sw({})
got = [x["cluster_id"] for x in NT.rank_clusters("acct", [], limit=5)]
check("P8 switch off: ranking exactly as before (the hook does nothing)", "NC31" in got, got)

CLUSTERS = {"clusters": [{"id": "C2", "label": "B", "evidence_level": "TESTING"}, {"id": "C8", "label": "c", "evidence_level": "PROMISING"}]}
t = {"id": "camp_9", "profile_id": "acct", "ofm_stage": "stage_a", "strategy_cluster": {"id": "C2"},
     "test_design": {"passing_rvs_per_strong_ec": 1}, "variables": [{"name": "caption_presentation", "role": "changed"}],
     "ofm_metrics": {"attention_baseline": {"views_median": 100}},
     "qualification_read": {"rows": [{"ec_id": "EC1", "views": 200, "skip_pct": 30}, {"ec_id": "EC2", "views": 200, "skip_pct": 30}]}}
NT.us_package_suggestion = lambda c: {"source": "library", "change": NT.US_PACKAGE_FIELDS}
NT._cfg = lambda k, d: d   # defaults, never the live owner settings (as tests/test_next_test.py)
import cluster_choice as CC  # noqa: E402
CC.check = CC.usr_check = lambda *a, **k: {"applies": True, "confirmed": True}
v = {"gate_status": "BELOW_TARGET", "next_action": "RUN_USR_REPAIR", "first_failed_kpi": "USR"}


def guide():
    return [s["code"] for s in NT.guide_test(t, [t], verdict=v, gate1={"accounts": [], "tests": []}, lessons=set(), observed_ecs=set(),
                                             clusters=CLUSTERS, feeds={"acct": {"updated_at": "2026-10-19T10:00:00", "reels": []}})["steps"]]


rules([])
sw({})
check("P9 rule not live: the Stage A repair path is unchanged", guide()[0] == "USR_REPAIR", guide())
rules([{"id": "R-STAGEA-SWAP", "value": {"swap_on_fail": True}}])
check("P9 R-STAGEA-SWAP live: a Stage A USR miss = swap the cluster, no repair", guide()[0] == "PARK_AND_NEXT_CLUSTER" and "USR_REPAIR" not in guide(), guide())
sw({"stagea_swap": False})
check("P9 an explicit switch false holds it even with the rule live", guide()[0] == "USR_REPAIR", guide())
CB.per_model_on = CB_per
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
