"""War Map v2 (#warmap, PC Claude 2026-11-07): Vincent's Self OS War Map + his paper War Map, on hole.fm, over ONE store: Self.

Owner words, Vincent 2026-11-07: "do you even know what War map is? did u look at self os war map and the war map excel at all";
"u havent develop the war map yet???? i mean port over ?"; then "umm the war map suppose to sync with self os task DB ? cant we reuse
that wtf?" and "and the prioties list as well i want u to merge these togethe".

Ported: Self OS v1.6.90 WarMap.tsx / GoalPeriodPicker.tsx / PriorityHistoryPage.tsx / planning-period.ts and the paper "2025
Dashboard (Macro Scope)". The page lays it out (Year | Quarters | Month | Ideas & bets | MIT history); the data is Self's:
  read   live from Vincent's Self workspace SQLite (core/self_link.py): goals (db_goals), input goals, projects + their tasks,
         War Map notes, the planning-year start (setting planning_year_start_date_v2, Self default Sep 28), the priorities list
         (Self tasks with priority mit / secondary / delegate on a day = Self's HUD + Google Calendar colours), Self's priority
         day logs (MIT history) and body metric readings. The cache key is Self's db/-wal mtime, so a Self edit shows at once.
  write  through Self's own API as the signed-in Vincent (workspace:save-record / archive-record, planning:save-task /
         archive-task, settings:set), so Self stays the store and Self's own syncs (Google Calendar, Marketing) run as usual.
  hole.fm-only (state/war_map_v2.json): the idea bank, monthly bets (each bet is mirrored into Self as a "Bet: ..." goal), the
         monthly review's bottleneck pick, and day notes. state/war_map_bets.json = the bets for the Daily Planner / Morning Report.
Metric progress (Self OS OutputMetricDisplay): net = Stacked NET per calendar month (goals banner); kcal_deficit = sum of Self
readings; weight = latest vs first; workouts = days with a workout (Self + the Daily Planner check-in); manual = typed.
Month day grid: each day's Daily Planner state for Vincent (core/day_sop.py). Writes: Vincent only; Elle may add ideas.
CLI: python3 core/war_map_v2.py show | migrate [--dry] | mit --date D --text T [--tier mit] | tick --date D --id I [--undo]
"""
from __future__ import annotations

import argparse
import calendar
import fcntl
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("WARMAP_STATE_DIR") or (ROOT / "state"))
FILE = STATE / "war_map_v2.json"
LOCK = STATE / ".war_map_v2.lock"
ICT = ZoneInfo("Asia/Bangkok")
EDITOR = "Vincent"

