"""Daily MITs: ONE list of today's 3 MITs per person, owned by a planner bot (PC Claude 2026-11-08, tag daily-mits-1108, rule
R-DAILY-MITS).

Owner words, Vincent 2026-11-08, looking at his Daily Planner ("Today's MITs: No MITs on Vincent's Self list today"): "why is today
mit not planned itself? did the COS miss it and Rosie miss it?" Nobody owned daily MITs. Now the Chief of Staff (bot `chief`) owns
Vincent's and Rosie (bot `rosie`) owns Elle's, the same split as R-PLAN-TIMES.

THE LIST   = the person's own Self priorities with tier MIT on that day (Self db_tasks priority "mit", scheduled that day). One list
             everywhere: the Daily Planner top 3 and its "Today's MITs" panel (/api/warmap/v2/today), the War Map Month tab, Self's
             HUD and Self calendar. Written through the War Map v2 path (core/war_map_v2.py bot_mit_save / day_mit_tasks -> Self's
             own API as that person, core/self_link.py). Each MIT hole.fm writes carries holefmMitBy "COS" | "Rosie" plus
             holefmMitText / holefmMitWhy / holefmMitSlot, so a MIT the person set, edited or ticked is told apart and never touched.
MORNING    with the 06:30 ICT day plan (core/day_planner.py plan(); its 10-min refresh catches up if Self was down): when the person
             has NO MIT for today, hole.fm proposes up to 3 and writes them (by "COS" / "Rosie"). Sources, in this order, one MIT per
             subject (the URGENT sourcing item counts once, never twice):
               1 the current bottleneck once (Vincent: the R-SOURCE-URGENT source shortage, else the War Map month bottleneck stage;
                 Elle: the War Map month bottleneck when it is in her lane (S3 accounts / S6 publish), Reels waiting in Review)
               2 the week's War Map top 3 (state/war_map.json weeks, set at the Monday review), the person's items
               3 open HoleBot Decisions / blockers that hold the line: high first, then ones tied to a system-map stage that waits on
                 Vincent / Elle or is broken (core/bottleneck.py)
               4 Elle only: the source shortage (R-ADD-SOURCES: she adds creators too)
               5 items of the COS's week plan line (goals_plan.json week_notes) that name the person
               6 Vincent only: the War Map month bottleneck stage when not covered yet; then any other open decision of theirs
             Never a Study card, a routine step (check-in, quality check, open the planner, workout, sleep) or a card that only waits
             on someone else. Fewer than 3 good ones = fewer MITs (never padding). The person already has any MIT for today = hole.fm
             writes nothing that morning.
THE BOT    changes them with ONE line in any wake_ack note, read every 5 min by the reels-plan-times timer (like PLAN_TIMES):
               MITS <Vincent|Elle> <YYYY-MM-DD|today|tomorrow> 1=<text> 2=<text> 3=<text>
             Only the COS for Vincent, only Rosie for Elle. A slot replaces that slot only (send `2=<text>` alone to change MIT 2).
             The ack note keeps 200 characters, so keep each MIT short (~50 characters); a slot cut off by that limit is refused.
             Never more than 3 MITs a day; a MIT the person set, edited or ticked is kept as it is.
READ BACK  state/daily_mits.json (synced to HoleBot Shared/holefm-sync/state/daily_mits.json): per day and person the slots, who set
             them and why, the morning result, and every saved / refused line with the reason. state/day_plan.md lists them too.
CLI: python -m core.daily_mits propose [--person P] [--date D] | morning [--date D] [--force] [--dry] | apply [--dry] | show
     | set --person P --date D [--by COS] --m1 "..." [--m2 "..."] [--m3 "..."]
No model call. UNPINNED."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
INPUT = ROOT / "state"                                                     # read-only inputs (wake acks, plans, War Map files)
STATE = Path(os.environ.get("DAILY_MITS_STATE_DIR") or INPUT)             # tests: a temp dir for the ledger
FILE = STATE / "daily_mits.json"
LOCK = STATE / ".daily_mits.lock"
WAKE = Path(os.environ.get("DAILY_MITS_WAKE") or (INPUT / "wake_items.json"))
ICT = ZoneInfo("Asia/Bangkok")
RULE = "R-DAILY-MITS"
WORDS = ('Vincent 2026-11-08 (PC Claude chat, looking at "No MITs on Vincent\'s Self list today"): "why is today mit not planned '
         'itself? did the COS miss it and Rosie miss it?"')
WHO = {"Vincent": "chief", "Elle": "rosie"}       # one planner bot per person, no cross-fallback (as R-PLAN-TIMES)
BY = {"Vincent": "COS", "Elle": "Rosie"}
ROLE = {"Vincent": "ceo", "Elle": "coo"}
AUTO_AT = "06:30"
MAX = 3
TXT_MAX = 160
NOTE_CAP = 200                                    # core/wake_dispatch.ack keeps 200 characters of a note
ELLE_STAGES = ("S3", "S6")                        # her ops lane on the system map: accounts, publish
HOT = ("broken", "vincent")                       # system-map stage states that hold the line on a person
ROUTINE = re.compile(r"\b(study|check-?in|quality check|open the daily planner|workout|sleep|wake up|breakfast|lunch|dinner)\b", re.I)
WAITS_ELSEWHERE = re.compile(r"\bWAITING on\b", re.I)
RX = re.compile(r"\bMITS\s+(vincent|elle)\s+(\d{4}-\d{2}-\d{2}|today|tomorrow)\b([^\n]*)", re.I)
SLOT = re.compile(r"(?:^|\s)([1-3])\s*=\s*(.*?)(?=\s+[1-3]\s*=|\s*$)")
_WM: dict = {"mod": None}                         # tests swap in a fake Self


def _wm():
    if _WM["mod"] is None:
        import war_map_v2 as WM
        _WM["mod"] = WM
    return _WM["mod"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ict(d: datetime) -> datetime:
    return d.astimezone(ICT)


def _txt(v, n: int = TXT_MAX) -> str:
    return " ".join(str(v or "").split())[:n].strip()


def _rd(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------------------------------------ ledger
def load() -> dict:
    d = _rd(FILE, {})
    return d if isinstance(d, dict) else {}


def _save(d: dict) -> None:
    d.update(v=1, rule=RULE, words=WORDS, updated_at=_iso())
    d["days"] = dict(sorted((d.get("days") or {}).items())[-21:])
    d["log"] = (d.get("log") or [])[-300:]
    d["seen"] = sorted(set(d.get("seen") or []))[-500:]
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".daily_mits.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, FILE)


class _Lock:
    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def _led(d: dict, day: str, person: str) -> dict:
    return d.setdefault("days", {}).setdefault(day, {}).setdefault(person, {"by": BY[person], "bot": WHO[person], "slots": {}})


def _log(d: dict, line: dict) -> None:
    d["log"] = (d.get("log") or []) + [{"at": _iso(), **line}]


# ------------------------------------------------------------------------------------------------ Self (through war_map_v2)
def _slot(t: dict) -> int | None:
    try:
        n = int(t.get("holefmMitSlot") or 0)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= MAX else None


def _state(person: str, day: str, d: dict | None = None) -> dict:
    """The person's MIT-tier tasks that day, split into the bot's open, unedited slots and everything else (kept as it is). The
    Self record itself says whose it is (holefmMitBy / holefmMitSlot / holefmMitText), so a write whose answer timed out still
    counts as the bot's."""
    tasks = _wm().day_mit_tasks(person, day)
    bot, own = {}, []
    for t in tasks:
        n = _slot(t)
        unedited = t.get("holefmMitBy") == BY[person] and _txt(t.get("title"), 200) == _txt(t.get("holefmMitText"), 200)
        if n and n not in bot and unedited and str(t.get("status") or "") not in ("Done", "Completed"):
            bot[n] = t
        else:
            own.append(t)
    return {"tasks": tasks, "bot": bot, "own": own}


