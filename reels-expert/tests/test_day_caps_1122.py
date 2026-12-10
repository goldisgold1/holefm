"""daycaps-1122 (Vincent Nov 22: "i see alot of task pile up for both me and elle like 17 task a day how we manage it", "yeah when
whoever autoplan it need to divide itself and elle and i can go to the war map and move it around if needed", "task are being plan
really small time", "If its a daily workflow just have 1 recurring block ... then the heist task / tasks are those 30 minutes at least",
"yeah now improve and bulletproof it"). Pure tests of core/day_shape.plan_week / check_plan (no live state is read or written)."""
import json
import os
import random
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="day_shape_test_"))
os.environ["DAY_SHAPE_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT / "core"))
import day_shape as DS  # noqa: E402

fails = 0


def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else str(got)[:600])
    fails += 0 if c else 1


SUN = date(2026, 11, 22)
DAYS7 = [(SUN.toordinal() + i) for i in range(7)]
CAP = DS.caps({"extras_vincent": 2, "extras_elle": 4, "min_block_min": 30, "top3_min": 60, "horizon_days": 7})


def ds(i):
    return date.fromordinal(SUN.toordinal() + i).isoformat()


def day(i, walls=None, work=True, wins=((9 * 60, 11 * 60 + 30), (14 * 60 + 15, 18 * 60 + 30)), flow=60, fstart=None, fallback=False):
    return {"date": ds(i), "work": work, "windows": [list(w) for w in wins], "wake": 4 * 60, "bed": 20 * 60, "sleep_fallback": fallback,
            "walls": walls or [], "flow": {"minutes": flow, "steps": [{"id": "decide"}], **({"start": fstart} if fstart else {})}}


def week(**k):
    return [day(i, **k) for i in range(7)]


def task(n, d=0, **k):
    return {"key": f"wt:t{n}", "title": f"Task {n}", "day": ds(d) if d is not None else None, **k}


def run(person, tasks, days=None, pins=None, top3=None, cap=CAP):
    days = days or week()
    p = DS.plan_week(person, SUN, tasks, days, cap, pins, top3)
    br, fl = DS.check_plan(person, p, tasks, days, cap, pins)
    return p, br, fl


def where(p, key):
    out = [d for d, r in p["days"].items() for b in r["blocks"] if b.get("key") == key]
    out += ["later" for r in p["later"] if r["key"] == key]
    return out


def tasks_on(p, d):
    return [b for b in p["days"][ds(d)]["blocks"] if b["kind"] in ("task", "top3")]


# ---- 1. a day over the cap spreads to the next free day
ts = [task(i, 0) for i in range(5)]
p, br, _ = run("Vincent", ts)
check("over cap: today keeps 2 (Vincent's cap)", len(tasks_on(p, 0)) == 2, [b["title"] for b in tasks_on(p, 0)])
check("over cap: the rest go to Mon then Tue", len(tasks_on(p, 1)) == 2 and len(tasks_on(p, 2)) == 1, p["days"])
check("over cap: no breaks", br == [], br)
pe, bre, _ = run("Elle", [dict(t) for t in ts])
check("Elle's cap is 4", len(tasks_on(pe, 0)) == 4 and len(tasks_on(pe, 1)) == 1 and bre == [], pe["days"][ds(0)])

# ---- 2. earliest due first; never before its own day; never past its deadline
ts = [task(1, 0), task(2, 0), task(3, 0, due=ds(0))]
p, br, _ = run("Vincent", ts)
check("deadline today goes first", "wt:t3" in [b["key"] for b in tasks_on(p, 0)], tasks_on(p, 0))
ts = [task(1, 0), task(2, 0), task(3, 0, due=ds(0))]
p, br, _ = run("Vincent", ts, pins={"wt:t1": {"day": ds(0), "start": "09:00", "end": "10:00"}, "wt:t2": {"day": ds(0), "start": "15:00", "end": "16:00"}})
check("no room before the deadline -> Later + a decision, never past it", where(p, "wt:t3") == ["later"] and any(x["code"] == "deadline" for x in p["decisions"]), p)
check("... and no break (deadline kept, cap kept)", br == [], br)
p, br, _ = run("Vincent", [task(1, 3)])
check("a task is never planned before its own day", where(p, "wt:t1") == [ds(3)], where(p, "wt:t1"))