KINDS = ("year", "quarter", "month", "custom")
STATUSES = ("Active", "Scheduled", "Backlog", "Paused", "Done", "Archived")
AREAS = ("business", "body", "other")
SCOPES = ("personal", "company")
TIERS = ("mit", "secondary", "delegate")
METRICS = {
    "net": {"label": "NET (Stacked)", "unit": "$", "dir": "up", "agg": "sum"},
    "kcal_deficit": {"label": "Calorie deficit", "unit": "kcal", "dir": "up", "agg": "sum"},
    "weight": {"label": "Weight", "unit": "kg", "dir": "down", "agg": "last"},
    "workouts": {"label": "Workouts", "unit": "workouts", "dir": "up", "agg": "count"},
    "manual": {"label": "Manual", "unit": "", "dir": "up", "agg": "manual"},
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ------------------------------------------------------------------------------------------------ io
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


class _Lock:
    def __enter__(self):
        self.fh = open(LOCK, "a")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def _empty() -> dict:
    return {"v": 3, "ideas": [], "bets": [], "reviews": {}, "day_notes": {}, "log": []}   # the War Map itself lives in Self


def load() -> dict:
    d = _load(FILE, None)
    if not isinstance(d, dict):
        d = _empty()
    for k, v in _empty().items():
        d.setdefault(k, v)
    return d


# ------------------------------------------------------------------------------------------------ helpers
def _d(v) -> str | None:
    s = str(v or "")[:10]
    if not DATE_RE.match(s) or s < "1990-01-01":
        return None
    try:
        date.fromisoformat(s)
    except ValueError:
        return None
    return s


def _txt(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _num(v):
    if v in (None, ""):
        return None
    try:
        f = float(str(v).replace(",", "").replace("$", ""))
    except ValueError:
        raise ValueError("numbers only (no letters)") from None
    if f != f or abs(f) > 1e12:
        raise ValueError("that number is out of range")
    return round(f, 2)


def _rng(x: dict) -> tuple[str | None, str | None]:
    return _d(x.get("start")), _d(x.get("end"))


def _months_between(a: str, b: str) -> list[str]:
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= b[:7]:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


# ------------------------------------------------------------------------------------------------ Daily Planner link
def planner(today: date) -> dict:
    """Vincent's Daily Planner days (won / missed / today / before) + the evening review, from core/day_sop.py (read)."""
    out = {"person": EDITOR, "states": {}, "reviews": {}, "started": None, "streak": 0, "best": 0, "today_won": False}
    try:
        import day_sop as DS
        v = DS.view()
        ticks = DS._load(DS.TICKS, {}) or {}
        out["started"] = str(v.get("started") or (DS.steps() or {}).get("started") or today.isoformat())
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"Daily Planner unreadable: {type(exc).__name__}"
        return out
    r = (v.get("people") or {}).get(EDITOR) or {}
    out.update(streak=r.get("streak", 0), best=r.get("best", 0), today_won=bool((r.get("win") or {}).get("won")))
    wins = (ticks.get("wins") or {}).get(EDITOR) or {}
    d = date.fromisoformat(out["started"])
    while d <= today:
        k = d.isoformat()
        out["states"][k] = ("won" if out["today_won"] else "today") if d == today else ("won" if wins.get(k) else "missed")
        d += timedelta(days=1)
    for k, per in (ticks.get("days") or {}).items():
        rv = ((per or {}).get(EDITOR) or {}).get("review") or {}
        if rv:
            out["reviews"][k] = {f: rv.get(f) for f in ("workout", "deficit", "weight")}
    return out


# ------------------------------------------------------------------------------------------------ progress
def _series(d: dict, pl: dict) -> dict:
    s = {k: dict(v or {}) for k, v in (d.get("series") or {}).items()}
    for day, rv in (pl.get("reviews") or {}).items():
        if rv.get("weight") is not None:
            s.setdefault("weight", {})[day] = rv["weight"]
        if rv.get("workout") is not None:
            s.setdefault("workouts", {})[day] = bool(rv["workout"])
    return s


def _progress(item: dict, s: dict, net_hist: dict, today: date) -> dict | None:
    m = item.get("metric") or {}
    key = m.get("key")
    if key not in METRICS:
        return None
    meta = METRICS[key]
    target = m.get("target")
    start, end = _rng(item)
    t = today.isoformat()
    out = {"key": key, "label": meta["label"], "unit": m.get("unit") or meta["unit"], "target": target, "current": None,
           "pct": None, "window": "goal_period", "dir": meta["dir"], "note": ""}
    if start and start > t:
        out["state"] = "not_started"
        out["note"] = f"Starts {start}; earlier entries don't count"
        return out
    lo, hi = start or "0000-00-00", min(end or t, t)
    if key == "manual":
        out["current"] = m.get("current")
    elif key == "net":
        if not start:
            return out
        months = _months_between(lo, hi)
        vals = [(net_hist.get(k) or {}).get("net") for k in months]
        have = [float(v) for v in vals if v is not None]
        out["current"] = round(sum(have), 2) if have else None
        out["note"] = "Stacked NET, calendar months, ICT" + (f" · as of {(net_hist.get(months[-1]) or {}).get('as_of')}" if months and (net_hist.get(months[-1]) or {}).get("as_of") else "")
    elif key == "kcal_deficit":
        vals = [float(v) for k, v in (s.get("kcal_deficit") or {}).items() if lo <= k <= hi and v is not None]
        out["current"] = round(sum(vals)) if vals else None
        last = max((k for k in (s.get("kcal_deficit") or {}) if lo <= k <= hi), default=None)
        out["note"] = f"Logged days {len(vals)}" + (f" · last log {last}" if last else "")
    elif key == "workouts":
        vals = [k for k, v in (s.get("workouts") or {}).items() if lo <= k <= hi and v]
        out["current"] = len(vals) if vals or start else None
    elif key == "weight":
        pts = sorted((k, float(v)) for k, v in (s.get("weight") or {}).items() if v is not None and k <= hi)
        inside = [p for p in pts if p[0] >= lo]
        before = [p for p in pts if p[0] < lo]
        if inside:
            base = before[-1][1] if before else inside[0][1]
            out["current"], out["baseline"] = inside[-1][1], base
            out["note"] = f"Last weigh-in {inside[-1][0]}"
            if target is not None and base != target:
                out["pct"] = max(0.0, min(100.0, (base - inside[-1][1]) / (base - float(target)) * 100))
    if out["current"] is not None and target and out["pct"] is None:
        out["pct"] = max(0.0, min(100.0, float(out["current"]) / float(target) * 100))
    if out["current"] is None:
        out["state"] = "waiting"
    return out


def _project_progress(p: dict) -> dict:
    tasks = p.get("tasks") or []
    done = sum(1 for x in tasks if x.get("done"))
    pct = 100.0 if p.get("status") == "Done" else (done / len(tasks) * 100 if tasks else 0.0)
    return {"done": done, "total": len(tasks), "pct": round(pct, 1)}


# ------------------------------------------------------------------------------------------------ idea bank + monthly bets
# Vincent 2026-11-07 ("ok build that as well", via the coordinator): an idea bank inside the War Map; Vincent, Elle or a bot drop
# a one-line idea with who / when / why and nothing happens to it by itself. On the first Monday of the month every idea gets a
# score card (hits the $200K goal? fixes the #1 bottleneck S1-S11? cost in $ and hours? can it be tested small?) and Vincent
# picks at most 2 bets for the month, each with a budget cap, a time box (default 4 weeks) and a "kill if ..." line written
# BEFORE it starts. Bets are that month's objectives on the War Map. A new model / sub-niche is blocked by R-NICHE until a
# Scarlett POS is confirmed (core/pos_confirm.py). state/war_map_bets.json carries the bets for the Daily Planner and the
# Morning Report (also GET /api/warmap/v1/bets, /api/warmap/v2/bets, and active_bets() here).
BETS_FILE = STATE / "war_map_bets.json"
BOT_TOKEN = STATE / ".warmap_bot_token.sha256"
MAX_BETS = 2
NEW_MODEL_RE = re.compile(r"\b(new|second|2nd|another|next|extra)\s+(ai\s+)?(model|creator|girl|persona|influencer|niche|sub-?niche)s?\b", re.I)
YNM = ("yes", "no", "maybe")
CHECK = ("on_track", "at_risk")


def first_monday(y: int, m: int) -> date:
    d = date(y, m, 1)
    return d + timedelta(days=(7 - d.weekday()) % 7)


def review_info(today: date) -> dict:
    fm = first_monday(today.year, today.month)
    if today <= fm:
        nxt, month = fm, today.strftime("%Y-%m")
    else:
        ny, nm = (today.year + (today.month == 12), today.month % 12 + 1)
        nxt, month = first_monday(ny, nm), f"{ny:04d}-{nm:02d}"
    return {"next": nxt.isoformat(), "month": month, "today": today == nxt, "this_month": today.strftime("%Y-%m"),
            "label": f"{nxt:%a %b} {nxt.day}"}


def bottleneck_now(d: dict, month: str) -> dict:
    """The month's #1 bottleneck: Vincent's pick at the review, else the first broken stage of the system map (state/
    system_map.json), with its live number (core/bottleneck.py) and what the system tracker calls the bottleneck."""
    try:
        import bottleneck as BN
        titles, nums = BN.titles(), BN.numbers()
    except Exception:  # noqa: BLE001
        titles, nums = {}, {}
    sm = _load(STATE / "system_map.json", {}) or {}
    secs = [s for s in sm.get("sections") or [] if s.get("id")]
    pick = ((d.get("reviews") or {}).get(month) or {}).get("bottleneck")
    src = "Vincent's pick at the review"
    if not pick:
        st = {s["id"]: s.get("status") for s in secs}
        pick = next((i for i, v in st.items() if v == "broken"), None) or next((i for i, v in st.items() if v == "vincent"), None)
        src = "first broken stage on the system map" if pick and st.get(pick) == "broken" else "first stage waiting on Vincent / Elle"
    tr = (_load(STATE / "system_tracker.json", {}) or {}).get("bottleneck") or {}
    return {"id": pick, "title": titles.get(pick) or pick, "number": nums.get(pick) or "", "source": src if pick else "",
            "stages": [{"id": s["id"], "title": s.get("title"), "status": s.get("status")} for s in secs],
            "tracker": " · ".join(x for x in (tr.get("label"), tr.get("face")) if x)}


def niche_gate() -> dict:
    """R-NICHE: a second model / sub-niche only after Scarlett has a POS confirmed by Production (R-POS-CONFIRM)."""
    try:
        import pos_confirm as PC
        rows = PC.rows() or {}
    except Exception:  # noqa: BLE001
        rows = {}
    ok = [k for k, r in rows.items() if (r or {}).get("status") == "confirmed"]
    if ok:
        return {"open": True, "why": f"Scarlett's POS confirmed in Production ({', '.join(ok)})"}
    pend = [f"{k}: {(r or {}).get('plain') or (r or {}).get('status')}" for k, r in rows.items()]
    return {"open": False, "why": "Scarlett has no POS confirmed by Production yet" + (f" ({'; '.join(pend)[:160]})" if pend else "")}


def _new_model(i: dict) -> bool:
    return bool((i.get("score") or {}).get("new_model")) or bool(NEW_MODEL_RE.search(f"{i.get('text') or ''} {i.get('why') or ''}"))


def bet_state(b: dict, today: date) -> dict:
    start = date.fromisoformat(b["start"])
    weeks = int(b.get("weeks") or 4)
    end = start + timedelta(days=weeks * 7 - 1)
    week = 0 if today < start else min(weeks, (today - start).days // 7 + 1)
    checks = b.get("checks") or []
    last = checks[-1] if checks else {}
    over = b.get("spent_usd") is not None and b.get("budget_usd") is not None and float(b["spent_usd"]) > float(b["budget_usd"])
    if b.get("result"):
        st, word = b["result"], {"kept": "Kept", "killed": "Killed"}.get(b["result"], b["result"])
    elif today < start:
        st, word = "not_started", f"Starts {start:%b} {start.day}"
    elif today > end:
        st, word = "kill_check", "Kill check due"
    elif over or last.get("status") == "at_risk":
        st, word = "at_risk", "At risk" + (" (over budget)" if over else "")
    else:
        st, word = "on_track", "On track"
    return {"end": end.isoformat(), "week": week, "of": weeks, "status": st, "status_word": word, "kill_check": end.isoformat(),
            "over_budget": over, "last_check": last or None, "active": not b.get("result")}


def active_bets(today: date | None = None, d: dict | None = None) -> list[dict]:
    """Open bets for the Morning Report / Daily Planner: name, week x of N, on track / at risk / kill check due, kill-check date."""
    today = today or _today()
    d = d or load()
    out = []
    for b in d.get("bets") or []:
        if b.get("result"):
            continue
        s = bet_state(b, today)
        out.append({"id": b["id"], "name": b["name"], "month": b["month"], "owner": b.get("owner") or EDITOR, "start": b["start"],
                    "week": s["week"], "of": s["of"], "line": f"{b['name']}: week {s['week']} of {s['of']} · {s['status_word']} · kill check {s['kill_check']}",
                    "status": s["status"], "status_word": s["status_word"], "kill_check": s["kill_check"], "kill_if": b["kill_if"],
                    "budget_usd": b.get("budget_usd"), "spent_usd": b.get("spent_usd"), "block": b.get("block")})
    return out


def _write_bets_file(d: dict, today: date) -> None:
    body = {"what": "War Map monthly bets (core/war_map_v2.py). Recompute live with war_map_v2.active_bets(); week / status below are as_of.",
            "as_of": today.isoformat(), "review": review_info(today), "max_per_month": MAX_BETS, "bets": active_bets(today, d),
            "closed": [{"id": b["id"], "name": b["name"], "month": b["month"], "result": b.get("result"), "closed_at": b.get("closed_at")}
                       for b in d.get("bets") or [] if b.get("result")][-20:]}
    old = _load(BETS_FILE, None)
    if isinstance(old, dict) and {k: v for k, v in old.items() if k != "written_at"} == body:
        return
    _save(BETS_FILE, {**body, "written_at": _iso()})


def bets_view(today: date, d: dict) -> dict:
    rv = review_info(today)
    gate = niche_gate()
    ideas = []
    for i in sorted(d.get("ideas") or [], key=lambda x: x.get("at") or "", reverse=True):
        blocked = _new_model(i) and not gate["open"]
        ideas.append({**i, "new_model": _new_model(i), "blocked": "R-NICHE" if blocked else None})
    bets = []
    for b in sorted(d.get("bets") or [], key=lambda x: (x.get("month") or "", x.get("created_at") or "")):
        bets.append({**b, **bet_state(b, today)})
    per_month: dict = {}
    for b in d.get("bets") or []:
        per_month[b["month"]] = per_month.get(b["month"], 0) + 1
    return {"ideas": ideas, "bets": bets, "review": rv, "niche": gate, "per_month": per_month, "max": MAX_BETS,
            "bottleneck": bottleneck_now(d, rv["month"])}


def _yn(v, allowed=YNM):
    v = str(v or "").lower()
    if v not in allowed:
        raise ValueError(f"pick one of: {', '.join(allowed)}")
    return v


def _bets_op(d: dict, person: str, body: dict, op: str, today: date) -> dict:
    res: dict = {}
    if op == "idea_add":
        text = _txt(body.get("text"), 200)
        if len(text) < 4:
            raise ValueError("write the idea in one line (4+ characters)")
        it = {"id": str(uuid.uuid4()), "text": text, "why": str(body.get("why") or "").strip()[:1000], "by": person, "at": _iso(),
              "status": "new", "score": None}
        d.setdefault("ideas", []).append(it)
        res["id"] = it["id"]
        return res
    if op in ("idea_score", "idea_status"):
        it = next((x for x in d.get("ideas") or [] if x.get("id") == body.get("id")), None)
        if not it:
            raise ValueError("idea not found (refresh the page)")
        if op == "idea_status":
            st = body.get("status")
            if st not in ("new", "parked", "dropped"):
                raise ValueError("unknown idea status")
            it["status"] = st
            return res
        cu, ch = _num(body.get("cost_usd")), _num(body.get("cost_hours"))
        if cu is None or ch is None or cu < 0 or ch < 0:
            raise ValueError("put a cost in $ and in hours (0 is fine)")
        it["score"] = {"goal": _yn(body.get("goal")), "bottleneck": _yn(body.get("bottleneck"), ("yes", "no")),
                       "bottleneck_id": str(body.get("bottleneck_id") or "")[:4] or None, "cost_usd": cu, "cost_hours": ch,
                       "small": _yn(body.get("small"), ("yes", "no")), "small_how": _txt(body.get("small_how"), 200),
                       "new_model": bool(body.get("new_model")), "note": _txt(body.get("note"), 300), "by": person, "at": _iso(),
                       "month": review_info(today)["month"]}
        if it.get("status") == "new":
            it["status"] = "scored"
        return res
    if op == "bet_make":
        it = next((x for x in d.get("ideas") or [] if x.get("id") == body.get("idea_id")), None)
        if not it:
            raise ValueError("a bet starts from an idea in the bank (refresh the page)")
        if not it.get("score"):
            raise ValueError("score the idea first (goal, bottleneck, cost, small test)")
        if _new_model(it) and not niche_gate()["open"]:
            raise ValueError("blocked by R-NICHE: a new model starts only after Scarlett's POS is confirmed in Production")
        month = str(body.get("month") or "")
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month):
            raise ValueError("pick the bet's month")
        if sum(1 for b in d.get("bets") or [] if b.get("month") == month) >= MAX_BETS:
            raise ValueError(f"{MAX_BETS} bets is the limit for {month}; close or move one first")
        name = _txt(body.get("name") or it["text"], 120)
        budget = _num(body.get("budget_usd"))
        if budget is None or budget < 0:
            raise ValueError("set a budget cap in $ (0 if it costs nothing)")
        weeks = int(_num(body.get("weeks")) or 4)
        if not 1 <= weeks <= 12:
            raise ValueError("time box: 1 to 12 weeks")
        kill = _txt(body.get("kill_if"), 240)
        if len(kill) < 8:
            raise ValueError('write the "kill if ..." line before the bet starts')
        first = f"{month}-01"
        start = _d(body.get("start")) or max(first, today.isoformat())
        if start[:7] < month and start < today.isoformat():
            raise ValueError("a bet can't start in the past")
        bm = _num(body.get("block_minutes"))
        block = None
        if bm:
            if not 5 <= bm <= 480:
                raise ValueError("work block: 5 to 480 minutes a day")
            bo = body.get("block_owner") if body.get("block_owner") in ("Vincent", "Elle") else "Vincent"
            block = {"minutes": int(bm), "owner": bo, "label": f"Bet: {name}"[:80]}
        b = {"id": str(uuid.uuid4()), "idea_id": it["id"], "name": name, "month": month, "owner": body.get("owner") if body.get("owner") in ("Vincent", "Elle") else "Vincent",
             "budget_usd": budget, "spent_usd": None, "weeks": weeks, "start": start, "kill_if": kill, "block": block, "checks": [],
             "result": None, "created_by": person, "created_at": _iso()}
        d.setdefault("bets", []).append(b)
        it["status"] = "bet"
        it["bet_id"] = b["id"]
        res["id"] = b["id"]
        return res
    if op in ("bet_check", "bet_close"):
        b = next((x for x in d.get("bets") or [] if x.get("id") == body.get("id")), None)
        if not b:
            raise ValueError("bet not found (refresh the page)")
        if b.get("result"):
            raise ValueError("this bet is already closed")
        if op == "bet_check":
            st = body.get("status")
            if st not in CHECK:
                raise ValueError("on_track or at_risk")
            sp = _num(body.get("spent_usd"))
            if sp is not None:
                b["spent_usd"] = sp
            b.setdefault("checks", []).append({"at": _iso(), "by": person, "status": st, "note": _txt(body.get("note"), 300),
                                               "spent_usd": sp})
            b["checks"] = b["checks"][-40:]
            return res
        r = body.get("result")
        if r not in ("kept", "killed"):
            raise ValueError("kept or killed")
        b.update(result=r, closed_at=_iso(), closed_by=person, close_note=_txt(body.get("note"), 300))
        return res
    if op == "review_set":
        month = str(body.get("month") or "")
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month):
            raise ValueError("bad month")
        bn = str(body.get("bottleneck") or "")
        if bn and not re.match(r"^S(1[01]|[1-9])$", bn):
            raise ValueError("pick a stage S1-S11")
        rec = d.setdefault("reviews", {}).setdefault(month, {})
        if bn:
            rec.update(bottleneck=bn, by=person, at=_iso())
        else:
            rec.pop("bottleneck", None)
        if body.get("note") is not None:
            rec["note"] = str(body.get("note") or "")[:1000]
        return res
    raise ValueError("unknown change")


BET_OPS = ("idea_add", "idea_score", "idea_status", "bet_make", "bet_check", "bet_close", "review_set")
ANYONE_OPS = ("idea_add",)   # Vincent and Elle may drop ideas; everything else on the War Map is Vincent's


def bot_http(method: str, path: str, body, auth: str) -> tuple[dict, int]:
    """Small bot API (no dashboard login; its own token, state/.warmap_bot_token.sha256 = SHA-256 of it; no file = off):
    GET  /api/warmap/v2/bot/bets                          active bets
    POST /api/warmap/v2/bot/idea       {by, text, why}    drop an idea (nothing happens to it until the monthly review)
    POST /api/warmap/v2/bot/bet-check  {by, id, status: on_track|at_risk, note, spent_usd}"""
    import hashlib
    import hmac
    try:
        want = BOT_TOKEN.read_text().strip()
    except OSError:
        return {"error": "the War Map bot API is off"}, 404
    tok = auth[7:].strip() if isinstance(auth, str) and auth.startswith("Bearer ") and len(auth) < 300 else ""
    if not (want and tok and hmac.compare_digest(hashlib.sha256(tok.encode()).hexdigest(), want)):
        return {"error": "bad token"}, 401
    if method == "GET" and path == "/api/warmap/v2/bot/bets":
        return {"bets": active_bets(), "review": review_info(_today())}, 200
    if method != "POST" or not isinstance(body, dict):
        return {"error": "not found"}, 404
    by = _txt(body.get("by"), 30)
    if not re.match(r"^[A-Za-z][A-Za-z0-9 ._-]{1,29}$", by or ""):
        return {"error": "say which bot you are in 'by'"}, 400
    op = {"/api/warmap/v2/bot/idea": "idea_add", "/api/warmap/v2/bot/bet-check": "bet_check"}.get(path)
    if not op:
        return {"error": "not found"}, 404
    try:
        return save(f"{by} (bot)", {**body, "op": op}, _bot=True), 200
    except ValueError as exc:
        return {"error": str(exc)}, 400


# ------------------------------------------------------------------------------------------------ one store: Self
# Vincent 2026-11-07: "umm the war map suppose to sync with self os task DB ? cant we reuse that wtf?" / "and the prioties list as
# well i want u to merge these togethe". The War Map (goals, input goals, projects + their tasks, notes, the planning year) and the
# priorities list (Self tasks marked MIT / Secondary / Delegate on a day, what Self's HUD and Google Calendar show, plus Self's
# priority day logs) are read live from Vincent's Self database and written through Self's own API (core/self_link.py). Only
# the idea bank, the monthly bets (each bet also becomes a goal in Self) and day notes stay in state/war_map_v2.json.
import self_link as SL  # noqa: E402

SELF_DBS = ("db_goals", "db_input_goals", "db_projects", "db_war_notes", "db_metrics", "db_tasks")   # db_tasks = the planner's live tasks (the plain tasks table keeps archived ones)
DBID = {"goal": "db_goals", "input": "db_input_goals", "project": "db_projects"}
START_KEY = "planning_year_start_date_v2"
SELF_META = ("recordId", "databaseId", "workspaceId", "values", "createdAt", "updatedAt", "archived")
GONE = ("Archived", "Cancelled")
KNOWN_METRICS = {"calorie_deficit": "kcal_deficit", "workout_done": "workouts", "body_weight_kg": "weight"}
NS = uuid.UUID("6f1c3a52-7d1e-4f4e-9a55-0d2b1e0c7a11")   # deterministic ids for what hole.fm creates in Self
_SNAP = {"key": None, "data": None}


def _numq(v):
    try:
        return _num(v)
    except ValueError:
        return None


def _task_day(t: dict) -> str | None:
    v = str(t.get("scheduledStart") or "")
    if "T" in v:
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(ICT).date().isoformat()
        except ValueError:
            return None
    return _d(v) or _d(t.get("plannerDisplayDay"))


def _task_time(t: dict) -> str:
    v = str(t.get("scheduledStart") or "")
    if "T" not in v:
        return "All day" if v else ""
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(ICT).strftime("%H:%M")
    except ValueError:
        return ""


def _managed(t: dict) -> bool:
    """A task the hole.fm planner / Marketing owns (its title syncs from there): tick and tier only."""
    return bool(t.get("holefmRef") or t.get("holefmKind") or t.get("holefmPlanTitle") or t.get("holefmAuto"))


def self_snapshot(person: str = EDITOR) -> dict:
    """Raw Self data for the War Map, re-read whenever Self's database changed (WAL mtime)."""
    k = (person, SL.stamp(person))
    if _SNAP["key"] == k and _SNAP["data"] is not None:
        return _SNAP["data"]
    con = SL.connect(person)
    try:
        recs = SL.records(con, SELF_DBS)
        tasks = recs.pop("db_tasks", [])
        logs = SL.table(con, "priority_day_logs")
        obs = SL.table(con, "metric_observations")
        start = SL.setting(con, START_KEY)
    finally:
        con.close()
    data = {"recs": recs, "tasks": tasks, "logs": logs, "obs": obs, "start": start, "read_at": _iso(), "stamp": max(k[1])}
    _SNAP.update(key=k, data=data)
    return data


def _settings_from(start) -> dict:
    m = re.match(r"^(0[1-9]|1[0-2])-([0-2]\d|3[01])$", str(start or ""))
    return {"q1_month": int(m.group(1)), "q1_day": int(m.group(2)), "source": "Self"} if m else {"q1_month": 9, "q1_day": 28, "source": "Self default"}


def _status(v) -> str:
    v = str(v or "Active")
    return "Done" if v == "Completed" else v


def _goal_from(r: dict) -> dict:
    mid = r.get("metricId")
    mid = mid[0] if isinstance(mid, list) and mid else mid
    hm = r.get("holefmMetric") if isinstance(r.get("holefmMetric"), dict) and r["holefmMetric"].get("key") in METRICS else None
    metric = hm or ({"key": "kcal_deficit", "target": _numq(r.get("target"))} if mid == "calorie_deficit"
                    else {"key": "net", "target": _numq(r.get("target"))} if mid == "accounting_business_net_profit" else None)
    pk = r.get("planningPeriodKind")
    kind = "year" if r.get("holefmKind") == "year" else pk if pk in ("quarter", "month") else "custom"
    title = _txt(r.get("title"), 200)
    return {"id": r["id"], "title": title, "status": _status(r.get("status")),
            "scope": r.get("companyScope") if r.get("companyScope") in SCOPES else "personal", "kind": kind,
            "pyear": r.get("planningPeriodYear") if isinstance(r.get("planningPeriodYear"), int) else None,
            "pindex": r.get("planningPeriodIndex") if isinstance(r.get("planningPeriodIndex"), int) else None,
            "start": _d(r.get("startDate")), "end": _d(r.get("endDate")) or _d(r.get("deadline")),
            "area": r.get("holefmArea") if r.get("holefmArea") in AREAS else _area(title, [str(mid or "")]), "metric": metric,
            "notes": str(r.get("notes") or "")[:2000], "bet_id": r.get("holefmBetId"),
            "okr": r.get("holefmOkr") if isinstance(r.get("holefmOkr"), dict) else None,
            "src": {"from": r.get("holefmSource") or "Self"}}


def _input_from(r: dict, mtitle: dict) -> dict:
    g = _goal_from(r)
    targets, other = [], []
    for key, tv in (r.get("sourceTargets") or {}).items():
        kind_, _, mid = str(key).partition(":")
        if kind_ != "metric":
            continue
        if mid in KNOWN_METRICS:
            targets.append({"key": KNOWN_METRICS[mid], "target": _numq(tv)})
        else:
            other.append({"label": mtitle.get(mid) or mid[:8], "target": _numq(tv)})
    gid = r.get("goalId") if isinstance(r.get("goalId"), list) else [r.get("goalId")] if r.get("goalId") else []
    g.update(metric=g["metric"] if r.get("holefmMetric") and not r.get("holefmOkr") else None, targets=targets, other_targets=other[:8], project_ids=[], goal_ids=[str(x) for x in gid if x],
             manual_pct=_numq(r.get("holefmManualPct")))
    return g


def self_state(today: date) -> dict:
    """The War Map's goals / inputs / projects / notes / priorities / MIT history / body series / Q1 start, all from Self."""
    snap = self_snapshot()
    recs = snap["recs"]
    mtitle = {str(r.get("id") or "").split(":")[-1]: _txt(r.get("title"), 60) for r in recs.get("db_metrics") or []}
    goals = [_goal_from(r) for r in recs.get("db_goals") or [] if _status(r.get("status")) not in GONE]
    inputs = [_input_from(r, mtitle) for r in recs.get("db_input_goals") or [] if _status(r.get("status")) not in GONE]
    live_tasks = [t for t in snap["tasks"] if _status(t.get("status")) not in GONE]
    by_project: dict[str, list] = {}
    for t in live_tasks:
        pids = t.get("projectId") if isinstance(t.get("projectId"), list) else [t.get("projectId")]
        for pid in pids:
            if pid:
                by_project.setdefault(pid, []).append({"id": t["id"], "title": _txt(t.get("title"), 200),
                                                       "done": _status(t.get("status")) == "Done", "editable": not _managed(t)})
    projects = []
    for r in recs.get("db_projects") or []:
        if _status(r.get("status")) in GONE:
            continue
        tasks = by_project.get(r["id"], [])
        days = [x for x in (_task_day(t) for t in live_tasks if r["id"] in (t.get("projectId") if isinstance(t.get("projectId"), list) else [t.get("projectId")])) if x]
        projects.append({"id": r["id"], "title": _txt(r.get("title"), 200), "status": _status(r.get("status")),
                         "scope": r.get("companyScope") if r.get("companyScope") in SCOPES else "personal",
                         "start": _d(r.get("startDate")) or (min(days) if days else None),
                         "end": _d(r.get("deadline")) or _d(r.get("completedAt")),
                         "input_ids": [str(i) for i in (r.get("inputGoalIds") or [])], "notes": str(r.get("notes") or "")[:2000],
                         "tasks": tasks[:80], "src": {"from": "Self"}})
    for i in inputs:
        i["project_ids"] = [p["id"] for p in projects if i["id"] in p["input_ids"]]
    notes: dict = {}
    for r in recs.get("db_war_notes") or []:
        key = f"{r.get('periodType')}:{r.get('periodKey')}"
        if r.get("periodType") not in ("quarter", "month") or not _d(r.get("periodKey")):
            continue
        slot = notes.setdefault(key, {})
        if r.get("companyScope") == "company" or str(r.get("id") or "").startswith("war-note:company:"):
            slot["company"] = str(r.get("text") or "")
        else:
            slot.update(text=str(r.get("text") or ""), by="Self", at=r.get("updatedAt"))
    notes = {k: v for k, v in notes.items() if (v.get("text") or "").strip() or (v.get("company") or "").strip()}
    lo, hi = (today - timedelta(days=200)).isoformat(), (today + timedelta(days=120)).isoformat()
    days: dict = {}
    for t in live_tasks:
        tier = t.get("priority")
        if tier not in TIERS:
            continue
        day = _task_day(t)
        if not day or not lo <= day <= hi:
            continue
        days.setdefault(day, {"mits": []})["mits"].append({"id": t["id"], "text": _txt(t.get("title"), 200), "tier": tier,
                                                            "done": _status(t.get("status")) == "Done", "time": _task_time(t),
                                                            "editable": not _managed(t), "project": bool(t.get("projectId"))})
    for rec in days.values():
        rec["mits"].sort(key=lambda m: (TIERS.index(m["tier"]), m["time"] or "", m["text"]))
    hist = {}
    for h in snap["logs"]:
        if _d(h.get("date")):
            hist[h["date"]] = {"date": h["date"], "source": "Self priority log (Google Calendar colours)", "tz": h.get("timezone"),
                               "tasks": [{"text": _txt(x.get("title"), 200), "tier": x.get("priority") if x.get("priority") in TIERS else "mit",
                                          "done": bool(x.get("done")), "start": x.get("start"), "end": x.get("end"),
                                          "all_day": bool(x.get("allDay"))} for x in h.get("tasks") or []]}
    for day, rec in days.items():
        if day <= today.isoformat() and (day not in hist or day == today.isoformat()):
            hist[day] = {"date": day, "source": "Self priorities (tasks marked MIT / Secondary / Delegate)",
                         "tasks": [{"text": m["text"], "tier": m["tier"], "done": m["done"], "time": m["time"]} for m in rec["mits"]]}
    series: dict = {}
    names = {"calorie_deficit": "kcal_deficit", "body_weight_kg": "weight", "workout_done": "workouts", "body_fat_percent": "body_fat"}
    for o in snap["obs"]:
        k, day = names.get(o.get("metricId")), _d(o.get("date"))
        v = o.get("booleanValue") if k == "workouts" else o.get("numericValue")
        if k and day and v is not None:
            series.setdefault(k, {})[day] = bool(v) if k == "workouts" else float(v)
    return {"goals": goals, "inputs": inputs, "projects": projects, "notes": notes, "days": days,
            "mit_history": list(hist.values()), "series": series, "settings": _settings_from(snap["start"]),
            "self": {"ok": True, "read_at": snap["read_at"], "changed_at": _iso(datetime.fromtimestamp(snap["stamp"] / 1e9, timezone.utc))}}


# ---- writes into Self (as Vincent, through Self's own API)
def _self_rec(dbid: str, rid: str) -> dict | None:
    for r in self_snapshot()["recs"].get(dbid) or []:
        if r.get("id") == rid:
            return {k: v for k, v in r.items() if k not in SELF_META}
    return None


def _self_task(tid: str) -> dict | None:
    t = next((x for x in self_snapshot()["tasks"] if x.get("id") == tid), None)
    return {k: v for k, v in t.items() if k not in SELF_META} if t else None


def _planning_year(day: str, m: int, dd: int) -> int:
    return int(day[:4]) - (1 if day[5:10] < f"{m:02d}-{dd:02d}" else 0)


def _to_self(kind: str, it: dict, base: dict | None) -> dict:
    r = dict(base or {})
    r.update(id=it["id"], title=it["title"], status=it["status"], companyScope=it["scope"])
    if it.get("notes") is not None:
        r["notes"] = it["notes"]
    if kind == "project":
        r.update(startDate=it.get("start"), deadline=it.get("end"), inputGoalIds=it.get("input_ids") or [])
        return r
    k = it.get("kind") or "custom"
    r.update(startDate=it.get("start"), deadline=it.get("end"), endDate=it.get("end"), holefmArea=it.get("area"))
    if k in ("quarter", "month"):
        r.update(planningPeriodKind=k, planningPeriodYear=it.get("pyear"), planningPeriodIndex=it.get("pindex"))
    else:
        r.update(planningPeriodKind="custom", planningPeriodYear=None, planningPeriodIndex=None, planningPeriodCustomized=False)
    r["holefmKind"] = "year" if k == "year" else None
    if kind == "goal" and it.get("okr") and not isinstance(r.get("holefmOkr"), dict):   # a War Map month goal that is also this month's OKR
        if not it.get("start"):
            raise ValueError("a monthly goal (OKR) needs its month: set From")
        m0 = it["start"][:7]
        r.update(startDate=f"{m0}-01", deadline=f"{m0}-{calendar.monthrange(int(m0[:4]), int(m0[5:7]))[1]:02d}", planningPeriodKind="custom",
                 planningPeriodYear=None, planningPeriodIndex=None, holefmOkr={"month": m0, "objective": None})
        r["endDate"] = r["deadline"]
    m = it.get("metric")
    if kind == "goal":   # Self requires target + completionCriteria on goals
        if not str(r.get("completionCriteria") or "").strip():
            r["completionCriteria"] = (f"{METRICS[m['key']]['label']} reaches {m.get('target'):,.0f}" if m and m.get("target") is not None
                                       else f"Done when: {it['title']}")[:300]
        if m and m.get("key") == "kcal_deficit":
            r.update(metricId="calorie_deficit", target=m.get("target"), holefmMetric=None)
        elif m:
            r.update(holefmMetric=m, target=m.get("target") if m.get("target") is not None else r.get("target", 1))
            if r.get("metricId") == "calorie_deficit":
                r["metricId"] = None
        else:
            r["holefmMetric"] = None
            if r.get("metricId") == "calorie_deficit":
                r["metricId"] = None
        if r.get("target") in (None, ""):
            r["target"] = 1
    else:   # Self requires the goal it moves (goalId, a list) and a progress mode on input goals
        r["holefmMetric"] = m
        if it.get("manual_pct") is not None:
            r["holefmManualPct"] = it["manual_pct"]
        gid = [str(x) for x in (it.get("goal_ids") or r.get("goalId") or []) if x]
        if not gid:
            raise ValueError("pick the goal this input moves")
        r["goalId"] = gid[:1]
        r.setdefault("progressMode", "sum_completion")
    return r


def _self_items(snap_kind: str) -> list[dict]:
    st = self_state(_today())
    return st[{"goal": "goals", "input": "inputs", "project": "projects"}[snap_kind]]


def _self_op(person: str, op: str, body: dict) -> dict:
    """A War Map edit made in hole.fm, saved in Vincent's Self."""
    res: dict = {}
    today = _today()
    if op == "note":
        key = str(body.get("key") or "")
        mm = re.match(r"^(quarter|month):(\d{4}-\d{2}-\d{2})$", key)
        if not mm:
            raise ValueError("bad note key")
        nid = f"war-note:personal:{mm.group(1)}:{mm.group(2)}"
        base = _self_rec("db_war_notes", nid) or {}
        title = body.get("title") or base.get("title") or f"{mm.group(1).title()} from {mm.group(2)}"
        SL.rpc(person, "workspace:save-record", "db_war_notes", {**base, "id": nid, "title": _txt(title, 80), "text": str(body.get("text") or "")[:4000],
                                                                "periodType": mm.group(1), "periodKey": mm.group(2), "companyScope": "personal", "status": "Active"})
        return res
    if op in ("item", "archive", "schedule"):
        kind = body.get("kind")
        if kind not in DBID:
            raise ValueError("bad kind")
        dbid = DBID[kind]
        if op == "archive":
            if not _self_rec(dbid, str(body.get("id"))):
                raise ValueError("not found in Self (refresh the page)")
            SL.rpc(person, "workspace:archive-record", dbid, str(body.get("id")))
            return res
        if op == "schedule":
            base = _self_rec(dbid, str(body.get("id")))
            if not base:
                raise ValueError("not found in Self (refresh the page)")
            start, end, per = _d(body.get("start")), _d(body.get("end")), body.get("period")
            if not start or not end or end < start or per not in ("month", "quarter"):
                raise ValueError("bad period")
            if per == "quarter" and kind != "goal":
                raise ValueError("only output goals go on a quarter")
            s = self_state(today)["settings"]
            rec = {**base, "startDate": start, "deadline": end}
            if kind != "project":   # Self OS scheduleWarMapItem
                rec.update(endDate=end, planningPeriodKind=per, planningPeriodYear=_planning_year(start, s["q1_month"], s["q1_day"]),
                           planningPeriodIndex=int(body.get("pindex") or 0), planningPeriodCustomized=False)
            SL.rpc(person, "workspace:save-record", dbid, rec)
            return res
        x = body.get("item") or {}
        cur = next((i for i in _self_items(kind) if i["id"] == x.get("id")), None) if x.get("id") else None
        if x.get("id") and not cur:
            raise ValueError("not found in Self (refresh the page)")
        it = _clean_item(kind, x, cur)
        base = _self_rec(dbid, it["id"]) if cur else None
        SL.rpc(person, "workspace:save-record", dbid, _to_self(kind, it, base))
        if kind == "input":   # Self keeps the link on the project (inputGoalIds)
            want = set(it.get("project_ids") or [])
            for p in self_state(today)["projects"]:
                has = it["id"] in p["input_ids"]
                if (p["id"] in want) != has:
                    pb = _self_rec("db_projects", p["id"]) or {}
                    ids = [i for i in p["input_ids"] if i != it["id"]] + ([it["id"]] if p["id"] in want else [])
                    SL.rpc(person, "workspace:save-record", "db_projects", {**pb, "inputGoalIds": ids})
        res["id"] = it["id"]
        return res
    if op == "task":
        pid, t = str(body.get("project_id") or ""), body.get("task") or {}
        if not _self_rec("db_projects", pid):
            raise ValueError("project not found in Self (refresh the page)")
        cur = _self_task(str(t.get("id"))) if t.get("id") else None
        if body.get("remove"):
            if cur:
                SL.rpc(person, "planning:archive-task", cur["id"], bool(cur.get("calendarId") and cur.get("calendarEventId")))
            return res
        if cur:
            title = _txt(t.get("title"), 200) if t.get("title") is not None and not _managed(cur) else cur.get("title")
            done = bool(t.get("done"))
            st = "Done" if done else (cur.get("status") if _status(cur.get("status")) != "Done" else ("Scheduled" if cur.get("scheduledStart") else "Backlog"))
            SL.rpc(person, "planning:save-task", {**cur, "title": title, "status": st})
        else:
            title = _txt(t.get("title"), 200)
            if not title:
                raise ValueError("give the task a title")
            SL.rpc(person, "planning:save-task", {"id": str(uuid.uuid4()), "title": title, "status": "Done" if t.get("done") else "Backlog",
                                                   "priority": "secondary", "companyScope": "personal", "projectId": pid})
        return res
    if op in ("day", "mit_tick"):
        day = _d(body.get("date"))
        if not day:
            raise ValueError("bad date")
        rows = body.get("mits") if op == "day" else [{"id": body.get("id"), "done": body.get("done")}]
        for x in (rows or [])[:20]:
            x = x or {}
            cur = _self_task(str(x.get("id"))) if x.get("id") else None
            if x.get("id") and not cur:
                raise ValueError("that task is no longer in Self (refresh the page)")
            if cur:
                rec = dict(cur)
                if op == "day":
                    tier = x.get("tier")
                    if tier in TIERS:
                        rec["priority"] = tier
                    t2 = _txt(x.get("text"), 200)
                    if t2 and not _managed(cur):
                        rec["title"] = t2
                done = bool(x.get("done"))
                rec["status"] = "Done" if done else (cur.get("status") if _status(cur.get("status")) != "Done" else ("Scheduled" if cur.get("scheduledStart") else "Backlog"))
                if rec != cur:
                    SL.rpc(person, "planning:save-task", rec)
            else:
                text = _txt(x.get("text"), 200)
                if not text:
                    continue
                end = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                SL.rpc(person, "planning:save-task", {"id": str(uuid.uuid4()), "title": text, "priority": x.get("tier") if x.get("tier") in TIERS else "mit",
                                                       "status": "Done" if x.get("done") else "Scheduled", "scheduledStart": day, "scheduledEnd": end,
                                                       "companyScope": "personal", "taskType": "task"})
        return res
    if op == "settings":
        mo, dy = int(body.get("q1_month") or 0), int(body.get("q1_day") or 0)
        if not (1 <= mo <= 12 and 1 <= dy <= 28):
            raise ValueError("Q1 start: month 1-12, day 1-28")
        SL.rpc(person, "settings:set", START_KEY, f"{mo:02d}-{dy:02d}")
        return res
    raise ValueError("unknown change")


SELF_OPS = ("note", "item", "archive", "schedule", "task", "day", "mit_tick", "settings")


def _okr_sync_soon() -> None:
    """Monthly OKRs <-> War Map month goals (core/okr_self_sync.py) right after an edit, in the background."""
    if os.environ.get("WARMAP_STATE_DIR"):   # tests: never touch the real OKRs
        return
    import threading

    def run():
        try:
            import okr_self_sync as OS
            OS.sync()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True).start()
