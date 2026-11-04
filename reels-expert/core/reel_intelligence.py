"""Evidence-preserving Reel Intelligence records.

This module is the contract between multimodal analysis and creative planning.
It does not call a model.  An analyzer may be Gemini, Codex, or another
operator-approved tool, but its output is accepted only when source
observations point to supplied frame or transcript evidence.
"""
from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

try:
    from . import cluster_intelligence as CI
    from .research import contracts as RESEARCH_CONTRACTS
    from .research import inspection as RESEARCH_INSPECTION
except ImportError:
    import cluster_intelligence as CI
    from research import contracts as RESEARCH_CONTRACTS
    from research import inspection as RESEARCH_INSPECTION


DNA_FIELDS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
OBSERVED_FIELDS = ("what_happens", "format")
CLASSIFICATION_FIELDS = (
    "mechanism", "context", "core_tension", "open_loop_structure",
    "cluster_fit", "brand_fit", "adaptation_value",
)
FIELD_STATUSES = {"observed", "inferred", "unknown"}
CONFIDENCE = {"high", "medium", "low", "unknown"}
TRANSCRIPT_STATUSES = {"complete", "no_speech", "pending", "failed"}


def _text(value: Any) -> str:
    return " ".join(str(value or "").strip().split())


def _block(value: Any, *, default_status: str = "unknown") -> dict:
    if not isinstance(value, dict):
        value = {"value": value, "status": default_status}
    status = _text(value.get("status") or default_status).lower()
    confidence = _text(value.get("confidence") or "unknown").lower()
    refs = list(dict.fromkeys(_text(ref) for ref in (value.get("evidence_ref_ids") or []) if _text(ref)))
    return {
        "value": _text(value.get("value")),
        "status": status,
        "confidence": confidence,
        "evidence_ref_ids": refs,
        "note": _text(value.get("note")),
    }