# ---- 3. a person's own move is never overridden
ts = [task(i, 0) for i in range(4)]
pins = {"wt:t3": {"day": ds(0), "start": "16:00", "end": "16:45"}}
p, br, _ = run("Vincent", ts, pins=pins)
b = next(b for b in tasks_on(p, 0) if b.get("key") == "wt:t3")
check("own move kept at its time", (b["start"], b["end"], b.get("pinned")) == ("16:00", "16:45", True), b)
check("own move counts toward the cap (2 today)", len(tasks_on(p, 0)) == 2 and br == [], tasks_on(p, 0))
pins = {"wt:t0": {"day": ds(4), "start": "10:00", "end": "11:00"}}
p, br, _ = run("Vincent", [task(0, 0)], pins=pins)
check("moved to a later day stays there (not pulled back to today)", where(p, "wt:t0") == [ds(4)] and br == [], where(p, "wt:t0"))
bad = json.loads(json.dumps(p))
for b in bad["days"][ds(4)]["blocks"]:
    if b.get("key") == "wt:t0":
        b["start"] = "12:00"
check("invariant: a re-timed own move is a break", any(x["code"] == "moved" for x in DS.check_plan("Vincent", bad, [task(0, 0)], week(), CAP, pins)[0]))

# ---- 4. bot task: today's one insert (planflow-1122, was Later); Top 3 from COS / Rosie can promote it
bot = {"key": "it:bot1", "title": "Send carousels to their clusters", "day": ds(0), "bot": True, "by": "carousel sourcing"}
p, br, _ = run("Elle", [bot])
check("bot item -> today's insert slot", where(p, "it:bot1") == [ds(0)] and br == [], (where(p, "it:bot1"), p["later"]))
p, br, _ = run("Elle", [bot], top3=[{"text": "Send carousels to their clusters", "key": "it:bot1"}])
b = next((b for b in tasks_on(p, 0) if b.get("key") == "it:bot1"), None)
check("Rosie's Top 3 promotes it: a 60-min focus block today", b and b["kind"] == "top3" and b["minutes"] == 60 and br == [], b)

# ---- 5. 30-min minimum, Top 3 60 min, garbage durations
p, br, _ = run("Vincent", [task(1, 0, estimate=10), task(2, 0, estimate="lots")])
mins = sorted(b["minutes"] for b in tasks_on(p, 0))
check("no task under 30 min; garbage duration -> 30 and flagged", mins == [30, 30] and any("no usable duration" in f for f in p["flags"]), (mins, p["flags"]))
p, br, _ = run("Vincent", [task(1, 0, estimate=90)])
check("a task's own estimate is kept", tasks_on(p, 0)[0]["minutes"] == 90, tasks_on(p, 0))
p, br, _ = run("Vincent", [], top3=[{"text": "Get the reads back with Elle", "key": None}])
check("a Top 3 without a task = a 60-min focus block", [(b["kind"], b["minutes"]) for b in tasks_on(p, 0)] == [("top3", 60)], tasks_on(p, 0))
check("Top 3 does not use the extras cap", p["days"][ds(0)]["extras"] == 0)

# ---- 6. one workflow block per working day; off days have none
days = week()
days[6]["work"] = False
p, br, _ = run("Elle", [task(1, 0)], days=days)
check("exactly one workflow block per working day",
      all(sum(1 for b in r["blocks"] if b["kind"] == "flow") == (1 if r["work"] else 0) for r in p["days"].values()) and br == [])
