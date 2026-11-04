"""Operator-controlled market research workspace.

Adding a creator here is intentionally state-only.  A browser scrape can start only
through the explicit ``queue_scrape`` dashboard action (or an explicit scheduled time).
Research evidence remains in ``core/state/research``; this file stores UI workflow state.
"""
from __future__ import annotations

import json
import re
import threading
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "state" / "research_workspace.json"
_LOCK = threading.RLock()
_HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def normalize_handle(value: Any) -> str:
    raw = str(value or "").strip().rstrip("/")
    if "instagram.com/" in raw.lower():
        raw = re.split(r"instagram\.com/", raw, flags=re.I)[-1].split("/")[0].split("?")[0]
    raw = raw.lstrip("@").strip()
    if not _HANDLE_RE.fullmatch(raw):
        raise ValueError(f"invalid Instagram handle: {raw[:40] or 'blank'}")
    return raw.lower()


def parse_handles(value: Any) -> list[str]:
    if isinstance(value, list):
        tokens = value
    else:
        tokens = re.split(r"[\s,]+", str(value or ""))
    result: list[str] = []
    for token in tokens:
        if not str(token or "").strip():
            continue
        handle = normalize_handle(token)
        if handle not in result:
            result.append(handle)
    return result


def _empty() -> dict:
    return {
        "schema_version": "research-workspace.v1",
        "defaults": {"reel_count": 15, "cooldown_days": 14, "schedule_mode": "manual"},
        "creators": {},
        "assignment_requests": [],
        "updated_at": None,
    }


def _load() -> dict:
    base = _empty()
    if STATE_FILE.exists():
        try:
            saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                base.update(saved)
                base["defaults"] = {**_empty()["defaults"], **(saved.get("defaults") or {})}
                base["creators"] = saved.get("creators") or {}
                base["assignment_requests"] = saved.get("assignment_requests") or []
        except Exception:
            pass
    return base


