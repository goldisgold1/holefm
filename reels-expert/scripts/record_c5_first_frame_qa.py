#!/usr/bin/env python3
"""Record a scored human/vision QA decision for one C5 first-frame stage."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


STAGES = ("faceswap", "outfit", "background", "body")
SCORE_NAMES = (
    "identity_match",
    "instruction_match",
    "source_preservation",
    "anatomy_realism",
    "technical_quality",
)


def resolve_record_path(raw: object, out_dir: Path) -> Path:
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
    ap.add_argument("--job", required=True)
    ap.add_argument("--stage", choices=STAGES, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--verdict", choices=("accept", "regenerate"), required=True)
    for name in SCORE_NAMES:
        ap.add_argument("--" + name.replace("_", "-"), type=int, required=True)
    ap.add_argument("--embedding-score", type=float)
    ap.add_argument("--hard-failure", action="append", default=[])
    ap.add_argument("--notes", default="")
    args = ap.parse_args()

    bundle = args.bundle.resolve()
    manifest = json.loads((bundle / "runtime-manifest.json").read_text(encoding="utf-8"))
    valid_jobs = {str(job.get("id")) for job in manifest.get("jobs", [])}
    if args.job not in valid_jobs:
        raise SystemExit(f"unknown job id: {args.job}")
    out_dir = (bundle / "outputs" / args.job).resolve()
    output = args.output.resolve()
    try:
        rel = output.relative_to(out_dir)
    except ValueError as exc:
        raise SystemExit("QA output must be inside the selected job output folder") from exc
    if not output.is_file() or output.stat().st_size < 1024:
        raise SystemExit(f"QA output is missing or too small: {output}")

    scores = {name: int(getattr(args, name)) for name in SCORE_NAMES}
    if any(value < 1 or value > 10 for value in scores.values()):
        raise SystemExit("every score must be an integer from 1 to 10")
    if args.verdict == "accept" and (args.hard_failure or any(value < 8 for value in scores.values())):
        raise SystemExit("accept requires every score >= 8 and no hard failures")

    prompt_key = args.stage
    provider = None
    status_path = bundle / "runtime-status.json"
    if status_path.is_file():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        attempts = status.get("jobs", {}).get(args.job, {}).get(args.stage, {}).get("attempts", [])
        for attempt in reversed(attempts):
            attempt_path = resolve_record_path(attempt.get("path"), out_dir)
            if attempt_path.resolve() == output:
                provider = attempt.get("provider")
                if str(attempt.get("prompt_key") or "") in manifest.get("prompts", {}):
                    prompt_key = str(attempt["prompt_key"])
                break
    if args.stage == "body" and provider == "grok" and prompt_key == args.stage:
        prompt_key = "grok_body"

    payload = {
        "stage": args.stage,
        "output_path": rel.as_posix(),
        "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest().upper(),
        "attempt_id": f"{args.job}:{args.stage}:{rel.as_posix()}",
        "prompt_sha256": hashlib.sha256(
            str(manifest.get("prompts", {}).get(prompt_key, "")).encode("utf-8")
        ).hexdigest().upper(),
        "provider": provider,
        "embedding_score": args.embedding_score,
        "scores": scores,
        "hard_failures": list(args.hard_failure),
        "verdict": args.verdict,
        "notes": args.notes,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    qa_path = out_dir / "qa" / f"{args.stage}.json"
    qa_path.parent.mkdir(parents=True, exist_ok=True)
    temp = qa_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, qa_path)
    print(json.dumps({"ok": True, "qa": str(qa_path), "verdict": args.verdict}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
