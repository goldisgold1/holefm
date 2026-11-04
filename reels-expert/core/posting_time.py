"""Posting-time loop (owner 2026-10-20): which hours give an account more views at the 72-hour read.

Reads only the Zernio Reels feeds (state/my_reels/*.json). Hours are shown in US Eastern time (the audience) and the
Test timezone. A slot is judged only with 3+ Reels; it is "better" when its median views beat the account's median by
25% or more, "worse" when 25% or more below. Advice only: nothing is rescheduled automatically.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
ET = ZoneInfo("America/New_York")
SLOTS = (("night", 0, 6), ("morning", 6, 12), ("afternoon", 12, 18), ("evening", 18, 24))
MIN_REELS, MARGIN = 3, 0.25


def _dt(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def account(feed: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = []
    for r in feed.get("reels") or []:
        pub, views = _dt(r.get("published_at")), (r.get("metrics") or {}).get("views")
        if pub and isinstance(views, (int, float)) and (now - pub).total_seconds() >= 72 * 3600:
            rows.append((pub.astimezone(ET), views))
    if len(rows) < MIN_REELS * 2:
        return {"status": "needs_data", "reels": len(rows), "need": MIN_REELS * 2}
    med = statistics.median(v for _, v in rows)
    slots = []
    for name, a, b in SLOTS:
        vs = [v for t, v in rows if a <= t.hour < b]
        if len(vs) < MIN_REELS:
            slots.append({"slot": name, "et_hours": f"{a:02d}-{b:02d}", "reels": len(vs), "verdict": "too few"})
            continue
        m = statistics.median(vs)
        lift = round((m / med - 1) * 100) if med else None
        verdict = "better" if lift is not None and lift >= MARGIN * 100 else "worse" if lift is not None and lift <= -MARGIN * 100 else "same"
        slots.append({"slot": name, "et_hours": f"{a:02d}-{b:02d}", "reels": len(vs), "median_views": m, "vs_account_pct": lift, "verdict": verdict})
    best = [s for s in slots if s["verdict"] == "better"]
    return {"status": "ok", "reels": len(rows), "account_median_views": med, "slots": slots,
            "advice": ("post more in the " + " and ".join(s["slot"] for s in best) + " (US Eastern)") if best else "no clear best time yet"}


def all_accounts(now: datetime | None = None) -> dict:
    out = {}
    for f in (ROOT / "state" / "my_reels").glob("*.json"):
        try:
            feed = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out[f.stem] = {"handle": feed.get("handle") or f.stem, **account(feed, now)}   # v167 (bots' dry check 2026-10-25): display only
    return out


if __name__ == "__main__":
    print(json.dumps(all_accounts(), indent=1, default=str))
