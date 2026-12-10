"""today-1124 rules (each fails on a stub that breaks it):
 T1 Reel supply: Stage A ready comes from the tracker box; ONE row per cluster in Production or a Test (candidates never), weeks as recorded
 T2 Vincent's steps in order: Reel sourcing, Positioning work, day steps; persona picks / profile count from her record
 T3 Elle's steps in order: Alerts, Decide, Rounds, Supply, Accounts, Reel supply watch; Alerts = only her uncleared Doctor items
 T4 Elle's Decide cards carry Review / Bonus posters from the Review cache (never invented); the phone card is a status tile
 T5 Rounds: FB1-FB3 once each (two records of one page count once); a tick holds for today only; only Elle/Vincent; unknown FB refused
 T6 a number not on record is shown 'not read', never 0
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


SN = {"clusters": {"C1": {"kind": "in_test", "weeks_left": 4.8}, "C2": {"kind": "production", "weeks_left": 2.1},
                   "C5": {"kind": "production", "weeks_left": 4.3}, "NC9": {"kind": "candidate", "weeks_left": 0.2, "low": True}}}
sup = TV.reel_supply({"value": 0, "face": "0 ready"}, SN, {"NC9": {"live": True, "created_at": "2020-01-01"}}, {"C7": {"at": "2026-10-27T13:55:00Z"}})
check("T1 ready from tracker", sup["ready"] == 0)
check("T1 one row per made cluster, no candidates", [r["cluster"] for r in sup["clusters"]] == ["C1", "C2", "C5"], sup["clusters"])
check("T1 weeks as recorded", [r["weeks"] for r in sup["clusters"]] == [4.8, 2.1, 4.3])
check("T1 last merge", sup["last_merge"] == "2026-10-27", sup["last_merge"])
none = TV.reel_supply(None, None, None, None)
check("T6 no tracker -> ready None (not 0)", none["ready"] is None and none["clusters"] == [], none)

vs = TV.vincent_steps(sup, {"wardrobe": "LK-1", "bio": "x"}, {"steps": [{"title": "a", "done": True}, {"title": "b", "done": False}]})
check("T2 Vincent order", [s["key"] for s in vs] == ["sourcing", "positioning"], [s["key"] for s in vs])
pos = vs[1]["items"]
check("T2 wardrobe without hair = not done", pos[0]["done"] is False)
check("T2 profile count from record", "1 of 7" in pos[1]["label"], pos[1]["label"])

DO = [{"key": "phone", "title": "Bring the phone online", "tone": "red", "btn": "Publishing", "open": "publishing"},
      {"key": "review", "title": "24 Reels wait", "tone": "red", "btn": "Review", "open": "review"},
      {"key": "bonus", "title": "8 bonus", "btn": "Bonus", "open": "bonus"},
      {"key": "setup:ig_19", "title": "IG19 setup", "btn": "Checklist", "open": "accounts"}]
REV = {"stage_a": [{"poster": "https://x/a.jpg", "account": "isz"}], "production": [{"poster": "https://x/b.jpg"}, {"poster": None}],
       "bonus": [{"poster": "https://x/c.jpg"}], "stories": [{"poster": None}]}
dc = TV.elle_decide(DO, REV)
check("T4 review card has the 2 real posters", [p["img"] for p in dc[1]["pics"]] == ["https://x/a.jpg", "https://x/b.jpg"], dc[1]["pics"])
check("T4 bonus card has its poster", [p["img"] for p in dc[2]["pics"]] == ["https://x/c.jpg"])
check("T4 phone card is a status tile, no pictures", dc[0]["tile"] == "phone" and dc[0]["pics"] == [])
check("T4 held step marked", any(f["held"] and f["name"] == "Review" for f in dc[1]["flow"]), dc[1]["flow"])
check("T4 setup card holds at Accounts", any(f["held"] for f in dc[3]["flow"]), dc[3]["flow"])

ACC = [{"platform": "facebook", "handle": "Scarlett Rose — Facebook 1", "profile_id": "fb_1"},
       {"platform": "facebook", "handle": "Scarlett Rose ( FB1)", "profile_id": "bonus_fb1"},
       {"platform": "facebook", "handle": "Scarlett Rose — Facebook 2", "profile_id": "fb_2"},
       {"platform": "facebook", "handle": "Scarlett Rose ( FB3)", "profile_id": "x3"},
       {"platform": "instagram", "handle": "scarlett.rose.i", "profile_id": "ig"}]
fb = TV._fb_rows(ACC)
check("T5 FB1-3 once each", [f["id"] for f in fb] == ["FB1", "FB2", "FB3"], fb)
tmp = Path(tempfile.mkdtemp())
TV.STATE, TV.ROUNDS = tmp, tmp / "rounds.json"
ids = {f["id"] for f in fb}
d, c = TV.tick("Elle", "FB2", True, ids, datetime(2026, 11, 24, 3, 0, tzinfo=timezone.utc))
check("T5 Elle ticks", c == 200)
check("T5 tick held today", TV._ticks("2026-11-24").get("FB2", {}).get("by") == "Elle")
check("T5 not tomorrow", TV._ticks("2026-11-25") == {})
check("T5 bot refused", TV.tick("Bot", "FB2", True, ids)[1] == 403)
check("T5 unknown FB refused", TV.tick("Elle", "FB9", True, ids)[1] == 400)
rv = TV.rounds_view({"routes": [{"content": "CTA selfie Story", "route": "phone", "state": "0 of 5", "color": "red", "late": [{"label": "a", "text": "phone offline"}]}]},
                    fb, TV._ticks("2026-11-24"))
check("T5 rounds counts red + to tick", (rv["red"], rv["to_tick"]) == (1, 2), (rv["red"], rv["to_tick"]))

DOC = [{"owner": "Elle", "label": "Pixel reads not back", "fix": "phone online", "cleared": False},
       {"owner": "Elle", "label": "old", "cleared": True}, {"owner": "Vincent", "label": "render cap"}]
es = TV.elle_steps(DOC, dc, rv, {"stories_needed": 18, "carousels_needed": None}, {"qualified": 2, "target": 5, "setups": [{"label": "IG19", "left": 3}]},
                   {"done": 0, "total": 0}, sup)
check("T3 Elle order", [s["key"] for s in es] == ["alerts", "decide", "rounds", "supply", "accounts", "reelwatch"], [s["key"] for s in es])
check("T3 alerts only hers + uncleared", len(es[0]["items"]) == 1, es[0]["items"])
check("T6 carousels not on record -> 'not read'", es[3]["bars"][1]["value"] == "not read", es[3]["bars"])
check("T6 profile with nothing written says so", "waits on Vincent" in es[4]["bars"][1]["value"], es[4]["bars"][1])
check("403 for strangers", TV.api_get("Bot")[1] == 403)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