def _sync_slots(led: dict, st: dict) -> None:
    """The ledger's slots follow what Self holds (read-back for the bots)."""
    slots = led.setdefault("slots", {})
    for n, t in st["bot"].items():
        old = slots.get(str(n)) or {}
        if old.get("id") != t.get("id") or old.get("text") != _txt(t.get("title"), 200):
            slots[str(n)] = {"id": t.get("id"), "text": _txt(t.get("title"), 200), "why": _txt(t.get("holefmMitWhy"), 300),
                             "src": old.get("src") if old.get("id") == t.get("id") else "self", "at": _iso()}


STALE_AUTO_PATTERNS = (
    "add 20 new creators on sourcing",
)


def _norm_mit_title(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip()).lower()


def _is_unedited_bot_mit(t: dict, person: str) -> bool:
    if t.get("holefmMitBy") != BY[person]:
        return False
    title = _txt(t.get("title"), 200)
    return bool(title) and title == _txt(t.get("holefmMitText"), 200)


def _archive_bot_task(person: str, t: dict, wm=None) -> bool:
    """Archive one unedited bot MIT in Self (and remove its linked Calendar event so Calendar sync cannot resurrect it)."""
    tid = str(t.get("id") or "")
    if not tid:
        return False
    wm = wm or _wm()
    if hasattr(wm, "archive_mit_task"):
        wm.archive_mit_task(person, t)
        return True
    import self_link as SL
    member_ok = bool(wm._as_member(person)) if hasattr(wm, "_as_member") else (person != "Vincent")
    try:
        # removeCalendar=True removes any synced Google Calendar event and sets archived=True in Self.
        SL.rpc(person, "planning:archive-task", tid, True, timeout=60, member_ok=member_ok)
    except Exception:  # noqa: BLE001  Calendar API temporarily disconnected: detach from schedule + mark Archived
        clean = {k: v for k, v in t.items() if k not in ("recordId", "databaseId", "workspaceId", "values", "createdAt", "updatedAt", "archived")}
        SL.rpc(person, "planning:save-task", {**clean, "status": "Archived", "scheduledStart": None, "scheduledEnd": None}, timeout=60, member_ok=member_ok)
    if hasattr(wm, "_mits_changed"):
        wm._mits_changed(person)
    return True


def _prior_bot_clones(person: str, day: str, titles: set[str]) -> list[dict]:
    """Open, unedited bot-created MITs to retire before writing today's bot MITs:
    - Any prior-day (< day) clone matching `titles` or a retired stale auto-MIT pattern
    - Any older duplicate prior-day (< day) unedited bot MIT sharing the same title (keep at most newest 1)
    - Any half-archived prior-day bot MIT ghost (status='Archived' with archived=False)
    - Any extra duplicate unedited bot MIT on `day` itself sharing the same title."""
    wm = _wm()
    has_full = False
    if hasattr(wm, "prior_bot_mit_tasks"):
        rows = wm.prior_bot_mit_tasks(person, day)
        same_day_rows = []
        ghost_rows = []
    elif hasattr(wm, "_person_tasks"):
        has_full = True
        all_tasks = wm._person_tasks(person)
        rows = [t for t in all_tasks
                if t.get("priority") == "mit"
                and str(t.get("status") or "") not in ("Done", "Completed", "Archived", "Cancelled")
                and not t.get("archived")
                and str(t.get("scheduledStart") or "")[:10]
                and str(t.get("scheduledStart") or "")[:10] < day]
        same_day_rows = [t for t in all_tasks
                         if t.get("priority") == "mit"
                         and str(t.get("status") or "") not in ("Done", "Completed", "Archived", "Cancelled")
                         and not t.get("archived")
                         and str(t.get("scheduledStart") or "")[:10] == day]
        ghost_rows = [t for t in all_tasks
                      if t.get("priority") == "mit"
                      and str(t.get("status") or "") == "Archived"
                      and not t.get("archived")
                      and _is_unedited_bot_mit(t, person)]
    else:
        return []
    out, seen_ids = [], set()
    by_title: dict[str, list[dict]] = {}
    for t in rows:
        if not _is_unedited_bot_mit(t, person):
            continue
        low = _norm_mit_title(_txt(t.get("title"), 200))
        if low in titles or any(pat in low for pat in STALE_AUTO_PATTERNS):
            tid = str(t.get("id") or "")
            if tid not in seen_ids:
                out.append(t)
                seen_ids.add(tid)
        else:
            by_title.setdefault(low, []).append(t)
    for low, grp in by_title.items():
        if len(grp) > 1:
            ordered = sorted(grp, key=lambda x: (str(x.get("scheduledStart") or ""), str(x.get("createdAt") or ""), str(x.get("id") or "")))
            for t in ordered[:-1]:
                tid = str(t.get("id") or "")
                if tid not in seen_ids:
                    out.append(t)
                    seen_ids.add(tid)
    if has_full:
        same_by_title: dict[str, list[dict]] = {}
        for t in same_day_rows:
            if not _is_unedited_bot_mit(t, person):
                continue
            low = _norm_mit_title(_txt(t.get("title"), 200))
            same_by_title.setdefault(low, []).append(t)
        for low, grp in same_by_title.items():
            if len(grp) > 1:
                ordered = sorted(grp, key=lambda x: (str(x.get("createdAt") or ""), str(x.get("id") or "")))
                for t in ordered[:-1]:
                    tid = str(t.get("id") or "")
                    if tid not in seen_ids:
                        out.append(t)
                        seen_ids.add(tid)
        for t in ghost_rows:
            tid = str(t.get("id") or "")
            if tid not in seen_ids:
                out.append(t)
                seen_ids.add(tid)
    return out