_TODAY: dict = {}


# ------------------------------------------------------------------------------------------------ daily MITs (R-DAILY-MITS)
# daily-mits-1108 (PC Claude 2026-11-08; Vincent "why is today mit not planned itself? did the COS miss it and Rosie miss it?"): the
# planner bots' MITs (the COS for Vincent, Rosie for Elle; the logic is core/daily_mits.py) go into the person's own Self
# priorities through here, so the Daily Planner top 3, Today's MITs, the War Map, Self's HUD and Self calendar stay ONE list.
# Vincent's list is written as the owner, Elle's as Elle (core/self_link.py member_ok: her own task save / archive only).
def _as_member(person: str) -> bool:
    if person not in ("Vincent", "Elle"):
        raise PermissionError("MITs are kept for Vincent and Elle only")
    return person != EDITOR


def _person_tasks(person: str) -> list[dict]:
    con = SL.connect(person)
    try:
        return SL.records(con, ("db_tasks",))["db_tasks"]
    finally:
        con.close()


def day_mit_tasks(person: str, day: str) -> list[dict]:
    """The person's MIT-tier Self tasks on that day (open or done; not archived / cancelled), as Self keeps them (for a re-save)."""
    return [{k: v for k, v in t.items() if k not in SELF_META} for t in _person_tasks(person)
            if t.get("priority") == "mit" and _status(t.get("status")) not in GONE and _task_day(t) == day]


