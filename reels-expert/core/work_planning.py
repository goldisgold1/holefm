"""Canonical human work planning. No publishing, evaluation or calendar side effects.

New/explicitly activated source records carry ``work_planning_seed`` in their own
atomic write. Reads project those seeds without writing. A failed post-save hook
therefore cannot lose a task or require retrying creation of the source record.
Conquer's existing actionable rules are projected into an unscheduled inbox.
Human edits and completion/dismissal tombstones live in the same canonical store.
Lock order: snapshot source rules before taking this module's write lock.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import threading
import types
from contextlib import contextmanager
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TEAM_TZ = ZoneInfo("Asia/Bangkok")  # owner 2026-10-22: one team clock (same as core/goals.py)
try:
    from . import owner_workflow as OW
except ImportError:
    import owner_workflow as OW

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "work_planning.json"
KIND_LABELS = {
    "account_setup": "Account setup", "qualification_prep": "Qualification preparation",
    "source_research": "Source research", "usr_thesis": "USR thesis", "cluster_format_selection": "Vertical × Format selection",
    "ec_selection": "EC selection", "ec_writing": "EC writing", "ec_approval": "EC approval", "variable_locks": "Variable locks",
    "ec_batch": "EC batch", "reel_batch": "Reel batch preparation", "reel_generation": "Reel generation or repurposing",
    "reel_review": "Reel review", "reel_scheduling": "Reel scheduling", "stories": "Stories", "carousel": "Carousel",
    "production_supply": "Fresh Production supply", "production_review": "Production review", "weekly_review": "Weekly review", "next_week_planning": "Next week planning",
    "test": "Test preparation", "custom": "Custom work",
}
KINDS = tuple(KIND_LABELS)
STATUSES = ("planned", "in_progress", "blocked", "waiting", "done", "cancelled")
UNFINISHED = {"planned", "in_progress", "blocked"}
LINK_KEYS = {"profile_id", "test_id", "ec_id", "ec_ids", "reel_batch_id"}
EDITABLE = {"title", "details", "scheduled_date", "owner", "links", "status", "done_evidence", "done_checks"}
_registry = sys.modules.setdefault("_reels_work_planning_lock", types.ModuleType("_reels_work_planning_lock"))
if not hasattr(_registry, "lock"):
    _registry.lock = threading.RLock()
    _registry.local = threading.local()


class WorkPlanningError(ValueError):
    def __init__(self, message, code="invalid", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _fail(message, code="invalid", status=400):
    raise WorkPlanningError(message, code, status)


def _text(value, field, limit=2000, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        _fail(f"Invalid {field}")
    return value.strip()


def _id(value, field="id"):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", value):
        _fail(f"Invalid {field}")
    return value


def _date(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        _fail("scheduled_date must be YYYY-MM-DD or null")
    try:
        Date.fromisoformat(value)
    except ValueError:
        _fail("Invalid calendar date")
    return value


def _now(now=None):
    if now is None:
        now = datetime.now(timezone.utc)
    if isinstance(now, str):
        try:
            now = datetime.fromisoformat(now.replace("Z", "+00:00"))
        except ValueError:
            _fail("Invalid timestamp")
    if not isinstance(now, datetime) or now.tzinfo is None:
        _fail("now must be a timezone-aware instant")
    return now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _digest(data):
    try:
        return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                         allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError):
        _fail("Invalid JSON data")


def _storage_errors(code="storage_error"):
    def decorate(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except OSError:
                message = "Source saved; planning materialization is pending" if code == "planning_pending" else "Planning storage is unavailable; retry the same request"
                _fail(message, code, 503)
        return wrapped
    return decorate


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except FileNotFoundError:
        return copy.deepcopy(default)
    except (OSError, ValueError, UnicodeError):
        _fail(f"Cannot safely read {path.name}; no work was changed", "storage_invalid", 503)


def _rows(path, key, id_key="id", optional=False):
    data = _read(path, {key: []})
    rows = data.get(key, [] if optional else None) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        _fail(f"Malformed {path.name}", "storage_invalid", 503)
    ids = []
    for row in rows:
        if not isinstance(row, dict):
            _fail(f"Malformed row in {path.name}", "storage_invalid", 503)
        try:
            ids.append(_id(row.get(id_key)))
        except WorkPlanningError:
            _fail(f"Invalid identity in {path.name}", "storage_invalid", 503)
    if len(ids) != len(set(ids)):
        _fail(f"Duplicate identity in {path.name}", "storage_invalid", 503)
    return rows


def source_snapshot():
    """Read-only link/owner registry adapter; never writes source records."""
    if (STATE / "accounts.json").exists():
        profiles = _rows(STATE / "accounts.json", "profiles")
    else:
        try:
            from . import fresh_accounts as FA
        except ImportError:
            import fresh_accounts as FA
        profiles = FA._registry()["profiles"]
        ids = [row.get("id") for row in profiles if isinstance(row, dict)]
        if len(ids) != len(profiles) or len(ids) != len(set(ids)):
            _fail("Malformed existing account registry", "storage_invalid", 503)
        for pid in ids:
            _id(pid, "account id")
    tests = _rows(STATE / "campaigns.json", "campaigns")
    ecs = _rows(STATE / "episode_cards.json", "cards")
    batches = _rows(STATE / "usr_workflow.json", "reel_schedule_batches", "batch_id", optional=True)
    for row in tests:
        if row.get("profile_id") not in (None, ""):
            _id(row["profile_id"], "Test account")
    for row in ecs:
        workspace = row.get("workspace") if row.get("workspace") is not None else {}
        if not isinstance(workspace, dict) or not isinstance(workspace.get("test_assignments", []), list):
            _fail("Malformed Episode Card workspace", "storage_invalid", 503)
        if workspace.get("profile_id") not in (None, ""):
            _id(workspace["profile_id"], "Episode Card account")
        for assignment in workspace.get("test_assignments", []):
            if not isinstance(assignment, dict) or not assignment.get("test_id"):
                _fail("Malformed Episode Card assignment", "storage_invalid", 503)
            _id(assignment["test_id"], "Episode Card Test")
            if assignment.get("profile_id") not in (None, ""):
                _id(assignment["profile_id"], "Episode Card assigned account")
    for row in batches:
        if not isinstance(row.get("posts", []), list):
            _fail("Malformed Reel batch posts", "storage_invalid", 503)
        for post in row.get("posts", []):
            if not isinstance(post, dict):
                _fail("Malformed Reel batch post", "storage_invalid", 503)
            if post.get("profile_id") not in (None, ""):
                _id(post["profile_id"], "Reel batch account")
    team = _read(STATE / "team.json", {"members": [], "ai": {}})
    if not isinstance(team, dict) or not isinstance(team.get("members"), list) or not isinstance(team.get("ai", {}), dict):
        _fail("Malformed team.json", "storage_invalid", 503)
    owners = [{"id": "you", "label": "You", "active": True},
              {"id": "codex", "label": "Codex", "active": True},
              {"id": "ai", "label": str(team.get("ai", {}).get("name") or "AI"), "active": True}]
    seen = {row["id"] for row in owners}
    for row in team["members"]:
        if not isinstance(row, dict):
            _fail("Malformed team member", "storage_invalid", 503)
        member_id = _id(row.get("id"), "team member id")
        if member_id in seen:
            _fail("Duplicate or reserved team member id", "storage_invalid", 503)
        seen.add(member_id)
        label = " · ".join(str(row.get(k) or "").strip() for k in ("title", "name") if row.get(k)) or member_id
        owners.append({"id": member_id, "label": label, "active": True})
    return {"profiles": profiles, "tests": tests, "ecs": ecs, "batches": batches, "owners": owners}


def rule_snapshot():
    """Reuse the operating state's rules without recursively reading this plan."""
    try:
        from . import operating_state as OS
    except ImportError:
        import operating_state as OS
    state = OS.build(include_work_plan=False)
    if state.get("errors"):
        _fail("Current task rules are unavailable; resolve the operating-state errors", "source_unavailable", 503)
    return {key: state.get(key, [] if key != "generated_at" else None)
            for key in ("tasks", "accounts", "tests", "reads", "generated_at")}


