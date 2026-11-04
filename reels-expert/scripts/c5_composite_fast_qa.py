#!/usr/bin/env python3
"""Record two-check composite QA and optionally run the single allowed Grok correction."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
GROK_MODEL = "x-ai/grok-imagine-image-quality/edit"
GROK_PROMPT = "increase her breast size"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def resolve_output(bundle: Path, raw: str) -> Path:
    path = Path(raw)
    if path.is_file():
        return path
    if "outputs" in path.parts:
        candidate = bundle / "outputs" / Path(*path.parts[path.parts.index("outputs") + 1:])
        if candidate.is_file():
            return candidate
    candidate = bundle / path
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(raw)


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--job", required=True)
    parser.add_argument("--identity", choices=("pass", "fail", "uncertain"), required=True)
    parser.add_argument("--breast-size", choices=("match", "smaller", "larger", "uncertain"), required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--run-grok", action="store_true",
                        help="Spend for the one allowed Grok correction; valid only for identity=pass and breast-size=smaller.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    test_dir = bundle / "outputs" / args.job / "composite-test"
    composite_ledger = test_dir / "composite-test.json"
    if not composite_ledger.is_file():
        raise SystemExit(f"missing composite ledger: {composite_ledger}")
    composite = json.loads(composite_ledger.read_text(encoding="utf-8"))
    if composite.get("status") != "generated":
        raise SystemExit("composite is not generated")
    source = resolve_output(bundle, str(composite["output_path"]))
    if sha256(source) != str(composite.get("output_sha256", "")).upper():
        raise SystemExit("composite output hash mismatch")

    if args.identity == "fail":
        decision = "retry_composite"
    elif args.identity != "pass" or args.breast_size in {"larger", "uncertain"}:
        decision = "operator_review"
    elif args.breast_size == "smaller":
        decision = "grok_once"
    else:
        decision = "accept"

    qa = {
        "schema_version": "1.0",
        "job": args.job,
        "output_path": str(source),
        "output_sha256": sha256(source),
        "identity_match": args.identity,
        "breast_size_match": args.breast_size,
        "needs_breast_enhancement": decision == "grok_once",
        "decision": decision,
        "notes": args.notes,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    if args.dry_run:
        print(json.dumps({"qa": qa, "provider_calls": 0}, indent=2, ensure_ascii=False))
        return 0
    atomic_json(test_dir / "fast-qa.json", qa)

    if not args.run_grok:
        print(json.dumps({"qa": qa, "provider_calls": 0}, indent=2, ensure_ascii=False))
        return 0
    if decision != "grok_once":
        raise SystemExit("--run-grok requires identity=pass and breast-size=smaller")

    grok_ledger_path = test_dir / "grok-breast-fix.json"
    if grok_ledger_path.exists():
        old = json.loads(grok_ledger_path.read_text(encoding="utf-8"))
        if old.get("status") in {"submitting", "submitted", "generated"}:
            raise SystemExit("the one allowed Grok attempt already exists")
    grok = {
        "schema_version": "1.0",
        "job": args.job,
        "provider": "wavespeed",
        "model": GROK_MODEL,
        "prompt": GROK_PROMPT,
        "input_path": str(source),
        "input_sha256": sha256(source),
        "status": "submitting",
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    atomic_json(grok_ledger_path, grok)

    from core import gen_cli as G
    try:
        payload = {
            "prompt": GROK_PROMPT,
            "image": G.ws_upload(str(source)),
            "aspect_ratio": "9:16",
            "resolution": "2k",
            "num_images": 1,
            "output_format": "jpeg",
        }
        started = time.monotonic()
        result = G.ws_run(GROK_MODEL, payload)
        outputs = result.get("outputs") or []
        if not outputs:
            raise RuntimeError("Grok returned no output")
        dest = test_dir / "grok-breast-fix-01.jpg"
        download(outputs[0], dest)
        grok.update({
            "status": "generated",
            "output_path": str(dest),
            "output_sha256": sha256(dest),
            "output_urls": list(outputs),
            "provider_seconds": round(time.monotonic() - started, 2),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        atomic_json(grok_ledger_path, grok)
        atomic_json(test_dir / "grok-fast-qa.json", {
            "schema_version": "1.0",
            "job": args.job,
            "output_path": str(dest),
            "output_sha256": grok["output_sha256"],
            "identity_match": "pending",
            "breast_size_match": "pending",
            "decision_rule": "recheck only identity and visible breast/chest-size match; no second correction",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        print(json.dumps({
            "ok": True,
            "job": args.job,
            "output_path": str(dest),
            "provider_url": outputs[0],
            "provider_seconds": grok["provider_seconds"],
            "next": "fast identity and breast-size recheck",
        }, indent=2))
        return 0
    except Exception as exc:
        grok.update({
            "status": "failed",
            "error": str(exc)[:500],
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        atomic_json(grok_ledger_path, grok)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