def _retire_prior_bot_clones(person: str, day: str, titles: set[str], dry: bool = False) -> list[str]:
    """Archive open prior-day unedited bot clones before writing today's bot MIT so overdue clones never pile up."""
    clones = _prior_bot_clones(person, day, titles)
    if not clones or dry:
        return [str(t.get("id") or "") for t in clones]
    wm = _wm()
    archived = []
    for t in clones:
        tid = str(t.get("id") or "")
        if not tid:
            continue
        try:
            if _archive_bot_task(person, t, wm=wm):
                archived.append(tid)
        except Exception:  # noqa: BLE001
            pass
    return archived


def deduplicate_bot_mits(person: str, dry: bool = False) -> dict:
    """Cleanly deduplicate all open unedited bot-created MITs for `person`, keeping at most 1 newest active copy per title,
    retiring STALE_AUTO_PATTERNS, and archiving half-archived status='Archived' bot MIT ghosts."""
    wm = _wm()
    all_tasks = wm._person_tasks(person) if hasattr(wm, "_person_tasks") else []
    open_bot = [t for t in all_tasks
                if t.get("priority") == "mit"
                and not t.get("archived")
                and str(t.get("status") or "") not in ("Done", "Completed", "Archived", "Cancelled")
                and _is_unedited_bot_mit(t, person)]
    ghosts = [t for t in all_tasks
              if t.get("priority") == "mit"
              and not t.get("archived")
              and str(t.get("status") or "") == "Archived"
              and _is_unedited_bot_mit(t, person)]
    to_archive, kept = [], {}
    by_title: dict[str, list[dict]] = {}
    for t in open_bot:
        low = _norm_mit_title(_txt(t.get("title"), 200))
        if any(pat in low for pat in STALE_AUTO_PATTERNS):
            to_archive.append(t)
        else:
            by_title.setdefault(low, []).append(t)
    for low, grp in by_title.items():
        ordered = sorted(grp, key=lambda x: (str(x.get("scheduledStart") or ""), str(x.get("createdAt") or ""), str(x.get("id") or "")))
        kept[low] = ordered[-1].get("id")
        to_archive.extend(ordered[:-1])
    to_archive.extend(ghosts)
    archived, errors = [], []
    if not dry:
        for t in to_archive:
            try:
                if _archive_bot_task(person, t, wm=wm):
                    archived.append(str(t.get("id") or ""))
            except Exception as exc:  # noqa: BLE001
                errors.append({"id": str(t.get("id") or ""), "error": f"{type(exc).__name__}: {str(exc)[:140]}"})
    return {
        "person": person,
        "dry": dry,
        "candidates": len(to_archive),
        "archived": len(archived),
        "archived_ids": archived,
        "kept_titles": len(kept),
        "errors": errors,
    }


def _set(person: str, day: str, want: dict, src: str, d: dict, dry: bool = False) -> dict:
    """want {slot: {"text", "why"}}: write each slot into the person's Self MITs (update the bot's own slot in place, else a new
    MIT while fewer than 3 are on the day). The person's own / edited / ticked MITs are never touched."""
    st = _state(person, day, d)
    led = _led(d, day, person)
    slots = led.setdefault("slots", {})
    held = dict(st["bot"])
    room = MAX - len(st["own"])
    own_t = {_txt(t.get("title"), 200).lower() for t in st["own"]}
    if src != "manual":
        want_titles = {_norm_mit_title(want[k].get("text")) for k in want if want[k].get("text")}
        _retire_prior_bot_clones(person, day, want_titles, dry=dry)
    saved, refused = [], []
    for n in sorted(want):
        text, why = _txt(want[n].get("text")), _txt(want[n].get("why"), 300)
        if len(text) < 3:
            refused.append({"slot": n, "why": "empty or too short"})
            continue
        _bad = bad_text(text, day) if src != "manual" else None   # mit-bottleneck-1113
        if _bad:
            refused.append({"slot": n, "text": text, "why": _bad + " (R-MIT-BOTTLENECK)"})
            continue
        if text.lower() in own_t or any(_txt(t.get("title"), 200).lower() == text.lower() for m, t in held.items() if m != n):
            refused.append({"slot": n, "text": text, "why": f"already on {person}'s list"})
            continue
        cur = held.get(n)
        if cur and _txt(cur.get("title"), 200) == text:
            saved.append({"slot": n, "text": text, "id": cur.get("id"), "result": "same"})
            continue
        if not cur and len(held) >= room:
            why_full = (f"{person} already has {MAX} MITs that day ({len(st['own'])} set, edited or ticked by {person})"
                        if st["own"] else f"{MAX} MITs already")
            refused.append({"slot": n, "text": text, "why": why_full})
            continue
        if dry:
            saved.append({"slot": n, "text": text, "result": "would update" if cur else "would add"})
            continue
        try:
            tid = _wm().bot_mit_save(person, day, text, BY[person], why, n, cur)
        except Exception as exc:  # noqa: BLE001  Self slow / down: this slot is retried (the Self record says if it landed)
            refused.append({"slot": n, "text": text, "why": f"Self did not answer ({type(exc).__name__}): retried", "error": True})
            continue
        held[n] = {"id": tid, "title": text}
        slots[str(n)] = {"id": tid, "text": text, "why": why, "src": src, "at": _iso()}
        saved.append({"slot": n, "text": text, "id": tid, "result": "updated" if cur else "added"})
    return {"saved": saved, "refused": refused}


