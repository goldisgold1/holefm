#!/usr/bin/env python3
"""Rolling C5 first-frame -> one-master-video dispatcher.

The module is deliberately read-only and zero-spend by default.  A paid call is
possible only from an immutable, separately approved video plan and an explicit
``--execute`` invocation.  First-frame approval is a dependency release, not a
batch barrier: every EC becomes dispatchable independently.

This is intentionally separate from ``core.genqueue.run``.  That legacy path
currently treats Kie WAN/Seedance jobs as storyboard-only work and is not
restart-safe for this C5 first-frame lane.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import urllib.request
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCHEMA = "c5-video-master-plan.v1"
SUPPORTED_ENGINES = {"wan3", "seedance2", "kling3_mc", "scail2"}
ENGINE_ALIASES = {
    "wan": "wan3", "wan3": "wan3", "wan_3": "wan3", "wan-3": "wan3",
    "seedance": "seedance2", "seedance2": "seedance2", "seedance_2": "seedance2",
    "kling_mc": "kling3_mc", "kling3_mc": "kling3_mc", "kling_3_mc": "kling3_mc",
    "motion_control": "kling3_mc", "scail": "scail2", "scail2": "scail2",
}
MODEL_BY_ENGINE = {
    "wan3": "wan/3-0-video",
    "seedance2": "bytedance/seedance-2",
    "kling3_mc": "kling-video-v3_0",
    "scail2": "aio-scail-2",
}
PROVIDER_GROUP = {
    "wan3": "kie_video", "seedance2": "kie_video",
    "kling3_mc": "kling_mc", "scail2": "aio_scail2",
}
DEFAULT_PROVIDER_CAPS = {"kie_video": 3, "kling_mc": 2, "aio_scail2": 1}
_FILE_HASH_CACHE: dict[tuple[str, int, int], str] = {}
_FILE_HASH_CACHE_LIMIT = 256
_PLAN_LOCKS: dict[str, threading.RLock] = {}
_PLAN_LOCKS_GUARD = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def exclusive_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except Exception:
        path.unlink(missing_ok=True)
        raise


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def cached_file_sha256(path: Path) -> str:
    """Hash immutable planning inputs once per unchanged filesystem identity.

    Rolling readiness refreshes can run every second while source videos are
    hundreds of megabytes.  Re-reading those bytes on every refresh adds no
    safety: ``claim_dispatch`` performs an uncached exact hash verification
    immediately before the paid request is claimed.
    """
    resolved = path.resolve()
    stat = resolved.stat()
    key = (str(resolved), int(stat.st_size), int(stat.st_mtime_ns))
    cached = _FILE_HASH_CACHE.get(key)
    if cached:
        return cached
    digest = file_sha256(resolved)
    if len(_FILE_HASH_CACHE) >= _FILE_HASH_CACHE_LIMIT:
        _FILE_HASH_CACHE.pop(next(iter(_FILE_HASH_CACHE)))
    _FILE_HASH_CACHE[key] = digest
    return digest


def _plan_lock(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _PLAN_LOCKS_GUARD:
        return _PLAN_LOCKS.setdefault(key, threading.RLock())


@contextlib.contextmanager
def locked_plan(path: Path | str):
    resolved = Path(path).expanduser().resolve()
    with _plan_lock(resolved):
        yield resolved


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()


def norm(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def normalize_engine(value: Any) -> str:
    raw = norm(value)
    return ENGINE_ALIASES.get(raw, raw)


def _resolve_path(value: Any, base: Path) -> Path | None:
    if isinstance(value, dict):
        value = value.get("local_path") or value.get("path")
    raw = str(value or "").strip()
    if not raw or raw.startswith(("http://", "https://")):
        return None
    path = Path(raw).expanduser()
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def _source_identity(value: Any, base: Path) -> dict[str, Any]:
    if isinstance(value, dict):
        raw = dict(value)
        path = _resolve_path(raw, base)
        if path and path.is_file():
            actual = cached_file_sha256(path)
            declared = str(raw.get("sha256") or "").upper()
            return {"local_path": str(path), "sha256": actual,
                    "declared_sha256_valid": not declared or declared == actual}
        url = str(raw.get("url") or "").strip()
        return {"url": url or None, "sha256": str(raw.get("sha256") or "").upper() or None}
    raw = str(value or "").strip()
    path = _resolve_path(raw, base)
    if path and path.is_file():
        return {"local_path": str(path), "sha256": cached_file_sha256(path), "declared_sha256_valid": True}
    return {"url": raw if raw.startswith(("http://", "https://")) else None, "sha256": None}


def _prompt_record(value: Any, base: Path) -> tuple[dict[str, Any], list[str]]:
    blockers: list[str] = []
    if isinstance(value, dict):
        path = _resolve_path(value, base)
        if not path or not path.is_file():
            return dict(value), ["prompt file is missing"]
        text = path.read_text(encoding="utf-8").strip()
        actual = cached_file_sha256(path)
        declared = str(value.get("sha256") or "").upper()
        if declared and declared != actual:
            blockers.append("prompt SHA256 does not match the prompt file")
        return {"path": str(path), "sha256": actual, "text": text}, blockers
    text = str(value or "").strip()
    return {"text": text, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest().upper() if text else None}, blockers


def _explicit_first_frame(value: Any, base: Path) -> tuple[dict[str, Any], str, list[str]]:
    record = dict(value) if isinstance(value, dict) else {}
    status = norm(record.get("status"))
    if status not in {"accepted", "complete", "approved"}:
        return record, "waiting_first_frame", []
    path = _resolve_path(record, base)
    if not path or not path.is_file():
        return record, "waiting_first_frame", ["accepted first-frame file is missing"]
    actual = cached_file_sha256(path)
    declared = str(record.get("sha256") or record.get("output_sha256") or "").upper()
    if declared and declared != actual:
        return record, "blocked", ["accepted first-frame SHA256 does not match local bytes"]
    qa_path = _resolve_path(record.get("qa_path"), base)
    if not qa_path or not qa_path.is_file():
        return record, "blocked", ["canonical accepted first frame requires a persisted QA record"]
    qa = read_json(qa_path)
    decision = norm(qa.get("decision") or qa.get("status"))
    if decision not in {"accept", "accepted", "approved"}:
        return record, "blocked", ["first-frame QA is not accepted"]
    if norm(qa.get("identity_match")) != "pass":
        return record, "blocked", ["first-frame identity QA did not pass"]
    if norm(qa.get("breast_size_match")) != "match":
        return record, "blocked", ["first-frame chest-size QA did not match"]
    bound = str(qa.get("output_sha256") or "").upper()
    if not bound:
        return record, "blocked", ["first-frame QA record is missing its output SHA256 binding"]
    if bound != actual:
        return record, "blocked", ["first-frame QA is bound to different image bytes"]
    from scripts import c5_composite_fast_qa as fast_qa
    visual_error = fast_qa.visual_contract_error(qa)
    if visual_error and not _approved_legacy_ec09_prototype(qa, actual, base):
        return record, "blocked", [visual_error]
    return {**record, "status": "accepted", "path": str(path), "sha256": actual}, "accepted", []


def _approved_legacy_ec09_prototype(qa: dict[str, Any], output_hash: str, base: Path) -> bool:
    """Honor the EC09 prototype accepted before the later exact-geometry lock.

    This is a narrow, hash-bound video-input exception, not permission to mark
    future zoomed composites as geometry matches.
    """
    exception = qa.get("operator_approved_exception") or {}
    geometry = qa.get("geometry_review") or {}
    if not isinstance(exception, dict) or not isinstance(geometry, dict):
        return False
    if not (
        qa.get("job") == exception.get("ec_id") == "EC09"
        and exception.get("kind") == "historical_operator_approved_prototype"
        and exception.get("scope") == "EC09_video_input_only"
        and str(exception.get("output_sha256") or "").upper() == output_hash
        and qa.get("face_visibility") == "clear"
        and geometry.get("method") == "same_pass_visual_comparison"
        and geometry.get("crop") == "operator_approved_expanded"
        and geometry.get("subject_scale_position") == "operator_approved_expanded"
        and geometry.get("camera_angle_pose") == "match"
    ):
        return False
    source = _resolve_path(qa.get("source_frame_path"), base)
    legacy = _resolve_path(exception.get("legacy_qa_path"), base)
    if not source or not source.is_file() or not legacy or not legacy.is_file():
        return False
    if cached_file_sha256(source) != str(qa.get("source_frame_sha256") or "").upper():
        return False
    if cached_file_sha256(legacy) != str(exception.get("legacy_qa_sha256") or "").upper():
        return False
    prior = read_json(legacy)
    return bool(
        norm(prior.get("decision")) == "accept"
        and norm(prior.get("identity_match")) == "pass"
        and norm(prior.get("breast_size_match")) == "match"
        and str(prior.get("output_sha256") or "").upper() == output_hash
    )


def _commander_first_frame(bundle: Path, ec_id: str,
                           cache: dict[str, Any] | None = None) -> tuple[dict[str, Any], str, list[str]]:
    runtime_path = bundle / "runtime-manifest.json"
    if not runtime_path.is_file():
        return {"selector": f"accepted_first_frame:{ec_id}"}, "waiting_first_frame", []
    try:
        context = cache if cache is not None else {}
        if "commander" not in context:
            from scripts import c5_first_frame_commander as commander
            runtime = read_json(runtime_path)
            context["commander"] = commander
            context["runtime"] = runtime
            context["snapshots"] = {
                snap.job: snap for snap in commander.load_snapshots(bundle, runtime)
            }
        commander = context["commander"]
        runtime = context["runtime"]
        snapshots = context["snapshots"]
        snap = snapshots.get(ec_id)
        if not snap:
            return {"selector": f"accepted_first_frame:{ec_id}"}, "waiting_first_frame", []
        state, _action, blocker = commander.classify(snap, bundle, runtime)
        if state != "complete":
            return {"selector": f"accepted_first_frame:{ec_id}", "commander_state": state}, "waiting_first_frame", ([blocker] if blocker else [])
        final_record = snap.grok if snap.grok and norm((snap.grok_qa or {}).get("decision")) == "accept" else snap.composite
        final_qa = snap.grok_qa if final_record is snap.grok else snap.composite_qa
        path = commander.local_artifact(snap.folder, final_record)
        if not path or not path.is_file():
            return {}, "blocked", ["commander accepted first frame has no local artifact"]
        actual = cached_file_sha256(path)
        if str((final_qa or {}).get("output_sha256") or "").upper() != actual:
            return {}, "blocked", ["commander QA hash does not bind the accepted first frame"]
        return {
            "status": "accepted", "path": str(path), "sha256": actual,
            "qa_request_fingerprint": (final_qa or {}).get("request_fingerprint"),
            "selector": f"accepted_first_frame:{ec_id}",
        }, "accepted", []
    except Exception as exc:
        return {}, "blocked", [f"could not validate accepted first frame: {str(exc)[:160]}"]


def _first_frame(bundle: Path, row: dict[str, Any], manifest_base: Path,
                 commander_cache: dict[str, Any] | None = None) -> tuple[dict[str, Any], str, list[str]]:
    if isinstance(row.get("accepted_first_frame"), dict):
        return _explicit_first_frame(row["accepted_first_frame"], manifest_base)
    return _commander_first_frame(
        bundle, str(row.get("ec_id") or row.get("id") or ""), cache=commander_cache)


def _duration(settings: dict[str, Any]) -> int | None:
    value = settings.get("duration_seconds", settings.get("duration"))
    try:
        return int(value) if value not in (None, "", "match_source") else None
    except (TypeError, ValueError):
        return None


def _accepted_storyboard(item: dict[str, Any], base: Path) -> tuple[dict[str, Any], bool]:
    """Resolve one QA-selected WaveSpeed board without changing the approved spec."""
    from core import storyboard_pipeline as storyboard
    from scripts import storyboard_triplet_runner as runner

    raw_dir = str(item.get("run_dir") or "").strip()
    expected = str(item.get("plan_digest") or "").strip().lower()
    if not raw_dir or len(expected) != 64:
        raise ValueError("accepted storyboard selector needs run_dir and plan_digest")
    folder = Path(raw_dir).expanduser()
    if not folder.is_absolute():
        folder = base / folder
    folder = folder.resolve()
    plan_path, package_path = folder / "plan.json", folder / "package.json"
    if not plan_path.is_file() or not package_path.is_file():
        raise ValueError("accepted storyboard plan/package is missing")
    plan, package = read_json(plan_path), read_json(package_path)
    storyboard.select_storyboard_image_candidate(package, plan, [])
    if str(plan.get("digest") or "").lower() != expected:
        raise ValueError("accepted storyboard plan digest changed")
    record = {"role": "accepted_storyboard", "selector": "accepted_storyboard",
              "run_dir": str(folder), "plan_digest": expected}
    selected_path = folder / "selected-package.json"
    if not selected_path.is_file():
        return record, False
    if plan.get("status") != "approved" or (plan.get("approval") or {}).get("digest") != plan["digest"]:
        raise ValueError("selected storyboard lacks exact image-plan approval")
    selected = read_json(selected_path)
    reviews = selected.get("storyboard_candidates") or []
    decision = storyboard.select_storyboard_image_candidate(package, plan, reviews)
    if decision.get("status") != "selected" or decision.get("package") != selected:
        raise ValueError("selected storyboard differs from its reviewed candidates")
    runner._verify_reviews(folder, plan, reviews)
    image = selected.get("storyboard_image") or {}
    record.update({"url": image["url"], "candidate_id": image["candidate_id"],
                   "selected_package_sha256": file_sha256(selected_path)})
    return record, True


def _reference_assets(value: Any, base: Path, first_frame: dict[str, Any],
                      frame_state: str, engine: str) -> tuple[dict[str, list[dict[str, Any]]], list[str], bool]:
    """Resolve locally hash-bound Kie multimodal inputs in their approved order.

    The accepted-frame selector is deliberately dynamic so a video plan can be
    approved before that EC's image QA finishes.  Its actual bytes enter the
    paid request fingerprint when the frame is released.
    """
    records: dict[str, list[dict[str, Any]]] = {"images": [], "videos": [], "audios": []}
    blockers: list[str] = []
    if not isinstance(value, dict):
        return records, ["multimodal reference assets are missing"], False
    limits = ({"images": 10, "videos": 5, "audios": 5} if engine == "wan3"
              else {"images": 9, "videos": 3, "audios": 3})
    frame_selectors = 0
    waiting_storyboard = False
    for kind, maximum in limits.items():
        inputs = value.get(kind, [])
        if not isinstance(inputs, list) or len(inputs) > maximum:
            blockers.append(f"reference {kind} must be an ordered list of at most {maximum}")
            continue
        for index, item in enumerate(inputs):
            label = f"reference {kind}[{index}]"
            if not isinstance(item, dict) or not str(item.get("role") or "").strip():
                blockers.append(f"{label} requires an explicit role and asset record")
                continue
            role = str(item["role"]).strip()
            if item.get("selector") == "accepted_storyboard":
                frame_selectors += 1
                if kind != "images" or role != "accepted_storyboard" or engine != "seedance2":
                    blockers.append(f"{label} storyboard selector requires Seedance Image 1")
                    continue
                if index != 0:
                    blockers.append("accepted storyboard must be Image 1")
                    continue
                try:
                    record, ready = _accepted_storyboard(item, base)
                    records[kind].append(record)
                    waiting_storyboard = not ready
                except (OSError, KeyError, TypeError, ValueError) as exc:
                    blockers.append(f"{label} invalid accepted storyboard: {exc}")
                continue
            if item.get("selector") == "accepted_first_frame":
                frame_selectors += 1
                if kind != "images" or role != "accepted_first_frame":
                    blockers.append(f"{label} accepted first-frame selector must be an image with matching role")
                    continue
                record = {"role": role, "selector": "accepted_first_frame"}
                if frame_state == "accepted":
                    record.update({"path": first_frame.get("path"), "sha256": first_frame.get("sha256")})
                records[kind].append(record)
                continue
            if item.get("selector"):
                blockers.append(f"{label} has an unsupported selector")
                continue
            path = _resolve_path(item, base)
            declared = str(item.get("sha256") or "").upper()
            if not path or not path.is_file() or len(declared) != 64:
                blockers.append(f"{label} requires a local file and declared SHA256")
                continue
            actual = cached_file_sha256(path)
            if actual != declared:
                blockers.append(f"{label} SHA256 does not match local bytes")
            records[kind].append({"role": role, "path": str(path), "sha256": actual})
    if frame_selectors != 1:
        blockers.append("multimodal references require exactly one accepted image selector")
    if not records["images"]:
        blockers.append("multimodal references require at least one image")
    return records, blockers, waiting_storyboard


def _stable_job(row: dict[str, Any]) -> dict[str, Any]:
    """Material covered by operator approval; readiness is a deterministic selector."""
    return {
        "ec_id": row["ec_id"], "account": row.get("account"), "engine": row.get("engine"),
        "normalized_engine": row.get("normalized_engine"), "route_locked": row.get("route_locked"),
        "method": row.get("method"), "model": row.get("model"),
        "source_reel_id": row.get("source_reel_id"), "source_video": row.get("source_video"),
        "element": row.get("element"), "reuse_element": row.get("reuse_element"),
        "spend_ceiling": row.get("spend_ceiling"),
        "prompt": row.get("prompt"), "settings": row.get("settings"), "audio": row.get("audio"),
        "reference_asset_spec": row.get("reference_asset_spec"),
        "qualification_hold": row.get("qualification_hold"),
        "accepted_first_frame_selector": f"accepted_first_frame:{row['ec_id']}",
        "reel_variants": row.get("reel_variants") or [],
    }


def _approval_material(plan: dict[str, Any]) -> dict[str, Any]:
    material = {
        "schema_version": SCHEMA, "batch_id": plan.get("batch_id"),
        "provider_caps": plan.get("provider_caps") or {},
        "jobs": [_stable_job(row) for row in (plan.get("jobs") or [])],
        "one_master_per_ec": True, "rv_provider_jobs": False,
    }
    if plan.get("scope_ec_ids"):
        material["scope_ec_ids"] = list(plan["scope_ec_ids"])
    return material


def _validated_plan_digest(plan: dict[str, Any]) -> str:
    return canonical_hash(_approval_material(plan))


def _request_fingerprint(plan_digest: str, row: dict[str, Any]) -> str | None:
    frame = row.get("accepted_first_frame") or {}
    frame_hash = str(frame.get("sha256") or "").upper()
    if not frame_hash:
        return None
    return canonical_hash({
        "plan_digest": plan_digest, "ec_id": row["ec_id"], "engine": row["normalized_engine"],
        "model": row.get("model"), "method": row.get("method"),
        "element": row.get("element"), "reuse_element": row.get("reuse_element"),
        "first_frame_sha256": frame_hash, "source_video": row.get("source_video"),
        "reference_assets": row.get("reference_assets"),
        "prompt_sha256": (row.get("prompt") or {}).get("sha256"),
        "settings": row.get("settings"), "audio": row.get("audio"),
    })


def _manifest_value(video_manifest: Path | str | dict[str, Any]) -> tuple[dict[str, Any], Path]:
    if isinstance(video_manifest, dict):
        return json.loads(json.dumps(video_manifest)), Path.cwd()
    path = Path(video_manifest).expanduser().resolve()
    return read_json(path), path.parent


def build_plan(bundle: Path | str, video_manifest: Path | str | dict[str, Any], now: Any = None,
               ec_ids: set[str] | None = None,
               spend_ceiling_by_ec: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Build a deterministic, filesystem-pure plan.  It makes zero provider calls and writes nothing."""
    del now  # reserved for deterministic deadline extensions
    bundle = Path(bundle).expanduser().resolve()
    manifest, manifest_base = _manifest_value(video_manifest)
    scope = {str(item) for item in ec_ids} if ec_ids else None
    raw_caps = manifest.get("provider_caps") or {}
    # Preserve operator-facing engine keys when supplied; execution derives shared provider caps below.
    provider_caps = {str(k): max(1, int(v)) for k, v in raw_caps.items()} if raw_caps else dict(DEFAULT_PROVIDER_CAPS)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    commander_cache: dict[str, Any] = {}
    active_routes: dict[str, str] = {}
    active_manifest_path = bundle / "runtime-manifest.json"
    if active_manifest_path.is_file():
        active_manifest = json.loads(active_manifest_path.read_text(encoding="utf-8"))
        for active_job in active_manifest.get("jobs") or []:
            if isinstance(active_job, dict) and active_job.get("id"):
                active_routes[str(active_job["id"])] = normalize_engine(active_job.get("engine"))
    route_override_path = bundle / ".preflight" / "route-overrides.json"
    if route_override_path.is_file():
        route_overrides = json.loads(route_override_path.read_text(encoding="utf-8"))
        for override in route_overrides.get("jobs") or []:
            if isinstance(override, dict) and override.get("id"):
                active_routes[str(override["id"])] = normalize_engine(override.get("engine"))
    for source in manifest.get("jobs") or []:
        if not isinstance(source, dict):
            continue
        ec_id = str(source.get("ec_id") or source.get("job_id") or source.get("id") or "").strip()
        if not ec_id or "-RV-" in ec_id.upper() or source.get("reel_variant_id"):
            continue
        if scope is not None and ec_id not in scope:
            continue
        spend_ceiling = dict((spend_ceiling_by_ec or {}).get(ec_id) or source.get("spend_ceiling") or {})
        if ec_id in seen:
            raise ValueError(f"duplicate EC master in video manifest: {ec_id}")
        seen.add(ec_id)
        engine = str(source.get("saved_route") or source.get("engine") or "").strip()
        normalized_engine = normalize_engine(engine)
        locked = bool(source.get("route_locked")) or norm(source.get("engine_policy")) == "locked"
        settings = dict(source.get("settings") or {})
        prompt, prompt_blockers = _prompt_record(source.get("prompt") or source.get("generation_prompt"), manifest_base)
        first_frame, frame_state, frame_blockers = _first_frame(
            bundle, source, manifest_base, commander_cache=commander_cache)
        source_video = _source_identity(source.get("source_video"), manifest_base)
        blockers = list(prompt_blockers) + list(frame_blockers)
        active_route = active_routes.get(ec_id)
        if active_route and active_route != normalized_engine:
            blockers.append(
                f"video route {normalized_engine} conflicts with active EC route {active_route}"
            )
        from scripts import c5_approved_assets
        qualification_hold = c5_approved_assets.qualification_hold(bundle, ec_id)
        if qualification_hold:
            blockers.append(f"qualification hold: {qualification_hold}")
        method = source.get("method") or (
            "driving_video" if normalized_engine in {"kling3_mc", "scail2"} else "first_frame")
        reference_spec = source.get("reference_assets") if method == "multimodal_reference" else None
        reference_assets = None
        waiting_storyboard = False
        if method == "multimodal_reference":
            if normalized_engine not in {"wan3", "seedance2"}:
                blockers.append("multimodal references are supported only for WAN and Seedance")
            reference_assets, reference_blockers, waiting_storyboard = _reference_assets(
                reference_spec, manifest_base, first_frame, frame_state, normalized_engine)
            blockers.extend(reference_blockers)
        elif normalized_engine in {"wan3", "seedance2"} and method != "first_frame":
            blockers.append("WAN/Seedance method must explicitly be first_frame or multimodal_reference")
        elif normalized_engine in {"wan3", "seedance2"} and source.get("reference_assets"):
            blockers.append("reference assets supplied but method is not multimodal_reference")
        legacy_accept = norm(source.get("first_frame_status") or source.get("status")) in {
            "accept", "accepted", "approved", "complete",
        }
        if legacy_accept and frame_state != "accepted":
            blockers.append(
                "legacy first-frame accept is not a canonical file/hash/QA binding; promote it explicitly"
            )
        if normalized_engine not in SUPPORTED_ENGINES:
            blockers.append(f"unsupported saved engine: {engine or 'empty'}")
        if not locked:
            blockers.append("video route is not operator-locked")
        duration = _duration(settings)
        if normalized_engine in {"wan3", "seedance2"}:
            if not str(prompt.get("text") or "").strip():
                blockers.append("exact video prompt is missing")
            if duration is None:
                blockers.append("exact video duration is missing")
            elif normalized_engine == "wan3" and not (2 <= duration <= 30):
                blockers.append("WAN duration must be between 2 and 30 seconds")
            elif normalized_engine == "seedance2" and not (4 <= duration <= 15):
                blockers.append("Seedance duration must be between 4 and 15 seconds")
            if (method == "multimodal_reference" and frame_state == "accepted"
                    and not waiting_storyboard and not blockers):
                try:
                    from clients.kie_client import KieClient
                    preview = {
                        "normalized_engine": normalized_engine, "method": method,
                        "prompt": prompt, "settings": settings,
                        "reference_assets": reference_assets,
                    }
                    payload = _kie_payload(preview, lambda path: "https://plan.invalid/" + Path(path).name)
                    KieClient.validate_input(payload, model=MODEL_BY_ENGINE[normalized_engine])
                except (KeyError, TypeError, ValueError) as exc:
                    blockers.append(f"multimodal provider input is invalid: {exc}")
        elif normalized_engine == "kling3_mc":
            if not source_video.get("local_path"):
                blockers.append("Kling Motion Control requires a local driving video")
            element_id = str(source.get("element") or "")
            element_name = str(source.get("reuse_element") or "")
            if not element_id.isdigit() or element_name != "scarlett_1":
                blockers.append("Kling CLI requires the numeric scarlett_1 saved-element binding")
            if method != "driving_video":
                blockers.append("Kling CLI requires the driving_video method")
            if str(prompt.get("text") or "").strip() != f"<<<{element_id}>>>":
                blockers.append("Kling CLI prompt must be the exact saved-element marker")
            for key, expected in (("model", "kling-video-v3_0"),
                                  ("motionDirection", "motion_direction"),
                                  ("resolution", "1080p"),
                                  ("keepOriginalSound", True)):
                if str(settings.get(key)).lower() != str(expected).lower():
                    blockers.append(f"Kling CLI setting {key} must be {expected}")
            if duration is None:
                blockers.append("Kling CLI expected duration is missing")
        elif normalized_engine == "scail2":
            blockers.append("SCAIL-2 executor is not installed; route is preserved and blocked")
        if source_video.get("declared_sha256_valid") is False:
            blockers.append("source video SHA256 does not match local bytes")
        row = {
            "id": ec_id, "ec_id": ec_id, "account": source.get("account"),
            "engine": engine, "normalized_engine": normalized_engine,
            "provider_group": PROVIDER_GROUP.get(normalized_engine),
            "model": MODEL_BY_ENGINE.get(normalized_engine), "route_locked": locked,
            "element": source.get("element"), "reuse_element": source.get("reuse_element"),
            "spend_ceiling": spend_ceiling or None,
            "method": method,
            "source_reel_id": source.get("source_reel_id"), "source_video": source_video,
            "prompt": prompt, "settings": settings, "audio": source.get("audio") or {},
            "reference_asset_spec": reference_spec, "reference_assets": reference_assets,
            "qualification_hold": qualification_hold,
            "accepted_first_frame": first_frame, "first_frame_state": frame_state,
            "reel_variants": list(source.get("reel_variants") or []),
            "blockers": list(dict.fromkeys(str(x) for x in blockers if x)),
            "dispatch": dict(source.get("dispatch") or {}),
        }
        static_blockers = [x for x in row["blockers"] if not x.startswith("accepted first-frame")]
        row["eligible"] = (frame_state == "accepted" and not waiting_storyboard and
                           not static_blockers and not row["dispatch"].get("provider_task_id")
                           and not row["dispatch"].get("work_id"))
        row["status"] = ("dispatch_ready" if row["eligible"] else
                         "waiting_first_frame" if frame_state == "waiting_first_frame" and not static_blockers else
                         "waiting_storyboard" if waiting_storyboard and not static_blockers else "blocked")
        rows.append(row)
    plan: dict[str, Any] = {
        "schema_version": SCHEMA, "status": "dry_run", "batch_id": manifest.get("batch_id"),
        "bundle": str(bundle), "provider_caps": provider_caps, "jobs": rows,
        "provider_job_count": sum(1 for row in rows if row.get("eligible")), "master_count": len(rows),
        "rv_provider_job_count": 0, "one_master_per_ec": True, "batch_stage_barriers": False,
        "provider_calls": 0,
    }
    if scope is not None:
        if seen != scope:
            raise ValueError(f"video manifest is missing scoped ECs: {sorted(scope - seen)}")
        plan["scope_ec_ids"] = sorted(scope)
    plan["digest"] = _validated_plan_digest(plan)
    for row in rows:
        row["request_fingerprint"] = _request_fingerprint(plan["digest"], row)
    plan["dispatch_ready"] = [row for row in rows if row.get("eligible")]
    plan["waiting_first_frame"] = [row["ec_id"] for row in rows if row.get("status") == "waiting_first_frame"]
    plan["dispatch_blocked_jobs"] = [row["ec_id"] for row in rows if row.get("status") == "blocked"]
    return plan


