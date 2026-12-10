"""My day checklists, minimum day and streak (PC Claude 2026-11-07, for Vincent + Elle).

Owner words, Vincent 2026-11-07: 13:05 ICT "We need a workflow page like this to follow and tick off everyday, we can upgrade the
current today card"; 13:15 ICT "we need a productivity system that we can follow reliably ... i dont work out and work at all and
freestyle my work"; 13:30 ICT the workflow is the whole day (wake, workout, meals, the CEO run, blocks, check-in, sleep) and the
check-in carries a day review; 14:30 ICT scope = the daily workflow checklist only (Self OS keeps the War Map + calendar).

A fixed MORNING and EVENING checklist per person: the same ordered steps at the same time every day, one tick each. The page is
the dashboard's My day (#day, dashboard/assets/hole/hf-myday.js); Conquer CEO / COO shows one "Today: N of M done" line linking here (merge-1107: decisions in HoleBot, creators on Sourcing).
  state/day_sop.json        the steps (edit by hand or by the COS / Rosie; nothing here is in code except the first seed):
                            {"started": "YYYY-MM-DD",
                             "win": {"label": "Minimum day", "parts": ["workout", "am", "checkin"], "until": "YYYY-MM-DD"},
                             "Vincent": {"review": [field...], "am": [step...], "pm": [step...]}, "Elle": {...}}
                            step = {id, text, how, link, minutes[, kind][, at]}
                              kind "workout"  counts as the Workout part of a win (Vincent's step 2; Elle has none unless added)
                              kind "wake" / "meal" / "sleep"  personal steps of the whole day (ticks like any step)
                              kind "checkin"  the existing evening check-in: done when it is saved (state/day_checkins.json)
                              at "HH:MM"      the step's time (edit it here); optional wake / workout / meals / sleep keys in the
                                              person's state/day_windows.json line (core/plan_times.py) win over it
                              link            "#hash" (dashboard page), "tab:<page>" (dashboard page with no hash) or https://...
                            review = the check-in's day review fields for that person: workout (y/n), deficit (y/n), weight
                              (kg, optional), improve (one line), distractions (one line)
  state/day_sop_ticks.json  ticks per day per person {day: {person: {step_id: {"done": bool, "at": iso}, "review": {...},
                            "_am": [...], "_wk": [...], "_pm": [...]}}}, plus "wins": {person: {day: bool}} (past days, frozen once
                            a day is over) and "best": {person: n}. The review is saved by POST /api/day/v1/checkin {"review": {...}}
                            (day_planner.checkin -> save_review); "workout: yes / no" there also sets the Workout step.
A win (the minimum day): Workout + every other Morning step + the Evening check-in. Streak = wins in a row up to today (today
counts once it is won; a day not won breaks it). Read: core/day_planner.for_person adds view() as "sop" (GET /api/day/v1).
Tick: POST /api/day/v1/tick {"block": "sop:<step id>", "done": true} (day_planner.tick hands it here; signed-in Vincent / Elle only).
CLI: python -m core.day_sop show [--person Vincent]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
STEPS = STATE / "day_sop.json"
TICKS = STATE / "day_sop_ticks.json"
CHECKINS = STATE / "day_checkins.json"
LOCKF = STATE / ".day_sop.lock"
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
DEFAULT_TIMES = {"Vincent": ("09:00", "18:30"), "Elle": ("10:00", "18:30")}   # same as day_planner.PEOPLE windows / CHECK_AT
PARTS = ("workout", "am", "pm", "checkin")
REVIEW_FIELDS = ("workout", "deficit", "weight", "improve", "distractions")   # the evening day review, per person in day_sop.json
_LOCK = threading.Lock()
HOLEBOT = "https://bot.holeacquisition.com/m/"


def _step(i, text, how, link, minutes, kind=None, at=None):
    s = {"id": i, "text": text, "how": how, "link": link, "minutes": minutes}
    if kind:
        s["kind"] = kind
    if at:
        s["at"] = at
    return s


def _seed(today: date) -> dict:
    """The first steps (Vincent 2026-11-07 13:05 + 13:15 ICT, via the coordinator); after this the file is the source."""
    return {
        "started": today.isoformat(),
        "win": {"label": "Minimum day", "parts": ["workout", "am", "checkin"], "from": today.isoformat(),
                "until": (today + timedelta(days=13)).isoformat(),
                "note": "For 2 weeks a day counts as a win when Workout + the Morning checklist + the Evening check-in are ticked. "
                        "Everything else is bonus."},
        "Vincent": {
            "review": ["workout", "deficit", "weight", "improve", "distractions"],
            "am": [
                _step("am-wake", "Wake up", "Out of bed at the planned time. Water first, phone stays away until the CEO run.", "", 15,
                      "wake", "04:00"),
                _step("am-workout", "Workout", "Train first: gym, run or home. Tick it when you are done.", "", 60, "workout", "04:30"),
                _step("am-meal", "Meal", "Eat the planned meal (on plan for the deficit).", "", 30, "meal", "06:00"),
                _step("am-note", "Read the COS's morning note",
                      "In HoleBot, open the COS chat and read today's note: what changed overnight and what needs you.", HOLEBOT, 2),
                _step("am-agents", "Check the bots",
                      "Conquer ALL, the Agents now strip: is any bot Down, Stuck or Late? Tell the COS in one line.", "#conquer/all", 1),
                _step("am-red", "What's red: top 3",
                      "Read the top 3 red causes and who fixes each one. If one is yours, it is your first block.", "#conquer/ceo", 2),
                _step("am-needs", "Answer every Needs Vincent card",
                      "Answer each one, or leave it and its default runs at its time.", "https://bot.holeacquisition.com/decisions/", 3),
                _step("am-sources", "Source Reels",   # [PC Claude 2026-11-07 trends]: the Sourcing page
                      "Open Sourcing: your creators' newest Reels ranked by outlier score. Watch the top ones and send the good ones "
                      "to the Analyst or a cluster. New creator? Add the @handle there.",
                      "#sourcing", 3),
                _step("am-money", "Money glance",
                      "On the top banner: NET this month vs the pace line. Behind? Say it in tonight's check-in.", "#conquer/ceo", 1),
                _step("am-blocks", "Open today's blocks",
                      "Look at today's blocks on this page and start the first one at its time.", "#day/blocks", 1),
            ],
            "pm": [
                _step("pm-meal", "Meal", "Eat the planned meal (on plan for the deficit).", "", 30, "meal", "17:45"),
                _step("pm-posts", "Reels posted today + bot answers",
                      "Agents now strip: did today's Reels go out? Is every bot answering? Anything off goes to the COS.", "#conquer/all", 2),
                _step("pm-needs", "New Needs Vincent cards",
                      "Answer the cards that came in since the morning, or let their default run.", "https://bot.holeacquisition.com/decisions/", 2),
                _step("pm-times", "Tomorrow's times",
                      "The COS planned tomorrow's blocks. If a time does not fit, tell the COS in one line.", "#conquer/ceo/week", 1),
                _step("pm-checkin", "Check-in: tick today's blocks + one blocker line",
                      "Tick what you did today, write what blocked you and the day review (workout, deficit, weight, what to improve). "
                      "The COS turns it into cards.", "#day/evening", 5, "checkin"),
                _step("pm-sleep", "Sleep", "Phone away, lights out at the planned time.", "", 0, "sleep", "20:00"),
            ],
        },
        "Elle": {
            "review": ["improve", "distractions"],
            "am": [
                _step("am-note", "Read Rosie's morning list",
                      "In HoleBot, open Rosie's chat: today's accounts and what she needs from you.", HOLEBOT, 2),
                _step("am-health", "Account health",
                      "Any account limited, banned or logged out? Tell Rosie at once.", "tab:accounts", 2),
                _step("am-ops", "Ops with Rosie",
                      "Setup items, logins, spares and Facebook: go through them with Rosie and tick them.", "#conquer/coo", 3),
                _step("am-approvals", "Approvals",
                      "Approve or reject every Story, carousel and question. Nothing waits more than 24 h.", "https://bot.holeacquisition.com/decisions/", 3),
                _step("am-qc", "Quality check: 3 posted Reels",
                      "Watch 3 of the newest Reels against Brand Core BC-01. Any drift goes in tonight's drift line.",
                      "#how/systems/2.5", 3),
                _step("am-stories", "Stories",
                      "Post today's approved Stories, then note the link-sticker taps from each Story's insights.", "https://bot.holeacquisition.com/decisions/", 2),
            ],
            "pm": [
                _step("pm-insights", "Story insights + Pixel screenshots (if asked)",
                      "If Rosie or the COS asked, log today's Story insights or send the Pixel screenshots. Nothing asked: tick it.",
                      HOLEBOT, 2),
                _step("pm-times", "Tomorrow's times",
                      "Rosie planned tomorrow's blocks. If a time does not fit, tell Rosie.", "#conquer/coo/week", 1),
                _step("pm-vincent", "Anything for Vincent goes to the COS",
                      "Do not message Vincent directly: one line to the COS, it makes the card.", HOLEBOT, 1),
                _step("pm-checkin", "Check-in: tick today's blocks + one blocker line",
                      "Tick what you did today, write what blocked you and any quality drift. The COS turns it into cards.",
                      "#day/evening", 3, "checkin"),
            ],
        },
    }


# ------------------------------------------------------------------------------------------------ io
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today(now: datetime | None = None) -> date:
    return (now or _now()).astimezone(ICT).date()


def _load(p: Path, default):
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else default
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


class _FileLock:
    def __enter__(self):
        import fcntl
        _LOCK.acquire()
        self.fh = open(LOCKF, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        import fcntl
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()
        _LOCK.release()


def steps() -> dict:
    """The steps file; written once with the seed when missing. A broken person entry falls back to the seed for that person."""
    d = _load(STEPS, None)
    if d is None:
        if STEPS.exists():   # unreadable JSON: never overwrite a hand edit, use the seed until it is fixed
            d = _seed(_today()); d["error"] = "state/day_sop.json is not valid JSON; showing the first steps until it is fixed"
            return d
        d = _seed(_today())
        with _FileLock():
            if not STEPS.exists():
                _save(STEPS, d)
        return d
    seed = None
    for p in PEOPLE:
        e = d.get(p)
        ok = isinstance(e, dict) and all(isinstance(e.get(k), list) for k in ("am", "pm"))
        if ok:
            e["am"] = [s for s in e["am"] if isinstance(s, dict) and s.get("id") and s.get("text")]
            e["pm"] = [s for s in e["pm"] if isinstance(s, dict) and s.get("id") and s.get("text")]
        else:
            seed = seed or _seed(_today())
            d[p] = seed[p]
    if not isinstance(d.get("win"), dict):
        d["win"] = {"label": "Minimum day", "parts": ["workout", "am", "checkin"]}
    d.setdefault("started", _today().isoformat())
    return d


def _times(person: str, day: date) -> dict:
    am, pm = DEFAULT_TIMES.get(person, ("09:00", "18:30"))
    t = {}
    try:
        import plan_times as PT
        t = PT.times(person, day) or {}
    except Exception:  # noqa: BLE001 - the COS's times are optional here
        t = {}
    w = t.get("windows") or []
    if w and isinstance(w[0], (list, tuple)) and w[0]:
        am = str(w[0][0])
    return {"am": am, "pm": str(t.get("checkin") or pm), "windows": [list(x) for x in w if isinstance(x, (list, tuple))],
            "wake": t.get("wake"), "workout": t.get("workout"), "meals": t.get("meals") or [], "sleep": t.get("sleep"),
            "set_by": t.get("set_by"), "personal_set": bool(t.get("wake") or t.get("workout") or t.get("meals") or t.get("sleep"))}


PERSONAL = ("wake", "workout", "meal", "sleep")   # whole-day steps (Vincent 13:30 ICT): timed by the COS (PLAN_TIMES wake= workout= meals= sleep=)


def _planned_at(s: dict, tm: dict, meal_i: int) -> str | None:
    """The COS's time for a personal step (plan_times line), else the step's own "at" in state/day_sop.json."""
    k = s.get("kind")
    if k == "meal":
        meals = tm.get("meals") or []
        return meals[meal_i] if meal_i < len(meals) else s.get("at")
    if k in ("wake", "workout", "sleep"):
        return tm.get(k) or s.get("at")
    return s.get("at")


# ------------------------------------------------------------------------------------------------ wins + streak
def _parts(cfg: dict, person: str) -> list[str]:
    parts = [p for p in (cfg.get("win") or {}).get("parts") or [] if p in PARTS] or ["workout", "am", "checkin"]
    if not any(s.get("kind") == "workout" for s in cfg[person]["am"] + cfg[person]["pm"]):
        parts = [p for p in parts if p != "workout"]   # Elle: no workout step unless Rosie adds one
    return parts


def _ids(cfg: dict, person: str) -> dict:
    am, pm = cfg[person]["am"], cfg[person]["pm"]
    # the workout may sit in either list (Vincent 2026-11-07: "workout are for after all work is odne" = Evening, after the check-in)
    return {"workout": [s["id"] for s in am + pm if s.get("kind") == "workout"],
            "am": [s["id"] for s in am if s.get("kind") not in ("workout", "checkin")],
            "pm": [s["id"] for s in pm if s.get("kind") not in ("workout", "checkin")]}


def _day_state(cfg: dict, person: str, day: str, ticks: dict, checkins: dict, live: bool = False) -> dict:
    t = ((ticks.get("days") or {}).get(day) or {}).get(person) or {}
    ids = _ids(cfg, person)
    # past days: the steps as they were that day (a later edit of the file does not rewrite history); today: the steps now
    frozen = {} if live else {"workout": t.get("_wk"), "am": t.get("_am"), "pm": t.get("_pm")}
    done = lambda i: bool((t.get(i) or {}).get("done"))   # noqa: E731
    out = {}
    for part in ("workout", "am", "pm"):
        lst = frozen.get(part) if isinstance(frozen.get(part), list) else ids[part]
        out[part] = {"done": sum(1 for i in lst if done(i)), "of": len(lst)}
    ck = ((checkins.get(day) or {}).get(person) or {})
    out["checkin"] = {"done": 1 if ck.get("checked_in_at") else 0, "of": 1}
    parts = _parts(cfg, person)
    out["parts"] = parts
    out["won"] = all(out[p]["of"] == 0 or out[p]["done"] >= out[p]["of"] for p in parts)
    return out


def _streaks(cfg: dict, person: str, today: date, ticks: dict, checkins: dict, today_won: bool) -> tuple[int, int, bool]:
    """(streak, best, changed): wins in a row ending today (today only once it is won) or yesterday."""
    try:
        start = date.fromisoformat(cfg.get("started") or today.isoformat())
    except ValueError:
        start = today
    wins = ticks.setdefault("wins", {}).setdefault(person, {})
    changed = False
    d, run, best_run = start, 0, 0
    while d < today:   # past days are frozen in "wins" the first time they are read after the day ended
        k = d.isoformat()
        if k not in wins:
            wins[k] = bool(_day_state(cfg, person, k, ticks, checkins)["won"])
            changed = True
        run = run + 1 if wins[k] else 0
        best_run = max(best_run, run)
        d += timedelta(days=1)
    streak = run + 1 if today_won else run
    best_run = max(best_run, streak)
    best = ticks.setdefault("best", {})
    if best_run > int(best.get(person) or 0):
        best[person] = best_run
        changed = True
    return streak, int(best.get(person) or 0), changed


# ------------------------------------------------------------------------------------------------ read
def view(now: datetime | None = None) -> dict:
    now = now or _now()
    today = _today(now)
    cfg = steps()
    ticks = _load(TICKS, {})
    checkins = _load(CHECKINS, {})
    win = cfg.get("win") or {}
    until = win.get("until")
    out = {"date": today.isoformat(), "started": cfg.get("started"), "error": cfg.get("error"),
           "win": {"label": win.get("label") or "Minimum day", "until": until, "note": win.get("note") or "",
                   "active": not until or today.isoformat() <= str(until)},
           "people": {}, "edit": "state/day_sop.json"}
    yday = (today - timedelta(days=1)).isoformat()
    changed = False
    for p in PEOPLE:
        t = ((ticks.get("days") or {}).get(today.isoformat()) or {}).get(p) or {}
        ck = ((checkins.get(today.isoformat()) or {}).get(p) or {})
        tm = _times(p, today)
        rows, meal_i = {}, 0
        for part in ("am", "pm"):
            lst = []
            for s in cfg[p][part]:
                r = {k: s.get(k) for k in ("id", "text", "how", "link", "minutes", "kind", "at")}
                if s.get("kind") == "checkin":
                    r["done"] = bool(ck.get("checked_in_at"))
                    r["done_at"] = ck.get("checked_in_at")
                else:
                    r["done"] = bool((t.get(s["id"]) or {}).get("done"))
                    r["done_at"] = (t.get(s["id"]) or {}).get("at") if r["done"] else None
                r["personal"] = s.get("kind") in PERSONAL
                r["at"] = _planned_at(s, tm, meal_i)
                if s.get("kind") == "meal":
                    meal_i += 1
                lst.append(r)
            rows[part] = {"at": tm[part], "steps": lst, "done": sum(1 for r in lst if r["done"]), "of": len(lst),
                          "minutes": sum(int(r.get("minutes") or 0) for r in lst if not r["personal"])}
        st = _day_state(cfg, p, today.isoformat(), ticks, checkins, live=True)
        streak, best, ch = _streaks(cfg, p, today, ticks, checkins, st["won"])
        changed = changed or ch
        missed = []
        if cfg.get("started") and yday >= str(cfg["started"]):
            yt = ((ticks.get("days") or {}).get(yday) or {}).get(p) or {}
            yck = ((checkins.get(yday) or {}).get(p) or {})
            for part in ("am", "pm"):
                for s in cfg[p][part]:
                    ok = bool(yck.get("checked_in_at")) if s.get("kind") == "checkin" else bool((yt.get(s["id"]) or {}).get("done"))
                    if not ok:
                        missed.append({"part": part, "id": s["id"], "text": s["text"]})
        fields = [f for f in (cfg[p].get("review") or ["improve", "distractions"]) if f in REVIEW_FIELDS]
        out["people"][p] = {"am": rows["am"], "pm": rows["pm"], "times": tm, "review": t.get("review") or {}, "review_fields": fields,
                            "win": {"parts": [{"key": k, "done": st[k]["done"], "of": st[k]["of"],
                                               "ok": st[k]["of"] == 0 or st[k]["done"] >= st[k]["of"]} for k in st["parts"]],
                                    "won": st["won"]},
                            "streak": streak, "best": best, "missed": missed, "missed_day": yday if missed else None}
    if changed:
        try:
            with _FileLock():
                cur = _load(TICKS, {})
                for k in ("wins", "best"):
                    for p, v in (ticks.get(k) or {}).items():
                        if k == "wins":
                            cur.setdefault("wins", {}).setdefault(p, {}).update(v)
                        else:
                            cur.setdefault("best", {})[p] = max(int(cur.get("best", {}).get(p) or 0), int(v or 0))
                _save(TICKS, cur)
        except OSError:
            pass
    return out


def streaks() -> dict:
    """For the Week page / Monday review: {person: {streak, best, won_today}}."""
    v = view()
    return {p: {"streak": r["streak"], "best": r["best"], "won_today": r["win"]["won"]} for p, r in v["people"].items()}


# ------------------------------------------------------------------------------------------------ write
def tick(person: str | None, step_id: str, done: bool) -> dict:
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    cfg = steps()
    step_id = str(step_id or "").strip()
    s = next((x for part in ("am", "pm") for x in cfg[person][part] if x["id"] == step_id), None)
    if not s:
        raise ValueError("no such step on your checklist")
    if s.get("kind") == "checkin":
        raise ValueError("this step ticks itself when the check-in is saved")
    day = _today().isoformat()
    ids = _ids(cfg, person)
    with _FileLock():
        t = _load(TICKS, {})
        rec = t.setdefault("days", {}).setdefault(day, {}).setdefault(person, {})
        rec[step_id] = {"done": bool(done), "at": _iso(_now())}
        rec["_wk"], rec["_am"], rec["_pm"] = ids["workout"], ids["am"], ids["pm"]
        t["days"] = dict(sorted(t["days"].items())[-400:])
        _save(TICKS, t)
    return {"ok": True, "step": step_id, "done": bool(done)}


def check_review(review) -> dict:
    """The evening check-in's day review (Vincent 13:30 ICT): workout y/n, deficit y/n, weight (optional), up to 3 'how could I
    improve' lines, one distractions line. ValueError with a plain reason."""
    if not isinstance(review, dict):
        raise ValueError("the day review must be an object")
    yn = lambda v: None if v in (None, "") else bool(v) if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "y")  # noqa: E731
    w = review.get("weight")
    if w in (None, ""):
        w = None
    else:
        try:
            w = round(float(str(w).replace(",", ".")), 1)
        except ValueError:
            raise ValueError("weight must be a number (kg)") from None
        if not 30 <= w <= 300:
            raise ValueError("weight must be between 30 and 300 kg")
    imp = review.get("improve") or []
    if isinstance(imp, str):
        imp = [imp]
    imp = [" ".join(str(x).split())[:200] for x in imp if str(x or "").strip()][:3]
    return {"workout": yn(review.get("workout")), "deficit": yn(review.get("deficit")), "weight": w, "improve": imp,
            "distractions": " ".join(str(review.get("distractions") or "").split())[:300]}