# ------------------------------------------------------------------------------------------------ proposal (no writes)
def _subjects(text: str, extra: tuple = ()) -> set:
    low = text.lower()
    out = set(extra)
    if re.search(r"\b(sources?|sourcing|creators?|handles?)\b", low):
        out.add("sourcing")
    if re.search(r"\b(accounts?|set ?up|spares?|logins?)\b", low) and not re.search(r"\b(facebook|fb\d)", low):   # IG account pipeline
        out.add("accounts")
    if re.search(r"\breview\b", low):
        out.add("review")
    return out


def _cand(text: str, why: str, src: str, extra: tuple = ()) -> dict:
    t = _txt(text)
    return {"text": t, "why": _txt(why, 300), "src": src, "subjects": sorted(_subjects(t, extra))}


# mit-bottleneck-1113 (R-MIT-BOTTLENECK). Vincent 2026-11-13: "lets tighten up for the bots to only send MITS that remove tightest
# bottlekneck". A MIT comes from the tightest step of the machine (birdseye fix, the War Room objective) or from the source shortage
# that holds every new cluster (R-SOURCE-URGENT, R-NEW-CLUSTERS-ONLY), never from the week list, admin questions or old items.
STEP_WORDS = {
    "sources": r"\b(sources?|sourcing|creators?|handles?)\b",
    "made": r"\b(producer|jobs?|renders?|making|factory|higgsfield)\b",
    "review": r"\b(review|approve|remakes?|send-?backs?)\b",
    "posted": r"\b(post|posts|posting|publish\w*|autopost)\b",
    "views": r"\b(views?|strategist|stage a|clusters?|us share|first frame)\b",
    "visits": r"\b(profile visits?|positioning|pull)\b",
    "clicks": r"\b(link|bridge|bio|sticker)\b",
    "buyers": r"\b(buyers?|subs?|subscribers?|sales?|sell|ppvs?|fans?|whales?|chat)\b",
}
_MON = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_DATE_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_DATE_MON = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:\s*[-\u2013]\s*(\d{1,2}))?\b", re.I)


# The CEO's own move on each tightest step (he commands; the step's owner does the work)
CEO_MOVE = {
    "sources": "Add creators on Sourcing + approve good source Reels (Sources is the tightest step)",
    "made": "Unblock the factory: answer the Producer's blocked jobs in HoleBot Decisions",
    "review": "Lift the Review pass rate: agree one send-back fix with the Producer",
    "posted": "Unblock posting with Elle: get every approved Reel out today",
    "views": "Lift views per Reel: approve or swap the Strategist's next strike",
    "visits": "Lift profile visits: pick the positioning fix for the weakest cluster",
    "clicks": "Lift link visits: check the bio + Story link path with Elle",
    "buyers": "Sell: work your top fans + whales in chat and send PPVs (War Room Sales desk)",
}


# ap1129 DAILY: once the creator feed adds creators by itself (switch "creator_feed"), adding creators is the machine's; his
# move on a short sources step is the feed itself (it runs on his money).
CEO_MOVE_FEED = {"sources": "Decide the creator feed's budget (Sources is the tightest step)"}


def ceo_move(step):
    if step not in CEO_MOVE:
        return None
    if step in CEO_MOVE_FEED and upstream_switch("creator_feed"):
        return CEO_MOVE_FEED[step]
    return CEO_MOVE[step]


WEEK_CREATORS = 20   # upbank-1125: Vincent Nov 25 "add 20 creators a week" (intake replaces searching)


def upstream_switch(name: str) -> bool:
    """upbank-1125: core/upstream_switches.on (a switch in state/upstream.json, or its rule of record live)."""
    try:
        import upstream_switches as US
        return US.on(name, INPUT)
    except Exception:  # noqa: BLE001
        return False


def weekly_on() -> bool:
    """Vincent's weekly 20 (Task 0.5): held until R-ADD-SOURCES (amended) is live."""
    return upstream_switch("weekly_creators")


def week_creator_adds(day: str) -> int:
    """upbank-1125 Task 1.2: new creators Vincent added in the ICT ISO week of `day`, from the one creator list (state/sourcing.json)
    through creator_life.week_intake (his adds, the Chief of Staff's on his quoted words, suggestions he confirmed)."""
    import creator_life as CL
    d = date.fromisoformat(str(day)[:10])
    noon = datetime(d.year, d.month, d.day, 5, tzinfo=timezone.utc)   # 12:00 ICT on that day
    handles = (_rd(INPUT / "sourcing.json", {}) or {}).get("handles") or {}
    return int(CL.week_intake(handles, CL.week_key(noon))["added"])


def creators_task_text(day: str) -> str | None:
    """upbank-1125: the ONE text of Vincent's weekly intake task (MITs, Day Planner, day shape). None once 20 are in."""
    n = week_creator_adds(day)
    if n >= WEEK_CREATORS:
        return None
    return f"Add {WEEK_CREATORS} new creators on Sourcing ({n} of {WEEK_CREATORS} added this week)"


def _no_new_clusters() -> bool:
    """True when every known cluster is held old or kept in Production (R-NEW-CLUSTERS-ONLY): Stage A has nothing to strike."""
    try:
        import json as _j
        h = _j.loads((INPUT / "stage_a_hold.json").read_text(encoding="utf-8"))
        if h.get("lifted_at"):
            return False
        import cluster_bank as CB   # upbank-1125: per-model hold; no model here = held for every live model
        held = CB.held_all(h) | CB.kept(h)
        import market_desire as MD
        known = {str(c).upper() for c in MD.cluster_evidence().keys()}
        return bool(held) and not (known - held)
    except Exception:  # noqa: BLE001
        return False


def _instruments() -> dict:
    """Nov 15 (Vincent: "systems done before tomorrow"): the War Room's breach comes first when the numbers cannot be trusted
    (System Tracker reads boxes red: tests unscored / Pixel silent). Same boxes the War Room reads (core/war_room.instruments)."""
    try:
        import json as _j
        b = (_j.loads((INPUT / "system_tracker.json").read_text(encoding="utf-8")).get("boxes") or {})
        red = [b[k] for k in ("readings_missing", "pixel_reads", "pixel_phone") if isinstance(b.get(k), dict) and b[k].get("status") == "red"]
        return {"red": bool(red), "face": _txt(str((red[0] if red else {}).get("face") or ""), 120)}
    except Exception:  # noqa: BLE001
        return {"red": False, "face": ""}


