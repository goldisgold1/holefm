"""clock-1121: the week on the clock (War Map -> Clock, mockup warmap-calendar-v1; Vincent Nov 21 "Ok make it").

Vincent: "sync the calendar with the war map so we can schedule task around and drag them, resize them", "i can dynamically change
our wake time, cause we dont wake up on time and the daily workflow change with them", "i can drag recurring stuff around or resize
it for a day, or a whole week", "include workout ... bring those in or i can add habits ... scan the self apps".

One store for what a PERSON moved (state/week_clock.json); everything else stays where it already lives:
  planner blocks      state/day_plans.json (core/day_planner.py)          -> apply_blocks() re-times them (same ids, same cards)
  sleep/workout/meals state/day_sop.json + PLAN_TIMES (core/plan_times.py) -> patch_events() re-times the calendar events
  habits              Self's metrics DB (metric_definitions; a tick = metric:log as the person) + their clock time here
Rules: a person's own move wins over the planner's time; a wake time moves every block after the planned wake by the same amount
(lights out stays); a move is for one day, for that week, or always (day > week > always). Only the signed-in person, own clock.
The Calendar (Weekday) reads core/calendar_board.people_events(), which calls patch_events(), so both show the same times.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
FILE = STATE / "week_clock.json"
LOCKF = STATE / ".week_clock.lock"
PEOPLE = ("Vincent", "Elle")
SCOPES = ("day", "week", "always")
SHARED = ("w-review", "w-pulse", "w-accounts", "m-review")
TZ = "+07:00"
_LATE = re.compile(r"\s*\(carried (\d+) days?\)")


# ------------------------------------------------------------------------------------------------ pure
def hm(s) -> int:
    a, b = str(s).strip().split(":")[:2]
    n = int(a) * 60 + int(b)
    if not (0 <= int(a) <= 23 and 0 <= int(b) <= 59):
        raise ValueError(f"{s} is not a time")
    return n


def fmt(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


def _snap(s) -> int:
    return min(int(round(hm(s) / 5.0)) * 5, 23 * 60 + 59)


def _empty() -> dict:
    return {"wake": {}, "moves": {"day": {}, "week": {}, "always": {}}, "habits": [], "own": [], "away": {}}


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def resolve(ps: dict, day: date, key: str):
    """The person's own time for this block on this day: the day's move, else the week's, else the standing one, else None."""
    mv = (ps or {}).get("moves") or {}
    for hit in (((mv.get("day") or {}).get(day.isoformat()) or {}).get(key),
                ((mv.get("week") or {}).get(_monday(day).isoformat()) or {}).get(key),
                (mv.get("always") or {}).get(key)):
        if hit:
            return list(hit)
    return None


def delta(ps: dict, day: date, planned_wake) -> int:
    """Minutes the day moved: the wake time the person set for that day minus the planned one (0 when either is missing)."""
    if ((ps or {}).get("gwd") or {}).get(day.isoformat()):   # gwd-1127: GWD already timed the day from "now": no second shift
        return 0
    w = ((ps or {}).get("wake") or {}).get(day.isoformat())
    try:
        return hm(w) - hm(planned_wake) if w and planned_wake else 0
    except ValueError:
        return 0


def place(ps: dict, day: date, key: str, start: str, end: str, planned_wake=None, shift: bool = True) -> tuple:
    mv = resolve(ps, day, key)
    if mv:
        return (mv[0], mv[1])
    d = delta(ps, day, planned_wake) if shift else 0
    s, e = hm(start), hm(end)
    if not d or s < hm(planned_wake):
        return (start, end)
    n, ln = s + d, e - s
    n = max(0, min(n, 23 * 60 + 59 - ln))
    return (fmt(n), fmt(n + ln))


def block_key(b: dict) -> str:
    n = str(b.get("note") or "")
    if n.startswith("weektask:"):   # a week task gets a new item id every day; its task id is the stable name
        return "wt:" + n.split(":", 1)[1].split()[0]
    return "b:" + str(b.get("id"))


def kind_of(b: dict) -> str:
    if str(b.get("id") or "").startswith("x-") or str(b.get("note") or "").startswith("weektask:"):
        return "proj"
    return "meet" if b.get("id") in SHARED else "rep"


def event_key(eid: str):
    p = str(eid).split(":")
    k = p[0]
    if k == "sleep":
        return "sleep" if p[-1] == "pm" else None
    if k in ("workout", "checkin"):
        return k
    if k in ("meal", "work", "habit") and len(p) >= 4:
        return f"{k}:{p[3]}"
    return None


def apply_blocks(person: str, day: date, blocks: list, planned_wake=None, store: dict | None = None) -> list:
    """Re-time a day's planner blocks from the planner's own time (kept in `base`), so running it again changes nothing.
    Returns the ids whose time changed."""
    ps = ((store if store is not None else _live()).get("people") or {}).get(person) or _empty()
    changed = []
    # crossday-1122: a step moved to another day leaves this day, and a step moved here arrives (one copy, the same card)
    ds = day.isoformat()
    gone = _away(ps).get(ds) or {}
    keep = []
    for b in blocks:
        if b.get("moved_from"):
            rec = away_rec(ps, b["moved_from"], b.get("moved_key"))
            if not rec or rec.get("to") != ds:
                changed.append(b.get("id"))
                continue
            if (b.get("start"), b.get("end")) != (rec.get("start"), rec.get("end")):
                b["start"], b["end"] = rec.get("start"), rec.get("end")
                changed.append(b.get("id"))
        elif isinstance(gone.get(block_key(b)), dict) and not block_key(b).startswith("wt:"):
            changed.append(b.get("id"))
            continue
        keep.append(b)
    have = {(b.get("moved_from"), b.get("moved_key")) for b in keep if b.get("moved_from")}
    ids = {str(b.get("id")) for b in keep}
    for origin, key, rec in arrivals(ps, ds):
        blk = rec.get("block")
        if not isinstance(blk, dict) or (origin, key) in have:
            continue
        bid = str(blk.get("id"))
        nb = {**_bare(blk), "id": bid if bid not in ids else f"{bid}~{origin[5:]}", "start": rec.get("start"), "end": rec.get("end"),
              "moved_from": origin, "moved_key": key}
        keep.append(nb)
        ids.add(nb["id"])
        changed.append(nb["id"])
    blocks[:] = keep
    for b in blocks:
        if b.get("moved_from"):
            continue
        try:
            base = list(b.get("base") or [b["start"], b["end"]])
            ns, ne = place(ps, day, block_key(b), base[0], base[1], planned_wake)
        except (KeyError, ValueError, TypeError):
            continue
        if [ns, ne] != base:
            b["base"] = base
        else:
            b.pop("base", None)
        if (b.get("start"), b.get("end")) != (ns, ne):
            b["start"], b["end"] = ns, ne
            changed.append(b.get("id"))
    return changed


