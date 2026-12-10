#!/usr/bin/env python3
"""Code-Enforced 3-Pass Upstream Reverse-Engineering Gate ($0 Local FFmpeg).

Prevents AI agents from guessing camera cuts, eye-lines, audio wrappers, or viral outfits
before spending a single image/video credit.

Subcommands:
  prepare <source_mp4> --out <dir>
      Generates:
        - pass2_fps2_grid.jpg           (0.5s fps=2 contact sheet with burnt-in PTS timestamps)
        - pass3_candidates/cand_XX.png  (high-res candidate frames at detected shot midpoints)
        - upstream_challenge.json       (SHA-256 lock, detected_cuts_sec, speech_windows, paths)
        - reverse_blueprint_template.json (starter schema for Pass 1 + Pass 2 + Pass 3)

  extract-cams <source_mp4> --out <dir> --cams cam1=20.2,cam2=22.9,cam3=16.6
      Extracts exact full-res PNG frames (`src_<name>.png`) for Nano Banana 2.1 image_references.

  trim-action <source_mp4> --start <sec> --end <sec> --out <action_clip.mp4> [--crop-box x:y:w:h]
      Trims an audio-free, metadata-stripped action beat clip (`-an`, `libx264`, `yuv420p`) for
      surgical `wan3_video_ref` or `hf_mult_motion_control` routing.

  extract-sfx <source_mp4> --start <sec> --end <sec> --out <sfx.wav> [--pitch-semitones 0.4] [--tempo 1.01] [--no-wash] [--max-dur 4.5]
      Harvests a short (<=4.5s) non-dialogue viral SFX / crowd laugh / sting from the source video
      with automatic audio-fingerprint wash (+0.4st pitch, 1.01x tempo, EQ, click-free fades,
      -map_metadata -1) for layering under 100% fresh Wan 3.0 dialogue.

  extract-prop <source_mp4> --ts <sec> --crop-box x:y:w:h --out <prop.png>
      Surgically crops a clean visual prop / graphic card / sign cutout at timestamp `--ts` into
      a metadata-stripped PNG for Nano Banana reference or EDL `image_overlays` cut-in.

  recommend-wardrobe --tier <plot_costume|context_silhouette|active_pvr_wardrobe> [--closet-json <closet.json>] [--setting bedroom] [--recent ID1,ID2] [--source-outfit "..."]
      Closet-agnostic Director wardrobe selector: preserves plot/context skit outfits, or picks
      the best-fitting look from whatever active Persona-Visits wardrobe JSON is locked for the creator.

  verify <dir> [--blueprint <reverse_blueprint.json>]
      Hard-verifies:
        1. SHA-256 matches live source .mp4 on disk
        2. Pass 1 (native .mp4 with audio), Pass 2 (fps=2 grid), Pass 3 (inspected cam frames)
           are all confirmed with monotonic timestamps (pass1 <= pass2 <= pass3)
        3. verbatim_transcript is non-empty (or explicit 'silent_visual')
        4. >= 1 camera, >= 1 cut_sheet entry, viral_outfit_lock explicitly decided, eye_lines filled
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


WIN_FONT = "C\\:/Windows/Fonts/arialbd.ttf"
MAX_HARVEST_SFX_SEC = 4.5
VALID_WORKFLOWS = (
    "workflow_a_pov",
    "workflow_b_storyboard",
    "workflow_c_multicam",
    "lane4_visual",
)
VALID_WARDROBE_TIERS = (
    "plot_costume",
    "context_silhouette",
    "active_pvr_wardrobe",
)


def _pick_ffmpeg_fontfile() -> str:
    candidates = [
        ("C:/Windows/Fonts/arialbd.ttf", "C\\:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ]
    for fs_path, ff_path in candidates:
        if os.path.exists(fs_path):
            return ff_path
    return WIN_FONT


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_video(path: str) -> Dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height,r_frame_rate",
        "-of",
        "json",
        path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    if not v:
        raise RuntimeError(f"No video stream in {path}")
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    fps_raw = str(v.get("r_frame_rate") or "30/1")
    fps_val = 30.0
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        try:
            fps_val = round(float(num) / max(1.0, float(den)), 3)
        except ValueError:
            fps_val = 30.0
    return {
        "duration_sec": round(dur, 3),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "fps": fps_val,
        "r_frame_rate": fps_raw,
        "has_audio": has_audio,
    }


def detect_speech_windows(path: str, duration_sec: float, has_audio: bool) -> List[Dict[str, float]]:
    if not has_audio or duration_sec <= 0.0:
        return []
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        path,
        "-af",
        "silencedetect=n=-32dB:d=0.25",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    text = res.stderr or ""
    silences: List[Tuple[float, float]] = []
    cur_start = None
    for line in text.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end:
            end_v = float(m_end.group(1))
            s_v = cur_start if cur_start is not None else 0.0
            silences.append((max(0.0, s_v), min(duration_sec, end_v)))
            cur_start = None
    if cur_start is not None:
        silences.append((max(0.0, cur_start), duration_sec))

    # Invert silence spans into non-silent speech/audio windows
    windows: List[Dict[str, float]] = []
    cursor = 0.0
    for s_start, s_end in sorted(silences):
        if s_start - cursor >= 0.08:
            windows.append({"start_sec": round(cursor, 3), "end_sec": round(s_start, 3)})
        cursor = max(cursor, s_end)
    if duration_sec - cursor >= 0.08:
        windows.append({"start_sec": round(cursor, 3), "end_sec": round(duration_sec, 3)})
    return windows


def detect_scene_cuts(path: str, threshold: float = 0.28) -> List[float]:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        path,
        "-vf",
        f"select='gt(scene,{threshold})',showinfo",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    text = res.stderr or ""
    cuts: List[float] = []
    for line in text.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            t = round(float(m.group(1)), 3)
            if not cuts or (t - cuts[-1]) >= 0.25:
                cuts.append(t)
    return cuts


def _pick_candidate_timestamps(duration_sec: float, cuts: List[float], max_frames: int = 8) -> List[float]:
    if duration_sec <= 0.2:
        return [0.0]
    boundaries = [0.0] + [c for c in cuts if 0.15 < c < duration_sec - 0.15] + [duration_sec]
    mids: List[float] = []
    for a, b in zip(boundaries[:-1], boundaries[1:]):
        if b - a >= 0.2:
            mids.append(round((a + b) / 2.0, 2))
    if len(mids) < 3:
        n = min(6, max(4, int(math.ceil(duration_sec / 3.0))))
        mids = [round(duration_sec * (i + 0.5) / n, 2) for i in range(n)]
    if len(mids) > max_frames:
        step = len(mids) / float(max_frames)
        mids = [mids[int(i * step)] for i in range(max_frames)]
    # Clamp strictly within [0.05, duration_sec - 0.05]
    return [round(max(0.05, min(max(0.05, duration_sec - 0.08), t)), 2) for t in mids]


def prepare_upstream(source_mp4: str, out_dir: str) -> Dict[str, Any]:
    if not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cand_dir = out / "pass3_candidates"
    cand_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_video(source_mp4)
    vid_sha = sha256_file(source_mp4)
    dur = float(meta["duration_sec"])

    speech_windows = detect_speech_windows(source_mp4, dur, bool(meta["has_audio"]))
    detected_cuts = detect_scene_cuts(source_mp4)

    # Pass 2: Timestamped 0.5s (fps=2) contact sheet
    n_tiles = max(2, int(math.ceil(dur * 2.0)))
    cols = min(6, n_tiles)
    rows = int(math.ceil(n_tiles / cols))
    grid_path = str((out / "pass2_fps2_grid.jpg").resolve())

    font_ff = _pick_ffmpeg_fontfile()
    draw_opts = (
        f"drawtext=fontfile='{font_ff}':text='%{{pts\\:flt}}s':"
        "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.7"
    )
    vf_grid = f"fps=2,scale=270:-2,{draw_opts},tile={cols}x{rows}"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            source_mp4,
            "-vf",
            vf_grid,
            "-frames:v",
            "1",
            "-q:v",
            "3",
            grid_path,
        ],
        check=True,
    )

    # Pass 3: High-res candidate PNG frames at shot midpoints
    cand_ts = _pick_candidate_timestamps(dur, detected_cuts)
    candidate_frames: List[Dict[str, Any]] = []
    for idx, ts in enumerate(cand_ts, start=1):
        fp = str((cand_dir / f"cand_{idx:02d}_{ts:.2f}s.png").resolve())
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                source_mp4,
                "-frames:v",
                "1",
                fp,
            ],
            check=True,
        )
        candidate_frames.append({"index": idx, "ts_sec": ts, "path": fp})

    # Pass 1B: Dedicated audio-only MP3 extraction so eyes never drown out soft music beds, gasps, or SFX
    audio_only_path = ""
    if bool(meta["has_audio"]):
        audio_only_path = str((out / "pass1_source_audio.mp3").resolve())
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                source_mp4,
                "-vn",
                "-acodec",
                "libmp3lame",
                "-q:a",
                "2",
                audio_only_path,
            ],
            check=True,
        )

    challenge = {
        "gate_version": "2.0",
        "recommended_model": "gemini-4-neon",
        "source_video_path": os.path.abspath(source_mp4),
        "source_video_sha256": vid_sha,
        "duration_sec": dur,
        "width": int(meta["width"]),
        "height": int(meta["height"]),
        "fps": float(meta["fps"]),
        "has_audio": bool(meta["has_audio"]),
        "audio_only_mp3_path": audio_only_path,
        "speech_windows": speech_windows,
        "detected_cuts_sec": detected_cuts,
        "grid_path": grid_path,
        "candidate_frames": candidate_frames,
    }
    (out / "upstream_challenge.json").write_text(json.dumps(challenge, indent=2), encoding="utf-8")

    template = {
        "source_video_sha256": vid_sha,
        "analyst_model": "gemini-4-neon",
        "pass1": {
            "watched_native_mp4_with_audio": True,
            "listened_audio_only_mp3": bool(meta["has_audio"]),
            "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
            "verbatim_transcript": "Exact word-for-word transcript (or 'silent_visual')",
            "audio_wrapper": {
                "mic_type": "raw_iphone_mic (DEFAULT for UGC — NEVER prompt boom_broadcast or studio_lav on Wan 3.0 UGC!)",
                "music_bed": "none | soft_sitcom_acoustic | soft_piano | indie_guitar | moody_rnb_beat",
                "music_bed_span": "none (or e.g. '0.0-4.2s warm acoustic bed -> hard cut at 4.3s')",
                "audience_or_reaction_sfx": "none (or e.g. '4.5-5.2s sitcom studio audience OOOOOH gasp')",
                "sfx_list": [],
                "room_tone": "raw_iphone_room_air | outdoor_air | car_cabin | bustling_food_court",
            },
            "comedic_rhythm": "Describe setup, pause/cut timing, music hard-cut, and punchline landing (target final duration within +-25% of source)",
        },
        "pass2": {
            "watched_fps2_grid": True,
            "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
            "workflow": "workflow_c_multicam",
            "show_preset": "jubilee_dating_show",
            "cameras": [
                {
                    "id": "cam1",
                    "role": "scarlett_single",
                    "sample_ts": cand_ts[0] if cand_ts else 0.5,
                    "framing": "medium close-up",
                    "subject": "Scarlett",
                }
            ],
            "cut_sheet": [
                {
                    "t_start": 0.0,
                    "t_end": round(min(dur, 3.0), 2),
                    "cam": "cam1",
                    "layout": "single",
                    "l_cut_sec": 0.0,
                    "note": "Opening beat",
                }
            ],
        },
        "pass3": {
            "inspected_cam_frames": True,
            "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
            "viral_outfit_lock": {
                "locked": True,
                "wardrobe_tier": "plot_costume | context_silhouette | active_pvr_wardrobe",
                "outfit_notes": "Exact viral outfit silhouette / props to preserve (or selected from active PVR wardrobe)",
                "school_logo_swap": "none (or e.g. USC -> FLORIDA)",
            },
            "eye_lines": {
                "cam1": "looks slightly screen-right toward co-star",
            },
            "camera_tier": "Raw unedited iPhone camera (NEVER prompt 35mm mirrorless / sitcom camera / boom mic on UGC Reels!)",
            "lighting_preset": "Natural Smart HDR everyday indoor/outdoor practical light (real skin pores, zero studio polish)",
            "subtitle_style": "Clean zero-caption default (R-CAPTION)",
            "micro_beats": [
                {"t": "0.0-2.0s", "detail": "Opening micro-beat from candidate frames"},
                {"t": "2.0-end", "detail": "Payoff micro-beat"},
            ],
        },
        "motion_ref_beats": [
            {
                "beat_id": "beat_optional_01",
                "t_start": 0.0,
                "t_end": round(min(dur, 1.5), 2),
                "subject": "co_star_or_scarlett",
                "action_reason": "Optional: leave empty [] for 100% prompt_only Wan 3.0; populate only for tricky physical action beats",
                "engine": "wan3_video_ref | hf_mult_motion_control",
                "trimmed_clip_path": "",
                "anti_flag_changes": [
                    "fresh swapped face",
                    "different outfit/crop",
                    "100% fresh native audio",
                    "fresh EDL cut timing",
                ],
            }
        ],
        "harvested_assets": [
            {
                "asset_id": "sfx_optional_01",
                "kind": "sfx | prop_crop",
                "t_start": 0.0,
                "t_end": round(min(dur, 1.2), 2),
                "director_reason": "Optional: leave [] unless stealing a specific non-speech SFX/laugh/sting or prop cutout adds viral punch without cloning",
                "extracted_path": "",
                "anti_clone_hygiene": [
                    "short <=4.5s non-dialogue punctuation only (<25% of reel)",
                    "washed audio fingerprint (+0.4st pitch, 1.01x tempo, EQ, metadata stripped)",
                    "placed on fresh EDL timing over 100% fresh Wan 3.0 dialogue",
                ],
            }
        ],
    }
    (out / "reverse_blueprint_template.json").write_text(json.dumps(template, indent=2), encoding="utf-8")
    return challenge


def extract_cams(source_mp4: str, out_dir: str, cams_spec: str) -> Dict[str, Any]:
    if not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    meta = probe_video(source_mp4)
    dur = float(meta["duration_sec"])

    extracted: Dict[str, Dict[str, Any]] = {}
    for item in [x.strip() for x in cams_spec.split(",") if x.strip()]:
        if "=" not in item:
            raise ValueError(f"Invalid --cams item '{item}', expected name=seconds (e.g. cam1=20.2)")
        name, ts_raw = item.split("=", 1)
        name = re.sub(r"[^a-zA-Z0-9_-]", "", name.strip())
        ts = max(0.0, min(max(0.0, dur - 0.05), float(ts_raw.strip())))
        fp = str((out / f"src_{name}.png").resolve())
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                source_mp4,
                "-frames:v",
                "1",
                fp,
            ],
            check=True,
        )
        extracted[name] = {
            "ts_sec": round(ts, 3),
            "path": fp,
            "bytes": os.path.getsize(fp),
        }
    return {"source_video_path": os.path.abspath(source_mp4), "cams": extracted}


def trim_action(
    source_mp4: str,
    start_sec: float,
    end_sec: float,
    out_mp4: str,
    crop_box: str = "",
) -> Dict[str, Any]:
    if not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")
    meta = probe_video(source_mp4)
    src_dur = float(meta["duration_sec"])
    s = max(0.0, float(start_sec))
    e = min(src_dur, float(end_sec)) if src_dur > 0.0 else float(end_sec)
    if e <= s + 0.02:
        raise ValueError(f"Invalid trim window: start={start_sec}, end={end_sec} (source duration={src_dur})")

    vf_parts = [f"trim=start={s:.3f}:end={e:.3f}", "setpts=PTS-STARTPTS"]
    if str(crop_box or "").strip():
        parts = [p.strip() for p in str(crop_box).strip().split(":")]
        if len(parts) != 4:
            raise ValueError(f"Invalid --crop-box '{crop_box}', expected x:y:w:h")
        cx, cy, cw, ch = (int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
        if cx < 0 or cy < 0 or cw <= 0 or ch <= 0:
            raise ValueError(f"Invalid --crop-box dimensions '{crop_box}', expected x>=0,y>=0,w>0,h>0")
        vf_parts.append(f"crop={cw}:{ch}:{cx}:{cy}")
        vf_parts.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    vf_parts.append("setsar=1")
    vf = ",".join(vf_parts)

    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        source_mp4,
        "-vf",
        vf,
        "-an",
        "-map_metadata",
        "-1",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg trim-action failed:\n{res.stderr}")

    out_meta = probe_video(str(out_path))
    return {
        "ok": True,
        "out_mp4": os.path.abspath(str(out_path)),
        "start_sec": round(s, 3),
        "end_sec": round(e, 3),
        "duration_sec": out_meta["duration_sec"],
        "has_audio": bool(out_meta["has_audio"]),
        "sha256": sha256_file(str(out_path)),
    }


def _probe_audio_only(path: str) -> Dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {
        "duration_sec": round(dur, 3),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "has_video": any(s.get("codec_type") == "video" for s in streams),
    }


def extract_sfx(
    source_mp4: str,
    start_sec: float,
    end_sec: float,
    out_audio: str,
    pitch_semitones: float = 0.4,
    tempo: float = 1.01,
    highpass_hz: int = 75,
    lowpass_hz: int = 15500,
    wash: bool = True,
    max_dur_sec: float = MAX_HARVEST_SFX_SEC,
) -> Dict[str, Any]:
    if not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")
    meta = probe_video(source_mp4)
    if not meta["has_audio"]:
        raise ValueError(f"Source video has no audio stream: {source_mp4}")
    src_dur = float(meta["duration_sec"])
    s = max(0.0, float(start_sec))
    e = min(src_dur, float(end_sec)) if src_dur > 0.0 else float(end_sec)
    span = e - s
    if span <= 0.08:
        raise ValueError(f"Invalid extract-sfx window: start={start_sec}, end={end_sec} (source duration={src_dur})")
    if span > float(max_dur_sec):
        raise ValueError(
            f"Harvested SFX window {span:.2f}s exceeds anti-clone cap {float(max_dur_sec):.2f}s; "
            "harvest short non-dialogue punctuation only (never full dialogue tracks)."
        )

    af_parts = [
        f"atrim=start={s:.3f}:end={e:.3f}",
        "asetpts=PTS-STARTPTS",
        "aformat=sample_rates=48000:channel_layouts=stereo",
    ]
    if wash:
        pitch_factor = 2.0 ** (float(pitch_semitones) / 12.0)
        atempo_val = max(0.5, min(2.0, float(tempo) / pitch_factor))
        af_parts.extend(
            [
                f"asetrate=48000*{pitch_factor:.5f}",
                "aresample=48000",
                f"atempo={atempo_val:.5f}",
                f"highpass=f={int(highpass_hz)}",
                f"lowpass=f={int(lowpass_hz)}",
                "equalizer=f=2400:t=q:w=1.2:g=1.2",
            ]
        )

    est_dur = span / (float(tempo) if wash else 1.0)
    fi = min(0.02, max(0.005, est_dur * 0.12))
    fo = min(0.045, max(0.008, est_dur * 0.18))
    af_parts.append(f"afade=t=in:st=0:d={fi:.3f}")
    af_parts.append(f"afade=t=out:st={max(0.0, est_dur - fo):.3f}:d={fo:.3f}")

    out_path = Path(out_audio)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    codec_args = ["-c:a", "pcm_s16le"] if str(out_path).lower().endswith(".wav") else ["-c:a", "aac", "-b:a", "192k"]
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        source_mp4,
        "-vn",
        "-af",
        ",".join(af_parts),
        "-map_metadata",
        "-1",
        *codec_args,
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg extract-sfx failed:\n{res.stderr}")

    out_meta = _probe_audio_only(str(out_path))
    return {
        "ok": True,
        "out_audio": os.path.abspath(str(out_path)),
        "start_sec": round(s, 3),
        "end_sec": round(e, 3),
        "duration_sec": out_meta["duration_sec"],
        "has_audio": bool(out_meta["has_audio"]),
        "has_video": bool(out_meta["has_video"]),
        "washed": bool(wash),
        "pitch_semitones": float(pitch_semitones) if wash else 0.0,
        "tempo": float(tempo) if wash else 1.0,
        "sha256": sha256_file(str(out_path)),
    }


def extract_prop(
    source_mp4: str,
    ts_sec: float,
    crop_box: str,
    out_png: str,
) -> Dict[str, Any]:
    if not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")
    parts = [p.strip() for p in str(crop_box or "").strip().split(":")]
    if len(parts) != 4:
        raise ValueError(f"Invalid --crop-box '{crop_box}', expected x:y:w:h")
    cx, cy, cw, ch = (int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
    if cx < 0 or cy < 0 or cw <= 0 or ch <= 0:
        raise ValueError(f"Invalid --crop-box dimensions '{crop_box}', expected x>=0,y>=0,w>0,h>0")

    meta = probe_video(source_mp4)
    dur = float(meta["duration_sec"])
    ts = max(0.0, min(max(0.0, dur - 0.05), float(ts_sec)))

    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-ss",
        f"{ts:.3f}",
        "-i",
        source_mp4,
        "-vf",
        f"crop={cw}:{ch}:{cx}:{cy}",
        "-frames:v",
        "1",
        "-map_metadata",
        "-1",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg extract-prop failed:\n{res.stderr}")

    return {
        "ok": True,
        "out_png": os.path.abspath(str(out_path)),
        "ts_sec": round(ts, 3),
        "crop_box": f"{cx}:{cy}:{cw}:{ch}",
        "width": cw,
        "height": ch,
        "sha256": sha256_file(str(out_path)),
    }


def recommend_wardrobe(
    tier: str,
    active_wardrobe: List[Dict[str, Any]] | None = None,
    setting: str = "",
    recent_outfits: List[str] | None = None,
    source_outfit_notes: str = "",
) -> Dict[str, Any]:
    t = str(tier or "").strip().lower()
    if t not in VALID_WARDROBE_TIERS:
        raise ValueError(f"Invalid wardrobe tier '{tier}', expected one of {VALID_WARDROBE_TIERS}")

    st = str(setting or "").strip().lower()
    recent = {str(x).strip().upper() for x in (recent_outfits or []) if str(x).strip()}
    src_notes = str(source_outfit_notes or "").strip()

    if t == "plot_costume":
        return {
            "ok": True,
            "tier": "plot_costume",
            "selected_id": "SOURCE_PLOT_COSTUME",
            "lock_source_1to1": True,
            "wardrobe_prompt": src_notes or "Keep 100% exact source skit outfit/costume",
            "reason": "Outfit drives the skit premise/gag or mid-reel action_clothing",
        }

    if t == "context_silhouette":
        return {
            "ok": True,
            "tier": "context_silhouette",
            "selected_id": "CONTEXT_ADAPTED",
            "lock_source_1to1": False,
            "wardrobe_prompt": src_notes or f"Match {st or 'scene'} dress code and viral silhouette",
            "reason": f"Preserve scene dress code / silhouette for '{st or 'scene'}'",
        }

    # Tier 3: active_pvr_wardrobe (data-driven from locked Persona-Visits wardrobe pool; zero hardcoded outfits)
    pool = [item for item in (active_wardrobe or []) if isinstance(item, dict) and str(item.get("id") or "").strip()]
    if not pool:
        return {
            "ok": True,
            "tier": "active_pvr_wardrobe",
            "selected_id": "PENDING_INITIAL_PVR_WARDROBE",
            "lock_source_1to1": False,
            "wardrobe_prompt": "",
            "reason": "No active Persona-Visits wardrobe locked yet — lock initial PVR wardrobe first",
        }

    best_item = pool[0]
    best_score = -999
    for item in pool:
        cid = str(item["id"]).strip().upper()
        item_settings = [str(s).strip().lower() for s in (item.get("settings") or [])]
        score = 0
        if st and st in item_settings:
            score += 3
        if cid in recent:
            score -= 10
        if score > best_score:
            best_score = score
            best_item = item

    return {
        "ok": True,
        "tier": "active_pvr_wardrobe",
        "selected_id": str(best_item["id"]).strip(),
        "lock_source_1to1": False,
        "wardrobe_prompt": str(best_item.get("prompt") or best_item.get("wardrobe_prompt") or "").strip(),
        "score": best_score,
        "skipped_recent": sorted(recent),
        "reason": f"Selected from active Persona-Visits wardrobe for setting='{st or 'any'}', avoiding recent={sorted(recent)}",
    }


def verify_upstream(work_dir: str, blueprint_path: str = "") -> Dict[str, Any]:
    out = Path(work_dir)
    ch_path = out / "upstream_challenge.json"
    if not ch_path.exists():
        return {"ok": False, "fails": [f"missing_upstream_challenge:{ch_path}"]}

    ch = json.loads(ch_path.read_text(encoding="utf-8"))
    bp_path = Path(blueprint_path) if blueprint_path else (out / "reverse_blueprint.json")
    if not bp_path.exists():
        return {"ok": False, "fails": [f"missing_reverse_blueprint:{bp_path}"]}

    bp = json.loads(bp_path.read_text(encoding="utf-8"))
    fails: List[str] = []

    # 1. SHA-256 verification against live source video
    vid_path = str(ch.get("source_video_path") or "")
    if not vid_path or not os.path.exists(vid_path):
        fails.append(f"source_video_missing:{vid_path}")
    else:
        live_sha = sha256_file(vid_path)
        if live_sha != ch.get("source_video_sha256"):
            fails.append("source_video_changed_since_prepare")
        if bp.get("source_video_sha256") != live_sha:
            fails.append("blueprint_sha256_mismatch")

    # 2. Pass 1
    p1 = bp.get("pass1") if isinstance(bp.get("pass1"), dict) else {}
    gate_ver = str(ch.get("gate_version") or "1.0")
    if not p1:
        fails.append("missing_pass1")
    else:
        if p1.get("watched_native_mp4_with_audio") is not True:
            fails.append("pass1_native_watch_not_confirmed")
        if gate_ver >= "2.0" and ch.get("has_audio") and ch.get("audio_only_mp3_path"):
            if p1.get("listened_audio_only_mp3") is not True:
                fails.append("pass1_audio_only_mp3_listen_not_confirmed")
        if len(str(p1.get("verbatim_transcript") or "").strip()) < 3:
            fails.append("pass1_missing_verbatim_transcript")
        aw = p1.get("audio_wrapper")
        if not isinstance(aw, dict) or not aw:
            fails.append("pass1_missing_audio_wrapper")
        elif gate_ver >= "2.0":
            if not str(aw.get("music_bed_span") or "").strip():
                fails.append("pass1_missing_music_bed_span_explicit_none_or_timestamps")
            if not str(aw.get("audience_or_reaction_sfx") or "").strip():
                fails.append("pass1_missing_audience_or_reaction_sfx_explicit_none_or_timestamps")
        if len(str(p1.get("comedic_rhythm") or "").strip()) < 5:
            fails.append("pass1_missing_comedic_rhythm")
        if not str(p1.get("completed_at") or "").strip():
            fails.append("pass1_missing_completed_at")

    # 3. Pass 2
    p2 = bp.get("pass2") if isinstance(bp.get("pass2"), dict) else {}
    if not p2:
        fails.append("missing_pass2")
    else:
        if p2.get("watched_fps2_grid") is not True:
            fails.append("pass2_fps2_grid_not_confirmed")
        wf = str(p2.get("workflow") or "").strip()
        if wf not in VALID_WORKFLOWS:
            fails.append(f"pass2_invalid_workflow:{wf or 'missing'}")
        cams = p2.get("cameras")
        if not isinstance(cams, list) or len(cams) < 1:
            fails.append("pass2_requires_at_least_1_camera")
        cuts = p2.get("cut_sheet")
        if not isinstance(cuts, list) or len(cuts) < 1:
            fails.append("pass2_requires_at_least_1_cut_sheet_entry")
        if not str(p2.get("completed_at") or "").strip():
            fails.append("pass2_missing_completed_at")

    # 4. Pass 3
    p3 = bp.get("pass3") if isinstance(bp.get("pass3"), dict) else {}
    if not p3:
        fails.append("missing_pass3")
    else:
        if p3.get("inspected_cam_frames") is not True:
            fails.append("pass3_cam_frames_not_confirmed")
        vol = p3.get("viral_outfit_lock")
        if not isinstance(vol, dict) or not isinstance(vol.get("locked"), bool):
            fails.append("pass3_missing_viral_outfit_lock_decision")
        eyes = p3.get("eye_lines")
        if not isinstance(eyes, dict) or len(eyes) < 1:
            fails.append("pass3_missing_eye_lines")
        beats = p3.get("micro_beats")
        if not isinstance(beats, list) or len(beats) < 2:
            fails.append("pass3_requires_at_least_2_micro_beats")
        if not str(p3.get("completed_at") or "").strip():
            fails.append("pass3_missing_completed_at")

    # 5. Monotonic timestamps
    t1 = str(p1.get("completed_at") or "").strip()
    t2 = str(p2.get("completed_at") or "").strip()
    t3 = str(p3.get("completed_at") or "").strip()
    if t1 and t2 and t2 < t1:
        fails.append("pass2_completed_before_pass1")
    if t2 and t3 and t3 < t2:
        fails.append("pass3_completed_before_pass2")

    # 6. Optional harvested_assets hygiene check (backward-compatible when omitted or placeholder)
    harvested = bp.get("harvested_assets")
    if isinstance(harvested, list):
        for idx, item in enumerate(harvested):
            if not isinstance(item, dict):
                continue
            ext_path = str(item.get("extracted_path") or "").strip()
            if not ext_path:
                continue
            kind = str(item.get("kind") or "").strip().lower()
            if kind not in ("sfx", "prop_crop"):
                fails.append(f"harvested_assets[{idx}]_invalid_kind:{kind or 'missing'}")
            hyg = item.get("anti_clone_hygiene")
            if not isinstance(hyg, list) or not [x for x in hyg if str(x).strip()]:
                fails.append(f"harvested_assets[{idx}]_missing_anti_clone_hygiene")

    return {
        "ok": len(fails) == 0,
        "source_video_path": vid_path,
        "source_video_sha256": ch.get("source_video_sha256"),
        "workflow": p2.get("workflow"),
        "show_preset": p2.get("show_preset"),
        "camera_count": len(p2.get("cameras") or []) if isinstance(p2.get("cameras"), list) else 0,
        "fails": fails,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Code-Enforced 3-Pass Upstream Reverse-Engineering Gate ($0)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="Probe source, detect cuts/speech, build fps=2 grid & candidate frames")
    p_prep.add_argument("source_mp4", help="Path to source .mp4")
    p_prep.add_argument("--out", required=True, help="Output directory")

    p_ext = sub.add_parser("extract-cams", help="Extract clean full-res PNG frames at exact timestamps")
    p_ext.add_argument("source_mp4", help="Path to source .mp4")
    p_ext.add_argument("--out", required=True, help="Output directory")
    p_ext.add_argument("--cams", required=True, help="Comma list cam1=20.2,cam2=22.9,...")

    p_trim = sub.add_parser("trim-action", help="Trim audio-free metadata-stripped action beat clip for motion ref")
    p_trim.add_argument("source_mp4", help="Path to source .mp4")
    p_trim.add_argument("--start", type=float, required=True, help="Start timestamp in seconds")
    p_trim.add_argument("--end", type=float, required=True, help="End timestamp in seconds")
    p_trim.add_argument("--out", required=True, help="Output .mp4 path")
    p_trim.add_argument("--crop-box", default="", help="Optional crop box x:y:w:h")

    p_sfx = sub.add_parser("extract-sfx", help="Harvest short non-dialogue viral SFX/laugh/sting with anti-clone wash")
    p_sfx.add_argument("source_mp4", help="Path to source .mp4")
    p_sfx.add_argument("--start", type=float, required=True, help="Start timestamp in seconds")
    p_sfx.add_argument("--end", type=float, required=True, help="End timestamp in seconds")
    p_sfx.add_argument("--out", required=True, help="Output audio path (.wav or .m4a)")
    p_sfx.add_argument("--pitch-semitones", type=float, default=0.4, help="Pitch shift in semitones when washed (default 0.4)")
    p_sfx.add_argument("--tempo", type=float, default=1.01, help="Tempo factor when washed (default 1.01)")
    p_sfx.add_argument("--no-wash", action="store_true", help="Disable audio-fingerprint wash")
    p_sfx.add_argument("--max-dur", type=float, default=MAX_HARVEST_SFX_SEC, help="Max harvested SFX duration in seconds")

    p_prop = sub.add_parser("extract-prop", help="Surgically crop a visual prop / graphic card PNG from source .mp4")
    p_prop.add_argument("source_mp4", help="Path to source .mp4")
    p_prop.add_argument("--ts", type=float, required=True, help="Timestamp in seconds")
    p_prop.add_argument("--crop-box", required=True, help="Crop box x:y:w:h")
    p_prop.add_argument("--out", required=True, help="Output .png path")

    p_ward = sub.add_parser("recommend-wardrobe", help="Closet-agnostic Director wardrobe selector")
    p_ward.add_argument("--tier", required=True, choices=list(VALID_WARDROBE_TIERS), help="Wardrobe decision tier")
    p_ward.add_argument("--closet-json", default="", help="Optional JSON file path of active Persona-Visits wardrobe items")
    p_ward.add_argument("--setting", default="", help="Scene setting (e.g. bedroom, car_night, gym)")
    p_ward.add_argument("--recent", default="", help="Comma-separated recent wardrobe IDs to avoid repeating back-to-back")
    p_ward.add_argument("--source-outfit", default="", help="Source outfit notes for plot_costume or context_silhouette")

    p_ver = sub.add_parser("verify", help="Hard-verify 3-pass reverse_blueprint.json against upstream_challenge.json")
    p_ver.add_argument("work_dir", help="Upstream directory created by prepare")
    p_ver.add_argument("--blueprint", default="", help="Optional path to reverse_blueprint.json")

    args = ap.parse_args()
    if args.cmd == "prepare":
        res = prepare_upstream(args.source_mp4, args.out)
        print(json.dumps(res, indent=2))
        return 0
    elif args.cmd == "extract-cams":
        res = extract_cams(args.source_mp4, args.out, args.cams)
        print(json.dumps(res, indent=2))
        return 0
    elif args.cmd == "trim-action":
        res = trim_action(args.source_mp4, args.start, args.end, args.out, args.crop_box)
        print(json.dumps(res, indent=2))
        return 0
    elif args.cmd == "extract-sfx":
        res = extract_sfx(
            args.source_mp4,
            args.start,
            args.end,
            args.out,
            pitch_semitones=args.pitch_semitones,
            tempo=args.tempo,
            wash=not args.no_wash,
            max_dur_sec=args.max_dur,
        )
        print(json.dumps(res, indent=2))
        return 0
    elif args.cmd == "extract-prop":
        res = extract_prop(args.source_mp4, args.ts, args.crop_box, args.out)
        print(json.dumps(res, indent=2))
        return 0
    elif args.cmd == "recommend-wardrobe":
        recent_list = [x.strip() for x in args.recent.split(",") if x.strip()]
        closet_data: List[Dict[str, Any]] = []
        if args.closet_json:
            closet_data = json.loads(Path(args.closet_json).read_text(encoding="utf-8"))
        res = recommend_wardrobe(
            args.tier,
            active_wardrobe=closet_data,
            setting=args.setting,
            recent_outfits=recent_list,
            source_outfit_notes=args.source_outfit,
        )
        print(json.dumps(res, indent=2))
        return 0
    else:
        res = verify_upstream(args.work_dir, args.blueprint)
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