bad = json.loads(json.dumps(p))
bad["days"][ds(1)]["blocks"] = [b for b in bad["days"][ds(1)]["blocks"] if b["kind"] != "flow"]
check("invariant: a working day without its workflow block is a break", any(x["code"] == "flow" for x in DS.check_plan("Elle", bad, [task(1, 0)], days, CAP)[0]))
p, br, _ = run("Vincent", [task(1, 0)], days=week(fstart="07:00"))
f = next(b for b in p["days"][ds(0)]["blocks"] if b["kind"] == "flow")
check("the workflow block keeps the person's own time", f["start"] == "07:00", f)

# ---- 7. walls (meetings, sales, sleep) are never overlapped
walls = [{"id": "w-pulse", "kind": "meet", "title": "Pulse", "start": "09:30", "end": "10:30"}]
days = week()
days[0]["walls"] = walls
p, br, _ = run("Vincent", [task(i, 0) for i in range(2)], days=days)
check("spread never overlaps a meeting", br == [] and all(not (DS.hm(b["start"]) < 10 * 60 + 30 and DS.hm(b["end"]) > 9 * 60 + 30)
                                                       for b in tasks_on(p, 0)), p["days"][ds(0)])
bad = json.loads(json.dumps(p))
t0 = next(b for b in bad["days"][ds(0)]["blocks"] if b["kind"] == "task")
t0["start"], t0["end"] = "09:45", "10:15"
check("invariant: overlap is a break", any(x["code"] == "overlap" for x in DS.check_plan("Vincent", bad, [task(i, 0) for i in range(2)], days, CAP)[0]))
t0["start"], t0["end"] = "20:30", "21:00"
check("invariant: a block while asleep is a break", any(x["code"] == "asleep" for x in DS.check_plan("Vincent", bad, [task(i, 0) for i in range(2)], days, CAP)[0]))
p, br, fl = run("Elle", [task(1, 0)], days=week(fallback=True))
check("no sleep record -> flag 'no sleep times for Elle'", "no sleep times for Elle" in fl, fl)

# ---- 8. invariants: cap, short, lost, duplicate, deadline
p, br, _ = run("Vincent", [task(i, 0) for i in range(3)])
bad = json.loads(json.dumps(p))
mv = next(b for b in bad["days"][ds(1)]["blocks"] if b["kind"] == "task")
mv2 = dict(mv)
mv2["start"], mv2["end"] = "16:00", "16:30"
bad["days"][ds(0)]["blocks"].append(mv2)
bad["days"][ds(1)]["blocks"].remove(mv)
check("invariant: over the cap is a break", any(x["code"] == "over_cap" for x in DS.check_plan("Vincent", bad, [task(i, 0) for i in range(3)], week(), CAP)[0]))
bad = json.loads(json.dumps(p))
next(b for b in bad["days"][ds(0)]["blocks"] if b["kind"] == "task")["minutes"] = 15
check("invariant: a task under 30 min is a break", any(x["code"] == "short" for x in DS.check_plan("Vincent", bad, [task(i, 0) for i in range(3)], week(), CAP)[0]))
bad = json.loads(json.dumps(p))
bad["later"].append({"key": "wt:t0", "title": "x", "why": "dup", "bot": False})
check("invariant: a duplicated task is a break", any(x["code"] == "duplicate" for x in DS.check_plan("Vincent", bad, [task(i, 0) for i in range(3)], week(), CAP)[0]))
check("invariant: a lost task is a break", any(x["code"] == "lost" for x in DS.check_plan("Vincent", p, [task(i, 0) for i in range(3)] + [task(9, 0)], week(), CAP)[0]))
bad = json.loads(json.dumps(p))
check("invariant: a task after its deadline is a break",
      any(x["code"] == "deadline" for x in DS.check_plan("Vincent", bad, [task(0, 0), task(1, 0), task(2, 0, due=ds(0))], week(), CAP)[0]))

