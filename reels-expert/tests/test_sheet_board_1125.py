"""upbank-1125 Phase 6 + 6b: the sheet data Bird's-eye draws (core/model_sheet.py) + the persona version <-> position version link.
 SB1 index (no model asked): every model with her compact road (9 nodes, ONE here from pmf_ladder.flow_state); Elle: no values
 SB2 the sheet lists Stage A tried for her (failed here / held here) with plain state words; another model's fails never show
 SB3 look-store names lose cluster codes and Reel codes ("Gray 84 (C2 De2nBsFDReD)" -> "Gray 84") in wardrobe, pickers, cues
 SB4 a persona version records the position version in force when it was saved (6b item 3)
 SB5 money fit belongs to its position version: a fit read under another position never protects or judges this version
 SB6 the sheet's version rows say which position the version ran under (plain words, no code)
 SB7-SB9 (Owner answer 10): money strip, weeks of sources per main-posting type, the accounts' daily pace; Elle none of them
Usage: python tests/test_sheet_board_1125.py [core_dir]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import model_sheet as SH  # noqa: E402
import market_workshop as MW  # noqa: E402
import persona_reads as PRD  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def steps(**st):
    keys = ["craft", "accounts", "qualify", "stage_a", "production", "position", "money", "keep"]
    return [{"key": k, "state": st.get(k, "todo"), "value": "v-" + k, "sub": ""} for k in keys]


LADS = [{"id": "M1", "name": "Scarlett", "status": "live", "steps": steps(craft="done", accounts="active", stage_a="done", production="active", position="active"),
         "fit": {"started": True, "here": "pos", "gates": [{"key": "cluster", "state": "done"}, {"key": "pos", "state": "here", "value": "1.2%"}]}},
        {"id": "M2", "name": "Vivian", "status": "draft", "steps": steps(craft="active"), "fit": None}]
idx_v = SH.index_pure(LADS, "Vincent")
idx_e = SH.index_pure(LADS, "Elle")
m1 = next(x for x in idx_v["models"] if x["id"] == "M1")
m2 = next(x for x in idx_v["models"] if x["id"] == "M2")
check("SB1 index lists both models with status", [x["id"] for x in idx_v["models"]] == ["M1", "M2"] and m2["status"] == "draft", idx_v)
check("SB1 one here per road, from flow_state", [n["key"] for n in m1["road"] if n["here"]] == ["reel_persona"]
      and [n["key"] for n in m2["road"] if n["here"]] == ["built"], (m1["road"], m2["road"]))
check("SB1 Elle's index carries no values", "value" not in json.dumps(idx_e) and "1.2%" not in json.dumps(idx_e), idx_e)

LOOKS = {"LK-aaaaaa": {"tag": "Gray 84 jersey (C2 De2nBsFDReD)", "img": "/x.jpg", "family": "outfit"},
         "LK-bbbbbb": {"tag": "Cream cami NC14 DfA1x2", "img": "/y.jpg", "family": "outfit"},
         "LK-cccccc": {"tag": "Driveway flag", "img": "/z.jpg", "family": "us_item"}}
M = {"id": "M1", "name": "Scarlett", "status": "live",
     "workshop": {"persona": {"wardrobe": "LK-aaaaaa LK-bbbbbb", "cues": "LK-cccccc"},
                  "persona_versions": [{"n": 1, "half": "first", "changed": [], "fields": {}, "accounts": [], "position_version": "POS-01"},
                                       {"n": 2, "half": "reel", "changed": ["wardrobe"], "fields": {}, "accounts": [], "position_version": "POS-02"}]}}
SQ = {"rows": [{"cluster": "C1", "name": "Everyday help or service", "cells": {"M1": {"state": "failed here"}, "M2": {"state": "not tried"}}},
               {"cluster": "C3", "name": "Ordinary phrase", "cells": {"M1": {"state": "held here"}}},
               {"cluster": "NC9", "name": "Bed goodnight POV", "cells": {"M1": {"state": "not tried"}, "M2": {"state": "failed here"}}},
               {"cluster": "C5", "name": "Direct everyday address", "cells": {"M1": {"state": "main posting"}}}]}
INP = {"model": M, "looks": LOOKS, "refs": [], "squares": SQ, "lineage": [], "my_reels": {}, "accounts": [], "snapshots": {}, "drop": None,
       "ladder": LADS[0], "names": {"C1": "Everyday help or service"}}
v = SH.sheet_pure(INP, "Vincent")
tried = {(t["name"], t["state"]) for t in (v.get("clusters") or {}).get("tried") or []}
check("SB2 Stage A tried: failed here + held here for her only", tried == {("Everyday help or service", "failed"), ("Ordinary phrase", "held")}, tried)
names = [x["name"] for x in v["reel_half"]["wardrobe"]] + [x["name"] for x in v["pickers"]["outfit"]] + [x["name"] for x in v["reel_half"]["cues"]]
check("SB3 look names plain (no cluster or Reel code)", not [n for n in names if re.search(r"\b(NC|C)\d+\b|De2nBsFDReD|DfA1x2|\(\s*\)", n)]
      and "Gray 84 jersey" in names and "Cream cami" in names, names)
check("SB3 a name without a code is kept", "Driveway flag" in names, names)

# SB4: plan_version stamps the position in force
before = {"wardrobe": "LK-aaaaaa"}
after = {"wardrobe": "LK-bbbbbb"}
m_hist = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "changed": [], "fields": before, "accounts": [], "read": None}]}}
e = MW.plan_version(m_hist, before, after, "Vincent", "2026-11-25T10:00:00Z",
                    {"halves_on": True, "ig": ["ig_a"], "accounts": ["ig_a"], "position": "POS-02", "look_arm": True, "override_words": ""})
check("SB4 the version records its position version", (e or {}).get("position_version") == "POS-02", e)
e0 = MW.plan_version(m_hist, before, after, "Vincent", "2026-11-25T10:00:00Z", {"halves_on": True, "ig": ["ig_a"], "accounts": ["ig_a"], "look_arm": True})
check("SB4 no position on record -> None (never invented)", (e0 or {}).get("position_version", "x") is None, e0)

# SB5: money fit per position version
mf = {"pos": "POS-01", "verdict": "pass"}
check("SB5 same position: the fit counts", PRD.money_fit_for({"position_version": "POS-01"}, mf).get("verdict") == "pass")
other = PRD.money_fit_for({"position_version": "POS-02"}, mf)
check("SB5 another position: not this version's fans", other.get("verdict") == "not on record" and "position" in other.get("text", ""), other)
check("SB5 no version position on record: the fit stands as read (old versions)", PRD.money_fit_for({}, mf).get("verdict") == "pass")

# SB6
rows = v["versions"]["reel"]
check("SB6 version row names its position in plain words", rows and rows[0].get("position") == "position version 2", rows)
# SB7-SB9 (Owner answer 10, sheet v7): money strip, weeks of sources per main-posting type, the accounts' daily pace (Vincent only)
INP7 = dict(INP, guard={"protected": False, "net": 1080.0, "path_to_date": 1667, "month_target": 2000, "note": "x"}, month="2026-11",
            supply={"C5": {"weeks_left": 4.6, "low": False}}, pace={"today_left": 2, "line": "32 to go by Dec 22 · on track", "behind": False})
v7 = SH.sheet_pure(INP7, "Vincent")
mo = v7.get("money") or {}
check("SB7 money strip: NET to date, the path to date, month target, next month", mo.get("net") == 1080.0 and mo.get("path_to_date") == 1667
      and mo.get("month_target") == 2000 and mo.get("next_target") == 2000 and mo.get("next_month") == "Dec", mo)   # wrapup-1202 C-MN12: one monthly goal
mp = {c["name"]: c for c in v7["clusters"]["main_posting"]}
check("SB8 a main-posting type carries its weeks of sources", mp.get("Direct everyday address", {}).get("weeks") == 4.6 and mp["Direct everyday address"].get("low") is False, mp)
check("SB9 the accounts' daily pace", (v7.get("pace") or {}).get("today_left") == 2 and "on track" in v7["pace"].get("line", ""), v7.get("pace"))
e7 = SH.sheet_pure(INP7, "Elle")
check("SB7 Elle: no money strip, no pace numbers", "money" not in e7 and "pace" not in e7, sorted(e7))
# SB10 live render finding: the diagnosis verdict text carried "C2, C5" (persona_reads writes codes); the sheet shows names
INP10 = dict(INP, names={"C2": "Familiar stranger or neighbor", "C5": "Direct everyday address"},
             diagnosis={"versions": [1], "grid": {}, "diagnosis": {"verdict": "wait", "why": "not enough proof: C2, C5 under 9 look-held Reels read 72 h+"}})
v10 = SH.sheet_pure(INP10, "Vincent")
w10 = ((v10.get("diagnosis") or {}).get("verdict") or {}).get("why", "")
check("SB10 the diagnosis verdict names Reel types, never codes", "C2" not in w10 and "C5" not in w10 and "Familiar stranger or neighbor" in w10, w10)
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
