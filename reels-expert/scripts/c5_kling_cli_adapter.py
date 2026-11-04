"""Submit/reconcile one approved C5 Kling Motion Control master via the official CLI.

This module never creates approval. The caller must first verify and claim an
immutable C5 video plan. A durable local journal is created *before* invoking
the credit-bearing command; an ambiguous invocation is never submitted again.
Provider completion yields a QA-ready master, not an accepted Reel.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Callable
import urllib.request


MODEL = "kling-video-v3_0"
RESOLUTION = "1080p"
MOTION_DIRECTION = "motion_direction"
MIN_VIDEO_BYTES = 50_000


class ReconciliationRequired(RuntimeError):
    """Submission might have spent credits; never submit it again automatically."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _read(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"journal is not an object: {path}")
    return value


def _default_run(command: list[str], *, timeout: int = 90) -> subprocess.CompletedProcess[str]:
    argv = list(command)
    if os.name == "nt" and argv and argv[0] == "kling":
        # npm's kling.cmd shim is parsed by cmd.exe; invoking its Node entrypoint
        # directly keeps the <<<element>>> argument literal and avoids shell quoting.
        shim = shutil.which("kling.cmd")
        node = shutil.which("node.exe")
        entrypoint = (Path(shim).parent / "node_modules/@klingai/cli-global/dist/cli.js") if shim else None
        if not node or not entrypoint or not entrypoint.is_file():
            raise FileNotFoundError("installed Kling CLI Node entrypoint is unavailable")
        argv = [node, str(entrypoint), *argv[1:]]
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, check=False)


def _cli_json(command: list[str], run: Callable[..., Any], *, timeout: int = 90) -> dict[str, Any]:
    completed = run(command, timeout=timeout)
    if completed.returncode != 0:
        raise RuntimeError(f"Kling CLI command failed ({command[1]}): "
                           f"{str(completed.stderr or completed.stdout).strip()[:500]}")
    try:
        result = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Kling CLI returned non-JSON output ({command[1]})") from exc
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError(f"Kling CLI rejected {command[1]}: "
                           f"{str(result.get('message') if isinstance(result, dict) else result)[:500]}")
    return result


def _body(result: dict[str, Any]) -> dict[str, Any]:
    body = result.get("body")
    if not isinstance(body, dict):
        raise ValueError("Kling CLI response has no body object")
    return body


def preflight(element_id: str, *, element_name: str = "scarlett_1",
              run: Callable[..., Any] = _default_run) -> dict[str, Any]:
    """Read-only live model, Character element, and balance verification."""
    if not str(element_id).isdigit():
        raise ValueError("approved Kling Character element ID must be numeric")
    declaration = _body(_cli_json(["kling", "who_am_i"], run))
    models = (((declaration.get("availableModels") or {}).get("motion_control") or {}).get("models") or [])
    model = next((item for item in models if item.get("model") == MODEL), None)
    if not model:
        raise ValueError(f"live Kling CLI does not declare {MODEL} Motion Control")
    arguments = {item.get("name"): item for item in model.get("arguments") or []}
    for name, value in (("motionDirection", MOTION_DIRECTION),
                        ("resolution", RESOLUTION), ("keepOriginalSound", "true")):
        if value not in (arguments.get(name) or {}).get("allowedValues", []):
            raise ValueError(f"live Kling {MODEL} does not declare {name}={value}")
    if int((arguments.get("elements") or {}).get("maxItems") or 0) < 1:
        raise ValueError("live Kling 3.0 MC does not permit a saved element")
    inputs = {item.get("name"): item for item in model.get("inputs") or []}
    if "image" not in inputs or "video" not in inputs:
        raise ValueError("live Kling MC image/video inputs changed")
    element = _body(_cli_json(["kling", "element_get", str(element_id)], run))
    if str(element.get("id")) != str(element_id) or element.get("name") != element_name:
        raise ValueError("approved Kling element ID/name binding changed")
    if "Characters" not in (element.get("tags") or []):
        raise ValueError("approved Kling element is not tagged Characters")
    account = _body(_cli_json(["kling", "account"], run))
    credits = account.get("availableRemainCredits")
    if not isinstance(credits, (int, float)) or credits < 0:
        raise ValueError("Kling credit balance is unavailable")
    return {"model": MODEL, "element_id": str(element_id), "element_name": element_name,
            "available_credits": credits}


