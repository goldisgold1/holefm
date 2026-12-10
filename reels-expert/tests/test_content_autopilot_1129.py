"""ap1129 CS: the carousel + Story autopilot (core/content_autopilot.py) is OFF by default and, when switched on, sends sorted carousel
sources and Story items on through the EXISTING send paths, inside every existing stop. Temp state, stub snapshots and FAKE senders
only: the real send paths are replaced by tripwires that fail the test if anything reaches them. Nothing live is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_content_autopilot_1129.py"""
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="cap-")
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = TMP
import content_autopilot as CA  # noqa: E402

bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


def _trip(*a, **k):
    raise AssertionError("a REAL send path was reached from a test")


CA.real_send_carousel = _trip
CA.higgsfield_gate = lambda now: None   # CARHOOKS: Higgsfield reads usable in these stub runs (its own tests: test_carhooks_1129)
CA.real_send_story = _trip
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
SA, SB, Q, FB = "ig_a", "ig_b", "ig_q", "fb_1"


def car(code, cluster, creator, likes, text=False, ready=True, kind="carousel"):
    return code, {"label": {"v": 1, "cluster_guess": cluster, "facts": {"on_slide_text": ["SALE"] if text else []}},
                  "post": {"code": code, "kind": kind, "creator": creator, "likes": likes, "slides": 3,
                           "url": f"https://www.instagram.com/p/{code}/"},
                  "ready": ready}


def snap(**over):
    cars = dict([
        car("A1aaaa", "CC4", "ann", 900), car("A2aaaa", "CC4", "ann", 800), car("A3aaaa", "CC4", "bea", 700),
        car("B1aaaa", "CC5", "cat", 990), car("B2aaaa", "CC5", "dee", 500), car("B3aaaa", "CC5", "cat", 400),
        car("C1aaaa", "CC6", "eve", 300), car("C2aaaa", "CC6", "fay", 200),
        car("T1aaaa", "CC5", "gil", 5000, text=True),          # text on a slide: never
        car("N1aaaa", "CC5", "hal", 4000, ready=False),        # slides not on the server
        car("P1aaaa", "CC1", "ivy", 6000),                     # a proposed cluster: never
    ])
    s = {
        "rule_live": True, "autoloop_on": True, "profile_check": {"M1": {"passed": True, "why": "stub: passed"}},   # SWITCHON2
        "models": {"M1": {"status": "live", "scope": "auto", "persona": "everyday"},
                   "M2": {"status": "draft", "scope": "auto", "persona": None}},
        "accounts": [{"id": SA, "model": "M1", "platform": "instagram", "stage": "stage_a"},
                     {"id": SB, "model": "M1", "platform": "instagram", "stage": "stage_b"},
                     {"id": Q, "model": "M1", "platform": "instagram", "stage": "qualification"},
                     {"id": FB, "model": "M1", "platform": "facebook", "stage": "bonus"}],
        "carousel": {"clusters": {"CC1": {"status": "proposed", "market_score": 99, "name": "Selfie dumps"},
                                  "CC4": {"status": "confirmed", "market_score": 78, "name": "Multi-photo dumps"},
                                  "CC5": {"status": "confirmed", "market_score": 75, "name": "Short sets"},
                                  "CC6": {"status": "confirmed", "market_score": 70, "name": "Single photo"}},
                     "labels": {c: v["label"] for c, v in cars.items()},
                     "posts": {c: v["post"] for c, v in cars.items()},
                     "media_ready": {c: v["ready"] for c, v in cars.items()},
                     "items": {},
                     "need_by_cluster": {},
                     # ap1129 GRID: grid sources need a US reading that passes R-SOURCE-US (owner Nov 29, strict US)
                     "us_bar": 60, "creator_us": {h: {"n": 5, "median": 70.0, "pass": 4}
                                                  for h in ("ann", "bea", "cat", "dee", "eve", "fay", "gil", "hal", "ivy")}},
        "story": {"M1": {"need": {"cta_selfie": 0, "selfie": 2, "scenery_daily": 2}, "next_pick": "2026-11-29",
                         "items": {
                             "h1:1": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie photo"}},
                             "h1:2": {"handle": "h1", "media_type": "image", "labels": {"format": "mirror selfie photo"}},
                             "h1:3": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie photo"}},
                             "h1:4": {"handle": "h1", "media_type": "image", "labels": {"format": "scenery photo"}},
                             "h1:5": {"handle": "h1", "media_type": "video", "labels": {"format": "scenery video"}},
                             "h1:6": {"handle": "h1", "media_type": "image", "labels": {"format": "scenery photo", "overlay_text": "hi"}},
                             "h1:7": {"handle": "h2", "media_type": "image", "labels": {"format": "scenery photo"}},   # differs
                             "h1:8": {"handle": "h1", "media_type": "image",
                                      "labels": {"format": "selfie photo", "persona_fit": {"persona": "everyday", "fit": "no"}}},
                             "h2:1": {"handle": "h2", "media_type": "image", "labels": {"format": "selfie photo"}},   # differs
                             "h3:1": {"handle": "h3", "media_type": "image",                                          # no card,
                                      "labels": {"format": "selfie photo", "persona_fit": {"persona": "everyday", "fit": "yes"}}},
                             "hp:1": {"handle": "hp", "media_type": "image", "labels": {"format": "selfie photo"}},   # paused
                             "h1:9": {"handle": "h1", "media_type": "image", "labels": {"format": "selfie photo"},
                                      "sent": {"by": "Elle", "purpose": "selfie"}},
                         },
                         "badges": {"h1": "matches", "h2": "differs", "h3": "no_card", "hp": "matches"},
                         "paused": ["hp"]}},
    }
    for k, v in over.items():
        s[k] = v
    return s


