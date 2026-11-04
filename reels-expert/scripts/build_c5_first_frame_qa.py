#!/usr/bin/env python3
"""Build offline contact sheets and a resumable QA ledger for C5 first frames.

This script only reads local inputs/outputs and writes review artifacts. It never
submits provider jobs. Re-running it preserves any scores, verdicts, notes, and
retry instructions already entered in the JSON ledger.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = ROOT / "state" / "batches" / "c5-first-frames-2026-09-22" / "runtime"
STAGES = {
    "faceswap": {"ordinal": 1, "filename": "01-faceswap.png", "qa_stage": "faceswap"},
    "outfit": {"ordinal": 2, "filename": "02-outfit.png", "qa_stage": "outfit"},
    "background": {"ordinal": 3, "filename": "03-background.png", "qa_stage": "background"},
    "body": {"ordinal": 4, "filename": "04-body.png", "qa_stage": "other"},
}
SCORE_KEYS = (
    "identity_match",
    "instruction_match",
    "source_preservation",
    "anatomy_realism",
    "technical_quality",
)
HARD_FAILURES = [
    "source identity remains or two identities are blended",
    "wrong person, body, outfit, or reference role controls the output",
    "malformed anatomy or visibly broken face",
    "missing garment coverage or unrequested wardrobe/scene change",
    "unexpected text, logo, watermark, or unusable crop/resolution",
]


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def _load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _stage_output(bundle: Path, job_id: str, stage: str, legacy_filename: str) -> Path:
    """Prefer an accepted QA output, then the newest retained attempt, then the legacy filename."""
    out_dir = bundle / "outputs" / job_id
    qa_path = out_dir / "qa" / f"{stage}.json"
    qa = _load_json(qa_path, {})
    recorded = Path(str(qa.get("output_path", ""))) if qa else Path()
    if qa.get("verdict") == "accept" and recorded and str(recorded) != ".":
        if not recorded.is_absolute():
            recorded = out_dir / recorded
        if recorded.is_file():
            return recorded
    attempts_dir = out_dir / "attempts" / stage
    attempts = sorted(
        [path for path in attempts_dir.glob("attempt-*.*") if path.is_file()],
        key=lambda path: path.name,
    ) if attempts_dir.is_dir() else []
    if attempts:
        return attempts[-1]
    return out_dir / legacy_filename


def _attempt_inputs(bundle: Path, manifest: dict[str, Any], job: dict[str, Any], stage: str) -> list[str]:
    identities = [str(item) for item in manifest["character"].get("identity_images", [])]
    if stage == "faceswap":
        values = [*identities, str(job["first_frame"])]
    elif stage == "outfit":
        values = [f"outputs/{job['id']}/01-faceswap.png", str(job["outfit"])]
    elif stage == "background":
        values = [f"outputs/{job['id']}/02-outfit.png", str(job["background"])]
    else:
        values = [f"outputs/{job['id']}/03-background.png", *identities]
    return [_relative(bundle / value, bundle) for value in values]


def _existing_attempts(ledger: dict[str, Any]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    found: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for job in ledger.get("jobs", []):
        jid = str(job.get("id", ""))
        for stage, record in (job.get("stages") or {}).items():
            attempts = record.get("attempts") if isinstance(record, dict) else None
            if isinstance(attempts, list):
                found[(jid, stage)] = attempts
    return found


def _provider_task(runtime_status: dict[str, Any], job_id: str, stage: str) -> str:
    record = (((runtime_status.get("jobs") or {}).get(job_id) or {}).get(stage) or {})
    return str(record.get("task_id") or "")


def build_ledger(bundle: Path, manifest: dict[str, Any]) -> Path:
    qa_dir = bundle / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = qa_dir / "qa-ledger.json"
    existing = _load_json(ledger_path, {})
    preserved = _existing_attempts(existing)
    runtime_status = _load_json(bundle / "runtime-status.json", {})
    jobs = []
    for job in manifest["jobs"]:
        stage_records: dict[str, Any] = {}
        for stage, spec in STAGES.items():
            output = _stage_output(bundle, job["id"], stage, spec["filename"])
            current = preserved.get((job["id"], stage), [])
            if current:
                attempts = current
                # Refresh discovery metadata without touching human QA fields.
                attempts[-1]["output_path"] = _relative(output, bundle) if output.is_file() else ""
                if not attempts[-1].get("provider_job_id"):
                    attempts[-1]["provider_job_id"] = _provider_task(runtime_status, job["id"], stage)
            else:
                attempts = [{
                    "stage": spec["qa_stage"],
                    "stage_subtype": "body_proportion" if stage == "body" else "",
                    "attempt": 1,
                    "provider_job_id": _provider_task(runtime_status, job["id"], stage),
                    "input_asset_paths": _attempt_inputs(bundle, manifest, job, stage),
                    "prompt_version": "",
                    "embedding_score": None,
                    "scores": {key: 0 for key in SCORE_KEYS},
                    "hard_failures": [],
                    "verdict": "pending",
                    "retry_instruction": "",
                    "output_path": _relative(output, bundle) if output.is_file() else "",
                    "notes": "",
                }]
            stage_records[stage] = {
                "expected_output": _relative(output, bundle),
                "output_present": output.is_file() and output.stat().st_size > 0,
                "attempts": attempts,
            }
        jobs.append({
            "id": job["id"],
            "account": job.get("account", ""),
            "source_reel_id": job.get("source_reel_id", ""),
            "background_lock": job.get("background_lock", ""),
            "stages": stage_records,
        })
    ledger = {
        "schema_version": "image-asset-qa-ledger.v1",
        "batch_id": manifest["batch_id"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source_gate": "prompts/IMAGE_ASSET_QA.md",
        "pass_rule": "Every score must be at least 8 and hard_failures must be empty.",
        "score_dimensions": list(SCORE_KEYS),
        "hard_failure_reference": HARD_FAILURES,
        "operator_rules": [
            "Inspect and score every stage before running the next stage.",
            "Qualification faceswap rejection triggers are only material identity drift, a back shot, a blocked face, closed eyes, or a noticeable/non-neutral expression.",
            "Gesture, hand, head-angle, pose, crop, garment-geometry, and composition drift are notes only and do not reject a faceswap by themselves.",
            "A rejected faceswap restarts from original identity plus original target.",
            "A rejected later edit restarts from the last accepted stage, never the rejected output.",
            "Promote only the highest-scoring passing result.",
        ],
        "jobs": jobs,
    }
    ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return ledger_path


def _fit_image(path: Path, width: int, height: int) -> Image.Image:
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    return ImageOps.fit(image, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))


def build_contact_sheet(bundle: Path, manifest: dict[str, Any], stage: str, columns: int = 4) -> Path:
    spec = STAGES[stage]
    jobs = manifest["jobs"]
    columns = max(1, columns)
    rows = math.ceil(len(jobs) / columns)
    cell_w, image_h, label_h = 244, 434, 82
    margin, gap, header_h = 22, 14, 92
    width = margin * 2 + columns * cell_w + (columns - 1) * gap
    height = header_h + margin + rows * (image_h + label_h) + (rows - 1) * gap + margin
    canvas = Image.new("RGB", (width, height), "#14161a")
    draw = ImageDraw.Draw(canvas)
    title_font, meta_font, label_font, small_font = _font(28, True), _font(16), _font(18, True), _font(14)
    draw.text((margin, 18), f"{manifest['batch_id']} / {stage.upper()} QA", fill="#f6f7fb", font=title_font)
    subtitle = (
        "Reject: identity drift, back shot, blocked face, closed eyes, or expression."
        if stage == "faceswap"
        else "Score all five dimensions >= 8; any hard failure rejects the attempt."
    )
    draw.text((margin, 56), subtitle, fill="#b8c0cc", font=meta_font)
    for index, job in enumerate(jobs):
        row, col = divmod(index, columns)
        x = margin + col * (cell_w + gap)
        y = header_h + margin + row * (image_h + label_h + gap)
        output = _stage_output(bundle, job["id"], stage, spec["filename"])
        present = output.is_file() and output.stat().st_size > 0
        if present:
            tile = _fit_image(output, cell_w, image_h)
            canvas.paste(tile, (x, y))
            border = "#45d483"
            try:
                with Image.open(output) as opened:
                    dimensions = f"{opened.width}x{opened.height}"
            except OSError:
                dimensions = "unreadable"
        else:
            draw.rectangle((x, y, x + cell_w, y + image_h), fill="#272b31")
            draw.line((x + 30, y + 30, x + cell_w - 30, y + image_h - 30), fill="#6b727d", width=3)
            draw.line((x + cell_w - 30, y + 30, x + 30, y + image_h - 30), fill="#6b727d", width=3)
            missing = "MISSING"
            box = draw.textbbox((0, 0), missing, font=title_font)
            draw.text((x + (cell_w - (box[2] - box[0])) / 2, y + image_h / 2 - 18), missing, fill="#ff8b8b", font=title_font)
            border = "#ef6a6a"
            dimensions = "not generated"
        draw.rectangle((x, y, x + cell_w, y + image_h), outline=border, width=4)
        label_y = y + image_h + 8
        draw.text((x, label_y), f"{job['id']}  |  {job.get('account', '')}", fill="#ffffff", font=label_font)
        draw.text((x, label_y + 26), dimensions, fill="#aeb6c2", font=small_font)
        draw.text((x, label_y + 46), f"BG {job.get('background_lock', '-')}", fill="#aeb6c2", font=small_font)
    out_dir = bundle / "qa" / "contact-sheets"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{spec['ordinal']:02d}-{stage}-qa.jpg"
    canvas.save(out, quality=92, subsampling=0)
    return out


def build_review_guide(bundle: Path, manifest: dict[str, Any]) -> Path:
    path = bundle / "qa" / "README.md"
    body = f"""# C5 first-frame visual QA

