#!/usr/bin/env python3
"""Run one operator-approved, single-pass C5 branded first-frame test."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODEL = "gpt-image-2-5-sunburst-image-to-image"
PROMPT = """Create one photorealistic final frame at 2K in vertical 9:16.

Reference roles are strict:
- Image 1 is the identity reference and the comparison reference for later chest-proportion QA.
- Image 2 is the composition, pose, and camera reference.
- Image 3 is the outfit reference only.
- Image 4 is the environment reference only and contains no person.

Use the recognizable face, facial structure, hair, and skin tone of Image 1. Keep a neutral expression, eyes open, and the woman looking toward the camera. Do not deliberately enlarge or correct breast size in this GPT request; that decision is made by the fast QA after generation and, only when needed, routed to Grok Imagine Quality.

Image 2 is an absolute camera-space and frame-geometry lock. Match its aspect ratio, camera angle, camera height, lens perspective, horizon, headroom, framing, crop boundaries, subject-to-frame size ratio, normalized subject position, and visible-body cutoff exactly. Lock the exact pose and hand placement. Do not zoom in or out, make her smaller or larger, enlarge the scene, recenter her, add headroom, cut off additional body parts, or reveal body areas outside Image 2's crop. Styling and environment changes must be reprojected into Image 2's unchanged camera and frame geometry.

Transfer only the outfit design from Image 3. Do not copy Image 3's person, face, body, pose, lighting, background, crop, or framing. Apply only garment details naturally visible inside Image 2's existing crop. Do not invent or force jeans, waistbands, skirts, trousers, or other lower-body garments outside that crop.

Replace the environment with the in-house setting represented by Image 4. Rebuild and adapt the room around Image 2's locked camera and unchanged subject. Preserve coherent perspective, contact shadows, reflected light, ambient color spill, depth, and occlusion so she looks physically present there.

Do not copy any reference person other than the identity in Image 1. No identity drift, expressive face, closed eyes, distorted hands, altered pose, changed crop, changed subject scale, floating subject, or artificial compositing."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=180) as response, part.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
    if part.stat().st_size < 20_000:
        part.unlink(missing_ok=True)
        raise RuntimeError("provider result is too small to be a usable image")
    os.replace(part, dest)


def validate_output_contract(path: Path) -> dict[str, Any]:
    """Enforce the non-creative 2K vertical output contract before QA."""
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            width, height = image.size
    except ModuleNotFoundError as exc:
        if exc.name != "PIL":
            raise
        # The lightweight VPS generation environment may not include Pillow.
        # Kie Sunburst outputs PNG; validate its signature and IHDR without
        # installing a new dependency after a paid provider task has completed.
        with path.open("rb") as image:
            header = image.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise RuntimeError("downloaded output is not a valid PNG header") from exc
        width, height = struct.unpack(">II", header[16:24])
    except Exception as exc:
        raise RuntimeError(f"downloaded output is not a valid image: {exc}") from exc
    if width <= 0 or height <= 0:
        raise RuntimeError("downloaded output has invalid dimensions")
    ratio = width / height
    expected = 9 / 16
    if abs(ratio - expected) > 0.01:
        raise RuntimeError(f"output contract failed: expected 9:16, got {width}x{height}")
    if max(width, height) < 1900:
        raise RuntimeError(f"output contract failed: expected 2K-class image, got {width}x{height}")
    return {"width": width, "height": height, "aspect_ratio": "9:16", "resolution": "2K"}


def request_fingerprint(job: str, attempt: int, inputs: list[Path]) -> tuple[str, list[dict[str, str]]]:
    input_rows = [
        {"role": role, "path": str(path), "sha256": sha256(path)}
        for role, path in zip(("identity", "composition", "outfit", "environment"), inputs)
    ]
    material = {
        "job": job,
        "lane": "composite",
        "attempt_ordinal": attempt,
        "provider": "kie",
        "model": MODEL,
        "prompt_sha256": hashlib.sha256(PROMPT.encode("utf-8")).hexdigest().upper(),
        "inputs": [{"role": row["role"], "sha256": row["sha256"]} for row in input_rows],
        "settings": {"resolution": "2K", "aspect_ratio": "9:16", "background": "opaque"},
    }
    raw = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().upper(), input_rows