def _active(row):
    return bool(row) and not (OW.enabled() and OW.qualification_failed(row)) and not any(row.get(key) for key in ("archived", "discarded", "failed", "deleted_at", "archived_at")) and row.get("active") is not False and row.get("enabled") is not False


def _source_contexts(sources, rules):
    """Fresh checks take source locks, so compute them before any planning lock."""
    try:
        from . import fresh_accounts as FA
    except ImportError:
        import fresh_accounts as FA
    at = datetime.fromisoformat(rules["generated_at"].replace("Z", "+00:00")) if rules.get("generated_at") else None
    sources["fresh_contexts"] = {p["id"]: FA._view(p, now=at) for p in sources["profiles"] if p.get("account_origin") == "fresh"}
    return sources


def _rule_seeds(sources, rules):
    """Translate already-declared work, never infer a new test or production slate."""
    profiles = {row["id"]: row for row in sources["profiles"]}
    tests = {row["id"]: row for row in sources["tests"]}
    test_state = {row["id"]: row for row in rules.get("tests", [])}
    batches = {row["batch_id"]: row for row in sources["batches"]}
    ecs = {row["id"]: row for row in sources["ecs"]}
    kinds = {"route": "account_setup", "fresh-setup": "account_setup", "declare": "qualification_prep",
             "stage-a": "cluster_format_selection", "batch": "reel_batch", "publication": "reel_scheduling",
             "prod-review": "production_review"}
    cadence = {"stories": "stories", "carousels": "carousel", "normal_reels": "production_supply", "trial_reels": "reel_batch"}
    result = {}
    for row in rules.get("tasks", []):
        if not isinstance(row, dict) or row.get("done_at") or row.get("status") in ("done", "cancelled", "waiting") or row.get("eligible") is False:
            continue
        candidates = row.get("planning_items", []) if row.get("kind") == "goal" and not row.get("stored") else [row]
        for item in candidates:
            rid = _text(item.get("id"), "rule id", 200, True)
            prefix = rid.split(":", 1)[0]
            if prefix == "audience":
                published = test_state.get(row.get("target"), {}).get("first_published_at")
                at = rules.get("generated_at")
                if not published or not at or datetime.fromisoformat(at.replace("Z", "+00:00")) - datetime.fromisoformat(published.replace("Z", "+00:00")) < timedelta(hours=72):
                    continue
            key = rid if prefix == "fresh-setup" else "rule:" + rid
            if item.get("period"):
                key += ":" + _date(item["period"])
            kind = cadence.get(item.get("metric")) if row.get("kind") == "goal" and not row.get("stored") else kinds.get(prefix, row.get("kind"))
            if kind not in KINDS:
                kind = kinds.get(prefix, "test" if row.get("kind") == "test" else "custom")
            if row.get("kind") == "goal" and not row.get("stored") and item.get("metric") not in cadence:
                continue  # a money/KPI shortfall is not an invented content assignment
            links = copy.deepcopy(row.get("links") or {})
            for field in LINK_KEYS:
                if item.get(field):
                    links[field] = copy.deepcopy(item[field])
            target = row.get("target")
            if row.get("kind") in ("account", "account_setup") and target in profiles:
                links["profile_id"] = target
            elif row.get("kind") == "test" and target in tests:
                links["test_id"] = target
            if prefix == "publication" and rid[12:] in batches:
                links["reel_batch_id"] = rid[12:]
            if links.get("test_id") in tests:
                links["profile_id"] = tests[links["test_id"]].get("profile_id")
            links = {k: v for k, v in links.items() if v not in (None, "", [])}
            if any(not _active(profiles.get(links[k])) for k in ("profile_id",) if links.get(k)) or any(not _active(tests.get(links[k])) for k in ("test_id",) if links.get(k)):
                continue
            if any(not _active(ecs.get(eid)) or (ecs[eid].get("workspace") or {}).get("deleted_at") or (ecs[eid].get("workspace") or {}).get("archived_at") for eid in links.get("ec_ids", [links["ec_id"]] if links.get("ec_id") else [])):
                continue
            owner = item.get("owner") or row.get("owner") or "you"   # v166: a planning item may carry its own owner
            stamp = tests.get(links.get("test_id"), {}).get("created") or profiles.get(links.get("profile_id"), {}).get("created_at")
            try:
                stamp = _now(stamp) if stamp else "1970-01-01T00:00:00Z"
            except WorkPlanningError:
                stamp = "1970-01-01T00:00:00Z"
            task = _new_task(key, kind, item.get("title") or row.get("title"), owner, None, links, stamp)
            task["owner_label"] = item.get("owner_label") or row.get("owner_label") or next((r["label"] for r in sources["owners"] if r["id"] == owner), owner)
            task["details"] = item.get("detail") or row.get("detail") or row.get("details") or ""
            task["done_checks"] = copy.deepcopy(row.get("done_checks") or [{"text": "Verify the linked work and record its result", "done": False}])
            _validate_task(task)
            _validate_links(links, sources)
            result[key] = task
    return result


