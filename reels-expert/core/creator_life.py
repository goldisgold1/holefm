"""Creator life cycle + weekly intake rules (upbank-1125 Task 1.1, plan docs/superpowers/plans/2026-11-25-upstream-banks.md). Pure:
no file is read or written here. core/sourcing.py stores the result on the creator row (row["life"], not_found_runs, niche).

Life: new (added, not scraped since) -> active (newest Reel within QUIET_DAYS) -> quiet (no Reel for QUIET_DAYS) -> dropped (quiet for
DROP_QUIET_DAYS more, or "profile not found" DROP_NOT_FOUND scrapes in a row). A quiet creator with a new Reel is active again; a dropped
creator Vincent adds again is new (her Reels are kept). Weeks are ISO weeks in ICT (UTC+7): Vincent's Monday starts at 00:00 ICT.
C-SL03 (Dec 2): fast_exit drops a machine-added creator with 5+ judged Reels under 20% usable (core/sourcing passes the counts only
while switch fast_exit is on).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

QUIET_DAYS = 30        # Vincent Nov 25
DROP_QUIET_DAYS = 60   # GUESS: quiet this long -> dropped (owner question Q7)
DROP_NOT_FOUND = 3     # GUESS: "profile not found" this many scrapes in a row -> dropped (Q7)
QUIET_RESCRAPE_H = 14 * 24   # TARGET: a quiet creator is checked every 14 days so she can come back
WEEK_TARGET = 20       # Vincent Nov 25
SCRAPE_DAY_START = 20; SCRAPE_DAY_STEP = 10   # audit 7: daily creator-scrape cap starts at today's MEASURED level, +10 a week with no block
YIELD_REELS = 30; YIELD_DAYS = 60             # GUESS: this many Reels over this many days with no usable source and no outlier -> proposed for drop
NEW_RESCRAPE_H = 72; ACTIVE_RESCRAPE_H = 72; ACTIVE_IDLE_RESCRAPE_H = 7 * 24   # audit 7: cadence by yield
ICT = timezone(timedelta(hours=7))
STATES = ("new", "active", "quiet", "dropped")
# C-SL03 fast exit (Vincent Nov 30, "true true": a loose door plus a fast exit; the weak-creator flag of R-HANDLE-HEALTH): a creator the
# MACHINE added is dropped by herself once FAST_EXIT_JUDGED+ of her Reels are judged and under FAST_EXIT_USABLE of them are usable.
# Scope decided Dec 2 by goal: the exit cleans up the loose door's adds; a person's add keeps the person's call (the Friday list).
FAST_EXIT_JUDGED = 5
FAST_EXIT_USABLE = 0.2
MACHINE_ADDERS = ("machine:creator_feed", "Market machine")
INTAKE_BY = ("Vincent", "Elle")   # R-ADD-SOURCES: Vincent or Elle add (the Chief of Staff only on Vincent's quoted words)


def _ts(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError):
        return None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fast_exit(row: dict, judged, usable) -> str | None:
    """C-SL03: why a machine-added creator is dropped by the fast exit, else None. judged / usable = her Reels the source checks decided
    and how many were usable (core/sourcing counts them as the R-HANDLE-HEALTH flag does). A person's add is never dropped here."""
    if str((row or {}).get("added_by") or "") not in MACHINE_ADDERS:
        return None
    j, u = int(judged or 0), int(usable or 0)
    if j >= FAST_EXIT_JUDGED and u / j < FAST_EXIT_USABLE:
        return f"fast exit: {u} of {j} judged Reels usable (under {FAST_EXIT_USABLE:.0%}; the machine added her)"
    return None


def state(row: dict, newest_reel_ts: float | None, now: float, exit_counts: tuple | None = None) -> dict:
    """{"state": new|active|quiet|dropped, "why": plain words, "since": iso}. now and newest_reel_ts are epoch seconds.
    exit_counts = (judged, usable) when the fast exit is on (C-SL03), else None (no fast exit)."""
    row = row or {}
    added = _ts(row.get("added_at"))
    dropped_at = _ts(row.get("dropped_at"))
    scraped = _ts(row.get("last_scrape"))
    if dropped_at is not None and (added is None or added <= dropped_at):
        return {"state": "dropped", "why": str(row.get("dropped_why") or "dropped by Vincent"), "since": _iso(dropped_at)}
    if int(row.get("not_found_runs") or 0) >= DROP_NOT_FOUND:
        since = _ts(row.get("not_found_since")) or scraped or now
        return {"state": "dropped", "why": f"profile not found {int(row['not_found_runs'])} scrapes in a row", "since": _iso(since)}
    fx = fast_exit(row, *exit_counts) if exit_counts else None
    if fx:
        return {"state": "dropped", "why": fx, "since": _iso(scraped or added or now)}
    if scraped is None or (added is not None and scraped < added):
        return {"state": "new", "why": "added, not scraped yet", "since": _iso(added or now)}
    if newest_reel_ts is None:
        base = added or scraped
        if now - base < QUIET_DAYS * 86400:
            return {"state": "new", "why": "scraped, no Reel yet", "since": _iso(base)}
        newest_reel_ts = base   # never posted a Reel we saw: quiet from the day she was added
    age_d = (now - newest_reel_ts) / 86400
    if age_d <= QUIET_DAYS:
        return {"state": "active", "why": f"newest Reel {int(age_d)} days old", "since": _iso(newest_reel_ts)}
    quiet_since = max(newest_reel_ts + QUIET_DAYS * 86400, added or 0)   # a (re-)added creator gets her 60 quiet days from the add
    if (now - quiet_since) / 86400 >= DROP_QUIET_DAYS:
        return {"state": "dropped", "why": f"quiet for {DROP_QUIET_DAYS}+ days (no Reel for {int(age_d)} days)",
                "since": _iso(quiet_since + DROP_QUIET_DAYS * 86400)}
    return {"state": "quiet", "why": f"no Reel for {int(age_d)} days", "since": _iso(quiet_since)}


