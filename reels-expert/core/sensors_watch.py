"""Sensors + outside services + diminishing returns + funnel watch (fork B of the antifragile build, 2026-11-06).

Vincent's words: "5. Yes" (Pixel fallback), "6. Ok" (diminishing returns + funnel watch), "7. We watch account status in IG THROUGH
PIXEL and so are fb and shit" (account status / bans for IG and FB stay the Pixel's job: no separate ban detector here).

Every 15 min (reels-sensors-watch.timer), cheap reads only:
  pixel     no Pixel phone read for 6 h -> ONE Rosie item per silence for Elle: Account Status screenshots (IG + FB accounts) and the
            audience (Top countries) + Profile activity screenshots of the exact Reels whose reads are due; the affected Tests are
            listed as "reads pending (Pixel)" in state/reads_pending.json until the Pixel reads again. Zernio's own profileViews are
            used for the profile-visit step when they carry a number (source labelled); today they are 0 on every read.
  services  Zernio, Stacked read helper, Higgsfield, WaveSpeed, HoleAI chat stats, the HoleBot wake bridge / relay and the bots'
            hole.fm sign-in: each a cheap live check, a named fallback and who acts (register: state/outside_services.json).
            Down 30+ min -> the Coder is woken (one item per outage).
  returns   per cluster per ICT week: Reels posted, views (Zernio), traced NET (Stacked per-link ledger, each fan's NET by week
            split by the fan's cluster shares). Marginal NET of the extra Reels vs the week before; when an extra Reel returns less
            than its measured job cost for 2 weeks running, the cluster goes on state/scale_holds.json and the COS gets one card.
  funnel    the first fan who joined through an Instagram account's bridge-card Stacked link and paid -> Growth is woken and the
            COS gets the exact path (account, cluster, Reels in the 72 h before the join, bridge activity, join, first purchase).
            Bio and Story stickers carry only the bridge link; the Stacked link lives on the bridge card.
Writes state/sensors_watch.json (read by the System Tracker boxes outside_services, pixel_fallback, diminishing_returns,
instagram_buyers). Run: python -m core.sensors_watch [--dry]
lights2-1201 (audit Dec 1: "ok, Reel reads 0.3 h old" while every Zernio run returned "Account paused: payment required"):
  - Zernio is judged on the newest read time IN the data (latest_at) and the read run's own result (state/zernio_reads_run.json,
    written by core/zernio_reads_ingest), never on the file time (every run rewrites the file, also when it reads nothing).
  - Gemini (Reel descriptions), its OpenRouter fallback and Apify (competitor scraping) are on the list. A service switched off on
    purpose reads "off" ("off by owner"), never "up" and never "down". A service paused for payment carries payment=True: it is
    down, and it wakes nobody (paying is the owner's act, not the Coder's); the doctor clears its paid-service cause only on a good
    read here.
  - reads_due(): the ONE reads-due list (Reels of live Tests past their 48 h read window, up to 14 days, with what is missing),
    stored as pixel.due_reels with pixel.due_at; the System Tracker's read lights use this list, not a second one.
lights3-1202 (finish list Dec 2, C-LH01 + C-LH02):
  - WaveSpeed reads its balance (core/provider_health.wavespeed: the funds check core/grok_recovery fills through the existing
    client core/cost.balance; nothing is called or keyed here). Under its floor = "warn" with payment=True: the 1080p upscale
    stops and finals post at their own size; topping up is the owner's act, so nobody is woken. A stale or missing reading is
    "unknown", never "ok" (it showed "ok" with $0.04 left).
  - While the owner's Gemini pause is on (state/.gemini_paused, the switch clients/gemini_route.paused reads) Gemini and its
    OpenRouter fallback read "off" ("paused by the owner"), payment False: the 402 answers then are the pause, not credit out.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
OUT = STATE / "sensors_watch.json"
REGISTER = STATE / "outside_services.json"
PENDING = STATE / "reads_pending.json"
HOLDS = STATE / "scale_holds.json"
REQUEST_MD = STATE / "pixel_fallback_request.md"
ONEOFF = STATE / "wake_oneoff.json"
HEALTH = Path("/var/lib/holefm-health/status.json")
ICT = ZoneInfo("Asia/Bangkok")
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "5. Yes", "6. Ok", "7. We watch account status in IG THROUGH PIXEL and so are fb"'
PIXEL_SILENT_H = 6
DOWN_WAKE_MIN = 30
ZRUN = STATE / "zernio_reads_run.json"      # lights2-1201: the Zernio read run's own result (core/zernio_reads_ingest)
READ_AGE_H = 48                             # a Test Reel's read window opens 48 h after it posts (reel_schedule.READ_AGE_HOURS)
READ_KEEP_D = 14                            # Reels older than this leave the reads-due list (as before)
GEMINI_WINDOW_H = 48                        # GUESS: no Reel description in 48 h = Gemini not read (unknown), never "up"
PAYMENT = re.compile(r"\b402\b|payment required|account paused|prepayment credits are depleted|insufficient (?:credit|balance)|"
                     r"out of credit|requires at least \$[\d.]+ in balance", re.I)
OUTAGE = re.compile(r"\b(?:429|5\d\d)\b|currently unavailable|overloaded|quota", re.I)
PAUSE_REFUSAL = re.compile(r"paused by the owner", re.I)   # lights3-1202: clients/gemini_route's own refusal during the pause

SERVICES = [
    {"id": "zernio", "name": "Zernio (posting + Reel reads)", "affects": "autopost queue, Reel views / reach reads",
     "fallback": "posts stay queued and retry; Reel reads wait (no verdict on missing numbers)", "acts": "Coder"},
    {"id": "stacked", "name": "Stacked read helper (money)", "affects": "NET, traced money, subscribers and first buyers",
     "fallback": "the last good ledger is used and labelled stale", "acts": "Coder"},
    {"id": "higgsfield", "name": "Higgsfield (first frames + Reel video)", "affects": "Reel production",
     "fallback": "Reels wait (no other video tool for Reels); Story / carousel images use WaveSpeed", "acts": "Producer, then Coder"},
    {"id": "wavespeed", "name": "WaveSpeed (1080p upscale, image fallback)", "affects": "upscales, Story / carousel image fallback",
     "fallback": "finals post at their own size; Story images wait for Higgsfield", "acts": "Image Producer, then Coder"},
    {"id": "holeai", "name": "HoleAI chat stats", "affects": "whales, chat revenue, link series",
     "fallback": "NET comes from the Stacked ledger; the whales list waits", "acts": "Coder"},
    {"id": "relay", "name": "HoleBot wake bridge + relay", "affects": "every bot wake, PC Claude <-> Chief of Staff",
     "fallback": "bots run their own routines; wake items stay queued until it is back", "acts": "Coder"},
    {"id": "oauth", "name": "Bots' hole.fm sign-in", "affects": "the bots' hole.fm tools",
     "fallback": "v251 recovery on the next refresh; else Vincent signs in once in the HoleBot app", "acts": "Coder, then Vincent"},
    # lights2-1201: three more outside services
    {"id": "gemini", "name": "Gemini (Reel descriptions)", "affects": "Reel descriptions, so new source Reels are not sorted",
     "fallback": "the OpenRouter fallback when it is on; else the Reels wait and are read again later", "acts": "Vincent (credit), then Coder"},
    {"id": "gemini_fallback", "name": "OpenRouter fallback for Gemini", "affects": "Reel descriptions while Google refuses",
     "fallback": "none: Google's own answer stands", "acts": "Vincent (switch and credit)"},
    {"id": "apify", "name": "Apify (competitor scraping)", "affects": "new source Reels and creator profiles",
     "fallback": "a market round by hand; the burner reads a creator a person asks for", "acts": "Vincent (switch), then Coder"},
]


# ---------------------------------------------------------------------------------------------------------------- helpers
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        if isinstance(obj, str):
            fh.write(obj)
        else:
            json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _age_h(p: Path, now: datetime) -> float | None:
    try:
        return (now.timestamp() - p.stat().st_mtime) / 3600
    except OSError:
        return None


def _ict(t: datetime | None) -> str:
    return t.astimezone(ICT).strftime("%a %b %-d %H:%M ICT") if t else "never"


def oneoff(key: str, bot: str, ref: str, account: str, note: str, dry: bool) -> bool:
    """Add one tracked one-off wake item (core/wake_events.det_oneoff) unless the key exists. Locked read-modify-write."""
    if dry:
        return False
    lock = open(STATE / ".wake_oneoff.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = _load(ONEOFF, {}) or {}
        tasks = d.setdefault("tasks", [])
        if any(t.get("key") == key for t in tasks if isinstance(t, dict)):
            return False
        tasks.append({"key": key, "bot": bot, "ref": ref[:120], "account": account[:80], "note": note[:200],
                      "due": _now().astimezone(ICT).date().isoformat(), "created_at": _iso(_now()), "by": "sensors_watch"})
        _save(ONEOFF, d)
        return True
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def card(owner: str, title: str, body: str, key: str, dry: bool):
    if dry:
        return None
    import auto_verdict as AV
    import work_planning as WP
    for attempt in range(6):
        try:
            r = AV._card("custom", owner, title, body, "", key, True, links_ok=False)
            return (r or {}).get("id")
        except WP.WorkPlanningError:
            time.sleep(10 * (attempt + 1))
    return None


def _profiles() -> dict:
    return {p["id"]: p for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or [] if isinstance(p, dict) and p.get("id")}


def _campaigns() -> list:
    return [c for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or [] if isinstance(c, dict) and c.get("id")]


def _posts() -> list:
    rp = _load(STATE / "reel_posts.json", {}) or {}
    rows = rp.get("posts") if isinstance(rp.get("posts"), list) else list(rp.values())
    return [p for p in rows if isinstance(p, dict)]


def _reads_by_url() -> dict:
    out = {}
    for acct, rows in (_load(STATE / "zernio_reel_reads.json", {}) or {}).items():
        for pid, r in (rows or {}).items():
            if isinstance(r, dict) and r.get("url"):
                out[r["url"]] = {**r, "_account": acct}
    return out


def _views(r: dict | None):
    if not r:
        return None
    v = (r.get("latest") or {}).get("views")
    if v is None:
        vals = [x.get("views") for x in (r.get("reads") or {}).values() if isinstance(x, dict) and x.get("views") is not None]
        v = max(vals) if vals else None
    return float(v) if v is not None else None


def _open_tests(camps: list, profiles: dict) -> list:
    gone = {k for k, p in profiles.items() if p.get("archived") or p.get("discarded")}
    out = []
    for c in camps:
        dec = ((c.get("qualification_read") or {}).get("decision") or {}).get("value")
        pids = [p for p in (c.get("profile_ids") or [c.get("profile_id")]) if p]
        if dec or c.get("end") or (pids and all(p in gone for p in pids)):
            continue
        out.append(c)
    return out


def _cluster_id(c: dict) -> str | None:
    sc = c.get("strategy_cluster")
    cid = sc.get("id") if isinstance(sc, dict) else sc
    return str(cid) if cid else None


# ---------------------------------------------------------------------------------------------------------------- 1. Pixel
def reads_due(now: datetime, posts: list, by_url: dict, tests: list, profiles: dict, insights: dict | None) -> list:
    """lights2-1201: the ONE reads-due list. Every published Reel of a live Test whose read window is open (48 h to 14 days after
    it posted), with what is still missing for its Test to be decided: "views at 48 h" (no frozen 48 h Zernio read), "US share"
    (the Test has no US-share number), "profile visits" (no phone read for the Test and no Zernio profile views on the Reel).
    Pure. The Pixel fallback request below and the System Tracker's read lights all use this list."""
    tid_set = {c["id"] for c in tests}
    ins = ((insights or {}).get("tests") or {}) if isinstance(insights, dict) else {}
    due = []
    for p in posts:
        if p.get("status") != "published" or p.get("test_id") not in tid_set:
            continue
        pub = _ts(p.get("published_at"))
        if not pub or not (timedelta(hours=READ_AGE_H) <= now - pub <= timedelta(days=READ_KEEP_D)):
            continue
        r = by_url.get(p.get("post_url"))
        pv = None
        for rd in ((r or {}).get("reads") or {}).values():
            if isinstance(rd, dict) and isinstance(rd.get("profileViews"), (int, float)) and rd["profileViews"] > 0:
                pv = max(pv or 0, rd["profileViews"])
        acct = profiles.get(p.get("profile_id")) or {}
        it = ins.get(p["test_id"]) if isinstance(ins.get(p["test_id"]), dict) else {}
        r48 = ((r or {}).get("reads") or {}).get(str(READ_AGE_H))
        missing = []
        if not (isinstance(r48, dict) and r48.get("views") is not None):
            missing.append("views at 48 h")
        if it.get("us_pct_est") is None:
            missing.append("US share")
        if not pv and it.get("profile_visits_phone") is None:
            missing.append("profile visits")
        due.append({"test_id": p["test_id"], "url": p.get("post_url"), "account": acct.get("ig_handle") or acct.get("label") or p.get("profile_id"),
                    "published": _iso(pub), "views": _views(r), "profile_visits_zernio": pv,
                    "age_h": round((now - pub).total_seconds() / 3600, 1), "missing": missing})
    return due