def _mits_changed(person: str) -> None:
    _TODAY.pop(person, None)
    _SNAP["key"] = None
    _MEMO["data"] = None


def bot_mit_save(person: str, day: str, text: str, by: str, why: str, slot: int, cur: dict | None = None) -> str:
    """One MIT from the person's planner bot: cur (the bot's own unedited MIT) takes the new text in place, else a new all-day MIT
    on that day (as the War Map's own MITs). Returns the Self task id."""
    member = _as_member(person)
    text = _txt(text, 200)
    if not text or not _d(day):
        raise ValueError("a MIT needs a text and a date")
    meta = {"holefmMitBy": by, "holefmMitText": text, "holefmMitWhy": _txt(why, 300), "holefmMitSlot": int(slot)}
    if cur:
        SL.rpc(person, "planning:save-task", {**cur, "title": text, "priority": "mit", **meta}, member_ok=member, timeout=60)
        tid = str(cur["id"])
    else:
        tid = str(uuid.uuid4())
        end = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        SL.rpc(person, "planning:save-task", {"id": tid, "title": text, "priority": "mit", "status": "Scheduled", "scheduledStart": day,
                                              "scheduledEnd": end, "companyScope": "personal", "taskType": "task", **meta}, member_ok=member, timeout=60)
    _mits_changed(person)
    return tid