ON = {"on": True, "carousels": True, "stories": True}


def plan(s=None, sw=None, led=None):
    return CA.plan(s or snap(), {"switch": sw or ON, "ledger": led or {"items": {}, "grids": {}}}, NOW)


def sends(p, part=None):
    return [d for d in p["decisions"] if d["action"] == "send" and (part is None or d["part"] == part)]


def wsw(obj):
    Path(TMP, "content_autopilot.json").write_text(obj if isinstance(obj, str) else json.dumps(obj))


# ---- 1 the switch: off unless exactly true; run refuses before reading anything
for name, val in (("missing", None), ("garbage", "{not json"), ("string true", {"on": "true", "carousels": True}),
                  ("on false", {"on": False, "carousels": True, "stories": True}),
                  ("parts off", {"on": True})):
    p = Path(TMP, "content_autopilot.json")
    if p.exists():
        p.unlink()
    if val is not None:
        wsw(val)
    sw = CA.switch()
    r = CA.run(dry=False, gather=lambda now: _trip(), send_carousel=_trip, send_story=_trip, now=NOW)
    ok(f"switch {name}: reads off, run refuses, nothing called", (not (sw["on"] and (sw["carousels"] or sw["stories"])))
       and bool(r.get("refused")) and not r.get("sent"), r)
ok("defaults are off", CA.DEFAULTS == {"on": False, "carousels": False, "stories": False, "persona_grid": False})   # storycar-1203

# ---- 2 the first grid: 6, confirmed clusters only, best score first, round robin, best source first, creators spread
p = plan()
g = p["grids"].get("M1") or {}
picks = g.get("picks") or []
ok("grid has 6 picks", len(picks) == 6, picks)
ok("grid round robin by market score", [x["cluster_id"] for x in picks] == ["CC4", "CC5", "CC6", "CC4", "CC5", "CC6"],
   [x["cluster_id"] for x in picks])
codes = [x["code"] for x in picks]
ok("grid best source first, a new creator before a repeat", codes[:3] == ["A1aaaa", "B1aaaa", "C1aaaa"] and codes[3] == "A3aaaa"
   and codes[4] == "B2aaaa", codes)
ok("never a source with text on a slide", "T1aaaa" not in codes)
ok("never a source whose slides are not on the server", "N1aaaa" not in codes)
ok("never a proposed cluster", "P1aaaa" not in codes)
ok("each source once", len(set(codes)) == 6)
gs = sends(p, "grid")
ok("6 grid sends", len(gs) == 6, len(gs))
ok("same grid on every Stage A and Stage B account, never Qualification or Facebook",
   all(sorted(d["args"]["accounts"]) == [SA, SB] for d in gs), [d["args"]["accounts"] for d in gs])
ok("send keys are once-only keys", all(d["key"] == f"carousel:{d['args']['code']}" for d in gs))
ok("draft model gets nothing", "M2" not in p["grids"] and not [d for d in p["decisions"] if d["model"] == "M2"])

# ---- 3 short of 6: no partial grid, a hold with the reason
s = snap()
for c in ("A2aaaa", "A3aaaa", "B2aaaa", "B3aaaa", "C2aaaa"):
    s["carousel"]["media_ready"][c] = False
p = plan(s)
ok("short of 6: no grid sends", not sends(p, "grid"))
ok("short of 6: a hold with the reason", any(h["model"] == "M1" and h["part"] == "grid" and "of 6" in h["why"] for h in p["holds"]),
   p["holds"])

