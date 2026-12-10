"""daycaps-1122: the day has a shape and a cap (Vincent 2026-11-22: "i see alot of task pile up for both me and elle like 17 task a
day how we manage it", then "yeah when whoever autoplan it need to divide itself and elle and i can go to the war map and move it
around if needed", "task are being plan really small time, im annoyed at how small the blocks are", "If its a daily workflow just have
1 recurring block as those stuff, then the heist task / tasks are those 30 minutes at least", "yeah now improve and bulletproof it").

Per person per day:
  Top 3      today's MITs (COS for Vincent, Rosie for Elle; core/daily_mits.py, unchanged source), 60-90 min focus blocks each
  workflow   ONE recurring block ("Daily workflow" / "COO workflow") holding every routine day step (decide, sourcing, study,
             approvals, ops, quality check, check-in ...); the steps stay tickable one by one; not counted as tasks
  extras     at most N task blocks (caps in state/day_caps.json: Vincent 2, Elle 4), each >= 30 min
  Later      everything else: bot-added items (only COS / Rosie promote them, through the Top 3), tasks with no day, tasks parked
             after 2 carried days (one COS / Rosie card with a default), tasks a full week has no room for.
The planner SPREADS: over the cap, tasks go to the next day with room (never before their own planned day, never past a deadline,
only on the person's working days, inside their work windows, around meetings / sales shifts / sleep), earliest due first. A
person's own move (War Map clock or Weekday drag) always wins and is never re-planned. The forward days are stored here
(state/day_shape.json) and drawn on the Weekday calendar (core/calendar_board.people_events), so they can be dragged.

Bulletproof: check_plan() holds the invariants after every build and every clock move. A break never ships: the last good plan
is kept, the break goes to the Doctor (core/doctor.py planner causes) and one line shows on the Board's Today card.

Switch: state/day_caps.json "on" (false = the day planner builds as before). Pure core: plan_week() / check_plan(); the rest is IO.
CLI: python3 core/day_shape.py {dry|selftest|board} [--person P] [--date YYYY-MM-DD] [--days 7]"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("DAY_SHAPE_STATE_DIR") or ROOT / "state")
CONF = STATE / "day_caps.json"
STORE = STATE / "day_shape.json"
LOCKF = STATE / ".day_shape.lock"
ICT = timezone(timedelta(hours=7))
RULE = "R-DAY-PLAN"
WORDS = ('Vincent 2026-11-22: "i see alot of task pile up for both me and elle like 17 task a day how we manage it", "yeah when '
         'whoever autoplan it need to divide itself and elle and i can go to the war map and move it around if needed"')
PEOPLE = ("Vincent", "Elle")
PLANNER = {"Vincent": "chief", "Elle": "rosie"}
BY = {"Vincent": "the COS", "Elle": "Rosie"}
TOP_SRC = {"Vincent": "COS", "Elle": "Rosie"}   # source tags: system · COS · Rosie · heist · you
FLOW_TITLE = {"Vincent": "Daily workflow", "Elle": "COO workflow"}
MEET = ("w-review", "w-pulse", "w-accounts", "m-review")
WEEKLY_TASKS = ("w-creators", "w-cleanup")
DEFAULTS = {"on": False, "extras_vincent": 2, "extras_elle": 4, "min_block_min": 30, "top3_min": 60, "horizon_days": 7,
            "workdays_vincent": [0, 1, 2, 3, 4, 5, 6], "workdays_elle": [0, 1, 2, 3, 4, 5, 6]}
# who may put a task straight into a person's day: the person (Week Board, Week review, their own add) or PC Claude on their word;
# every other `by` is a bot, and a bot's item goes to Later
PERSON_BY = re.compile(r"^\s*(week board|week review|pc claude|vincent|elle)\b", re.I)
FALLBACK_SLEEP = {"Vincent": ("04:00", "20:00"), "Elle": ("08:00", "23:00")}   # PC Claude's guess, flagged when used
DEFAULT_TASK_MIN = 30
DAY_END = 23 * 60 + 59


# ------------------------------------------------------------------------------------------------ small pure helpers

def habit_holds(habits: list, d: date, moves: dict, skip: dict) -> list:
    """habithold-1127: the protected habits (workout / training / gym / sleep) on day d as busy spans [(start, end)] in minutes.
    moves: {"habit:<id>": (start, end)} own moves for that day; skip: {day: ["habit:<id>"]} (GWD skipped them today)."""
    import re
    out = []
    for h in habits or []:
        k = "habit:" + str(h.get("id"))
        if h.get("off") or d.weekday() not in (h.get("days") or []) or k in (skip or {}).get(d.isoformat(), []):
            continue
        if not re.search(r"(?<![a-z])(work ?out|training|gym|sleep)", str(h.get("title") or ""), re.I):
            continue
        mv = (moves or {}).get(k)
        s, e = (hm(mv[0]), hm(mv[1])) if mv else (hm(h.get("start")), (hm(h.get("start")) or 0) + int(h.get("minutes") or 15))
        if s is not None and e is not None and e > s:
            out.append((s, e))
    return sorted(out)


def _holds(person: str, d: date) -> list:
    try:
        import week_clock as WC
        ps = (WC._live().get("people") or {}).get(person) or {}
        hab = ps.get("habits") or []
        moves = {("habit:" + str(h.get("id"))): WC.resolve(ps, d, "habit:" + str(h.get("id"))) for h in hab}
        return habit_holds(hab, d, {k: v for k, v in moves.items() if v}, ps.get("skip") or {})
    except Exception:  # noqa: BLE001  the clock never breaks the plan
        return []

def hm(s) -> int | None:
    try:
        a, b = str(s).strip().split(":")[:2]
        a, b = int(a), int(b)
    except (ValueError, TypeError, AttributeError):
        return None
    return a * 60 + b if 0 <= a <= 23 and 0 <= b <= 59 else None


def fmt(n: int) -> str:
    n = max(0, min(int(n), DAY_END))
    return f"{n // 60:02d}:{n % 60:02d}"


def _h(s: str, n: int = 8) -> str:
    return hashlib.sha1(str(s).encode("utf-8")).hexdigest()[:n]


def caps(conf: dict | None = None) -> dict:
    """The planner's caps (state/day_caps.json merged over DEFAULTS; a bad number falls back to the default)."""
    c = dict(DEFAULTS)
    for k, v in (conf if isinstance(conf, dict) else _load(CONF, {}) or {}).items():
        if k in DEFAULTS:
            c[k] = v

    def num(k, lo, hi):
        v = c.get(k)
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else DEFAULTS[k]

    def days(k):
        v = c.get(k)
        return sorted({int(x) for x in v if isinstance(x, int) and 0 <= x <= 6}) if isinstance(v, list) else DEFAULTS[k]
    return {"on": c.get("on") is True,
            "extras": {"Vincent": num("extras_vincent", 0, 12), "Elle": num("extras_elle", 0, 12)},
            "min_block": num("min_block_min", 15, 180), "top3_min": num("top3_min", 30, 180), "horizon": num("horizon_days", 1, 14),
            "workdays": {"Vincent": days("workdays_vincent"), "Elle": days("workdays_elle")}}


def task_minutes(t: dict, cap: dict) -> tuple[int, str | None]:
    """A task's own estimate when it has a sane one (5..480 min), else 30; never under the minimum block. Second value = a flag."""
    raw = t.get("estimate")
    if raw is None:
        return max(DEFAULT_TASK_MIN, cap["min_block"]), None
    ok = isinstance(raw, (int, float)) and not isinstance(raw, bool) and 5 <= raw <= 480
    if not ok:
        return max(DEFAULT_TASK_MIN, cap["min_block"]), f"'{str(t.get('title'))[:60]}' has no usable duration ({str(raw)[:20]}): 30 min"
    return max(int(raw), cap["min_block"]), None


def block_id(key: str) -> str:
    return "t-" + _h(key)


def item_key(i: dict) -> str:
    """The stable name of a task: a Week Board task by its id; any other item by person + its words (day items get a new id daily)."""
    n = str(i.get("note") or "")
    if n.startswith("weektask:"):
        return "wt:" + n.split(":", 1)[1].split()[0]
    return "it:" + _h(f"{i.get('person')}|{' '.join(str(i.get('title') or '').lower().split())}", 10)


def is_person_item(i: dict) -> bool:
    return bool(PERSON_BY.match(str(i.get("by") or "PC Claude")))


def source_of(by) -> str:
    """The tag every block carries: system · COS · Rosie · heist · you (heist is set by the caller)."""
    b = str(by or "").strip().lower()
    if not b or b.startswith(("vincent", "elle", "week board", "week review", "pc claude")):
        return "you"
    if b.startswith(("chief", "cos")):
        return "COS"
    if b.startswith("rosie"):
        return "Rosie"
    return "system"


