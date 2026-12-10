"""upbank-1125e (Vincent Nov 25 "the new one doesn't match the mockup"): the pictures + market map the picture-first Bird's-eye reads.
core/birdseye_pics.py (pure) + model_sheet.api_get attaches it to Vincent's index only. Run: .venv/bin/python tests/test_birdseye_pics_1125.py"""
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
FAILS = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:400]}"))
    if not ok:
        FAILS.append(name)


try:
    import birdseye_pics as BP
except Exception as e:  # noqa: BLE001
    print("FAIL import birdseye_pics", e)
    print("1 FAILED")
    sys.exit(1)

NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
FRAMES = {"r1": {"0": "a/r1_0.jpg", "3": "a/r1_3.jpg"}, "r2": {"thumbnail": "b/r2_thumbnail.jpg", "1": "b/r2_1.jpg"},
          "r3": {"2": "c/r3_2.jpg"}, "r9": {"0": "z/r9_0.jpg"}}
INP = {"recs": {"r1": {"fits": {"C5": 80, "C2": 30}}, "r2": {"fits": {"C5": 90}}, "r3": {"fits": {"C2": 61}}, "r4": {"fits": {"C2": 99}}},
       "reels": {"r1": {"views": 10, "first_seen_at": "2026-11-24T00:00:00Z"}, "r2": {"views": 500, "first_seen_at": "2026-11-23T00:00:00Z"},
                 "r3": {"views": 5, "first_seen_at": "2026-11-01T00:00:00Z"}, "r4": {"views": 9999, "first_seen_at": "2026-11-25T00:00:00Z"}},
       "frames": FRAMES,
       "discovered": {"NC22": {"name": "Outfit Rating Request x Viewer Validation", "examples": [{"code": "r9"}], "live": True, "created_at": "2026-11-23T02:31:11Z"},
                      "NC2": {"name": "Old", "examples": [], "live": False, "created_at": "2026-10-27T03:41:43Z"},
                      "NC23": {"name": "Dinner Table Interaction x Playful Tease", "examples": [], "live": True, "created_at": "2026-11-24T02:30:03Z"}},
       "names": {"NC22": "Outfit rating request", "C5": "Direct everyday address"},
       "handles": {"m.ai_vu": {"followers": 222559}, "small": {"followers": 10}, "noav": {"followers": 9e9}},
       "avatars": {"m.ai_vu": "/profile/m.ai_vu/avatar.jpg", "small": "/profile/small/shot_0.jpg"},
       "poscards": {"desires": {"playful_double_meaning_tease": {"cells": {
           "everyday|soft · slim": {"supply": 1, "demand": 75800.0, "faces": ["/frames/m.ai_vu/x_10.jpg"], "ours": ["Scarlett"], "verdict": "unproven"},
           "hobby_host|soft · athletic": {"supply": 1, "demand": 83700.0, "faces": [], "ours": [], "verdict": "unproven"}}},
           "singled_out_personal_invitation_to_the_viewer": {"cells": {"everyday|soft · slim": {"supply": 1, "demand": 24150.0, "faces": [], "ours": ["Scarlett"]}}}},
           "not_counted": [{"handle": "@a", "desire": "playful_double_meaning_tease"}, {"handle": "@b", "desire": "playful_double_meaning_tease"},
                           {"handle": "@c", "desire": "singled_out_personal_invitation_to_the_viewer"}, {"handle": "@d", "desire": "uninhibited_sexual_candour"}],
           "labels": {"persona": {"everyday": "Everyday / girl next door", "hobby_host": "Hobby / discovery host"}, "look": {"soft · slim": "Soft · Slim"}},
           "gate": {"counting": False, "why": "gold check 2026-11 under the agreement bar: new cards do not count"},
           "totals": {"cards": 43, "counted": 4, "not_counted": 39},
           "ours": [{"id": "M1", "name": "Scarlett", "persona": "everyday", "look": "soft · slim", "placed": True},
                    {"id": "M2", "name": "Vivian", "persona": None, "placed": False, "why": "no codebook picks saved yet (persona, face, build)"}],
           "cards": {"yumi.phan7": {"face_body": {"face": {"cites": [{"img": "/frames/yumi.phan7/q_0.jpg"}]}}}}},
       "desire_labels": {"playful_double_meaning_tease": "Playful double-meaning tease", "uninhibited_sexual_candour": "Uninhibited sexual candour"},
       "lines": {"M1": "Attentive first-move everyday crush"}}
