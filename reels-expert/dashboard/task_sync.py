"""One task list for Marketing and Self (owner 2026-10-21: "merge the war map and the task & project systems ... Marketing is
the automated task giver for Dot, me and the COO"). Marketing keeps every company task; each person's Self shows and edits them.

  GET  /api/business-sync        cheap, polled by Self every few seconds: a stamp that changes whenever Weekly work or the
                                 people's automatic tasks change, plus the plan, the tasks and the owners (logins / titles).
  POST /api/business-sync/close  a person ticked an automatic task in Self: a stored task is closed; a derived one is hidden
                                 for today as "closed by <who>" and comes back tomorrow if Marketing still sees it open.

Read only on the planner (Self creates and edits Weekly work through POST /api/work-planning, the same as the dashboard).
State: state/task_closures.json."""
import hashlib
import json
import os
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
CLOSURES = STATE / "task_closures.json"
PLAN_FILE = STATE / "work_planning.json"
_LOCK = threading.Lock()
_PLAN = {"key": None, "at": 0.0, "data": None}


def _read_closures() -> dict:
    try:
        data = json.loads(CLOSURES.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def closed_today() -> dict:
    today = _team_day()
    return {k: v for k, v in _read_closures().items() if isinstance(v, dict) and v.get("day") == today}


def close(task_id: str, by: str) -> dict:
    task_id, by = str(task_id or "").strip()[:200], (str(by or "").strip() or "Self")[:80]
    if not task_id:
        raise ValueError("task_id is required")
    import operating_state as OS
    stored = False
    try:
        OS.set_task_done(task_id)           # a stored task really closes
        stored = True
    except ValueError:
        pass                                # a derived task: hidden for today only
    with _LOCK:
        data = {k: v for k, v in _read_closures().items() if isinstance(v, dict) and v.get("day", "") >= _team_day()}
        data[task_id] = {"by": by, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "day": _team_day(), "stored": stored}
        tmp = CLOSURES.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, CLOSURES)
    _PLAN["key"] = None
    return {"task_id": task_id, "closed_by": by, "stored": stored}


def _team_day() -> str:
    """owner 2026-10-22: one team clock (Asia/Bangkok, same as core/goals.py and core/work_planning.py)."""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()


def filter_tasks(tasks: list) -> list:
    shut = closed_today()
    return [t for t in tasks or [] if not (isinstance(t, dict) and t.get("id") in shut)]


def _team():
    import team as TM
    tm = TM.view()
    members = tm.get("members") or []
    logins = {m["id"]: (m.get("login") or "") for m in members}
    titles = {"you": "CEO", **{m["id"]: (m.get("title") or "") for m in members}}
    owners = [{"id": "you", "label": "You", "title": "CEO", "login": ""}] + [
        {"id": m["id"], "label": " · ".join(str(m.get(k) or "").strip() for k in ("title", "name") if m.get(k)) or m["id"],
         "title": m.get("title") or "", "login": m.get("login") or ""} for m in members]
    return logins, titles, owners


_PLAN_BUILD = threading.Lock()


def _plan() -> dict:
    """Weekly work for people (not Codex / AI), the same shape as business_view's plan. Rebuilt when the planner file changes.
    v233: one build at a time (Self polls every few seconds from several devices; parallel rebuilds starved reels-dash on
    2026-10-29). The planner file changed = wait for the one fresh build; only older than 30 s = the last plan now and
    one thread rebuilds it."""
    try:
        key = PLAN_FILE.stat().st_mtime_ns
    except OSError:
        key = 0
    d = _PLAN["data"]
    if d is not None and _PLAN["key"] == key and time.time() - _PLAN["at"] < 30:
        return d
    if d is not None and _PLAN["key"] == key and time.time() - _PLAN["at"] < 300:
        def bg():
            if _PLAN_BUILD.acquire(blocking=False):
                try:
                    _plan_build()
                except Exception:  # noqa: BLE001  (the next foreground build shows it)
                    pass
                finally:
                    _PLAN_BUILD.release()
        threading.Thread(target=bg, daemon=True, name="plan-refresh").start()
        return d
    with _PLAN_BUILD:
        d = _PLAN["data"]
        if d is not None and _PLAN["key"] == key and time.time() - _PLAN["at"] < 30:
            return d
        return _plan_build()


def _plan_build() -> dict:
    try:
        key = PLAN_FILE.stat().st_mtime_ns
    except OSError:
        key = 0
    import work_planning as WP
    import business_view as BV
    logins, titles, owners = _team()
    wp = WP.view(include_all=True)
    plan = {"revision": wp.get("revision"), "week_start": wp.get("week_start"), "tasks": []}
    seen = set()
    try:  # a missing Goals cache must never read as "every goal task cleared"
        import goals as _G
        goals_ok = bool(((_G.cached_view() or {}).get("week") or {}).get("current"))
    except Exception:
        goals_ok = False
    for t in wp.get("all_tasks", list(wp.get("tasks") or []) + list(wp.get("unscheduled") or [])):
        owner = str(t.get("owner") or "")
        if t.get("id") in seen:
            continue
        seen.add(t.get("id"))
        agent = owner in ("codex", "ai")
        status, key = t.get("status"), str(t.get("source_key") or "")
        # owner 2026-10-22: an automatic task whose condition cleared closes its Self copy too (not for goal tasks while
        # the Goals cache is missing, which would look like every goal cleared)
        if (t.get("source_eligible") is False and not key.startswith("manual:") and status not in ("done", "cancelled")
                and (goals_ok or not key.startswith("rule:goal:"))):
            status = "cancelled"
        # owner 2026-10-22: Dot / Claude tasks stay in the feed so a tick in Self on a linked copy reaches Marketing; the
        # owner title matches no person, so Self never adds them to anyone's list by itself
        row = {"id": t["id"], "title": t.get("title") or t["id"], "details": t.get("details") or "",
               "scheduled_date": t.get("scheduled_date"), "status": status, "kind": t.get("kind"),
               "owner": owner, "owner_label": t.get("owner_label") or "", "login": "" if agent else logins.get(owner, ""),
               "owner_title": "AI agent (not a person)" if agent else titles.get(owner, ""), "source_eligible": t.get("source_eligible", True),
               "done_checks": t.get("done_checks") or [], "done_evidence": t.get("done_evidence") or ""}
        policy = BV._plan_calendar_policy(t)
        if policy:
            row["calendar_policy"] = policy
        plan["tasks"].append(row)
    data = {"plan": plan, "owners": owners}
    _PLAN.update(key=key, at=time.time(), data=data)
    return data


def view() -> dict:
    """The stamp, the plan and the people's automatic tasks (from the business view, at most two minutes old)."""
    import business_view as BV
    p = _plan()
    try:   # v233: one business-view build at a time, shared with /api/business-view (core/os_cache.py)
        import os_cache as OC
        bv = OC.business_view(max_age=120)
    except ImportError:
        with _LOCK:
            bv = BV.view(max_age=120)
    tasks = filter_tasks(bv.get("tasks") or [])
    # owner 2026-10-22: the rows sent to Self (ids, statuses) are part of the stamp, so any change in what Self is sent
    # (not only a planner revision) makes Self fetch it again
    stamp = hashlib.sha256(json.dumps([p["plan"].get("revision"), [(t["id"], t.get("status")) for t in p["plan"]["tasks"]],
                                       [(t["id"], t.get("owner")) for t in tasks],
                                       sorted(closed_today())], default=str).encode()).hexdigest()
    return {"stamp": stamp, "plan": p["plan"], "tasks": tasks, "owners": p["owners"], "closed": closed_today(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
