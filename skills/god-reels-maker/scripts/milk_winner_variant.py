#!/usr/bin/env python3
"""Deterministic $0 FFmpeg Winner Milking Micro-Variant Generator (R-WINNER-RECYCLE, V1 & V2).

Generates clean Trial-Reel micro-variants from an approved winning .mp4 with:
  - V1 (`trim_grade_hash`): 0.25s opening dead-air trim + subtle 1.016x micro-crop & neutral exposure/contrast
    nudge + metadata strip (-map_metadata -1) + verified SHA-256 hash break.
  - V2 (`caption_pacing_trim`): tighter Remove-Comfort end-trim (-0.6s) + 1.03x pacing tweak + metadata strip
    (-map_metadata -1) + verified SHA-256 hash break.

Zero paid API calls ($0). Outputs a JSON manifest compatible with live VPS `core/winner_milk.py`
(`state/winner_variants.json`).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


VARIANT_META = {
    "V1": {
        "variant_index": 1,
        "axis": "trim_grade_hash",
        "default_trim_start": 0.25,
        "default_trim_end": 0.0,
        "default_speed": 1.0,
        "changed_variable": "opening 0.25s trim + subtle neutral micro-grade/crop + metadata/hash refresh",
    },
    "V2": {
        "variant_index": 2,
        "axis": "caption_pacing_trim",
        "default_trim_start": 0.0,
        "default_trim_end": 0.6,
        "default_speed": 1.03,
        "changed_variable": "tighter Remove-Comfort end cut + 1.03x pacing tweak + metadata/hash refresh",
    },
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_media(path: str) -> Dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height",
        "-of",
        "json",
        path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    if not v_stream:
        raise RuntimeError(f"No video stream found in {path}")
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {
        "duration": dur,
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "has_audio": has_audio,
    }


def _even(n: float) -> int:
    val = max(2, int(round(n)))
    return val if val % 2 == 0 else val + 1


def build_ffmpeg_cmd(
    input_mp4: str,
    out_mp4: str,
    variant: str,
    probe: Dict[str, Any],
    trim_start: float,
    trim_end: float,
    speed: float,
) -> List[str]:
    dur = float(probe["duration"])
    w = int(probe["width"])
    h = int(probe["height"])
    has_audio = bool(probe["has_audio"])

    if trim_start < 0 or trim_end < 0:
        raise ValueError("trim_start and trim_end must be >= 0")
    end_t = dur - trim_end
    eff_dur = (end_t - trim_start) / max(speed, 0.5)
    if eff_dur < 2.5:
        raise ValueError(
            f"Resulting clip duration too short ({eff_dur:.2f}s < 2.5s) from input {dur:.2f}s "
            f"(trim_start={trim_start}, trim_end={trim_end}, speed={speed})"
        )

    speed_clamped = max(0.95, min(1.08, float(speed)))

    if variant == "V1":
        # Exact even integer scaled dimensions so libx264 never fails odd-dimension checks on Windows.
        w_out = _even(w)
        h_out = _even(h)
        w_scaled = _even(max(w_out + 2, round(w_out * 1.016)))
        h_scaled = _even(max(h_out + 2, round(h_out * 1.016)))
        crop_x = (w_scaled - w_out) // 2
        crop_y = (h_scaled - h_out) // 2
        v_filter = (
            f"trim=start={trim_start:.3f}:end={end_t:.3f},setpts=PTS-STARTPTS,"
            f"scale={w_scaled}:{h_scaled},crop={w_out}:{h_out}:{crop_x}:{crop_y},"
            f"eq=brightness=0.015:contrast=1.02:saturation=1.01"
        )
        a_filter = f"atrim=start={trim_start:.3f}:end={end_t:.3f},asetpts=PTS-STARTPTS"
    elif variant == "V2":
        v_filter = (
            f"trim=start={trim_start:.3f}:end={end_t:.3f},"
            f"setpts=(PTS-STARTPTS)/{speed_clamped:.4f}"
        )
        a_filter = (
            f"atrim=start={trim_start:.3f}:end={end_t:.3f},asetpts=PTS-STARTPTS,"
            f"atempo={speed_clamped:.4f}"
        )
    else:
        raise ValueError(f"Unsupported variant: {variant}")

    cmd = ["ffmpeg", "-y", "-v", "error", "-i", input_mp4]
    if has_audio:
        cmd.extend(
            [
                "-filter_complex",
                f"[0:v]{v_filter}[v];[0:a]{a_filter}[a]",
                "-map",
                "[v]",
                "-map",
                "[a]",
                "-c:v",
                "libx264",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
            ]
        )
    else:
        cmd.extend(
            [
                "-vf",
                v_filter,
                "-an",
                "-c:v",
                "libx264",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
            ]
        )

    cmd.extend(["-map_metadata", "-1", "-fflags", "+bitexact", "-movflags", "+faststart", out_mp4])
    return cmd


def generate_variant(
    input_mp4: str,
    out_mp4: str,
    variant: str,
    winner_id: str = "",
    trim_start: Optional[float] = None,
    trim_end: Optional[float] = None,
    speed: Optional[float] = None,
    dry_run: bool = False,
    manifest_path: str = "",
) -> Dict[str, Any]:
    variant_u = variant.strip().upper()
    if variant_u not in VARIANT_META:
        raise ValueError(f"variant must be one of {list(VARIANT_META.keys())}")
    meta = VARIANT_META[variant_u]

    if not os.path.exists(input_mp4):
        raise FileNotFoundError(f"Input video not found: {input_mp4}")

    t_start = meta["default_trim_start"] if trim_start is None else float(trim_start)
    t_end = meta["default_trim_end"] if trim_end is None else float(trim_end)
    spd = meta["default_speed"] if speed is None else float(speed)

    in_probe = probe_media(input_mp4)
    src_sha = sha256_file(input_mp4)
    cmd = build_ffmpeg_cmd(input_mp4, out_mp4, variant_u, in_probe, t_start, t_end, spd)

    out_sha = ""
    out_probe: Dict[str, Any] = {}
    hash_changed = False

    if not dry_run:
        Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, capture_output=True, text=True, check=True)
        if not os.path.exists(out_mp4) or os.path.getsize(out_mp4) == 0:
            raise RuntimeError(f"Output video was not created cleanly: {out_mp4}")
        out_sha = sha256_file(out_mp4)
        hash_changed = out_sha != src_sha
        if not hash_changed:
            raise RuntimeError("Output SHA-256 matches input SHA-256 (hash break failed)")
        out_probe = probe_media(out_mp4)

    wid = winner_id.strip() or Path(input_mp4).stem
    result: Dict[str, Any] = {
        "rule": "R-WINNER-RECYCLE",
        "winner_reel_id": wid,
        "variant_id": f"{wid}_{variant_u}",
        "variant": variant_u,
        "variant_index": meta["variant_index"],
        "axis": meta["axis"],
        "changed_variables": [meta["changed_variable"]],
        "posting_surface": "trial_reel",
        "read_after_hours": 72,
        "max_per_day": 3,
        "max_variants": 6,
        "dry_run": dry_run,
        "input_path": os.path.abspath(input_mp4),
        "output_path": os.path.abspath(out_mp4),
        "source_sha256": src_sha,
        "output_sha256": out_sha,
        "hash_changed": hash_changed,
        "input_duration_sec": round(float(in_probe["duration"]), 3),
        "output_duration_sec": round(float(out_probe.get("duration") or 0.0), 3) if out_probe else None,
        "has_audio": bool(out_probe.get("has_audio")) if out_probe else bool(in_probe["has_audio"]),
        "ffmpeg_cmd": cmd,
    }

    if manifest_path:
        Path(manifest_path).parent.mkdir(parents=True, exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

    return result


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Deterministic $0 FFmpeg Winner Milking Micro-Variant Generator (R-WINNER-RECYCLE V1 & V2)"
    )
    ap.add_argument("input_mp4", help="Path to approved winning .mp4")
    ap.add_argument("--out", required=True, help="Output path for generated Trial-Reel variant .mp4")
    ap.add_argument("--variant", choices=["V1", "V2"], required=True, help="V1 (trim_grade_hash) or V2 (caption_pacing_trim)")
    ap.add_argument("--winner-id", default="", help="Optional winner EC/Reel ID (defaults to input filename stem)")
    ap.add_argument("--trim-start", type=float, default=None, help="Opening trim seconds (default 0.25 for V1, 0.0 for V2)")
    ap.add_argument("--trim-end", type=float, default=None, help="Ending trim seconds (default 0.0 for V1, 0.6 for V2)")
    ap.add_argument("--speed", type=float, default=None, help="Playback speed multiplier (default 1.0 for V1, 1.03 for V2)")
    ap.add_argument("--dry-run", action="store_true", help="Print FFmpeg command & manifest without rendering")
    ap.add_argument("--manifest", default="", help="Optional output path to write JSON manifest")
    args = ap.parse_args()

    res = generate_variant(
        input_mp4=args.input_mp4,
        out_mp4=args.out,
        variant=args.variant,
        winner_id=args.winner_id,
        trim_start=args.trim_start,
        trim_end=args.trim_end,
        speed=args.speed,
        dry_run=args.dry_run,
        manifest_path=args.manifest,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
