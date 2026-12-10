"""ap1129 GRID: the content autopilot's FIRST grid is ONE world: all 6 carousels from ONE creator, the closest girl like her (her look
neighbourhood on the market map) who is US-eligible (R-SOURCE-US reading) and has 6 usable carousels; pins first, then posts that
present her (never ranked by views or reach); the old cluster method (strict US too) only when no single girl qualifies ("mixed, no
single world") or no girls like her exist; a stale map waits; world tries capped (TARGET 3); every grid send asks for the US package
and a grid send without it is impossible; judged by the existing profile rules; Stories are never sent by the machine (owner Nov 29);
nothing here approves or posts.
Temp state, stub snapshots and FAKE senders only; real send paths are tripwires. Nothing live is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_content_autopilot_grid_1129.py
Mutation runs: CONTENT_AUTOPILOT_MODULE=<temp copy> points the test at a broken copy."""
import ast
import copy
import importlib.util
import json
import os
import re
import sys
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="capg-")
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = TMP
MOD = Path(os.environ.get("CONTENT_AUTOPILOT_MODULE") or ROOT / "core" / "content_autopilot.py")
_spec = importlib.util.spec_from_file_location("content_autopilot", MOD)
CA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CA)

bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


def _trip(*a, **k):
    raise AssertionError("a REAL send path was reached from a test")


REAL_SEND_CAROUSEL = CA.real_send_carousel
CA.real_send_carousel = _trip
CA.higgsfield_gate = lambda now: None   # CARHOOKS: Higgsfield reads usable in these stub runs (its own tests: test_carhooks_1129)
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
OLD = "2026-07-01T10:00:00+00:00"          # > 90 days before NOW
SA, SB, Q = "ig_a", "ig_b", "ig_q"
SOLO = ["1: woman in a pink jacket posing by a wall", "2: same woman, close up, smiling"]
DUO = ["1: woman in a pink jacket posing by a wall", "2: two women sitting in a booth"]


def day(d):
    return f"2026-11-{d:02d}T10:00:00+00:00"


def car(code, cluster, creator, likes, text=False, ready=True, kind="carousel", slides=3, posted=None, pinned=False, label=True,
        seen=SOLO):
    lab = ({"v": 1, "cluster_guess": cluster, "facts": {"on_slide_text": ["SALE"] if text else [], "slides_seen": list(seen or [])}}
           if label else None)
    return code, {"label": lab, "post": {"code": code, "kind": kind, "creator": creator, "likes": likes, "slides": slides,
                                         "posted_at": posted or day(1), "pinned": pinned,
                                         "url": f"https://www.instagram.com/p/{code}/"}, "ready": ready}


def base_cars():
    return [
        # the cluster method pool (not girls like her)
        car("A1aaaa", "CC4", "ann", 900), car("A2aaaa", "CC4", "ann", 800), car("A3aaaa", "CC4", "bea", 700),
        car("B1aaaa", "CC5", "cat", 990), car("B2aaaa", "CC5", "dee", 500), car("B3aaaa", "CC5", "cat", 400),
        car("C1aaaa", "CC6", "eve", 300), car("C2aaaa", "CC6", "fay", 200),
        # lu: closest on the map (first in map order) but only 4 usable
        car("L1pin", "CC5", "lu", 100, pinned=True), car("L2grid", "CC4", "lu", 400), car("L3old", "CC4", "lu", 9000, posted=OLD),
        car("L4off", "CC4", "lu", 600), car("L5aaa", "CC5", "lu", 300),
        # mo: next closest, 7 usable -> her world
        car("M1pin", "CC4", "mo", 50, pinned=True, posted=day(1)),
        car("M2txt", "CC4", "mo", 8000, text=True, pinned=True),          # text on a slide: never
        car("M3big", "CC5", "mo", 90000, posted=day(20)),                  # the highest reach: must not outrank the pin
        car("M4new", "new", "mo", 7000),                                    # not a confirmed cluster: never
        car("M5ph", "CC6", "mo", 6000, kind="photo", slides=1),            # the send path refuses photos
        car("M14ph", "CC4", "mo", 10, kind="photo", slides=2, posted=day(28)),   # a newest 2-image "photo" post: still refused
        car("M6duo", "CC4", "mo", 50, posted=day(25), seen=DUO),           # newest, but not her alone
        car("M7aaa", "CC4", "mo", 10, posted=day(24)), car("M8aaa", "CC5", "mo", 10, posted=day(23)),
        car("M9aaa", "CC4", "mo", 10, posted=day(22)), car("M10ns", "CC4", "mo", 10, posted=day(21), seen=[]),   # no slide words
        # ny: ring 2, 6 usable
        car("N1aaa", "CC4", "ny", 300), car("N2nrdy", "CC4", "ny", 5000, ready=False), car("N3pin", "CC4", "ny", 20, pinned=True, label=False),
        car("N4big", "CC4", "ny", 4000, slides=25),
        car("N5aaa", "CC4", "ny", 10), car("N6aaa", "CC5", "ny", 10), car("N7aaa", "CC4", "ny", 10), car("N8aaa", "CC5", "ny", 10),
        car("N9aaa", "CC4", "ny", 10),
    ]


