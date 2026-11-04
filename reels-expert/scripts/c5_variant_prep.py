"""Prepare offline RV presets early and render them after hash-bound master/caption QA."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess

from core.compliance import lint_caption
from core.finish import build_ass


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def prepare(bundle: Path, video_manifest: Path, ec_id: str) -> Path:
    """Freeze captions text and three edit axes before the video master exists."""
    manifest = _read(video_manifest)
    job = next((row for row in manifest.get("jobs") or [] if row.get("ec_id") == ec_id), None)
    if job is None:
        raise ValueError(f"{ec_id} is not in the video manifest")
    folder = bundle / "outputs" / ec_id / "video-master" / "variants"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "presets.json"
    expected = job.get("audio") or {}
    record = {
        "schema_version": "offline-rv-presets.v1", "ec_id": ec_id,
        "video_manifest_sha256": _sha(video_manifest),
        "expected_dialogue": expected,
        "caption_gate": "align actual generated speech before burning text",
        "variants": {
            "A": {"axis": "spoken_captions_control", "crop": 1.0},
            "B": {"axis": "opening_spoken_line_emphasis", "crop": 1.0},
            "C": {"axis": "restrained_center_crop", "crop": 0.97},
        },
    }
    if target.is_file():
        if _read(target) != record:
            raise ValueError("RV presets already bind a different approved video manifest")
        return target
    target.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def draft_cues(bundle: Path, ec_id: str) -> Path:
    """Transcribe a returned master locally while visual master QA is in progress."""
    folder = bundle / "outputs" / ec_id / "video-master"
    record = _read(folder / "video-master.json")
    master = Path(str(record.get("output_path") or ""))
    master_sha = _sha(master)
    if record.get("status") != "generated" or str(record.get("output_sha256") or "").upper() != master_sha:
        raise ValueError("caption draft requires a hash-bound generated master")
    variants = folder / "variants"
    variants.mkdir(parents=True, exist_ok=True)
    target = variants / "caption-draft.json"
    if target.is_file():
        if str(_read(target).get("master_sha256") or "").upper() != master_sha:
            raise ValueError("caption draft belongs to a different master")
        return target
    from faster_whisper import WhisperModel

    model = WhisperModel("tiny.en", device="cpu", compute_type="int8", local_files_only=True)
    segments, _info = model.transcribe(str(master), vad_filter=True, beam_size=5)
    chunks = [{"start": round(segment.start, 2), "end": round(segment.end, 2),
               "text": segment.text.strip()} for segment in segments if segment.text.strip()]
    draft = {"schema_version": "offline-caption-draft.v1", "ec_id": ec_id,
             "master_sha256": master_sha, "decision": "draft",
             "model": "faster-whisper tiny.en local",
             "speaker_labels": "unresolved; inspect audio and source scene review",
             "chunks": chunks}
    target.write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def render(bundle: Path, ec_id: str, *, ffmpeg: str = "ffmpeg") -> dict:
    """Three local edits only after master QA and caption timing acceptance."""
    folder = bundle / "outputs" / ec_id / "video-master"
    variants = folder / "variants"
    presets = _read(variants / "presets.json")
    master_record = _read(folder / "video-master.json")
    master_qa = _read(folder / "video-master-qa.json")
    master = Path(str(master_record.get("output_path") or ""))
    master_sha = _sha(master)
    if (master_record.get("status") != "generated" or
            str(master_record.get("output_sha256") or "").upper() != master_sha or
            master_qa.get("decision") != "accept" or
            str(master_qa.get("output_sha256") or "").upper() != master_sha):
        raise ValueError("offline variants require the exact QA-accepted video master")
    cues = _read(variants / "caption-cues.json")
    if cues.get("decision") != "accept" or str(cues.get("master_sha256") or "").upper() != master_sha:
        raise ValueError("caption cues need visual/audio QA acceptance bound to this master")
    chunks = cues.get("chunks") or []
    if not chunks or any(not isinstance(row.get("start"), (int, float)) or
                         not isinstance(row.get("end"), (int, float)) or
                         row["end"] <= row["start"] or not str(row.get("text") or "").strip()
                         for row in chunks):
        raise ValueError("caption cues need ordered timed spoken lines")
    if any(chunks[i]["start"] < chunks[i - 1]["end"] for i in range(1, len(chunks))):
        raise ValueError("caption cues overlap")
    if any(not lint_caption(str(row["text"]))["ok"] for row in chunks):
        raise ValueError("caption text failed public-caption lint")
    first = chunks[0]
    build_ass(chunks, str(variants / "captions.ass"), w=720, h=1280, font_size=39)
    build_ass([first], str(variants / "opening.ass"), w=720, h=1280, font_size=48,
              anchor_frac=0.88)
    filters = {
        "A": "ass=captions.ass",
        "B": "ass=captions.ass,ass=opening.ass",
        "C": "crop=iw*0.97:ih*0.97:(iw-ow)/2:(ih-oh)/2,scale=720:1280:flags=lanczos,ass=captions.ass",
    }

    def one(label: str) -> dict:
        target = variants / f"{ec_id}-RV-{label}.mp4"
        if not target.is_file():
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                            "-i", str(master), "-map", "0:v:0", "-map", "0:a?",
                            "-vf", filters[label], "-c:v", "libx264", "-preset", "medium",
                            "-threads", "2", "-crf", "18", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", "-map_metadata", "-1", "-movflags", "+faststart",
                            str(target)], cwd=variants, check=True)
        return {"path": str(target), "sha256": _sha(target),
                "axis": presets["variants"][label]["axis"]}

    with ThreadPoolExecutor(max_workers=3) as pool:
        outputs = dict(zip(filters, pool.map(one, filters)))
    record = {"schema_version": "offline-rv-output.v1", "ec_id": ec_id,
              "master_sha256": master_sha, "caption_cues_sha256": _sha(variants / "caption-cues.json"),
              "variants": outputs, "paid_calls": 0}
    (variants / "render-record.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "draft", "render"))
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--ec-id", required=True)
    parser.add_argument("--video-manifest", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if not args.video_manifest:
            parser.error("prepare requires --video-manifest")
        result = {"presets": str(prepare(args.bundle, args.video_manifest, args.ec_id))}
    elif args.command == "draft":
        result = {"caption_draft": str(draft_cues(args.bundle, args.ec_id))}
    else:
        result = render(args.bundle, args.ec_id)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