def pixel(now: datetime, prev: dict, dry: bool) -> dict:
    ing = _load(STATE / "pixel_reader_ingest.json", {}) or {}
    reads = [r for r in (_ts(u.get("last_read")) for u in ing.get("users") or []) if r]
    newest = max(reads) if reads else None
    gap_h = round((now - newest).total_seconds() / 3600, 1) if newest else None
    silent = gap_h is None or gap_h >= PIXEL_SILENT_H
    profiles, camps, posts, by_url = _profiles(), _campaigns(), _posts(), _reads_by_url()
    tests = _open_tests(camps, profiles)
    due = reads_due(now, posts, by_url, tests, profiles, _load(STATE / "insights_reader.json", None))
    zern_pv = [d for d in due if d["profile_visits_zernio"]]
    all_reads = [rd for r in by_url.values() for rd in (r.get("reads") or {}).values() if isinstance(rd, dict)]
    pv_note = (f"Zernio carries profile visits on {len(zern_pv)} due Reel(s): used for the profile-visit step (source: Zernio read)"
               if zern_pv else f"Zernio's profileViews are 0 on all {sum(1 for rd in all_reads if 'profileViews' in rd)} reads, so profile "
                               "visits still need the Pixel or Elle's screenshots")
    status_accts = sorted({(p.get("ig_handle") or p.get("label") or k) + (" (FB)" if p.get("platform") == "facebook" else "")
                           for k, p in profiles.items() if not (p.get("archived") or p.get("discarded"))
                           and (p.get("platform") == "facebook" or any(c.get("profile_id") == k for c in tests))})
    pending = {}
    if silent:
        for d in due:
            pending.setdefault(d["test_id"], {"since": _iso(newest) if newest else None, "reels": [],
                                              "why": f"no Pixel read for {gap_h if gap_h is not None else 'ever'} h: US share and profile "
                                                     "visits wait for the Pixel or Elle's screenshots (no blind read)"})
            pending[d["test_id"]]["reels"].append(d["url"])
    _save(PENDING, {"at": _iso(now), "rule": "a Test's US-share / profile-visit read waits while the Pixel is silent 6 h+ (sensors_watch)",
                    "tests": pending}) if not dry else None
    gap_key = (newest.strftime("%Y%m%dT%H") if newest else "never")
    asked = (prev.get("pixel") or {}).get("asked") or {}
    made = None
    if silent and gap_key not in asked:
        lines = [f"# Pixel fallback request ({_ict(now)})", "",
                 f"The Pixel has sent no phone read since {_ict(newest)} ({gap_h} h). Until it is back, Elle sends screenshots so nothing "
                 "is read blind (Vincent: account status for IG and FB comes from the Pixel; this is its backup).", "",
                 "## 1. Account Status (Instagram: Settings > Account Status; Facebook: Professional dashboard / Page quality)"]
        lines += [f"- {a}" for a in status_accts] or ["- (no live accounts)"]
        lines += ["", "## 2. Reels whose reads are due: Insights > Audience (Top countries) and Profile activity"]
        lines += [f"- {d['account']} · {d['test_id']} · {d['url']} (posted {_ict(_ts(d['published']))})" for d in due] or ["- none due right now"]
        lines += ["", "## 3. Story link taps for yesterday's Stories (Insights > the Story > Link sticker taps), per account",
                  "- only Stories posted from the phone carry the sticker (the account's bridge link); Zernio-posted Stories have no "
                  "sticker and count as 0 taps by design", "- Elle / Rosie record them on the dashboard Stories card (link taps)"]
        lines += ["", f"Profile visits: {pv_note}.", "",
                  "Rosie: post the screenshots to the Analyst (hole.fm reads) and ack the item. This file refreshes every 15 min."]
        if not dry:
            _save(REQUEST_MD, "\n".join(lines) + "\n")
        note = (f"Pixel silent {gap_h} h: ask Elle for Account Status screenshots ({len(status_accts)} accounts) + Top countries / Profile "
                f"activity of {len(due)} due Reel(s). List: /data/OpenBot/Shared/holefm-sync/state/pixel_fallback_request.md")
        if oneoff(f"pixel-fallback-{gap_key}", "rosie", "Pixel fallback screenshots", "Elle (Pixel backup)", note, dry):
            made = f"pixel-fallback-{gap_key}"
        asked[gap_key] = _iso(now)
    return {"newest_read": _iso(newest), "gap_h": gap_h, "silent": silent, "due_reels": due, "due_at": _iso(now),
            "due_rule": f"Reels of live Tests {READ_AGE_H} h to {READ_KEEP_D} days old, with what is missing (sensors_watch.reads_due)",
            "status_accounts": status_accts,
            "pending_tests": sorted(pending), "profile_visits_note": pv_note, "asked": dict(list(asked.items())[-20:]), "made": made}


