"""hole.fm Calendar: one read model for the dashboard's Calendar tab (PC Claude 2026-11-07).

Vincent 2026-11-07: "use the Weekday source code to build our own"; "should we make our own War map merge with our own calendar ...
We can see which bots are schedules when and they have their own block"; "i reach out and bought the whole apps, so its mine now".

What it shows (each a toggleable layer in the UI, every block carries a text label, never colour alone):
  people lanes  Vincent / Elle: Daily Planner blocks (state/day_plans.json), work windows + check-in (the COS's / Rosie's PLAN_TIMES,
                core/plan_times.py, else day_planner.PEOPLE), sleep / meals / workout (state/day_sop.json steps, PLAN_TIMES keys win),
                MITs (war_map_v2.view(): Vincent's Self priorities, tier MIT; "[Owner: Elle]" ones on Elle's lane), own events (state/calendar_events.json) and Google Calendar (two-way, below).
  bot lanes     one per bot (state/playbooks/README.md "Who does what"): routine times parsed live from its "The week" table (one home,
                no copy), real wakes (state/wake_items.json), bridge jobs + posts (core/bot_day.actual_events, shared with the Morning
                Report), each stamped done / running / failed / upcoming by bot_day's rule.
  Week board    /api/calendar/v1/week: YOUR RHYTHM · CONTENT per account · MAKE · TESTS · BOTS (Vincent's approved spec, 2026-11-07).
  War Map       month goals + inputs (war_map_v2.view(), Self), open bets (time box + kill check), bet review day, Test read deadlines (test_timeline, refreshed in a
                child process so the dashboard never waits on its ~7 s build), the Monday release window (R-RELEASE).

It never writes plans, cards, wakes, rules or the War Map. Own events live in Google; until a person connects Google they wait in state/calendar_events.json and move there on connect.
Its only writes: the Google key / tokens (secrets/, 0600) and the Test cache (state/calendar_reads.json).

Google Calendar (two-way for Vincent's and Elle's own events; port of Weekday's packages/api calendar router + lib/calendar.ts mapping):
  Vincent pastes his own OAuth web client (client ID + secret) in the Calendar's Google box (or `calendar_board.py google-client`,
  hidden input). The secret is stored in secrets/google_calendar_client.json (0600) and is never sent back, logged or printed.
  Each person connects their own Google account; tokens live in secrets/google_calendar_tokens.json (0600).
  Redirect URI: https://dashboard.holeacquisition.com/api/calendar/v1/google/callback
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import re
import secrets as _secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("CALENDAR_STATE_DIR") or (ROOT / "state"))
SECRETS = Path(os.environ.get("CALENDAR_SECRETS_DIR") or (ROOT / "secrets"))
EVENTS = STATE / "calendar_events.json"   # own events waiting for Google (moved there when the person connects)
EVENTS_LOCK = STATE / ".calendar_events.lock"
AUTH_LOCK = STATE / ".calendar_auth.lock"   # Google tokens + sign-in states (separate from EVENTS_LOCK: no nested flock)
PLAYBOOK = STATE / "playbooks" / "README.md"   # bot list + "The week" table: the one home of bot routine times
READS = STATE / "calendar_reads.json"
OAUTH_STATES = STATE / ".calendar_oauth_states.json"
GCLIENT = SECRETS / "google_calendar_client.json"
GTOKENS = SECRETS / "google_calendar_tokens.json"
ICT = ZoneInfo("Asia/Bangkok")
PEOPLE = ("Vincent", "Elle")
CLIENT_EDITOR = "Vincent"   # only Vincent sets the Google key (he creates the OAuth client himself)
SITE = "https://dashboard.holeacquisition.com"
REDIRECT_URI = SITE + "/api/calendar/v1/google/callback"
SCOPES = "openid email https://www.googleapis.com/auth/calendar.events"
GAPI = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
MAX_DAYS = 62
READS_TTL_S = 900
WORDS = ('Vincent 2026-11-07: "use the Weekday source code to build our own", "We can see which bots are schedules when and they '
         'have their own block"')

# kind -> (colour, label). Colour is never the only signal: every block's title says what it is.
KINDS = {
    "sleep": ("gray", "Sleep"), "meal": ("yellow", "Meal"), "workout": ("emerald", "Workout"), "work": ("blue", "Work"),
    "block": ("blue", "Planned block"), "checkin": ("blue", "Check-in"), "mit": ("violet", "MIT"),
    "event": ("cyan", "Own event"), "google": ("cyan", "Google event"), "meeting": ("blue", "Meeting"),
    "job": ("orange", "Bridge job"), "job_failed": ("red", "Job failed"), "post": ("green", "Post"), "post_failed": ("red", "Post failed"),
    "test": ("violet", "Test"), "postday": ("green", "Reels posted"), "keydate": ("violet", "Key date"),
    "routine": ("orange", "Bot routine"), "batch": ("orange", "Batch"), "slot": ("green", "Post slot"),
    "window": ("orange", "Window"), "wake": ("indigo", "Real wake"), "wake_failed": ("red", "Wake failed"),
    "goal": ("violet", "Month goal"), "bet": ("violet", "Bet"), "review": ("violet", "Review"),
    "release": ("violet", "Release window"), "deadline": ("rose", "Deadline"),
    # [plans-1108] one feed with the timelines: a planner bot's row, a grey system estimate, a v247 Production batch
    "plan": ("yellow", "Planned (planner bot)"), "estimate": ("gray", "System estimate"), "prodbatch": ("orange", "Production batch"),
}

_LOCK = threading.Lock()
_MEMO: dict = {}


class CalendarError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ------------------------------------------------------------------------------------------------ small helpers


_MEET_IDS = ("w-review", "w-pulse", "w-accounts", "m-review")   # tone-1127: the shared slots (week_clock.SHARED)



def _block_done(b: dict, ticks: dict) -> bool:   # caldone-1127: the day planner ticks decide done (crossed out on the calendar)
    return bool(b.get("done")) or ticks.get(b.get("id")) is True

def _tone(b: dict) -> str:
    """tone-1127 (Vincent Nov 27 "i want task to be color coded, MIT task are red"): what kind of block this is, for its colour.
    mit = his 3 (Top 3 focus block) · meet = with people · plan = the weekly review · routine = workflow / check-in · task = the rest."""
    if b.get("shape") == "top3" or b.get("top"):
        return "mit"
    if b.get("shape") in ("meet", "sell") or b.get("id") in _MEET_IDS:
        return "meet"
    if str(b.get("note") or "").startswith("focus:review"):
        return "plan"
    if b.get("shape") == "flow" or b.get("id") in ("flow", "checkin") or str(b.get("id") or "").startswith("sop:"):
        return "routine"
    return "task"

def _mit_norm(t) -> str:   # mitslot-1127
    t = re.sub(r"\s*\((carried|late)[^)]*\)\s*$", "", str(t or "").strip(), flags=re.I)
    return re.sub(r"\s+", " ", t).lower()[:60]


def _mit_has_slot(text, blocks) -> bool:
    """mitslot-1127 (Vincent Nov 27: tasks "fall into all day instead of being schedule to a time"): the MIT already has a timed
    block in that day's plan (same words), so the calendar shows that block and no all-day "MIT:" copy."""
    k = _mit_norm(text)
    return bool(k) and any(_mit_norm(b.get("title")) == k for b in blocks or [] if isinstance(b, dict))

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> date:
    return _now().astimezone(ICT).date()


def _json_file(p: Path, default):
    """mtime-cached JSON read (wake_items.json is ~1 MB): parsed again only when the file changed."""
    try:
        st = p.stat()
    except OSError:
        return default
    k = str(p)
    m = _MEMO.get(k)
    if m and m[0] == (st.st_mtime_ns, st.st_size):
        return m[1]
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    _MEMO[k] = ((st.st_mtime_ns, st.st_size), v)
    return v


def _write_json(p: Path, obj, mode: int = 0o644) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp-{os.getpid()}-{threading.get_ident()}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, p)
    finally:
        if tmp.exists():
            tmp.unlink()


class _FileLock:
    def __init__(self, p: Path):
        self.p = p

    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.p, "a+")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _hm(s) -> int | None:
    try:
        h, m = str(s).strip().split(":")[:2]
        v = int(h) * 60 + int(m)
        return v if 0 <= v <= 24 * 60 else None
    except (ValueError, AttributeError):
        return None


def _at(day: date, hm: str | int) -> datetime:
    mins = hm if isinstance(hm, int) else (_hm(hm) or 0)
    return datetime(day.year, day.month, day.day, tzinfo=ICT) + timedelta(minutes=mins)


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=ICT)


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _ev(eid: str, lane: str, kind: str, title: str, start: datetime | None = None, end: datetime | None = None, *,
        all_day: str | None = None, all_day_end: str | None = None, source: str = "", link: str = "", detail: str = "",
        editable: bool = False, done=None, layer: str | None = None, extra: dict | None = None) -> dict:
    colour, label = KINDS.get(kind, ("gray", kind))
    e = {"id": eid, "lane": lane, "layer": layer or lane, "kind": kind, "kind_label": label, "color": colour, "title": title,
         "source": source, "link": link, "detail": detail, "editable": editable, "done": done}
    if all_day:
        e.update({"allDay": True, "date": all_day, "end_date": all_day_end or all_day})
    else:
        e.update({"allDay": False, "start": start.isoformat(), "end": (end or start + timedelta(minutes=15)).isoformat()})
    if extra:
        e.update(extra)
    return e


# ------------------------------------------------------------------------------------------------ lanes
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
WD3 = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_LANES = ("producer", "publisher", "analyst", "chief", "strategist", "rosie")   # Vincent's spec: always shown; others when active
BOT_ORDER = DAY_LANES + ("growth", "story_maker", "carousel_maker", "image_producer", "coder", "finances")
SHORT = {"chief": "COS"}
# "The week" text -> lane: first match wins; a row naming two bots ("Analyst month close; ... COS monthly OKR") is split on ";"
WHO = (("autopost", "publisher", "slot"), ("production batch", "producer", "batch"), ("release window", "coder", "window"),
       ("carousel", "carousel_maker", "routine"), ("growth", "growth", "routine"), ("strategist", "strategist", "routine"),
       ("analyst", "analyst", "routine"), ("cos", "chief", "routine"), ("producer", "producer", "routine"),
       ("rosie", "rosie", "routine"), ("finances", "finances", "routine"), ("cohort", "", "keydate"))