# ---- 9. robustness: no day -> Later; full week -> Later + one decision; idempotent; fuzz
p, br, _ = run("Vincent", [task(1, None)])
check("a task with no day -> Later, never today", where(p, "wt:t1") == ["later"] and br == [], p["later"])
p, br, _ = run("Vincent", [task(i, 0) for i in range(20)])
full = [x for x in p["decisions"] if x["code"] == "week_full"]
check("full week -> overflow in Later + ONE 'week is full' decision", len(full) == 1 and full[0]["n"] == 20 - 14 and br == [], p["decisions"])
ts = [task(i, i % 3, estimate=random.Random(i).choice([None, 30, 45, 60, "x", -3])) for i in range(9)]
a = DS.plan_week("Elle", SUN, json.loads(json.dumps(ts)), week(), CAP, {}, [])
b = DS.plan_week("Elle", SUN, list(reversed(json.loads(json.dumps(ts)))), week(), CAP, {}, [])
check("idempotent: same inputs (any order) -> same plan and ids", a == b)
rng = random.Random(1122)
bad_runs = []
for n in range(150):
    person = rng.choice(DS.PEOPLE)
    ts = []
    for i in range(rng.randint(0, 30)):
        t = {"key": f"wt:f{i}", "title": f"F{i}", "day": rng.choice([None, ds(rng.randint(-3, 8))]),
             "estimate": rng.choice([None, 20, 30, 45, 60, 120, "?", 0]), "bot": rng.random() < 0.15}
        if rng.random() < 0.2:
            t["due"] = ds(rng.randint(-1, 7))
        ts.append(t)
    days = week()
    for d in days:
        d["work"] = rng.random() < 0.85
        if rng.random() < 0.3:
            d["walls"] = [{"id": "w-pulse", "kind": "meet", "title": "Pulse", "start": "14:30", "end": "15:00"}]
    pins = {}
    for t in ts:
        if t.get("day") and rng.random() < 0.1:
            k = rng.randint(0, 6)
            pins[t["key"]] = {"day": ds(k), "start": "16:00", "end": "16:30"}
    top3 = [{"text": t["title"], "key": t["key"]} for t in ts[:rng.randint(0, 3)]]
    p, br, _ = run(person, ts, days, pins, top3)
    if br:
        bad_runs.append((n, br[:3]))
check("fuzz 150 random weeks: no lost, duplicated, over-cap, overlapping or short task", not bad_runs, bad_runs[:3])

# ---- 10. caps read from state (and bad values fall back)
(TMP / "day_caps.json").write_text(json.dumps({"on": True, "extras_vincent": 3, "extras_elle": "x", "min_block_min": 45}), encoding="utf-8")
DS.CONF = TMP / "day_caps.json"
c = DS.caps()
check("caps come from state/day_caps.json; a bad number falls back", c["on"] and c["extras"] == {"Vincent": 3, "Elle": 4} and c["min_block"] == 45, c)
p, br, _ = run("Vincent", [task(i, 0) for i in range(5)], cap=c)
check("the stored cap is used (3 today, 45-min blocks)", len(tasks_on(p, 0)) == 3 and {b["minutes"] for b in tasks_on(p, 0)} == {45}, tasks_on(p, 0))

# ---- 11. 2-day carry-over -> ONE card (park) with a default, no duplicate
DS.STORE, DS.LOCKF = TMP / "day_shape.json", TMP / ".day_shape.lock"
cards = []
DS._carry_card = lambda person, key, title, d: cards.append((person, key, d.isoformat()))
blk = [{"id": "t-1", "key": "wt:c1", "shape": "task", "title": "Carry me"}]
DS.carry("Vincent", date(2026, 11, 22), blk, {})
DS.carry("Vincent", date(2026, 11, 22), blk, {})
check("carried once per day (a re-run the same evening does not count twice)", DS._load(DS.STORE, {})["carry"]["Vincent"]["wt:c1"]["n"] == 1 and not cards)
DS.carry("Vincent", date(2026, 11, 23), blk, {})
DS.carry("Vincent", date(2026, 11, 24), blk, {})
check("carried 2 days -> one card, parked; the 3rd day makes no second card", cards == [("Vincent", "wt:c1", "2026-11-23")], cards)
check("the parked task goes to Later (not back onto a day)", where(DS.plan_week("Vincent", SUN, [task(1, 0, key="wt:c1", parked=True)], week(), CAP), "wt:c1") == ["later"])
DS.carry("Vincent", date(2026, 11, 25), blk, {"t-1": True})
check("done clears the count", "wt:c1" not in DS._load(DS.STORE, {})["carry"]["Vincent"])

