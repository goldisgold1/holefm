"""Apify intake for Sourcing (apify-1113).

Vincent 2026-11-13: "the new migrations to Apifys to Be more reliable and at scale, which dramatically increase the speed of the
Markets bots for insights and cluster inputs" and "when we analyzes the positoning we need a profile grids to see the profile grids
positooning". Price he pays: $2.30 per 1,000 results (Starter), $1.50 at scale.

Replaces the burner browser for the watched creators (core/sourcing.py keeps the burner as the fallback when Apify is off, has no
token, or is paused after failures):
  REELS    the reel actor: the latest N Reels per due creator -> the same Reel rows as the burner (core/sourcing.merge), so labels,
           the Analyst queue, outliers and trends read them unchanged.
  PROFILE  the profile actor (1 result per creator): bio, link, name, followers (+ the weekly series), highlights count, the latest
           posts and related profiles.
  GRID     a profile grid image per creator (avatar, name, bio, followers, then the latest 12 posts 3 across, pinned first):
           state/profile_grids/<handle>.png + .json. Images are saved at scrape time (Instagram's links expire).
  CANDIDATES  related profiles of the watched creators that are not watched yet -> state/creator_candidates.json, and once a week a
           Decision for Vincent (creators are his list) with the best ones. Nothing is added by itself (only Vincent / Elle add).
Token: APIFY_TOKEN in the environment or in /home/admin/reels-expert/.env (never stored, printed or logged here).
Limits (state/trend_settings.json): apify_max_results_day (default 700 ~ $1.6/day at $2.30), apify_results_per_creator (30),
apify_max_creators_per_run (10). A run that would pass the day's cap is cut to fit or skipped. 3 failed calls in a row pause Apify
for 6 h (the burner takes over meanwhile). Every call has a timeout.
Money (ap1128 P): every actor we use is PAY PER EVENT (a price per result, some with a start fee; the related-profiles actor is $0.01 per
profile). Each call records what Apify charged for that run (read back from the run), else an estimate from ACTOR_PRICES, and the day's
dollars are the sum of the calls. The day's cap counts dollars too: apify_max_usd_day, by default the result cap in dollars
(apify_max_results_day x apify_price_per_1000 / 1000 = $1.61). `reconcile` sets each day's dollars to Apify's own run list.
There is no monthly Apify cap.
fix1201 (owner Dec 1): an off switch for all of it (scrape_on, state/upstream.json switches.market_scrape) and ONE bounded market round
on demand (market_round).
fix1201 batchB (owner Dec 1): scrape_plan tells the burner scrapers of competitor carousels and Story ideas what they may read while the
switch is off (one pass after a market round, a person's Refresh now); a market round or a by-hand read saves each creator's profile
picture to competitors/<handle>/profile/avatar.jpg (avatar_path), with the one download the grid picture makes.
CLI: python -m core.apify_intake status | tick [--dry] | check <handle> | round --reason TEXT --by NAME [--targets a,b] [--dry] [--max-usd X]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import textwrap
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("APIFY_STATE_DIR") or ROOT / "state")
USAGE = STATE / "apify_usage.json"
GRIDS = STATE / "profile_grids"
CANDS = STATE / "creator_candidates.json"
ENV_FILE = ROOT / ".env"
API = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
DEFAULTS = {"apify_on": True, "apify_reel_actor": "apify~instagram-reel-scraper", "apify_profile_actor": "apify~instagram-profile-scraper",
            "apify_results_per_creator": 30, "apify_max_results_day": 700, "apify_max_creators_per_run": 10,
            "apify_price_per_1000": 2.30, "market_round_max_usd": 1.50,
            "market_round_month_usd": 20.0}   # fix1201 TARGETS (owner Dec 1): a round "about $1-2", the month "about $20"
# ap1128 P: what each actor charges per result / per run start (Apify pricingInfos, our tier, read Nov 28). An estimate only when the run's
# own charge cannot be read back; an actor not listed is estimated at apify_price_per_1000.
ACTOR_PRICES = {"apify~instagram-reel-scraper": {"per_result": 0.0026, "start": 0.001},
                "apify~instagram-profile-scraper": {"per_result": 0.0026, "start": 0.0},
                "afanasenko~instagram-related-profiles-scraper": {"per_result": 0.01, "start": 0.0}}
FAIL_PAUSE_H, FAIL_MAX = 6, 3
CALL_TIMEOUT_S = 290
CALL_HOOK = None      # tests: fn(actor, payload, max_items) -> list
IMG_HOOK = None       # tests: fn(url) -> bytes | None
RUN_COST_HOOK = None  # tests: fn(actor, since_epoch) -> usd | None (Apify's charge for the run just made)
# fix1201 (owner Dec 1 2026, via the coordinator: "the data we have is enough to map the market for the next two months, so constant
# scraping stops"): ONE off switch for competitor scraping, state/upstream.json switches.market_scrape. While it is false no Apify actor
# runs (call() refuses before any run, spend or record) and the scheduled Sourcing scrape and the creator feed stop; only a market round
# (market_round, on demand, a fixed dollar cap) or a read a person asked for by hand (sourcing.by_hand) goes through, inside allowed().
SWITCH = "market_scrape"
SWITCH_HOOK = None         # tests: fn() -> bool
ROUND_FRESH_DAYS = 7       # GUESS: a creator read in the last 7 days is fresh enough to skip in a market round
ROUND_PASS_DAYS = 7        # TARGET (fix1201 batchB): after a market round starts, the carousel + Story idea scrapers make their one pass
COMPETITORS = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")   # fix1201 batchB 4e: <handle>/profile/avatar.jpg
_ALLOW: dict | None = None  # set while a market round or a by-hand read runs: {"why", "usd", "results", "calls", "exact"}


class ScrapeOff(RuntimeError):
    """Competitor scraping is switched off: the call was refused before any run, spend or record."""


def scrape_on(state_dir: Path | None = None) -> bool:
    """fix1201: the one off switch, switches.market_scrape in upstream.json of the caller's state folder (the live state/ on the server).
    No file = on, as before the switch; false = off; a file that is there but cannot be read = off (the money stays safe). Read fresh
    on every call, so a flip counts at once."""
    if SWITCH_HOOK is not None:
        return bool(SWITCH_HOOK())
    p = Path(state_dir or STATE) / "upstream.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    sw = doc.get("switches", {}) if isinstance(doc, dict) else None
    if not isinstance(sw, dict):
        return False
    return bool(sw.get(SWITCH, True))


def scrape_plan(state_dir: Path | None = None, now: datetime | None = None) -> dict:
    """fix1201 batchB (owner Dec 1 2026: competitor carousel and Story idea scraping "on the same plan as Reels": with the monthly
    market round and its triggers, not every few minutes; a person's Refresh now still works). What the burner scrapers
    (core/carousel_sources, core/story_inspo) may read now, from the files of one state folder, read fresh on every call:
      on     competitor scraping is on (scrape_on): they keep their own cadence, as before
      round  the newest market round that started in the last ROUND_PASS_DAYS: {"at": epoch, "targets": set of handles, or None = all
             their creators, "reason"}; while off, each creator is read once after it started. None = no round in the window or the
             round log cannot be read
      asked  {handle: epoch}: a person's Refresh now on Sourcing (sourcing.json manual_refresh_at); while off, read once per press
    Nothing here buys, opens or writes anything."""
    sd = Path(state_dir or STATE)
    now_s = (now or _now()).timestamp()
    rnd = None
    try:
        last = ((_read(sd / "apify_usage.json", {}) or {}).get("rounds") or [None])[-1] or {}
        at = _epoch(last.get("at"))
        if at and 0 <= now_s - at <= ROUND_PASS_DAYS * 86400:
            tg = last.get("targets")
            rnd = {"at": at, "targets": ({str(h).strip().lstrip("@").lower() for h in tg} if isinstance(tg, list) else None),
                   "reason": str(last.get("reason") or "")[:200]}
    except Exception:  # noqa: BLE001  an unreadable round log = no round (nothing extra is read)
        rnd = None
    asked = {}
    try:
        for h, row in ((_read(sd / "sourcing.json", {}) or {}).get("handles") or {}).items():
            t = _epoch((row or {}).get("manual_refresh_at"))
            if t and not (row or {}).get("removed_at"):
                asked[str(h).lower()] = t
    except Exception:  # noqa: BLE001
        asked = {}
    return {"on": scrape_on(sd), "round": rnd, "asked": asked}


@contextmanager
def allowed(why: str):
    """fix1201: lets Apify calls through while the switch is off (a market round, or a read a person asked for by hand) and adds up
    what those calls cost (Apify's charge read back, else the estimate, the same figure the day's caps count)."""
    global _ALLOW
    prev, _ALLOW = _ALLOW, {"why": str(why), "usd": 0.0, "results": 0, "calls": 0, "exact": True}
    try:
        yield _ALLOW
    finally:
        _ALLOW = prev


def _tally(n: int, usd: float, exact: bool) -> None:
    if _ALLOW is not None:
        _ALLOW["usd"] = round(_ALLOW["usd"] + float(usd or 0), 6)
        _ALLOW["results"] += int(n)
        _ALLOW["calls"] += 1
        _ALLOW["exact"] = bool(_ALLOW["exact"] and exact)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def settings() -> dict:
    s = dict(DEFAULTS)
    t = _read(ROOT / "state" / "trend_settings.json", {}) or {}
    s.update({k: t[k] for k in DEFAULTS if k in t})
    return s


def _token() -> str | None:
    t = os.environ.get("APIFY_TOKEN")
    if t:
        return t.strip()
    try:
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("APIFY_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    except OSError:
        pass
    return None


def usage() -> dict:
    u = _read(USAGE, {}) or {}
    u.setdefault("days", {})
    u.setdefault("fails", 0)
    return u


def state() -> dict:
    """{on, why}: whether the Apify path runs now (and why not)."""
    s, u = settings(), usage()
    if not s["apify_on"]:
        return {"on": False, "why": "switched off (trend_settings apify_on)"}
    if not (CALL_HOOK or _token()):
        return {"on": False, "why": "no APIFY_TOKEN on the server yet"}
    if u.get("paused_until") and _now().timestamp() < datetime.fromisoformat(u["paused_until"].replace("Z", "+00:00")).timestamp():
        return {"on": False, "why": f"paused after {FAIL_MAX} failed calls until {u['paused_until']}"}
    return {"on": True, "why": ""}


def _std_price() -> float:
    """$ per result at the standard (flat) price: what one result of the day's result cap is worth."""
    return max(float(settings()["apify_price_per_1000"]) / 1000, 1e-6)


def usd_cap_day() -> float:
    """ap1128 P: the day's Apify dollar cap. apify_max_usd_day when set, else the existing result cap in dollars (no new number)."""
    s = settings()
    v = s.get("apify_max_usd_day")
    if v not in (None, ""):
        return float(v)
    return int(s["apify_max_results_day"]) * float(s["apify_price_per_1000"]) / 1000


def usd_left_today(u: dict | None = None) -> float:
    u = u or usage()
    return max(0.0, usd_cap_day() - float((u["days"].get(_now().date().isoformat()) or {}).get("usd") or 0))


def left_today(u: dict | None = None) -> int:
    """Results the day still allows: the result cap AND the dollar cap (dollars left / the standard price per result)."""
    u = u or usage()
    day = _now().date().isoformat()
    by_results = max(0, int(settings()["apify_max_results_day"]) - int((u["days"].get(day) or {}).get("results") or 0))
    return max(0, min(by_results, int(usd_left_today(u) / _std_price() + 1e-6)))


def estimate_usd(actor: str, n: int) -> float:
    pr = ACTOR_PRICES.get(actor)
    if not pr:
        return round(int(n) * _std_price(), 6)
    return round(float(pr.get("start") or 0) + int(n) * float(pr["per_result"]), 6)


def _run_cost(actor: str, since: float, tok: str | None) -> float | None:
    """Apify's own charge (usageTotalUsd) for the run of `actor` we just made: its last run, started after `since`. None = unknown."""
    if RUN_COST_HOOK:
        return RUN_COST_HOOK(actor, since)
    if CALL_HOOK or not tok:
        return None
    try:
        import requests
        r = requests.get(f"https://api.apify.com/v2/acts/{actor}/runs/last", headers={"Authorization": f"Bearer {tok}"}, timeout=20)
        d = ((r.json() or {}).get("data") or {}) if r.ok else {}
        st = datetime.fromisoformat(str(d.get("startedAt") or "").replace("Z", "+00:00")).timestamp() if d.get("startedAt") else 0
        if st < since - 5 or d.get("usageTotalUsd") is None:
            return None
        return float(d["usageTotalUsd"])
    except Exception:  # noqa: BLE001  unknown charge: the estimate is recorded instead
        return None


def _record(actor: str, n: int, usd: float, exact: bool, ok: bool) -> None:
    u = usage()
    day = _now().date().isoformat()
    rec = u["days"].setdefault(day, {"results": 0, "usd": 0.0, "calls": 0})
    rec["results"] = int(rec.get("results") or 0) + n
    rec["calls"] = int(rec.get("calls") or 0) + 1
    rec["usd"] = round(float(rec.get("usd") or 0) + usd, 4)
    ba = rec.setdefault("by_actor", {}).setdefault(actor, {"calls": 0, "results": 0, "usd": 0.0, "exact": 0, "estimated": 0})
    ba["calls"] += 1
    ba["results"] += n
    ba["usd"] = round(ba["usd"] + usd, 4)
    ba["exact" if exact else "estimated"] += 1
    if ok:
        u["fails"], u["last_ok_at"] = 0, _iso()
    else:
        u["fails"] = int(u.get("fails") or 0) + 1
        if u["fails"] >= FAIL_MAX:
            u["paused_until"] = _iso(_now() + timedelta(hours=FAIL_PAUSE_H))
            u["fails"] = 0
    u["days"] = {k: v for k, v in sorted(u["days"].items())[-60:]}
    _write(USAGE, u)


LAST_CALL: dict = {}   # ap1128 P: {actor, results, usd, exact, failed} of the last call (creator_feed counts its spend from it)


def call(actor: str, payload: dict, max_items: int, timeout_s: int | None = None) -> list:
    """One synchronous actor run; its items. Counts the results AND what Apify charged against the day's caps (results and dollars);
    a pay-per-result call is cut to what the dollars left can buy, and Apify is told the most it may charge (maxTotalChargeUsd).
    A failed call that Apify still charged is recorded too. Failures pause after FAIL_MAX in a row.
    fix1201: refused (ScrapeOff) while competitor scraping is switched off, unless inside allowed() (a market round / a by-hand read)."""
    if _ALLOW is None and not scrape_on():
        raise ScrapeOff("competitor scraping is switched off (market_scrape): only a market round or a read a person asked for runs")
    u = usage()
    room, usd_room = left_today(u), usd_left_today(u)
    pr = ACTOR_PRICES.get(actor) or {}
    if pr:
        room = min(room, int((usd_room - float(pr.get("start") or 0)) / float(pr["per_result"]) + 1e-6))
    if room <= 0:
        raise RuntimeError("the day's Apify cap is used up (results or dollars)")
    max_items = max(1, min(int(max_items), room))
    tmo = int(timeout_s or CALL_TIMEOUT_S)
    t0, tok = _now().timestamp(), None
    LAST_CALL.clear()
    try:
        if CALL_HOOK:
            items = CALL_HOOK(actor, payload, max_items)
        else:
            import requests
            tok = _token()
            if not tok:
                raise RuntimeError("no APIFY_TOKEN")
            r = requests.post(API.format(actor=actor), params={"maxItems": max_items, "timeout": max(10, tmo - 10),
                                                               "maxTotalChargeUsd": f"{usd_room:.4f}"},
                              headers={"Authorization": f"Bearer {tok}"}, json=payload, timeout=tmo)
            if not r.ok:
                raise RuntimeError(f"Apify {r.status_code}: {r.text[:200]}")
            items = r.json()
        items = [x for x in (items or []) if isinstance(x, dict)][:max_items]
    except Exception:
        cost = _run_cost(actor, t0, tok)
        _record(actor, 0, float(cost or 0.0), cost is not None, ok=False)
        _tally(0, float(cost or 0.0), cost is not None)
        LAST_CALL.update(actor=actor, results=0, usd=float(cost or 0.0), exact=cost is not None, failed=True)
        raise
    cost = _run_cost(actor, t0, tok)
    est = estimate_usd(actor, len(items))
    # a charge read right after the run can still be adding up (Nov 28: $0.104 read, $0.1196 final for 46 profiles): every result is a
    # charged event, so what the results alone cost is the floor; `reconcile` later sets the day to Apify's final figures.
    exact = cost is not None and float(cost) >= est - 1e-9
    usd = float(cost) if exact else est
    _record(actor, len(items), usd, exact, ok=True)
    _tally(len(items), usd, exact)
    LAST_CALL.update(actor=actor, results=len(items), usd=usd, exact=exact, failed=False)
    return items


def reconcile(runs: list | None = None, log=print) -> dict:
    """ap1128 P: set each recorded day's dollars to the sum of Apify's own run charges (usageTotalUsd) for that UTC day. Days we hold no
    record of are never added; results / calls are kept. Same input twice = same file. {day: {was, now}}."""
    if runs is None:
        import requests
        tok = _token()
        if not tok:
            raise RuntimeError("no APIFY_TOKEN")
        runs, off = [], 0
        oldest = sorted(usage()["days"])[:1]
        while True:
            r = requests.get("https://api.apify.com/v2/actor-runs", params={"desc": 1, "limit": 200, "offset": off},
                             headers={"Authorization": f"Bearer {tok}"}, timeout=30)
            r.raise_for_status()
            page = (r.json().get("data") or {}).get("items") or []
            runs += page
            if len(page) < 200 or not oldest or str(page[-1].get("startedAt") or "")[:10] < oldest[0]:
                break
            off += 200
    per: dict = {}
    for x in runs:
        d = str(x.get("startedAt") or "")[:10]
        if d and x.get("usageTotalUsd") is not None:
            per[d] = per.get(d, 0.0) + float(x["usageTotalUsd"])
    u = usage()
    out = {}
    for d, usd in per.items():
        rec = u["days"].get(d)
        if rec is None:
            continue
        out[d] = {"was": rec.get("usd"), "now": round(usd, 4)}
        rec["usd"], rec["usd_source"] = round(usd, 4), "apify_runs"
    _write(USAGE, u)
    return out


# ------------------------------------------------------------------ mapping (tolerant: Apify field names vary by actor version)
def _g(x: dict, *keys):
    for k in keys:
        cur = x
        for part in k.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur not in (None, "", [], {}):
            return cur
    return None


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _epoch(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return int(v / 1000) if v > 1e12 else int(v)
    try:
        return int(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def reel_row(x: dict) -> dict | None:
    """One Apify item -> the burner's Reel shape (core/sourcing._clip). None when it is not a video / has no code."""
    code = _g(x, "shortCode", "shortcode", "code")
    typ = str(_g(x, "type", "productType") or "").lower()
    video = _g(x, "videoUrl", "video_url", "videoUrlHd")
    if not code or (typ and typ not in ("video", "clips", "reel", "igtv") and not video):
        return None
    views = _int(_g(x, "videoPlayCount", "playsCount", "igPlayCount", "videoViewCount", "viewsCount"))
    mi = x.get("musicInfo") if isinstance(x.get("musicInfo"), dict) else {}
    audio = None
    if mi:
        audio = ("Original audio" if mi.get("uses_original_audio") else " - ".join(
            str(v) for v in (mi.get("artist_name"), mi.get("song_name")) if v)) or None
    return {"code": str(code), "views": views, "plays": {k: v for k, v in (("play_count", _int(x.get("videoPlayCount"))),
                                                                         ("view_count", _int(x.get("videoViewCount")))) if v},
            "likes": _int(_g(x, "likesCount", "likes")), "comments": _int(_g(x, "commentsCount", "comments")),
            "posted_ts": _epoch(_g(x, "timestamp", "takenAtTimestamp", "taken_at")),
            "creator": str(_g(x, "ownerUsername", "owner.username", "username") or "").lower().lstrip("@") or None,
            "caption": str(_g(x, "caption") or "")[:1000], "audio": audio,
            "duration": _g(x, "videoDuration", "duration"), "pinned": bool(_g(x, "isPinned", "pinned")),
            "thumb": _g(x, "displayUrl", "thumbnailUrl", "images.0"), "video": video, "video_small": None}


def profile_row(x: dict) -> dict:
    posts = []
    for p in (x.get("latestPosts") or x.get("posts") or [])[:24]:
        if isinstance(p, dict) and _g(p, "displayUrl", "thumbnailUrl"):
            posts.append({"code": _g(p, "shortCode", "code"), "img": _g(p, "displayUrl", "thumbnailUrl"),
                          "type": str(_g(p, "type") or ""), "pinned": bool(_g(p, "isPinned", "pinned")),
                          "views": _int(_g(p, "videoPlayCount", "videoViewCount")), "likes": _int(_g(p, "likesCount")),
                          "at": _g(p, "timestamp"), "caption": str(_g(p, "caption") or "")[:300] or None})   # ap1129 F: her own words
    rel = []
    for r in (x.get("relatedProfiles") or [])[:40]:
        if isinstance(r, dict) and _g(r, "username"):
            rel.append({"handle": str(r["username"]).lower(), "name": str(_g(r, "full_name", "fullName") or "")[:80],
                        "private": bool(_g(r, "is_private", "private"))})
    return {"handle": str(_g(x, "username") or "").lower(), "full_name": str(_g(x, "fullName", "full_name") or "")[:120],
            "bio": str(_g(x, "biography", "bio") or "")[:400], "external_url": str(_g(x, "externalUrl", "external_url") or "")[:300],
            "followers": _int(_g(x, "followersCount", "followers")), "following": _int(_g(x, "followsCount", "following")),
            "posts_count": _int(_g(x, "postsCount")), "highlights": _int(_g(x, "highlightReelCount")),
            "avatar": _g(x, "profilePicUrlHD", "profilePicUrl"), "private": bool(_g(x, "private", "isPrivate")),
            "latest": posts, "related": rel, "fields": {k: _field(x, k) for k in WATCH_FIELDS}}


def item_error(x: dict) -> tuple | None:
    """ap1129 F: (handle, why) when a reader's item is an error row instead of data (Apify returns one per handle it could not read:
    {"inputUrl", "error", "errorDescription"}; e.g. "Empty or private data for provided input", an age-restricted page). None = data."""
    if not isinstance(x, dict) or not (x.get("error") or x.get("errorDescription")):
        return None
    m = re.search(r"instagram\.com/([A-Za-z0-9._]+)", str(x.get("inputUrl") or x.get("url") or ""))
    h = (m.group(1) if m else str(x.get("username") or "")).lower().lstrip("@")
    return h, str(x.get("errorDescription") or x.get("error"))[:160]


# SOURCING_ENG Nov 30: what an Apify error row means, in plain words (real rows seen Nov 28-30 on the reel reader).
EMPTY_CAUSES = (("not_found", ("not_found", "does not exist"), "profile not found on Instagram (renamed, deleted or banned)"),
                ("restricted", ("restricted",), "restricted profile (age or region gated): Apify cannot read it without a signed-in session"),
                ("empty_or_private", ("no_items", "empty or private"), "Apify returned no data: empty or private profile, or a renamed handle"))


def empty_cause(why: str | None, private: bool = False) -> tuple[str, str]:
    """(code, words) for a creator whose read returned no Reels. why = item_error()'s text (None = no error row came back)."""
    if private:
        return "private", "private account"
    w = str(why or "").lower()
    for code, keys, words in EMPTY_CAUSES:
        if w and any(k in w for k in keys):
            return code, f"{words} (Apify: {str(why)[:80]})"
    if w:
        return "apify_error", f"Apify error: {str(why)[:120]}"
    return "no_reason", "Apify returned no Reels and gave no reason"


# ap1128 N: a real read of 5 large creators (Nov 28) returned NO relatedProfiles and NO highlightReelCount, so the creator finder found
# zero candidates since it was built while looking as if it ran. Each read now says whether those fields came back at all.
WATCH_FIELDS = ("relatedProfiles", "highlightReelCount")


def _field(x: dict, k: str) -> str:
    """'absent' (key not returned), 'empty' (returned, nothing in it) or 'present'."""
    if k not in x:
        return "absent"
    return "empty" if x[k] in (None, "", [], {}) else "present"


def related_report(profs: list[dict], found: int, now: datetime | None = None) -> dict:
    """Plain words on whether the relatedProfiles path can find anyone this run."""
    n = len(profs)
    with_f = sum(1 for p in profs if (p.get("fields") or {}).get("relatedProfiles") == "present")
    seen = sum(1 for p in profs if (p.get("fields") or {}).get("relatedProfiles") in ("present", "empty"))
    no_hl = sum(1 for p in profs if (p.get("fields") or {}).get("highlightReelCount") == "absent")
    if n == 0:
        st, why = "no_reads", "no profile reads this run, so no related accounts could be looked for"
    elif with_f == 0:
        st = "absent"
        why = (f"the profile reader returned no relatedProfiles for any of the {n} creator(s) read" if seen == 0 else
               f"the profile reader returned an empty relatedProfiles list for all {n} creator(s) read")
        why += ": no new creator can come from this path"
    else:
        st, why = "ok", f"relatedProfiles came back for {with_f} of {n} creator(s): {found} new candidate(s) seen"
    return {"at": _iso(now), "status": st, "profiles_read": n, "with_field": with_f, "found": found,
            "highlight_count_absent": no_hl, "why": why}


_TYPES = {"image": "photo", "graphimage": "photo", "video": "reel", "graphvideo": "reel", "clips": "reel", "sidecar": "carousel",
          "graphsidecar": "carousel", "carousel": "carousel"}


def profile_side(prof: dict) -> dict:
    """upbank-1125 Task 4.1: the same profile_side shape as the burner (core/sourcing.profile_side_of) from Apify's profile row.
    The profile actor gives a highlight COUNT only: titles are never invented (highlights = [])."""
    posts = []
    for p in prof.get("latest") or []:
        ts = _epoch(p.get("at"))
        posts.append({"code": str(p.get("code") or ""), "type": _TYPES.get(str(p.get("type") or "").lower().replace("_", ""), "photo"),
                      "thumb": p.get("img"), "pinned": bool(p.get("pinned")), "taken_ts": ts})
    posts = [p for p in posts if p["code"]]
    posts.sort(key=lambda p: (not p["pinned"], -(p["taken_ts"] or 0)))
    grid = posts[:12]
    return {"highlights": [], "highlights_count": prof.get("highlights"), "grid": grid, "pinned": [p["code"] for p in grid if p["pinned"]],
            "has_story": False, "at": _iso()}


# ------------------------------------------------------------------ the profile grid image
def _img(url: str):
    from PIL import Image
    try:
        if IMG_HOOK:
            b = IMG_HOOK(url)
        else:
            import requests
            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            b = r.content if r.ok else None
        return Image.open(io.BytesIO(b)).convert("RGB") if b else None
    except Exception:  # noqa: BLE001  a missing image leaves a grey tile
        return None


def avatar_path(handle) -> Path | None:
    """fix1201 batchB 4e: where a creator's profile picture is kept: competitors/<handle>/profile/avatar.jpg. None = not a handle."""
    h = re.sub(r"[^a-z0-9._]", "", str(handle or "").lower())
    if not h.strip("."):
        return None
    return COMPETITORS / h / "profile" / "avatar.jpg"


def _save_avatar(im, path: Path) -> Path | None:
    """Write the picture as JPEG 0644 in one step (a part file, then a rename); any failure keeps the old one and returns None."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("." + path.name + ".part")
        im.convert("RGB").save(tmp, "JPEG", quality=90)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return path
    except Exception:  # noqa: BLE001  the picture never stops the read
        return None


def grid(prof: dict, out_dir: Path | None = None, avatar_to: Path | None = None) -> dict:
    """Draw the profile like the app shows it: header + the latest 12 posts 3 across (pinned first), 3:4 tiles. Saves png + json.
    avatar_to (fix1201 batchB 4e): also keep the profile picture there, from the same download."""
    from PIL import Image, ImageDraw, ImageOps
    out_dir = out_dir or GRIDS
    W, TW = 1080, 360
    TH = 480
    posts = sorted(prof.get("latest") or [], key=lambda p: (not p.get("pinned")))[:12]
    rows = max(1, (len(posts) + 2) // 3)
    head = 300
    im = Image.new("RGB", (W, head + rows * TH), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    av = _img(prof["avatar"]) if prof.get("avatar") else None
    saved = _save_avatar(av, avatar_to) if (av is not None and avatar_to) else None
    if av:
        av = ImageOps.fit(av, (180, 180))
        mask = Image.new("L", (180, 180), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 180, 180), fill=255)
        im.paste(av, (40, 40), mask)
    else:
        dr.ellipse((40, 40, 220, 220), fill=(220, 220, 220))
    try:
        from PIL import ImageFont
        f1 = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
        f2 = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        from PIL import ImageFont
        f1 = f2 = ImageFont.load_default()
    dr.text((250, 50), "@" + prof.get("handle", ""), fill=(0, 0, 0), font=f1)
    stats = " · ".join(x for x in (f"{prof['followers']:,} followers" if prof.get("followers") is not None else "",
                                   f"{prof['highlights']} highlights" if prof.get("highlights") else "") if x)
    dr.text((250, 100), (prof.get("full_name") or "")[:40], fill=(30, 30, 30), font=f2)
    dr.text((250, 140), stats, fill=(90, 90, 90), font=f2)
    y = 180
    for line in textwrap.wrap(prof.get("bio") or "", 60)[:3] + ([prof["external_url"][:60]] if prof.get("external_url") else []):
        dr.text((250, y), line, fill=(0, 55, 107) if line.startswith("http") else (20, 20, 20), font=f2)
        y += 30
    for i, p in enumerate(posts):
        x0, y0 = (i % 3) * TW, head + (i // 3) * TH
        t = _img(p["img"])
        if t:
            im.paste(ImageOps.fit(t, (TW - 4, TH - 4)), (x0 + 2, y0 + 2))
        else:
            dr.rectangle((x0 + 2, y0 + 2, x0 + TW - 2, y0 + TH - 2), fill=(235, 235, 235))
        if p.get("pinned"):
            dr.rectangle((x0 + TW - 70, y0 + 10, x0 + TW - 12, y0 + 46), fill=(0, 0, 0))
            dr.text((x0 + TW - 64, y0 + 12), "PIN", fill=(255, 255, 255), font=f2)
    out_dir.mkdir(parents=True, exist_ok=True)
    h = re.sub(r"[^a-z0-9._]", "", prof.get("handle", "x"))
    png = out_dir / f"{h}.png"
    im.save(png, optimize=True)
    meta = {"handle": h, "at": _iso(), "posts": [{k: p.get(k) for k in ("code", "type", "pinned", "views", "likes", "at")} for p in posts],
            "bio": prof.get("bio"), "followers": prof.get("followers"), "full_name": prof.get("full_name"),
            "external_url": prof.get("external_url"), "highlights": prof.get("highlights"), "png": str(png),
            "avatar": str(saved) if saved else None}
    _write(out_dir / f"{h}.json", meta)
    return meta


# ------------------------------------------------------------------ creator candidates (people add; nothing is added here)
def note_candidates(watched: set, profs: list[dict], now: datetime | None = None) -> dict:
    c = _read(CANDS, {}) or {}
    c.setdefault("cands", {})
    found = set()
    for p in profs:
        for r in p.get("related") or []:
            h = r["handle"]
            if h in watched or r.get("private"):
                continue
            found.add(h)
            row = c["cands"].setdefault(h, {"handle": h, "first_seen": _iso(now), "via": []})
            row["name"] = r.get("name") or row.get("name")
            if p["handle"] not in row["via"]:
                row["via"] = (row["via"] + [p["handle"]])[-10:]
            row["last_seen"] = _iso(now)
    for h in list(c["cands"]):
        if h in watched:
            c["cands"].pop(h)
    c["related_report"] = related_report(profs, len(found), now)
    _write(CANDS, c)
    return c


CAND_RESERVE = 300      # market-machine plan1 T5: candidate reads never eat into the last 300 results of the day (watched creators first; GUESS)
CAND_POSTS = 12
CAND_REREAD_DAYS = 30


def profile_candidates(max_n: int = 20, now: datetime | None = None, log=print) -> dict:
    """market-machine plan1 T5 (Vincent Nov 26 "Yes, plan and build"): the universe tier. A related-profile entry has no posts, so the
    candidates seen next to the most watched creators get ONE profile read (1 result each, about $0.002, inside the day's cap and
    above CAND_RESERVE), keeping up to 12 post thumbnails with views. The nightly fingerprint job scores them (cand_scores.json).
    Nothing is added to Sourcing (R-ADD-SOURCES: only Vincent / Elle add)."""
    now = now or _now()
    c = _read(CANDS, {}) or {}
    rows = list((c.get("cands") or {}).values())
    fresh = lambda r: r.get("profiled_at") and (now - datetime.fromisoformat(r["profiled_at"].replace("Z", "+00:00"))).days < CAND_REREAD_DAYS
    rows = sorted((r for r in rows if not fresh(r) and not r.get("private")), key=lambda r: (-len(r.get("via") or []), r["handle"]))
    n = min(int(max_n), len(rows), max(0, left_today() - CAND_RESERVE))
    if n <= 0:
        return {"profiled": 0}
    hs = [r["handle"] for r in rows[:n]]
    profs = [profile_row(x) for x in call(settings()["apify_profile_actor"], {"usernames": hs}, len(hs))]
    pmap = {p["handle"]: p for p in profs if p.get("handle")}
    c = _read(CANDS, {}) or {}
    for h in hs:
        row = (c.get("cands") or {}).get(h)
        if row is None:
            continue
        p = pmap.get(h) or {}
        row["profiled_at"] = _iso(now)
        row["private"] = bool(p.get("private"))
        row["profile"] = {"followers": p.get("followers"), "bio": p.get("bio"),
                          "posts": [{"img": x["img"], "views": x.get("views"), "type": x.get("type")} for x in (p.get("latest") or [])[:CAND_POSTS]]}
    _write(CANDS, c)
    log(f"apify: profiled {len(hs)} candidate(s)")
    return {"profiled": len(hs)}


def _blind_spots() -> set:
    """Plan 3: creators sitting in conquest cells marked attack (strong, open desire): look-alikes of them fill the blind spots."""
    cq = _read(STATE / "conquest.json", {}) or {}
    return {h for c in cq.get("cells") or [] if c.get("verdict") == "attack" for h in c.get("creators") or []}


def _cand_scores() -> dict:
    return ((_read(STATE / "fingerprints" / "cand_scores.json", {}) or {}).get("scores") or {})


AUTO_DEFAULT = {"per_week": 10, "min_closeness": 0.8}   # R-AUTO-ADD values when the rule carries none (GUESS)


def _auto_cfg() -> dict | None:
    try:
        import upstream_switches as US
        if not US.on("auto_add"):
            return None
        v = US.rule_value("R-AUTO-ADD") or {}
    except Exception:  # noqa: BLE001
        return None
    return {k: type(AUTO_DEFAULT[k])(v.get(k, AUTO_DEFAULT[k])) for k in AUTO_DEFAULT}


def auto_add(now: datetime | None = None, log=print) -> dict:
    """R-AUTO-ADD (Vincent Nov 26: "It should add on its own, if it can of course, it uses Apify after all"): related accounts of our
    watched creators whose look fingerprint is close to our market (cand_scores.json closeness >= min_closeness), public, at most
    per_week a week, are added to Sourcing as "Market machine". Never a creator a person removed (her row stays), never counted toward
    Vincent's 20 a week (creator_life.counts_as_intake), and production sources still need a person's pick."""
    now = now or _now()
    cfg = _auto_cfg()
    if not cfg:
        return {"added": [], "why": "R-AUTO-ADD not live"}
    import sourcing as SO
    c = _read(CANDS, {}) or {}
    wk = now.strftime("%G-W%V")
    room = cfg["per_week"] - sum(1 for x in (c.get("auto_added") or []) if x.get("week") == wk)
    if room <= 0:
        return {"added": [], "why": f"weekly cap {cfg['per_week']} reached"}
    sc = _cand_scores()
    cands = c.get("cands") or {}
    pick = sorted((h for h, s in sc.items() if float(s.get("closeness") or 0) >= cfg["min_closeness"]
                   and not (cands.get(h) or {}).get("private")), key=lambda h: (-float(sc[h]["closeness"]), h))
    added = []
    with SO._locked() as d:
        for h in pick:
            if room <= 0:
                break
            if h in d["handles"] or not SO.norm_handle(h):   # watched, or removed by a person (her row stays): never re-added
                continue
            d["handles"][h] = {"handle": h, "added_by": "Market machine", "added_at": _iso(now), "last_scrape": None, "error": None,
                               "status": "new", "reel_count": 0,
                               "auto": {"closeness": sc[h].get("closeness"), "like": sc[h].get("like"), "rule": "R-AUTO-ADD"}}
            added.append(h)
            room -= 1
    if added:
        c = _read(CANDS, {}) or {}
        c.setdefault("auto_added", [])
        c["auto_added"] = (c["auto_added"] + [{"handle": h, "week": wk, "at": _iso(now), "closeness": sc[h].get("closeness"),
                                                "like": sc[h].get("like")} for h in added])[-500:]
        _write(CANDS, c)
        log(f"apify: market machine added {len(added)} creator(s): " + ", ".join("@" + h for h in added))
    return {"added": added}


def machine_add_creator(handle: str, by: str, extra: dict, now: datetime | None = None) -> str:
    """ap1128 P: the machine's add path (the same row auto_add writes, under sourcing's own lock), for a bot add such as creator_feed.
    sourcing.add_handles takes people only (Vincent / Elle), so a bot add comes here. Never re-adds a creator who has a row (watched, or
    removed by a person). Logged in sourcing's add log (who = by). 'added' | 'already' | 'removed before'."""
    import sourcing as SO
    now = now or _now()
    h = SO.norm_handle(handle)
    if not h:
        raise ValueError(f"not a creator handle: {handle!r}")
    with SO._locked() as d:
        row = d["handles"].get(h)
        if row is not None:
            return "removed before" if row.get("removed_at") else "already"
        d["handles"][h] = {"handle": h, "added_by": by, "added_at": _iso(now), "last_scrape": None, "error": None, "status": "new",
                           "reel_count": 0, "auto": dict(extra or {})}
    try:
        SO._log_adds([h], by, {"added": ["@" + h]}, "sourcing (machine add)")
    except Exception:  # noqa: BLE001  the add stands; the log line is best effort
        pass
    return "added"


def machine_remove_creator(handle: str, by: str, why: str, now: datetime | None = None) -> str:
    """ap1128 P: undo a machine add: the soft remove sourcing.remove_handle does (her row stays, so nothing re-adds her), only for a row
    that `by` itself added. 'removed' | 'not found' | 'not added by <by>' | 'already removed'."""
    import sourcing as SO
    now = now or _now()
    h = SO.norm_handle(handle)
    with SO._locked() as d:
        row = d["handles"].get(h)
        if row is None:
            return "not found"
        if row.get("added_by") != by:
            return f"not added by {by}"
        if row.get("removed_at"):
            return "already removed"
        row.update(removed_at=_iso(now), removed_by=by, removed_why=str(why or "")[:300])
    try:
        SO._log_adds([h], by, {"removed_list": ["@" + h]}, "sourcing (machine remove)")
    except Exception:  # noqa: BLE001
        pass
    return "removed"


def weekly_decision(now: datetime | None = None, top: int = 10) -> dict | None:
    """Once a week, the best candidates (seen next to the most watched creators) as ONE Decision for Vincent (creators = his list)."""
    import problems as PB
    now = now or _now()
    c = _read(CANDS, {}) or {}
    if c.get("asked_at") and now - datetime.fromisoformat(c["asked_at"].replace("Z", "+00:00")) < timedelta(days=7):
        return None
    sc = _cand_scores()   # market-machine plan1 T5: closest look to our market first (fingerprints), then most related links
    blind = _blind_spots()   # Plan 3: a candidate who looks like a creator in an open, strong cell (conquest "attack") goes first
    rows = sorted((c.get("cands") or {}).values(),
                  key=lambda r: (r["handle"] not in sc, (sc.get(r["handle"]) or {}).get("like") not in blind,
                                 -float((sc.get(r["handle"]) or {}).get("closeness") or 0), -len(r.get("via") or []), r["handle"]))
    rows = [r for r in rows if (len(r.get("via") or []) >= 2 or r["handle"] in sc) and not r.get("private")][:top]
    if len(rows) < 3:
        return None
    lst = "\n".join(f"- @{r['handle']}" + (f" ({r['name']})" if r.get("name") else "")
                    + (f": looks like @{sc[r['handle']]['like']}" if (sc.get(r["handle"]) or {}).get("like") else "")
                    + f"; next to {len(r['via'])} of our creators "
                    f"({', '.join('@' + v for v in r['via'][:3])})" for r in rows)
    wk = now.strftime("%G-W%V")
    due = (now + timedelta(days=5)).astimezone(timezone(timedelta(hours=7)))
    r = PB.log(title=f"New creators to watch ({wk}): add the ones you want", owner="ceo", raised_by="Sourcing (Apify)", kind="other",
               details=("Type: creators\nBottleneck: S2 Market intel - Stage A waits for new clusters, and new clusters come only from new "
                        "creators.\nWhat happened: Apify's profile reads list related accounts for our watched creators. These show up "
                        f"next to 2+ of them:\n{lst}\nAdd the ones that fit on Sourcing > Creators (they scrape at once); skip the rest.\n"
                        f"Moves: new clusters open for Stage A 0 -> 1-2 within two weeks\n"
                        f"Default if no answer by {due:%a %b %-d} 09:00 ICT: nothing is added."),
               asks_for=["Add the ones that fit on Sourcing", "Skip this week's list"],
               recommendation="Add 5 of them (Elle can add the rest).", key=f"apify-cands-{wk}")
    c["asked_at"] = _iso(now)
    _write(CANDS, c)
    return r


# ------------------------------------------------------------------ the run (called by core/sourcing.tick)
def tick(log=print, now: datetime | None = None, dry: bool = False, only_handle: str | None = None,
         handles: list | None = None) -> dict:
    """The due creators (or only_handle, or fix1201: the given handles of a market round / a by-hand read): Reels + profiles."""
    import sourcing as SO
    now = now or _now()
    s = settings()
    out = {"via": "apify", "ran": []}
    with SO._locked() as d:
        due = ([SO.norm_handle(h) for h in handles] if handles is not None else [SO.norm_handle(only_handle)] if only_handle
               else SO.due_handles(d, now))
        watched = {h for h, r in d["handles"].items() if not r.get("removed_at")}
    due = [h for h in due if h in watched]
    per = int(s["apify_results_per_creator"])
    n = min(len(due), int(s["apify_max_creators_per_run"]), max(0, (left_today() - len(due)) // max(per, 1)))
    hs = due[:n]
    if not hs:
        out["idle" if not due else "capped"] = True
        return out
    if dry:
        out["would_scrape"] = hs
        return out
    log(f"apify: reels + profiles for {len(hs)} creator(s)")
    reels = call(s["apify_reel_actor"], {"username": hs, "resultsLimit": per}, per * len(hs))
    by = {h: {} for h in hs}
    errs = {}   # SOURCING_ENG Nov 30: Apify's own reason per creator it could not read (was dropped)
    for x in reels:
        e = item_error(x)
        if e:
            if e[0] in by:
                errs[e[0]] = e[1]
            continue
        r = reel_row(x)
        if r and r["creator"] in by:
            by[r["creator"]][r["code"]] = r
    try:
        profs = [profile_row(x) for x in call(s["apify_profile_actor"], {"usernames": hs}, len(hs))]
    except Exception as exc:  # noqa: BLE001  the Reels still count; profiles are tried with the next due run
        log(f"apify profiles failed: {type(exc).__name__}")
        profs = []
    pmap = {p["handle"]: p for p in profs if p.get("handle")}
    for h in hs:
        found, p = by.get(h) or {}, pmap.get(h) or {}
        with SO._locked() as d:
            res = SO.merge(d, h, found, p.get("followers"), _now()) if found else {}
            row = d["handles"].setdefault(h, {"handle": h})
            row.update({k: p[k] for k in ("bio", "external_url", "full_name", "highlights") if p.get(k) not in (None, "")})
            if p.get("latest"):   # upbank-1125 Task 4.1: same profile_side as the burner (keeps burner highlight titles if it had them)
                ps = profile_side(p)
                old = row.get("profile_side") or {}
                if old.get("highlights") and not ps["highlights"]:
                    ps["highlights"] = old["highlights"]
                row["profile_side"] = ps
            if p.get("followers") is not None:
                ser = row.get("followers_series") or []
                if not ser or now.timestamp() - datetime.fromisoformat(ser[-1]["at"].replace("Z", "+00:00")).timestamp() >= 6.5 * 86400:
                    row["followers_series"] = (ser + [{"at": _iso(), "followers": p["followers"]}])[-20:]
            st = "ok" if found else ("error" if p.get("private") else "empty")
            cause = None if found else empty_cause(errs.get(h), bool(p.get("private")))
            if cause:   # SOURCING_ENG Nov 30: the cause per creator, how many reads in a row, when it next tries
                runs = int(row.get("empty_runs") or 0) + 1 if row.get("empty_cause") == cause[0] else 1
                if row.get("empty_cause") != cause[0]:
                    row["empty_since"] = _iso(now)
                row.update(empty_cause=cause[0], empty_runs=runs)
                if cause[0] == "not_found":   # counts toward the existing drop (creator_life.DROP_NOT_FOUND in a row)
                    row["not_found_runs"] = int(row.get("not_found_runs") or 0) + 1
                    row.setdefault("not_found_since", _iso(now))
                else:
                    row.pop("not_found_runs", None)
                    row.pop("not_found_since", None)
            else:
                for k in ("empty_cause", "empty_runs", "empty_since", "not_found_runs", "not_found_since"):
                    row.pop(k, None)
            row.update(last_try_at=_iso(now), status=st, via="apify", error=None if found else cause[1],
                       last_result={**res, "reels": len(found), "followers": p.get("followers")})
            if cause:
                row["error"] += ("" if cause[0] == "not_found" else f" (tried again in {SO.retry_after_h(row):g} h)")
            try:   # the stored life follows the read, as on the burner path
                row["life"] = SO.life_of(h, row, d, now)
            except Exception:  # noqa: BLE001
                pass
            if found or p.get("private"):
                row["last_scrape"] = _iso()
        g = None
        if p:
            try:
                # fix1201 batchB 4e: a market round or a by-hand read (Refresh now) keeps her picture; a scheduled read does not
                g = grid(p, avatar_to=avatar_path(h) if _ALLOW is not None else None)
                with SO._locked() as d:
                    d["handles"].setdefault(h, {"handle": h})["grid"] = {"png": f"profile_grids/{Path(g['png']).name}", "at": g["at"]}
            except Exception as exc:  # noqa: BLE001
                log(f"grid @{h} failed: {type(exc).__name__}")
        out["ran"].append({"handle": h, "status": st, "reels": len(found), "grid": bool(g), "avatar": bool(g and g.get("avatar")), **res})
    rep = note_candidates(watched, profs, now).get("related_report") or {}
    out["related"] = {k: rep.get(k) for k in ("status", "profiles_read", "with_field", "found", "why")}
    if rep.get("status") != "ok":
        log(f"apify related accounts: {rep.get('why')}")
    if scrape_on():   # fix1201: while competitor scraping is off, a round / by-hand read buys and adds nothing beyond its creators
        try:   # market-machine plan1 T5: read the top candidates' profiles for the fingerprint closeness ranking
            out["cand_profiled"] = profile_candidates(now=now, log=log).get("profiled")
        except Exception as exc:  # noqa: BLE001
            out["cand_error"] = f"{type(exc).__name__}"
        try:   # R-AUTO-ADD: the machine adds close-looking related creators by itself (only while the rule is live)
            out["auto_added"] = auto_add(now=now, log=log).get("added")
        except Exception as exc:  # noqa: BLE001
            out["auto_error"] = f"{type(exc).__name__}"
        try:
            out["decision"] = bool(weekly_decision(now))
        except Exception as exc:  # noqa: BLE001
            out["decision_error"] = f"{type(exc).__name__}"
    with SO._locked() as d:
        d["scraper"].update(last_run_at=_iso(), last_run=f"{len(out['ran'])} creator(s) via Apify")
    return out


# ------------------------------------------------------------------ fix1201: ONE bounded "map the market" round, on demand
ROUND_KEEP = 200   # rounds kept in the log (apify_usage.json "rounds", next to the day ledger the caps count)


def month_spent(u: dict | None = None) -> float:
    """Every Apify dollar on the day ledger this calendar month (UTC days, as the ledger): rounds, by-hand reads, anything else."""
    u = u or usage()
    m = _now().strftime("%Y-%m")
    return round(sum(float((v or {}).get("usd") or 0) for k, v in (u.get("days") or {}).items() if str(k).startswith(m)), 4)


def month_cap() -> float:
    """fix1201: the month's Apify total a market round may bring spending up to (market_round_month_usd, TARGET $20)."""
    return float(settings()["market_round_month_usd"])


def round_plan(now: datetime | None = None, targets: list | None = None) -> tuple:
    """The creators a market round reads, best first, and the ones it skips with why.
    targets = the creators a trigger or a person names, read in the order given. None = the creators behind our verticals and the open
    piles (a labelled Reel that verticals.assign puts in a vertical or an open pile), most Reels in the map first, then the longest
    unread. Never: a creator not watched (removed, a suggestion), dropped, empty on its last reads (EMPTY_BACKOFF_AFTER in a row) or
    read in the last ROUND_FRESH_DAYS. -> ([(handle, labelled Reels in the map)], {handle: why skipped})"""
    import sourcing as SO
    now = now or _now()
    d = SO.load()
    weight: dict = {}
    if targets is None:
        import verticals as V
        labels, vlist = V.labels() or {}, V.verticals()
        for code, lab in labels.items():
            r = d["reels"].get(code)
            if not r or not isinstance(lab, dict) or lab.get("error") or not lab.get("format"):
                continue
            if V.assign(lab, code, vlist) != "unsorted":
                weight[r.get("creator")] = weight.get(r.get("creator"), 0) + 1
        order = list(weight)
    else:
        order = []
        for h in targets:
            h = SO.norm_handle(h)
            if h and h not in order:
                order.append(h)
    cut = now.timestamp() - ROUND_FRESH_DAYS * 86400
    rows, skipped = [], {}
    for h in order:
        row = d["handles"].get(h)
        why = ("not watched" if not row or row.get("removed_at") or row.get("status") == "suggested" else
               "dropped" if (row.get("life") or {}).get("state") == "dropped" else
               "empty on its last reads" if int(row.get("empty_runs") or 0) >= SO.EMPTY_BACKOFF_AFTER else
               f"read in the last {ROUND_FRESH_DAYS} days" if SO._ts(row.get("last_scrape")) > cut else None)
        if why:
            skipped[h] = why
            continue
        rows.append((h, weight.get(h, 0), SO._ts(row.get("last_scrape"))))
    if targets is None:
        rows.sort(key=lambda x: (-x[1], x[2], x[0]))
    return [(h, k) for h, k, _ in rows], skipped


def _round_est(n: int, per: int, chunk: int) -> float:
    """What reading n creators costs at the list prices: per chunk one Reels run (per Reels each) + one profile run."""
    s, tot, left = settings(), 0.0, int(n)
    while left > 0:
        k = min(chunk, left)
        tot += estimate_usd(s["apify_reel_actor"], per * k) + estimate_usd(s["apify_profile_actor"], k)
        left -= k
    return round(tot, 6)


def market_round(reason: str, by: str, targets: list | None = None, max_usd: float | None = None, dry: bool = False,
                 now: datetime | None = None, log=print) -> dict:
    """fix1201 (owner Dec 1 2026): ONE bounded "map the market" round. A person or a trigger starts it with a reason (and, for a
    trigger, a target list of creators); until a button or the triggers exist: `python -m core.apify_intake round --reason TEXT --by
    NAME [--targets a,b] [--dry] [--max-usd X]`. It reads round_plan's creators with the same Reel + profile reads as the scheduled
    scrape (tick), as many as fit the smallest of: the round's fixed cap (market_round_max_usd, TARGET $1.50; a caller may lower it,
    never raise it), the day's Apify dollars left and the month's (market_round_month_usd, TARGET $20, counted on the day ledger). It
    runs while the off switch is off and leaves it off. One at a time (the Sourcing run lock). Every round that starts is logged with
    its reason and cost (apify_usage.json "rounds"; the last one is the status line's). Returns what it did and what it cost.
    dry = the plan and its estimate only: nothing is bought or written."""
    import fcntl
    import sourcing as SO
    reason, by = str(reason or "").strip(), str(by or "").strip()
    if not reason or not by:
        raise ValueError("a market round needs a reason and who starts it (by)")
    now = now or _now()
    s = settings()
    per, chunk = int(s["apify_results_per_creator"]), max(1, int(s["apify_max_creators_per_run"]))
    fixed = float(s["market_round_max_usd"])
    u = usage()
    caps = {"the round's cap": min(fixed, float(max_usd) if max_usd is not None else fixed),
            "the day's Apify dollars left": usd_left_today(u),
            "the month's Apify dollars left": max(0.0, month_cap() - month_spent(u))}
    tight = min(caps, key=caps.get)
    cap = round(max(0.0, caps[tight]), 4)
    plan, skipped = round_plan(now, targets)
    k = 0
    while k < len(plan) and _round_est(k + 1, per, chunk) <= cap + 1e-9:
        k += 1
    pick = [h for h, _ in plan[:k]]
    base = {"reason": reason, "by": by, "cap_usd": cap, "cap_from": tight, "month_spent_usd": month_spent(u),
            "month_cap_usd": month_cap(), "would_read": pick, "est_usd": _round_est(k, per, chunk), "left_out": len(plan) - k,
            "eligible": len(plan), "skipped": skipped}
    if dry:
        return {"ran": False, "dry": True, **base}
    st = state()
    if not st["on"]:
        return {"ran": False, "why": f"Apify cannot run: {st['why']}", **base}
    if not pick:
        why = (f"nothing to read ({len(skipped)} skipped: read lately, empty, or not watched)" if not plan else
               f"{tight} (${cap:.2f}) does not cover one creator (${_round_est(1, per, chunk):.2f})")
        return {"ran": False, "why": why, **base}
    SO.STATE.mkdir(parents=True, exist_ok=True)
    fh = open(SO.RUN_LOCK, "a+")
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"ran": False, "why": "a Sourcing run is going: try again in a few minutes", **base}
        ran, stopped = [], None
        with allowed("market round: " + reason) as acc:
            for i in range(0, len(pick), chunk):
                part = pick[i:i + chunk]
                if acc["usd"] + _round_est(len(part), per, chunk) > cap + 1e-9:
                    stopped = "the round's dollar cap is reached"
                    break
                try:
                    r = tick(log=log, now=now, handles=part)
                except Exception as exc:  # noqa: BLE001  a failed read stops the round; what it spent is kept and shown
                    stopped = f"{type(exc).__name__}: {str(exc)[:160]}"
                    break
                ran += r.get("ran") or []
                if r.get("capped"):
                    stopped = "the day's Apify cap is reached"
                    break
        u = usage()
        rec = {"at": _iso(now), "reason": reason[:200], "by": by[:80],
               "targets": [SO.norm_handle(h) for h in targets][:100] if targets is not None else None,
               "asked": len(pick), "creators": len(ran), "read_ok": sum(1 for x in ran if x.get("status") == "ok"),
               "reels": sum(int(x.get("reels") or 0) for x in ran), "new_reels": sum(int(x.get("new") or 0) for x in ran),
               "usd": round(acc["usd"], 4), "exact": acc["exact"], "calls": acc["calls"], "cap_usd": cap, "cap_from": tight,
               "month_spent_usd": month_spent(u), "skipped": len(skipped), "left_out": len(plan) - len(pick), "stopped": stopped,
               "read": [x.get("handle") for x in ran]}
        u["rounds"] = ((u.get("rounds") or []) + [rec])[-ROUND_KEEP:]
        _write(USAGE, u)
        log(f"market round ({reason}) by {by}: {rec['creators']} creator(s), {rec['reels']} Reels, ${rec['usd']:.2f}"
            + (f" (stopped: {stopped})" if stopped else ""))
        return {"ran": True, **rec, "skipped_why": skipped}
    finally:
        try:
            fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "tick", "check", "reconcile", "round"])
    ap.add_argument("handle", nargs="?")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--reason", default="", help="round: why it runs (logged)")
    ap.add_argument("--by", default="", help="round: who starts it")
    ap.add_argument("--targets", default=None, help="round: comma-separated creators (default: the verticals + open piles)")
    ap.add_argument("--max-usd", type=float, default=None, help="round: a lower cap than market_round_max_usd")
    a = ap.parse_args()
    if a.cmd == "status":
        u = usage()
        print(json.dumps({**state(), "left_today": left_today(u), "usd_cap_day": round(usd_cap_day(), 4),
                          "usd_left_today": round(usd_left_today(u), 4), "today": u["days"].get(_now().date().isoformat()), "settings": settings(),
                          "related_accounts": (_read(CANDS, {}) or {}).get("related_report") or "not run since ap1128",
                          "competitor_scraping": "on" if scrape_on() else "off",
                          "last_round": (u.get("rounds") or [None])[-1], "month_spent_usd": month_spent(u),
                          "month_cap_usd": month_cap()}, indent=1))
    elif a.cmd == "reconcile":
        print(json.dumps(reconcile(), indent=1))
    elif a.cmd == "tick":
        print(json.dumps(tick(dry=a.dry), indent=1, default=str))
    elif a.cmd == "round":
        tg = [x for x in (a.targets or "").split(",") if x.strip()] if a.targets is not None else None
        print(json.dumps(market_round(reason=a.reason, by=a.by, targets=tg, max_usd=a.max_usd, dry=a.dry), indent=1, default=str))
    else:
        with allowed("by hand: check"):   # fix1201: a person at the command line asked for this one creator
            print(json.dumps(tick(only_handle=a.handle), indent=1, default=str))


if __name__ == "__main__":
    main()
