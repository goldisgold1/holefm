"""Row drafting/revision rules for competitor research rows."""
from __future__ import annotations

from typing import Any

from . import contracts, ids
from . import store


def framework_marker() -> dict[str, str]:
    return {
        "schema_version": contracts.SCHEMA_VERSION,
        "framework": "A.I OFM Marketing",
        "marker_version": "research-rev-1",
    }


def _require_required_fields(row_id: str, analysis: dict[str, Any]) -> None:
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
    missing = [field for field in required if field not in analysis]
    if missing:
        raise contracts.ResearchContractError(
            f"row_id={row_id} missing required fields: {', '.join(missing)}",
            code="VALIDATION_FAILED",
        )


def _chosen_field_has_evidence(field_payload: Any, field_name: str) -> None:
    if not isinstance(field_payload, dict):
        raise contracts.ResearchContractError(
            f"{field_name} must be a field block",
            code="VALIDATION_FAILED",
        )
    status = (field_payload.get("status") or "unknown").lower()
    if status == "unknown":
        return
    if status not in {"observed", "inferred", "pending_batch_comparison"}:
        raise contracts.ResearchContractError(
            f"{field_name}.status must be observed | inferred | unknown | pending_batch_comparison",
            code="VALIDATION_FAILED",
        )
    refs = field_payload.get("evidence_ref_ids") or []
    if not isinstance(refs, list) or not refs:
        raise contracts.ResearchContractError(
            f"{field_name} has a chosen value without evidence_ref_ids",
            code="VALIDATION_FAILED",
        )


def _validate_hypothesized_icp(icp: dict[str, Any], field_name: str) -> None:
    if not isinstance(icp, dict):
        raise contracts.ResearchContractError(
            f"{field_name} must be an object",
            code="VALIDATION_FAILED",
        )
    core_desire = (icp.get("core_desire") or "").strip()
    if not core_desire:
        raise contracts.ResearchContractError(
            f"{field_name}.core_desire is required for APPROVED rows",
            code="VALIDATION_FAILED",
        )
    if icp.get("relationship_role", "") is None:
        raise contracts.ResearchContractError(
            f"{field_name}.relationship_role is required",
            code="VALIDATION_FAILED",
        )
    status = (icp.get("status") if isinstance(icp.get("status"), str) else "unknown").lower()
    if status != "unknown" and not (icp.get("evidence") or []):
        raise contracts.ResearchContractError(
            f"{field_name} has a chosen hypothesis without evidence",
            code="VALIDATION_FAILED",
        )


def prepare_row_revision(
    *,
    row_id: str | None,
    parent_revision_id: str | None,
    state: str,
    source: dict[str, Any],
    analysis: dict[str, Any],
    evidence: dict[str, Any],
    change_note: str | None,
    actor: str,
) -> tuple[str, str, list[str]]:
    new_row = row_id is None
    row_id = row_id or ids.make_row_id()
    source = source or {}
    warnings: list[str] = []

    _require_required_fields(row_id, analysis)
    if not isinstance(evidence, dict):
        raise contracts.ResearchContractError("evidence must be an object", code="VALIDATION_FAILED")

    if state not in contracts.WORKFLOW_STATES:
        raise contracts.ResearchContractError(
            "state must be DRAFT, NEEDS_CORRECTION, or APPROVED",
            code="VALIDATION_FAILED",
        )

    existing = store.get_row_revisions(row_id=row_id)
    parent_revision_id = (parent_revision_id or "").strip() or None
    if existing:
        # determine latest revision for this row
        sorted_revs = sorted(existing, key=lambda x: (str(x.get("created_at") or "")))
        latest = sorted_revs[-1]
        latest_revision = latest.get("revision_id")
        if parent_revision_id is None:
            # caller omitted parent on an existing row -> treat as stale for safety
            parent_revision_id = latest_revision
            warnings.append("parent_revision_id auto-filled from latest revision")
        elif latest_revision != parent_revision_id:
            raise contracts.ResearchContractError(
                f"stale parent revision: provided {parent_revision_id}, latest {latest_revision}",
                code="REVISION_CONFLICT",
            )
        leaves = store.get_row_leaves(row_id)
        if len(leaves) > 1:
            warnings.append("row branch conflict exists (multiple latest revisions)")
    else:
        if parent_revision_id:
            # explicit parent exists but no row exists = invalid stale request
            raise contracts.ResearchContractError(
                "parent_revision_id provided for non-existent row",
                code="REVISION_CONFLICT",
            )
        if new_row:
            warnings.append(f"created new row_id {row_id}")

    if state == "APPROVED":
        for field in (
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
        ):
            _chosen_field_has_evidence(analysis.get(field), field)
        icp = analysis.get("Hypothesized ICP") or {}
        _validate_hypothesized_icp(icp, "Hypothesized ICP")
        if not source.get("creator_id"):
            raise contracts.ResearchContractError(
                "source.creator_id required for APPROVED row",
                code="VALIDATION_FAILED",
            )

    revision_id = ids.make_revision_id(f"{row_id}:{parent_revision_id or 'root'}:{state}:{actor}")
    return row_id, revision_id, warnings
