"""planflow-1122 (Vincent Nov 22, "approve all" on the 7 planning-flow changes):
1 a date set on the Week Board is held (that day, even over the cap; no room = Later + a decision, never another day)
2 a bot's / Push's bottleneck task takes the next free slot from its day, max 1 a day, outside the cap (was: always Later)
3 Top 3 = the bottleneck first, then the day's own tasks
6 last week's leftovers are not spread: they wait in Later as "left over from last week" + one decision
7 one weekly-goal source: a Reels heist's target reads the week goal (reels_per_day x 7; her own goal first)."""
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="planflow-"))
os.environ["DAY_SHAPE_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT / "core"))
import day_shape as DS  # noqa: E402

fails = 0


def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else str(got)[:600])
    fails += 0 if c else 1


SUN = date(2026, 11, 22)
MON = "2026-11-16"
CAP = DS.caps({"extras_vincent": 2, "extras_elle": 4, "min_block_min": 30, "top3_min": 60, "horizon_days": 7})


def ds(i):
    return date.fromordinal(SUN.toordinal() + i).isoformat()


def day(i, walls=None, work=True):
    return {"date": ds(i), "work": work, "windows": [[9 * 60, 11 * 60 + 30], [14 * 60 + 15, 18 * 60 + 30]], "wake": 4 * 60, "bed": 20 * 60,
            "sleep_fallback": False, "walls": walls or [], "flow": {"minutes": 60, "steps": []}}


def week():
    return [day(i) for i in range(7)]


def wk(n, d, week_of=MON, **k):   # a Week Board task with a day set on it
    return {"key": f"wt:w{n}", "title": f"Week task {n}", "day": ds(d) if d is not None else None,
            "src": {"kind": "week", "id": f"w{n}", "week": week_of}, **k}


def it(n, d=0, **k):              # a one-off item (spread under the cap)
    return {"key": f"it:i{n}", "title": f"Item {n}", "day": ds(d) if d is not None else None, **k}


def bot(n, d=0):
    return {"key": f"it:b{n}", "title": f"Bot task {n}", "day": ds(d) if d is not None else None, "bot": True, "by": "chief"}


def run(person, tasks, days=None, pins=None, top3=None):
    days = days or week()
    p = DS.plan_week(person, SUN, json.loads(json.dumps(tasks)), days, CAP, pins, top3)
    br, fl = DS.check_plan(person, p, tasks, days, CAP, pins)
    return p, br, fl


def where(p, key):
    out = [d for d, r in p["days"].items() for b in r["blocks"] if b.get("key") == key]
    return out + ["later" for r in p["later"] if r["key"] == key]


def blk(p, key):
    return next((b for r in p["days"].values() for b in r["blocks"] if b.get("key") == key), None)


# ---- 1. dates are held
p, br, fl = run("Vincent", [wk(1, 2), it(1, 2), it(2, 2), it(3, 2)])
check("1 a dated Week Board task stays on its day", where(p, "wt:w1") == [ds(2)], where(p, "wt:w1"))
check("1 ... marked held", (blk(p, "wt:w1") or {}).get("held") is True, blk(p, "wt:w1"))
check("1 ... no break", br == [], br)
p, br, fl = run("Vincent", [wk(i, 1) for i in range(4)])
check("1 four held tasks on one day all stay there (over the cap)", all(where(p, f"wt:w{i}") == [ds(1)] for i in range(4)), p["days"][ds(1)])
check("1 ... no break, a flag instead", br == [] and any("cap" in f for f in fl + p["flags"]), (br, fl, p["flags"]))
full = [{"id": "x", "kind": "meet", "title": "All day", "start": "04:00", "end": "20:00"}]
days = week()
days[3] = day(3, walls=full, work=False)
p, br, fl = run("Vincent", [wk(1, 3)], days=days)
check("1 no room on its own day -> Later, never another day", where(p, "wt:w1") == ["later"] and "own day" in p["later"][0]["why"], p["later"])
check("1 ... with a decision", any(x["code"] == "held_full" for x in p["decisions"]) and br == [], (p["decisions"], br))
p, br, fl = run("Vincent", [wk(1, 3)], pins={"wt:w1": {"day": ds(5), "start": "10:00", "end": "11:00"}})
check("1 the person's own move still wins over the held day", where(p, "wt:w1") == [ds(5)] and br == [], where(p, "wt:w1"))
bad = json.loads(json.dumps(run("Vincent", [wk(1, 2)])[0]))
for r in bad["days"].values():
    for b in r["blocks"]:
        if b.get("key") == "wt:w1":
            b_moved = dict(b)
    r["blocks"] = [b for b in r["blocks"] if b.get("key") != "wt:w1"]
bad["days"][ds(4)]["blocks"].append({**b_moved, "start": "16:00", "end": "16:30"})
check("1 invariant: a held task on another day is a break",
      any(x["code"] == "held_moved" for x in DS.check_plan("Vincent", bad, [wk(1, 2)], week(), CAP)[0]))

# ---- 2. bottleneck inserts
p, br, fl = run("Elle", [bot(1, 0)])
check("2 a bot task lands on its day (not Later)", where(p, "it:b1") == [ds(0)], (where(p, "it:b1"), p["later"]))
check("2 ... marked insert with its source", (blk(p, "it:b1") or {}).get("insert") is True, blk(p, "it:b1"))
p, br, fl = run("Elle", [bot(1, 0), bot(2, 0)])
check("2 max 1 insert a day: the second goes to the next day", sorted(where(p, "it:b1") + where(p, "it:b2")) == [ds(0), ds(1)] and br == [],
      (where(p, "it:b1"), where(p, "it:b2"), br))