def _test_date(camp):
    value = camp.get("planned_start") or camp.get("start")
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        _fail("Invalid Test planned start", "storage_invalid", 503)
    if len(value) > 10:
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            _fail("Invalid Test planned start", "storage_invalid", 503)
    return _date(value[:10])


def _source_id(key):
    return "wp_" + hashlib.sha256(key.encode()).hexdigest()[:24]


def _new_task(key, kind, title, owner, scheduled_date, links, stamp, origin="manual"):
    return {"id": _source_id(key), "source_key": key, "kind": kind, "title": title,
            "details": "", "scheduled_date": scheduled_date, "scheduled_origin": origin,
            "owner": owner, "owner_label": {"you": "You", "codex": "Codex", "ai": "AI"}.get(owner, owner),
            "status": "planned", "links": links, "done_evidence": "", "done_checks": [], "created_at": stamp,
            "updated_at": stamp, "history": []}


def _test_owner(camp, sources):
    """Owner 2026-10-22: a Test's planner task follows the assignment rules (core/assignments.py): its takeover if any, else
    the COO while the account is still in setup (nothing posted on a Qualification test), else the lead (CEO)."""
    try:
        import assignments as AS
        v = AS.view()
        role = ((v.get("overrides") or {}).get(camp.get("id")) or {}).get("role")
        if not role:
            posted = bool(camp.get("first_published_at") or (camp.get("qualification_read") or {}).get("rows"))
            role = (v.get("defaults") or {}).get("ops" if camp.get("ofm_stage") == "account_qualification" and not posted else "you")
        role = {"dot": "ai", "ceo_dot": "ai", "claude": "codex"}.get(role, role)
        row = next((r for r in sources.get("owners") or [] if r.get("id") == role), None)
        return (role, row["label"]) if row and role != "codex" else None
    except Exception:
        return None


