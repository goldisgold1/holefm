"""v230 ops summary: Production timeline + Test timeline summary + CEO/COO Inbox + auto-handled counts, in one compact cached
JSON (state/ops_summary.json) for the dashboard (Live v3) and the MCP read tool ops_summary.

Vincent 2026-10-29 07:05 ICT "5) we need a productions widtet timeline move to the dashboard so u can update me when the next
productions happens ans move the test timelime next to it and if something need my input or coo cleanly show it inside with a
box of answer to send back to the agent and make ir real time so any agent can mcp and udate them optimixe for efficiency"
07:06 ICT "The productions timeline show the cluster name , how many reels , preparijg date posting date like the test timeline
did and read date as well".

Production rows come from the real records: Production Tests (state/campaigns.json ofm_stage production), the Production
plan (state/production_factory.json weekly quotas), Reels Factory jobs (bridge queue, read-only), Reel posts
(state/reel_posts.json) and the 72 h Production read (reel_schedule.PRODUCTION_READ_AGE_HOURS). A date that is not on a record
is an estimate and is labelled "est." (test_timeline clocks: prep 2 d, posting 2 d). Notes/status overrides an agent writes
with ops_update live in state/ops_state.json and are shown as notes, never as data.
build() is run by the dash tick (60 s), reels-auto-triage and reels-problem-links; read() is what the GET side uses."""
from __future__ import annotations

import builtins
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
OUT = STATE / "ops_summary.json"
OPS = STATE / "ops_state.json"
ROUTINES = STATE / "routine_schedules.json"
QUEUE = Path("/var/lib/dot-bridge/queue.sqlite")
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
PREP_D, POST_D, READ_H = 2, 2, 72


def _now():
    return datetime.now(UTC)