def save_review(person: str | None, review) -> dict:
    """Stored with the day's ticks; 'workout: yes/no' also sets the Workout step (one answer, one state)."""
    if person not in PEOPLE:
        raise PermissionError("sign in as Vincent or Elle")
    r = check_review(review)
    cfg = steps()
    ids = _ids(cfg, person)
    day = _today().isoformat()
    with _FileLock():
        t = _load(TICKS, {})
        rec = t.setdefault("days", {}).setdefault(day, {}).setdefault(person, {})
        # health-1108 (Vincent 2026-11-08: workout / deficit / weight moved to the Daily Planner's Health Tracker): a review field the
        # check-in did not send keeps its saved value (Health Tracker, the COS's SOP_TICK line); only a sent workout moves the step
        old = rec.get("review") or {}
        r = {**r, **{k: old[k] for k in REVIEW_FIELDS if k not in review and k in old}}
        rec["review"] = {**r, "at": _iso(_now())}
        if r["workout"] is not None and "workout" in review:
            for i in ids["workout"]:
                if bool((rec.get(i) or {}).get("done")) != r["workout"]:
                    rec[i] = {"done": r["workout"], "at": _iso(_now()), "by": "check-in"}
        rec["_wk"], rec["_am"], rec["_pm"] = ids["workout"], ids["am"], ids["pm"]
        t["days"] = dict(sorted(t["days"].items())[-400:])
        _save(TICKS, t)
    return rec["review"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "streaks"])
    ap.add_argument("--person")
    a = ap.parse_args()
    v = view() if a.cmd == "show" else streaks()
    if a.cmd == "show" and a.person:
        v = v["people"].get(a.person)
    print(json.dumps(v, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