# ------------------------------------------------------------------------------------------------ crossday-1122
# Vincent Nov 22: "the drag the events to other time isnt existent i told u to make it be like google calendar". A block dropped on
# another day moves for that one occurrence. One record per occurrence, kept against its OWN day: away[origin][key] = {to, start,
# end, block}. `block` = the planner block itself (planner steps only), so the new day can show it and "back to plan" can return it.
def _away(ps) -> dict:
    return (ps or {}).get("away") or {}


def _bare(b) -> dict:
    return {k: v for k, v in (b or {}).items() if k not in ("base", "moved_from", "moved_key")}


def away_rec(ps, origin: str, key):
    r = (_away(ps).get(origin) or {}).get(key)
    return r if isinstance(r, dict) else None


def arrivals(ps, ds: str) -> list:
    """(origin day, key, record) of every block moved INTO day ds."""
    return [(o, k, r) for o, m in sorted(_away(ps).items()) for k, r in sorted((m or {}).items())
            if isinstance(r, dict) and r.get("to") == ds]


def away_set(ps: dict, origin: str, key: str, ds: str, s: str, e: str, block=None) -> bool:
    """Put one occurrence (its own day + key) on day ds at s-e. Dropped back on its own day = the record goes; returns True (home)."""
    aw = ps.setdefault("away", {})
    if ds == origin:
        away_pop(ps, origin, key)
        return True
    old = (aw.get(origin) or {}).get(key) or {}
    blk = block or old.get("block")
    aw.setdefault(origin, {})[key] = {"to": ds, "start": s, "end": e, **({"block": _bare(blk)} if blk else {})}
    return False


def away_pop(ps: dict, origin: str, key: str):
    aw = ps.get("away") or {}
    rec = (aw.get(origin) or {}).pop(key, None)
    if origin in aw and not aw[origin]:
        aw.pop(origin)
    return rec if isinstance(rec, dict) else None


def relocate(events: list, people: dict, plans: dict, start: date, end: date) -> list:
    """The calendar side of a cross-day move: a moved repeat shows on its new day (same id, so it can be moved again or put back);
    a moved planner step shows on its new day from the record until that day has a stored plan (then the planner's copy shows)."""
    lo, hi = start.isoformat(), end.isoformat()
    out = []
    for e in events:
        lane, eid = str(e.get("lane") or ""), str(e.get("id") or "")
        ps = people.get(lane[2:]) if lane.startswith("p:") else None
        if ps and _away(ps) and not e.get("allDay") and e.get("start") and not eid.startswith(("plan:", "own:", "heisttask:", "mit:")):
            k, parts = event_key(eid), eid.split(":")
            rec = away_rec(ps, parts[2], k) if k and len(parts) >= 3 else None
            if rec:
                to = str(rec.get("to") or "")
                if lo <= to <= hi:
                    out.append({**e, "start": f"{to}T{rec['start']}:00{TZ}", "end": f"{to}T{rec['end']}:00{TZ}", "moved_from": parts[2],
                                "clock": {"key": k, "date": parts[2]}})
                continue
        out.append(e)
    for person, ps in people.items():
        for origin, m in sorted(_away(ps).items()):
            for key, rec in sorted((m or {}).items()):
                blk, to = (rec or {}).get("block"), str((rec or {}).get("to") or "")
                if not isinstance(rec, dict) or not lo <= to <= hi:
                    continue
                if not isinstance(blk, dict):   # a repeat from a day outside the asked days: its own event was never built here
                    if lo <= origin <= hi:
                        continue
                    kind, _, rest = str(key).partition(":")
                    eid = {"work": f"work:{person}:{origin}:{rest}", "meal": f"meal:{person}:{origin}:{rest}", "habit": f"habit:{person}:{origin}:{rest}",
                           "sleep": f"sleep:{person}:{origin}:pm", "workout": f"workout:{person}:{origin}", "checkin": f"checkin:{person}:{origin}"}.get(kind)
                    if not eid:
                        continue
                    title = next((str(h.get("title") or "Habit") for h in ps.get("habits") or [] if kind == "habit" and str(h.get("id")) == rest),
                                 {"work": "Work", "meal": "Meal", "sleep": "Sleep", "workout": "Workout", "checkin": "Check-in"}.get(kind, "Habit"))
                    out.append({"id": eid, "lane": "p:" + person, "layer": "p:" + person, "kind": kind, "kind_label": title, "color": "gray" if kind == "sleep" else "blue",
                                "title": title, "source": f"Moved on the calendar from {origin}", "link": "#day", "detail": "", "editable": False, "done": None,
                                "allDay": False, "start": f"{to}T{rec['start']}:00{TZ}", "end": f"{to}T{rec['end']}:00{TZ}", "moved_from": origin,
                                "clock": {"key": key, "date": origin}})
                    continue
                if ((plans or {}).get(to) or {}).get(person):
                    continue
                out.append({"id": f"plan:{origin}:{person}:{blk.get('id')}", "lane": "p:" + person, "layer": "p:" + person,
                            "kind": "checkin" if blk.get("id") == "checkin" else "block", "kind_label": "Block", "color": "blue",
                            "title": str(blk.get("title") or "Block"), "source": f"Daily Planner step of {origin}, moved on the calendar",
                            "link": "#day", "detail": str(blk.get("done_means") or ""), "editable": False, "done": blk.get("done"), "allDay": False,
                            "start": f"{to}T{rec['start']}:00{TZ}", "end": f"{to}T{rec['end']}:00{TZ}", "moved_from": origin,
                            "clock": {"key": key, "date": origin}})
    return out


def _retime(iso: str, t: str) -> str:
    return iso[:11] + t + ":00" + (iso[19:] if len(iso) > 19 else "")