def test_task_seed(camp, *, now=None):
    """Embed this value in the source Test's atomic create/explicit activation."""
    tid, pid = _id(camp.get("id")), _id(camp.get("profile_id"), "profile_id")
    stamp = _now(now)
    return _new_task("test:" + tid, "test", "Test: " + str(camp.get("name") or camp.get("label") or tid),
                     "codex", None, {"profile_id": pid, "test_id": tid}, stamp, "source")


def account_setup_task_seed(profile, *, now=None):
    """No assumed work day or readiness; the operator chooses the date."""
    pid = _id(profile.get("id"))
    return _new_task("fresh-setup:" + pid, "account_setup", "Set up account: " + str(profile.get("label") or pid),
                     "you", None, {"profile_id": pid}, _now(now))


def _validate_task(task):
    if not isinstance(task, dict):
        _fail("Malformed planning task")
    _id(task.get("id"))
    key = _text(task.get("source_key"), "source_key", 240, True)
    if task["id"] != _source_id(key) or not key.startswith(("manual:", "test:", "fresh-setup:", "rule:")):
        _fail("Task identity does not match source")
    if task.get("kind") not in KINDS or task.get("status") not in STATUSES:
        _fail("Invalid task kind or status")
    _text(task.get("title"), "title", 240, True)
    _text(task.get("details"), "details", 8000)
    _date(task.get("scheduled_date"))
    if task.get("scheduled_origin") not in ("source", "manual"):
        _fail("Invalid date origin")
    _id(task.get("owner"), "owner")
    _text(task.get("owner_label"), "owner label", 240, True)
    evidence = _text(task.get("done_evidence"), "done_evidence", 8000)
    checks = task.get("done_checks", [])
    if not isinstance(checks, list) or len(checks) > 20:
        _fail("done_checks must contain at most 20 checks")
    for check in checks:
        if not isinstance(check, dict) or set(check) != {"text", "done"} or type(check["done"]) is not bool:
            _fail("Each done check requires text and a boolean done")
        _text(check["text"], "done check", 240, True)
    if task["status"] == "done" and not evidence:
        _fail("Done requires completion evidence")
    if task["status"] == "done" and any(not check["done"] for check in checks):
        _fail("Complete every defined done check before marking done")
    _link_shape(task.get("links"))
    if key.startswith("test:") and (task["kind"] != "test" or set(task["links"]) != {"profile_id", "test_id"} or task["links"]["test_id"] != key[5:]):
        _fail("Test source identity mismatch")
    if key.startswith("fresh-setup:") and (task["kind"] != "account_setup" or task["links"] != {"profile_id": key[12:]}):
        _fail("Account source identity mismatch")
    for field in ("created_at", "updated_at"):
        _now(task.get(field)) if task.get(field) else _fail("Missing task timestamp")
    if not isinstance(task.get("history"), list):
        _fail("Missing audit history")
    for row in task["history"]:
        if not isinstance(row, dict) or not all(k in row for k in ("at", "action", "reason", "changes")):
            _fail("Malformed task audit")
        _now(row["at"])
        _text(row["action"], "audit action", 80, True)
        _text(row["reason"], "audit reason", 2000, True)
        if not isinstance(row["changes"], dict):
            _fail("Malformed audit changes")


def _store():
    data = _read(STORE, {"schema_version": 1, "tasks": [], "receipts": []})
    try:
        if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("tasks"), list) or not isinstance(data.get("receipts"), list):
            _fail("Malformed work planning store")
        ids, keys, requests = set(), set(), set()
        for task in data["tasks"]:
            _validate_task(task)
            if task["id"] in ids or task["source_key"] in keys:
                _fail("Duplicate planning identity")
            ids.add(task["id"]); keys.add(task["source_key"])
        for row in data["receipts"]:
            if not isinstance(row, dict) or not all(k in row for k in ("request_id", "fingerprint", "task_id")):
                _fail("Malformed request receipt")
            _id(row["request_id"], "request_id")
            if row["request_id"] in requests or row["task_id"] not in ids or not re.fullmatch(r"[a-f0-9]{64}", row["fingerprint"]):
                _fail("Invalid request receipt")
            requests.add(row["request_id"])
    except (WorkPlanningError, ValueError, TypeError):
        _fail("Malformed work_planning.json; no work was changed", "storage_invalid", 503)
    return data