def _md_table(text: str, heading: str) -> list[list[str]]:
    m = re.search(r"^## " + re.escape(heading) + r".*?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    rows = []
    for line in (m.group(1) if m else "").splitlines():
        if not line.startswith("|") or re.match(r"^\|\s*-", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    return rows[1:]   # drop the header row


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("**", "").replace("`", "")).strip()


def _playbook() -> dict:
    """Bots ("Who does what") and routines ("The week") parsed from state/playbooks/README.md each time it changes."""
    try:
        st = PLAYBOOK.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {"bots": [], "routines": [], "error": "state/playbooks/README.md is missing"}
    m = _MEMO.get("playbook")
    if m and m[0] == key:
        return m[1]
    text = PLAYBOOK.read_text(encoding="utf-8")
    bots = []
    for cells in _md_table(text, "Who does what"):
        if len(cells) < 2:
            continue
        name = _clean(cells[0])
        tick = re.search(r"`([a-z_]+)`", cells[0])
        bid = tick.group(1) if tick else re.sub(r"[^a-z]+", "_", re.sub(r"\(.*?\)", "", name).lower()).strip("_")
        label = _clean(re.sub(r"\(.*?\)", "", cells[0]))
        bots.append({"id": bid, "label": label, "short": SHORT.get(bid, label), "job": _clean(cells[1]),
                     "woken_by": _clean(cells[2]) if len(cells) > 2 else "", "playbook": f"{bid}.md"})
    routines = []
    for n, cells in enumerate(_md_table(text, "The week")):
        if len(cells) < 2:
            continue
        when, what = _clean(cells[0]), _clean(cells[1])
        src = f"playbooks/README.md · The week: {when} | {what}"
        specs = []
        md = re.match(r"^([A-Za-z]{3}) (\d{1,2})$", when)
        if re.match(r"^1st of month", when, re.I):
            specs.append(({"monthday": 1}, []))
        elif md and md.group(1).lower() in MONTHS:
            specs.append(({"monthdate": [MONTHS.index(md.group(1).lower()) + 1, int(md.group(2))]}, []))
        else:
            for part in when.split(" / "):
                days = re.findall(r"\b(Daily|Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b", part)
                times = re.findall(r"(\d{1,2}:\d{2})(?:\s*-\s*(\d{1,2}:\d{2}))?", part)
                if days:
                    specs.append(("daily" if "Daily" in days else [d.lower() for d in days], times))
        for k, piece in enumerate([p.strip() for p in what.split(";") if p.strip()]):
            low = piece.lower()
            hit = next(((b, kind) for key, b, kind in WHO if key in low), None)
            if not hit:
                continue
            bot, kind = hit
            detail = "; ".join(x.strip() for x in re.findall(r"\(([^)]*)\)", piece))
            title = re.sub(r"\s*\([^)]*\)", "", piece)
            title = re.sub(r"\s*→\s*\w+$", "", title)
            title = re.sub(r"^(COS|Strategist|Analyst|Growth|Producer|Rosie|Finances)\s+", "", title).strip(" :")
            title = "Post slot" if kind == "slot" else title[:1].upper() + title[1:]
            for j, (days, times) in enumerate(specs):
                base = {"bot": bot, "kind": kind, "title": title, "detail": detail, "source": src, "days": days}
                if not times:
                    routines.append({**base, "id": f"pb{n}-{k}-{j}"})
                for t, (a, b) in enumerate(times):
                    mins = (_hm(b) - _hm(a)) if b else {"slot": 15, "batch": 60}.get(kind, 30)
                    routines.append({**base, "id": f"pb{n}-{k}-{j}-{t}", "at": a, "minutes": max(10, mins)})
    out = {"bots": bots, "routines": routines, "parsed_at": _iso()}
    _MEMO["playbook"] = (key, out)
    return out


def lanes() -> list[dict]:
    out = [{"id": "p:Vincent", "label": "Vincent", "group": "people", "sub": "CEO", "color": "blue"},
           {"id": "p:Elle", "label": "Elle", "group": "people", "sub": "COO", "color": "rose"},
           {"id": "warmap", "label": "War Map", "group": "warmap", "sub": "Goals, bets, deadlines", "color": "violet"}]
    bots = {b["id"]: b for b in _playbook()["bots"]}
    for bid in [b for b in BOT_ORDER if b in bots] + [b for b in bots if b not in BOT_ORDER]:
        b = bots[bid]
        out.append({"id": "bot:" + bid, "label": b["label"], "short": b["short"], "group": "bots", "sub": b["job"], "color": "orange",
                    "playbook": b["playbook"], "on_call": ("Woken by: " + b["woken_by"]) if b.get("woken_by") else "",
                    "always": bid in DAY_LANES})
    return out


# ------------------------------------------------------------------------------------------------ people
def _plan_times(person: str, day: date) -> dict:
    try:
        import plan_times as PT   # the COS's / Rosie's PLAN_TIMES lines
        return PT.times(person, day) or {}
    except Exception:  # noqa: BLE001 - optional source
        return {}


def _default_windows(person: str) -> list:
    try:
        import day_planner as DP
        return [list(w) for w in DP.PEOPLE.get(person, {}).get("windows") or []]
    except Exception:  # noqa: BLE001
        return {"Vincent": [["09:00", "10:00"], ["14:00", "14:30"]], "Elle": [["10:00", "12:00"]]}.get(person, [])


def _sop_steps(person: str) -> list[dict]:
    try:
        import day_sop as DS
        cfg = DS.steps()
    except Exception:  # noqa: BLE001
        cfg = _json_file(STATE / "day_sop.json", {}) or {}
    p = cfg.get(person) or {}
    return [s for s in (p.get("am") or []) + (p.get("pm") or []) if isinstance(s, dict)]


def _personal_at(steps: list[dict], tm: dict, kind: str) -> tuple[str | None, int]:
    s = next((x for x in steps if x.get("kind") == kind), None)
    at = tm.get(kind) or (s or {}).get("at")
    return (at if _hm(at) is not None else None), int((s or {}).get("minutes") or 0)


def people_events(start: date, end: date, viewer: str | None) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    plans = (_json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}
    try:
        import day_planner as DP
        check_default = DP.CHECK_AT
    except Exception:  # noqa: BLE001
        check_default = "18:30"
    missing = {p: set() for p in PEOPLE}
    for person in PEOPLE:
        lane = "p:" + person
        steps = _sop_steps(person)
        for d in _days(start - timedelta(days=1), end):
            tm = _plan_times(person, d)
            ds = d.isoformat()
            # sleep: lights out (sleep step / PLAN_TIMES sleep=) -> wake (wake step / PLAN_TIMES wake=), split at midnight
            sl, _ = _personal_at(steps, tm, "sleep")
            nxt = d + timedelta(days=1)
            wk, _ = _personal_at(steps, _plan_times(person, nxt), "wake")
            if sl and wk and _hm(sl) >= 12 * 60:
                src = "Daily Planner steps (sleep + wake); the COS can move them with PLAN_TIMES sleep= wake="
                if d >= start:
                    out.append(_ev(f"sleep:{person}:{ds}:pm", lane, "sleep", "Sleep", _at(d, sl), _at(d, 24 * 60 - 1),
                                   source=src, detail=f"Lights out {sl}, wake {wk}", link="#day"))
                if nxt <= end:
                    out.append(_ev(f"sleep:{person}:{nxt.isoformat()}:am", lane, "sleep", "Sleep", _at(nxt, 0), _at(nxt, wk),
                                   source=src, detail=f"Lights out {sl}, wake {wk}", link="#day"))
            if d < start:
                continue
            if not sl:
                missing[person].add("sleep")
            # meals
            meal_steps = [s for s in steps if s.get("kind") == "meal"]
            meals = list(tm.get("meals") or [])
            for i in range(max(len(meals), len(meal_steps))):
                at = meals[i] if i < len(meals) else (meal_steps[i].get("at") if i < len(meal_steps) else None)
                if _hm(at) is None:
                    continue
                mins = int((meal_steps[i] if i < len(meal_steps) else {}).get("minutes") or 30)
                out.append(_ev(f"meal:{person}:{ds}:{i}", lane, "meal", "Meal", _at(d, at), _at(d, _hm(at) + mins),
                               source="Daily Planner step / PLAN_TIMES meals=", link="#day"))
            if not meals and not any(_hm(s.get("at")) is not None for s in meal_steps):
                missing[person].add("meals")
            # workout
            wo, wmins = _personal_at(steps, tm, "workout")
            if wo:
                out.append(_ev(f"workout:{person}:{ds}", lane, "workout", "Workout", _at(d, wo), _at(d, _hm(wo) + (wmins or 60)),
                               source="Daily Planner step / PLAN_TIMES workout=", link="#day"))
            elif any(s.get("kind") == "workout" for s in steps) or person == "Vincent":
                missing[person].add("workout")
            # work: the day's planned blocks when the 06:30 plan exists, else the planned windows
            blocks = (plans.get(ds) or {}).get(person) or []
            spread = False
            if not blocks:   # daycaps-1122: a coming day shows what the planner spread there (drag it like any block)
                try:
                    import day_shape as DS
                    blocks = DS.calendar_blocks(person, ds)
                    spread = bool(blocks)
                except Exception:  # noqa: BLE001
                    blocks = []
            timed = [b for b in blocks if _hm(b.get("start")) is not None and _hm(b.get("end")) is not None]
            if timed:
                for b in timed:
                    kind = "checkin" if b.get("id") == "checkin" else "block"
                    blk_steps = [str(x.get("title") or "") for x in b.get("steps") or [] if x.get("title")]
                    det = "\n".join(x for x in (f"Source: {b.get('source')}" if b.get("source") else "", b.get("done_means") or "",
                                                 ("Steps: " + "; ".join(blk_steps)) if blk_steps else "") if x)
                    out.append(_ev(f"plan:{ds}:{person}:{b.get('id')}", lane, kind, b.get("title") or "Block",
                                   _at(d, b["start"]), _at(d, b["end"]),
                                   done=_block_done(b, (((_json_file(STATE / "day_checkins.json", {}) or {}).get(ds) or {}).get(person) or {}).get("blocks") or {}),   # caldone-1127
                                   extra={"tone": _tone(b)},   # tone-1127
                                   source=("Planned ahead by the day planner (caps + spread); drag it to move it" if spread
                                           else "Daily Planner (06:30 plan, times from the COS / Rosie)"),
                                   detail=det, link="#day"))
                if not any(b.get("id") in ("checkin", "flow") for b in timed):   # the workflow block holds the check-in step
                    ck = tm.get("checkin") or check_default
                    out.append(_ev(f"checkin:{person}:{ds}", lane, "checkin", "Check-in", _at(d, ck), _at(d, _hm(ck) + 10),
                                   source="Daily Planner check-in", link="#day/evening"))
            else:
                wins = [w for w in (tm.get("windows") or _default_windows(person)) if isinstance(w, (list, tuple)) and len(w) == 2]
                by = {"chief": "the COS", "rosie": "Rosie"}.get(tm.get("set_by") or "", "default hours")
                for i, (a, b) in enumerate(wins):
                    if _hm(a) is None or _hm(b) is None:
                        continue
                    out.append(_ev(f"work:{person}:{ds}:{i}", lane, "work", "Work", _at(d, a), _at(d, b),
                                   source=f"Work window set by {by} (PLAN_TIMES)",
                                   detail="The 06:30 Daily Planner fills this window with the day's blocks.", link="#day"))
                ck = tm.get("checkin") or check_default
                out.append(_ev(f"checkin:{person}:{ds}", lane, "checkin", "Check-in", _at(d, ck), _at(d, (_hm(ck) or 0) + 10),
                               source="Daily Planner check-in", link="#day/evening"))
    # MITs: the War Map's day list = Vincent's Self priorities (tier mit); "[Owner: Elle] ..." items go on Elle's lane
    wm = _warmap_view(viewer)
    _mit_plans = (_json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}   # mitslot-1127
    for ds, rec in ((wm or {}).get("days") or {}).items():
        dd = _date(ds)
        if not dd or not (start <= dd <= end):
            continue
        for i, m in enumerate(rec.get("mits") or []):
            if (m.get("tier") or "mit") != "mit":
                continue
            text = str(m.get("text") or "").strip()
            lane = "p:Elle" if text.lower().startswith("[owner: elle]") else "p:Vincent"
            text = text.split("]", 1)[1].strip() if text.lower().startswith("[owner:") and "]" in text else text
            if _mit_has_slot(text, ((_mit_plans.get(ds) or {}).get(lane[2:]) or [])):   # mitslot-1127: it has its own time block
                continue
            when = m.get("time") if m.get("time") and m.get("time") != "All day" else ""
            out.append(_ev(f"mit:{ds}:{m.get('id') or i}", lane, "mit", f"MIT: {text}", all_day=ds, done=bool(m.get("done")),
                           source="War Map · MITs (Self priorities)", link="#warmap/mits", extra={"tone": "mit"},   # tone-1127
                           detail=(f"Self time {when}" if when else "")))
    if wm is None:
        notes.append("The War Map could not be read just now; MITs and goals are missing until it answers.")
    words = {"sleep": "sleep", "meals": "meal", "workout": "workout"}
    for person, miss in missing.items():
        if miss:
            who = "The COS" if person == "Vincent" else "Rosie"
            notes.append(f"{person}: no {', '.join(words[m] for m in sorted(miss))} time planned yet. "
                         f"{who} sets it with a PLAN_TIMES line (wake= workout= meals= sleep=).")
    try:   # sched-1205: scheduled Self project tasks (Day + Time blocks) appear live on Weekday Calendar
        out.extend(_self_scheduled_events(start, end, viewer, out))
    except Exception:  # noqa: BLE001
        pass
    try:   # clock-1121: the person's own moves, wake time and habits (core/week_clock.py), so the Calendar and the War Map clock agree
        import week_clock as WC
        out = WC.patch_events(out, start, end, lambda p, d: _personal_at(_sop_steps(p), _plan_times(p, d), "wake")[0])
    except Exception:  # noqa: BLE001  the calendar never breaks over the clock
        pass
    return out, notes



# [sched-1205] Surface scheduled Self db_tasks (day + time blocks) directly onto Weekday Calendar
_SELF_TASK_CACHE: dict = {}
_SELF_TASKS_HOOK = None   # tests


def _load_self_tasks(person: str) -> tuple[dict[str, str], list[dict]]:
    if _SELF_TASKS_HOOK is not None:
        return _SELF_TASKS_HOOK(person)
    try:
        import self_link as SL
        st = SL.stamp(person)
        if st == (0, 0):
            return {}, []
        dbp = SL.db_path(person)
        sz = tuple((os.stat(f).st_size if os.path.exists(f) else 0) for f in (dbp, str(dbp) + "-wal")) if dbp else (0, 0)
        ck = (st, sz, int(time.time() // 2))
        hit = _SELF_TASK_CACHE.get(person)
        if hit and hit[0] == ck:
            return hit[1], hit[2]
        con = SL.connect(person)
        try:
            recs = SL.records(con, ("db_projects", "db_tasks"))
        finally:
            con.close()
        projs = {str(r.get("id") or ""): str(r.get("title") or "").strip() for r in recs.get("db_projects") or []}
        tasks = list(recs.get("db_tasks") or [])
        _SELF_TASK_CACHE[person] = (ck, projs, tasks)
        return projs, tasks
    except Exception:  # noqa: BLE001
        return {}, []


def _self_scheduled_events(start: date, end: date, viewer: str | None, existing: list[dict]) -> list[dict]:
    """Emit timed (and non-MIT all-day) scheduled Self db_tasks so tasks scheduled in HUD / MCP show live on Weekday."""
    who_list = ("Elle",) if viewer == "Elle" else PEOPLE
    existing_mit_ids = {str(e.get("id") or "").rsplit(":", 1)[-1] for e in existing if str(e.get("id") or "").startswith("mit:")}
    existing_timed_keys = set()
    for e in existing:
        if not e.get("allDay") and e.get("start"):
            existing_timed_keys.add((e.get("lane"), _mit_norm(e.get("title")), str(e.get("start"))[:16]))
    added: list[dict] = []
    upgrade_mit_ids: set[str] = set()
    for person in who_list:
        lane = "p:" + person
        projs, tasks = _load_self_tasks(person)
        for t in tasks:
            tid = str(t.get("id") or "").strip()
            if not tid:
                continue
            # Skip mirrored day_plans and Google-Calendar-imported events (already shown on their own layers)
            if tid.startswith("holefm-plan-") or tid.startswith("calendar") or str(t.get("holefmRef") or "").startswith("plan:"):
                continue
            status = str(t.get("status") or "")
            status_l = status.lower()
            if status_l in ("archived", "cancelled") or t.get("archived") is True:
                continue
            raw_start = str(t.get("scheduledStart") or "").strip()
            if not raw_start:
                continue
            title = str(t.get("title") or "").strip()
            if not title:
                continue
            prio = str(t.get("priority") or "secondary").lower()
            raw_pid = t.get("projectId")
            if isinstance(raw_pid, list):
                raw_pid = raw_pid[0] if raw_pid else ""
            proj_title = projs.get(str(raw_pid or ""), "")
            done = status_l in ("done", "completed")
            tone = "mit" if prio == "mit" else "task"
            src = f"Project · {proj_title}" if proj_title else "Self Task"
            det = f"Project: {proj_title}" if proj_title else "Scheduled task (Self / HUD)"
            if "T" in raw_start:
                dt_s = _dt(raw_start)
                if not dt_s:
                    continue
                dt_s = dt_s.astimezone(ICT)
                ds_day = dt_s.date()
                if not (start <= ds_day <= end):
                    continue
                dt_e = _dt(str(t.get("scheduledEnd") or "").strip())
                if dt_e:
                    dt_e = dt_e.astimezone(ICT)
                if not dt_e or dt_e <= dt_s:
                    dt_e = dt_s + timedelta(minutes=45)
                if (lane, _mit_norm(title), dt_s.isoformat()[:16]) in existing_timed_keys:
                    continue
                label = f"{proj_title}: {title}" if proj_title and proj_title.lower() not in title.lower() else title
                added.append(_ev(
                    f"selftask:{person}:{tid}", lane, "task", label, dt_s, dt_e,
                    done=done, source=src, detail=det, link="#warmap",
                    extra={"tone": tone, "task_id": tid, **({"project": proj_title} if proj_title else {})},
                ))
                upgrade_mit_ids.add(tid)
            else:
                dd = _date(raw_start)
                if not dd or not (start <= dd <= end):
                    continue
                if tid in existing_mit_ids:
                    continue
                if prio == "mit":
                    # All-day MITs are already emitted by _warmap_view above
                    continue
                label = f"{proj_title}: {title}" if proj_title and proj_title.lower() not in title.lower() else title
                added.append(_ev(
                    f"selftask:{person}:{tid}", lane, "task", label, all_day=dd.isoformat(),
                    done=done, source=src, detail=det, link="#warmap",
                    extra={"tone": tone, "task_id": tid, **({"project": proj_title} if proj_title else {})},
                ))
    if upgrade_mit_ids:
        existing[:] = [
            e for e in existing
            if not (str(e.get("id") or "").startswith("mit:") and str(e.get("id") or "").rsplit(":", 1)[-1] in upgrade_mit_ids)
        ]
    return added


def _warmap_view(viewer: str | None) -> dict | None:
    """war_map_v2.view(): the War Map's own read (Self is its store since Nov 7 evening; memoized on Self's db mtime, ~0.2 s cold)."""
    try:
        import war_map_v2 as WM2
        return WM2.view(viewer)
    except Exception:  # noqa: BLE001 - the War Map is optional here
        return None


def _date(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ bots
def _runs_on(r: dict, d: date) -> bool:
    days = r.get("days") or "daily"
    if days == "daily":
        return True
    if isinstance(days, dict) and days.get("monthday"):
        return d.day == int(days["monthday"])
    if isinstance(days, dict) and days.get("monthdate"):
        return [d.month, d.day] == list(days["monthdate"])
    names = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    return isinstance(days, list) and names[d.weekday()] in [str(x).lower()[:3] for x in days]


def bot_events(start: date, end: date) -> list[dict]:
    pb = _playbook()
    bots = {b["id"] for b in pb["bots"]}
    out = []
    for r in pb["routines"]:
        keyd = r["kind"] == "keydate"
        if not keyd and r.get("bot") not in bots:
            continue
        lane = "warmap" if keyd else "bot:" + r["bot"]
        for d in _days(start, end):
            if not _runs_on(r, d):
                continue
            eid = f"rt:{r['id']}:{d.isoformat()}"
            if _hm(r.get("at")) is None:
                out.append(_ev(eid, lane, r["kind"], r["title"], all_day=d.isoformat(), source=r["source"], detail=r["detail"]))
                continue
            a = _at(d, r["at"])
            out.append(_ev(eid, lane, r["kind"], r["title"], a, a + timedelta(minutes=int(r.get("minutes") or 15)),
                           source=r["source"], detail=r["detail"]))
    return out


EVENT_WORDS = {
    "production_batch_released": "Batch released", "reel_job_ready": "Reel job ready", "grok_job_offered": "Bridge job offer",
    "job_waiting": "Job waiting", "autopilot_todo": "Autopilot to-do", "oneoff_task": "One-off task", "read_due": "Read due",
    "source_review_due": "Source review", "post_slot_due": "Post slot check", "post_ready": "Post ready",
    "story_runway_low": "Story runway low", "story_unlabelled": "Story labels", "image_job_waiting": "Image job", "carousel_plan_confirmed": "Carousel plan",
    "growth_funnel_check": "Funnel check", "growth_stage_b": "Funnel start", "coder_fix": "Fix", "account_alert": "Account alert",
    "stuck": "Stuck item", "wake_failed": "Wake failed", "cap_hit": "Cap hit", "ceo_blocker": "CEO blocker",
    "tracker_red": "Tracker red", "test_decide_due": "Decision due", "stage_a_slot_free": "Stage A slot free",
    "strategist_routine": "Routine", "analyst_routine": "Routine", "cos_account_status": "Account-status read",
    "cos_friday_plan": "Friday plan", "funnel_read_due": "Funnel read",
}


def wake_events(start: date, end: date) -> list[dict]:
    d = _json_file(STATE / "wake_items.json", {}) or {}
    wakes = d.get("wakes") or {}
    rows = wakes.values() if isinstance(wakes, dict) else wakes
    lo = datetime(start.year, start.month, start.day, tzinfo=ICT)
    hi = datetime(end.year, end.month, end.day, tzinfo=ICT) + timedelta(days=1)
    bots = {b["id"] for b in _playbook()["bots"]}
    out = []
    for w in rows:
        if not isinstance(w, dict):
            continue
        at = _dt(w.get("sent_at"))
        bot = w.get("bot")
        if not at or not (lo <= at < hi) or bot not in bots:
            continue
        acks = [a for a in w.get("acks") or [] if isinstance(a, dict)]
        last = _dt(acks[-1].get("at")) if acks else None
        fin = max(last or at, at + timedelta(minutes=10))
        if fin - at > timedelta(hours=6):
            fin = at + timedelta(hours=6)
        ok = bool(w.get("ok"))
        state = (acks[-1].get("state") if acks else None) or ("sent" if ok else "not delivered")
        ev = w.get("event") or "wake"
        word = EVENT_WORDS.get(ev, ev.replace("_", " "))
        title = f"Woke: {word}" if ok else f"Wake failed: {word}"
        detail = f"{word} · {len(w.get('item_ids') or [])} item(s) · {state}" + ("" if ok else f" · HTTP {w.get('code')}")
        out.append(_ev(f"wake:{w.get('wake_id')}", "bot:" + bot, "wake" if ok else "wake_failed", title, at, fin,
                       source="Wake log (state/wake_items.json)", detail=detail, link="#control",
                       extra={"wake": True, "result": state}))
    return out


# ------------------------------------------------------------------------------------------------ War Map
def _reads_refresh_bg() -> None:
    """Test read deadlines come from test_timeline.view() (~7 s CPU): built in a child process (no GIL wait for the dashboard)."""
    key = "reads_busy"
    with _LOCK:
        if _MEMO.get(key) and time.time() - _MEMO[key] < 120:
            return
        _MEMO[key] = time.time()

    def run():
        try:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "reads"], cwd=str(ROOT), timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except Exception:  # noqa: BLE001
            pass
        finally:
            _MEMO[key] = 0
    threading.Thread(target=run, daemon=True, name="calendar-reads").start()


def build_reads() -> dict:
    sys.path.insert(0, str(ROOT / "core"))
    import test_timeline as TL
    v = TL.view()
    rows = []
    closed = ("failed", "passed", "decided", "done", "cancelled", "killed")
    for it in v.get("items") or []:
        if not it.get("decide_at") or it.get("status") in closed:
            continue
        rows.append({"test_id": it.get("test_id") or it.get("id"), "title": it.get("title"), "stage": it.get("stage_label"),
                     "status": it.get("status"), "decide_at": it.get("decide_at"), "projected": bool(it.get("projected")),
                     "last_post": it.get("last_post")})
    tests = [{k: it.get(k) for k in ("id", "test_id", "title", "subtitle", "name", "profile_id", "account", "stage", "stage_label", "status",
                                     "projected", "start", "end", "first_post", "last_post", "decide_at", "published", "total", "next",
                                     "segments")} for it in v.get("items") or []]
    out = {"built_at": _iso(), "rows": rows, "tests": tests}
    _write_json(READS, out)
    return out


def warmap_events(start: date, end: date) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    wv = _warmap_view(None) or {}
    for kind_word, rows in (("Month goal", wv.get("goals") or []), ("Month input", wv.get("inputs") or [])):
        for g in rows:
            if g.get("kind") != "month" or g.get("status") not in ("Active", "Scheduled"):
                continue
            a, b = _date(g.get("start")), _date(g.get("end"))
            if not a or not b or b < start or a > end:
                continue
            out.append(_ev(f"wm:goal:{g.get('id')}", "warmap", "goal", f"{kind_word}: {g.get('title')}", all_day=a.isoformat(),
                           all_day_end=b.isoformat(), source="War Map · Month (Self)", link="#warmap/month",
                           detail=f"{a:%b} {a.day} – {b:%b} {b.day} · {g.get('scope') or ''} · {g.get('area') or ''}".strip(" ·")))
    today = _today()
    try:
        import war_map_v2 as WM2
        bets = [b for b in WM2.load().get("bets") or [] if not b.get("result")]
        for b in bets:
            s = WM2.bet_state(b, today)
            a, k = _date(b.get("start")), _date(s.get("kill_check"))
            if a and k and not (k < start or a > end):
                out.append(_ev(f"wm:bet:{b['id']}", "warmap", "bet", f"Bet: {b.get('name')} ({s.get('status_word')})",
                               all_day=a.isoformat(), all_day_end=k.isoformat(), source="War Map · Ideas & bets",
                               link="#warmap/bets", detail=f"Kill if: {b.get('kill_if') or '-'} · budget ${b.get('budget_usd')}"))
            if k and start <= k <= end:
                out.append(_ev(f"wm:kill:{b['id']}", "warmap", "deadline", f"Kill check: {b.get('name')}", all_day=k.isoformat(),
                               source="War Map · Ideas & bets", link="#warmap/bets", detail=f"Kill if: {b.get('kill_if') or '-'}"))
        rv = WM2.review_info(today)
        rd = _date((rv or {}).get("next"))
        if rd and start <= rd <= end:
            out.append(_ev(f"wm:review:{rd}", "warmap", "review", "Bet review (first Monday)", all_day=rd.isoformat(),
                           source="War Map · Ideas & bets", link="#warmap/bets"))
    except Exception:  # noqa: BLE001 - the War Map module is optional here
        pass
    for d in _days(start, end):
        if d.weekday() == 0:
            out.append(_ev(f"wm:release:{d}", "warmap", "release", "Release window 06:00–09:00", all_day=d.isoformat(),
                           source="Rules of record R-RELEASE", link="#how",
                           detail="Rule changes apply only now, and only to Tests starting after."))
    reads = _feed_reads()   # [plans-1108] the one feed (same clocks as the Test timeline); the child-process cache is the fallback
    if reads is None:
        reads = _json_file(READS, None)
        age = None
        if reads:
            age = (_now() - (_dt(reads.get("built_at")) or _now())).total_seconds()
        if reads is None or age is None or age > READS_TTL_S:
            _reads_refresh_bg()
    for r in (reads or {}).get("rows") or []:
        at = _dt(r.get("decide_at"))
        if not at:
            continue
        dd = at.astimezone(ICT).date()
        today = _today()
        if dd < today and start <= today <= end and r.get("status") == "decision_due":
            out.append(_ev(f"wm:read-late:{r.get('test_id')}", "warmap", "deadline", f"Overdue read + decide: {r.get('title')} · {r.get('stage')}",
                           all_day=today.isoformat(), source="Test timeline (48 h after the last Reel)", link="#tests",
                           detail=f"Was due {at.astimezone(ICT):%a %b %d %H:%M} ICT · the Analyst reads, then the decision"))
        if start <= dd <= end:
            word = "Read + decide (projected)" if r.get("projected") else "Read + decide"
            out.append(_ev(f"wm:read:{r.get('test_id')}", "warmap", "deadline", f"{word}: {r.get('title')} · {r.get('stage')}",
                           all_day=dd.isoformat(), source="Test timeline (48 h after the last Reel)", link="#tests",
                           detail=f"Due {at.astimezone(ICT):%a %b %d %H:%M} ICT · Analyst reads, then the decision"))
    if reads is None:
        notes.append("Test read deadlines are loading (built in the background, about 10 s).")
    return out, notes


# ------------------------------------------------------------------------------------------------ own events: Google is their home
# Vincent 2026-11-07 (Weekday port): your own events are editable here and sync to Google. Until a person connects Google they wait
# in state/calendar_events.json; connecting moves every upcoming one into Google (then Google is the only copy).
def _events_db() -> dict:
    d = _json_file(EVENTS, None)
    if not isinstance(d, dict):
        d = {"v": 1, "events": {}}
    d.setdefault("events", {})
    return d


def own_events(start: date, end: date, viewer: str | None) -> list[dict]:
    out = []
    lo = datetime(start.year, start.month, start.day, tzinfo=ICT)
    hi = lo + timedelta(days=(end - start).days + 1)
    for e in _events_db()["events"].values():
        if e.get("deleted"):
            continue
        p = e.get("person")
        if p not in PEOPLE:
            continue
        lane = "p:" + p
        mine = viewer == p
        if e.get("all_day"):
            a, b = _date(e.get("date")), _date(e.get("end_date") or e.get("date"))
            if not a or not b or b < start or a > end:
                continue
            out.append(_ev("l:" + e["id"], lane, "event", e.get("title") or "(no title)", all_day=a.isoformat(),
                           all_day_end=b.isoformat(), editable=mine, source="Calendar (saved on hole.fm)",
                           detail=e.get("notes") or "", extra={"notes": e.get("notes") or "", "person": p}))
            continue
        a, b = _dt(e.get("start")), _dt(e.get("end"))
        if not a or not b or b <= lo or a >= hi:
            continue
        out.append(_ev("l:" + e["id"], lane, "event", e.get("title") or "(no title)", a, b, editable=mine,
                       source="Calendar (saved on hole.fm)", detail=e.get("notes") or "",
                       extra={"notes": e.get("notes") or "", "person": p}))
    return out


def _clean_event(body: dict) -> dict:
    title = str(body.get("title") or "").strip()[:200] or "(no title)"
    notes = str(body.get("notes") or "")[:4000]
    if body.get("all_day"):
        a, b = _date(body.get("date")), _date(body.get("end_date") or body.get("date"))
        if not a or not b or b < a or (b - a).days > 62:
            raise CalendarError("All-day event needs a date (and an end date on or after it, at most 62 days).")
        return {"title": title, "notes": notes, "all_day": True, "date": a.isoformat(), "end_date": b.isoformat()}
    a, b = _dt(body.get("start")), _dt(body.get("end"))
    if not a or not b:
        raise CalendarError("The event needs a start and an end time.")
    if b <= a:
        raise CalendarError("The end must be after the start.")
    if b - a > timedelta(days=14):
        raise CalendarError("An event can be at most 14 days long.")
    return {"title": title, "notes": notes, "all_day": False, "start": a.isoformat(), "end": b.isoformat()}


def event_write(person: str | None, body: dict) -> dict:
    if person not in PEOPLE:
        raise CalendarError("Sign in as Vincent or Elle to change the calendar.", 403)
    op = body.get("op")
    eid = str(body.get("id") or "")
    if op not in ("create", "update", "delete"):
        raise CalendarError("op must be create, update or delete")
    if eid.startswith("g:"):
        return google_write(person, op, eid, body)
    if op == "create" and google_connected(person) and not body.get("local"):
        return google_write(person, op, "", body)
    with _FileLock(EVENTS_LOCK):
        _MEMO.pop(str(EVENTS), None)
        db = _events_db()
        ev = db["events"]
        if op == "create":
            rec = _clean_event(body)
            nid = "e" + _secrets.token_hex(6)
            ev[nid] = {"id": nid, "person": person, **rec, "created_at": _iso(), "updated_at": _iso(), "by": person}
            out = ev[nid]
        else:
            lid = eid[2:] if eid.startswith("l:") else eid
            cur = ev.get(lid)
            if not cur or cur.get("deleted"):
                raise CalendarError("That event is gone.", 404)
            if cur.get("person") != person:
                raise CalendarError("Only its owner can change this event.", 403)
            if op == "delete":
                cur.update({"deleted": True, "updated_at": _iso(), "by": person})
            else:
                rec = _clean_event({**cur, **body})
                for k in ("start", "end", "date", "end_date"):
                    cur.pop(k, None)
                cur.update({**rec, "updated_at": _iso(), "by": person})
            out = cur
        _write_json(EVENTS, db)
        _MEMO.pop(str(EVENTS), None)
    return {"ok": True, "event": {**out, "id": "l:" + out["id"]}}


# ------------------------------------------------------------------------------------------------ Google Calendar
def _client() -> dict | None:
    c = _json_file(GCLIENT, None)
    return c if isinstance(c, dict) and c.get("client_id") and c.get("client_secret") else None


def _tokens() -> dict:
    t = _json_file(GTOKENS, {})
    return t if isinstance(t, dict) else {}


def google_connected(person: str | None) -> bool:
    return bool(person and _client() and (_tokens().get(person) or {}).get("refresh_token"))


def google_status(viewer: str | None) -> dict:
    c = _client()
    toks = _tokens()
    people = {}
    for p in PEOPLE:
        t = toks.get(p) or {}
        people[p] = {"connected": bool(c and t.get("refresh_token")), "email": t.get("email") if t else None,
                     "since": t.get("connected_at"), "error": t.get("error")}
    cid = (c or {}).get("client_id") or ""
    return {"configured": bool(c), "client_hint": (cid.split(".apps.")[0][:16] + "…") if cid else None, "set_at": (c or {}).get("set_at"),
            "redirect_uri": REDIRECT_URI, "can_set_client": viewer == CLIENT_EDITOR, "people": people,
            "origin": SITE}


def set_client(person: str | None, client_id, client_secret) -> dict:
    """Vincent pastes his own OAuth web client. The secret is stored 0600 and never returned, logged or printed."""
    if person != CLIENT_EDITOR:
        raise CalendarError("Only Vincent sets the Google key.", 403)
    cid = str(client_id or "").strip()
    sec = str(client_secret or "").strip()
    if not cid.endswith(".apps.googleusercontent.com") or len(cid) > 200 or " " in cid:
        raise CalendarError("The client ID ends with .apps.googleusercontent.com — copy it from the Google Cloud console.")
    if not (8 <= len(sec) <= 200) or " " in sec:
        raise CalendarError("The client secret looks wrong — copy it again from the Google Cloud console (it starts with GOCSPX-).")
    _write_json(GCLIENT, {"client_id": cid, "client_secret": sec, "set_by": person, "set_at": _iso(),
                          "redirect_uri": REDIRECT_URI}, 0o600)
    _MEMO.pop(str(GCLIENT), None)
    return {"ok": True, "google": google_status(person)}


def _post_form(url: str, data: dict, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except ValueError:
            body = {}
        raise CalendarError(f"Google said: {body.get('error_description') or body.get('error') or exc.code}", 502) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CalendarError(f"Google did not answer ({exc.__class__.__name__}).", 502) from None


def oauth_start(person: str | None) -> str:
    if person not in PEOPLE:
        raise CalendarError("Sign in as Vincent or Elle first.", 403)
    c = _client()
    if not c:
        raise CalendarError("Vincent has not added the Google key yet.", 409)
    nonce = _secrets.token_urlsafe(24)
    with _FileLock(AUTH_LOCK):
        st = _json_file(OAUTH_STATES, {}) or {}
        now = time.time()
        st = {k: v for k, v in st.items() if v.get("exp", 0) > now}
        st[nonce] = {"person": person, "exp": now + 900}
        _write_json(OAUTH_STATES, st, 0o600)
        _MEMO.pop(str(OAUTH_STATES), None)
    q = {"client_id": c["client_id"], "redirect_uri": REDIRECT_URI, "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": nonce}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)


def _jwt_email(id_token: str | None) -> str | None:
    """The id_token came straight from Google's token endpoint over TLS; only its email claim is read."""
    try:
        part = (id_token or "").split(".")[1]
        part += "=" * (-len(part) % 4)
        return json.loads(base64.urlsafe_b64decode(part)).get("email")
    except (IndexError, ValueError):
        return None


def oauth_callback(person: str | None, query: dict) -> str:
    def q(k):
        return (query.get(k) or [""])[0]
    if q("error"):
        return SITE + "/#calendar/google-" + ("cancelled" if q("error") == "access_denied" else "error")
    nonce = q("state")
    with _FileLock(AUTH_LOCK):
        _MEMO.pop(str(OAUTH_STATES), None)
        st = _json_file(OAUTH_STATES, {}) or {}
        rec = st.pop(nonce, None) if nonce else None
        _write_json(OAUTH_STATES, st, 0o600)
        _MEMO.pop(str(OAUTH_STATES), None)
    if not rec or rec.get("exp", 0) < time.time() or rec.get("person") != person or person not in PEOPLE:
        return SITE + "/#calendar/google-error"
    c = _client()
    if not c or not q("code"):
        return SITE + "/#calendar/google-error"
    tok = _post_form("https://oauth2.googleapis.com/token", {
        "code": q("code"), "client_id": c["client_id"], "client_secret": c["client_secret"], "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        return SITE + "/#calendar/google-error"
    with _FileLock(AUTH_LOCK):
        _MEMO.pop(str(GTOKENS), None)
        toks = _tokens()
        toks[person] = {"refresh_token": tok["refresh_token"], "access_token": tok.get("access_token"),
                        "expires_at": time.time() + int(tok.get("expires_in") or 0) - 60, "scope": tok.get("scope"),
                        "email": _jwt_email(tok.get("id_token")), "connected_at": _iso()}
        _write_json(GTOKENS, toks, 0o600)
        _MEMO.pop(str(GTOKENS), None)
    _GCACHE.clear()
    try:
        _push_local_to_google(person)
    except CalendarError:
        pass
    return SITE + "/#calendar/google-connected"


def google_disconnect(person: str | None) -> dict:
    if person not in PEOPLE:
        raise CalendarError("Sign in as Vincent or Elle first.", 403)
    with _FileLock(AUTH_LOCK):
        _MEMO.pop(str(GTOKENS), None)
        toks = _tokens()
        t = toks.pop(person, None)
        _write_json(GTOKENS, toks, 0o600)
        _MEMO.pop(str(GTOKENS), None)
    if t and t.get("refresh_token"):
        try:
            _post_form("https://oauth2.googleapis.com/revoke", {"token": t["refresh_token"]}, timeout=8)
        except CalendarError:
            pass
    _GCACHE.clear()
    return {"ok": True, "google": google_status(person)}


def _access_token(person: str) -> str:
    c = _client()
    t = _tokens().get(person) or {}
    if not c or not t.get("refresh_token"):
        raise CalendarError(f"{person} has not connected Google.", 409)
    if t.get("access_token") and float(t.get("expires_at") or 0) > time.time():
        return t["access_token"]
    tok = _post_form("https://oauth2.googleapis.com/token", {
        "client_id": c["client_id"], "client_secret": c["client_secret"], "refresh_token": t["refresh_token"],
        "grant_type": "refresh_token"})
    with _FileLock(AUTH_LOCK):
        _MEMO.pop(str(GTOKENS), None)
        toks = _tokens()
        cur = toks.get(person) or {}
        cur.update({"access_token": tok.get("access_token"), "expires_at": time.time() + int(tok.get("expires_in") or 0) - 60,
                    "error": None})
        toks[person] = cur
        _write_json(GTOKENS, toks, 0o600)
        _MEMO.pop(str(GTOKENS), None)
    return tok["access_token"]


def _gapi(person: str, method: str, url: str, body: dict | None = None, timeout: int = 10):
    tok = _access_token(person)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + tok, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            msg = (json.loads(exc.read() or b"{}").get("error") or {}).get("message")
        except (ValueError, AttributeError):
            msg = None
        raise CalendarError(f"Google Calendar said: {msg or exc.code}", 502) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CalendarError(f"Google Calendar did not answer ({exc.__class__.__name__}).", 502) from None


_GCACHE: dict = {}


def _g_to_event(person: str, viewer: str | None, it: dict) -> dict | None:
    """Port of Weekday's processEventData (packages/lib/calendar.ts): all-day vs timed, organizer/creator self = editable."""
    s, e = it.get("start") or {}, it.get("end") or {}
    if not it.get("id") or it.get("status") == "cancelled":
        return None
    mine = viewer == person
    own = bool((it.get("organizer") or {}).get("self") or (it.get("creator") or {}).get("self"))
    private = it.get("visibility") in ("private", "confidential") and not mine
    title = "Busy" if private else (it.get("summary") or "(no title)")
    lane = "p:" + person
    extra = {"google": True, "person": person, "notes": "" if private else (it.get("description") or ""),
             "html_link": None if private else it.get("htmlLink")}
    if s.get("date"):
        a, b = _date(s["date"]), _date(e.get("date"))
        if not a:
            return None
        last = (b - timedelta(days=1)) if b and b > a else a   # Google's all-day end date is exclusive
        return _ev(f"g:{person}:{it['id']}", lane, "google", title, all_day=a.isoformat(), all_day_end=last.isoformat(),
                   editable=mine and own, source="Google Calendar", detail=extra["notes"], extra=extra)
    a, b = _dt(s.get("dateTime")), _dt(e.get("dateTime"))
    if not a or not b:
        return None
    return _ev(f"g:{person}:{it['id']}", lane, "google", title, a, b, editable=mine and own, source="Google Calendar",
               detail=extra["notes"], extra=extra)


def google_events(start: date, end: date, viewer: str | None) -> tuple[list[dict], list[str]]:
    out, notes = [], []
    if not _client():
        return out, notes
    lo = datetime(start.year, start.month, start.day, tzinfo=ICT)
    hi = lo + timedelta(days=(end - start).days + 1)
    people = [p for p in PEOPLE if google_connected(p)]
    res: dict = {}

    def fetch(p):
        key = (p, start.isoformat(), end.isoformat())
        hit = _GCACHE.get(key)
        if hit and time.time() - hit[0] < 60:
            res[p] = hit[1]
            return
        try:
            items, page = [], None
            for _ in range(5):
                q = {"timeMin": lo.isoformat(), "timeMax": hi.isoformat(), "singleEvents": "true", "orderBy": "startTime",
                     "maxResults": "250", "timeZone": "Asia/Bangkok"}
                if page:
                    q["pageToken"] = page
                j = _gapi(p, "GET", GAPI + "?" + urllib.parse.urlencode(q))
                items += j.get("items") or []
                page = j.get("nextPageToken")
                if not page:
                    break
            _GCACHE[key] = (time.time(), items)
            res[p] = items
        except CalendarError as exc:
            res[p] = exc
    ths = [threading.Thread(target=fetch, args=(p,)) for p in people]
    for t in ths:
        t.start()
    for t in ths:
        t.join(15)
    for p in people:
        v = res.get(p)
        if isinstance(v, CalendarError) or v is None:
            notes.append(f"{p}'s Google Calendar could not be read just now ({v or 'timed out'}). The rest of the calendar is fine.")
            continue
        for it in v:
            e = _g_to_event(p, viewer, it)
            if e:
                out.append(e)
    return out, notes


def _g_body(rec: dict) -> dict:
    b = {"summary": rec["title"], "description": rec.get("notes") or ""}
    if rec.get("all_day"):
        b["start"] = {"date": rec["date"]}
        b["end"] = {"date": (date.fromisoformat(rec["end_date"]) + timedelta(days=1)).isoformat()}
    else:
        b["start"] = {"dateTime": rec["start"], "timeZone": "Asia/Bangkok"}
        b["end"] = {"dateTime": rec["end"], "timeZone": "Asia/Bangkok"}
    return b


def google_write(person: str, op: str, eid: str, body: dict) -> dict:
    if op == "create":
        rec = _clean_event(body)
        j = _gapi(person, "POST", GAPI, _g_body(rec))
        _GCACHE.clear()
        return {"ok": True, "event": {"id": f"g:{person}:{j.get('id')}", **rec}, "google": True}
    parts = eid.split(":", 2)
    if len(parts) != 3 or parts[1] != person:
        raise CalendarError("Only its owner can change this Google event.", 403)
    gid = urllib.parse.quote(parts[2], safe="")
    if op == "delete":
        _gapi(person, "DELETE", f"{GAPI}/{gid}")
        _GCACHE.clear()
        return {"ok": True, "deleted": eid}
    rec = _clean_event(body)
    _gapi(person, "PATCH", f"{GAPI}/{gid}", _g_body(rec))
    _GCACHE.clear()
    return {"ok": True, "event": {"id": eid, **rec}, "google": True}


def _push_local_to_google(person: str) -> int:
    """Right after connecting: this person's own upcoming hole.fm events move to their Google Calendar (two-way from then on)."""
    n = 0
    today = _today()
    with _FileLock(EVENTS_LOCK):
        _MEMO.pop(str(EVENTS), None)
        db = _events_db()
        for e in db["events"].values():
            if e.get("person") != person or e.get("deleted") or e.get("google_id"):
                continue
            last = _date(e.get("end_date") or e.get("date")) if e.get("all_day") else (_dt(e.get("end")) or _now()).astimezone(ICT).date()
            if not last or last < today:
                continue
            j = _gapi(person, "POST", GAPI, _g_body(e))
            e.update({"google_id": j.get("id"), "deleted": True, "moved_to_google_at": _iso()})
            n += 1
        if n:
            _write_json(EVENTS, db)
            _MEMO.pop(str(EVENTS), None)
    _GCACHE.clear()
    return n


# ------------------------------------------------------------------------------------------------ meetings, Tests, posts per day
def cadence_events(start: date, end: date) -> list[dict]:
    """Weekly / monthly meetings (core/week_board.CADENCE: Mon review, Tue creators, Thu Pulse, Fri cleanup + account plan, 1st review)
    for days the 06:30 Daily Planner has not planned yet; a planned day already carries them as blocks."""
    try:
        import week_board as WB
    except Exception:  # noqa: BLE001
        return []
    plans = (_json_file(STATE / "day_plans.json", {}) or {}).get("days") or {}
    out = []
    for d in _days(start, end):
        for person, blocks in (WB._cadence_for(d) or {}).items():
            if person not in PEOPLE:
                continue
            have = {b.get("id") for b in (plans.get(d.isoformat()) or {}).get(person) or []}
            for b in blocks:
                if b["id"] in have:
                    continue
                out.append(_ev(f"cad:{d}:{person}:{b['id']}", "p:" + person, "meeting", b["title"], _at(d, b["start"]), _at(d, b["end"]),
                               source="Weekly rhythm (core/week_board.py CADENCE)", link="#week",
                               detail=("Led by " + b["lead"]) if b.get("lead") else ""))
    return out


_FEED_WAIT_S = 2.0   # calfeed-1128: the calendar never waits longer than this on the plan feed
_FEED_JOB = {"t": None, "box": None}
_FEED_LK = __import__("threading").Lock()


def _feed() -> dict | None:
    """[plans-1108] ONE planned + real feed (core/plan_feed.py): live Test clocks, plan rows by Rosie / Strategist / COS, grey system
    estimates, Mon + Thu Production batches - the same items as /api/test-timeline and /api/production-timeline.
    calfeed-1128 (Vincent Nov 28: "GWD aint working", "COO calendar glitch out and cant be interactible"): a starved operating-state
    build held every calendar request 90 s+. Now one background fetch at a time; a caller waits at most _FEED_WAIT_S, then gets None
    (the calendar uses its saved Test read dates, state/calendar_reads.json)."""
    import threading
    with _FEED_LK:
        t = _FEED_JOB["t"]
        if t is None or not t.is_alive():
            box = {}

            def run(box=box):
                try:
                    import plan_feed as PF
                    box["v"] = PF.feed()
                except Exception:  # noqa: BLE001 - the calendar falls back to the read cache
                    box["v"] = None
            t = threading.Thread(target=run, daemon=True, name="calendar-feed")
            _FEED_JOB.update(t=t, box=box)
            t.start()
        box = _FEED_JOB["box"]
    t.join(_FEED_WAIT_S)
    return box.get("v") if not t.is_alive() else None


def _feed_reads() -> dict | None:
    f = _feed()
    if f is None:
        return None
    closed = ("failed", "passed", "decided", "done", "cancelled", "killed")
    return {"built_at": f.get("built_at"), "rows": [
        {"test_id": it.get("test_id") or it.get("id"), "title": it.get("title"), "stage": it.get("stage_label"), "status": it.get("status"),
         "decide_at": it.get("decide_at"), "projected": bool(it.get("projected")), "last_post": it.get("last_post")}
        for it in f.get("items") or [] if it.get("source") == "test" and it.get("decide_at") and it.get("status") not in closed]}


def _ict_day(v) -> date | None:
    d = _dt(v)
    return d.astimezone(ICT).date() if d else None


def plan_events(start: date, end: date) -> list[dict]:
    """[plans-1108] Plan rows (owner = the planner bot), grey system estimates ("no plan from Rosie yet") and the Production batches
    (release, make + post window, 72 h read), each one all-day bar with the feed item's id / dates / owner / status."""
    f = _feed()
    out = []
    for it in (f or {}).get("items") or []:
        src = it.get("source")
        if src not in ("plan", "estimate", "batch"):
            continue
        a, b = _ict_day(it.get("start")), _ict_day(it.get("end") or it.get("start"))
        if not a or not b or b < start or a > end:
            continue
        who = it.get("owner_label") or "?"
        planner = it.get("planner_label") or who
        flags = [x for x in it.get("flags") or [] if x]
        acct = it.get("account") or it.get("title") or ""
        stage = it.get("stage_label") or it.get("stage") or ""
        setup = it.get("setup") or {}
        hold = it.get("hold") or {}
        bits = []
        if setup.get("total"):
            left = "; ".join(f"{x.get('label')} ({x.get('who')})" for x in (setup.get("left") or [])[:4])
            bits.append(f"Setup {setup.get('done')}/{setup.get('total')}" + (f", day {setup['day']} of {setup.get('limit_days')}" if setup.get("day") else "")
                        + f" ({setup.get('owner') or 'Elle + Rosie'})" + (f" · left: {left}" if left else ""))
        if hold:
            bits.append(f"Held by {hold.get('by') or 'Elle'}: {hold.get('text') or ''}".strip())
        if src == "batch":
            bt = it.get("batch") or {}
            kind = "prodbatch"
            title = f"Batch {str(bt.get('label') or it.get('title') or '').replace(' batch', '')}: {bt.get('counts_text') or it.get('cluster') or ''}".strip()
            if any("No plan from COS" in x for x in flags):
                title += " · no COS plan yet"
            bits = [f"Production batch (v247 rule) · release {bt.get('release_ict') or ''}", f"Make + post window {bt.get('window') or ''}",
                    f"72 h read to {_dt(it.get('read_at')).astimezone(ICT):%a %b %d %H:%M} ICT (est.)" if _dt(it.get("read_at")) else "",
                    f"{it.get('progress') or ''}", f"Plans: COS · makes: Producer", *flags]
        elif src == "plan" and it.get("kind") == "carousel_batch":   # a carousel Production batch (its own lane, COS plans)
            kind = "prodbatch"
            title = str(it.get("title") or f"Carousel batch · {acct}")
            bits = [f"Carousel Production batch · plans: {who} · makes: Carousel Maker", it.get("notes") or ""]
        elif src == "plan":
            kind = "plan"
            title = f"{acct} · {stage} planned by {who}"
            wr = _dt(it.get("written_at"))
            bits = [f"Planned by {who}" + (f" ({wr.astimezone(ICT):%a %b %d %H:%M} ICT)" if wr else ""),
                    f"Starts {a:%a %b %d}" + (f" · decide {_dt(it.get('decide_at')).astimezone(ICT):%a %b %d}" if _dt(it.get("decide_at")) else ""),
                    f"Cluster {it['cluster']}" if it.get("cluster") else "", it.get("notes") or "", *bits, *flags]
        else:
            kind = "estimate"
            f0 = flags[0] if flags else f"No plan from {planner} yet"
            title = f"{acct} · {stage} estimate · " + ("n" + f0[1:] if f0.startswith("No plan") else f0)
            ts, dec = _dt(it.get("test_start")), _dt(it.get("decide_at"))
            bits = ["System estimate (grey): " + (flags[0] if flags else f"no plan from {planner} yet"), *bits,
                    (f"Test starts ~{ts.astimezone(ICT):%a %b %d}" if ts else "") + (f" · decide ~{dec.astimezone(ICT):%a %b %d}" if dec else ""),
                    it.get("cluster_note") or "", it.get("basis") or ""]
        detail = " · ".join(x for x in bits if x)
        out.append(_ev(f"feed:{it.get('id')}", "warmap", kind, title, all_day=a.isoformat(), all_day_end=b.isoformat(),
                       source=it.get("where") or "Plan feed (core/plan_feed.py)", link=it.get("link") or "#tests", detail=detail,
                       extra={"item_id": it.get("id"), "item_start": it.get("start"), "item_end": it.get("end"),
                              "item_status": it.get("status"), "owner": it.get("owner"), "owner_label": who,
                              "planner_label": planner, "planned": bool(it.get("planned")), "estimate": src == "estimate",
                              "flags": flags, "account": it.get("account"), "stage": it.get("stage")}))
    return out


def _tests() -> list[dict]:
    f = _feed()   # [plans-1108] live Tests + plan rows from the one feed (same items as the Test timeline)
    if f is not None:
        return [i for i in f.get("items") or [] if i.get("source") in ("test", "plan")]
    r = _json_file(READS, None)
    if not r or "tests" not in r:
        _reads_refresh_bg()
    return (r or {}).get("tests") or []


def _handles() -> dict:
    return {t.get("profile_id"): t.get("account") or t.get("title") for t in _tests() if t.get("profile_id")}


def test_and_post_days(start: date, end: date) -> list[dict]:
    """Month: each Test as a bar (start -> decide) and one 'Reels posted' count per day (failures counted, never hidden)."""
    out = []
    for t in _tests():
        if t.get("source") in ("plan", "estimate", "batch"):   # [plans-1108] drawn by plan_events() with their owner
            continue
        a, b = _dt(t.get("start")), _dt(t.get("decide_at") or t.get("end"))
        if not a or not b:
            continue
        da, db = a.astimezone(ICT).date(), b.astimezone(ICT).date()
        if db < start or da > end or t.get("status") in ("cancelled",):
            continue
        word = {"failed": "failed", "passed": "passed"}.get(t.get("status") or "", "")
        out.append(_ev(f"test:{t.get('id')}", "warmap", "test", f"{t.get('stage_label')}: {t.get('account') or t.get('title')}"
                       + (f" ({word})" if word else ""), all_day=da.isoformat(), all_day_end=db.isoformat(),
                       source="Test timeline", link="#tests",
                       detail=" · ".join(x for x in (t.get("subtitle"), f"{t.get('published') or 0}/{t.get('total') or 0} Reels posted",
                                                       f"decide {b.astimezone(ICT):%a %d %b}", t.get("next")) if x),
                       extra={"test_status": t.get("status"), "account": t.get("account"), "item_id": t.get("id"),
                              "item_start": t.get("start"), "item_end": t.get("end"), "item_status": t.get("status"),
                              "owner": t.get("owner")}))
    per: dict = {}
    for p in (_json_file(STATE / "reel_posts.json", {}) or {}).get("posts") or []:
        at = _dt(p.get("scheduled_for"))
        if not at:
            continue
        d = at.astimezone(ICT).date()
        if not (start <= d <= end):
            continue
        st = p.get("status")
        c = per.setdefault(d, {"published": 0, "scheduled": 0, "failed": 0, "held": 0})
        if st == "published":
            c["published"] += 1
        elif st == "scheduled":
            c["scheduled"] += 1
        elif st == "failed":
            c["failed"] += 1
        elif st == "cancelled" and p.get("held_rule"):
            c["held"] += 1
    for d, c in sorted(per.items()):
        bad = c["failed"] + c["held"]
        title = f"Reels: {c['published']} posted" + (f" · {c['scheduled']} planned" if c["scheduled"] else "") + (f" · ✕ {bad}" if bad else "")
        out.append(_ev(f"postday:{d}", "warmap", "postday", title, all_day=d.isoformat(), source="Post log (state/reel_posts.json)",
                       link="#calendar/week/" + d.isoformat(), detail=f"{c['failed']} failed · {c['held']} held by a gate",
                       extra={"counts": c, "failed_n": bad}))
    return out


# ------------------------------------------------------------------------------------------------ the Week board (default view)
def _chip(e: dict) -> dict:
    s = _dt(e.get("start"))
    return {"id": e["id"], "text": e["title"], "time": s.astimezone(ICT).strftime("%H:%M") if s and not e.get("allDay") else "",
            "status": e.get("status") or ("done" if e.get("done") else ""), "kind": e["kind"], "color": e["color"],
            "detail": e.get("detail") or "", "link": e.get("link") or "", "source": e.get("source") or ""}


def week_board(viewer: str | None, start: date | None = None) -> dict:
    """Vincent's approved Week (2026-11-07 "Ok make that"): YOUR RHYTHM · CONTENT per account · MAKE · TESTS · BOTS, one column per day.
    Built from view() (the same events as Day / Month and the Morning Report) + the post log, Test timeline, supply need, holds."""
    today = _today()
    start = start or today
    start = start - timedelta(days=start.weekday())
    end = start + timedelta(days=6)
    days = [start + timedelta(days=i) for i in range(7)]
    v = view(viewer, start, end)
    ev = v["events"]
    by_day = lambda e: (_dt(e.get("start")).astimezone(ICT).date() if not e.get("allDay") and _dt(e.get("start")) else _date(e.get("date")))
    # YOUR RHYTHM: planner blocks folded into work stretches, meetings, check-in, MITs, Google
    rhythm = []
    for person in PEOPLE:
        cells = {}
        for d in days:
            mine = [e for e in ev if e["lane"] == "p:" + person and by_day(e) == d and e["kind"] != "sleep"]
            chips = []
            blocks = sorted([e for e in mine if e["kind"] in ("block", "work")], key=lambda e: e["start"])
            if blocks:
                a, b = _dt(blocks[0]["start"]).astimezone(ICT), max(_dt(e["end"]) for e in blocks).astimezone(ICT)
                done = sum(1 for e in blocks if e.get("done"))
                planned = blocks[0]["kind"] == "block"
                chips.append({"id": f"work:{person}:{d}", "text": (f"Work · {len(blocks)} blocks" if planned else "Work window"),
                              "time": f"{a:%H:%M}–{b:%H:%M}", "status": ("done" if planned and done == len(blocks) else ""),
                              "kind": "work", "color": "blue", "link": "#day",
                              "detail": "\n".join(f"{_dt(e['start']).astimezone(ICT):%H:%M} {e['title']}" + (" (done)" if e.get("done") else "")
                                                  for e in blocks), "source": blocks[0]["source"],
                              "sub": f"{done}/{len(blocks)} done" if planned else "COS / Rosie plan"})
            chips += [_chip(e) for e in sorted(mine, key=lambda e: e.get("start") or "") if e["kind"] in ("meeting", "checkin", "mit", "google", "meal", "workout")]
            cells[d.isoformat()] = chips
        rhythm.append({"id": "p:" + person, "label": person, "sub": "CEO" if person == "Vincent" else "COO", "cells": cells})
    # CONTENT: one group per account (Reel slots planned / posted / failed), plus channels on hold as grey rows
    tests = _tests()
    handles = _handles()
    posts = (_json_file(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    # R-PACE: 2 Reels a day per Production cluster (supply_need kind "production": C2 + C5 today) on the Production account
    sup_all = (_json_file(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    prod_clusters = sorted(cid for cid, c in sup_all.items() if c.get("kind") == "production")
    prod = [t for t in tests if (t.get("stage") or "") == "production" and t.get("status") not in ("failed", "cancelled")]
    prod_ids = {t.get("profile_id") for t in prod}
    accounts: dict = {}
    for p in posts:
        at = _dt(p.get("scheduled_for"))
        pid = p.get("profile_id") or "?"
        if not at:
            continue
        d = at.astimezone(ICT).date()
        acc = accounts.setdefault(pid, {"cells": {}, "future": 0})
        if at > _now() and p.get("status") == "scheduled":
            acc["future"] += 1
        if not (start <= d <= end):
            continue
        st = p.get("status")
        if st == "cancelled" and not p.get("held_rule"):
            continue
        sym = {"published": "done", "scheduled": "upcoming" if at > _now() else "running", "failed": "failed"}.get(st, "failed")
        word = {"published": "Posted", "scheduled": "Scheduled", "failed": "Failed"}.get(st, f"Held ({p.get('held_rule') or 'gate'})")
        acc["cells"].setdefault(d.isoformat(), []).append({"id": f"post:{p.get('request_id')}", "text": f"{word}: {p.get('rv_id') or '?'}",
                                                           "time": at.astimezone(ICT).strftime("%H:%M"), "status": sym, "kind": "post",
                                                           "color": "green" if sym != "failed" else "red", "link": p.get("post_url") or "",
                                                           "detail": str(p.get("cancel_reason") or p.get("error") or "")[:200],
                                                           "source": "Post log (state/reel_posts.json)"})
    for pid in prod_ids:
        accounts.setdefault(pid or "?", {"cells": {}, "future": 0})
    content = []
    for pid, acc in sorted(accounts.items(), key=lambda kv: (kv[0] not in prod_ids, handles.get(kv[0]) or kv[0])):
        plan = {d.isoformat(): (2 * len(prod_clusters) if pid in prod_ids else 0) for d in days}
        cells = {}
        for d in days:
            k = d.isoformat()
            items = sorted(acc["cells"].get(k, []), key=lambda c: c["time"])
            have = sum(1 for c in items if c["status"] in ("done", "upcoming", "running"))
            miss = max(0, plan[k] - have) if d >= today else 0
            cells[k] = {"plan": plan[k], "items": items, "missing": miss,
                        "posted": sum(1 for c in items if c["status"] == "done"), "failed": sum(1 for c in items if c["status"] == "failed")}
        per_day = (sum(plan.values()) / 7) or 2
        runway = round(acc["future"] / per_day, 1) if per_day else None
        stage = (f"Production · {' + '.join(prod_clusters)} · 2 a day each" if pid in prod_ids else
                 ", ".join(sorted({t.get("stage_label") or "" for t in tests if t.get("profile_id") == pid and t.get("status") not in ("failed", "cancelled", "passed")} - {""})) or "Test account")
        content.append({"id": "acct:" + pid, "label": handles.get(pid) or pid, "sub": stage or "Account", "cells": cells,
                        "runway": {"ready": acc["future"], "days": runway, "per_day": round(per_day, 1)}, "link": "#bridge"})
    holds = []
    sh = _json_file(STATE / "stories_hold.json", {}) or {}
    holds.append({"id": "hold:stories", "label": "Stories IG / FB",
                  "hold": "Story posting OFF until Rosie switches it on after Elle approves the images" + (" · making is on hold too" if sh.get("on") else "")})
    try:
        import fb_feed as FB
        fbgo = bool(FB.settings().get("fb_go"))
    except Exception:  # noqa: BLE001
        fbgo = False
    holds.append({"id": "hold:fb", "label": "FB reposts", "hold": "" if fbgo else "Held: no Facebook go-ahead yet (fb_go off)"})
    holds.append({"id": "hold:carousels", "label": "Carousels", "hold": "Prepare only: carousel posting is OFF"})
    # MAKE: batch days, Reels made per day vs needed, runway chips (sources from supply_need)
    batches, made = {}, {}
    for d in days:
        k = d.isoformat()
        batches[k] = [_chip(e) for e in ev if e["kind"] == "batch" and by_day(e) == d]
        jobs = [e for e in ev if e["kind"] in ("job", "job_failed") and by_day(e) == d]
        need = sum(c["cells"][k]["plan"] for c in content)
        made[k] = {"made": sum(1 for e in jobs if e.get("job_state") == "completed"), "running": sum(1 for e in jobs if e.get("status") == "running"),
                   "failed": sum(1 for e in jobs if e.get("status") == "failed"), "retried": sum(1 for e in jobs if e.get("status") == "retried"),
                   "need": need}
    sup = (_json_file(STATE / "supply_need.json", {}) or {}).get("clusters") or {}
    src = [{"label": f"{cid} sources", "weeks": c.get("weeks_left"), "low": bool(c.get("low")), "kind": c.get("kind")}
           for cid, c in sorted(sup.items()) if c.get("kind") in ("production", "in_test")]
    # TESTS: bars across the week
    bars = []
    for t in tests:
        a, b = _dt(t.get("start")), _dt(t.get("decide_at") or t.get("end"))
        if not a or not b or t.get("status") == "cancelled":
            continue
        if b.astimezone(ICT).date() < start or a.astimezone(ICT).date() > end:
            continue
        bars.append({"id": t.get("id"), "label": t.get("account") or t.get("title"), "stage": t.get("stage_label"), "status": t.get("status"),
                     "start": a.isoformat(), "end": b.isoformat(), "first_post": t.get("first_post"), "last_post": t.get("last_post"),
                     "decide_at": t.get("decide_at"), "detail": " · ".join(x for x in (t.get("subtitle"), t.get("next")) if x),
                     "posted": t.get("published"), "total": t.get("total"), "link": "#tests"})
    # BOTS: one line per day
    bots = {}
    for d in days:
        mine = [e for e in ev if e["lane"].startswith("bot:") and by_day(e) == d]
        bad = lambda e, kinds: e["kind"] in kinds and e.get("status") == "failed"   # still broken (retried ones are fixed)
        bots[d.isoformat()] = {"jobs": sum(1 for e in mine if e["kind"] == "job"), "jobs_failed": sum(1 for e in mine if bad(e, ("job", "job_failed"))),
                               "wakes": sum(1 for e in mine if e["kind"] == "wake"), "wakes_failed": sum(1 for e in mine if bad(e, ("wake", "wake_failed"))),
                               "posts": sum(1 for e in mine if e["kind"] == "post"), "posts_failed": sum(1 for e in mine if bad(e, ("post", "post_failed"))),
                               "retried": sum(1 for e in mine if e.get("status") == "retried")}
    keydates = {d.isoformat(): [_chip(e) for e in ev if e["lane"] == "warmap" and e.get("allDay") and e["kind"] in ("release", "review", "deadline", "keydate", "bet")
                                and _date(e.get("date")) <= d <= _date(e.get("end_date") or e.get("date"))] for d in days}
    return {"start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(), "days": [d.isoformat() for d in days],
            "person": viewer, "rhythm": rhythm, "content": content, "holds": holds, "batches": batches, "made": made, "sources": src,
            "tests": bars, "bots": bots, "keydates": keydates, "google": v["google"], "notes": v["notes"],
            "bottleneck_link": "#sysmap"}


# ------------------------------------------------------------------------------------------------ the view
def view(viewer: str | None, start: date | None = None, end: date | None = None) -> dict:
    today = _today()
    start = start or (today - timedelta(days=today.weekday()))   # weeks start Monday (release window, Monday review)
    end = end or (start + timedelta(days=6))
    if end < start:
        start, end = end, start
    if (end - start).days > MAX_DAYS:
        end = start + timedelta(days=MAX_DAYS)
    t0 = time.time()
    events, notes = [], []
    pe, pn = people_events(start, end, viewer)
    events += pe
    events += own_events(start, end, viewer)
    ge, gn = google_events(start, end, viewer)
    events += ge
    events += bot_events(start, end)
    events += wake_events(start, end)
    we, wn = warmap_events(start, end)
    events += we
    events += cadence_events(start, end)
    events += test_and_post_days(start, end)
    events += plan_events(start, end)   # [plans-1108] plan rows, system estimates, Production batches (one feed with the timelines)
    try:   # one feed with the Morning Report (core/bot_day.py): bridge jobs + posts, and its done / running / failed / upcoming words
        import bot_day as BD
        seen = {e["id"] for e in events}
        events += [e for e in BD.actual_events(start, end) if e["id"] not in seen]
        stat = getattr(BD, "status", None) or BD._status
        now = _now()
        for e in events:
            if not e.get("allDay"):
                e["status"], e["status_word"] = stat(e, now)
        # bot_day.day()'s rule, so the Calendar and the Morning Report agree on "still broken": a failure that a later try of the
        # same thing fixed (same lane + family: wake event word, job id without -rN, the Reel being posted) is "retried", not failed
        fam = getattr(BD, "family", None) or getattr(BD, "_family", None)   # public alias (STABLE), private name as fallback
        if fam:
            ok: dict = {}
            for e in events:
                if e.get("status") in ("done", "running"):
                    k = (e["lane"], fam(e))
                    ok[k] = max(ok.get(k, ""), e.get("start") or "")
            for e in events:
                if e.get("status") == "failed" and ok.get((e["lane"], fam(e)), "") > (e.get("start") or ""):
                    e["status"], e["status_word"] = "retried", "Failed, then a later try worked"
    except Exception as exc:  # noqa: BLE001 - jobs / posts are extra; the calendar still draws without them
        notes.append(f"Bridge jobs and posts could not be read just now ({exc.__class__.__name__}).")
    notes += pn + gn + wn
    return {"start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(), "tz": "Asia/Bangkok",
            "now": _iso(), "person": viewer, "can_edit": viewer in PEOPLE, "lanes": lanes(), "kinds":
            {k: {"color": c, "label": l} for k, (c, l) in KINDS.items()}, "events": events, "notes": notes,
            "google": google_status(viewer), "routines_note": "Bot times come from state/playbooks/README.md (The week).",
            "build_ms": int((time.time() - t0) * 1000), "words": WORDS}


# ------------------------------------------------------------------------------------------------ HTTP (called from dashboard/app.py)
def http(method: str, path: str, query: dict | None, body, person: str | None):
    """Returns ("json", data, code) or ("redirect", url, 302)."""
    query = query or {}
    try:
        if method == "GET" and path in ("/api/calendar/v1", "/api/calendar/v1/"):
            s = _date((query.get("start") or [None])[0])
            e = _date((query.get("end") or [None])[0])
            return "json", view(person, s, e), 200
        if method == "GET" and path == "/api/calendar/v1/week":
            return "json", week_board(person, _date((query.get("start") or [None])[0])), 200
        if method == "GET" and path == "/api/calendar/v1/google/start":
            try:
                return "redirect", oauth_start(person), 302
            except CalendarError:
                return "redirect", SITE + "/#calendar/google-error", 302
        if method == "GET" and path == "/api/calendar/v1/google/callback":
            try:
                return "redirect", oauth_callback(person, query), 302
            except CalendarError:
                return "redirect", SITE + "/#calendar/google-error", 302
        if method == "POST":
            body = body if isinstance(body, dict) else {}
            if path == "/api/calendar/v1/event":
                return "json", event_write(person, body), 200
            if path == "/api/calendar/v1/google/client":
                return "json", set_client(person, body.get("client_id"), body.get("client_secret")), 200
            if path == "/api/calendar/v1/google/disconnect":
                return "json", google_disconnect(person), 200
        return "json", {"error": "not found"}, 404
    except CalendarError as exc:
        return "json", {"error": str(exc)}, exc.status


# ------------------------------------------------------------------------------------------------ CLI
def main() -> None:
    ap = argparse.ArgumentParser(description="hole.fm Calendar read model")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reads", help="rebuild the Test read deadlines cache (state/calendar_reads.json)")
    sh = sub.add_parser("show", help="print the calendar view as JSON")
    sh.add_argument("--start")
    sh.add_argument("--end")
    sh.add_argument("--person")
    sub.add_parser("google-client", help="Vincent: paste the Google OAuth client ID + secret (hidden input, never printed)")
    sub.add_parser("google-status", help="Google key + connections (no secrets)")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT / "core"))
    if a.cmd == "reads":
        r = build_reads()
        print(json.dumps({"rows": len(r["rows"]), "built_at": r["built_at"]}))
    elif a.cmd == "show":
        print(json.dumps(view(a.person, _date(a.start), _date(a.end)), ensure_ascii=False, indent=1))
    elif a.cmd == "google-client":
        import getpass
        cid = input("Google OAuth client ID: ").strip()
        sec = getpass.getpass("Client secret (hidden, not shown): ").strip()
        res = set_client(CLIENT_EDITOR, cid, sec)
        print("Saved. Google key set:", res["google"]["configured"], "· redirect URI:", REDIRECT_URI)
    elif a.cmd == "google-status":
        print(json.dumps(google_status(CLIENT_EDITOR), indent=1))


if __name__ == "__main__":
    main()
