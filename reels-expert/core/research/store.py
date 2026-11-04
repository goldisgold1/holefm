from __future__ import annotations

import json
import threading
from pathlib import Path
from collections import Counter
from collections.abc import Iterable
from typing import Any

from core import config_loader as C

from . import contracts
from . import ids

ROOT = Path(__file__).resolve().parent.parent
RESEARCH_ROOT = ROOT / "state" / "research"
SCHEMA_FILE = RESEARCH_ROOT / "schema_version.json"
BATCHES_FILE = RESEARCH_ROOT / "batches.json"
EVENT_DIR = RESEARCH_ROOT / "events"
INDEX_DIR = RESEARCH_ROOT / "indexes"
INSPECTION_CACHE = RESEARCH_ROOT / "cache"
LATEST_ROWS_FILE = INDEX_DIR / "latest_rows.json"
CREATOR_ALIAS_FILE = INDEX_DIR / "creator_aliases.json"

_LOCK = threading.Lock()


def machine_id() -> str:
    return ids.machine_id()


def now_iso() -> str:
    return contracts.now_iso()


def _load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_research_state():
    # v162: create only what is missing, so a read (connector read guard) never calls mkdir on existing folders
    for d in (RESEARCH_ROOT, EVENT_DIR, INDEX_DIR, INSPECTION_CACHE):
        if not d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
    if not SCHEMA_FILE.exists():
        _save_json(SCHEMA_FILE, {"schema_version": contracts.SCHEMA_VERSION})
    if not BATCHES_FILE.exists():
        _save_json(BATCHES_FILE, {"version": contracts.SCHEMA_VERSION, "batches": []})
    if not LATEST_ROWS_FILE.exists():
        _save_json(LATEST_ROWS_FILE, {})
    if not CREATOR_ALIAS_FILE.exists():
        _save_json(CREATOR_ALIAS_FILE, {})


def event_file(machine: str | None = None) -> Path:
    return EVENT_DIR / f"{machine or machine_id()}.jsonl"


def _iter_event_lines(machine: str | None = None) -> list[str]:
    events = []
    path = event_file(machine)
    if not path.exists():
        return events
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line:
                events.append(line)
    except Exception:
        pass
    return events


def append_event(event: dict) -> dict:
    if not isinstance(event, dict):
        raise ValueError("event must be dict")
    ensure_research_state()
    run_id = event.get("run_id") or ids.make_run_id()
    event_id = event.get("event_id") or ids.make_event_id(
        f"{event.get('event_type', '')}:{event.get('creator_id', '')}:{run_id}"
    )
    payload = {
        "schema_version": contracts.SCHEMA_VERSION,
        "event_id": event_id,
        "run_id": run_id,
        "request_id": event.get("request_id") or ids.make_request_id(),
        "event_type": event.get("event_type", ""),
        "creator_id": event.get("creator_id"),
        "created_at": event.get("created_at", now_iso()),
        "status": event.get("status", "ok"),
        "tool": event.get("tool"),
        "data": event.get("data", {}),
        "missing": event.get("missing", []),
        "warnings": event.get("warnings", []),
        "provenance": event.get("provenance", []),
        "batch_id": event.get("batch_id"),
        "parent_event_id": event.get("parent_event_id"),
        "actor": event.get("actor", C.get("operator", "codex")),
    }
    with _LOCK:
        ef = event_file(event.get("machine_id"))
        ef.parent.mkdir(parents=True, exist_ok=True)
        with ef.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return payload


def append_profile_snapshot(run_id: str, request_id: str, creator_id: str, status: str, data: dict,
                           *, missing=None, warnings=None, provenance=None, machine_id: str | None = None):
    return append_event({
        "run_id": run_id,
        "request_id": request_id,
        "event_type": contracts.ResearchEventNames.profile_snapshot_captured,
        "creator_id": creator_id,
        "status": status,
        "tool": "competitor_profile_get",
        "data": data,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
        "machine_id": machine_id,
    })