def _load_and_verify_plan(plan_path: Path | str, *, require_approved: bool = False) -> tuple[Path, dict[str, Any]]:
    path = Path(plan_path).expanduser().resolve()
    plan = read_json(path)
    expected = _validated_plan_digest(plan)
    if str(plan.get("digest") or "").upper() != expected:
        raise ValueError("video plan changed after its digest was created; create a fresh plan")
    if require_approved:
        approval = plan.get("approval") or {}
        if norm(plan.get("status")) != "approved" or str(approval.get("digest") or "").upper() != expected:
            raise ValueError("exact approved video plan digest is required before dispatch")
    return path, plan


def approve_plan_file(plan_path: Path | str, digest: str, actor: str = "operator") -> dict[str, Any]:
    with locked_plan(plan_path) as locked_path:
        path, plan = _load_and_verify_plan(locked_path)
        expected = str(plan["digest"]).upper()
        if str(digest or "").upper() != expected:
            raise ValueError("approval digest does not match the displayed video plan")
        if not any(row.get("status") in {"dispatch_ready", "waiting_first_frame", "waiting_storyboard"}
                   for row in plan.get("jobs") or []):
            raise ValueError("video plan has no ready or first-frame-waiting EC to approve")
        # Approval binds stable request choices. A waiting EC can release when
        # its hash-bound first frame arrives; a statically blocked EC needs a
        # changed plan and fresh approval. Neither delays already ready ECs.
        plan["status"] = "approved"
        plan["approval"] = {"digest": expected, "actor": actor, "approved_at": utc_now()}
        atomic_json(path, plan)
        return plan