def patch_events(events: list, start: date, end: date, planned, store: dict | None = None, plans: dict | None = None) -> list:
    """The calendar's people events with the person's moves, wake shift and habits. Planner blocks are left alone here (their
    stored times are already re-timed by apply_blocks). `planned` = {person: "HH:MM"} or a function (person, date) -> "HH:MM"."""
    people = (store if store is not None else _live()).get("people") or {}
    pw = (lambda p, d: planned(p, d)) if callable(planned) else (lambda p, d: (planned or {}).get(p))
    out = []
    for e in events:
        person = str(e.get("lane") or "")[2:]
        ps = people.get(person)
        eid = str(e.get("id") or "")
        if not ps or e.get("allDay") or eid.startswith(("plan:", "mit:")) or not e.get("start"):
            out.append(e)
            continue
        try:
            d = date.fromisoformat(e["start"][:10])
            if eid.startswith("sleep:") and eid.endswith(":am"):
                w = (ps.get("wake") or {}).get(d.isoformat())
                out.append({**e, "end": _retime(e["end"], w)} if w else e)
                continue
            key = event_key(eid)
            if not key:
                out.append(e)
                continue
            ns, ne = place(ps, d, key, e["start"][11:16], e["end"][11:16], pw(person, d), shift=key != "sleep")
            out.append({**e, "start": _retime(e["start"], ns), "end": _retime(e["end"], ne)})
        except (ValueError, TypeError, KeyError):
            out.append(e)
    have = {str(e.get("id")) for e in out}
    for person, ps in people.items():
        d = start
        while d <= end:   # a workout with no planned time shows once the person puts it on the clock
            ds = d.isoformat()
            mv = resolve(ps or {}, d, "workout")
            if mv and f"workout:{person}:{ds}" not in have:
                out.append({"id": f"workout:{person}:{ds}", "lane": "p:" + person, "layer": "p:" + person, "kind": "workout",
                            "kind_label": "Workout", "color": "emerald", "title": "Workout", "source": "Workout on the week clock (War Map)",
                            "link": "#day", "detail": "", "editable": False, "done": None, "allDay": False,
                            "start": f"{ds}T{mv[0]}:00{TZ}", "end": f"{ds}T{mv[1]}:00{TZ}"})
            d += timedelta(days=1)
        for h in (ps or {}).get("habits") or []:
            if h.get("off"):
                continue
            d = start
            while d <= end:
                slid = ("habit:" + str(h.get("id"))) in ((((ps or {}).get("moves") or {}).get("day") or {}).get(d.isoformat()) or {})   # habitslide-1127
                if (d.weekday() in (h.get("days") or []) or slid) and ("habit:" + str(h.get("id"))) not in ((ps or {}).get("skip") or {}).get(d.isoformat(), []):   # habitskip-1127: GWD skipped it today
                    try:
                        s = hm(h["start"])
                        ns, ne = place(ps, d, "habit:" + str(h["id"]), fmt(s), fmt(min(s + int(h.get("minutes") or 15), 23 * 60 + 59)), pw(person, d))
                        ds = d.isoformat()
                        out.append({"id": f"habit:{person}:{ds}:{h['id']}", "lane": "p:" + person, "layer": "p:" + person, "kind": "habit",
                                    "kind_label": "Habit", "color": "emerald", "title": str(h.get("title") or "Habit"),
                                    "source": "Habit on the week clock (War Map)", "link": "#day", "detail": "", "editable": False, "done": None,
                                    "allDay": False, "start": f"{ds}T{ns}:00{TZ}", "end": f"{ds}T{ne}:00{TZ}"})
                    except (ValueError, TypeError, KeyError):
                        pass
                d += timedelta(days=1)
    try:   # cal-1121: what Weekday may move, and the heists' tasks
        if plans is None:
            plans = (_cb()._json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}
        out = tag_events(out, start, end, _heists(), plans, {"people": people}, _today())
    except Exception:  # noqa: BLE001  the tags never break the calendar
        pass
    for person in PEOPLE:   # own-1121: events the person made in Weekday
        out.extend(own_events(person, people.get(person) or {}, start, end))
    try:   # crossday-1122: blocks moved to another day
        out = relocate(out, people, plans or {}, start, end)
    except Exception:  # noqa: BLE001  a bad record never breaks the calendar
        pass
    return out


def own_check(title, start, end, all_day: bool = False) -> dict:
    """A new event from Weekday, kept in ICT on one day."""
    title = " ".join(str(title or "").split())[:120]
    if not title:
        raise ValueError("Give the event a name.")
    if all_day:
        raise ValueError("Give the event a time: an all-day event cannot go on the clock.")
    try:
        s_, e_ = ict(start), ict(end)
    except (ValueError, TypeError):
        raise ValueError("The event needs a start and an end time.") from None
    if e_ <= s_:
        raise ValueError("The event has to end after it starts.")
    return {"title": title, "date": s_.date().isoformat(), "start": s_.strftime("%H:%M"),
            "end": "23:59" if e_.date() > s_.date() else e_.strftime("%H:%M")}


def own_events(person: str, ps: dict, start: date, end: date) -> list:
    out = []
    for o in (ps or {}).get("own") or []:
        ds = str(o.get("date") or "")
        if not start.isoformat() <= ds <= end.isoformat():
            continue
        out.append({"id": f"own:{person}:{ds}:{o.get('id')}", "lane": "p:" + person, "layer": "p:" + person, "kind": "own", "kind_label": "Event",
                    "color": "blue", "title": str(o.get("title") or "Event"), "source": "Made on the calendar (War Map)", "link": "#day", "detail": "",
                    "editable": False, "done": None, "allDay": False, "start": f"{ds}T{o.get('start')}:00{TZ}", "end": f"{ds}T{o.get('end')}:00{TZ}",
                    "clock": {"key": "own:" + str(o.get("id")), "date": ds}})
    return out


HEIST_COLORS = ("orange", "violet", "cyan", "rose", "green", "indigo")   # Weekday's own colour names


def heist_color(hid) -> str:
    """One colour per heist, the same every time (by the heist's number on the Week Board)."""
    try:
        n = int(str(hid).rsplit(":", 1)[1])
    except (ValueError, IndexError):
        n = 0
    return HEIST_COLORS[n % len(HEIST_COLORS)]



def _spread_later(person: str, key: str, today, days: int = 7) -> bool:
    """heistleft-1128: True when the day planner has this task on one of the coming days (day_shape.calendar_blocks)."""
    try:
        import day_shape as DS
        from datetime import timedelta
        for n in range(1, days + 1):
            ds = (today + timedelta(days=n)).isoformat()
            if any(str(b.get("key")) == key for b in DS.calendar_blocks(person, ds) or []):
                return True
    except Exception:  # noqa: BLE001 - no plan read = show it all-day as before
        return False
    return False

