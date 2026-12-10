"""change_log (loop-1110 Phase 5): every change gets ONE number that judges it, and a date to read it.

Vincent 2026-11-10: "make them antifragile". The mentor's rule (read from the PDFs): change one thing, write down the number
that judges it, read it only after enough inputs, and if it did worse go back. Until now changes were shipped and never
judged: one week of lessons on record.

add(what, metric, days, by)   records the change with the metric's value right now as its baseline.
judge()                       at the read date compares the metric with the baseline: helped / did not help / too few to tell.
                              Called hourly by core/back_plan; a verdict is written once and never rewritten.
A "did not help" stays listed (stuck_watch shows it) until someone marks it handled: undo it, or try another way.
Metrics come from records that already exist (no second home): see METRICS. Read-only except state/change_log.json."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("CL_STATE_DIR") or ROOT / "state")
STORE = STATE / "change_log.json"
MIN_MOVE_PCT = 10   # TARGET: a metric must move at least this much (relative) to count as helped or hurt; less = "no clear change"


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _sw():
    return _load(STATE / "stuck_watch.json", {}) or {}


def _bp(stage):
    return next((r for r in (_load(STATE / "back_plan.json", {}) or {}).get("rows") or [] if r.get("stage") == stage), {})


# key: (label, higher is better, reader -> (value, sample) ; sample = how many inputs the value rests on, None = not applicable, min sample)
METRICS = {
    "job_yield_pct": ("Reel jobs finished, % of ended (48 h)", True, lambda: ((_sw().get("job_outcomes") or {}).get("yield_pct"), (_sw().get("job_outcomes") or {}).get("ended")), 20),
    "asks_not_moving": ("Asks to bots not moving", False, lambda: (len([a for a in _sw().get("asks") or [] if a.get("kind") != "bot answered failed" and not a.get("waits_on_person")])
                                                                   if _sw().get("asks") is not None else None, None), None),
    # NOT here on purpose: "Reels made / posted this week" reset each Monday and only grow inside a week, so a later read
    # always looks like a win. Judge the factory by job_yield_pct; judge output week against week by hand until a
    # per-day count exists.
    "views_per_reel": ("Views per Reel (median, 30 days)", True, lambda: (_bp("views").get("have"), None), None),
    "link_visits": ("Bridge link visits, 7 days", True, lambda: (_bp("link_visits").get("have"), None), None),
    "sources_weeks": ("Weeks of sources, thinnest cluster", True, lambda: (_bp("sources").get("have"), None), None),
    # goal-loop-1111: a ROLLING 7-day count (job_failures.funnel), so it does not reset on Monday like the weekly counters above
    "reels_posted_7d": ("Reels posted, rolling 7 days", True, lambda: ((__import__("job_failures").funnel() or {}).get("posted"),
                                                                       (__import__("job_failures").funnel() or {}).get("started")), None),
}


def read(metric: str):
    m = METRICS.get(metric)
    if not m:
        return None, None
    try:
        return m[2]()
    except Exception:  # noqa: BLE001
        return None, None


def _save(d: dict, store: Path | None = None) -> None:
    store = store or STORE
    tmp = store.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, store)


def _lock(store: Path):
    """AUDIT_ENG fixes3 #4 (Nov 30): one writer at a time (add and judge both read-modify-write the file)."""
    import fcntl
    store.parent.mkdir(parents=True, exist_ok=True)
    fh = open(store.with_name("." + store.name + ".lock"), "a+")
    fcntl.flock(fh, fcntl.LOCK_EX)
    return fh