def build_request(row: dict[str, Any], *, element_id: str,
                  element_name: str = "scarlett_1") -> dict[str, Any]:
    """Verify the approved row's bytes and produce exact CLI argv (without executing it)."""
    if row.get("normalized_engine") != "kling3_mc" or row.get("method") != "driving_video":
        raise ValueError("approved row is not a Kling 3.0 Motion Control driving-video job")
    fingerprint = str(row.get("request_fingerprint") or "")
    if len(fingerprint) != 64 or any(c not in "0123456789abcdefABCDEF" for c in fingerprint):
        raise ValueError("approved request fingerprint is missing or malformed")
    if str(row.get("reuse_element") or row.get("element") or "") != element_name:
        raise ValueError("approved job element name differs from the live saved Character")
    if not str(element_id).isdigit():
        raise ValueError("approved Kling Character element ID must be numeric")
    settings = dict(row.get("settings") or {})
    for key, expected in (("resolution", RESOLUTION), ("motionDirection", MOTION_DIRECTION),
                          ("keepOriginalSound", True)):
        if key in settings and str(settings[key]).lower() != str(expected).lower():
            raise ValueError(f"approved Kling setting {key} conflicts with locked C5 contract")
    marker = f"<<<{element_id}>>>"
    prompt = row.get("prompt") or {}
    prompt_text = str(prompt.get("text") or "") if isinstance(prompt, dict) else str(prompt)
    if prompt_text.strip() not in {"", marker}:
        raise ValueError("Kling MC prompt must contain only the locked saved-element marker")
    frame_record = row.get("accepted_first_frame") or {}
    source_record = row.get("source_video") or {}
    resources = []
    for name, record, path_key in (("accepted_first_frame", frame_record, "path"),
                                   ("source_video", source_record, "local_path")):
        path = Path(str(record.get(path_key) or "")).expanduser().resolve()
        expected = str(record.get("sha256") or "").upper()
        if not path.is_file() or len(expected) != 64 or _sha256(path) != expected:
            raise ValueError(f"{name} bytes differ from approved hash")
        resources.append((path, expected))
    frame, frame_hash = resources[0]
    source, source_hash = resources[1]
    argv = ["kling", "motion_control", "--model", MODEL, "--image", str(frame),
            "--video", str(source), "--motionDirection", MOTION_DIRECTION,
            "--resolution", RESOLUTION, "--keepOriginalSound", "true",
            "--elements", json.dumps([{"id": str(element_id), "bindName": element_name}],
                                     separators=(",", ":")), "--poll", "0", marker]
    return {"ec_id": str(row.get("ec_id") or ""), "request_fingerprint": fingerprint.upper(),
            "element_id": str(element_id), "element_name": element_name, "model": MODEL,
            "frame_sha256": frame_hash, "source_sha256": source_hash, "argv": argv}