def _job(plan: dict[str, Any], ec_id: str) -> dict[str, Any]:
    row = next((row for row in plan.get("jobs") or [] if str(row.get("ec_id") or row.get("id")) == ec_id), None)
    if not row:
        raise ValueError(f"video plan has no EC master {ec_id}")
    return row


def _claim_path(plan_path: Path, fingerprint: str) -> Path:
    return plan_path.parent / ".video-master-dispatch-claims" / f"{fingerprint}.json"


def _verify_dispatch_inputs(row: dict[str, Any]) -> None:
    """Uncached byte verification at the last zero-spend boundary."""
    ceiling = row.get("spend_ceiling")
    if ceiling is not None:
        if not isinstance(ceiling, dict) or ceiling.get("max_attempts") != 1:
            raise ValueError("video spend ceiling must bind exactly one master attempt")
        key = "max_credits" if row.get("normalized_engine") == "kling3_mc" else "max_usd"
        value = ceiling.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"video spend ceiling needs a positive {key}")
    checks = (
        ("accepted first frame", row.get("accepted_first_frame") or {}),
        ("prompt", row.get("prompt") or {}),
        ("source video", row.get("source_video") or {}),
    )
    for label, record in checks:
        raw_path = str(record.get("path") or record.get("local_path") or "").strip()
        expected = str(record.get("sha256") or "").upper()
        if not raw_path:
            continue
        path = Path(raw_path).expanduser()
        if not path.is_file():
            raise ValueError(f"{label} disappeared after plan approval")
        if not expected or file_sha256(path) != expected:
            raise ValueError(f"{label} bytes changed after plan approval")
    if row.get("method") == "multimodal_reference":
        for kind, records in (row.get("reference_assets") or {}).items():
            for index, record in enumerate(records):
                if record.get("selector") == "accepted_storyboard":
                    current, ready = _accepted_storyboard(
                        {"run_dir": record.get("run_dir"),
                         "plan_digest": record.get("plan_digest")}, Path("."))
                    if not ready or current != record:
                        raise ValueError("selected storyboard changed after video plan refresh")
                    continue
                path = Path(str(record.get("path") or "")).expanduser()
                expected = str(record.get("sha256") or "").upper()
                if not path.is_file() or not expected or file_sha256(path) != expected:
                    raise ValueError(f"reference {kind}[{index}] bytes changed after plan approval")