def _norm(s) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).split())


# ------------------------------------------------------------------------------------------------ slots
def _free(windows: list, busy: list, length: int, lo: int = 0) -> int | None:
    """First start (5-min grid) where `length` minutes fit inside a window, clear of every busy interval."""
    for a, z in windows:
        t = max(a, lo)
        t += (-t) % 5
        for bs, be in sorted(busy):
            if be <= t or bs >= z:
                continue
            if bs - t >= length:
                break
            t = max(t, be)
            t += (-t) % 5
        if t + length <= z:
            return t
    return None


def is_held(t: dict, today_s: str, horizon) -> bool:
    """planflow-1122 (1): a Week Board task with a day set (today or later, inside the plan) stays on that day."""
    return bool((t.get("src") or {}).get("kind") == "week" and not t.get("bot") and not t.get("parked") and t.get("day")
                and t["day"] >= today_s and t["day"] in horizon)


def order_top3(rows: list, bottleneck: dict | None, day_tasks: list, day: str | None = None, n: int = 3) -> list:
    """planflow-1122 (3): Top 3 = the bottleneck first (a row that already is it moves to 1, no copy), then the person's / COS's own
    rows, then that day's own tasks (earliest deadline first) until there are 3."""
    rows = [dict(r) for r in rows or [] if isinstance(r, dict) and str(r.get("text") or "").strip()]
    out, seen = [], set()
    bn = str((bottleneck or {}).get("text") or "").strip()
    hit = next((r for r in rows if bn and _norm(r["text"]) == _norm(bn)), None) or next(
        (r for r in rows if r.get("bottleneck") or "bottleneck" in str(r["text"]).lower()), None)
    if hit:
        out.append(hit)
        seen.add(_norm(hit["text"]))
    elif bn:
        out.append({"text": bn[:160], "key": (bottleneck or {}).get("key"), "bottleneck": True})
        seen.add(_norm(bn))
    for r in rows:
        if _norm(r["text"]) not in seen:
            out.append(r)
            seen.add(_norm(r["text"]))
    for t in sorted((t for t in day_tasks or [] if (day is None or t.get("day") == day) and not t.get("bot") and not t.get("parked")),
                    key=lambda t: (t.get("due") or "9999-12-31", float(t.get("prio") or 5), t["key"])):
        if len(out) >= n:
            break
        if _norm(t["title"]) not in seen:
            out.append({"text": str(t["title"])[:160], "key": t["key"]})
            seen.add(_norm(t["title"]))
    return out[:n]


