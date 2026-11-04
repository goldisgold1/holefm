#!/usr/bin/env python3
"""Per-EC WAN reference-edit plan, child task ledger, and local master assembly.

Planning is zero-spend. Paid submission requires a separate exact operator
approval record and is exposed through the reels_production MCP bridge. A
pre-submit claim makes ambiguous provider responses reconciliation-only.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from scripts.c5_wan_segment_plan import media_probe, sha256, validate_reference_request


SCHEMA = "c5-wan-reference-master-plan.v1"
ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "reports/c5-five-account-selection-2026-09-22/selection.json"
REQUIRED_QA = ("identity", "body_anatomy", "outfit", "background", "source_motion",
               "camera", "dialogue", "audio", "duration", "aspect_ratio")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def _write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".tmp")
    part.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(part, path)


def _hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()


def _asset(path: Path, role: str) -> dict[str, str]:
    target = path.resolve()
    if not target.is_file():
        raise ValueError(f"missing {role}: {target}")
    return {"role": role, "path": str(target), "sha256": sha256(target)}


def _verify_asset(row: dict[str, Any]) -> None:
    path = Path(str(row.get("path") or ""))
    if not path.is_file() or sha256(path) != str(row.get("sha256") or "").upper():
        raise ValueError(f"hash-bound asset changed: {row.get('role')}: {path}")


def _immutable(plan: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in plan.items() if key not in {"digest", "status", "blockers"}}


def build_plan(motion_manifest: Path, ec_id: str, *, face: Path, body: Path,
               appearance: Path | None, prompts: dict[str, str],
               max_usd: float, output: Path,
               appearance_qa: Path | None = None,
               estimated_usd_by_child: dict[str, float] | None = None,
               independent_segments: bool = False,
               independence_evidence: str = "") -> dict[str, Any]:
    """Make one immutable two-child or one-child draft from reviewed local bytes."""
    manifest = _read(motion_manifest)
    if manifest.get("schema_version") != "c5-wan-motion-references.v1":
        raise ValueError("wrong WAN motion manifest")
    job = next((row for row in manifest.get("jobs") or [] if row.get("ec_id") == ec_id), None)
    if not job:
        raise ValueError(f"EC absent from reviewed WAN motion inputs: {ec_id}")
    if ec_id not in {"EC09", "EC10", "EC13"}:
        raise ValueError("this adapter covers the three locked WAN ECs only")
    selected = _read(SELECTION)
    route = next((row.get("route") for account in selected.get("accounts") or []
                  for row in account.get("selections") or [] if row.get("ec_id") == ec_id), None)
    if route != "wan_3_0":
        raise ValueError(f"{ec_id} is no longer selected for WAN 3.0")
    refs = [_asset(face, "Image 1 face identity"), _asset(body, "Image 2 body proportions")]
    blockers: list[str] = []
    qa_asset = None
    if appearance:
        refs.append(_asset(appearance, "Image 3 accepted replacement appearance and room"))
        if appearance_qa and appearance_qa.is_file():
            qa = _read(appearance_qa)
            if (str(qa.get("output_sha256") or "").upper() == refs[-1]["sha256"] and
                    qa.get("decision") in {"accept", "accept_as_appearance_reference", "ACCEPT_OUTPUT"}):
                qa_asset = _asset(appearance_qa, "Image 3 visual QA record")
            else:
                blockers.append("appearance QA decision/hash does not accept Image 3")
        else:
            blockers.append("Image 3 lacks hash-bound visual QA acceptance")
    else:
        blockers.append("QA-accepted replacement appearance image missing")
    if max_usd <= 0:
        blockers.append("positive total video spend ceiling missing")
    if independent_segments and not independence_evidence.strip():
        blockers.append("independent WAN segments need a reviewed continuity explanation")
    segments = []
    estimated_total = 0.0
    for item in job["segments"]:
        clip = item["clip"]
        _verify_asset({"role": f"Video 1 {item['id']}", **clip})
        if clip.get("audio_streams") != 0:
            raise ValueError("source dialogue must be muted in motion reference")
        issues = validate_reference_request(
            video_durations=[clip["duration"]], output_seconds=item["output_seconds"],
            image_count=len(refs),
        )
        if issues:
            raise ValueError("; ".join(issues))
        prompt = str(prompts.get(item["id"]) or "").strip()
        if not prompt or "[" in prompt or not prompt.startswith("Generate single shot. Edit Video 1:"):
            blockers.append(f"segment {item['id']} needs final approved WAN prompt and dialogue")
        estimated = float((estimated_usd_by_child or {}).get(item["id"]) or 0)
        if estimated <= 0:
            blockers.append(f"segment {item['id']} needs a current provider cost estimate")
        estimated_total += estimated
        request = {
            "model": "wan/3-0-video", "method": "multimodal_reference",
            "reference_images": refs, "reference_video": {
                "role": "Video 1 source motion only", "path": clip["path"], "sha256": clip["sha256"],
                "duration_seconds": clip["duration"],
            },
            "prompt": prompt, "settings": {"resolution": "720P", "aspect_ratio": "9:16",
                                         "duration": item["output_seconds"], "audio": True,
                                         "nsfw_checker": False},
        }
        segments.append({"id": item["id"], "source_start_seconds": item["source_start_seconds"],
                         "source_end_seconds": item["source_end_seconds"],
                         "request": request, "request_fingerprint": _hash(request),
                         "estimated_usd": round(estimated, 4)})
    if max_usd > 0 and estimated_total > max_usd:
        blockers.append("sum of child estimates exceeds total approved spend ceiling")
    plan = {
        "schema_version": SCHEMA, "ec_id": ec_id, "motion_manifest": _asset(motion_manifest, "WAN motion manifest"),
        "route_selection": _asset(SELECTION, "operator-selected WAN route"),
        "appearance_qa": qa_asset,
        "source": job["source"], "segments": segments,
        "segment_dependency": {"mode": "independent" if independent_segments else "a_then_b",
                               "review_evidence": independence_evidence.strip()},
        "single_master": {"output_seconds": job["total_output_seconds"],
                          "variants": "three local edits from one QA-accepted master"},
        "spend_ceiling": {"max_usd": round(max_usd, 4), "maximum_provider_tasks": len(segments)},
        "estimated_total_usd": round(estimated_total, 4),
        "approval_required": True,
    }
    plan["digest"] = _hash(_immutable(plan))
    plan["blockers"] = blockers
    plan["status"] = "awaiting_exact_approval" if not blockers else "incomplete_zero_spend_draft"
    output = output.resolve()
    _write(output, plan)
    return plan


def load_plan(path: Path) -> dict[str, Any]:
    plan = _read(path)
    if plan.get("schema_version") != SCHEMA or plan.get("digest") != _hash(_immutable(plan)):
        raise ValueError("WAN plan schema/digest mismatch")
    dependency = plan.get("segment_dependency") or {"mode": "a_then_b"}
    if dependency.get("mode") not in {"a_then_b", "independent"} or (
            dependency.get("mode") == "independent" and not str(dependency.get("review_evidence") or "").strip()):
        raise ValueError("WAN segment dependency review is incomplete")
    for seg in plan.get("segments") or []:
        if seg.get("request_fingerprint") != _hash(seg.get("request")):
            raise ValueError("WAN child request fingerprint mismatch")
        req = seg["request"]
        for row in req["reference_images"]:
            _verify_asset(row)
        _verify_asset(req["reference_video"])
        issues = validate_reference_request(
            video_durations=[req["reference_video"]["duration_seconds"]],
            output_seconds=req["settings"]["duration"], image_count=len(req["reference_images"]),
        )
        if issues:
            raise ValueError("WAN reference cap violated: " + "; ".join(issues))
    _verify_asset(plan["motion_manifest"])
    _verify_asset(plan["route_selection"])
    _verify_asset({"role": "reviewed source Reel", **plan["source"]})
    if plan.get("appearance_qa"):
        _verify_asset(plan["appearance_qa"])
    if plan.get("blockers") or plan.get("status") != "awaiting_exact_approval":
        raise ValueError("WAN plan has unresolved creative or spend blockers")
    if float((plan.get("spend_ceiling") or {}).get("max_usd") or 0) <= 0:
        raise ValueError("WAN plan lacks a positive total spend ceiling")
    if (any(float(row.get("estimated_usd") or 0) <= 0 for row in plan["segments"]) or
            sum(float(row["estimated_usd"]) for row in plan["segments"]) >
            float(plan["spend_ceiling"]["max_usd"])):
        raise ValueError("WAN child estimates are missing or exceed spend ceiling")
    return plan


def _approval_path(path: Path) -> Path:
    return path.with_suffix(".approval.json")


def _ledger_path(path: Path) -> Path:
    return path.with_suffix(".ledger.json")


def approve(path: Path, digest: str, *, actor: str) -> dict[str, Any]:
    """Record an actual operator decision; caller must present the complete plan."""
    plan = load_plan(path)
    if digest.upper() != plan["digest"]:
        raise ValueError("approval digest differs from exact WAN plan")
    record = {"schema_version": "c5-wan-plan-approval.v1", "ec_id": plan["ec_id"],
              "digest": digest.upper(), "actor": actor, "approved_at": _now()}
    dest = _approval_path(path)
    if dest.exists():
        old = _read(dest)
        if old.get("digest") != digest.upper():
            raise ValueError("different WAN plan already approved")
        return old
    _write(dest, record)
    return record


def _approved(path: Path) -> dict[str, Any]:
    plan = load_plan(path)
    approval = _read(_approval_path(path))
    if approval.get("digest") != plan["digest"] or approval.get("ec_id") != plan["ec_id"]:
        raise ValueError("WAN plan lacks matching operator approval")
    return plan


def _ledger(path: Path, plan: dict[str, Any]) -> dict[str, Any]:
    dest = _ledger_path(path)
    if dest.exists():
        value = _read(dest)
        if value.get("plan_digest") != plan["digest"] or value.get("ec_id") != plan["ec_id"]:
            raise ValueError("WAN attempt ledger belongs to another plan")
        return value
    return {"schema_version": "c5-wan-child-ledger.v1", "ec_id": plan["ec_id"],
            "plan_digest": plan["digest"], "children": {}, "master": {"status": "pending"}}


def claim_child(path: Path, segment_id: str) -> dict[str, Any]:
    """Create a durable claim before upload/paid submission; never auto retry it."""
    path = path.resolve()
    plan = _approved(path)
    segments = {s["id"]: s for s in plan["segments"]}
    if segment_id not in segments:
        raise ValueError("unknown WAN segment")
    ledger = _ledger(path, plan)
    if segment_id == "B" and (ledger["children"].get("A") or {}).get("status") != "accepted":
        if (plan.get("segment_dependency") or {}).get("mode", "a_then_b") != "independent":
            raise ValueError("segment B requires QA-accepted segment A")
    if ledger["children"].get(segment_id):
        raise ValueError("existing WAN child claim/task must be reconciled; no repeat submission")
    claim = path.with_suffix(f".{segment_id}.claim.json")
    record = {"segment_id": segment_id, "request_fingerprint": segments[segment_id]["request_fingerprint"],
              "status": "reconcile_required", "claimed_at": _now(), "provider_task_id": None}
    claim.parent.mkdir(parents=True, exist_ok=True)
    try:
        with claim.open("x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
    except FileExistsError as exc:
        raise ValueError("existing WAN child claim must be reconciled") from exc
    ledger["children"][segment_id] = record
    _write(_ledger_path(path), ledger)
    return record


def record_task_id(path: Path, segment_id: str, task_id: str) -> dict[str, Any]:
    path = path.resolve()
    plan = _approved(path)
    ledger = _ledger(path, plan)
    child = ledger["children"].get(segment_id)
    if not child:
        raise ValueError("WAN child was never claimed")
    if child.get("provider_task_id") and child["provider_task_id"] != task_id:
        raise ValueError("WAN child already has a different task ID")
    if not task_id:
        raise ValueError("provider task ID required")
    child.update({"provider_task_id": task_id, "status": "submitted", "submitted_at": _now()})
    _write(_ledger_path(path), ledger)
    _write(path.with_suffix(f".{segment_id}.claim.json"), child)
    return child


def submit_child(path: Path, segment_id: str, *, client: Any,
                 asset_url: Callable[[str], str]) -> dict[str, Any]:
    """One paid call. The caller must provide the configured Kie MCP bridge client."""
    plan = _approved(path)
    seg = next(row for row in plan["segments"] if row["id"] == segment_id)
    prior = _ledger(path.resolve(), plan)["children"]
    if prior.get(segment_id):
        raise ValueError("existing WAN child claim/task must be reconciled; no repeat submission")
    if segment_id == "B" and (prior.get("A") or {}).get("status") != "accepted":
        if (plan.get("segment_dependency") or {}).get("mode", "a_then_b") != "independent":
            raise ValueError("segment B requires QA-accepted segment A")
    req = seg["request"]
    payload = {
        "prompt": req["prompt"], **req["settings"],
        "reference_image_urls": [asset_url(row["path"]) for row in req["reference_images"]],
        "reference_video_urls": [asset_url(req["reference_video"]["path"])],
    }
    normalized = client.validate_input(payload, model="wan/3-0-video")
    claim_child(path, segment_id)
    submitted = client.create_task(normalized, model="wan/3-0-video")
    task_id = str(submitted.get("task_id") or "")
    if not task_id:
        raise RuntimeError("provider response lacks task ID; manual reconciliation required")
    return record_task_id(path, segment_id, task_id)


def submit_ready_children(path: Path, *, client: Any,
                          asset_url: Callable[[str], str], max_workers: int = 3) -> dict[str, Any]:
    """Submit independent approved segments together; persist each returned task ID."""
    path = path.resolve()
    plan = _approved(path)
    if not 1 <= max_workers <= 3:
        raise ValueError("WAN concurrency must be between 1 and 3")
    ledger = _ledger(path, plan)
    mode = (plan.get("segment_dependency") or {}).get("mode", "a_then_b")
    ready = [seg for seg in plan["segments"] if seg["id"] not in ledger["children"]
             and (mode == "independent" or seg["id"] != "B" or
                  (ledger["children"].get("A") or {}).get("status") == "accepted")]
    if not ready:
        return {"status": "no_ready_children", "children": {}}
    # Upload and validate every request before creating any paid claim.
    payloads = {}
    for seg in ready:
        req = seg["request"]
        payload = {"prompt": req["prompt"], **req["settings"],
                   "reference_image_urls": [asset_url(row["path"]) for row in req["reference_images"]],
                   "reference_video_urls": [asset_url(req["reference_video"]["path"])]}
        payloads[seg["id"]] = client.validate_input(payload, model="wan/3-0-video")
    for seg in ready:
        claim_child(path, seg["id"])
    results = {}
    with ThreadPoolExecutor(max_workers=min(max_workers, len(ready))) as pool:
        futures = {pool.submit(client.create_task, payloads[seg["id"]],
                               model="wan/3-0-video"): seg["id"] for seg in ready}
        for future in as_completed(futures):
            segment_id = futures[future]
            try:
                response = future.result()
                task_id = str(response.get("task_id") or "")
                if not task_id:
                    raise RuntimeError("provider response lacks task ID")
                results[segment_id] = record_task_id(path, segment_id, task_id)
            except Exception as exc:
                results[segment_id] = {"status": "manual_reconciliation_required",
                                       "reason": str(exc)[:300]}
    return {"status": "submitted_or_reconcile", "children": results}


def reconcile_child(path: Path, segment_id: str, *, client: Any,
                    download: Callable[[str, Path], None]) -> dict[str, Any]:
    """Poll a recorded ID only. Never creates another provider task."""
    path = path.resolve()
    plan = _approved(path)
    ledger = _ledger(path, plan)
    child = ledger["children"].get(segment_id)
    if not child:
        raise ValueError("WAN child has no submission claim")
    task_id = child.get("provider_task_id")
    if not task_id:
        return {"status": "manual_reconciliation_required", "reason": "claim exists without task ID"}
    if child.get("status") in {"qa_pending", "accepted"}:
        return child
    from clients.kie_client import extract_result_urls
    result = client.get_task(task_id)
    state = str(result.get("state") or "").lower()
    if state == "fail":
        child.update({"status": "provider_failed", "fail_message": str(result.get("failMsg") or "")[:300]})
    elif state == "success":
        urls = extract_result_urls(result)
        if not urls:
            raise RuntimeError("WAN task success lacks output URL; reconcile recorded ID")
        output = path.parent / plan["ec_id"] / f"segment-{segment_id}.mp4"
        if not output.is_file():
            download(urls[0], output)
        probe = media_probe(output)
        if probe["width"] != 720 or probe["height"] != 1280:
            raise ValueError("WAN output geometry failed pre-QA")
        child.update({"status": "qa_pending", "output": {"path": str(output), **probe},
                      "completed_at": _now()})
    else:
        child["status"] = "running"
    _write(_ledger_path(path), ledger)
    return child


def accept_child(path: Path, segment_id: str, qa_path: Path) -> dict[str, Any]:
    path = path.resolve()
    plan = _approved(path)
    ledger = _ledger(path, plan)
    child = ledger["children"].get(segment_id)
    if not child or child.get("status") != "qa_pending":
        raise ValueError("WAN child output is not ready for QA")
    qa = _read(qa_path)
    output = child["output"]
    _verify_asset(output)
    if (qa.get("ec_id"), qa.get("segment_id"), qa.get("decision")) != (plan["ec_id"], segment_id, "ACCEPT_OUTPUT"):
        raise ValueError("WAN child lacks explicit acceptance")
    if str(qa.get("output_sha256") or "").upper() != output["sha256"]:
        raise ValueError("WAN child QA does not bind exact output")
    checks = qa.get("checks") or {}
    if any((checks.get(name) or {}).get("status") != "PASS" or not (checks.get(name) or {}).get("evidence")
           for name in REQUIRED_QA):
        raise ValueError("WAN child QA requires passing, evidenced identity/motion/audio checks")
    child.update({"status": "accepted", "qa_path": str(qa_path.resolve()), "qa_sha256": sha256(qa_path)})
    _write(_ledger_path(path), ledger)
    return child


def assemble_master(path: Path, *, ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    """Join two accepted children, or bind EC13's one accepted output; final QA remains required."""
    path = path.resolve()
    plan = _approved(path)
    ledger = _ledger(path, plan)
    if ledger["master"].get("status") != "pending":
        raise ValueError("WAN master already assembled; reconcile existing output")
    accepted = []
    for segment in plan["segments"]:
        child = ledger["children"].get(segment["id"]) or {}
        if child.get("status") != "accepted":
            raise ValueError("all WAN children require evidenced QA acceptance")
        output = child["output"]
        _verify_asset(output)
        accepted.append(Path(output["path"]))
    target = path.parent / plan["ec_id"] / "master.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    if len(accepted) == 1:
        shutil.copy2(accepted[0], target)
    else:
        concat = target.with_suffix(".concat.txt")
        concat.write_text("".join("file '" + str(item).replace("'", "'\\''") + "'\n" for item in accepted), encoding="utf-8")
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                        "-safe", "0", "-i", str(concat), "-c:v", "libx264", "-crf", "14",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(target)], check=True)
    ledger["master"] = {"status": "qa_pending", "output": {"path": str(target), **media_probe(target)},
                        "children": [row["id"] for row in plan["segments"]], "assembled_at": _now()}
    _write(_ledger_path(path), ledger)
    return ledger["master"]