def claim_dispatch(plan_path: Path | str, ec_id: str, worker_id: str = "primary-codex-commander") -> dict[str, Any]:
    with locked_plan(plan_path) as locked_path:
        path, plan = _load_and_verify_plan(locked_path, require_approved=True)
        row = _job(plan, ec_id)
        dispatch = row.get("dispatch") or {}
        if dispatch.get("provider_task_id") or dispatch.get("work_id"):
            raise RuntimeError("provider task/work id exists; reconcile it before any retry")
        if not row.get("eligible") or not row.get("request_fingerprint"):
            raise ValueError(f"{ec_id} is not dispatch-ready")
        from scripts import c5_approved_assets
        current_hold = c5_approved_assets.qualification_hold(
            Path(str(plan.get("bundle") or path.parent)), ec_id)
        if current_hold:
            raise ValueError(f"qualification hold prevents video dispatch: {current_hold}")
        _verify_dispatch_inputs(row)
        fingerprint = str(row["request_fingerprint"])
        claim = {
            "schema_version": "c5-video-dispatch-claim.v1", "claimed": True,
            "ec_id": ec_id, "worker_id": worker_id, "request_fingerprint": fingerprint,
            "plan_digest": plan["digest"], "status": "claimed", "claimed_at": utc_now(),
        }
        exclusive_json(_claim_path(path, fingerprint), claim)
        row["dispatch"] = {**dispatch, **claim}
        row["eligible"] = False
        row["status"] = "claimed"
        atomic_json(path, plan)
        return claim


