#!/usr/bin/env python3
"""Zero-spend EC10 WAN segment contract.

This module plans and validates the two child renders of ONE EC10 master. It
does not trim/upload source media, create provider tasks, stitch, or approve QA.
The parent dispatcher must own authorization, deduplication, and paid dispatch.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


SCHEMA = "c5-wan-segment-plan.v1"
SOURCE_SHA256 = "924CA76B518B7C68CEDFD690671A90F2ED776E52B1B9FB872DE2946EDDFA9ED3"
SOURCE_DURATION = Decimal("21.196961")
SOURCE_MOTION_DURATION = Decimal("21.066667")
SEAM = Decimal("10.400")
KIE_MAX_REFERENCE_VIDEO = Decimal("15")
KIE_MAX_INPUT_PLUS_OUTPUT = Decimal("30")
MAX_REFERENCE_BYTES = 100_000_000
STITCH_CHECKS = (
    "identity", "body_anatomy", "wardrobe", "room_perspective",
    "camera_axis", "hands_waistband", "jeans_position", "bent_knee",
    "dialogue_chronology", "lip_sync", "voice_continuity", "source_voice_absent",
    "no_internal_cuts", "seam_motion", "seam_audio", "aspect_ratio", "duration",
)


def decimal(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"invalid duration: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"invalid duration: {value!r}")
    return number


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def media_probe(path: Path) -> dict[str, Any]:
    """Read metadata only. ffprobe must be installed; no media is modified."""
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        text=True,
    )
    data = json.loads(raw)
    video = next((item for item in data.get("streams", []) if item.get("codec_type") == "video"), None)
    if not video:
        raise ValueError(f"no video stream: {path}")
    rate = str(video.get("avg_frame_rate") or "0/1").split("/")
    fps = Decimal(rate[0]) / Decimal(rate[1]) if len(rate) == 2 and Decimal(rate[1]) else Decimal(0)
    return {
        "duration": str(data["format"]["duration"]),
        "video_duration": str(video.get("duration") or data["format"]["duration"]),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "fps": str(fps),
        "audio_streams": sum(item.get("codec_type") == "audio" for item in data.get("streams", [])),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def build_ec10_plan(source: Path, *, inspect_source: bool = True) -> dict[str, Any]:
    """Build the exact source-faithful proposal; nothing here authorizes spend."""
    observed = media_probe(source) if inspect_source else None
    plan: dict[str, Any] = {
        "schema_version": SCHEMA,
        "ec_id": "EC10",
        "status": "draft_not_dispatchable",
        "source": {
            "path": str(source.resolve()),
            "sha256": SOURCE_SHA256,
            "duration_seconds": str(SOURCE_DURATION),
            "motion_duration_seconds": str(SOURCE_MOTION_DURATION),
            "observed": observed,
        },
        "engine": "wan3",
        "model": "wan/3-0-video",
        "method": "multimodal_reference",
        "resolution": "720P",
        "aspect_ratio": "9:16",
        "audio": True,
        "source_audio_treatment": "mute_each_reference_clip_before_upload",
        "image_roles": [
            "Image 1 canonical face/identity only",
            "Image 2 canonical body/proportions only",
            "Image 3 QA-accepted EC10 branded first frame for outfit/room/appearance only",
        ],
        "video_role": "Video 1 controls original action/camera/timing; one muted clip per request",
        "segments": [
            {
                "id": "A", "source_start_seconds": "0.000", "source_end_seconds": str(SEAM),
                "input_seconds": "10.400", "output_seconds": 10,
                "action": "hesitant introduction and complete hand-to-loose-jeans-waistband interaction",
                "dialogue_function": "hesitant opener then personal-stakes introduction",
                "extra_image_role": None,
            },
            {
                "id": "B", "source_start_seconds": str(SEAM),
                "source_end_seconds": str(SOURCE_MOTION_DURATION), "input_seconds": "10.666667",
                "output_seconds": 11,
                "action": "bent-knee settling, direct viewer question, invitation to reply",
                "dialogue_function": "viewer-directed question then reply invitation",
                "extra_image_role": "Image 4 may be accepted end-of-A still for continuity only",
                "depends_on": "A accepted video and hash-bound end-of-A still",
            },
        ],
        "single_master": {
            "join_after_segment": "A",
            "requested_seconds": 21,
            "source_duration_difference_seconds": "0.196961",
            "variants": "A/B/C are postproduction of this one QA-approved master",
        },
        "pre_dispatch_gates": [
            "QA-accepted and hash-bound EC10 first frame with HOUSE_B clean plate",
            "approved truthful Scarlett dialogue and one adult voice",
            "two muted 720x1280 30fps reference clips with verified times and SHA256",
            "exact approved prompt, ordered reference URLs/hashes, cost and authorization",
            "segment B cannot submit until A passes QA and its end still is hash-bound",
        ],
    }
    errors = validate_ec10_plan(plan)
    if errors:
        raise ValueError("invalid EC10 plan: " + "; ".join(errors))
    return plan


def validate_reference_request(*, video_durations: list[Any], output_seconds: Any,
                               image_count: int, first_frame_url: str | None = None,
                               last_frame_url: str | None = None) -> list[str]:
    """Enforce Kie's live 2026-09-23 reference caps missing in KieClient.

    Source: https://kie.ai/wan3.0-video (1-15s/clip, <=15s total, input+output <=30s).
    """
    errors: list[str] = []
    try:
        durations = [decimal(item) for item in video_durations]
        output = decimal(output_seconds)
    except ValueError as exc:
        return [str(exc)]
    if not 1 <= len(durations) <= 5:
        errors.append("reference request requires 1-5 videos")
    if any(item < 1 or item > KIE_MAX_REFERENCE_VIDEO for item in durations):
        errors.append("each reference video must be 1-15 seconds")
    total = sum(durations, Decimal(0))
    if total > KIE_MAX_REFERENCE_VIDEO:
        errors.append("combined reference-video input exceeds 15 seconds")
    if output != int(output) or not 2 <= output <= 30:
        errors.append("WAN output duration must be an integer 2-30 seconds")
    if total + output > KIE_MAX_INPUT_PLUS_OUTPUT:
        errors.append("input-video duration plus output exceeds 30 seconds")
    if not 1 <= image_count <= 10:
        errors.append("reference image count must be 1-10")
    if first_frame_url or last_frame_url:
        errors.append("first/last-frame mode cannot be combined with reference arrays")
    return errors


def validate_ec10_plan(plan: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if plan.get("schema_version") != SCHEMA or plan.get("ec_id") != "EC10":
        errors.append("wrong EC10 segment schema or EC id")
    if (plan.get("engine"), plan.get("model"), plan.get("method")) != (
        "wan3", "wan/3-0-video", "multimodal_reference"
    ):
        errors.append("both children must use the locked WAN 3.0 reference-edit route")
    if (plan.get("resolution"), plan.get("aspect_ratio")) != ("720P", "9:16"):
        errors.append("WAN output must be 720P 9:16")
    if plan.get("source_audio_treatment") != "mute_each_reference_clip_before_upload":
        errors.append("source dialogue must be muted pending approved Scarlett script")
    source = plan.get("source") or {}
    if str(source.get("sha256") or "").upper() != SOURCE_SHA256:
        errors.append("source hash is not the reviewed EC10 clip")
    try:
        if abs(decimal(source.get("duration_seconds")) - SOURCE_DURATION) > Decimal("0.001"):
            errors.append("source duration is not the reviewed 21.196961-second clip")
    except ValueError:
        errors.append("source duration missing or invalid")
    try:
        if abs(decimal(source.get("motion_duration_seconds")) - SOURCE_MOTION_DURATION) > Decimal("0.001"):
            errors.append("source video-stream duration differs from reviewed motion")
    except ValueError:
        errors.append("source video-stream duration missing or invalid")
    observed = source.get("observed")
    if observed:
        if str(observed.get("sha256") or "").upper() != SOURCE_SHA256:
            errors.append("source file SHA256 differs from reviewed clip")
        if (observed.get("width"), observed.get("height")) != (720, 1280):
            errors.append("source geometry differs from reviewed 720x1280 clip")
        try:
            if abs(decimal(observed.get("duration")) - SOURCE_DURATION) > Decimal("0.001"):
                errors.append("source file duration differs from reviewed clip")
            if abs(decimal(observed.get("video_duration")) - SOURCE_MOTION_DURATION) > Decimal("0.001"):
                errors.append("source video-stream duration differs from reviewed clip")
        except ValueError:
            errors.append("source file duration missing or invalid")
    segments = plan.get("segments") or []
    if len(segments) != 2 or [item.get("id") for item in segments] != ["A", "B"]:
        return errors + ["EC10 requires exactly ordered A and B child renders"]
    expected = ((Decimal(0), SEAM, 10), (SEAM, SOURCE_MOTION_DURATION, 11))
    for item, (start, end, output) in zip(segments, expected):
        try:
            actual_start = decimal(item.get("source_start_seconds"))
            actual_end = decimal(item.get("source_end_seconds"))
            actual_input = decimal(item.get("input_seconds"))
            actual_output = decimal(item.get("output_seconds"))
        except ValueError:
            errors.append(f"segment {item.get('id')} has invalid timing")
            continue
        if actual_start != start or actual_end != end or actual_input != end - start:
            errors.append(f"segment {item['id']} alters approved source timing/action order")
        if actual_output != output:
            errors.append(f"segment {item['id']} alters planned output duration")
        errors.extend(f"segment {item['id']}: {error}" for error in validate_reference_request(
            video_durations=[actual_input], output_seconds=actual_output,
            image_count=4 if item["id"] == "B" else 3,
        ))
    if segments[1].get("depends_on") != "A accepted video and hash-bound end-of-A still":
        errors.append("B must wait for accepted A and a hash-bound seam still")
    if (plan.get("single_master") or {}).get("requested_seconds") != 21:
        errors.append("A and B must become one 21-second EC master")
    return errors


def validate_prepared_clip(clip: dict[str, Any], *, segment: dict[str, Any]) -> list[str]:
    """Validate an ffprobe/hash record for a future *muted* input clip."""
    errors: list[str] = []
    try:
        duration = decimal(clip.get("duration"))
        expected = decimal(segment["input_seconds"])
        fps = decimal(clip.get("fps"))
        size = int(clip.get("bytes"))
    except (ValueError, TypeError, KeyError):
        return ["clip metadata is incomplete or invalid"]
    if abs(duration - expected) > Decimal("0.034"):
        errors.append("trimmed reference duration differs by more than one 30fps frame")
    if duration < 1 or duration > KIE_MAX_REFERENCE_VIDEO:
        errors.append("trimmed reference violates Kie 1-15s clip cap")
    if (clip.get("width"), clip.get("height")) != (720, 1280):
        errors.append("trimmed reference must remain 720x1280")
    if abs(fps - Decimal(30)) > Decimal("0.001"):
        errors.append("trimmed reference must remain 30fps")
    if clip.get("audio_streams") != 0:
        errors.append("trimmed reference must have no source audio stream")
    if size <= 0 or size > MAX_REFERENCE_BYTES:
        errors.append("trimmed reference exceeds Kie 100MB per-clip cap")
    declared = str(segment.get("clip_sha256") or "").upper()
    if not declared or declared != str(clip.get("sha256") or "").upper():
        errors.append("trimmed reference must be hash-bound to exact uploaded bytes")
    errors.extend(validate_reference_request(
        video_durations=[duration], output_seconds=segment["output_seconds"], image_count=3,
    ))
    return errors


def validate_stitch_qa(qa: dict[str, Any], *, segment_a_sha256: str,
                       segment_b_sha256: str) -> list[str]:
    """Visual QA evidence gate; does not claim machine vision verified the footage."""
    errors: list[str] = []
    if qa.get("ec_id") != "EC10" or qa.get("decision") != "ACCEPT_OUTPUT":
        errors.append("stitched EC10 master is not explicitly accepted")
    if str(qa.get("segment_a_sha256") or "").upper() != segment_a_sha256.upper():
        errors.append("stitch QA is not bound to accepted segment A bytes")
    if str(qa.get("segment_b_sha256") or "").upper() != segment_b_sha256.upper():
        errors.append("stitch QA is not bound to accepted segment B bytes")
    checks = qa.get("checks") or {}
    for name in STITCH_CHECKS:
        item = checks.get(name) or {}
        if item.get("status") != "PASS":
            errors.append(f"missing/failed stitch check: {name}")
        if not item.get("evidence"):
            errors.append(f"stitch check lacks frame/timecode evidence: {name}")
    return errors


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="reviewed DdICu1rlcUC.mp4 path")
    args = parser.parse_args()
    print(json.dumps(build_ec10_plan(args.source), indent=2))
