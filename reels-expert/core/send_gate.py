"""R-HOLD-TILL-TIME (content-1123, Vincent Nov 23: "Hold reel on our server", overdue "Spaced out" / "Or reschedule").

A queued post waits on our server until its time and is then sent with publishNow. Before each send the timer asks due():
- "wait"        its time has not come, or the account posted less than GAP minutes ago (overdue posts go out spaced, one per gap)
- "reschedule"  an overdue Story whose next Story slot of the day has already started: it moves to the next free same-time slot
- "send"        go
Pure: the caller passes the posts list and now."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
GAP_MIN = 20                       # TARGET: autopost's collision window (20 min) between two posts on one account
STORY_TIMES = ("10:00", "14:30", "19:30")   # repost_pipeline default story_times_ny
SENT = ("uploading", "sent", "scheduled", "published", "unknown")


def _ts(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(NY).isoformat(timespec="seconds")


def _is_story(rec: dict) -> bool:
    return rec.get("kind") == "bonus" and rec.get("content_type") == "story"


def _next_story_time(at: datetime, times=STORY_TIMES) -> datetime | None:
    """The next Story slot after `at` on the same New York day (None after the last slot)."""
    loc = at.astimezone(NY)
    for hm in times:
        h, m = (int(x) for x in hm.split(":"))
        t = loc.replace(hour=h, minute=m, second=0, microsecond=0)
        if t > loc:
            return t
    return None


def due(rec: dict, posts: list, now: datetime, gap_min: int = GAP_MIN, times=STORY_TIMES) -> tuple[str, str]:
    at = _ts(rec.get("scheduled_for"))
    if at and at > now:
        return "wait", f"waits on our server until {_iso(at)}"
    if at and _is_story(rec):
        nxt = _next_story_time(at, times)
        if nxt is None or now >= nxt:
            return "reschedule", f"missed its {at.astimezone(NY):%H:%M} slot while posting was stopped"
    acct = rec.get("profile_id")
    for p in posts:
        if p is rec or p.get("request_id") == rec.get("request_id") or p.get("profile_id") != acct:
            continue
        if p.get("status") in SENT:
            s = _ts(p.get("sent_at"))
            if s and now - s < timedelta(minutes=gap_min):
                return "wait", f"spaced: another post on this account went out at {_iso(s)}"
    return "send", ""


def next_story_slot(rec: dict, posts: list, now: datetime, days: int = 14) -> str | None:
    """Same account, same time of day, the first day from today whose slot is free and still ahead."""
    at = _ts(rec.get("scheduled_for"))
    if not at:
        return None
    loc = at.astimezone(NY)
    taken = {(_ts(p.get("scheduled_for")) or now).astimezone(NY).replace(second=0, microsecond=0)
             for p in posts if p is not rec and p.get("profile_id") == rec.get("profile_id") and _is_story(p)
             and p.get("status") not in ("failed", "cancelled") and p.get("scheduled_for")}
    d0 = now.astimezone(NY).date()
    for k in range(days + 1):
        d = d0 + timedelta(days=k)
        cand = datetime(d.year, d.month, d.day, loc.hour, loc.minute, tzinfo=NY)
        if cand > now and cand not in taken:
            return cand.isoformat()
    return None


# ---- launch1202 CAP-SEND (coordinator Dec 2, from the Nov 29 finding: EC20 from its Nov 27 slot went out on Nov 29 on top of four
# others, 5 Reels on one account in one New York day against R-POST-CAP 4). The cap is checked where a post LEAVES, so every path
# counts: on time, overdue, a retry after the Zernio payment hold. A Reel counts on the New York day it went (published / sent), a
# row Zernio holds on its time; Stories and carousels are not counted (R-POST-CAP). Over the cap the post waits for the first free
# slot of a later day (slot times in time order, under the cap that day, 20 minutes from any other post of the account); it is
# never dropped: with no free slot in CAP_DAYS days it stays queued where it is.
WENT = ("uploading", "sent", "scheduled", "published", "unknown")
CAP_DAYS = 14   # TARGET


def day_time(p: dict) -> datetime | None:
    """The time a Reel row takes on its account's day: when it went (published / sent) for a row that went, its slot otherwise."""
    if p.get("status") in WENT and p.get("status") != "scheduled":
        t = _ts(p.get("published_at")) or _ts(p.get("sent_at"))
        if t:
            return t
    return _ts(p.get("scheduled_for")) or _ts(p.get("sent_at")) or _ts(p.get("at"))


def _reel(p: dict) -> bool:
    return p.get("kind") != "bonus" and p.get("route") != "adspower"


def _same_kind(p: dict, rec: dict) -> bool:   # trials-1202 TR-1: a Trial Reel counts against the trial number (steer.LIMITS),
    return bool(p.get("trial")) == bool(rec.get("trial"))   # a Production Reel against R-POST-CAP, never each other


def went_today(rec: dict, posts: list, now: datetime) -> int:
    day = now.astimezone(NY).date()
    n = 0
    for p in posts:
        if p is rec or p.get("request_id") == rec.get("request_id") or p.get("profile_id") != rec.get("profile_id"):
            continue
        if _reel(p) and _same_kind(p, rec) and p.get("status") in WENT:
            t = day_time(p)
            if t and t.astimezone(NY).date() == day:
                n += 1
    return n


def cap_check(rec: dict, posts: list, now: datetime, cap, slots_et, gap_min: int = GAP_MIN, days: int = CAP_DAYS) -> tuple:
    """("send", "", None) | ("wait", why, next slot ISO or None). Pure."""
    if not cap or not _reel(rec):
        return "send", "", None
    n = went_today(rec, posts, now)
    if n < int(cap):
        return "send", "", None
    why = (f"Trial Reels: {n} already went on this account today (New York), the day's number is {cap}" if rec.get("trial") else
           f"R-POST-CAP: {n} Reels already went on this account today (New York), the cap is {cap}")
    mine = [p for p in posts if p is not rec and p.get("request_id") != rec.get("request_id") and p.get("profile_id") == rec.get("profile_id")
            and _reel(p) and p.get("status") in WENT + ("queued",)]
    times = [t for t in (day_time(p) for p in mine) if t]
    kin = [t for t in (day_time(p) for p in mine if _same_kind(p, rec)) if t]   # trials-1202: the day count is per kind; spacing spans both
    hm = sorted({str(x) for x in (slots_et or [])}, key=lambda s: tuple(int(v) for v in s.split(":")))
    d0 = now.astimezone(NY).date()
    for k in range(1, days + 1):
        d = d0 + timedelta(days=k)
        if sum(1 for t in kin if t.astimezone(NY).date() == d) >= int(cap):
            continue
        for s in hm:
            h, m = (int(v) for v in s.split(":"))
            at = datetime(d.year, d.month, d.day, h, m, tzinfo=NY)
            if any(abs((at - t).total_seconds()) < gap_min * 60 for t in times):
                continue
            return "wait", why, at.isoformat()
    return "wait", why, None
