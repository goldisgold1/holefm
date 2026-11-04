"""v176 (Vincent 2026-10-25, "Yes": enforce the signed generation caps on the server, values unchanged).

Writes the root snapshot /var/lib/hfm-spend/caps.json every minute (hfm-spend-caps.timer). The caps are read from
hole.fm's signed autopilot policy, never typed here:
  monthly_usd  = R4 generation_month_usd (signed autoloop_policy.json)
  daily_usd    = Autopilot card daily_spend_usd   (autoloop.mode(); applied always now, not only in Autopilot mode)
  jobs_per_day = Autopilot card jobs_per_day      (idem)
The dot bridge refuses a new job past any cap, and the Claude Code hook (/usr/local/lib/hfm-spend/kling_cap_hook.py)
refuses a paid Kling / hole.fm run that would pass a $ cap. Spend: money.py's factory stage reports and WaveSpeed
paid ledger + the Kling ledger (real creditsConsumed x US$0.01/credit, owner-stated, unconfirmed). Days/months are UTC."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/usr/local/lib/hfm-spend")
import capcheck as C  # noqa: E402
import money as MO  # noqa: E402

QUEUE_DB = "/var/lib/dot-bridge/queue.sqlite"


def caps() -> dict:
    import autoloop as AL
    p, m = AL.policy(), AL.mode()
    r4 = p["rules"]["R4"]
    s = p.get("signed") or {}
    return {"monthly_usd": float(r4.get("generation_month_usd") or 0) if r4.get("on") else 0.0,
            "daily_usd": float(m.get("daily_spend_usd") or 0), "jobs_per_day": int(m.get("jobs_per_day") or 0),
            "tools_month_usd": float(r4.get("tools_month_usd") or 0) if r4.get("on") else 0.0,
            "source": "hole.fm autoloop_policy.json (R4) + Autopilot card day guards (autoloop.mode())",
            "signed": {"at": s.get("at"), "sha": s.get("sha"), "by": s.get("by"), "live": bool(p.get("live"))}}


def jobs_today(now: datetime) -> int | None:
    try:
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        n = db.execute("select count(*) from jobs where created_at >= ?", (midnight,)).fetchone()[0]
        db.close()
        return int(n)
    except sqlite3.Error:
        return None


def build(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    m0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "at_ts": time.time(), "version": "v176", "caps": caps(),
            "today": {"day": now.strftime("%Y-%m-%d"), "factory_reports": MO.factory_spend(d0) or 0.0,
                      "wavespeed_ledger": MO.ledger_spend(now.strftime("%Y-%m-%d")) or 0.0},
            "month": {"month": now.strftime("%Y-%m"), "factory_reports": MO.factory_spend(m0) or 0.0,
                      "wavespeed_ledger": MO.ledger_spend(now.strftime("%Y-%m")) or 0.0},
            "jobs_today": jobs_today(now), "kling_usd_per_credit": C.KLING_USD_PER_CREDIT, "kling_rate_label": C.KLING_RATE_LABEL}


def status() -> dict:
    """What hole.fm shows: caps, spend today / this month (Kling included), jobs today, and what is blocked now."""
    v = C.view()
    s = C.snapshot() or {}
    if v is None:
        return {"ok": False, "blocked": C.reasons(None), "snapshot_at": s.get("at")}
    jt = s.get("jobs_today")
    job_rs = C.reasons(v, jobs_today=jt, new_job=True)
    recent = []
    try:
        recent = [json.loads(x) for x in (C.DIR / "refusals.jsonl").read_text(encoding="utf-8").splitlines()[-5:]]
    except (OSError, ValueError):
        pass
    c = v["caps"]
    return {"ok": not job_rs, "caps": {k: c.get(k) for k in ("daily_usd", "monthly_usd", "jobs_per_day")},
            "signed": c.get("signed"), "today_usd": v["today_usd"], "month_usd": v["month_usd"], "jobs_today": jt,
            "kling": {"today_credits": v["kling_today_credits"], "month_credits": v["kling_month_credits"],
                      "today_usd_est": v["kling_today_usd_est"], "month_usd_est": v["kling_month_usd_est"],
                      "how": "real creditsConsumed from each Kling answer x US$0.01/credit (owner-stated, unconfirmed); counted since v176 "
                             "(2026-10-26 UTC); earlier Kling use is only in the factory stage reports"},
            "blocked": job_rs, "new_jobs": "refused: " + "; ".join(job_rs) if job_rs else "allowed",
            "recent_refusals": recent, "day": v["day"], "month": v["month"], "snapshot_at": v["snapshot_at"],
            "rule": "Vincent's signed caps (values unchanged), enforced always since v176: the bridge refuses a new job past "
                    "any cap; each paid Kling / hole.fm run is refused if it would pass a $ cap. UTC day and month."}


def write() -> dict:
    snap = build()
    C.DIR.mkdir(exist_ok=True)
    tmp = C.SNAPSHOT.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(C.SNAPSHOT)
    return snap


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.write:
        write()
    print(json.dumps(status() if a.status or not a.write else {"written": str(C.SNAPSHOT)}, indent=1))