def append_content_sample(run_id: str, request_id: str, creator_id: str, status: str, data: dict,
                         *, missing=None, warnings=None, provenance=None, machine_id: str | None = None):
    return append_event({
        "run_id": run_id,
        "request_id": request_id,
        "event_type": contracts.ResearchEventNames.content_sample_captured,
        "creator_id": creator_id,
        "status": status,
        "tool": "competitor_reels_get",
        "data": data,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
        "machine_id": machine_id,
    })


def append_content_inspection(
    run_id: str,
    request_id: str,
    creator_id: str,
    status: str,
    data: dict,
    *,
    missing=None,
    warnings=None,
    provenance=None,
    machine_id: str | None = None,
):
    return append_event({
        "run_id": run_id,
        "request_id": request_id,
        "event_type": contracts.ResearchEventNames.content_inspected,
        "creator_id": creator_id,
        "status": status,
        "tool": "reel_inspect",
        "data": data,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
        "machine_id": machine_id,
    })


def append_comment_sample(
    run_id: str,
    request_id: str,
    creator_id: str,
    status: str,
    data: dict,
    *,
    missing=None,
    warnings=None,
    provenance=None,
    count: int | None = None,
    machine_id: str | None = None,
):
    payload = dict(data)
    if count is not None:
        payload = dict(payload)
        payload["count"] = count
    return append_event({
        "run_id": run_id,
        "request_id": request_id,
        "event_type": contracts.ResearchEventNames.comment_sample_captured,
        "creator_id": creator_id,
        "status": status,
        "tool": "comment_sample_get",
        "data": payload,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
        "machine_id": machine_id,
    })


def append_row_revision(
    run_id: str,
    request_id: str,
    creator_id: str,
    status: str,
    revision_id: str,
    row_id: str,
    parent_revision_id: str | None,
    data: dict,
    *,
    missing=None,
    warnings=None,
    provenance=None,
    actor: str | None = None,
    machine_id: str | None = None,
):
    d = dict(data)
    d["revision_id"] = revision_id
    d["row_id"] = row_id
    d["parent_revision_id"] = parent_revision_id
    d["actor"] = actor or "codex"
    d["framework_marker"] = d.get("framework_marker") or {}
    return append_event({
        "run_id": run_id,
        "request_id": request_id,
        "event_type": contracts.ResearchEventNames.competitor_row_revision_saved,
        "creator_id": creator_id,
        "status": status,
        "tool": "competitor_row_save",
        "data": d,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
        "machine_id": machine_id,
    })


def _iter_events() -> list[dict]:
    ensure_research_state()
    out: list[dict] = []
    for path in sorted(EVENT_DIR.glob("*.jsonl")):
        try:
            for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    out.append(json.loads(ln))
                except Exception:
                    continue
        except Exception:
            continue
    return out


def list_events(limit: int = 200) -> list[dict]:
    ensure_research_state()
    rows = _iter_events()
    rows.sort(key=lambda r: str(r.get("created_at") or r.get("observed_at") or ""))
    return rows[:limit]


def find_content_item(content_id: str) -> dict | None:
    target = contracts.normalize_content_id(content_id)
    for e in sorted(_iter_events(), key=lambda r: str(r.get("created_at") or ""), reverse=True):
        if e.get("event_type") != contracts.ResearchEventNames.content_sample_captured:
            continue
        data = e.get("data") or {}
        for item in data.get("content_items", []) or []:
            if item.get("content_id") == target:
                out = dict(item)
                out.setdefault("creator_id", e.get("creator_id"))
                return out
    return None


def get_row_revisions(row_id: str | None = None) -> list[dict]:
    rows = []
    for e in _iter_events():
        if e.get("event_type") != contracts.ResearchEventNames.competitor_row_revision_saved:
            continue
        data = e.get("data") or {}
        rid = data.get("row_id")
        if row_id and rid != row_id:
            continue
        if row_id is None and not rid:
            continue
        r = dict(data)
        r["creator_id"] = e.get("creator_id")
        r["created_at"] = e.get("created_at")
        r["request_id"] = e.get("request_id")
        rows.append(r)
    return rows


def get_row_leaves(row_id: str) -> list[dict]:
    revisions = get_row_revisions(row_id=row_id)
    if not revisions:
        return []
    by_id = {r.get("revision_id"): r for r in revisions if r.get("revision_id")}
    parents = {r.get("parent_revision_id") for r in revisions if r.get("parent_revision_id")}
    leaves = [r for rid, r in by_id.items() if rid not in parents]
    return sorted(leaves, key=lambda r: str(r.get("created_at") or ""))


