"""Verify persisted C5 creative choices against the exact runtime bytes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def verified_gates(bundle: Path, job: dict[str, Any]) -> dict[str, bool]:
    """Fail closed if evidence, selected files, or a clean plate changes."""
    gates = {key: False for key in (
        "source_frame", "outfit", "background", "background_person_free"
    )}
    record_path = bundle / ".preflight" / "approved-assets.json"
    if not record_path.is_file():
        return gates
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("schema_version") != "c5-approved-assets.v1":
            return gates
        evidence = {}
        for role, key in (("frames", "frame_selection"), ("matrix", "asset_matrix")):
            binding = record[key]
            path = Path(binding["path"])
            if not path.is_file() or sha256(path) != binding["sha256"].upper():
                return gates
            evidence[role] = json.loads(path.read_text(encoding="utf-8-sig"))
        if evidence["frames"].get("status") != "operator_approved":
            return gates
        if evidence["matrix"].get("status") != "assets_and_source_frames_operator_approved_generation_requested":
            return gates
        ec_id = str(job["id"])
        source = next((row for row in evidence["frames"]["selections"] if ec_id in row["ecs"]), None)
        chosen = next((row for row in evidence["matrix"]["selections"] if row["ec_id"] == ec_id), None)
        if not source or not chosen or source["source_reel_id"] != job.get("source_reel_id"):
            return gates
        def same_bytes(runtime_key: str, original: str) -> bool:
            left, right = bundle / job[runtime_key], Path(original)
            return left.is_file() and right.is_file() and sha256(left) == sha256(right)
        gates["source_frame"] = source["status"].startswith("operator_approved") and same_bytes("first_frame", source["path"])
        gates["outfit"] = same_bytes("outfit", chosen["outfit"])
        lock = str(chosen["background_lock"])
        clean = (record.get("clean_backgrounds") or {}).get(lock) or {}
        approved_clean = False
        if isinstance(clean, dict) and clean.get("status") == "qa_passed":
            original = Path(chosen["background"])
            plate = Path(str(clean.get("path") or ""))
            qa_binding = clean.get("qa_evidence") or {}
            qa_path = Path(str(qa_binding.get("path") or "")) if isinstance(qa_binding, dict) else Path("")
            qa_record = json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.is_file() else {}
            approved_clean = bool(
                original.is_file() and plate.is_file()
                and sha256(original) == str(clean.get("source_sha256") or "").upper()
                and sha256(plate) == str(clean.get("sha256") or "").upper()
                and sha256(bundle / job["background"]) == sha256(plate)
                and qa_path.is_file()
                and sha256(qa_path) == str(qa_binding.get("sha256") or "").upper()
                and str(qa_record.get("verdict") or "").lower() in {"pass", "qa_passed"}
                and str(qa_record.get("source_sha256") or "").upper() == sha256(original)
                and str(qa_record.get("output_sha256") or "").upper() == sha256(plate)
            )
        gates["background"] = (
            lock == job.get("background_lock") and
            (same_bytes("background", chosen["background"]) or approved_clean)
        )
        clean_hash = (record.get("person_free_backgrounds") or {}).get(lock)
        gates["background_person_free"] = bool(
            gates["background"] and (
                approved_clean or (clean_hash and sha256(bundle / job["background"]) == str(clean_hash).upper())
            )
        )
    except (KeyError, OSError, ValueError, TypeError):
        return {key: False for key in gates}
    return gates


def qualification_hold(bundle: Path, ec_id: str) -> str | None:
    path = bundle / ".preflight" / "approved-assets.json"
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return str((record.get("qualification_holds") or {}).get(ec_id) or "").strip() or None
    except (OSError, ValueError, TypeError):
        return "qualification hold record is unreadable"


def paid_request_approved(bundle: Path, fingerprint: str) -> bool:
    """A verbal go-ahead does not approve an unseen provider request."""
    path = bundle / ".preflight" / "paid-requests.json"
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return (
            record.get("schema_version") == "c5-paid-requests.v1"
            and record.get("status") == "operator_approved"
            and str(fingerprint).upper() in {
                str(item).upper() for item in record.get("request_fingerprints", [])
            }
        )
    except (OSError, ValueError, TypeError):
        return False