def tag_events(events: list, start: date, end: date, heists: list, plans: dict, store: dict, today: date) -> list:
    """cal-1121 (Vincent Nov 21: "use my calendar source code", "active heist / projects that is color coded", "drag those tasks under
    it to schedule for a day"). For Weekday: every block the person may move gets `clock` {key, date}; a heist's task gets `heist`
    (its calendar and colour); an open heist task that is not on a day plan yet shows as an all-day event on its day (or at the time
    the person gave it), ready to be dragged onto a time."""
    people = (store or {}).get("people") or {}
    step_h = {str(st.get("id")): (h, st) for h in heists or [] for st in h.get("steps") or []}
    on_plan, out = set(), []
    for e in events:
        eid, lane = str(e.get("id") or ""), str(e.get("lane") or "")
        if not lane.startswith("p:"):
            out.append(e)
            continue
        person = lane[2:]
        if eid.startswith("plan:"):
            _, ds, _, bid = eid.split(":", 3)
            b = next((x for x in ((plans.get(ds) or {}).get(person) or []) if str(x.get("id")) == bid), None)
            if not b and not (plans.get(ds) or {}).get(person):
                try:   # daycaps-1122: a coming day's spread block can be dragged too
                    import day_shape as DS
                    fb = DS.find_block(person, ds, bid)
                    if fb:
                        e = {**e, "clock": {"key": fb.get("key") or "b:" + str(fb.get("id")), "date": ds}}
                except Exception:  # noqa: BLE001
                    pass
            if b:
                k = block_key(b)
                e = {**e, "clock": {"key": k, "date": ds}}
                if k.startswith("wt:"):
                    on_plan.add((person, ds, k[3:]))
                    if k[3:] in step_h:
                        e["heist"] = step_h[k[3:]][0]["id"]
                        e["heist_color"] = heist_color(e["heist"])
        elif eid.startswith("sleep:") and eid.endswith(":am"):
            e = {**e, "clock": {"key": "wake", "date": eid.split(":")[2]}}
        elif not e.get("allDay") and e.get("start"):
            k = event_key(eid)
            if k:
                e = {**e, "clock": {"key": k, "date": str(e["start"])[:10]}}
        out.append(e)
    for tid, (h, st) in step_h.items():
        person = st.get("owner")
        if person not in PEOPLE or st.get("done"):
            continue
        ds = max(str(st.get("day") or today.isoformat()), today.isoformat())
        if not start.isoformat() <= ds <= end.isoformat() or (person, ds, tid) in on_plan:
            continue
        if _spread_later(person, "wt:" + tid, today):   # heistleft-1128: the planner put it on a coming day: it shows there, timed
            continue
        ev = {"id": f"heisttask:{person}:{ds}:{tid}", "lane": "p:" + person, "layer": "p:" + person, "kind": "heisttask", "kind_label": "Heist task",
              "color": heist_color(h.get("id")), "title": str(st.get("text") or "Task"), "source": "Week Board task of the heist: " + str(h.get("title") or ""),
              "link": "#day", "detail": "", "editable": False, "done": None, "heist": h.get("id"), "heist_color": heist_color(h.get("id")), "clock": {"key": "wt:" + tid, "date": ds}}
        mv = ((((people.get(person) or {}).get("moves") or {}).get("day") or {}).get(ds) or {}).get("wt:" + tid)
        if mv:
            ev.update(allDay=False, start=f"{ds}T{mv[0]}:00{TZ}", end=f"{ds}T{mv[1]}:00{TZ}")
        else:
            ev.update(allDay=True, date=ds)
        out.append(ev)
    return out


def ict(iso):
    """An ISO time from Weekday (UTC or with an offset) as ICT."""
    from datetime import datetime, timezone
    dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=7)))
    return dt.astimezone(timezone(timedelta(hours=7)))


def event_target(person: str, eid: str, plans: dict, ps: dict | None = None):
    """What a calendar event is on the clock: (kind, date, key) with kind plan / task / wake / repeat. Refuses other people's blocks.
    crossday-1122: a block moved to another day is always named by its OWN day and key, wherever it shows now."""
    parts = eid.split(":")
    if eid.startswith("plan:") and len(parts) >= 4:
        _, ds, who, bid = eid.split(":", 3)
        if who != person:
            raise PermissionError("that is not your block")
        b = next((x for x in ((plans.get(ds) or {}).get(person) or []) if str(x.get("id")) == bid), None)
        if b and b.get("moved_from") and b.get("moved_key"):
            return ("plan", str(b["moved_from"]), str(b["moved_key"]))
        if not b:
            hit = next((k for k, r in (_away(ps).get(ds) or {}).items()
                        if isinstance(r, dict) and str((r.get("block") or {}).get("id")) == bid), None)
            if hit:
                return ("plan", ds, hit)
            try:   # daycaps-1122: a block of a coming day the planner spread there (no stored plan for that day yet)
                import day_shape as DS
                fb = DS.find_block(person, ds, bid)
            except Exception:  # noqa: BLE001
                fb = None
            if fb:
                return ("shape", ds, fb.get("key") or "b:" + str(fb.get("id")))
            raise ValueError("that block is not on the plan any more")
        k = block_key(b)
        return ("task" if k.startswith("wt:") else "plan", ds, k)
    if len(parts) < 3 or parts[1] != person:
        raise PermissionError("that is not your block")
    if eid.startswith("heisttask:") and len(parts) >= 4:
        return ("task", parts[2], "wt:" + parts[3])
    if eid.startswith("own:") and len(parts) >= 4:
        return ("own", parts[2], parts[3])
    if eid.startswith("sleep:") and eid.endswith(":am"):
        return ("wake", parts[2], "wake")
    k = event_key(eid)
    if not k:
        raise ValueError("this block cannot be moved")
    return ("repeat", parts[2], k)


def check_move(key: str, start, end, scope: str) -> tuple:
    if scope not in SCOPES:
        raise ValueError("choose just today, this week or every week")
    if not key or len(str(key)) > 80:
        raise ValueError("which block?")
    s, e = _snap(start), _snap(end)
    if not s < e:
        raise ValueError("the block must end after it starts")
    return (fmt(s), fmt(e))


def check_wake(t) -> str:
    try:
        n = _snap(t)
    except (ValueError, TypeError, AttributeError):
        raise ValueError("give the wake time as HH:MM") from None
    if n > 12 * 60:
        raise ValueError("a wake time is between 00:00 and 12:00")
    return fmt(n)


def check_habit(h: dict) -> dict:
    title = " ".join(str(h.get("title") or "").split())[:80]
    if not title:
        raise ValueError("give the habit a name")
    try:
        days = sorted({int(x) for x in (h.get("days") or []) if 0 <= int(x) <= 6})
        minutes = int(h.get("minutes") or 0)
    except (ValueError, TypeError):
        raise ValueError("days are 0 (Mon) to 6 (Sun), minutes a number") from None
    if not days:
        raise ValueError("pick at least one day")
    if not 5 <= minutes <= 240:
        raise ValueError("a habit takes 5 to 240 minutes")
    return {"title": title, "start": fmt(_snap(h.get("start"))), "minutes": minutes, "days": days}


# ------------------------------------------------------------------------------------------------ store
_MEMO = {"m": None, "d": None}