def own_tick(person: str, body: dict) -> dict:
    """The person ticks one of their own Self priorities (Elle from the Daily Planner; Vincent's ticks go through _self_op)."""
    member = _as_member(person)
    tid = str(body.get("id") or "")
    cur = next(({k: v for k, v in t.items() if k not in SELF_META} for t in _person_tasks(person) if str(t.get("id")) == tid), None)
    if not cur:
        raise ValueError("that task is no longer in Self (refresh the page)")
    done = bool(body.get("done"))
    st = "Done" if done else (cur.get("status") if _status(cur.get("status")) != "Done" else ("Scheduled" if cur.get("scheduledStart") else "Backlog"))
    if st != cur.get("status"):
        SL.rpc(person, "planning:save-task", {**cur, "status": st}, member_ok=member)
    _mits_changed(person)
    return {}


def _mit_meta(t: dict) -> dict:
    """Who set a MIT (R-DAILY-MITS): by "COS" / "Rosie" while the bot's text is unchanged; edited = the person's own now."""
    if not t.get("holefmMitBy"):
        return {}
    try:
        slot = int(t.get("holefmMitSlot") or 0) or None
    except (TypeError, ValueError):
        slot = None
    if _txt(t.get("title"), 200) != _txt(t.get("holefmMitText"), 200):
        return {"slot": slot, "edited": True}
    return {"by": t.get("holefmMitBy"), "why": _txt(t.get("holefmMitWhy"), 300), "slot": slot}


def today_list(person: str | None, viewer: str | None) -> dict:
    """The person's own Self priorities for today: the SAME list, in the SAME order, as Self's Focus HUD (Ctrl+Alt+T)
    "Today's priorities" (mrclean-1108, Vincent 2026-11-08: "these are not in sync", "lets sync it so the top 3 are the MITS and the
    rest of the secondary still showup so we can check it off, i will be using the Self OS hud ctrl alt t as well").
    Built like the HUD (Self src/renderer/src/pages/FocusHudPage.tsx, priorityTasks):
      - Google Calendar events of the day with a priority colour (Tomato / Flamingo = MIT, Tangerine = Secondary, Banana = Delegate),
        from the calendar copy the person's computer publishes to Self (app_settings desktop_calendar_public_cache_v1). An event
        linked to a Self task is that task (its tick); an event with no Self task is shown read-only (cal: true; tick it in the HUD);
      - every other Self task scheduled (or due) that day, not cancelled / archived: its priority, else Secondary (as the HUD);
      - order: tier, then Self's own day order (companyOrderByGroup["day:<date>"], what the HUD sorts by and what a drag in the HUD
        writes; hole.fm writes it for the COS / Rosie MIT slots, see hud_order_sync), then the start time.
    The HUD's own local extras (items hidden on that computer, a drag of a calendar-only event) live only on that computer."""
    person = person if person in ("Vincent", "Elle") else EDITOR
    day = _today().isoformat()
    key = (SL.stamp(person), day)
    if (_TODAY.get(person) or {}).get("key") != key:
        con = SL.connect(person)
        try:
            tasks = SL.records(con, ("db_tasks",))["db_tasks"]
            cal = SL.setting(con, HUD_CAL_KEY)
        finally:
            con.close()
        items, cal_at = _hud_items(tasks, cal, day)
        _TODAY[person] = {"key": key, "data": {"date": day, "items": items, "group": f"day:{day}", "calendar_synced": cal_at,
                                               "source": f"{person}'s Self priorities (MIT / Secondary / Delegate), the Self HUD's list",
                                               "owner_bot": "the COS" if person == "Vincent" else "Rosie"}}
    # daily-mits-1108: each person ticks their own list (Elle as Elle, core/self_link.py member_ok)
    return {**_TODAY[person]["data"], "person": person, "can_tick": viewer == person and person in ("Vincent", "Elle")}