def preview(path: Path) -> dict[str, Any]:
    plan = _read(path)
    return {"ec_id": plan.get("ec_id"), "digest": plan.get("digest"), "status": plan.get("status"),
            "blockers": plan.get("blockers"), "segments": [
                {"id": row["id"], "fingerprint": row["request_fingerprint"],
                 "input_seconds": row["request"]["reference_video"]["duration_seconds"],
                 "output_seconds": row["request"]["settings"]["duration"]}
                for row in plan.get("segments") or []],
            "spend_ceiling": plan.get("spend_ceiling")}


def build_current_drafts(bundle: Path) -> list[dict[str, Any]]:
    """Freeze current local WAN inputs while leaving scripts/spend unapproved."""
    bundle = bundle.resolve()
    motion = bundle / ".preflight/wan-motion-references/manifest.json"
    first = _read(bundle / "outputs/EC09/accepted-first-frame.json")
    if first.get("status") != "accepted" or first.get("sha256") != sha256(Path(first["path"])):
        raise ValueError("EC09 accepted image record/hash mismatch")
    appearance_13 = bundle / "outputs/EC13/grok-breast-fix-01.jpg"
    qa_13 = _read(bundle / "outputs/EC13/grok-fast-qa.json")
    if (qa_13.get("decision") != "accept_as_appearance_reference" or
            qa_13.get("output_sha256") != sha256(appearance_13)):
        raise ValueError("EC13 appearance correction/QA mismatch")
    face, body = bundle / "inputs/identity-1.jpeg", bundle / "inputs/identity-2.png"
    appearances = {"EC09": Path(first["path"]), "EC10": None, "EC13": appearance_13}
    drafts = []
    for ec_id, appearance in appearances.items():
        plan = build_plan(
            motion, ec_id, face=face, body=body, appearance=appearance,
            prompts={}, max_usd=0,
            appearance_qa=(bundle / "outputs/EC09/prototype-video-qa.json" if ec_id == "EC09"
                           else bundle / "outputs/EC13/grok-fast-qa.json" if ec_id == "EC13" else None),
            output=bundle / f".preflight/wan-motion-references/{ec_id}-plan.draft.json",
        )
        drafts.append(preview(bundle / f".preflight/wan-motion-references/{ec_id}-plan.draft.json"))
    return drafts


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("--build-current-drafts", type=Path, metavar="BUNDLE")
    args = parser.parse_args()
    if args.build_current_drafts:
        print(json.dumps(build_current_drafts(args.build_current_drafts), indent=2))
    elif args.plan:
        print(json.dumps(preview(args.plan), indent=2))
    else:
        parser.error("a plan or --build-current-drafts is required")