def load() -> dict:
    try:
        st_ = FILE.stat()
        m = (st_.st_mtime_ns, st_.st_ino, st_.st_size)   # crossday-1122: each save is a new file (os.replace), so two saves in one clock tick still differ
    except OSError:
        return {"people": {}}
    if _MEMO["m"] != m:
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        _MEMO["m"], _MEMO["d"] = m, d if isinstance(d, dict) else {}
    return json.loads(json.dumps(_MEMO["d"])) if _MEMO["d"] else {"people": {}}


def merge_wake(clock: dict, logged: dict) -> dict:
    """wake-link-1121: each day's wake time. The one set on the clock wins; a day without one takes the wake time from the person's
    sleep log. A time the clock would refuse is left out."""
    out = {}
    for ds, t in (logged or {}).items():
        try:
            out[str(ds)] = check_wake(t)
        except (ValueError, TypeError):
            pass
    out.update(clock or {})
    return out


def _logged_wakes(person: str) -> dict:
    """The person's wake times in Self's sleep log for the last week (read-only; the log is keyed by wake date)."""
    try:
        import health_tracker as HT
        since = (_today() - timedelta(days=7)).isoformat()
        return {ds: HT._hm_ict(row["wakeTime"]) for ds, row in (HT._self_read(person).get("sleep") or {}).items()
                if str(ds) >= since and row.get("wakeTime")}
    except Exception:  # noqa: BLE001  the sleep log never breaks the clock
        return {}


def _live() -> dict:
    """The store as the clock reads it: every person's wake times with the sleep log's filled in. Never written back."""
    d = load()
    people = dict(d.get("people") or {})
    for person in PEOPLE:
        ps = people.get(person) or _empty()
        people[person] = {**ps, "wake": merge_wake(ps.get("wake") or {}, _logged_wakes(person))}
    return {**d, "people": people}


def _mutate(person: str, fn):
    with open(LOCKF, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        ps = d.setdefault("people", {}).setdefault(person, _empty())
        for k, v in _empty().items():
            ps.setdefault(k, v)
        for k in SCOPES:
            ps["moves"].setdefault(k, {})
        out = fn(ps)
        today = datetime.now(timezone.utc).date()
        for bucket in (ps["wake"], ps["moves"]["day"], ps["moves"]["week"], ps["away"]):   # keep ~5 weeks of dated entries
            for k in [k for k in bucket if k < (today - timedelta(days=35)).isoformat()]:
                bucket.pop(k, None)
        fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".week_clock.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, FILE)
    return out


# ------------------------------------------------------------------------------------------------ live reads / writes
def _cb():
    import calendar_board as CB
    return CB


def planned_wake(person: str, d: date):
    try:
        CB = _cb()
        return CB._personal_at(CB._sop_steps(person), CB._plan_times(person, d), "wake")[0]
    except Exception:  # noqa: BLE001
        return None


def _today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=7)).date()


def sync_plan(person: str, day: date, restore: list | None = None) -> list:
    """A stored plan follows the clock: same block ids and cards, new times; the cards' details get the new clock line.
    crossday-1122: any day with a stored plan (a step moved away leaves it, one moved there arrives); `restore` = blocks that come
    home after "back to plan"."""
    import day_planner as DP
    with DP._LOCK, DP._PlanLock():
        plans = DP._load(DP.PLANS, {}) or {}
        blocks = ((plans.get("days") or {}).get(day.isoformat()) or {}).get(person)
        if blocks is None or (not blocks and not restore):
            return []
        back = []
        for rb in restore or []:
            if isinstance(rb, dict) and rb.get("id") and not any(str(b.get("id")) == str(rb["id"]) for b in blocks):
                blocks.append(_bare(rb))
                back.append(rb["id"])
        ch = apply_blocks(person, day, blocks, planned_wake(person, day)) + back
        if not ch:
            return []
        blocks.sort(key=lambda b: str(b.get("start") or ""))
        DP._save(DP.PLANS, plans)
        todo = [(b["card"], DP._details(day, b)) for b in blocks if b.get("id") in ch and b.get("card")]

    def cards():
        for card, det in todo:
            try:
                DP._wp_update(card, {"details": det}, "week clock: the person moved this block (clock-1121)")
            except Exception:  # noqa: BLE001  the time is saved either way; the card text catches up on the next move or plan
                pass
    threading.Thread(target=cards, daemon=True).start()
    return ch


def is_habit_metric(m: dict) -> bool:
    """A metric that is something the person DOES (so it can sit on the clock): active, yes/no or counted by hand; hole.fm's own
    feeds, accounting and the workout (the planner's Workout step) are left out. The yes/no-or-count line is PC Claude's reading
    of "habits come from the metrics db" (Vincent Nov 21), not his words."""
    mid = str(m.get("id") or "")
    if not m.get("active", True) or m.get("archived") or not str(m.get("name") or "").strip():
        return False
    if mid.startswith(("holefm-", "accounting_")) or mid == "workout_done":
        return False
    return m.get("valueType") == "boolean" or str(m.get("unit") or "").strip().lower() == "count"


def _self_habits(person: str) -> list:
    """Habits = the person's own metrics in Self's metrics DB (read-only), plus Self's morning routine items."""
    out = []
    try:
        import self_link as SL
        con = SL.connect(person)
        try:
            last = {}
            for o in SL.table(con, "metric_observations") or []:
                if isinstance(o, dict) and o.get("metricId") and str(o.get("date") or "") > last.get(o["metricId"], ""):
                    last[o["metricId"]] = str(o["date"])
            for m in SL.table(con, "metric_definitions") or []:
                if isinstance(m, dict) and is_habit_metric(m):
                    out.append({"id": str(m["id"]), "title": " ".join(str(m["name"]).split())[:80], "src": "metric", "minutes": 15, "days": list(range(7)),
                                "last": last.get(m["id"])})
            for r in SL.table(con, "morning_routine_items") or []:
                if isinstance(r, dict) and r.get("title") and r.get("active", True) and not r.get("archived"):
                    out.append({"id": str(r.get("id")), "title": " ".join(str(r["title"]).split())[:80], "src": "morning", "minutes": 10,
                                "days": [(int(x) - 1) % 7 for x in (r.get("weekdays") or [])] or list(range(7))})
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        pass
    return out


def _metric_done(person: str, metric_ids: set, start: date, end: date) -> set:
    """(metric id, date) pairs logged as done in Self's metric observations (yes, or a number above 0)."""
    done = set()
    if not metric_ids:
        return done
    try:
        import self_link as SL
        con = SL.connect(person)
        try:
            for o in SL.table(con, "metric_observations") or []:
                if (isinstance(o, dict) and o.get("metricId") in metric_ids and start.isoformat() <= str(o.get("date") or "") <= end.isoformat()
                        and (o.get("booleanValue") is True or (o.get("numericValue") or 0) > 0)):
                    done.add((o["metricId"], o["date"]))
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        pass
    return done