HUD_CAL_KEY = "desktop_calendar_public_cache_v1"
HUD_COLORS = {"11": "mit", "4": "mit", "6": "secondary", "5": "delegate"}   # FocusHudPage calendarTaskPriority (Google colorId)
_DONE_RX = re.compile(r"\s+\(done\)\s*$", re.I)
_BIG = float("inf")


def _js_epoch(v) -> float:
    """Date.parse as the HUD runs it: a bare date is UTC midnight, an ISO time is its instant."""
    s = str(v or "")
    try:
        if "T" in s:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
        return datetime.fromisoformat(s[:10]).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return _BIG


def _rank(t: dict | None, day: str):
    o = (t or {}).get("companyOrderByGroup")
    try:
        v = float((o or {}).get(f"day:{day}")) if isinstance(o, dict) else None
    except (TypeError, ValueError):
        v = None
    return v if v is not None and v > 0 else None


def _enc(s: str) -> str:
    from urllib.parse import quote
    return quote(str(s), safe="-_.!~*'()")   # encodeURIComponent


def _ev_links(e: dict, t: dict) -> bool:
    """FocusHudPage taskForCalendar / matchesCalendarEventLink (no Company work blocks for these two people)."""
    cid, eid = t.get("calendarId"), t.get("calendarEventId")
    if cid and eid and e.get("calendarId") == cid and (e.get("remoteId") == eid or e.get("id") == eid or e.get("id") == f"{_enc(cid)}:{eid}"):
        return True
    return bool(t.get("calendarEventKey")) and t.get("calendarEventKey") == e.get("id")


def _hm_range(s: str, e: str) -> str:
    try:
        a = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(ICT)
        b = datetime.fromisoformat(e.replace("Z", "+00:00")).astimezone(ICT)
        return f"{a:%H:%M}–{b:%H:%M}"
    except ValueError:
        return ""


def _hud_items(tasks: list[dict], cal_raw, day: str) -> tuple[list[dict], str | None]:
    try:
        st = json.loads(cal_raw) if isinstance(cal_raw, str) else (cal_raw if isinstance(cal_raw, dict) else {})
    except ValueError:
        st = {}
    st = st if isinstance(st, dict) else {}
    d0 = datetime.fromisoformat(day).replace(tzinfo=ICT)
    d1 = d0 + timedelta(days=1)
    live = [t for t in tasks if _status(t.get("status")) not in GONE]
    out, seen = [], set()
    for e in (st.get("priorities") if isinstance(st.get("priorities"), list) else st.get("agenda")) or []:
        if not isinstance(e, dict):
            continue
        tier = HUD_COLORS.get(str(e.get("colorId") or ""))
        s, en = str(e.get("start") or ""), str(e.get("end") or "")
        if not tier or not s:
            continue
        try:
            if "T" in s:
                a = datetime.fromisoformat(s.replace("Z", "+00:00"))
                b = datetime.fromisoformat((en or s).replace("Z", "+00:00"))
                if not (a < d1 and b > d0):
                    continue
            elif not (s[:10] <= day < (en[:10] if en else s[:10]) or s[:10] == day):
                continue
        except ValueError:
            continue
        t = next((x for x in live if _ev_links(e, x)), None)
        title = _DONE_RX.sub("", str(e.get("title") or "")).strip()
        done = bool(_DONE_RX.search(str(e.get("title") or ""))) or (t is not None and _status(t.get("status")) == "Done")
        it = {"id": t["id"] if t else "cal:" + str(e.get("id")), "text": _txt(title, 200), "tier": tier, "done": done,
              "time": _hm_range(s, en) if "T" in s else "All day", "start": s, "end": en, "rank": _rank(t, day),
              "source": "calendar" if not t else "self", "cal": not t, "cal_linked": bool(t), "_e": _js_epoch(s)}
        if t:
            seen.add(t["id"])
            it.update(_task_extra(t))
        out.append(it)
    for t in live:
        if t["id"] in seen:
            continue
        sd, due = _task_day(t), _d(t.get("deadline")) == day
        if sd != day and not due:
            continue
        tier = str(t.get("priority") or "").lower()
        tier = tier if tier in TIERS else "secondary"
        s = str(t.get("scheduledStart") or "") if sd == day else day
        out.append({"id": t["id"], "text": _txt(t.get("title"), 200), "tier": tier, "done": _status(t.get("status")) == "Done",
                    "time": "Due today" if sd != day else _task_time(t), "start": s, "end": str(t.get("scheduledEnd") or ""),
                    "rank": _rank(t, day), "source": "self", "cal": False, "due": sd != day, "_e": _js_epoch(s), **_task_extra(t)})
    for i, it in enumerate(out):
        it["_i"] = i
    out.sort(key=lambda m: (TIERS.index(m["tier"]), m["rank"] if m["rank"] is not None else _BIG, m["_e"], m["_i"]))
    for it in out:
        it.pop("_e", None)
        it.pop("_i", None)
    return out, st.get("lastSyncedAt")


def _task_extra(t: dict) -> dict:
    ref = str(t.get("holefmRef") or "")
    return {**_mit_meta(t), **({"plan_card": ref[5:]} if ref.startswith("plan:") else {}), **({"managed": True} if _managed(t) else {})}


# ---- R-HUD-ORDER (mrclean-1108): the day's order in Self's own field, so the HUD and the Daily Planner match ----------------------
HUD_ORDER_FILE = STATE / "hud_order.json"
_TPFX = re.compile(r"^\s*(\d{1,2}):(\d{2})")


def _sort_time(t: dict) -> str:
    v = str(t.get("scheduledStart") or "")
    if "T" in v:
        return _task_time(t)
    m = _TPFX.match(str(t.get("title") or ""))   # the day plan's blocks carry their time in the title ("09:15-09:45 · ...")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else "00:00"


def hud_order_sync(person: str, day: str | None = None, dry: bool = False) -> dict:
    """Write the day's order into Self's own day order (companyOrderByGroup["day:<date>"], planning:reorder: what the Self HUD sorts
    by first and what a drag in the HUD writes): MIT 1-3 by the COS's / Rosie's slot (1 = the bottleneck), then the person's other
    MITs, then Secondary and Delegate by their time. Never overrides an order the person made: once the ranked order differs from
    the one hole.fm last wrote (a drag in the HUD), that day is left alone. New tasks later that day are appended by time."""
    day = _d(day) or _today().isoformat()
    member = _as_member(person)
    tasks = [t for t in _person_tasks(person) if _status(t.get("status")) not in GONE
             and (_task_day(t) == day or _d(t.get("deadline")) == day)]
    if not tasks:
        return {"person": person, "day": day, "result": "no tasks that day"}
    led = _rd_json(HUD_ORDER_FILE, {})
    prev = (((led.get("days") or {}).get(day) or {}).get(person) or {}).get("ids")
    ranked = [t["id"] for t in sorted((t for t in tasks if _rank(t, day) is not None), key=lambda t: _rank(t, day))]
    pset, rset = set(prev or []), set(ranked)
    if ranked and (not prev or [i for i in ranked if i in pset] != [i for i in prev if i in rset]):
        return {"person": person, "day": day, "result": f"kept: {person} set this day's order in Self (the HUD)"}

    def tier(t):
        p = str(t.get("priority") or "").lower()
        return TIERS.index(p) if p in TIERS else 1
    want = sorted(tasks, key=lambda t: (tier(t), (_mit_meta(t).get("slot") or 9) if tier(t) == 0 else 0, _sort_time(t),
                                        _txt(t.get("title"), 200)))
    ids = [t["id"] for t in want]
    if ids == ranked and len(ranked) == len(tasks):
        return {"person": person, "day": day, "result": "same", "ids": ids}
    if dry:
        return {"person": person, "day": day, "result": "would write", "ids": ids, "titles": [_txt(t.get("title"), 60) for t in want]}
    SL.rpc(person, "planning:reorder", "db_tasks", f"day:{day}", ids, member_ok=member, timeout=60)
    led = _rd_json(HUD_ORDER_FILE, {})
    days = led.setdefault("days", {})
    days.setdefault(day, {})[person] = {"ids": ids, "at": _iso()}
    led["days"] = dict(sorted(days.items())[-14:])
    led.update(v=1, rule="R-HUD-ORDER", note="The order hole.fm last wrote into Self per day and person (core/war_map_v2.py hud_order_sync).")
    _wr_json(HUD_ORDER_FILE, led)
    _mits_changed(person)
    return {"person": person, "day": day, "result": "written", "ids": ids}


def _rd_json(p: Path, default):
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, type(default)) else default
    except (OSError, ValueError):
        return default


def _wr_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix="." + p.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _bet_goal(b: dict) -> dict:
    """The bet as an output goal in Self's War Map (Vincent: a bet's objective must show in both places)."""
    end = bet_state(b, _today())["end"]
    status = "Done" if b.get("result") == "kept" else "Active"
    return {"id": str(uuid.uuid5(NS, "bet:" + b["id"])), "title": f"Bet: {b['name']}", "status": status, "companyScope": "personal",
            "startDate": b["start"], "deadline": end, "endDate": end, "planningPeriodKind": "custom", "planningPeriodCustomized": False,
            "target": 1, "holefmBetId": b["id"], "holefmSource": "hole.fm bet", "holefmArea": "business",
            "completionCriteria": f"Kept at the kill check ({end}): the kill line was not hit"[:300],
            "notes": f"Kill if: {b['kill_if']}. Budget cap ${b.get('budget_usd') or 0:,.0f}. Time box {b.get('weeks') or 4} weeks. Runs it: {b.get('owner') or 'Vincent'}."}


def _mirror_bets(d: dict) -> list[str]:
    """Push every bet's goal to Self that is not there in its current form (retried on each save until it lands)."""
    errs = []
    for b in d.get("bets") or []:
        g = _bet_goal(b)
        sig = json.dumps(g, sort_keys=True)
        if b.get("self_sig") == sig:
            continue
        try:
            if b.get("result") == "killed":
                if _self_rec("db_goals", g["id"]):
                    SL.rpc(EDITOR, "workspace:archive-record", "db_goals", g["id"])
            else:
                SL.rpc(EDITOR, "workspace:save-record", "db_goals", {**(_self_rec("db_goals", g["id"]) or {}), **g})
            b["self_sig"], b["self_goal_id"] = sig, g["id"]
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{b['name']}: {exc}")
    return errs