def verified_approved_request_attestation(bundle: Path, manifest_path: Path, job: str,
                                          fingerprint: str, input_rows: list[dict[str, str]]) -> bool:
    """Verify a portable, hash-approved request when source evidence paths are PC-local."""
    approval_path = bundle / ".preflight/paid-requests.json"
    if not manifest_path.is_file() or not approval_path.is_file():
        return False
    try:
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        attested_hash = sha256(manifest_path)
        if not any(str(row.get("tranche_kie_request_manifest_sha256") or "").upper() == attested_hash
                   for row in approval.get("approval_history") or []):
            return False
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != "c5-house-b-first-frame-request-candidate.v1":
            return False
        matches = [row for row in manifest.get("jobs") or [] if row.get("ec_id") == job]
        if len(matches) != 1 or str(matches[0].get("fingerprint") or "").upper() != fingerprint.upper():
            return False
        candidate = matches[0]
        gates = candidate.get("verified_asset_gates") or {}
        if not all(gates.get(key) is True for key in
                   ("source_frame", "outfit", "background", "background_person_free")):
            return False
        expected_inputs = (candidate.get("request") or {}).get("inputs") or []
        return [{"role": item["role"], "sha256": str(item["sha256"]).upper()}
                for item in expected_inputs] == [
                    {"role": item["role"], "sha256": str(item["sha256"]).upper()}
                    for item in input_rows]
    except (KeyError, OSError, ValueError, TypeError):
        return False


