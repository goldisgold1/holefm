"""v196 Warmup bot, server side (Vincent 2026-10-27 01:05 ICT, task_v196 A).

"for new account tje sops it -> it search up miami city and interact with a few accounts from the miami city ( for us signal),
do that for 1 days , and then it serach up a list of account in a pre written handle or click the link to land on those
profiles ( randomizes profile order) , interact a few of profiels content until it hit 48 hours then account out of warm ups"

The phone work runs on the PC (C:/Users/Administrator/.holefm/pixel_reader/warmup_bot.py) inside the account's OWN
already-logged-in Instagram app on the Pixel, one account at a time. It never logs in, never types a password, never touches
2FA / email / recovery. Any lock / checkpoint / logged-out / action-block screen stops that account for the day: screenshot,
ALERT FOR ELLE (COO card + bridge event), no retry that day.

Clock: ONE clock. If the account has a Fresh cooldown (core/fresh_accounts, 24-48 h, confirmed actual start) the warm-up
uses that start; otherwise the warm-up's own start (the first live session). Day 1 = 0-24 h (Miami, US signal), Day 2 =
24-48 h (the handle list, random order). At 48 h the warm-up is done and the account is eligible for Qualification (the
Fresh checks and the 24-48 h cooldown rule are unchanged and still apply). A skipped session (lock, phone off) is reported;
the clock is never extended or shortened.

Caps (state/warmup_settings.json, conservative, editable): 2-3 sessions/day of 8-15 min, 15-30 Reels/day (dwell 4-25 s),
10-20 likes/day, 3-5 follows/day, 0 comments / DMs / story replies, 3-20 s between actions, nothing 01:00-07:00 Miami.
Held OFF: settings enabled=false (timer disabled too): only dry runs (screenshots, no like / follow) until Vincent lifts it.

  python3 core/warmup.py status [ACCOUNT]       day, sessions, actions vs caps, next session, blockers
  python3 core/warmup.py handles [--set a,b]    the pre-written handle list
  python3 core/warmup.py step ACCOUNT [--live]  queue one session for the PC (dry by default)
  python3 core/warmup.py pending                queued sessions for the PC executor
  python3 core/warmup.py record < JSON          PC session result
  python3 core/warmup.py tick                   timer: due sessions + mark 48 h done (live accounts only)
  python3 core/warmup.py phone ACCOUNT --user N --words "..." [--dry]   owner-set Pixel phone user (v217)
  python3 core/warmup.py live ACCOUNT [--off] --words "..." [--dry]     lift / restore one account's hold (v217)

v217 (Vincent 2026-10-28 17:05 ICT "Duyệt", 17:06 ICT "Ấm đi"; task_v217): the hold is PER ACCOUNT. warmup.json "live"
holds the accounts Vincent lifted (owner words kept); every other account stays held / dry while settings enabled=false.
warmup.json "phones" is the owner-set Pixel device_user per account (wins over accounts.json; never guessed). Extra quiet
window: no live session 13:00-19:00 ICT until 2026-11-01 (quiet_hours_ict / quiet_hours_ict_until), on top of 01:00-07:00
Miami; live requests are not handed to the phone inside a quiet window either.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import random
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools")]
STORE = ROOT / "state" / "warmup.json"
SETTINGS = ROOT / "state" / "warmup_settings.json"
MIAMI = ZoneInfo("America/New_York")
ICT = ZoneInfo("Asia/Bangkok")
HANDLE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
DEFAULTS = {
    "enabled": False,                         # held OFF until Vincent lifts it (dry runs only)
    "hours_total": 48, "day1_hours": 24,
    "sessions_per_day": [2, 3], "session_minutes": [8, 15], "min_gap_between_sessions_min": 90,
    "reels_per_day": [15, 30], "dwell_s": [4, 25], "watch_to_end_p": 0.25,
    "likes_per_day": [10, 20], "follows_per_day": [3, 5],
    "comments_per_day": 0, "dms_per_day": 0, "story_replies_per_day": 0,
    "action_gap_s": [3, 20], "quiet_hours_miami": ["01:00", "07:00"],
    "quiet_hours_ict": ["13:00", "19:00"], "quiet_hours_ict_until": "2026-11-01",   # v217: ICT window ends Nov 1 00:00 ICT
    "day1_queries": ["Miami", "Miami Beach", "#miami", "South Beach", "Miami nightlife"],
    "queries_per_session": [1, 2],
    "follow_max_followers": 50000,            # local spots / creators, not big brands
    "day2_posts_per_profile": [2, 4], "day2_likes_per_profile": [1, 2], "day2_profiles_per_session": [3, 6],
    "require_vpn": True, "require_us_exit": False,
    "alert_owner": "coo", "progress_owner": "coo",
    # ---- v240 (task_v240, Vincent 2026-10-29 14:30 ICT "The warm up r dumb it clearly failed and bot like and isnt human").
    # Everything below is PROPOSED (shown on the CEO decision card). It can only make sessions quieter / safer than the caps
    # above: the effective cap is min(the caps above, the day-of-age ramp).
    "v240_human": True,
    "v240_proposed": True,
    "session_minutes_lognormal": {"median": 8.0, "sigma": 0.45, "min": 4, "max": 18},
    "sessions_per_day_v240": [1, 3],
    "account_window_miami": ["08:30", "23:30"],      # sessions start at a random minute inside this window (+ quiet hours)
    "min_gap_between_accounts_min": [25, 70],         # never back-to-back accounts on the phone
    "ramp_caps_by_day": {                            # day of age (1 = first warm-up day) -> per-day caps; last row repeats
        "1": {"likes": 0, "follows": 0, "comments": 0, "searches": [1, 2], "profiles": [1, 3], "reels": [8, 20]},
        "2": {"likes": [0, 1], "follows": 0, "comments": 0, "searches": [1, 2], "profiles": [2, 4], "reels": [10, 25]},
        "3": {"likes": [0, 2], "follows": 0, "comments": 0, "searches": [1, 3], "profiles": [2, 5], "reels": [10, 25]},
        "4": {"likes": [1, 4], "follows": [0, 1], "comments": 0, "searches": [1, 3], "profiles": [2, 5], "reels": [12, 30]},
        "6": {"likes": [2, 6], "follows": [0, 1], "comments": 0, "searches": [1, 3], "profiles": [2, 6], "reels": [12, 30]},
        "8": {"likes": [3, 10], "follows": [1, 3], "comments": 0, "searches": [1, 3], "profiles": [3, 6], "reels": [15, 30]}},
    "like_min_dwell_s": 6, "like_min_items_between": 3,
    "passive_mix": {"feed": 0.35, "reels": 0.4, "search": 0.15, "profile": 0.1},
    "niche_terms": ["street interview", "rizz", "pickup lines", "smash or pass", "loyalty test", "dating", "Miami",
                    "Miami Beach", "South Beach"],
    "typo_p": 0.12,
    "expected_vpn_app": "moe.nb4a",
    "rollout": {"stage": "canary", "canary": "ig_12", "pass_needed": 1},
    "learn": {"window_days": 7, "avoid_hour_min_fails": 2, "max_avoid_hours": 4, "soft_fail_backoff_h": 24},
}
SOFT_FAILS = ("wrong_user", "no_network", "app_error")     # back off 24 h, Rosie looks
HARD_FAILS = ("logged_out", "checkpoint")                  # a person must act: Rosie -> Elle (ALERT FOR ELLE)
FAIL_CLASSES = SOFT_FAILS + HARD_FAILS
ROLLUP = ROOT / "state" / "warmup_rollup.json"
OUTCOMES = ROOT / "state" / "warmup_outcomes.jsonl"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _parse(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else None
    except (TypeError, ValueError):
        return None


def settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def _empty() -> dict:
    return {"schema": "warmup.v1", "handles": {"list": [], "history": []}, "accounts": {}, "requests": [], "phones": {}, "live": {}}


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) and "accounts" in d else _empty()
    except (OSError, ValueError):
        d = _empty()
    d.setdefault("phones", {})
    d.setdefault("live", {})
    return d


def _write(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    prev = STORE.stat() if STORE.exists() else None
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".warmup-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    if prev:
        os.chmod(tmp, prev.st_mode & 0o777)
    os.replace(tmp, STORE)


def _accounts() -> dict:
    try:
        return {p["id"]: p for p in json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8"))["profiles"]}
    except (OSError, ValueError, KeyError):
        return {}


def device_user(profile: dict | None, d: dict | None = None) -> int | None:
    """The owner-set phone user (warmup.json phones, v217) first, else hole.fm's own mapping (accounts.json device_user,
    written by the Pixel reader's account check). Never guessed."""
    ph = ((d or _read()).get("phones") or {}).get((profile or {}).get("id") or "")
    if ph and ph.get("device_user") is not None:
        return int(ph["device_user"])
    return _registry_user(profile)


