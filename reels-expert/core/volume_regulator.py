"""Volume regulator (PC Claude 2026-11-06; Vincent: "4. True": volume is what makes the system learn).

Every hour it measures; once a day (from 09:00 ICT) it acts:
  Production   each open Production Test (one cluster on one account) vs the plan of 14 Reels a week (rules of record R-PACE):
               posted + scheduled this ICT week (Mon-Sun) against what should be done by now + 2 days of lead.
  Tests        each open Stage A / repair / Qualification Test vs its own Reel target (default 6): Reels posted + scheduled.
When one is behind it finds the cause from the data, in this order, and acts through the existing paths:
  account     the Test's account failed or reads restricted        -> the spare pool handles it (core/account_pool.py); noted
  sources     the cluster has fewer fresh sources than Reels owed  -> the supply card (core/supply_need.py); noted
  jobs        bridge jobs blocked / failed for the Test            -> one-off wake: Producer (blocked) / Coder (failed)
  autopost    finished Reels waiting in autopost                    -> its reason is listed (Publisher is woken by post_slot_due)
  refusals    Reels refused by QA or the US-fit bar this week       -> one Strategist card a day with the reasons
  not made    nothing of the above                                  -> one-off wake: Producer "make the owed Reels"
Plus ONE combined Chief of Staff card a day listing every gap, cause and action (never one card per gap).
Writes state/volume_regulator.json ("pct" = posted + scheduled / plan for Production this week, read by the tracker box
"Weekly volume"). Run: python core/volume_regulator.py [--dry] [--act]
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
OUT = STATE / "volume_regulator.json"
ONEOFF = STATE / "wake_oneoff.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
PLAN_WEEK = 14
TEST_TARGET = 6
LEAD_DAYS = 2
ACT_FROM_ICT_HOUR = 9
LIVE_POST = ("published", "scheduled", "queued", "sent", "posting")
WORDS = 'Vincent 2026-11-06 (PC Claude chat): volume regulator, "4. True"'


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _cid(c: dict) -> str | None:
    sc = c.get("strategy_cluster")
    v = sc.get("id") if isinstance(sc, dict) else sc
    return str(v).upper() if v else None


def measure(now: datetime) -> dict:
    loc = now.astimezone(ICT)
    wk_start = (loc - timedelta(days=loc.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    wk_end = wk_start + timedelta(days=7)
    days_in = (loc - wk_start).total_seconds() / 86400
    camps = [c for c in (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or [] if isinstance(c, dict)]
    posts = [p for p in (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or [] if isinstance(p, dict)]
    by_test: dict = {}
    for p in posts:
        if p.get("test_id") and str(p.get("status") or "") in LIVE_POST:
            by_test.setdefault(p["test_id"], []).append(p)
    gone = {p.get("id") for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or []
            if isinstance(p, dict) and (p.get("archived") or p.get("discarded") or p.get("retired"))}
    rows = []
    for c in camps:
        if c.get("end") or ((c.get("qualification_read") or {}).get("decision") or {}).get("value"):
            continue
        if c.get("failed"):   # coder 1204: a Test failed / parked (by the owner or a rule) is over, not behind
            continue
        if str(c.get("evidence_domain") or "reel") != "reel":   # coder 1204: carousel Tests are not Reel volume (Carousel Maker lane)
            continue
        pids = [p for p in (c.get("profile_ids") or [c.get("profile_id")]) if p]
        if pids and all(p in gone for p in pids):   # a Test on a retired / archived account is over, not behind
            continue
        stage = c.get("ofm_stage")
        if stage not in ("production", "stage_a", "usr_repair", "pvr_repair", "account_qualification"):
            continue
        tp = by_test.get(c["id"], [])
        if stage == "production":
            in_week = [p for p in tp if (t := _ts(p.get("published_at") or p.get("scheduled_for"))) and wk_start <= t.astimezone(ICT) < wk_end]
            done = len(in_week)
            plan = PLAN_WEEK
            expected = min(plan, math.ceil(plan * min(7.0, days_in + LEAD_DAYS) / 7))
            posted = sum(1 for p in in_week if p.get("status") == "published")
        else:
            start = _ts(c.get("start"))
            if start and now - start < timedelta(days=LEAD_DAYS):
                continue
            plan = int(c.get("target_reel_count") or TEST_TARGET)
            done = len(tp)
            expected = plan
            posted = sum(1 for p in tp if p.get("status") == "published")
        rows.append({"test": c["id"], "stage": stage, "cluster": _cid(c), "profile_id": c.get("profile_id"), "plan": plan,
                     "posted": posted, "posted_or_scheduled": done, "expected_by_now": expected, "behind": done < expected,
                     "gap": max(0, expected - done)})
    prod = [r for r in rows if r["stage"] == "production"]
    plan_sum = sum(r["plan"] for r in prod)
    done_sum = sum(r["posted_or_scheduled"] for r in prod)
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "week": loc.strftime("%G-W%V"), "week_start_ict": wk_start.isoformat(),
            "rows": rows, "production_plan": plan_sum, "production_done": done_sum,
            "pct": round(done_sum / plan_sum * 100) if plan_sum else None}


def causes(row: dict, now: datetime) -> list[dict]:
    out = []
    pool = _load(STATE / "account_pool.json", {}) or {}
    chk = ((_load(STATE / "account_checks.json", {}) or {}).get("accounts") or {}).get(row["profile_id"]) or {}
    if row["profile_id"] in (pool.get("failed") or {}) or chk.get("state") == "bad":
        out.append({"cause": "account", "text": f"account {'failed: ' + str((pool.get('failed') or {}).get(row['profile_id'])) if row['profile_id'] in (pool.get('failed') or {}) else 'reads restricted'}",
                    "action": "spare pool (account_pool.py) / Rosie + Elle"})
    sup = ((_load(STATE / "supply_need.json", {}) or {}).get("clusters") or {}).get(str(row["cluster"] or "")) or {}
    if sup and (sup.get("fresh") or 0) < row["gap"]:
        out.append({"cause": "sources", "text": f"{row['cluster']} has {sup.get('fresh')} fresh sources for {row['gap']} Reels owed",
                    "action": "supply card for Elle + Rosie (supply_need.py)"})
    jobs = _recent_jobs(row["profile_id"], row["cluster"], now)
    if jobs["blocked"]:
        out.append({"cause": "jobs", "text": f"{jobs['blocked']} bridge job(s) blocked in the last 72 h", "action": "wake Producer", "bot": "producer"})
    if jobs["failed"]:
        out.append({"cause": "jobs", "text": f"{jobs['failed']} bridge job(s) failed in the last 72 h", "action": "wake Coder", "bot": "coder"})
    un = _unattached(row["profile_id"], row["cluster"], now)   # 2026-11-07: completed + paid, nothing attached (EC32, 126 credits)
    if un:
        out.append({"cause": "unattached", "text": f"{len(un)} completed job(s) with nothing attached: "
                    + ", ".join(f"{u['job_id']} ({', '.join(e.rsplit('-', 1)[-1] for e in u['ec_ids'])})" for u in un[:3]),
                    "action": "wake Producer: attach each job's finished file to its RV (R-JOB-FILE)", "bot": "producer"})
    ap = (_load(STATE / "autopost.json", {}) or {}).get("last") or {}
    waiting = [w for w in ap.get("waiting") or [] if isinstance(w, dict) and w.get("test_id") == row["test"]]
    if waiting:
        out.append({"cause": "autopost", "text": "finished Reels waiting in autopost: " + "; ".join(str(w.get("reason") or w.get("why") or "?")[:80] for w in waiting[:3]),
                    "action": "listed (Publisher is woken by post_slot_due)"})
    refused = []
    since = now - timedelta(days=7)
    for card in (_load(STATE / "episode_cards.json", {}) or {}).get("cards") or []:
        if not isinstance(card, dict) or not any(isinstance(t, dict) and t.get("test_id") == row["test"]
                                                 for t in ((card.get("workspace") or {}).get("test_assignments") or [])):
            continue
        for v in card.get("variants") or []:
            t = _ts(v.get("completed_at"))
            if str(v.get("qa_status") or "") in ("failed", "rejected") and (t is None or t >= since):
                refused.append(f"{v.get('id')}: QA {v.get('qa_status')}")
    if refused:
        out.append({"cause": "refusals", "text": f"{len(refused)} Reel(s) refused this week ({'; '.join(refused[:4])})",
                    "action": "Strategist card with the reasons", "bot": "strategist"})
    gap_txt = (f"{row['gap']} Reel(s) owed not made (posted + scheduled {row['posted_or_scheduled']} of {row['expected_by_now']} "
               f"expected by now, plan {row['plan']})")
    if not out:
        todo = [t for t in ((_load(STATE / "autoloop.json", {}) or {}).get("bot_tasks") or []) if isinstance(t, dict)
                and t.get("code") == "MAKE_REELS" and t.get("test_id") == row["test"]]
        if todo:
            out.append({"cause": "not made", "text": gap_txt, "gap": row["gap"], "action": "already queued for the Producer (Autopilot MAKE_REELS)"})
        else:
            out.append({"cause": "not made", "text": gap_txt + " and nothing is in the way", "gap": row["gap"], "action": "wake Producer", "bot": "producer"})
    else:   # 2026-11-07 (Vincent "Yes, fix all"): the gap is always recorded, also when other causes explain it
        out.append({"cause": "not made", "text": gap_txt, "gap": row["gap"], "action": "recorded: the causes above are why"})
    return out


def _acct_keys(profile_id) -> set:
    """The account ID plus its Instagram handle (with and without @): bridge job payloads carry either."""
    keys = {str(profile_id or "")}
    for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or []:
        if isinstance(p, dict) and p.get("id") == profile_id and p.get("ig_handle"):
            h = str(p["ig_handle"]).strip().lstrip("@")
            keys |= {h, "@" + h}
    return keys - {""}


def _cluster_of(job_cluster, cluster) -> bool:
    c, k = str(job_cluster or "").upper().strip(), str(cluster or "?").upper()
    return c == k or c.startswith(k + " ") or c.startswith(k + "\u00b7")


_CARDS: dict = {}


def _cards() -> dict:
    p = STATE / "episode_cards.json"
    try:
        m = p.stat().st_mtime_ns
    except OSError:
        return {}
    if _CARDS.get("m") != m:
        _CARDS.clear()
        _CARDS.update(m=m, by={c.get("id"): c for c in (_load(p, {}) or {}).get("cards") or [] if isinstance(c, dict)})
    return _CARDS.get("by") or {}


def _unattached(profile_id, cluster, now: datetime, days: int = 7) -> list[dict]:
    """Completed bridge jobs of this account + cluster (last 7 days, not archived) whose Reel cards have no finished video attached.
    Nov 7: job-20261105-camp0015-c6 (EC32, 126 credits) completed, the attach was refused and nothing flagged it."""
    try:
        import sqlite3
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=3)
        rows = db.execute("select job_id, payload from jobs where state='completed' and archived_at is null and updated_at>?",
                          ((now - timedelta(days=days)).timestamp(),)).fetchall()
        db.close()
    except Exception:  # noqa: BLE001
        return []
    keys, out = _acct_keys(profile_id), []
    for jid, pl in rows:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        if (p.get("plan") or {}).get("image_job") or p.get("account") not in keys or not _cluster_of(p.get("cluster"), cluster):
            continue
        ecs = [str(c.get("ec_id")) for c in p.get("reel_cards") or [] if isinstance(c, dict) and c.get("ec_id")]
        cards = _cards() if ecs else {}
        empty = [e for e in ecs if e in cards and not any(v.get("output") for v in cards[e].get("variants") or [] if isinstance(v, dict))]
        if empty:
            out.append({"job_id": jid, "ec_ids": empty})
    return out


def _recent_jobs(profile_id, cluster, now: datetime, hours: int = 72) -> dict:
    """Blocked / failed bridge jobs of this account + cluster updated in the last 72 h and not archived (the queue DB, read only)."""
    out = {"blocked": 0, "failed": 0}
    keys = _acct_keys(profile_id)
    try:
        import sqlite3
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=3)
        rows = db.execute("select state, payload, job_id from jobs where state in ('blocked','failed') and archived_at is null and updated_at>?",
                          ((now - timedelta(hours=hours)).timestamp(),)).fetchall()
        done_ids = [r[0] for r in db.execute("select job_id from jobs where state='completed'").fetchall()]
        db.close()
    except Exception:  # noqa: BLE001
        return out
    import re as _re
    _base = lambda j: _re.sub(r"-r\d+$", "", str(j))
    done_by_base = {}
    for j in done_ids:
        done_by_base.setdefault(_base(j), set()).add(str(j))
    for st, pl, jid in rows:
        if done_by_base.get(_base(jid), set()) - {str(jid)}:
            continue   # coder 1204: a blocked / failed job whose redo (-rN) completed is resolved, not a cause
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        if p.get("account") in keys and _cluster_of(p.get("cluster"), cluster):   # 2026-11-07: ID or handle (was ID only = 0)
            out[st] += 1
    return out


def _oneoff(key: str, bot: str, note: str, ref: str) -> bool:
    if bot == "producer":   # lights3-1202 BOT-5 (R-LAUNCH-HOLD): no "make the owed Reels" nudge while production is held until launch
        try:
            import wake_dispatch as _WD
            if _WD.launch_hold():
                return False
        except Exception:  # noqa: BLE001  the hold cannot be read: write nothing
            return False
    d = _load(ONEOFF, {}) or {}
    tasks = d.setdefault("tasks", [])
    if any(isinstance(t, dict) and t.get("key") == key for t in tasks):
        return False
    tasks.append({"key": key, "bot": bot, "note": note[:200], "ref": ref[:120], "account": "volume regulator"})
    d["tasks"] = tasks[-80:]
    _save(ONEOFF, d)
    return True


def run(dry: bool = False, act: bool | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    out = measure(now)
    prev = _load(OUT, {}) or {}
    acted = dict(prev.get("acted") or {})
    today = now.astimezone(ICT).date().isoformat()
    behind = [r for r in out["rows"] if r["behind"]]
    for r in behind:
        r["causes"] = causes(r, now)
    act = (now.astimezone(ICT).hour >= ACT_FROM_ICT_HOUR and acted.get("day") != today) if act is None else act
    actions = []
    if behind and act and not dry:
        import auto_verdict as AV
        strat = []
        for r in behind:
            for c in r["causes"]:
                if c.get("bot") in ("producer", "coder"):
                    key = f"volume-{today}-{r['test']}-{c['bot']}" + ("-unattached" if c.get("cause") == "unattached" else "")
                    note = (f"Volume: {r['test']} ({r['cluster']}, {r['stage']}) is {r['gap']} Reel(s) behind this week; {c['text']}. "
                            + ("Attach each job's finished file to its RV (R-JOB-FILE)." if c.get("cause") == "unattached" else
                               "Unblock or redo the jobs and make the owed Reels." if c["bot"] == "producer" else "Find why the jobs fail and fix it."))
                    if _oneoff(key, c["bot"], note, f"{r['test']} volume {today}"):
                        actions.append(f"woke {c['bot']} for {r['test']}")
                elif c.get("bot") == "strategist":
                    strat.append(f"{r['test']} ({r['cluster']}): {c['text']}")
        if strat:
            res = AV._card("custom", "strategist", f"Reels refused by QA / US fit this week ({today})",
                           f"{WORDS}. These refusals keep Tests under their weekly Reels: " + " | ".join(strat)
                           + ". Pick sources and packages that pass the bars (rules of record R-FRAME-BAR, R-POST-GATE) for the next batch.",
                           "", f"volume-refusals-{today}", True, links_ok=False, notice=True)
            actions.append(f"Strategist card {(res or {}).get('id')}")
        lines = [f"{r['test']} {r['cluster']} ({r['stage']}): {r['posted_or_scheduled']} of {r['expected_by_now']} by now (plan {r['plan']}); "
                 + "; ".join(f"{c['cause']}: {c['text']} -> {c['action']}" for c in r["causes"]) for r in behind]
        res = AV._card("custom", "chief", f"Volume check {today}: {len(behind)} Test(s) behind ({out['pct']}% of this week's Production plan)",
                       f"{WORDS}. Volume is what the system learns from. Gaps, causes found in the data and what was done:\n" + "\n".join(lines)
                       + "\nDefault: the actions above run; nothing else changes.", "", f"volume-cos-{today}", True, links_ok=False, notice=True)
        actions.append(f"COS card {(res or {}).get('id')}")
        acted = {"day": today, "actions": actions}
    ua, seen = [], set()   # 2026-11-07: every completed job with nothing attached, behind or not
    for r in out["rows"]:
        for u in (_unattached(r["profile_id"], r["cluster"], now) if r.get("stage") == "production" else []):
            if u["job_id"] not in seen:
                seen.add(u["job_id"])
                ua.append({**u, "test": r["test"]})
    out["unattached_jobs"] = ua
    out.update(behind=len(behind), acted=acted, actions=actions,
               rule=f"Production {PLAN_WEEK} a week per cluster per account (R-PACE), Tests their own target; behind = posted + scheduled "
                    f"under what should be done by now + {LEAD_DAYS} days of lead. Acts once a day from {ACT_FROM_ICT_HOUR}:00 ICT.")
    if not dry:
        _save(OUT, out)
    return out


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv, act=True if "--act" in sys.argv else None)
    print(json.dumps({k: r.get(k) for k in ("week", "pct", "production_plan", "production_done", "behind", "actions")} |
                     {"rows": [{k: x.get(k) for k in ("test", "cluster", "stage", "posted", "posted_or_scheduled", "expected_by_now", "plan", "causes")}
                               for x in r["rows"]]}, indent=1, ensure_ascii=False, default=str))