# ------------------------------------------------------------------------------------------------ the pure planner
def plan_week(person: str, today: date, tasks: list, days: list, cap: dict, pins: dict | None = None,
              top3: list | None = None) -> dict:
    """Deterministic: the same inputs give the same plan (and the same block ids).
    tasks: [{key, title, day (YYYY-MM-DD|None), time (HH:MM|None), due (YYYY-MM-DD|None), estimate, bot, parked, prio, src}]
    days:  [{date, work, windows [[s,e] min], wake, bed, walls [{id,title,start,end,kind}], flow {start, minutes, steps}}]
    pins:  {key: {day, start, end}} = the person's own moves (always win)
    top3:  today's MITs [{text, key|None, estimate|None}] (only today gets Top 3 blocks)"""
    pins = pins or {}
    top3 = top3 or []
    limit = cap["extras"].get(person, 2)
    out = {"person": person, "from": today.isoformat(), "days": {}, "later": [], "flags": [], "decisions": []}
    open_t = {t["key"]: t for t in sorted(tasks, key=lambda t: t["key"])}
    placed: dict[str, str] = {}
    days = sorted(days, key=lambda d: d["date"])
    horizon = [d["date"] for d in days]
    last = horizon[-1] if horizon else today.isoformat()
    today_s = today.isoformat()
    mon_s = (today - timedelta(days=today.weekday())).isoformat()

    def held(t):   # planflow-1122 (1): a day set on the Week Board is held (that day, even over the cap)
        return is_held(t, today_s, horizon)

    def live_heist(t):   # heistleft-1128 (Vincent Nov 28: "the tasks are stuck in all days again" -> "Auto-schedule them")
        return t.get("source") == "heist" and (t.get("src") or {}).get("kind") == "week" and not t.get("bot")

    def leftover(t):   # planflow-1122 (6): last week's open task is not spread; it waits in Later for the person to place it
        s = t.get("src") or {}   # heistleft-1128: unless its heist is still active: then it is planned like this week's tasks
        return s.get("kind") == "week" and str(s.get("week") or "9") < mon_s and not t.get("bot") and not live_heist(t)

    def eligible(t, ds):
        day_ = t.get("day") or (today_s if live_heist(t) else None)   # heistleft-1128: no day on an active-heist task = from today
        return (not t.get("bot") and not t.get("parked") and day_ and day_ <= ds and not held(t) and not leftover(t)
                and (not t.get("due") or ds <= t["due"]) and t["key"] not in placed and t["key"] not in pins_live)

    def place_held(ds, rec, wins, busy, wake, bed):
        for t in sorted((t for t in open_t.values() if held(t) and t["day"] == ds and t["key"] not in placed and t["key"] not in pins_live),
                        key=lambda t: (t.get("due") or "9999-12-31", float(t.get("prio") or 5), t["key"])):
            L, flag = task_minutes(t, cap)
            own = hm(t.get("time")) if t.get("time") else None
            s = own if own is not None and wake <= own and own + L <= bed and not any(bs < own + L and own < be for bs, be in busy) else None
            if s is None:
                s = _free(wins, busy, L)
            if s is None:
                s = _free([(wake, bed)], busy, L)
            if s is None:
                continue   # no room on its own day: Later + a decision, never another day
            if flag and flag not in out["flags"]:
                out["flags"].append(flag)
            rec["blocks"].append({"id": block_id(t["key"]), "kind": "task", "key": t["key"], "title": t["title"], "start": fmt(s),
                                  "end": fmt(s + L), "minutes": L, "held": True, "own_day": t.get("day"), "src": t.get("src") or {},
                                  "source": t.get("source") or "system"})
            busy.append((s, s + L))
            placed[t["key"]] = ds
            rec["extras"] += 1

    def place_insert(ds, rec, wins, busy):   # planflow-1122 (2): a bot's / Push's bottleneck task, next free slot, max 1 a day
        for t in sorted((t for t in open_t.values() if t.get("bot") and not t.get("parked") and t.get("day") and t["day"] <= ds
                         and (not t.get("due") or ds <= t["due"]) and t["key"] not in placed and t["key"] not in pins_live),
                        key=lambda t: (t.get("due") or "9999-12-31", t.get("day") or "", t["key"])):
            L, _flag = task_minutes(t, cap)
            s = _free(wins, busy, L)
            if s is None:
                continue
            rec["blocks"].append({"id": block_id(t["key"]), "kind": "task", "key": t["key"], "title": t["title"], "start": fmt(s),
                                  "end": fmt(s + L), "minutes": L, "insert": True, "own_day": t.get("day"), "src": t.get("src") or {},
                                  "source": t.get("source") or source_of(t.get("by"))})
            busy.append((s, s + L))
            placed[t["key"]] = ds
            return

    pins_live = {k: p for k, p in pins.items() if k in open_t and p.get("day") in horizon
                 and hm(p.get("start")) is not None and hm(p.get("end")) is not None and hm(p["start"]) < hm(p["end"])}
    for d in days:
        ds = d["date"]
        rec = {"date": ds, "work": bool(d.get("work")), "blocks": [], "extras": 0}
        out["days"][ds] = rec
        busy = []
        for w in d.get("walls") or []:
            s, e = hm(w.get("start")), hm(w.get("end"))
            if s is None or e is None or e <= s:
                continue
            rec["blocks"].append({"id": w["id"], "kind": w.get("kind") or "meet", "title": w.get("title") or w["id"], "start": fmt(s),
                                  "end": fmt(e), "minutes": e - s, "source": w.get("source") or "system"})
            busy.append((s, e))
        busy.extend(d.get("hold") or [])   # habithold-1127: workout / sleep are kept free (the calendar shows the habit itself)
        # the person's own moves first: they win, they count, they are never moved (an off day too)
        for k, p in sorted(pins_live.items()):
            if p["day"] != ds:
                continue
            t = open_t[k]
            s, e = hm(p["start"]), hm(p["end"])
            rec["blocks"].append({"id": block_id(k), "kind": "task", "key": k, "title": t["title"], "start": fmt(s), "end": fmt(e),
                                  "minutes": e - s, "pinned": True, "own_day": t.get("day"), "src": t.get("src") or {}, "source": t.get("source") or "system"})
            busy.append((s, e))
            placed[k] = ds
            rec["extras"] += 1
        if not d.get("work"):
            place_held(ds, rec, [], busy, d.get("wake", 0), d.get("bed", DAY_END))
            rec["blocks"].sort(key=lambda b: (b["start"], b["id"]))
            continue
        wake, bed = d.get("wake", 0), d.get("bed", DAY_END)
        wins = [(max(a, wake), min(z, bed)) for a, z in (d.get("windows") or []) if min(z, bed) > max(a, wake)]
        fl = d.get("flow") or {}
        fmin = max(int(fl.get("minutes") or cap["min_block"]), cap["min_block"])
        fs = hm(fl.get("start")) if fl.get("start") else None
        if fs is None:
            fs = _free(wins, busy, fmin)
            if fs is None:
                fs = _free([(wake, bed)], busy, fmin)
            if fs is None:
                fs = wins[0][0] if wins else max(wake, 9 * 60)
        fs = max(wake, min(fs, bed - fmin))
        rec["blocks"].append({"id": "flow", "kind": "flow", "title": FLOW_TITLE[person], "start": fmt(fs), "end": fmt(fs + fmin),
                              "minutes": fmin, "steps": list(fl.get("steps") or []), "pinned": bool(fl.get("pinned")), "source": "system"})
        busy.append((fs, fs + fmin))
        place_held(ds, rec, wins, busy, wake, bed)
        day_top =top3.get(ds) or [] if isinstance(top3, dict) else (top3 if ds == today.isoformat() else [])
        if day_top:   # Top 3 = the day's MITs (a list = today's; a dict {day: [...]} = Top 3 already set for coming days)
            for n, m in enumerate(day_top[:3], 1):
                t = open_t.get(m.get("key")) if m.get("key") else None
                if t and t["key"] in pins_live and pins_live[t["key"]]["day"] != ds:
                    continue   # the person put it on another day: it is there, not a second time here
                if t and t["key"] in placed:
                    for b in rec["blocks"]:   # the person already put that task on the clock: it is the Top 3 block
                        if b.get("key") == t["key"] and b["kind"] == "task":
                            b["kind"], b["top"] = "top3", n
                            rec["extras"] -= 1
                    continue
                est = m.get("estimate") if isinstance(m.get("estimate"), (int, float)) and 30 <= (m.get("estimate") or 0) <= 240 else None
                L = max(int(est or cap["top3_min"]), cap["min_block"])
                s = _free(wins, busy, L)
                if s is None:   # no work time left today: a task waits for the next day with room, never an evening slot
                    out["flags"].append(f"Top 3 #{n} has no {L}-min gap in the work hours on {ds}")
                    continue
                b = {"id": (block_id(t["key"]) if t else f"top-{n}"), "kind": "top3", "top": n, "title": t["title"] if t else m["text"],
                     "start": fmt(s), "end": fmt(s + L), "minutes": L, "source": TOP_SRC[person],
                     **({"step": m["step"]} if m.get("step") and not t else {})}
                if t:
                    b["key"], b["src"], b["own_day"] = t["key"], t.get("src") or {}, t.get("day")
                    placed[t["key"]] = ds
                rec["blocks"].append(b)
                busy.append((s, s + L))
        cands = sorted((t for t in open_t.values() if eligible(t, ds)),
                       key=lambda t: (t.get("due") or "9999-12-31", t.get("day") or "9999-12-31", float(t.get("prio") or 5), t["key"]))
        for t in cands:
            if rec["extras"] >= limit:
                break
            L, flag = task_minutes(t, cap)
            own = hm(t.get("time")) if t.get("time") and t.get("day") == ds else None
            s = own if own is not None and not any(bs < own + L and own < be for bs, be in busy) and wake <= own and own + L <= bed else None
            if s is None:
                s = _free(wins, busy, L)
            if s is None:
                continue
            if flag and flag not in out["flags"]:
                out["flags"].append(flag)
            rec["blocks"].append({"id": block_id(t["key"]), "kind": "task", "key": t["key"], "title": t["title"], "start": fmt(s),
                                  "end": fmt(s + L), "minutes": L, "own_day": t.get("day"), "src": t.get("src") or {}, "source": t.get("source") or "system"})
            busy.append((s, s + L))
            placed[t["key"]] = ds
            rec["extras"] += 1
        place_insert(ds, rec, wins, busy)
        rec["blocks"].sort(key=lambda b: (b["start"], b["id"]))
    full, late, left, held_full = 0, [], 0, []
    for k, t in open_t.items():
        if k in placed:
            continue
        if t.get("bot") and t.get("day"):
            why = f"bottleneck task from {str(t.get('by') or 'a bot')[:40]}: no free insert slot (1 a day) in the week yet"
        elif t.get("bot"):
            why = "no day set yet"
        elif t.get("parked"):
            why = f"carried 2 days: {BY[person]} has a card to drop it, give it to a bot or pick a day"
        elif leftover(t):
            why = "left over from last week: place it on the War Map (or drop it)"
            left += 1
        elif held(t):
            why = f"no room on its own day {t['day']}: you decide (move it on the War Map or drop it)"
            held_full.append(k)
        elif not t.get("day"):
            why = "no day set yet"
        elif t["day"] > last:
            why = f"planned for {t['day']}"
        elif t.get("due") and t["due"] < max(t["day"], today.isoformat()) or (t.get("due") and t["due"] <= last):
            why = f"no room before its deadline {t['due']}: {BY[person]} decides"
            late.append(k)
        else:
            why = "the week is full"
            full += 1
        out["later"].append({"key": k, "title": t["title"], "why": why, "day": t.get("day"), "due": t.get("due"), "bot": bool(t.get("bot")),
                             "src": t.get("src") or {}, "source": t.get("source") or "system"})
    if full:
        out["decisions"].append({"code": "week_full", "n": full, "text": f"week is full: {full} task{'s' if full != 1 else ''} need a decision",
                                 "default": "the lowest-priority ones wait in Later and are planned first next week"})
    for k in late:
        out["decisions"].append({"code": "deadline", "key": k, "text": f"'{open_t[k]['title'][:80]}' cannot fit before its deadline {open_t[k]['due']}",
                                 "default": "it stays in Later; nothing past its deadline is planned"})
    if left:
        out["decisions"].append({"code": "leftovers", "n": left, "text": f"{left} task{'s' if left != 1 else ''} left over from last week: "
                                 "place or drop them", "default": "they wait in Later; nothing is spread by itself"})
    for k in held_full:
        out["decisions"].append({"code": "held_full", "key": k, "text": f"'{open_t[k]['title'][:80]}' has no room on its own day {open_t[k]['day']}",
                                 "default": "it stays in Later; it is never moved to another day by itself"})
    out["later"].sort(key=lambda r: (r["bot"], r.get("due") or "9999", r.get("day") or "9999", r["key"]))
    return out