# ---- 4 gates: each one alone stops every send and says why
for name, mut, word in (("rule not in force", lambda s: s.update(rule_live=False), "rule"),
                        ("Autopilot master off", lambda s: s.update(autoloop_on=False), "Autopilot"),
                        ("profile stage manual", lambda s: s["models"]["M1"].update(scope="manual"), "manual")):
    s = snap()
    mut(s)
    p = plan(s)
    ok(f"gate {name}: nothing is sent", not sends(p))
    ok(f"gate {name}: the reason is given", any(word in w for d in p["decisions"] for w in d["why"]),
       [d["why"] for d in p["decisions"]][:2])
p = plan(sw={"on": True, "carousels": False, "stories": True})
# ap1129 GRID (owner Nov 29): Stories are never sent by the machine, so a carousels-off switch plans no send at all
ok("carousels part off: no carousel sends, and no Story sends (Stories by Elle)", not sends(p, "grid") and not sends(p, "story"))
p = plan(sw={"on": True, "carousels": True, "stories": False})
ok("stories part off: no Story sends", not sends(p, "story") and sends(p, "grid"))
s = snap(accounts=[{"id": Q, "model": "M1", "platform": "instagram", "stage": "qualification"}])
p = plan(s)
ok("no Stage A account yet: no grid, no hold (it waits)", not p["grids"].get("M1") and not sends(p, "grid")
   and not any(h["part"] == "grid" for h in p["holds"]))

# ---- 5 already sent by a person: never sent again, not counted twice
s = snap()
s["carousel"]["items"]["A1aaaa"] = {"status": "queued", "sent_by": "Elle", "cluster": "CC4"}
p = plan(s)
ok("a source a person already sent is not re-sent", "A1aaaa" not in [d["args"]["code"] for d in sends(p, "grid")])

# ---- 6 the grid is recorded once and never re-planned; a later account is a hold (hook), not a new grid
led = {"items": {}, "grids": {"M1": {"picks": [{"n": i + 1, "cluster_id": "CC4", "code": c} for i, c in
                                                enumerate(["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"])],
                                     "accounts": [SB], "planned_at": "2026-11-20T00:00:00Z"}}}
p = plan(led=led)
ok("recorded grid is kept as it was", [x["code"] for x in p["grids"]["M1"]["picks"]] ==
   ["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"])
ok("a new Stage A account on a recorded grid is a hold naming the missing step",
   any(h["part"] == "grid" and SA in h["why"] for h in p["holds"]), p["holds"])

# ---- 7 weekly carousel need: filled after the grid is sent, from the next best sources, never above the need
led2 = copy.deepcopy(led)
led2["grids"]["M1"]["accounts"] = [SA, SB]
for c in ["A1aaaa", "A2aaaa", "A3aaaa", "B1aaaa", "B2aaaa", "B3aaaa"]:
    led2["items"][f"carousel:{c}"] = {"status": "sent"}
s = snap()
s["carousel"]["need_by_cluster"] = {"CC6": 1, "CC5": 0}
p = plan(s, led=led2)
w = sends(p, "carousel_week")
ok("week need 1: exactly one send, from that cluster, not a grid source", len(w) == 1 and w[0]["args"]["cluster"] == "CC6"
   and w[0]["args"]["code"] not in [x["code"] for x in led["grids"]["M1"]["picks"]], w)
p = plan(snap(), led=led2)
ok("no week need: no week sends", not sends(p, "carousel_week"))
s = snap()
s["carousel"]["need_by_cluster"] = {"CC6": 3}
p = plan(s)
ok("week need waits while the grid is not sent", not sends(p, "carousel_week"))
led3 = copy.deepcopy(led2)
led3["items"]["carousel:C2aaaa"] = {"status": "sent", "part": "carousel_week", "args": {"code": "C2aaaa", "cluster": "CC6"}}
s = snap()
s["carousel"]["need_by_cluster"] = {"CC6": 1}      # the store has not caught up with the autopilot's own send yet
p = plan(s, led=led3)
ok("stale need: an own send the store does not show yet still counts (no second send)", not sends(p, "carousel_week"),
   sends(p, "carousel_week"))

# ---- 8 Stories: ap1129 GRID (owner Nov 29) the machine never plans a Story send; the pure pool helper (information for Elle) keeps
#      its filters: type, positioning match, never 'does not fit', paused, videos, overlay text, already sent
p = plan()
ok("no Story send is planned, even with every switch on and a Story need", not sends(p, "story")
   and not [d for d in p["decisions"] if d["part"] == "story"])