def record_submission(plan_path: Path | str, ec_id: str, *, provider_task_id: str | None = None,
                      work_id: str | None = None, provider: str,
                      request_fingerprint: str) -> dict[str, Any]:
    with locked_plan(plan_path) as locked_path:
        path, plan = _load_and_verify_plan(locked_path, require_approved=True)
        row = _job(plan, ec_id)
        if str(row.get("request_fingerprint") or "") != str(request_fingerprint or ""):
            raise ValueError("submission fingerprint does not match the approved resolved request")
        if not provider_task_id and not work_id:
            raise ValueError("a provider task id or work id is required immediately after submission")
        dispatch = row.get("dispatch") or {}
        old_id = dispatch.get("provider_task_id") or dispatch.get("work_id")
        new_id = provider_task_id or work_id
        if old_id and old_id != new_id:
            raise RuntimeError("a different provider id is already recorded; reconcile instead")
        dispatch.update({
            "status": "submitted", "provider": provider, "provider_task_id": provider_task_id,
            "work_id": work_id, "request_fingerprint": request_fingerprint, "submitted_at": utc_now(),
        })
        row["dispatch"] = dispatch
        row["eligible"] = False
        row["status"] = "submitted"
        atomic_json(path, plan)
        claim_path = _claim_path(path, request_fingerprint)
        if claim_path.is_file():
            claim = read_json(claim_path)
            claim.update(dispatch)
            atomic_json(claim_path, claim)
        return dispatch


def validate_output_record(job: dict[str, Any], record: dict[str, Any]) -> bool:
    path = Path(str(record.get("output_path") or "")).expanduser()
    if not path.is_file():
        return False
    if str(record.get("output_sha256") or "").upper() != file_sha256(path):
        return False
    frame_hash = str((job.get("accepted_first_frame") or {}).get("sha256") or "").upper()
    if str(record.get("input_first_frame_sha256") or "").upper() != frame_hash:
        return False
    return str(record.get("request_fingerprint") or "") == str(job.get("request_fingerprint") or "")


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=180) as response, part.open("wb") as handle:
        shutil.copyfileobj(response, handle, length=1024 * 1024)
    if part.stat().st_size < 50_000:
        part.unlink(missing_ok=True)
        raise RuntimeError("provider result is too small to be a usable video")
    os.replace(part, dest)


def _record_generated(plan_path: Path, ec_id: str, output: Path, contract: dict[str, Any]) -> dict[str, Any]:
    with locked_plan(plan_path) as locked_path:
        path, plan = _load_and_verify_plan(locked_path, require_approved=True)
        row = _job(plan, ec_id)
        record = {
            **(row.get("dispatch") or {}), "status": "generated", "output_path": str(output),
            "output_sha256": file_sha256(output),
            "input_first_frame_sha256": (row.get("accepted_first_frame") or {}).get("sha256"),
            "request_fingerprint": row.get("request_fingerprint"), "output_contract": contract,
            "completed_at": utc_now(),
        }
        if not validate_output_record(row, record):
            raise RuntimeError("generated video output binding failed")
        row["dispatch"] = record
        row["status"] = "qa_ready"
        atomic_json(path, plan)
        ledger = Path(plan.get("bundle") or path.parent) / "outputs" / ec_id / "video-master" / "video-master.json"
        atomic_json(ledger, record)
        return record


def _kie_payload(row: dict[str, Any], asset_url: Callable[[str], str]) -> dict[str, Any]:
    """Build the exact provider input; frame and reference modes never mix."""
    settings = dict(row.get("settings") or {})
    duration = int(settings.get("duration_seconds", settings.get("duration")))
    prompt = str((row.get("prompt") or {}).get("text") or "").strip()
    engine = row["normalized_engine"]
    payload: dict[str, Any] = {
        "prompt": prompt,
        "resolution": str(settings.get("resolution") or ("720P" if engine == "wan3" else "720p")),
        "aspect_ratio": str(settings.get("aspect_ratio") or "9:16"),
        "duration": duration,
        "nsfw_checker": bool(settings.get("nsfw_checker", False)),
    }
    if engine == "wan3":
        payload["resolution"] = payload["resolution"].upper()
        payload["audio"] = bool(settings.get("audio", True))
    else:
        payload["resolution"] = payload["resolution"].lower()
        payload["generate_audio"] = bool(settings.get("generate_audio", True))
    if row.get("method") == "multimodal_reference":
        references = row.get("reference_assets") or {}
        for kind, field in (("images", "reference_image_urls"),
                            ("videos", "reference_video_urls"),
                            ("audios", "reference_audio_urls")):
            payload[field] = [str(record["url"]) if record.get("selector") == "accepted_storyboard"
                              else asset_url(str(record["path"]))
                              for record in references.get(kind) or []]
    else:
        frame_path = Path(row["accepted_first_frame"]["path"])
        payload["first_frame_url"] = asset_url(str(frame_path))
    return payload


def _kie_local_assets(row: dict[str, Any]) -> list[dict[str, str]]:
    if row.get("method") == "multimodal_reference":
        return [{"path": str(ref["path"]), "sha256": str(ref["sha256"]).upper()}
                for kind in ("images", "videos", "audios")
                for ref in (row.get("reference_assets") or {}).get(kind) or []
                if ref.get("selector") != "accepted_storyboard"]
    frame = row["accepted_first_frame"]
    return [{"path": str(frame["path"]), "sha256": str(frame["sha256"]).upper()}]


def _kie_preflight_path(plan_path: Path, fingerprint: str) -> Path:
    return plan_path.parent / ".kie-asset-preflight" / f"{fingerprint}.json"


def prepare_kie_assets(plan_path: Path, ec_id: str) -> dict[str, Any]:
    """Upload approved local bytes before any paid dispatch claim exists."""
    from core import gen_cli

    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    row = _job(plan, ec_id)
    if row.get("normalized_engine") not in {"wan3", "seedance2"} or not row.get("eligible"):
        raise ValueError("Kie asset preflight requires an eligible approved row")
    _verify_dispatch_inputs(row)
    assets = _kie_local_assets(row)
    urls = gen_cli.kie_mcp_asset_urls([asset["path"] for asset in assets])
    if any(not str(urls.get(asset["path"]) or "").startswith(("https://", "http://"))
           for asset in assets):
        raise ValueError("Kie asset preflight lacks a public URL")
    record = {"schema_version": "c5-kie-asset-preflight.v1", "ec_id": ec_id,
              "plan_digest": plan["digest"], "request_fingerprint": row["request_fingerprint"],
              "created_at_epoch": time.time(),
              "assets": [{**asset, "url": urls[asset["path"]]} for asset in assets]}
    atomic_json(_kie_preflight_path(path, row["request_fingerprint"]), record)
    return record