def _effective(data, sources, rules=None):
    rules = rules or {}
    seeds = _rule_seeds(sources, rules)
    tasks = {task["id"]: copy.deepcopy(task) for task in data["tasks"]}
    for seed in seeds.values():
        task = tasks.setdefault(seed["id"], copy.deepcopy(seed))
        task["links"] = copy.deepcopy(seed["links"])
        # Correct only recognisable legacy generated carousel wording. Retain
        # manual edits, dates, owners, status, evidence, history and closed work.
        if task["source_key"].startswith("rule:goal:carousels:") and task["status"] not in ("done", "cancelled"):
            edited = {field for event in task.get("history", []) for field in event.get("changes", {})}
            if "title" not in edited and re.fullmatch(r".+: prepare or log this week's Carousels posted", task["title"]):
                task["title"] = seed["title"]
            if "details" not in edited and re.fullmatch(r"[\d.]+ of [\d.]+ this week\. Use the approved account cadence and content plan\.", task["details"]):
                task["details"] = seed["details"]
    for task in tasks.values():
        if not task["source_key"].startswith("manual:"):
            task["source_eligible"] = task["source_key"] in seeds
    for collection, prefix, kind in (("tests", "test:", "test"), ("profiles", "fresh-setup:", "account_setup")):
        for source in sources[collection]:
            seed = source.get("work_planning_seed")
            if seed is None:
                continue
            try:
                _validate_task(seed)
                key = prefix + source["id"]
                expected_links = {"profile_id": source["profile_id"], "test_id": source["id"]} if kind == "test" else {"profile_id": source["id"]}
                seed_links_valid = (set(seed["links"]) == {"profile_id", "test_id"} and seed["links"]["test_id"] == source["id"]) if kind == "test" else seed["links"] == expected_links
                if seed["source_key"] != key or seed["kind"] != kind or not seed_links_valid:
                    _fail("Seed identity mismatch")
                task = tasks.setdefault(seed["id"], copy.deepcopy(seed))
                if task["source_key"] != key or task["kind"] != kind:
                    _fail("Source task identity mismatch")
                # A Test may be reassigned by the separately guarded Test controls.
                # Its stable source task always points to its authoritative account.
                task["links"] = expected_links
                if kind == "test" and task.get("owner") == "codex" and not any("owner" in (e.get("changes") or {}) for e in task.get("history") or []):
                    who = _test_owner(source, sources)
                    if who:
                        task["owner"], task["owner_label"] = who
                task["source_eligible"] = _active(source) and _active(next((p for p in sources["profiles"] if p["id"] == expected_links["profile_id"]), None))
                if kind == "test":
                    task["linked_test_planned_start"] = source.get("planned_start") or source.get("start") or None
                    # A Test start is a reference, never an automatically assigned workday.
                    task["source_eligible"] &= not bool(source.get("first_published_at") or (source.get("qualification_read") or {}).get("rows")) and not any(s["links"].get("test_id") == source["id"] for s in seeds.values())
            except (KeyError, TypeError, ValueError):
                _fail("Malformed work planning source seed", "storage_invalid", 503)
    for task in tasks.values():
        task["source_constraints"] = [copy.deepcopy(r) for r in rules.get("reads", []) if task["links"].get("test_id") and r.get("test_id") == task["links"]["test_id"]]
        if task["links"].get("test_id"):
            linked = next((t for t in sources["tests"] if t["id"] == task["links"]["test_id"]), {})
            task["linked_test_planned_start"] = linked.get("planned_start") or linked.get("start") or None
        if task["kind"] == "account_setup" and task["source_key"].startswith("fresh-setup:"):
            profile = next((p for p in sources["profiles"] if p["id"] == task["links"].get("profile_id")), None)
            setup = sources.get("fresh_contexts", {}).get(task["links"].get("profile_id"))
            if profile and setup:
                task["source_eligible"] = _active(profile) and not setup["status"]["qualification_ready"]
                task["source_waiting"] = not setup["status"]["error"] and all(c["confirmed"] for c in setup["checks"]) and bool(setup["cooldown"].get("ready_at")) and not setup["cooldown"]["ready"]
    return sorted(tasks.values(), key=lambda task: task["id"])


def _revision(data, tasks, sources):
    # Source assignment/owner changes stale a form even for unseeded linked records.
    return _digest({"tasks": tasks, "receipts": data["receipts"], "choices": _choices(sources, tasks)})


def _choices(sources, tasks):
    owners = copy.deepcopy(sources["owners"])
    for task in tasks:
        if not any(row["id"] == task["owner"] for row in owners):
            owners.append({"id": task["owner"], "label": task["owner_label"], "active": False})
    return {"owners": owners,
            "accounts": [{"id": row["id"], "label": row.get("label") or row["id"], "archived": bool(row.get("archived"))} for row in sources["profiles"]],
            "tests": [{"id": row["id"], "label": row.get("name") or row.get("label") or row["id"], "profile_id": row.get("profile_id"), "archived": bool(row.get("archived"))} for row in sources["tests"]],
            "ecs": [{"id": row["id"], "label": row.get("title") or row["id"], "profile_id": (row.get("workspace") or {}).get("profile_id"), "test_assignments": copy.deepcopy((row.get("workspace") or {}).get("test_assignments", []))} for row in sources["ecs"]],
            "reel_batches": [{"id": row["batch_id"], "label": row.get("label") or row["batch_id"], "profile_ids": sorted({post["profile_id"] for post in row.get("posts", []) if post.get("profile_id")})} for row in sources["batches"]]}