# ---------------------------------------------------------------------------------------------------------------- 2. services
def _http(url: str, timeout: float = 5.0) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001 - unreachable
        return 0


def _http_body(url: str, timeout: float = 5.0) -> tuple[int, bytes]:
    """Status + the first 512 bytes (ctrlfix-1107: to tell the bridge's own JSON 404 from the web app's 404 page)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as r:
            return r.status, r.read(512)
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(512)
        except Exception:  # noqa: BLE001
            return e.code, b""
    except Exception:  # noqa: BLE001 - unreachable
        return 0, b""


def _failures(now: datetime, pattern: str, hours: float = 2) -> int:
    rx = re.compile(pattern, re.I)
    n = 0
    for e in (_load(STATE / "failure_log.json", {}) or {}).get("events") or []:
        at = _ts(e.get("at"))
        if at and now - at <= timedelta(hours=hours) and rx.search(f"{e.get('cause')} {e.get('detail')} {e.get('source')}"):
            n += 1
    return n


def _hrs(now: datetime, t: datetime | None) -> float | None:
    return round((now - t).total_seconds() / 3600, 1) if t else None


def zernio_service(now: datetime, reads: dict | None, run: dict | None, stale: list) -> tuple:
    """lights2-1201, pure: (status, detail, payment). Judged on the newest read time in the data (latest_at) and the read run's own
    result, never on the file's time. A run that failed on payment = down; any failed account = at least warn; no run result on
    record = warn (not known to be fine)."""
    newest = None
    for rows in (reads or {}).values() if isinstance(reads, dict) else ():
        for r in (rows or {}).values() if isinstance(rows, dict) else ():
            t = _ts(r.get("latest_at")) if isinstance(r, dict) else None
            if t and (newest is None or t > newest):
                newest = t
    age = _hrs(now, newest)
    seen = f"newest Reel read {age} h old" if age is not None else "no Reel read on record"
    run = run if isinstance(run, dict) else None
    if run and run.get("errors"):
        n, acc = len(run.get("errors") or []), run.get("accounts") or "?"
        why = run.get("why") or "errors"
        pay = bool(run.get("payment"))
        st = "down" if pay or not run.get("reels_rows") else "warn"
        return st, f"last read run ({_hrs(now, _ts(run.get('at')))} h ago) failed on {n} of {acc} account(s): {why}; {seen}", pay
    if age is None or age > 12:
        return "down", seen, False
    if age > 3 or stale:
        return "warn", seen + (f"; stale feeds: {len(stale)}" if stale else ""), False
    if not run:
        return "warn", seen + "; the read run's result is not on record", False
    return "ok", f"{seen}; last read run read {run.get('reels_rows')} Reels with no error", False


def gemini_service(now: datetime, labels: dict | None, window_h: float = GEMINI_WINDOW_H, paused: bool = False) -> tuple:
    """lights2-1201, pure: (status, detail, payment) from the Reel descriptions Gemini wrote (state/reel_labels.json labels: at, error).
    Down when its newest answer is a credit refusal (402); warn on an outage; unknown when nothing was asked in the window.
    lights3-1202: while the owner's pause is on, "off" (paused by the owner), payment False: every 402 then is the pause itself."""
    if paused:
        okt = [_ts(v.get("at")) for v in ((labels or {}).values() if isinstance(labels, dict) else ())
               if isinstance(v, dict) and not v.get("error") and _ts(v.get("at"))]
        last = f"last good answer {_hrs(now, max(okt))} h ago" if okt else "no good answer on record"
        return "off", f"paused by the owner (state/.gemini_paused): no Gemini call leaves the server; {last}", False
    rows = []
    for v in (labels or {}).values() if isinstance(labels, dict) else ():
        t = _ts(v.get("at")) if isinstance(v, dict) else None
        if t and now - t <= timedelta(hours=window_h) and not PAUSE_REFUSAL.search(str(v.get("error") or "")):
            rows.append((t, str(v.get("error") or "")))   # lights3-1202: a pause refusal is no answer, never credit out
    if not rows:
        return "unknown", f"no Reel description asked of Gemini in {int(window_h)} h: not known to be up", False
    ok = max((t for t, e in rows if not e), default=None)
    pay = [t for t, e in rows if e and PAYMENT.search(e)]
    out = [t for t, e in rows if e and OUTAGE.search(e) and not PAYMENT.search(e)]
    good = f"last good answer {_hrs(now, ok)} h ago" if ok else f"no good answer in {int(window_h)} h"
    if pay and (ok is None or max(pay) > ok):
        n6 = sum(1 for t in pay if now - t <= timedelta(hours=6))
        return "down", f"prepaid credit is out (402): {n6} Reel description(s) refused in 6 h; {good}", True
    if out and (ok is None or max(out) > ok):
        return "warn", f"Gemini busy or down: {len(out)} refusal(s) in {int(window_h)} h; {good}", False
    return "ok", good, False


