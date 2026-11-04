#!/usr/bin/env python3
"""Submit or reconcile exactly one approved HOUSE_B clean-plate request."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clients.kie_client import GPT_IMAGE_EDIT_MODEL, KieClient
from core import gen_cli
from scripts.run_c5_composite_test import download, validate_output_contract


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--reconcile", action="store_true")
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    request_path = bundle / ".preflight" / "HOUSE-B-CLEAN-PLATE-REQUEST.json"
    source = bundle / "inputs" / "HOUSE_B-source.jpg"
    record_path = bundle / "outputs" / "HOUSE_B" / "clean-plate" / "attempt-01.json"
    output_path = record_path.with_suffix(".png")
    claim_path = bundle / ".dispatch-claims" / "HOUSE_B-clean-plate-attempt-01.json"

    request = json.loads(request_path.read_text(encoding="utf-8"))
    expected = request["input_images"][0]["sha256"].upper()
    if request.get("schema_version") != "c5-clean-plate-request.v1":
        raise SystemExit("unexpected clean-plate request schema")
    if request.get("model") != GPT_IMAGE_EDIT_MODEL:
        raise SystemExit("unexpected clean-plate model")
    if request.get("settings") != {
        "resolution": "2K", "aspect_ratio": "9:16", "background": "opaque", "output_count": 1
    }:
        raise SystemExit("unexpected clean-plate settings")
    if not source.is_file() or digest(source) != expected:
        raise SystemExit("HOUSE_B source is missing or differs from the approved bytes")
    if not request.get("prompt") or len(request["input_images"]) != 1:
        raise SystemExit("clean-plate request requires exactly one input and a prompt")
    if not args.dry_run and not request.get("paid_generation_authorized"):
        raise SystemExit("clean-plate paid generation has not been approved")

    material = {
        "model": request["model"],
        "source_sha256": expected,
        "prompt_sha256": hashlib.sha256(request["prompt"].encode("utf-8")).hexdigest().upper(),
        "settings": request["settings"],
    }
    fingerprint = hashlib.sha256(json.dumps(
        material, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest().upper()
    if args.dry_run:
        print(json.dumps({
            "status": "dry_run", "provider_calls": 0, "request_fingerprint": fingerprint,
            "approved": bool(request.get("paid_generation_authorized")),
            "model": request["model"], "settings": request["settings"],
            "input_sha256": expected, "prompt_sha256": material["prompt_sha256"],
        }, indent=2))
        return 0

    if args.reconcile:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("request_fingerprint") != fingerprint or not record.get("task_id"):
            raise SystemExit("no matching submitted Kie task to reconcile")
        task_id = record["task_id"]
    else:
        if record_path.exists() or claim_path.exists():
            raise SystemExit("clean-plate attempt already recorded; reconcile rather than resubmit")
        claim_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(claim_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"fingerprint": fingerprint, "status": "claimed", "at": now()}, handle)
        record = {
            "schema_version": "c5-clean-plate-attempt.v1", "status": "submitting",
            "request_fingerprint": fingerprint, "source_sha256": expected,
            "prompt_sha256": material["prompt_sha256"], "model": request["model"],
            "settings": request["settings"], "created_at": now(),
        }
        write_json(record_path, record)
        try:
            input_url = gen_cli.kie_asset_url(str(source))
            payload = gen_cli.image_edit_payload(
                GPT_IMAGE_EDIT_MODEL, request["prompt"], [input_url], purpose="reel",
                resolution="2K", aspect_ratio="9:16", background="opaque",
            )
            task_id = KieClient().create_task(payload, model=GPT_IMAGE_EDIT_MODEL)["task_id"]
            record.update({"status": "submitted", "task_id": task_id, "submitted_at": now()})
            write_json(record_path, record)
            write_json(claim_path, {"fingerprint": fingerprint, "status": "submitted", "task_id": task_id})
        except Exception as exc:
            record.update({"status": "submission_uncertain", "error": str(exc)[:500]})
            write_json(record_path, record)
            raise

    try:
        completed = KieClient().wait_task(task_id)
        urls = completed.get("outputs") or []
        if not urls:
            raise RuntimeError("Kie reported success without an image URL")
        download(urls[0], output_path)
        contract = validate_output_contract(output_path)
        record.update({
            "status": "generated_awaiting_visual_qa", "output_path": str(output_path),
            "output_sha256": digest(output_path), "output_contract": contract,
            "provider_url": urls[0], "completed_at": now(),
        })
        write_json(record_path, record)
        write_json(claim_path, {"fingerprint": fingerprint, "status": "generated", "task_id": task_id})
        print(json.dumps({
            "status": record["status"], "task_id": task_id,
            "output_path": str(output_path), "output_sha256": record["output_sha256"],
            "provider_url": urls[0], "output_contract": contract,
        }, indent=2))
        return 0
    except Exception as exc:
        record.update({"status": "reconciliation_required", "error": str(exc)[:500], "updated_at": now()})
        write_json(record_path, record)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
