#!/usr/bin/env python3
"""Prepare local, muted WAN motion references for EC09, EC10, and EC13.

This script never uploads media or calls a provider. It verifies the reviewed
source bytes, makes frame-rate-stable clips, and writes a hash-bound manifest.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from scripts.c5_wan_segment_plan import media_probe, sha256, validate_reference_request


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "state/batches/c5-first-frames-2026-09-22/runtime/.preflight/wan-motion-references"
SOURCES = {
    "EC09": {
        "path": ROOT / "competitors/savannahraedemers/videos/Dcjf-7CPmzD.mp4",
        "sha256": "A5358BB2266D7A596059C02DF1A0763AAC6349BDA7ED6C2CFD7ED6386ADD9670",
        "segments": [("A", "0", "11.300", 11), ("B", "11.300", "21.800000", 11)],
    },
    "EC10": {
        "path": ROOT / "competitors/florenci.7/videos/DdICu1rlcUC.mp4",
        "sha256": "924CA76B518B7C68CEDFD690671A90F2ED776E52B1B9FB872DE2946EDDFA9ED3",
        "segments": [("A", "0", "10.400", 10), ("B", "10.400", "21.066667", 11)],
    },
    "EC13": {
        "path": ROOT / "competitors/laciigabbiii/videos/DdM3nR_IAjx.mp4",
        "sha256": "A3B18B93D847BB40B619EB3C7DAF0A9C3A60DB7743D15E468998E9C615F87CD0",
        "segments": [("A", "0", "7.433333", 8)],
    },
}


def _encode(source: Path, output: Path, start: str, end: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name(output.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    duration = float(end) - float(start)
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-ss", start, "-t", f"{duration:.6f}", "-an", "-vf", "fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-movflags", "+faststart",
        str(part),
    ], check=True)
    os.replace(part, output)


def prepare(output_dir: Path = DEFAULT_OUTPUT, *, encode: bool = True) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    jobs: list[dict[str, Any]] = []
    for ec_id, spec in SOURCES.items():
        source = Path(spec["path"])
        observed = media_probe(source)
        if observed["sha256"] != spec["sha256"]:
            raise ValueError(f"{ec_id}: source SHA256 changed")
        if (observed["width"], observed["height"], observed["fps"]) != (720, 1280, "30"):
            raise ValueError(f"{ec_id}: source geometry/frame rate changed")
        if abs(float(observed["video_duration"]) - float(spec["segments"][-1][2])) > 0.001:
            raise ValueError(f"{ec_id}: source video-stream duration changed")
        segments = []
        for segment_id, start, end, output_seconds in spec["segments"]:
            path = output_dir / ec_id / f"motion-{segment_id}.mp4"
            if encode:
                _encode(source, path, start, end)
            if not path.is_file():
                raise ValueError(f"{ec_id} {segment_id}: missing prepared clip")
            clip = media_probe(path)
            if clip["audio_streams"] != 0 or (clip["width"], clip["height"], clip["fps"]) != (720, 1280, "30"):
                raise ValueError(f"{ec_id} {segment_id}: clip is not muted 720x1280 30fps")
            if abs(float(clip["duration"]) - (float(end) - float(start))) > 0.034:
                raise ValueError(f"{ec_id} {segment_id}: clip duration drift exceeds one frame")
            errors = validate_reference_request(
                video_durations=[clip["duration"]], output_seconds=output_seconds, image_count=3,
            )
            if errors:
                raise ValueError(f"{ec_id} {segment_id}: {'; '.join(errors)}")
            segments.append({
                "id": segment_id, "source_start_seconds": start, "source_end_seconds": end,
                "output_seconds": output_seconds, "clip": {"path": str(path), **clip},
            })
        jobs.append({
            "ec_id": ec_id, "source": {"path": str(source), **observed},
            "segments": segments, "total_output_seconds": sum(s["output_seconds"] for s in segments),
        })
    manifest = {
        "schema_version": "c5-wan-motion-references.v1",
        "status": "prepared_local_only_no_paid_approval",
        "provider_model": "wan/3-0-video",
        "jobs": jobs,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    dest = output_dir / "manifest.json"
    part = dest.with_suffix(".json.tmp")
    part.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(part, dest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    result = prepare(args.output_dir, encode=not args.verify_only)
    print(json.dumps({"status": result["status"], "manifest": str(args.output_dir.resolve() / "manifest.json"),
                      "clips": sum(len(job["segments"]) for job in result["jobs"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