def _prepared_kie_urls(plan_path: Path, row: dict[str, Any]) -> dict[str, str] | None:
    saved_path = _kie_preflight_path(plan_path, str(row["request_fingerprint"]))
    if not saved_path.is_file():
        return None
    record = read_json(saved_path)
    plan = read_json(plan_path)
    expected = _kie_local_assets(row)
    actual = record.get("assets") or []
    if (record.get("schema_version") != "c5-kie-asset-preflight.v1" or
            record.get("ec_id") != row["ec_id"] or
            record.get("plan_digest") != plan.get("digest") or
            record.get("request_fingerprint") != row["request_fingerprint"] or
            time.time() - float(record.get("created_at_epoch") or 0) > 1800 or
            [{"path": item.get("path"), "sha256": item.get("sha256")} for item in actual] != expected or
            any(not str(item.get("url") or "").startswith(("https://", "http://")) for item in actual)):
        raise ValueError("Kie asset preflight no longer matches the exact approved request")
    return {item["path"]: item["url"] for item in actual}


def _dispatch_kie(plan_path: Path, row: dict[str, Any]) -> dict[str, Any]:
    from clients.kie_client import KieClient
    from core import finish
    from core import gen_cli

    ec_id = row["ec_id"]
    fingerprint = str(row["request_fingerprint"])
    settings = dict(row.get("settings") or {})
    duration = int(settings.get("duration_seconds", settings.get("duration")))
    engine = row["normalized_engine"]
    model = "wan/3-0-video" if engine == "wan3" else "bytedance/seedance-2"
    uploaded = _prepared_kie_urls(plan_path, row)
    if uploaded is None:
        uploaded = gen_cli.kie_mcp_asset_urls([asset["path"] for asset in _kie_local_assets(row)])
    payload = _kie_payload(row, lambda value: uploaded[value])
    client = KieClient()
    normalized = client.validate_input(payload, model=model)
    submitted = client.create_task(normalized, model=model)
    task_id = str(submitted["task_id"])
    record_submission(plan_path, ec_id, provider_task_id=task_id, provider="kie", request_fingerprint=fingerprint)
    completed = client.wait_task(task_id)
    outputs = completed.get("outputs") or []
    if not outputs:
        raise RuntimeError("Kie completed without a video output URL; reconcile the recorded task id")
    dest = Path(read_json(plan_path).get("bundle") or plan_path.parent) / "outputs" / ec_id / "video-master" / "master.mp4"
    _download(outputs[0], dest)
    contract = finish.validate_seedance_output(str(dest), expected_duration=duration, aspect_ratio="9:16")
    return _record_generated(plan_path, ec_id, dest, contract)


def _dispatch_kling(plan_path: Path, row: dict[str, Any]) -> dict[str, Any]:
    from scripts import c5_kling_cli_adapter as kling_cli
    ec_id = row["ec_id"]
    fingerprint = str(row["request_fingerprint"])
    bundle = Path(read_json(plan_path).get("bundle") or plan_path.parent)
    journal = bundle / "outputs" / ec_id / "video-master" / "kling-cli-submission.json"
    submitted = kling_cli.submit_once(
        row, journal, element_id=str(row["element"]),
        element_name=str(row["reuse_element"]),
        on_submitted=lambda generation_id, _claim: record_submission(
            plan_path, ec_id, provider_task_id=generation_id,
            provider="kling_cli", request_fingerprint=fingerprint),
    )
    return {"status": "submitted", "generation_id": submitted["generation_id"],
            "reconcile_required": True, "journal_path": str(journal)}


def claim_kling_mcp(plan_path: Path | str, ec_id: str, bundle: Path | str,
                    video_manifest: Path | str | dict[str, Any], digest: str) -> dict[str, Any]:
    """Reserve one approved Kling request for a direct Codex MCP submission."""
    path, approved = _load_and_verify_plan(plan_path, require_approved=True)
    if str(digest or "").upper() != str(approved["digest"]).upper():
        raise ValueError("direct MCP claim digest differs from approved plan")
    refresh_approved_plan(path, bundle, video_manifest)
    current = read_json(path)
    row = _job(current, ec_id)
    if row.get("normalized_engine") != "kling3_mc":
        raise ValueError("direct Kling MCP handoff requires a Kling Motion Control plan row")
    claim_dispatch(path, ec_id, worker_id="codex-kling-mcp")
    row = _job(read_json(path), ec_id)
    settings = dict(row["settings"])
    mcp_arguments = [
        {"name": "prompt", "value": str(row["prompt"]["text"])},
        {"name": "motionDirection", "value": str(settings["motionDirection"])},
        {"name": "resolution", "value": str(settings["resolution"])},
        {"name": "keepOriginalSound", "value": str(settings["keepOriginalSound"]).lower()},
        {"name": "elements", "value": json.dumps([{"id": str(row["element"]),
                                                  "bindName": str(row["reuse_element"])}])},
    ]
    return {"ec_id": ec_id, "plan_digest": current["digest"],
            "request_fingerprint": row["request_fingerprint"],
            "model": row["model"], "prompt": row["prompt"]["text"],
            "settings": settings, "mcp_arguments": mcp_arguments,
            "element_id": row["element"],
            "image_path": row["accepted_first_frame"]["path"],
            "image_sha256": row["accepted_first_frame"]["sha256"],
            "video_path": row["source_video"]["local_path"],
            "video_sha256": row["source_video"]["sha256"],
            "spend_ceiling": row["spend_ceiling"], "status": "claimed_for_direct_mcp"}


def record_kling_mcp_submission(plan_path: Path | str, ec_id: str, digest: str,
                                generation_id: str) -> dict[str, Any]:
    """Bind the ID returned by official Kling MCP before any status polling."""
    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    if str(digest or "").upper() != str(plan["digest"]).upper():
        raise ValueError("direct MCP record digest differs from approved plan")
    row = _job(plan, ec_id)
    claim = row.get("dispatch") or {}
    if (row.get("normalized_engine") != "kling3_mc" or
            claim.get("worker_id") != "codex-kling-mcp" or
            claim.get("status") not in {"claimed", "submitted"}):
        raise ValueError("Kling MCP submission lacks its exact prior claim")
    if not generation_id.strip():
        raise ValueError("Kling MCP returned no generation ID; reconcile the account before retry")
    journal = Path(plan.get("bundle") or path.parent) / "outputs" / ec_id / "video-master" / "kling-mcp-submission.json"
    if journal.is_file():
        existing = read_json(journal)
        if existing.get("generation_id") != generation_id or existing.get("request_fingerprint") != row["request_fingerprint"]:
            raise ValueError("a different Kling MCP generation is already journaled")
    dispatch = record_submission(path, ec_id, provider_task_id=generation_id,
                                 provider="kling_mcp", request_fingerprint=row["request_fingerprint"])
    record = {"schema_version": "c5-kling-mcp-submission.v1", "status": "submitted",
              "ec_id": ec_id, "request_fingerprint": row["request_fingerprint"],
              "model": row["model"], "generation_id": generation_id,
              "frame_sha256": row["accepted_first_frame"]["sha256"],
              "source_sha256": row["source_video"]["sha256"]}
    atomic_json(journal, record)
    return {"dispatch": dispatch, "journal_path": str(journal)}


