"""ONE planned + real feed for the Test timeline, the Production timeline and the Calendar (PC Claude 2026-11-08, [plans-1108]).

Owner words, Vincent 2026-11-08 (ICT):
  ~13:10 "Will these show up in the calendar / test timeline and shit? cause im not seeing those"
  ~13:15 "Hmm no i want an agent to plan qualifcations ( Rosie ) , and whoever plan Stage a ( strategiet?) , and Stage B productions as well"
  ~13:20 "it need to show up onto calendar and timeline sync the timeline and calendar"

Who plans what (R-STAGE-PLANNERS): Qualification = Rosie, Stage A = Strategist, Production / Stage B = the COS (`chief`).
Their plan rows live in state/test_timeline.json (core/test_timeline.py apply(), pencil only) with `owner` = the bot; they write
them with PLAN_ROW lines in a wake ack (core/plan_rows.py). This module lays the rows, the live Test clocks, the system estimates
and the Mon + Thu Production batches into ONE item list:

  item sources  test      a live Test (real clock, core/test_timeline._test_item); always wins
                plan      a plan row (owner bot, by, written_at); hidden once an open Test of that account + stage exists
                estimate  a grey SYSTEM ESTIMATE where the stage's planner has not planned yet ("No plan from Rosie yet"):
                          Qualification per account in setup (7-day setup limit + 24-48 h cooldown + the default Test clock),
                          Stage A after that account's (projected) Qualification decision (auto card within the hour)
                batch     a v247 Production batch (core/production_timeline.batch_items) + its 72 h read, flagged when the COS
                          has no plan row for that half-week

test_timeline.view() carries items (test + plan) + estimates; production_timeline.view() carries runs + batches + the COS's
production rows; feed() = both, and calendar_board turns each item into one event with the SAME id / dates / owner / status.
Read only: it never creates a Test, schedules, posts, wakes or messages anyone (the reminders are core/plan_rows.py's).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
SNAPSHOT = STATE / "plan_feed.json"           # the feed as last built in the dashboard (other processes read it)
HOLDS = STATE / "setup_holds.json"            # display-only: who holds an account's setup (e.g. Elle doing it herself)
ROWS_LOG = STATE / "plan_rows.json"           # core/plan_rows.py: PLAN_ROW log + "checked, nothing to plan" stamps
WORDS = ('Vincent 2026-11-08: "i want an agent to plan qualifcations ( Rosie ) , and whoever plan Stage a ( strategiet?) , and Stage B '
         'productions as well"; "it need to show up onto calendar and timeline sync the timeline and calendar"')

# stage -> the bot that plans it (R-STAGE-PLANNERS)
PLANNER = {"account_qualification": "rosie", "stage_a": "strategist", "production": "chief", "stage_b": "chief"}
LABEL = {"rosie": "Rosie", "strategist": "Strategist", "chief": "COS", "producer": "Producer", "analyst": "Analyst",
         "publisher": "Publisher", "vincent": "Vincent", "elle": "Elle", "dashboard": "Dashboard"}
OWNERS = tuple(k for k in LABEL if k != "dashboard")
# when each planner refreshes its plan (ICT): the latest slot minus lead_h is the start of the current cycle
CADENCE = {"rosie": {"days": (0, 1, 2, 3, 4, 5, 6), "at": "20:00", "lead_h": 8, "text": "daily by 20:00 ICT (with Elle's day times)"},
           "strategist": {"days": (0, 3), "at": "22:00", "lead_h": 12,
                          "text": "Mon + Thu after research A (22:00 ICT) and whenever a Stage A slot frees"},
           "chief": {"days": (0, 3), "at": "05:00", "lead_h": 3, "text": "Mon + Thu 05:00 ICT (before the 07:00 batch release; R-STAGE-PLANNERS)"}}
SETUP_LIMIT_DAYS = 7          # R-NEW-ACCOUNTS: setup within 7 days (core/setup_watch.LIMIT_DAYS)
COOLDOWN_H = 48               # fresh_accounts: a 24-48 h cooldown after setup (the longer one, never optimistic)
BATCH_READ_H = 72             # Production: 72 h read after the window's last post (core/production_timeline.READ_H)
SETUP_WHO = {"email_verified": "Elle", "authenticator_2fa": "Elle", "brand_profile": "Elle", "account_status": "Elle",
             "identity_verified": "Elle (Zernio connect)", "insights_ready": "auto after Zernio", "tracking_ready": "auto after Zernio",
             "schedule_read_ages": "auto after Zernio", "existing_inputs": "Strategist", "cluster_format": "auto",
             "qualification_matrix": "auto"}
OPEN = ("planned", "posting", "reading", "decision_due")


# ------------------------------------------------------------------------------------------------ small helpers
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).isoformat() if d else None


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        s = str(v).replace("Z", "+00:00")
        d = datetime.fromisoformat(s) if "T" in s else datetime.fromisoformat(s[:10] + "T12:00:00+00:00")
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _hour(d: datetime) -> datetime:
    """Estimates move in whole hours, so the feed (and its revision) is stable within an hour."""
    return d.replace(minute=0, second=0, microsecond=0)


def _ict(d: datetime | None, fmt: str = "%a %b %-d") -> str:
    return d.astimezone(ICT).strftime(fmt) if d else "?"


def label(bot: str | None) -> str:
    return LABEL.get(str(bot or ""), str(bot or "") or "?")


def owner_of_row(p: dict) -> str | None:
    """A plan row's owner: its owner field (PLAN_ROW / plan_rows.upsert), else a leading "Rosie:" / "Strategist:" / "COS:" in its
    notes or title (the bots' MCP path, marketing_test_timeline_plan, where every bot writes as the owner seat), else who wrote it."""
    if p.get("owner"):
        return str(p["owner"])
    for txt in (p.get("notes"), p.get("title")):
        m = re.match(r"\s*\[?(rosie|strategist|cos|chief)\]?\s*[:\-]", str(txt or ""), re.I)
        if m:
            w = m.group(1).lower()
            return "chief" if w == "cos" else w
    by = str(p.get("updated_by") or p.get("created_by") or p.get("by") or "")
    if by.startswith("mcp:"):
        return "vincent" if by[4:].lower() in ("vincent", "ceo", "owner") else by[4:].lower()
    return by or None


# ------------------------------------------------------------------------------------------------ inputs (all cheap file reads)
def _profiles() -> dict:
    d = _load(STATE / "accounts.json", {}) or {}
    return {p.get("id"): p for p in d.get("profiles") or [] if isinstance(p, dict) and p.get("id")}


def _handle(p: dict | None, fallback: str = "") -> str:
    if not p:
        return fallback
    ig = str(p.get("ig_handle") or "").strip().lstrip("@")
    if re.fullmatch(r"[\w.]+", ig):
        return "@" + ig
    m = re.search(r"@[\w.]+", str(p.get("label") or ""))
    return m.group(0) if m else str(p.get("label") or fallback)


def handles_of(p: dict) -> set:
    """Every way a person may write this account: @handle, the handle without @, label words (IG18 scarlett_1_rosie)."""
    out = {_handle(p, "").lower()}
    ig = str(p.get("ig_handle") or "").strip().lstrip("@").lower()
    if ig:
        out |= {ig, "@" + ig}
    for w in re.findall(r"@?[\w.]+", str(p.get("label") or "")):
        if "_" in w or "." in w or w.startswith("@"):
            w = w.lstrip("@").lower()
            out |= {w, "@" + w}
    return {x for x in out if x}


def holds() -> dict:
    """Setup holds shown on the plan (display only; nothing here acts on them): state/setup_holds.json + setup_watch's own."""
    out = {}
    h = _load(HOLDS, {}) or {}
    for pid, v in (h.get("accounts") or {}).items():
        if isinstance(v, dict) and not v.get("lifted_at"):
            out[pid] = v
    for a in (_load(STATE / "setup_watch.json", {}) or {}).get("accounts") or []:
        for k in ("hold", "elle_hold", "hands_off"):
            v = a.get(k)
            if v and a.get("profile_id") not in out:
                out[a["profile_id"]] = v if isinstance(v, dict) else {"by": "Elle", "text": str(v)}
    return out


def setup_accounts(now: datetime) -> dict:
    """pid -> setup progress for every fresh account still in setup (core/setup_watch.json, refreshed hourly) plus the planned
    Qualification cards (core/auto_tests.json "planned": checklist not done yet)."""
    sw = _load(STATE / "setup_watch.json", {}) or {}
    at = (_load(STATE / "auto_tests.json", {}) or {}).get("planned") or {}
    profs = _profiles()
    hl = holds()
    out = {}
    for a in sw.get("accounts") or []:
        pid = a.get("profile_id")
        p = profs.get(pid) or {}
        if not pid or p.get("archived"):
            continue
        left = [{"id": r.get("id"), "label": r.get("label"), "who": SETUP_WHO.get(r.get("id"), "Elle + Rosie")} for r in a.get("left") or []]
        out[pid] = {"profile_id": pid, "handle": a.get("handle") or _handle(p, pid), "label": a.get("label") or p.get("label"),
                    "created": p.get("created"), "day": a.get("day"), "limit_days": SETUP_LIMIT_DAYS, "over_limit": bool(a.get("over_limit")),
                    "done": a.get("done"), "total": a.get("total"), "left": left, "cooldown_ready": bool(a.get("cooldown_ready")),
                    "owner": "Elle + Rosie", "as_of": sw.get("at"), "hold": hl.get(pid), "planned_card": at.get(pid)}
    for pid, c in at.items():
        p = profs.get(pid) or {}
        if pid in out or p.get("archived") or not isinstance(c, dict):
            continue
        miss = c.get("missing") or []
        out[pid] = {"profile_id": pid, "handle": _handle(p, c.get("account") or pid), "label": p.get("label"), "created": p.get("created"),
                    "day": None, "limit_days": SETUP_LIMIT_DAYS, "over_limit": False, "done": None, "total": None,
                    "left": [{"id": None, "label": m, "who": "Elle + Rosie"} for m in miss], "cooldown_ready": False,
                    "owner": "Elle + Rosie", "as_of": c.get("since"), "hold": hl.get(pid), "planned_card": c}
    return out


def _checked() -> dict:
    """(bot, stage, pid) -> {at, notes}: a planner's "PLAN_ROW <stage> <account> none" (looked, nothing to plan yet)."""
    return (_load(ROWS_LOG, {}) or {}).get("checked") or {}


def _durations() -> dict:
    try:
        import test_timeline as TL
        return TL.durations(None)
    except Exception:  # noqa: BLE001
        return {"prep_days": 2, "post_days": 1, "read_hours": 48, "custom": False}


# ------------------------------------------------------------------------------------------------ planners
def _slot_before(bot: str, now: datetime) -> datetime:
    c = CADENCE[bot]
    h, m = (int(x) for x in c["at"].split(":"))
    loc = now.astimezone(ICT)
    for back in range(0, 8):
        d = (loc - timedelta(days=back)).date()
        if d.weekday() in c["days"]:
            s = datetime(d.year, d.month, d.day, h, m, tzinfo=ICT)
            if s <= now:
                return s
    return loc


def _slot_after(bot: str, now: datetime) -> datetime:
    c = CADENCE[bot]
    h, m = (int(x) for x in c["at"].split(":"))
    loc = now.astimezone(ICT)
    for fwd in range(0, 8):
        d = (loc + timedelta(days=fwd)).date()
        if d.weekday() in c["days"]:
            s = datetime(d.year, d.month, d.day, h, m, tzinfo=ICT)
            if s > now:
                return s
    return loc


def planners(plans: list[dict], now: datetime) -> dict:
    """Per planner bot: its last plan write (a row added / moved / cancelled, or a "none" check), whether the current cycle has one."""
    last: dict = {}
    rows: dict = {}
    for p in plans:
        if carousel_of(p):          # the carousel lane is its own flow (core/carousel_flow.py): never a Reel planner's plan
            continue
        o = owner_of_row(p)
        if o not in CADENCE:
            continue
        t = _dt(p.get("updated_at") or p.get("created_at"))
        if p.get("status") != "cancelled":
            rows[o] = rows.get(o, 0) + 1
        if t and (o not in last or t > last[o]):
            last[o] = t
    for k, v in _checked().items():
        bot = k.split(":")[0]
        t = _dt((v or {}).get("at"))
        if bot in CADENCE and t and (bot not in last or t > last[bot]):
            last[bot] = t
    out = {}
    for bot, c in CADENCE.items():
        slot = _slot_before(bot, now)
        cycle = slot - timedelta(hours=c["lead_h"])
        lw = last.get(bot)
        current = bool(lw and lw >= cycle)
        stages = [s for s, b in PLANNER.items() if b == bot]
        if lw is None:
            text = f"No plan from {label(bot)} yet"
        elif current:
            text = f"{label(bot)} planned {_ict(lw, '%a %b %-d %H:%M')} ICT"
        else:
            text = f"{label(bot)}'s plan is from {_ict(lw, '%a %b %-d')}; due {c['text']}"
        out[bot] = {"bot": bot, "label": label(bot), "stages": stages, "cadence": c["text"], "rows": rows.get(bot, 0),
                    "last_write": _iso(lw), "current": current, "last_slot": _iso(slot), "next_slot": _iso(_slot_after(bot, now)),
                    "text": text}
    return out


# ------------------------------------------------------------------------------------------------ carousels: their own lane
# core/carousel_flow.py (carousel Tests = evidence_domain carousel) writes pencil rows with stage "other" + ref carousel:<stage>:...,
# carousel:test:<id>, carousel:batch:<id>. They show as their own lane with their stage words and planner, never as a Reel stage:
# a carousel Test never hides a Reel plan / estimate, and a carousel batch never covers the COS's Reel half-week.
CAROUSEL = {"baseline": ("Carousel baseline", "rosie"), "stage_a": ("Carousel Stage A", "strategist"),
            "usr_repair": ("Carousel USR repair", "strategist"), "production": ("Carousel Production", "chief"),
            "batch": ("Carousel Production", "chief")}


def carousel_of(p: dict) -> tuple | None:
    """(key, label, planner) for a carousel row (by its ref), else None."""
    ref = str(p.get("ref") or "")
    if not ref.startswith("carousel:"):
        return None
    part = ref.split(":")[1] if ref.count(":") else ""
    if part not in CAROUSEL:                                   # carousel:test:<id> -> the stage words at the start of its title
        title = str(p.get("title") or "")
        part = next((k for k, (lab, _b) in CAROUSEL.items() if k != "batch" and title.startswith(lab)), "stage_a")
    lab, bot = CAROUSEL[part]
    return part, lab, bot


def carousel_test_ids(plans: list[dict]) -> set:
    """Live carousel Test ids: from the carousel rows (test_id) and the carousel flow's own store."""
    ids = {p.get("test_id") for p in plans if carousel_of(p) and p.get("test_id")}
    st = _load(STATE / "carousel_flow.json", {}) or {}
    for row in (st.get("lanes") or {}).values() if isinstance(st.get("lanes"), dict) else []:
        for ln in (row or {}).get("lanes") or []:
            if isinstance(ln, dict) and ln.get("test_id"):
                ids.add(ln["test_id"])
    for c in st.get("created") or []:
        if isinstance(c, dict) and (c.get("test_id") or c.get("id")):
            ids.add(c.get("test_id") or c.get("id"))
    return {i for i in ids if i}


CAROUSEL_TEST_LABEL = {"account_qualification": "Carousel baseline", "baseline": "Carousel baseline", "stage_a": "Carousel Stage A",
                       "usr_repair": "Carousel USR repair", "production": "Carousel Production", "stage_b": "Carousel Production"}


# ------------------------------------------------------------------------------------------------ decorate + estimate
def _where_plan(p: dict) -> str:
    return f"Test timeline plan {p.get('id')} (state/test_timeline.json)"


def decorate_plan(it: dict, p: dict | None) -> dict:
    """A plan row as the feed shows it everywhere (same function for the Test timeline, the Production timeline and the Calendar)."""
    p = p or {}
    m = re.search(r"@[\w.]+", str(it.get("account") or ""))
    if m:                                                      # "Scarlett Rose — @x" -> "@x" (the handle is what every view shows)
        it["account"] = m.group(0)
    cr = carousel_of(p) or carousel_of(it)
    if cr:                                                     # a carousel lane row (core/carousel_flow.py)
        key, lab, bot = cr
        it.update({"lane": "carousel", "stage_label": lab, "carousel_stage": key, "owner": bot, "owner_label": label(bot),
                   "planner": bot, "planner_label": label(bot), "planned": True, "estimate": False,
                   "by": p.get("updated_by") or p.get("created_by") or it.get("by"), "written_at": p.get("updated_at") or p.get("created_at"),
                   "ref": p.get("ref") or it.get("ref"), "cluster": p.get("cluster") or it.get("cluster"),
                   "subtitle": " · ".join(x for x in (lab, it.get("account") or "", "carousel flow") if x),
                   "kind": "carousel_batch" if key == "batch" else "carousel", "where": _where_plan(p) + " · core/carousel_flow.py",
                   "link": "#tests", "flags": []})
        return it
    o = owner_of_row(p) or owner_of_row(it) or "dashboard"
    planner = PLANNER.get(it.get("stage") or "")
    it.update({"owner": o, "owner_label": label(o), "planner": planner, "planner_label": label(planner) if planner else None,
               "planned": True, "estimate": False, "by": p.get("updated_by") or p.get("created_by") or it.get("by"),
               "written_at": p.get("updated_at") or p.get("created_at"), "ref": p.get("ref"), "cluster": p.get("cluster") or it.get("cluster"),
               "where": _where_plan(p), "link": "#tests", "flags": it.get("flags") or []})
    if planner and o != planner and o not in ("vincent", "elle"):
        it["flags"].append(f"Planned by {label(o)}; {label(planner)} plans {it.get('stage_label') or it.get('stage')}")
    return it


def _qual_item(pid: str, s: dict, du: dict, now: datetime, checked: dict) -> dict:
    created = _dt(s.get("created"))
    limit_at = (created + timedelta(days=SETUP_LIMIT_DAYS)) if created else None
    base = _hour(now)
    left = len(s.get("left") or [])
    if not left:
        ready = base
    elif limit_at and limit_at > base + timedelta(hours=12):
        ready = _hour(limit_at)
    else:                                   # over the 7-day limit (or no create date): one more day, never in the past
        ready = base + timedelta(days=1)
    cool_end = ready if s.get("cooldown_ready") else ready + timedelta(hours=COOLDOWN_H)
    first = cool_end + timedelta(days=du["prep_days"])
    last = first + timedelta(days=du["post_days"])
    decide = last + timedelta(hours=du["read_hours"])
    start = min(created, base) if created else base
    segs = [{"kind": "setup", "start": _iso(start), "end": _iso(ready), "est": True},
            {"kind": "cooldown", "start": _iso(ready), "end": _iso(cool_end), "est": True},
            {"kind": "prep", "start": _iso(cool_end), "end": _iso(first), "est": True},
            {"kind": "posting", "start": _iso(first), "end": _iso(last), "est": True},
            {"kind": "read", "start": _iso(last), "end": _iso(decide), "est": True}]
    ck = checked.get(f"rosie:account_qualification:{pid}")
    flags = [f"Rosie checked {_ict(_dt(ck.get('at')), '%b %-d %H:%M')} ICT: no date yet" + (f" ({ck['notes']})" if ck.get("notes") else "")] \
        if ck else ["No plan from Rosie yet"]
    hold = s.get("hold")
    card = s.get("planned_card") or {}
    prog = f"setup {s['done']}/{s['total']}" if s.get("total") else f"setup: {left} left"
    return {"id": f"est-qual-{pid}", "source": "estimate", "kind": "estimate", "estimate": True, "planned": False, "test_id": None,
            "plan_id": None, "title": s.get("handle") or pid, "profile_id": pid, "account": s.get("handle"),
            "subtitle": " · ".join(x for x in ("Qualification", "system estimate", prog, f"day {s['day']} of {SETUP_LIMIT_DAYS}" if s.get("day") else "",
                                                "held by " + str(hold.get("by") or "Elle") if hold else "") if x),
            "stage": "account_qualification", "stage_label": "Qualification", "status": "estimate", "projected": True,
            "start": _iso(start), "end": _iso(decide), "first_post": _iso(first), "last_post": _iso(last), "decide_at": _iso(decide),
            "ready_at": _iso(ready), "test_start": _iso(cool_end), "segments": segs, "durations": du, "resizable": False,
            "milestones": [{"kind": "decide", "at": _iso(decide), "label": "Decide (estimate)"}],
            "owner": "rosie", "owner_label": "Rosie", "planner": "rosie", "planner_label": "Rosie", "flags": flags,
            "setup": {k: s.get(k) for k in ("done", "total", "day", "limit_days", "over_limit", "left", "cooldown_ready", "owner", "as_of")},
            "hold": hold, "cluster": card.get("cluster_id"), "cluster_note": (f"auto pick {card.get('cluster_id')} (review at Produce)"
                                                                                 if card.get("cluster_id") else None),
            "basis": (f"System estimate: setup done by the {SETUP_LIMIT_DAYS}-day limit ({_ict(ready)}), {COOLDOWN_H} h cooldown, then the "
                      f"default Test clock (prep {du['prep_days']} d, posting {du['post_days']} d, read {du['read_hours']} h). Gate: "
                      "fresh_accounts.require_ready; the planned card turns real by itself when the checklist is done (auto_tests)."),
            "next": "Rosie plans the date: PLAN_ROW qualification <account> YYYY-MM-DD", "link": "#tests",
            "where": "System estimate (core/plan_feed.py) from state/setup_watch.json + state/auto_tests.json"}


def _stage_a_item(pid: str, handle: str, after: datetime, basis_src: str, du: dict, checked: dict) -> dict:
    start = _hour(after) + timedelta(hours=1)       # the hourly auto_tests run makes the Stage A card after a pass
    first = start + timedelta(days=du["prep_days"])
    last = first + timedelta(days=du["post_days"])
    decide = last + timedelta(hours=du["read_hours"])
    ck = checked.get(f"strategist:stage_a:{pid}")
    flags = [f"Strategist checked {_ict(_dt(ck.get('at')), '%b %-d %H:%M')} ICT: no date yet" + (f" ({ck['notes']})" if ck.get("notes") else "")] \
        if ck else ["No plan from Strategist yet"]
    return {"id": f"est-stagea-{pid}", "source": "estimate", "kind": "estimate", "estimate": True, "planned": False, "test_id": None,
            "plan_id": None, "title": handle or pid, "profile_id": pid, "account": handle,
            "subtitle": "Stage A · system estimate · after " + basis_src, "stage": "stage_a", "stage_label": "Stage A",
            "status": "estimate", "projected": True, "start": _iso(start), "end": _iso(decide), "first_post": _iso(first),
            "last_post": _iso(last), "decide_at": _iso(decide), "test_start": _iso(start),
            "segments": [{"kind": "prep", "start": _iso(start), "end": _iso(first), "est": True},
                         {"kind": "posting", "start": _iso(first), "end": _iso(last), "est": True},
                         {"kind": "read", "start": _iso(last), "end": _iso(decide), "est": True}],
            "durations": du, "resizable": False, "milestones": [{"kind": "decide", "at": _iso(decide), "label": "Decide (estimate)"}],
            "owner": "strategist", "owner_label": "Strategist", "planner": "strategist", "planner_label": "Strategist", "flags": flags,
            "cluster": None, "cluster_note": "auto-picked when the card is made (top-ranked cluster; tester account, R-TESTER)",
            "basis": ("System estimate: the Autopilot makes a Stage A card for a qualified account with no Stage A / Production "
                      "(core/auto_tests.py, hourly), cluster auto-picked (state/cluster_choices.json); then the default Test clock."),
            "next": "Strategist plans it: PLAN_ROW stage_a <account> YYYY-MM-DD cluster=Cx", "link": "#tests",
            "where": "System estimate (core/plan_feed.py) from the Qualification date + core/auto_tests.py's Stage A rule"}


def _qualified_without_stage_a() -> list[dict]:
    try:
        import account_stage as AS
        return [r for r in AS.build().get("accounts") or [] if r.get("stage") == "qualified"]
    except Exception:  # noqa: BLE001
        return []


def apply(items: list[dict], plans: list[dict], now: datetime | None = None) -> tuple[list[dict], list[dict], dict]:
    """test_timeline._view's items (tests + plan rows) -> (items with plan rows decorated and superseded rows dropped,
    estimates, planners). Real clocks always win: an open Test of the same account + stage hides a plan row / estimate."""
    now = now or _now()
    by_id = {p.get("id"): p for p in plans}
    car_tests = carousel_test_ids(plans)          # a carousel Test is its own lane: never an open Reel Test of that stage
    open_tests = {(i.get("profile_id"), i.get("stage")) for i in items
                  if i.get("source") == "test" and i.get("status") in OPEN and (i.get("test_id") or i.get("id")) not in car_tests}
    out, superseded = [], []
    for it in items:
        if it.get("source") == "plan":
            p = by_id.get(it.get("plan_id")) or {}
            if (not p.get("test_id") and not carousel_of(p) and it.get("stage") in ("account_qualification", "stage_a")
                    and (it.get("profile_id"), it.get("stage")) in open_tests):   # Production runs on: a COS row is never superseded
                superseded.append(it.get("id"))
                continue
            decorate_plan(it, p)
        elif it.get("source") == "test":
            it.setdefault("owner", None)
            it["planned"], it["estimate"] = False, False
            it.setdefault("link", "#tests")
            it.setdefault("where", f"Test {it.get('test_id')} (live clock)")
            if (it.get("test_id") or it.get("id")) in car_tests:
                lab = CAROUSEL_TEST_LABEL.get(it.get("stage") or "", "Carousel test")
                it.update(lane="carousel", stage_label=lab,
                          subtitle=" · ".join(x for x in [lab] + str(it.get("subtitle") or "").split(" · ")[1:] if x))
        out.append(it)
    du = _durations()
    checked = _checked()
    setup = setup_accounts(now)
    planned_rows = {(i.get("profile_id"), i.get("stage")): i for i in out if i.get("source") == "plan" and i.get("lane") != "carousel"}
    estimates = []
    qual_end: dict = {}
    for i in out:                       # open Qualification Tests and Rosie's rows give Stage A its start
        if i.get("lane") == "carousel":
            continue
        if i.get("stage") == "account_qualification" and (i.get("source") == "plan" or i.get("status") in OPEN):
            d = _dt(i.get("decide_at") or i.get("end"))
            if d:
                qual_end[i.get("profile_id")] = (d, "Qualification " + ("plan by " + i.get("owner_label", "?") if i.get("source") == "plan"
                                                                          else "Test decision"))
    for pid, s in sorted(setup.items(), key=lambda kv: kv[1].get("handle") or kv[0]):
        if (pid, "account_qualification") in open_tests:
            continue
        row = planned_rows.get((pid, "account_qualification"))
        if row is not None:             # Rosie (or someone) planned it: the row shows, with the setup facts on it
            row["setup"] = {k: s.get(k) for k in ("done", "total", "day", "limit_days", "over_limit", "left", "cooldown_ready", "owner", "as_of")}
            row["hold"] = s.get("hold")
            continue
        e = _qual_item(pid, s, du, now, checked)
        estimates.append(e)
        qual_end.setdefault(pid, (_dt(e["decide_at"]), "Qualification estimate"))
    handles = {**{pid: s.get("handle") for pid, s in setup.items()}, **{i.get("profile_id"): i.get("account") for i in out}}
    for pid, (d, src) in sorted(qual_end.items(), key=lambda kv: kv[1][0]):
        if not pid or (pid, "stage_a") in open_tests or (pid, "stage_a") in planned_rows:
            continue
        estimates.append(_stage_a_item(pid, handles.get(pid) or pid, d, src, du, checked))
    for r in _qualified_without_stage_a():
        pid = r.get("profile_id")
        if pid and (pid, "stage_a") not in open_tests and (pid, "stage_a") not in planned_rows and pid not in qual_end:
            estimates.append(_stage_a_item(pid, r.get("handle") or pid, now, "Setup complete -> Stage A (6 distinct ECs, zero RV2)", du, checked))
    pl = planners(plans, now)
    for e in estimates:
        e["planner_status"] = pl.get(e.get("planner") or "", {}).get("text")
    return out, estimates, {"planners": pl, "superseded": superseded}


# ------------------------------------------------------------------------------------------------ Production
def decorate_batch(it: dict, cos_rows: list[dict], now: datetime) -> dict:
    """A v247 batch row: owner COS (plans the half-week), makers Producer; + its 72 h read (est.); flagged without a COS row."""
    s, e = _dt(it.get("start")), _dt(it.get("end"))
    segs = [dict(g) for g in it.get("segments") or []]
    for g in segs:                      # the batch window is where its Reels are made AND posted (v247: an EC counts in its post window)
        if g.get("kind") == "prep":
            g.update(kind="posting", label="make + post window")
    if e and not any(g.get("kind") == "read" for g in segs):
        segs.append({"kind": "read", "start": _iso(e), "end": _iso(e + timedelta(hours=BATCH_READ_H)), "est": True})
    bid = (it.get("batch") or {}).get("id") or it.get("run_id")
    sd, ed = (s.astimezone(ICT).date() if s else None), (e.astimezone(ICT).date() if e else None)

    def covers(r):   # the COS row names this batch (ref=pb-...), or it starts inside the batch's half-week
        rs = _dt(r.get("start"))
        return (r.get("ref") and r.get("ref") == bid) or bool(rs and sd and ed and sd <= rs.astimezone(ICT).date() < ed)
    cover = [r for r in cos_rows if covers(r)]
    flags = list(it.get("flags") or [])
    open_ = it.get("status") in ("planned", "releasing", "making") and e and e > now
    if open_ and not cover:
        flags.append("No plan from COS yet for this half-week")
    b = it.get("batch") or {}
    read_end = (e + timedelta(hours=BATCH_READ_H)) if e else None
    it.update({"segments": segs, "end": _iso(read_end) if read_end else it.get("end"), "window_end": _iso(e), "read_at": _iso(read_end),
               "owner": "chief", "owner_label": "COS", "planner": "chief", "planner_label": "COS", "makers": "Producer",
               "planned": bool(cover), "estimate": False, "flags": flags, "cos_rows": [r.get("id") for r in cover],
               "link": "#tests", "where": f"Production batch {b.get('id') or it.get('run_id')} (core/production_batches.py, v247 rule)",
               "milestones": (it.get("milestones") or []) + ([{"kind": "read", "at": _iso(read_end), "label": "72 h read (est.)"}] if read_end else [])})
    return it


def production_view(out: dict, now: datetime | None = None) -> dict:
    """production_timeline.view() + the COS's production / Stage B plan rows (same items as on the Test timeline) + batch owners."""
    now = now or _now()
    try:
        import test_timeline as TL
        d = TL._read()
        live = [p for p in d.get("plans") or [] if p.get("status") != "cancelled"]
        rows = [p for p in live if (p.get("stage") or "") in ("production", "stage_b") and not carousel_of(p)]
        cos_items = [decorate_plan(TL._plan_item(p, now), p) for p in rows]
        # carousel Production batches (ref carousel:batch:*): shown here as carousel batches, never the COS's Reel half-week cover
        car_items = [decorate_plan(TL._plan_item(p, now), p) for p in live if (carousel_of(p) or ("",))[0] == "batch"]
    except Exception as exc:  # noqa: BLE001
        cos_items, car_items = [], []
        out.setdefault("notes", []).append(f"COS plan rows could not be read ({type(exc).__name__}).")
    items = []
    for it in out.get("items") or []:
        if it.get("source") == "batch":
            it = decorate_batch(it, cos_items, now)
        items.append(it)
    out["items"] = cos_items + car_items + items
    out["planners"] = planners([p for p in (_safe_plans())], now)
    out["feed"] = "core/plan_feed.py (same items as the Test timeline and the Calendar)"
    out["revision"] = hashlib.sha256(json.dumps([out["items"], out.get("no_date"), out.get("next")], sort_keys=True,
                                                default=str).encode()).hexdigest()[:16]
    return out


def _safe_plans() -> list[dict]:
    try:
        import test_timeline as TL
        return TL._read().get("plans") or []
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------------------------------------ the one feed (Calendar)
def _dashboard_process() -> bool:
    try:
        import os_cache as OC
        return bool(OC._ORIG.get("build"))
    except Exception:  # noqa: BLE001
        return False


def _build() -> dict:
    import production_timeline as PT
    import test_timeline as TL
    tl = TL.view()
    pt = PT.view()
    seen = set()
    items = []
    for it in (tl.get("items") or []) + (tl.get("estimates") or []) + [i for i in pt.get("items") or [] if i.get("source") in ("batch", "plan")]:
        if it.get("id") in seen:
            continue
        seen.add(it.get("id"))
        items.append(it)
    rev = hashlib.sha256(json.dumps(items, sort_keys=True, default=str).encode()).hexdigest()[:16]
    out = {"built_at": _now().strftime("%Y-%m-%dT%H:%M:%SZ"), "revision": rev, "items": items,
           "planners": tl.get("planners") or {}, "today": tl.get("today"),
           "rules": ("ONE feed: live Test clocks (always win), plan rows by their planner (Stage A = Strategist (6 distinct ECs, zero RV2), "
                     "Production / Stage B = COS), grey system estimates where no plan exists yet, Mon + Thu Production batches. "
                     "Read only; plans never create a Test or schedule a Reel.")}
    try:
        old = _load(SNAPSHOT, {}) or {}
        if old.get("revision") != rev or (_now() - (_dt(old.get("built_at")) or _now())).total_seconds() > 600:
            fd, tmp = tempfile.mkstemp(prefix=".plan_feed.", dir=str(STATE))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, default=str)
            os.chmod(tmp, 0o644)
            os.replace(tmp, SNAPSHOT)
    except OSError:
        pass
    return out


def feed() -> dict:
    """The one feed. In the dashboard: built in-process from the cached Test timeline (single-flight, invalidated by the same watched files), so
    /api/test-timeline, /api/production-timeline and /api/calendar/v1 hand out the same items. Elsewhere (timers, CLI): the snapshot
    the dashboard last wrote (state/plan_feed.json), built here only when there is none."""
    if _dashboard_process():
        import os_cache as OC
        return OC.cached(("plan_feed", _now().astimezone(ICT).date().isoformat()), _build, ttl=10.0, stale=0.0)   # no stale answer: the Calendar never lags the timeline
    snap = _load(SNAPSHOT, None)
    if isinstance(snap, dict) and snap.get("items") is not None:
        return snap
    return _build()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    f = _build()
    print(json.dumps({"revision": f["revision"], "items": len(f["items"]),
                      "by_source": {s: sum(1 for i in f["items"] if i.get("source") == s) for s in ("test", "plan", "estimate", "batch")},
                      "planners": {k: v["text"] for k, v in f["planners"].items()}}, indent=1))