def migrate_to_self(dry: bool = False) -> dict:
    """Move what only hole.fm's War Map held (the $200K path goals and the paper War Map 2025) into Vincent's Self, then drop the
    old copy from war_map_v2.json (kept in war_map_v2.pre-self.json). Idempotent (deterministic ids)."""
    d = load()
    if d.get("source") and not dry:
        return {"ok": True, "already": d["source"]}
    have = {r.get("id") for r in self_snapshot()["recs"].get("db_goals", []) + self_snapshot()["recs"].get("db_input_goals", [])}
    try:   # archived ones count too: never bring back what Vincent archived in Self
        con = SL.connect(EDITOR)
        have |= {i for (i,) in con.execute("select json_extract(data_json,'$.id') from workspace_records where json_extract(data_json,'$.databaseId') in ('db_goals','db_input_goals')")}
        con.close()
    except Exception:  # noqa: BLE001
        pass
    plan = []
    goals_src = d.get("goals") or (_rgoal_seed() + _paper_seed())
    inputs_src = d.get("inputs") or _paper_inputs()
    for kind, lst in (("goal", goals_src), ("input", inputs_src)):
        for it in lst:
            if not str(it.get("id", "")).startswith(("rgoal:", "paper2025:")):
                continue
            sid = str(uuid.uuid5(NS, it["id"]))
            paper = it["id"].startswith("paper2025:")
            if kind == "input":
                q = it["id"].split(":")[1]
                it = {**it, "goal_ids": [str(uuid.uuid5(NS, f"paper2025:{q}:o0"))]}
            item = {**it, "id": sid, "status": "Backlog" if paper else it.get("status", "Active"),
                    "kind": "custom" if it.get("kind") == "month" else it.get("kind"),
                    "notes": (it.get("notes") or "") + (" From the paper War Map 2025 (PDF)." if paper else " Signed R-GOAL path (rules of record).")}
            rec = _to_self(kind, item, None)
            rec["holefmSource"] = "paper War Map 2025" if paper else "R-GOAL"
            if kind == "goal" and it.get("kind") == "quarter":   # quarter goals keep their own dates; Self places them by date
                rec.update(planningPeriodCustomized=True)
            plan.append((DBID[kind], rec, sid in have))
    if dry:
        return {"dry": True, "create": [r["title"] for _, r, h in plan if not h], "already": [r["title"] for _, r, h in plan if h]}
    made = 0
    for dbid, rec, exists in plan:
        if not exists:
            SL.rpc(EDITOR, "workspace:save-record", dbid, rec)
            made += 1
    with _Lock():
        d = load()
        old = {k: d.get(k) for k in ("goals", "inputs", "projects", "notes", "days", "mit_history", "series", "settings", "imports")}
        if any(old.get(k) for k in ("goals", "inputs", "projects")):
            _save(STATE / "war_map_v2.pre-self.json", {"saved_at": _iso(), "why": "copy before the War Map moved to Self (one store)", **old})
        for k in ("goals", "inputs", "projects", "notes", "mit_history", "series", "imports"):
            d.pop(k, None)
        d["day_notes"] = {k: {"note": v.get("note")} for k, v in (d.pop("days", None) or {}).items() if (v or {}).get("note")} | (d.get("day_notes") or {})
        d.pop("settings", None)
        d["source"] = {"war_map": "Self (Vincent's workspace)", "since": _iso(), "moved_to_self": made}
        _save(FILE, d)
    _MEMO["data"] = None
    return {"ok": True, "created_in_self": made, "planned": len(plan)}


# ------------------------------------------------------------------------------------------------ view
_MEMO = {"at": 0.0, "data": None, "key": None}
_WATCH = ("war_map_v2.json", "day_sop_ticks.json", "day_sop.json", "day_checkins.json", "goals_month_history.json", "goals_cache.json", "goals.json")


