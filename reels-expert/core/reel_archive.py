"""v196 feed hygiene (Vincent 2026-10-27 01:07 / 01:09 ICT, task_v196 D): archive non-US Reels on the Pixel after the final read.

"yes if during the checks and it realizes the audiences r not us and have other high audiecnes it archives after 48 hours
during the final read"

Archive trigger (settings state/reel_archive_settings.json): the Reel's decisive reading is RECORDED in hole.fm (usr_evidence
current reading) with read age >= 48 h (the final read; never earlier), its US share is below the 30 % USR gate, AND another
non-US country has the higher share (it dominates the audience). Any stage. Archive (recoverable), never Delete.
The Pixel does it inside the account's own logged-in IG app (PC warmup_bot.py archive); nobody logs in.
A banked Reel (core/qual_bank.py) keeps its bank copy when archived on its account.

Also the IG Reel feed setting used by core/reel_post.py: state/feed_hygiene.json {"reels_share_to_feed": false} (default) =
every IG Reel posts with Zernio platformSpecificData.shareToFeed=false (Reels tab only; the main grid keeps carousels).

  python3 core/reel_archive.py queue                    archive candidates (+ why) and done archives
  python3 core/reel_archive.py request ACCOUNT [--live]  queue one Pixel archive session (dry by default)
  python3 core/reel_archive.py pending                  requests for the PC executor
  python3 core/reel_archive.py record < JSON            PC result -> state/reel_archive.json (+ bridge event)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT / "tools")]
STORE = ROOT / "state" / "reel_archive.json"
SETTINGS = ROOT / "state" / "reel_archive_settings.json"
FEED = ROOT / "state" / "feed_hygiene.json"
DEFAULTS = {"enabled": False, "usr_gate": 30.0, "final_read_h": 48.0, "max_per_session": 3, "gap_s": [20, 90],
            "note": "v196: archive at the final 48 h read when US < 30 % and another country dominates. Archive, never Delete."}
FEED_DEFAULTS = {"reels_share_to_feed": False}
US = {"US", "United States", "United States of America", "USA"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def feed_settings() -> dict:
    try:
        s = json.loads(FEED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return {**FEED_DEFAULTS, **{k: v for k, v in s.items() if k in FEED_DEFAULTS}}


def reel_share_to_feed_default() -> bool:
    """reel_post.enqueue(share_to_feed=None) uses this. False (default) = IG Reel goes to the Reels tab only."""
    return bool(feed_settings()["reels_share_to_feed"])


def _read() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and "archives" in d else {"archives": [], "requests": []}
    except (OSError, ValueError):
        return {"archives": [], "requests": []}


def _write(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    prev = STORE.stat() if STORE.exists() else None
    fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".reel_archive-", suffix=".tmp")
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


def device_user(profile: dict | None) -> int | None:
    """hole.fm's own mapping only (accounts.json device_user); never guessed."""
    v = (profile or {}).get("device_user")
    if v in (None, ""):
        v = ((profile or {}).get("account_status") or {}).get("device_user")
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def decide(reading: dict | None, s: dict | None = None) -> dict:
    """D-rule on one recorded reading. archive True only at the final read with US < gate and a dominant other country."""
    s = s or settings()
    r = reading or {}
    age = r.get("read_age_hours")
    us = r.get("us_pct")
    geo = r.get("geo") or {}
    out = {"archive": False, "us": us, "read_age_h": age, "top_other": None, "reason": None}
    if age is None or float(age) < s["final_read_h"]:
        out["reason"] = "not the final read yet (read age %s h < %g h)" % (age, s["final_read_h"])
        return out
    if us is None:
        out["reason"] = "US share not recorded"
        return out
    if float(us) >= s["usr_gate"]:
        out["reason"] = "US %.1f%% >= %g%% gate: keep" % (float(us), s["usr_gate"])
        return out
    others = {k: float(v) for k, v in geo.items() if k not in US and isinstance(v, (int, float))}
    if not others:
        out["reason"] = "no country split recorded: cannot show another country dominates"
        return out
    top = max(others.items(), key=lambda kv: kv[1])
    out["top_other"] = {"country": top[0], "pct": top[1]}
    if top[1] <= float(us):
        out["reason"] = f"US {float(us):.1f}% still above {top[0]} {top[1]:.1f}%: keep"
        return out
    out.update(archive=True, reason=f"final read: US {float(us):.1f}% < {s['usr_gate']:g}% and {top[0]} {top[1]:.1f}% dominates")
    return out


