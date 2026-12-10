"""upbank-1125 (owner extra): the model sheet's DATA (one read API next to /api/bank/v1; the page is Phase 6).
 S1 per model: Reel-half assets (face refs, wardrobe / hair / cue looks with picture URLs), versions per half with state + reads,
    clusters (first test now / main posting) with poster pictures per Reel, the profile-half snapshot per account, gauges, drop status
 S2 no codes in any shown string (cluster ids, positions, test ids, look ids live only under "key")
 S3 Elle: assets, clusters and profile snapshot only: no versions, reads, gauges, drop or positioning words
 S4 posters: a Reel tied to the cluster (lineage) on her account carries its picture; another model's Reel never shows
 S5 the profile snapshot pictures point at the sheet's picture route (confined to the store)
 S6 bots / no login -> 403; an unknown model -> 404
 S7 gauges show the newest read of each half (verdict or "not enough data") with line + sample
Usage: python tests/test_model_sheet_1125.py [core_dir]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import model_sheet as SH  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


M = {"id": "M1", "name": "Scarlett", "status": "live",
     "workshop": {"persona": {"wardrobe": "LK-aaaaaa LK-bbbbbb", "hair_ref": "LK-cccccc", "cues": "LK-dddddd", "bio": "nurse"},
                  "persona_versions": [
                      {"n": 1, "half": "first", "changed": [], "fields": {}, "accounts": [{"profile_id": "ig_a", "from_day": "2026-11-01"}]},
                      {"n": 2, "half": "reel", "changed": ["wardrobe"], "fields": {"wardrobe": "LK-aaaaaa"}, "accounts": [{"profile_id": "ig_a", "from_day": "2026-11-10"}],
                       "progress": {"judge": "profile visits per reach", "value": 0.012, "n": 1800, "need": 3000, "line": 0.025, "verdict": None,
                                    "note": "not enough data: reach 1,800 of 3,000"}},
                      {"n": 3, "half": "profile", "changed": ["bio"], "fields": {"bio": "nurse"}, "accounts": [{"profile_id": "ig_b", "from_day": None}],
                       "read": {"judge": "link taps per profile visit", "value": 0.33, "n": 210, "need": 200, "line": 0.3, "verdict": "pass", "note": ""}}]}}
LOOKS = {"LK-aaaaaa": {"tag": "white tank", "description": "white tank top", "img": "/api/brand-store/v1/image?id=LK-aaaaaa", "family": "outfit"},
         "LK-bbbbbb": {"tag": "grey hoodie", "description": "", "img": None, "family": "outfit"},
         "LK-cccccc": {"tag": "high pony", "description": "", "img": "/api/brand-store/v1/image?id=LK-cccccc", "family": "hair"},
         "LK-dddddd": {"tag": "stanley cup", "description": "", "img": "/api/brand-store/v1/image?id=LK-dddddd", "family": "us_item"}}
SQ = {"rows": [{"cluster": "C5", "name": "Talking head confession", "cells": {"M1": {"state": "main posting"}, "M2": {"state": "not tried"}}},
               {"cluster": "C2", "name": "Near-stranger", "cells": {"M1": {"state": "main posting"}}},
               {"cluster": "NC13", "name": "Gym mirror check", "cells": {"M1": {"state": "first test running"}}},
               {"cluster": "NC14", "name": "Car pov", "cells": {"M1": {"state": "next first test"}}},
               {"cluster": "C3", "name": "Old one", "cells": {"M1": {"state": "failed here"}}}]}
LIN = [{"profile_id": "ig_a", "reel_url": "https://www.instagram.com/reel/DfA1/", "strategy_cluster_id": "C5", "published_at": "2026-11-12T00:00:00Z", "test_id": "camp_0001"},
       {"profile_id": "ig_v", "reel_url": "https://www.instagram.com/reel/DfV9/", "strategy_cluster_id": "C5", "published_at": "2026-11-12T00:00:00Z"}]
MY = {"ig_a": [{"url": "https://www.instagram.com/reel/DfA1/", "thumbnail_url": "https://cdn/DfA1.jpg", "published_at": "2026-11-12T00:00:00Z"}],
      "ig_v": [{"url": "https://www.instagram.com/reel/DfV9/", "thumbnail_url": "https://cdn/DfV9.jpg"}]}
SNAP = {"scarlett.rose.i": {"day": "2026-11-25", "bio": "nurse", "link": "https://bridge.example/s", "avatar": {"file": "scarlett.rose.i/2026-11-25/avatar.jpg"},
                            "grid": [{"code": "P1", "type": "photo", "pinned": True, "file": "scarlett.rose.i/2026-11-25/grid-00-P1.jpg"}],
                            "highlights": [{"title": "Gym", "file": "scarlett.rose.i/2026-11-25/hl-00.jpg"}], "has_story": False}}
INP = {"model": M, "looks": LOOKS, "refs": ["identity", "face_close"], "squares": SQ, "lineage": LIN, "my_reels": MY,
       "accounts": [{"profile_id": "ig_a", "handle": "scarlett.rose.i"}, {"profile_id": "ig_b", "handle": "scarlett_2_rosie"}],
       "snapshots": SNAP, "drop": {"drop": False, "why": "", "n": 3}}
v = SH.sheet_pure(INP, "Vincent")
check("S1 Reel-half face refs", [r["img"] for r in v["reel_half"]["face_refs"]] == ["/api/models/v1/pic?model=M1&kind=identity",
                                                                                   "/api/models/v1/pic?model=M1&kind=face_close"], v["reel_half"]["face_refs"])
check("S1b wardrobe / hair / cues with names + pictures", [w["name"] for w in v["reel_half"]["wardrobe"]] == ["white tank", "grey hoodie"]
      and v["reel_half"]["hair"][0]["img"].endswith("LK-cccccc") and v["reel_half"]["cues"][0]["name"] == "stanley cup", v["reel_half"])
check("S1c versions per half with state", [x["n"] for x in v["versions"]["reel"]] == [2] and [x["n"] for x in v["versions"]["profile"]] == [3]
      and v["versions"]["profile"][0]["state"] == "read", v["versions"])
check("S1d clusters: Stage A now + main posting", [c["name"] for c in v["clusters"]["main_posting"]] == ["Talking head confession", "Near-stranger"]
      and [c["name"] for c in v["clusters"]["stage_a_now"]] == ["Gym mirror check", "Car pov"]
      and [c["state"] for c in v["clusters"]["stage_a_now"]] == ["Stage A running", "next Stage A"], v["clusters"])
check("S1e drop status for Vincent", v["drop"]["drop"] is False)
p = v["clusters"]["main_posting"][0]["posters"]
check("S4 poster of her Reel on the cluster", [x["img"] for x in p] == ["https://cdn/DfA1.jpg"], p)
acc = {a["handle"]: a for a in v["profile_half"]["accounts"]}
s = acc["scarlett.rose.i"]["snapshot"]
check("S5 snapshot pictures via the sheet route", s["avatar"] == "/api/model-sheet/v1/img?p=scarlett.rose.i/2026-11-25/avatar.jpg"
      and s["grid"][0]["img"].startswith("/api/model-sheet/v1/img?p=") and s["highlights"][0]["title"] == "Gym", s)
check("S5b an account without a snapshot says so", acc["scarlett_2_rosie"]["snapshot"] is None and acc["scarlett_2_rosie"]["note"], acc["scarlett_2_rosie"])
check("S7 gauges: newest per half", v["gauges"]["reel"]["note"].startswith("not enough data") and v["gauges"]["profile"]["verdict"] == "pass"
      and v["gauges"]["profile"]["line"] == 0.3, v["gauges"])
CODE = re.compile(r"\b(NC|C)\d+\b|POS-\d+|camp_\d+|LK-[0-9a-f]{6,}")


def shown(o, key=None):
    if isinstance(o, dict):
        for k, x in o.items():
            if k != "key":
                yield from shown(x, k)
    elif isinstance(o, list):
        for x in o:
            yield from shown(x, key)
    elif isinstance(o, str) and not o.startswith(("/api/", "http")):
        yield o


bad = [x for x in shown(v) if CODE.search(x)]
check("S2 no codes in shown strings", not bad, bad[:5])
e = SH.sheet_pure(INP, "Elle")
check("S3 Elle: no versions, gauges, drop", "versions" not in e and "gauges" not in e and "drop" not in e, sorted(e))
check("S3b Elle still gets assets, clusters, profile snapshot", e["reel_half"]["wardrobe"] and e["clusters"]["main_posting"] and e["profile_half"]["accounts"])
check("S3c no positioning words for Elle", not any(w in json.dumps(e).lower() for w in ("judge", "verdict", "position", "per reach")),
      [w for w in ("judge", "verdict", "position", "per reach") if w in json.dumps(e).lower()])
check("S6 bots / no login -> 403", SH.api_get({"model": "M1"}, None)[1] == 403 and SH.api_get({"model": "M1"}, "grok-analyst")[1] == 403)
SH._inputs = lambda mid: (_ for _ in ()).throw(KeyError(mid))
check("S6b unknown model -> 404", SH.api_get({"model": "M9"}, "Vincent")[1] == 404)
# Owner answers 3 + 4: the v3 flowchart sheet
LAD = {"here": "position", "steps": [
    {"key": "craft", "state": "done", "value": "Done", "sub": ""}, {"key": "accounts", "state": "warn", "value": "2 of 7 set up", "sub": "1 stuck"},
    {"key": "qualify", "state": "active", "value": "2 of 7 qualified", "sub": "1 on the way"},
    {"key": "stage_a", "state": "done", "value": "passed", "sub": "C2 in Production"},
    {"key": "production", "state": "active", "value": "3 of 9 mature", "sub": "visits 1.2%"},
    {"key": "position", "state": "active", "value": "0 of 2 reads", "sub": ""}, {"key": "money", "state": "todo", "value": "-", "sub": ""},
    {"key": "keep", "state": "todo", "value": "", "sub": ""}],
    "fit": {"here": "pos", "started": True, "gates": [{"key": "cluster", "state": "done"}, {"key": "pos", "state": "here", "value": "0 of 2 reads"},
                                                        {"key": "profile", "state": "locked"}, {"key": "desire", "state": "locked"},
                                                        {"key": "first_ppv", "state": "locked"}, {"key": "money", "state": "locked"}]}}
LIN2 = LIN + [{"profile_id": "ig_a", "reel_url": "https://www.instagram.com/reel/DfB2/", "strategy_cluster_id": "NC13", "published_at": "2026-11-12T00:00:00Z"},
              {"profile_id": "ig_a", "reel_url": "https://www.instagram.com/reel/DfOLD/", "strategy_cluster_id": "C3", "published_at": "2026-11-02T00:00:00Z"}]
MY2 = {"ig_a": MY["ig_a"] + [{"url": "https://www.instagram.com/reel/DfB2/", "thumbnail_url": "https://cdn/DfB2.jpg"}]}
INP2 = dict(INP, ladder=LAD, lineage=LIN2, my_reels=MY2, guard={"protected": True, "why": "Protected: making money on path", "note": "NET 1,800 vs 1,667"},
            model_after={"reel": {"candidates": [{"handle": "@yuna", "why": ["usual views 9,000"]}], "wording": "candidates to test"}})
v2 = SH.sheet_pure(INP2, "Vincent")
keys = [r["key"] for r in v2["road"]]
check("S8 the road follows the v3 flowchart", keys == ["built", "accounts", "stage_a", "main_posting", "reel_persona", "profile_persona", "desire", "pays", "fit"], keys)
st = {r["key"]: r for r in v2["road"]}
check("S8b HERE = Reel persona (the POS gate is here)", [r["key"] for r in v2["road"] if r["here"]] == ["reel_persona"], [(r["key"], r["here"]) for r in v2["road"]])
check("S8c the step is named Stage A", st["stage_a"]["name"] == "Stage A", st["stage_a"])
check("S8d accounts carry set up + qualified", "2 of 7 set up" in st["accounts"]["value"] and "2 of 7 qualified" in st["accounts"]["value"], st["accounts"])
rv = v2["versions"]["reel"][0]
check("S9 each Reel persona version lists the clusters running in its window (with thumbnails)",
      sorted(c["name"] for c in rv["clusters_running"]) == ["Gym mirror check", "Talking head confession"]
      and any(p["img"] == "https://cdn/DfB2.jpg" for c in rv["clusters_running"] for p in c["posters"]), rv.get("clusters_running"))
check("S9b a Reel posted before the window is not counted", all(c["key"] != "C3" for c in rv["clusters_running"]))
check("S10 pickers: outfit / hair / US cue tiles from the look store", [t["name"] for t in v2["pickers"]["outfit"]] == ["white tank", "grey hoodie"]
      and v2["pickers"]["hair"][0]["name"] == "high pony" and v2["pickers"]["us_cue"][0]["name"] == "stanley cup", v2.get("pickers"))
check("S11 money guard shown on the Reel persona step", st["reel_persona"].get("guard") == "Protected: making money on path", st["reel_persona"])
check("S12 model-after candidates carried for Vincent", v2["model_after"]["reel"]["candidates"][0]["handle"] == "@yuna")
e2 = SH.sheet_pure(INP2, "Elle")
check("S12b Elle: road without positioning numbers, no pickers / candidates / guard", "pickers" not in e2 and "model_after" not in e2
      and all("guard" not in r and "gauge" not in r for r in e2["road"]), [sorted(r) for r in e2["road"]][:3])
fixed = SH.keep_stage_a({"a": "first test running", "b": ["Plan the next first test"], "key": "first test"})
check("S13 the sheet keeps Stage A after plain names", fixed == {"a": "Stage A running", "b": ["Plan the next Stage A"], "key": "first test"}, fixed)
import copy  # noqa: E402
INP3 = copy.deepcopy(INP2)
INP3["ladder"]["steps"][3]["value"] = "Stage A passed"
SH._inputs = lambda mid: INP3
rt, rc = SH.api_get({"model": "M1"}, "Vincent")
sa = next(r for r in rt["road"] if r["key"] == "stage_a")
check("S14 through the route (plain names on): Stage A stays Stage A", rc == 200 and sa["value"] == "Stage A passed" and sa["name"] == "Stage A", sa)
# Owner answers 5 + 6: the persona test tracker + the slots tracker
TRK = {"version": 2, "verdict": None, "progress": {"have": 3, "need": 6}, "eta": {"date": "2026-12-04", "days": 9},
       "by_look": {"current": {"reels": 5, "usr_held": 4, "excluded": 1, "repaired": 0, "pvr": 0.012},
                   "new": {"reels": 5, "usr_held": 3, "excluded": 2, "repaired": 1, "pvr": 0.019}}, "repairs": [{"audit_id": "UFA-1", "arm": "new"}],
       "note": "not enough data: 3 of 6"}
CAMPS = [{"id": "camp_1", "profile_id": "ig_a", "ofm_stage": "production", "strategy_cluster": "C5"},
         {"id": "camp_2", "profile_id": "ig_a", "ofm_stage": "stage_a", "strategy_cluster": "NC13"},
         {"id": "camp_3", "profile_id": "ig_a", "ofm_stage": "stage_a", "strategy_cluster": "C3", "failed": True},
         {"id": "camp_4", "profile_id": "ig_b", "ofm_stage": "account_qualification", "strategy_cluster": "C2"},
         {"id": "camp_5", "profile_id": "ig_v", "ofm_stage": "production", "strategy_cluster": "C2"}]
v5 = SH.sheet_pure(dict(INP2, arm=TRK, campaigns=CAMPS), "Vincent")
t = v5["persona_test"]
check("T1 persona test tracker: Reels per look, USR-held, excluded, repaired, PVR, progress, ETA",
      t["looks"]["new"]["usr_held"] == 3 and t["looks"]["new"]["excluded"] == 2 and t["looks"]["new"]["repaired"] == 1
      and t["looks"]["current"]["pvr"] == 0.012 and t["progress"] == {"have": 3, "need": 6} and t["eta"]["date"] == "2026-12-04"
      and t["repairs_waiting"] == 1, t)
sl = {a["handle"]: a for a in v5["slots"]}
a = sl["scarlett.rose.i"]
check("T2 slots tracker: 3 slots, what runs, free slots", len(a["slots"]) == 3 and [x["name"] for x in a["slots"] if x["kind"] != "free"]
      == ["Talking head confession", "Gym mirror check"] and a["free"] == 1 and [x["kind"] for x in a["slots"]] == ["main posting", "Stage A", "free"], a)
check("T2b a free slot opens the Stage A planner", a["slots"][2].get("open") == {"page": "tests", "plan": "Stage A", "account": "ig_a"}, a["slots"][2])
check("T2c warm-up / other models' tests take no slot; failed tests free theirs", sl["scarlett_2_rosie"]["free"] == 3, sl["scarlett_2_rosie"])
e5 = SH.sheet_pure(dict(INP2, arm=TRK, campaigns=CAMPS), "Elle")
check("T3 Elle: slots yes, persona test numbers no", "slots" in e5 and "persona_test" not in e5, sorted(e5))
# S15 the diagnosis grid (rows main-posting clusters, columns looks) + its verdict, Vincent only
DG = {"grid": {"C5": {1: {"n": 9, "pvr": 0.012, "enough": True, "need": 9, "excluded": 1, "waiting": 0}},
               "C2": {1: {"n": 4, "pvr": 0.03, "enough": False, "need": 9, "excluded": 0, "waiting": 2}}}, "versions": [1],
      "diagnosis": {"verdict": "wait", "why": "not enough proof: C2 under 9", "action": "wait"}}
v6 = SH.sheet_pure(dict(INP2, diagnosis=DG), "Vincent")
dg = v6["diagnosis"]
rows15 = {r["name"]: r for r in dg["rows"]}
check("S15 diagnosis grid: rows named, columns V1.., cells PVR + sample", dg["columns"] == ["V1"] and sorted(rows15) ==
      ["Near-stranger", "Talking head confession"] and rows15["Talking head confession"]["cells"][0]["pvr"] == 0.012 and rows15["Near-stranger"]["cells"][0]["n"] == 4
      and dg["verdict"]["verdict"] == "wait", dg)
check("S15b Elle gets no diagnosis", "diagnosis" not in SH.sheet_pure(dict(INP2, diagnosis=DG), "Elle"))
v7 = SH.sheet_pure(dict(INP2, campaigns=[{"id": "c9", "profile_id": "ig_a", "ofm_stage": "production", "strategy_cluster": "NC77"}],
                       names={"NC77": "Kitchen taste test"}), "Vincent")
check("S16 a slot's cluster outside the battlefield rows still gets its plain name", v7["slots"][0]["slots"][0]["name"] == "Kitchen taste test",
      v7["slots"][0]["slots"][0])
v8 = SH.sheet_pure(dict(INP2, campaigns=[{"id": "c1", "profile_id": "ig_a", "ofm_stage": "production", "strategy_cluster": "CC2"},
                                         {"id": "c2", "profile_id": "ig_a", "ofm_stage": "stage_a", "strategy_cluster": "C5", "name": "Carousel try"},
                                         {"id": "c3", "profile_id": "ig_a", "ofm_stage": "production", "strategy_cluster": "C2"},
                                         {"id": "c4", "profile_id": "ig_a", "ofm_stage": "production", "strategy_cluster": "C2"}]), "Vincent")
a8 = v8["slots"][0]
check("S17 carousel tests take no Reel slot; one cluster fills one slot", a8["free"] == 2 and [x.get("key") for x in a8["slots"] if x["kind"] != "free"] == ["C2"], a8)
v9 = SH.sheet_pure(dict(INP2, guard=dict(INP2.get("guard") or {}, net=1170, path_to_date=1667, month_target=2000),
                       pl={"costs": 428.61, "profit": 741.39, "scope": "all models"}), "Vincent")
check("S18 money strip carries costs and profit this month (rounded, scope named)",
      (v9.get("money") or {}).get("costs") == 429 and v9["money"].get("profit") == 741 and v9["money"].get("pl_scope") == "all models", v9.get("money"))
v9e = SH.sheet_pure(dict(INP2, pl={"costs": 428.61, "profit": 741.39, "scope": "all models"}), "Elle")
check("S18b Elle never gets costs or profit", "costs" not in (v9e.get("money") or {}) and "profit" not in (v9e.get("money") or {}), v9e.get("money"))
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
