"""Live Autopilot dashboard: "How are the agents holding up?" (owner 2026-10-26, brief autopilot_dashboard_brief.md).

OBSERVE-ONLY. Every source is read from files, the bridge DB (read-only) or side-effect-free module functions, and every
module call runs inside a per-thread write blocker: a file write, rename, delete, subprocess or network call attempted by a
source while the dashboard reads it is refused and reported as "side effect blocked", never performed. The only files this
module writes are its own: state/dash_history.jsonl (one line a minute) and state/pixel_reader_ingest.json (the PC push).
Never read: state/autopilot_slack.json, /etc/holefm-health.json, the reels-dash unit's credentials, bearer tokens, proxy
credentials, fan chats, the reader config's LAN address.

Colours come only from the thresholds in the brief (section 2 of autopilot_dashboard_brief.md). Times are UTC ISO here; the
page shows them in ICT (UTC+7)."""
from __future__ import annotations

import builtins
import copy
import hmac
import io
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
QUEUE = "/var/lib/dot-bridge/queue.sqlite"
CAPS = Path("/var/lib/hfm-spend/caps.json")
REFUSALS = Path("/var/lib/hfm-spend/refusals.jsonl")
HEALTH = Path("/var/lib/holefm-health/status.json")
INGEST = STATE / "pixel_reader_ingest.json"
HISTORY = STATE / "dash_history.jsonl"
INGEST_TOKEN = Path("/etc/hfm-dash/ingest.token")
UTC = timezone.utc
BOTS = ("chief", "strategist", "producer", "publisher", "analyst", "growth")
G, Y, R, GREY = "green", "yellow", "red", "grey"
RANK = {GREY: 0, G: 1, Y: 2, R: 3}

TIMERS = [  # unit, what, schedule, rule
    ("reels-autoloop", "Hourly planner (autoloop.py)", "hourly :35", "result"),
    ("reels-autopilot-relay", "Outbox to Slack (autoloop --relay)", "every 5 min", "result"),
    ("reels-auto-tests", "Qualification / Stage A cards (auto_tests)", "hourly :20", "soft"),
    ("hfm-spend-caps", "Spend snapshot (spend_caps --write)", "every minute", "result"),
    ("reels-reel-post", "Post queue (reel_post.run_queue)", "every minute", "result"),
    ("reels-mcp-jobs", "MCP jobs (zernio sync / assign / cleanup)", "every minute :30", "soft"),
    ("reels-stacked-link", "Stacked links", "every minute", "result"),
    ("reels-adspower-post", "Facebook poster (trials only)", "every 5 min", "result"),
    ("holefm-health", "Health checker", "every 5 min", "result"),
    ("reels-source-fetch", "Source Reels download", "every 10 min", "result"),
    ("reels-read-sync", "Zernio numbers into reads", "hourly", "result"),
    ("hfm-read-sync@7cd6a23a", "Zernio reads (tenant)", "hourly", "result"),
    ("reels-media-scan", "Media cleanup scan", "daily 04:30 CET", "soft"),
    ("hole-mcp-weekly-digest", "Weekly digest", "Mon 09:05 CET", "soft"),
    ("hfm-provision", "Provisioning", "every 2 min", "result"),
    ("prompt-editor", "Prompt editor", "every minute", "result"),
]
SERVICES = ["dot-bridge", "dot-reels-worker", "reels-dash", "hole-mcp", "hole-mcp-write-authorize", "hole-mcp-write-marketing",
            "hole-mcp-write-self", "holeai", "holeai-stacked-read", "hfm-marketing@7cd6a23a", "adspower", "caddy",
            "bridge-linkpage", "transcendence"]


# ---------------------------------------------------------------- time helpers
def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _ts(v) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), UTC)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def _age_h(v) -> float | None:
    d = _ts(v)
    return round((_now() - d).total_seconds() / 3600, 2) if d else None


def _worst(*cs) -> str:
    cs = [c for c in cs if c]
    return max(cs, key=lambda c: RANK[c]) if cs else GREY


# ---------------------------------------------------------------- the write blocker
class SideEffect(RuntimeError):
    pass


_tl = threading.local()
_orig: dict = {}
_install_lock = threading.Lock()
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def _on() -> bool:
    return bool(getattr(_tl, "on", False))


def _install():
    with _install_lock:
        if _orig:
            return
        import shutil
        import socket
        import urllib.request
        _orig.update(open=builtins.open, io_open=io.open, os_open=os.open, replace=os.replace, rename=os.rename,
                     remove=os.remove, unlink=os.unlink, rmdir=os.rmdir, makedirs=os.makedirs, mkdir=os.mkdir,
                     popen=subprocess.Popen.__init__, urlopen=urllib.request.urlopen, connect=sqlite3.connect,
                     sock_connect=socket.socket.connect, move=shutil.move, rmtree=shutil.rmtree)

        def _lockfile(f) -> bool:  # opening an existing lock file (fcntl) is how reads share state safely
            try:
                p = Path(os.fspath(f))
                return p.name.endswith(".lock") and p.exists()
            except TypeError:
                return False

        def open_(file, mode="r", *a, **k):
            if _on() and any(c in str(mode) for c in "wax+") and not _lockfile(file):
                raise SideEffect(f"write to {file}")
            return _orig["open"](file, mode, *a, **k)

        def os_open(path, flags, *a, **k):
            if _on() and flags & _WRITE_FLAGS and not _lockfile(path):
                raise SideEffect(f"write to {path}")
            return _orig["os_open"](path, flags, *a, **k)

        def block(name):
            def f(*a, **k):
                if _on():
                    if name in ("makedirs", "mkdir") and a and Path(os.fspath(a[0])).is_dir():
                        return None  # an existing folder: a no-op, not a write
                    raise SideEffect(f"{name} {a[0] if a else ''}")
                return _orig[name](*a, **k)
            return f

        def popen(self, *a, **k):
            if _on():
                raise SideEffect("subprocess " + str(a[0] if a else k.get("args"))[:80])
            return _orig["popen"](self, *a, **k)

        def connect(database, *a, **k):
            if _on() and isinstance(database, (str, Path)) and not str(database).startswith("file:") and str(database) != ":memory:":
                return _orig["connect"](f"file:{database}?mode=ro", *a, uri=True, **{x: y for x, y in k.items() if x != "uri"})
            if _on() and isinstance(database, str) and database.startswith("file:") and "mode=ro" not in database:
                raise SideEffect(f"sqlite write handle {database}")
            return _orig["connect"](database, *a, **k)

        def sock_connect(self, address):
            if _on() and not (isinstance(address, str) or (isinstance(address, tuple) and str(address[0]) in ("127.0.0.1", "localhost", "::1"))):
                raise SideEffect(f"network {address}")
            return _orig["sock_connect"](self, address)

        builtins.open = open_
        io.open = open_
        os.open = os_open
        for n in ("replace", "rename", "remove", "unlink", "rmdir", "makedirs", "mkdir"):
            setattr(os, n, block(n))
        shutil.move = block("move")
        shutil.rmtree = block("rmtree")
        subprocess.Popen.__init__ = popen
        sqlite3.connect = connect
        socket.socket.connect = sock_connect