def fallback_service(now: datetime, on: bool | None, log_rows: list, paused: bool = False) -> tuple:
    """lights2-1201, pure: the OpenRouter fallback for Gemini (clients/gemini_route). Off on purpose = "off" (off by owner).
    lights3-1202: the owner's Gemini pause stops the fallback too (gemini_route sends nothing): "off", paused by the owner."""
    if paused:
        return "off", "paused by the owner with Gemini (state/.gemini_paused): nothing is sent to OpenRouter either", False
    if on is None:
        return "unknown", "its switch cannot be read", False
    if not on:
        return "off", "off by owner: when Google refuses, nothing answers instead", False
    recent = [r for r in log_rows if isinstance(r, dict) and _ts(r.get("at")) and now - _ts(r.get("at")) <= timedelta(hours=6)]
    if not recent:
        return "ok", "on; no fallback try in 6 h", False
    last = max(recent, key=lambda r: _ts(r.get("at")))
    res = str(last.get("result") or "")
    if res.startswith("answered"):
        return "ok", f"on; last try {_hrs(now, _ts(last.get('at')))} h ago answered", False
    pay = bool(PAYMENT.search(res))
    return ("down" if pay else "warn"), f"on, but its last try did not answer: {res[:120]}", pay


def apify_service(now: datetime, scrape_on: bool | None, settings: dict | None, usage: dict | None) -> tuple:
    """lights2-1201, pure: Apify (competitor scraping). Switched off by the owner (state/upstream.json market_scrape) = "off", with the
    last market round's date. Never reads the token."""
    u = usage if isinstance(usage, dict) else {}
    last = (u.get("rounds") or [None])[-1]
    when = _ict(_ts((last or {}).get("at"))) if last else "none yet"
    if scrape_on is None:
        return "unknown", "its switch cannot be read", False
    if not scrape_on:
        return "off", f"off by owner (competitor scraping switched off); last market round: {when}", False
    if isinstance(settings, dict) and settings.get("apify_on") is False:
        return "off", f"off by owner (Apify switched off in the settings); last market round: {when}", False
    pu = _ts(u.get("paused_until"))
    if pu and pu > now:
        return "down", f"paused after failed calls until {_ict(pu)}", False
    return "ok", f"on; last market round: {when}", False


