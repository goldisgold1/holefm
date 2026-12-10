"""making2-1202 H14: Reel job time for the Making light (claimed -> completed on the bridge, one-Reel Production jobs, last 7 days).

MEASURED Dec 2 (queue.sqlite, read only): 57 one-Reel Production jobs in 14 days, median 39.4 min, max 193; the last 7 days 35 jobs.
TARGET (written from that data, decided by goal under Vincent's Dec 2 delegation): weekly median at most 45 min (the measured median
plus about 10%); a single job over 120 min is named as slow. The old Grok target (~60 min per 3 Reels, set Oct 22) is replaced: jobs
are one Reel each now, and at 2 running jobs the daily credit cap (about 4 Reel jobs a day) binds long before job time does.
  ok True   at least MIN_N jobs and the median is inside the target
  ok False  the median is over the target
  ok None   fewer than MIN_N jobs in the week, or the queue cannot be read: not read, never green
Read only; nothing is written. Reader: the Making light (core/doctor.py, wired by the doctor's owner)."""
from __future__ import annotations

import json
import sqlite3
import statistics
import time

DB = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
DAYS = 7
TARGET_MIN = 45.0
SLOW_MIN = 120.0
MIN_N = 5


def read(now: float | None = None, *, db: str | None = None, days: int = DAYS) -> dict:
    now = float(now if now is not None else time.time())
    since = now - days * 86400
    base = {"target_min": TARGET_MIN, "days": days, "label": "MEASURED (bridge queue)"}
    try:
        con = sqlite3.connect(db or DB, uri=True, timeout=10)
        try:
            jobs = con.execute("select job_id, payload from jobs where created_at > ?", (since - 2 * 86400,)).fetchall()
            ev = con.execute("select job_id, kind, ts from events where ts > ? and kind in ('claimed', 'completed')",
                             (since - 2 * 86400,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        return {**base, "ok": None, "n": 0, "why": f"bridge queue unreadable ({str(exc)[:80]}): not read"}
    first: dict = {}
    for j, k, ts in ev:
        first[(j, k)] = min(float(ts), first.get((j, k), float(ts)))
    rows = []
    for j, pl in jobs:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        if (p.get("plan") or {}).get("image_job") or p.get("workstream") != "production" or len(p.get("reel_cards") or []) != 1:
            continue
        c, d = first.get((j, "claimed")), first.get((j, "completed"))
        if c and d and d > c and since <= d <= now:
            rows.append({"job_id": j, "minutes": round((d - c) / 60, 1)})
    mins = [r["minutes"] for r in rows]
    out = {**base, "n": len(mins), "median_min": round(statistics.median(mins), 1) if mins else None,
           "max_min": max(mins) if mins else None,
           "slow": sorted([r for r in rows if r["minutes"] > SLOW_MIN], key=lambda r: -r["minutes"])[:5]}
    if len(mins) < MIN_N:
        return {**out, "ok": None, "why": f"{len(mins)} one-Reel Production jobs finished in {days} days (needs {MIN_N}): not read"}
    if out["median_min"] > TARGET_MIN:
        return {**out, "ok": False, "why": f"median {out['median_min']:g} min over the {TARGET_MIN:g} min target ({len(mins)} jobs)"}
    return {**out, "ok": True, "why": f"median {out['median_min']:g} min inside {TARGET_MIN:g} min ({len(mins)} jobs, {days} days)"}


if __name__ == "__main__":
    print(json.dumps(read(), indent=1))