pool = CA.story_pool(snap()["story"]["M1"], "everyday")
ok("pool: selfies from matching creators only", sorted(pool["selfie"]) == ["h1:1", "h1:2", "h1:3", "h3:1"], pool)
ok("pool: scenery = pictures without overlay text only (video and overlay text out)", pool["scenery_daily"] == ["h1:4"], pool)
allp = [i for v in pool.values() for i in v]
ok("pool: never a 'does not fit' item", "h1:8" not in allp)
ok("pool: never a creator whose positioning differs", "h2:1" not in allp and "h1:7" not in allp)
ok("pool: never a paused creator", "hp:1" not in allp)
ok("pool: never an item already sent", "h1:9" not in allp)
s = snap()
s["story"]["M1"]["items"] = {k: v for k, v in s["story"]["M1"]["items"].items() if k.startswith(("h3", "h2"))}
ok("pool: a labelled fit-yes item for her persona counts even without a card",
   CA.story_pool(s["story"]["M1"], "everyday")["selfie"] == ["h3:1"])

# ---- 9 once only, recorded before the call; uncertain is never re-sent; a refusal is recorded and held
wsw(ON)
calls = []


def fake_car(args):
    calls.append(("c", args["code"]))
    rec = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())["items"][f"carousel:{args['code']}"]
    assert rec["status"] == "uncertain", "the record must be written BEFORE the call"
    return {"ok": True}


def fake_story(args):
    calls.append(("s", args["item_id"]))
    return {"ok": True}


r = CA.run(dry=False, gather=lambda now: snap(), send_carousel=fake_car, send_story=fake_story, now=NOW)
ok("live run: 6 carousel sends + 0 Story sends (Stories by Elle, owner Nov 29)", len([c for c in calls if c[0] == "c"]) == 6 and
   len([c for c in calls if c[0] == "s"]) == 0, calls)
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
ok("ledger: every send is 'sent'", all(v["status"] == "sent" for v in L["items"].values()) and len(L["items"]) == 6)
ok("ledger: the grid is recorded with its accounts", sorted(L["grids"]["M1"]["accounts"]) == [SA, SB])
n0 = len(calls)
CA.run(dry=False, gather=lambda now: snap(), send_carousel=fake_car, send_story=fake_story, now=NOW)
ok("second run sends nothing (once only)", len(calls) == n0, calls[n0:])

Path(TMP, "content_autopilot_ledger.json").unlink()


def boom(args):
    raise TimeoutError("bridge slow")


r = CA.run(dry=False, gather=lambda now: snap(), send_carousel=boom, send_story=fake_story, now=NOW)
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
unc = [k for k, v in L["items"].items() if v["status"] == "uncertain"]
ok("a doubtful send stays uncertain and stops the run", len(unc) == 1 and r.get("stopped"), (unc, r.get("stopped")))
calls.clear()
CA.run(dry=False, gather=lambda now: snap(), send_carousel=fake_car, send_story=fake_story, now=NOW)
ok("the uncertain one is never re-sent", unc[0].split(":", 1)[1] not in [c[1] for c in calls], calls)

Path(TMP, "content_autopilot_ledger.json").unlink()


def no_person(args):
    raise PermissionError("sign in to hole.fm as Vincent or Elle")


r = CA.run(dry=False, gather=lambda now: snap(), send_carousel=no_person, send_story=no_person, now=NOW)
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
ok("a send path that refuses the autopilot: recorded refused, never uncertain",
   L["items"] and all(v["status"] == "refused" for v in L["items"].values()), L["items"])
ok("the refusal is a hold with the reason", any("Vincent or Elle" in h["why"] for h in L.get("holds") or []), L.get("holds"))

# ---- 10 dry run writes nothing, even with the switch on
d2 = tempfile.mkdtemp(prefix="cap-dry-")
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = d2
CA.STATE = Path(d2)
Path(d2, "content_autopilot.json").write_text(json.dumps(ON))
before = sorted(os.listdir(d2))
r = CA.run(dry=True, gather=lambda now: snap(), send_carousel=_trip, send_story=_trip, now=NOW)
ok("dry run: plans, sends nothing, writes nothing", sends(r) and not r.get("sent") and sorted(os.listdir(d2)) == before,
   sorted(os.listdir(d2)))

# ---- 11 unreadable ledger: nothing is sent until a person looks
Path(d2, "content_autopilot_ledger.json").write_text("{broken")
r = CA.run(dry=False, gather=lambda now: snap(), send_carousel=_trip, send_story=_trip, now=NOW)
ok("broken ledger: run refuses", bool(r.get("refused")) and not r.get("sent"), r.get("refused"))

print(f"\n{len(bad)} failed" if bad else "\nall passed")
sys.exit(1 if bad else 0)