def _gemini_inputs():
    """(fallback on?, the fallback log's last rows); (None, []) when the switch cannot be read."""
    try:
        if str(ROOT / "clients") not in sys.path:
            sys.path.insert(0, str(ROOT / "clients"))
        import gemini_route as GR
        on = bool(GR.enabled())
        try:
            lines = GR.LOG.read_text(encoding="utf-8").splitlines()[-50:]
        except OSError:
            lines = []
    except Exception:  # noqa: BLE001
        return None, []
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    return on, rows


def _gemini_paused() -> bool:
    """lights3-1202: the owner's pause of all Gemini spend. The same switch clients/gemini_route.paused() reads (the file
    .gemini_paused in the state folder, or env GEMINI_PAUSED), read from this module's state folder."""
    return bool(os.environ.get("GEMINI_PAUSED")) or (STATE / ".gemini_paused").exists()


def wavespeed_service(errors: int, funds: dict | None) -> tuple:
    """lights3-1202, pure: (status, detail, payment). funds = core/provider_health.wavespeed() (balance vs its floor, or unknown when
    the reading is missing or stale). Under the floor = warn + payment (the upscale stops, posting goes on; the owner tops up);
    3+ errors in 2 h with money in the account = down; no fresh reading = unknown, never ok."""
    f = funds if isinstance(funds, dict) else {}
    state, why = f.get("state"), str(f.get("why") or "no funds reading")
    errs = f"{errors} WaveSpeed error(s) logged in 2 h"
    if state == "under_floor":
        return ("warn", f"{why}: the 1080p upscale stops and finals post at their own size until it is topped up (Vincent); {errs}",
                True)
    if errors >= 3:
        return "down", f"{errs}; {why}", False
    if state == "above_floor":
        return ("warn" if errors else "ok"), f"{why}; {errs}", False
    return ("warn" if errors else "unknown"), f"balance not known ({why}); {errs}", False


def _wavespeed_inputs():
    """lights3-1202: the balance reading of core/provider_health.wavespeed() (read only: no WaveSpeed call, no key read here)."""
    try:
        import provider_health as PH
        return PH.wavespeed()
    except Exception as exc:  # noqa: BLE001  an unreadable reading is "unknown", never "ok"
        return {"state": "unknown", "why": f"the funds reading could not be read ({type(exc).__name__})"}


def _apify_inputs():
    try:
        import apify_intake as AI
        return bool(AI.scrape_on()), AI.settings(), AI.usage()
    except Exception:  # noqa: BLE001
        return None, None, None