p, br, fl = run("Vincent", [it(1, 0), it(2, 0), bot(1, 0)])
check("2 an insert does not use the cap (2 items + 1 insert today)",
      where(p, "it:i1") == [ds(0)] and where(p, "it:i2") == [ds(0)] and where(p, "it:b1") == [ds(0)] and br == [], (p["days"][ds(0)], br))
p, br, fl = run("Vincent", [bot(1, None)])
check("2 a bot task with no day -> Later", where(p, "it:b1") == ["later"], p["later"])
bad = json.loads(json.dumps(run("Elle", [bot(1, 0), bot(2, 0)])[0]))
mv = next(b for b in bad["days"][ds(1)]["blocks"] if b.get("insert"))
bad["days"][ds(1)]["blocks"].remove(mv)
bad["days"][ds(0)]["blocks"].append({**mv, "start": "17:30", "end": "18:00"})
check("2 invariant: two inserts on one day is a break",
      any(x["code"] == "inserts" for x in DS.check_plan("Elle", bad, [bot(1, 0), bot(2, 0)], week(), CAP)[0]))
blocks = [{"id": "a", "shape": "task", "key": "it:zz"}]
check("2 fold-in: a bot item with no insert today -> insert",
      DS.admit("Vincent", SUN, {"id": "i2", "person": "Vincent", "title": "y", "by": "chief"}, blocks)[0] == "insert")
blocks.append({"id": "b", "shape": "task", "key": "it:yy", "insert": True})
check("2 fold-in: a second bot item that day -> skip (planned forward)",
      DS.admit("Vincent", SUN, {"id": "i3", "person": "Vincent", "title": "z", "by": "chief"}, blocks)[0] == "skip")

# ---- 3. Top 3 order
r = DS.order_top3([{"text": "Approve Reels"}, {"text": "Call Elle"}], {"text": "Get more sources (the bottleneck)"}, [])
check("3 the bottleneck goes first", [x["text"] for x in r] == ["Get more sources (the bottleneck)", "Approve Reels", "Call Elle"], r)
r = DS.order_top3([{"text": "Approve Reels"}, {"text": "Get more sources (the bottleneck)"}], {"text": "Get more sources (the bottleneck)"}, [])
check("3 the bottleneck already in the list moves to 1, no copy", [x["text"] for x in r] == ["Get more sources (the bottleneck)", "Approve Reels"], r)
r = DS.order_top3([], {"text": "Fix review"}, [wk(3, 0), wk(2, 0), wk(1, 0, due=ds(0))], ds(0))
check("3 empty -> bottleneck, then the day's tasks (earliest due first)", [x["text"] for x in r] == ["Fix review", "Week task 1", "Week task 2"]
      and r[1]["key"] == "wt:w1", r)
r = DS.order_top3([{"text": "A"}], None, [wk(1, 0), wk(2, 1)], ds(0))
check("3 no bottleneck: own rows, then only that day's tasks", [x["text"] for x in r] == ["A", "Week task 1"], r)

# ---- 6. leftovers
p, br, fl = run("Vincent", [wk(1, -4, week_of="2026-11-09")])
lr = [r for r in p["later"] if r["key"] == "wt:w1"]
check("6 last week's task is not spread: Later, 'left over'", where(p, "wt:w1") == ["later"] and lr and lr[0]["why"].startswith("left over"), p["later"])
check("6 ... one 'leftovers' decision", [x["n"] for x in p["decisions"] if x["code"] == "leftovers"] == [1] and br == [], p["decisions"])
p, br, fl = run("Vincent", [wk(1, -4, week_of="2026-11-09")], pins={"wt:w1": {"day": ds(1), "start": "10:00", "end": "11:00"}})
check("6 a leftover the person placed is planned there", where(p, "wt:w1") == [ds(1)] and br == [], where(p, "wt:w1"))
p, br, fl = run("Vincent", [wk(1, -2)])
check("6 this week's late task still carries forward (not a leftover)", where(p, "wt:w1") == [ds(0)], where(p, "wt:w1"))

# ---- 7. one weekly-goal source
import week_targets as WT  # noqa: E402
plan = {"goals": [{"id": "g1", "model": None, "metric": "reels_per_day", "target": 6, "state": "active", "period": {"kind": "week", "week": MON}},
                  {"id": "g2", "model": "M2", "metric": "reels_per_day", "target": 5, "state": "active", "period": {"kind": "week", "every": True}},
                  {"id": "g3", "model": "M1", "metric": "reels_per_day", "target": 9, "state": "archived", "period": {"kind": "week", "week": MON}}]}
check("7 Reels heist target = business week goal x 7", WT.goal_target("reels_posted", "M1", MON, plan) == 42, WT.goal_target("reels_posted", "M1", MON, plan))
check("7 her own goal wins over the business goal", WT.goal_target("reels_posted", "M2", MON, plan) == 35, WT.goal_target("reels_posted", "M2", MON, plan))
check("7 a manual heist keeps its own number", WT.goal_target("manual", "M1", MON, plan) is None)
check("7 no goal that week -> None (the typed number stays)", WT.goal_target("reels_posted", "M1", "2026-11-30", {"goals": []}) is None)

# ---- 1b. next week's dated tasks are read too (the 7-day plan crosses Monday)
import week_targets as _WT  # noqa: E402
_real = _WT.WM.load
_WT.WM.load = lambda: {"weeks": {"2026-11-23": {"tasks": [{"id": "n1", "owner": "Vincent", "text": "Next week task", "day": "2026-11-24"}]}}}
try:
    got = DS.week_tasks("Vincent", SUN)
finally:
    _WT.WM.load = _real
check("1b a task dated next week is an input (held on its day)", [t["key"] for t in got] == ["wt:n1"] and got[0]["day"] == "2026-11-24", got)

print("FAILS:", fails)
sys.exit(1 if fails else 0)