def normalize(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Reel Intelligence payload must be an object")
    source = deepcopy(payload.get("source") or {})
    content_id = _text(payload.get("content_id") or source.get("content_id"))
    source["content_id"] = content_id

    frames = []
    for index, raw in enumerate(payload.get("frames") or []):
        if not isinstance(raw, dict):
            continue
        frame_id = _text(raw.get("id") or f"frame:{index + 1}")
        frames.append({
            "id": frame_id,
            "timestamp_seconds": raw.get("timestamp_seconds"),
            "path": _text(raw.get("path") or raw.get("url")),
            "description": _text(raw.get("description")),
            "scene_id": _text(raw.get("scene_id")),
        })

    transcript_in = payload.get("transcript") or {}
    segments = []
    for index, raw in enumerate(transcript_in.get("segments") or []):
        if not isinstance(raw, dict):
            continue
        segments.append({
            "id": _text(raw.get("id") or f"transcript:{index + 1}"),
            "start_seconds": raw.get("start_seconds"),
            "end_seconds": raw.get("end_seconds"),
            "text": _text(raw.get("text")),
        })
    transcript = {
        "status": _text(transcript_in.get("status") or "pending").lower(),
        "language": _text(transcript_in.get("language")),
        "segments": segments,
        "summary": _text(transcript_in.get("summary")),
    }

    analysis_in = payload.get("analysis") or {}
    dna_in = analysis_in.get("dna") or payload.get("dna") or {}
    analysis = {
        "what_happens": _block(analysis_in.get("what_happens")),
        "dna": {field: _block(dna_in.get(field)) for field in DNA_FIELDS},
        "format": _block(analysis_in.get("format")),
        "mechanism": _block(analysis_in.get("mechanism")),
        "context": _block(analysis_in.get("context")),
        "core_tension": _block(analysis_in.get("core_tension")),
        "open_loop_structure": _block(analysis_in.get("open_loop_structure")),
        "cluster_fit": _block(analysis_in.get("cluster_fit")),
        "brand_fit": _block(analysis_in.get("brand_fit")),
        "adaptation_value": _block(analysis_in.get("adaptation_value")),
        "props": [_block(item, default_status="observed") for item in (analysis_in.get("props") or [])],
        "environments": [_block(item, default_status="observed")
                         for item in (analysis_in.get("environments") or [])],
        "dialogue": _block(analysis_in.get("dialogue")),
        "visual_execution_patterns": [_block(item, default_status="observed")
                                      for item in (analysis_in.get("visual_execution_patterns") or [])],
    }
    proposed = deepcopy(payload.get("proposed_adaptation") or {})
    return {
        "schema_version": "reel-intelligence.v1",
        "content_id": content_id,
        "source": source,
        "frames": frames,
        "transcript": transcript,
        "analysis": analysis,
        "uncertainties": [_text(value) for value in (payload.get("uncertainties") or []) if _text(value)],
        "analyzer": deepcopy(payload.get("analyzer") or {}),
        # This is deliberately outside analysis so proposed work can never be
        # mistaken for an observed source event.
        "proposed_adaptation": proposed,
    }


def draft_from_inspection(inspection: dict) -> dict:
    """Convert local frame/transcript extraction into an analysis-ready draft.

    The converter deliberately leaves every semantic field unknown.  Frame
    extraction and ASR prove what evidence exists; they do not prove the Reel's
    hook, mechanism, or causal story until a multimodal reviewer links claims
    to those evidence IDs.
    """
    if not isinstance(inspection, dict):
        raise ValueError("inspection must be an object")
    content_id = _text(inspection.get("content_id"))
    provenance = inspection.get("provenance") or []
    source_url = next((_text(item.get("url")) for item in provenance
                       if isinstance(item, dict) and _text(item.get("url"))), "")
    frames = []
    for index, frame in enumerate(inspection.get("storyboard_frames") or []):
        if not isinstance(frame, dict):
            continue
        frames.append({
            "id": f"frame:{index + 1}",
            "timestamp_seconds": frame.get("timestamp"),
            "path": _text(frame.get("image_ref")),
            "description": "",
            "scene_id": _text(frame.get("scene_id")),
        })
    segments = []
    for index, segment in enumerate(inspection.get("transcript") or []):
        if not isinstance(segment, dict):
            continue
        segments.append({
            "id": f"transcript:{index + 1}",
            "start_seconds": segment.get("start"),
            "end_seconds": segment.get("end"),
            "text": _text(segment.get("text")),
        })
    raw_status = _text(inspection.get("transcription_status")).lower()
    transcript_status = {
        "completed": "complete",
        "no_audio": "no_speech",
        "not_applicable": "no_speech",
        "unavailable": "pending",
        "not_requested": "pending",
        "media_unavailable": "failed",
    }.get(raw_status, "pending")
    unknown = {"value": "", "status": "unknown", "confidence": "unknown",
               "evidence_ref_ids": [], "note": "pending multimodal review"}
    return normalize({
        "content_id": content_id,
        "source": {
            "content_id": content_id,
            "url": source_url,
            "video_path": _text(inspection.get("local_media_ref")),
            "duration_seconds": inspection.get("duration_seconds"),
            "inspection_id": _text(inspection.get("inspection_id")),
            "media_sha256": _text(inspection.get("media_sha256")),
        },
        "frames": frames,
        "transcript": {
            "status": transcript_status,
            "segments": segments,
            "summary": "",
        },
        "analysis": {
            "what_happens": unknown,
            "dna": {field: unknown for field in DNA_FIELDS},
            "format": unknown,
            "mechanism": unknown,
            "context": unknown,
            "core_tension": unknown,
            "open_loop_structure": unknown,
            "cluster_fit": unknown,
            "brand_fit": unknown,
            "adaptation_value": unknown,
            "props": [],
            "environments": [],
            "dialogue": unknown,
            "visual_execution_patterns": [],
        },
        "uncertainties": [
            "Semantic Reel Intelligence fields are pending multimodal review.",
            *[_text(item.get("reason")) for item in (inspection.get("missing") or [])
              if isinstance(item, dict) and _text(item.get("reason"))],
        ],
        "analyzer": {},
    })


def inspect_local_video(video_path: str | Path, *, content_id: str | None = None,
                        source_url: str = "", transcribe: bool = True,
                        dense: bool = True, frame_interval: float | None = None) -> dict:
    """Extract a local source Reel into an evidence-only Reel Intelligence draft.

    This is the bridge used after a queue attachment or source URL has been resolved to a local
    video. It performs no semantic interpretation: the returned H/S/T/A/Q/P fields remain unknown
    until an approved multimodal reviewer links each claim to frame/transcript IDs.
    """
    media = Path(video_path).expanduser().resolve()
    if not media.is_file():
        raise ValueError(f"source video not found: {media}")
    media_sha = RESEARCH_INSPECTION._sha256(str(media))
    cid = _text(content_id) or f"local:{media_sha[:16] or media.stem}"
    code = RESEARCH_CONTRACTS.content_code(cid)
    duration = RESEARCH_INSPECTION._duration_seconds(str(media))
    audio_present = RESEARCH_INSPECTION._audio_present(str(media))
    frames = RESEARCH_INSPECTION._extract_frames(
        str(media), code, "reel", None, None, dense=dense, frame_interval=frame_interval)
    missing: list[dict] = []
    warnings: list[dict] = []
    if not frames:
        missing.append(RESEARCH_CONTRACTS.make_missing_entry(
            "storyboard_frames", "frame extraction unavailable"))

    transcript: list[dict] = []
    transcript_provider = None
    if transcribe and audio_present:
        transcript, transcript_missing = RESEARCH_INSPECTION._transcript(str(media), None, None)
        if transcript:
            transcript_status = "completed"
            transcript_provider = "faster_whisper"
        else:
            transcript_status = "unavailable"
            warnings.extend(transcript_missing)
    elif transcribe:
        transcript_status = "no_audio"
    else:
        transcript_status = "not_requested"

    inspection = {
        "content_id": cid,
        "content_type": "reel",
        "inspection_id": f"local-inspection:{media_sha[:16] or code}",
        "duration_seconds": duration,
        "audio_present": audio_present,
        "local_media_ref": RESEARCH_INSPECTION._to_relative(media),
        "media_sha256": media_sha,
        "storyboard_frames": frames,
        "transcript": transcript,
        "transcript_provider": transcript_provider,
        "transcription_requested": transcribe,
        "transcription_status": transcript_status,
        "provenance": [{"source": "local_queue_attachment", "url": _text(source_url)}],
        "missing": missing,
    }
    draft = draft_from_inspection(inspection)
    return {
        "schema_version": "reel-intelligence-ingest.v1",
        "status": "ready_for_multimodal_review" if frames else "incomplete",
        "inspection": inspection,
        "draft": draft,
        "missing": missing,
        "warnings": warnings,
        "next_action": "COMPLETE_EVIDENCE_LINKED_MULTIMODAL_REVIEW" if frames
                       else "RESTORE_SOURCE_FRAME_EXTRACTION",
    }


def validate(payload: dict, *, require_complete: bool = True) -> dict:
    record = normalize(payload)
    errors: list[str] = []
    warnings: list[str] = []
    content_id = record["content_id"]
    if not content_id:
        errors.append("content_id is required")
    if not any(_text(record["source"].get(key)) for key in ("url", "video", "video_path")):
        errors.append("source URL or video path is required")
    if not record["frames"]:
        errors.append("at least one scene-aware frame is required")
    seen_evidence: set[str] = set()
    for index, frame in enumerate(record["frames"]):
        if not frame["id"] or frame["id"] in seen_evidence:
            errors.append(f"frames[{index}] needs a unique id")
        seen_evidence.add(frame["id"])
        if frame["timestamp_seconds"] is None:
            errors.append(f"frames[{index}] needs timestamp_seconds")
        if not frame["path"] and not frame["description"]:
            errors.append(f"frames[{index}] needs a path or visual description")

    evidence_ids = {row["id"] for row in record["frames"] if row.get("id")}
    evidence_ids.update(row["id"] for row in record["transcript"]["segments"] if row.get("id"))
    transcript_status = record["transcript"]["status"]
    if transcript_status not in TRANSCRIPT_STATUSES:
        errors.append(f"invalid transcript.status: {transcript_status}")
    if transcript_status == "complete" and not record["transcript"]["segments"]:
        errors.append("complete transcript requires timestamped segments")
    for index, segment in enumerate(record["transcript"]["segments"]):
        if not segment["id"] or segment["id"] in seen_evidence:
            errors.append(f"transcript.segments[{index}] needs a unique id")
        seen_evidence.add(segment["id"])
        if segment["start_seconds"] is None or segment["end_seconds"] is None:
            errors.append(f"transcript.segments[{index}] needs start_seconds and end_seconds")
        if not segment["text"]:
            errors.append(f"transcript.segments[{index}] needs text")
    if transcript_status in {"pending", "failed"}:
        warnings.append("audio evidence is incomplete")

    def check(name: str, block: dict, *, observed_only: bool) -> None:
        status = block["status"]
        if status not in FIELD_STATUSES:
            errors.append(f"{name}.status must be observed, inferred, or unknown")
        if block["confidence"] not in CONFIDENCE:
            errors.append(f"{name}.confidence is invalid")
        if status == "unknown":
            if block["value"]:
                errors.append(f"{name} cannot have a value when status is unknown")
            return
        if not block["value"]:
            errors.append(f"{name}.value is required for {status}")
        if observed_only and status != "observed":
            errors.append(f"{name} must be observed or unknown")
        if not block["evidence_ref_ids"]:
            errors.append(f"{name} needs evidence_ref_ids")
        missing_refs = [ref for ref in block["evidence_ref_ids"] if ref not in evidence_ids]
        if missing_refs:
            errors.append(f"{name} references missing evidence: {', '.join(missing_refs)}")

    check("analysis.what_happens", record["analysis"]["what_happens"], observed_only=True)
    check("analysis.format", record["analysis"]["format"], observed_only=True)
    for field in DNA_FIELDS:
        check(f"analysis.dna.{field}", record["analysis"]["dna"][field], observed_only=True)
    for field in CLASSIFICATION_FIELDS:
        check(f"analysis.{field}", record["analysis"][field], observed_only=False)
    for group in ("props", "environments"):
        for index, block in enumerate(record["analysis"][group]):
            check(f"analysis.{group}[{index}]", block, observed_only=True)
    for index, block in enumerate(record["analysis"]["visual_execution_patterns"]):
        check(f"analysis.visual_execution_patterns[{index}]", block, observed_only=True)
    if record["analysis"]["dialogue"]["status"] != "unknown":
        check("analysis.dialogue", record["analysis"]["dialogue"], observed_only=True)

    complete = (
        not errors
        and transcript_status in {"complete", "no_speech"}
        and all(record["analysis"]["dna"][field]["status"] == "observed" for field in DNA_FIELDS)
        and record["analysis"]["what_happens"]["status"] == "observed"
        and record["analysis"]["format"]["status"] == "observed"
        and all(record["analysis"][field]["status"] != "unknown" for field in CLASSIFICATION_FIELDS)
    )
    if require_complete:
        if not _text(record["analyzer"].get("provider")):
            errors.append("analyzer.provider is required")
        if not _text(record["analyzer"].get("model")):
            errors.append("analyzer.model is required")
        complete = complete and not errors
    if require_complete and not complete and not errors:
        errors.append("complete Reel Intelligence requires final audio status and observed H/S/T/A/Q/P")
    return {
        "valid": not errors,
        "complete": complete,
        "errors": errors,
        "warnings": warnings,
        "record": record,
    }


def save(payload: dict, *, require_complete: bool = True) -> dict:
    verdict = validate(payload, require_complete=require_complete)
    if not verdict["valid"]:
        raise ValueError(json.dumps({k: verdict[k] for k in ("errors", "warnings")},
                                    ensure_ascii=False))
    record = verdict["record"]
    analysis = record["analysis"]

    def value(name: str) -> str:
        block = analysis[name]
        return block["value"] if block["status"] != "unknown" else ""

    flat_dna = {field: analysis["dna"][field]["value"] for field in DNA_FIELDS}
    patch = {
        "reel_intelligence": record,
        "reel_intelligence_status": "complete" if verdict["complete"] else "draft",
        "dna": flat_dna,
        **flat_dna,
        "what_happens": value("what_happens"),
        "format": value("format"),
        "suspected_mechanism": value("mechanism"),
        "context": value("context"),
        "core_tension": value("core_tension"),
        "open_loop_structure": value("open_loop_structure"),
        "cluster_fit": value("cluster_fit"),
        "brand_fit": value("brand_fit"),
        "adaptation_value": value("adaptation_value"),
        "props": [item["value"] for item in analysis["props"] if item["status"] == "observed"],
        "environments": [item["value"] for item in analysis["environments"]
                         if item["status"] == "observed"],
        "dialogue": value("dialogue"),
        "visual_execution_patterns": [item["value"] for item in analysis["visual_execution_patterns"]
                                      if item["status"] == "observed"],
        "transcription_status": record["transcript"]["status"],
        "uncertainties": record["uncertainties"],
    }
    result = CI.update_reel(record["content_id"], patch)
    return {"ok": True, "complete": verdict["complete"], "reel": result["reel"],
            "warnings": verdict["warnings"]}


def get(content_id: str) -> dict | None:
    row = next((item for item in CI.dataset()["reels"]
                if str(item.get("content_id")) == str(content_id)), None)
    return deepcopy((row or {}).get("reel_intelligence")) if row else None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate or save Reel Intelligence JSON")
    parser.add_argument("command", choices=("validate", "save", "draft", "inspect-video"))
    parser.add_argument("payload")
    parser.add_argument("--allow-draft", action="store_true")
    parser.add_argument("--content-id")
    parser.add_argument("--source-url", default="")
    parser.add_argument("--no-transcribe", action="store_true")
    parser.add_argument("--sparse", action="store_true")
    parser.add_argument("--frame-interval", type=float)
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    if args.command == "inspect-video":
        result = inspect_local_video(
            args.payload, content_id=args.content_id, source_url=args.source_url,
            transcribe=not args.no_transcribe, dense=not args.sparse,
            frame_interval=args.frame_interval)
    else:
        payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
        if args.command == "validate":
            result = validate(payload, require_complete=not args.allow_draft)
        elif args.command == "save":
            result = save(payload, require_complete=not args.allow_draft)
        else:
            result = draft_from_inspection(payload)
    if args.output:
        output = Path(args.output).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
