"""Real revenue per day for Self Transcendence's Business book (owner 2026-10-15: "real revenue posting into the Business book").
Source: HoleAI's per-tracking-link NET (the money that arrived through the links Marketing runs), summed by day across links, the same
read Polaris uses (/api/internal/marketing-stats). Only finished days (before today, UTC) over the last 14 days. NET is after fees.
The provider read is slow, so it runs in the hourly job (core/read_sync.py) or one background thread, never in a request."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "state" / "business_revenue.json"
DAYS = 14
STALE = 2 * 3600
_LOCK = threading.Lock()


def refresh() -> dict | None:
    """One HoleAI read: NET by finished day. Writes the cache; returns it (None when chatting stats are not connected)."""
    import polaris as PL
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=DAYS + 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        chat = PL._chatting(start, now)
    except Exception:
        return None
    by_day: dict[str, int] = {}
    for link in chat.get("links") or []:
        for x in link.get("series") or []:
            by_day[x.get("day", "")] = by_day.get(x.get("day", ""), 0) + int(x.get("netUnitAmount") or 0)
    today = now.date().isoformat()
    first = (now - timedelta(days=DAYS)).date().isoformat()
    days = [{"date": d, "usd": round(c / 100, 2)} for d, c in sorted(by_day.items()) if first <= d < today]
    out = {"source": "hole.fm tracking links (NET)", "through": days[-1]["date"] if days else None, "days": days,
           "computed_at": now.isoformat(timespec="seconds")}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(out), encoding="utf-8")
    os.replace(tmp, CACHE)
    return out


def cached() -> dict | None:
    """The last read; when it is missing or old, one background refresh starts and the old one (or None) is returned now."""
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    age = time.time() - CACHE.stat().st_mtime if CACHE.exists() else None
    if (age is None or age > STALE) and _LOCK.acquire(blocking=False):
        def run():
            try:
                refresh()
            finally:
                _LOCK.release()
        threading.Thread(target=run, daemon=True).start()
    return data