def view(person: str, monday: date | None = None) -> dict:
    today = _today()
    monday = _monday(monday or today)
    end = monday + timedelta(days=6)
    CB = _cb()
    evs, notes = CB.people_events(monday, end, person)
    plans = (CB._json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}
    ps = (_live().get("people") or {}).get(person) or _empty()
    hab = {str(h.get("id")): h for h in ps.get("habits") or []}
    logged = _metric_done(person, {h.get("self") for h in hab.values() if h.get("src") == "metric" and h.get("self")}, monday, end)
    days = []
    for i in range(7):
        d = monday + timedelta(days=i)
        ds = d.isoformat()
        stored = {str(b.get("id")): b for b in ((plans.get(ds) or {}).get(person) or [])}
        blocks, mits = [], []
        for e in evs:
            if e.get("lane") != "p:" + person:
                continue
            eid = str(e.get("id") or "")
            if e.get("allDay"):
                if e.get("date") == ds:
                    mits.append({"title": str(e.get("title") or "")[:160], "done": bool(e.get("done"))})
                continue
            if str(e.get("start") or "")[:10] != ds:
                continue
            ttl = str(e.get("title") or "")
            late = _LATE.search(ttl)
            row = {"start": e["start"][11:16], "end": e["end"][11:16], "title": _LATE.sub("", ttl).strip()[:160], "done": bool(e.get("done")),
                   "late": int(late.group(1)) if late else 0, "scopes": list(SCOPES)}
            if eid.startswith("plan:"):
                b = stored.get(eid.split(":", 3)[3]) or {}
                row.update(key=block_key(b) if b else None, kind=kind_of(b), info=str(b.get("done_means") or "")[:200],
                           moved=bool(b.get("base")))
                if row["key"] and row["key"].startswith("b:x-"):
                    row["scopes"] = ["day"]
            elif eid.startswith("sleep:") and eid.endswith(":am"):
                row.update(key=None, kind="sleep")
            else:
                k = event_key(eid)
                row.update(key=k, kind="habit" if e.get("kind") == "habit" else ("sleep" if e.get("kind") == "sleep" else "rep"),
                           moved=bool(k and resolve(ps, d, k)))
                h = hab.get(eid.split(":", 3)[3]) if e.get("kind") == "habit" else None
                if h and h.get("src") == "metric" and h.get("self"):   # a metric habit can be ticked: the tick is a metric log in Self
                    row.update(habit=h["id"], tick=d <= today, done=(h["self"], ds) in logged)
            blocks.append(row)
        blocks.sort(key=lambda r: (r["start"], r["end"]))
        days.append({"date": ds, "today": d == today, "planned": bool(stored), "planned_wake": planned_wake(person, d),
                     "wake": (ps.get("wake") or {}).get(ds), "blocks": blocks, "mits": mits})
    loose = []   # personal steps with no time yet: a chip the person can drag onto a day
    if not any(b.get("key") == "workout" for dd in days for b in dd["blocks"]):
        try:
            if any(s_.get("kind") == "workout" for s_ in CB._sop_steps(person)):
                loose.append({"key": "workout", "title": "Workout", "minutes": 60})
        except Exception:  # noqa: BLE001
            pass
    mine = ps.get("habits") or []
    linked = {str(h.get("self")) for h in mine if h.get("self") and not h.get("off")}
    return {"ok": True, "person": person, "week": monday.isoformat(), "today": today.isoformat(), "days": days,
            "habits": [h for h in mine if not h.get("off")], "loose": loose,
            "self_habits": [h for h in _self_habits(person) if h["id"] not in linked and h["id"] not in set(ps.get("hidden_self") or ())],   # habithide-1127
            "notes": notes[:4]}


def move(person: str, ds: str, key: str, start, end, scope: str) -> dict:
    d = date.fromisoformat(ds)
    s, e = check_move(key, start, end, scope)

    def f(ps):
        where = {"day": ds, "week": _monday(d).isoformat()}.get(scope)
        bucket = ps["moves"][scope].setdefault(where, {}) if where else ps["moves"]["always"]
        bucket[key] = [s, e]
        if scope != "day":   # the wider move is the newest word: a narrower leftover for this day would hide it
            (ps["moves"]["day"].get(ds) or {}).pop(key, None)
        if scope == "always":
            (ps["moves"]["week"].get(_monday(d).isoformat()) or {}).pop(key, None)
    _mutate(person, f)
    if key.startswith(("b:", "wt:")) and d == _today():
        sync_plan(person, d)
    return {"ok": True, "key": key, "start": s, "end": e, "scope": scope}


def reset(person: str, ds: str, key: str) -> dict:
    d = date.fromisoformat(ds)

    def f(ps):
        (ps["moves"]["day"].get(ds) or {}).pop(key, None)
        (ps["moves"]["week"].get(_monday(d).isoformat()) or {}).pop(key, None)
        ps["moves"]["always"].pop(key, None)
        (ps.get("pins") or {}).pop(key, None)   # daycaps-1122: back to plan = the planner may place it again
        return away_pop(ps, ds, key)   # crossday-1122: a block moved to another day comes home
    rec = _mutate(person, f)
    if rec:
        sync_plan(person, d, [rec["block"]] if isinstance(rec.get("block"), dict) else None)
        _sync_quiet(person, rec.get("to"))
    elif d == _today():
        sync_plan(person, d)
    return {"ok": True, "key": key}


def _sync_quiet(person: str, ds) -> None:
    try:
        if ds:
            sync_plan(person, date.fromisoformat(str(ds)))
    except Exception:  # noqa: BLE001  the move is saved either way; the plan catches up on its next build
        pass


def move_day(person: str, origin: str, key: str, ds: str, start, end, block=None) -> dict:
    """crossday-1122: one occurrence of a planner step or a repeat goes to another day (Google Calendar's drag). Dropped back on its
    own day = home again, at the dropped time. Both days' stored plans follow."""
    date.fromisoformat(origin), date.fromisoformat(ds)
    s, e = check_move(key, start, end, "day")

    def f(ps):
        old = dict(away_rec(ps, origin, key) or {})
        home = away_set(ps, origin, key, ds, s, e, block)
        (ps["moves"]["day"].get(origin) or {}).pop(key, None)
        if home:
            ps["moves"]["day"].setdefault(origin, {})[key] = [s, e]
        return home, old
    home, old = _mutate(person, f)
    if home:
        sync_plan(person, date.fromisoformat(origin), [old["block"]] if isinstance(old.get("block"), dict) else None)
    else:
        _sync_quiet(person, origin)
    for d_ in {ds, old.get("to")} - {origin, None}:
        _sync_quiet(person, d_)
    return {"ok": True, "key": key, "date": origin, "to": ds, "start": s, "end": e, "home": home}


