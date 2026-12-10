"""late-start-1127 (Vincent Nov 27: "during the day maybe i overslept", "make it a button on the calendar so i can start my day late").

start_late(person): today's work hours start NOW (the part before is cut; a stub under 15 min is dropped); meetings, check-in and
Vincent's sources slot stay; then today is re-timed by the planner's own path (plan_times._replan_today -> day_planner.plan(force)):
same blocks and ticks, the person's own moves win, the Top 3 go first, what no longer fits spreads to the next days (day_shape).
Nothing is deleted. One plain line says what happened.
"""
from __future__ import annotations

import fcntl
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ICT = timezone(timedelta(hours=7))
PEOPLE = ("Vincent", "Elle")
MIN_WINDOW = 15
TIMES_HOOK = STORE_HOOK = REPLAN_HOOK = None   # tests


def _hm(s: str) -> int:
    h, m = str(s).split(":")
    return int(h) * 60 + int(m)


def _fmt(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


def clip(windows: list, now_min: int) -> list:
    """Work windows from now on: started ones begin at now (rounded up to 5 min), past ones and stubs under 15 min go."""
    start = now_min + (-now_min % 5)
    out = []
    for a, z in windows or []:
        s, e = max(_hm(a), start), _hm(z)
        if e - s >= MIN_WINDOW:
            out.append([_fmt(s), _fmt(e)])
    return out


def _times(person, day):
    if TIMES_HOOK:
        return TIMES_HOOK(person, day)
    import plan_times as PT
    return PT.times(person, day)


def _store(person, day, rec, by):
    if STORE_HOOK:
        return STORE_HOOK(person, day, rec, by)
    import plan_times as PT
    now = PT._now()
    with open(PT.LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = PT.load()
        PT._store(d, {"person": person, "day": day, **rec}, by, "manual", now)
        PT._log(d, {"at": PT._iso(now), "bot": by, "person": person, "day": day, "result": "late start", "windows": rec["windows"]})
        PT._save(d)


def _replan(now):
    if REPLAN_HOOK:
        return REPLAN_HOOK(now)
    import plan_times as PT
    return PT._replan_today(now)


def start_late(person: str, now: datetime | None = None) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    now = now or datetime.now(timezone.utc)
    loc = now.astimezone(ICT)
    day = loc.date().isoformat()
    t = _times(person, day) or {}
    wins = clip(t.get("windows") or [], loc.hour * 60 + loc.minute)
    if not wins:
        return {"ok": False, "line": "No work hours left today. What is open moves to tomorrow's plan by itself."}
    rec = {"windows": wins}
    for k in ("checkin", "meetings", "sources", "sell"):
        if t.get(k) and (k != "meetings" or person == "Vincent") and (k not in ("sources",) or person == "Vincent"):
            rec[k] = t[k]
    if not STORE_HOOK:   # the planner's own validation (windows inside 04:00-23:59, no overlap)
        import plan_times as PT
        PT.check(person, day, wins, rec.get("checkin"), rec.get("meetings"), rec.get("sources"), rec.get("sell"))
    _store(person, day, rec, f"{person} (late start)")
    msg = _replan(now)
    return {"ok": True, "windows": wins, "replan": msg,
            "line": f"Day restarted at {wins[0][0]}: your 3 first, meetings kept, what no longer fits moves to the next days."}