def queue() -> dict:
    import usr_evidence as U
    s, accts, d = settings(), _accounts(), _read()
    done = {(a["profile_id"], a["reel_url"]) for a in d["archives"] if a.get("status") == "archived" and not a.get("dry_run")}
    rows, keep = [], 0
    for e in U.history(limit=100000)["rows"]:
        key = (e["profile_id"], e["reel_url"].rstrip("/"))
        if key in done or (e.get("flags") or {}).get("removed"):
            continue
        dec = decide(e.get("current_reading"), s)
        if not dec["archive"]:
            keep += 1
            continue
        a = accts.get(e["profile_id"]) or {}
        if a.get("archived") or a.get("discarded"):
            continue                       # retired accounts are not worked on the phone
        rows.append({"profile_id": e["profile_id"], "handle": a.get("ig_handle"), "reel_url": key[1],
                     "device_user": device_user(a), "stage": (e.get("context") or {}).get("stage"),
                     "reading_id": (e.get("current_reading") or {}).get("id"), **dec})
    return {"candidates": rows, "n": len(rows), "kept": keep, "archived": [a for a in d["archives"] if not a.get("dry_run")][-50:],
            "settings": s, "feed": feed_settings()}


def request(account: str, *, dry_run: bool = True, by: str = "cli") -> dict:
    q = [c for c in queue()["candidates"] if c["profile_id"] == account]
    blockers = []
    if not q:
        blockers.append("no archive candidates for this account (D-rule)")
    du = q[0]["device_user"] if q else device_user(_accounts().get(account))
    if du is None:
        blockers.append("no Pixel device_user for this account in hole.fm (Vincent/Elle must map it)")
    if not dry_run and not settings()["enabled"]:
        blockers.append("archive runs are held OFF (reel_archive_settings enabled=false) until Vincent lifts it")
    if blockers:
        return {"ok": False, "blockers": blockers, "candidates": q}
    d = _read()
    rid = "RA-" + hashlib.sha256(f"{account}|{time.time()}".encode()).hexdigest()[:10]
    req = {"id": rid, "account": account, "device_user": du, "dry_run": dry_run, "status": "queued", "by": by, "at": _now(),
           "reels": q[: settings()["max_per_session"]]}
    d["requests"].append(req)
    _write(d)
    return {"ok": True, "request": req}


def pending() -> dict:
    return {"requests": [r for r in _read()["requests"] if r.get("status") == "queued"], "settings": settings()}


def record(rec: dict) -> dict:
    """PC result: {request_id, account, results:[{reel_url, status archived|dry_run_ok|alert|failed, screen, at, reason}],
    alert?}. Every archive is logged with its read evidence."""
    d = _read()
    req = next((r for r in d["requests"] if r["id"] == rec.get("request_id")), None)
    if not req:
        raise LookupError("unknown request")
    ev = {r["reel_url"]: r for r in req["reels"]}
    for x in rec.get("results") or []:
        e = ev.get(x.get("reel_url"), {})
        d["archives"].append({"profile_id": req["account"], "reel_url": x.get("reel_url"), "status": x.get("status"),
                              "dry_run": req["dry_run"], "screen": x.get("screen"), "at": x.get("at") or _now(),
                              "us": e.get("us"), "read_age_h": e.get("read_age_h"), "top_other": e.get("top_other"),
                              "reason": e.get("reason"), "reading_id": e.get("reading_id"), "request_id": req["id"],
                              "note": x.get("reason")})
    req.update(status="alert" if rec.get("alert") else "done", done_at=_now(), alert=rec.get("alert"),
               proxy=rec.get("proxy"))
    _write(d)
    try:
        import warmup as W
        if rec.get("alert"):
            W.alert_elle(req["account"], rec["alert"], where="reel archive")
        import repost_pipeline as RPL
        n = sum(1 for x in rec.get("results") or [] if x.get("status") == "archived")
        RPL.event(f"pipe-archive-{datetime.now(timezone.utc):%Y-%m-%d}", "activity",
                  f"{req['account']}: {n} Reel(s) archived{' (dry run)' if req['dry_run'] else ''}"
                  f"{'; ALERT FOR ELLE' if rec.get('alert') else ''}", stage="reel-archive")
    except Exception:  # noqa: BLE001
        pass
    return {"saved": len(rec.get("results") or []), "request": req["id"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["queue", "request", "pending", "record"])
    ap.add_argument("account", nargs="?")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "queue":
        out = queue()
    elif a.cmd == "request":
        out = request(a.account, dry_run=not a.live)
    elif a.cmd == "pending":
        out = pending()
    else:
        out = record(json.loads(sys.stdin.read()))
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
