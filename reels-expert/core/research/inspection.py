"""Content inspection utilities for research-toolset."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from . import contracts, ids
from . import store
from core import finish

# inspection.py lives in core/research; the shared media/state directories live
# one level above core, at the Reels Expert project root.
ROOT = Path(__file__).resolve().parent.parent.parent
INSPECTION_ROOT = ROOT / "state" / "research" / "cache"
_WHISPER_MODEL = None


def _to_relative(path: str | Path) -> str:
    p = Path(path)
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except Exception:
        return str(p).replace("\\", "/")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    p = Path(path)
    try:
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _media_candidates(code: str) -> list[tuple[Path, str]]:
    candidates: list[tuple[Path, str]] = []
    # AdsPower's direct browser scanner stores downloaded Reel media in the shared
    # competitors/<handle>/videos directory. The research-tool path historically used
    # competitors/<handle>/research/<code>, so inspect() could not see freshly scraped
    # media and incorrectly reported media_unavailable.
    for p in ROOT.glob(f"competitors/*/videos/{code}.*"):
        if p.is_file() and p.suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"}:
            candidates.append((p, p.suffix.lower().lstrip(".")))
    for root in ROOT.glob(f"competitors/*/research/{code}"):
        if not root.exists():
            continue
        for p in sorted(root.iterdir()):
            if p.is_file() and p.suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"}:
                candidates.append((p, p.suffix.lower().lstrip(".")))
    return candidates


def _carousel_candidates(code: str) -> list[Path]:
    outs: list[Path] = []
    for root in ROOT.glob(f"competitors/*/research/{code}"):
        for p in sorted(root.iterdir() if root.exists() else []):
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                outs.append(p)
    return outs


def _run_ffprobe_streams(media_path: str) -> list[str]:
    ff = finish.ffmpeg_bin()
    probe = str(Path(ff).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe"))
    if not Path(probe).exists():
        import shutil
        probe = shutil.which("ffprobe") or probe
    try:
        r = subprocess.run([probe, "-v", "error", "-show_streams", "-select_streams", "a", media_path],
                           check=True, capture_output=True, text=True)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except Exception:
        return []


def _duration_seconds(media_path: str) -> float | None:
    try:
        return finish.video_duration(media_path)
    except Exception:
        return None


def _audio_present(media_path: str) -> bool:
    return any("codec_type=audio" in p.lower() or "/audio" in p.lower() for p in _run_ffprobe_streams(media_path))


def _extract_frame(media_path: str, out_path: Path, timestamp: float, size: tuple[int, int] | None = None) -> bool:
    ff = finish.ffmpeg_bin()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ff, "-y", "-ss", f"{timestamp:.2f}", "-i", media_path, "-frames:v", "1", "-q:v", "3"]
    if size:
        cmd.extend(["-vf", f"scale={size[0]}:{size[1]}"])
    cmd.append(str(out_path))
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return out_path.exists() and out_path.stat().st_size > 0
    except Exception:
        return False


def _frame_times(start: float, end: float, *, dense: bool, frame_interval: float | None) -> list[float]:
    """Return bounded deterministic sample times for the requested segment."""
    span = max(0.01, end - start)
    if frame_interval is not None:
        interval = max(0.1, float(frame_interval))
        times: list[float] = []
        current = start
        while current < end and len(times) < 60:
            times.append(min(end - 0.01, current))
            current += interval
        return times or [start + span / 2]
    frame_count = 16 if dense else 8
    return [start + (span * (i + 0.5) / frame_count) for i in range(frame_count)]


def _extract_frames(media_path: str, code: str, content_type: str, start_time: float | None, end_time: float | None,
                   dense: bool, frame_interval: float | None = None) -> list[dict[str, Any]]:
    duration = _duration_seconds(media_path) or 0.0
    if not duration or duration <= 0:
        return []

    start = float(start_time) if isinstance(start_time, (int, float)) and start_time >= 0 else 0.0
    end = float(end_time) if isinstance(end_time, (int, float)) and end_time > start else duration
    end = min(end, duration)
    if end <= start:
        end = min(duration, start + 1.0)
    span = max(0.01, end - start)

    out = []
    base = INSPECTION_ROOT / code / "frames"
    base.mkdir(parents=True, exist_ok=True)
    for i, ts in enumerate(_frame_times(start, end, dense=dense, frame_interval=frame_interval)):
        p = base / f"{content_type}_{i+1:02d}.jpg"
        if not _extract_frame(media_path, p, ts):
            continue
        out.append({"timestamp": round(ts, 2), "image_ref": _to_relative(p)})
    if not out and span > 0:
        # tiny fallback: one first-frame grab
        p = base / f"{content_type}_fallback.jpg"
        if _extract_frame(media_path, p, 0.0):
            out.append({"timestamp": 0.0, "image_ref": _to_relative(p)})
    return out


def _transcript(media_path: str, start_time: float | None, end_time: float | None) -> tuple[list[dict[str, Any]], list[dict]]:
    """Run the optional local transcription backend; this is not a paid specialist call."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception:
        return [], [contracts.make_missing_entry("transcript", "transcription backend unavailable (faster-whisper not installed)")]

    global _WHISPER_MODEL
    try:
        # Keep one small model alive for the whole batch. Reconstructing Whisper for every Reel
        # leaks native MKL buffers and can exhaust workstation memory before the 15-Reel sample
        # completes.
        if _WHISPER_MODEL is None:
            _WHISPER_MODEL = WhisperModel("tiny.en", device="cpu", compute_type="int8",
                                          cpu_threads=1, num_workers=1)
        model = _WHISPER_MODEL
        segments, _ = model.transcribe(media_path, language="en")
        out: list[dict[str, Any]] = []
        for seg in segments:
            s = float(getattr(seg, "start", 0.0) or 0.0)
            e = float(getattr(seg, "end", 0.0) or s)
            if start_time is not None and e < start_time:
                continue
            if end_time is not None and s > end_time:
                continue
            txt = (seg.text or "").strip()
            if not txt:
                continue
            out.append({
                "start": round(s, 2),
                "end": round(e, 2),
                "text": txt,
                "provider": "faster_whisper",
                "confidence": 0.65,
            })
        if not out:
            return [], [contracts.make_missing_entry("transcript", "no speech detected in selected segment")]
        return out, []
    except Exception as e:
        return [], [contracts.make_missing_entry("transcript", str(e)[:120])]