# ---- 12. the workflow block = every routine step, one block; check-in is a step
fl = DS.flow_from_blocks("Elle", [{"id": "review", "title": "Review", "minutes": 30}, {"id": "ops", "title": "Ops", "minutes": 60},
                                  {"id": "w-pulse", "title": "Pulse", "minutes": 30}, {"id": "x-abc", "title": "item", "minutes": 15},
                                  {"id": "study", "title": "Read", "minutes": 15}], CAP)
check("workflow = routine steps + check-in, meetings/items left out, rounded to 15",
      [s["id"] for s in fl["steps"]] == ["review", "ops", "study", "checkin"] and fl["minutes"] == 120, fl)

# ---- 13. a broken plan is not stored: the last good one stays
DS.commit("Vincent", SUN, {"plan": {"days": {ds(0): {"blocks": [{"id": "flow"}]}}, "later": [], "flags": [], "decisions": []}, "breaks": []})
st = DS.commit("Vincent", SUN, {"plan": {"days": {ds(0): {"blocks": []}}, "later": [], "flags": [], "decisions": []},
                                "breaks": [{"code": "overlap", "text": "x overlaps y"}]})
check("a break keeps the last good plan and is kept for the Doctor",
      not st["ok"] and DS.last_good_day("Vincent", ds(0)) == {"blocks": [{"id": "flow"}]}
      and DS._load(DS.STORE, {})["breaks"]["Vincent"][0]["code"] == "overlap", DS._load(DS.STORE, {}))
check("the Doctor sees it as a red cause owned by Coder", any(c["id"] == "plan_check_vincent" and c["owner"] == "code" for c in DS.doctor_causes()))

# ---- 14. the 10-min fold-in: a bot's item stays out, a task already on the plan is attached, over the cap stays out
(TMP / "day_caps.json").write_text(json.dumps({"on": True, "extras_vincent": 2}), encoding="utf-8")
blocks = [{"id": "t-a", "shape": "task", "key": "wt:aa"}, {"id": "flow", "shape": "flow"}]
how, hit = DS.admit("Vincent", SUN, {"id": "i1", "person": "Vincent", "title": "x", "note": "weektask:aa", "by": "Week Board"}, blocks)
check("fold-in: the task already on today's plan is attached, no second block", how == "attach" and hit["id"] == "t-a")
check("fold-in: a bot's item takes today's insert", DS.admit("Vincent", SUN, {"id": "i2", "person": "Vincent", "title": "y", "by": "carousel sourcing"}, blocks)[0] == "insert")
check("fold-in: the person's item is added while there is room", DS.admit("Vincent", SUN, {"id": "i3", "person": "Vincent", "title": "z", "by": "Vincent"}, blocks)[0] == "add")
blocks.append({"id": "t-b", "shape": "task", "key": "wt:bb"})
check("fold-in: over the cap it stays out (the forward plan places it)", DS.admit("Vincent", SUN, {"id": "i3", "person": "Vincent", "title": "z", "by": "Vincent"}, blocks)[0] == "skip")
check("source tags", [DS.source_of(x) for x in ("Week Board", "chief", "rosie", "carousel sourcing", None)] == ["you", "COS", "Rosie", "system", "you"])

print("FAILS:", fails)
sys.exit(1 if fails else 0)