def set_wake(person: str, ds: str, t) -> dict:
    d = date.fromisoformat(ds)
    w = check_wake(t) if t else None

    def f(ps):
        if w:
            ps["wake"][ds] = w
        else:
            ps["wake"].pop(ds, None)
    _mutate(person, f)
    if d == _today():
        sync_plan(person, d)
    return {"ok": True, "date": ds, "wake": w, "planned_wake": planned_wake(person, d)}


OLD_DAYS = 30   # PC Claude's guess, not Vincent's number: a habit metric with no log for this long is shown as old


def habit_old(last, today: date) -> bool:
    """Logged before, but not for OLD_DAYS days. Never logged = new, not old."""
    try:
        return bool(last) and (today - date.fromisoformat(str(last)[:10])).days >= OLD_DAYS
    except ValueError:
        return False


def panel_rows(mine: list, candidates: list, today: date, hidden=None) -> list:   # habithide-1127: hidden = Self ids left out
    """The habit list of the War Map panel: the ones on the clock first (on), then the ones that can be switched on, old ones last.
    Nothing is a habit until the person switches it on."""
    cand = {str(c.get("id")): c for c in candidates or []}
    rows, linked = [], set()
    for h in mine or []:
        if h.get("off"):
            continue
        c = cand.get(str(h.get("self"))) or {}
        linked.add(str(h.get("self")))
        rows.append({"id": h.get("id"), "self": h.get("self"), "src": h.get("src") or c.get("src") or "metric", "title": h.get("title") or c.get("title"),
                     "on": True, "start": h.get("start"), "last": c.get("last"), "old": False})
    rest = [{"id": None, "self": c.get("id"), "src": c.get("src") or "metric", "title": c.get("title"), "on": False, "start": None,
             "last": c.get("last"), "old": habit_old(c.get("last"), today), "minutes": c.get("minutes"), "days": c.get("days")}
            for c in candidates or [] if str(c.get("id")) not in linked and str(c.get("id")) not in set(hidden or ())]
    return rows + [r for r in rest if not r["old"]] + [r for r in rest if r["old"]]


def panel(person: str) -> dict:
    ps = (load().get("people") or {}).get(person) or _empty()
    wk = bool((ps.get("moves") or {}).get("always", {}).get("workout"))
    return {"ok": True, "person": person, "habits": panel_rows(ps.get("habits") or [], _self_habits(person), _today(), ps.get("hidden_self")),
            "heists": calendars()["heists"], "workout": {"on": wk, "time": ((ps.get("moves") or {}).get("always", {}).get("workout") or [None])[0]}, "old_days": OLD_DAYS}


def _heists() -> list:
    try:
        import game_events as G
        return G._src_heists() or []
    except Exception:  # noqa: BLE001
        return []


def calendars() -> dict:
    """The heist calendars for Weekday's list: one per active heist, in its own colour."""
    return {"ok": True, "heists": [{"id": str(h.get("id")), "title": str(h.get("title") or "Heist"), "color": heist_color(h.get("id")),
                                    "done": int(h.get("done") or 0), "setups": int(h.get("setups") or 0)}
                                   for h in _heists() if not h.get("complete")]}


def event_move(person: str, eid: str, start, end, all_day: bool = False, every: bool = False) -> dict:
    """A drag or resize in Weekday. Same day = the block moves (a repeat: this day, or every day with `every`). The morning sleep
    block's end = the wake time. A heist task can also go to another day: the Week Board task gets that day and time (its own
    write path), and the clock keeps the length."""
    CB = _cb()
    plans = (CB._json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}
    ps_now = (load().get("people") or {}).get(person) or _empty()
    kind, d0, key = event_target(person, str(eid), plans, ps_now)
    if kind == "own":   # own-1121: the person's own event goes to any day and time
        new = own_check("x", start, end, all_day)

        def f(ps):
            for o in ps["own"]:
                if o.get("id") == key:
                    o.update(date=new["date"], start=new["start"], end=new["end"])
                    return True
            return False
        if not _mutate(person, f):
            raise ValueError("that event is not on the clock any more")
        return {"ok": True}
    s_, e_ = ict(start), ict(end)
    ds = s_.date().isoformat()
    sh, eh = s_.strftime("%H:%M"), ("23:59" if e_.date() > s_.date() else e_.strftime("%H:%M"))
    if kind == "wake":   # crossday-1122: the morning sleep block dropped on another day = that day's wake time
        return set_wake(person, ds, eh)
    if all_day:
        if kind != "task":
            raise ValueError("Only a heist task can sit in the all-day row.")
        if ds != d0:   # allday-1122 (Vincent: "the all day task i cant move them"): another day = the Week Board task moves there
            import week_targets as WT
            WT.save(person, {"op": "edit", "id": key[3:], "day": ds, "time": ""})
            reset(person, d0, key)
            return {"ok": True, "key": key, "date": ds}
        return reset(person, d0, key)
    if kind == "shape":   # daycaps-1122: a coming day's block: the workflow block is a repeat, a task is pinned where it is dropped
        if key == "b:flow":
            return move(person, ds, key, sh, eh, "always" if every else "day")
        return pin_task(person, key, ds, sh, eh)
    if kind == "task" and (ds != d0 or str(eid).startswith("heisttask:")):
        import week_targets as WT
        try:
            WT.save(person, {"op": "edit", "id": key[3:], "day": ds, "time": sh})
        except ValueError:   # daycaps-1122: another week than the Week Board can hold: the person's pin carries it there
            return pin_task(person, key, ds, sh, eh)
        if ds == _today().isoformat():   # today's plan gets the task now, then the move re-times it
            WT.day_lane(_today(), only=key[3:], log=lambda *a: None)
        return move(person, ds, key, sh, eh, "day")
    if ds != d0 or away_rec(ps_now, d0, key):   # crossday-1122: another day = that one occurrence moves there (like Google Calendar)
        blk = None
        if kind == "plan" and not away_rec(ps_now, d0, key):
            blk = next((b for b in ((plans.get(d0) or {}).get(person) or []) if block_key(b) == key and not b.get("moved_from")), None)
        return move_day(person, d0, key, ds, sh, eh, blk)
    return move(person, ds, key, sh, eh, "always" if every and (kind == "repeat" or key == "b:flow") else "day")