def _registry_user(profile: dict | None) -> int | None:
    v = (profile or {}).get("device_user")
    if v in (None, ""):
        v = ((profile or {}).get("account_status") or {}).get("device_user")
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _rng(*parts) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16))


def _pick(rng: random.Random, lohi) -> int:
    lo, hi = lohi
    return rng.randint(int(lo), int(hi))


# ------------------------------------------------------------------------------------------------ v217 per-account
def _words(owner_words: str) -> str:
    w = str(owner_words or "").strip()
    if len(w) < 2:
        raise ValueError("owner_words: the owner's (Vincent's) own words are required")
    return w[:1000]


def _ig_account(account: str) -> dict:
    a = _accounts().get(account)
    if not a:
        raise LookupError("account not in the account registry")
    if a.get("platform") != "instagram":
        raise ValueError("warm-up is Instagram only")
    if a.get("archived") or a.get("discarded"):
        raise ValueError("account is archived / discarded")
    return a


def _retired(account: str) -> bool:
    """v241: a retired account (accounts.json retired / archived / discarded) is never live, queued or rolled out to."""
    a = _accounts().get(account) or {}
    return bool(a.get("retired") or a.get("archived") or a.get("discarded"))


def live_on(account: str, s: dict | None = None, d: dict | None = None) -> bool:
    """Live warm-up for this account: the global switch (settings enabled) or the owner's per-account lift (v217)."""
    if _retired(account):
        return False                                   # v241: retired / archived accounts never warm up again
    s = s or settings()
    return bool(s["enabled"] or (((d or _read()).get("live") or {}).get(account) or {}).get("on"))


def device_user_set(account: str, user: int, *, owner_words: str, by: str = "cli", dry_run: bool = False) -> dict:
    """Owner-set Pixel phone user for one account (v217). Refused if another account already uses that phone user."""
    w, a = _words(owner_words), _ig_account(account)
    if isinstance(user, bool) or not isinstance(user, int) or not 0 <= user <= 999:
        raise ValueError("device_user is the Android user id on the Pixel (0-999)")
    d = _read()
    taken = {pid: device_user(p, d) for pid, p in _accounts().items() if pid != account and not p.get("archived")
             and not p.get("discarded")}
    clash = sorted(pid for pid, u in taken.items() if u == user)
    if clash:
        raise ValueError(f"phone user {user} is already mapped to {', '.join(clash)}; one account per phone user")
    prev = (d["phones"].get(account) or {})
    row = {"device_user": user, "owner_words": w, "at": _iso(_now()), "by": by,
           "history": (prev.get("history") or [])[-19:] + ([{k: prev.get(k) for k in ("device_user", "owner_words", "at", "by")}]
                                                          if prev.get("device_user") is not None else [])}
    out = {"account": account, "handle": a.get("ig_handle"), "device_user": user, "before": device_user(a, d),
           "registry_device_user": _registry_user(a), "dry_run": dry_run}
    if not dry_run:
        d["phones"][account] = row
        _write(d)
    return out


def live_set(account: str, live: bool, *, owner_words: str, by: str = "cli", dry_run: bool = False) -> dict:
    """Lift (live=True) or restore (live=False) the warm-up hold for ONE account (v217). Lifting enrolls the account so the
    timer queues its sessions; it needs a phone user. The caps, quiet hours and the phone's battery floor still apply."""
    w, a = _words(owner_words), _ig_account(account)
    d = _read()
    if live and device_user(a, d) is None:
        raise ValueError("no Pixel device_user for this account: set it first (warmup_device_user_set)")
    prev = d["live"].get(account) or {}
    row = {"on": bool(live), "owner_words": w, "at": _iso(_now()), "by": by,
           "history": (prev.get("history") or [])[-19:] + ([{k: prev.get(k) for k in ("on", "owner_words", "at", "by")}]
                                                          if prev else [])}
    rec = d["accounts"].get(account) or {"sessions": []}
    out = {"account": account, "handle": a.get("ig_handle"), "live": bool(live), "before": bool(prev.get("on")),
           "enrolled": bool(rec.get("enrolled")) or bool(live), "dry_run": dry_run}
    if not dry_run:
        d["live"][account] = row
        if live and not rec.get("enrolled"):
            rec["enrolled"], rec["enrolled_at"] = True, _iso(_now())
            d["accounts"][account] = rec
        _write(d)
    return out


# ------------------------------------------------------------------------------------------------ handles
def normalize_handle(h: str) -> str:
    h = str(h or "").strip()
    m = re.search(r"instagram\.com/([A-Za-z0-9._]{1,30})", h)
    if m:
        h = m.group(1)
    m = re.match(r"instagram://user\?username=([A-Za-z0-9._]{1,30})", h)
    if m:
        h = m.group(1)
    h = h.lstrip("@").strip("/").lower()
    if not HANDLE.match(h):
        raise ValueError(f"not an Instagram handle: {h[:40]!r}")
    return h


def handles_set(handles, *, mode: str = "replace", by: str = "cli", note: str = "", owner_words: str = "",
                dry_run: bool = False) -> dict:
    if mode not in ("replace", "add", "remove"):
        raise ValueError("mode is replace, add or remove")
    new = []
    for h in handles or []:
        n = normalize_handle(h)
        if n not in new:
            new.append(n)
    d = _read()
    cur = list(d["handles"].get("list") or [])
    if mode == "replace":
        out = new
    elif mode == "add":
        out = cur + [h for h in new if h not in cur]
    else:
        out = [h for h in cur if h not in new]
    if len(out) > 300:
        raise ValueError("at most 300 handles")
    if dry_run:
        return {**handles_list(d), "dry_run": True, "would_be": out, "would_n": len(out)}
    h = {"at": _iso(_now()), "by": by, "mode": mode, "n": len(out), "note": note[:200]}
    if owner_words:
        h["owner_words"] = owner_words[:1000]
    d["handles"]["history"] = (d["handles"].get("history") or [])[-49:] + [h]
    d["handles"]["list"] = out
    d["handles"]["updated_at"], d["handles"]["updated_by"] = _iso(_now()), by
    _write(d)
    return handles_list(d)


def handles_list(d: dict | None = None) -> dict:
    d = d or _read()
    h = d["handles"]
    return {"handles": h.get("list") or [], "n": len(h.get("list") or []), "updated_at": h.get("updated_at"),
            "updated_by": h.get("updated_by"), "history": (h.get("history") or [])[-10:]}


def handle_order(account: str, session_key: str, handles: list[str]) -> list[str]:
    """Randomized per account AND per session (seeded, so status and the PC agree)."""
    out = list(handles)
    _rng("order", account, session_key).shuffle(out)
    return out


