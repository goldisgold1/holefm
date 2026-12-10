"""Stories loop (owner 2026-10-20): story results per account per day, typed from Instagram Insights by Dot.

Store: state/story_reads.json = {profile_id: {"YYYY-MM-DD": {posted, views, link_taps, replies, by, at}}}. History is
kept (a re-entry for the same day replaces it and the old one moves to "history"). summary(): per account over the last
7 days vs the 7 before - average views per story, link-tap rate (taps / views), replies per story, and the days with
stories logged but no readings. No owner target yet: the trend is shown; a fall of 30%+ week over week is flagged.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def _today() -> date:
    """Owner 2026-10-25: Stories days are New York days (the audience), not the server's Berlin day."""
    return datetime.now(NY).date()
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "state" / "story_reads.json"
FIELDS = ("posted", "views", "link_taps", "replies")
HOLD = ROOT / "state" / "stories_hold.json"


def hold() -> dict | None:
    """v166 (Vincent 2026-10-25: "Don't make the Stories for now."): while state/stories_hold.json has on=true no Stories
    job is drafted or sent and nothing is planned; only Vincent lifts it (on=false)."""
    try:
        d = json.loads(HOLD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("on") else None


def _read() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


LINK_WORDS = ("no link",)   # fix1201 4b: a day whose Stories carried no link sticker (Zernio cannot add one): taps stay missing


def record(profile_id: str, day: str, *, by: str, link: str | None = None, **values) -> dict:
    """Save one account-day. Numbers only; missing stays missing (never 0 for an unknown). link="no link" (fix1201 4b, Vincent Dec 1
    2026): the day's Stories had no link sticker, so link taps cannot exist; link_taps is then never written."""
    day = date.fromisoformat(str(day)[:10]).isoformat()
    if not profile_id:
        raise ValueError("profile_id required")
    if link is not None and link not in LINK_WORDS:
        raise ValueError("link is one of: " + ", ".join(LINK_WORDS))
    if link is not None:
        values.pop("link_taps", None)
    clean = {}
    for k in FIELDS:
        v = values.get(k)
        if v is None or v == "":
            continue
        n = float(v)
        if n < 0:
            raise ValueError(f"{k} cannot be negative")
        clean[k] = int(n) if n.is_integer() else n
    if not clean:
        raise ValueError("give at least one of " + ", ".join(FIELDS))
    data = _read()
    acct = data.setdefault(profile_id, {})
    old = acct.get(day)
    row = {**clean, **({"link": link} if link else {}), "by": str(by)[:80], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if old:
        row["history"] = (old.pop("history", []) + [old])[-10:]
    acct[day] = row
    fd, tmp = tempfile.mkstemp(dir=str(PATH.parent), prefix=".story_reads.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, PATH)
    return {"profile_id": profile_id, "day": day, **row}


def active_profiles() -> list[dict]:
    """v163 (owner 2026-10-25): the ONE active-account set for Stories: an Instagram account (not archived or discarded)
    with a 24-char Zernio id AND a saved Zernio feed (state my_reels updated_at set, no error). An id alone (no feed yet)
    is not active: nothing can be posted or read there."""
    try:
        import funnels as F
        import state as S
    except Exception:
        return []
    out = []
    for p in F.profiles(include_archived=False):
        if p.get("platform", "instagram") != "instagram" or p.get("discarded") or len(str(p.get("zernio_account_id") or "")) != 24:
            continue
        try:
            feed = S.get_my_reels(p.get("id")) or {}
        except Exception:
            feed = {}
        if feed.get("updated_at") and not feed.get("error"):
            out.append(p)
    return out


def _zernio_story_sends(pid) -> dict:
    """{day: n} Stories sent or scheduled through Zernio for one account (marketing_bonus_post content_type story)."""
    try:
        try:
            from . import reel_post as RP
        except ImportError:
            import reel_post as RP
        return {d: int(n.get("stories") or 0) for d, n in RP.bonus_posts_by_day(pid).items()}
    except Exception:
        return {}


def _agg(rows):
    posted = sum(r.get("posted") or 0 for r in rows)
    # v163: a sum over no typed value stays missing (None), never 0
    views = sum(r.get("views") or 0 for r in rows if r.get("views") is not None) if any(r.get("views") is not None for r in rows) else None
    taps = sum(r.get("link_taps") or 0 for r in rows if r.get("link_taps") is not None) if any(r.get("link_taps") is not None for r in rows) else None
    replies = sum(r.get("replies") or 0 for r in rows if r.get("replies") is not None) if any(r.get("replies") is not None for r in rows) else None
    have_views = [r for r in rows if r.get("views") is not None]
    return {"days": len(rows), "posted": posted, "views": views,
            "views_per_story": round(views / posted, 1) if posted and have_views else None,
            "link_tap_pct": round(100 * taps / views, 2) if views and taps is not None else None,
            "replies_per_story": round(replies / posted, 2) if posted and replies is not None else None}


def summary(today: date | None = None, profiles: list[dict] | None = None) -> dict:
    today = today or _today()
    data = _read()
    if profiles is None:
        profiles = active_profiles()   # v163: the same active set as daily_ops (not every account with old rows)
    out = []
    _held = hold()
    _held_since = str((_held or {}).get("since") or "2026-10-25")[:10]
    for p in profiles:
        pid = p.get("id")
        rows = data.get(pid) or {}
        last = [rows[d] for d in rows if today - timedelta(days=7) < date.fromisoformat(d) <= today]
        prev = [rows[d] for d in rows if today - timedelta(days=14) < date.fromisoformat(d) <= today - timedelta(days=7)]
        if not rows:
            continue
        a, b = _agg(last), _agg(prev)
        flags = []
        if a["views_per_story"] and b["views_per_story"] and a["views_per_story"] < 0.7 * b["views_per_story"]:
            flags.append("story views fell 30%+ week over week")
        if a["link_tap_pct"] is not None and b["link_tap_pct"] and a["link_tap_pct"] < 0.7 * b["link_tap_pct"]:
            flags.append("story link taps fell 30%+ week over week")
        missing = [(today - timedelta(days=i)).isoformat() for i in range(1, 4) if (today - timedelta(days=i)).isoformat() not in rows]
        # v226: a day with no read inside Vincent's Stories hold, and no Story sent that day, is "not posted - hold", not a
        # missing read (the hold stays ON; nothing is lifted). A day with a send but no read stays missing.
        held_days = []
        if _held and missing:
            sends = _zernio_story_sends(pid)
            held_days = [d for d in missing if d >= _held_since and not sends.get(d)]
            missing = [d for d in missing if d not in held_days]
        out.append({"profile_id": pid, "handle": p.get("ig_handle"), "last_7": a, "previous_7": b, "flags": flags,
                    "missing_days": missing, "held_days": held_days,
                    **({"held_note": "not posted - hold (Vincent's Stories hold)"} if held_days else {})})
    try:
        ops = daily_ops(today)
    except Exception as exc:
        ops = {"error": str(exc)[:200]}
    return {"accounts": out, "status": "ok" if out else "needs_data", "daily_ops": ops,
            "hold": hold(),   # v167 (bots' dry check 2026-10-25)
            "rule": "Story views, link taps and replies are typed from Vincent's Pixel Insights screenshots (Insights-only fields); Zernio Story sends count as posted; missing stays missing. Nothing to type while Vincent's Stories hold is on."}


# ---------------- Stories daily ops (owner 2026-10-21) ----------------
# Every account posts the SAME 3 Stories a day, so the COO makes one shared set: 21 unique Stories a week. The bank is
# what she has made and not used yet; each posting day uses one day-set (3), whichever account posts it first.
# Store: state/story_bank.json = {"settings": {"per_day": 3, "per_week": 21}, "batches": [{id, count, made_on, by, at, note}]}.
# Written by the dashboard only (the connector reads it). Posted counts stay in story_reads.json (record(..., posted=n)).
BANK = ROOT / "state" / "story_bank.json"
DEFAULTS = {"per_day": 3, "per_week": 21}


def _bank() -> dict:
    try:
        d = json.loads(BANK.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("batches", [])
            d["settings"] = {**DEFAULTS, **(d.get("settings") or {})}
            return d
    except (OSError, ValueError):
        pass
    return {"settings": dict(DEFAULTS), "batches": []}


def _write_bank(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(BANK.parent), prefix=".story_bank.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, BANK)


def bank_add(count: int, *, by: str, made_on: str | None = None, note: str = "") -> dict:
    """The COO made `count` new unique Stories (negative = correct a wrong entry). Kept as a log, never edited."""
    n = int(count)
    if n == 0 or abs(n) > 200:
        raise ValueError("count must be between -200 and 200, not 0")
    d = _bank()
    row = {"id": f"sb{int(time.time() * 1000)}", "count": n, "made_on": date.fromisoformat(str(made_on or _today())[:10]).isoformat(),
           "by": str(by)[:80], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": str(note or "")[:200]}
    d["batches"].append(row)
    _write_bank(d)
    return row


def set_targets(per_day: int | None = None, per_week: int | None = None) -> dict:
    d = _bank()
    for k, v in (("per_day", per_day), ("per_week", per_week)):
        if v is not None:
            v = int(v)
            if not 0 <= v <= (20 if k == "per_day" else 140):
                raise ValueError(f"{k} is out of range")
            d["settings"][k] = v
    _write_bank(d)
    return d["settings"]


def posted_step(profile_id: str, delta: int, *, by: str, day: str | None = None) -> dict:
    """+1 / -1 on one account's Stories posted today (the COO's tick)."""
    day = date.fromisoformat(str(day or _today())[:10]).isoformat()
    cur = int(((_read().get(profile_id) or {}).get(day) or {}).get("posted") or 0)
    return record(profile_id, day, by=by, posted=max(0, min(20, cur + int(delta))))


def daily_ops(today: date | None = None, profiles: list[dict] | None = None) -> dict:
    """Stories daily ops for the Conquer card and for Dot's plan: today per account (posted / per_day), this month per
    account and in total, the shared bank, runway in days, and this week's making progress (made / per_week)."""
    today = today or _today()
    if profiles is None:
        profiles = active_profiles()   # v163: Instagram + 24-char Zernio id + a saved Zernio feed
    reads, b = _read(), _bank()
    # v163: Stories the Publisher sent through Zernio count as posted (the larger of the tick and the sends)
    reads = {k: dict(v or {}) for k, v in reads.items()}
    for p in profiles:
        for d, n in _zernio_story_sends(p.get("id")).items():
            row = dict(reads.setdefault(p.get("id"), {}).get(d) or {})
            row["posted"] = max(int(row.get("posted") or 0), n)
            reads[p.get("id")][d] = row
    per_day, per_week = int(b["settings"]["per_day"]), int(b["settings"]["per_week"])
    month0, week0 = today.replace(day=1), today - timedelta(days=today.weekday())
    made = sum(int(x.get("count") or 0) for x in b["batches"])
    start = min((x["made_on"] for x in b["batches"]), default=None)
    # one day-set is used per day that any account posted (capped at per_day), counted from the first batch on
    used_by_day: dict = {}
    for pid, rows in reads.items():
        for d, r in (rows or {}).items():
            if start and d >= start and isinstance(r, dict):
                used_by_day[d] = max(used_by_day.get(d, 0), min(per_day, int(r.get("posted") or 0)))
    used = sum(used_by_day.values())
    bank = made - used
    made_week = sum(int(x.get("count") or 0) for x in b["batches"] if x["made_on"] >= week0.isoformat())
    # tracking starts at the first made batch or the first logged post: no "missed" days or targets before that
    first_read = min((d for rows in reads.values() for d in (rows or {})), default=None)
    track0 = min([x for x in (start, first_read) if x], default=today.isoformat())
    count0 = max(month0.isoformat(), track0)
    days_in_month = (today - date.fromisoformat(count0)).days + 1
    held0 = hold()   # v167 (bots' dry check 2026-10-25): while Vincent's hold is on every Stories target is 0
    accounts, total_month, total_today = [], 0, 0
    for p in profiles:
        rows = reads.get(p.get("id")) or {}
        t = int((rows.get(today.isoformat()) or {}).get("posted") or 0)
        m = sum(int((r or {}).get("posted") or 0) for d, r in rows.items() if month0.isoformat() <= d <= today.isoformat())
        missed = [(today - timedelta(days=i)).isoformat() for i in range(1, 4)
                  if int((rows.get((today - timedelta(days=i)).isoformat()) or {}).get("posted") or 0) < per_day
                  and (today - timedelta(days=i)).isoformat() >= count0]
        name = str(p.get("ig_handle") or "").strip().lstrip("@")
        accounts.append({"id": p.get("id"), "handle": ("@" + name) if name else (p.get("label") or p.get("id")), "label": p.get("label"),
                         "week": {d: int((rows.get(d) or {}).get("posted") or 0) for d in _week_days(today)},
                         "today": t, "today_target": 0 if held0 else per_day, "month": m, "month_target": 0 if held0 else per_day * days_in_month,
                         "short_days": missed})
        total_month += m; total_today += t
    runway = max(0, bank) // per_day if per_day else None
    left_today = sum(max(0, per_day - a["today"]) for a in accounts)
    plan = []
    held = hold()   # v166
    if held:
        words = str(held.get("words") or "Don't make the Stories for now.")
        plan.append("Stories on hold (Vincent, " + str(held.get("since") or "2026-10-25") + "): \"" + words + "\" No Stories job is"
                    " drafted or sent and no Stories are planned or posted until Vincent lifts the hold.")
    if not held and runway is not None and runway < 3:
        plan.append(f"Bank runs out in {runway} day(s): the Producer sends the next Stories job now: one week's shared set of"
                    f" {per_week} unique Stories ({per_day} a day), posted to each of the {len(profiles)} active account(s)"
                    f" = {per_week * len(profiles)} posts a week")
    if not held and made_week < per_week:
        plan.append(f"This week's set: {made_week}/{per_week} made; {per_week - made_week} to go by Sunday")
    if not held and left_today:
        plan.append(f"{left_today} Stories still to post today across {sum(1 for a in accounts if a['today'] < per_day)} account(s)")
    short = [a["handle"] for a in accounts if a["short_days"]]
    if short and not held:
        plan.append("Missed full days lately: " + ", ".join(short))
    try:
        bonus = bonus_daily(today)
    except Exception as exc:
        bonus = {"channels": [], "error": str(exc)[:200]}
    if held:   # v167 (bots' dry check 2026-10-25): bonus Stories targets are 0 under the hold too
        for c in bonus.get("channels") or []:
            if isinstance(c.get("stories"), dict):
                c["stories"].update(target=0, month_target=0, on_hold="Stories on hold (Vincent)")
        if isinstance((bonus.get("today") or {}).get("stories"), dict):
            bonus["today"]["stories"]["target"] = 0
    left_bonus = sum(max(0, c[k]["target"] - c[k]["today"]) for c in bonus.get("channels") or [] for k in BONUS_KINDS
                     if not (held and k == "stories"))
    if left_bonus:
        plan.append(f"{left_bonus} bonus posts (Facebook / Snapchat Reels" + ("; Stories on hold" if held else " + Stories") + ") still to go today")
    return {"date": today.isoformat(), "per_day": per_day, "per_week": per_week, "bonus": bonus, "week_days": _week_days(today),
            "hold": ({"on": True, "status": "Stories on hold (Vincent)", **held} if held else None),
            "bank": bank, "made_total": made, "used_total": used, "runway_days": runway,
            "week": {"start": week0.isoformat(), "made": made_week, "target": 0 if held else per_week},
            "today": {"posted": total_today, "target": 0 if held else per_day * len(accounts)},
            "month": {"posted": total_month, "target": 0 if held else per_day * days_in_month * len(accounts), "start": count0},
            **({"targets_note": "All Stories targets are 0 while Vincent's hold is on (today, week, month, per account, bonus). per_day / per_week are the saved settings, unused until he lifts it."} if held else {}),
            "accounts": accounts, "recent_batches": sorted(b["batches"], key=lambda x: x["at"])[-6:][::-1], "plan": plan,
            "active_accounts": [{"id": p.get("id"), "label": p.get("label")} for p in profiles],
            "rule": "The same 3 Stories go to every active account (Instagram whose account record has a 24-char zernio_account_id - the profile id itself can be any key, e.g. ig_8 - AND a saved Zernio feed) and every live bonus channel each New York day; the Producer makes one shared set of 21 unique Stories a week (bridge job, never Elle) and the Publisher posts it. today.target = 3 x active accounts (posts); week.target = 21 unique Stories made. Bank = unique Stories recorded as made (marketing_daily_ops_set bank_add, the Producer after each finished Stories job)"
                    " minus one day-set per posting day. Zernio Story sends count as posted. Stories are never part of a test read."}


# ---------------- Bonus channels daily posting (owner 2026-10-21) ----------------
# Every Facebook / Snapchat bonus channel posts per day: 3 reposted IG Reels and 3 Stories (the same shared Stories set,
# so they use the same bank). Reposts: state/bonus_posts.json = {profile_id: {"YYYY-MM-DD": n}}; Stories: story_reads.json.
BONUS_POSTS = ROOT / "state" / "bonus_posts.json"
BONUS_KINDS = ("reels", "stories")


def _bonus_posts() -> dict:
    try:
        d = json.loads(BONUS_POSTS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def bonus_post_step(profile_id: str, kind: str, delta: int, *, by: str, day: str | None = None) -> dict:
    """+1 / -1 on one bonus channel's reposted Reels or Stories for a day (the COO's tick)."""
    if kind not in BONUS_KINDS:
        raise ValueError("kind is reels or stories")
    if not profile_id:
        raise ValueError("profile_id required")
    if kind == "stories":
        return posted_step(profile_id, delta, by=by, day=day)
    day = date.fromisoformat(str(day or _today())[:10]).isoformat()
    data = _bonus_posts()
    acct = data.setdefault(profile_id, {})
    acct[day] = max(0, min(20, int(acct.get(day) or 0) + int(delta)))
    fd, tmp = tempfile.mkstemp(dir=str(BONUS_POSTS.parent), prefix=".bonus_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, BONUS_POSTS)
    return {"profile_id": profile_id, "kind": kind, "day": day, "posted": acct[day]}


def bonus_daily(today: date | None = None) -> dict:
    """Per live bonus channel: today's reposted Reels and Stories against the daily target, and this month's counts."""
    today = today or _today()
    try:
        import funnels as F
        rows = [p for p in F.profiles(include_archived=False, include_bonus=True) if p.get("bonus_of")]
        by_id = {p.get("id"): p for p in F.profiles(include_archived=True, include_bonus=True)}
    except Exception:
        rows, by_id = [], {}
    b = _bank()
    target = {"reels": int(b["settings"].get("bonus_reels_per_day", 3)), "stories": int(b["settings"].get("bonus_stories_per_day", 3))}
    posts, reads = _bonus_posts(), _read()
    month0 = today.replace(day=1)
    out, tot = [], {k: {"posted": 0, "target": 0} for k in BONUS_KINDS}
    for p in rows:
        pid = p.get("id")
        per = {"reels": dict(posts.get(pid) or {}), "stories": {d: int((r or {}).get("posted") or 0) for d, r in (reads.get(pid) or {}).items()}}
        via = "manual"
        zid = len(str(p.get("zernio_account_id") or "")) == 24
        if p.get("platform") == "facebook":
            # v163 (owner 2026-10-25): Facebook is on hold until it can post: a Zernio Page id, or a live AdsPower poster
            try:
                import adspower_poster as AP
                ap_live = bool(AP.cfg()["live"].get(pid))
            except Exception:
                ap_live = False
            via = "zernio" if zid else "adspower" if ap_live else "on_hold"
        if p.get("platform") == "snapchat" and zid:
            via = "zernio"   # owner 2026-10-21: Snapchat posts through Zernio; its sends count as ticks (Facebook stays manual)
            try:
                try:
                    from . import reel_post as RP
                except ImportError:
                    import reel_post as RP
                for d, n in RP.bonus_posts_by_day(pid).items():
                    for k in BONUS_KINDS:
                        per[k][d] = max(int(per[k].get(d) or 0), int(n.get(k) or 0))
            except Exception:
                pass
        # counted from the channel's first logged post (or its creation), never before this month
        first = min([d for k in BONUS_KINDS for d in per[k]] + [str(p.get("created") or "")[:10] or today.isoformat()])
        start = min(today.isoformat(), max(month0.isoformat(), first))
        days = (today - date.fromisoformat(start)).days + 1
        item = {"id": pid, "platform": p.get("platform"), "label": p.get("label"),
                "handle": ("@" + str(p.get("handle")).lstrip("@")) if p.get("handle") else p.get("label"),
                "source_label": "Standalone" if p.get("bonus_of") == "standalone" else ((by_id.get(p.get("bonus_of")) or {}).get("label") or p.get("bonus_of")),
                "standalone": p.get("bonus_of") == "standalone", "via": via}
        hold = via == "on_hold"
        if hold:
            item["on_hold"] = "Facebook on hold: no Zernio Page id and the AdsPower poster is not live for it; not counted"
        for k in BONUS_KINDS:
            t = int(per[k].get(today.isoformat()) or 0)
            m = sum(int(v or 0) for d, v in per[k].items() if start <= d <= today.isoformat())
            item[k] = {"today": t, "target": 0 if hold else target[k], "month": m, "month_target": 0 if hold else target[k] * days,
                       "week": {d: int(per[k].get(d) or 0) for d in _week_days(today)}}
            if not hold:
                tot[k]["posted"] += t; tot[k]["target"] += target[k]
        out.append(item)
    out.sort(key=lambda a: (str(a.get("source_label")), str(a.get("platform"))))
    return {"channels": out, "today": tot, "targets": target,
            "on_hold": [c["id"] for c in out if c.get("via") == "on_hold"],
            "rule": "Each live Facebook / Snapchat bonus channel posts 3 reposted IG Reels and 3 of the shared Stories a day. A channel on hold (Facebook with no Zernio Page id and no live AdsPower poster) has target 0 and is left out of the totals. Never tested."}


def set_count(profile_id: str, kind: str, day: str, value: int, *, by: str) -> dict:
    """Set how many Stories (kind stories) or reposted Reels (kind reels, bonus channels) went up, or are scheduled, on one
    day; future days are allowed (the COO schedules ahead). Owner 2026-10-21: ticks on the dashboard set this."""
    if not profile_id:
        raise ValueError("profile_id required")
    d = date.fromisoformat(str(day)[:10])
    if d > _today() + timedelta(days=60) or d < _today() - timedelta(days=60):
        raise ValueError("day must be within 60 days of today")
    v = max(0, min(20, int(value)))
    if kind == "stories":
        return record(profile_id, d.isoformat(), by=by, posted=v)
    if kind != "reels":
        raise ValueError("kind is stories or reels")
    data = _bonus_posts()
    data.setdefault(profile_id, {})[d.isoformat()] = v
    fd, tmp = tempfile.mkstemp(dir=str(BONUS_POSTS.parent), prefix=".bonus_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, BONUS_POSTS)
    return {"profile_id": profile_id, "kind": kind, "day": d.isoformat(), "posted": v}


def _week_days(today: date) -> list[str]:
    w0 = today - timedelta(days=today.weekday())
    return [(w0 + timedelta(days=i)).isoformat() for i in range(7)]


if __name__ == "__main__":
    print(json.dumps(summary(), indent=1, default=str))