def _key() -> tuple:
    out = [_today().isoformat(), SL.stamp(EDITOR)]
    for n in _WATCH:
        try:
            out.append(os.stat(STATE / n).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def view(person: str | None = None) -> dict:
    """Rebuilt only when one of its files changed (or after 5 min), so a busy dashboard does not wait on it."""
    k = _key()
    if _MEMO["data"] is None or _MEMO["key"] != k or time.time() - _MEMO["at"] > 300:
        _MEMO["data"], _MEMO["at"], _MEMO["key"] = _build(), time.time(), k
    return {**_MEMO["data"], "person": person, "can_edit": person == EDITOR, "can_idea": person in ("Vincent", "Elle")}


def _build() -> dict:
    today = _today()
    d = load()
    pl = planner(today)
    try:
        st = self_state(today)
    except Exception as exc:  # noqa: BLE001
        st = {"goals": [], "inputs": [], "projects": [], "notes": {}, "days": {}, "mit_history": [], "series": {},
              "settings": _settings_from(None), "self": {"ok": False, "error": f"Self could not be read ({type(exc).__name__})"}}
    s = _series(st, pl)
    net_hist = _load(STATE / "goals_month_history.json", {}) or {}
    projects = []
    for p in st["projects"]:
        if p.get("status") == "Archived":
            continue
        projects.append({**p, "progress": _project_progress(p)})
    pmap = {p["id"]: p for p in projects}
    goals = [{**g, "progress": _progress(g, s, net_hist, today)} for g in st["goals"] if not g.get("bet_id")]
    try:
        import goals as GO
        kr_rows = {k["id"]: k for k in (GO.cached_view() or {}).get("key_results") or []}
    except Exception:  # noqa: BLE001
        kr_rows = {}
    inputs = []
    for g in st["inputs"]:
        if g.get("status") == "Archived":
            continue
        pr = _progress(g, s, net_hist, today)
        kr = kr_rows.get((g.get("okr") or {}).get("kr")) if g.get("okr") else None
        if g.get("okr") and (g["okr"] or {}).get("kr") and not kr:   # an OKR key result whose count is not loaded (yet / not this month)
            this_m = (g["okr"] or {}).get("month") == today.strftime("%Y-%m")
            pr = {"key": "okr", "label": "Key result", "unit": "$" if (g["okr"] or {}).get("metric") == "net" else "", "target": (g["okr"] or {}).get("target"),
                  "current": None, "pct": None, "window": "this_month", "dir": "up",
                  "state": "waiting" if this_m else "not_started", "note": "hole.fm counts it on the Goals page" if this_m else f"Counts from {g.get('start') or ''}"}
        if kr:   # an OKR key result: hole.fm's own count for this month
            tgt, cur = kr.get("month_target"), kr.get("month_actual")
            pr = {"key": "okr", "label": kr.get("label") or "Key result", "unit": "$" if kr.get("metric") == "net" else "", "target": tgt,
                  "current": cur, "pct": max(0.0, min(100.0, float(cur) / float(tgt) * 100)) if cur is not None and tgt else None,
                  "window": "this_month", "dir": "up", "note": {"on_pace": "On pace", "behind": "Behind", "done": "Hit"}.get(kr.get("status"), str(kr.get("status") or "")) + " · counted by hole.fm (Goals page)"}
        tg = [p for p in (_progress({**g, "metric": t}, s, net_hist, today) for t in (g.get("targets") or [])) if p]
        linked = [pmap[i]["progress"]["pct"] for i in (g.get("project_ids") or []) if i in pmap]
        if g.get("status") == "Done":
            pct = 100.0
        elif tg and not pr:   # Self OS sum_completion: every target counts the same
            pct = sum(float(p.get("pct") or 0) for p in tg) / len(tg)
        elif pr and pr.get("pct") is not None:
            pct = pr["pct"]
        elif linked:
            pct = sum(linked) / len(linked)
        else:
            pct = float(g.get("manual_pct") or 0)
        inputs.append({**g, "progress": pr, "target_progress": tg, "pct": round(pct, 1)})
    for p in projects:   # Self OS: a project's input goals = its parent line
        p["inputs"] = [{"id": i["id"], "title": i["title"]} for i in inputs if i["id"] in (p.get("input_ids") or [])]
    days = {k: {"mits": list(v.get("mits") or [])} for k, v in st["days"].items()}
    for k, v in (d.get("day_notes") or {}).items():
        if (v or {}).get("note"):
            days.setdefault(k, {"mits": []})["note"] = v["note"]
    history = sorted(st["mit_history"], key=lambda h: h["date"], reverse=True)
    for h in history:
        h["total"] = len(h.get("tasks") or [])
        h["done"] = sum(1 for x in h.get("tasks") or [] if x.get("done"))
    try:
        _write_bets_file(d, today)
    except OSError:
        pass
    return {"date": today.isoformat(), "built_at": _iso(), "settings": st["settings"], "goals": goals, "inputs": inputs, "bets": bets_view(today, d),
            "projects": projects, "notes": st["notes"], "days": days, "mit_history": history, "planner": pl, "self": st["self"],
            "metrics": {k: {"label": v["label"], "unit": v["unit"], "dir": v["dir"]} for k, v in METRICS.items()},
            "editor": EDITOR,
            "how": "The War Map and the priorities list are Vincent's Self data: edits here are saved in Self, edits in Self show "
                   "here within seconds. Day colours come from the Daily Planner (a won day = the minimum day ticked)."}


# ------------------------------------------------------------------------------------------------ write
def _clean_metric(m) -> dict | None:
    if not isinstance(m, dict) or m.get("key") in (None, "", "none"):
        return None
    if m.get("key") not in METRICS:
        raise ValueError("pick a metric from the list")
    out = {"key": m["key"], "target": _num(m.get("target"))}
    if m["key"] == "manual":
        out["current"] = _num(m.get("current"))
        out["unit"] = _txt(m.get("unit"), 16)
    return out


def _clean_item(kind: str, x: dict, old: dict | None) -> dict:
    if not isinstance(x, dict):
        raise ValueError("bad item")
    title = _txt(x.get("title"), 200)
    if not title:
        raise ValueError("give it a title")
    r = dict(old or {})
    r.update(id=str((old or {}).get("id") or x.get("id") or uuid.uuid4()), title=title)
    st = x.get("status") or r.get("status") or "Active"
    if st not in STATUSES:
        raise ValueError("unknown status")
    r["status"] = st
    sc = x.get("scope") or r.get("scope") or "personal"
    r["scope"] = sc if sc in SCOPES else "personal"
    start, end = _d(x.get("start")), _d(x.get("end"))
    if x.get("start") and not start or x.get("end") and not end:
        raise ValueError("dates must be real days (YYYY-MM-DD)")
    if start and end and end < start:
        raise ValueError("the end date is before the start date")
    r["start"], r["end"] = start, end
    r["notes"] = str(x.get("notes") or "")[:2000]
    if kind in ("goal", "input"):
        k = x.get("kind") or r.get("kind") or "custom"
        if k not in KINDS:
            raise ValueError("unknown plan type")
        r["kind"] = k
        r["pyear"] = int(x["pyear"]) if str(x.get("pyear") or "").isdigit() else None
        r["pindex"] = int(x["pindex"]) if str(x.get("pindex") if x.get("pindex") is not None else "").lstrip("-").isdigit() else None
        a = x.get("area") or r.get("area") or "business"
        r["area"] = a if a in AREAS else "other"
        r["metric"] = _clean_metric(x.get("metric"))
    if kind == "input":
        r["project_ids"] = [str(i) for i in (x["project_ids"] if isinstance(x.get("project_ids"), list) else r.get("project_ids") or [])][:20]
        if isinstance(x.get("goal_ids"), list):
            r["goal_ids"] = [str(i) for i in x["goal_ids"] if i][:1]
        mp = _num(x.get("manual_pct"))
        r["manual_pct"] = max(0.0, min(100.0, mp)) if mp is not None else None
    if kind == "project":
        r["input_ids"] = [str(i) for i in (x.get("input_ids") if x.get("input_ids") is not None else r.get("input_ids") or [])][:20]
        r.setdefault("tasks", [])
    if kind == "goal":
        r["okr"] = bool(x.get("okr")) or bool(r.get("okr"))
    r.setdefault("src", {"from": "hole.fm", "at": _iso()})
    return r


_LISTS = {"goal": "goals", "input": "inputs", "project": "projects"}


def save(person: str | None, body: dict, _bot: bool = False) -> dict:
    """One write op from the page (or the bot API). PermissionError / ValueError carry a plain reason."""
    if not isinstance(body, dict):
        raise ValueError("bad request")
    op = body.get("op")
    if op == "mit_tick" and not _bot and person == "Elle":   # daily-mits-1108: Elle ticks her own Self priorities (her list only)
        try:
            return {"ok": True, "op": op, **own_tick(person, body)}
        except SL.SelfError as exc:
            raise ValueError(f"Self didn't take it: {exc}") from None
    if not _bot and person != EDITOR and not (op in ANYONE_OPS and person in ("Vincent", "Elle")):
        raise PermissionError("only Vincent edits the War Map (signed in); Elle can add ideas; everyone else can view it")
    if _bot and op not in ("idea_add", "bet_check"):
        raise PermissionError("bots can only drop ideas and check in on bets")
    if op in SELF_OPS:
        if _bot or person != EDITOR:
            raise PermissionError("only Vincent edits the War Map (signed in)")
        try:
            res0 = {"ok": True, "op": op, **_self_op(person, op, body)}
        except SL.SelfError as exc:
            raise ValueError(f"Self didn't take it: {exc}") from None
        if op == "day":   # the day note is the one part of a day that lives in hole.fm
            with _Lock():
                d = load()
                note = str(body.get("note") or "")[:600]
                dn = d.setdefault("day_notes", {})
                if note.strip():
                    dn[_d(body.get("date"))] = {"note": note, "by": person, "at": _iso()}
                else:
                    dn.pop(_d(body.get("date")), None)
                d["log"] = (d.get("log") or [])[-299:] + [{"at": _iso(), "by": person, "op": op, "what": str(body.get("date"))}]
                _save(FILE, d)
        _MEMO["data"] = None
        _SNAP["key"] = None
        if op in ("item", "archive", "schedule"):
            _okr_sync_soon()
        return res0
    with _Lock():
        d = load()
        res: dict = {"ok": True, "op": op}
        if op in BET_OPS:
            res.update(_bets_op(d, person, body, op, _today()))
            if op in ("bet_make", "bet_close") or any(not b.get("self_sig") for b in d.get("bets") or []):
                errs = _mirror_bets(d)
                if errs:
                    res["self_warning"] = f"Saved in hole.fm; Self did not take the bet's goal yet ({errs[0][:120]}). It retries on the next save."
        else:
            raise ValueError("unknown change")
        d["log"] = (d.get("log") or [])[-299:] + [{"at": _iso(), "by": person, "op": op,
                                                   "what": str(body.get("id") or body.get("key") or body.get("date") or (body.get("item") or {}).get("title") or body.get("text") or "")[:120]}]
        _save(FILE, d)
        if op in BET_OPS:
            _write_bets_file(d, _today())
    _MEMO["data"] = None
    return res


# ------------------------------------------------------------------------------------------------ seeds (moved into Self by migrate_to_self)
def _area(title: str, metrics: list[str]) -> str:
    t = title.lower()
    if any(w in t for w in ("kg", "bodyfat", "body fat", "deficit", "workout", "sleep", "jkd", "muay", "gym", "nutrition", "kcal", "fiber")) \
            or any(m in ("calorie_deficit", "workout_done", "body_weight_kg") for m in metrics):
        return "body"
    return "business"


R_GOAL = [("2026-11", 2000), ("2026-12", 7000), ("2027-01", 15000), ("2027-02", 30000), ("2027-03", 55000), ("2027-04", 92000)]


def _month_end(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - timedelta(days=1)).isoformat()


def _rgoal_seed() -> list[dict]:
    src = {"from": "R-GOAL (rules of record, signed Nov 6)"}
    out = [{"id": "rgoal:year", "title": "$200K NET · Nov 2026 – Apr 2027 (signed)", "status": "Active", "scope": "company",
            "kind": "year", "pyear": 2026, "pindex": None, "start": "2026-11-01", "end": "2027-04-30", "area": "business",
            "metric": {"key": "net", "target": 200000.0}, "notes": "Path $2K / $7K / $15K / $30K / $55K / $92K.", "src": src},
           {"id": "rgoal:q1", "title": "$24K NET in Q1 · Nov $2K → Dec $7K → Jan $15K", "status": "Active", "scope": "company",
            "kind": "quarter", "pyear": 2026, "pindex": 1, "start": "2026-11-01", "end": "2027-01-31", "area": "business",
            "metric": {"key": "net", "target": 24000.0}, "notes": "", "src": src},
           {"id": "rgoal:q2", "title": "$177K NET in Q2 · Feb $30K → Mar $55K → Apr $92K", "status": "Active", "scope": "company",
            "kind": "quarter", "pyear": 2026, "pindex": 2, "start": "2027-02-01", "end": "2027-04-30", "area": "business",
            "metric": {"key": "net", "target": 177000.0}, "notes": "", "src": src}]
    for i, (ym, amt) in enumerate(R_GOAL):
        label = date(int(ym[:4]), int(ym[5:7]), 1).strftime("%b %Y")
        out.append({"id": f"rgoal:{ym}", "title": f"${amt:,} NET in {label}", "status": "Active", "scope": "company", "kind": "month",
                    "pyear": 2026, "pindex": i, "start": f"{ym}-01", "end": _month_end(ym), "area": "business",
                    "metric": {"key": "net", "target": float(amt)}, "notes": "", "src": src})
    return out


PAPER_Q = {
    1: (["Winning Product Found & 1,000$ a day", "3 Agency Clients Land & 60 appointments books for them", "60 Appointments Booked",
         "45,000 KCals Deficits - 74 kg"],
        ["5,000$ Spent In Adspend", "7000 DMS + 7000 Cold Contact Reached", "Master Muay Thai Basic Combo & Gym"]),
    2: (["Scale Winning Product & 5,000$ a day", "10 Agency Clients", "120 Appointments Booked", "45,000 Kcals Deficits - 68 kg",
         "Double Outreach Vols -> 14000 DMS + 14000 Looms", "10,000$ In Ad Spend"], []),
}
PAPER_YEAR = 2024   # "2025 Dashboard": Q1 = Nov-Dec-Jan, so the planning year that starts Nov 2024


def _q_bounds(year: int, q: int) -> tuple[str, str]:
    m0 = 11 + (q - 1) * 3
    a = date(year + (m0 - 1) // 12, (m0 - 1) % 12 + 1, 1)
    m3 = m0 + 3
    b = date(year + (m3 - 1) // 12, (m3 - 1) % 12 + 1, 1) - timedelta(days=1)
    return a.isoformat(), b.isoformat()


def _paper_seed() -> list[dict]:
    out = []
    for q, (objs, _) in PAPER_Q.items():
        a, b = _q_bounds(PAPER_YEAR, q)
        for n, t in enumerate(objs):
            out.append({"id": f"paper2025:q{q}:o{n}", "title": t, "status": "Active", "scope": "personal", "kind": "quarter",
                        "pyear": PAPER_YEAR, "pindex": q, "start": a, "end": b, "area": _area(t, []), "metric": None, "notes": "",
                        "src": {"from": "Paper War Map 2025 (PDF)"}})
    return out


def _paper_inputs() -> list[dict]:
    out = []
    for q, (_, ins) in PAPER_Q.items():
        a, b = _q_bounds(PAPER_YEAR, q)
        for n, t in enumerate(ins):
            out.append({"id": f"paper2025:q{q}:i{n}", "title": t, "status": "Active", "scope": "personal", "kind": "quarter",
                        "pyear": PAPER_YEAR, "pindex": q, "start": a, "end": b, "area": _area(t, []), "metric": None, "notes": "",
                        "project_ids": [], "manual_pct": None, "src": {"from": "Paper War Map 2025 (PDF)"}})
    return out


# ------------------------------------------------------------------------------------------------ cli
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "migrate", "mit", "tick"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--date")
    ap.add_argument("--text")
    ap.add_argument("--tier", default="mit")
    ap.add_argument("--id")
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args()
    if a.cmd == "show":
        v = view(EDITOR)
        print(json.dumps({k: (len(v[k]) if isinstance(v[k], (list, dict)) else v[k]) for k in v}, indent=1))
    elif a.cmd == "migrate":
        print(json.dumps(migrate_to_self(a.dry), indent=1, ensure_ascii=False))
    elif a.cmd == "mit":
        day = a.date or _today().isoformat()
        note = ((load().get("day_notes") or {}).get(day) or {}).get("note") or ""
        print(json.dumps(save(EDITOR, {"op": "day", "date": day, "mits": [{"text": a.text, "tier": a.tier, "done": False}], "note": note})))
    elif a.cmd == "tick":
        print(json.dumps(save(EDITOR, {"op": "mit_tick", "date": a.date or _today().isoformat(), "id": a.id, "done": not a.undo})))


if __name__ == "__main__":
    main()