def pin_task(person: str, key: str, ds: str, start, end) -> dict:
    """daycaps-1122: the person put a task on a day and time (Weekday drag, any day): the planner never re-plans it (R-CLOCK)."""
    date.fromisoformat(ds)
    s, e = check_move(key, start, end, "day")

    def f(ps):
        ps.setdefault("pins", {})[key] = {"day": ds, "start": s, "end": e, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    _mutate(person, f)
    return {"ok": True, "key": key, "date": ds, "start": s, "end": e, "pinned": True}


def event_add(person: str, title, start, end, all_day: bool = False) -> dict:
    """A new event made in Weekday = the person's own block on the clock."""
    rec = {"id": "o" + uuid.uuid4().hex[:10], **own_check(title, start, end, all_day)}

    def f(ps):
        ps["own"].append(rec)
    _mutate(person, f)
    return {"ok": True, "id": f"own:{person}:{rec['date']}:{rec['id']}"}


def event_reset(person: str, eid: str) -> dict:
    """Delete in Weekday on a hole.fm block = put it back to the plan (nothing is deleted)."""
    CB = _cb()
    kind, d0, key = event_target(person, str(eid), (CB._json_file(STATE / "day_plans.json", {}) or {}).get("days") or {},
                                 (load().get("people") or {}).get(person) or _empty())
    if kind == "own":   # own-1121: the person's own event is really removed

        def f(ps):
            n = len(ps["own"])
            ps["own"][:] = [o for o in ps["own"] if o.get("id") != key]
            return len(ps["own"]) < n
        return {"ok": bool(_mutate(person, f))}
    return set_wake(person, d0, None) if kind == "wake" else reset(person, d0, key)


def habit_save(person: str, body: dict) -> dict:
    """Put a habit on the clock. An existing one is a metric from Self's metrics DB (or a morning-routine item); a new one is first
    saved in Self as a new yes/no daily metric, as the person. If Self refuses, nothing is put on the clock and the answer says why."""
    h = check_habit(body)
    sid, src = str(body.get("self") or "") or None, str(body.get("src") or "metric")
    if src not in ("metric", "morning"):
        raise ValueError("a habit is a metric or a morning routine item")
    if not sid:
        import self_link as SL
        sid, src = "habit_" + uuid.uuid4().hex[:24], "metric"
        try:
            SL.rpc(person, "entity:upsert", "metrics", {"id": sid, "domainId": "discipline", "name": h["title"], "description": "", "unit": "yes/no",
                                                        "valueType": "boolean", "direction": "higher_better", "aggregation": "percent_true",
                                                        "inputFrequency": "daily", "requiredForDayClose": False, "showInTodayOutput": True,
                                                        "showInDailyScorecard": True, "active": True})
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Self did not save the new metric ({type(exc).__name__}: {str(exc)[:80]}); nothing was added.") from None
    rec = {"id": "h" + uuid.uuid4().hex[:10], **h, "self": sid, "src": src}

    def f(ps):
        ps["habits"].append(rec)
    _mutate(person, f)
    return {"ok": True, "habit": rec}


def habit_done(person: str, hid: str, ds: str, done: bool) -> dict:
    """Tick a metric habit for a day = log that metric in Self as the person (yes / no); floors and scorecards read it from there."""
    d = date.fromisoformat(ds)
    if d > _today():
        raise ValueError("a day that has not come yet cannot be ticked")
    h = next((x for x in ((load().get("people") or {}).get(person) or {}).get("habits") or [] if x.get("id") == hid and not x.get("off")), None)
    if not h or h.get("src") != "metric" or not h.get("self"):
        raise ValueError("this block has no metric to log")
    import self_link as SL
    try:
        SL.rpc(person, "metric:log", {"id": f"clock_{ds}_{h['self']}", "metricId": h["self"], "date": ds, "numericValue": None,
                                      "booleanValue": bool(done), "textValue": None, "source": "hole.fm week clock"})
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Self did not take the log ({type(exc).__name__}: {str(exc)[:80]}).") from None
    return {"ok": True, "habit": hid, "date": ds, "done": bool(done)}


def habit_off(person: str, hid: str) -> dict:
    def f(ps):
        hit = False
        for h in ps["habits"]:
            if h.get("id") == hid and not h.get("off"):
                h["off"], hit = True, True
        return hit
    return {"ok": bool(_mutate(person, f))}


def _replan_soon() -> None:
    """daycaps-1122: after any move the coming days are re-planned and checked (day_shape: a break keeps the last good plan)."""
    def run():
        try:
            import day_shape as DS
            if DS.enabled():
                DS.refresh_forward(why="clock move")
        except Exception:  # noqa: BLE001  the move is saved either way
            pass
    threading.Thread(target=run, daemon=True).start()


def api(method: str, path: str, q: dict, body: dict | None, person) -> tuple:
    if person not in PEOPLE:
        return {"ok": False, "error": "Sign in as Vincent or Elle to see your week clock."}, 403
    try:
        if method == "GET":
            if q.get("calendars"):
                return calendars(), 200
            if q.get("panel"):
                return panel(person), 200
            wk = (q.get("week") or [None])[0] if isinstance(q.get("week"), list) else q.get("week")
            return view(person, date.fromisoformat(wk) if wk else None), 200
        b = body or {}
        op = str(b.get("op") or "")
        if op == "gwd":   # gwd-1127 (Vincent Nov 27 "rename it to GWD (get work done)")
            import importlib
            import gwd as GWD
            GWD = importlib.reload(GWD)   # gwd-1127b: a GWD fix is live without a dashboard restart
            return GWD.run(person), 200
        if op == "late_start":   # late-start-1127 (Vincent Nov 27 "a button on the calendar so i can start my day late")
            import late_start as LST
            r = LST.start_late(person)
            return r, 200
        if op == "move":
            return move(person, str(b.get("date")), str(b.get("key")), b.get("start"), b.get("end"), str(b.get("scope") or "day")), 200
        if op == "reset":
            return reset(person, str(b.get("date")), str(b.get("key"))), 200
        if op == "wake":
            return set_wake(person, str(b.get("date")), b.get("time")), 200
        if op == "habit":
            return habit_save(person, b), 200
        if op == "event_move":
            return event_move(person, str(b.get("id")), b.get("start"), b.get("end"), bool(b.get("allDay")), bool(b.get("every"))), 200
        if op == "event_add":
            return event_add(person, b.get("title"), b.get("start"), b.get("end"), bool(b.get("allDay"))), 200
        if op == "event_reset":
            return event_reset(person, str(b.get("id"))), 200
        if op == "habit_done":
            return habit_done(person, str(b.get("id")), str(b.get("date")), bool(b.get("done"))), 200
        if op == "habit_off":
            return habit_off(person, str(b.get("id"))), 200
        return {"ok": False, "error": "unknown action"}, 400
    except PermissionError as exc:
        return {"ok": False, "error": str(exc)[:200]}, 403
    except ValueError as exc:
        return {"ok": False, "error": str(exc)[:200]}, 400
    finally:
        if method != "GET":
            _replan_soon()