LH = {"group": "ML17", "look": "White · Light brown · Long hair · Slim · Casual", "at": "2026-11-28T21:52:01Z",
      "girls": [{"handle": "lu", "closeness": 1.0}, {"handle": "mo", "closeness": 1.0}, {"handle": "ny", "closeness": 0.5}]}
US_OK = {"n": 10, "median": 70.0, "pass": 8}
ALL = ("ann", "bea", "cat", "dee", "eve", "fay", "lu", "mo", "ny")


def snap(cars=None, like_her="default", us=None, **over):
    cars = dict(cars or base_cars())
    if like_her == "default":
        like_her = copy.deepcopy(LH)
    s = {
        "rule_live": True, "autoloop_on": True, "profile_check": {"M1": {"passed": True, "why": "stub: passed"}},   # SWITCHON2
        "models": {"M1": {"status": "live", "scope": "auto", "persona": "everyday", "like_her": like_her}},
        "accounts": [{"id": SA, "model": "M1", "platform": "instagram", "stage": "stage_a"},
                     {"id": SB, "model": "M1", "platform": "instagram", "stage": "stage_b"},
                     {"id": Q, "model": "M1", "platform": "instagram", "stage": "qualification"}],
        "carousel": {"clusters": {"CC1": {"status": "proposed", "market_score": 99, "name": "Selfie dumps"},
                                  "CC4": {"status": "confirmed", "market_score": 78, "name": "Multi-photo dumps"},
                                  "CC5": {"status": "confirmed", "market_score": 75, "name": "Short sets"},
                                  "CC6": {"status": "confirmed", "market_score": 70, "name": "Single photo"}},
                     "labels": {c: v["label"] for c, v in cars.items() if v["label"]},
                     "posts": {c: v["post"] for c, v in cars.items()},
                     "media_ready": {c: v["ready"] for c, v in cars.items()},
                     "items": {}, "need_by_cluster": {},
                     "profiles": {"lu": {"pinned": ["L1pin"], "grid": ["L1pin", "L2grid"], "highlights": []},
                                  "mo": {"pinned": ["M1pin", "M2txt"], "grid": ["M1pin", "M2txt", "M6duo", "M7aaa"],
                                         "highlights": ["Me", "Here"]},
                                  "ny": {"pinned": ["N3pin"], "grid": ["N3pin", "N1aaa"], "highlights": []}},
                     "limits": {"max_age_days": 90, "min_slides": 2, "max_slides": 20},
                     "us_bar": 60, "creator_us": us if us is not None else {h: dict(US_OK) for h in ALL}},
        "profile_rules_in_force": {"R-FIT-LADDER": True, "R-KPI-GUIDE": False},
        "story": {"M1": {"need": {"cta_selfie": 1, "selfie": 2, "scenery_daily": 2}, "next_pick": "2026-11-29",
                         "items": {"h1:1": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie photo"}},
                                   "h1:2": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie photo"}},
                                   "h1:4": {"handle": "h1", "media_type": "image", "labels": {"format": "scenery photo"}},
                                   "h1:5": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie", "cta": {"box": 1}}}},
                         "badges": {"h1": "matches"}, "paused": []}},
    }
    s.update(over)
    return s


ON = {"on": True, "carousels": True, "stories": True}


def plan(s=None, sw=None, led=None):
    return CA.plan(s if s is not None else snap(), {"switch": sw or ON, "ledger": led or {"items": {}, "grids": {}}}, NOW)


def sends(p, part=None):
    return [d for d in p["decisions"] if d["action"] == "send" and (part is None or d["part"] == part)]


def idx(codes, c):
    return codes.index(c) if c in codes else 99


# ---- 1 one world: all 6 from ONE creator, the closest US-eligible girl with 6 usable
p = plan()
g = p["grids"].get("M1") or {}
picks = g.get("picks") or []
codes = [x["code"] for x in picks]
ok("grid has 6 picks", len(picks) == 6, codes)
ok("one world: every pick from the same creator", len({x["creator"] for x in picks}) == 1, [x["creator"] for x in picks])
ok("the closest girl with 6 usable is chosen (lu has 4: skipped; mo has 7)", g.get("world") == "mo", g.get("world"))
ok("basis: girls like her", g.get("basis") == "girls_like_her", g.get("basis"))
ok("the reason says the closer girl was skipped and why", "skipped" in str(g.get("why")) and "only 4" in str(g.get("why")), g.get("why"))
ok("pin first", codes[:1] == ["M1pin"], codes)
ok("a higher-reach post never outranks a pinned post", idx(codes, "M1pin") < idx(codes, "M3big"), codes)
ok("not ranked by reach: a newer post that presents her comes before the highest-reach one", idx(codes, "M7aaa") < idx(codes, "M3big"), codes)
ok("a post with other people on camera comes after every post of her alone", all(idx(codes, "M6duo") > idx(codes, c)
   for c in ("M7aaa", "M8aaa", "M9aaa", "M3big")), codes)
ok("the reason names the ranking signal used", "one woman on camera" in str(g.get("why")) and "never by views" in str(g.get("why")),
   g.get("why"))
for bad_code, why in (("M2txt", "text on a slide (even pinned)"), ("M4new", "not a confirmed cluster"),
                      ("M5ph", "a photo, the send path takes carousels"), ("M14ph", "a photo post even with 2 images")):
    ok(f"never picked: {why}", bad_code not in codes)
held = {h.get("code"): h.get("why") for h in g.get("held_out") or []}
ok("held-out list says why for each of her refused carousels", all(c in held for c in ("M2txt", "M4new", "M5ph", "M14ph")), held)
ok("each pick goes to its labelled confirmed cluster", all(x["cluster_id"] in ("CC4", "CC5", "CC6") for x in picks))
ok("the record keeps the next closest creators as candidates, in order", [c["handle"] for c in g.get("candidates") or []] == ["lu", "ny"],
   g.get("candidates"))
ok("candidates carry their usable counts and US reading", [c.get("usable") for c in g.get("candidates") or []] == [4, 6]
   and all(c.get("us_reading") and c.get("us_eligible") is True for c in g.get("candidates") or []), g.get("candidates"))
mir = g.get("mirror") or {}
ok("pins / highlights to mirror recorded for Elle (information only)", mir.get("pins") == ["M1pin", "M2txt"]
   and mir.get("highlights") == ["Me", "Here"] and "information" in str(mir.get("note")), mir)
ok("try number recorded", g.get("try") == 1)
jb = g.get("judged_by") or {}
ok("judged by the existing profile rules, by id", "R-FIT-LADDER" in (jb.get("rules") or []) and "R-KPI-GUIDE" in (jb.get("rules") or []), jb)
ok("judged by link taps and follows per profile visit, never failed on reach", "link taps" in str(jb.get("how"))
   and "never failed on reach" in str(jb.get("how")), jb)
ok("no pass number is copied into the grid record", not re.search(r"\d", str(jb.get("how"))), jb.get("how"))
ok("whether each profile rule is in force is read, not assumed", jb.get("in_force_now") == {"R-FIT-LADDER": True, "R-KPI-GUIDE": False}, jb)
gs = sends(p, "grid")
ok("6 grid sends, same Stage A + Stage B accounts, never Qualification",
   len(gs) == 6 and all(sorted(d["args"]["accounts"]) == [SA, SB] for d in gs), [d["args"]["accounts"] for d in gs])
ok("grid sends follow the grid order", [d["args"]["code"] for d in gs] == codes)
ok("every grid send asks for the US package", CA.GRID_COPY_MODE == "usr" and all(d["args"].get("copy_mode") == "usr" for d in gs),
   [d["args"].get("copy_mode") for d in gs])

# ---- 2 at most 3 pin slots (Instagram pins 3)
cars = base_cars() + [car("M11pin", "CC4", "mo", 1, pinned=True), car("M12pin", "CC5", "mo", 1, pinned=True),
                      car("M13pin", "CC4", "mo", 1, pinned=True)]
c2 = [x["code"] for x in plan(snap(cars=cars))["grids"]["M1"]["picks"]]
ok("3 pins lead the grid, the 4th usable pin is not a pin slot", all(c.endswith("pin") for c in c2[:3]) and sum(1 for c in c2 if c.endswith("pin")) <= 4, c2)

# ---- 3 strict US: a creator with no reading, or under the bar, is never her world
for name, us_mo in (("no reading", None), ("under the bar", {"n": 12, "median": 52.0, "pass": 3})):
    us = {h: dict(US_OK) for h in ALL}
    if us_mo is None:
        us.pop("mo")
    else:
        us["mo"] = us_mo
    g = plan(snap(us=us))["grids"].get("M1") or {}
    ok(f"US {name}: mo is skipped, the next eligible girl with 6 (ny) is her world", g.get("world") == "ny", (g.get("world"), g.get("why")))
    ok(f"US {name}: the reason counts the creators skipped on the US gate", "1 closer creator(s) skipped on the US gate" in str(g.get("why")),
       g.get("why"))
    lk = {r["handle"]: r for r in g.get("looked") or []}
    ok(f"US {name}: her reading and eligibility are on the record", lk.get("mo", {}).get("us_eligible") is False, lk.get("mo"))
g = plan(snap(us={}))["grids"].get("M1")
p = plan(snap(us={}))
ok("no US reading for anyone: no world and no fallback grid (never guessed)", not g and any("of 6" in h["why"] for h in p["holds"]), p["holds"])
s = snap()
s["carousel"]["us_bar"] = None
ok("bar unreadable: no grid at all", not plan(s)["grids"].get("M1"))
us = {h: dict(US_OK) for h in ALL}
us.pop("cat")
g = plan(snap(like_her=None, us=us))["grids"].get("M1") or {}
ok("fallback is strict too: a creator with no US reading is never a grid source", "cat" not in [x["creator"] for x in g.get("picks") or []],
   [x["creator"] for x in g.get("picks") or []])

# ---- 4 never mix two creators: no single girl with 6 -> the cluster method, "mixed, no single world"
cars = [c for c in base_cars() if c[0] not in ("M7aaa", "M8aaa", "N5aaa")]      # mo 5, ny 5, lu 4
g = plan(snap(cars=cars))["grids"].get("M1") or {}
ok("no single girl with 6: never a world from two girls", g.get("basis") == "clusters" and not g.get("world"), (g.get("basis"), g.get("world")))
ok("no single world: the reason says 'mixed, no single world'", "mixed, no single world" in str(g.get("why")), g.get("why"))
ok("no single world: 6 by the cluster method, round robin by market score",
   [x["cluster_id"] for x in g.get("picks") or []] == ["CC4", "CC5", "CC6", "CC4", "CC5", "CC6"], [x["cluster_id"] for x in g.get("picks") or []])
ok("cluster method still checks the send path (no old, photo or 25-slide source)",
   not {"L3old", "M5ph", "N4big"} & {x["code"] for x in g.get("picks") or []}, [x["code"] for x in g.get("picks") or []])

# ---- 5 no neighbourhood at all: the cluster method, said so
for name, lh in (("none", None), ("error", {"error": "map unreadable"}), ("no girls", {"group": "ML9", "girls": [], "at": "2026-11-28T21:00:00Z"})):
    g = plan(snap(like_her=lh))["grids"].get("M1") or {}
    ok(f"no neighbourhood ({name}): 6 by the cluster method", g.get("basis") == "clusters" and len(g.get("picks") or []) == 6, g.get("basis"))
    ok(f"no neighbourhood ({name}): the reason says no girls like her and no single world",
       "girls like her" in str(g.get("why")) and "mixed, no single world" in str(g.get("why")), g.get("why"))
plain = [c for c in base_cars() if c[1]["post"]["creator"] not in ("lu", "mo", "ny")]
p = plan(snap(cars=plain, like_her=None))
ok("no neighbourhood, all US-eligible: same picks as the cluster method before", [x["code"] for x in p["grids"]["M1"]["picks"]]
   == [x["code"] for x in CA.pick_grid(snap(cars=plain)["carousel"])[0]])

# ---- 6 stale map: the grid waits
lh = copy.deepcopy(LH)
lh["at"] = "2026-11-10T00:00:00Z"
p = plan(snap(like_her=lh))
ok("stale map: no grid recorded, no grid sends", not p["grids"].get("M1") and not sends(p, "grid"))
ok("stale map: a hold that names the age", any(h["part"] == "grid" and "days old" in h["why"] for h in p["holds"]), p["holds"])
lh["at"] = None
p = plan(snap(like_her=lh))
ok("map with no time: waits", not p["grids"].get("M1") and any("no time" in h["why"] for h in p["holds"]), p["holds"])

# ---- 7 under 6 even with the fallback: no grid, a hold
cars = [c for c in base_cars() if c[0] in ("L1pin", "M1pin", "A1aaaa")]
p = plan(snap(cars=cars))
ok("total under 6: no partial grid", not p["grids"].get("M1") and not sends(p, "grid"))
ok("total under 6: a hold with the count", any(h["part"] == "grid" and "of 6" in h["why"] for h in p["holds"]), p["holds"])

# ---- 8 later tries: the pick takes try number N and skips creators already used; capped (TARGET 3)
car_ = snap()["carousel"]
pk, why, rec = CA.pick_first_grid(car_, LH, NOW, try_n=2, used=["mo"])
ok("try 2, mo used: the next world is ny (lu still short)", bool(rec) and rec.get("world") == "ny" and rec.get("try") == 2
   and {x["creator"] for x in pk} == {"ny"}, (why, rec and rec.get("world")))
ok("try 2: a used creator is listed as used, never a candidate", bool(rec) and "mo" not in [c["handle"] for c in rec.get("candidates") or []]
   and rec.get("used_before") == ["mo"], rec and rec.get("candidates"))
pk, why, rec = CA.pick_first_grid(car_, LH, NOW, try_n=3, used=["mo", "ny"])
ok("try 3, mo + ny used: no single world left -> cluster method, said so", bool(rec) and rec.get("basis") == "clusters"
   and "mixed, no single world" in rec.get("why"), (why, rec))
ok("world try cap is a TARGET of 3", CA.WORLD_TRY_CAP == 3)
pk, why, rec = CA.pick_first_grid(car_, LH, NOW, try_n=4, used=["mo", "ny", "lu"])
ok("try 4: refused, '3 worlds tried, owner decision needed'", not pk and rec is None and why == "3 worlds tried, owner decision needed", why)

# ---- 9 a recorded grid is never re-planned, even when the map changes
led = {"items": {}, "grids": {"M1": {"picks": [{"n": i + 1, "cluster_id": "CC4", "code": c, "via": "clusters"} for i, c in
                                                enumerate(["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"])],
                                     "accounts": [SA, SB], "basis": "clusters", "planned_at": "2026-11-20T00:00:00Z"}}}
p = plan(led=led)
ok("recorded grid kept as it was", [x["code"] for x in p["grids"]["M1"]["picks"]] == ["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"])

# ---- 10 already sent by a person: never re-sent
s = snap()
s["carousel"]["items"]["M1pin"] = {"status": "queued", "sent_by": "Elle", "cluster": "CC4"}
c9 = [x["code"] for x in plan(s)["grids"]["M1"]["picks"]]
ok("a carousel a person already sent is not picked", "M1pin" not in c9, c9)

# ---- 11 weekly need after the grid: unchanged cluster method, no US package flag
led2 = copy.deepcopy(led)
for c in ["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"]:
    led2["items"][f"carousel:{c}"] = {"status": "sent"}
s = snap()
s["carousel"]["need_by_cluster"] = {"CC6": 1}
w = sends(plan(s, led=led2), "carousel_week")
ok("week need 1 after the grid: one send from that cluster, mode left to the send path",
   len(w) == 1 and w[0]["args"]["cluster"] == "CC6" and not w[0]["args"].get("copy_mode"), w)

# ---- 12 the US package: only through the send path; a grid send without it is impossible
called = []
stub = types.ModuleType("carousel_sourcing")
stub.send = lambda code, person, words="", dry=False, now=None, cluster=None, accounts=None: called.append(code)
sys.modules["carousel_sourcing"] = stub
try:
    REAL_SEND_CAROUSEL({"code": "M1pin", "cluster": "CC4", "accounts": [SA], "copy_mode": "usr"})
    ok("send path without the US package hook: refused", False)
except LookupError as exc:
    ok("send path without the US package hook: refused (LookupError = recorded refused) and never called", not called and "US package" in str(exc), str(exc))
stub.send = lambda code, person, words="", dry=False, now=None, cluster=None, accounts=None, copy_mode=None: called.append((code, copy_mode))
REAL_SEND_CAROUSEL({"code": "M1pin", "cluster": "CC4", "accounts": [SA], "copy_mode": "usr"})
ok("send path with the hook: called with copy_mode usr", called == [("M1pin", "usr")], called)
sys.modules.pop("carousel_sourcing", None)
Path(TMP, "content_autopilot.json").write_text(json.dumps(ON))
real_plan = CA.plan


def direct_plan(snap_, state, now):
    out = real_plan(snap_, state, now)
    for d in out["decisions"]:
        if d["part"] == "grid":
            d["args"].pop("copy_mode", None)          # as if something planned a direct copy
    return out


CA.plan = direct_plan
dc = []
r = CA.run(dry=False, gather=lambda now: snap(), send_carousel=lambda a: dc.append(a), send_story=_trip, now=NOW)
CA.plan = real_plan
ok("a grid send in direct-copy mode is impossible: nothing reaches the sender", not dc and not r.get("sent"), (dc, r.get("sent")))
ok("a grid send in direct-copy mode: a hold says so", any("without the US package" in h["why"] for h in r.get("holds") or []), r.get("holds"))
Path(TMP, "content_autopilot_ledger.json").unlink()

# ---- 13 Stories: never sent by the machine, whatever the switch says
ok("owner note: STORIES_BY_MACHINE is False", getattr(CA, "STORIES_BY_MACHINE", True) is False)
ok("defaults: stories off", CA.DEFAULTS.get("stories") is False)
ok("switch file stories true still reads off", CA.switch()["stories"] is False and CA.switch()["carousels"] is True)
p = plan(sw=ON)
ok("plan with stories on: no Story decision at all", not [d for d in p["decisions"] if d["part"] == "story"])
calls = []


def fake_car(args):
    calls.append(("c", args["code"]))
    return {"ok": True}


def story_trip(args):
    calls.append(("s", args.get("item_id")))
    raise AssertionError("the machine tried to send a Story")


CA.run(dry=False, gather=lambda now: snap(), send_carousel=fake_car, send_story=story_trip, now=NOW)
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
ok("live run with every switch on: 6 carousel sends, 0 Story sends", [c[0] for c in calls].count("c") == 6
   and not [c for c in calls if c[0] == "s"], calls)
ok("ledger has no Story key", not [k for k in L["items"] if k.startswith("story:")], list(L["items"]))
ok("ledger grid records world, candidates, mirror, judged_by", L["grids"]["M1"].get("world") == "mo" and L["grids"]["M1"].get("candidates")
   and L["grids"]["M1"].get("mirror") and L["grids"]["M1"].get("judged_by"))
fake_sin = types.ModuleType("story_inspo")
fake_sin.send = lambda *a, **k: (_ for _ in ()).throw(AssertionError("story_inspo.send reached"))
sys.modules["story_inspo"] = fake_sin
try:
    CA.real_send_story({"item_id": "h1:1", "purpose": "selfie", "model": "M1"})
    ok("real_send_story refuses", False)
except PermissionError as exc:
    ok("real_send_story refuses with the owner's words", "Elle" in str(exc), str(exc))
except AssertionError as exc:
    ok("real_send_story refuses", False, str(exc))
finally:
    sys.modules.pop("story_inspo", None)
Path(TMP, "content_autopilot.json").write_text(json.dumps({"on": True, "carousels": False, "stories": True}))
r = CA.run(dry=False, gather=lambda now: _trip(), send_carousel=_trip, send_story=_trip, now=NOW)
ok("stories-only switch: run refuses before reading anything", bool(r.get("refused")) and not r.get("sent"), r)

# ---- 14 nothing in this module approves or posts (its code, read as code)
tree = ast.parse(MOD.read_text(encoding="utf-8"))
imports, alias = set(), {}
for n in ast.walk(tree):
    if isinstance(n, ast.Import):
        for a in n.names:
            imports.add(a.name.split(".")[0])
            alias[a.asname or a.name] = a.name
    elif isinstance(n, ast.ImportFrom):
        imports.add((n.module or "").split(".")[0])
ALLOWED = {"__future__", "fcntl", "json", "os", "re", "inspect", "statistics", "sys", "datetime", "pathlib", "autopilot_scope",
           "carousel_labels", "carousel_plan", "carousel_sourcing", "models", "post_accounts", "iterate_view", "autoloop", "story_inspo",
           "story_sources", "repost_pipeline", "sheet_picks", "cluster_bank", "source_video_fit",
           "pmf_ladder",   # SWITCHON2: the one judge of the profile check, read only
           "provider_health"}   # CARHOOKS: the Higgsfield / WaveSpeed reading, read only
ok("imports only read modules and the carousel send path", imports <= ALLOWED, sorted(imports - ALLOWED))
attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
FORBID = {"approve", "approve_item", "set_ok", "mark_ok", "publish", "post", "post_now", "queue_post", "schedule_post", "zernio_post",
          "decide", "review_set", "content_ok", "unsend", "skip_item", "create_job", "add_job", "wake", "bridge_draft_job", "_write"}
ok("calls no approve / post / review / job / wake / store-write path", not (attrs & FORBID), sorted(attrs & FORBID))
used = {}
for n in ast.walk(tree):
    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in alias:
        used.setdefault(alias[n.value.id], set()).add(n.attr)
ok("carousel_sourcing: only reads + send", used.get("carousel_sourcing", set()) <= {"load", "_posts", "media_state", "needed_by_cluster",
                                                                                    "send", "Refused", "MAX_AGE_DAYS", "MIN_SLIDES",
                                                                                    "MAX_SLIDES"}, used.get("carousel_sourcing"))
ok("story_inspo: reads only, never send", "send" not in used.get("story_inspo", set()), used.get("story_inspo"))
ok("repost_pipeline: the read-only Story plan only", used.get("repost_pipeline", set()) <= {"stories_plan"}, used.get("repost_pipeline"))
# C-CS05 / A31 (carousel2-1202): cluster_bank is read for the production bar (LANG_MIN + source_us_ok), never written
ok("source_video_fit / cluster_bank: read only", used.get("source_video_fit", set()) <= {"load"} and used.get("cluster_bank", set()) <= {"LANG_MIN", "source_us_ok"},
   (used.get("source_video_fit"), used.get("cluster_bank")))
src = MOD.read_text(encoding="utf-8")
ok("no 'approved' status is ever written", '"approved"' not in src and "'approved'" not in src)

print(f"\n{len(bad)} failed" if bad else "\nall passed")
sys.exit(1 if bad else 0)