def complete_kling_mcp(plan_path: Path | str, ec_id: str, digest: str,
                       generation_id: str, result_url: str) -> dict[str, Any]:
    """Save the completed official MCP result URL and validate it locally."""
    from scripts import c5_kling_cli_adapter as kling_probe

    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    if str(digest or "").upper() != str(plan["digest"]).upper():
        raise ValueError("direct MCP completion digest differs from approved plan")
    row = _job(plan, ec_id)
    dispatch = row.get("dispatch") or {}
    if (dispatch.get("provider") != "kling_mcp" or
            dispatch.get("provider_task_id") != generation_id or
            not str(result_url).startswith("https://")):
        raise ValueError("completed Kling MCP result does not match the recorded task ID or HTTPS URL")
    folder = Path(plan.get("bundle") or path.parent) / "outputs" / ec_id / "video-master"
    journal_path = folder / "kling-mcp-submission.json"
    journal = read_json(journal_path)
    if (journal.get("generation_id") != generation_id or
            journal.get("request_fingerprint") != row["request_fingerprint"]):
        raise ValueError("Kling MCP journal differs from approved request")
    prior_url = journal.get("result_url")
    if prior_url and prior_url != result_url:
        raise ValueError("a different result URL is already recorded for this task")
    output = folder / "master.mp4"
    if output.is_file() and prior_url != result_url:
        raise ValueError("existing master has no matching MCP result URL binding")
    journal.update(status="result_ready", result_url=result_url)
    atomic_json(journal_path, journal)
    if output.is_file() and journal.get("output_sha256") not in {None, file_sha256(output)}:
        raise ValueError("existing master bytes differ from recorded MCP result")
    if not output.is_file():
        kling_probe._download(result_url, output)
    contract = kling_probe._probe(output)
    expected = float(_duration(dict(row.get("settings") or {})) or 0)
    if abs(contract["duration_seconds"] - expected) > 1.25:
        raise ValueError("Kling MCP output duration differs from approved source by more than 1.25 seconds")
    journal.update(status="qa_ready", output_path=str(output),
                   output_sha256=file_sha256(output), output_contract=contract)
    atomic_json(journal_path, journal)
    return _record_generated(path, ec_id, output, contract)


def reconcile_kling(plan_path: Path | str, ec_id: str) -> dict[str, Any]:
    """Reconcile a recorded Kling generation ID without another paid submission."""
    from scripts import c5_kling_cli_adapter as kling_cli

    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    row = _job(plan, ec_id)
    if row.get("normalized_engine") != "kling3_mc":
        raise ValueError("reconciliation is only for Kling CLI jobs")
    bundle = Path(plan.get("bundle") or path.parent)
    output_dir = bundle / "outputs" / ec_id / "video-master"
    mcp_journal = output_dir / "kling-mcp-submission.json"
    journal_path = mcp_journal if mcp_journal.is_file() else output_dir / "kling-cli-submission.json"
    journal = read_json(journal_path)
    if str(journal.get("request_fingerprint") or "").upper() != str(row.get("request_fingerprint") or "").upper():
        raise ValueError("Kling journal does not match the approved request")
    generation_id = str(journal.get("generation_id") or "")
    if not generation_id:
        raise kling_cli.ReconciliationRequired("Kling generation ID is unknown; manual account reconciliation required")
    dispatch = row.get("dispatch") or {}
    recorded_id = str(dispatch.get("provider_task_id") or "")
    if recorded_id and recorded_id != generation_id:
        raise ValueError("Kling journal generation ID conflicts with the plan ledger")
    if not recorded_id:
        record_submission(path, ec_id, provider_task_id=generation_id,
                          provider="kling_cli", request_fingerprint=str(row["request_fingerprint"]))
    outcome = kling_cli.reconcile(
        journal_path, output_dir / "master.mp4",
        expected_duration=float(_duration(dict(row.get("settings") or {})) or 0),
    )
    if outcome.get("status") == "qa_ready":
        return _record_generated(path, ec_id, Path(outcome["output_path"]), outcome["output_contract"])
    return outcome


def _dispatch_one(plan_path: Path, ec_id: str, worker_id: str,
                  *, preflight_ready: bool = False) -> dict[str, Any]:
    _path, before = _load_and_verify_plan(plan_path, require_approved=True)
    row_before = _job(before, ec_id)
    engine = row_before.get("normalized_engine")
    if engine in {"wan3", "seedance2"}:
        if preflight_ready:
            try:
                prepared_urls = _prepared_kie_urls(plan_path, row_before)
            except ValueError:
                prepared_urls = None
            if prepared_urls is None:
                prepare_kie_assets(plan_path, ec_id)
        else:
            prepare_kie_assets(plan_path, ec_id)
    claim_dispatch(plan_path, ec_id, worker_id=worker_id)
    _path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    row = _job(plan, ec_id)
    engine = row.get("normalized_engine")
    if engine in {"wan3", "seedance2"}:
        from clients.reels_production_mcp_client import dispatch_c5_kie
        return dispatch_c5_kie(plan_path, ec_id)
    if engine == "kling3_mc":
        return _dispatch_kling(plan_path, row)
    raise RuntimeError(f"{engine} executor is unavailable; the locked route was not changed")


def refresh_approved_plan(plan_path: Path | str, bundle: Path | str,
                          video_manifest: Path | str | dict[str, Any]) -> dict[str, Any]:
    """Refresh only dynamic readiness while preserving the separately approved request contract."""
    with locked_plan(plan_path) as locked_path:
        path, approved = _load_and_verify_plan(locked_path, require_approved=True)
        scoped = approved.get("scope_ec_ids")
        ceilings = {str(row["ec_id"]): row["spend_ceiling"]
                    for row in approved.get("jobs") or [] if row.get("spend_ceiling")}
        fresh = build_plan(bundle, video_manifest, ec_ids=set(scoped) if scoped else None,
                           spend_ceiling_by_ec=ceilings)
        if str(fresh.get("digest") or "").upper() != str(approved.get("digest") or "").upper():
            raise ValueError("video manifest changed after approval; create and approve a fresh plan")
        old_by_id = {str(row.get("ec_id") or row.get("id")): row for row in approved.get("jobs") or []}
        for row in fresh.get("jobs") or []:
            old = old_by_id.get(str(row.get("ec_id"))) or {}
            dispatch = dict(old.get("dispatch") or {})
            if dispatch:
                row["dispatch"] = dispatch
                row["eligible"] = False
                row["status"] = str(old.get("status") or dispatch.get("status") or "claimed")
        fresh["dispatch_ready"] = [row for row in fresh.get("jobs") or [] if row.get("eligible")]
        fresh["status"] = "approved"
        fresh["approval"] = approved.get("approval")
        if fresh != approved:
            atomic_json(path, fresh)
        return fresh


def _execution_caps(plan: dict[str, Any]) -> dict[str, int]:
    raw = plan.get("provider_caps") or {}
    if any(key in raw for key in DEFAULT_PROVIDER_CAPS):
        return {key: max(1, int(raw.get(key, default))) for key, default in DEFAULT_PROVIDER_CAPS.items()}
    # Engine-facing manifests share WAN + Seedance under one Kie account cap.
    kie = max(int(raw.get("wan3", 1)), int(raw.get("seedance2", 1)))
    return {
        "kie_video": max(1, min(kie, 3)),
        "kling_mc": max(1, int(raw.get("kling3_mc", 2))),
        "aio_scail2": max(1, int(raw.get("scail2", 1))),
    }


def _occupied_provider_slots(plan: dict[str, Any], active_ids: set[str],
                             caps: dict[str, int]) -> dict[str, int]:
    """Count submitted provider jobs until reconciliation, not only submit workers."""
    occupied = {group: set() for group in caps}
    for row in plan.get("jobs") or []:
        ec_id = str(row.get("ec_id") or row.get("id") or "")
        group = str(row.get("provider_group") or "")
        if group not in occupied:
            continue
        dispatch = row.get("dispatch") or {}
        if ec_id in active_ids or (str(row.get("status") or "") in {"claimed", "submitted"}
                                and str(dispatch.get("status") or "") in {"claimed", "submitted"}):
            occupied[group].add(ec_id)
    return {group: len(ids) for group, ids in occupied.items()}


