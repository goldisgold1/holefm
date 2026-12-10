"""reel_signals (Market Machine Plan 1, Task 3; Vincent Nov 26: "fix the data upstream", "we want pristine output").

The machine facts every scraped Reel gets for free: no model, no spend, one pass over state/sourcing.json.
  x            views / her median (core/sourcing.rescore), copied as is
  age_h_first  hours from posted_at to the first view reading we hold (floor 1 h)
  v_first      views at that reading
  velocity     views per first day = v_first / age_h_first * 24 (APPROXIMATE: history keeps <= 6 points and the 72 h re-scrape makes
               24 / 48 h readings rare; Plan 3 adds daily re-scrapes for hot creators)
  likes_pv, comments_pv   per view (None when views are 0 or missing)
  duration_s, has_frames  (frame 0 kept by core/proof_frames)
Missing data is None, never 0. One writer: this module owns state/reel_signals.json; readers use load() (60 s memo).
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("REEL_SIGNALS_STATE_DIR") or ROOT / "state")
_MEMO: dict = {}
TTL = 60.0


def _ts(s) -> float | None:
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def signals(code: str, reel: dict, has_frames: bool | None = None) -> dict:
    r = reel or {}
    views = _num(r.get("views") if r.get("views") is not None else r.get("plays"))
    hist = [h for h in (r.get("history") or []) if isinstance(h, dict) and _ts(h.get("at")) is not None]
    hist.sort(key=lambda h: _ts(h["at"]))
    posted = _ts(r.get("posted_at"))
    age = v_first = vel = None
    if hist and posted is not None and _num(hist[0].get("views")) is not None:
        age = max(1.0, round((_ts(hist[0]["at"]) - posted) / 3600.0, 2))
        v_first = _num(hist[0]["views"])
        vel = round(v_first / age * 24.0, 1)
    pv = lambda k: (round(_num(r.get(k)) / views, 6) if views and _num(r.get(k)) is not None else None)
    if has_frames is None:
        has_frames = _frames_set(r.get("creator")).__contains__(str(code))
    return {"x": r.get("x"), "age_h_first": age, "v_first": v_first, "velocity": vel,
            "likes_pv": pv("likes"), "comments_pv": pv("comments"), "duration_s": _num(r.get("duration")),
            "has_frames": bool(has_frames)}


def _frames_root() -> Path:
    return Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")


_FR_RE = re.compile(r"^(.+)_0\.jpg$")


def _frames_set(handle) -> set:
    """Codes of one creator that have frame 0 kept (one directory listing per creator)."""
    h = str(handle or "").strip().lstrip("@").lower()
    d = _frames_root() / h / "frames"
    try:
        return {m.group(1) for m in (_FR_RE.match(n) for n in os.listdir(d)) if m}
    except OSError:
        return set()


def build(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    try:
        src = json.loads((STATE / "sourcing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        src = {}
    reels = src.get("reels") or {}
    sets: dict = {}
    out = {}
    for code, r in reels.items():
        h = str((r or {}).get("creator") or "").lower()
        if h not in sets:
            sets[h] = _frames_set(h)
        out[code] = signals(code, r, has_frames=code in sets[h])
    doc = {"schema": "reel-signals.v1", "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "reels": out}
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".rs-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "reel_signals.json")
    _MEMO.clear()
    return {"n": len(out), "at": doc["at"]}


def load() -> dict:
    hit = _MEMO.get("doc")
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        doc = json.loads((STATE / "reel_signals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {"reels": {}}
    _MEMO["doc"] = (time.time(), doc)
    return doc


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        print(json.dumps(build()))