def _iso(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        s = str(v)
        if re.fullmatch(r"\d{4}-\d\d-\d\d", s):
            return datetime.fromisoformat(s + "T12:00:00+07:00")
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _day(d) -> str | None:
    return d.astimezone(ICT).strftime("%a %b %-d") if d else None


def _load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _handles() -> dict:
    return (_load(STATE / "dash_cache.json", {}) or {}).get("handles") or {}


def _jobs(profile_id, cluster_id, since) -> dict:
    out = {"queued": 0, "running": 0, "completed": 0, "blocked": 0, "failed": 0, "first_at": None, "reels": 0}
    if not QUEUE.exists():
        return out
    try:
        db = sqlite3.connect(f"file:{QUEUE}?mode=ro", uri=True, timeout=3)
        rows = db.execute("select state, created_at, payload from jobs where created_at>?", ((since or _now() - timedelta(days=30)).timestamp(),)).fetchall()
        db.close()
    except sqlite3.Error:
        return out
    for st, at, pl in rows:
        try:
            p = json.loads(pl or "{}")
        except ValueError:
            continue
        if p.get("account") != profile_id or not str(p.get("cluster") or "").startswith(cluster_id + " "):
            continue
        k = {"claimed": "running", "running": "running", "waiting": "running", "draft": "queued", "approved": "queued", "queued": "queued",
             "completed": "completed", "blocked": "blocked", "failed": "failed", "cancelled": None}.get(st, "queued")
        if k:
            out[k] += 1
        d = _ts(at)
        out["first_at"] = min([x for x in (out["first_at"], d) if x], default=None)
        out["reels"] += len((p.get("deliverables") or {}).get("reels") or []) if isinstance(p.get("deliverables"), dict) else 0
    out["first_at"] = _iso(out["first_at"])
    return out


def production_rows() -> list:
    import state as S
    H = _handles()
    fac = (_load(STATE / "production_factory.json", {}) or {}).get("accounts") or {}
    posts = (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    notes = (_load(OPS, {}) or {}).get("production") or {}
    rows = []
    try:
        camps = [c for c in S.load_campaigns() if isinstance(c, dict)] if hasattr(S, "load_campaigns") else []
    except Exception:  # noqa: BLE001
        camps = []
    if not camps:
        data = _load(STATE / "campaigns.json", {})
        camps = data.get("campaigns") if isinstance(data, dict) else data
        camps = list(camps.values()) if isinstance(camps, dict) else (camps or [])
    now = _now()
    for c in camps:
        if c.get("ofm_stage") != "production" or c.get("archived") or c.get("status") in ("discarded",):
            continue
        cl = c.get("strategy_cluster") if isinstance(c.get("strategy_cluster"), dict) else {}
        cid, lab = cl.get("id") or "?", cl.get("label") or ""
        pid = c.get("profile_id")
        mine = [p for p in posts if p.get("test_id") == c["id"]]
        pub = sorted([_ts(p.get("published_at") or p.get("scheduled_for") or p.get("at")) for p in mine if p.get("status") == "published"], key=lambda d: d or now)
        sched = sorted([_ts(p.get("scheduled_for")) for p in mine if p.get("status") in ("scheduled", "queued", "uploading") and p.get("scheduled_for")], key=lambda d: d or now)
        start = _ts(c.get("start") or c.get("created"))
        jobs = _jobs(pid, cid, start - timedelta(days=1) if start else None)
        alloc = next((a for a in ((fac.get(pid) or {}).get("cluster_allocations") or []) if a.get("cluster_id") == cid), {})
        hold = c.get("production_hold_lifted") if isinstance(c.get("production_hold_lifted"), dict) else None
        held = bool(hold and hold.get("on") is False)
        prep_at = _ts(jobs["first_at"]) or start
        if pub:
            post_at, post_est = pub[0], False
        elif sched:
            post_at, post_est = sched[0], False
        else:
            base = max(prep_at or now, now).astimezone(ICT).replace(hour=12, minute=0, second=0, microsecond=0)
            post_at, post_est = base + timedelta(days=PREP_D), True   # est.: whole ICT days, so it does not drift every tick
        last = (pub[-1] if pub else None) or (sched[-1] if sched else None)
        if last:
            read_at, read_est = last + timedelta(hours=READ_H), not pub or len(pub) < len(mine)
        else:
            read_at, read_est = post_at + timedelta(days=POST_D, hours=READ_H), True
        import weekly_number as WN   # v240 S5: one weekly number (factory plan, rule 2 per cluster per account)
        wk = WN.weekly(pid, cid, held, {p: v for p, v in fac.items()})
        planned = wk["n"]
        if held:
            status = "blocked"
        elif pub and read_at <= now:
            status = "read"
        elif pub:
            status = "posted"
        elif jobs["running"] or jobs["queued"] or jobs["completed"]:
            status = "preparing"
        else:
            status = "planned"
        why = None
        if held:
            why = re.sub(r"\s+", " ", str(hold.get("reason") or hold.get("note") or hold.get("why") or "held by Vincent"))[:200]
        n = notes.get(c["id"]) or {}
        rows.append({"id": c["id"], "name": f"Production {cid}", "cluster_id": cid, "cluster": lab, "account": H.get(pid) or pid,
                     "reels_planned": planned, "reels_posted": len(pub), "reels_scheduled": len(sched),
                     "jobs": {k: jobs[k] for k in ("queued", "running", "completed", "blocked", "failed")},
                     "pace": wk["text"], "weekly_source": wk["source"], "plan_mismatch": wk["mismatch"],
                     "test_reels_total": int(c.get("target_reel_count") or 0),   # v240: the Test's batch total, not per week
                     "prepare_at": _iso(prep_at), "prepare_day": _day(prep_at),
                     "post_at": _iso(post_at), "post_day": _day(post_at), "post_est": post_est,
                     "read_at": _iso(read_at), "read_day": _day(read_at), "read_est": read_est,
                     "status": status, "why": why, "note": n.get("note"), "note_by": n.get("by"), "note_at": n.get("at"),
                     "via": "owner override" if __import__("account_stage").is_override(c) else "Stage A pass",   # v231
                     "agent_status": n.get("status")})
    rows.sort(key=lambda r: (r["status"] == "blocked", r["post_at"] or "9"))
    nxt = next((r for r in rows if r["status"] in ("planned", "preparing")), None)
    for r in rows:
        r["next"] = bool(nxt and r["id"] == nxt["id"])
    return rows


def test_rows() -> list:
    import test_timeline as TT
    v = TT.view()
    out = []
    for i in v.get("items") or []:
        if i.get("stage") == "production" or i.get("status") in ("passed", "failed", "cancelled"):
            continue
        m = re.match(r"camp_0*(\d+)$", str(i.get("test_id") or ""))
        out.append({"id": i.get("id"), "name": (f"Test {m.group(1)}" if m else i.get("title")), "account": i.get("account"),
                    "stage": i.get("stage_label"), "status": i.get("status"), "start": i.get("start"), "first_post": i.get("first_post"),
                    "last_post": i.get("last_post"), "decide_at": i.get("decide_at"), "published": i.get("published"), "total": i.get("total"),
                    "plan": i.get("source") == "plan"})
    out.sort(key=lambda r: r.get("decide_at") or r.get("start") or "9")
    return out[:12]


def routines() -> dict:
    return _load(ROUTINES, {"routines": []})


CAP_QUEUE_DB = os.environ.get("OV_QUEUE_DB") or "/var/lib/dot-bridge/queue.sqlite"
CAP_RULE = ("The jobs/day cap (Autopilot card jobs_per_day, signed into /var/lib/hfm-spend/caps.json) counts EVERY dot-bridge job created "
            "since 00:00 UTC (07:00 ICT): Higgsfield / Grok Production jobs count like any other job, and so do retries (-r2), cancelled, "
            "failed and blocked jobs. The Higgsfield generations inside a job (first frame, video, variant, story image) are NOT jobs and "
            "never count. A separate 8/day limit is the Producer WAKE cap (state/wake_config.json caps.producer, ICT day): it limits how "
            "often the Producer is woken, not how many jobs exist.")


def job_caps(now: datetime | None = None) -> dict:
    """v246 (task_v246 item 4): the number the jobs/day cap uses + the jobs behind it + the Producer wake cap. Read only (root)."""
    import sqlite3
    import spend_caps as SC
    now = now or _now()
    st = SC.status()
    day0 = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    jobs = []
    try:
        db = sqlite3.connect(f"file:{CAP_QUEUE_DB}?mode=ro", uri=True, timeout=5)
        for jid, state, created, payload in db.execute(
                "select job_id, state, created_at, payload from jobs where created_at >= ? order by created_at", (day0.timestamp(),)):
            try:
                p = json.loads(payload or "{}")
            except ValueError:
                p = {}
            jobs.append({"job_id": jid, "state": state, "created_ict": datetime.fromtimestamp(created, timezone.utc).astimezone(ICT).strftime("%H:%M"),
                         "executor": p.get("executor") or "claude", "workstream": p.get("workstream") or p.get("kind")})
        db.close()
    except sqlite3.Error as exc:
        jobs = [{"error": str(exc)[:120]}]
    cfg = _load(Path(__file__).resolve().parent.parent / "state" / "wake_config.json", {}) or {}
    wi = (_load(Path(__file__).resolve().parent.parent / "state" / "wake_items.json", {}) or {}).get("bots") or {}
    pr = wi.get("producer") or {}
    today_ict = now.astimezone(ICT).date().isoformat()
    by = {}
    for j in jobs:
        if "error" not in j:
            k = f"{j['executor']}/{j.get('workstream') or '-'}"
            by[k] = by.get(k, 0) + 1
    return {"jobs_today": st.get("jobs_today"), "jobs_per_day": (st.get("caps") or {}).get("jobs_per_day"),
            "day_utc": day0.date().isoformat(), "window": f"since {day0.astimezone(ICT).strftime('%a %d %b %H:%M ICT')} (00:00 UTC)",
            "new_jobs": st.get("new_jobs"), "by_executor": by, "jobs": jobs[-12:],
            "producer_wakes": {"today": pr.get("wakes_today") if pr.get("wakes_day") == today_ict else 0,
                               "cap": ((cfg.get("caps") or {}).get("producer")), "day_ict": today_ict},
            "rule": CAP_RULE}


def build() -> dict:
    import problems as PB
    import auto_triage as AT
    errs = []

    def safe(name, fn, default):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            errs.append(f"{name}: {type(exc).__name__}: {str(exc)[:160]}")
            return default
    s = PB.summary("all")
    prod = safe("production", production_rows, [])
    tests = safe("tests", test_rows, [])
    counts = safe("counts", AT.counts, {"today": 0, "week": 0})
    answered = [PB.slim(p) | {"answer": p.get("answer")} for p in PB._read()["problems"]
                if p.get("answer") and str((p.get("answer") or {}).get("at_utc") or "") >= _iso(_now() - timedelta(days=7))]
    out = {"built_at": _iso(_now()), "built_ict": _now().astimezone(ICT).strftime("%Y-%m-%d %H:%M ICT"),
           "problems_revision": s.get("revision"), "policy": PB.policy().get("version"),
           "counts": {"ceo": (s["lists"].get("ceo") or {}).get("open_n", 0), "coo": (s["lists"].get("coo") or {}).get("open_n", 0),
                      "parked": sum(len(l.get("parked") or []) for l in s["lists"].values()), "auto_today": counts.get("today"),
                      "auto_week": counts.get("week")},
           "auto_handled": counts, "inbox": s["lists"], "answered": answered[-20:],
           "production": {"rows": prod, "next": next((r for r in prod if r.get("next")), None)},
           "tests": tests, "routines": routines().get("routines") or [],
           "accounts": safe("accounts", lambda: {k: __import__("account_stage").build()[k] for k in ("summary", "tiles", "as_of_ict")}, {}),
           "errors": errs}
    # v235: counts only (no item text) + the 5 newest Producer picks; read-only builders
    out["inbox_counts"] = safe("inbox", lambda: {o: __import__("inbox").summary_line(o) for o in ("ceo", "coo")}, {})
    out["producer_picks"] = safe("picks", lambda: __import__("producer_picks").compact(5, __import__("producer_picks").build(names={})), {})
    out["net_weekly"] = safe("net_weekly", lambda: __import__("net_weekly").compact(), {})   # v240 S4 (Mon 07:45 ICT read)
    out["caps"] = safe("caps", job_caps, {})   # v246 item 4: the count the jobs/day cap uses
    full = safe("production_batches", lambda: __import__("production_batches").build(), {})   # v247 Mon / Thu batches
    out["production_batches_full"] = full
    out["production_batches"] = ({"on": True, "as_of": full.get("as_of"), "rule": full.get("rule"),
                                  "batches": [{k: b.get(k) for k in ("id", "label", "window", "status", "reason", "progress", "counts_text",
                                                                     "split_text", "flags")} for b in full.get("batches") or []]}
                                 if full.get("on") else full)
    tmp = OUT.with_name("ops_summary.json.tmp")
    with builtins.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)
    return out


def read() -> dict:
    return _load(OUT, {}) or {}


def view(which: str = "all", since: str | None = None) -> dict:
    """Compact view for an agent: counts, next production, test summary, inbox for ceo / coo / all, auto-handled counts."""
    d = read()
    inbox = d.get("inbox") or {}
    if which in ("ceo", "coo"):
        inbox = {which: inbox.get(which) or {}}
    if since:
        inbox = {o: {**l, "open": [p for p in l.get("open") or [] if str(p.get("created_at") or "") >= since]} for o, l in inbox.items()}
    for l in inbox.values():
        l.pop("solved_recent", None)
    return {"built_ict": d.get("built_ict"), "policy": d.get("policy"), "counts": d.get("counts"), "next_production": (d.get("production") or {}).get("next"),
            "production": [{k: r.get(k) for k in ("id", "name", "cluster", "account", "reels_planned", "reels_posted", "prepare_day", "post_day",
                                                   "post_est", "read_day", "read_est", "status", "why", "note")} for r in (d.get("production") or {}).get("rows") or []],
            "tests": [{k: t.get(k) for k in ("name", "account", "stage", "status", "decide_at")} for t in d.get("tests") or []][:8],
            "inbox": inbox, "answered": [{k: a.get(k) for k in ("id", "title", "raised_by", "answer")} for a in d.get("answered") or []][-8:],
            "auto_handled": {k: (d.get("auto_handled") or {}).get(k) for k in ("today", "week", "today_by")},
            "inbox_counts": d.get("inbox_counts"), "producer_picks": d.get("producer_picks"), "net_weekly": d.get("net_weekly"),
            "caps": d.get("caps"), "production_batches": d.get("production_batches")}


def _write(path: Path, d: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with builtins.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


PROD_STATUS = ("planned", "preparing", "posted", "read", "blocked")


def set_production(test_id: str, *, by: str, status: str | None = None, note: str | None = None) -> dict:
    """An agent's status / note on a Production row (shown as the agent's note; the row's data stays from the records)."""
    import fcntl
    if status and status not in PROD_STATUS:
        raise ValueError("status must be one of " + ", ".join(PROD_STATUS))
    if not (status or note):
        raise ValueError("give a status or a note")
    with builtins.open(STATE / ".ops_state.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load(OPS, {}) or {}
        row = d.setdefault("production", {}).setdefault(test_id, {})
        row.update({k: v for k, v in (("status", status), ("note", (note or "")[:300] or None)) if v is not None})
        row.update(by=by, at=_iso(_now()))
        _write(OPS, d)
    return {"test_id": test_id, **row}


def set_routine(*, bot: str, routine: str, by: str, times_ict=None, every_min=None, paused=None, note: str = "") -> dict:
    """The real schedule of a Grok routine (the routines live on the Grok side; the Chief of Staff records them here)."""
    import fcntl
    if times_ict and not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in times_ict):
        raise ValueError("times_ict must be HH:MM (ICT)")
    with builtins.open(STATE / ".ops_state.lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load(ROUTINES, {"routines": []}) or {"routines": []}
        rs = [r for r in d.get("routines") or [] if not (r.get("bot") == bot and r.get("routine") == routine)]
        row = {"bot": bot, "routine": routine[:80], "times_ict": list(times_ict or []), "every_min": every_min, "paused": bool(paused),
               "note": note[:200], "source": by, "at": _iso(_now())}
        d["routines"] = rs + [row]
        _write(ROUTINES, d)
    return row


if __name__ == "__main__":
    print(json.dumps(build() if (len(sys.argv) > 1 and sys.argv[1] == "build") else view(*(sys.argv[1:2] or ["all"])), indent=1, ensure_ascii=False, default=str)[:6000])