def create_dispatch_claim(path: Path, payload: dict[str, Any]) -> None:
    """Atomically reserve one exact paid request across processes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise SystemExit(f"exact request is already claimed; reconcile instead of resubmitting: {path}") from exc
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def qa_template(
    job: str, attempt: int, dest: Path, output_hash: str, fingerprint: str
) -> dict[str, Any]:
    return {
        "schema_version": "1.1",
        "job": job,
        "stage": "composite",
        "attempt": attempt,
        "request_fingerprint": fingerprint,
        "output_path": str(dest),
        "output_sha256": output_hash,
        "identity_match": "pending",
        "breast_size_match": "pending",
        "needs_breast_enhancement": None,
        "decision_rule": (
            "accept immediately when identity and visible breast/chest proportions match the canonical "
            "reference; if identity passes but proportions are clearly smaller, route once to Grok "
            "Imagine Quality; identity failure returns to the original composite"
        ),
        "grok_model": "x-ai/grok-imagine-image-quality/edit",
        "grok_prompt": "increase her breast size",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--runtime-manifest", type=Path,
                        help="Reviewed derived runtime manifest for exact composite inputs")
    parser.add_argument("--approved-request-manifest", type=Path,
                        help="Hash-approved portable request attestation for cross-machine dispatch")
    parser.add_argument("--job", required=True)
    parser.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Resume the recorded Kie task without creating another paid request.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    manifest_path = (args.runtime_manifest or (bundle / "runtime-manifest.json")).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    job = next((row for row in manifest["jobs"] if row["id"] == args.job), None)
    if not job:
        raise SystemExit(f"unknown job: {args.job}")
    inputs = [
        bundle / manifest["character"]["identity_images"][0],
        bundle / job["first_frame"],
        bundle / job["outfit"],
        bundle / job["background"],
    ]
    missing = [str(path) for path in inputs if not path.is_file()]
    if missing:
        raise SystemExit(f"missing input(s): {missing}")

    attempt = int(args.attempt)
    test_dir = bundle / "outputs" / args.job / "composite-test"
    ledger_path = test_dir / "composite-test.json"
    attempt_ledger_path = test_dir / f"composite-attempt-{attempt:02d}.json"
    fingerprint, input_rows = request_fingerprint(args.job, attempt, inputs)
    claim_path = bundle / ".dispatch-claims" / f"{fingerprint}.json"
    recovered_pre_submit: dict | None = None
    old: dict[str, Any] | None = None
    if ledger_path.exists():
        old = json.loads(ledger_path.read_text(encoding="utf-8"))
        recorded_attempt = int(old.get("attempt") or 1)
        uncertain_submit = old.get("status") == "submitting" and bool(
            old.get("task_id") or old.get("submitted_at")
        )
        # A provider task id is durable evidence that a paid request may exist.
        # Never replace that ledger with a fresh submission, regardless of the
        # wrapper's terminal-looking status; reconcile the provider task first.
        if args.reconcile:
            if not old.get("task_id"):
                raise SystemExit("--reconcile requires a recorded Kie task_id")
            if recorded_attempt != attempt:
                raise SystemExit(
                    f"--reconcile attempt mismatch: ledger records attempt {recorded_attempt}"
                )
        elif recorded_attempt == attempt and (
            old.get("task_id") or old.get("status") in {"submitted", "generated"} or uncertain_submit
        ):
            raise SystemExit(f"existing composite test must be reconciled first: {ledger_path}")
        if recorded_attempt == attempt and old.get("status") == "submitting":
            recovered_pre_submit = {
                "status": old.get("status"),
                "created_at": old.get("created_at"),
                "reason": "wrapper failed before provider client import; no task id or submitted timestamp exists",
            }
    elif args.reconcile:
        raise SystemExit(f"nothing to reconcile: {ledger_path}")

    if attempt == 2 and not args.reconcile:
        prior_ledger = test_dir / "composite-attempt-01.json"
        qa_path = test_dir / "fast-qa.json"
        if not prior_ledger.is_file() or not qa_path.is_file():
            raise SystemExit("attempt 2 requires immutable attempt-1 ledger and fast QA")
        prior = json.loads(prior_ledger.read_text(encoding="utf-8"))
        prior_qa = json.loads(qa_path.read_text(encoding="utf-8"))
        if not (
            prior.get("status") == "generated"
            and prior_qa.get("decision") == "retry_composite"
            and str(prior_qa.get("output_sha256", "")).upper()
            == str(prior.get("output_sha256", "")).upper()
        ):
            raise SystemExit("attempt 2 is allowed only after hash-bound identity-failure QA on attempt 1")
    if attempt_ledger_path.exists() and not args.reconcile:
        raise SystemExit(f"attempt {attempt} already exists: {attempt_ledger_path}")
    if not args.dry_run and not args.reconcile:
        from scripts.c5_approved_assets import paid_request_approved, qualification_hold, verified_gates

        hold = qualification_hold(bundle, args.job)
        if hold:
            raise SystemExit(f"paid composite blocked by qualification hold: {hold}")

        if args.approved_request_manifest:
            if not verified_approved_request_attestation(
                    bundle, args.approved_request_manifest.resolve(), args.job,
                    fingerprint, input_rows):
                raise SystemExit("paid composite blocked by invalid exact request attestation")
        else:
            gates = verified_gates(bundle, job)
            if not all(gates.values()):
                failed = ", ".join(name for name, passed in gates.items() if not passed)
                raise SystemExit(f"paid composite blocked by unverified asset approval: {failed}")
        if not paid_request_approved(bundle, fingerprint):
            raise SystemExit("paid composite blocked: exact request fingerprint lacks operator approval")
    record = {
        "schema_version": "1.0",
        "job": args.job,
        "stage": "composite",
        "attempt": attempt,
        "request_fingerprint": fingerprint,
        "provider": "kie",
        "model": MODEL,
        "status": "planned" if args.dry_run else "submitting",
        "prompt": PROMPT,
        "prompt_sha256": hashlib.sha256(PROMPT.encode("utf-8")).hexdigest().upper(),
        "inputs": input_rows,
        "settings": {"resolution": "2K", "aspect_ratio": "9:16", "background": "opaque"},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if recovered_pre_submit:
        record["recovered_pre_submit"] = recovered_pre_submit
    if args.dry_run:
        print(json.dumps({**record, "provider_calls": 0, "filesystem_writes": 0}, indent=2, ensure_ascii=False))
        return 0

    os.chdir(ROOT)
    from core import gen_cli as G
    from clients.kie_client import KieClient
    from scripts import c5_first_frame_commander as Commander

    claim: dict[str, Any] | None = None
    commander_attempt_tracked = False
    if args.reconcile:
        assert old is not None
        record = old
        task_id = str(record["task_id"])
        recorded_fingerprint = str(record.get("request_fingerprint") or fingerprint)
        recorded_claim_path = bundle / ".dispatch-claims" / f"{recorded_fingerprint}.json"
        if recorded_claim_path.is_file():
            claim = json.loads(recorded_claim_path.read_text(encoding="utf-8"))
            claim_path = recorded_claim_path
    else:
        commander_snap = Commander.Snapshot(
            job=args.job,
            folder=test_dir,
            manifest_job=job,
            composite=old,
            attempts=Commander.load_attempts(bundle, args.job),
        )
        reservation = Commander.reserve_attempt(
            bundle, commander_snap, "composite", fingerprint, "primary-codex-commander"
        )
        if not reservation.get("reserved"):
            raise SystemExit("exact composite attempt is already reserved; reconcile instead")
        commander_attempt_tracked = True
        claim = {
            "schema_version": "1.0",
            "request_fingerprint": fingerprint,
            "job": args.job,
            "stage": "composite",
            "attempt": attempt,
            "owner": "primary-codex-commander",
            "status": "claimed",
            "claimed_at": datetime.now(timezone.utc).isoformat(),
        }
        create_dispatch_claim(claim_path, claim)
        atomic_json(ledger_path, record)
        atomic_json(attempt_ledger_path, record)

    try:
        client = KieClient()
        if not args.reconcile:
            urls = [G.kie_asset_url(str(path)) for path in inputs]
            payload = G.image_edit_payload(
                MODEL, PROMPT, urls, purpose="reel",
                resolution="2K", aspect_ratio="9:16", background="opaque",
            )
            submitted = client.create_task(payload, model=MODEL)
            task_id = str(submitted["task_id"])
            record.update({
                "status": "submitted",
                "task_id": task_id,
                "submitted_at": datetime.now(timezone.utc).isoformat(),
            })
            atomic_json(ledger_path, record)
            atomic_json(attempt_ledger_path, record)
            claim.update({"status": "submitted", "task_id": task_id, "submitted_at": record["submitted_at"]})
            atomic_json(claim_path, claim)
            Commander.record_attempt(
                bundle, args.job, "composite", fingerprint, "submitted",
                "primary-codex-commander", task_id,
            )
        started = time.monotonic()
        completed = client.wait_task(task_id)
        output_urls = completed.get("outputs") or []
        if not output_urls:
            raise RuntimeError("provider returned no output")
        dest = test_dir / f"composite-attempt-{attempt:02d}.png"
        download(output_urls[0], dest)
        output_contract = validate_output_contract(dest)
        record.update({
            "status": "generated",
            "output_path": str(dest),
            "output_sha256": sha256(dest),
            "output_urls": list(output_urls),
            "output_contract": output_contract,
            "provider_seconds": round(time.monotonic() - started, 2),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        atomic_json(ledger_path, record)
        atomic_json(attempt_ledger_path, record)
        # Bind QA to the artifact only after download and hashing.  Creating
        # this earlier can orphan a real paid task and leave a stale verdict.
        atomic_json(test_dir / "fast-qa.json", qa_template(
            args.job, attempt, dest, str(record["output_sha256"]), fingerprint
        ))
        if claim is not None:
            claim.update({
                "status": "generated",
                "output_sha256": record["output_sha256"],
                "completed_at": record["completed_at"],
            })
            atomic_json(claim_path, claim)
        if commander_attempt_tracked:
            Commander.record_attempt(
                bundle, args.job, "composite", fingerprint, "generated",
                "primary-codex-commander", task_id,
            )
        print(json.dumps({
            "ok": True,
            "job": args.job,
            "task_id": task_id,
            "output_path": str(dest),
            "provider_url": output_urls[0],
            "provider_seconds": record["provider_seconds"],
        }, indent=2))
        return 0
    except Exception as exc:
        record.update({
            # Once a task id exists the provider state is authoritative.  A
            # local wait/download failure requires reconciliation, not retry.
            "status": "reconciliation_required" if record.get("task_id") else "failed_pre_submit",
            "error": str(exc)[:500],
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        atomic_json(ledger_path, record)
        atomic_json(attempt_ledger_path, record)
        if claim is not None:
            claim.update({
                "status": record["status"],
                "task_id": record.get("task_id"),
                "error": record["error"],
                "completed_at": record["completed_at"],
            })
            atomic_json(claim_path, claim)
        if commander_attempt_tracked:
            Commander.record_attempt(
                bundle, args.job, "composite", fingerprint, "failed",
                "primary-codex-commander", record.get("task_id"),
            )
        raise


if __name__ == "__main__":
    raise SystemExit(main())