def services(now: datetime, prev: dict, dry: bool) -> dict:
    h = _load(HEALTH, {}) or {}
    chk = h.get("checks") or {}
    res = {}
    # lights2-1201: Zernio on the newest read in the data + the read run's own result (the file time proved nothing)
    zst = [x for x in (chk.get("zernio_stale") or [])]
    res["zernio"] = zernio_service(now, _load(STATE / "zernio_reel_reads.json", {}), _load(ZRUN, None), zst)
    gp = _gemini_paused()   # lights3-1202: the owner's pause is named as one, never as "credit out"
    res["gemini"] = gemini_service(now, (_load(STATE / "reel_labels.json", {}) or {}).get("labels"), paused=gp)
    res["gemini_fallback"] = fallback_service(now, *_gemini_inputs(), paused=gp)
    res["apify"] = apify_service(now, *_apify_inputs())
    # Stacked: the hourly ledger + the read helper answering (403 without a token = alive)
    sa = _age_h(STATE / "stacked_net.json", now)
    code = _http("http://127.0.0.1:8798/health")
    res["stacked"] = ("down" if code == 0 or sa is None or sa > 6 else "warn" if sa > 2 else "ok",
                      f"ledger {round(sa, 1) if sa is not None else '?'} h old; helper HTTP {code or 'unreachable'}")
    # Higgsfield / WaveSpeed: errors in the failure log in the last 2 h (no paid API calls to check them)
    hf = _failures(now, r"higgsfield|hf_attach|nano.?banana|seedream")
    res["higgsfield"] = ("down" if hf >= 3 else "warn" if hf else "ok", f"{hf} Higgsfield error(s) logged in 2 h")
    ws = _failures(now, r"wavespeed|wave speed")
    res["wavespeed"] = wavespeed_service(ws, _wavespeed_inputs())   # lights3-1202: it reads the balance, not only the error count
    # HoleAI: its API answers on 8787
    hc = _http("http://127.0.0.1:8787/")
    res["holeai"] = ("ok" if 200 <= hc < 500 else "down", f"HoleAI HTTP {hc or 'unreachable'}")
    # ctrlfix-1107 (Vincent 2026-11-07 "Yes, fix all"): the old probe (GET /relay/claude/chief) passed on any 404, and the web app
    # answers 404 too. /hook/health answers the bridge's own JSON 404 and never wakes a bot. 24 % of wakes got 502 on Nov 5-7 while
    # this said "ok": a 502 / timeout rate of 20 %+ over 8+ wakes in 24 h now counts as down, and 5+ failed wakes in 24 h wake the
    # Coder once that day even when the bridge looks fine again.
    rc, rbody = _http_body("https://bot.holeacquisition.com/hook/health")
    bridge_up = rc == 404 and b"not_found" in rbody
    wk = (_load(STATE / "wake_items.json", {}) or {}).get("wakes") or {}
    w24 = [w for w in wk.values() if isinstance(w, dict) and _ts(w.get("sent_at")) and now - _ts(w["sent_at"]) <= timedelta(hours=24)]
    bad = [w for w in w24 if not w.get("ok") and w.get("code") in (0, 502, 503, 504)]
    rate = len(bad) / len(w24) if w24 else 0.0
    res["relay"] = ("down" if not bridge_up or (len(w24) >= 8 and rate >= 0.2) else "warn" if bad else "ok",
                    f"wake bridge HTTP {rc or 'unreachable'} on /hook/health; wakes 24 h: {len(bad)} of {len(w24)} failed (502 / timeout)")
    if len(bad) >= 5:
        day = now.astimezone(ICT).date().isoformat()
        oneoff(f"wake-fails-{day}", "coder", "bot wakes failing", "HoleBot wake bridge",
               f"{len(bad)} of {len(w24)} bot wakes failed in 24 h (HTTP 502 / timeout), even if the bridge answers now. Check the "
               "wake-bridge and Signal logs on the HoleBot server and the agents host load; fix it or write why.", dry)
    # Bots' sign-in: v251 audit, refused / recovered refreshes in the last 30 min (written by holefm-health)
    ref = chk.get("oauth_refresh_30m") or {}
    refused = {k: v for k, v in ref.items() if str(k).startswith("refresh_refused:") and "unknown_token" not in str(k)}
    recovered = {k: v for k, v in ref.items() if str(k).startswith("refresh_recovered:")}
    res["oauth"] = ("down" if refused else "warn" if recovered else "ok",
                    "refused: " + ", ".join(refused) if refused else ("recovered: " + ", ".join(recovered) if recovered else "no refused refresh in 30 min"))
    pstate = (prev.get("services") or {}).get("state") or {}
    out, woken = {}, []
    for s in SERVICES:
        st, detail, *more = res[s["id"]]
        pay = bool(more and more[0])
        was = pstate.get(s["id"]) or {}
        since = was.get("down_since") if st == "down" and was.get("status") == "down" else (_iso(now) if st == "down" else None)
        mins = round((now - _ts(since)).total_seconds() / 60) if since else 0
        row = {"status": st, "detail": detail, "down_since": since, "down_min": mins, "name": s["name"], "payment": pay}
        if pay:   # lights2-1201: paying is the owner's act; the Coder is not woken for it (the doctor's paid-service cause holds it)
            row["acts"] = "Vincent (pay or top up)"
        if st == "down" and mins >= DOWN_WAKE_MIN and not pay:
            key = f"svc-{s['id']}-{since[:13]}"
            note = f"{s['name']} down {mins} min ({detail}). Affects: {s['affects']}. Fallback: {s['fallback']}. Fix it or say why."
            if oneoff(key, "coder", f"outside service down: {s['id']}", s["name"], note, dry):
                woken.append(key)
        out[s["id"]] = row
    if not dry:
        _save(REGISTER, {"at": _iso(now), "rule": "each outside service: what it affects, its fallback and who acts; down 30+ min wakes the Coder",
                         "note": "Instagram and Facebook account status (bans, restrictions) is read by the Pixel (Vincent 2026-11-06), not here.",
                         "services": [{**s, **out[s["id"]]} for s in SERVICES]})
    return {"state": out, "woken": woken}