def view(*, week=None, date=None, task_id=None, now=None, rules=None, include_all=False):
    """Pure read: no task materialization, lock files, migration or audit writes."""
    today = _date(date) if date is not None else _now(now)[:10] if now is not None else datetime.now(TEAM_TZ).date().isoformat()
    selected = Date.fromisoformat(_date(week) if week is not None else today)
    monday = selected - timedelta(days=selected.weekday())
    end = (monday + timedelta(days=7)).isoformat()
    data, sources = _store(), source_snapshot()
    rules = rule_snapshot() if rules is None else rules
    sources = _source_contexts(sources, rules)
    tasks = _effective(data, sources, rules)
    display = [{**task, "links_editable": task["source_key"].startswith("manual:"), "is_overdue": bool(task["scheduled_date"] and task["scheduled_date"] < today and task["status"] in UNFINISHED)} for task in tasks]
    # Readiness is displayed separately from human completion. Never marks work
    # Done, promotes an account or starts a qualification/read clock.
    try:
        from . import fresh_accounts as FA
    except ImportError:
        import fresh_accounts as FA
    for task in display:
        if task["kind"] == "account_setup" and task["links"].get("profile_id"):
            try:
                profile = next(row for row in sources["profiles"] if row["id"] == task["links"]["profile_id"])
                snapshot = sources.get("fresh_contexts", {}).get(profile["id"]) or FA._view(profile, now=datetime.fromisoformat(_now(now).replace("Z", "+00:00")))
                setup = {**snapshot, **snapshot["status"]}
                task["setup_context"] = {"profile_id": task["links"]["profile_id"],
                    "qualification_ready": setup["qualification_ready"],
                    "missing": setup.get("missing", []),
                    "cooldown_until": setup.get("cooldown", {}).get("ready_at")}
            except FA.Error as exc:
                task["setup_context"] = {"profile_id": task["links"]["profile_id"], "error": str(exc)}
            except StopIteration:
                task["setup_context"] = {"profile_id": task["links"]["profile_id"], "error": "Linked account is unavailable"}
    def stale_route(task):
        key = task["source_key"]
        if not OW.enabled() or not key.startswith("rule:route:") or task.get("source_eligible", True):
            return False
        # Suppress the derived reminder only; keep the stored record, edits and
        # calendar history. An independently stored manual task stays actionable.
        return not any(r.get("id") == key[5:] and r.get("stored") for r in rules.get("tasks", []))
    selected_tasks = [task for task in display if task["scheduled_date"] == today] if date is not None and week is None else [task for task in display if task["scheduled_date"] and monday.isoformat() <= task["scheduled_date"] < end]
    result = {"ok": True, "revision": _revision(data, tasks, sources), "week_start": monday.isoformat(),
              "tasks": selected_tasks, "unscheduled": [task for task in display if task["scheduled_date"] is None and task["status"] in UNFINISHED and task.get("source_eligible", True) and not task.get("source_waiting")],
              "waiting": [task for task in display if (task["status"] == "waiting" or task.get("source_waiting")) and task["status"] not in ("done", "cancelled") and task.get("source_eligible", True)],
              "today": {"date": today, "tasks": [task for task in display if task["status"] != "waiting" and not task.get("source_waiting") and not stale_route(task) and (task["scheduled_date"] == today or task["is_overdue"])],
                        "waiting": [task for task in display if (task["status"] == "waiting" or task.get("source_waiting")) and task["status"] not in ("done", "cancelled") and task.get("source_eligible", True) and (task["scheduled_date"] is None or task["scheduled_date"] <= today)]},
              "choices": _choices(sources, tasks), "kinds": list(KINDS), "kind_choices": [{"id": key, "label": value} for key, value in KIND_LABELS.items()], "statuses": list(STATUSES)}
    if include_all:
        result["all_tasks"] = display
    if task_id is not None:
        _id(task_id, "task_id")
        task = next((task for task in display if task["id"] == task_id), None)
        if task is None:
            _fail("Planning task not found", "not_found", 404)
        result.update(task=task, tasks=[task])
    return result


def _link_shape(links):
    if not isinstance(links, dict) or set(links) - LINK_KEYS:
        _fail("Invalid task links")
    for key, value in links.items():
        if key == "ec_ids":
            if not isinstance(value, list) or len(value) > 100 or any(not isinstance(item, str) for item in value) or len(value) != len(set(value)):
                _fail("ec_ids must be at most 100 unique EC IDs")
            for item in value:
                _id(item, "ec_id")
        else:
            _id(value, key)
    if "ec_ids" in links and "ec_id" in links:
        _fail("Use ec_ids or ec_id, not both")


