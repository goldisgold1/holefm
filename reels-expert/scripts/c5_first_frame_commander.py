#!/usr/bin/env python3
"""Zero-spend state/claim layer for the C5 one-pass first-frame workflow.

Default mode is a read-only, finish-first planner. Optional mutation modes only
maintain local claims and attempt reservations. This module has no provider
client, upload, or paid-dispatch path.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


MAX_QA_AGENTS = 3
MAX_COMPOSITE_ATTEMPTS = 2
MAX_GROK_ATTEMPTS = 1
COMPOSITE_LEDGER = "composite-test.json"
COMPOSITE_QA = "fast-qa.json"
GROK_LEDGER = "grok-breast-fix.json"
GROK_QA = "grok-fast-qa.json"
STATE_DIR = ".c5-first-frame-commander"
PROVIDER_ACTIVE = {"submitting", "submitted", "running", "processing", "queued"}
ATTEMPT_ACTIVE = {"reserved", "submitted", "running", "processing", "queued"}
ATTEMPT_TERMINAL = {"generated", "failed", "cancelled"}


@dataclass
class Snapshot:
    job: str
    folder: Path
    manifest_job: dict[str, Any]
    composite: dict[str, Any] | None = None
    composite_qa: dict[str, Any] | None = None
    grok: dict[str, Any] | None = None
    grok_qa: dict[str, Any] | None = None
    attempts: dict[str, Any] | None = None
    parse_errors: list[str] = field(default_factory=list)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def parse_time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SystemExit(f"invalid {label}: use ISO-8601 with a timezone") from exc
    if parsed.tzinfo is None:
        raise SystemExit(f"invalid {label}: timezone is required")
    return parsed.astimezone(timezone.utc)


def norm(value: Any) -> str:
    return str(value or "").strip().lower()


def read_json(path: Path, errors: list[str] | None = None) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        if errors is not None:
            errors.append(f"{path.name}: {exc}")
            return None
        raise SystemExit(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        if errors is not None:
            errors.append(f"{path.name}: expected a JSON object")
            return None
        raise SystemExit(f"expected JSON object in {path}")
    return value


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    with temporary.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def exclusive_json(path: Path, payload: dict[str, Any]) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(descriptor, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return True


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest().upper()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def cached_file_hash(path: Path, cache: dict[tuple[Any, ...], str] | None = None) -> str:
    """Hash an immutable plan input once per planner pass.

    ``build_plan`` may inspect the same identity, outfit, or background for
    many ECs and may build the same request info more than once.  Re-reading
    those image bytes adds avoidable scheduler latency.  The cache is scoped
    to one read-only plan and its key includes the file identity metadata, so
    a later planner invocation still revalidates the current bytes.
    """
    if cache is None:
        return file_hash(path)
    stat = path.stat()
    key = (
        str(path.resolve()),
        int(stat.st_size),
        int(stat.st_mtime_ns),
        int(getattr(stat, "st_ctime_ns", 0)),
        int(getattr(stat, "st_ino", 0)),
    )
    if key not in cache:
        cache[key] = file_hash(path)
    return cache[key]


def commander_root(bundle: Path) -> Path:
    return bundle / STATE_DIR


def key_digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def attempt_path(bundle: Path, job: str) -> Path:
    return commander_root(bundle) / "attempts" / f"{key_digest(job)}.json"


def claim_path(bundle: Path, job: str, kind: str) -> Path:
    return commander_root(bundle) / "claims" / f"{key_digest(job, kind)}.json"


def acquire_guard(path: Path, owner: str, timeout_seconds: float = 5.0) -> Path:
    guard = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + timeout_seconds
    payload = {"owner": owner, "pid": os.getpid(), "created_at": iso(utc_now())}
    while not exclusive_json(guard, payload):
        try:
            if time.time() - guard.stat().st_mtime > 60:
                guard.unlink(missing_ok=True)
                continue
        except OSError:
            pass
        if time.monotonic() >= deadline:
            raise SystemExit(f"state lock is busy: {guard}")
        time.sleep(0.05)
    return guard


def default_attempts(job: str) -> dict[str, Any]:
    return {
        "schema_version": "c5-first-frame-attempts.v1",
        "job": job,
        "composite": [],
        "grok": [],
        "updated_at": None,
    }


def load_attempts(bundle: Path, job: str, errors: list[str] | None = None) -> dict[str, Any]:
    value = read_json(attempt_path(bundle, job), errors)
    if value is None:
        return default_attempts(job)
    if value.get("job") != job:
        if errors is not None:
            errors.append("attempt ledger job mismatch")
        return default_attempts(job)
    for lane in ("composite", "grok"):
        if not isinstance(value.get(lane), list):
            if errors is not None:
                errors.append(f"attempt ledger {lane} must be a list")
            value[lane] = []
    return value


def lane_attempts(snap: Snapshot, lane: str) -> list[dict[str, Any]]:
    return [item for item in ((snap.attempts or {}).get(lane) or []) if isinstance(item, dict)]


def inferred_attempt_count(snap: Snapshot, lane: str) -> int:
    # Ordinals, rather than list length, preserve attempts that predate this
    # commander. A legacy attempt followed by one reservation is ordinal 2
    # even though the new ledger contains only that reservation.
    attempts = lane_attempts(snap, lane)
    persisted = max(
        (int(item.get("ordinal") or index) for index, item in enumerate(attempts, 1)),
        default=0,
    )
    artifact = snap.composite if lane == "composite" else snap.grok
    historical = 0
    if artifact:
        historical = int(artifact.get("attempt") or artifact.get("attempt_number") or 0)
        if historical == 0 and (artifact.get("task_id") or norm(artifact.get("status")) == "generated"):
            historical = 1
    return max(persisted, historical)


def active_attempt(snap: Snapshot, lane: str) -> dict[str, Any] | None:
    for item in reversed(lane_attempts(snap, lane)):
        if norm(item.get("status")) in ATTEMPT_ACTIVE:
            return item
    return None


def qa_pending(qa: dict[str, Any] | None) -> bool:
    if qa is None:
        return True
    if norm(qa.get("decision")) in {"", "pending"}:
        return norm(qa.get("identity_match")) in {"", "pending"} or norm(qa.get("breast_size_match")) in {"", "pending"}
    return False


def artifact_hash(record: dict[str, Any] | None) -> str:
    return str((record or {}).get("output_sha256") or "").strip().upper()


def local_artifact(folder: Path, record: dict[str, Any] | None) -> Path | None:
    value = str((record or {}).get("output_path") or "").strip()
    if not value:
        return None
    original = Path(value)
    if original.is_file():
        return original
    pulled = folder / original.name
    return pulled if pulled.is_file() else None


def artifact_integrity(folder: Path, record: dict[str, Any] | None) -> str | None:
    expected = artifact_hash(record)
    if not expected:
        return "generated artifact has no output_sha256"
    local = local_artifact(folder, record)
    if local is not None and file_hash(local) != expected:
        return "generated artifact bytes do not match output_sha256"
    return None


def qa_binding_error(qa: dict[str, Any] | None, artifact: dict[str, Any] | None, fingerprint: str) -> str | None:
    if not artifact_hash(qa) or artifact_hash(qa) != artifact_hash(artifact):
        return "stale QA does not match current output hash"
    qa_fingerprint = str((qa or {}).get("request_fingerprint") or "").strip().upper()
    artifact_fingerprint = str((artifact or {}).get("request_fingerprint") or "").strip().upper()
    expected = artifact_fingerprint or fingerprint
    if not qa_fingerprint:
        return "QA verdict lacks immutable request_fingerprint binding"
    if expected and qa_fingerprint != expected:
        return "stale QA does not match current request fingerprint"
    return None


def inputs_present(bundle: Path, manifest: dict[str, Any], job: dict[str, Any]) -> tuple[bool, list[str]]:
    identity = list((manifest.get("character") or {}).get("identity_images") or [])[:1]
    relative = identity + [job.get("first_frame"), job.get("outfit"), job.get("background")]
    missing = [str(item) for item in relative if not item or not (bundle / str(item)).is_file()]
    return not missing, missing


def composite_prompt_and_model() -> tuple[str, str]:
    try:
        from run_c5_composite_test import MODEL, PROMPT
    except ImportError:
        from scripts.run_c5_composite_test import MODEL, PROMPT
    return str(MODEL), str(PROMPT)


def request_info(
    snap: Snapshot,
    bundle: Path,
    manifest: dict[str, Any],
    lane: str,
    ordinal: int,
    hash_cache: dict[tuple[Any, ...], str] | None = None,
) -> dict[str, Any]:
    if lane == "composite":
        existing_inputs = (snap.composite or {}).get("inputs")
        if isinstance(existing_inputs, list) and existing_inputs and (snap.composite or {}).get("prompt_sha256"):
            provider = str((snap.composite or {}).get("provider") or "kie")
            model = str((snap.composite or {}).get("model") or "")
            prompt_sha256 = str((snap.composite or {}).get("prompt_sha256") or "").upper()
            inputs = [
                {"role": str(item.get("role") or ""), "sha256": str(item.get("sha256") or "").upper()}
                for item in existing_inputs if isinstance(item, dict)
            ]
            settings = dict((snap.composite or {}).get("settings") or {})
        else:
            model, prompt = composite_prompt_and_model()
            provider = "kie"
            prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest().upper()
            identity = list((manifest.get("character") or {}).get("identity_images") or [""])[0]
            sources = [
                ("identity", bundle / str(identity)),
                ("composition", bundle / str(snap.manifest_job.get("first_frame") or "")),
                ("outfit", bundle / str(snap.manifest_job.get("outfit") or "")),
                ("environment", bundle / str(snap.manifest_job.get("background") or "")),
            ]
            inputs = [
                {"role": role, "sha256": cached_file_hash(path, hash_cache)}
                for role, path in sources
            ]
            settings = {"resolution": "2K", "aspect_ratio": "9:16", "background": "opaque"}
        request = {
            "job": snap.job,
            "lane": lane,
            "attempt_ordinal": ordinal,
            "provider": provider,
            "model": model,
            "prompt_sha256": prompt_sha256,
            "inputs": inputs,
            "settings": settings,
        }
    else:
        request = {
            "job": snap.job,
            "lane": lane,
            "attempt_ordinal": ordinal,
            "provider": "wavespeed",
            "model": "x-ai/grok-imagine-image-quality/edit",
            "prompt_sha256": hashlib.sha256(b"increase her breast size").hexdigest().upper(),
            "inputs": [{"role": "accepted_composite", "sha256": artifact_hash(snap.composite)}],
            "settings": {"resolution": "2k", "aspect_ratio": "9:16", "num_images": 1, "output_format": "jpeg"},
        }
    return {
        "schema_version": "c5-provider-request-fingerprint.v1",
        "algorithm": "SHA-256 canonical JSON",
        "fingerprint": canonical_hash(request),
        "request": request,
    }


def task(job: str, kind: str, priority: int, reason: str, **extra: Any) -> dict[str, Any]:
    result = {"job": job, "task": kind, "priority": priority, "reason": reason}
    result.update(extra)
    return result


def qa_binding(info: dict[str, Any], artifact: dict[str, Any]) -> dict[str, str]:
    return {"output_sha256": artifact_hash(artifact), "request_fingerprint": str(info["fingerprint"])}


def classify(
    snap: Snapshot,
    bundle: Path,
    manifest: dict[str, Any],
    hash_cache: dict[tuple[Any, ...], str] | None = None,
) -> tuple[str, dict[str, Any] | None, str | None]:
    job = snap.job
    if snap.parse_errors:
        return "human_review", task(job, "human_review", 0, "invalid persisted JSON", errors=snap.parse_errors), None

    composite_attempts = inferred_attempt_count(snap, "composite")
    grok_attempts = inferred_attempt_count(snap, "grok")
    composite_status = norm((snap.composite or {}).get("status"))
    if snap.composite is None:
        if active_attempt(snap, "composite"):
            return "composite_reserved", None, None
        present, missing = inputs_present(bundle, manifest, snap.manifest_job)
        if not present:
            return "blocked", None, f"missing local input(s): {', '.join(missing)}"
        if composite_attempts >= MAX_COMPOSITE_ATTEMPTS:
            return "human_review", task(job, "human_review", 0, "maximum two composite attempts reached"), None
        info = request_info(snap, bundle, manifest, "composite", composite_attempts + 1, hash_cache)
        kind = "new_composite" if composite_attempts == 0 else "identity_retry"
        return f"needs_{kind}", task(job, kind, 50 if kind == "new_composite" else 40, "composite request is ready", request_fingerprint_info=info), None

    if composite_status in PROVIDER_ACTIVE or active_attempt(snap, "composite"):
        return "composite_inflight", None, None
    if composite_status != "generated":
        if snap.composite.get("task_id"):
            return "human_review", task(job, "reconcile_provider_task", 0, "composite task id must be reconciled before retry"), None
        present, missing = inputs_present(bundle, manifest, snap.manifest_job)
        if not present:
            return "blocked", None, f"composite {composite_status or 'unknown'}; missing input(s): {', '.join(missing)}"
        if composite_attempts >= MAX_COMPOSITE_ATTEMPTS:
            return "human_review", task(job, "human_review", 0, "maximum two composite attempts reached"), None
        info = request_info(snap, bundle, manifest, "composite", composite_attempts + 1, hash_cache)
        return "needs_identity_retry", task(job, "identity_retry", 40, f"composite status is {composite_status or 'unknown'}", request_fingerprint_info=info), None

    integrity_error = artifact_integrity(snap.folder, snap.composite)
    if integrity_error:
        return "human_review", task(job, "human_review", 0, integrity_error), None
    composite_info = request_info(
        snap, bundle, manifest, "composite", max(1, composite_attempts), hash_cache
    )
    if qa_pending(snap.composite_qa):
        return "needs_composite_qa", task(
            job,
            "composite_qa",
            20,
            "generated composite needs identity/chest QA",
            ready_at=(snap.composite or {}).get("completed_at"),
            required_qa_binding=qa_binding(composite_info, snap.composite),
        ), None
    binding_error = qa_binding_error(snap.composite_qa, snap.composite, str(composite_info["fingerprint"]))
    if binding_error:
        return "human_review", task(job, "human_review", 0, binding_error), None

    qa_decision = norm((snap.composite_qa or {}).get("decision"))
    identity = norm((snap.composite_qa or {}).get("identity_match"))
    chest = norm((snap.composite_qa or {}).get("breast_size_match"))
    if qa_decision in {"accept", "grok_once"}:
        # A legacy handwritten identity/chest verdict must not release video
        # without the newer same-pass visual comparison to the source frame.
        from scripts import c5_composite_fast_qa as fast_qa
        try:
            source_frame = fast_qa.source_frame(bundle, job, snap.composite or {})
            visual_error = fast_qa.visual_contract_error(snap.composite_qa or {}, source_frame)
        except (FileNotFoundError, SystemExit) as exc:
            visual_error = f"source frame geometry comparison is unavailable: {exc}"
        if visual_error:
            return "human_review", task(job, "human_review", 0, visual_error), None
    if qa_decision == "accept" and identity == "pass" and chest == "match":
        return "complete", None, None
    if qa_decision == "accept":
        return "human_review", task(job, "human_review", 0, "accept verdict lacks identity=pass and breast_size=match"), None
    if qa_decision in {"operator_review", "human_review"}:
        return "human_review", task(job, "human_review", 10, "composite QA is uncertain"), None
    if qa_decision == "retry_composite":
        if composite_attempts >= MAX_COMPOSITE_ATTEMPTS:
            return "human_review", task(job, "human_review", 0, "maximum two composite attempts reached"), None
        present, missing = inputs_present(bundle, manifest, snap.manifest_job)
        if not present:
            return "blocked", None, f"identity retry needs missing input(s): {', '.join(missing)}"
        info = request_info(snap, bundle, manifest, "composite", composite_attempts + 1, hash_cache)
        return "needs_identity_retry", task(job, "identity_retry", 40, "identity failed; retry from original four references", request_fingerprint_info=info), None
    if qa_decision != "grok_once":
        return "human_review", task(job, "human_review", 0, f"unknown composite QA decision: {qa_decision or 'empty'}"), None

    grok_status = norm((snap.grok or {}).get("status"))
    if snap.grok is None:
        if active_attempt(snap, "grok"):
            return "grok_reserved", None, None
        if grok_attempts >= MAX_GROK_ATTEMPTS:
            return "human_review", task(job, "human_review", 0, "single allowed Grok attempt is already consumed"), None
        info = request_info(snap, bundle, manifest, "grok", 1, hash_cache)
        return "needs_grok", task(job, "conditional_grok", 30, "identity passed and chest size is smaller", request_fingerprint_info=info), None
    if grok_status in PROVIDER_ACTIVE or active_attempt(snap, "grok"):
        return "grok_inflight", None, None
    if grok_status != "generated":
        if snap.grok.get("task_id"):
            return "human_review", task(job, "reconcile_provider_task", 0, "Grok task id must be reconciled; no second Grok attempt allowed"), None
        return "human_review", task(job, "human_review", 5, f"single allowed Grok attempt is {grok_status or 'unknown'}"), None

    integrity_error = artifact_integrity(snap.folder, snap.grok)
    if integrity_error:
        return "human_review", task(job, "human_review", 0, integrity_error), None
    grok_info = request_info(snap, bundle, manifest, "grok", 1, hash_cache)
    if qa_pending(snap.grok_qa):
        return "needs_grok_reqa", task(
            job,
            "grok_reqa",
            0,
            "generated Grok result needs final identity/chest QA",
            ready_at=(snap.grok or {}).get("completed_at"),
            required_qa_binding=qa_binding(grok_info, snap.grok),
        ), None
    binding_error = qa_binding_error(snap.grok_qa, snap.grok, str(grok_info["fingerprint"]))
    if binding_error:
        return "human_review", task(job, "human_review", 0, binding_error), None
    decision = norm((snap.grok_qa or {}).get("decision"))
    identity = norm((snap.grok_qa or {}).get("identity_match"))
    chest = norm((snap.grok_qa or {}).get("breast_size_match"))
    if decision == "accept" and identity == "pass" and chest == "match":
        return "complete", None, None
    return "human_review", task(job, "human_review", 0, "Grok final QA did not pass; no second correction allowed"), None


def deadline_policy(args: argparse.Namespace, now: datetime) -> dict[str, Any]:
    if args.elapsed_minutes is not None:
        if args.elapsed_minutes < 0:
            raise SystemExit("--elapsed-minutes must be non-negative")
        start = now - timedelta(minutes=args.elapsed_minutes)
    elif args.deadline_start:
        start = parse_time(args.deadline_start, "--deadline-start")
    else:
        return {
            "enabled": False, "now": iso(now), "start": None, "dispatch_cutoff": None,
            "deadline": None, "elapsed_minutes": None, "new_first_attempts_allowed": True,
            "provider_dispatch_allowed": True,
        }
    if args.dispatch_cutoff_minutes < 0 or args.deadline_minutes <= 0:
        raise SystemExit("deadline values must be positive")
    if args.dispatch_cutoff_minutes > args.deadline_minutes:
        raise SystemExit("--dispatch-cutoff-minutes cannot exceed --deadline-minutes")
    cutoff = start + timedelta(minutes=args.dispatch_cutoff_minutes)
    deadline = start + timedelta(minutes=args.deadline_minutes)
    return {
        "enabled": True, "now": iso(now), "start": iso(start), "dispatch_cutoff": iso(cutoff),
        "deadline": iso(deadline), "elapsed_minutes": round((now - start).total_seconds() / 60, 3),
        "new_first_attempts_allowed": now < cutoff, "provider_dispatch_allowed": now < deadline,
    }


def load_snapshots(bundle: Path, manifest: dict[str, Any]) -> list[Snapshot]:
    result: list[Snapshot] = []
    for row in manifest.get("jobs") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        job = str(row["id"])
        folder = bundle / "outputs" / job / "composite-test"
        errors: list[str] = []
        result.append(Snapshot(
            job=job, folder=folder, manifest_job=row,
            composite=read_json(folder / COMPOSITE_LEDGER, errors),
            composite_qa=read_json(folder / COMPOSITE_QA, errors),
            grok=read_json(folder / GROK_LEDGER, errors),
            grok_qa=read_json(folder / GROK_QA, errors),
            attempts=load_attempts(bundle, job, errors), parse_errors=errors,
        ))
    return result


def active_claim(bundle: Path, item: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    value = read_json(claim_path(bundle, str(item["job"]), str(item["task"])))
    if not value:
        return None
    try:
        expiry = parse_time(str(value.get("lease_expires_at") or ""), "claim lease_expires_at")
    except SystemExit:
        return {"invalid": True, **value}
    return value if expiry > now else None


def acquire_claim(bundle: Path, item: dict[str, Any], worker: str, lease_seconds: int) -> dict[str, Any] | None:
    now = utc_now()
    path = claim_path(bundle, str(item["job"]), str(item["task"]))
    claim = {
        "schema_version": "c5-first-frame-claim.v1", "claim_id": uuid.uuid4().hex,
        "job": item["job"], "task": item["task"], "worker_id": worker,
        "acquired_at": iso(now), "lease_seconds": lease_seconds,
        "lease_expires_at": iso(now + timedelta(seconds=lease_seconds)),
        "request_fingerprint": ((item.get("request_fingerprint_info") or {}).get("fingerprint")),
    }
    if exclusive_json(path, claim):
        return claim
    guard = acquire_guard(path, worker)
    try:
        existing = read_json(path)
        if existing:
            try:
                expiry = parse_time(str(existing.get("lease_expires_at") or ""), "claim lease_expires_at")
            except SystemExit:
                expiry = datetime.min.replace(tzinfo=timezone.utc)
            if expiry > now:
                return None
        claim["replaces_expired_claim_id"] = (existing or {}).get("claim_id")
        atomic_json(path, claim)
        return claim
    finally:
        guard.unlink(missing_ok=True)


def release_claim(bundle: Path, spec: str, worker: str) -> dict[str, Any]:
    try:
        job, kind = spec.split(":", 1)
    except ValueError as exc:
        raise SystemExit("--release-claim must be JOB:TASK") from exc
    path = claim_path(bundle, job, kind)
    guard = acquire_guard(path, worker)
    try:
        existing = read_json(path)
        if not existing:
            return {"released": False, "reason": "claim_not_found", "job": job, "task": kind}
        if existing.get("worker_id") != worker:
            raise SystemExit("claim belongs to a different worker")
        path.unlink(missing_ok=True)
        return {"released": True, "job": job, "task": kind, "claim_id": existing.get("claim_id")}
    finally:
        guard.unlink(missing_ok=True)


def build_plan(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Snapshot], dict[str, Any]]:
    bundle = args.bundle.resolve()
    manifest_path = Path(getattr(args, "runtime_manifest", None) or (bundle / "runtime-manifest.json")).resolve()
    manifest = read_json(manifest_path)
    if manifest is None:
        raise SystemExit(f"missing runtime manifest: {manifest_path}")
    if not isinstance(manifest.get("jobs"), list):
        raise SystemExit("runtime manifest has no jobs list")
    now = utc_now()
    deadline = deadline_policy(args, now)
    qa_agents = max(1, min(int(args.qa_agents), MAX_QA_AGENTS))
    kie_cap, grok_cap = max(0, int(args.kie_cap)), max(0, int(args.grok_cap))
    snapshots = load_snapshots(bundle, manifest)
    by_job = {snap.job: snap for snap in snapshots}
    # One short-lived cache for this read-only snapshot. Shared identity,
    # outfit, and environment inputs are common in a 15-EC batch.
    hash_cache: dict[tuple[Any, ...], str] = {}
    queues = {name: [] for name in ("grok_reqa", "composite_qa", "human_review", "reconcile_provider_task", "conditional_grok", "identity_retry", "new_composite")}
    states, blockers, deferred = [], [], []
    for snap in snapshots:
        state, action, blocker = classify(snap, bundle, manifest, hash_cache)
        if action and action["task"] == "new_composite" and not deadline["new_first_attempts_allowed"]:
            deferred.append({**action, "deferred_reason": "new first attempts suppressed after dispatch cutoff"})
            action, state = None, "deferred_after_cutoff"
        elif action and action["task"] in {"conditional_grok", "identity_retry", "new_composite"} and not deadline["provider_dispatch_allowed"]:
            deferred.append({**action, "deferred_reason": "provider deadline reached"})
            action, state = None, "deferred_after_deadline"
        states.append({"job": snap.job, "state": state, "next_task": action and action["task"]})
        if action:
            queues[action["task"]].append(action)
        if blocker:
            blockers.append({"job": snap.job, "reason": blocker})
    def schedule_key(item: dict[str, Any]) -> tuple[int, str, str]:
        # Inside the same finish-first class, clear the oldest completed
        # artifact first. This reduces completion-to-QA latency without
        # changing any verdict, retry, or provider-dispatch rule.
        ready_at = str(item.get("ready_at") or "9999-12-31T23:59:59.999999+00:00")
        return int(item["priority"]), ready_at, str(item["job"])

    for values in queues.values():
        values.sort(key=schedule_key)
    agent_order = sorted(queues["grok_reqa"] + queues["composite_qa"], key=schedule_key)
    grok_order = queues["conditional_grok"]
    kie_order = sorted(queues["identity_retry"] + queues["new_composite"], key=schedule_key)
    claimed: list[dict[str, Any]] = []

    def unclaimed(values: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ready = []
        for item in values:
            claim = active_claim(bundle, item, now)
            if claim:
                claimed.append({"job": item["job"], "task": item["task"], "claim": claim})
            else:
                ready.append(item)
        return ready

    agent_ready, grok_ready, kie_ready = unclaimed(agent_order), unclaimed(grok_order), unclaimed(kie_order)
    human_review = sorted(queues["human_review"] + queues["reconcile_provider_task"], key=schedule_key)
    complete = [row["job"] for row in states if row["state"] == "complete"]
    inflight = [row for row in states if row["state"].endswith(("_inflight", "_reserved"))]
    plan = {
        "schema_version": "c5-first-frame-commander.v2", "mode": "read_only_dry_planner",
        "generated_at": iso(now), "bundle": str(bundle), "batch_id": manifest.get("batch_id"),
        "policy": {
            "per_ec_state_machine": True, "batch_stage_barriers": False, "finish_first": True,
            "central_paid_dispatch_only": True, "planner_provider_calls": 0, "qa_agent_cap": qa_agents,
            "provider_caps": {"kie": kie_cap, "grok": grok_cap},
            "attempt_caps": {"composite_total": MAX_COMPOSITE_ATTEMPTS, "grok_total": MAX_GROK_ATTEMPTS},
            "deadline": deadline,
        },
        "summary": {
            "jobs": len(states), "complete": len(complete), "inflight": len(inflight),
            "agent_ready": len(agent_ready), "provider_ready": len(grok_ready) + len(kie_ready),
            "human_review": len(human_review), "claimed": len(claimed), "blocked": len(blockers),
            "deferred": len(deferred),
        },
        "complete_jobs": complete, "inflight": inflight,
        "agent_ready": {"dispatch_now": agent_ready[:qa_agents], "grok_reqa": queues["grok_reqa"], "composite_qa": queues["composite_qa"]},
        "human_review": human_review,
        "provider_ready": {
            "dispatch_now": {"grok": grok_ready[:grok_cap], "kie": kie_ready[:kie_cap]},
            "conditional_grok": grok_order, "identity_retry": queues["identity_retry"], "new_composite": queues["new_composite"],
        },
        "claimed": claimed, "deferred": deferred, "blocked": blockers, "states": states,
    }
    return plan, by_job, manifest


def reserve_attempt(bundle: Path, snap: Snapshot, lane: str, fingerprint: str, worker: str) -> dict[str, Any]:
    cap = MAX_COMPOSITE_ATTEMPTS if lane == "composite" else MAX_GROK_ATTEMPTS
    path = attempt_path(bundle, snap.job)
    guard = acquire_guard(path, worker)
    try:
        ledger = load_attempts(bundle, snap.job)
        attempts = ledger[lane]
        for existing in attempts:
            if str(existing.get("request_fingerprint") or "").upper() == fingerprint.upper():
                return {"reserved": False, "idempotent": True, "attempt": existing}
        count = inferred_attempt_count(Snapshot(job=snap.job, folder=snap.folder, manifest_job=snap.manifest_job, composite=snap.composite, grok=snap.grok, attempts=ledger), lane)
        if count >= cap:
            raise SystemExit(f"{snap.job} {lane} attempt cap reached ({cap})")
        now = iso(utc_now())
        attempt = {
            "attempt_id": uuid.uuid4().hex, "ordinal": count + 1,
            "request_fingerprint": fingerprint.upper(), "status": "reserved",
            "reserved_by": worker, "reserved_at": now, "updated_at": now,
        }
        attempts.append(attempt)
        ledger["updated_at"] = now
        atomic_json(path, ledger)
        return {"reserved": True, "idempotent": False, "attempt": attempt}
    finally:
        guard.unlink(missing_ok=True)


def record_attempt(bundle: Path, job: str, lane: str, fingerprint: str, status: str, worker: str, task_id: str | None) -> dict[str, Any]:
    path = attempt_path(bundle, job)
    guard = acquire_guard(path, worker)
    try:
        ledger = load_attempts(bundle, job)
        attempt = next((item for item in ledger[lane] if str(item.get("request_fingerprint") or "").upper() == fingerprint.upper()), None)
        if not attempt:
            raise SystemExit("attempt reservation not found; reserve before recording provider state")
        old = norm(attempt.get("status"))
        allowed = {
            "reserved": {"submitted", "failed", "cancelled"},
            "submitted": {"running", "processing", "queued", "generated", "failed", "cancelled"},
            "running": {"generated", "failed", "cancelled"},
            "processing": {"generated", "failed", "cancelled"},
            "queued": {"running", "processing", "generated", "failed", "cancelled"},
        }
        if status != old and status not in allowed.get(old, set()):
            raise SystemExit(f"invalid attempt state transition: {old} -> {status}")
        prior_task = str(attempt.get("task_id") or "")
        if prior_task and task_id and prior_task != task_id:
            raise SystemExit("task_id is immutable once recorded")
        attempt.update({"status": status, "updated_by": worker, "updated_at": iso(utc_now())})
        if task_id:
            attempt["task_id"] = task_id
        ledger["updated_at"] = attempt["updated_at"]
        atomic_json(path, ledger)
        return {"recorded": True, "attempt": attempt}
    finally:
        guard.unlink(missing_ok=True)


def reopen_failed_attempt(
    bundle: Path,
    job: str,
    lane: str,
    fingerprint: str,
    worker: str,
    reason: str,
) -> dict[str, Any]:
    """Reuse one attempt only after the provider proved it produced no output.

    This does not increase the creative-attempt count or change the immutable
    fingerprint.  Provider-specific reconciliation evidence must be recorded
    before a dispatcher calls this helper.
    """
    path = attempt_path(bundle, job)
    guard = acquire_guard(path, worker)
    try:
        ledger = load_attempts(bundle, job)
        attempt = next(
            (
                item for item in ledger[lane]
                if str(item.get("request_fingerprint") or "").upper() == fingerprint.upper()
            ),
            None,
        )
        if not attempt:
            raise SystemExit("attempt reservation not found")
        if norm(attempt.get("status")) != "failed":
            raise SystemExit("only a failed provider attempt can be reopened")
        now = iso(utc_now())
        attempt["status"] = "reserved"
        attempt["updated_by"] = worker
        attempt["updated_at"] = now
        attempt.setdefault("provider_reconciliations", []).append({
            "reason": reason,
            "confirmed_no_usable_output": True,
            "reopened_at": now,
            "reopened_by": worker,
        })
        ledger["updated_at"] = now
        atomic_json(path, ledger)
        return {"reopened": True, "attempt": attempt}
    finally:
        guard.unlink(missing_ok=True)


def parse_spec(value: str, label: str) -> tuple[str, str]:
    try:
        job, lane = value.split(":", 1)
    except ValueError as exc:
        raise SystemExit(f"{label} must be JOB:LANE") from exc
    if lane not in {"composite", "grok"}:
        raise SystemExit("LANE must be composite or grok")
    return job, lane


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--runtime-manifest", type=Path,
                        help="Reviewed derived runtime manifest; defaults to bundle/runtime-manifest.json")
    parser.add_argument("--qa-agents", type=int, default=3)
    parser.add_argument("--kie-cap", type=int, default=3)
    parser.add_argument("--grok-cap", type=int, default=3)
    parser.add_argument("--deadline-start", help="ISO-8601 SLA start; omitted disables deadline suppression")
    parser.add_argument("--elapsed-minutes", type=float, help="Testing/resume shorthand: treat SLA as already this many minutes old")
    parser.add_argument("--dispatch-cutoff-minutes", "--cutoff-minutes", type=float, default=25.0)
    parser.add_argument("--deadline-minutes", type=float, default=30.0)
    parser.add_argument("--dry-run", action="store_true", help="Compatibility flag; planning is always read-only")
    parser.add_argument("--compact", action="store_true")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--claim-next", choices=("agent", "kie", "grok"))
    modes.add_argument("--release-claim", metavar="JOB:TASK")
    modes.add_argument("--reserve-attempt", metavar="JOB:LANE")
    modes.add_argument("--record-attempt", metavar="JOB:LANE")
    parser.add_argument("--worker-id")
    parser.add_argument("--lease-seconds", type=int, default=900)
    parser.add_argument("--expected-fingerprint")
    parser.add_argument("--attempt-status", choices=tuple(sorted(ATTEMPT_ACTIVE | ATTEMPT_TERMINAL)))
    parser.add_argument("--task-id")
    return parser.parse_args()


def emit(value: dict[str, Any], compact: bool) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=None if compact else 2))


def main() -> int:
    args = parse_args()
    mutating = args.claim_next or args.release_claim or args.reserve_attempt or args.record_attempt
    if mutating and not args.worker_id:
        raise SystemExit("mutation modes require --worker-id")
    if not 30 <= args.lease_seconds <= 3600:
        raise SystemExit("--lease-seconds must be between 30 and 3600")
    plan, snapshots, _manifest = build_plan(args)
    bundle = args.bundle.resolve()
    if args.release_claim:
        emit(release_claim(bundle, args.release_claim, args.worker_id), args.compact)
        return 0
    if args.claim_next:
        candidates = plan["agent_ready"]["dispatch_now"] if args.claim_next == "agent" else plan["provider_ready"]["dispatch_now"][args.claim_next]
        for item in candidates:
            claim = acquire_claim(bundle, item, args.worker_id, args.lease_seconds)
            if claim:
                emit({"claimed": True, "claim": claim, "task": item, "provider_calls": 0}, args.compact)
                return 0
        emit({"claimed": False, "reason": "no_unclaimed_ready_task", "provider_calls": 0}, args.compact)
        return 0
    if args.reserve_attempt:
        if not args.expected_fingerprint:
            raise SystemExit("--reserve-attempt requires --expected-fingerprint")
        job, lane = parse_spec(args.reserve_attempt, "--reserve-attempt")
        snap = snapshots.get(job)
        if not snap:
            raise SystemExit(f"unknown job: {job}")
        provider_lane = "kie" if lane == "composite" else "grok"
        item = next((value for value in plan["provider_ready"]["dispatch_now"][provider_lane] if value["job"] == job), None)
        if not item:
            raise SystemExit(f"{job} is not currently provider-ready in {provider_lane}")
        actual = str((item.get("request_fingerprint_info") or {}).get("fingerprint") or "")
        if actual.upper() != args.expected_fingerprint.upper():
            raise SystemExit("request fingerprint changed; refresh the plan")
        response = reserve_attempt(bundle, snap, lane, actual, args.worker_id)
        response["provider_calls"] = 0
        emit(response, args.compact)
        return 0
    if args.record_attempt:
        if not args.expected_fingerprint or not args.attempt_status:
            raise SystemExit("--record-attempt requires --expected-fingerprint and --attempt-status")
        job, lane = parse_spec(args.record_attempt, "--record-attempt")
        if job not in snapshots:
            raise SystemExit(f"unknown job: {job}")
        response = record_attempt(bundle, job, lane, args.expected_fingerprint, args.attempt_status, args.worker_id, args.task_id)
        response["provider_calls"] = 0
        emit(response, args.compact)
        return 0
    emit(plan, args.compact)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