def _row_state_counts(rows: Iterable[dict]) -> dict[str, int]:
    c = Counter()
    for r in rows:
        c[str(r.get("state") or "DRAFT")] += 1
    return dict(c)


def _collect_evidence_lookup() -> dict[str, dict]:
    evidence: dict[str, dict] = {}
    for e in _iter_events():
        et = e.get("event_type")
        data = e.get("data") or {}
        if et == contracts.ResearchEventNames.profile_snapshot_captured:
            sid = data.get("snapshot_id")
            if sid:
                evidence[sid] = {
                    "kind": "profile",
                    "source_event_id": e.get("event_id"),
                    "data": {
                        "creator_id": data.get("creator_id"),
                        "profile_snapshot": data,
                    },
                }
        elif et == contracts.ResearchEventNames.content_sample_captured:
            for item in data.get("content_items", []) or []:
                cid = item.get("content_id")
                if cid:
                    evidence[cid] = {"kind": "content", "source_event_id": e.get("event_id"), "data": item}
            sid = data.get("snapshot_id")
            if sid:
                evidence[sid] = {"kind": "content", "source_event_id": e.get("event_id"), "data": data}
        elif et == contracts.ResearchEventNames.content_inspected:
            iid = data.get("inspection_id")
            if iid:
                evidence[iid] = {"kind": "frame", "source_event_id": e.get("event_id"), "data": data}
        elif et == contracts.ResearchEventNames.comment_sample_captured:
            # Keep every comment as a visible text evidence item.
            for c in data.get("comment_samples", []) or []:
                cid = c.get("comment_evidence_id")
                if cid:
                    evidence[cid] = {"kind": "comment", "source_event_id": e.get("event_id"), "data": c}
    return evidence


def _collect_reference_ids(value: Any) -> list[str]:
    """Collect evidence-like IDs from nested row analysis/source/evidence blocks."""
    out: list[str] = []
    if isinstance(value, str):
        if value.startswith(("snap_", "ig:", "e_")):
            out.append(value)
    elif isinstance(value, list):
        for item in value:
            out.extend(_collect_reference_ids(item))
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in {
                "evidence_ref_ids", "content_ids", "inspection_ids", "comment_evidence_ids",
                "profile_snapshot_id", "supporting_reels", "comments_used",
            }:
                out.extend(_collect_reference_ids(item))
    return list(dict.fromkeys(out))


def _to_ts(v: Any) -> str:
    if v is None:
        return ""
    return str(v)