# ---------------------------------------------------------------------------------------------------------------- 3. returns
def _week(t: datetime) -> str:
    d = t.astimezone(ICT).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def returns(now: datetime, prev: dict, dry: bool) -> dict:
    camps = {c["id"]: c for c in _campaigns()}
    by_url = _reads_by_url()
    cur_week = _week(now)
    weeks = sorted({_week(now - timedelta(days=7 * i)) for i in range(1, 6)})   # the 5 last complete ICT weeks
    rows: dict = {}
    for p in _posts():
        if p.get("status") != "published":
            continue
        pub = _ts(p.get("published_at"))
        c = camps.get(p.get("test_id")) or {}
        cid = _cluster_id(c)
        if not pub or not cid or _week(pub) not in weeks:
            continue
        r = rows.setdefault(cid, {}).setdefault(_week(pub), {"reels": 0, "views": 0.0, "net": 0.0, "accounts": set()})
        r["reels"] += 1
        r["views"] += _views(by_url.get(p.get("post_url"))) or 0.0
        r["accounts"].add(p.get("profile_id"))
    import vertical_id as _VID
    for f in (_load(STATE / "stacked_net.json", {}) or {}).get("fans") or []:
        shares = {cid: float(v) for k, v in (f.get("clusters") or {}).items() if (cid := _VID.norm_id(k))}
        for wk, net in (f.get("net_by_week") or {}).items():
            if wk in weeks:
                for cid, sh in shares.items():
                    rows.setdefault(cid, {}).setdefault(wk, {"reels": 0, "views": 0.0, "net": 0.0, "accounts": set()})["net"] += float(net or 0) * sh
    try:
        import production_autorelease as PA
        job_usd, job_src = PA.measured_job_usd(now)
    except Exception:  # noqa: BLE001
        job_usd, job_src = 20.0, "plan cap (measure unavailable)"
    prod = {_cluster_id(c) for c in _open_tests(list(camps.values()), _profiles()) if c.get("ofm_stage") == "production"}
    out, holds = {}, _load(HOLDS, {}) or {}
    holds.setdefault("clusters", {})
    cards = []
    for cid, wk in sorted(rows.items()):
        seq = [{"week": w, **{k: (len(v) if k == "accounts" else round(v, 2) if isinstance(v, float) else v) for k, v in wk.get(w, {"reels": 0, "views": 0.0, "net": 0.0, "accounts": set()}).items()}} for w in weeks]
        marg = []
        for a, b in zip(seq, seq[1:]):
            dr = b["reels"] - a["reels"]
            m = round((b["net"] - a["net"]) / dr, 2) if dr > 0 else None
            marg.append({"week": b["week"], "extra_reels": dr, "marginal_net_per_reel": m,
                         "pays": None if m is None else m >= job_usd})
        tail = [x for x in marg if x["pays"] is not None][-2:]
        earned = any(x["net"] > 0 for x in seq)
        enough = sum(1 for x in seq if x["reels"]) >= 3
        stops = cid in prod and earned and enough and len(tail) == 2 and all(x["pays"] is False for x in tail)
        status = ("not_production" if cid not in prod else "no_traced_money_yet" if not earned else
                  "not_enough_data" if not enough else ("stops_paying" if stops else "pays"))
        out[cid] = {"weeks": seq, "marginal": marg, "status": status}
        if stops and cid not in holds["clusters"]:
            holds["clusters"][cid] = {"since": _iso(now), "why": f"2 weeks of extra Reels returning under the ${job_usd:.2f} job cost",
                                      "marginal": tail}
            body = (f"{WORDS}. Cluster {cid}: the extra Reels of the last 2 weeks returned less traced NET than they cost "
                    f"({', '.join(str(x['marginal_net_per_reel']) for x in tail)} per extra Reel vs ${job_usd:.2f} a job, {job_src}). "
                    "Scaling for this cluster is on hold (state/scale_holds.json): keep its current volume, don't add Reels or accounts for it. "
                    "Default: hold until 2 weeks pay again, then the hold lifts by itself.")
            cards.append(card("chief", f"Diminishing returns: hold scaling for {cid}", body, f"returns-{cid}-{cur_week}", dry))
        elif not stops and cid in holds["clusters"] and len(tail) == 2:
            holds["clusters"].pop(cid)          # 2 paying weeks lift the hold
    if not dry:
        holds.update(at=_iso(now), rule="a cluster's scaling holds while its extra Reels return under their job cost for 2 weeks (sensors_watch)")
        _save(HOLDS, holds)
    return {"job_usd": job_usd, "job_src": job_src, "weeks": weeks, "clusters": out, "holds": sorted(holds["clusters"]), "cards": cards}


