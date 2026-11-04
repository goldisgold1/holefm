"""Phase 0 contracts for research-tooling."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
import re

SCHEMA_VERSION = "research.v1"

ERROR_CODES = {
    "INVALID_INPUT",
    "PROFILE_UNAVAILABLE",
    "LOGIN_REQUIRED",
    "RATE_LIMITED",
    "MEDIA_UNAVAILABLE",
    "INSPECTION_UNAVAILABLE",
    "REVISION_CONFLICT",
    "VALIDATION_FAILED",
    "NOT_FOUND",
    "INTERNAL_ERROR",
}


TOOL_NAMES = (
    "competitor_profile_get",
    "competitor_reels_get",
    "reel_inspect",
    "comment_sample_get",
    "competitor_row_save",
    "research_rows_get",
)


TOOL_STATUS = ("ok", "partial", "error")

ERROR_CODE_TO_STATUS = {"ok": "ok", "partial": "partial", "error": "error"}

FIELD_STATUS = ("observed", "inferred", "unknown", "pending_batch_comparison")
CONFIDENCE_LEVELS = ("low", "medium", "high")
WORKFLOW_STATES = ("DRAFT", "NEEDS_CORRECTION", "APPROVED")
ROW_EVIDENCE_KINDS = (
    "profile",
    "grid",
    "content",
    "frame",
    "transcript",
    "visible_text",
    "comment",
    "external_route",
)


_HANDLE_RE = re.compile(r"^[A-Za-z0-9._]+$")
_SHORTCODE_RE = re.compile(r"/(?:reel|tv|p)/([A-Za-z0-9_-]{5,})")


def now_iso() -> str:
    """UTC timestamp with second precision."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_handle(value: str) -> str:
    """
    Normalize an Instagram handle for state keys and file names.

    - supports @handle
    - supports public Instagram URLs
    - strips queries/fragments
    - lower-cases
    """
    if not isinstance(value, str):
        raise ResearchContractError("handle_or_url must be a string")
    raw = value.strip()
    if not raw:
        raise ResearchContractError("handle_or_url is required")

    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urlparse(raw)
        path = (parsed.path or "").strip("/ ")
        if path:
            parts = [p for p in path.split("/") if p and p.lower() not in {"reels", "reel", "tv", "p", "explore"}]
            if parts:
                raw = parts[0]
    raw = raw.strip().lstrip("@").strip().lower()
    if not raw or not _HANDLE_RE.match(raw):
        raise ResearchContractError("handle_or_url is not a valid Instagram handle")
    return raw


def normalize_creator_id(value: str | None) -> str:
    """Canonical creator id used by this module."""
    if not isinstance(value, str) or not value.strip():
        raise ResearchContractError("creator_id is required")
    v = value.strip()
    if v.startswith("ig:") and not v.startswith("ig-handle:"):
        return v
    if v.startswith("ig-handle:"):
        return f"ig-handle:{v.split(':', 1)[1].lstrip('@').lower()}"
    return f"ig-handle:{normalize_handle(v)}"


def creator_handle_from_id(creator_id: str) -> str:
    cid = normalize_creator_id(creator_id)
    if cid.startswith("ig-handle:"):
        return cid.split(":", 1)[1]
    return normalize_handle(cid)


def normalize_ig_id(raw_creator_id: str) -> str:
    return normalize_creator_id(raw_creator_id)

def normalize_ig_url(raw: str) -> str:
    """Instagram URL without query or fragments."""
    if not isinstance(raw, str):
        return ""
    raw = raw.strip()
    if not raw:
        return ""
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = f"https://www.instagram.com/{raw.lstrip('/')}"
    parsed = urlparse(raw)
    path = (parsed.path or "").split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/"):
        path = "/" + path
    url = f"https://www.instagram.com{path}"
    if url.endswith("/") and path.count("/") > 2:
        url = url.rstrip("/")
    return url


def normalize_content_id(value: str | None) -> str:
    if not isinstance(value, str):
        raise ResearchContractError("content id/url required")
    raw = value.strip()
    if not raw:
        raise ResearchContractError("content id/url required")
    if raw.startswith("ig:") and ":" in raw:
        return raw
    if raw.startswith("http://") or raw.startswith("https://"):
        if "/reel/" not in raw and "/tv/" not in raw and "/p/" not in raw:
            raise ResearchContractError("content URL is missing reel short code")
        m = _SHORTCODE_RE.search(raw)
        if not m:
            raise ResearchContractError("could not parse content short code")
        return f"ig:{m.group(1)}"
    return f"ig:{raw.lstrip()}"


def content_code(raw_content_id: str) -> str:
    try:
        return normalize_content_id(raw_content_id).split(":", 1)[1]
    except ResearchContractError:
        return raw_content_id