Batch: `{manifest['batch_id']}`  
Canonical gate: `prompts/IMAGE_ASSET_QA.md`

Run after any stage completes:

```powershell
python scripts/build_c5_first_frame_qa.py --bundle "{bundle}"
```

Review the contact sheet for that stage, then enter scores and a verdict in
`qa/qa-ledger.json`. Every dimension must score at least 8 and `hard_failures`
must be empty before the next stage runs. Keep `verdict` as `pending` until a
human/vision review is complete; then use `accept` or `regenerate`.

For this Qualification batch's face-swap stage, reject only for material identity drift, a back
shot, a blocked face, closed eyes, or a noticeable/non-neutral expression. Gesture, hand position,
head angle, pose, crop, garment geometry, and composition drift are notes only and do not justify a
regeneration by themselves. Operator acceptance overrides a reviewer's stricter preference.

Never continue from a rejected output. Retry faceswap from the original identity
and target. Retry outfit, background, or body correction from the last accepted
stage. The script is safe to rerun: it refreshes output discovery while preserving
entered scores, verdicts, notes, and retry instructions.
"""
    path.write_text(body, encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--stage", choices=(*STAGES.keys(), "all"), default="all")
    parser.add_argument("--columns", type=int, default=4)
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    manifest_path = bundle / "runtime-manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"runtime manifest not found: {manifest_path}")
    manifest = _load_json(manifest_path, {})
    ledger = build_ledger(bundle, manifest)
    guide = build_review_guide(bundle, manifest)
    stages = STAGES.keys() if args.stage == "all" else (args.stage,)
    sheets = [build_contact_sheet(bundle, manifest, stage, args.columns) for stage in stages]
    print(json.dumps({
        "ok": True,
        "provider_calls": 0,
        "ledger": str(ledger),
        "guide": str(guide),
        "contact_sheets": [str(item) for item in sheets],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
