"""Build durable Google Sheets review projections from canonical research rows.

The MCP server does not own Google credentials. It writes a connector-neutral
outbox payload; the Codex skill upserts that payload into the configured native
Google Sheet immediately after each successful row save.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import contracts, store


OUTBOX_DIR: Path | None = None

CANONICAL_FIELDS = (
    "Face archetype",
    "Broad Persona",
    "Position",
    "Relationship role",
    "Recurring Strategy Clusters",
    "Dominant Format",
    "Proof signals",
    "Market proof",
    "Saturation",
    "Novelty dependence",
    "Buyer compatibility",
    "Hypothesized ICP",
)


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else None


def _path_from_ref(ref: Any) -> str | None:
    if not isinstance(ref, str) or not ref.strip():
        return None
    raw = ref.strip().replace("/", "\\")
    p = Path(raw)
    if not p.is_absolute():
        p = store.ROOT / p
    if not p.exists():
        return None
    try:
        return p.resolve().relative_to(store.ROOT.resolve()).as_posix()
    except ValueError:
        # Never expose arbitrary machine paths through a public tool response.
        return None


def _profile_frame(profile: dict[str, Any]) -> str | None:
    for key in ("profile_image_ref", "profile_screenshot_ref", "thumbnail_ref"):
        found = _path_from_ref(profile.get(key))
        if found:
            return found
    for key in ("profile_screenshot_refs", "grid_screenshot_refs", "screenshots"):
        found = _path_from_ref(_first(profile.get(key)))
        if found:
            return found
    return None


def _frame_and_url(evidence_object: dict[str, Any]) -> tuple[str | None, str | None]:
    kind = evidence_object.get("kind")
    data = evidence_object.get("data") or {}
    if kind == "profile":
        profile = data.get("profile_snapshot") or data
        creator_id = profile.get("creator_id") or data.get("creator_id")
        handle = contracts.creator_handle_from_id(creator_id) if creator_id else ""
        return _profile_frame(profile), f"https://www.instagram.com/{handle}/" if handle else None
    if kind == "content":
        return _path_from_ref(data.get("thumbnail_ref")), data.get("url")
    if kind == "frame":
        frames = data.get("storyboard_frames") or []
        frame = _path_from_ref((_first(frames) or {}).get("image_ref"))
        url = None
        for prov in data.get("provenance") or []:
            if isinstance(prov, dict) and prov.get("url"):
                url = prov["url"]
                break
        return frame, url
    return None, data.get("url") if isinstance(data, dict) else None


def _icp_value(icp: dict[str, Any]) -> str:
    labels = (
        ("Adult market", "adult_market"),
        ("Language / cultural code", "language_cultural_code"),
        ("Audience context", "audience_context"),
        ("Core desire", "core_desire"),
        ("Relationship role", "relationship_role"),
        ("Top content triggers", "top_content_triggers"),
        ("Profile continuation", "profile_continuation"),
        ("Paid continuation", "paid_continuation"),
    )
    parts = []
    for label, key in labels:
        value = icp.get(key)
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value if v)
        if value:
            parts.append(f"{label}: {value}")
    return "\n".join(parts) or "Insufficient evidence"


def _field_parts(field: str, block: Any) -> tuple[str, str, str, list[str], str]:
    if field == "Hypothesized ICP":
        icp = block if isinstance(block, dict) else {}
        value = _icp_value(icp)
        refs = list(dict.fromkeys(str(v) for v in (icp.get("evidence") or []) if v))
        status = str(icp.get("status") or ("inferred" if value != "Insufficient evidence" else "unknown"))
        confidence = str(icp.get("confidence") or "low")
        unknowns = "; ".join(str(v) for v in (icp.get("unknowns") or []) if v)
        note = str(icp.get("note") or "")
        return value, status, confidence, refs, note or unknowns
    block = block if isinstance(block, dict) else {}
    value = str(block.get("value") or "Insufficient evidence")
    status = str(block.get("status") or "unknown")
    confidence = str(block.get("confidence") or "low")
    refs = list(dict.fromkeys(str(v) for v in (block.get("evidence_ref_ids") or []) if v))
    note = str(block.get("note") or "")
    return value, status, confidence, refs, note


def build_projection(data: dict[str, Any], *, reviewed_at: str | None = None) -> dict[str, Any]:
    """Return three tab-shaped projections plus local image sidecars."""
    creator_id = (data.get("source") or {}).get("creator_id") or "unknown"
    handle = contracts.creator_handle_from_id(creator_id) if creator_id != "unknown" else "unknown"
    analysis = data.get("analysis") or {}
    evidence_lookup = store._collect_evidence_lookup()

    all_refs: list[str] = []
    for field in CANONICAL_FIELDS:
        _, _, _, refs, _ = _field_parts(field, analysis.get(field))
        all_refs.extend(refs)
    all_refs.extend(str(v) for v in ((data.get("evidence") or {}).get("supporting_reels") or []) if v)
    all_refs = list(dict.fromkeys(all_refs))

    model_frame = None
    profile_snapshot_id = (data.get("source") or {}).get("profile_snapshot_id")
    if profile_snapshot_id and profile_snapshot_id in evidence_lookup:
        model_frame, _ = _frame_and_url(evidence_lookup[profile_snapshot_id])
    if not model_frame:
        for ref in all_refs:
            obj = evidence_lookup.get(ref)
            if obj:
                model_frame, _ = _frame_and_url(obj)
                if model_frame:
                    break

    review_row: dict[str, Any] = {
        "Model frame": model_frame,
        "Creator": f"@{handle}" if handle != "unknown" else creator_id,
        "Profile URL": f"https://www.instagram.com/{handle}/" if handle != "unknown" else None,
        "Workflow state": data.get("state"),
        "Reviewed at": reviewed_at or contracts.now_iso(),
        "Row ID": data.get("row_id"),
        "Revision ID": data.get("revision_id"),
    }
    field_evidence_rows = []
    missing_refs = []
    for field in CANONICAL_FIELDS:
        value, status, confidence, refs, note = _field_parts(field, analysis.get(field))
        review_row[field] = value
        review_row[f"{field} status"] = status
        review_row[f"{field} confidence"] = confidence
        if not refs:
            field_evidence_rows.append({
                "Model frame": model_frame, "Creator": review_row["Creator"], "Field": field,
                "Chosen value": value, "Status": status, "Confidence": confidence,
                "Why": note or "Insufficient evidence", "Evidence frame": None,
                "Reel / source link": None, "Evidence ID": None,
                "Row ID": data.get("row_id"), "Revision ID": data.get("revision_id"),
            })
            continue
        for ref in refs:
            obj = evidence_lookup.get(ref)
            if not obj:
                missing_refs.append(ref)
                frame, url, kind = None, None, "missing"
            else:
                frame, url = _frame_and_url(obj)
                kind = obj.get("kind") or "unknown"
            field_evidence_rows.append({
                "Model frame": model_frame, "Creator": review_row["Creator"], "Field": field,
                "Chosen value": value, "Status": status, "Confidence": confidence,
                "Why": note or f"Supported by {kind} evidence {ref}", "Evidence frame": frame,
                "Reel / source link": url, "Evidence ID": ref,
                "Row ID": data.get("row_id"), "Revision ID": data.get("revision_id"),
            })

    analyzed_reels = []
    content_ids = list(dict.fromkeys(
        str(v) for v in ((data.get("source") or {}).get("content_ids") or []) +
        ((data.get("evidence") or {}).get("supporting_reels") or []) if v
    ))
    for content_id in content_ids:
        item = store.find_content_item(content_id) or {}
        frame = _path_from_ref(item.get("thumbnail_ref"))
        inspection_rows = [
            obj for obj in evidence_lookup.values()
            if obj.get("kind") == "frame" and (obj.get("data") or {}).get("content_id") == content_id
        ]
        if inspection_rows:
            inspected_frame, inspected_url = _frame_and_url(inspection_rows[-1])
            frame = inspected_frame or frame
        else:
            inspected_url = None
        analyzed_reels.append({
            "Model frame": model_frame,
            "Creator": review_row["Creator"],
            "Selection bucket": item.get("selection_bucket"),
            "Content type": item.get("content_type"),
            "Reel link": item.get("url") or inspected_url,
            "Extracted frame": frame,
            "Views": item.get("views"),
            "Likes": item.get("likes"),
            "Comments": item.get("comments"),
            "Used by fields": ", ".join(
                field for field in CANONICAL_FIELDS
                if content_id in _field_parts(field, analysis.get(field))[3]
            ),
            "Content ID": content_id,
            "Row ID": data.get("row_id"),
            "Revision ID": data.get("revision_id"),
        })

    return {
        "schema_version": "research-sheets.v1",
        "upsert_key": data.get("row_id"),
        "replace_revision_id": data.get("revision_id"),
        "tabs": {
            "Competitor Review": [review_row],
            "Field Evidence": field_evidence_rows,
            "Analyzed Reels": analyzed_reels,
        },
        "image_sidecars": list(dict.fromkeys(
            p for row in [review_row, *field_evidence_rows, *analyzed_reels]
            for p in (row.get("Model frame"), row.get("Evidence frame"), row.get("Extracted frame")) if p
        )),
        "missing_evidence_ref_ids": list(dict.fromkeys(missing_refs)),
    }


def enqueue_projection(data: dict[str, Any], *, reviewed_at: str | None = None) -> tuple[dict[str, Any], str]:
    projection = build_projection(data, reviewed_at=reviewed_at)
    outbox_dir = OUTBOX_DIR or (store.RESEARCH_ROOT / "sheet_outbox")
    outbox_dir.mkdir(parents=True, exist_ok=True)
    revision_id = str(data.get("revision_id") or "unknown")
    path = outbox_dir / f"{revision_id}.json"
    path.write_text(json.dumps(projection, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        outbox_ref = path.resolve().relative_to(store.ROOT.resolve()).as_posix()
    except ValueError:
        outbox_ref = f"state/research/sheet_outbox/{path.name}"
    return projection, outbox_ref