# ------------------------------------------------------------------------------------------------ invariants
def check_plan(person: str, plan: dict, tasks: list, days: list, cap: dict, pins: dict | None = None) -> tuple[list, list]:
    """The plan's invariants. Returns (breaks, flags): a break stops the plan from shipping, a flag is only shown."""
    breaks, flags = [], []
    pins = pins or {}
    limit = cap["extras"].get(person, 2)
    ctx = {d["date"]: d for d in days}
    open_keys = {t["key"] for t in tasks}
    seen: dict[str, list] = {}
    for ds, rec in sorted((plan.get("days") or {}).items()):
        d = ctx.get(ds) or {}
        bl = rec.get("blocks") or []
        mine = [b for b in bl if b.get("kind") in ("task", "top3") and b.get("key")]
        for b in mine:
            seen.setdefault(b["key"], []).append(ds)
        free = [b for b in bl if b.get("kind") == "task" and not b.get("pinned") and not b.get("held") and not b.get("insert")]
        pinned = [b for b in bl if b.get("kind") == "task" and b.get("pinned")]
        held_b = [b for b in bl if b.get("kind") == "task" and b.get("held") and not b.get("pinned")]
        if len(free) > max(0, limit - len(pinned) - len(held_b)):
            breaks.append({"code": "over_cap", "day": ds, "text": f"{ds} has {len(free) + len(pinned) + len(held_b)} tasks, cap {limit}"})
        if len(pinned) > limit:
            flags.append(f"{ds}: you put {len(pinned)} tasks there yourself (cap {limit})")
        if held_b and len(pinned) + len(held_b) > limit:
            flags.append(f"{ds}: {len(pinned) + len(held_b)} tasks have this day set (cap {limit}); they stay, move one on the War Map if needed")
        if sum(1 for b in bl if b.get("insert")) > 1:
            breaks.append({"code": "inserts", "day": ds, "text": f"{ds} has more than 1 bottleneck insert"})
        timed = sorted((hm(b.get("start")), hm(b.get("end")), b) for b in bl if not b.get("pinned"))
        for (s1, e1, b1), (s2, e2, b2) in zip(timed, timed[1:]):
            if s1 is None or s2 is None or e1 is None:
                breaks.append({"code": "bad_time", "day": ds, "text": f"{ds}: a block has no time"})
                break
            if s2 < e1:
                breaks.append({"code": "overlap", "day": ds, "text": f"{ds}: '{b1['title'][:40]}' overlaps '{b2['title'][:40]}'"})
        if d:
            if d.get("sleep_fallback"):
                msg = f"no sleep times for {person}"
                if msg not in flags:
                    flags.append(msg)
            for s, e, b in timed:
                if b.get("kind") in ("meet", "sell"):
                    continue   # a wall is where it is (the shared meeting, the COS's sales shift)
                if s is not None and e is not None and (s < d.get("wake", 0) or e > d.get("bed", DAY_END)):
                    breaks.append({"code": "asleep", "day": ds, "text": f"{ds}: '{b['title'][:40]}' {b['start']}-{b['end']} is outside "
                                                                         f"{fmt(d.get('wake', 0))}-{fmt(d.get('bed', DAY_END))}"})
        for b in bl:
            if b.get("kind") in ("task", "top3") and not b.get("pinned") and int(b.get("minutes") or 0) < cap["min_block"]:
                breaks.append({"code": "short", "day": ds, "text": f"{ds}: '{b['title'][:40]}' is {b.get('minutes')} min (min {cap['min_block']})"})
        n_flow = sum(1 for b in bl if b.get("kind") == "flow")
        if rec.get("work") and n_flow != 1:
            breaks.append({"code": "flow", "day": ds, "text": f"{ds}: {n_flow} workflow blocks (must be 1)"})
        for b in bl:   # only the spread may not pass a deadline: the person's own move and the COS's / Rosie's Top 3 are their call
            if b.get("key") and b.get("kind") == "task" and not b.get("pinned") and not b.get("held"):
                t = next((x for x in tasks if x["key"] == b["key"]), None)
                if t and t.get("due") and ds > t["due"]:
                    breaks.append({"code": "deadline", "day": ds, "text": f"'{b['title'][:40]}' on {ds}, after its deadline {t['due']}"})
            if b.get("key") and b.get("kind") == "task" and not b.get("pinned") and b["key"] not in pins:   # planflow-1122 (1)
                t = next((x for x in tasks if x["key"] == b["key"]), None)
                if t and is_held(t, str(plan.get("from") or ""), set(ctx)) and ds != t["day"]:
                    breaks.append({"code": "held_moved", "day": ds, "text": f"'{b['title'][:40]}' is set for {t['day']} but planned on {ds}"})
    for r in plan.get("later") or []:
        seen.setdefault(r["key"], []).append("later")
    for k in sorted(open_keys):
        n = len(seen.get(k) or [])
        if n == 0:
            breaks.append({"code": "lost", "text": f"task {k} is on no day and not in Later"})
        elif n > 1:
            breaks.append({"code": "duplicate", "text": f"task {k} shows {n} times ({', '.join(seen[k])})"})
    for k in sorted(set(seen) - open_keys):
        breaks.append({"code": "unknown", "text": f"{k} is planned but is not an open task"})
    horizon = set(ctx)
    for k, p in sorted(pins.items()):
        if k not in open_keys or p.get("day") not in horizon:
            continue
        b = next((b for b in ((plan.get("days") or {}).get(p["day"]) or {}).get("blocks") or [] if b.get("key") == k), None)
        if not b or (b["start"], b["end"]) != (fmt(hm(p["start"]) or 0), fmt(hm(p["end"]) or 0)):
            breaks.append({"code": "moved", "day": p["day"], "text": f"your own move of {k} to {p['day']} {p['start']} was not kept"})
    return breaks, flags