# ---------------------------------------------------------------------------------------------------------------- 4. funnel
def funnel(now: datetime, prev: dict, dry: bool) -> dict:
    profiles = _profiles()
    ig = {k for k, p in profiles.items() if p.get("platform") == "instagram"}
    camps = {c["id"]: c for c in _campaigns()}
    posts = _posts()
    fp = _load(STATE / "funnel_period_cache.json", {}) or {}
    seen = set((prev.get("funnel") or {}).get("seen") or [])
    buyers, new, partial = [], [], []
    for f in (_load(STATE / "stacked_net.json", {}) or {}).get("fans") or []:
        aid = f.get("account_ids") or {}
        shares = aid if isinstance(aid, dict) else {a: 1.0 / len(aid) for a in aid}
        ig_share = sum(float(v or 0) for a, v in shares.items() if a in ig)
        if ig_share <= 0 or float(f.get("net") or 0) <= 0 or not f.get("first_tx"):
            continue
        if ig_share < 0.5:           # mostly credited elsewhere (e.g. the Facebook links): partial Instagram credit only
            partial.append({"fan": f.get("fan"), "ig_share": round(ig_share, 3), "ig_net": round(float(f.get("net") or 0) * ig_share, 2),
                            "accounts": [a for a in shares if a in ig], "method": f.get("method"), "confidence": f.get("confidence")})
            continue
        buyers.append(f.get("fan"))
        if f.get("fan") in seen:
            continue
        new.append(f)
        seen.add(f.get("fan"))
    made = []
    for f in new:
        joined, first = _ts(f.get("joined")), _ts(f.get("first_tx"))
        aid = f.get("account_ids") or {}
        acct_id = max((a for a in aid if a in ig), key=lambda a: float(aid[a] or 0) if isinstance(aid, dict) else 1.0)
        p = profiles.get(acct_id) or {}
        reels = [x for x in posts if x.get("profile_id") == acct_id and x.get("status") == "published" and joined
                 and timedelta(0) <= joined - (_ts(x.get("published_at")) or joined + timedelta(days=1)) <= timedelta(hours=72)]
        clusters = sorted({_cluster_id(camps.get(x.get("test_id")) or {}) or "?" for x in reels} | set((f.get("clusters") or {}).keys()))
        acct_fp = json.dumps(fp)[:0]  # funnel cache is account-level 30 d; quoted as context only
        path = (f"account @{p.get('ig_handle') or acct_id}; cluster(s) {', '.join(clusters)}; Reels in the 72 h before the join: "
                + (", ".join(f"{x.get('ec_id') or x.get('rv_id')} {x.get('post_url')}" for x in reels) or "none on this account")
                + f"; joined {_ict(joined)}; first purchase {_ict(first)}; NET so far ${float(f.get('net') or 0):.2f} "
                + f"(method {f.get('method')}, confidence {f.get('confidence')}). Path: Reel -> profile -> bridge link (bio / Story sticker) -> "
                "bridge card -> the account's Stacked link -> join -> purchase.")
        oneoff(f"ig-buyer-{f.get('fan')}", "growth", "first Instagram buyer path", f"@{p.get('ig_handle') or acct_id}",
               "An Instagram fan paid: study the exact path on the COS card (Instagram buyer), write what to double down on.", dry)
        made.append(card("chief", f"Instagram buyer #{len(seen)}: @{p.get('ig_handle') or acct_id}",
                         f"{WORDS}. A fan who joined through an Instagram account's bridge-card Stacked link has paid: {path} Growth is "
                         "woken to study it. Default: Growth writes one double-down idea for the Strategist by the next Friday plan.",
                         f"igbuyer-{f.get('fan')}", dry))
    return {"instagram_buyers": len(buyers), "new": [f.get("fan") for f in new], "seen": sorted(seen), "cards": made,
            "ig_accounts": len(ig), "partial": partial,
            "rule": "an Instagram buyer = a paying fan whose credit is mostly (50%+) on an Instagram account's bridge-card Stacked link"}


# ---------------------------------------------------------------------------------------------------------------- run
def run(dry: bool = False) -> dict:
    now = _now()
    prev = _load(OUT, {}) or {}
    out = {"at": _iso(now), "words": WORDS}
    def phone(now, prev, dry):   # phone-1122: phone offline while a phone job is due -> one Rosie card (core/phone_watch)
        import phone_watch as PW
        return PW.run(now=now, dry=dry)
    def health(now, prev, dry):   # judge-1203 part 5: view collapse -> urgent status read; limited -> void tests + Elle's task
        import account_health as AH
        return AH.run(now=now, dry=dry)
    for name, fn in (("pixel", pixel), ("services", services), ("funnel", funnel), ("phone", phone), ("health", health)):
        try:
            out[name] = fn(now, prev, dry)
        except Exception as exc:  # noqa: BLE001 - one part never stops the others
            out[name] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", **(prev.get(name) or {})}
    # returns: recomputed hourly at most (cheap, but the job-cost import is not)
    last = _ts((prev.get("returns") or {}).get("at"))
    if dry or not last or now - last >= timedelta(hours=1):
        try:
            out["returns"] = {"at": _iso(now), **returns(now, prev, dry)}
        except Exception as exc:  # noqa: BLE001
            out["returns"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", **(prev.get("returns") or {})}
    else:
        out["returns"] = prev.get("returns")
    if not dry:
        _save(OUT, out)
    return out


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv)
    px, sv, rt, fn = r.get("pixel") or {}, (r.get("services") or {}).get("state") or {}, r.get("returns") or {}, r.get("funnel") or {}
    print(json.dumps({"pixel": {k: px.get(k) for k in ("gap_h", "silent", "pending_tests", "profile_visits_note", "made", "error")} | {"due_reels": len(px.get("due_reels") or [])},
                      "services": {k: f"{v['status']} ({v['detail']})" for k, v in sv.items()} or (r.get("services") or {}).get("error"),
                      "returns": {"job_usd": rt.get("job_usd"), "holds": rt.get("holds"), "error": rt.get("error"),
                                  "clusters": {k: (v["status"], [(w["week"], w["reels"], w["net"]) for w in v["weeks"]]) for k, v in (rt.get("clusters") or {}).items()}},
                      "funnel": {k: fn.get(k) for k in ("instagram_buyers", "new", "ig_accounts", "error")}}, indent=1, ensure_ascii=False))