P = BP.pure(INP, NOW)
th = P["thumbs"]
check("B1 a cluster's picture = its best-viewed member Reel that has a local picture (thumbnail first)", th.get("C5") == "/frames/b/r2_thumbnail.jpg", th)
check("B1 a Reel without a local picture is skipped (C2 falls to the next one), fit under 60 never counts", th.get("C2") == "/frames/c/r3_2.jpg", th)
check("B1 a new pattern gets its picture from its examples", th.get("NC22") == "/frames/z/r9_0.jpg", th)
check("B2 creators: watched creators' own profile pictures, followers first, no picture skipped", P["creators"]["faces"] == ["/profile/m.ai_vu/avatar.jpg", "/profile/small/shot_0.jpg"], P["creators"])
check("B3 faces: profile picture, else her card's face cite", P["faces"].get("@m.ai_vu") == "/profile/m.ai_vu/avatar.jpg" and P["faces"].get("@yumi.phan7") == "/frames/yumi.phan7/q_0.jpg", P["faces"])
check("B4 scraped this week: first seen in 7 days, newest pictures", P["scraped"]["week"] == 3 and P["scraped"]["thumbs"] == ["/frames/a/r1_0.jpg", "/frames/b/r2_thumbnail.jpg"], P["scraped"])
nw = P["new_week"]
check("B5 new this week: live patterns found in 7 days, newest first, plain names, pictures", nw["n"] == 2 and [x["cluster"] for x in nw["items"]] == ["NC23", "NC22"]
      and nw["items"][1]["name"] == "Outfit rating request" and nw["items"][1]["img"] == "/frames/z/r9_0.jpg" and nw["items"][0]["name"] == "Dinner table interaction", nw)
mk = P["market"]
check("B6 market map: columns persona.look (most shared first), rows per desire with labels", [c["key"] for c in mk["cols"]][0] == "everyday|soft · slim" and len(mk["cols"]) == 2
      and [c["persona"] for c in mk["cols"]] == ["Everyday", "Hobby host"] and mk["cols"][0]["look"] == "soft · slim"
      and [r["name"] for r in mk["rows"]] == ["Playful double-meaning tease", "singled out personal invitation to the viewer".capitalize()], mk)
check("B6 cells: creators, median views, face, ours, verdict", mk["rows"][0]["cells"]["everyday|soft · slim"] == {"supply": 1, "demand": 75800.0, "face": "/frames/m.ai_vu/x_10.jpg", "ours": ["Scarlett"], "verdict": "unproven", "provisional": False}, mk["rows"][0])
check("B6 not-counted cards per desire (grey counts) + other desires waiting", mk["rows"][0]["not_counted"] == 2 and mk["rows"][1]["not_counted"] == 1 and mk["other"] == [{"name": "Uninhibited sexual candour", "n": 1}], mk)
check("B6 the gold gate and totals (4 of 43 count, 39 wait)", mk["counted"] == 4 and mk["cards"] == 43 and mk["waiting"] == 39 and mk["counting"] is False and "gold check" in mk["gate_why"], mk)
check("B6 ours: Scarlett placed, Vivian not placed with why", mk["ours"][0]["placed"] and not mk["ours"][1]["placed"] and "codebook" in mk["ours"][1]["why"] and mk["ours"][0]["persona"] == "Everyday / girl next door", mk["ours"])
check("B7 her persona line comes from her position record", P["lines"] == {"M1": "Attentive first-move everyday crush"}, P["lines"])
check("B9 live profile pictures are her own avatar.jpg only (never a grid screenshot)", all(str(v).endswith("/avatar.jpg") for v in BP._avatars().values()), BP._avatars())
check("B8 empty inputs never break the page", BP.pure({}, NOW)["market"]["rows"] == [] and BP.pure({}, NOW)["thumbs"] == {}, BP.pure({}, NOW))

# the read: Vincent's index carries it, Elle's never
import model_sheet as MS  # noqa: E402
orig = BP.live
BP.live = lambda: {"thumbs": {"C5": "/frames/x.jpg"}, "market": {"rows": []}}
try:
    v, cv = MS.api_get({}, "Vincent")
    e, ce = MS.api_get({}, "Elle")
finally:
    BP.live = orig
check("A1 Vincent's Bird's-eye index carries the pictures + map", cv == 200 and (v.get("pics") or {}).get("thumbs") == {"C5": "/frames/x.jpg"}, {k: v.get(k) for k in ("ok", "pics")})
check("A2 Elle's index carries none (no machine, sheet or map for her)", ce == 200 and "pics" not in e, list(e.keys()))
BP.live = lambda: (_ for _ in ()).throw(RuntimeError("disk"))
try:
    v2, c2 = MS.api_get({}, "Vincent")
finally:
    BP.live = orig
check("A3 a failed picture read never breaks the index (pics says why)", c2 == 200 and v2.get("ok") and (v2.get("pics") or {}).get("error") == "RuntimeError", v2.get("pics"))
print(f"{len(FAILS)} FAILED" if FAILS else "ALL OK")
sys.exit(1 if FAILS else 0)