def guarded(label: str, fn, *a, **k):
    """Run one source with writes, subprocesses and outside network refused. Returns (value, error)."""
    _install()
    _tl.on = True
    try:
        return fn(*a, **k), None
    except SideEffect as exc:
        return None, f"side effect blocked in {label}: {exc}"
    except Exception as exc:
        return None, f"{label}: {type(exc).__name__}: {str(exc)[:200]}"
    finally:
        _tl.on = False


def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _tail_jsonl(p: Path, n: int = 50) -> list:
    try:
        lines = Path(p).read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


_SECRET_KEY = re.compile(r"token|secret|password|passwd|api.?key|cookie|authorization|bearer|chat_id|webhook|credential|last_addr", re.I)


def redact(v):
    if isinstance(v, dict):
        return {k: ("[hidden]" if _SECRET_KEY.search(str(k)) else redact(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [redact(x) for x in v]
    if isinstance(v, str):
        v = re.sub(r"https://hooks\.slack\.com/\S+", "[hidden]", v)
        v = re.sub(r"\b(?:hfm_|hd_|sk-|xox[abp]-)[A-Za-z0-9_-]{16,}\b", "[hidden]", v)
        v = re.sub(r"\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?::\d+)?\b", "[lan]", v)
    return v


# ---------------------------------------------------------------- sources
def src_autopilot():
    import autoloop as AL
    st, err = guarded("autopilot status", AL.status)
    raw = _read_json(STATE / "autoloop.json", {}) or {}
    return st or {}, err, raw


def src_caps():
    import spend_caps as SC
    c, err = guarded("spend caps", SC.status)
    if c is None:
        raw = _read_json(CAPS, None) or {}
        c = {"snapshot_at": raw.get("at"), "error": err}
    return c, _tail_jsonl(REFUSALS, 30)


def src_health():
    h = _read_json(HEALTH, None)
    return redact(h) if h else None


def _systemctl_show(unit: str, props: list[str]) -> dict:
    try:
        out = subprocess.run(["systemctl", "show", unit, *[f"-p{p}" for p in props]], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return {}
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def _usec(v: str | None) -> datetime | None:
    try:
        n = int(v or 0)
        return datetime.fromtimestamp(n / 1e6, UTC) if n > 0 else None
    except ValueError:
        return None


def src_systemd():
    timers = []
    for unit, what, sched, rule in TIMERS:
        s = _systemctl_show(unit + ".service", ["Result", "ExecMainStatus", "ExecMainExitTimestampMonotonic", "ActiveState", "LoadState"])
        t = _systemctl_show(unit + ".timer", ["LastTriggerUSec", "NextElapseUSecRealtime", "ActiveState"])
        exists = s.get("LoadState") == "loaded"
        timers.append({"unit": unit, "what": what, "schedule": sched, "rule": rule, "exists": exists,
                       "result": s.get("Result"), "status": s.get("ExecMainStatus"), "active": s.get("ActiveState"),
                       "timer_active": t.get("ActiveState"), "last_trigger": _iso(_usec(t.get("LastTriggerUSec"))),
                       "next": _iso(_usec(t.get("NextElapseUSecRealtime")))})
    services = []
    for unit in SERVICES:
        s = _systemctl_show(unit + ".service", ["ActiveState", "SubState", "LoadState", "NRestarts"])
        services.append({"unit": unit, "active": s.get("ActiveState"), "sub": s.get("SubState"),
                         "loaded": s.get("LoadState") == "loaded", "restarts": s.get("NRestarts")})
    try:
        j = subprocess.run(["journalctl", "-u", "reels-autoloop", "--since", "-24h", "-o", "cat", "--no-pager"],
                           capture_output=True, text=True, timeout=15).stdout
        tracebacks = j.count("Traceback (most recent call last)")
        last_tb = j[j.rfind("Traceback"):][:600] if tracebacks else None
    except Exception:
        tracebacks, last_tb = None, None
    return {"timers": timers, "services": services, "autoloop_tracebacks_24h": tracebacks,
            "autoloop_last_traceback": redact(last_tb) if last_tb else None}


def _bridge():
    return sqlite3.connect(f"file:{QUEUE}?mode=ro", uri=True, timeout=5)


_BR = {"at": 0.0, "v": None}
_BR_LOCK = __import__("threading").Lock()
BRIDGE_TTL_S = 20


def src_bridge(since_epoch: float | None = None):
    """[PC Claude 2026-11-07, dashboard speed] One shared bridge read every BRIDGE_TTL_S seconds (single flight); each caller
    gets its own copy. With since_epoch (the Live log) it reads fresh as before."""
    import copy
    if since_epoch is not None:
        return _src_bridge_uncached(since_epoch)
    if _BR["v"] is not None and time.time() - _BR["at"] < BRIDGE_TTL_S:
        return copy.deepcopy(_BR["v"])
    with _BR_LOCK:
        if _BR["v"] is None or time.time() - _BR["at"] >= BRIDGE_TTL_S:
            v = _src_bridge_uncached(None)
            if not v.get("error") or _BR["v"] is None:
                _BR.update(at=time.time(), v=v)
            else:
                _BR["at"] = time.time() - BRIDGE_TTL_S + 5   # a failed read keeps the last good one, retried in 5 s
        return copy.deepcopy(_BR["v"])


def _src_bridge_uncached(since_epoch: float | None = None):
    out = {"jobs": [], "pcs": [], "counts": {}, "lifetime": {}, "failures_7d": {}, "spent_today_usd": None, "error": None}
    try:
        db = _bridge()
        db.row_factory = sqlite3.Row
        now = time.time()
        midnight = now - now % 86400
        cols = {r[1] for r in db.execute("pragma table_info(jobs)")}
        for r in db.execute("select pc_id, label, last_seen from pcs"):
            out["pcs"].append({"pc": r["pc_id"], "label": r["label"], "last_seen": _iso(_ts(r["last_seen"])),
                               "online": bool(r["last_seen"]) and now - float(r["last_seen"]) <= 90})
        out["lifetime"] = {r[0]: r[1] for r in db.execute("select state, count(*) from jobs group by state")}
        sel = ["job_id", "task_id", "target_pc", "owner", "state", "created_at", "updated_at", "attempts", "result", "archived_at", "mode", "lease_until"]
        sel = [c for c in sel if c in cols]
        rows = db.execute(f"select {','.join(sel)} from jobs where (archived_at is null or archived_at=0 or archived_at>?) "
                          f"or updated_at>? or created_at>? order by updated_at desc limit 60",
                          (midnight, since_epoch or midnight, midnight)).fetchall()
        for r in rows:
            j = dict(r)
            jid = j["job_id"]
            last = db.execute("select id, ts, kind, data from events where job_id=? order by id desc limit 1", (jid,)).fetchone()
            stage = db.execute("select data from events where job_id=? and kind in ('stage','gate','progress') order by id desc limit 1", (jid,)).fetchone()
            gates = [dict(g) for g in db.execute("select ec_id, gate, decision, ts from gates where job_id=? order by ts", (jid,))]
            cost = 0.0
            for (d,) in db.execute("select data from events where job_id=? and kind='stage'", (jid,)):
                try:
                    cost += float((json.loads(d).get("variables") or {}).get("cost_usd") or 0)
                except (ValueError, TypeError, AttributeError):
                    pass
            try:
                res = json.loads(j.get("result") or "null")
            except ValueError:
                res = {"reason": str(j.get("result"))[:80]}
            stage_txt = None
            if stage:
                try:
                    sd = json.loads(stage[0] or "{}")
                    stage_txt = sd.get("stage") or sd.get("gate") or sd.get("message")
                except ValueError:
                    pass
            out["jobs"].append({"job_id": jid, "task_id": j.get("task_id"), "target_pc": j.get("target_pc"), "state": j.get("state"),
                                "mode": j.get("mode"), "attempts": j.get("attempts"), "created_at": _iso(_ts(j.get("created_at"))),
                                "updated_at": _iso(_ts(j.get("updated_at"))), "stage": redact(str(stage_txt))[:120] if stage_txt else None,
                                "last_event": {"id": last["id"], "kind": last["kind"], "at": _iso(_ts(last["ts"]))} if last else None,
                                "gates": gates, "cost_usd": round(cost, 2),
                                "result": {"reason": (res or {}).get("reason"), "details": redact(str((res or {}).get("details") or ""))[:240]} if res else None})
        out["counts"] = {}
        for j in out["jobs"]:
            if (_ts(j["updated_at"]) or _now()) >= datetime.fromtimestamp(midnight, UTC):
                out["counts"][j["state"]] = out["counts"].get(j["state"], 0) + 1
        week = now - 7 * 86400
        for (res,) in db.execute("select result from jobs where state in ('failed','blocked') and updated_at>?", (week,)):
            try:
                reason = (json.loads(res or "null") or {}).get("reason") or "unknown"
            except ValueError:
                reason = "unknown"
            out["failures_7d"][reason] = out["failures_7d"].get(reason, 0) + 1
        spent = 0.0
        for (d,) in db.execute("select data from events where kind='stage' and ts>=?", (midnight,)):
            try:
                spent += float((json.loads(d).get("variables") or {}).get("cost_usd") or 0)
            except (ValueError, TypeError, AttributeError):
                pass
        out["spent_today_usd"] = round(spent, 2)
        last_fail = [r[0] for r in db.execute("select state from jobs where state in ('completed','failed','cancelled','blocked') "
                                               "order by updated_at desc limit 3")]
        out["last3_finished"] = last_fail
        db.close()
    except sqlite3.Error as exc:
        out["error"] = f"bridge DB unreadable: {exc}"
    return out


def src_events(after: int = 0, limit: int = 200):
    try:
        db = _bridge()
        rows = db.execute("select id, job_id, ts, kind, data from events where id>? order by id limit ?", (int(after), int(limit))).fetchall()
        db.close()
    except sqlite3.Error as exc:
        return {"events": [], "error": str(exc)}
    ev = []
    for i, jid, ts, kind, data in rows:
        try:
            d = json.loads(data or "{}")
        except ValueError:
            d = {}
        msg = d.get("message") or d.get("stage") or d.get("gate") or d.get("reason") or ""
        ev.append({"id": i, "job_id": jid, "at": _iso(_ts(ts)), "kind": kind, "message": redact(str(msg))[:200]})
    return {"events": ev, "last_id": ev[-1]["id"] if ev else int(after)}


def src_tests():
    import funnels as F
    import reel_schedule as RS
    import state as S
    import test_timeline as TT
    tl, err = guarded("test timeline", TT.view)
    items = (tl or {}).get("items") or []
    out = []
    for it in items:
        row = {k: it.get(k) for k in ("id", "stage", "status", "account", "published", "total", "decide_at", "next", "reason", "name", "cluster")}
        row["read_hours"] = ((it.get("durations") or {}).get("read_hours"))
        if it.get("status") in ("posting", "reading", "planned") and str(it.get("id", "")).startswith("camp_"):
            def one(tid=it.get("id")):
                camp = S.get_campaign(tid)
                if not camp:
                    return None
                gate = RS.qualification_test_decision(camp) if camp.get("ofm_stage") == "account_qualification" else F.evaluate_campaign(camp)
                return {"summary": RS.read_summary(camp), "gate": gate}
            r, e = guarded(f"read context {it.get('id')}", one)
            if r:
                sm, gt = r["summary"] or {}, r["gate"] or {}
                row["summary"] = {k: sm.get(k) for k in ("usr", "combined_reach", "pvr", "pvr_reels", "rows_posted", "rows_scored",
                                                          "missing_us", "due_manual", "usr_target", "reach_floor", "min_views", "low_views", "counting_reels", "decision", "decision_at")}
                row["row_needs"] = [{k: n.get(k) for k in ("n", "state", "manual", "age_hours")} for n in (sm.get("row_needs") or [])]
                row["gate"] = {k: gt.get(k) for k in ("gate_status", "evidence_result", "next_action", "first_failed_kpi", "reason", "missing", "required")}
            if e:
                row["error"] = e
        out.append(row)
    return {"tests": out, "week": (tl or {}).get("week"), "error": err}


def src_goals():
    import goals as GO
    v, err = guarded("goals cache", GO.cached_view)
    okrs = None
    try:
        okrs = (_read_json(STATE / "goals.json", {}) or {}).get("okrs")
    except Exception:
        pass
    return v, okrs, err


def src_tasks():
    import operating_state as OS
    import state as S
    import work_planning as WP

    def build():
        with S.campaigns_lock():
            snap = OS.build(include_work_plan=False)
        return WP.view(include_all=True, rules={k: snap.get(k) for k in ("tasks", "accounts", "tests", "reads", "generated_at")})
    return guarded("weekly tasks", build)


def src_tracking():
    import tracking_check as TC
    return guarded("tracking check", TC.check)


def src_research():
    import research_workspace as RW
    return guarded("research workspace", RW.snapshot)


def src_posts():
    return (_read_json(STATE / "reel_posts.json", {"posts": []}) or {}).get("posts") or []


def src_ingest():
    return _read_json(INGEST, None)


# ---------------------------------------------------------------- panels
_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


def _cached(key: str, ttl: float, fn):
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), val)
    return val


def panel_planner(st, raw, sysd):
    mode = st.get("mode")
    pol = st.get("policy") or {}
    signed = bool((pol.get("signed") or {}).get("at"))
    age_min = (_age_h(raw.get("last_run") or st.get("last_run")) or 9e9) * 60
    unit = next((t for t in sysd["timers"] if t["unit"] == "reels-autoloop"), {})
    alerts = st.get("alerts") or []
    crit = [a for a in alerts if a.get("level") == "critical"]
    action_errors = [a for a in (st.get("actions") or []) if a.get("error")]
    reasons = []
    c = G
    if age_min > 150:
        c, _ = R, reasons.append(f"last run {age_min:.0f} min ago (2 runs missed)")
    elif age_min > 75:
        c, _ = Y, reasons.append(f"last run {age_min:.0f} min ago")
    if unit.get("result") not in (None, "success"):
        c, _ = R, reasons.append(f"reels-autoloop Result={unit.get('result')}")
    if sysd.get("autoloop_tracebacks_24h"):
        c, _ = R, reasons.append(f"{sysd['autoloop_tracebacks_24h']} crash(es) in 24 h")
    if crit:
        c, _ = R, reasons.append(f"{len(crit)} critical alert(s)")
    if signed and mode == "preview":
        c, _ = R, reasons.append("rules signed but planner in preview")
    if c == G and ([a for a in alerts if a.get("level") != "critical"] or action_errors):
        c, _ = Y, reasons.append("warnings or action errors")
    am = st.get("autopilot_mode") or {}
    return {"colour": c, "reason": "; ".join(reasons) or "running on time", "last_activity": raw.get("last_run"),
            "mode": mode, "autopilot_on": bool(am.get("on")), "signed_at": (pol.get("signed") or {}).get("at"),
            "next_run": unit.get("next"), "actions": (st.get("actions") or [])[:30], "would": st.get("would") or [],
            "crash": sysd.get("autoloop_last_traceback"), "open_items": len([e for e in st.get("exceptions") or [] if e.get("status") == "open"])}


def panel_spend(st, caps, refusals):
    c, reasons = G, []
    if not caps:
        return {"colour": GREY, "reason": "no spend snapshot", "caps": None}
    caps_v = caps.get("caps") or {}
    snap_age = (_now() - (_ts(caps.get("snapshot_at")) or _now() - timedelta(days=1))).total_seconds()
    day, mon, jobs = caps.get("today_usd") or 0, caps.get("month_usd") or 0, caps.get("jobs_today") or 0
    dcap, mcap, jcap = caps_v.get("daily_usd") or 0, caps_v.get("monthly_usd") or 0, caps_v.get("jobs_per_day") or 0
    frac = [x for x in ((day / dcap) if dcap else 0, (mon / mcap) if mcap else 0, (jobs / jcap) if jcap else 0)]
    today_refusals = [r for r in refusals if str(r.get("at") or r.get("ts") or "")[:10] == _now().strftime("%Y-%m-%d")]
    alert_ids = {a.get("id") for a in st.get("alerts") or []}
    if snap_age > 900:
        c, _ = R, reasons.append("caps stale: new jobs refused")
    if caps.get("blocked") or str(caps.get("new_jobs") or "").startswith("refused") or max(frac) >= 1:
        c, _ = R, reasons.append("a cap is reached: new jobs blocked")
    if alert_ids & {"spend_cap", "tools_cap", "pause_failed", "scale_margin"}:
        c, _ = R, reasons.append(", ".join(sorted(alert_ids & {"spend_cap", "tools_cap", "pause_failed", "scale_margin"})))
    if c == G and (max(frac) >= 0.7 or snap_age > 120 or today_refusals):
        c, _ = Y, reasons.append("near a cap, snapshot aging or a refusal today")
    m = st.get("money") or {}
    return {"colour": c, "reason": "; ".join(reasons) or "under every cap", "last_activity": caps.get("snapshot_at"),
            "caps": {"day_usd": day, "day_cap": dcap, "month_usd": mon, "month_cap": mcap, "jobs_today": jobs, "jobs_cap": jcap,
                     "new_jobs": caps.get("new_jobs"), "blocked": caps.get("blocked"), "snapshot_age_s": round(snap_age),
                     "kling": redact(caps.get("kling")), "signed": caps.get("signed")},
            "refusals": refusals[-15:][::-1],
            "money": {k: m.get(k) for k in ("net", "generation", "fixed_total", "direct_cost", "margin_pct", "cost_per_net", "profit", "month")},
            "scale": m.get("scale"), "rules_text": {k: ((st.get("policy") or {}).get("text") or {}).get(k) for k in ("R4", "R7")}}


def panel_bridge(st, br, tests):
    c, reasons = G, []
    now = _now()
    running = [j for j in br["jobs"] if j["state"] in ("claimed", "running")]
    for j in running:
        age = (now - (_ts((j.get("last_event") or {}).get("at")) or now)).total_seconds() / 60
        if age >= 120:
            c, _ = R, reasons.append(f"{j['job_id']} no progress {age:.0f} min")
        elif age > 30:
            c = _worst(c, Y); reasons.append(f"{j['job_id']} quiet {age:.0f} min")
    if br.get("last3_finished") and len(br["last3_finished"]) == 3 and all(s == "failed" for s in br["last3_finished"]):
        c, _ = R, reasons.append("3 failed in a row")
    alert_ids = {a.get("id") for a in st.get("alerts") or []}
    for a in ("no_jobs", "failed_streak", "worker_down"):
        if a in alert_ids:
            c, _ = R, reasons.append(a)
    day_ago = now - timedelta(hours=24)
    bad = [j for j in br["jobs"] if (j.get("result") or {}).get("reason") in ("agent_unavailable", "RuntimeError")
           and (_ts(j.get("updated_at")) or now) >= day_ago]
    if bad:
        c, _ = R, reasons.append(f"{len(bad)} job(s) need a person (not logged in / run failed)")
    if c == G and any(j.get("state") == "blocked" and (j.get("result") or {}).get("reason") == "claude_blocked" for j in br["jobs"]):
        c, _ = Y, reasons.append("a job stopped at a brief stop rule")
    if c == G and any((j.get("attempts") or 0) >= 2 for j in running):
        c, _ = Y, reasons.append("a job on attempt 2+")
    pcs = br.get("pcs") or []
    return {"colour": c if not br.get("error") else GREY, "reason": br.get("error") or "; ".join(dict.fromkeys(reasons)) or "jobs progressing",
            "last_activity": max([j["updated_at"] for j in br["jobs"] if j.get("updated_at")] or [None], key=lambda x: x or ""),
            "running": len(running), "pcs": pcs, "counts_today": br.get("counts"), "lifetime": br.get("lifetime"),
            "failures_7d": br.get("failures_7d"), "spent_today_usd": br.get("spent_today_usd"), "open_items": len(running)}


def panel_tests(tests, st):
    rows = tests.get("tests") or []
    c, reasons = G, []
    now = _now()
    ex = {e.get("test_id"): e for e in (st.get("exceptions") or []) if e.get("status") == "open"}
    for t in rows:
        g = (t.get("gate") or {})
        dec = _ts(t.get("decide_at"))
        t["question"] = (ex.get(t.get("id")) or {}).get("n")
        if g.get("gate_status") == "INVALID":
            c, _ = R, reasons.append(f"{t['id']} INVALID ({g.get('next_action')})")
        if dec and now > dec and t.get("status") not in ("passed", "failed", "discarded"):
            late = (now - dec).total_seconds() / 3600
            if late > 6 or t.get("stage") != "qualification":
                c, _ = R, reasons.append(f"{t['id']} {late:.0f} h past decide time")
            else:
                c = _worst(c, Y); reasons.append(f"{t['id']} past decide time")
        if (t.get("summary") or {}).get("due_manual"):
            c = _worst(c, Y); reasons.append(f"{t['id']} manual fields due")
    return {"colour": c if not tests.get("error") else _worst(c, Y), "reason": "; ".join(reasons) or "on schedule",
            "tests": rows, "error": tests.get("error")}


def panel_okr(view, okrs, err):
    if not view:
        return {"colour": GREY, "reason": err or "no OKR cache", "krs": []}
    month = view.get("month") or {}
    el = float(month.get("elapsed_pct") or 0)
    krs = []
    c = G
    reasons = []
    for k in view.get("key_results") or []:
        tgt, act = k.get("month_target") or 0, k.get("month_actual") or 0
        pace = (act / tgt * 100) if tgt else None
        own = "behind" if pace is not None and pace < el else ("on_pace" if pace is not None else "no_target")
        suspicious = k.get("status") == "on_pace" and own == "behind"
        krs.append({**{x: k.get(x) for x in ("objective", "label", "metric", "month_target", "month_actual", "status", "expected")},
                    "pace_pct": round(pace, 1) if pace is not None else None, "elapsed_pct": el, "own_status": own,
                    "suspicious_expected": suspicious})
        if own == "behind":
            c = _worst(c, R if el >= 70 else Y); reasons.append(f"{k.get('label')} {act}/{tgt}")
    stale = (_age_h(view.get("computed_at")) or 0) > 6
    nxt = None
    if okrs:
        keys = sorted(okrs)
        cur = (month.get("key") or "")
        later = [k for k in keys if k > cur]
        nxt = {"month": later[0], **okrs[later[0]]} if later else None
    return {"colour": GREY if stale else c, "reason": ("cache stale; " if stale else "") + ("; ".join(reasons) or "every KR on pace"),
            "last_activity": view.get("computed_at"), "month": month, "krs": krs, "output": view.get("output"),
            "next_month": nxt, "suspicious": [k["label"] for k in krs if k["suspicious_expected"]]}


def panel_tasks(view, err):
    if not view:
        return {"colour": GREY, "reason": err or "no task data"}
    tasks = view.get("all_tasks") or view.get("tasks") or []
    by = {}
    for t in tasks:
        o = t.get("owner") or "?"
        by.setdefault(o, {}).setdefault(t.get("status"), 0)
        by[o][t.get("status")] += 1
    overdue = [t for t in tasks if t.get("is_overdue") and t.get("status") not in ("done", "cancelled")]
    blocked = [t for t in tasks if t.get("status") == "blocked"]
    c = G
    reasons = []
    for t in blocked:
        age = _age_h(t.get("updated_at")) or 0
        if age > 24:
            c = R; reasons.append(f"blocked >24 h: {t.get('title', '')[:40]}")
        else:
            c = _worst(c, Y)
    if overdue:
        c = _worst(c, Y); reasons.append(f"{len(overdue)} overdue")
    hold = _read_json(STATE / "stories_hold.json", None)
    slim = lambda t: {k: t.get(k) for k in ("id", "kind", "owner", "owner_label", "status", "title", "scheduled_date", "is_overdue", "updated_at")}
    return {"colour": c, "reason": "; ".join(reasons) or "no overdue or blocked cards", "by_owner": by,
            "overdue": [slim(t) for t in overdue][:30], "blocked": [slim(t) for t in blocked][:30],
            "needs_vincent": [slim(t) for t in tasks if t.get("owner") == "ceo" and t.get("status") not in ("done", "cancelled")][:30],
            "stories_on_hold": bool(hold), "week_start": view.get("week_start")}


def panel_posts(posts, st, tracking):
    now = _now()
    c, reasons = G, []
    upcoming, late, failed = [], [], []
    for p in posts:
        due = _ts(p.get("scheduled_for"))
        slim = {k: p.get(k) for k in ("request_id", "test_id", "rv_id", "profile_id", "platform", "kind", "content_type", "status", "scheduled_for", "post_url")}
        if p.get("status") == "failed" and (_age_h(p.get("sent_at") or p.get("at")) or 0) < 48:
            failed.append({**slim, "error": redact(str(p.get("error") or ""))[:200]})
        if due and p.get("status") in ("scheduled", "sent", "queued", "uploading", "unknown"):
            mins = (now - due).total_seconds() / 60
            if mins > 120:
                late.append(slim); c = R
            elif mins > 30:
                late.append(slim); c = _worst(c, Y)
            elif due <= now + timedelta(hours=48):
                upcoming.append(slim)
    if failed:
        c = R; reasons.append(f"{len(failed)} failed")
    if late:
        reasons.append(f"{len(late)} late")
    gate1 = []
    for a in ((tracking or {}).get("accounts") or []):
        for chk in a.get("checks") or []:
            if "zernio" in str(chk.get("id") or chk.get("name") or "").lower() and str(chk.get("status") or "").upper() in ("FAIL", "MISSING"):
                gate1.append({"account": a.get("handle") or a.get("profile_id"), "check": chk.get("name") or chk.get("id"), "detail": chk.get("detail")})
    if gate1:
        c = R; reasons.append(f"{len(gate1)} account(s) not connected to Zernio")
    return {"colour": c, "reason": "; ".join(reasons) or "every due post is live",
            "upcoming_48h": sorted(upcoming, key=lambda p: p.get("scheduled_for") or "")[:40], "late": late, "failed": failed,
            "zernio_gaps": gate1}


def panel_reads(tests, st):
    due = []
    c = G
    for t in tests.get("tests") or []:
        for n in t.get("row_needs") or []:
            if n.get("state") == "due" and n.get("manual"):
                age = n.get("age_hours") or 0
                read_age = t.get("read_hours") or 48
                due.append({"test": t.get("id"), "n": n.get("n"), "fields": n.get("manual"), "age_h": age, "read_age_h": read_age})
                if age > read_age + 24:
                    c = R
                elif age >= read_age:
                    c = _worst(c, Y)
    ins = st.get("insights") or {}
    err = (_read_json(STATE / "autoloop.json", {}) or {}).get("insights_error")
    if err:
        c = R
    return {"colour": c, "reason": (f"{len(due)} read row(s) due" if due else "no reads due") + (f"; insights error: {err}" if err else ""),
            "due": due, "insights": ins}


def panel_reader(ingest, br):
    pc = next((p for p in br.get("pcs") or [] if p.get("pc") == "owner-pc"), None)
    if not ingest:
        return {"colour": GREY, "reason": "No data from PC", "pc_online": (pc or {}).get("online")}
    age = _age_h(ingest.get("received_at")) or 0
    runs = ingest.get("runs") or []
    last = runs[0] if runs else {}
    counts = last.get("counts") or {}
    c, reasons = G, []
    users = ingest.get("users") or []
    if any(u.get("exit_country") not in (None, "US") for u in users) or counts.get("proxy_off") or last.get("stop_reason") == "vpn_dropped":
        c = R; reasons.append("VPN or exit country not US")
    if ingest.get("alerts_today"):
        c = R; reasons.append(f"{len(ingest['alerts_today'])} account alert(s)")
    if pc and not pc.get("online"):
        c = R; reasons.append("owner-pc offline")
    if (_age_h(last.get("at")) or 99) > 26 and ingest.get("reads_due"):
        c = R; reasons.append("no live run for 26 h while reads are due")
    if c == G and (any(k in counts for k in ("wrong_reel_on_screen", "insights_not_opened")) or any(k.startswith("deferred") for k in counts) or ingest.get("no_device")):
        c = Y; reasons.append("some Reels not read")
    if age > 0.5:
        c = _worst(c, GREY if age > 2 else c); reasons.append(f"heartbeat {age * 60:.0f} min old")
    return {"colour": c, "reason": "; ".join(reasons) or "reading on schedule", "last_activity": ingest.get("received_at"),
            "pc_online": (pc or {}).get("online"), **{k: ingest.get(k) for k in ("pacing", "next_switch_at", "users", "runs", "alerts_today", "no_device")}}


def panel_accounts(tracking, err):
    if not tracking:
        return {"colour": GREY, "reason": err or "no account data", "accounts": []}
    daily = ((tracking.get("gate2") or {}).get("daily") or {})
    BAD = {"restricted", "action_blocked", "disabled", "suspended", "checkpoint", "locked", "login"}
    acc = []
    c, reasons, elle = G, [], []
    for a in daily.get("accounts") or []:
        flags = [f for f in (a.get("flags") or []) if f != "monetization_limited"]
        v = str(a.get("value") or "not_read")
        row = {k: a.get(k) for k in ("profile_id", "platform", "handle", "value", "at", "hours_ago", "source", "due", "needs_person")}
        row["flags"] = flags
        row["proxy"] = "connected" if a.get("proxy") else ("off" if a.get("proxy") is False else None)
        acc.append(row)
        if v in BAD or any(f in BAD for f in flags):
            c = R; elle.append(row); reasons.append(f"{a.get('handle')}: {v}")
        elif a.get("due") or v == "not_read" or "link_flagged" in flags:
            c = _worst(c, Y)
    due = [x for x in acc if x.get("due")]
    if due:
        reasons.append(f"{len(due)} due")
    return {"colour": c, "reason": "; ".join(reasons) or "every account read and ok", "accounts": acc, "elle": elle}


def panel_bots(tasks_view, st, posts, research, accounts_panel):
    """lights3-1202 C-LH24 (Dec 2 bot drill BOT-3): each bot's light is its last real answer in the wake store (core/bot_beats);
    silent = a delivered wake with no answer in bot_beats.SILENT_MIN minutes. It no longer guesses from old grok-<bot>-... ids."""
    import bot_beats as BB
    rows = []
    for b, r in BB.read(state=STATE).items():
        lw = r.get("last_answer")
        rows.append({"bot": b, "label": r["label"], "colour": r["colour"], "state": r["state"], "why": r["why"], "last_write": lw,
                     "age_h": _age_h(lw), "last_wake": r.get("last_wake"), "silent_since": r.get("silent_since"), "routines": {}})
    return {"bots": rows, "note": (f"Each bot's last real answer in the wake store (wake_ack); silent = a delivered wake with no answer "
                                   f"in {BB.SILENT_MIN} min."),
            "research": {k: (research or {}).get(k) for k in ("totals", "updated_at")} if research else None}


RELAYED = re.compile(r"\bvia\b|\brelay|on behalf", re.I)  # "Vincent, via Chief of Staff" is not Vincent directly


def panel_questions(st):
    qs = []
    for e in st.get("exceptions") or []:
        if e.get("status") not in ("open", "answered", "done"):
            continue
        by = str(e.get("answered_by") or "")
        ans = str(e.get("answer") or "")
        direct = True if "dashboard" in by else (False if RELAYED.search(ans + " " + by) else None)
        qs.append({**{k: e.get(k) for k in ("n", "code", "test_id", "account", "question", "recommendation", "options", "raised_by", "level",
                                             "status", "since", "answer", "answered_at", "answered_by", "done_at")},
                   "age_h": _age_h(e.get("since")), "answer_direct": direct if e.get("status") != "open" else None,
                   "provenance": None if e.get("status") == "open" else ("direct (dashboard)" if direct else "relayed" if direct is False else "source unknown")})
    qs.sort(key=lambda q: q.get("n") or 0)
    open_ = [q for q in qs if q["status"] == "open"]
    c = G
    reasons = []
    for q in open_:
        if (q["age_h"] or 0) > 72:
            c = R; reasons.append(f"Q{q['n']} open {q['age_h']:.0f} h")
        elif (q["age_h"] or 0) > 24:
            c = _worst(c, Y)
    for q in qs:
        if q["status"] != "open" and q.get("answer_direct") is False:
            c = R; reasons.append(f"Q{q['n']} answer relayed, not from Vincent directly")
        elif q["status"] != "open" and q.get("answer_direct") is None:
            c = _worst(c, Y); reasons.append(f"Q{q['n']} answer source unknown")
        if q["status"] == "answered" and (_age_h(q.get("answered_at")) or 0) > 2:
            c = _worst(c, Y)
    am = st.get("autopilot_mode") or {}
    if am.get("on") and not (am.get("slack") or {}).get("connected"):
        c = R; reasons.append("Autopilot on but Slack not connected")
    return {"colour": c, "reason": "; ".join(reasons) or f"{len(open_)} open, none older than 24 h", "questions": qs,
            "open": len(open_), "mode": "Autopilot ON" if am.get("on") else "Approval mode"}


def panel_alerts(st, health, reader):
    out = []
    for a in st.get("alerts") or []:
        out.append({"source": "autopilot", "id": a.get("id"), "level": a.get("level"), "title": a.get("title"),
                    "detail": redact(a.get("detail")), "owner": a.get("owner")})
    for a in (health or {}).get("alerts") or []:
        if isinstance(a, dict):
            out.append({"source": "health", "id": a.get("id") or a.get("check"), "level": a.get("level") or a.get("severity") or "warning",
                        "title": a.get("title") or a.get("message") or a.get("text"), "detail": a.get("detail"), "owner": a.get("owner"),
                        "since": a.get("since")})
        else:
            out.append({"source": "health", "level": "warning", "title": str(a)[:200]})
    for a in (reader or {}).get("alerts_today") or []:
        out.append({"source": "phone reader", "level": "critical", "title": f"{a.get('handle')}: {a.get('phrase')}", "owner": "Elle",
                    "since": a.get("at")})
    seen, merged = set(), []
    for a in sorted(out, key=lambda a: (a.get("level") != "critical", str(a.get("title")))):
        k = (a.get("id") or a.get("title"))
        if k in seen:
            continue
        seen.add(k)
        merged.append(a)
    return merged


def panel_errors(st, raw, br, posts, caps_ref, sysd, health):
    out = []
    for a in st.get("actions") or []:
        if a.get("error"):
            out.append({"at": a.get("at"), "source": "autopilot action", "message": f"{a.get('rule')} {a.get('test_id')} {a.get('code')}: {a['error']}"})
    for j in br.get("jobs") or []:
        if j.get("state") in ("failed", "blocked") and j.get("result"):
            out.append({"at": j.get("updated_at"), "source": "job " + j["job_id"], "message": f"{j['result'].get('reason')}: {j['result'].get('details')}"})
    for p in posts:
        if p.get("status") == "failed":
            out.append({"at": p.get("sent_at") or p.get("at"), "source": "post " + str(p.get("request_id"))[:40], "message": redact(str(p.get("error") or ""))[:200]})
    for e in (_read_json(STATE / "auto_tests.json", {}) or {}).get("errors") or []:
        out.append({"at": e.get("at"), "source": "auto tests", "message": f"{e.get('account')}: {e.get('error')}"})
    for k in ("insights_error",):
        if raw.get(k):
            out.append({"at": raw.get("last_run"), "source": k, "message": raw[k]})
    for a in st.get("alerts") or []:
        if a.get("id") in ("funnel_tests_error", "day_guard_error", "queue_unreadable"):
            out.append({"at": raw.get("last_run"), "source": a["id"], "message": a.get("title")})
    for m in (_read_json(STATE / "autopilot_outbox.json", {"messages": []}) or {}).get("messages") or []:
        if m.get("error") and not m.get("sent_at"):
            out.append({"at": m.get("queued_at"), "source": "Slack outbox", "message": f"{m.get('kind')}: {m.get('error')} (tries {m.get('tries')})"})
    for r in caps_ref or []:
        out.append({"at": r.get("at") or r.get("ts"), "source": "spend cap refusal", "message": redact(str(r.get("reason") or r))[:200]})
    for t in sysd.get("timers") or []:
        if t.get("exists") and t.get("result") not in (None, "success"):
            out.append({"at": t.get("last_trigger"), "source": "unit " + t["unit"], "message": f"Result={t.get('result')} status={t.get('status')}"})
    if sysd.get("autoloop_last_traceback"):
        out.append({"at": None, "source": "reels-autoloop journal", "message": sysd["autoloop_last_traceback"][:400]})
    for k, v in ((health or {}).get("checks") or {}).items():
        if isinstance(v, dict) and str(v.get("status") or v.get("level") or "").lower() in ("fail", "failed", "error", "critical"):
            out.append({"at": (health or {}).get("checked_at"), "source": "health " + k, "message": str(v.get("message") or v.get("detail") or "")[:200]})
    out.sort(key=lambda e: str(e.get("at") or ""), reverse=True)
    return out[:200]


def panel_health(sysd, health, raw):
    c, reasons = G, []
    for t in sysd["timers"]:
        if not t["exists"]:
            continue
        bad = t["result"] not in (None, "success")
        t["colour"] = (R if t["rule"] == "result" else Y) if bad else G
        if t["unit"] == "hfm-spend-caps":
            caps = _read_json(CAPS, {}) or {}
            if ((_now() - (_ts(caps.get("snapshot_at")) or _now())).total_seconds()) > 900:
                t["colour"] = R
        if t["unit"] == "holefm-health" and health and (_age_h(health.get("checked_at")) or 0) > 0.25:
            t["colour"] = R
        if t["unit"] == "reels-auto-tests" and (_read_json(STATE / "auto_tests.json", {}) or {}).get("errors"):
            t["colour"] = _worst(t["colour"], Y)
        if t["unit"] == "reels-autopilot-relay" and any((m.get("tries") or 0) >= 3 and not m.get("sent_at")
                                                         for m in (_read_json(STATE / "autopilot_outbox.json", {"messages": []}) or {}).get("messages") or []):
            t["colour"] = _worst(t["colour"], Y)
        if t["colour"] != G:
            c = _worst(c, t["colour"]); reasons.append(f"{t['unit']} {t['result']}")
    for s in sysd["services"]:
        s["colour"] = GREY if not s["loaded"] else (G if s["active"] == "active" else R)
        if s["colour"] == R:
            c = R; reasons.append(f"{s['unit']} {s['active']}")
    if health and (_age_h(health.get("checked_at")) or 0) > 0.25:
        c = R; reasons.append("health checker stale")
    return {"colour": c, "reason": "; ".join(reasons) or "every unit healthy", "last_activity": (health or {}).get("checked_at"),
            "timers": sysd["timers"], "services": sysd["services"], "tracebacks_24h": sysd.get("autoloop_tracebacks_24h"),
            "health": {k: (health or {}).get(k) for k in ("checked_at", "checks", "alerts")}}


# ---------------------------------------------------------------- assembly
def _all() -> dict:
    st, st_err, raw = src_autopilot()
    caps, refusals = src_caps()
    health = src_health()
    sysd = _cached("systemd", 60, src_systemd)
    br = src_bridge()
    tests = _cached("tests", 60, src_tests)
    gview, okrs, gerr = _cached("goals", 300, src_goals)
    tview, terr = _cached("tasks", 300, src_tasks)
    tracking, trerr = _cached("tracking", 300, src_tracking)
    research, rerr = _cached("research", 300, src_research)
    posts = src_posts()
    ingest = src_ingest()
    P = {}
    P["planner"] = panel_planner(st, raw, sysd)
    P["spend"] = panel_spend(st, caps, refusals)
    P["bridge"] = panel_bridge(st, br, tests)
    P["tests"] = panel_tests(tests, st)
    P["okr"] = panel_okr(gview, okrs, gerr)
    P["tasks"] = panel_tasks(tview, terr)
    P["posts"] = panel_posts(posts, st, tracking)
    P["reads"] = panel_reads(tests, st)
    P["reader"] = panel_reader(ingest, br)
    P["accounts"] = panel_accounts(tracking, trerr)
    P["bots"] = panel_bots(tview, st, posts, research, P["accounts"])
    P["questions"] = panel_questions(st)
    P["alerts"] = panel_alerts(st, health, ingest)
    P["errors"] = panel_errors(st, raw, br, posts, refusals, sysd, health)
    P["health"] = panel_health(sysd, health, raw)
    P["jobs"] = br.get("jobs")
    P["_meta"] = {"as_of": _iso(_now()), "source_errors": [e for e in (st_err, gerr, terr, trerr, rerr, tests.get("error")) if e],
                  "money": (st.get("money") or {}), "policy_signed": ((st.get("policy") or {}).get("signed") or {}).get("at"),
                  "portfolio": (st.get("money") or {}).get("scale")}
    return P


def _bot_row(name, bots, extra_colour=None, extra_reason=None):
    b = next((x for x in bots["bots"] if x["bot"] == name), {})
    c = _worst(b.get("colour"), extra_colour) if extra_colour else b.get("colour", GREY)
    reason = b.get("why") or "not read"   # lights3-1202 C-LH24: the bot's last real answer (core/bot_beats)
    if extra_reason:
        reason = extra_reason + "; " + reason
    return c, reason, b.get("last_write")


def overview(P: dict) -> dict:
    bots = P["bots"]
    rows = []

    def add(name, colour, reason, last, link, open_items=None):
        rows.append({"row": name, "colour": colour, "reason": reason, "last_activity": last, "link": link, "open_items": open_items})
    c, r, l = _bot_row("chief", bots, _worst(P["tasks"]["colour"]) if P["tasks"]["colour"] == R else None,
                       P["tasks"]["reason"] if P["tasks"]["colour"] == R else None)
    add("Chief of Staff", c, r, l, "#tasks", len(P["tasks"].get("needs_vincent") or []))
    c, r, l = _bot_row("strategist", bots)
    add("Strategist", c, r, l, "#bots")
    c, r, l = _bot_row("producer", bots, P["bridge"]["colour"] if P["bridge"]["colour"] in (Y, R) else None,
                       P["bridge"]["reason"] if P["bridge"]["colour"] in (Y, R) else None)
    add("Producer", c, r, l, "#jobs", P["bridge"].get("running"))
    c, r, l = _bot_row("publisher", bots, P["posts"]["colour"] if P["posts"]["colour"] != G else None,
                       P["posts"]["reason"] if P["posts"]["colour"] != G else None)
    add("Publisher", c, r, l, "#posts", len(P["posts"]["late"]) + len(P["posts"]["failed"]))
    c, r, l = _bot_row("analyst", bots, P["reads"]["colour"] if P["reads"]["colour"] != G else None,
                       P["reads"]["reason"] if P["reads"]["colour"] != G else None)
    add("Analyst", c, r, l, "#tests", len(P["reads"]["due"]))
    c, r, l = _bot_row("growth", bots)
    add("Growth", c, r + " (funnel ideas only; idle until a Stage A pass)", l, "#bots")
    add("Autopilot planner", P["planner"]["colour"], P["planner"]["reason"], P["planner"]["last_activity"], "#planner", P["planner"]["open_items"])
    add("Claude worker / bridge", P["bridge"]["colour"], P["bridge"]["reason"], P["bridge"]["last_activity"], "#jobs", P["bridge"]["running"])
    add("Pixel reader", P["reader"]["colour"], P["reader"]["reason"], P["reader"].get("last_activity"), "#reader")
    add("Spend caps", P["spend"]["colour"], P["spend"]["reason"], P["spend"].get("last_activity"), "#spend")
    add("Server health", P["health"]["colour"], P["health"]["reason"], P["health"].get("last_activity"), "#health")
    add("Tests and gates", P["tests"]["colour"], P["tests"]["reason"], None, "#tests", len(P["tests"]["tests"]))
    add("Accounts", P["accounts"]["colour"], P["accounts"]["reason"], None, "#accounts", len(P["accounts"].get("elle") or []))
    add("Questions", P["questions"]["colour"], P["questions"]["reason"], None, "#questions", P["questions"]["open"])
    add("OKRs", P["okr"]["colour"], P["okr"]["reason"], P["okr"].get("last_activity"), "#okr")
    m = P["_meta"]["money"]
    crit = len([a for a in P["alerts"] if a.get("level") == "critical"])
    return {"rows": rows, "header": {"mode": P["questions"]["mode"], "rules_signed": P["_meta"]["policy_signed"],
                                     "net_30d": m.get("net"), "margin_pct": m.get("margin_pct"),
                                     "qualified": (m.get("scale") or {}).get("qualified"), "target": (m.get("scale") or {}).get("target"),
                                     "critical_alerts": crit}}


_HIST_LOCK = threading.Lock()
_last_hist = [0.0]


def _history(P, raw, sysd):
    """Dashboard-owned run history (one line a minute): the Autopilot's own state is never touched."""
    with _HIST_LOCK:
        if time.time() - _last_hist[0] < 60:
            return
        _last_hist[0] = time.time()
    unit = next((t for t in sysd["timers"] if t["unit"] == "reels-autoloop"), {})
    line = {"at": _iso(_now()), "last_run": raw.get("last_run"), "alerts_n": len(raw.get("alerts") or []),
            "actions_n": len(raw.get("actions") or []), "unit_result": unit.get("result"), "tracebacks_24h": sysd.get("autoloop_tracebacks_24h"),
            "colours": {k: v.get("colour") for k, v in P.items() if isinstance(v, dict) and "colour" in v}}
    try:
        with builtins.open(HISTORY, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
    except OSError:
        pass


def snapshot() -> dict:
    return _cached("all", 20, _all)


# ---------------------------------------------------------------- HTTP (GET only, plus the PC ingest)
def http_get(name: str, q: dict) -> tuple[dict, int]:
    name = name.strip("/")
    one = lambda k: (q.get(k) or [None])[0]
    if name == "events":
        return {"data": src_events(int(one("after") or 0)), "as_of": _iso(_now()), "sources": ["bridge events (read-only)"]}, 200
    if name == "jobs":
        since = one("since")
        br = src_bridge(float(since) if since else None)
        return {"data": br, "as_of": _iso(_now()), "sources": ["bridge queue.sqlite (read-only)"]}, 200
    P = snapshot()
    meta = {"as_of": P["_meta"]["as_of"], "source_errors": P["_meta"]["source_errors"]}
    table = {
        "overview": (lambda: overview(P), ["autopilot status", "caps.json", "bridge", "health", "systemd", "timeline", "goals", "tasks", "tracking", "ingest"]),
        "tests": (lambda: P["tests"], ["test_timeline.view", "reel_schedule.read_summary", "gate evaluators"]),
        "okr": (lambda: P["okr"], ["goals.cached_view", "state/goals.json okrs"]),
        "spend": (lambda: P["spend"], ["/var/lib/hfm-spend/caps.json", "refusals.jsonl", "autopilot money"]),
        "reader": (lambda: P["reader"], ["state/pixel_reader_ingest.json (PC push)", "bridge pcs"]),
        "alerts": (lambda: P["alerts"], ["autopilot alerts", "holefm-health status.json", "phone reader"]),
        "questions": (lambda: P["questions"], ["autopilot exceptions"]),
        "errors": (lambda: P["errors"], ["actions", "jobs", "posts", "auto_tests", "outbox", "refusals", "systemd", "journal", "health"]),
        "health": (lambda: P["health"], ["holefm-health status.json", "systemctl show", "journalctl reels-autoloop"]),
        "bots": (lambda: P["bots"], ["grok request ids on cards, questions and posts (inferred)"]),
        "tasks": (lambda: P["tasks"], ["work_planning.view"]),
        "posts": (lambda: P["posts"], ["state/reel_posts.json", "tracking_check gate 1"]),
        "reads": (lambda: P["reads"], ["read summaries", "insights_reader.json"]),
        "accounts": (lambda: P["accounts"], ["tracking_check gate2.daily"]),
        "planner": (lambda: P["planner"], ["autopilot status", "systemd", "journal"]),
        "all": (lambda: {k: v for k, v in P.items() if k != "_meta"} | {"overview": overview(P)}, ["everything above"]),
    }
    if name not in table:
        return {"error": "unknown view"}, 404
    fn, sources = table[name]
    return {"data": fn(), **meta, "sources": sources}, 200


# phone-1122: "phone" = {"seen": bool} from a read-only adb devices on the PC (no serial / address); phone_seen_at is stamped here
INGEST_KEYS = {"pacing", "next_switch_at", "users", "runs", "alerts_today", "no_device", "reads_due", "pc", "phone"}
_FORBIDDEN = re.compile(r"screens?|lines|last_addr|addr|ip|screenshot|text", re.I)


def _clean_ingest(v, depth=0):
    if depth > 5:
        return None
    if isinstance(v, dict):
        return {str(k)[:60]: _clean_ingest(x, depth + 1) for k, x in list(v.items())[:200] if not _FORBIDDEN.fullmatch(str(k))}
    if isinstance(v, list):
        return [_clean_ingest(x, depth + 1) for x in v[:200]]
    if isinstance(v, str):
        return redact(v)[:300]
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    return str(v)[:100]


def ingest(token: str, body: bytes) -> tuple[dict, int]:
    """The only write: the PC's redacted reader summary (route-scoped token in /etc/hfm-dash/ingest.token)."""
    try:
        want = INGEST_TOKEN.read_text().strip()
    except OSError:
        return {"error": "ingest not set up"}, 503
    if not want or not token or not hmac.compare_digest(token.strip(), want):
        return {"error": "forbidden"}, 403
    if len(body) > 256 * 1024:
        return {"error": "too large"}, 413
    try:
        d = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        return {"error": "bad json"}, 400
    if not isinstance(d, dict) or set(d) - INGEST_KEYS:
        return {"error": "unknown fields: " + ", ".join(sorted(set(d) - INGEST_KEYS)) if isinstance(d, dict) else "object expected"}, 400
    clean = _clean_ingest(d)
    clean["received_at"] = _iso(_now())
    if isinstance(clean.get("phone"), dict):   # phone-1122: last time the PC saw the phone (core/phone_watch)
        clean["phone"] = {"seen": clean["phone"].get("seen") is True}
        prev_seen = (_read_json(INGEST, None) or {}).get("phone_seen_at")
        clean["phone_seen_at"] = clean["received_at"] if clean["phone"]["seen"] else prev_seen
    tmp = INGEST.with_suffix(".tmp")
    with builtins.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(clean, indent=1))
    os.replace(tmp, INGEST)
    return {"ok": True, "received_at": clean["received_at"]}, 200