def execute_ready(plan_path: Path | str, *, digest: str,
                  adapters: dict[str, Callable[[Path, dict[str, Any]], dict[str, Any]]] | None = None) -> dict[str, Any]:
    """Execute the currently-ready wave.  Callers use ``--watch`` for continuous rolling release."""
    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    if str(digest or "").upper() != str(plan["digest"]).upper():
        raise ValueError("execute digest does not match the approved video plan")
    ready = [row for row in plan.get("jobs") or [] if row.get("eligible")]
    caps = _execution_caps(plan)
    adapters = adapters or {}
    pools: dict[str, ThreadPoolExecutor] = {}
    futures: dict[Future, str] = {}
    try:
        for row in ready:
            group = str(row.get("provider_group") or "unknown")
            pool = pools.setdefault(group, ThreadPoolExecutor(max_workers=caps.get(group, 1), thread_name_prefix=f"c5-video-{group}"))
            adapter = adapters.get(str(row.get("normalized_engine")))
            if adapter:
                futures[pool.submit(adapter, path, row)] = row["ec_id"]
            else:
                futures[pool.submit(_dispatch_one, path, row["ec_id"], f"commander-{group}")] = row["ec_id"]
        results = []
        for future in futures:
            ec_id = futures[future]
            try:
                results.append({"ec_id": ec_id, "ok": True, "result": future.result()})
            except Exception as exc:
                results.append({"ec_id": ec_id, "ok": False, "error": str(exc)[:240]})
        return {"status": "completed_wave", "provider_calls": len(futures), "results": results, "provider_caps": caps}
    finally:
        for pool in pools.values():
            pool.shutdown(wait=True)


def execute_rolling(plan_path: Path | str, *, digest: str, bundle: Path | str,
                    video_manifest: Path | str | dict[str, Any], watch: bool = True,
                    poll_seconds: float = 1.0, timeout_seconds: int = 3600,
                    stop_event: threading.Event | None = None,
                    skip_groups: set[str] | None = None) -> dict[str, Any]:
    """Continuously release newly accepted ECs without waiting for a batch-wide image barrier."""
    path, plan = _load_and_verify_plan(plan_path, require_approved=True)
    if str(digest or "").upper() != str(plan["digest"]).upper():
        raise ValueError("execute digest does not match the approved video plan")
    caps = _execution_caps(plan)
    pools = {
        group: ThreadPoolExecutor(max_workers=cap, thread_name_prefix=f"c5-video-{group}")
        for group, cap in caps.items()
    }
    preflight_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="c5-kie-preflight")
    preparing: dict[Future, str] = {}
    prepared: set[str] = set()
    active: dict[Future, tuple[str, str]] = {}
    failed_in_run: set[str] = set()
    results: list[dict[str, Any]] = []
    calls = 0
    started = time.monotonic()
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            current = refresh_approved_plan(path, bundle, video_manifest)
            active_ids = {ec_id for ec_id, _group in active.values()}
            preparing_ids = set(preparing.values())
            active_by_group = _occupied_provider_slots(current, active_ids, caps)
            for row in current.get("jobs") or []:
                ec_id = str(row.get("ec_id"))
                group = str(row.get("provider_group") or "")
                if (not row.get("eligible") or ec_id in active_ids or ec_id in failed_in_run
                        or group not in pools
                        or group in (skip_groups or set())):
                    continue
                kie = row.get("normalized_engine") in {"wan3", "seedance2"}
                if kie and ec_id not in prepared:
                    if ec_id not in preparing_ids:
                        preparing[preflight_pool.submit(prepare_kie_assets, path, ec_id)] = ec_id
                        preparing_ids.add(ec_id)
                    continue
                if active_by_group.get(group, 0) >= caps[group]:
                    continue
                future = pools[group].submit(_dispatch_one, path, ec_id,
                                             f"commander-{group}", preflight_ready=kie)
                active[future] = (ec_id, group)
                active_by_group[group] = active_by_group.get(group, 0) + 1
                calls += 1

            if active or preparing:
                done, _pending = wait(
                    [*active, *preparing], timeout=max(0.1, float(poll_seconds)),
                    return_when=FIRST_COMPLETED,
                )
                for future in done:
                    if future in preparing:
                        ec_id = preparing.pop(future)
                        try:
                            future.result()
                            prepared.add(ec_id)
                        except Exception as exc:
                            failed_in_run.add(ec_id)
                            results.append({"ec_id": ec_id, "ok": False,
                                            "stage": "asset_preflight", "error": str(exc)[:240]})
                        continue
                    ec_id, _group = active.pop(future)
                    try:
                        results.append({"ec_id": ec_id, "ok": True, "result": future.result()})
                    except Exception as exc:
                        failed_in_run.add(ec_id)
                        results.append({"ec_id": ec_id, "ok": False, "error": str(exc)[:240]})
            elif not watch:
                break
            else:
                rows = current.get("jobs") or []
                # A blocked row may become ready when its first-frame QA arrives.
                # The batch watcher must remain alive for that dependency release.
                terminal = all(str(row.get("status")) in {"qa_ready", "accepted"}
                               or str(row.get("ec_id")) in failed_in_run for row in rows)
                if terminal:
                    break
                time.sleep(max(0.1, float(poll_seconds)))

            if timeout_seconds > 0 and time.monotonic() - started >= timeout_seconds:
                break
        final_plan = read_json(path)
        still_in_flight = any(str(row.get("status") or "") in {"claimed", "submitted"}
                              for row in final_plan.get("jobs") or [])
        ready_handoff = any(row.get("eligible") and row.get("provider_group") in (skip_groups or set())
                            for row in final_plan.get("jobs") or [])
        return {
            "status": ("needs_attention" if failed_in_run and not active and not preparing and not still_in_flight else
                       "direct_mcp_handoff_ready" if ready_handoff else
                       "rolling_complete" if not active and not preparing and not still_in_flight else "rolling_timeout"),
            "provider_calls": calls, "provider_caps": caps, "results": results,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    finally:
        preflight_pool.shutdown(wait=True)
        for pool in pools.values():
            pool.shutdown(wait=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--manifest", "--video-manifest", dest="manifest", required=True, type=Path)
    parser.add_argument("--write-plan", type=Path)
    parser.add_argument("--ec-id", action="append", dest="ec_ids",
                        help="Build a standalone plan for this EC; repeat for a small approved subset")
    parser.add_argument("--approve-plan", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--actor", default="operator")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--reconcile-kling", metavar="EC_ID")
    parser.add_argument("--claim-kling-mcp", metavar="EC_ID")
    parser.add_argument("--record-kling-mcp", metavar="EC_ID")
    parser.add_argument("--complete-kling-mcp", metavar="EC_ID")
    parser.add_argument("--generation-id")
    parser.add_argument("--result-url")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=int, default=3600)
    args = parser.parse_args(argv)

    if args.claim_kling_mcp:
        if not args.plan or not args.digest:
            raise SystemExit("--claim-kling-mcp requires --plan and --digest")
        print(json.dumps(claim_kling_mcp(args.plan, args.claim_kling_mcp, args.bundle,
                                        args.manifest, args.digest), indent=2, ensure_ascii=False))
        return 0
    if args.record_kling_mcp:
        if not args.plan or not args.digest or not args.generation_id:
            raise SystemExit("--record-kling-mcp requires --plan, --digest and --generation-id")
        print(json.dumps(record_kling_mcp_submission(args.plan, args.record_kling_mcp,
                                                     args.digest, args.generation_id), indent=2, ensure_ascii=False))
        return 0
    if args.complete_kling_mcp:
        if not args.plan or not args.digest or not args.generation_id or not args.result_url:
            raise SystemExit("--complete-kling-mcp requires --plan, --digest, --generation-id and --result-url")
        print(json.dumps(complete_kling_mcp(args.plan, args.complete_kling_mcp, args.digest,
                                            args.generation_id, args.result_url), indent=2, ensure_ascii=False))
        return 0

    if args.reconcile_kling:
        if not args.plan:
            raise SystemExit("--reconcile-kling requires --plan")
        print(json.dumps(reconcile_kling(args.plan, args.reconcile_kling), indent=2, ensure_ascii=False))
        return 0
    if args.approve_plan:
        if not args.digest:
            raise SystemExit("--approve-plan requires --digest")
        approved = approve_plan_file(args.approve_plan, args.digest, actor=args.actor)
        print(json.dumps(approved, indent=2, ensure_ascii=False))
        return 0
    if args.execute:
        if not args.plan or not args.digest:
            raise SystemExit("--execute requires --plan and --digest")
        result = execute_rolling(
            args.plan, digest=args.digest, bundle=args.bundle,
            video_manifest=args.manifest, watch=args.watch,
            poll_seconds=args.poll_seconds, timeout_seconds=args.timeout_seconds,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    plan = build_plan(args.bundle, args.manifest,
                      ec_ids=set(args.ec_ids) if args.ec_ids else None)
    if args.write_plan:
        plan["status"] = "awaiting_approval"
        atomic_json(args.write_plan.resolve(), plan)
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