# ------------------------------------------------------------------------------------------------ clock + caps
def _fresh_cooldown(profile: dict) -> dict | None:
    cd = ((profile.get("fresh_setup") or {}).get("cooldown")) if profile.get("account_origin") == "fresh" else None
    if not cd:
        return None
    try:
        import fresh_accounts as FA
        return FA._cooldown(cd, _now())          # the existing 24-48 h cooldown, read-only
    except Exception:  # noqa: BLE001
        return None


def clock(profile: dict, rec: dict) -> dict:
    s = settings()
    fc = _fresh_cooldown(profile)
    if fc and fc.get("confirmed_actual_start"):
        start, source = _parse(fc["started_at"]), "fresh_cooldown (core/fresh_accounts, unchanged)"
    else:
        start, source = _parse(rec.get("started_at")), "warmup first live session" if rec.get("started_at") else None
    if not start:
        return {"started_at": None, "source": None, "day": 0, "elapsed_h": 0, "done": False, "fresh_cooldown": fc}
    el = (_now() - start).total_seconds() / 3600
    day = 1 if el < s["day1_hours"] else 2 if el < s["hours_total"] else 3
    return {"started_at": _iso(start), "source": source, "elapsed_h": round(el, 2), "day": day,
            "day_start": _iso(start + timedelta(hours=0 if day == 1 else s["day1_hours"])),
            "day_end": _iso(start + timedelta(hours=s["day1_hours"] if day == 1 else s["hours_total"])),
            "done_at": _iso(start + timedelta(hours=s["hours_total"])), "done": el >= s["hours_total"], "fresh_cooldown": fc}


def caps(account: str, day: int, s: dict | None = None) -> dict:
    s = s or settings()
    r = _rng("caps", account, day)
    out = {"sessions": _pick(r, s["sessions_per_day"]), "reels": _pick(r, s["reels_per_day"]),
           "likes": _pick(r, s["likes_per_day"]), "follows": _pick(r, s["follows_per_day"]),
           "comments": s["comments_per_day"], "dms": s["dms_per_day"], "story_replies": s["story_replies_per_day"]}
    if s.get("v240_human"):
        ramp = ramp_row(day, s)
        rr = _rng("ramp", account, day)
        val = lambda v: _pick(rr, v) if isinstance(v, (list, tuple)) else int(v)
        out["sessions"] = _pick(rr, s["sessions_per_day_v240"])
        for k in ("reels", "likes", "follows", "comments"):
            if k in ramp:
                out[k] = min(out[k], val(ramp[k]))
        out["searches"], out["profiles"] = val(ramp.get("searches", [1, 2])), val(ramp.get("profiles", [1, 3]))
    return out


def ramp_row(day: int, s: dict | None = None) -> dict:
    """v240: the day-of-age row (the highest key <= day)."""
    s = s or settings()
    rows = {int(k): v for k, v in (s.get("ramp_caps_by_day") or {}).items()}
    if not rows:
        return {}
    return rows[max([k for k in rows if k <= max(1, int(day or 1))] or [min(rows)])]


ACTION_KEYS = ("reels", "likes", "follows", "comments", "dms", "story_replies", "profiles", "searches")


def _done(rec: dict, day: int) -> dict:
    tot = {k: 0 for k in ACTION_KEYS}
    n = 0
    for x in rec.get("sessions") or []:
        if x.get("day") == day and not x.get("dry_run") and x.get("status") in ("done", "stopped", "alert") \
                and not (x.get("failure_class") and not any((x.get("actions") or {}).values())):
            n += 1
            for k in ACTION_KEYS:
                tot[k] += int((x.get("actions") or {}).get(k) or 0)
    return {"sessions": n, **tot}


def _quiet_zone(t: datetime, s: dict) -> tuple | None:
    """(zone, end "HH:MM") of the quiet window t falls in: 01:00-07:00 Miami, and 13:00-19:00 ICT until quiet_hours_ict_until."""
    a, b = s["quiet_hours_miami"]
    if a <= t.astimezone(MIAMI).strftime("%H:%M") < b:
        return MIAMI, b
    qi, until = s.get("quiet_hours_ict"), s.get("quiet_hours_ict_until")
    if qi and (not until or t.astimezone(ICT).date().isoformat() < str(until)):
        if qi[0] <= t.astimezone(ICT).strftime("%H:%M") < qi[1]:
            return ICT, qi[1]
    return None


def in_quiet(t: datetime, s: dict | None = None) -> bool:
    return _quiet_zone(t, s or settings()) is not None


def quiet_label(s: dict | None = None) -> str:
    s = s or settings()
    m = "-".join(s["quiet_hours_miami"]) + " Miami"
    qi, until = s.get("quiet_hours_ict"), s.get("quiet_hours_ict_until")
    return m + (f" and {'-'.join(qi)} ICT (until {until})" if qi and (not until or _now().astimezone(ICT).date().isoformat() < str(until)) else "")


def out_of_quiet(t: datetime, s: dict | None = None) -> datetime:
    s = s or settings()
    for _ in range(10):
        z = _quiet_zone(t, s)
        if not z:
            break
        tz, end = z
        h, m = map(int, end.split(":"))
        t = t.astimezone(tz).replace(hour=h, minute=m, second=0, microsecond=0).astimezone(timezone.utc) + timedelta(minutes=_rng("q", t).randint(3, 40))
    return t


def next_session(account: str, rec: dict, ck: dict, s: dict | None = None) -> str | None:
    s = s or settings()
    if not ck["started_at"] or ck["done"]:
        if not ck["done"] and s.get("v240_human"):
            return _iso(out_of_quiet(human_start(account, _now(), s, rec), s))
        return None if ck["done"] else _iso(out_of_quiet(_now(), s))
    cp, dn = caps(account, ck["day"], s), _done(rec, ck["day"])
    day_end = _parse(ck["day_end"])
    last = max([_parse(x.get("ended_at")) for x in rec.get("sessions") or [] if x.get("ended_at") and not x.get("dry_run")] or [None],
               key=lambda t: t or datetime.min.replace(tzinfo=timezone.utc))
    if dn["sessions"] >= cp["sessions"]:
        t = day_end + timedelta(minutes=_rng("d2", account).randint(5, 45))           # next warm-up day
    else:
        left = cp["sessions"] - dn["sessions"]
        base = max(_now(), last or _now())
        room = max(0, (day_end - base).total_seconds() / 60)
        gap = max(s["min_gap_between_sessions_min"], room / (left + 1) * _rng("g", account, dn["sessions"], ck["day"]).uniform(0.6, 1.0))
        t = base + timedelta(minutes=gap if last else _rng("g0", account, ck["day"]).randint(2, 20))
    blocked = _parse(rec.get("blocked_until"))
    if blocked and blocked > t:
        t = blocked
    if s.get("v240_human"):
        t = human_start(account, t, s, rec)
    return _iso(out_of_quiet(t, s))


