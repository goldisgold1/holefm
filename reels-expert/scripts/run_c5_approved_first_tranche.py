#!/usr/bin/env python3
"""Run only the two hash-attested, operator-approved C5 first-frame attempts."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clients.kie_client import KieClient
from core import gen_cli
from scripts.run_c5_composite_test import (
    MODEL, PROMPT, download, request_fingerprint, sha256, validate_output_contract,
)

ALLOWED = ("EC09", "EC13")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def inspect(bundle: Path) -> list[dict]:
    manifest_file = bundle / "runtime-manifest.json"
    record_file = bundle / ".preflight" / "approved-assets.json"
    attestation = json.loads((bundle / ".preflight" / "first-tranche-attestation.json").read_text(encoding="utf-8"))
    paid = json.loads((bundle / ".preflight" / "paid-requests.json").read_text(encoding="utf-8"))
    record = json.loads(record_file.read_text(encoding="utf-8"))
    if attestation.get("schema_version") != "c5-first-tranche-asset-attestation.v1":
        raise SystemExit("missing exact local preflight attestation")
    if sha256(manifest_file) != attestation.get("runtime_manifest_sha256"):
        raise SystemExit("runtime manifest differs from preflight attestation")
    if sha256(record_file) != attestation.get("approved_assets_sha256"):
        raise SystemExit("asset approval record differs from preflight attestation")
    if paid.get("schema_version") != "c5-paid-requests.v1" or paid.get("status") != "operator_approved":
        raise SystemExit("exact paid-request approval is missing")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    by_id = {row["id"]: row for row in manifest["jobs"]}
    rows = []
    for ec_id in ALLOWED:
        job = by_id[ec_id]
        if (record.get("qualification_holds") or {}).get(ec_id):
            raise SystemExit(f"qualification hold now blocks {ec_id}")
        inputs = [
            bundle / manifest["character"]["identity_images"][0],
            bundle / job["first_frame"],
            bundle / job["outfit"],
            bundle / job["background"],
        ]
        expected = attestation["jobs"][ec_id]
        keys = ("identity_sha256", "source_frame_sha256", "outfit_sha256", "background_sha256")
        if any(not path.is_file() or sha256(path) != expected[key] for path, key in zip(inputs, keys)):
            raise SystemExit(f"{ec_id} staged asset differs from locally approved bytes")
        fingerprint, input_rows = request_fingerprint(ec_id, 1, inputs)
        if fingerprint != expected["request_fingerprint"]:
            raise SystemExit(f"{ec_id} prompt/settings/reference fingerprint differs from approval")
        if fingerprint not in paid.get("request_fingerprints", []):
            raise SystemExit(f"{ec_id} exact request fingerprint is not paid-approved")
        rows.append({"ec_id": ec_id, "inputs": inputs, "input_rows": input_rows, "fingerprint": fingerprint})
    return rows


def run_one(bundle: Path, row: dict, reconcile: bool) -> dict:
    ec_id = row["ec_id"]
    folder = bundle / "outputs" / ec_id / "composite-tranche-2026-09-23"
    record_path = folder / "attempt-01.json"
    image_path = folder / "attempt-01.png"
    claim_path = bundle / ".dispatch-claims" / f"{row['fingerprint']}.json"
    if reconcile:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("request_fingerprint") != row["fingerprint"] or not record.get("task_id"):
            raise RuntimeError(f"{ec_id} has no matching task ID to reconcile")
        task_id = record["task_id"]
    else:
        if record_path.exists() or claim_path.exists():
            raise RuntimeError(f"{ec_id} already has a claimed attempt; reconcile it")
        claim_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(claim_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"job": ec_id, "fingerprint": row["fingerprint"], "status": "claimed"}, handle)
        record = {
            "schema_version": "c5-approved-composite-attempt.v1",
            "job": ec_id, "status": "submitting", "provider": "kie", "model": MODEL,
            "request_fingerprint": row["fingerprint"], "prompt": PROMPT,
            "inputs": row["input_rows"],
            "settings": {"resolution": "2K", "aspect_ratio": "9:16", "background": "opaque"},
            "created_at": now(),
        }
        write_json(record_path, record)
        try:
            urls = [gen_cli.kie_asset_url(str(path)) for path in row["inputs"]]
            payload = gen_cli.image_edit_payload(
                MODEL, PROMPT, urls, purpose="reel",
                resolution="2K", aspect_ratio="9:16", background="opaque",
            )
            task_id = KieClient().create_task(payload, model=MODEL)["task_id"]
            record.update({"status": "submitted", "task_id": task_id, "submitted_at": now()})
            write_json(record_path, record)
            write_json(claim_path, {"job": ec_id, "fingerprint": row["fingerprint"],
                                    "status": "submitted", "task_id": task_id})
        except Exception as exc:
            record.update({"status": "submission_uncertain", "error": str(exc)[:500]})
            write_json(record_path, record)
            raise
    try:
        result = KieClient().wait_task(task_id)
        output_urls = result.get("outputs") or []
        if not output_urls:
            raise RuntimeError("Kie reported success without an image URL")
        download(output_urls[0], image_path)
        contract = validate_output_contract(image_path)
        record.update({"status": "generated_awaiting_visual_qa", "output_path": str(image_path),
                       "output_sha256": sha256(image_path), "output_contract": contract,
                       "provider_url": output_urls[0], "completed_at": now()})
        write_json(record_path, record)
        write_json(claim_path, {"job": ec_id, "fingerprint": row["fingerprint"],
                                "status": "generated", "task_id": task_id})
        return {"job": ec_id, "status": record["status"], "task_id": task_id,
                "output_path": str(image_path), "provider_url": output_urls[0],
                "output_sha256": record["output_sha256"], "output_contract": contract}
    except Exception as exc:
        record.update({"status": "reconciliation_required", "error": str(exc)[:500], "updated_at": now()})
        write_json(record_path, record)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--reconcile", action="store_true")
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    rows = inspect(bundle)
    if args.dry_run:
        print(json.dumps({"status": "dry_run", "provider_calls": 0, "model": MODEL,
                          "settings": {"resolution": "2K", "aspect_ratio": "9:16", "background": "opaque"},
                          "jobs": [{"job": row["ec_id"], "request_fingerprint": row["fingerprint"]}
                                   for row in rows], "provider_concurrency": 2}, indent=2))
        return 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(run_one, bundle, row, args.reconcile): row["ec_id"] for row in rows}
        results = []
        failed = False
        for future in concurrent.futures.as_completed(futures):
            ec_id = futures[future]
            try:
                item = future.result()
                print(json.dumps(item), flush=True)
                results.append(item)
            except Exception as exc:
                failed = True
                print(json.dumps({"job": ec_id, "status": "needs_reconciliation",
                                  "error": str(exc)[:500]}), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