def _tightest() -> dict:
    """The machine's tightest step now (core/birdseye.py fix: {step, title, text}); {} when it cannot be read."""
    try:
        import birdseye as B
        return (B.get(wait=True) or {}).get("fix") or {}   # a background timer: wait for the picture (never empty on a cold start)
    except Exception:  # noqa: BLE001
        return {}


def bad_text(text: str, day: str) -> str | None:
    """Why a MIT text is refused, else None: cut off (ends on ':' / '·' / '-', or too short) or stale (every date it names is
    before the day)."""
    t = str(text or "").strip()
    if len(t) < 12 or t[-1] in ":·-\u2013,(":
        return "cut off (it ends mid-sentence)"
    if any(pat in t.lower() for pat in STALE_AUTO_PATTERNS):
        return "retired stale 7-day 20-creator auto-MIT rule (biweekly cadence)"
    try:
        d0 = date.fromisoformat(day)
    except ValueError:
        return None
    dates = []
    for y, m, dd in _DATE_ISO.findall(t):
        try:
            dates.append(date(int(y), int(m), int(dd)))
        except ValueError:
            pass
    for mon, a, b in _DATE_MON.findall(t):
        try:
            dates.append(date(d0.year, _MON[mon[:3].lower()], int(b or a)))
        except (ValueError, KeyError):
            pass
    if dates and max(dates) < d0:
        return "out of date (every date in it has passed)"
    return None


def _big(i: dict, person: str) -> bool:
    """small-self-1113 R-SMALL-SELF: only a big decision (core/inbox.level) can be a MIT."""
    try:
        import inbox as IB
        return IB.level(i, ROLE[person])[0] == "high"
    except Exception:  # noqa: BLE001
        return False


def _on_step(text: str, step: str | None) -> bool:
    rx = STEP_WORDS.get(step or "")
    return bool(rx and re.search(rx, str(text or ""), re.I))


def _source_short() -> dict:
    try:
        import source_urgent as SU
        su = SU.status("Vincent") or {}
        return su if su.get("short") else {}
    except Exception:  # noqa: BLE001
        return {}


def _worst(su: dict) -> dict:
    rows = [r for r in su.get("rows") or [] if isinstance(r, dict)]
    rows.sort(key=lambda r: (r.get("level") != "short", r.get("weeks_left") if r.get("weeks_left") is not None else 99))
    return rows[0] if rows else {}


def _sourcing_text(su: dict, elle: bool) -> str:
    r = _worst(su)
    cl, hn, fresh, need = r.get("cluster"), r.get("handles_needed"), r.get("fresh"), r.get("need_week")
    if not cl:
        return (("Approve good source Reels on Sourcing (" if elle and weekly_on() else "Add creators + approve good source Reels on Sourcing (")
                + _txt(su.get("headline") or "source Reels are short", 90) + ")")
    nums = f"{fresh} fresh {cl} sources left, {need} needed this week" if fresh is not None and need else _txt(su.get("headline"), 80)
    if elle and weekly_on():   # upbank-1125: Elle approves good source Reels; adding creators is the weekly 20
        return f"Approve good {cl} source Reels on Sourcing ({nums})"
    if elle:
        return f"Add {cl} creators on Sourcing (~{hn} needed; {nums})" if hn else f"Add {cl} creators on Sourcing ({nums})"
    return (f"Get more sources (the bottleneck): add ~{hn} {cl} creators + approve good {cl} Reels on Sourcing ({nums})" if hn
            else f"Get more sources (the bottleneck): add {cl} creators + approve good {cl} Reels on Sourcing ({nums})")


def _stages() -> dict:
    sm = _rd(INPUT / "system_map.json", {}) or {}
    return {s.get("id"): s.get("status") for s in sm.get("sections") or [] if isinstance(s, dict) and s.get("id")}


def _warmap_bottleneck(day: str) -> dict:
    try:
        wm = _wm()
        return wm.bottleneck_now(wm.load(), day[:7]) or {}
    except Exception:  # noqa: BLE001
        return {}