def plan_session(account: str, rec: dict, ck: dict, *, dry_run: bool, d: dict | None = None) -> dict:
    s = settings()
    day = ck["day"] if ck["day"] in (1, 2) else 1
    cp, dn = caps(account, day, s), _done(rec, day)
    left_sessions = max(1, cp["sessions"] - dn["sessions"])
    key = f"d{day}s{dn['sessions'] + 1}{'-dry' if dry_run else ''}-{len(rec.get('sessions') or [])}"
    r = _rng("plan", account, key)
    per = lambda k: max(0, (cp[k] - dn[k]) // left_sessions + (1 if (cp[k] - dn[k]) % left_sessions and r.random() < .5 else 0))
    plan = {"session_key": key, "day": day, "minutes": r.randint(*s["session_minutes"]),
            "reels": max(3, per("reels")), "dwell_s": s["dwell_s"], "watch_to_end_p": s["watch_to_end_p"],
            "likes": 0 if dry_run else per("likes"), "follows": 0 if dry_run else per("follows"),
            "comments": 0, "dms": 0, "story_replies": 0, "action_gap_s": s["action_gap_s"],
            "follow_max_followers": s["follow_max_followers"], "screenshots_only": dry_run}
    if day == 1:
        q = list(s["day1_queries"])
        r.shuffle(q)
        plan["queries"] = q[: r.randint(*s["queries_per_session"])]
    else:
        hl = (d or _read())["handles"].get("list") or []
        order = handle_order(account, key, hl)
        plan["handles"] = order[: r.randint(*s["day2_profiles_per_session"])]
        plan["open_via"] = r.choice(["search", "link"])
        plan["posts_per_profile"], plan["likes_per_profile"] = s["day2_posts_per_profile"], s["day2_likes_per_profile"]
        if not hl:
            plan["blocker"] = "the Day 2 handle list is empty (warmup_handles_set)"
    if s.get("v240_human"):
        plan = human_plan(account, rec, plan, cp, dn, left_sessions, s, d)
    return plan


# ------------------------------------------------------------------------------------------------ status
def status(account: str | None = None) -> dict:
    s, d, accts = settings(), _read(), _accounts()
    ids = [account] if account else sorted(set(d["accounts"]) | {p for p, a in accts.items() if a.get("platform") == "instagram"
                                                                  and not a.get("archived") and not a.get("discarded")})
    out = []
    for pid in ids:
        a = accts.get(pid)
        if not a:
            if account:
                raise LookupError("account not in the account registry")
            continue
        rec = d["accounts"].get(pid) or {}
        ck = clock(a, rec)
        day = ck["day"] if ck["day"] in (1, 2) else None
        du = device_user(a, d)
        live = live_on(pid, s, d)
        blockers = []
        if du is None:
            blockers.append("no Pixel device_user in hole.fm for this account: Vincent/Elle must map it (never guessed)")
        if not live:
            blockers.append("held OFF for this account: dry runs only until Vincent lifts it (warmup_live_set)")
        bu = _parse(rec.get("blocked_until"))
        if bu and bu > _now():
            blockers.append(f"stopped for today after an account alert ({rec.get('last_alert', {}).get('phrase')}); "
                            f"no retry before {_iso(bu)}")
        if a.get("platform") != "instagram":
            blockers.append("warm-up is Instagram only")
        q = [r for r in d["requests"] if r["account"] == pid and r["status"] == "queued"]
        last = (rec.get("sessions") or [])[-1:] or [None]
        ph, lv = d["phones"].get(pid) or {}, d["live"].get(pid) or {}
        out.append({"account": pid, "handle": a.get("ig_handle"), "device_user": du,
                    "device_user_source": ("owner (warmup_device_user_set)" if ph.get("device_user") is not None
                                           else "accounts.json" if du is not None else None),
                    "live": live, "live_by": ({k: lv.get(k) for k in ("on", "owner_words", "at", "by")} if lv else
                                              ("global switch" if s["enabled"] else None)),
                    "enrolled": bool(rec.get("enrolled")),
                    "clock": ck, "day": day, "done": ck["done"] or bool(rec.get("done_at")),
                    "caps": caps(pid, day, s) if day else None, "done_today": _done(rec, day) if day else None,
                    "next_session_at": next_session(pid, rec, ck, s) if rec.get("enrolled") else None,
                    "queued": [{"id": r["id"], "dry_run": r["dry_run"], "at": r["at"]} for r in q],
                    "sessions": len(rec.get("sessions") or []), "last_session": last[0],
                    "skipped": rec.get("skipped") or [], "alerts": (rec.get("alerts") or [])[-5:],
                    "card_id": rec.get("card_id"), "blockers": blockers,
                    "eligible_for_qualification": bool(ck["done"]) and not (bu and bu > _now())})
    missing = [{"account": x["account"], "handle": x["handle"]} for x in out if x["device_user"] is None]
    return {"accounts": out, "held": not s["enabled"], "live_accounts": sorted(k for k, v in d["live"].items() if v.get("on")),
            "quiet": quiet_label(s), "in_quiet_now": in_quiet(_now(), s), "missing_device_user": missing, "settings": s}


# ------------------------------------------------------------------------------------------------ requests
def request_step(account: str, *, dry_run: bool = True, by: str = "cli") -> dict:
    s, d, accts = settings(), _read(), _accounts()
    a = accts.get(account)
    if not a:
        raise LookupError("account not in the account registry")
    du = device_user(a, d)
    rec = d["accounts"].setdefault(account, {"sessions": []})
    ck = clock(a, rec)
    blockers = []
    if du is None:
        blockers.append("no Pixel device_user in hole.fm for this account (Vincent/Elle must map it)")
    if a.get("platform") != "instagram":
        blockers.append("warm-up is Instagram only")
    if a.get("retired") or a.get("archived") or a.get("discarded"):
        blockers.append("account is retired / archived (v241): no warm-up sessions")
    if not dry_run and not live_on(account, s, d):
        blockers.append("live warm-up is held OFF for this account until Vincent lifts it; use dry_run")
    bu = _parse(rec.get("blocked_until"))
    if not dry_run and bu and bu > _now():
        blockers.append(f"stopped for today after an account alert; no retry before {_iso(bu)}")
    if not dry_run and ck["done"]:
        blockers.append("warm-up already done (48 h)")
    if not dry_run and in_quiet(_now(), s):
        blockers.append(f"quiet hours ({quiet_label(s)}): no live session")
    if not dry_run and ck["day"] in (1, 2) and _done(rec, ck["day"])["sessions"] >= caps(account, ck["day"], s)["sessions"]:
        blockers.append("today's sessions are used up")
    if any(r["account"] == account and r["status"] == "queued" for r in d["requests"]):
        blockers.append("a session is already queued for this account")
    if blockers:
        return {"ok": False, "blockers": blockers, "account": account}
    if not dry_run and not rec.get("enrolled"):
        rec["enrolled"], rec["enrolled_at"] = True, _iso(_now())
    plan_ck = ck if ck["started_at"] else {**ck, "day": 1}
    plan = plan_session(account, rec, plan_ck, dry_run=dry_run, d=d)
    if plan.get("blocker") and not dry_run:
        return {"ok": False, "blockers": [plan["blocker"]], "account": account}
    rid = "WU-" + hashlib.sha256(f"{account}|{time.time()}".encode()).hexdigest()[:10]
    req = {"id": rid, "account": account, "handle": a.get("ig_handle"), "device_user": du, "dry_run": dry_run, "plan": plan,
           "status": "queued", "by": by, "at": _iso(_now()), "require_vpn": s["require_vpn"]}
    d["requests"].append(req)
    d["requests"] = d["requests"][-500:]
    _write(d)
    return {"ok": True, "request": req}


def pending() -> dict:
    """Queued requests for the PC. v217: a live request is not handed out inside a quiet window or once its account's
    hold is back on (it waits; dry requests are unchanged)."""
    s, d = settings(), _read()
    q = [r for r in d["requests"] if r.get("status") == "queued"]
    quiet = in_quiet(_now(), s)
    ok = [r for r in q if r.get("dry_run") or (not quiet and live_on(r["account"], s, d))]
    return {"requests": ok, "enabled": s["enabled"], "live_accounts": sorted(k for k, v in d["live"].items() if v.get("on") and not _retired(k)),
            "waiting": [{"id": r["id"], "account": r["account"], "why": "quiet hours" if quiet else "held"} for r in q if r not in ok]}


def over_caps(account: str, rec: dict, day: int, s: dict | None = None) -> list[str]:
    s = s or settings()
    cp, dn = caps(account, day, s), _done(rec, day)
    return [f"{k} {dn[k]} > cap {cp[k]}" for k in ("reels", "likes", "follows", "comments", "dms", "story_replies")
            if dn[k] > cp[k] and not (k == "reels")] + ([f"sessions {dn['sessions']} > cap {cp['sessions']}"]
                                                          if dn["sessions"] > cp["sessions"] else [])


def record(res: dict) -> dict:
    """PC result: {request_id, status done|stopped|alert|skipped, started_at, ended_at, actions{...}, proxy{...}, screens[],
    stop_reason, alert{phrase, screen, text}, skipped_reason}."""
    s, d, accts = settings(), _read(), _accounts()
    req = next((r for r in d["requests"] if r["id"] == res.get("request_id")), None)
    if not req:
        raise LookupError("unknown request")
    acct = req["account"]
    a = accts.get(acct) or {}
    rec = d["accounts"].setdefault(acct, {"sessions": []})
    fc = res.get("failure_class") if res.get("failure_class") in FAIL_CLASSES else None
    real = any(int((res.get("actions") or {}).get(k) or 0) for k in ("reels", "searches", "profiles"))
    if not req["dry_run"] and not rec.get("started_at") and not (_fresh_cooldown(a) or {}).get("confirmed_actual_start") \
            and res.get("status") in ("done", "stopped") and res.get("started_at") and (real or not s.get("v240_human")):
        rec["started_at"] = res["started_at"]          # warm-up's own clock starts with the first live session
    ck = clock(a, rec)
    row = {"request_id": req["id"], "dry_run": req["dry_run"], "day": req["plan"]["day"], "status": res.get("status"),
           "started_at": res.get("started_at"), "ended_at": res.get("ended_at") or _iso(_now()),
           "actions": {k: int((res.get("actions") or {}).get(k) or 0) for k in ACTION_KEYS},
           "proxy": res.get("proxy"), "screens": (res.get("screens") or [])[:40], "stop_reason": res.get("stop_reason"),
           "skipped_reason": res.get("skipped_reason"), "plan_key": req["plan"]["session_key"]}
    if fc:
        row["failure_class"] = fc
    for k in ("preflight", "plan_seed", "plan_sig", "segments_done"):
        if res.get(k) is not None:
            row[k] = res[k]
    for k in ("comments", "dms", "story_replies"):
        if row["actions"][k]:
            row.setdefault("violations", []).append(f"{k} must be 0")
    if req["dry_run"] and (row["actions"]["likes"] or row["actions"]["follows"]):
        row.setdefault("violations", []).append("a dry run made likes/follows")
    rec.setdefault("sessions", []).append(row)
    oc = over_caps(acct, rec, row["day"], s)
    if oc:
        row["over_caps"] = oc
    if res.get("status") == "skipped":
        rec.setdefault("skipped", []).append({"at": row["ended_at"], "reason": res.get("skipped_reason"), "day": row["day"]})
    req.update(status=res.get("status") or "done", done_at=_iso(_now()))
    if res.get("alert"):
        al = {**res["alert"], "at": _iso(_now()), "request_id": req["id"]}
        rec.setdefault("alerts", []).append(al)
        rec["last_alert"] = al
        nxt = (_now().astimezone(MIAMI) + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
        rec["blocked_until"] = _iso(nxt.astimezone(timezone.utc))      # no retry that day
    elif fc in SOFT_FAILS and not req["dry_run"]:
        bo = _now() + timedelta(hours=float((s.get("learn") or {}).get("soft_fail_backoff_h", 24)))
        if not _parse(rec.get("blocked_until")) or _parse(rec.get("blocked_until")) < bo:
            rec["blocked_until"] = _iso(bo)                             # v240: back off 24 h after a soft fail
        rec["last_soft_fail"] = {"at": _iso(_now()), "class": fc, "request_id": req["id"]}
    outcome_log(req, row, rec)
    _write(d)
    out = {"saved": req["id"], "account": acct, "clock": ck, "over_caps": oc, "violations": row.get("violations")}
    if res.get("alert"):
        out["alert_card"] = alert_elle(acct, res["alert"], where="warm-up")
    if not req["dry_run"]:
        out["card"] = _progress_card(acct)
    _event(f"{acct}: warm-up day {row['day']} session {row['status']}{' (dry run)' if req['dry_run'] else ''}; "
           + ", ".join(f"{k} {v}" for k, v in row["actions"].items() if v) + ("; ALERT FOR ELLE" if res.get("alert") else ""))
    return out


# ------------------------------------------------------------------------------------------------ cards / events
def _event(msg: str) -> None:
    try:
        import repost_pipeline as RPL
        RPL.event(f"pipe-warmup-{datetime.now(timezone.utc):%Y-%m-%d}", "activity", msg, stage="warmup")
    except Exception:  # noqa: BLE001
        pass


def _wp_apply(action, **kw):
    import work_planning as WP
    for attempt in range(3):
        try:
            return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                continue
            raise


def _card(rid: str, patch: dict, reason: str) -> str | None:
    import work_planning as WP
    try:
        return _wp_apply("create", patch=patch, request_id=rid, reason=reason)["task"]["id"]
    except WP.WorkPlanningError as exc:
        if getattr(exc, "code", "") == "request_conflict":
            return WP._source_id("manual:" + rid)
        raise


def alert_elle(account: str, alert: dict, where: str = "warm-up") -> str | None:
    """ALERT FOR ELLE: a COO card + a bridge event. The phone made no taps on the alert screen."""
    s = settings()
    a = _accounts().get(account) or {}
    day = datetime.now(ICT).date().isoformat()
    _event(f"ALERT FOR ELLE: {a.get('ig_handle') or account} ({where}): {alert.get('phrase')}; stopped for today")
    try:
        return _card(f"warmup-alert-{account}-{day}-{where.replace(' ', '-')}",
                     {"kind": "custom", "owner": s["alert_owner"], "scheduled_date": day,
                      "title": f"ALERT FOR ELLE: {a.get('ig_handle') or account} ({where}) - {alert.get('phrase')}"[:200],
                      "details": (f"The Pixel {where} bot stopped on @{a.get('ig_handle') or account} (phone user "
                                  f"{device_user(a)}): \"{alert.get('phrase')}\". No taps were made on that screen and there is "
                                  f"no retry today. Screenshot on the PC: {alert.get('screen')}. Please open the app on the "
                                  f"phone yourself and clear it (the bot never logs in, never types a password, never touches "
                                  f"2FA / email / recovery).\nScreen text: {str(alert.get('text') or '')[:600]}")[:2000],
                      "links": {}}, "v196 warm-up account alert")
    except Exception:  # noqa: BLE001
        return None


def _progress_card(account: str) -> str | None:
    s, d = settings(), _read()
    rec = d["accounts"].get(account) or {}
    a = _accounts().get(account) or {}
    ck = clock(a, rec)
    try:
        if not rec.get("card_id"):
            rec["card_id"] = _card(f"warmup-{account}-{(ck.get('started_at') or '')[:10]}",
                                   {"kind": "custom", "owner": s["progress_owner"], "scheduled_date": datetime.now(ICT).date().isoformat(),
                                    "title": f"Warm-up: @{a.get('ig_handle') or account} (48 h, Pixel)"[:200],
                                    "details": ("Day 1 Miami (US signal), Day 2 the pre-written handle list in random order. "
                                                "Moves by itself: in progress while warming, done at 48 h with the session "
                                                "evidence. Then the account is eligible for Qualification (Fresh checks still apply).")[:2000],
                                    "links": {}}, "v196 warm-up started")
            _wp_apply("status", task_id=rec["card_id"], patch={"status": "in_progress"},
                      request_id=f"warmup-{account}-inprogress", reason="v196 warm-up in progress")
        if ck["done"] and not rec.get("done_at"):
            n = [x for x in rec.get("sessions") or [] if not x.get("dry_run")]
            ev = (f"Warm-up done at 48 h ({ck['source']} {ck['started_at']}): {len(n)} sessions, "
                  + ", ".join(f"{k} {sum(x['actions'][k] for x in n)}" for k in ("reels", "likes", "follows", "profiles"))
                  + f"; skipped {len(rec.get('skipped') or [])}, alerts {len(rec.get('alerts') or [])}.")
            _wp_apply("status", task_id=rec["card_id"], patch={"status": "done", "done_evidence": ev[:1000]},
                      request_id=f"warmup-{account}-done", reason="v196 warm-up 48 h done")
            rec["done_at"], rec["done_evidence"] = _iso(_now()), ev
        d["accounts"][account] = rec
        _write(d)
    except Exception as exc:  # noqa: BLE001
        return f"card error: {str(exc)[:160]}"
    return rec.get("card_id")


def tick() -> dict:
    s, d = settings(), _read()
    live = [pid for pid in d["accounts"] if live_on(pid, s, d)]
    if not live:
        return {"held": True, "note": "warm-up held OFF for every account; nothing scheduled"}
    made, done = [], []
    accts = _accounts()
    ro = rollout_state(s, d) if s.get("v240_human") else None
    roll = daily_rollup() if s.get("v240_human") else None
    for pid, rec in list(d["accounts"].items()):
        if pid not in live or not rec.get("enrolled") or rec.get("done_at"):
            continue
        if ro and ro["stage"] == "canary" and pid != ro["canary"]:
            continue                                   # v240: test on 1 account first; the rest wait for its pass
        if ro and (made or any(r.get("status") == "queued" and not r.get("dry_run") for r in _read()["requests"])):
            break                                      # v240: one live session at a time, never back-to-back accounts
        ck = clock(accts.get(pid) or {}, rec)
        if ck["done"]:
            done.append((pid, _progress_card(pid)))
            continue
        nxt = _parse(next_session(pid, rec, ck, s))
        if nxt and nxt <= _now():
            r = request_step(pid, dry_run=False, by="warmup timer")
            made.append((pid, r.get("ok"), r.get("blockers")))
    return {"held": False, "live_accounts": live, "queued": made, "done": done, "rollout": ro,
            "rollup": {k: (roll or {}).get(k) for k in ("day", "flags", "avoid_hours_utc")} if roll else None}


# ------------------------------------------------------------------------------------------------ v240 human warm-up
# task_v240 (F.M-2, 2026-10-29). Owner words: Vincent 14:30 ICT "implement all solutions to all problem now" and "The warm up r
# dumb it clearly failed and bot like and isnt human". Diagnosis of the Oct 28 19:13-19:21 ICT sessions (0 actions): the bot
# checked for the Instagram home ONCE, 6-12 s after a cold start right after a user switch, and on user 21 pressed Back on
# Instagram's first-run notification prompt (which closes Instagram); the screen then locked (30 s screen-off). Not a logout,
# checkpoint, wrong user, app update or VPN problem. The planner also never re-queued a session after the first one
# (next = now + gap, so it kept moving into the future).
# Everything here is unpinned and only ever makes the warm-up quieter than the owner caps (min(caps, ramp)).

def _lognormal_minutes(r: random.Random, s: dict) -> int:
    ln = s.get("session_minutes_lognormal") or {}
    import math
    v = r.lognormvariate(math.log(float(ln.get("median", 8))), float(ln.get("sigma", 0.45)))
    return int(round(min(float(ln.get("max", 18)), max(float(ln.get("min", 4)), v))))


def _hm(v: str) -> tuple[int, int]:
    h, m = str(v).split(":")
    return int(h), int(m)


def _in_window(t: datetime, s: dict) -> bool:
    a, b = s.get("account_window_miami") or ["08:30", "23:30"]
    return a <= t.astimezone(MIAMI).strftime("%H:%M") < b


def _to_window(t: datetime, s: dict) -> datetime:
    """The first moment >= t inside the account window (Miami) and outside every quiet window."""
    a, _b = s.get("account_window_miami") or ["08:30", "23:30"]
    for _ in range(12):
        if not _in_window(t, s):
            loc = t.astimezone(MIAMI)
            h, m = _hm(a)
            st = loc.replace(hour=h, minute=m, second=0, microsecond=0)
            if st <= loc:
                st += timedelta(days=1)
            t = st.astimezone(timezone.utc)
        if in_quiet(t, s):
            t = out_of_quiet(t, s)
            continue
        if _in_window(t, s):
            return t
    return t


def _avoid_hours() -> list[int]:
    try:
        return [int(h) for h in (json.loads(ROLLUP.read_text(encoding="utf-8")).get("avoid_hours_utc") or [])]
    except (OSError, ValueError, TypeError):
        return []


def _last_other_end(account: str, d: dict) -> datetime | None:
    """When the phone was last busy with ANOTHER account (its last live session, or a queued live request)."""
    best = None
    for pid, rec in (d.get("accounts") or {}).items():
        if pid == account:
            continue
        for x in rec.get("sessions") or []:
            t = _parse(x.get("ended_at"))
            if t and not x.get("dry_run") and (best is None or t > best):
                best = t
    for r in d.get("requests") or []:
        if r.get("account") != account and r.get("status") == "queued" and not r.get("dry_run"):
            t = _parse(r.get("at"))
            if t:
                t = t + timedelta(minutes=int((r.get("plan") or {}).get("minutes") or 10) + 10)
                best = t if best is None or t > best else best
    return best


def human_next(account: str, rec: dict, ck: dict, s: dict, d: dict | None = None) -> datetime:
    """v240 next live session. Stable between ticks (seeded by account, day, sessions done and the last end), random minute
    inside the account window, >= the min gap after this account's last session, never back-to-back with another account,
    learned bad hours avoided, and blocked_until (alert / 24 h soft-fail back-off) respected."""
    d = d or _read()
    cp, dn = caps(account, ck["day"], s), _done(rec, ck["day"])
    lives = [x for x in rec.get("sessions") or [] if not x.get("dry_run") and x.get("ended_at")]
    last = max([_parse(x["ended_at"]) for x in lives] or [None], key=lambda t: t or datetime.min.replace(tzinfo=timezone.utc))
    r = _rng("hn", account, ck["day"], dn["sessions"], _iso(last) if last else "-")
    if ck["started_at"] and dn["sessions"] >= cp["sessions"] and ck.get("day_end"):
        t = _parse(ck["day_end"])                                     # today's sessions are used: the next warm-up day
    elif last:
        t = last + timedelta(minutes=s["min_gap_between_sessions_min"] * r.uniform(1.0, 1.7))
    else:                                                             # first session: a stable anchor, not "now"
        t = max([x for x in (_parse(rec.get("enrolled_at")), _parse(rec.get("v240_anchor")),
                             _parse((d.get("rollout") or {}).get("passed_at"))) if x] or [_now()])
    bu = _parse(rec.get("blocked_until"))
    if bu and bu > t:
        t = bu
    other = _last_other_end(account, d)
    lo, hi = s.get("min_gap_between_accounts_min") or [25, 70]
    if other and other + timedelta(minutes=lo) > t:
        t = other + timedelta(minutes=r.uniform(lo, hi))
    t = _to_window(t, s)
    t += timedelta(minutes=r.uniform(0, 75), seconds=r.randint(0, 59))   # no fixed minute
    avoid = set(_avoid_hours())
    for _ in range(6):
        if t.astimezone(timezone.utc).hour in avoid:
            t += timedelta(minutes=60 + r.randint(0, 20))
        t = _to_window(t, s)
        if t.astimezone(timezone.utc).hour not in avoid:
            break
    return t


def human_start(account: str, t: datetime, s: dict, rec: dict) -> datetime:
    """Hook used by next_session(): v240 replaces the old 'now + gap' (which never came due) with human_next()."""
    a = _accounts().get(account) or {}
    ck = clock(a, rec)
    if not ck["started_at"]:
        ck = {**ck, "day": 1}
    return human_next(account, rec, ck, s)


def _niche_terms(account: str, s: dict) -> list[str]:
    per = ((_read().get("niche") or {}).get(account) or {}).get("terms")
    return [str(x) for x in (per or s.get("niche_terms") or []) if str(x).strip()]


def _segments(r: random.Random, plan: dict, budget: dict, minutes: int, s: dict, day: int, queries: list, handles: list) -> list:
    """Draw the session: feed first (pre-flight lands on it), then a weighted mix of feed / Reels / search / profile, with
    occasional idle; seconds per segment add up to about the session length."""
    mix = s.get("passive_mix") or {"feed": .35, "reels": .4, "search": .15, "profile": .1}
    total, segs = minutes * 60, []
    segs.append({"do": "feed", "s": int(r.uniform(45, 120))})
    used = segs[0]["s"]
    q, h = list(queries), list(handles)
    left = {"search": int(budget["searches"]), "profile": int(budget["profiles"])}
    while used < total - 20 and len(segs) < 24:
        kinds = [k for k in mix if k in ("feed", "reels") or left.get(k, 0) > 0 and (k != "search" or q) and (k != "profile" or h)]
        k = r.choices(kinds, weights=[mix[x] for x in kinds])[0]
        if k == "feed":
            seg = {"do": "feed", "s": int(r.uniform(40, 150))}
        elif k == "reels":
            seg = {"do": "reels", "s": int(r.uniform(60, 240))}
        elif k == "search":
            seg = {"do": "search", "q": q.pop(0), "s": int(r.uniform(60, 180)), "open_profiles": r.randint(0, 2)}
            left["search"] -= 1
        else:
            seg = {"do": "profile", "handle": h.pop(0), "s": int(r.uniform(40, 120)), "via": r.choice(["search", "search", "link"])}
            left["profile"] -= 1
        if segs and seg["do"] == segs[-1]["do"] and seg["do"] in ("feed", "reels"):
            segs[-1]["s"] += seg["s"]
        else:
            segs.append(seg)
        used += seg["s"]
        if r.random() < 0.18:
            segs.append({"do": "idle", "s": int(r.uniform(8, 50))})
            used += segs[-1]["s"]
    if q and left["search"] > 0 and not any(x["do"] == "search" for x in segs):   # Day 1 US signal: at least one search
        segs.insert(r.randint(1, len(segs)), {"do": "search", "q": q.pop(0), "s": int(r.uniform(60, 160)),
                                              "open_profiles": r.randint(0, 2)})
    return segs


def _plan_sig(segs: list, plan: dict) -> str:
    key = json.dumps([[x["do"], x.get("q"), x.get("handle"), x.get("s")] for x in segs] + [plan.get("likes"), plan.get("follows")])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def human_plan(account: str, rec: dict, plan: dict, cp: dict, dn: dict, left_sessions: int, s: dict, d: dict | None) -> dict:
    """v240 plan: a seeded random draw (seed logged), log-normal length, mostly passive, ramped likes/follows, niche +
    US-signal searches, never the same sequence twice for an account."""
    import secrets
    prev = {x.get("plan_sig") for x in rec.get("sessions") or []} | {
        (r.get("plan") or {}).get("sig") for r in (d or _read()).get("requests") or [] if r.get("account") == account}
    day = plan["day"]
    for _ in range(8):
        seed = secrets.randbits(48)
        r = random.Random(seed)
        minutes = _lognormal_minutes(r, s)
        share = lambda k: max(0, int(cp.get(k, 0)) - int(dn.get(k, 0)))
        part = lambda v: (v // left_sessions + (1 if v % left_sessions and r.random() < .5 else 0)) if v else 0
        likes = 0 if plan.get("screenshots_only") else part(share("likes"))
        follows = 0 if plan.get("screenshots_only") else part(share("follows"))
        budget = {"searches": max(1, part(max(1, int(cp.get("searches", 1))))), "profiles": part(int(cp.get("profiles", 2)))}
        niche = _niche_terms(account, s)
        r.shuffle(niche)
        us = list(s["day1_queries"])
        r.shuffle(us)
        queries = ([us[0]] if day == 1 else []) + [x for x in niche if x not in us[:1]]   # Day 1 keeps the Miami US signal
        handles = list(plan.get("handles") or []) if day >= 2 else []
        segs = _segments(r, plan, budget, minutes, s, day, queries, handles)
        new = {**plan, "v": 240, "seed": seed, "minutes": minutes, "likes": likes, "follows": follows, "comments": 0,
               "reels": max(3, part(share("reels"))), "segments": segs,
               "queries": [x["q"] for x in segs if x["do"] == "search"],
               "handles": [x["handle"] for x in segs if x["do"] == "profile" and x.get("handle")],
               "like_rules": {"min_dwell_s": s["like_min_dwell_s"], "min_items_between": s["like_min_items_between"],
                              "p": 0.35 if day >= 4 else 0.2},
               "follow_rules": {"max_followers": s["follow_max_followers"], "niche_only": True, "p": 0.3},
               "typing": {"char_s": [0.08, 0.32], "typo_p": s["typo_p"]},
               "dwell": {"skip_p": 0.4, "skip_s": [1.2, 3.5], "watch_s": [5, 22], "full_p": 0.18, "rewatch_p": 0.04},
               "swipe": {"ms": [180, 650], "x_jitter": 60, "len": [0.32, 0.6]},
               "expected": {"vpn_app": s.get("expected_vpn_app"), "handle": (_accounts().get(account) or {}).get("ig_handle")},
               "ramp_day": day, "proposed_v240": True}
        new["sig"] = _plan_sig(segs, new)
        if new["sig"] not in prev:
            return new
    return new


def outcome_log(req: dict, row: dict, rec: dict) -> None:
    """One line per session outcome with its features (for the daily rollup)."""
    try:
        px = row.get("proxy") or {}
        ended = _parse(row.get("ended_at")) or _now()
        st = _parse(row.get("started_at")) or ended
        line = {"at": _iso(ended), "account": req["account"], "request_id": req["id"], "device_user": req.get("device_user"),
                "proxy": " / ".join(str(px.get(k)) for k in ("always_on", "vpn") if px.get(k)) or "none",
                "hour_utc": st.astimezone(timezone.utc).hour, "hour_miami": st.astimezone(MIAMI).hour,
                "day_of_age": req["plan"].get("day"), "dry_run": req["dry_run"], "status": row.get("status"),
                "failure_class": row.get("failure_class"), "actions": row.get("actions"), "plan_sig": req["plan"].get("sig"),
                "minutes_planned": req["plan"].get("minutes"), "v": req["plan"].get("v")}
        with open(OUTCOMES, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _outcomes(days: float) -> list[dict]:
    cut = _now() - timedelta(days=days)
    out = []
    try:
        for ln in OUTCOMES.read_text(encoding="utf-8").splitlines():
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if (_parse(x.get("at")) or cut) >= cut:
                out.append(x)
    except OSError:
        pass
    return out


def daily_rollup(force: bool = False, write: bool = True) -> dict:
    """Once a day (ICT date): failure patterns per proxy / hour / account / phone user; bad hours (>= N fails and no success
    in the window, at most max_avoid_hours) feed human_next(); accounts with repeated soft fails are flagged for Rosie."""
    s = settings()
    L = s.get("learn") or {}
    today = datetime.now(ICT).date().isoformat()
    try:
        old = json.loads(ROLLUP.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    if not force and old.get("day") == today:
        return old
    rows = [x for x in _outcomes(float(L.get("window_days", 7))) if not x.get("dry_run")]
    ok = lambda x: x.get("status") == "done" and not x.get("failure_class") and int((x.get("actions") or {}).get("reels") or 0) > 0
    groups: dict = {}
    for x in rows:
        for dim in ("proxy", "hour_utc", "account", "device_user"):
            g = groups.setdefault(dim, {}).setdefault(str(x.get(dim)), {"ok": 0, "fail": 0, "classes": {}})
            if ok(x):
                g["ok"] += 1
            else:
                g["fail"] += 1
                c = x.get("failure_class") or x.get("status") or "unknown"
                g["classes"][c] = g["classes"].get(c, 0) + 1
    flags, mf = [], int(L.get("avoid_hour_min_fails", 2))
    for dim, gs in groups.items():
        for k, g in gs.items():
            if g["fail"] >= mf and g["ok"] == 0:
                flags.append({"dim": dim, "key": k, "fails": g["fail"], "classes": g["classes"]})
    avoid = sorted((int(f["key"]) for f in flags if f["dim"] == "hour_utc"), key=lambda h: -groups["hour_utc"][str(h)]["fail"])
    out = {"schema": "warmup_rollup.v1", "day": today, "at": _iso(_now()), "window_days": L.get("window_days", 7),
           "sessions": len(rows), "ok": sum(1 for x in rows if ok(x)), "groups": groups, "flags": flags,
           "avoid_hours_utc": sorted(avoid[: int(L.get("max_avoid_hours", 4))]),
           "note": "proposed v240 learning: bad hours are skipped by the scheduler; accounts / proxies with repeated fails go to Rosie"}
    if write:
        try:
            tmp = ROLLUP.with_name(ROLLUP.name + ".v240.tmp")
            tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, ROLLUP)
        except OSError:
            pass
    return out


def _v240_pass(x: dict) -> bool:
    return (not x.get("dry_run") and x.get("status") == "done" and not x.get("failure_class") and bool(x.get("plan_sig"))
            and int((x.get("actions") or {}).get("reels") or 0) > 0)


def rollout_state(s: dict | None = None, d: dict | None = None) -> dict:
    """Test on 1 account first: only the canary gets live sessions until it has pass_needed clean v240 sessions (pre-flight
    passed, Instagram home, Reels watched); then the stage moves to 'all' by itself (recorded in warmup.json)."""
    s, d = s or settings(), d or _read()
    cfg = s.get("rollout") or {}
    cur = d.get("rollout") or {}
    if cur.get("stage") == "all" or cfg.get("stage") == "all":
        return {"stage": "all", "canary": cur.get("canary") or cfg.get("canary"), "passed_at": cur.get("passed_at")}
    live = sorted(k for k, v in (d.get("live") or {}).items() if v.get("on") and not _retired(k))   # v241: never a retired canary
    canary = cfg.get("canary") if cfg.get("canary") in live else (live[0] if live else cfg.get("canary"))
    if canary and _retired(canary):
        return {"stage": "canary", "canary": None, "passes": 0, "pass_needed": int(cfg.get("pass_needed", 1)),
                "note": "v241: the canary account is retired; the next live account becomes the canary"}
    passes = [x for x in ((d.get("accounts") or {}).get(canary) or {}).get("sessions") or [] if _v240_pass(x)]
    if len(passes) >= int(cfg.get("pass_needed", 1)):
        d = _read()
        d["rollout"] = {"stage": "all", "canary": canary, "passed_at": _iso(_now()), "by": "auto (canary passed)",
                        "evidence": passes[-1].get("request_id")}
        _write(d)
        _event(f"warm-up v240: canary {canary} passed ({passes[-1].get('request_id')}); rolling out to every live account")
        return {"stage": "all", "canary": canary, "passed_at": d["rollout"]["passed_at"], "just_passed": True}
    return {"stage": "canary", "canary": canary, "passes": len(passes), "pass_needed": int(cfg.get("pass_needed", 1))}


def plan_preview(account: str) -> dict:
    """Read-only: the plan the next live session would get (nothing queued, nothing written)."""
    s, d = settings(), _read()
    a = _accounts().get(account)
    if not a:
        raise LookupError("account not in the account registry")
    rec = copy.deepcopy(d["accounts"].get(account) or {"sessions": []})
    ck = clock(a, rec)
    ck = ck if ck["started_at"] else {**ck, "day": 1}
    return {"account": account, "clock": ck, "caps": caps(account, ck["day"] if ck["day"] in (1, 2) else ck["day"], s),
            "next_session_at": next_session(account, rec, clock(a, rec), s), "rollout": rollout_state(s, d),
            "plan": plan_session(account, rec, ck, dry_run=False, d=d), "preview_only": True}


def v240_migrate(dry: bool = True) -> dict:
    """One-time (deploy): the Oct 28 live sessions never reached Instagram (0 actions, diagnosis above). They are tagged
    app_error so they no longer count as warm-up sessions, and an account whose 48 h clock was started ONLY by such sessions
    gets its clock back (it starts again at its first real session). The old start is kept in history."""
    d = _read()
    out = []
    for pid, rec in (d.get("accounts") or {}).items():
        lives = [x for x in rec.get("sessions") or [] if not x.get("dry_run")]
        zero = [x for x in lives if x.get("status") == "stopped" and not any((x.get("actions") or {}).values())
                and "instagram home not shown" in str(x.get("stop_reason") or "")]
        for x in zero:
            x.setdefault("failure_class", "app_error")
            x.setdefault("diagnosis_v240", "home checked once 6-12 s after a cold start; Back on the first-run notification "
                                           "prompt closed Instagram; screen locked (30 s). Not logout/checkpoint/VPN.")
        if zero and len(zero) == len(lives) and rec.get("started_at") and not rec.get("done_at"):
            rec.setdefault("history", []).append({"at": _iso(_now()), "what": "v240 clock reset", "old_started_at": rec["started_at"],
                                                  "why": "every live session had 0 actions (never reached Instagram home)"})
            out.append({"account": pid, "old_started_at": rec["started_at"], "tagged": [x["request_id"] for x in zero]})
            rec["started_at"] = None
            rec["v240_anchor"] = _iso(_now())
        elif zero:
            out.append({"account": pid, "tagged": [x["request_id"] for x in zero], "clock": "kept"})
    if not dry:
        _write(d)
    return {"dry_run": dry, "changed": out}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "handles", "step", "pending", "record", "tick", "phone", "live", "plan", "rollup",
                                    "rollout"])
    ap.add_argument("account", nargs="?")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--set")
    ap.add_argument("--user", type=int)
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--words", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "phone":
        out = device_user_set(a.account, a.user, owner_words=a.words, by="cli", dry_run=a.dry)
    elif a.cmd == "live":
        out = live_set(a.account, not a.off, owner_words=a.words, by="cli", dry_run=a.dry)
    elif a.cmd == "status":
        out = status(a.account)
    elif a.cmd == "handles":
        out = handles_set(a.set.split(","), by="cli") if a.set is not None else handles_list()
    elif a.cmd == "step":
        out = request_step(a.account, dry_run=not a.live)
    elif a.cmd == "pending":
        out = pending()
    elif a.cmd == "record":
        out = record(json.loads(sys.stdin.read()))
    elif a.cmd == "plan":
        out = plan_preview(a.account)
    elif a.cmd == "rollup":
        out = daily_rollup(force=True, write=not a.dry)
    elif a.cmd == "rollout":
        out = rollout_state()
    else:
        out = tick()
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
