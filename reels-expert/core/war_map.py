"""War Map (#warmap, PC Claude 2026-11-07): the Monday page Vincent (CEO) and Elle (COO) open with the COS at the weekly meeting.

Owner words, Vincent 2026-11-07: "I srill want a dedicated war map , daily workflow and dailt planner page"; "Warmaps ( port over and
upgrade"; the model is a self-made millionaire's paper War Map (quarter objectives incl. body goals + a month grid of won days); "weekly
we plan the war maps with COS"; goal "finish all", "i need it done fast".

Read-only joins of existing stores, plus ONE small store of its own:
  quarter, business  state/goals_plan.json NET goals (net-6m and its monthly children net-YYYY-MM) + state/goals_month_history.json
                     (the banner's measured NET per calendar month, Stacked, ICT); pace = target x the month's elapsed share
  quarter, body      state/war_map.json "body" (seeded from the COS's 2026-11-07 draft; "COS draft, Vincent approves")
  this week          state/war_map.json "weeks"[Monday ISO date]: top 3 + one fix, set on the page by the signed-in Vincent / Elle
                     (no other store holds the week's top 3); the COS's week plan line from goals_plan.json week_notes; the formal
                     weekly fix still goes through the Week page (week_scorecard.one_fix -> rules of record, Monday window)
  won days           core/day_sop.py (state/day_sop_ticks.json "wins" + today's live win, streak and best)
CLI: python -m core.war_map show [--person Vincent]
"""
from __future__ import annotations