def _ocr_frames(frames: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict]]:
    try:
        import pytesseract
        from PIL import Image
    except Exception:
        return [], [contracts.make_missing_entry("visible_text", "OCR unavailable (pytesseract/PIL missing)")]

    out: list[dict[str, Any]] = []
    missing: list[dict] = []
    for frame in frames:
        ref = frame.get("image_ref", "")
        if not ref:
            continue
        p = ROOT / Path(ref)
        if not p.exists():
            continue
        try:
            txt = (pytesseract.image_to_string(Image.open(p)) or "").strip()
            if not txt:
                continue
            out.append({
                "timestamp": frame.get("timestamp"),
                "text": " ".join(txt.split()),
                "provider": "pytesseract",
                "confidence": 0.35,
            })
        except Exception as e:
            missing.append(contracts.make_missing_entry("visible_text", str(e)[:120]))
    if not out:
        missing.append(contracts.make_missing_entry("visible_text", "no readable on-screen text detected"))
    return out, missing


def run_reel_inspection(*, content_id: str, start_time: float | None = None, end_time: float | None = None,
                       frame_interval: float | None = None, dense: bool = False,
                       transcribe: bool = False,
                       allow_approved_specialist: bool = False, force_refresh: bool = False) -> tuple[dict[str, Any], list, list]:
    """Run a minimal but evidence-rich inspection over a content item."""
    del force_refresh

    code = contracts.content_code(content_id)
    inspection_id = ids.make_evidence_id(f"inspect:{content_id}:{code}:{start_time}:{end_time}:{frame_interval}:{dense}:{transcribe}:{allow_approved_specialist}")
    out_dir = INSPECTION_ROOT / code / "inspections"
    out_dir.mkdir(parents=True, exist_ok=True)

    item = store.find_content_item(content_id) or {}
    content_type = item.get("content_type") or "reel"
    local_media = item.get("media_ref") or ""
    if local_media:
        media_path = ROOT / local_media
    else:
        media_path = Path(_find_media_path(content_id)) if _find_media_path(content_id) else None

    data: dict[str, Any] = {
        "content_id": content_id,
        "content_type": content_type,
        "inspection_id": inspection_id,
        "frames_cache_root": _to_relative(out_dir),
        "creator_id": item.get("creator_id"),
    }
    missing: list[dict] = []
    warnings: list[dict] = []
    prov = [{"source": "inspection", "url": item.get("url", ""), "captured_at": contracts.now_iso()}]

    # For carousels, prefer ordered slide captures if they exist.
    if content_type == "carousel":
        slides = _carousel_candidates(code)
        if not slides:
            # allow fallback to mp4 if carousel upload happened as video
            slides = []
        storyboard = []
        for idx, sp in enumerate(sorted(slides)):
            storyboard.append({"timestamp": None, "image_ref": _to_relative(sp), "order": idx})
        data.update({
            "duration_seconds": 0.0,
            "audio_present": False,
            "caption": item.get("caption"),
            "storyboard_frames": storyboard,
            "local_media_ref": str(local_media).replace("\\", "/") if local_media else None,
            "transcript": [],
            "transcription_requested": transcribe,
            "transcription_status": "not_applicable",
            "visible_text": [],
            "missing": [contracts.make_missing_entry("carousel_slides", "no cached slide captures")],
        })
        if not storyboard:
            missing.append(contracts.make_missing_entry("media", "no cached carousel slides found"))
        return data, missing, []

    if not media_path:
        missing.append(contracts.make_missing_entry("media", "no cached reel media available"))
        data.update({
            "duration_seconds": None,
            "audio_present": None,
            "caption": item.get("caption"),
            "storyboard_frames": [],
            "local_media_ref": None,
            "transcript": [],
            "visible_text": [],
            "transcript_provider": None,
            "transcription_requested": transcribe,
            "transcription_status": "media_unavailable" if transcribe else "not_requested",
        })
        data["provenance"] = prov
        data["missing"] = missing
        return data, missing, []

    duration = _duration_seconds(str(media_path))
    data["duration_seconds"] = duration
    data["audio_present"] = _audio_present(str(media_path))
    data["caption"] = item.get("caption")
    data["local_media_ref"] = _to_relative(media_path)

    storyboard = _extract_frames(
        str(media_path), code, content_type, start_time, end_time,
        dense=dense, frame_interval=frame_interval,
    )
    if not storyboard:
        missing.append(contracts.make_missing_entry("storyboard_frames", "frame extraction unavailable"))
    data["storyboard_frames"] = storyboard

    data["transcription_requested"] = transcribe
    if transcribe and data["audio_present"]:
        transcript, t_missing = _transcript(str(media_path), start_time, end_time)
        if transcript:
            data["transcript"] = transcript
            data["transcript_provider"] = "faster_whisper"
            data["transcription_status"] = "completed"
        else:
            data["transcript"] = []
            data["transcript_provider"] = None
            data["transcription_status"] = "unavailable"
            warnings.extend(t_missing)
    elif transcribe:
        data["transcript"] = []
        data["transcript_provider"] = None
        data["transcription_status"] = "no_audio"
    else:
        data["transcript"] = []
        data["transcript_provider"] = None
        data["transcription_status"] = "not_requested"
    if allow_approved_specialist:
        warnings.append({
            "field": "approved_specialist",
            "reason": "no paid specialist adapter is configured; local extraction was used",
        })

    text, o_missing = _ocr_frames(storyboard)
    if text:
        data["visible_text"] = text
    else:
        data["visible_text"] = []
        warnings.extend(o_missing)

    media_sha = _sha256(str(media_path))
    data["media_sha256"] = media_sha
    data["media_size_bytes"] = media_path.stat().st_size if media_path and media_path.exists() else None
    if not media_path.exists() or media_path.stat().st_size < 1024:
        missing.append(contracts.make_missing_entry("media", "media file missing or too small"))

    data["provenance"] = prov
    data["missing"] = missing
    return data, missing, warnings


def _find_media_path(content_id: str) -> str | None:
    code = contracts.content_code(content_id)
    for p, _ext in _media_candidates(code):
        if p.exists() and p.stat().st_size > 8000:
            return str(p)
    # legacy fallback: direct competitor handle path naming mismatch
    for p in ROOT.glob(f"competitors/*/research/{code}/{code}.*"):
        if p.suffix.lower() in {".mp4", ".m4v", ".mov", ".webm"} and p.stat().st_size > 8000:
            return str(p)
    return None
