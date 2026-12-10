"""Burner rotation. Vincent 2026-11-08: "nah i have many burner to rotate"; he or Elle adds each one to AdsPower and signs it in.

The pool finds itself: every AdsPower profile with "burner" in its name is in it (FB1-3, Scarlett's profiles and anything else are never used). pick() hands out the
burner used longest ago that is not cooling down or blocked, so the scrapers share the work and a blocked burner hands over to the next one:
  rate_limited                 cools that burner down 3 h, no person needed
  login_required / checkpoint  blocks it until a person signs it back in (tried again every 6 h; a clean run clears it)
This module never logs in, solves a check or changes a profile. It only chooses which signed-in burner opens next. One browser at a time stays the rule (the scrapers' own locks).

Used by core/story_inspo.Burner (Stories, carousels, Sourcing), core/research/acquisition (Reel scans), core/source_fetch (yt-dlp cookies). core/browser_scan (pinned) keeps adspower.scan_profile.
    python -m core.burner_pool show
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("BP_STATE_DIR") or ROOT / "state")
STORE = STATE / "burner_pool.json"
LOCK = STATE / ".burner_pool.lock"
API = "http://127.0.0.1:50325"
NEVER = {"k1dsq78p"}             # Scarlett's own profile
FALLBACK = "k1gufgmd"            # the first burner, if AdsPower cannot be listed and nothing is cached
COOL_S = 3 * 3600
RECHECK_S = 6 * 3600
LIST_TTL_S = 300
PERSON_REASONS = {"login_required", "checkpoint"}


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("profiles", [])
    d.setdefault("status", {})
    return d


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".burner_pool.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def _is_burner(p: dict) -> bool:
    return "burner" in str(p.get("name") or "").lower() and str(p.get("id")) not in NEVER


def _list_adspower() -> list[dict] | None:
    raw = os.environ.get("BP_PROFILES")     # tests
    if raw:
        return json.loads(raw)
    try:
        with urllib.request.urlopen(f"{API}/api/v1/user/list?page_size=100", timeout=8) as r:
            j = json.load(r)
        if j.get("code") != 0:
            return None
        return [{"id": p.get("user_id"), "name": p.get("name")} for p in (j.get("data") or {}).get("list") or []]
    except Exception:  # noqa: BLE001  AdsPower down: the cached list stands
        return None


def profiles(d: dict | None = None) -> list[dict]:
    """The burners, listed from AdsPower at most every 5 min."""
    with _locked():
        d = _load()
        if time.time() - float(d.get("listed_at") or 0) >= LIST_TTL_S or not d["profiles"]:
            rows = _list_adspower()
            if rows is not None:
                d["profiles"] = [p for p in rows if _is_burner(p)]
                d["listed_at"] = time.time()
            if not d["profiles"]:
                d["profiles"] = [{"id": FALLBACK, "name": "Instagram (Burner)"}]
            _save(d)
        return list(d["profiles"])


def _usable(st: dict, now: float) -> bool:
    if float(st.get("cooldown_until") or 0) > now:
        return False
    b = st.get("blocked")
    return not (b and now - float(b.get("at") or 0) < RECHECK_S)


def pick() -> str:
    """The burner used longest ago that can work now. Everything down: the same order anyway, so a caller's check still has an id (Burner refuses to open it)."""
    rows = profiles()
    now = time.time()
    st = _load()["status"]
    ready = [p for p in rows if _usable(st.get(p["id"]) or {}, now)]
    use = ready or rows
    return sorted(use, key=lambda p: float((st.get(p["id"]) or {}).get("used_at") or 0))[0]["id"]


def usable(profile: str) -> bool:
    return _usable(_load()["status"].get(profile) or {}, time.time())


def any_usable() -> bool:
    rows = profiles()
    now = time.time()
    st = _load()["status"]
    return any(_usable(st.get(p["id"]) or {}, now) for p in rows)


def why_none() -> str:
    """The Stop reason when no burner can work: cooling down resolves itself; a block needs a person."""
    rows = profiles()
    now = time.time()
    st = _load()["status"]
    return "rate_limited" if any(float((st.get(p["id"]) or {}).get("cooldown_until") or 0) > now for p in rows) else "login_required"


def mark_used(profile: str) -> None:
    with _locked():
        d = _load()
        d["status"].setdefault(profile, {})["used_at"] = time.time()
        _save(d)


def report(profile: str | None, reason: str) -> None:
    if not profile:
        return
    with _locked():
        d = _load()
        s = d["status"].setdefault(profile, {})
        if reason == "rate_limited":
            s["cooldown_until"] = time.time() + COOL_S
        elif reason in PERSON_REASONS:
            s["blocked"] = {"reason": reason, "at": time.time()}
        s["last_stop"] = reason
        _save(d)


def ok(profile: str | None) -> None:
    """A clean run: this burner works."""
    if not profile:
        return
    with _locked():
        d = _load()
        s = d["status"].setdefault(profile, {})
        s.pop("blocked", None)
        s.pop("cooldown_until", None)
        s.pop("last_stop", None)
        s["ok_at"] = time.time()
        _save(d)


def note_error(profile: str | None, text) -> None:
    """A research scan's error text: count it only when it plainly says the session is gone or Instagram said slow down."""
    t = str(text or "").lower()
    if not profile:      # the burner a research scan opened last
        st = _load()["status"]
        profile = max(st, key=lambda k: float(st[k].get("used_at") or 0)) if st else None
    if any(w in t for w in ("login_required", "login required", "logged out", "not logged in", "challenge", "checkpoint")):
        report(profile, "login_required")
    elif any(w in t for w in ("rate limit", "rate_limited", "try again later", "please wait")):
        report(profile, "rate_limited")


def status() -> dict:
    """For the System Tracker: how many burners can work now, and what is wrong with the rest."""
    rows = profiles()
    now = time.time()
    st = _load()["status"]
    out = []
    for p in rows:
        s = st.get(p["id"]) or {}
        word = "ready" if _usable(s, now) else "cooling down" if float(s.get("cooldown_until") or 0) > now else "needs sign-in"
        out.append({"id": p["id"], "name": p.get("name"), "state": word, "used_at": s.get("used_at")})
    return {"total": len(out), "ready": sum(1 for x in out if x["state"] == "ready"), "burners": out}


if __name__ == "__main__":
    print(json.dumps(status(), indent=1, ensure_ascii=False))
    sys.exit(0)