def rescrape_h(life_state: str, yielding: bool = True) -> float | None:
    """Hours between scrapes. new 72; active 72 when she had an outlier or a usable source in 30 d, else 168; quiet 336; dropped never."""
    if life_state == "new":
        return NEW_RESCRAPE_H
    if life_state == "active":
        return ACTIVE_RESCRAPE_H if yielding else ACTIVE_IDLE_RESCRAPE_H
    if life_state == "quiet":
        return QUIET_RESCRAPE_H
    return None


def day_cap(weeks_without_block: int, blocked_recently: bool) -> int:
    """Creator scrapes a day: 20 (MEASURED today), +10 per clean week; a block steps back one level (never under 20)."""
    level = SCRAPE_DAY_START + SCRAPE_DAY_STEP * max(0, int(weeks_without_block or 0))
    if blocked_recently:
        level -= SCRAPE_DAY_STEP
    return max(SCRAPE_DAY_START, level)


def low_yield(row: dict, reels_seen: int, usable: int, outliers: int, now: float) -> bool:
    """Proposed for drop (Vincent's click, never the machine): YIELD_REELS+ Reels seen over YIELD_DAYS+ days watched, no usable source,
    no outlier."""
    added = _ts((row or {}).get("added_at"))
    watched_d = (now - added) / 86400 if added else 0
    return int(reels_seen or 0) >= YIELD_REELS and watched_d >= YIELD_DAYS and not int(usable or 0) and not int(outliers or 0)


def week_key(now: datetime) -> str:
    """ISO week in ICT, e.g. 2026-W49."""
    t = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    y, w, _ = t.astimezone(ICT).isocalendar()
    return f"{y}-W{w:02d}"


def counts_as_intake(row: dict) -> bool:
    """An add by Vincent or Elle (or the Chief of Staff on his quoted words); a suggestion waiting for his confirm does not count."""
    row = row or {}
    if row.get("status") == "suggested":
        return False
    if str(row.get("confirmed_by") or "") in INTAKE_BY:   # a suggestion Vincent confirmed is his add (dated when he confirmed it)
        return True
    by = str(row.get("added_by") or "")
    return by in INTAKE_BY or (by == "Chief of Staff" and bool(row.get("owner_words")))


def week_intake(handles: dict, week: str) -> dict:
    """{"added": n, "target": 20, "by_niche": {niche: n}, "untagged": n} for creators added in that ICT ISO week."""
    by_niche: dict = {}
    added = untagged = 0
    for row in (handles or {}).values():
        if not isinstance(row, dict) or not counts_as_intake(row):
            continue
        t = _ts(row.get("confirmed_at") if str(row.get("confirmed_by") or "") in INTAKE_BY else row.get("added_at"))
        if t is None or week_key(datetime.fromtimestamp(t, timezone.utc)) != week:
            continue
        n = str(row.get("niche") or "not_sure")
        added += 1
        by_niche[n] = by_niche.get(n, 0) + 1
        if n == "not_sure":
            untagged += 1
    return {"week": week, "added": added, "target": WEEK_TARGET, "by_niche": by_niche, "untagged": untagged}


def niche_ok(value: str, book: dict) -> str:
    """A codebook persona key, or "not_sure" (the default: the pick is optional). Banned words and unknown values raise ValueError."""
    v = str(value or "").strip()
    if not v or v.lower().replace("_", " ").replace("-", " ") in ("not sure", "unsure", "none", "unclear"):
        return "not_sure"
    import positioning_codebook as PC
    low = v.lower()
    bad = [w for w in (book.get("banned") or []) if w.lower() == low or f" {w.lower()} " in f" {low} "]
    if bad:
        raise ValueError(f"{v!r} is not a niche: the niche is a persona family, never ethnicity, nationality or age")
    try:
        return PC.check_value(book, "persona", v)
    except Exception as exc:  # noqa: BLE001  (PC.Refused is a ValueError)
        raise ValueError(f"{v!r} is not a persona niche: pick one from the list or 'not sure'") from exc
