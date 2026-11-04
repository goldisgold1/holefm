#!/usr/bin/env python3
"""Dispatch hash-bound C5 Grok corrections through the sole paid queue."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GROK_MODEL = "x-ai/grok-imagine-image-quality/edit"
GROK_PROMPT = "increase her breast size"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def grok_request_fingerprint(job: str, source_hash: str) -> str:
    from scripts import c5_first_frame_commander as Commander
    request = {
        "job": job,
        "lane": "grok",
        "attempt_ordinal": 1,
        "provider": "wavespeed",
        "model": GROK_MODEL,
        "prompt_sha256": hashlib.sha256(GROK_PROMPT.encode("utf-8")).hexdigest().upper(),
        "inputs": [{"role": "accepted_composite", "sha256": source_hash}],
        "settings": {
            "resolution": "2k",
            "aspect_ratio": "9:16",
            "num_images": 1,
            "output_format": "jpeg",
        },
    }
    return Commander.canonical_hash(request)


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def resolve_output(bundle: Path, raw: str) -> Path:
    path = Path(raw)
    if path.is_file():
        return path.resolve()
    if "outputs" in path.parts:
        candidate = bundle / "outputs" / Path(*path.parts[path.parts.index("outputs") + 1:])
        if candidate.is_file():
            return candidate.resolve()
    candidate = bundle / path
    if candidate.is_file():
        return candidate.resolve()
    raise FileNotFoundError(raw)


def download(url: str, dest: Path, timeout_seconds: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response, part.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
        if part.stat().st_size < 20_000:
            raise RuntimeError("provider result is too small to be a usable image")
        os.replace(part, dest)
    except Exception:
        part.unlink(missing_ok=True)
        raise


def validate_output_contract(path: Path) -> dict:
    """Enforce the same non-creative 9:16, 2K-class contract as composites."""
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            width, height = image.size
    except Exception as exc:
        raise RuntimeError(f"downloaded output is not a valid image: {exc}") from exc
    if width <= 0 or height <= 0:
        raise RuntimeError("downloaded output has invalid dimensions")
    if abs((width / height) - (9 / 16)) > 0.01:
        raise RuntimeError(f"output contract failed: expected 9:16, got {width}x{height}")
    if max(width, height) < 1900:
        raise RuntimeError(f"output contract failed: expected 2K-class image, got {width}x{height}")
    return {"width": width, "height": height, "aspect_ratio": "9:16", "resolution": "2K"}


def inspect_candidate(bundle: Path, job: str) -> tuple[bool, str, dict | None]:
    """Validate that the QA verdict is bound to the current composite bytes."""
    if job == "EC13":
        tranche = bundle / "outputs/EC13/composite-tranche-2026-09-23"
        if (tranche / "attempt-01.png").is_file():
            return inspect_ec13_approved_tranche(bundle, tranche)
    folder = bundle / "outputs" / job / "composite-test"
    qa_path = folder / "fast-qa.json"
    composite_path = folder / "composite-test.json"
    if not qa_path.is_file():
        return False, "missing_fast_qa", None
    if not composite_path.is_file():
        return False, "missing_composite_ledger", None
    try:
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        composite = json.loads(composite_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"invalid_ledger:{type(exc).__name__}", None
    if not (
        qa.get("identity_match") == "pass"
        and qa.get("breast_size_match") == "smaller"
        and qa.get("decision") == "grok_once"
        and qa.get("needs_breast_enhancement") is True
    ):
        return False, str(qa.get("decision") or "not_grok_once"), None
    from scripts import c5_composite_fast_qa as fast_qa
    try:
        source_frame = fast_qa.source_frame(bundle, job, composite)
        visual_error = fast_qa.visual_contract_error(qa, source_frame)
    except (FileNotFoundError, SystemExit) as exc:
        visual_error = f"source frame comparison unavailable: {exc}"
    if visual_error:
        return False, f"visual_qa_incomplete:{visual_error}", None
    if composite.get("status") != "generated":
        return False, f"composite_{composite.get('status', 'not_generated')}", None
    try:
        source = resolve_output(bundle, str(composite["output_path"]))
        source_hash = sha256(source)
    except (KeyError, OSError) as exc:
        return False, f"composite_artifact_unavailable:{type(exc).__name__}", None
    ledger_hash = str(composite.get("output_sha256") or "").upper()
    qa_hash = str(qa.get("output_sha256") or "").upper()
    if not ledger_hash or source_hash != ledger_hash:
        return False, "composite_output_hash_mismatch", None
    if qa_hash != source_hash:
        return False, "stale_fast_qa_hash", None
    try:
        qa_source = resolve_output(bundle, str(qa["output_path"]))
    except (KeyError, OSError):
        return False, "fast_qa_artifact_unavailable", None
    if qa_source != source or sha256(qa_source) != source_hash:
        return False, "fast_qa_not_bound_to_current_composite", None

    grok_ledger = folder / "grok-breast-fix.json"
    reconciliation: dict | None = None
    prior: dict | None = None
    if grok_ledger.exists():
        try:
            prior = json.loads(grok_ledger.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return False, f"invalid_grok_ledger:{type(exc).__name__}", None
        if not prior.get("redispatch_authorized"):
            return False, f"grok_attempt_already_{prior.get('status', 'recorded')}", None
        if str(prior.get("input_sha256") or "").upper() != source_hash:
            return False, "reconciled_attempt_input_hash_changed", None
        reconciliation = dict(prior.get("reconciliation") or {})
        if not reconciliation.get("confirmed_no_usable_output"):
            return False, "invalid_grok_reconciliation", None
    return True, "eligible", {
        "job": job,
        "folder": folder,
        "source": source,
        "source_sha256": source_hash,
        "request_fingerprint": grok_request_fingerprint(job, source_hash),
        "composite": composite,
        "qa_path": qa_path,
        "qa_sha256": sha256(qa_path),
        "composite_ledger_path": composite_path,
        "composite_ledger_sha256": sha256(composite_path),
        "reconciliation": reconciliation,
        "prior_grok": prior,
    }


def inspect_ec13_approved_tranche(bundle: Path, folder: Path) -> tuple[bool, str, dict | None]:
    """Bridge the already-reviewed EC13 first tranche without inventing new QA."""
    source = folder / "attempt-01.png"
    qa_path = folder / "fast-qa.json"
    composite_path = folder / "attempt-01.json"
    approval_path = bundle / ".preflight/paid-grok-requests.json"
    if not all(path.is_file() for path in (source, qa_path, composite_path, approval_path)):
        return False, "ec13_tranche_evidence_missing", None
    try:
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        composite = json.loads(composite_path.read_text(encoding="utf-8"))
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        source_hash = sha256(source)
        fingerprint = grok_request_fingerprint("EC13", source_hash)
        if not (
            approval.get("status") == "operator_approved"
            and approval.get("schema_version") == "c5-paid-grok-request.v1"
            and str(approval.get("request_fingerprint") or "").upper() == fingerprint
            and str(approval.get("input_sha256") or "").upper() == source_hash
            and str(approval.get("qa_sha256") or "").upper() == sha256(qa_path)
            and str(qa.get("output_sha256") or "").upper() == source_hash
            and qa.get("identity_match") == "pass"
            and qa.get("visible_chest_match") == "fail_clearly_smaller_than_canonical_reference"
            and qa.get("verdict") == "grok_once_required_not_dispatched"
            and str(composite.get("request_fingerprint") or "").upper()
                == str(qa.get("request_fingerprint") or "").upper()
            and str(composite.get("task_id") or "") == "7f8f6d55b0d8711a203003b3527a0341"
        ):
            return False, "ec13_tranche_approval_or_qa_mismatch", None
        prior_grok = None
        reconciliation = None
        grok_ledger = folder / "grok-breast-fix.json"
        if grok_ledger.exists():
            prior_grok = json.loads(grok_ledger.read_text(encoding="utf-8"))
            reconciliation = prior_grok.get("reconciliation") or {}
            if not (prior_grok.get("redispatch_authorized")
                    and reconciliation.get("confirmed_no_usable_output")
                    and str(prior_grok.get("input_sha256") or "").upper() == source_hash):
                return False, "grok_attempt_already_recorded", None
        return True, "eligible", {
            "job": "EC13", "folder": folder, "source": source,
            "source_sha256": source_hash, "request_fingerprint": fingerprint,
            "composite": composite, "qa_path": qa_path, "qa_sha256": sha256(qa_path),
            "composite_ledger_path": composite_path,
            "composite_ledger_sha256": sha256(composite_path),
            "reconciliation": reconciliation, "prior_grok": prior_grok,
            "preuploaded_source_url": str(approval.get("preuploaded_image_url") or ""),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return False, "ec13_tranche_evidence_invalid", None


def reconcile_attempt(bundle: Path, job: str, reason: str, dry_run: bool) -> dict:
    folder = (bundle / "outputs/EC13/composite-tranche-2026-09-23"
              if job == "EC13" and (bundle / "outputs/EC13/composite-tranche-2026-09-23/grok-breast-fix.json").is_file()
              else bundle / "outputs" / job / "composite-test")
    ledger_path = folder / "grok-breast-fix.json"
    if not ledger_path.is_file():
        raise RuntimeError(f"{job}: no Grok attempt ledger to reconcile")
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if ledger.get("status") == "generated" or ledger.get("output_path") or ledger.get("output_urls"):
        raise RuntimeError(f"{job}: a generated or output-bearing attempt cannot be reconciled for redispatch")
    if ledger.get("redispatch_authorized"):
        raise RuntimeError(f"{job}: redispatch is already authorized")
    action = {
        "job": job,
        "previous_status": ledger.get("status", "recorded"),
        "input_sha256": ledger.get("input_sha256"),
        "reason": reason,
        "confirmed_no_usable_output": True,
    }
    if dry_run:
        return {**action, "dry_run": True}
    ledger["redispatch_authorized"] = True
    ledger["reconciliation"] = {
        "reason": reason,
        "confirmed_no_usable_output": True,
        "reconciled_at": now_iso(),
    }
    atomic_json(ledger_path, ledger)
    return {**action, "reconciled": True}


def claim_attempt(item: dict) -> dict:
    """Write the one-attempt claim before the first potentially paid operation."""
    # Close the gap between queue planning and dispatch. If QA, the composite
    # ledger, or the composite bytes changed after planning, do not spend.
    if sha256(item["source"]) != item["source_sha256"]:
        raise RuntimeError("composite bytes changed after eligibility check")
    if sha256(item["qa_path"]) != item["qa_sha256"]:
        raise RuntimeError("fast QA changed after eligibility check")
    if sha256(item["composite_ledger_path"]) != item["composite_ledger_sha256"]:
        raise RuntimeError("composite ledger changed after eligibility check")
    ledger_path = item["folder"] / "grok-breast-fix.json"
    previous: dict = {}
    if ledger_path.exists():
        previous = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not previous.get("redispatch_authorized"):
            raise RuntimeError("Grok attempt already recorded")
    ledger = {
        "schema_version": "1.1",
        "job": item["job"],
        "attempt_id": str(uuid.uuid4()),
        "attempt_number": int(previous.get("attempt_number") or 0) + 1,
        "provider": "wavespeed",
        "model": GROK_MODEL,
        "prompt": GROK_PROMPT,
        "request_fingerprint": item["request_fingerprint"],
        "input_path": str(item["source"]),
        "input_sha256": item["source_sha256"],
        "eligibility": {
            "fast_qa_path": str(item["qa_path"]),
            "fast_qa_file_sha256": item["qa_sha256"],
            "composite_ledger_path": str(item["composite_ledger_path"]),
            "composite_ledger_file_sha256": item["composite_ledger_sha256"],
        },
        "status": "submitting",
        "started_at": now_iso(),
        "redispatch_authorized": False,
    }
    if previous:
        ledger["reconciled_previous_attempt"] = {
            "attempt_id": previous.get("attempt_id"),
            "attempt_number": previous.get("attempt_number", 1),
            "status": previous.get("status"),
            "error": previous.get("error"),
            "started_at": previous.get("started_at"),
            "completed_at": previous.get("completed_at"),
            "reconciliation": previous.get("reconciliation"),
        }
    atomic_json(ledger_path, ledger)
    return ledger


def run_one(item: dict, provider_timeout: int, download_timeout: int) -> dict:
    ledger_path = item["folder"] / "grok-breast-fix.json"
    from scripts import c5_first_frame_commander as Commander
    bundle = item["bundle"]
    snap = Commander.Snapshot(
        job=item["job"],
        folder=item["folder"],
        manifest_job=item["manifest_job"],
        composite=item["composite"],
        grok=item.get("prior_grok"),
        attempts=Commander.load_attempts(bundle, item["job"]),
    )
    reservation = Commander.reserve_attempt(
        bundle, snap, "grok", item["request_fingerprint"], "primary-codex-commander"
    )
    if not reservation.get("reserved"):
        prior_status = str((reservation.get("attempt") or {}).get("status") or "").lower()
        if item.get("reconciliation") and prior_status == "failed":
            Commander.reopen_failed_attempt(
                bundle,
                item["job"],
                "grok",
                item["request_fingerprint"],
                "primary-codex-commander",
                str(item["reconciliation"].get("reason") or "confirmed provider no-output"),
            )
        else:
            raise RuntimeError("exact Grok request is already reserved or consumed")
    ledger = claim_attempt(item)
    started = time.monotonic()
    dest: Path | None = None
    try:
        from core import gen_cli as G
        uploaded = str(item.get("preuploaded_source_url") or "")
        if uploaded:
            if not uploaded.startswith("https://"):
                raise RuntimeError("preuploaded WaveSpeed source URL is not HTTPS")
            digest = hashlib.sha256()
            with urllib.request.urlopen(uploaded, timeout=90) as response:
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest().upper() != item["source_sha256"]:
                raise RuntimeError("preuploaded WaveSpeed source bytes differ from approved input")
        else:
            uploaded = G.ws_upload(str(item["source"]))
        if not uploaded or uploaded.startswith("DRYRUN:"):
            raise RuntimeError("WaveSpeed upload did not return a usable URL")
        payload = {
            "prompt": GROK_PROMPT,
            "images": [uploaded],
            "aspect_ratio": "9:16",
            "resolution": "2k",
            "num_images": 1,
            "output_format": "jpeg",
        }
        Commander.record_attempt(
            bundle,
            item["job"],
            "grok",
            item["request_fingerprint"],
            "submitted",
            "primary-codex-commander",
            None,
        )
        result = G.ws_run(GROK_MODEL, payload, timeout=provider_timeout)
        outputs = result.get("outputs") or []
        if not outputs:
            raise RuntimeError("Grok returned no output")
        dest = item["folder"] / "grok-breast-fix-01.jpg"
        download(outputs[0], dest, download_timeout)
        output_contract = validate_output_contract(dest)
        ledger.update({
            "status": "generated",
            "output_path": str(dest),
            "output_sha256": sha256(dest),
            "output_urls": list(outputs),
            "output_contract": output_contract,
            "provider_seconds": round(time.monotonic() - started, 2),
            "completed_at": now_iso(),
        })
        atomic_json(ledger_path, ledger)
        Commander.record_attempt(
            bundle,
            item["job"],
            "grok",
            item["request_fingerprint"],
            "generated",
            "primary-codex-commander",
            None,
        )
        atomic_json(item["folder"] / "grok-fast-qa.json", {
            "schema_version": "1.0",
            "job": item["job"],
            "output_path": str(dest),
            "output_sha256": ledger["output_sha256"],
            "source_composite_sha256": item["source_sha256"],
            "grok_attempt_id": ledger["attempt_id"],
            "request_fingerprint": item["request_fingerprint"],
            "output_contract": output_contract,
            "identity_match": "pending",
            "breast_size_match": "pending",
            "decision_rule": "recheck only identity and visible breast/chest-size match; no second correction",
            "created_at": now_iso(),
        })
        return {
            "ok": True,
            "job": item["job"],
            "attempt_id": ledger["attempt_id"],
            "output_path": str(dest),
            "provider_url": outputs[0],
            "provider_seconds": ledger["provider_seconds"],
            "next": "fast identity and breast-size recheck",
        }
    except Exception as exc:
        if dest is not None:
            dest.unlink(missing_ok=True)
        ledger.update({
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "provider_seconds": round(time.monotonic() - started, 2),
            "completed_at": now_iso(),
            "redispatch_authorized": False,
        })
        atomic_json(ledger_path, ledger)
        try:
            Commander.record_attempt(
                bundle,
                item["job"],
                "grok",
                item["request_fingerprint"],
                "failed",
                "primary-codex-commander",
                None,
            )
        except SystemExit:
            pass
        return {
            "ok": False,
            "job": item["job"],
            "attempt_id": ledger["attempt_id"],
            "error": ledger["error"],
            "retry_blocked": True,
            "next": "explicit reconciliation required before any redispatch",
        }


def build_plan(bundle: Path, jobs: list[str], workers: int) -> tuple[dict, list[dict]]:
    manifest = json.loads((bundle / "runtime-manifest.json").read_text(encoding="utf-8"))
    manifest_jobs = {
        str(row.get("id")): row
        for row in manifest.get("jobs", [])
        if isinstance(row, dict) and row.get("id")
    }
    eligible: list[dict] = []
    skipped: list[dict] = []
    for job in jobs:
        ok, reason, item = inspect_candidate(bundle, job)
        if ok and item:
            item["bundle"] = bundle
            item["manifest_job"] = manifest_jobs.get(job, {"id": job})
            eligible.append(item)
        else:
            skipped.append({"job": job, "reason": reason})
    plan = {
        "event": "grok_queue_plan",
        "mode": "rolling_concurrent_grok",
        "provider": "wavespeed",
        "model": GROK_MODEL,
        "provider_concurrency": workers,
        "eligible_jobs": [item["job"] for item in eligible],
        "eligible_input_sha256": {item["job"]: item["source_sha256"] for item in eligible},
        "eligible_request_fingerprints": {
            item["job"]: item["request_fingerprint"] for item in eligible
        },
        "skipped": skipped,
        "maximum_provider_calls": len(eligible),
    }
    return plan, eligible


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--job", action="append", dest="jobs",
                        help="Limit to this EC id; repeat for multiple jobs.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--provider-timeout-seconds", type=int, default=900)
    parser.add_argument("--download-timeout-seconds", type=int, default=180)
    parser.add_argument("--reconcile-job", action="append", default=[],
                        help="Authorize a separately confirmed no-output attempt for one future redispatch.")
    parser.add_argument("--reconcile-reason", default="")
    parser.add_argument("--confirm-no-usable-output", action="store_true")
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    outputs = bundle / "outputs"
    if not outputs.is_dir():
        raise SystemExit(f"missing outputs directory: {outputs}")
    workers = max(1, min(int(args.workers), 3))
    provider_timeout = max(60, int(args.provider_timeout_seconds))
    download_timeout = max(30, int(args.download_timeout_seconds))
    known = sorted(path.name for path in outputs.iterdir() if path.is_dir())

    if args.reconcile_job:
        if args.jobs:
            raise SystemExit("--reconcile-job cannot be combined with --job dispatch selection")
        unknown_reconcile = sorted(set(args.reconcile_job) - set(known))
        if unknown_reconcile:
            raise SystemExit(f"unknown reconciliation job(s): {', '.join(unknown_reconcile)}")
        if not args.reconcile_reason.strip() or not args.confirm_no_usable_output:
            raise SystemExit(
                "reconciliation requires --reconcile-reason and --confirm-no-usable-output"
            )
        try:
            actions = [
                reconcile_attempt(bundle, job, args.reconcile_reason.strip(), args.dry_run)
                for job in dict.fromkeys(args.reconcile_job)
            ]
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            raise SystemExit(str(exc)) from exc
        print(json.dumps({"event": "grok_reconciliation", "actions": actions}, indent=2, ensure_ascii=False))
        return 0

    jobs = list(dict.fromkeys(args.jobs or known))
    unknown = sorted(set(jobs) - set(known))
    if unknown:
        raise SystemExit(f"unknown job(s): {', '.join(unknown)}")

    if args.dry_run:
        plan, _ = build_plan(bundle, jobs, workers)
        plan["dry_run"] = True
        print(json.dumps(plan, indent=2, ensure_ascii=False))
        return 0

    lock_path = bundle / ".grok-queue.lock"
    descriptor: int | None = None
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(descriptor, str(os.getpid()).encode("ascii"))
        os.close(descriptor)
        descriptor = None
    except FileExistsError:
        raise SystemExit(f"another Grok queue owns {lock_path}")
    try:
        # Re-evaluate under the queue lock so a stale pre-lock plan cannot dispatch.
        plan, eligible = build_plan(bundle, jobs, workers)
        print(json.dumps(plan, ensure_ascii=False), flush=True)
        if not eligible:
            print(json.dumps({"event": "grok_queue_complete", "results": []}, ensure_ascii=False), flush=True)
            return 0

        results: list[dict] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(run_one, item, provider_timeout, download_timeout): item["job"]
                for item in eligible
            }
            for future in concurrent.futures.as_completed(futures):
                job = futures[future]
                try:
                    row = future.result()
                except Exception as exc:  # Defensive: run_one normally converts failures to rows.
                    row = {
                        "ok": False,
                        "job": job,
                        "error": f"queue_worker_failure: {type(exc).__name__}: {exc}"[:500],
                        "retry_blocked": True,
                    }
                results.append(row)
                print(json.dumps({"event": "grok_job_complete", **row}, ensure_ascii=False), flush=True)
        results.sort(key=lambda row: str(row.get("job", "")))
        print(json.dumps({"event": "grok_queue_complete", "results": results}, ensure_ascii=False), flush=True)
        return 0 if all(row.get("ok") is True for row in results) else 2
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
