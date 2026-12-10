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
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, "/usr/local/lib/hfm-spend")
import capcheck as C  # noqa: E402
import money as MO  # noqa: E402

QUEUE_DB = "/var/lib/dot-bridge/queue.sqlite"
# money2-1202 C-MN03 (Vincent Nov 7 "they ruined my credits"; Dec 2 delegation #9): the ONE Higgsfield credit cap is the job starter's
# (state/job_starter.json daily_credit_limit / monthly_credit_limit, enforced by core/job_starter.py when it is on). Read here so the
# money books and the spend light see credits against it. Never a second cap: nothing below goes into "caps" (the block the bridge
# enforces).
STARTER = Path(__file__).resolve().parent.parent / "state" / "job_starter.json"


def _pos(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def starter_cap(hf: dict, path: Path | None = None) -> dict:
    """Credits today / this month (UTC) against the job starter's caps. A missing or unreadable file = no cap (None), never 0."""
    try:
        sw = json.loads(Path(path or STARTER).read_text(encoding="utf-8"))
        sw = sw if isinstance(sw, dict) else {}
    except (OSError, ValueError):
        sw = {}
    day, month = _pos(sw.get("daily_credit_limit")), _pos(sw.get("monthly_credit_limit"))
    t, m = float((hf or {}).get("today_credits") or 0), float((hf or {}).get("month_credits") or 0)
    over = []
    if day is not None and t >= day:
        over.append(f"{t:g} Higgsfield credits used today (UTC) reached the job starter's {day:g} a day")
    if month is not None and m >= month:
        over.append(f"{m:g} Higgsfield credits used this month (UTC) reached the job starter's {month:g} a month")
    return {"day": day, "month": month, "today_credits": t, "month_credits": m,
            "day_pct": round(100 * t / day, 1) if day else None, "month_pct": round(100 * m / month, 1) if month else None,
            "over": over, "starter_on": sw.get("on") is True,
            "enforced_by": "the job starter (core/job_starter.py refuses a start that would pass it; only while it is on)",
            "source": "state/job_starter.json",
            "note": "" if (day or month) else "no credit cap set in state/job_starter.json"}


def caps() -> dict:
    import autoloop as AL
    p, m = AL.policy(), AL.mode()
    r4 = p["rules"]["R4"]
    s = p.get("signed") or {}
    out = {"monthly_usd": float(r4.get("generation_month_usd") or 0) if r4.get("on") else 0.0,
           "daily_usd": float(m.get("daily_spend_usd") or 0), "jobs_per_day": int(m.get("jobs_per_day") or 0),
           "tools_month_usd": float(r4.get("tools_month_usd") or 0) if r4.get("on") else 0.0,
           "source": "hole.fm autoloop_policy.json (R4) + Autopilot card day guards (autoloop.mode())",
           "signed": {"at": s.get("at"), "sha": s.get("sha"), "by": s.get("by"), "live": bool(p.get("live"))}}
    b = credit_budget(r4)
    if b:   # ap1128: only when Vincent signed a credit budget; without one the caps are exactly what they were
        out["higgsfield_credits"] = b
    return out


# ap1128 Task 0.4 (credit part): an optional Higgsfield credit budget next to the $ caps, in the signed R4 rule. Vincent signs the
# numbers; none is set by code. Until the bridge's cap check (/usr/local/lib/hfm-spend/capcheck.py) reads it, it is a record ("over").
CREDIT_KEYS = (("day", "higgsfield_day_credits"), ("month", "higgsfield_month_credits"))


def credit_budget(r4: dict | None) -> dict:
    """{day, month} credits from a signed, on R4; a missing, zero, negative or unreadable value is no budget."""
    r4 = r4 or {}
    out = {}
    if not r4.get("on"):
        return out
    for k, key in CREDIT_KEYS:
        try:
            v = float(r4.get(key))
        except (TypeError, ValueError):
            continue
        if v > 0:
            out[k] = v
    return out


def credit_reasons(budget: dict | None, hf: dict) -> list:
    """Pure: which signed credit budget today's / this month's Higgsfield credits reached (UTC, like the caps)."""
    b, out = budget or {}, []
    t, m = float((hf or {}).get("today_credits") or 0), float((hf or {}).get("month_credits") or 0)
    if b.get("day") and t >= b["day"]:
        out.append(f"daily Higgsfield credit budget: {t:g} credits used today (UTC) reached the {b['day']:g} a day budget")
    if b.get("month") and m >= b["month"]:
        out.append(f"monthly Higgsfield credit budget: {m:g} credits used this month reached the {b['month']:g} a month budget")
    return out


def jobs_today(now: datetime) -> int | None:
    try:
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        n = db.execute("select count(*) from jobs where created_at >= ?", (midnight,)).fetchone()[0]
        db.close()
        return int(n)
    except sqlite3.Error:
        return None


def higgsfield(now: datetime, budget: dict | None = None) -> dict:
    """hf-credits-v1 (PC Claude 2026-11-07, leak audit "Yes, fix all"): a Higgsfield credit ledger from the bridge job stage
    reports (variables.higgsfield_credits, one charge per Higgsfield job id), today and this month (UTC, like the caps).
    A record only: no $ per credit is on record, so these credits are NOT in the $ caps and block nothing."""
    m0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    out = {"today_credits": 0.0, "month_credits": 0.0, "month_jobs": 0, "usd": None, "enforced": False,
           "source": "bridge job stage reports (variables.higgsfield_credits)",
           "note": "the plan's dollars are a fixed bill on the bills list (state/costs.json); credits are counted here against the "
                   "job starter's credit cap (starter_cap), the one credit cap; no $ per credit is on record"}
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        rows = db.execute("select job_id, ts, data from events where kind = 'stage' and ts >= ?", (m0.timestamp(),)).fetchall()
        db.close()
    except sqlite3.Error as exc:
        return {**out, "error": str(exc)[:120]}
    seen, jobs = set(), set()
    for job, ts, data in rows:
        try:
            d = json.loads(data)
            v = d.get("variables") or {}
            c = float(v.get("higgsfield_credits"))
        except (TypeError, ValueError, AttributeError):
            continue
        k = v.get("higgsfield_job_id") or (job, d.get("stage"), d.get("ec") or d.get("reel"), c)
        if k in seen:
            continue
        seen.add(k)
        jobs.add(job)
        out["month_credits"] += c
        if ts >= d0:
            out["today_credits"] += c
    out.update(today_credits=round(out["today_credits"], 2), month_credits=round(out["month_credits"], 2), month_jobs=len(jobs))
    out["starter_cap"] = starter_cap(out)
    if budget:   # ap1128: only with a signed credit budget
        out["budget"] = dict(budget)
        out["over"] = credit_reasons(budget, out)
    return out


def credit_history(days: int = 30, now: datetime | None = None) -> dict:
    """ap1128: Higgsfield credits per UTC day for the last `days` days (today included, zero days shown), one charge per Higgsfield job
    id, from the same bridge stage reports as higgsfield(). For Vincent to pick a credit budget."""
    now = now or datetime.now(timezone.utc)
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    per = {(d0 + timedelta(days=i)).strftime("%Y-%m-%d"): [0.0, set()] for i in range(days)}
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        rows = db.execute("select job_id, ts, data from events where kind = 'stage' and ts >= ?", (d0.timestamp(),)).fetchall()
        db.close()
    except sqlite3.Error as exc:
        return {"days": [], "error": str(exc)[:120]}
    seen = set()
    for job, ts, data in rows:
        try:
            d = json.loads(data)
            v = d.get("variables") or {}
            c = float(v.get("higgsfield_credits"))
        except (TypeError, ValueError, AttributeError):
            continue
        k = v.get("higgsfield_job_id") or (job, d.get("stage"), d.get("ec") or d.get("reel"), c)
        if k in seen:
            continue
        seen.add(k)
        day = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
        if day in per:
            per[day][0] += c
            per[day][1].add(job)
    out = [{"day": k, "credits": round(v[0], 2), "jobs": len(v[1])} for k, v in sorted(per.items())]
    vals = [d["credits"] for d in out]
    return {"days": out, "total": round(sum(vals), 2), "max_day": max(vals) if vals else 0.0,
            "source": "bridge job stage reports (variables.higgsfield_credits), one charge per Higgsfield job id, UTC days"}


def build(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    m0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    cp = caps()
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "at_ts": time.time(), "version": "v176", "caps": cp,
            "today": {"day": now.strftime("%Y-%m-%d"), "factory_reports": MO.factory_spend(d0) or 0.0,
                      "wavespeed_ledger": MO.ledger_spend(now.strftime("%Y-%m-%d")) or 0.0},
            "month": {"month": now.strftime("%Y-%m"), "factory_reports": MO.factory_spend(m0) or 0.0,
                      "wavespeed_ledger": MO.ledger_spend(now.strftime("%Y-%m")) or 0.0},
            "jobs_today": jobs_today(now), "kling_usd_per_credit": C.KLING_USD_PER_CREDIT, "kling_rate_label": C.KLING_RATE_LABEL,
            "higgsfield": higgsfield(now, cp.get("higgsfield_credits"))}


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
            "higgsfield": s.get("higgsfield"), "blocked": job_rs, "new_jobs": "refused: " + "; ".join(job_rs) if job_rs else "allowed",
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
    ap.add_argument("--credits-history", type=int, nargs="?", const=30, default=None)   # ap1128: credits per day, last N days
    a = ap.parse_args()
    if a.credits_history:
        print(json.dumps(credit_history(a.credits_history), indent=1))
        sys.exit(0)
    if a.write:
        write()
    print(json.dumps(status() if a.status or not a.write else {"written": str(C.SNAPSHOT)}, indent=1))