def _validate_links(links, sources):
    _link_shape(links)
    index = {"profile_id": {row["id"]: row for row in sources["profiles"]},
             "test_id": {row["id"]: row for row in sources["tests"]},
             "ec_id": {row["id"]: row for row in sources["ecs"]},
             "reel_batch_id": {row["batch_id"]: row for row in sources["batches"]}}
    for key, value in links.items():
        if key == "ec_ids":
            if any(item not in index["ec_id"] for item in value):
                _fail("Unknown EC in ec_ids")
        elif value not in index[key]:
            _fail(f"Unknown {key}: {value}")
    profile_ids = {links["profile_id"]} if "profile_id" in links else set()
    test = index["test_id"].get(links.get("test_id"))
    linked_ec_ids = links.get("ec_ids", [links["ec_id"]] if "ec_id" in links else [])
    if test and test.get("profile_id"):
        profile_ids.add(test["profile_id"])
    for ec_id in linked_ec_ids:
        workspace = index["ec_id"][ec_id].get("workspace") or {}
        if workspace.get("profile_id"):
            profile_ids.add(workspace["profile_id"])
        assignments = workspace.get("test_assignments") or []
        if test and assignments:
            relevant = [row for row in assignments if row.get("test_id") == test["id"]]
            if not relevant:
                _fail("Episode Card belongs to a different Test")
            if any(row.get("profile_id") and row["profile_id"] != test.get("profile_id") for row in relevant):
                _fail("Episode Card assignment account does not match Test")
    if len(profile_ids) > 1:
        _fail("Linked account, Test and Episode Card do not match")
    batch = index["reel_batch_id"].get(links.get("reel_batch_id"))
    if batch and profile_ids:
        posts = batch.get("posts", [])
        if not isinstance(posts, list) or any(not isinstance(row, dict) for row in posts):
            _fail("Malformed Reel batch", "storage_invalid", 503)
        known = {row.get("profile_id") for row in posts if row.get("profile_id")}
        if known and not profile_ids <= known:
            _fail("Reel batch belongs to a different account")
    if batch:
        known_tests = {row.get("test_id") or row.get("campaign_id") for row in batch.get("posts", []) if row.get("test_id") or row.get("campaign_id")}
        if batch.get("test_id") or batch.get("campaign_id"):
            known_tests.add(batch.get("test_id") or batch.get("campaign_id"))
        if test and known_tests and test["id"] not in known_tests:
            _fail("Reel batch belongs to a different Test")
        # Only compare explicit canonical ec_id fields; numbered `ec` slots in
        # imported ledgers are not Episode Card IDs.
        known_ecs = {row["ec_id"] for row in batch.get("posts", []) if row.get("ec_id")}
        if known_ecs and not set(linked_ec_ids) <= known_ecs:
            _fail("Reel batch does not contain the linked Episode Cards")


@contextmanager
def _lock():
    with _registry.lock:
        path = str(STORE.resolve())
        held = getattr(_registry.local, "path", None)
        if held is not None:
            if held != path:
                _fail("Cannot nest planning stores", "storage_invalid", 503)
            yield
            return
        STORE.parent.mkdir(parents=True, exist_ok=True)
        with STORE.with_name(".work_planning.lock").open("a+b") as handle:
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"0"); handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                _registry.local.path = path
                yield
            finally:
                del _registry.local.path
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _write(data):
    previous = STORE.stat() if STORE.exists() else None
    fd, name = tempfile.mkstemp(prefix=".work-planning-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n"); handle.flush()
            if previous is not None:
                if hasattr(os, "fchown"):
                    current = os.fstat(handle.fileno())
                    if (current.st_uid, current.st_gid) != (previous.st_uid, previous.st_gid):
                        os.fchown(handle.fileno(), previous.st_uid, previous.st_gid)
                os.chmod(name, stat.S_IMODE(previous.st_mode))
            os.fsync(handle.fileno())
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _persistable(task):
    return {key: copy.deepcopy(value) for key, value in task.items() if key not in ("is_overdue", "linked_test_planned_start", "links_editable", "source_eligible", "source_waiting", "source_constraints")}


def _source_audit(task, stored, stamp):
    if stored is None:
        return
    changes = {key: {"from": stored.get(key), "to": copy.deepcopy(task.get(key))} for key in ("links", "scheduled_date") if stored.get(key) != task.get(key)}
    if changes:
        task["history"].append({"at": stamp, "action": "source_sync", "reason": "Linked source plan changed", "changes": changes})
        task["updated_at"] = stamp


def _task_response(task):
    return {**copy.deepcopy(task), "links_editable": task["source_key"].startswith("manual:")}