def _decisions(person: str) -> list[dict]:
    """Open HoleBot Decisions / blockers for the person (questions only, not cards), each with the stage it holds up."""
    try:
        import inbox as IB
        import bottleneck as BN
        p = (IB.get(ROLE[person], wait_s=30) or {}).get("payload") or {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for i in p.get("items") or []:
        if i.get("kind") not in ("decision", "blocker") or not i.get("title"):
            continue
        try:
            bn = BN.for_item(i) or {}
        except Exception:  # noqa: BLE001
            bn = {}
        out.append({**i, "_stage": bn.get("section"), "_stage_title": bn.get("title"), "_stage_num": bn.get("number")})
    out.sort(key=lambda i: -(i.get("age_h") or 0))
    return out


def _dec_cand(i: dict, person: str) -> dict:
    verb = "Blocker" if i.get("kind") == "blocker" else "Decide"
    held = f"; holds up {i['_stage_title']}: {i['_stage_num']}" if i.get("_stage") and i.get("_stage_num") else ""
    age = i.get("age_h")
    why = f"Open in HoleBot Decisions ({i.get('kind')}, waiting {round(age)} h{held})" if age is not None else f"Open in HoleBot Decisions{held}"
    extra = ("decision:" + str(i.get("key")),) + ((f"stage:{i['_stage']}",) if i.get("_stage") else ())
    return _cand(f"{verb}: {_txt(i.get('title'), 140)}", why, "decision", extra)


def _monday(day: str) -> str:
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


def _week_top3(person: str, day: str) -> list[dict]:
    rec = ((_rd(INPUT / "war_map.json", {}) or {}).get("weeks") or {}).get(_monday(day)) or {}
    out = []
    for x in rec.get("top3") or []:
        if not isinstance(x, dict) or x.get("done") or not x.get("text"):
            continue
        owner = str(x.get("owner") or "").strip().lower()
        if owner in ("", "vincent", "ceo") and person == "Vincent" or owner in ("elle", "coo") and person == "Elle":
            out.append(_cand(x["text"], "War Map: this week's top 3 (Monday review)", "week_top3"))
    return out


def _week_plan(person: str, day: str) -> list[dict]:
    plan = str((((_rd(INPUT / "goals_plan.json", {}) or {}).get("week_notes") or {}).get(_monday(day)) or {}).get("plan") or "")
    out = []
    for seg in re.split(r";\s*", plan):
        seg = seg.strip().rstrip(".")
        m = re.match(rf"^{person}\s*:\s*(.+)$", seg, re.I)
        if m:
            out.append(_cand(m.group(1), "the COS's week plan line (goals_plan week_notes)", "week_plan"))
        elif re.search(rf"\b{person}\b", seg, re.I):
            out.append(_cand(seg, "the COS's week plan line (goals_plan week_notes)", "week_plan"))
    return out


def _setup_text(number: str) -> str | None:
    sw = _rd(INPUT / "setup_watch.json", {}) or {}
    acc = [a for a in sw.get("accounts") or [] if isinstance(a, dict) and (a.get("left") or [])]
    if not acc:
        return None
    acc.sort(key=lambda a: -(a.get("day") or 0))
    name = lambda a: (str(a.get("profile_id") or "").upper().replace("_", "") or a.get("handle") or "?")  # noqa: E731
    names = ", ".join(name(a) for a in acc[:3]) + (f" (+{len(acc) - 3})" if len(acc) > 3 else "")
    left = sum(len(a.get("left") or []) for a in acc)
    head = f"Get spare accounts ready (the bottleneck: {number})" if number else "Get spare accounts ready (the bottleneck)"
    return f"{head}: finish setup with Rosie for {names}, {left} items left"


def candidates(person: str, day: str) -> list[dict]:
    """mit-bottleneck-1113: every candidate MIT for the person, best first. Only work that removes the tightest step (the War Room
    objective) or the source shortage that holds new clusters. Fewer than 3 = fewer MITs, never padding."""
    fx = _tightest()
    step = fx.get("step")
    head = _txt(f"{fx.get('title') or step}: {fx.get('text') or ''}", 160) if step else ""
    why_t = f"Removes the tightest step ({head})" if step else ""
    su = _source_short()
    decs = [i for i in _decisions(person) if not WAITS_ELSEWHERE.search(str(i.get("title") or ""))]
    on = [i for i in decs if _on_step(i.get("title"), step) and _big(i, person)]   # small-self-1113: small ones are the bots'
    on.sort(key=lambda i: (i.get("level") != "high", -(i.get("age_h") or 0)))
    c: list[dict] = []
    ins = _instruments()
    if ins.get("red"):   # the breach: no test can be judged until the reads are back
        why_i = "Removes the breach: the numbers cannot be trusted (" + (ins.get("face") or "tests unscored") + ")"
        c.append(_cand("Get the reads back with Elle: no test can be judged until the Pixel reads return" if person == "Vincent"
                       else "Get the Pixel reads back today: phone online, or send Rosie the screenshots for the unscored tests", why_i, "bottleneck", ("reads",)))
    if person == "Vincent":
        if step in CEO_MOVE:
            c.append(_cand(ceo_move(step), why_t, "bottleneck", ("sales",) if step == "buyers" else ()))
        c += [_dec_cand(i, person) for i in on]
        # Removed stale Nov 25 auto-MIT rule ("Add 20 new creators on Sourcing") on 2026-12-06.
        if not weekly_on() and not su and _no_new_clusters() and date.fromisoformat(day).weekday() == 0:   # the rule in force
            c.append(_cand("Weekly: add ~10 new handles on Sourcing (split with Elle) to sample the market",
                           "Removes the growth bottleneck: no cluster is open for Stage A (R-NEW-CLUSTERS-ONLY)", "bottleneck"))
        if su:
            c.append(_cand(_sourcing_text(su, False), "Removes the supply bottleneck: Stage A waits for new clusters from new sources "
                           "(R-SOURCE-URGENT, R-NEW-CLUSTERS-ONLY): " + _txt(su.get("headline"), 150), "bottleneck"))
    else:
        if step == "review":
            try:
                import review_queue as RQ
                n = int(RQ.count() or 0)
            except Exception:  # noqa: BLE001
                n = 0
            if n:
                c.append(_cand(f"Review the {n} Reel{'s' if n != 1 else ''} waiting in HoleBot Review (approve or send back each)",
                               why_t, "bottleneck"))
        if step == "posted":
            c.append(_cand("Get approved Reels posted: clear what holds autopost today", why_t, "bottleneck", ("publish",)))
        c += [_dec_cand(i, person) for i in on]
        # upbank-1125: Vincent alone adds creators to watch; Elle approves source Reels. Switch elle_suggests (owner question Q6,
        # default off): she may suggest creators that wait for his tick.
        if weekly_on() and upstream_switch("elle_suggests") and date.fromisoformat(day).weekday() == 0:
            c.append(_cand("Suggest new creators on Sourcing for Vincent to approve", "Feeds his weekly 20 (he approves each)", "sourcing"))
        if not weekly_on() and not su and _no_new_clusters() and date.fromisoformat(day).weekday() == 0:   # the rule in force
            c.append(_cand("Weekly: add ~5 of this week's ~10 new handles on Sourcing (Vincent adds the rest)",
                           "Removes the growth bottleneck: no cluster is open for Stage A (R-NEW-CLUSTERS-ONLY; R-ADD-SOURCES)", "sourcing"))
        if su:
            c.append(_cand(_sourcing_text(su, True), "Removes the supply bottleneck: Stage A waits for new clusters from new sources "
                           + ("(R-SOURCE-URGENT)" if weekly_on() else "(R-SOURCE-URGENT; R-ADD-SOURCES: Elle adds creators too)"), "sourcing"))
    # link-1114: Week Board tasks go to the Daily Planner as day items (week_targets.day_lane), not into the MITs:
    # MITs stay the tightest-step moves only (Vincent Nov 13)
    return c


def propose(person: str, day: str | None = None) -> list[dict]:
    """Up to 3 MITs: candidates in order, one per subject, never a routine step or a study card."""
    day = day or _ict(_now()).date().isoformat()
    used, texts, out = set(), set(), []
    try:   # ap1129 OWNER1: never pick work whose step is not this person's (core/autopilot_scope.keep); stored MITs untouched
        import autopilot_scope as _AS
        cands = _AS.keep(person, candidates(person, day), text_fn=lambda x: str(x.get("text") or ""))
    except Exception:  # noqa: BLE001
        cands = candidates(person, day)
    for x in cands:
        if len(out) >= MAX:
            break
        if not x["text"] or ROUTINE.search(x["text"]) or x["text"].lower() in texts or bad_text(x["text"], day):
            continue
        if used & set(x["subjects"]):
            continue
        used |= set(x["subjects"])
        texts.add(x["text"].lower())
        out.append(x)
    return out


# ------------------------------------------------------------------------------------------------ morning (with the 06:30 plan)
def morning(day: str | None = None, now: datetime | None = None, force: bool = False, dry: bool = False) -> dict:
    """No MIT for the person today = propose and write up to 3 (once per day; retried while Self did not take them)."""
    now = now or _now()
    loc = _ict(now)
    day = day or loc.date().isoformat()
    out = {}
    for person in WHO:
        try:
            with _Lock():
                d = load()
                led = _led(d, day, person)
                auto = led.get("auto") or {}
                if auto.get("done") and not force:
                    out[person] = f"done at {auto.get('at')}: {auto.get('result')}"
                    continue
                if not force and day == loc.date().isoformat() and loc.strftime("%H:%M") < AUTO_AT:
                    out[person] = f"waits for {AUTO_AT} ICT"
                    continue
                if (auto.get("tries") or 0) >= 30 and not force:
                    out[person] = "gave up after 30 tries (Self did not take them); the COS / Rosie can still send a MITS line"
                    continue
                st = _state(person, day, d)
                retry = bool(auto.get("tries")) and not st["own"]   # an earlier morning try half-landed: fill the missing slots
                if st["own"] or (st["bot"] and not retry):
                    res = (f"kept: {person} already has {len(st['tasks'])} MIT(s) that day" if st["own"]
                           else f"kept: {len(st['bot'])} MIT(s) already set by {BY[person]}")
                    if not dry:
                        _sync_slots(led, st)
                        led["auto"] = {"at": _iso(now), "done": True, "result": res}
                        _log(d, {"person": person, "day": day, "src": "auto", "result": res})
                        _save(d)
                    out[person] = res
                    continue
                props = propose(person, day)
                want = {i + 1: p for i, p in enumerate(props) if i + 1 not in st["bot"]}
                if dry:
                    out[person] = {"would_write": [want[n] for n in sorted(want)]}
                    continue
                r = _set(person, day, want, "auto", d)
                _sync_slots(led, _state(person, day, d))
                n = len(led.get("slots") or {})
                err = [x for x in r["refused"] if x.get("error")]
                res = (f"wrote {n} MIT(s) by {BY[person]}" if props else "no good MIT found (nothing written)") + (
                    f"; {len(err)} not answered by Self yet (retried)" if err else "")
                led["auto"] = {"at": _iso(now), "done": not err, "result": res, "proposed": props,
                               **({"tries": (auto.get("tries") or 0) + 1} if err else {})}
                _log(d, {"person": person, "day": day, "src": "auto", "result": res, "saved": r["saved"], "refused": r["refused"]})
                _save(d)
                out[person] = {"result": res, **r}
        except Exception as exc:  # noqa: BLE001  (Self down, ...): try again on the next refresh
            msg = f"{type(exc).__name__}: {str(exc)[:200]}"
            out[person] = "error: " + msg
            if not dry:
                try:
                    with _Lock():
                        d = load()
                        led = _led(d, day, person)
                        a = led.get("auto") or {}
                        led["auto"] = {**a, "at": _iso(now), "done": False, "result": "error: " + msg, "tries": (a.get("tries") or 0) + 1}
                        _log(d, {"person": person, "day": day, "src": "auto", "result": "error: " + msg})
                        _save(d)
                except Exception:  # noqa: BLE001
                    pass
    if not dry and (day != loc.date().isoformat() or loc.strftime("%H:%M") >= AUTO_AT):
        out["hud_order"] = {p: _hud_order(p, day) for p in WHO}   # mrclean-1108: every refresh; new blocks are appended by time
    return out


def _hud_order(person: str, day: str) -> str:
    """mrclean-1108 (R-HUD-ORDER): the day's order into Self's own order field, so the Self HUD (Ctrl+Alt+T) and the Daily Planner show
    MIT 1-3 in slot order (1 = the bottleneck), then the rest by time. core/war_map_v2.py hud_order_sync; never over a drag in the HUD."""
    try:
        f = getattr(_wm(), "hud_order_sync", None)
        return str(f(person, day).get("result")) if f else "n/a"
    except Exception as exc:  # noqa: BLE001  Self down: the next refresh tries again
        return f"error: {type(exc).__name__}: {str(exc)[:160]}"


# ------------------------------------------------------------------------------------------------ MITS lines from wake acks
def parse(note: str, at: datetime | None = None) -> list[dict]:
    """Every MITS line in a note: [{person, day, slots {n: text}, cut}] or {person, day, error}."""
    note = str(note or "")
    loc = _ict(at or _now()).date()
    out = []
    for m in RX.finditer(note):
        person, raw, rest = m.group(1).capitalize(), m.group(2).lower(), m.group(3)
        day = {"today": loc.isoformat(), "tomorrow": (loc + timedelta(days=1)).isoformat()}.get(raw, raw)
        rec = {"person": person, "day": day}
        try:
            date.fromisoformat(day)
        except ValueError:
            out.append({**rec, "error": f"bad date {raw}"})
            continue
        slots = {int(n): _txt(t) for n, t in SLOT.findall(rest) if _txt(t)}
        if not slots:
            out.append({**rec, "error": "no MIT given (use 1=<text> 2=<text> 3=<text>)"})
            continue
        cut = len(note) >= NOTE_CAP and m.end() >= len(note) - 1
        if cut:
            rec["cut"] = max(slots)
            slots.pop(max(slots))
            if not slots:
                out.append({**rec, "error": "cut at the 200-character ack limit: send shorter MITs (or one slot per ack)"})
                continue
        out.append({**rec, "slots": slots})
    return out


def apply_from_acks(now: datetime | None = None, dry: bool = False) -> dict:
    """Read new MITS lines from the bots' wake acks (wake_items.json last_ack notes) and write the valid ones into Self."""
    now = now or _now()
    w = _rd(WAKE, None)
    if not isinstance(w, dict):
        return {"error": "wake_items.json unreadable"}
    items = w.get("items") or {}
    items = list(items.values()) if isinstance(items, dict) else items
    today = _ict(now).date()
    res = {"saved": [], "refused": []}
    with _Lock():
        d = load()
        seen = set(d.get("seen") or [])
        changed = False
        for it in items:
            la = it.get("last_ack") if isinstance(it, dict) else None
            note = str((la or {}).get("note") or "")
            if not la or not re.search(r"\bMITS\b", note, re.I):
                continue
            key = f"{it.get('id')}|{la.get('at')}"
            if key in seen:
                continue
            seen.add(key)
            changed = True
            bot = str(it.get("bot") or "")
            try:
                at = datetime.fromisoformat(str(la.get("at")).replace("Z", "+00:00"))
            except ValueError:
                at = now
            for rec in parse(note, at):
                base = {"bot": bot, "person": rec["person"], "day": rec["day"], "item": it.get("id"), "src": "line"}
                why = rec.get("error")
                if not why and bot != WHO.get(rec["person"]):
                    why = (f"{bot or 'this bot'} may not set {rec['person']}'s MITs (the COS sets Vincent's; Rosie alone sets "
                           "Elle's)")
                if not why and not (today <= date.fromisoformat(rec["day"]) <= today + timedelta(days=7)):
                    why = "the date must be today or within the next 7 days"
                if why:
                    res["refused"].append({**base, "why": why})
                    _log(d, {**base, "result": "refused", "why": why})
                    continue
                want = {n: {"text": t, "why": f"set by {BY[rec['person']]} (wake ack {it.get('id')})"} for n, t in rec["slots"].items()}
                try:
                    r = _set(rec["person"], rec["day"], want, "line", d, dry)
                    if any(x.get("error") for x in r["refused"]):
                        seen.discard(key)   # Self did not answer for a slot: the same line is tried again in 5 min (idempotent)
                    if not dry:
                        _sync_slots(_led(d, rec["day"], rec["person"]), _state(rec["person"], rec["day"], d))
                except Exception as exc:  # noqa: BLE001  Self down: the line is logged and tried again in 5 min
                    seen.discard(key)
                    r = {"saved": [], "refused": [{"slot": 0, "why": f"Self did not take it now ({type(exc).__name__}); retried in 5 min"}]}
                if rec.get("cut"):
                    r["refused"].append({"slot": rec["cut"], "why": "cut at the 200-character ack limit: send it again alone (e.g. "
                                                                    f"MITS {rec['person']} {rec['day']} {rec['cut']}=<short text>)"})
                res["saved"] += [{**base, **x} for x in r["saved"]]
                res["refused"] += [{**base, **x} for x in r["refused"]]
                _log(d, {**base, "result": "saved" if r["saved"] else "refused", "saved": r["saved"], "refused": r["refused"]})
        d["seen"] = sorted(seen)
        if changed and not dry:
            _save(d)
    if not dry:
        for p, dy in sorted({(x["person"], x["day"]) for x in res["saved"] if x.get("result") in ("added", "updated")}):
            res.setdefault("hud_order", {})[f"{p} {dy}"] = _hud_order(p, dy)   # mrclean-1108 (R-HUD-ORDER)
    return res


def set_manual(person: str, day: str, texts: dict, by: str = "") -> dict:
    """CLI / other server flows: set slots as the person's planner bot would (logged as manual)."""
    if person not in WHO:
        raise ValueError("person must be Vincent or Elle")
    date.fromisoformat(day)
    with _Lock():
        d = load()
        r = _set(person, day, {n: {"text": t, "why": f"set by {by or BY[person]} (manual)"} for n, t in texts.items() if t}, "manual", d)
        _log(d, {"person": person, "day": day, "src": "manual", "by": by, "saved": r["saved"], "refused": r["refused"]})
        _save(d)
    return r


# ------------------------------------------------------------------------------------------------ read back
def md_lines(day: str) -> list[str]:
    """Today's MITs for state/day_plan.md (the COS / Rosie read it)."""
    lines = ["## Today's MITs (R-DAILY-MITS: the COS owns Vincent's, Rosie owns Elle's; change with "
             "`MITS <Vincent|Elle> <date> 1=.. 2=.. 3=..` in a wake ack)"]
    for person in WHO:
        try:
            tasks = _wm().day_mit_tasks(person, day)
        except Exception as exc:  # noqa: BLE001
            lines.append(f"- {person}: Self could not be read ({type(exc).__name__})")
            continue
        if not tasks:
            lines.append(f"- {person}: no MITs yet")
            continue
        tasks.sort(key=lambda t: (int(t.get("holefmMitSlot") or 9), _txt(t.get("title"), 200)))
        for t in tasks:
            by = t.get("holefmMitBy")
            mine = by and _txt(t.get("title"), 200) == _txt(t.get("holefmMitText"), 200)
            who = f"by {by}" if mine else (f"by {by}, edited by {person}" if by else f"set by {person}")
            done = "done" if str(t.get("status")) in ("Done", "Completed") else "open"
            lines.append(f"- {person}: {_txt(t.get('title'), 200)} ({who}; {done})")
    return lines + [""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["propose", "morning", "apply", "show", "set", "sync"])
    ap.add_argument("--person")
    ap.add_argument("--date")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--by", default="")
    ap.add_argument("--m1")
    ap.add_argument("--m2")
    ap.add_argument("--m3")
    a = ap.parse_args()
    day = a.date or _ict(_now()).date().isoformat()
    if a.cmd == "propose":
        print(json.dumps({p: propose(p, day) for p in WHO if not a.person or p == a.person}, indent=1, ensure_ascii=False))
    elif a.cmd == "morning":
        print(json.dumps(morning(day, force=a.force, dry=a.dry), indent=1, ensure_ascii=False))
    elif a.cmd == "apply":
        print(json.dumps(apply_from_acks(dry=a.dry), ensure_ascii=False))
    elif a.cmd == "sync":   # the ledger's slots from what Self holds (read-back only; nothing written to Self)
        with _Lock():
            d = load()
            for p in WHO:
                _sync_slots(_led(d, day, p), _state(p, day, d))
            _save(d)
        print(json.dumps({p: (d["days"][day][p].get("slots") or {}) for p in WHO}, indent=1, ensure_ascii=False))
    elif a.cmd == "show":
        d = load()
        print(json.dumps({"days": {day: (d.get("days") or {}).get(day)}, "log": (d.get("log") or [])[-10:]}, indent=1, ensure_ascii=False))
        print("\n".join(md_lines(day)))
    else:
        print(json.dumps(set_manual(a.person, day, {1: a.m1, 2: a.m2, 3: a.m3}, a.by), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
