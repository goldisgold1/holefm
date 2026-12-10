"""elle-1126 (mockup birdseye-elle-v2): Elle's Bird's-eye = one picture-first map of HER pipeline, built server-side from her
existing reads (today_view part=today, decide, bank, upstream snapshot, her sheet slots, pictures minus the market map).
 EM1 Today, in order: the Board's steps, numbered, first red = now; "Cleared today" left out
 EM2 her road: Accounts -> Warm-up -> Slots -> Making -> Review -> Posting -> Profile, each with its count
 EM3 no money, no positioning, no market map anywhere in her payload (keys AND words), even when the inputs carry them
 EM4 no codes on anything she reads (cluster codes, test ids, ask ids, FB1, R-rules); write ids live only in data fields
 EM5 supply low = under 2 weeks (the Board's "drying" line): 1.9 -> the Tell-Vincent line; 2.0 / 2.1 / unknown -> none
 EM6 Blocking now: the phone fix (steps + who to message) when the phone is the blocker; none when it is not
 EM7 API level: /api/model-sheet/v1 for Elle carries the map and nothing money/positioning; Vincent's index has no map;
     Elle's index has no calls (Only-you is Vincent's)
Usage: python tests/test_elle_map_1126.py [core_dir]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core")
sys.path.insert(0, CORE)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={str(got)[:700]}"))
    if not ok:
        fails.append(name)


try:
    import elle_map as EM
except Exception as e:  # noqa: BLE001
    check("EM0 core/elle_map.py exists", False, e)
    print(f"{len(fails)} FAIL")
    sys.exit(1)

CODES = re.compile(r"\b(camp_\d+|wp_[0-9a-f]+|N?C\d{1,2}|CC\d+|EC\d+|RV\d+|R-[A-Z]{2,}[A-Z-]*|IG\d+|ig_\w+|FB\d|QB-\w+|LK-\w+|POS-\d+)\b")
MONEY = re.compile(r"\$\s?\d|\bNET\b|\bprofit|\bprices?\b|\bcosts?\b|\brevenue|\bspend|\bpaid render|\bUSD\b|\bbudget", re.I)
POSIT = re.compile(r"position|market map|\bmarket\b|\bpersona\b", re.I)
BAD_KEYS = {"net", "profit", "profits", "cost", "costs", "price", "prices", "revenue", "spend", "money", "path", "market",
            "positioning", "position", "positions", "pos", "poscards", "persona", "fit", "polaris", "pays"}
DATA_KEYS = {"key", "id", "account", "model", "img", "faces", "thumbs", "problem", "open", "fb"}


def strings(x, key=None):
    """every displayed string (data-only fields skipped)"""
    if isinstance(x, dict):
        for k, v in x.items():
            if k in DATA_KEYS:
                continue
            yield from strings(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v, key)
    elif isinstance(x, str):
        yield x


def keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from keys(v)


FIX = {"key": "wp_b2a5236616f109efd052a939", "kind": "ask", "title": "The Insights phone stopped reading",
       "say": "Newest read is 14 days old. Fix: turn the Pixel read routine back on (phone Wireless debugging + the PC push).",
       "options": [{"i": 0, "label": "It's back on", "does": "you turned wireless debugging back on; the ask closes", "rec": True},
                   {"i": 1, "label": "Tomorrow", "does": "the ask comes back tomorrow", "rec": False}], "tone": "red", "problem": None}
TODAY = {"ok": True, "person": "Elle", "names": {"C2": "Familiar stranger or neighbor", "C5": "Direct everyday address", "NC9": "Bed goodnight POV"},
         "strip": [{"id": "M1", "name": "Scarlett", "status": "live", "cells": [{"key": "money", "name": "Makes money", "state": "todo", "value": "$1,170"}]}],
         "steps": [
             {"key": "fix", "title": "Fix requests", "why": "what is stuck on you", "pr": "1", "dcards": [FIX], "red": True},
             {"key": "supplyd", "title": "Supply decisions", "why": "you source and pick these", "pr": "20 short", "red": True,
              "dcards": [{"key": "elle:supply", "title": "Stories and carousel sources are short", "say": "Stories for 14 days: 14 short · Carousel sources: 6 short",
                          "options": [], "open": "sourcing", "open_label": "Open Sourcing", "tone": "gold"}]},
             {"key": "accountsd", "title": "Account decisions", "why": "start new accounts", "pr": "2", "red": True,
              "dcards": [{"key": "elle:pace:M1", "title": "Start 2 accounts today", "say": "32 to go by Dec 22", "options": [], "open": "accounts", "open_label": "Start accounts"},
                         {"key": "elle:setup:ig_19", "title": "@scarlett_2_rosie setup · 3 steps left", "say": "Next: tracking", "options": [], "open": "accounts", "open_label": "Checklist"}]},
             {"key": "cleared", "title": "Cleared today", "why": "old asks", "pr": "0 old asks", "items": [], "red": False, "fold": True},
             {"key": "alerts", "title": "Alerts", "why": "what is stuck", "pr": "1", "items": [{"label": "Pixel: routine OFF", "done": False}], "red": True},
             {"key": "rounds", "title": "Rounds · did everything go out?", "why": "automation fills each route", "pr": "1 red · 3 to tick", "red": True,
              "rounds": {"routes": [{"content": "CTA selfie Story", "route": "phone", "state": "0 of 4 posted today, 4 late", "color": "red", "late": ["Facebook @Scarlett Rose ( FB1): not posted"]},
                                    {"content": "Reel", "route": "zernio", "state": "", "color": "grey", "late": []}],
                         "fb": [{"id": "FB1", "label": "FB1 · Scarlett Rose", "tick": None}, {"id": "FB2", "label": "FB2 · Scarlett Rose", "tick": {"by": "Elle", "at": "09:10"}}]},
              "cards": [{"key": "phone", "title": "Bring the phone online", "sub": "4 phone jobs due", "btn": "Publishing", "open": "publishing", "tone": "red", "n": 4, "tile": "phone", "pics": []}]},
             {"key": "review", "title": "Review · nothing older than 24 h", "why": "Posting waits on this", "pr": "35 waiting", "red": True, "open": "review",
              "cards": [{"key": "review", "title": "19 Reels wait for you", "sub": "first test 1 · Production 18 · oldest first", "btn": "Review", "open": "review", "tone": "red", "n": 19,
                         "pics": [{"img": "https://x/1.jpg", "label": "@scarlett.rose.i"}]},
                        {"key": "stories", "title": "Send Stories for 14 days", "sub": "14 needed", "btn": "Sourcing", "open": "sourcing", "tone": "red", "n": 14, "pics": []}]},
             {"key": "supply", "title": "Supply · Stories + carousels", "why": "you source and pick these", "pr": "20 short", "red": True, "open": "sourcing",
              "bars": [{"label": "Stories (14 days)", "value": "14 short", "pct": 0}, {"label": "Carousel sources", "value": "6 short", "pct": 0}]},
             {"key": "accounts", "title": "Accounts · profile", "why": "made -> setup", "pr": "2 / 7", "red": True, "open": "accounts",
              "bars": [{"label": "Qualified", "value": "2 / 7", "pct": 29}, {"label": "Profiles put up", "value": "waits on Vincent's text", "pct": 0}],
              "items": [{"label": "@scarlett_2_rosie setup: 3 steps left", "done": False}],
              "cards": [{"key": "accounts", "title": "Make new accounts", "sub": "Scarlett: 32 to reach 7 qualified", "btn": "+ Start", "open": "accounts", "tone": "gold", "n": 32}],
              "psetup": {"ok": True, "model": "M1", "name": "Scarlett", "rows": [], "accounts": [{"id": "ig_19", "handle": "scarlett_2_rosie"}], "done": 0, "total": 0, "changed": False,
                         "empty": "Nothing to set up yet: Vincent writes her profile first (Positioning page, Persona step)."},
              "plan": [{"handle": "@scarlett_2_rosie", "next": None}]},
             {"key": "reelwatch", "title": "Reel supply watch", "why": "you keep the pipeline filled", "pr": "0 of 2 ready", "red": True,
              "supply": {"clusters": [{"cluster": "C2", "kind": "production", "weeks": 2.1, "low": False}, {"cluster": "C5", "kind": "production", "weeks": 4.5, "low": False}]}},
         ]}
DECIDE = {"ok": True, "cards": [FIX, {"key": "wp_50ade7c0df4c2bd5c90b33a6", "kind": "ask", "title": "Set up account: IG19 scalett_2_rosie", "say": "Default: it rolls to the next day",
                                     "options": [{"i": 0, "label": "Mark done", "rec": False}, {"i": 1, "label": "Move to tomorrow", "rec": False}], "problem": None}]}
BANK = {"ok": True, "on": False, "bank": [],
        "watch": [{"cluster": "C2", "name": "Familiar stranger or neighbor", "have": 104, "creators": 27, "main": True},
                  {"cluster": "C5", "name": "Direct everyday address", "have": 137, "creators": 30, "main": True},
                  {"cluster": "NC20", "name": "Public approach", "have": 6, "creators": 2, "main": False}],
        "passed": {"n": 40, "items": [{"name": "Public approach", "img": "https://x/p.jpg"}]}, "creators": {"can_add": True, "suggest": False},
        "battlefield": {"rows": [{"cluster": "C2", "cells": {"M1": {"state": "main posting"}}}]}}
HEALTH = [{"key": "intake", "name": "Creators added this week", "state": "grey", "value": 0, "why": "0 of 20 creators added this week"},
          {"key": "scrape", "name": "Creators scraped in 72 h", "state": "yellow", "value": 96, "why": "46 of 48 watched creators scraped in 72 h"},
          {"key": "labels", "name": "Reels waiting for labels (7 days)", "state": "yellow", "value": 10, "why": "10 Reels of the last 7 days wait for labels; failing: video download blocked by Instagram 9"},
          {"key": "reader_a", "name": "Weekly pattern batch", "state": "grey", "value": None, "why": "no weekly batch built yet (the first build is Sunday 22:00 ICT)"},
          {"key": "bank", "name": "Bank clusters", "state": "grey", "value": 0, "why": "no bank cluster is open for Scarlett"},
          {"key": "passed_waiting", "name": "Passed Reels waiting", "state": "yellow", "value": None, "why": "40 passed source Reels wait 24 h+ for Elle's Add all passed (R-SOURCES-OWNER)."}]
SLOTS = [{"handle": "scarlett.rose.i", "free": 2, "over": 0, "slots": [{"kind": "Stage A", "key": "C1", "name": "Everyday help or service", "test": "camp_0010"}, {"kind": "free"}, {"kind": "free"}]},
         {"handle": "scarlett.isz.rose", "free": 1, "over": 0, "slots": [{"kind": "main posting", "key": "C5", "name": "Direct everyday address", "test": "camp_0016"},
                                                                         {"kind": "Stage A", "key": "C2", "name": "Familiar stranger or neighbor", "test": "camp_0011"}, {"kind": "free"}]},
         {"handle": "scarlett_2_rosie", "free": 3, "over": 0, "slots": [{"kind": "free"}, {"kind": "free"}, {"kind": "free"}]}]
PICS = {"creators": {"faces": ["/a.jpg"]}, "scraped": {"thumbs": ["/s.jpg"], "week": 412}, "new_week": {"items": [{"name": "Public approach", "img": "/n.jpg"}], "more": 4, "span": "Nov 20-24"},
        "thumbs": {"C2": "/c2.jpg", "C5": "/c5.jpg", "C1": "/c1.jpg"},
        "market": {"rows": [{"name": "Tease", "cells": {}}], "cols": [{"persona": "Everyday"}], "counted": 4}}
MODELS = [{"id": "M1", "name": "Scarlett", "status": "live", "road": [{"key": "reel_persona", "name": "Reel persona"}, {"key": "pays", "name": "Pays"}]},
          {"id": "M2", "name": "Vivian", "status": "draft", "road": [{"key": "built", "name": "Built", "here": True}]}]
INP = {"today": TODAY, "decide": DECIDE, "bank": BANK, "health": HEALTH, "slots": {"M1": SLOTS}, "pics": PICS, "models": MODELS}

out = EM.pure(INP)
check("EM1 Today, in order: the Board's steps, numbered, Cleared left out, first red = now",
      [t["key"] for t in out["today"]] == ["fix", "supplyd", "accountsd", "alerts", "rounds", "review", "supply", "accounts", "reelwatch"]
      and out["today"][0]["now"] and not any(t["now"] for t in out["today"][1:]) and out["today"][0]["no"] == "1" and out["today"][3]["no"] == "!",
      out.get("today"))
road = out.get("road") or []
check("EM2 her road in order: Accounts, Warm-up, Slots, Making, Review, Posting, Profile",
      [r["key"] for r in road] == ["accounts", "warmup", "slots", "making", "review", "posting", "profile"], [r.get("key") for r in road])
R = {r["key"]: r for r in road}
check("EM2 counts: 2 of 7 qualified, 1 warming, 6 free slots, 35 waiting in Review, 1 red route, profile 0 of 0",
      R["accounts"]["count"] == "2 of 7" and R["warmup"]["count"] == "1" and R["slots"]["count"] == "6" and R["review"]["count"] == "35"
      and R["posting"]["count"] == "1" and R["profile"]["count"] == "0 of 0", {k: v.get("count") for k, v in R.items()})
check("EM2 accounts rows by handle with plain words (main posting, Stage A, setup)",
      [(a["handle"], a["word"]) for a in R["accounts"]["rows"]] == [("@scarlett.rose.i", "Stage A"), ("@scarlett.isz.rose", "main posting"), ("@scarlett_2_rosie", "setup · 3 steps left")],
      R["accounts"]["rows"])
check("EM2 slot tiles carry plain names + pictures, never codes", any(t.get("name") == "Everyday help or service" and t.get("img") == "/c1.jpg" for a in R["slots"]["accounts"] for t in a["tiles"]),
      R["slots"]["accounts"])
check("EM2 warm-up decide = her Decide cards minus the phone fix shown on top", [c["key"] for c in R["warmup"]["cards"]] == ["wp_50ade7c0df4c2bd5c90b33a6"], R["warmup"]["cards"])
check("EM2 review: passed Reels count rides along for Add all passed", R["review"]["passed"] == 40, R["review"])
check("EM2 posting: Facebook ticks keep the Board's write id, plain label", [(f["fb"], f["label"]) for f in R["posting"]["fb"]] == [("FB1", "Facebook 1 · Scarlett Rose"), ("FB2", "Facebook 2 · Scarlett Rose")],
      R["posting"]["fb"])

blob = json.dumps(out)
bad_k = sorted({k for k in keys(out) if k.lower() in BAD_KEYS})
check("EM3 no money / positioning / market keys anywhere in her payload", not bad_k, bad_k)
bad_m = [s for s in strings(out) if MONEY.search(s)]
check("EM3 no money words or amounts in anything she reads", not bad_m, bad_m)
bad_p = [s for s in strings(out) if POSIT.search(s)]
check("EM3 no positioning / persona / market words in anything she reads", not bad_p, bad_p)
check("EM3 the market map picture set never reaches her", "Tease" not in blob and "Everyday\"" not in blob, "market leaked")
bad_c = [s for s in strings(out) if CODES.search(s)]
check("EM4 no codes on anything she reads", not bad_c, bad_c)
check("EM4 the Pixel word stays off her map (plain: Insights phone)", "Pixel" not in " ".join(strings(out)), [s for s in strings(out) if "Pixel" in s])
check("EM4 Stage A is allowed", "Stage A" in " ".join(strings(out)))

mach = out.get("machine") or {}
check("EM2 machine: intake, scrape, labels, weekly batch, watch list, cluster bank (no market step)",
      [s["key"] for s in mach.get("steps") or []] == ["creators", "scrape", "labels", "reader_a", "watch", "bank"], mach.get("steps"))
check("EM2 machine: labels cause in plain words from the live read", "video download blocked by Instagram" in json.dumps(mach), mach.get("steps"))


def low_of(weeks):
    t = json.loads(json.dumps(INP))
    t["today"]["steps"][-1]["supply"]["clusters"][0]["weeks"] = weeks
    o = EM.pure(t)
    return o["supply"]["low"], [b for b in o["machine"]["bank"] if b["low"]]


lo, bl = low_of(1.9)
check("EM5 1.9 weeks -> supply low (Tell Vincent line) on the strip and the cluster bank", [x["name"] for x in lo] == ["Familiar stranger or neighbor"] and len(bl) == 1, (lo, bl))
for w in (2.0, 2.1, None):
    lo, bl = low_of(w)
    check(f"EM5 {w} weeks -> no supply-low line", lo == [] and bl == [], (lo, bl))

blk = out.get("blocking") or {}
fx = blk.get("fix") or {}
check("EM6 Blocking now: the phone fix with its steps, its answers and who to message",
      fx.get("key") == FIX["key"] and len(fx.get("steps") or []) == 3 and [o["label"] for o in fx.get("options") or []] == ["It's back on", "Tomorrow"]
      and "Rosie" in (fx.get("who") or ""), fx)
check("EM6 the blocking line names the phone and Review", "phone" in blk.get("line", "").lower() and "Review 35" in blk.get("line", ""), blk.get("line"))
t2 = json.loads(json.dumps(INP))
t2["today"]["steps"][0]["dcards"] = []
t2["today"]["steps"][5]["cards"] = []
o2 = EM.pure(t2)
check("EM6 no phone blocker -> no phone fix", not (o2.get("blocking") or {}).get("fix"), o2.get("blocking"))
t3 = json.loads(json.dumps(INP))
t3["today"]["steps"][0]["dcards"][0].update(options=[], open="publishing", open_label="Open phone")
t3["decide"]["cards"][1].update(options=[], open="positioning")
o3 = EM.pure(t3)
check("EM6 a card with no answers keeps the Board's Open (publishing); a Vincent page (positioning) never reaches her",
      o3["blocking"]["fix"]["open"] == "publishing" and o3["blocking"]["fix"]["open_label"] == "Open phone" and o3["road"][1]["cards"][0]["open"] is None, (o3["blocking"]["fix"], o3["road"][1]["cards"]))
check("EM2 drafts: Vivian waits on her build (Vincent's), your part after", [d["name"] for d in out.get("drafts") or []] == ["Vivian"], out.get("drafts"))

# EM7 API level: the model-sheet index for Elle (the one read her page makes)
try:
    import model_sheet as MS
    EM.live = lambda models: EM.pure(dict(INP, models=models))
    MS.index_pure = lambda lads, person: {"models": MODELS}
    MS.keep_stage_a = lambda d: d

    class _PL:
        @staticmethod
        def api_get(person):
            return {"models": []}, 200
    sys.modules["pmf_ladder"] = _PL
    d, code = MS.api_get({}, "Elle")
    check("EM7 Elle's index carries her map", code == 200 and isinstance(d.get("elle"), dict) and d["elle"].get("road"), list(d.keys()))
    bk = sorted({k for k in keys(d) if k.lower() in BAD_KEYS})
    check("EM7 Elle's API response: no money / positioning keys (road with Pays stripped)", not bk, bk)
    check("EM7 Elle's API response: no money / positioning words", not [s for s in strings(d) if MONEY.search(s) or POSIT.search(s)],
          [s for s in strings(d) if MONEY.search(s) or POSIT.search(s)])
    check("EM7 Elle's models carry id, name, status only (no road: persona / pays steps)", all(set(m) <= {"id", "name", "status"} for m in d.get("models") or []), d.get("models"))
    check("EM7 Elle's index has no calls and no pictures block (Only-you is Vincent's)", "calls" not in d and "pics" not in d, list(d.keys()))
    import types
    sys.modules["birdseye_pics"] = types.SimpleNamespace(live=lambda: {"x": 1})
    sys.modules["node_calls"] = types.SimpleNamespace(live=lambda m, p: {"items": [], "count": {}, "total": 0})
    dv, _c = MS.api_get({}, "Vincent")
    check("EM7 Vincent's index has no Elle map", "elle" not in dv and "calls" in dv, list(dv.keys()))
except Exception as e:  # noqa: BLE001
    check("EM7 API-level check ran", False, repr(e))

print(f"{len(fails)} FAIL" if fails else "ALL OK")
sys.exit(1 if fails else 0)
