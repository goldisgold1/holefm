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
import re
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
# R-ONE-SCHEDULER (Vincent 2026-11-07 ~23:50 ICT "Yes please remove any legacy shit"): the Day Planner is the only automatic
# writer to Vincent's and Elle's Self list and calendar; decisions live only in HoleBot Decisions and the Morning Report.
# Self (holefm.ts) imports every open Weekly card a person owns and every "automatic task" in this feed, and closes its copy
# only when the feed says done / cancelled (a card that just disappears from the feed stays open in Self for ever). So:
#   kept open for Self: Day Planner blocks (manual:dayplan-*), company tasks a person made in Self (manual:self-co-*) and cards a
#     signed-in person made on the dashboard Weekly board (manual:<uuid> / manual:work-*);
#   every other open card goes out as "cancelled" + source_eligible False: Self never imports it and closes the copy it has
#     ("Cancelled in hole.fm Weekly work"). The card itself is untouched in Marketing (Weekly board, Daily Planner panel, Inbox);
#   people's automatic tasks are not sent at all: Self marks its copies Done ("Cleared in hole.fm Marketing").
# Used by GET /api/business-sync (view() below) and GET /api/business-view (dashboard/app.py): the two feeds Self reads.
SELF_KEYS = ("manual:dayplan-", "manual:self-co-", "manual:work-")
_PERSON_UUID = re.compile(r"^manual:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_SK = {"key": None, "map": {}}
_ORPH = {"key": None, "rows": {}}


def _source_keys() -> dict:
    """{card id: source_key} from the planner file (mtime cache; the last good map is kept if the file can't be read)."""
    try:
        key = PLAN_FILE.stat().st_mtime_ns
    except OSError:
        return _SK["map"]
    if _SK["key"] != key:
        try:
            rows = json.loads(PLAN_FILE.read_text(encoding="utf-8")).get("tasks") or []
            _SK.update(key=key, map={t["id"]: str(t.get("source_key") or "") for t in rows if isinstance(t, dict) and t.get("id")})
        except (OSError, ValueError, AttributeError):
            pass
    return _SK["map"]


def self_allowed(source_key) -> bool:
    k = str(source_key or "")
    return k.startswith(SELF_KEYS) or bool(_PERSON_UUID.match(k))


def _self_orphans() -> dict:
    """{card id: title} of open Self copies (holefmRef plan:<id>) on Vincent's / Elle's Self, read-only via core/self_link.py and
    re-read only when a Self database changed. A copy whose card no longer exists in Marketing (an old derived rule row) is sent
    once as "cancelled" so Self closes it: Self only closes a copy the feed names (R-ONE-SCHEDULER: no orphans)."""
    try:
        import self_link as SL
        key = tuple(SL.stamp(p) for p in ("Vincent", "Elle"))
        if _ORPH["key"] != key:
            rows = {}
            for person in ("Vincent", "Elle"):
                con = SL.connect(person)
                try:
                    for r in SL.records(con, ("db_tasks",))["db_tasks"]:
                        ref = str(r.get("holefmRef") or "")
                        if ref.startswith("plan:") and r.get("status") != "Done":
                            rows.setdefault(ref[5:], str(r.get("title") or "")[:200])
                finally:
                    con.close()
            _ORPH.update(key=key, rows=rows)
        return _ORPH["rows"]
    except Exception:  # noqa: BLE001  (Self unreadable: no sweep this time, nothing else changes)
        return {}


_TICKETS = {"key": None, "map": {}}
TICKET_NOTE = ("Machine job ticket (stagea-task-1202): the bridge files this Test's Reel jobs under this task. Leave it open; it closes "
               "by itself when the Test ends. Nothing to do.")


def _tickets() -> dict:
    """{job ticket row id: (Test id, name)} of the Tests whose Reels the machine still makes (production_autorelease.ticket_tests),
    re-read only when campaigns.json changes; an unreadable file keeps the last good map (none before the first read)."""
    p = STATE / "campaigns.json"
    try:
        key = p.stat().st_mtime_ns
    except OSError:
        return _TICKETS["map"]
    if _TICKETS["key"] != key:
        try:
            import production_autorelease as AR
            _TICKETS.update(key=key, map={AR.ticket_row_id(t): (t, name) for t, name in AR.ticket_tests().items()})
        except Exception:  # noqa: BLE001
            pass
    return _TICKETS["map"]


def job_ticket(row_id: str, test_id: str, name: str) -> dict:
    """stagea-task-1202 ST-3: a Test's job ticket as a feed row of its own (never the Test's old weekly card, whose Self copy is closed):
    Self's import makes a NEW task from it, open and without a date (Backlog: no calendar event, no row on his day), Vincent's (no
    login, no title = the owner). When the Test ends the row stops and the orphan sweep below closes the copy."""
    return {"id": row_id, "title": ("Job ticket: " + str(name or test_id))[:200], "details": TICKET_NOTE, "scheduled_date": None,
            "status": "planned", "kind": "test", "owner": "you", "owner_label": "You", "login": "", "owner_title": "",
            "source_eligible": True, "done_checks": [], "done_evidence": "", "job_ticket": True, "test_id": test_id}


def self_gate(view: dict) -> dict:
    """What Self may keep open (R-ONE-SCHEDULER). A row whose id is not a stored card is a derived rule row (rule:*): gated too.
    If the planner file was never read, plan rows pass unchanged (a Day Planner block is never closed by mistake).
    stagea-task-1202: plus one open, dateless job ticket row per Test the machine makes Reels for (the bridge needs an open task)."""
    keys = _source_keys()
    plan = view.get("plan")
    if isinstance(plan, dict) and keys:
        rows = []
        for t in plan.get("tasks") or []:
            if (isinstance(t, dict) and t.get("status") not in ("done", "cancelled")
                    and not self_allowed(keys.get(t.get("id")) or t.get("source_key") or "rule:derived")):
                t = {**t, "status": "cancelled", "source_eligible": False,
                     "self_gate": "R-ONE-SCHEDULER: not on the Self list or calendar (it shows in the Daily Planner panel)"}
            rows.append(t)
        sent = {t.get("id") for t in rows if isinstance(t, dict)}
        rows += [job_ticket(i, tid, name) for i, (tid, name) in _tickets().items() if i not in sent]
        sent = {t.get("id") for t in rows if isinstance(t, dict)}
        rows += [{"id": i, "title": title, "details": "", "scheduled_date": None, "status": "cancelled", "kind": "custom", "owner": "",
                  "owner_label": "", "login": "", "owner_title": "", "source_eligible": False, "done_checks": [], "done_evidence": "",
                  "self_gate": "R-ONE-SCHEDULER: this card no longer exists in Marketing"}
                 for i, title in _self_orphans().items() if i not in keys and i not in sent]
        plan = {**plan, "tasks": rows}
    return {**view, "plan": plan, "tasks": []}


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
    g = self_gate({"plan": p["plan"], "tasks": tasks})   # R-ONE-SCHEDULER (Vincent 2026-11-07)
    plan, tasks = g["plan"], g["tasks"]
    # owner 2026-10-22: the rows sent to Self (ids, statuses) are part of the stamp, so any change in what Self is sent
    # (not only a planner revision) makes Self fetch it again
    stamp = hashlib.sha256(json.dumps([plan.get("revision"), [(t["id"], t.get("status")) for t in plan["tasks"]],
                                       [(t["id"], t.get("owner")) for t in tasks],
                                       sorted(closed_today())], default=str).encode()).hexdigest()
    return {"stamp": stamp, "plan": plan, "tasks": tasks, "owners": p["owners"], "closed": closed_today(),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