import argparse
import calendar
import fcntl
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
FILE = STATE / "war_map.json"
LOCK = STATE / ".war_map.lock"
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
SEED_BODY = {
    "Vincent": {
        "by": "COS draft 2026-11-07, Vincent approves (Sun Nov 8 07:30 setup)",
        "approved": False,
        "goals": [
            {"id": "weight", "text": "75.5 kg by Dec 31", "target": 75.5, "unit": "kg", "due": "2026-12-31"},
            {"id": "deficit", "text": "About 700 kcal a day deficit (needs ~736/day for 45,000 by Dec 31)", "target": 700, "unit": "kcal/day"},
            {"id": "workouts", "text": "6 workouts a week + a Sunday walk (after all work is done)", "target": 6, "unit": "per week"},
            {"id": "weigh-in", "text": "Weigh-in every Sunday (weight + waist)", "target": 1, "unit": "per week"},
        ],
    }
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> date:
    return _now().astimezone(ICT).date()


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def load() -> dict:
    d = _load(FILE, None)
    if not isinstance(d, dict):
        d = {"v": 1, "body": json.loads(json.dumps(SEED_BODY)), "weeks": {}, "log": []}
        with open(LOCK, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            if not FILE.exists():
                _save(FILE, d)
    d.setdefault("body", json.loads(json.dumps(SEED_BODY)))
    d.setdefault("weeks", {})
    return d


def monday(day: date | None = None) -> date:
    day = day or _today()
    return day - timedelta(days=day.weekday())


# ------------------------------------------------------------------------------------------------ business
def business(today: date) -> dict:
    plan = _load(STATE / "goals_plan.json", {}) or {}
    goals = plan.get("goals") or []
    goals = goals if isinstance(goals, list) else list(goals.values())
    hist = _load(STATE / "goals_month_history.json", {}) or {}
    total = next((g for g in goals if g.get("id") == "net-6m"), None)
    months = []
    for g in goals:
        per = g.get("period") or {}
        if g.get("parent") != "net-6m" or g.get("metric", "net") != "net" or per.get("kind") != "month" or g.get("state") == "archived":
            continue
        key = per.get("month")
        if not key:
            continue
        y, m = (int(x) for x in key.split("-"))
        first, days = date(y, m, 1), calendar.monthrange(y, m)[1]
        last = date(y, m, days)
        actual = (hist.get(key) or {}).get("net")
        state = "past" if last < today else "now" if first <= today else "next"
        exp = None
        if state == "now":
            exp = round(float(g.get("target") or 0) * ((today - first).days + 1) / days, 2)
        status = None
        if state == "past":
            status = "hit" if actual is not None and actual >= float(g.get("target") or 0) else "missed"
        elif state == "now" and actual is not None and exp is not None:
            status = "on pace" if actual >= exp else "behind"
        months.append({"key": key, "label": first.strftime("%b %Y"), "target": g.get("target"), "actual": actual, "expected": exp,
                       "state": state, "status": status})
    months.sort(key=lambda r: r["key"])
    got = sum(float(r["actual"] or 0) for r in months if r["state"] != "next")
    return {"total": {"target": (total or {}).get("target"), "actual": round(got, 2),
                      "start": ((total or {}).get("period") or {}).get("start"), "end": ((total or {}).get("period") or {}).get("end"),
                      "title": (total or {}).get("title") or "NET Nov-Apr total"},
            "months": months, "source": "Stacked NET, calendar month, ICT (goals banner)"}


# ------------------------------------------------------------------------------------------------ won days
def won_days(today: date) -> dict:
    out = {"month": today.strftime("%B %Y"), "people": {}}
    try:
        import day_sop as DS
        v = DS.view()
        ticks = DS._load(DS.TICKS, {}) or {}
        started = str((DS.steps() or {}).get("started") or today.isoformat())
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"day checklists unreadable: {type(exc).__name__}"
        return out
    first, days = today.replace(day=1), calendar.monthrange(today.year, today.month)[1]
    for p in PEOPLE:
        r = (v.get("people") or {}).get(p) or {}
        wins = (ticks.get("wins") or {}).get(p) or {}
        grid = []
        for i in range(days):
            d = first + timedelta(days=i)
            k = d.isoformat()
            if d > today:
                st = "future"
            elif k < started:
                st = "before"
            elif d == today:
                st = "won" if (r.get("win") or {}).get("won") else "today"
            else:
                st = "won" if wins.get(k) else "missed"
            grid.append({"date": k, "day": d.day, "dow": d.strftime("%a"), "state": st})
        n_won = sum(1 for c in grid if c["state"] == "won")
        n_counted = sum(1 for c in grid if c["state"] in ("won", "missed"))
        out["people"][p] = {"grid": grid, "streak": r.get("streak", 0), "best": r.get("best", 0), "won": n_won,
                            "counted": n_counted, "today_won": bool((r.get("win") or {}).get("won"))}
    out["started"] = started
    return out


# ------------------------------------------------------------------------------------------------ week
def week(d: dict, today: date) -> dict:
    mon = monday(today)
    key = mon.isoformat()
    rec = (d.get("weeks") or {}).get(key) or {}
    prev = (d.get("weeks") or {}).get((mon - timedelta(days=7)).isoformat()) or {}
    notes = ((_load(STATE / "goals_plan.json", {}) or {}).get("week_notes") or {})
    meeting = datetime.combine(mon, datetime.min.time()).replace(hour=14, minute=30)
    if today > mon or (today == mon and _now().astimezone(ICT).replace(tzinfo=None) > meeting + timedelta(hours=1)):
        nxt = mon + timedelta(days=7)
    else:
        nxt = mon
    # the week scorecard's own file (rebuilt by its timer), not a live rebuild (~5 s)
    pending = ((_load(STATE / "week_scorecard.json", {}) or {}).get("pending_rules") or [])[:3]
    return {"key": key, "label": f"{mon:%b %-d} - {(mon + timedelta(days=6)):%b %-d}", "top3": rec.get("top3") or [],
            "fix": rec.get("fix") or "", "updated_by": rec.get("by"), "updated_at": rec.get("at"),
            "cos_plan": (notes.get(key) or {}).get("plan") or "", "last_week": {"top3": prev.get("top3") or [], "fix": prev.get("fix") or ""},
            "pending_fix_rules": pending, "meeting": {"date": nxt.isoformat(), "label": f"{nxt:%a %b %-d}, 14:30-15:30 ICT", "runs": "Elle",
                                                          "brings": "the COS brings the numbers"}}


_MEMO = {"at": 0.0, "data": None}


def view(person: str | None = None) -> dict:
    """The page's data; shared for 15 s (a save clears it)."""
    import time
    if _MEMO["data"] is None or time.time() - _MEMO["at"] > 15:
        _MEMO["data"], _MEMO["at"] = _build(), time.time()
    return {**_MEMO["data"], "person": person if person in PEOPLE else None}


def _build() -> dict:
    today = _today()
    d = load()
    body = d.get("body") or {}
    return {"date": today.isoformat(), "person": None, "built_at": _iso(_now()),
            "quarter": {"label": "Nov 1, 2026 - Apr 30, 2027", "business": business(today),
                        "body": {p: body[p] for p in PEOPLE if p in body}},
            "week": week(d, today), "won_days": won_days(today),
            "how": "Monday 14:30: Elle runs it, the COS brings the numbers; pick this week's top 3 and one fix. Every day counts as won "
                   "when the Daily Planner's win parts are done."}


def set_week(person: str | None, top3, fix: str) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle to change this week's top 3")
    if not isinstance(top3, list):
        raise ValueError("top3 must be a list")
    items = []
    for x in top3[:3]:
        if isinstance(x, str):
            x = {"text": x}
        if not isinstance(x, dict):
            continue
        t = " ".join(str(x.get("text") or "").split())[:160]
        if t:
            items.append({"text": t, "owner": str(x.get("owner") or "")[:20] or None, "done": bool(x.get("done"))})
    fix = " ".join(str(fix or "").split())[:240]
    key = monday().isoformat()
    with open(LOCK, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        rec = {"top3": items, "fix": fix, "by": person, "at": _iso(_now())}
        d.setdefault("weeks", {})[key] = rec
        d["weeks"] = dict(sorted(d["weeks"].items())[-60:])
        d["log"] = (d.get("log") or [])[-199:] + [{"at": rec["at"], "by": person, "week": key, "top3": [i["text"] for i in items], "fix": fix}]
        _save(FILE, d)
    _MEMO["data"] = None
    return {"ok": True, "week": key, **rec}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show"])
    ap.add_argument("--person")
    a = ap.parse_args()
    print(json.dumps(view(a.person), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