def submit_once(row: dict[str, Any], journal_path: Path | str, *, element_id: str,
                element_name: str = "scarlett_1", run: Callable[..., Any] = _default_run,
                on_submitted: Callable[[str, dict[str, Any]], Any] | None = None) -> dict[str, Any]:
    """Submit exactly once. Existing/ambiguous journals are never replayed."""
    request = build_request(row, element_id=element_id, element_name=element_name)
    live = preflight(element_id, element_name=element_name, run=run)
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    claim = {"schema_version": "c5-kling-cli-submission.v1", "status": "invoking",
             "ec_id": request["ec_id"], "request_fingerprint": request["request_fingerprint"],
             "model": MODEL, "element_id": str(element_id), "element_name": element_name,
             "frame_sha256": request["frame_sha256"], "source_sha256": request["source_sha256"],
             "available_credits_before_submit": live["available_credits"]}
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(claim, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise ReconciliationRequired(f"Kling submission journal already exists: {path}") from exc
    try:
        response = _cli_json(request["argv"], run, timeout=180)
        body = _body(response)
        generation_id = str(body.get("generationId") or "").strip()
        if not generation_id:
            raise ValueError("Kling response did not contain generationId")
        claim.update({"status": "submitted", "generation_id": generation_id,
                      "credits_consumed": body.get("creditsConsumed")})
        _atomic_json(path, claim)
    except Exception as exc:
        claim.update({"status": "submission_unknown", "error": str(exc)[:500]})
        _atomic_json(path, claim)
        raise ReconciliationRequired(
            f"Kling invocation is ambiguous; inspect journal and account history, never auto-resubmit: {path}"
        ) from exc
    if on_submitted:
        # If the caller's plan update fails, the generation ID remains recoverable
        # in the journal. The caller must reconcile, not submit again.
        on_submitted(generation_id, claim)
    return claim


def _probe(path: Path, *, run: Callable[..., Any] = _default_run) -> dict[str, Any]:
    response = _cli_json_ffprobe(path, run)
    stream = next((s for s in response.get("streams") or [] if s.get("codec_type") == "video"), None)
    if not stream:
        raise ValueError("downloaded Kling result has no video stream")
    width, height = int(stream["width"]), int(stream["height"])
    duration = float((response.get("format") or {}).get("duration") or stream.get("duration") or 0)
    if width <= 0 or height <= 0 or abs(width / height - 9 / 16) > 0.005:
        raise ValueError(f"Kling result is not 9:16 ({width}x{height})")
    if duration <= 0:
        raise ValueError("downloaded Kling result has no valid duration")
    return {"width": width, "height": height, "duration_seconds": duration}


def _cli_json_ffprobe(path: Path, run: Callable[..., Any]) -> dict[str, Any]:
    response = run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                    "-of", "json", str(path)], timeout=60)
    if response.returncode:
        raise ValueError(f"ffprobe failed: {str(response.stderr).strip()[:300]}")
    try:
        data = json.loads(response.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("ffprobe returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("ffprobe returned invalid JSON object")
    return data


def _download(url: str, dest: Path) -> None:
    if not url.startswith("https://"):
        raise ValueError("Kling result URL must use HTTPS")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response, part.open("wb") as handle:
            while block := response.read(1024 * 1024):
                handle.write(block)
        if part.stat().st_size < MIN_VIDEO_BYTES:
            raise ValueError("Kling result is too small to be a usable video")
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)


def reconcile(journal_path: Path | str, output_path: Path | str, *,
              expected_duration: float, run: Callable[..., Any] = _default_run,
              downloader: Callable[[str, Path], None] = _download,
              prefer_no_watermark: bool = True) -> dict[str, Any]:
    """Query the journaled ID; download and validate only its successful result."""
    path = Path(journal_path)
    journal = _read(path)
    generation_id = str(journal.get("generation_id") or "")
    if not generation_id:
        raise ReconciliationRequired("journal has no generationId; manual account reconciliation required")
    if journal.get("status") == "qa_ready":
        output = Path(str(journal.get("output_path") or ""))
        if output.is_file() and _sha256(output) == journal.get("output_sha256"):
            return journal
    response = _body(_cli_json(["kling", "query_tasks", generation_id], run))
    returned_id = response.get("generationId") or response.get("generation_id")
    if returned_id and str(returned_id) != generation_id:
        raise ReconciliationRequired("query_tasks returned a different generationId")
    status = str(response.get("status") or "").lower()
    if status in {"queued", "queuing", "submitted", "running", "generating", "processing", "pending", "waiting"}:
        journal["status"] = status
        _atomic_json(path, journal)
        return journal
    if status in {"failed", "cancelled", "canceled", "error"}:
        journal.update({"status": "provider_failed", "provider_error": response.get("message") or response.get("error")})
        _atomic_json(path, journal)
        return journal
    if status not in {"completed", "succeed", "succeeded", "success"}:
        raise ReconciliationRequired(f"unrecognized Kling task status {status!r}; do not resubmit")
    works = response.get("works") or []
    if not works or not isinstance(works[0], dict):
        raise ReconciliationRequired("Kling task completed without works[].url")
    work = works[0]
    url = (work.get("urlWithoutWatermark") if prefer_no_watermark else None) or work.get("url")
    if not url:
        raise ReconciliationRequired("Kling task completed without a downloadable work URL")
    output = Path(output_path)
    if output.exists() and journal.get("output_sha256") != _sha256(output):
        raise ReconciliationRequired("output path already exists with unbound bytes; do not overwrite")
    if not output.exists():
        downloader(str(url), output)
    contract = _probe(output, run=run)
    if abs(contract["duration_seconds"] - float(expected_duration)) > 1.25:
        raise ValueError("Kling output duration differs from approved source by more than 1.25 seconds")
    journal.update({"status": "qa_ready", "output_path": str(output),
                    "output_sha256": _sha256(output), "output_contract": contract,
                    "result_url": str(url)})
    _atomic_json(path, journal)
    return journal