@_storage_errors()
def apply(action, *, task_id=None, patch=None, expected_revision=None, request_id=None, reason="", now=None):
    """Atomic local POST; caller holds source campaigns_lock before this lock.

    Exact retry receipts are committed with the task. Source hooks and API writes
    use the same outer lock so link validation cannot race Test reassignment.
    """
    if action not in ("create", "update", "status"):
        _fail("Unknown planning action")
    request_id = _id(request_id, "request_id")
    reason = _text(reason, "reason", 2000, True)
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_revision):
        _fail("A current revision is required", "revision_required", 409)
    if not isinstance(patch, dict):
        _fail("patch must be an object")
    if set(patch) - (EDITABLE | ({"kind"} if action == "create" else set())):
        _fail("Unknown or immutable task fields")
    if action == "status" and (set(patch) - {"status", "done_evidence", "done_checks"} or "status" not in patch):
        _fail("status action requires status and optional done_evidence")
    if action == "create" and task_id is not None:
        _fail("Creation assigns its own task ID")
    if action != "create":
        _id(task_id, "task_id")
    fingerprint = _digest({"action": action, "task_id": task_id, "patch": patch, "reason": reason, "expected_revision": expected_revision})
    stamp = _now(now)
    # The API already holds campaigns_lock. Read rules before the planner lock
    # so Fresh/account source locks can never invert that order.
    sources, rules = source_snapshot(), rule_snapshot()
    sources = _source_contexts(sources, rules)
    with _lock():
        data = _store()
        tasks = _effective(data, sources, rules)
        receipt = next((row for row in data["receipts"] if row["request_id"] == request_id), None)
        if receipt:
            if receipt["fingerprint"] != fingerprint:
                _fail("Request ID was already used for a different edit", "request_conflict", 409)
            return {"ok": True, "revision": _revision(data, tasks, sources), "task": _task_response(next(task for task in tasks if task["id"] == receipt["task_id"])), "replayed": True}
        if expected_revision != _revision(data, tasks, sources):
            _fail("Work changed; reload before saving", "revision_conflict", 409)
        if action == "create":
            if not {"kind", "title", "owner"} <= set(patch):
                _fail("kind, title and owner are required")
            _id(patch["owner"], "owner")
            task = _new_task("manual:" + request_id, patch["kind"], patch["title"], patch["owner"], None, {}, stamp)
            if any(row["id"] == task["id"] for row in tasks):
                _fail("Task identity already exists", "request_conflict", 409)
            before = {}
        else:
            task = next((copy.deepcopy(row) for row in tasks if row["id"] == task_id), None)
            if task is None:
                _fail("Planning task not found", "not_found", 404)
            _source_audit(task, next((row for row in data["tasks"] if row["id"] == task_id), None), stamp)
            before = copy.deepcopy(task)
        if "links" in patch and not task["source_key"].startswith("manual:") and patch["links"] != task["links"]:
            _fail("Source task links are fixed")
        for key, value in patch.items():
            task[key] = copy.deepcopy(value)
        if "scheduled_date" in patch:
            task["scheduled_origin"] = "manual"
        if "owner" in patch and (action == "create" or patch["owner"] != before["owner"]):
            owner = next((row for row in sources["owners"] if row["id"] == patch["owner"] and row.get("active", True)), None)
            if owner is None:
                _fail("Choose a current owner")
            task["owner_label"] = owner["label"]
        _validate_task(task)
        # Unchanged historical links remain readable/editable after source removal.
        if action == "create" or task["links"] != before.get("links"):
            _validate_links(task["links"], sources)
        changes = {key: {"from": before.get(key), "to": copy.deepcopy(task[key])} for key in EDITABLE | {"kind", "scheduled_origin"} if before.get(key) != task.get(key)}
        task["updated_at"] = stamp
        if task["status"] == "done" and before.get("status") != "done":
            task["done_at"] = stamp
        if task["status"] == "cancelled" and before.get("status") != "cancelled":
            task["cancelled_at"] = stamp
        task["history"].append({"at": stamp, "action": action, "reason": reason, "request_id": request_id, "changes": changes})
        data["tasks"] = [row for row in data["tasks"] if row["id"] != task["id"]] + [_persistable(task)]
        data["receipts"].append({"request_id": request_id, "fingerprint": fingerprint, "task_id": task["id"]})
        try:
            _write(data)
        except OSError:
            _fail("Planning task could not be saved; retry the same request", "storage_error", 503)
        tasks = _effective(data, sources, rules)
        return {"ok": True, "revision": _revision(data, tasks, sources), "task": _task_response(next(row for row in tasks if row["id"] == task["id"])), "replayed": False}


@_storage_errors("planning_pending")
def _ensure(source, collection, prefix):
    """Materialize a durable seed only; never imports historical unseeded sources."""
    source_id = _id(source.get("id"))
    sources, rules = source_snapshot(), rule_snapshot()
    sources = _source_contexts(sources, rules)
    with _lock():
        data = _store()
        authoritative = next((row for row in sources[collection] if row["id"] == source_id), None)
        if authoritative is None or authoritative.get("work_planning_seed") is None:
            _fail("Source must be saved with its planning seed first", "source_seed_required", 409)
        tasks = _effective(data, sources, rules)
        task = next(row for row in tasks if row["source_key"] == prefix + source_id)
        stored = next((row for row in data["tasks"] if row["id"] == task["id"]), None)
        canonical = _persistable(task)
        changed = stored != canonical
        if changed:
            if stored:
                # Only source-owned metadata changes; user evidence and ownership survive.
                _source_audit(canonical, stored, _now())
            data["tasks"] = [row for row in data["tasks"] if row["id"] != task["id"]] + [canonical]
            try:
                _write(data)
            except OSError:
                _fail("Source saved; planning materialization is pending", "planning_pending", 503)
            tasks = _effective(data, sources, rules)
        return {"ok": True, "revision": _revision(data, tasks, sources), "task": _task_response(next(row for row in tasks if row["id"] == task["id"])), "replayed": not changed}


def ensure_test_task(camp):
    return _ensure(camp, "tests", "test:")


def ensure_account_setup_task(profile):
    return _ensure(profile, "profiles", "fresh-setup:")