def normalize_ig_path_from_handle(handle: str) -> str:
    return f"@{normalize_handle(handle)}"


def coerce_nullable_count(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value >= 0 else None
    if isinstance(value, str):
        v = value.strip().replace(",", "")
        try:
            return int(float(v)) if float(v) >= 0 else None
        except Exception:
            return None
    return None


def require_non_negative_int(value: Any, field: str) -> int:
    v = coerce_nullable_count(value)
    if v is None:
        raise ResearchContractError(f"{field} must be a non-negative integer")
    return v


def require_bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in {"1", "true", "yes", "on"}:
            return True
        if v in {"0", "false", "no", "off"}:
            return False
    raise ResearchContractError(f"{field} must be a boolean")


def require_float(value: Any, field: str, *, minimum: float | None = None, maximum: float | None = None) -> float:
    if value is None:
        raise ResearchContractError(f"{field} must be a number")
    try:
        v = float(value)
    except Exception:
        raise ResearchContractError(f"{field} must be a number")
    if minimum is not None and v < minimum:
        raise ResearchContractError(f"{field} must be >= {minimum}")
    if maximum is not None and v > maximum:
        raise ResearchContractError(f"{field} must be <= {maximum}")
    return v


def normalize_evidence_ref(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()


def normalize_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def validate_field_status(value: str, field: str) -> str:
    if value not in FIELD_STATUS:
        raise ResearchContractError(f"{field} must be one of: {', '.join(FIELD_STATUS)}")
    return value


def validate_confidence(value: str, field: str) -> str:
    if value not in CONFIDENCE_LEVELS:
        raise ResearchContractError(f"{field} must be one of: {', '.join(CONFIDENCE_LEVELS)}")
    return value


def validate_workflow_state(value: str, field: str) -> str:
    if value not in WORKFLOW_STATES:
        raise ResearchContractError(f"{field} must be one of: {', '.join(WORKFLOW_STATES)}")
    return value


def validate_timestamp_iso(value: Any, field: str) -> str:
    if not isinstance(value, str) or "T" not in value and " " not in value:
        raise ResearchContractError(f"{field} must be an ISO-like timestamp string")
    return value


def normalize_comment_intent(value: Any) -> str:
    allowed = {"admiration", "fantasy", "humor", "question", "identification", "criticism", "other", "unclear"}
    v = normalize_text(value).lower().replace("_", " ")
    if v not in allowed:
        return "other"
    return v


def make_missing_entry(field: str, reason: str) -> dict:
    return {"field": field, "reason": reason}


def result_envelope(
    tool: str,
    status: str,
    *,
    data: dict,
    request_id: str | None = None,
    run_id: str | None = None,
    observed_at: str | None = None,
    missing: list[dict] | None = None,
    warnings: list[str] | None = None,
    provenance: list[dict] | None = None,
) -> dict:
    if status not in TOOL_STATUS:
        raise ResearchContractError(f"invalid status: {status}")
    if tool not in TOOL_NAMES:
        raise ResearchContractError(f"invalid tool: {tool}")
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id or "request:unknown",
        "run_id": run_id or "run:unknown",
        "status": status,
        "observed_at": observed_at or now_iso(),
        "data": data,
        "missing": missing or [],
        "warnings": warnings or [],
        "provenance": provenance or [],
    }


def error_envelope(
    tool: str,
    error_code: str,
    message: str,
    *,
    request_id: str | None = None,
    run_id: str | None = None,
    observed_at: str | None = None,
    missing: list[dict] | None = None,
    warnings: list[str] | None = None,
) -> dict:
    if error_code not in ERROR_CODES:
        error_code = "INTERNAL_ERROR"
    payload = result_envelope(
        tool,
        "error",
        data={
            "error_code": error_code,
            "error_message": message,
            "data": {},
        },
        request_id=request_id,
        run_id=run_id,
        observed_at=observed_at,
        missing=missing,
        warnings=warnings,
    )
    return payload


def validate_profile_get_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    h = payload.get("handle_or_url")
    if not h:
        raise ResearchContractError("handle_or_url is required")
    handle = normalize_handle(h)

    profile_screenshot_count = payload.get("profile_screenshot_count", 1)
    grid_screenshot_count = payload.get("grid_screenshot_count", 3)
    if not isinstance(profile_screenshot_count, int) or profile_screenshot_count < 1:
        raise ResearchContractError("profile_screenshot_count must be a positive integer")
    if not isinstance(grid_screenshot_count, int) or grid_screenshot_count < 1:
        raise ResearchContractError("grid_screenshot_count must be a positive integer")

    return {
        "tool": "competitor_profile_get",
        "handle_or_url": handle,
        "profile_screenshot_count": profile_screenshot_count,
        "grid_screenshot_count": grid_screenshot_count,
        "force_refresh": bool(payload.get("force_refresh", False)),
    }


def validate_reels_get_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    creator_id = normalize_creator_id(payload.get("creator_id", ""))
    recent_count = payload.get("recent_count", 10)
    older_strong_count = payload.get("older_strong_count", 3)
    include_carousels = bool(payload.get("include_carousels", True))
    if not isinstance(recent_count, int) or recent_count < 1:
        raise ResearchContractError("recent_count must be >= 1")
    if not isinstance(older_strong_count, int) or older_strong_count < 1:
        raise ResearchContractError("older_strong_count must be >= 1")
    return {
        "tool": "competitor_reels_get",
        "creator_id": creator_id,
        "recent_count": recent_count,
        "older_strong_count": older_strong_count,
        "include_carousels": include_carousels,
        "force_refresh": bool(payload.get("force_refresh", False)),
    }


def validate_reel_inspect_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    content_id = normalize_content_id(payload.get("content_id", ""))
    start_time = payload.get("start_time")
    end_time = payload.get("end_time")
    frame_interval = payload.get("frame_interval")
    dense = bool(payload.get("dense", False))
    transcribe = bool(payload.get("transcribe", False))
    allow_approved_specialist = bool(payload.get("allow_approved_specialist", False))

    if start_time is None:
        start_time = None
    elif not isinstance(start_time, (int, float)) or start_time < 0:
        raise ResearchContractError("start_time must be a non-negative number")
    if end_time is None:
        end_time = None
    elif not isinstance(end_time, (int, float)) or end_time <= 0:
        raise ResearchContractError("end_time must be a positive number")
    if start_time is not None and end_time is not None and end_time <= start_time:
        raise ResearchContractError("end_time must be greater than start_time")
    if frame_interval is None:
        frame_interval = None
    elif not isinstance(frame_interval, (int, float)) or frame_interval <= 0:
        raise ResearchContractError("frame_interval must be a positive number")

    return {
        "tool": "reel_inspect",
        "content_id": content_id,
        "start_time": start_time,
        "end_time": end_time,
        "frame_interval": frame_interval,
        "dense": dense,
        "transcribe": transcribe,
        "allow_approved_specialist": allow_approved_specialist,
    }


def validate_comment_sample_get_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    creator_id = normalize_creator_id(payload.get("creator_id", ""))
    content_ids = payload.get("content_ids", [])
    if not isinstance(content_ids, list) or not content_ids:
        raise ResearchContractError("content_ids must be a non-empty list")
    normalized_content_ids = []
    for raw in content_ids:
        normalized_content_ids.append(normalize_content_id(raw))
    target_sample_size = payload.get("target_sample_size", 30)
    if not isinstance(target_sample_size, int) or target_sample_size < 1:
        raise ResearchContractError("target_sample_size must be >= 1")
    include_public_profile_clues = bool(payload.get("include_public_profile_clues", True))
    force_refresh = bool(payload.get("force_refresh", False))
    return {
        "tool": "comment_sample_get",
        "creator_id": creator_id,
        "content_ids": normalized_content_ids,
        "target_sample_size": target_sample_size,
        "include_public_profile_clues": include_public_profile_clues,
        "force_refresh": force_refresh,
    }


def _validate_field_block(value: Any, field: str) -> dict:
    if not isinstance(value, dict):
        raise ResearchContractError(f"{field} must be an object")
    return {
        "value": normalize_text(value.get("value")),
        "status": validate_field_status(normalize_text(value.get("status")) or "unknown", field=f"{field}.status"),
        "confidence": validate_confidence(normalize_text(value.get("confidence")) or "low", field=f"{field}.confidence"),
        "evidence_ref_ids": list({normalize_evidence_ref(i) for i in (value.get("evidence_ref_ids") or []) if normalize_evidence_ref(i)}),
        "note": normalize_text(value.get("note")),
    }


def validate_research_icp_payload(payload: dict | None, *, require_core: bool = True) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("hypothesized_icp must be an object")
    core_desire = normalize_text(payload.get("core_desire"))
    relationship_role = normalize_text(payload.get("relationship_role"))
    if require_core and not core_desire:
        raise ResearchContractError("hypothesized_icp.core_desire is required")
    has_hypothesis = bool(core_desire or relationship_role or payload.get("top_content_triggers"))
    return {
        "adult_market": normalize_text(payload.get("adult_market")) or None,
        "language_cultural_code": normalize_text(payload.get("language_cultural_code")) or normalize_text(payload.get("language / cultural code")),
        "audience_context": normalize_text(payload.get("audience_context")),
        "core_desire": core_desire,
        "relationship_role": relationship_role,
        "top_content_triggers": [normalize_text(v) for v in (payload.get("top_content_triggers") or []) if normalize_text(v)],
        "profile_continuation": normalize_text(payload.get("profile_continuation")),
        "paid_continuation": normalize_text(payload.get("paid_continuation")),
        "evidence": [normalize_evidence_ref(v) for v in (payload.get("evidence") or []) if normalize_evidence_ref(v)],
        "status": validate_field_status(
            normalize_text(payload.get("status")) or ("inferred" if has_hypothesis else "unknown"),
            field="hypothesized_icp.status",
        ),
        "confidence": validate_confidence(normalize_text(payload.get("confidence")) or "low", field="hypothesized_icp.confidence"),
        "unknowns": [normalize_text(v) for v in (payload.get("unknowns") or []) if normalize_text(v)],
        "note": normalize_text(payload.get("note")),
    }


def validate_row_block_12_fields(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("analysis must be an object")
    required = [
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
    ]
    out = {}
    for field in required:
        if field not in payload:
            raise ResearchContractError(f"analysis missing field: {field}")
        if field == "Hypothesized ICP":
            out[field] = validate_research_icp_payload(payload[field], require_core=False)
        else:
            out[field] = _validate_field_block(payload[field], field=field.replace(" ", "_").lower())
    return out


def validate_competitor_row_save_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    row_id = normalize_text(payload.get("row_id")) or None
    if row_id == "":
        row_id = None
    parent_revision_id = payload.get("parent_revision_id")
    if parent_revision_id not in (None, "") and not isinstance(parent_revision_id, str):
        raise ResearchContractError("parent_revision_id must be a string when provided")
    state = validate_workflow_state(normalize_text(payload.get("state")) or "DRAFT", field="state")
    source = payload.get("source")
    analysis = validate_row_block_12_fields(payload.get("analysis"))
    evidence = payload.get("evidence", {})
    if not isinstance(evidence, dict):
        raise ResearchContractError("evidence must be an object")
    return {
        "tool": "competitor_row_save",
        "row_id": row_id,
        "parent_revision_id": normalize_evidence_ref(parent_revision_id) if parent_revision_id else None,
        "state": state,
        "source": source if isinstance(source, dict) else {},
        "analysis": analysis,
        "evidence": evidence,
        "change_note": normalize_text(payload.get("change_note")) or None,
    }


def validate_research_rows_get_payload(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        raise ResearchContractError("payload must be an object")
    creator_ids = payload.get("creator_ids", [])
    broad_personas = payload.get("broad_personas", [])
    positions = payload.get("positions", [])
    reviewed_from = payload.get("reviewed_from")
    reviewed_to = payload.get("reviewed_to")
    limit = payload.get("limit", 100)
    if creator_ids and not isinstance(creator_ids, list):
        raise ResearchContractError("creator_ids must be a list")
    if broad_personas and not isinstance(broad_personas, list):
        raise ResearchContractError("broad_personas must be a list")
    if positions and not isinstance(positions, list):
        raise ResearchContractError("positions must be a list")
    if reviewed_from is not None:
        reviewed_from = validate_timestamp_iso(str(reviewed_from), field="reviewed_from")
    if reviewed_to is not None:
        reviewed_to = validate_timestamp_iso(str(reviewed_to), field="reviewed_to")
    if not isinstance(limit, int) or limit < 1:
        raise ResearchContractError("limit must be >= 1")

    return {
        "tool": "research_rows_get",
        "approved_only": bool(payload.get("approved_only", True)),
        "creator_ids": [normalize_text(v) for v in creator_ids],
        "broad_personas": [normalize_text(v) for v in broad_personas],
        "positions": [normalize_text(v) for v in positions],
        "reviewed_from": reviewed_from,
        "reviewed_to": reviewed_to,
        "include_evidence": bool(payload.get("include_evidence", False)),
        "include_history": bool(payload.get("include_history", False)),
        "limit": limit,
    }


def to_project_relative(root: str, p: str) -> str:
    if not p:
        return ""
    if p.startswith("state/") or p.startswith("competitors/"):
        return p.replace("\\", "/")
    try:
        rp = p.replace("\\", "/")
        if rp.lower().startswith(root.lower()):
            rp = rp[len(root):].lstrip("/\\")
        return rp
    except Exception:
        return p


@dataclass
class ResearchEventNames:
    research_batch_started = "research_batch_started"
    creator_observed = "creator_observed"
    profile_snapshot_captured = "profile_snapshot_captured"
    content_sample_captured = "content_sample_captured"
    content_inspected = "content_inspected"
    comment_sample_captured = "comment_sample_captured"
    competitor_row_revision_saved = "competitor_row_revision_saved"


class ResearchContractError(ValueError):
    def __init__(self, message: str, code: str = "INVALID_INPUT"):
        super().__init__(message)
        self.code = code
