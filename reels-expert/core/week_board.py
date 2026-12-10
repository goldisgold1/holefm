"""Week board for the CEO (Vincent) and the COO (Elle): one place for the week, the meetings, each seat's job and today's study.

Vincent 2026-11-07 (PC Claude chat): "COO still have no idea what to do and whats her daily, and weekly, and monthly job, when she press
on study she doesnt know what she should study, and when she click on her COO dashboard she still doesnt know what her week look like.
we need a week board for both ceo and coo as well, showing meetings and any due meeting how do we manage it it seems like all over the
place rn" + "use /ui-ux-pro-max".

Read-only. Nothing new is stored: it joins what already runs the week.
  state/day_plans.json + day_checkins.json + the board card states   (core/day_planner.py: the blocks of each day and their ticks)
  state/week_reviews.json                                              (core/week_scorecard.py: Monday / Thursday / Friday held)
  state/system_cards.json + study_reads.json                           (core/how_we_work.py: role + loop cards, study reads + check)
Future days use CADENCE below, which mirrors day_planner.blocks_for / build (same ids, minutes, 14:30 ICT shared afternoon). If you change
a weekly / monthly block there, change it here too (test_week_board.py compares them on the stored plans).
Dashboard: GET /api/myweek/v1 -> view(); UI assets/hole/hf-myweek.js (+ .css), under the Today line on Conquer CEO / COO (merge-1107).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
AFTERNOON = "14:30"
AFTERNOON_ORDER = ("w-review", "w-pulse", "w-creators", "w-cleanup", "w-accounts", "m-review")
SHARED = ("w-review", "w-pulse", "w-accounts", "m-review")
CHECK_AT = "10:00"   # Vincent Dec 2 2026: "11. 10am" (21:00 fell in his sleep)
REVIEW_KIND = {"w-review": "monday", "w-pulse": "thursday", "w-accounts": "friday"}
WD = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

# ------------------------------------------------------------------------------------------------ the two seats
ROLES = {
    "Vincent": {
        "seat": "CEO · Visionary", "owner": "ceo", "card": "0.2",
        "mission": "Set direction and remove the bottleneck: decisions, sources, money and rules. The COS and the bots carry the rest.",
        "hours": "About 1 h a day: 09:00–10:00 + 14:00–14:30 ICT, plus the meetings",
        "daily": [
            {"id": "decide", "title": "Decide", "minutes": 15, "what": "Answer each question waiting on you (or let it take its default).",
             "done": "Needs you is empty"},
            {"id": "source", "title": "Source", "minutes": 20, "what": "Add creator handles where a cluster is short, on the Sourcing page (Creators -> Add).",
             "done": "the handles are added (they start scraping by themselves)"},
            {"id": "unblock", "title": "Unblock", "minutes": 15, "what": "Move your top red: fix it, or hand it on with a default.",
             "done": "the red moves"},
            {"id": "study", "title": "Study", "minutes": 10, "what": "Read today's system card (Study tab).", "done": "card read"},
            {"id": "checkin", "title": "Check-in", "minutes": 5, "what": "Tick today's blocks and write one blocker line.",
             "done": "check-in saved"},
        ],
        "numbers": ["handles per Production cluster (target 10)", "new Stage A creators (5–10 a week)", "questions answered or defaulted",
                    "NET vs this month's target"],
    },
    "Elle": {
        "seat": "COO · Integrator", "owner": "coo", "card": "0.2",
        "mission": "Make the plan happen and keep ops healthy: accounts, approvals and quality. You run the weekly meetings and hold the "
                   "team (Rosie, the COS) to it.",
        "hours": "About 2 h a day: 10:00–12:00 ICT, plus the meetings",
        "daily": [
            {"id": "ops", "title": "Ops with Rosie", "minutes": 60,
             "what": "Go through Rosie's list together: setup items, logins, phone reads, spare accounts.",
             "done": "every account is live or has its next step written down"},
            {"id": "approvals", "title": "Approvals", "minutes": 20, "what": "Approve or reject Stories, carousels and questions waiting on you.",
             "done": "nothing waits on you (within 24 h)"},
            {"id": "qc", "title": "Quality check", "minutes": 20,
             "what": "Watch the 3 newest posted Reels against Brand Core BC-01 (identity, US feel, no foreign tells).",
             "done": "any drift written in the check-in drift line (it becomes a COS card)"},
            {"id": "study", "title": "Study", "minutes": 15, "what": "Read today's system card (Study tab).", "done": "card read"},
            {"id": "checkin", "title": "Check-in", "minutes": 5, "what": "Tick today's blocks, one blocker line, any quality drift.",
             "done": "check-in saved"},
        ],
        "numbers": ["accounts live + spares ready", "setup days per new account", "Reels vs plan", "posts on time",
                    "approval turnaround (under 24 h)", "account health"],
    },
}

# weekly / monthly blocks, as day_planner.blocks_for makes them (weekday 0 = Monday; "first" = the 1st of the month)
CADENCE = [
    {"id": "w-opsnum", "when": 0, "who": {"Elle": 15}, "title": "Ops numbers for the review",
     "what": "Check the prefilled numbers (accounts, setup days, Reels vs plan, posts on time, health, approval turnaround) and write one "
             "line on what moved.", "done": "numbers checked, one line ready for the review", "link": "week", "prep_for": "w-review"},
    {"id": "w-review", "when": 0, "who": {"Vincent": 30, "Elle": 30}, "title": "Weekly review", "lead": "Elle",
     "what": "Last week vs target: the input scorecard, reds, one fix each.", "link": "week"},
    {"id": "w-creators", "when": 1, "who": {"Vincent": 45}, "title": "New creators for Stage A",
     "what": "Add 5–10 OnlyFans / Fanvue / adult / influencer creators as 'New creator (Stage A)' on the Sourcing page (Creators -> Add).",
     "done": "5–10 handles added", "link": "sourcing"},
    {"id": "w-pulse", "when": 3, "who": {"Vincent": 15, "Elle": 30}, "title": "Pulse", "lead": "Elle",
     "what": "Mid-week check: Reels vs plan, weeks of supply per cluster, accounts, blockers.", "link": "week"},
    {"id": "w-cleanup", "when": 4, "who": {"Vincent": 30}, "title": "Handle cleanup",
     "what": "Replace the handles flagged quiet or failing on the Sourcing page (Creators).", "done": "flagged handles replaced",
     "link": "sourcing"},
    {"id": "w-accounts", "when": 4, "who": {"Vincent": 30, "Elle": 30}, "title": "Account plan", "lead": "Elle",
     "what": "Next week's accounts and spares.", "link": "week"},
    {"id": "m-review", "when": "first", "who": {"Vincent": 90, "Elle": 90}, "title": "Monthly review", "lead": "Vincent",
     "what": "Money close, the scale lever, clusters to scale or kill, next month's OKRs, handle ranking.", "link": "week"},
]

# how each meeting runs (from system cards 0.4 + 0.5 and the Week page); "prep" = who brings what
MEETINGS = {
    "w-review": {
        "cadence": "Every Monday", "where": "Week page (Run the review)", "link": "week",
        "who": "Vincent + Elle", "lead": "Elle runs it",
        "prep": [["Elle", "Ops numbers (15 min before, on her Monday plan)"], ["Vincent", "Skim the red list; bring one fix idea"],
                 ["COS", "Prepares the scorecard, the issues list and What changed"]],
        "agenda": ["Input scorecard: 10 inputs + service levels, green / yellow / red",
                   "Each red goes on the issues list: identify the root cause, discuss, solve with an owner and a default",
                   "One fix: Vincent submits it; it applies in the next Monday 06:00 ICT window",
                   "What changed + the 5-question check (both)"],
        "done": "Lessons approved (or left to default), one fix picked, the check taken",
        "close": "Press 'Review done' on the Week page (or tick the block on Today)",
    },
    "w-pulse": {
        "cadence": "Every Thursday", "where": "Week page", "link": "week",
        "who": "Vincent + Elle", "lead": "Elle leads",
        "prep": [["Elle", "Reels vs plan and the blockers from Rosie and the COS"], ["Vincent", "Nothing: listen, decide where asked"]],
        "agenda": ["Reels made vs plan per cluster", "Weeks of source supply per cluster", "Accounts: live, in setup, spares",
                   "Blockers: each one gets an owner and a COS card"],
        "done": "You know which cluster is behind and who fixes it; every blocker has an owner and a COS card",
        "close": "Press 'Pulse done' on the Week page (or tick the block on Today)",
    },
    "w-accounts": {
        "cadence": "Every Friday", "where": "Week page", "link": "week",
        "who": "Vincent + Elle", "lead": "Elle leads",
        "prep": [["Elle", "Account pipeline: live, in setup, spares, logins needed"], ["Vincent", "How many accounts next week needs"]],
        "agenda": ["Next week's accounts (which ones post)", "Spares ready for each live account", "Accounts to retire or replace"],
        "done": "Next week's account list + spares agreed",
        "close": "Press 'Account plan done' on the Week page (or tick the block on Today)",
    },
    "m-review": {
        "cadence": "The 1st of every month", "where": "Week page + the goals banner", "link": "week",
        "who": "Vincent + Elle", "lead": "Vincent leads",
        "prep": [["Elle", "Account pipeline, spares, ops cost + quality for the month"], ["COS", "Brings the scale-lever card and the month's NET"]],
        "agenda": ["Money close: the month's NET against its signed target", "Pick one scale lever (with a default)",
                   "Scale or kill each cluster on its returns", "Rank handles by yield; cut the weakest", "Elle: account pipeline, spares, ops cost + quality",
                   "Write next month's OKRs"],
        "done": "The month's decisions written down: lever, clusters, OKRs, handles to cut, accounts + spares",
        "close": "Tick the block on Today",
    },
}

_CACHE = {"key": None, "at": 0.0, "data": None}
_LOCK = threading.Lock()


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _mtime(name: str) -> float:
    try:
        return (STATE / name).stat().st_mtime
    except OSError:
        return 0.0


def _hm(t: str) -> datetime:
    return datetime.strptime(t, "%H:%M")


def _cadence_for(day: date) -> dict:
    """{person: [block]} of the weekly / monthly blocks on this day, timed like day_planner.build (shared ones in the same slot)."""
    rows = [c for c in CADENCE if c["when"] == day.weekday() or (c["when"] == "first" and day.day == 1)]
    t, at = _hm(AFTERNOON), {}
    for bid in AFTERNOON_ORDER:
        mins = [m for c in rows if c["id"] == bid for m in c["who"].values()]
        if mins:
            at[bid] = (t, t + timedelta(minutes=max(mins)))
            t += timedelta(minutes=max(mins))
    out = {p: [] for p in ROLES}
    for c in rows:
        for p, mins in c["who"].items():
            if c["id"] in at:
                s = at[c["id"]][0]
                e = s + timedelta(minutes=mins)
            else:   # w-opsnum: right after Elle's morning window, before the review
                s = _hm("11:30")
                e = s + timedelta(minutes=mins)
            out[p].append({"id": c["id"], "start": s.strftime("%H:%M"), "end": e.strftime("%H:%M"), "minutes": mins,
                           "title": c["title"], "lead": c.get("lead"), "link": c.get("link")})
    return out


def _week(now: datetime) -> tuple[date, list[date]]:
    loc = now.astimezone(ICT)
    mon = (loc - timedelta(days=loc.weekday())).date()
    return loc.date(), [mon + timedelta(days=i) for i in range(7)]


def _card_states(ids: list[str]) -> dict:
    try:
        import day_planner as DP
        return DP._card_states(ids)
    except Exception:  # noqa: BLE001  the board still shows the plan without card states
        return {}


def _study_card(cards: list, plans: dict, person: str, today: date) -> dict | None:
    blocks = ((plans.get("days") or {}).get(today.isoformat()) or {}).get(person) or []
    sid = next((str(b.get("subject") or "").split(":", 1)[1] for b in blocks if b.get("id") == "study"
                and str(b.get("subject") or "").startswith("study:")), None)
    if not sid:
        seen = set(((plans.get("study") or {}).get(person)) or [])
        nxt = next((c for c in cards if c.get("id") not in seen), None)
        sid = nxt.get("id") if nxt else None
    return next((c for c in cards if c.get("id") == sid), None)


def _short(s, n=320) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def build(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    today, days = _week(now)
    plans = _load("day_plans.json", {}) or {}
    checks = _load("day_checkins.json", {}) or {}
    reviews = ((_load("week_reviews.json", {}) or {}).get("weeks") or {})
    y, w, _ = days[0].isocalendar()
    wk_iso = f"{y}-W{w:02d}"
    held_kinds = reviews.get(wk_iso) or {}
    stored = {d.isoformat(): ((plans.get("days") or {}).get(d.isoformat()) or {}) for d in days}
    ids = [b.get("card") for day in stored.values() for bl in day.values() for b in bl if b.get("card")]
    states = _card_states(ids)
    cards = (_load("system_cards.json", {}) or {}).get("cards") or []
    cards = cards if isinstance(cards, list) else list(cards.values())
    now_hm = now.astimezone(ICT).strftime("%H:%M")

    def status(d: date, start: str, end: str, done: bool) -> str:
        if done:
            return "done"
        if d < today:
            return "missed"
        if d == today:
            if end and now_hm >= end:
                return "late"
            if start and start <= now_hm < (end or "24:00"):
                return "now"
            return "due"
        return "upcoming"

    people = {}
    for person, role in ROLES.items():
        week_days, meet_rows = [], []
        for d in days:
            key = d.isoformat()
            blocks = stored[key].get(person)
            ticks = (((checks.get(key) or {}).get(person) or {}).get("blocks")) or {}
            items, routine = [], {"n": 0, "done": 0, "minutes": 0, "names": []}
            if blocks:   # a real plan exists for this day
                source = "plan"
                for b in blocks:
                    bid = b.get("id") or ""
                    done = states.get(b.get("card")) == "done" or ticks.get(bid) is True
                    if bid in REVIEW_KIND and held_kinds.get(REVIEW_KIND[bid]):
                        done = True
                    if bid.startswith(("w-", "m-")):
                        items.append({"id": bid, "start": b.get("start"), "end": b.get("end"), "minutes": b.get("minutes"),
                                      "title": str(b.get("title") or "").split(":")[0].split(" (")[0] if bid in MEETINGS else b.get("title"),
                                      "meeting": bid in MEETINGS, "shared": bid in SHARED, "status": status(d, b.get("start"), b.get("end"), done),
                                      "link": b.get("link")})
                    elif bid == "checkin":
                        continue
                    else:
                        routine["n"] += 1
                        routine["done"] += 1 if done else 0
                        routine["minutes"] += int(b.get("minutes") or 0)
                        routine["names"].append(str(b.get("title") or "").split(":")[0])
            else:
                source = "cadence" if d >= today else "none"
                for c in _cadence_for(d)[person]:
                    done = bool(c["id"] in REVIEW_KIND and held_kinds.get(REVIEW_KIND[c["id"]]))
                    items.append({**c, "meeting": c["id"] in MEETINGS, "shared": c["id"] in SHARED,
                                  "status": status(d, c["start"], c["end"], done) if source == "cadence" or done else "not_tracked"})
                if source == "cadence":
                    for r in role["daily"]:
                        if r["id"] != "checkin":
                            routine["n"] += 1
                            routine["minutes"] += r["minutes"]
                            routine["names"].append(r["title"])
            items.sort(key=lambda x: x.get("start") or "")
            week_days.append({"date": key, "wd": WD[d.weekday()], "day": d.day, "month": d.strftime("%b"), "today": d == today,
                              "past": d < today, "source": source, "items": items, "routine": routine, "checkin": CHECK_AT})
            for it in items:
                if it.get("meeting"):
                    meet_rows.append({**it, "date": key, "wd": WD[d.weekday()], "day": d.day, "month": d.strftime("%b")})
        # next meeting (today or later, not done) and anything missed this week
        upcoming = [m for m in meet_rows if m["status"] in ("now", "due", "upcoming", "late")]
        nxt = upcoming[0] if upcoming else None
        if not nxt:   # nothing left this week: the first one next week
            for i in range(1, 8):
                d = days[-1] + timedelta(days=i)
                rows = [c for c in _cadence_for(d)[person] if c["id"] in MEETINGS]
                if rows:
                    c = rows[0]
                    nxt = {**c, "meeting": True, "date": d.isoformat(), "wd": WD[d.weekday()], "day": d.day, "month": d.strftime("%b"),
                           "status": "upcoming"}
                    break
        if nxt:
            dd = date.fromisoformat(nxt["date"])
            nxt = {**nxt, "in_days": (dd - today).days}
        meetings = []
        for mid, spec in MEETINGS.items():
            c = next(x for x in CADENCE if x["id"] == mid)
            if person not in c["who"]:
                continue
            this = [m for m in meet_rows if m["id"] == mid]
            # the next date this meeting is due (this week's if still open, else the next one)
            nd = None
            for i in range(0, 40):
                d = today + timedelta(days=i)
                if (c["when"] == d.weekday() or (c["when"] == "first" and d.day == 1)):
                    if d == today and this and this[-1]["status"] == "done":
                        continue
                    nd = d
                    break
            slot = next((b for b in _cadence_for(nd)[person] if b["id"] == mid), None) if nd else None
            meetings.append({"id": mid, "title": c["title"], "minutes": c["who"][person], **spec,
                             "this_week": [{"date": m["date"], "wd": m["wd"], "status": m["status"], "start": m.get("start")} for m in this],
                             "next": ({"date": nd.isoformat(), "wd": WD[nd.weekday()], "day": nd.day, "month": nd.strftime("%b"),
                                       "start": slot and slot["start"], "end": slot and slot["end"], "in_days": (nd - today).days} if nd else None)})
        weekly = [{"day": ("1st of the month" if c["when"] == "first" else WD[c["when"]]), "title": c["title"], "minutes": c["who"][person],
                   "what": c["what"], "lead": c.get("lead"), "meeting": c["id"] in MEETINGS, "id": c["id"],
                   "done": c.get("done") or (MEETINGS.get(c["id"]) or {}).get("done")}
                  for c in CADENCE if person in c["who"] and c["when"] != "first"]
        monthly = [{"day": "1st of the month", "title": c["title"], "minutes": c["who"][person], "what": c["what"], "lead": c.get("lead"),
                    "meeting": True, "id": c["id"], "done": (MEETINGS.get(c["id"]) or {}).get("done")}
                   for c in CADENCE if person in c["who"] and c["when"] == "first"]
        # study
        sc = _study_card(cards, plans, person, today)
        hist = list(((plans.get("study") or {}).get(person)) or [])
        order = [c for c in cards if c.get("id") not in set(hist) and (not sc or c.get("id") != sc.get("id"))][:6]
        reads = _load("study_reads.json", {}) or {}
        try:
            import how_we_work as HW
            wkey = HW.week_key(now)
        except Exception:  # noqa: BLE001
            wkey = None
        mine = ((reads.get(wkey) or {}).get(person) or {}) if wkey else {}
        q = mine.get("quiz") or {}
        study = {
            "card": ({"id": sc.get("id"), "name": sc.get("name"), "why": _short(sc.get("intention"), 240), "now": _short(sc.get("now"), 420),
                      "inputs": (sc.get("inputs") or [])[:5], "outputs": _short(sc.get("outputs"), 220), "owners": (sc.get("owners") or [])[:3],
                      "link": f"how/systems/{sc.get('id')}"} if sc else None),
            "minutes": next((r["minutes"] for r in role["daily"] if r["id"] == "study"), 15),
            "steps": ["Open the card and read 'Why' and 'How it works now'",
                      "Find your part: what you put in, what comes out, who owns it",
                      "Say it back in one line in your check-in (optional), then tick Study on Today"],
            "week": {"read": bool(mine.get("read_at")), "quiz": ({"score": q.get("score"), "of": q.get("of")} if q else None),
                     "link": "how/changed"},
            "path": [{"id": c.get("id"), "name": c.get("name")} for c in order],
            "done_count": len(set(hist)), "total": len(cards),
        }
        people[person] = {
            "role": {k: role[k] for k in ("seat", "mission", "hours", "numbers", "card")} | {"daily": role["daily"], "weekly": weekly,
                                                                                               "monthly": monthly},
            "days": week_days, "meetings": meetings, "next": nxt,
            "missed": [m for m in meet_rows if m["status"] == "missed"],
            "study": study,
        }
    sun = days[-1]
    label = f"{days[0]:%b} {days[0].day} – {sun:%b} {sun.day}" if days[0].month != sun.month else f"{days[0]:%b} {days[0].day}–{sun.day}"
    return {"week": wk_iso, "label": label, "today": today.isoformat(), "now_ict": now_hm, "people": people,
            "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}


def view(person: str | None = None, max_age_s: int = 60) -> dict:
    """Cached for a minute, and rebuilt at once when a plan, tick, review, card or the board changes."""
    key = tuple(_mtime(n) for n in ("day_plans.json", "day_checkins.json", "week_reviews.json", "system_cards.json",
                                     "study_reads.json", "work_planning.json"))
    with _LOCK:
        if _CACHE["data"] is None or _CACHE["key"] != key or time.time() - _CACHE["at"] > max_age_s:
            _CACHE.update(data=build(), key=key, at=time.time())
        data = _CACHE["data"]
    return {**data, "person": person}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    print(json.dumps(build(), indent=1, ensure_ascii=False)[:20000])
