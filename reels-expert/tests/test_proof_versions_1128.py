"""ap1128 Task 6.4: results change the next picks.
  - our_proof records proof on look, persona and desire, per model, using the versions stamped in test_meta (call-only)
  - a test stamped for another model never counts for this one; a test with no versions is counted as unstamped (not guessed)
  - every cluster should carry a desire: the gap is counted per model (for the doctor / Strategist), never filled in
  - conquest: a pass or a fail moves that model's ranking (verdict_for / rank_for); the global verdict and order never change
  - market_scores: groups carry our proof by default (our_proof.group_proof) and a per-model ranking
  - fix1201 (owner Dec 1): a cell takes proof only from tests stamped with that cell; unstamped results count nowhere (cells, reel
    groups, the market scores' ranking); tests/test_cell_proof_stamped_1201.py
Usage: python tests/test_proof_versions_1128.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="pv-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import our_proof as OP  # noqa: E402
import conquest as CQ  # noqa: E402
import market_scores as SC  # noqa: E402

for mod, fn in ((OP, "group_proof"), (OP, "META_HOOK"), (OP, "MODELS_HOOK"), (CQ, "_verdict_for")):
    check(f"V0 {mod.__name__}.{fn} exists", hasattr(mod, fn))
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)

(TMP / "desire_map.json").write_text(json.dumps({"desires": [
    {"key": "warm", "name": "Girlfriend warmth", "members": ["r1", "r2"]},
    {"key": "tease", "name": "Playful tease", "members": ["r4", "r5"]}]}))
(TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": {
    "MR1": {"level": "fine", "status": "live", "members": ["r1", "r2"]},
    "MR2": {"level": "fine", "status": "live", "members": ["r4", "r9"]}}}}))
CL = {"r1": "C2", "r2": "C2", "r4": "C5", "r5": "C5", "r9": "C7"}
OP.CLUSTER_HOOK = lambda code: CL.get(code)
OP.BANK_HOOK = lambda: {"models": [{"id": "M1", "name": "Scarlett"}, {"id": "M2", "name": "Vivian"}], "rows": [
    {"cluster": "C2", "name": "Familiar stranger", "cells": {"M1": {"state": "main posting", "tests": [{"test": "t1", "result": "pass"}]}}},
    {"cluster": "C5", "name": "Direct address", "cells": {"M1": {"state": "failed here", "tests": [{"test": "t2", "result": "fail"}]},
                                                          "M2": {"state": "not tried", "tests": []}}},
    {"cluster": "C7", "name": "Help", "cells": {"M1": {"state": "held here", "tests": [{"test": "t3", "result": "fail"}, {"test": "t4", "result": "fail"}]}}}]}
META = {"t1": {"model": "M1", "look_version": "ML3", "persona_version": 2},
        "t2": {"model": "M1", "look_version": None, "persona_version": 3},
        "t3": {"model": "M2", "look_version": "ML9", "persona_version": 1},   # stamped for Vivian: never Scarlett's
        "t4": {"model": None}}
OP.META_HOOK = lambda tid: META.get(tid) or {"model": None}
OP.MODELS_HOOK = lambda: {"M1": {"workshop": {"persona_versions": [{"n": 2, "look_pick": {"group": "ML3"}},
                                                                    {"n": 3, "look_pick": {"group": "ML12"}}]}}}
OP.NOW_HOOK = lambda: "2026-11-28T12:00:00Z"
out = OP.build()
m1 = out["models"]["M1"]
check("V1 persona proof per version for that model", m1["personas"] == {"2": {"tested": 1, "passed": 1, "failed": 0},
                                                                         "3": {"tested": 1, "passed": 0, "failed": 1}}, m1.get("personas"))
check("V2 look proof per look group (stamped look version, or the persona version's look pick)",
      m1["looks"] == {"ML3": {"tested": 1, "passed": 1, "failed": 0}, "ML12": {"tested": 1, "passed": 0, "failed": 1}}, m1.get("looks"))
check("V3 a test stamped for another model never counts here; one with no versions is 'unstamped'",
      "ML9" not in m1["looks"] and "1" not in m1["personas"] and m1["unstamped"] == 1 and m1["other_model"] == 1, m1)
check("V4 desire proof unchanged (per cluster's desire)", m1["desires"] == {"warm": {"tested": 1, "passed": 1, "failed": 0},
                                                                             "tease": {"tested": 1, "passed": 0, "failed": 1}}, m1["desires"])
gap = m1["desire_gap"]
check("V5 clusters with no desire are counted (never filled in): 1 of 3, tested ones named",
      gap["clusters"] == 3 and gap["no_desire"] == 1 and gap["ids"] == ["C7"] and gap["tested_no_desire"] == ["C7"], gap)
check("V6 reel-group proof for the market scores (per model)", m1["reel_groups"]["MR1"]["passed"] == 1 and m1["reel_groups"]["MR2"]["failed"] >= 1, m1.get("reel_groups"))
cell = OP.cell_proof(("ML1", "MC1", "tease"))
check("V7 fix1201: a desire-only (unstamped) result gives a cell no proof", cell is None, cell)
cell = OP.cell_proof(("ML12", "MC1", "nobody"))
check("V8 fix1201: a look-only stamp (no persona group, no vertical) gives a cell no proof", cell is None, cell)
check("V9 group_proof (fix1201): stamped look proof per model; a reel group takes none from unstamped cluster results",
      OP.group_proof("ML3") == {"Scarlett": {"tested": 1, "passed": 1, "failed": 0}} and OP.group_proof("MR1") is None
      and OP.group_proof("MRX") is None, OP.group_proof("MR1"))
check("V10 Vivian has none of Scarlett's results", out["models"]["M2"]["looks"] == {} and out["models"]["M2"]["personas"] == {}, out["models"]["M2"])

# conquest: a pass or fail moves that model's ranking, never the global verdict
check("V11 verdict_for: her fail -> avoid for her; her pass -> attack for her; no proof -> the global verdict",
      CQ._verdict_for("attack", {"Scarlett": {"tested": 1, "passed": 0, "failed": 1}}) == {"Scarlett": "avoid"}
      and CQ._verdict_for("watch", {"Scarlett": {"look": {"tested": 1, "passed": 1, "failed": 0}}}) == {"Scarlett": "attack"}
      and CQ._verdict_for("watch", None) == {}, CQ._verdict_for("attack", {"Scarlett": {"tested": 1, "passed": 0, "failed": 1}}))
space = {"reel": {"groups": {"MRF1": {"level": "family", "status": "live", "members": ["a1", "a2", "b1"], "name": "car"},
                             "MRF2": {"level": "family", "status": "live", "members": ["d1", "e1"], "name": "gym"}}},
         "creator": {"groups": {"MC1": {"level": "fine", "status": "live", "members": ["ann", "bea"]},
                                "MC2": {"level": "fine", "status": "live", "members": ["dee", "eve"]}}},
         "look": {"groups": {"ML1": {"level": "fine", "status": "live", "members": ["ann", "bea"]},
                             "ML2": {"level": "fine", "status": "live", "members": ["dee", "eve"]}}}}
(TMP / "market_space.json").write_text(json.dumps(space))
(TMP / "market_scores.json").write_text(json.dumps({"reel": {"MRF1": {"demand": 900000, "outlier_rate": 0.5, "trend": "rising"},
                                                             "MRF2": {"demand": 50000, "outlier_rate": 0.1, "trend": "rising"}}}))
(TMP / "desire_map.json").write_text("{}")
REELS = {"a1": "ann", "a2": "ann", "b1": "bea", "d1": "dee", "e1": "eve"}
CQ.REELS_HOOK = lambda: {c: {"creator": h, "views": 1000} for c, h in REELS.items()}
CQ.CREATORS_HOOK = lambda: ["ann", "bea", "dee", "eve"]
CQ.CAPACITY_HOOK = lambda: {}
CQ.TARGETS_HOOK = lambda: {}
CQ.NOW_HOOK = lambda: "2026-11-28T12:00:00Z"
CQ.OUR_PROOF_HOOK = lambda c: {"Scarlett": {"tested": 1, "passed": 0, "failed": 1}} if c[0] == "ML1" else None
base = CQ.build()
glob = [(c["look"], c["verdict"]) for c in base["cells"]]
first = base["cells"][0]
check("V12 the global verdict and order do not move on one model's result", first["look"] == "ML1" and first["verdict"] == "attack", glob)
check("V13 Scarlett's own ranking puts the cell she failed last", base["rank_for"]["Scarlett"][-1]["look"] == "ML1"
      and first["verdict_for"] == {"Scarlett": "avoid"}, base.get("rank_for"))

# market_scores: default proof from our_proof.json + per-model ranking
SC.OUR_PROOF_HOOK = None
(TMP / "our_proof.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett", "desires": {}, "looks": {},
                                                                  "reel_groups": {"MRF2": {"tested": 1, "passed": 1, "failed": 0},
                                                                                  "MRF1": {"tested": 1, "passed": 0, "failed": 1}}}}}))
SC.REELS_HOOK = lambda: {c: {"creator": h, "views": 1000, "x": 1.0, "posted_at": "2026-11-20T00:00:00Z"} for c, h in REELS.items()}
SC.CREATORS_HOOK = lambda: ["ann", "bea", "dee", "eve"]
SC.NOW_HOOK = lambda: "2026-11-28T12:00:00Z"
s = SC.build()
check("V14 fix1201: market scores take no proof from unstamped reel-group results in our_proof.json", s["reel"]["MRF2"]["our_proof"] is None,
      s["reel"]["MRF2"])
check("V15 fix1201: no per-model ranking from unstamped results", "Scarlett" not in s["rank_for"], s.get("rank_for"))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
