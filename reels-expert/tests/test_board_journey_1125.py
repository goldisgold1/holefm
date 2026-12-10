"""upbank-1125 Phase 6 (pos-journey-v1, Owner answer 9 final): the Board's POS decisions section = one compact road per model
(the same road as her sheet in Bird's-eye, one HERE from pmf_ladder.flow_state) with her persona versions as chips; the old
gate strip is gone; the to-do items and decision cards stay. Elle's Accounts step carries the profile tick rows.
 J1 POS step: one journey row per model (live first), 9 nodes, exactly one HERE = flow_state's node; no old "strip"
 J2 the Reel persona node carries V chips (V1 = her first version), the Profile persona node P chips; state passed / failed from the
    read, the newest unread = testing, an older unread = tried
 J3 items and decision cards are still in the POS step (port: nothing dropped)
 J4 Elle's Accounts step carries the profile setup rows (per account ticks) from profile_setup.view
 J5 a draft model's row has no versions and HERE on Built
Usage: python tests/test_board_journey_1125.py [core_dir]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import today_view as TV  # noqa: E402
import pmf_ladder as PL  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def steps(**st):
    keys = ["craft", "accounts", "qualify", "stage_a", "production", "position", "money", "keep"]
    return [{"key": k, "state": st.get(k, "todo"), "value": "v-" + k, "sub": ""} for k in keys]


LADS = [{"id": "M2", "name": "Vivian", "status": "draft", "steps": steps(craft="active"), "fit": None, "next": "Open the studio: Face & body"},
        {"id": "M1", "name": "Scarlett", "status": "live", "steps": steps(craft="done", accounts="active", stage_a="done", production="active", position="active"),
         "fit": {"started": True, "here": "pos", "gates": [{"key": "cluster", "state": "done"}, {"key": "pos", "state": "here", "value": "1.2%"}]}}]
VERS = {"M1": [{"n": 1, "half": "first"}, {"n": 2, "half": "reel", "read": None},
               {"n": 3, "half": "profile", "read": {"verdict": "pass"}}]}
split = {"money": [], "tests": [], "pos": [{"key": "p1", "title": "Pick her wardrobe", "options": []}], "rules": []}
steps_v = TV.vincent_v4(split, {"calls": [], "models": []}, {"rows": [], "off": 0}, LADS, {"wardrobe": ""}, versions=VERS)
pos = next(s for s in steps_v if s["key"] == "pos")
j = pos.get("journey") or []
check("J1 one journey row per model, live first", [r["id"] for r in j] == ["M1", "M2"], [r.get("id") for r in j])
check("J1 the old gate strip is gone", "strip" not in pos, list(pos))
for r in j:
    hs = [n["key"] for n in r["nodes"] if n.get("here")]
    lad = next(x for x in LADS if x["id"] == r["id"])
    check(f"J1 {r['id']}: 9 nodes, one HERE = flow_state", len(r["nodes"]) == 9 and hs == [PL.flow_state(lad["steps"], lad["fit"])["node"]], hs)
m1 = j[0]
rp = next(n for n in m1["nodes"] if n["key"] == "reel_persona")
pp = next(n for n in m1["nodes"] if n["key"] == "profile_persona")
check("J2 V chips on the Reel persona node", [(c["label"], c["state"]) for c in rp.get("chips") or []] == [("V1", "tried"), ("V2", "testing")], rp.get("chips"))
check("J2 P chips on the Profile persona node", [(c["label"], c["state"]) for c in pp.get("chips") or []] == [("P1", "tried"), ("P2", "passed")], pp.get("chips"))
check("J3 items + decision cards kept", pos.get("dcards") == split["pos"] and "items" in pos, list(pos))
m2 = j[1]
check("J5 draft: no chips, HERE on Built", not any(n.get("chips") for n in m2["nodes"]) and [n["key"] for n in m2["nodes"] if n.get("here")] == ["built"], m2)

PSV = {"ok": True, "model": "M1", "accounts": [{"id": "ig_a", "handle": "a"}], "rows": [{"key": "bio", "label": "Bio", "text": "x", "cells": {"ig_a": {"state": "done"}}}],
       "done": 1, "total": 1}
st_e = TV.elle_v4([], [], {"red": 0, "to_tick": 0, "routes": [], "fb": []}, {}, {"qualified": 2, "target": 7}, PSV, {"ready": 0, "ready_need": 2, "clusters": []})
acc = next(s for s in st_e if s["key"] == "accounts")
check("J4 Elle's Accounts step carries the profile tick rows", (acc.get("psetup") or {}).get("rows") == PSV["rows"], acc.get("psetup"))
PSE = {"ok": True, "model": "M1", "accounts": [{"id": "ig_a", "handle": "a"}], "rows": [], "done": 0, "total": 0, "empty": "Nothing to set up yet"}
st_e2 = TV.elle_v4([], [], {"red": 0, "to_tick": 0, "routes": [], "fb": []}, {}, {"qualified": 2, "target": 7}, PSE, {"ready": 0, "ready_need": 2, "clusters": []})
acc2 = next(s for s in st_e2 if s["key"] == "accounts")
check("J4b no profile text yet: the card still shows (it says what she waits for)", (acc2.get("psetup") or {}).get("empty") == "Nothing to set up yet", acc2.get("psetup"))
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