# ------------------------------------------------------------------------------------------------ io
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _Lock:
    def __enter__(self):
        self.fh = open(LOCKF, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def enabled() -> bool:
    return caps()["on"]


def _mutate(fn):
    with _Lock():
        d = _load(STORE, {}) or {}
        r = fn(d)
        d["updated_at"] = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
        _save(STORE, d)
    return r


# ---- inputs (live reads; each falls back, never raises)
def _dp():
    import day_planner as DP
    return DP


def week_tasks(person: str, today: date) -> list:
    """Open Week Board tasks of the person: this week's and last week's (a task is not lost at the week turn)."""
    try:
        import week_targets as WT
        d = WT.WM.load()
    except Exception:  # noqa: BLE001
        return []
    mon = today - timedelta(days=today.weekday())
    heist, auto = set(), set()
    try:   # heistauto-1129: setups of a heist whose stage the autopilot runs are not his tasks (game_events.drop_autopilot_heists)
        import game_events as G
        every = G.heists_with_carry(G._src_weeks(), d.get("weeks") or {}, today)
        kept = {id(h) for h in G.drop_autopilot_heists(every)}
        for h in every:
            for st in h.get("steps") or []:
                if id(h) in kept:
                    heist.add(str(st.get("id")))
                    continue
                # the heist is on autopilot; a setup whose own words name a stage the person still runs (sourcing: manual) stays his
                own = {"title": st.get("text"), "model": h.get("model")}
                if G.heist_stage(own) is None or not G.drop_autopilot_heists([own]):
                    auto.add(str(st.get("id")))
    except Exception:  # noqa: BLE001
        heist, auto = set(), set()
    out = []
    for wk in ((mon - timedelta(days=7)).isoformat(), mon.isoformat(), (mon + timedelta(days=7)).isoformat()):   # planflow-1122: + next week
        for t in ((d.get("weeks") or {}).get(wk) or {}).get("tasks") or []:
            if not isinstance(t, dict) or t.get("owner") != person or t.get("done") or not t.get("id") or str(t["id"]) in auto:
                continue
            due = t.get("due") or t.get("deadline")
            out.append({"key": "wt:" + str(t["id"]), "title": " ".join(str(t.get("text") or "Task").split())[:160],
                        "day": str(t.get("day") or "") or None, "time": t.get("time"), "due": str(due)[:10] if due else None,
                        "estimate": t.get("minutes"), "bot": False, "prio": 1.5,
                        "source": "heist" if str(t["id"]) in heist else source_of(t.get("created_by")),
                        "src": {"kind": "week", "id": str(t["id"]), "week": wk, "notes": str(t.get("notes") or "")[:400]}})
    return out


def day_items(person: str, today: date, horizon: int) -> list:
    """One-off Daily Planner items of the person from today on, not folded into a step and not a Week Board copy."""
    try:
        rows = (_load(_dp().ITEMS, {}) or {}).get("items") or []
    except Exception:  # noqa: BLE001
        return []
    lo, hi = today.isoformat(), (today + timedelta(days=horizon)).isoformat()
    seen, out = set(), []
    for i in rows:
        if (not isinstance(i, dict) or i.get("person") != person or i.get("off") or i.get("merge_into") or not i.get("id")
                or not lo <= str(i.get("day") or "") <= hi or str(i.get("note") or "").startswith("weektask:")):
            continue
        k = item_key(i)
        if k in seen:
            continue
        seen.add(k)
        out.append({"key": k, "title": " ".join(str(i.get("title") or "Item").split())[:160], "day": i["day"], "time": i.get("at"),
                    "due": i.get("due"), "estimate": i.get("estimate"), "bot": not is_person_item(i), "by": i.get("by"),
                    "prio": 0 if i.get("rank") == "top" else 3.5, "source": source_of(i.get("by")),
                    "src": {"kind": "item", "id": i["id"], "link": i.get("link") or "", "done_means": i.get("done_means") or "",
                            "extra": list(i.get("extra") or [])[:8], "note": i.get("note") or ""}})
    return out


def weekly_tasks(person: str, today: date, horizon: int) -> list:
    """The planner's own weekly person tasks (Vincent: Mon 20 new creators, Fri flagged handles) on their weekday, due that Sunday."""
    if person != "Vincent":
        return []
    out = []
    for n in range(horizon):
        d = today + timedelta(days=n)
        sun = (d + timedelta(days=6 - d.weekday())).isoformat()
        try:
            import daily_mits as _DMC
            _weekly = _DMC.weekly_on()
        except Exception:  # noqa: BLE001
            _weekly = False
        if d.weekday() == 1 and not _weekly:   # the rule in force until R-ADD-SOURCES (amended) is live
            out.append({"key": f"pw:w-creators:{d.isoformat()}", "title": "Add 5-10 new creators for Stage A", "day": d.isoformat(), "due": sun,
                        "estimate": 45, "bot": False, "prio": 5, "source": "system", "src": {"kind": "weekly", "id": "w-creators"}})
        # Removed stale Nov 25 auto-MIT rule ("Add 20 new creators on Sourcing") on 2026-12-06.
        if d.weekday() == 4:
            out.append({"key": f"pw:w-cleanup:{d.isoformat()}", "title": "Replace the flagged creator handles", "day": d.isoformat(), "due": sun,
                        "estimate": 30, "bot": False, "prio": 5, "source": "system", "src": {"kind": "weekly", "id": "w-cleanup"}})
    return out


def _clock_store() -> dict:
    try:
        import week_clock as WC
        return WC._live()
    except Exception:  # noqa: BLE001
        return {"people": {}}


def pins_of(person: str, today: date, store: dict | None = None) -> dict:
    """The person's own moves of tasks from today on: War Map / Weekday day moves (wt: keys and planner task blocks) and pins."""
    ps = ((store if store is not None else _clock_store()).get("people") or {}).get(person) or {}
    out = {}
    for ds, m in sorted((((ps.get("moves") or {}).get("day")) or {}).items()):
        if ds < today.isoformat():
            continue
        for k, v in (m or {}).items():
            if str(k).startswith("wt:") and isinstance(v, list) and len(v) == 2:
                out[k] = {"day": ds, "start": v[0], "end": v[1]}
    for k, p in sorted((ps.get("pins") or {}).items()):
        if isinstance(p, dict) and str(p.get("day") or "") >= today.isoformat():
            out[k] = {"day": p["day"], "start": p.get("start"), "end": p.get("end")}
    return out


def _walls(person: str, d: date, times: dict) -> list:
    """Meetings (shared afternoon slots, same order as the day planner) and the COS's sales shifts: the spread never overlaps them."""
    wd = d.weekday()
    names = {"Vincent": {0: [("w-review", "Weekly review with Elle", 30)], 3: [("w-pulse", "Pulse check with Elle", 30)],
                         4: [("w-accounts", "Agree next week's accounts and spares with Elle", 30)]},
             "Elle": {0: [("w-review", "Weekly review with Vincent", 30)], 3: [("w-pulse", "Lead the pulse check", 30)],
                      4: [("w-accounts", "Agree next week's accounts and spares with Vincent", 30)]}}
    meets = list(names[person].get(wd) or [])
    if d.day == 1:
        meets.append(("m-review", "Monthly review", 90))
    order = {k: i for i, k in enumerate(("w-review", "w-pulse", "w-creators", "w-cleanup", "w-accounts", "m-review"))}
    t = hm(times.get("meetings") or "14:30") or 14 * 60 + 30
    out = []
    for mid, title, mins in sorted(meets, key=lambda x: order.get(x[0], 9)):
        out.append({"id": mid, "kind": "meet", "title": title, "start": fmt(t), "end": fmt(t + mins)})
        t += mins
    for i, w in enumerate(times.get("sell") or []):
        if isinstance(w, (list, tuple)) and len(w) == 2 and hm(w[0]) is not None and hm(w[1]) is not None:
            out.append({"id": f"sell-{i + 1}", "kind": "sell", "title": "Sales shift", "start": w[0], "end": w[1]})
    return out


def day_contexts(person: str, today: date, n: int, cap: dict, flow: dict | None = None, not_before: int | None = None) -> tuple[list, list]:
    """Each day's frame: work day or not, work windows (PLAN_TIMES; a day without a line takes the newest line's windows, flagged),
    wake .. bed (sleep steps, the week clock's wake time; none = fallback, flagged), walls, the workflow block."""
    flags = []
    try:
        import plan_times as PT
    except Exception:  # noqa: BLE001
        PT = None
    try:
        import calendar_board as CB
        steps = CB._sop_steps(person)
    except Exception:  # noqa: BLE001
        CB, steps = None, []
    ps = ((_clock_store().get("people") or {}).get(person)) or {}
    last_times = None
    for back in range(0, 8):
        try:
            last_times = PT.times(person, today - timedelta(days=back)) if PT else None
        except Exception:  # noqa: BLE001
            last_times = None
        if last_times and last_times.get("windows"):
            break
    out = []
    for k in range(n):
        d = today + timedelta(days=k)
        ds = d.isoformat()
        try:
            tm = (PT.times(person, d) if PT else None) or {}
        except Exception:  # noqa: BLE001
            tm = {}
        if not tm.get("windows"):
            if last_times and last_times.get("windows"):
                tm = {**last_times, **{x: y for x, y in tm.items() if y}}
                flags.append(f"no plan times for {person} on {ds}: used the newest line")
            else:
                tm = {"windows": [list(w) for w in _dp().PEOPLE[person]["windows"]], **tm}
                flags.append(f"no plan times for {person} on {ds}: built-in hours")
        wake = bed = None
        fallback = False
        try:
            if CB:
                wake = hm(CB._personal_at(steps, CB._plan_times(person, d), "wake")[0])
                bed = hm(CB._personal_at(steps, CB._plan_times(person, d), "sleep")[0])
        except Exception:  # noqa: BLE001
            pass
        w_own = hm(((ps.get("wake") or {}).get(ds)))
        if w_own is not None:
            wake = w_own
        if wake is None or bed is None or bed <= (wake or 0):
            wake, bed, fallback = hm(FALLBACK_SLEEP[person][0]), hm(FALLBACK_SLEEP[person][1]), True
        wins = [[hm(a), hm(z)] for a, z in (tm.get("windows") or []) if hm(a) is not None and hm(z) is not None and hm(z) > hm(a)]
        if k == 0 and not_before is not None:   # a re-plan during the day starts from now, never in the past
            wins = [[max(a, not_before), z] for a, z in wins if z - max(a, not_before) >= cap["min_block"]]
            if wake is not None and bed is not None and not_before < bed:
                wake = max(wake, not_before)
        f = dict(flow or {})
        if k:
            f["steps"] = []   # a later day's steps are built on its own morning
        mv = None
        try:
            import week_clock as WC
            mv = WC.resolve(ps, d, "b:flow")
        except Exception:  # noqa: BLE001
            pass
        if mv:
            f["start"], f["pinned"] = mv[0], True
            f["minutes"] = max(hm(mv[1]) - hm(mv[0]), cap["min_block"]) if hm(mv[1]) and hm(mv[0]) is not None else f.get("minutes")
        out.append({"date": ds, "work": d.weekday() in cap["workdays"][person], "windows": wins, "wake": wake, "bed": bed,
                    "sleep_fallback": fallback, "walls": _walls(person, d, tm), "flow": f, "hold": _holds(person, d)})   # habithold-1127
    return out, flags


def top3_of(person: str, day: date, tasks: list) -> list:
    """Today's MITs (the COS's / Rosie's, core/daily_mits ledger; before the morning write: what it will write). A MIT whose words
    are an open task's IS that task (no second block)."""
    ov = ((((_load(STORE, {}) or {}).get("top3") or {}).get(person) or {}).get(day.isoformat()))
    if isinstance(ov, list) and ov:   # a Top 3 the COS / Rosie (or Vincent's cleanup) set for the day, with the task or step it is
        return [{"text": str(x.get("text") or "")[:160], "key": x.get("key"), "step": x.get("step"), "estimate": x.get("estimate"),
                 "by": x.get("by")} for x in ov[:3] if isinstance(x, dict) and x.get("text")]
    rows, bn = [], None
    try:
        import daily_mits as DM
        led = ((DM.load().get("days") or {}).get(day.isoformat()) or {}).get(person) or {}
        slots = led.get("slots") or {}
        rows = [str((slots[k] or {}).get("text") or "") for k in sorted(slots, key=lambda x: int(x) if str(x).isdigit() else 9)]
        prop = (led.get("auto") or {}).get("proposed") or []
        if not rows:
            rows = [str(p.get("text") or "") for p in prop]
        bn = next((p for p in prop if isinstance(p, dict) and p.get("src") == "bottleneck"), None)
        if bn is None:   # planflow-1122 (3): the bottleneck goes first even when the COS / Rosie wrote the MITs
            bn = next((c for c in DM.candidates(person, day.isoformat()) if c.get("src") == "bottleneck"), None)
    except Exception:  # noqa: BLE001
        rows = rows or []
    by = {_norm(t["title"]): t for t in tasks if not t.get("parked")}
    out = []
    for r in order_top3([{"text": r[:160]} for r in rows if r.strip()], bn, tasks, day.isoformat()):
        t = by.get(_norm(r["text"]))
        out.append({"text": r["text"][:160], "key": r.get("key") or (t["key"] if t else None)})
    return out


def _conf_list(name: str, person: str) -> list:
    v = ((_load(CONF, {}) or {}).get(name) or {}).get(person)
    return v if isinstance(v, list) else []


def flow_from_blocks(person: str, blocks: list, cap: dict, skip: set | None = None) -> dict:
    """The day's routine steps (every planner block that is not a meeting, a sales shift or a task) as ONE workflow block.
    state/day_caps.json: retired_steps {person: [block ids]} leave it; flow_steps {person: [{id, title, minutes, done_means, link}]}
    are standing routine steps (Vincent's cleanup Nov 22); `skip` = steps the COS / Rosie put in today's Top 3."""
    steps = []
    retired = set(_conf_list("retired_steps", person)) | set(skip or ())
    for b in blocks:
        if kind_of(b) != "flow" or b.get("id") in retired:
            continue
        steps.append({k: b.get(k) for k in ("id", "title", "minutes", "done_means", "link", "subject", "extra", "info", "posts", "items", "auto", "sig")
                      if b.get(k) is not None})
    for x in _conf_list("flow_steps", person):
        if isinstance(x, dict) and x.get("id") and x["id"] not in retired and not any(s["id"] == x["id"] for s in steps):
            steps.append({k: x[k] for k in ("id", "title", "minutes", "done_means", "link") if x.get(k) is not None})
    steps.append({"id": "checkin", "title": "Evening check-in: tick what you did", "minutes": 5, "subject": "checkin",
                  "done_means": "the check-in is saved in the Daily Planner"})
    mins = sum(int(s.get("minutes") or 0) for s in steps)
    mins = max(cap["min_block"], -(-mins // 15) * 15)
    return {"minutes": mins, "steps": steps}


def kind_of(b: dict) -> str:
    bid = str(b.get("id") or "")
    if bid in MEET:
        return "meet"
    if bid.startswith("sell-"):
        return "sell"
    if bid in WEEKLY_TASKS:
        return "weekly"
    if bid.startswith("x-"):
        return "item"
    return "flow"


def inputs(person: str, today: date, raw_blocks: list | None = None, cap: dict | None = None, not_before: int | None = None) -> dict:
    cap = cap or caps()
    n = cap["horizon"]
    tasks = week_tasks(person, today) + day_items(person, today, n) + weekly_tasks(person, today, n)
    if raw_blocks is not None:   # today's planner weekly blocks are the real ones (titles with today's numbers)
        for b in raw_blocks:
            if kind_of(b) == "weekly":
                k = f"pw:{b['id']}:{today.isoformat()}"
                for t in tasks:
                    if t["key"] == k:
                        t["title"] = str(b.get("title") or t["title"])[:160]
    seen, uniq = set(), []
    for t in tasks:
        if t["key"] not in seen:
            seen.add(t["key"])
            uniq.append(t)
    tasks = uniq
    parked = ((_load(STORE, {}) or {}).get("parked") or {}).get(person) or {}
    for t in tasks:
        p = parked.get(t["key"])
        if isinstance(p, dict) and (p.get("own_day") or None) == (t.get("day") or None):
            t["parked"] = True
    pins = pins_of(person, today)
    if raw_blocks is None:   # a re-plan of the coming days: today's stored plan stands as it is (its tasks count where they are)
        try:
            DP = _dp()
            stored = (((DP._load(DP.PLANS, {}) or {}).get("days") or {}).get(today.isoformat()) or {}).get(person) or []
        except Exception:  # noqa: BLE001
            stored = []
        if any(b.get("shape") for b in stored):
            keys = {t["key"] for t in tasks}
            for b in stored:
                if b.get("key") in keys and b.get("key") not in pins:
                    pins[b["key"]] = {"day": today.isoformat(), "start": b.get("start"), "end": b.get("end")}
            loc = _now().astimezone(ICT)
            if loc.date() == today and not_before is None:
                not_before = loc.hour * 60 + loc.minute
    top3 = top3_of(person, today, tasks)
    skip = {x["step"] for x in top3 if x.get("step")}
    flow = (flow_from_blocks(person, raw_blocks, cap, skip) if raw_blocks is not None
            else (_last_flow(person) or {"minutes": cap["min_block"], "steps": []}))
    days, flags = day_contexts(person, today, n, cap, flow, not_before)
    if raw_blocks is None:   # coming days: only a Top 3 the COS / Rosie already set for that day
        ov = (((_load(STORE, {}) or {}).get("top3") or {}).get(person) or {})
        top3 = {ds: top3_of(person, date.fromisoformat(ds), tasks) for ds in sorted(ov)
                if today.isoformat() < ds <= (today + timedelta(days=n - 1)).isoformat()}
    return {"tasks": tasks, "days": days, "flags": flags, "pins": pins, "top3": top3, "cap": cap, "flow": flow}


def _last_flow(person: str) -> dict | None:
    f = (((_load(STORE, {}) or {}).get("flow") or {}).get(person))
    return f if isinstance(f, dict) else None


# ------------------------------------------------------------------------------------------------ build + keep last good
def build(person: str, today: date, raw_blocks: list | None = None, inp: dict | None = None) -> dict:
    """Plan + check. {plan, breaks, flags, inputs}. Pure apart from the reads in inputs()."""
    inp = inp or inputs(person, today, raw_blocks)
    plan = plan_week(person, today, inp["tasks"], inp["days"], inp["cap"], inp["pins"], inp["top3"])
    breaks, flags = check_plan(person, plan, inp["tasks"], inp["days"], inp["cap"], inp["pins"])
    plan["flags"] = sorted(set(plan["flags"] + flags + inp["flags"]))
    return {"plan": plan, "breaks": breaks, "inputs": inp}


def commit(person: str, today: date, res: dict, why: str = "build") -> dict:
    """Store a good plan as the person's forward plan; a broken one is NOT stored: the last good one stays, the break is kept for the
    Doctor and the Board. Returns {ok, kept_from}."""
    now = _now().strftime("%Y-%m-%dT%H:%M:%SZ")
    ok = not res["breaks"]

    def f(d):
        last = (d.setdefault("plans", {}).get(person)) or {}
        if ok:
            d["plans"][person] = {**res["plan"], "at": now, "why": why}
            if res.get("flow") is not None:
                d.setdefault("flow", {})[person] = {"minutes": res["flow"].get("minutes"), "steps": []}
            d.setdefault("breaks", {})[person] = []
        else:
            d.setdefault("breaks", {})[person] = [{**b, "at": now, "why": why} for b in res["breaks"][:20]]
        d.setdefault("decisions", {})[person] = res["plan"].get("decisions") or []
        d.setdefault("flags", {})[person] = (res["plan"].get("flags") or [])[:20]
        return {"ok": ok, "kept_from": None if ok else last.get("at")}
    return _mutate(f)


def last_good_day(person: str, ds: str) -> dict | None:
    p = ((_load(STORE, {}) or {}).get("plans") or {}).get(person) or {}
    return (p.get("days") or {}).get(ds)


# ------------------------------------------------------------------------------------------------ to planner blocks (today)
def to_blocks(person: str, day: date, rec: dict, raw_blocks: list, flow: dict) -> list:
    """Today's plan as Daily Planner blocks (same fields as day_planner.place(), so cards, Self and the clock work as before)."""
    DP = _dp()
    by_id = {b["id"]: b for b in raw_blocks}
    out = []
    for b in rec.get("blocks") or []:
        base = {"start": b["start"], "end": b["end"], "minutes": b["minutes"]}
        if b["kind"] == "flow":
            steps = flow.get("steps") or []
            nb = {**DP._blk("flow", FLOW_TITLE[person], b["minutes"], "every step below is ticked (each one has its own done-means)",
                            DP.PEOPLE[person]["page"], 1, subject="flow"), **base, "steps": steps,
                  "extra": [f"{s.get('title')} ({s.get('minutes')} min)" for s in steps]}
        elif b["kind"] in ("meet", "sell"):
            src = by_id.get(b["id"]) or {}
            nb = {**(src or DP._blk(b["id"], b["title"], b["minutes"], "done together", "week", 5)), **base}
            if b["kind"] == "sell" and not src:
                nb.update(done_means="the shift is worked in the chat app; today's NET shows on the War Room Sales desk", prio=1)
        else:
            s = b.get("src") or {}
            if s.get("kind") == "weekly" and by_id.get(s.get("id")):
                nb = {**by_id[s["id"]], **base}
            elif s.get("kind") == "item":
                nb = DP._blk(b["id"], b["title"], b["minutes"], s.get("done_means") or "done", (s.get("link") or "myday").lstrip("#"), 1.5,
                             subject="task:" + str(b.get("key") or b["id"]))
                nb.update(base, item=s.get("id"), extra=list(s.get("extra") or []))
                if s.get("note"):
                    nb["note"] = s["note"]
            else:
                notes = [x[:160] for x in str(s.get("notes") or "").split("\n") if x.strip()][:6]
                nb = DP._blk(b["id"], b["title"], b["minutes"], "it is ticked here or on the Week Board", "myday", 1.5, subject="task:" + str(b.get("key") or b["id"]))
                nb.update(base, extra=(["Notes: " + notes[0]] + notes[1:]) if notes else [])
                if s.get("kind") == "week":
                    nb.update(note=f"weektask:{s['id']}", wt_week=s.get("week"))
            nb["key"], nb["own_day"] = b.get("key"), b.get("own_day")
            if b["kind"] == "top3":
                nb["top"] = b.get("top")
                nb["prio"] = 0.5
            if b.get("pinned"):
                nb["pinned"] = True
            for fl in ("held", "insert"):   # planflow-1122
                if b.get(fl):
                    nb[fl] = True
        if b["kind"] == "top3" and not b.get("key"):
            st = by_id.get(b.get("step")) if b.get("step") else None
            if st:   # a routine step the COS / Rosie made today's Top 3: its own finish line and page, a focus block
                nb = {**st, **base, "id": b["id"], "title": b["title"], "top": b.get("top"), "prio": 0.5, "step_of": st["id"]}
            else:
                nb = {**DP._blk(b["id"], b["title"], b["minutes"], "the MIT is done (tick it here or in Self)", "warmap/mits", 0.5,
                                subject=f"top:{_h(b['title'])}"), **base, "top": b.get("top")}
        nb["shape"] = b["kind"]
        nb["source"] = b.get("source") or "system"
        nb["extra"] = [f"Source: {nb['source']}"] + [x for x in (nb.get("extra") or []) if not str(x).startswith("Source: ")]
        nb["card_title"] = DP._card_title(nb)
        out.append(nb)
    return sorted(out, key=lambda x: (x["start"], x["id"]))


def plan_today(person: str, day: date, raw_blocks: list, now: datetime | None = None) -> list | None:
    """The 06:30 build for one person when the switch is on: the shaped day as planner blocks, or None (the caller keeps the old
    build). A broken plan never ships: the last good plan's day is used, else None. Built during the day = from now on."""
    nb = None
    if now is not None and now.astimezone(ICT).date() == day:
        loc = now.astimezone(ICT)
        nb = loc.hour * 60 + loc.minute + (-(loc.minute) % 5)
    inp = inputs(person, day, raw_blocks, not_before=nb)
    res = build(person, day, raw_blocks, inp)
    flow = inp["flow"]
    res["flow"] = flow
    st = commit(person, day, res, "06:30 build")
    rec = res["plan"]["days"].get(day.isoformat()) if st["ok"] else last_good_day(person, day.isoformat())
    if not rec:
        return None
    return to_blocks(person, day, rec, raw_blocks, flow)


def refresh_forward(today: date | None = None, why: str = "refresh") -> dict:
    """Re-plan both people's next days (after a clock move, every refresh): never touches today's stored planner blocks."""
    today = today or _now().astimezone(ICT).date()
    out = {}
    for person in PEOPLE:
        try:
            res = build(person, today)
            out[person] = {**commit(person, today, res, why), "breaks": [b["text"] for b in res["breaks"]]}
        except Exception as exc:  # noqa: BLE001
            out[person] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return out


def self_test(today: date | None = None) -> dict:
    """planner_doctor: the daily self-test after the 06:30 build. Both people, next 7 days, every invariant; the result is what the
    Doctor reads (state/day_shape.json selftest + breaks)."""
    today = today or _now().astimezone(ICT).date()
    out = {"at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "date": today.isoformat(), "people": {}}
    for person in PEOPLE:
        try:
            res = build(person, today)
            out["people"][person] = {"ok": not res["breaks"], "breaks": res["breaks"], "flags": res["plan"]["flags"],
                                     "decisions": res["plan"]["decisions"]}
        except Exception as exc:  # noqa: BLE001
            out["people"][person] = {"ok": False, "breaks": [{"code": "crash", "text": f"{type(exc).__name__}: {str(exc)[:200]}"}]}
    _mutate(lambda d: d.__setitem__("selftest", out))
    return out


# ------------------------------------------------------------------------------------------------ refresh gate (10-min fold-in)
def admit(person: str, day: date, item: dict, blocks: list) -> tuple[str, dict | None]:
    """An item that arrives after the morning plan: ("attach", block) = it is a task already on today's plan; ("add", None) = it is
    the person's own task, today has room and its plan says today; ("insert", None) = a bot's / Push's bottleneck task and today has
    no insert yet (planflow-1122, max 1 a day, outside the cap); ("skip", None) = a second bot item today, over the cap or planned on
    another day (the forward plan shows it there)."""
    k = item_key(item)
    hit = next((b for b in blocks if b.get("key") == k), None)
    if hit:
        return "attach", hit
    if not is_person_item(item):   # planflow-1122: a bot's bottleneck task takes today's one insert slot, else the forward plan
        return ("skip", None) if any(b.get("insert") for b in blocks) else ("insert", None)
    cap = caps()
    n = sum(1 for b in blocks if b.get("shape") == "task" and not b.get("pinned") and not b.get("held") and not b.get("insert"))
    if n >= cap["extras"].get(person, 2):
        return "skip", None
    fwd = (((_load(STORE, {}) or {}).get("plans") or {}).get(person) or {}).get("days") or {}
    elsewhere = any(b.get("key") == k for ds, r in fwd.items() if ds != day.isoformat() for b in (r or {}).get("blocks") or [])
    return ("skip", None) if elsewhere else ("add", None)


# ------------------------------------------------------------------------------------------------ carry-over (R-CHECKIN)
def carry(person: str, day: date, blocks: list, done: dict, dry: bool = False) -> list:
    """Evening: a task not done today counts one carried day (once per day). At 2 it is parked in Later and ONE card goes to the
    COS (Vincent) or Rosie (Elle) with a default; a done task clears its count. Returns the cards made [(key, title)]."""
    ds = day.isoformat()
    made = []

    def f(d):
        cs = d.setdefault("carry", {}).setdefault(person, {})
        pk = d.setdefault("parked", {}).setdefault(person, {})
        for b in blocks:
            k = b.get("key")
            if not k or b.get("shape") not in ("task", "top3"):
                continue
            if done.get(b["id"]):
                cs.pop(k, None)
                continue
            r = cs.setdefault(k, {"n": 0, "last": None})
            if r["last"] != ds:
                r["n"], r["last"] = r["n"] + 1, ds
            if r["n"] >= 2 and k not in pk:
                pk[k] = {"at": ds, "title": b.get("title"), "own_day": b.get("own_day")}
                made.append((k, str(b.get("title") or "")))
        return made
    if dry:
        return []
    _mutate(f)
    for k, title in made:
        _carry_card(person, k, title, day)
    return made


def own_day_of(person: str, key: str, today: date) -> str | None:
    t = next((t for t in week_tasks(person, today) + day_items(person, today, 7) if t["key"] == key), None)
    return (t or {}).get("day")


def _carry_card(person: str, key: str, title: str, day: date) -> None:
    by = (day + timedelta(days=2)).isoformat()
    text = (f"{person}'s task carried 2 days: {title[:120]}. Pick one: drop it, give it to a bot, or schedule a day (move it on the "
            f"War Map). Default: it stays in Later, off {person}'s day, until you pick (by {by}).")
    try:
        if person == "Vincent":
            import auto_verdict as AV
            AV._card("custom", "chief", f"Vincent's task carried 2 days: {title}"[:200], f"{WORDS}. {text}", "",
                     f"dayshape-carry-{person}-{_h(key, 12)}", True, links_ok=False, notice=True)
        else:
            import sensors_watch as SW
            SW.oneoff(f"dayshape-carry-{person}-{_h(key, 12)}", "rosie", f"carried task {title[:80]}", "Elle", text, False)
    except Exception:  # noqa: BLE001  the park stands; the Board shows it in Later either way
        pass


def decision_cards(person: str, today: date, decisions: list, dry: bool = False) -> list:
    """A full week -> ONE card per person per week to the COS / Rosie: "week is full: N tasks need a decision"."""
    out = []
    mon = (today - timedelta(days=today.weekday())).isoformat()
    for x in decisions or []:
        if x.get("code") != "week_full":
            continue
        key = f"dayshape-weekfull-{person}-{mon}"
        text = f"{person}'s {x['text']}. Default: {x['default']}. The list is on the Board (Later)."
        out.append(key)
        if dry:
            continue
        try:
            if person == "Vincent":
                import auto_verdict as AV
                AV._card("custom", "chief", f"Vincent's week is full: {x['n']} tasks need a decision", f"{WORDS}. {text}", "", key, True,
                         links_ok=False, notice=True)
            else:
                import sensors_watch as SW
                SW.oneoff(key, "rosie", f"Elle's week is full ({x['n']})", "Elle", text, False)
        except Exception:  # noqa: BLE001
            pass
    return out


# ------------------------------------------------------------------------------------------------ the Board's Today card
def board(person: str, day: date | None = None) -> dict:
    """{date, top3, rhythm, extras, later_count, later, check, caps} for the Board (dispatch: GET /api/dayshape/v1?person=)."""
    day = day or _now().astimezone(ICT).date()
    ds = day.isoformat()
    DP = _dp()
    plans = DP._load(DP.PLANS, {}) or {}
    blocks = ((plans.get("days") or {}).get(ds) or {}).get(person) or []
    ck = (((DP._load(DP.CHECKINS, {}) or {}).get(ds) or {}).get(person) or {}).get("blocks") or {}
    st = DP._card_states([b.get("card") for b in blocks if b.get("card")])
    store = _load(STORE, {}) or {}
    fwd = ((store.get("plans") or {}).get(person) or {})

    def done(b):
        return st.get(b.get("card")) == "done" or ck.get(b["id"]) is True

    def row(b):
        return {"id": b["id"], "title": b.get("card_title") or b.get("title"), "start": b.get("start"), "end": b.get("end"),
                "minutes": b.get("minutes"), "done": done(b), "link": b.get("link"), "card": b.get("card"), "pinned": bool(b.get("pinned")),
                "source": b.get("source") or "system"}
    shaped = any(b.get("shape") for b in blocks)
    top3 = [row(b) for b in blocks if b.get("shape") == "top3"]
    flow = next((b for b in blocks if b.get("shape") == "flow"), None)
    rhythm = None
    if flow:
        steps = [{"id": s.get("id"), "title": s.get("title"), "minutes": s.get("minutes"), "done": ck.get(s.get("id")) is True,
                  "link": s.get("link")} for s in flow.get("steps") or []]
        rhythm = {**row(flow), "steps": steps, "done_n": sum(1 for s in steps if s["done"]), "n": len(steps),
                  "walls": [row(b) for b in blocks if b.get("shape") in ("meet", "sell")]}
    extras = [row(b) for b in blocks if b.get("shape") == "task"]
    later = list(fwd.get("later") or [])
    brk = (store.get("breaks") or {}).get(person) or []
    check = {"ok": not brk, "line": None}
    if brk:
        check["line"] = f"plan check failed: {brk[0]['text'][:120]} · kept {'the last good plan' if fwd else 'the old plan'}"
    upcoming = [{"date": d, "tasks": [b["title"] for b in (r.get("blocks") or []) if b.get("kind") in ("task", "top3")]}
                for d, r in sorted((fwd.get("days") or {}).items()) if d > ds]
    cap = caps()
    return {"ok": True, "date": ds, "person": person, "shaped": shaped, "top3": top3, "rhythm": rhythm, "extras": extras,
            "extras_cap": cap["extras"].get(person), "later_count": len(later), "later": later[:50], "next_days": upcoming,
            "check": check, "decisions": (store.get("decisions") or {}).get(person) or [], "flags": ((store.get("flags") or {}).get(person) or [])[:10],
            "caps": {"extras": cap["extras"].get(person), "min_block": cap["min_block"], "top3_min": cap["top3_min"], "on": cap["on"]}}


def api(method: str, q: dict, person) -> tuple:
    """GET /api/dayshape/v1[?date=YYYY-MM-DD] -> (data, code). Signed-in Vincent / Elle; each sees their own (and the other's: the
    Board shows both)."""
    if person not in PEOPLE:
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 403
    who = (q.get("person") or [person])[0] if isinstance(q.get("person"), list) else (q.get("person") or person)
    if who not in PEOPLE:
        return {"ok": False, "error": "person must be Vincent or Elle"}, 400
    ds = (q.get("date") or [None])[0] if isinstance(q.get("date"), list) else q.get("date")
    try:
        return board(who, date.fromisoformat(ds) if ds else None), 200
    except ValueError as exc:
        return {"ok": False, "error": str(exc)[:200]}, 400


# ------------------------------------------------------------------------------------------------ calendar + clock hooks
def calendar_blocks(person: str, ds: str) -> list:
    """A future day's planned blocks for the Weekday calendar (only for days that have no stored 06:30 plan yet)."""
    rec = (((((_load(STORE, {}) or {}).get("plans") or {}).get(person) or {}).get("days")) or {}).get(ds) or {}
    return [b for b in rec.get("blocks") or [] if b.get("kind") in ("flow", "task", "top3")]


def find_block(person: str, ds: str, bid: str) -> dict | None:
    return next((b for b in calendar_blocks(person, ds) if str(b.get("id")) == str(bid)), None)


def doctor_causes(now: datetime | None = None) -> list:
    """For core/doctor.run: every plan-check break is a red cause owned by Coder; a choice (week full, deadline) is the COS's / Rosie's."""
    d = _load(STORE, {}) or {}
    out = []
    st = d.get("selftest") or {}
    for person in PEOPLE:
        brk = list((d.get("breaks") or {}).get(person) or []) + list(((st.get("people") or {}).get(person) or {}).get("breaks") or [])
        codes = sorted({b.get("code") for b in brk})
        if brk:
            out.append({"id": f"plan_check_{person.lower()}", "station": "plan", "owner": "code", "recheck": None, "model": "M1", "n": len(brk),
                        "oldest_h": 0, "label": f"{person}'s day plan failed its check: {brk[0].get('text', '')[:140]}"
                                                + (f" (+{len(codes) - 1} more kinds)" if len(codes) > 1 else ""),
                        "fix": "the last good plan was kept; fix core/day_shape.py (python3 core/day_shape.py selftest)",
                        "refs": codes, "sample": "", "holders": []})
        for x in (d.get("decisions") or {}).get(person) or []:
            out.append({"id": f"plan_{x.get('code')}_{person.lower()}", "station": "plan", "owner": PLANNER[person], "recheck": None, "model": "M1",
                        "n": int(x.get("n") or 1), "oldest_h": 0, "label": f"{person}: {x.get('text')}"[:200], "fix": f"default: {x.get('default')}",
                        "refs": [], "sample": "", "holders": []})
    return out


# ------------------------------------------------------------------------------------------------ cli
def _print_plan(person: str, res: dict) -> None:
    p = res["plan"]
    print(f"== {person}: breaks {len(res['breaks'])}, later {len(p['later'])}")
    for b in res["breaks"]:
        print("   BREAK", b["text"])
    for ds, rec in sorted(p["days"].items()):
        tasks = [b for b in rec["blocks"] if b["kind"] in ("task", "top3")]
        print(f"  {ds} ({'work' if rec['work'] else 'off'}) tasks {len(tasks)} (extras {rec['extras']})")
        for b in rec["blocks"]:
            print(f"     {b['start']}-{b['end']} [{b['kind']}{'*' if b.get('pinned') else ''}] {b['title'][:90]}"
                  + (f"  ({len(b.get('steps') or [])} steps)" if b["kind"] == "flow" else ""))
    for r in p["later"]:
        print(f"  LATER {r['title'][:80]} -- {r['why']}")
    for f in p["flags"]:
        print("  flag:", f)
    for x in p["decisions"]:
        print("  decision:", x["text"], "| default:", x["default"])


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["dry", "selftest", "board"])
    ap.add_argument("--person")
    ap.add_argument("--date")
    a = ap.parse_args()
    day = date.fromisoformat(a.date) if a.date else _now().astimezone(ICT).date()
    if a.cmd == "board":
        print(json.dumps(board(a.person or "Vincent", day), indent=1, ensure_ascii=False))
        return
    if a.cmd == "selftest":
        print(json.dumps(self_test(day), indent=1, ensure_ascii=False))
        return
    for person in ([a.person] if a.person else PEOPLE):
        _print_plan(person, build(person, day))


if __name__ == "__main__":
    main()