def _save(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = _iso()
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(STATE_FILE)


def _bounded_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def _status(record: dict, now: datetime | None = None) -> dict:
    now = now or _now()
    item = deepcopy(record)
    last = _parse_iso(item.get("last_scraped_at"))
    cooldown = _bounded_int(item.get("cooldown_days"), 14, 0, 365)
    next_allowed = last + timedelta(days=cooldown) if last else None
    item["next_allowed_at"] = _iso(next_allowed) if next_allowed else None
    item["cooldown_remaining_days"] = (
        max(0, int((next_allowed - now).total_seconds() // 86400) + 1)
        if next_allowed and next_allowed > now else 0
    )
    scheduled = _parse_iso(item.get("scheduled_for"))
    item["scheduled_due"] = bool(
        item.get("schedule_mode") == "scheduled" and scheduled and scheduled <= now
    )
    item["can_scrape"] = (
        item.get("status") not in {"queued", "running"}
        and item["cooldown_remaining_days"] == 0
    )
    return item


def snapshot() -> dict:
    with _LOCK:
        state = _load()
    creators = [_status(item) for item in state["creators"].values()]
    creators.sort(key=lambda row: (str(row.get("status")), str(row.get("handle"))))
    return {
        "schema_version": state["schema_version"],
        "defaults": state["defaults"],
        "creators": creators,
        "assignment_requests": state["assignment_requests"][-100:],
        "totals": {
            "staged": len(creators),
            "ready": sum(1 for row in creators if row.get("can_scrape")),
            "scheduled": sum(1 for row in creators if row.get("schedule_mode") == "scheduled"),
            "needs_login": sum(1 for row in creators if row.get("status") == "login_required"),
        },
        "updated_at": state.get("updated_at"),
        "policy": {
            "adding_creators_starts_scrape": False,
            "required_sample": "10 recent + 5 outliers when available",
            "assignment": "New Reels enter Uncategorized until assigned manually or reviewed with Codex.",
        },
    }


def stage_creators(handles: Any, *, reel_count: Any = 15, cooldown_days: Any = 14,
                   schedule_mode: str = "manual", scheduled_for: Any = None) -> dict:
    normalized = parse_handles(handles)
    if not normalized:
        raise ValueError("add at least one Instagram handle or profile URL")
    mode = "scheduled" if str(schedule_mode).lower() == "scheduled" else "manual"
    scheduled = _parse_iso(scheduled_for) if mode == "scheduled" else None
    if mode == "scheduled" and not scheduled:
        raise ValueError("choose a valid scheduled time")
    count = _bounded_int(reel_count, 15, 1, 100)
    cooldown = _bounded_int(cooldown_days, 14, 0, 365)
    added, updated = [], []
    with _LOCK:
        state = _load()
        for handle in normalized:
            existing = state["creators"].get(handle)
            record = existing or {
                "id": f"creator:{handle}", "handle": f"@{handle}", "added_at": _iso(),
                "status": "staged", "last_scraped_at": None, "last_job_id": None,
                "last_error": None, "analysis_status": "not_requested",
            }
            record.update({
                "reel_count": count, "cooldown_days": cooldown, "schedule_mode": mode,
                "scheduled_for": _iso(scheduled) if scheduled else None, "updated_at": _iso(),
            })
            if record.get("status") not in {"queued", "running", "completed", "login_required"}:
                record["status"] = "staged"
            state["creators"][handle] = record
            (updated if existing else added).append(f"@{handle}")
        state["defaults"].update({"reel_count": count, "cooldown_days": cooldown,
                                  "schedule_mode": mode})
        _save(state)
    return {"ok": True, "added": added, "updated": updated, "workspace": snapshot()}


def update_creator(handle: Any, patch: dict) -> dict:
    key = normalize_handle(handle)
    with _LOCK:
        state = _load()
        if key not in state["creators"]:
            raise ValueError("creator is not in the research list")
        record = state["creators"][key]
        if "reel_count" in patch:
            record["reel_count"] = _bounded_int(patch["reel_count"], 15, 1, 100)
        if "cooldown_days" in patch:
            record["cooldown_days"] = _bounded_int(patch["cooldown_days"], 14, 0, 365)
        if "schedule_mode" in patch:
            record["schedule_mode"] = "scheduled" if patch["schedule_mode"] == "scheduled" else "manual"
        if "scheduled_for" in patch:
            scheduled = _parse_iso(patch["scheduled_for"])
            record["scheduled_for"] = _iso(scheduled) if scheduled else None
        if "notes" in patch:
            record["notes"] = str(patch.get("notes") or "")[:1000]
        if "recurring" in patch:   # v185: stays scheduled after each scrape (next = cooldown end)
            record["recurring"] = bool(patch["recurring"])
        record["updated_at"] = _iso()
        _save(state)
    return {"ok": True, "creator": _status(record)}


def remove_creator(handle: Any) -> dict:
    key = normalize_handle(handle)
    with _LOCK:
        state = _load()
        removed = state["creators"].pop(key, None)
        _save(state)
    return {"ok": True, "removed": bool(removed), "handle": f"@{key}"}


def prepare_scrape(handle: Any, *, force: bool = False) -> dict:
    """Validate an explicit scrape request without starting any browser work."""
    key = normalize_handle(handle)
    with _LOCK:
        state = _load()
        record = state["creators"].get(key)
        if not record:
            raise ValueError("add the creator to the research list first")
        current = _status(record)
        if current.get("status") in {"queued", "running"}:
            raise ValueError("this creator already has a scrape in progress")
        if not force and current.get("cooldown_remaining_days", 0) > 0:
            raise ValueError(f"cooldown active for {current['cooldown_remaining_days']} more day(s)")
        return {"handle": key, "reel_count": current["reel_count"], "record": current}


def mark_job(handle: Any, status: str, *, job_id: str | None = None,
             error: str | None = None, finished: bool = False) -> dict:
    key = normalize_handle(handle)
    allowed = {"staged", "queued", "running", "completed", "error", "login_required"}
    if status not in allowed:
        raise ValueError("invalid research status")
    with _LOCK:
        state = _load()
        record = state["creators"].get(key)
        if not record:
            raise ValueError("creator is not in the research list")
        record["status"] = status
        if job_id:
            record["last_job_id"] = job_id
        record["last_error"] = str(error or "")[:300] or None
        if record.get("recurring") and record.get("schedule_mode") == "scheduled" and status == "error":
            record["scheduled_for"] = _iso(_now() + timedelta(hours=6))   # v185: no minute-by-minute retries
        elif record.get("recurring") and status == "login_required":
            record["schedule_mode"], record["scheduled_for"] = "manual", None   # needs a person; no retries
        if finished and status == "completed":
            record["last_scraped_at"] = _iso()
            if record.get("schedule_mode") == "scheduled" and record.get("recurring"):
                # v185 (Vincent 2026-10-26 19:25 ICT, unlimited sources): a recurring creator stays scheduled; the next
                # scrape is when its cooldown ends (the source-supply timer staggers it 6 min from other scans)
                nxt = _now() + timedelta(days=max(1, _bounded_int(record.get("cooldown_days"), 14, 0, 365)))
                record["scheduled_for"] = _iso(nxt)
            elif record.get("schedule_mode") == "scheduled":
                record["schedule_mode"] = "manual"
                record["scheduled_for"] = None
        record["updated_at"] = _iso()
        _save(state)
    return _status(record)


def due_scheduled() -> list[dict]:
    return [row for row in snapshot()["creators"] if row.get("scheduled_due") and row.get("can_scrape")]


def request_assignment(content_ids: Any, mode: str = "codex") -> dict:
    ids = [str(x).strip() for x in (content_ids if isinstance(content_ids, list) else [content_ids])
           if str(x or "").strip()]
    if not ids:
        raise ValueError("select at least one Reel")
    request = {"id": f"assign:{int(_now().timestamp())}", "content_ids": ids,
               "mode": "manual" if mode == "manual" else "codex", "status": "requested",
               "created_at": _iso()}
    with _LOCK:
        state = _load()
        state["assignment_requests"].append(request)
        state["assignment_requests"] = state["assignment_requests"][-200:]
        _save(state)
    return {"ok": True, "request": request}


def request_reevaluation(handle: Any) -> dict:
    key = normalize_handle(handle)
    with _LOCK:
        state = _load()
        record = state["creators"].get(key)
        if not record:
            raise ValueError("creator is not in the research list")
        record["analysis_status"] = "requested"
        record["analysis_requested_at"] = _iso()
        record["updated_at"] = _iso()
        _save(state)
    return {"ok": True, "creator": _status(record)}


def creator_dossier(handle: Any) -> dict:
    """Merge staged workflow state with already-captured evidence. Never scrapes."""
    key = normalize_handle(handle)
    staged = next((x for x in snapshot()["creators"] if normalize_handle(x["handle"]) == key), None)
    if not staged:
        raise ValueError("creator is not in the research list")

    from core import board_data, cluster_intelligence
    from core.research import store

    cards = board_data.competitors().get("cards", [])
    card = next((x for x in cards if normalize_handle(x.get("handle")) == key), {})
    rows = store.get_research_rows(
        approved_only=False, creator_ids=[key], broad_personas=[], positions=[],
        reviewed_from=None, reviewed_to=None, include_evidence=True,
        include_history=False, limit=10,
    ).get("rows", [])
    row = rows[0] if rows else None
    dataset = cluster_intelligence.dataset()
    reels = [x for x in dataset.get("reels", [])
             if normalize_handle(x.get("creator") or "unknown") == key]
    recent = [x for x in reels if "recent" in str(x.get("selection_bucket") or "").lower()][:10]
    outliers = [x for x in reels if any(word in str(x.get("selection_bucket") or "").lower()
                                        for word in ("outlier", "older", "strong"))][:5]
    if not recent:
        recent = reels[:10]
    if not outliers:
        outliers = [x for x in reels if x not in recent][:5]
    cluster_ids = list(dict.fromkeys(str(x.get("normalized_cluster_id")) for x in reels
                                     if x.get("normalized_cluster_id")))
    clusters = [x for x in dataset.get("clusters", []) if str(x.get("id")) in cluster_ids]
    profile_dir = ROOT / "competitors" / key / "profile"
    profile_grid = [f"/profile/{key}/{p.name}" for p in sorted(profile_dir.glob("shot_*"))
                    if p.is_file()]
    return {
        "creator": staged, "card": card, "research_row": row,
        "profile_grid": profile_grid, "recent_reels": recent,
        "outlier_reels": outliers, "clusters": clusters,
        "sample": {"recent": len(recent), "outliers": len(outliers), "ready": len(recent) == 10 and len(outliers) == 5},
    }