def get_research_rows(
    *,
    approved_only: bool,
    creator_ids: list[str],
    broad_personas: list[str],
    positions: list[str],
    reviewed_from: str | None,
    reviewed_to: str | None,
    include_evidence: bool,
    include_history: bool,
    limit: int,
) -> dict[str, Any]:
    ensure_research_state()
    # group revisions by row_id
    grouped: dict[str, list[dict]] = {}
    for revision in get_row_revisions():
        rid = revision.get("row_id")
        if not rid:
            continue
        grouped.setdefault(rid, []).append(revision)

    evidence_lookup = _collect_evidence_lookup() if include_evidence else {}
    output_rows = []
    conflicts = []
    reviewed_from = reviewed_from or None
    reviewed_to = reviewed_to or None

    for row_id, revisions in grouped.items():
        for r in revisions:
            rev = str(r.get("revision_id") or "")
            if not rev:
                r["revision_id"] = ids.make_revision_id(f"{row_id}:{r.get('state','draft')}")
        sorted_revs = sorted(revisions, key=lambda x: _to_ts(x.get("created_at") or x.get("request_id")), reverse=True)
        leaves = get_row_leaves(row_id)
        if len(leaves) > 1:
            conflicts.append({"row_id": row_id, "conflict_revision_count": len(leaves)})
        head = sorted_revs[0]
        if len(sorted_revs) > 1:
            head = sorted_revs[0]
        candidates: list[dict] = [head]
        if include_history:
            candidates = sorted_revs

        for rev in candidates:
            creator = rev.get("source", {}).get("creator_id") or rev.get("creator_id")
            if creator_ids:
                allowed_creator_ids = {contracts.normalize_creator_id(c) for c in creator_ids}
                allowed_creator_handles = {contracts.creator_handle_from_id(c).lower() for c in creator_ids}
                candidate_norm = contracts.normalize_creator_id(creator) if isinstance(creator, str) and creator else None
                candidate_handle = contracts.creator_handle_from_id(creator).lower() if isinstance(creator, str) and creator else ""
                if (candidate_norm not in allowed_creator_ids) and (candidate_handle not in allowed_creator_handles):
                    continue
            if reviewed_from and _to_ts(rev.get("created_at")) < reviewed_from:
                continue
            if reviewed_to and _to_ts(rev.get("created_at")) > reviewed_to:
                continue

            state = str(rev.get("state") or "")
            if approved_only and state != "APPROVED":
                continue

            analysis = rev.get("analysis") or {}
            if broad_personas:
                bp = str((analysis.get("Broad Persona") or {}).get("value", "")).lower()
                if not any(p.lower() in bp for p in broad_personas):
                    continue
            if positions:
                pv = str((analysis.get("Position") or {}).get("value", "")).lower()
                if not any(p.lower() in pv for p in positions):
                    continue

            row_payload = {
                "row_id": row_id,
                "revision_id": rev.get("revision_id"),
                "parent_revision_id": rev.get("parent_revision_id"),
                "state": state,
                "creator_id": creator,
                "analysis": analysis,
                "source": rev.get("source") or {},
                "evidence": rev.get("evidence") or {},
                "framework_marker": rev.get("framework_marker"),
                "change_note": rev.get("change_note"),
                "reviewed_at": rev.get("created_at"),
                "conflict": len(leaves) > 1,
            }

            if include_evidence:
                refs = _collect_reference_ids({
                    "source": row_payload["source"],
                    "analysis": row_payload["analysis"],
                    "evidence": row_payload["evidence"],
                })
                row_payload["evidence_objects"] = [
                    {"evidence_id": evid, **evidence_lookup[evid]}
                    for evid in refs if evid in evidence_lookup
                ]
                row_payload["missing_evidence_ref_ids"] = [
                    evid for evid in refs if evid not in evidence_lookup
                ]
            output_rows.append(row_payload)
            if not include_history and not approved_only and not rev.get("state") == state:
                break

    # dedupe duplicate row/revision combos if include_history=False (and no collisions from duplicates)
    if not include_history:
        deduped = []
        seen = set()
        for item in output_rows:
            key = (item["row_id"], item["revision_id"])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        output_rows = deduped

    output_rows = sorted(output_rows, key=lambda r: _to_ts(r.get("reviewed_at")), reverse=True)
    output_rows = output_rows[:max(1, limit)]

    by_state = _row_state_counts((r for r in output_rows))
    framework_versions = Counter()
    for r in output_rows:
        fv = (r.get("framework_marker") or {}).get("schema_version")
        framework_versions[fv or "unknown"] += 1

    return {
        "query": {
            "approved_only": approved_only,
            "creator_ids": creator_ids,
            "broad_personas": broad_personas,
            "positions": positions,
            "reviewed_from": reviewed_from,
            "reviewed_to": reviewed_to,
            "include_evidence": include_evidence,
            "include_history": include_history,
            "limit": limit,
        },
        "rows": output_rows,
        "totals_by_state": by_state,
        "conflicts": conflicts,
        "framework_version_counts": dict(framework_versions),
        "count": len(output_rows),
    }


def rebuild_indexes():
    ensure_research_state()
    latest = {}
    aliases = {}
    for e in list_events(10000):
        cid = e.get("creator_id")
        if not cid:
            continue
        current = latest.get(cid)
        if not current or str(e.get("created_at", "")) >= str(current.get("created_at", "")):
            latest[cid] = e
        aliases.setdefault(contracts.creator_handle_from_id(cid), cid)
    _save_json(LATEST_ROWS_FILE, latest)
    _save_json(CREATOR_ALIAS_FILE, aliases)
    return {"latest_rows": len(latest), "aliases": len(aliases)}
