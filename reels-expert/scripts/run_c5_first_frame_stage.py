#!/usr/bin/env python3
"""Run one approved C5 first-frame stage on the authenticated Reels host."""
from __future__ import annotations

import argparse
import atexit
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
def download(url: str, dest: Path) -> None:
    response = requests.get(url, timeout=180, stream=True)
    response.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_suffix(dest.suffix + ".part")
    with temp.open("wb") as fh:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                fh.write(chunk)
    if temp.stat().st_size < 1024:
        temp.unlink(missing_ok=True)
        raise RuntimeError("provider download is too small to be a usable image")
    try:
        from PIL import Image
        with Image.open(temp) as image:
            image.verify()
    except Exception as exc:
        temp.unlink(missing_ok=True)
        raise RuntimeError(f"provider output is not a valid image: {exc}") from exc
    os.replace(temp, dest)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def atomic_json(path: Path, payload: dict) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def canonical_sha256(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().upper()


def acquire_runner_lock(bundle: Path) -> Path:
    """Keep one ledger-writing runner per bundle while its worker pool fans out safely."""
    path = bundle / "runner.lock"
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.close(fd)
            atexit.register(lambda: path.unlink(missing_ok=True))
            return path
        except FileExistsError:
            try:
                pid = int(path.read_text(encoding="ascii").strip())
                os.kill(pid, 0)
            except (OSError, ValueError):
                path.unlink(missing_ok=True)
                continue
            raise SystemExit(f"another batch runner is active with pid {pid}: {path}")
    raise SystemExit(f"could not acquire batch runner lock: {path}")


def failure_class(error: Exception) -> tuple[str, int | None]:
    message = str(error).lower()
    if "temporarily overloaded" in message or "upstream service" in message:
        return "provider_overload", 300
    if "content review failed" in message or "safety review" in message or "flagged as sensitive" in message:
        return "content_review", None
    if "credits insufficient" in message or "balance" in message and "enough" in message:
        return "insufficient_credits", None
    return "provider_error", 300


def terminal_kie_failure(error: Exception, classification: str, task_id: str | None) -> bool:
    """Return True only when it is safe to abandon Kie and submit the fallback.

    Once a task id exists, transport and polling errors are resumable; only a provider-reported
    terminal task failure may be rerouted. Before a task id exists, known 4xx/content/credit
    failures are terminal, while network/5xx/no-id responses remain submission-uncertain.
    """
    message = str(error).lower()
    if task_id:
        return "kie task failed:" in message or "provider returned no output" in message
    if classification in ("content_review", "insufficient_credits"):
        return True
    return bool(re.search(r"kie api http 4\d\d", message))


def verify_bundle(bundle: Path, data: dict) -> None:
    expected = str(data.get("approval", {}).get("approved_manifest_sha256", ""))
    if not re.fullmatch(r"[A-F0-9]{64}", expected):
        raise SystemExit("missing or invalid approval digest")
    approved = bundle / "approved-manifest.json"
    if not approved.is_file() or sha256(approved) != expected:
        raise SystemExit("approved manifest is missing or does not match the approval digest")
    integrity_path = bundle / "bundle-integrity.json"
    if not integrity_path.is_file():
        raise SystemExit("bundle integrity record is missing; re-run prepare_c5_first_frame_bundle.py")
    integrity = json.loads(integrity_path.read_text(encoding="utf-8"))
    for rel, digest in integrity.get("files", {}).items():
        path = bundle / rel
        if not path.is_file() or sha256(path) != digest:
            raise SystemExit(f"bundle integrity check failed: {rel}")
    approved_data = json.loads(approved.read_text(encoding="utf-8"))
    plan_payload = {
        "runtime": {key: value for key, value in data.items() if key != "approval"},
        "input_sha256": {
            path.relative_to(bundle).as_posix(): sha256(path)
            for path in sorted((bundle / "inputs").iterdir()) if path.is_file()
        },
    }
    actual_plan_sha = canonical_sha256(plan_payload)
    approved_plan_sha = str(approved_data.get("approved_runtime_plan_sha256", "")).upper()
    runtime_plan_sha = str(data.get("approval", {}).get("approved_runtime_plan_sha256", "")).upper()
    if actual_plan_sha != approved_plan_sha or actual_plan_sha != runtime_plan_sha:
        raise SystemExit("runtime plan or staged inputs differ from the operator-approved plan")
    if approved_data.get("batch_id") != data.get("batch_id"):
        raise SystemExit("runtime batch_id differs from the approved manifest")
    if [job.get("id") for job in approved_data.get("jobs", [])] != [job.get("id") for job in data.get("jobs", [])]:
        raise SystemExit("runtime job order differs from the approved manifest")
    pipeline = data.get("image_pipeline", {})
    if pipeline.get("model") != "gpt-image-2-5-sunburst-image-to-image":
        raise SystemExit("unexpected image model")
    if pipeline.get("resolution") != "2K" or pipeline.get("aspect_ratio") != "9:16":
        raise SystemExit("runtime image settings must be exactly 2K and 9:16")
    fallback = pipeline.get("wavespeed_fallback", {})
    if fallback.get("provider") != "wavespeed" or not str(fallback.get("model", "")).strip():
        raise SystemExit("runtime WaveSpeed fallback is missing")
    required_prompts = {"faceswap", "outfit", "outfit_crop_aware", "background", "background_camera_locked", "body", "grok_body"}
    prompts = data.get("prompts") or {}
    if set(prompts) != required_prompts or any(not str(prompts[key]).strip() for key in required_prompts):
        raise SystemExit("runtime prompt snapshot is incomplete")


def accepted_stage(out_dir: Path, stage: str, expected_prompt_sha256: str) -> Path | None:
    qa_path = out_dir / "qa" / f"{stage}.json"
    if not qa_path.is_file():
        return None
    qa = json.loads(qa_path.read_text(encoding="utf-8"))
    if qa.get("stage") != stage:
        return None
    if str(qa.get("prompt_sha256", "")).upper() != expected_prompt_sha256.upper():
        return None
    if qa.get("verdict") != "accept" or qa.get("hard_failures"):
        return None
    scores = qa.get("scores") or {}
    required = {"identity_match", "instruction_match", "source_preservation", "anatomy_realism", "technical_quality"}
    if set(scores) != required or any(float(scores[name]) < 8 for name in required):
        return None
    output = Path(str(qa.get("output_path", "")))
    if not output.is_absolute():
        output = out_dir / output
    if not output.is_file() or output.stat().st_size <= 0:
        return None
    expected_hash = str(qa.get("output_sha256", "")).upper()
    if not re.fullmatch(r"[A-F0-9]{64}", expected_hash) or sha256(output) != expected_hash:
        return None
    return output


def resolve_record_path(raw: object, out_dir: Path) -> Path:
    """Resolve ledger paths after a bundle moves between the Linux VPS and Windows."""
    path = Path(str(raw or ""))
    parts = path.parts
    for index in range(len(parts) - 1):
        if parts[index] == "outputs" and parts[index + 1] == out_dir.name:
            return out_dir.joinpath(*parts[index + 2:])
    if not path.is_absolute():
        return out_dir / path
    if path.is_file():
        return path
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--stage", choices=("faceswap", "outfit", "background", "body", "pipeline"), required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true", help="Print schedulable work without provider calls or state writes.")
    ap.add_argument("--idle-timeout", type=int, default=900,
                    help="Pipeline mode: stop after this many seconds with no schedulable work while waiting for QA.")
    ap.add_argument("--job", dest="job_ids", action="append",
                    help="Run only this EC id; repeat for more than one. Omit to run the full batch.")
    args = ap.parse_args()
    bundle = args.bundle.resolve()
    manifest_path = bundle / "runtime-manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    verify_bundle(bundle, data)
    if not args.dry_run:
        acquire_runner_lock(bundle)
        # The global runner lock proves no other process owns these per-stage claims. Any
        # remaining claim therefore came from a crashed runner and is safe to reclaim.
        for stale_claim in bundle.glob("outputs/*/claims/*.lock"):
            stale_claim.unlink(missing_ok=True)
    all_jobs = list(data["jobs"])
    jobs = list(all_jobs)
    requested_ids: set[str] | None = None
    dependency_only_ids: set[str] = set()
    if args.job_ids:
        requested = set(args.job_ids)
        requested_ids = requested
        known = {str(job.get("id")) for job in jobs}
        unknown = sorted(requested - known)
        if unknown:
            raise SystemExit(f"unknown --job id(s): {', '.join(unknown)}")
        jobs = [job for job in jobs if job.get("id") in requested]
    os.chdir(ROOT)
    from core import gen_cli as G

    prompts = data["prompts"]
    ledger_path = bundle / "runtime-status.json"
    if ledger_path.exists():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    else:
        ledger = {"batch_id": data["batch_id"], "requests_submitted": 0, "estimated_spend_usd": 0.0, "jobs": {}}
    lock = threading.Lock()

    def save_ledger() -> None:
        ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
        atomic_json(ledger_path, ledger)

    stage_order = ("faceswap", "outfit", "background", "body")
    face_groups: dict[tuple[str, str, str, str], list[dict]] = {}
    identity_hash = sha256(bundle / data["character"]["identity_images"][0])
    face_prompt_hash = hashlib.sha256(prompts["faceswap"].encode("utf-8")).hexdigest().upper()
    for candidate in all_jobs:
        key = (
            identity_hash,
            sha256(bundle / candidate["first_frame"]),
            face_prompt_hash,
            str(data["image_pipeline"]["model"]),
        )
        face_groups.setdefault(key, []).append(candidate)
    canonical_face_job = {
        member["id"]: group[0]["id"]
        for group in face_groups.values()
        for member in group
    }
    if requested_ids:
        scheduler_ids = requested_ids | {canonical_face_job[jid] for jid in requested_ids}
        dependency_only_ids = scheduler_ids - requested_ids
        jobs = [job for job in all_jobs if job["id"] in scheduler_ids]
    face_group_by_job = {
        member["id"]: group
        for group in face_groups.values()
        for member in group
    }
    prompt_hashes = {
        key: hashlib.sha256(value.encode("utf-8")).hexdigest().upper()
        for key, value in prompts.items()
    }

    def attempt_prompt_key(stage: str, attempt: dict | None = None) -> str:
        attempt = attempt or {}
        explicit = str(attempt.get("prompt_key") or "")
        if explicit in prompts:
            return explicit
        if stage == "body" and attempt.get("provider") == "grok":
            return "grok_body"
        # Outfit attempts created before the crop-aware correction used the original prompt.
        return stage

    def accepted_for(job: dict, stage: str) -> Path | None:
        """Return an acceptance only when it is bound to the current prompt and latest output."""
        jid = job["id"]
        out_dir = bundle / "outputs" / jid
        state = ledger.get("jobs", {}).get(jid, {}).get(stage, {})
        attempts = state.get("attempts", [])
        prompt_key = attempt_prompt_key(stage, attempts[-1] if attempts else None)
        accepted = accepted_stage(out_dir, stage, prompt_hashes[prompt_key])
        if not accepted:
            return None

        reuse = state.get("accepted_reuse") or {}
        reuse_path = resolve_record_path(reuse.get("path"), out_dir)
        if reuse and reuse_path.resolve() == accepted.resolve() and str(reuse.get("sha256", "")).upper() == sha256(accepted):
            return accepted

        if attempts:
            latest = attempts[-1]
            latest_path = resolve_record_path(latest.get("path"), out_dir)
            if latest.get("status") == "generated" and latest_path.resolve() == accepted.resolve():
                return accepted

        # A copied duplicate may predate accepted_reuse ledger metadata. Bind it to the named source
        # and verify that source against its own latest generated attempt before accepting the alias.
        if stage == "faceswap" and accepted.parent.name == "reused":
            match = re.fullmatch(r"faceswap-from-([A-Za-z0-9_-]+)\.[A-Za-z0-9]+", accepted.name)
            if match:
                source_id = match.group(1)
                group_ids = {member["id"] for member in face_group_by_job.get(jid, [])}
                source_job = next((member for member in all_jobs if member["id"] == source_id), None)
                if source_job and source_id in group_ids:
                    source_out = bundle / "outputs" / source_id
                    source_state = ledger.get("jobs", {}).get(source_id, {}).get("faceswap", {})
                    source_attempts = source_state.get("attempts", [])
                    source_accepted = accepted_stage(source_out, "faceswap", prompt_hashes["faceswap"])
                    if source_attempts and source_accepted:
                        source_latest = source_attempts[-1]
                        source_path = resolve_record_path(source_latest.get("path"), source_out)
                        if (source_latest.get("status") == "generated"
                                and source_path.resolve() == source_accepted.resolve()
                                and sha256(source_accepted) == sha256(accepted)):
                            return accepted
        return None

    def alias_accepted_faceswaps() -> int:
        """Promote one accepted artifact to byte-identical duplicate requests without new spend."""
        aliases = 0
        for group in face_groups.values():
            accepted_source: tuple[dict, Path] | None = None
            for member in group:
                source_out = bundle / "outputs" / member["id"]
                accepted = accepted_for(member, "faceswap")
                if accepted:
                    accepted_source = (member, accepted)
                    break
            if not accepted_source:
                continue
            source_job, source_path = accepted_source
            source_qa_path = bundle / "outputs" / source_job["id"] / "qa" / "faceswap.json"
            source_qa = json.loads(source_qa_path.read_text(encoding="utf-8"))
            for target in group:
                if target["id"] == source_job["id"]:
                    continue
                target_out = bundle / "outputs" / target["id"]
                if accepted_for(target, "faceswap"):
                    continue
                suffix = source_path.suffix.lower() or ".png"
                rel = Path("reused") / f"faceswap-from-{source_job['id']}{suffix}"
                dest = target_out / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_path, dest)
                qa = dict(source_qa)
                qa.update({
                    "output_path": rel.as_posix(),
                    "output_sha256": sha256(dest),
                    "attempt_id": f"{target['id']}:faceswap:{rel.as_posix()}",
                    "notes": (
                        f"Reused operator/QA-accepted {source_job['id']} face swap because the complete "
                        "identity, source-frame, prompt, model, and settings fingerprint is identical."
                    ),
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                })
                qa_path = target_out / "qa" / "faceswap.json"
                qa_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_json(qa_path, qa)
                with lock:
                    state = ledger["jobs"].setdefault(target["id"], {}).setdefault("faceswap", {"attempts": []})
                    state["accepted_reuse"] = {
                        "source_job": source_job["id"],
                        "path": str(dest),
                        "sha256": qa["output_sha256"],
                    }
                    save_ledger()
                aliases += 1
        return aliases

    def next_ready_stage(job: dict) -> str | None:
        out_dir = bundle / "outputs" / job["id"]
        allowed_stages = ("faceswap",) if job["id"] in dependency_only_ids else stage_order
        for stage in allowed_stages:
            if accepted_for(job, stage):
                continue
            if stage == "faceswap" and canonical_face_job[job["id"]] != job["id"]:
                return None
            prior = {"outfit": "faceswap", "background": "outfit", "body": "background"}.get(stage)
            if prior and not accepted_for(job, prior):
                return None
            attempts = ledger.get("jobs", {}).get(job["id"], {}).get(stage, {}).get("attempts", [])
            creative_attempts = [item for item in attempts if item.get("status") in ("generated", "rejected")]
            if len(creative_attempts) >= 8:
                return None
            if not attempts:
                return stage
            latest = attempts[-1]
            status = latest.get("status")
            if status == "generated":
                qa_path = out_dir / "qa" / f"{stage}.json"
                if not qa_path.is_file():
                    return None
                qa = json.loads(qa_path.read_text(encoding="utf-8"))
                qa_output = resolve_record_path(qa.get("output_path"), out_dir)
                latest_output = resolve_record_path(latest.get("path"), out_dir)
                if qa.get("verdict") == "regenerate" and qa_output.resolve() == latest_output.resolve():
                    return stage
                return None
            if status == "submitted" and latest.get("task_id"):
                if float(latest.get("next_retry_at_unix", 0) or 0) > time.time():
                    return None
                return stage
            if status == "result_ready" and latest.get("output_urls"):
                return stage
            if status == "submitting":
                return None
            if status == "failed" and latest.get("provider") in ("wavespeed", "grok"):
                return None
            return stage
        return None

    def run(job: dict, stage: str) -> dict:
        jid = job["id"]
        ordinal = {"faceswap": 1, "outfit": 2, "background": 3, "body": 4}[stage]
        prior = {"outfit": "faceswap", "background": "outfit", "body": "background"}.get(stage)
        suffix = stage
        out_dir = bundle / "outputs" / jid
        accepted = accepted_for(job, stage)
        if accepted:
            return {"id": jid, "status": "already_accepted", "path": str(accepted)}
        if prior:
            if stage == "outfit" and job.get("outfit_base_job"):
                base_job = next((candidate for candidate in all_jobs if candidate["id"] == job["outfit_base_job"]), None)
                if not base_job:
                    return {"id": jid, "status": "blocked", "error": "unknown outfit_base_job"}
                base = accepted_for(base_job, "outfit")
            else:
                base = accepted_for(job, prior)
            if not base:
                return {"id": jid, "status": "blocked", "error": f"missing passing QA acceptance for outfit base or prior stage: {prior}"}
        if args.dry_run:
            job_state = ledger.get("jobs", {}).get(jid, {}).get(stage, {})
            attempts = json.loads(json.dumps(job_state.get("attempts", [])))
        else:
            with lock:
                job_state = ledger["jobs"].setdefault(jid, {}).setdefault(stage, {"attempts": []})
                attempts = job_state.setdefault("attempts", [])
        legacy = out_dir / f"{ordinal:02d}-{suffix}.png"
        if legacy.is_file() and legacy.stat().st_size > 0 and not attempts:
            legacy_record = {
                "attempt": 1,
                "provider": "kie",
                "status": "generated",
                "path": str(legacy),
                "imported_from_legacy_runner": True,
            }
            if args.dry_run:
                return {"id": jid, "stage": stage, "status": "existing_output_pending_qa", "path": str(legacy)}
            with lock:
                attempts.append(legacy_record)
                save_ledger()
            accepted = accepted_for(job, stage)
            if accepted:
                return {"id": jid, "status": "already_accepted", "path": str(accepted)}
        qa_path = out_dir / "qa" / f"{stage}.json"
        if attempts and attempts[-1].get("status") == "generated" and qa_path.is_file():
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            qa_output = resolve_record_path(qa.get("output_path"), out_dir)
            latest_output = resolve_record_path(attempts[-1].get("path"), out_dir)
            qa_hash = str(qa.get("output_sha256", "")).upper()
            qa_prompt_key = attempt_prompt_key(stage, attempts[-1])
            qa_matches_latest = (
                qa.get("stage") == stage
                and qa.get("prompt_sha256", "").upper() == prompt_hashes[qa_prompt_key]
                and qa_output.resolve() == latest_output.resolve()
                and re.fullmatch(r"[A-F0-9]{64}", qa_hash) is not None
                and latest_output.is_file()
                and sha256(latest_output) == qa_hash
            )
            if qa.get("verdict") == "regenerate" and qa_matches_latest:
                attempts[-1]["status"] = "rejected"
                attempts[-1]["qa"] = qa
                if not args.dry_run:
                    with lock:
                        save_ledger()
        if attempts and attempts[-1].get("status") == "generated":
            return {"id": jid, "status": "pending_qa", "path": attempts[-1].get("path")}
        if attempts and attempts[-1].get("status") == "submitting":
            return {
                "id": jid,
                "status": "uncertain_submission",
                "error": "provider submission may have occurred before task_id was persisted; reconcile before retrying",
            }
        # A downstream provider task can finish after its source stage was rejected and replaced.
        # Never resume or consume that stale task against a newly accepted source artifact.
        if prior and attempts and attempts[-1].get("status") in ("submitted", "result_ready"):
            recorded_inputs = attempts[-1].get("input_paths") or []
            recorded_base = Path(str(recorded_inputs[0])) if recorded_inputs else None
            if recorded_base and not recorded_base.is_absolute():
                recorded_base = bundle / recorded_base
            if not recorded_base or recorded_base.resolve() != base.resolve():
                if not args.dry_run:
                    with lock:
                        attempts[-1]["status"] = "invalidated"
                        attempts[-1]["invalidated_reason"] = (
                            "accepted prior-stage source changed after this task was submitted"
                        )
                        attempts[-1]["invalidated_at"] = datetime.now(timezone.utc).isoformat()
                        save_ledger()
        resume_record = (
            attempts[-1]
            if attempts and attempts[-1].get("status") == "submitted" and attempts[-1].get("task_id")
            else None
        )
        result_record = (
            attempts[-1]
            if attempts and attempts[-1].get("status") == "result_ready" and attempts[-1].get("output_urls")
            else None
        )
        # Provider transport failures are not creative attempts. Kie reports zero credits for
        # overload/content-review failures, so they must not consume the operator's four-output
        # QA attempt allowance.
        creative_attempts = [item for item in attempts if item.get("status") in ("generated", "rejected")]
        # The operator explicitly removed the four-output retry ceiling for this
        # qualification run. Keep a finite safety bound so a malformed QA loop
        # still cannot spend forever, while allowing recovery from repeated
        # reference-person takeovers.
        max_attempts = 8
        if len(creative_attempts) >= max_attempts:
            return {"id": jid, "status": "needs_review", "error": f"maximum {max_attempts} attempts reached"}
        existing_record = result_record or resume_record
        request_number = int(existing_record.get("attempt")) if existing_record else len(attempts) + 1
        creative_attempt_number = len(creative_attempts) + 1
        last_attempt = attempts[-1] if attempts else {}
        if existing_record:
            provider = str(existing_record.get("provider"))
        elif stage == "body" and (
            creative_attempt_number > 2
            or (last_attempt.get("status") == "failed" and last_attempt.get("provider") == "kie")
        ):
            provider = "grok"
        elif last_attempt.get("status") == "failed" and last_attempt.get("provider") == "kie":
            provider = "wavespeed"
        elif last_attempt.get("status") == "rejected" and last_attempt.get("provider") in ("wavespeed", "grok"):
            fallback_rejections = sum(
                1 for item in creative_attempts
                if item.get("status") == "rejected" and item.get("provider") == last_attempt.get("provider")
            )
            # Repeatedly sending the same edit to the fallback has produced the
            # same reference-person takeover. Retry Kie after three such visual
            # failures; a terminal Kie failure still routes straight back to the
            # approved WaveSpeed lane on the following attempt.
            provider = "kie" if fallback_rejections >= 3 else str(last_attempt.get("provider"))
        else:
            provider = "kie"
        ext = ".jpg" if provider in ("grok", "wavespeed") else ".png"
        dest = out_dir / "attempts" / suffix / f"attempt-{request_number:02d}{ext}"
        if stage == "faceswap":
            images = [str(bundle / data["character"]["identity_images"][0]), str(bundle / job["first_frame"])]
        elif stage == "outfit":
            images = [str(base), str(bundle / job["outfit"])]
        elif stage == "background":
            images = [str(base), str(bundle / job["background"])]
        else:
            images = [str(base)]
        if args.dry_run:
            return {
                "id": jid,
                "stage": stage,
                "status": "planned",
                "provider": provider,
                "input_paths": images,
                "output_path": str(dest),
            }
        claim = out_dir / "claims" / f"{suffix}.lock"
        claim.parent.mkdir(parents=True, exist_ok=True)
        try:
            claim.touch(exist_ok=False)
        except FileExistsError:
            return {"id": jid, "status": "in_progress", "error": str(claim)}
        try:
            if existing_record:
                record = existing_record
            else:
                with lock:
                    next_cost = round(float(ledger["estimated_spend_usd"]) + float(data["spend"]["unit_estimate_usd"]), 2)
                    cap = data["spend"].get("hard_batch_cap_usd")
                    if cap is not None and next_cost > float(cap):
                        return {"id": jid, "status": "cap_blocked"}
                    prompt_key = (
                        "outfit_crop_aware" if stage == "outfit" else
                        "background_camera_locked" if stage == "background" else
                        "grok_body" if stage == "body" and provider == "grok" else stage
                    )
                    record = {
                        "attempt": request_number,
                        "creative_attempt": creative_attempt_number,
                        "provider": provider,
                        "status": "submitting",
                        "prompt_key": prompt_key,
                        "input_paths": images,
                        "started_at": datetime.now(timezone.utc).isoformat(),
                    }
                    attempts.append(record)
                    ledger["requests_submitted"] += 1
                    ledger["estimated_spend_usd"] = next_cost
                    save_ledger()
            request_prompt_key = attempt_prompt_key(stage, record)
            request_prompt = prompts[request_prompt_key]
            if result_record:
                result = {"outputs": list(record["output_urls"]), "task_id": record.get("task_id")}
            elif provider == "grok":
                payload = {
                    "prompt": request_prompt,
                    "image": G.ws_upload(str(base)),
                    "aspect_ratio": "9:16",
                    "resolution": "2k",
                    "num_images": 1,
                    "output_format": "jpeg",
                }
                result = G.ws_run(data["image_pipeline"]["grok_fallback"]["model"], payload)
            elif provider == "wavespeed":
                fallback = data["image_pipeline"]["wavespeed_fallback"]
                urls = [G.ws_upload(value) for value in images]
                payload = G.image_edit_payload(
                    fallback["model"], request_prompt, urls, purpose="reel",
                    resolution=fallback.get("resolution", "2k"),
                    aspect_ratio=fallback.get("aspect_ratio", "9:16"),
                    output_format=fallback.get("output_format", "jpeg"),
                )
                result = G.ws_run(fallback["model"], payload)
            else:
                from clients.kie_client import KieClient
                model = data["image_pipeline"]["model"]
                urls = [G.kie_asset_url(value) for value in images]
                payload = G.image_edit_payload(
                    model, request_prompt, urls, purpose="reel",
                    resolution="2K", aspect_ratio="9:16", background="opaque",
                )
                client = KieClient()
                if resume_record:
                    task_id = str(record["task_id"])
                else:
                    submitted = client.create_task(payload, model=model)
                    task_id = submitted["task_id"]
                    with lock:
                        record.update({"status": "submitted", "task_id": task_id,
                                       "submitted_at": datetime.now(timezone.utc).isoformat()})
                        save_ledger()
                completed = client.wait_task(task_id)
                result = {"outputs": completed.get("outputs") or [], "task_id": task_id}
            outputs = result.get("outputs") or []
            if not outputs:
                raise RuntimeError("provider returned no output")
            with lock:
                record.update({"status": "result_ready", "output_urls": list(outputs),
                               "task_id": result.get("task_id") or record.get("task_id"),
                               "result_ready_at": datetime.now(timezone.utc).isoformat()})
                save_ledger()
            download(outputs[0], dest)
            with lock:
                record.update({"status": "generated", "path": str(dest), "task_id": result.get("task_id"),
                               "completed_at": datetime.now(timezone.utc).isoformat()})
                save_ledger()
            return {"id": jid, "status": "generated_pending_qa", "path": str(dest), "task_id": result.get("task_id")}
        except Exception as exc:
            classification, retry_after = failure_class(exc)
            task_id = str(record.get("task_id", "")) if 'record' in locals() else ""
            is_terminal = provider != "kie" or terminal_kie_failure(exc, classification, task_id or None)
            with lock:
                if 'record' in locals():
                    if record.get("status") == "result_ready" and record.get("output_urls"):
                        record.update({"download_error": str(exc)[:500],
                                       "download_failures": int(record.get("download_failures", 0)) + 1,
                                       "last_checked_at": datetime.now(timezone.utc).isoformat()})
                    elif provider == "kie" and task_id and not is_terminal:
                        delay = int(retry_after or 30)
                        record.update({"status": "submitted", "last_poll_error": str(exc)[:500],
                                       "failure_class": classification,
                                       "retry_after_seconds": delay,
                                       "next_retry_at_unix": time.time() + delay,
                                       "last_checked_at": datetime.now(timezone.utc).isoformat()})
                    elif provider == "kie" and not task_id and not is_terminal:
                        record.update({"status": "submitting", "error": str(exc)[:500],
                                       "failure_class": "submission_uncertain",
                                       "counts_toward_creative_attempt_limit": False,
                                       "completed_at": datetime.now(timezone.utc).isoformat()})
                    else:
                        record.update({"status": "failed", "error": str(exc)[:500],
                                       "failure_class": classification,
                                       "terminal_provider_failure": True,
                                       "counts_toward_creative_attempt_limit": False,
                                       "retry_after_seconds": retry_after,
                                       "completed_at": datetime.now(timezone.utc).isoformat()})
                    save_ledger()
            if 'record' in locals() and record.get("status") == "result_ready" and record.get("output_urls"):
                download_status = "download_pending" if int(record.get("download_failures", 0)) < 3 else "download_attention"
                return {"id": jid, "status": download_status, "provider": provider,
                        "task_id": task_id or None, "error": str(exc)[:500]}
            if provider == "kie" and task_id and not is_terminal:
                return {"id": jid, "status": "resume_pending", "task_id": task_id,
                        "retry_after_seconds": retry_after, "error": str(exc)[:500]}
            if provider == "kie" and not task_id and not is_terminal:
                return {"id": jid, "status": "uncertain_submission", "error": str(exc)[:500]}
            return {"id": jid, "status": "failed", "provider": provider, "failure_class": classification,
                    "retry_after_seconds": retry_after, "error": str(exc)[:500]}
        finally:
            claim.unlink(missing_ok=True)

    worker_count = max(1, min(args.workers, 3))
    if args.stage == "pipeline" and args.dry_run:
        ready = []
        for job in jobs:
            stage = next_ready_stage(job)
            if stage:
                ready.append(run(job, stage))
        print(json.dumps({
            "dry_run": True,
            "mode": "rolling_per_ec",
            "provider_concurrency": worker_count,
            "first_wave": ready[:worker_count],
            "all_ready_now": ready,
            "provider_calls": 0,
        }, indent=2))
        return 0
    if args.stage != "pipeline":
        with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
            results = list(pool.map(lambda job: run(job, args.stage), jobs))
        if not args.dry_run:
            with lock:
                save_ledger()
        print(json.dumps({
            "stage": args.stage,
            "selected_jobs": [job["id"] for job in jobs],
            "generated_pending_qa": sum(x["status"] == "generated_pending_qa" for x in results),
            "already_accepted": sum(x["status"] == "already_accepted" for x in results),
            "attention": [x for x in results if x["status"] not in ("generated_pending_qa", "already_accepted")],
            "estimated_spend_usd": ledger["estimated_spend_usd"],
        }, indent=2))
        return 0 if all(x["status"] in ("generated_pending_qa", "already_accepted") for x in results) else 1

    inflight_jobs: set[str] = set()
    attention_nodes: set[tuple[str, str]] = set()
    event_results: list[dict] = []
    last_progress = time.monotonic()

    def job_complete(job: dict) -> bool:
        terminal_stage = "faceswap" if job["id"] in dependency_only_ids else "body"
        return accepted_for(job, terminal_stage) is not None

    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures: dict[concurrent.futures.Future, tuple[dict, str]] = {}
        while True:
            if alias_accepted_faceswaps():
                last_progress = time.monotonic()
            completed_jobs = [
                job["id"] for job in jobs
                if job_complete(job)
            ]
            if len(completed_jobs) == len(jobs):
                break

            ready: list[tuple[dict, str]] = []
            for job in jobs:
                if job["id"] in inflight_jobs:
                    continue
                stage = next_ready_stage(job)
                if stage and (job["id"], stage) not in attention_nodes:
                    ready.append((job, stage))
            while ready and len(futures) < worker_count:
                job, stage = ready.pop(0)
                future = pool.submit(run, job, stage)
                futures[future] = (job, stage)
                inflight_jobs.add(job["id"])

            if futures:
                done, _ = concurrent.futures.wait(
                    futures, timeout=5, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for future in done:
                    job, stage = futures.pop(future)
                    inflight_jobs.discard(job["id"])
                    try:
                        result = future.result()
                    except Exception as exc:
                        result = {"id": job["id"], "status": "runner_error", "error": str(exc)[:500]}
                    result["stage"] = stage
                    if (result.get("status") in {
                        "needs_review", "cap_blocked", "in_progress", "uncertain_submission",
                        "download_attention", "runner_error"
                    } or (result.get("status") == "failed" and result.get("provider") in ("wavespeed", "grok"))):
                        attention_nodes.add((job["id"], stage))
                    event_results.append(result)
                    print(json.dumps({"pipeline_event": result}, ensure_ascii=False), flush=True)
                    last_progress = time.monotonic()
                continue

            if time.monotonic() - last_progress >= max(30, args.idle_timeout):
                break
            time.sleep(5)

    with lock:
        save_ledger()
    completed_jobs = [
        job["id"] for job in jobs if job_complete(job)
    ]
    waiting = []
    for job in jobs:
        if job["id"] in completed_jobs:
            continue
        stage = next_ready_stage(job)
        waiting.append({"id": job["id"], "ready_stage": stage or "waiting_for_qa_or_attention"})
    print(json.dumps({
        "stage": "pipeline",
        "selected_jobs": [job["id"] for job in jobs],
        "completed_jobs": completed_jobs,
        "waiting": waiting,
        "events": len(event_results),
        "estimated_spend_usd": ledger["estimated_spend_usd"],
    }, indent=2))
    return 0 if len(completed_jobs) == len(jobs) else 2


if __name__ == "__main__":
    raise SystemExit(main())
