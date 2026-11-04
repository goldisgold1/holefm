"""Evidence-backed final QA for generated Reel outputs.

The module scores an inspection record; it does not pretend to inspect video by
itself.  Codex or an operator supplies observations plus frame/timecode evidence.
Missing evidence remains ``UNSCORED`` and a failed lock produces a regeneration
brief that preserves every already-approved constraint.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


SCHEMA_VERSION = "production-qa.v1"
BASE_CHECKS = (
    "identity_consistency",
    "body_consistency",
    "anatomy_integrity",
    "outfit_lock",
    "setting_lock",
    "story_sequence",
    "camera_lock",
    "delivery_spec",
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _norm(value: Any) -> str:
    return _text(value).lower().replace("-", "_").replace(" ", "_")


def required_checks(payload: dict) -> list[str]:
    """Return the deterministic checklist for the approved production method."""
    route = payload.get("production_route") or payload.get("route") or {}
    method = _norm(route.get("method") or payload.get("method"))
    intent = _norm(payload.get("intent") or "direct_copy")
    checks = list(BASE_CHECKS)
    if method in {"kling_motion_control", "scail_first_frame_motion",
                  "seedance_driving_video", "wan_reference_video"}:
        checks += ["source_motion_and_timing", "source_performance"]
    if method in {"seedance_storyboard", "wan_storyboard"}:
        checks += ["storyboard_panel_order", "storyboard_continuity"]
    if intent == "direct_copy" or payload.get("source_video"):
        checks.append("audio_lock")
    if payload.get("needs_captions"):
        checks.append("caption_safe_area")
    return list(dict.fromkeys(checks))


def _check_map(payload: dict) -> dict[str, dict]:
    raw = payload.get("checks") or {}
    if isinstance(raw, list):
        return {_text(row.get("id")): row for row in raw if isinstance(row, dict) and _text(row.get("id"))}
    if isinstance(raw, dict):
        return {str(key): (value if isinstance(value, dict) else {"status": value})
                for key, value in raw.items()}
    return {}


def evaluate(payload: dict) -> dict:
    """Evaluate a completed output inspection against the approved locks."""
    required = required_checks(payload)
    checks = _check_map(payload)
    missing, failed, passed = [], [], []
    normalized = []
    for check_id in required:
        row = deepcopy(checks.get(check_id) or {})
        status = _norm(row.get("status"))
        evidence = row.get("evidence_refs") or row.get("evidence") or []
        if isinstance(evidence, str):
            evidence = [evidence]
        evidence = [_text(value) for value in evidence if _text(value)]
        item = {
            "id": check_id,
            "status": status or "missing",
            "observation": _text(row.get("observation")),
            "evidence_refs": evidence,
        }
        if status in {"fail", "failed", "reject", "rejected"}:
            failed.append(check_id)
        elif status in {"pass", "passed", "approved"} and evidence:
            passed.append(check_id)
        else:
            missing.append(check_id)
        normalized.append(item)

    if failed:
        gate_status, next_action = "FAIL", "REGENERATE_FAILED_LOCKS"
    elif missing:
        gate_status, next_action = "UNSCORED", "COMPLETE_OUTPUT_INSPECTION"
    else:
        gate_status, next_action = "PASS", "ACCEPT_OUTPUT"

    route = payload.get("production_route") or payload.get("route") or {}
    locks = payload.get("approved_locks") or {}
    failed_rows = [row for row in normalized if row["id"] in failed]
    regeneration_brief = None
    if failed:
        regeneration_brief = {
            "instruction": "Regenerate only the failed checks while preserving every approved lock and passed check.",
            "failed_checks": failed_rows,
            "preserve_checks": passed,
            "approved_locks": deepcopy(locks),
            "method_id": route.get("method_id") or route.get("method"),
            "execution_concept_id": payload.get("execution_concept_id"),
            "storyboard_package_id": payload.get("storyboard_package_id"),
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "output_id": payload.get("output_id"),
        "execution_concept_id": payload.get("execution_concept_id"),
        "storyboard_package_id": payload.get("storyboard_package_id"),
        "gate_status": gate_status,
        "next_action": next_action,
        "required_checks": required,
        "passed_checks": passed,
        "failed_checks": failed,
        "missing_checks": missing,
        "checks": normalized,
        "regeneration_brief": regeneration_brief,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }


def acceptance_record(payload: dict) -> dict:
    """Return a persistent acceptance record only for evidence-complete outputs."""
    result = evaluate(payload)
    if result["gate_status"] != "PASS":
        raise ValueError(f"output is not acceptable: {result['gate_status']} / {result['next_action']}")
    return {
        **result,
        "accepted": True,
        "accepted_output": payload.get("output") or payload.get("output_url"),
        "production_route": deepcopy(payload.get("production_route") or payload.get("route") or {}),
        "approved_locks": deepcopy(payload.get("approved_locks") or {}),
    }