def _iso(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def add(what: str, metric: str | None, days: int, by: str, now: datetime | None = None, key: str | None = None,
        at: str | None = None, store: Path | None = None) -> dict:
    """Record one change. AUDIT_ENG fixes3 #4 (Nov 30): metric None = no number named yet (the row says so and is judged "cannot tell"); at = the
    change's own time for a backfilled row, which then carries no baseline (never today's value presented as the old one);
    store = the change log next to the caller's own state (tests: their temp dir). Same key twice = nothing added."""
    if metric is not None and metric not in METRICS:
        return {"ok": False, "error": "unknown metric: " + str(metric) + " (one of " + ", ".join(METRICS) + ")"}
    store = Path(store) if store else STORE
    when = _iso(at) if at else None
    if at and when is None:
        return {"ok": False, "error": f"unreadable time: {at!r}"}
    now = when or now or datetime.now(timezone.utc)
    fh = _lock(store)
    try:
        d = _load(store, {"changes": []}) or {"changes": []}
        d.setdefault("changes", [])
        key = key or (what[:60] + "|" + str(metric))
        if any(c.get("key") == key for c in d["changes"]):
            return {"ok": True, "already": True}
        v, n = read(metric) if (metric and not when) else (None, None)
        row = {"key": key, "what": what[:200], "metric": metric, "by": by[:60], "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "baseline": v, "baseline_sample": n, "read_on": (now + timedelta(days=int(days))).strftime("%Y-%m-%dT%H:%M:%SZ"), "verdict": None}
        if when:
            row["baseline_note"] = "not recorded at the time (backfilled " + datetime.now(timezone.utc).strftime("%Y-%m-%d") + ")"
        if metric is None:
            row["metric_note"] = "no number named yet: this change cannot be judged until one is named"
        d["changes"].append(row)
        _save(d, store)
    finally:
        fh.close()
    return {"ok": True, "baseline": v}


# AUDIT_ENG fixes3 #4 (Nov 30): which existing number judges a fix in each ledger part (None = no number fits yet; said on the row, never guessed)
PART_METRIC = {"job draft and render": "job_yield_pct", "hand-off and rescue": "job_yield_pct", "slot cards": "job_yield_pct",
               "autopost and posting": "reels_posted_7d", "pre-post checks": "reels_posted_7d", "review queue": "reels_posted_7d",
               "creator feed": "sources_weeks", "source supply": "sources_weeks"}
FIX_READ_DAYS = 14     # DEFAULT: a fix is read two weeks after it went in
SCOPE_READ_DAYS = 14   # DEFAULT: an autopilot scope change is read two weeks after it went in
SCOPE_METRIC = "reels_posted_7d"   # what the autopilot is for: Reels going out


def fix_row(e: dict, store: Path, backfill: bool = False) -> dict:
    """One fix-ledger entry -> one change row (key eng:<fix id>)."""
    return add(f"fix {e.get('id')} ({e.get('part')}, {e.get('fault_class') or 'fix'}): {e.get('what_changed') or ''}",
               PART_METRIC.get(e.get("part")), FIX_READ_DAYS, str(e.get("by") or "?"), key=f"eng:{e.get('id')}",
               at=e.get("at") if backfill else None, store=store)


def scope_row(r: dict, store: Path, backfill: bool = False) -> dict:
    """One autopilot scope log line -> one change row (key scope:<at>:<model>:<stage>)."""
    return add(f"autopilot scope {r.get('model')} {r.get('stage')}: {r.get('was')} -> {r.get('now')}"
               + (f" (override: {r.get('override')})" if r.get("override") else ""), SCOPE_METRIC, SCOPE_READ_DAYS, str(r.get("by") or "?"),
               key=f"scope:{r.get('at')}:{r.get('model')}:{r.get('stage')}", at=r.get("at") if backfill else None, store=store)


def backfill(state_dir: Path | None = None) -> dict:
    """AUDIT_ENG fixes3 #4 (Nov 30): add the change rows the ledger and the scope log hold but the change log does not. Sources are read only; the change
    log is only appended to; a re-run adds nothing (keys)."""
    sd = Path(state_dir) if state_dir else STATE
    store = sd / "change_log.json"
    led = _load(sd / "eng_ledger.json", {}) or {}
    scope = _load(sd / "autopilot_scope.json", {}) or {}
    added = already = failed = 0
    errors = []
    for src, rows, fn in (("ledger", led.get("fixes") or [], fix_row), ("scope", scope.get("log") or [], scope_row)):
        for r in rows:
            if not isinstance(r, dict):
                continue
            res = fn(r, store, backfill=True)
            if res.get("already"):
                already += 1
            elif res.get("ok"):
                added += 1
            else:
                failed += 1
                errors.append(f"{src} {r.get('id') or r.get('at')}: {res.get('error')}")
    return {"added": added, "already": already, "failed": failed, "errors": errors[:10]}


def verdict(base, now_v, higher: bool, sample, min_sample) -> str:
    if base is None or now_v is None:
        return "cannot tell (number not readable)"
    if min_sample and (sample is None or sample < min_sample):
        return f"too few to tell ({sample} of {min_sample} needed)"
    move = (now_v - base) if higher else (base - now_v)
    rel = abs(now_v - base) / abs(base) * 100 if base else (100 if now_v != base else 0)
    if rel < MIN_MOVE_PCT:
        return "no clear change"
    return "helped" if move > 0 else "did not help"


def judge(now: datetime | None = None) -> list[dict]:
    fh = _lock(STORE)   # AUDIT_ENG fixes3 #4 (Nov 30): never interleaves with add()
    try:
        return _judge(now)
    finally:
        fh.close()


def _judge(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    d = _load(STORE, None)
    if not d:
        return []
    out = []
    for c in d.get("changes") or []:
        if c.get("verdict"):
            continue
        try:
            due = datetime.fromisoformat(str(c.get("read_on")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now < due:
            continue
        label, higher, _r, min_n = METRICS.get(c.get("metric"), ("?", True, None, None))
        v, n = read(c.get("metric"))
        vd = verdict(c.get("baseline"), v, higher, n, min_n)
        if vd.startswith("too few") and now < due + timedelta(days=7):
            continue   # wait for more inputs, up to a week past the date
        c.update(verdict=vd, value_at_read=v, judged_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        out.append(dict(c))
    if out:
        _save(d)
    return out


def open_lines() -> list[dict]:
    """For the STUCK box: changes judged 'did not help' that nobody has handled."""
    d = _load(STORE, {}) or {}
    return [{"title": "A change did not help: " + str(c.get("what"))[:110],
             "detail": f"{METRICS.get(c.get('metric'), ('?',))[0]}: {c.get('baseline')} before, {c.get('value_at_read')} after. Undo it or try another way, then mark it handled."}
            for c in d.get("changes") or [] if c.get("verdict") == "did not help" and not c.get("handled")][:3]
