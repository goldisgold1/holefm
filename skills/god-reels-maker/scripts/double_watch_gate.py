#!/usr/bin/env python3
"""Code-Enforced Multi-Pass Reel Watch Gate v2.0 ($0 Local FFmpeg).

Prevents AI agents from skimming a video once or rubber-stamping a render without inspecting
every 0.5s micro-beat, face/hands close-up, uncropped edges/cuts, source fidelity, and audio sync.

Modes:
  --mode standard (default, 2-pass):
      Solo talking heads & simple loops (1 native .mp4 watch + 0.5s grid & face/hands strip + 3 challenge timestamps + 7 defect lines).
  --mode skit (3-pass multi-rewatch):
      Multi-cam, POV & comedic skits (2+ separate full native .mp4 watches + 360px 0.5s grid + uncropped 9:16 cut/corner-edge grid
      + 5 challenge timestamps + 10 skit defect lines + optional --source side-by-side SOURCE vs FINAL strip).

Subcommands:
  prepare <video_mp4> --out <audit_dir> [--mode standard|skit] [--source <source_mp4>]
  verify <audit_dir> [--audit <watch_audit.json>]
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
from typing import Any, Dict, List


REQUIRED_DEFECT_LINES = [
    "FACE",
    "HANDS_BODY",
    "SHIRT_TEXT_PROPS",
    "LIP_SYNC_AUDIO",
    "BACKGROUND_LIGHT",
    "CUTS_TIMING",
    "CAPTIONS_CLEAN",
]

SKIT_EXTRA_DEFECT_LINES = [
    "CORNER_EDGES_CLEAN",
    "WIDE_IDENTITY_LOCK",
    "SOURCE_FIDELITY_RHYTHM",
]

SKIT_REQUIRED_DEFECT_LINES = REQUIRED_DEFECT_LINES + SKIT_EXTRA_DEFECT_LINES

SOURCE_FIDELITY_KEYS = (
    "opening_0s_match",
    "blocking_and_costar_action",
    "dialogue_and_gag_continuity",
    "lighting_and_audio_energy",
    "source_audio_layers_verified",
)
MAX_SOURCE_DURATION_DRIFT_RATIO = 0.25

WIN_FONT = "C\\:/Windows/Fonts/arialbd.ttf"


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
    return {
        "duration_sec": round(dur, 3),
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "r_frame_rate": str(v.get("r_frame_rate") or ""),
        "has_audio": has_audio,
    }


def _round_half(val: float, max_dur: float) -> float:
    r = round(val * 2.0) / 2.0
    r = max(0.0, min(max(0.0, max_dur - 0.1), r))
    return round(r, 1)


def _pick_challenge_timestamps(dur: float, count: int = 3) -> List[float]:
    if count >= 5:
        if dur <= 2.0:
            return [round(dur * f, 1) for f in (0.0, 0.25, 0.50, 0.75, 0.92)]
        pts = [
            0.0,
            _round_half(dur * 0.25, dur),
            _round_half(dur * 0.50, dur),
            _round_half(dur * 0.75, dur),
            round(max(0.0, dur - 0.3), 1),
        ]
        if len(set(pts)) < 5:
            pts = [round(dur * f, 1) for f in (0.0, 0.25, 0.50, 0.75, 0.92)]
        return sorted(pts)

    if dur <= 1.5:
        return [0.0, round(dur * 0.5, 1), round(max(0.0, dur - 0.2), 1)]
    t1 = _round_half(min(0.5, dur * 0.15), dur)
    t2 = _round_half(dur * 0.5, dur)
    t3 = _round_half(max(t2 + 0.5, dur - 0.5), dur)
    # Deduplicate cleanly while keeping 3 distinct timestamps
    pts = [t1, t2, t3]
    if len(set(pts)) < 3:
        pts = [round(dur * 0.15, 1), round(dur * 0.50, 1), round(dur * 0.85, 1)]
    return pts


def _detect_scene_cuts(path: str, threshold: float = 0.24) -> List[float]:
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


def _build_skit_edge_cut_grid(video_mp4: str, dur: float, out: Path, font_ff: str) -> str:
    cuts = _detect_scene_cuts(video_mp4, threshold=0.24)
    raw_ts: List[float] = [min(0.05, max(0.0, dur - 0.05))]
    if cuts:
        for c in cuts:
            raw_ts.append(max(0.05, min(max(0.05, dur - 0.08), c - 0.12)))
            raw_ts.append(max(0.05, min(max(0.05, dur - 0.08), c + 0.15)))
    else:
        for frac in (0.20, 0.35, 0.50, 0.65, 0.80):
            raw_ts.append(max(0.05, min(max(0.05, dur - 0.08), dur * frac)))
    raw_ts.append(max(0.05, dur - 0.15))

    dedup: List[float] = []
    for t in sorted(raw_ts):
        if not dedup or (t - dedup[-1]) >= 0.22:
            dedup.append(round(t, 2))
    if len(dedup) < 4:
        dedup = [round(max(0.02, min(max(0.02, dur - 0.05), dur * f)), 2) for f in (0.02, 0.30, 0.65, 0.92)]
    if len(dedup) > 8:
        # Keep first, last, and 6 evenly spaced middle cut boundaries
        mid = dedup[1:-1]
        step = len(mid) / 6.0
        dedup = [dedup[0]] + [mid[int(i * step)] for i in range(6)] + [dedup[-1]]

    grid_path = str((out / "pass3_skit_edge_and_cut_grid.jpg").resolve())
    tmp_frames: List[str] = []
    for idx, ts in enumerate(dedup):
        fp = str(out / f"_edge_tmp_{idx}.jpg")
        draw_t = (
            f"drawtext=fontfile='{font_ff}':text='EDGE t={ts:.2f}s':"
            "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.75"
        )
        vf = f"scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2:black,{draw_t}"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", video_mp4, "-vf", vf, "-frames:v", "1", "-q:v", "2", fp],
            check=True,
        )
        tmp_frames.append(fp)

    cols = min(4, len(tmp_frames))
    rows = int(math.ceil(len(tmp_frames) / float(cols)))
    # Pad last row with black frames if needed for clean xstack/vstack
    while len(tmp_frames) < cols * rows:
        pad_fp = str(out / f"_edge_pad_{len(tmp_frames)}.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=360x640:d=0.1", "-frames:v", "1", pad_fp],
            check=True,
        )
        tmp_frames.append(pad_fp)

    row_imgs: List[str] = []
    for r in range(rows):
        row_fp = str(out / f"_edge_row_{r}.jpg")
        chunk = tmp_frames[r * cols : (r + 1) * cols]
        cmd = ["ffmpeg", "-y", "-v", "error"]
        for fp in chunk:
            cmd.extend(["-i", fp])
        cmd.extend(["-filter_complex", f"hstack=inputs={len(chunk)}", "-q:v", "2", row_fp])
        subprocess.run(cmd, check=True)
        row_imgs.append(row_fp)

    if len(row_imgs) == 1:
        os.replace(row_imgs[0], grid_path)
    else:
        vcmd = ["ffmpeg", "-y", "-v", "error"]
        for rp in row_imgs:
            vcmd.extend(["-i", rp])
        vcmd.extend(["-filter_complex", f"vstack=inputs={len(row_imgs)}", "-q:v", "2", grid_path])
        subprocess.run(vcmd, check=True)
        for rp in row_imgs:
            try:
                os.remove(rp)
            except OSError:
                pass
    for fp in tmp_frames:
        try:
            os.remove(fp)
        except OSError:
            pass
    return grid_path


def _build_source_vs_final_strip(source_mp4: str, src_dur: float, final_mp4: str, fin_dur: float, out: Path, font_ff: str) -> str:
    strip_path = str((out / "pass3_source_vs_final_strip.jpg").resolve())
    fracs = [0.02, 0.25, 0.50, 0.75, 0.92]
    src_frames: List[str] = []
    fin_frames: List[str] = []
    for idx, frac in enumerate(fracs):
        s_ts = max(0.0, min(max(0.0, src_dur - 0.08), src_dur * frac))
        f_ts = max(0.0, min(max(0.0, fin_dur - 0.08), fin_dur * frac))
        s_fp = str(out / f"_svf_src_{idx}.jpg")
        f_fp = str(out / f"_svf_fin_{idx}.jpg")
        s_draw = (
            f"drawtext=fontfile='{font_ff}':text='SRC t={s_ts:.1f}s':"
            "x=8:y=8:fontsize=20:fontcolor=cyan:box=1:boxcolor=black@0.75"
        )
        f_draw = (
            f"drawtext=fontfile='{font_ff}':text='FIN t={f_ts:.1f}s':"
            "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.75"
        )
        vf_base = "scale=320:568:force_original_aspect_ratio=decrease,pad=320:568:(ow-iw)/2:(oh-ih)/2:black,"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{s_ts:.3f}", "-i", source_mp4, "-vf", vf_base + s_draw, "-frames:v", "1", "-q:v", "2", s_fp],
            check=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{f_ts:.3f}", "-i", final_mp4, "-vf", vf_base + f_draw, "-frames:v", "1", "-q:v", "2", f_fp],
            check=True,
        )
        src_frames.append(s_fp)
        fin_frames.append(f_fp)

    top_row = str(out / "_svf_top.jpg")
    bot_row = str(out / "_svf_bot.jpg")
    for row_fp, frames in [(top_row, src_frames), (bot_row, fin_frames)]:
        cmd = ["ffmpeg", "-y", "-v", "error"]
        for fp in frames:
            cmd.extend(["-i", fp])
        cmd.extend(["-filter_complex", f"hstack=inputs={len(frames)}", "-q:v", "2", row_fp])
        subprocess.run(cmd, check=True)

    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", top_row, "-i", bot_row, "-filter_complex", "vstack=inputs=2", "-q:v", "2", strip_path],
        check=True,
    )
    for fp in src_frames + fin_frames + [top_row, bot_row]:
        try:
            os.remove(fp)
        except OSError:
            pass
    return strip_path


def prepare_audit(video_mp4: str, out_dir: str, mode: str = "standard", source_mp4: str = "") -> Dict[str, Any]:
    if not os.path.exists(video_mp4):
        raise FileNotFoundError(f"Video not found: {video_mp4}")
    mode_norm = str(mode or "standard").strip().lower()
    if mode_norm not in ("standard", "skit"):
        raise ValueError(f"Invalid watch gate mode '{mode}', expected 'standard' or 'skit'")
    if source_mp4 and not os.path.exists(source_mp4):
        raise FileNotFoundError(f"Source video not found: {source_mp4}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    meta = probe_video(video_mp4)
    vid_sha = sha256_file(video_mp4)
    dur = float(meta["duration_sec"])
    w, h = int(meta["width"]), int(meta["height"])
    font_ff = _pick_ffmpeg_fontfile()

    # 1. pass2_fps2_grid.jpg (0.5s fps=2 with burnt-in PTS timestamps; 360px on skit mode)
    n_tiles = max(2, int(math.ceil(dur * 2.0)))
    cols = min(5, n_tiles)
    rows = int(math.ceil(n_tiles / cols))
    grid_path = str((out / "pass2_fps2_grid.jpg").resolve())
    tile_w = 360 if mode_norm == "skit" else 270

    draw_opts = (
        f"drawtext=fontfile='{font_ff}':text='%{{pts\\:flt}}s':"
        "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.7"
    )
    vf_grid = f"fps=2,scale={tile_w}:-2,{draw_opts},tile={cols}x{rows}"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", video_mp4, "-vf", vf_grid, "-frames:v", "1", "-q:v", "3", grid_path],
        check=True,
    )

    # 2. pass2_face_hands_strip.jpg (4 zoomed upper-body/face/hands frames at 25/45/70/90%)
    strip_path = str((out / "pass2_face_hands_strip.jpg").resolve())
    fracs = [0.25, 0.45, 0.70, 0.90]
    crop_w = max(2, int(round(w * 0.85)) // 2 * 2)
    crop_h = max(2, int(round(h * 0.70)) // 2 * 2)
    crop_x = max(0, (w - crop_w) // 2)
    crop_y = 0

    tmp_frames: List[str] = []
    for idx, frac in enumerate(fracs):
        ts = max(0.0, min(max(0.0, dur - 0.1), dur * frac))
        fp = str(out / f"_strip_tmp_{idx}.jpg")
        draw_t = (
            f"drawtext=fontfile='{font_ff}':text='t={ts:.2f}s':"
            "x=8:y=8:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.7"
        )
        vf_crop = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale=360:-2,{draw_t}"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{ts:.3f}", "-i", video_mp4, "-vf", vf_crop, "-frames:v", "1", "-q:v", "2", fp],
            check=True,
        )
        tmp_frames.append(fp)

    hstack_cmd = ["ffmpeg", "-y", "-v", "error"]
    for fp in tmp_frames:
        hstack_cmd.extend(["-i", fp])
    hstack_cmd.extend(["-filter_complex", f"hstack=inputs={len(tmp_frames)}", "-q:v", "2", strip_path])
    subprocess.run(hstack_cmd, check=True)
    for fp in tmp_frames:
        try:
            os.remove(fp)
        except OSError:
            pass

    # 3. Optional Skit Pass 3 uncropped 9:16 edge/cut grid
    edge_cut_grid_path = ""
    if mode_norm == "skit":
        edge_cut_grid_path = _build_skit_edge_cut_grid(video_mp4, dur, out, font_ff)

    # 4. Optional Source-vs-Final side-by-side comparison strip + Source duration & upstream SFX/music parity lock
    src_abs = ""
    src_sha = ""
    src_dur = 0.0
    svf_strip_path = ""
    upstream_audio_layers: List[str] = []
    if source_mp4:
        src_abs = os.path.abspath(source_mp4)
        src_sha = sha256_file(source_mp4)
        src_meta = probe_video(source_mp4)
        src_dur = float(src_meta["duration_sec"])
        svf_strip_path = _build_source_vs_final_strip(source_mp4, src_dur, video_mp4, dur, out, font_ff)
        # Auto-discover sibling upstream/reverse_blueprint.json to hard-check logged music beds & reaction SFX
        for cand_bp in (out.parent / "upstream" / "reverse_blueprint.json", out.parent.parent / "upstream" / "reverse_blueprint.json"):
            if cand_bp.exists():
                try:
                    bp_data = json.loads(cand_bp.read_text(encoding="utf-8"))
                    aw = ((bp_data.get("pass1") or {}).get("audio_wrapper") or {})
                    mb = str(aw.get("music_bed") or "").strip()
                    mbs = str(aw.get("music_bed_span") or "").strip()
                    aud = str(aw.get("audience_or_reaction_sfx") or "").strip()
                    if mb and mb.lower() != "none":
                        upstream_audio_layers.append(f"music_bed:{mb}" + (f" ({mbs})" if mbs and mbs.lower() != "none" else ""))
                    elif mbs and mbs.lower() != "none":
                        upstream_audio_layers.append(f"music_bed_span:{mbs}")
                    if aud and aud.lower() != "none":
                        upstream_audio_layers.append(f"audience_sfx:{aud}")
                    for sx in (aw.get("sfx_list") or []):
                        sxt = str(sx or "").strip()
                        if sxt and sxt.lower() != "none":
                            upstream_audio_layers.append(f"sfx:{sxt}")
                except Exception:
                    pass
                break

    req_defects = SKIT_REQUIRED_DEFECT_LINES if mode_norm == "skit" else REQUIRED_DEFECT_LINES
    challenge_ts = _pick_challenge_timestamps(dur, count=(5 if mode_norm == "skit" else 3))
    challenge: Dict[str, Any] = {
        "gate_version": "2.1",
        "mode": mode_norm,
        "required_model": "gemini-4-neon",
        "required_rewatches": 3 if mode_norm == "skit" else 2,
        "min_native_mp4_watches": 2 if mode_norm == "skit" else 1,
        "video_path": os.path.abspath(video_mp4),
        "video_sha256": vid_sha,
        "duration_sec": dur,
        "width": w,
        "height": h,
        "has_audio": bool(meta["has_audio"]),
        "grid_path": grid_path,
        "strip_path": strip_path,
        "challenge_timestamps_sec": challenge_ts,
        "required_defect_lines": req_defects,
    }
    if edge_cut_grid_path:
        challenge["edge_cut_grid_path"] = edge_cut_grid_path
    if svf_strip_path:
        challenge["source_video_path"] = src_abs
        challenge["source_video_sha256"] = src_sha
        challenge["source_duration_sec"] = src_dur
        challenge["max_duration_drift_ratio"] = MAX_SOURCE_DURATION_DRIFT_RATIO
        challenge["upstream_audio_layers"] = upstream_audio_layers
        challenge["source_vs_final_strip_path"] = svf_strip_path

    ch_path = out / "challenge.json"
    ch_path.write_text(json.dumps(challenge, indent=2), encoding="utf-8")

    pass1_tpl: Dict[str, Any] = {
        "watched_native_mp4_with_audio": True,
        "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
        "heard_transcript_or_audio": "Exact heard speech / audio notes from Pass 1 native watch",
        "beats": [
            {"t": "0.0-3.0s", "note": "Opening beat"},
            {"t": "3.0-end", "note": "Payoff beat"},
        ],
    }
    if mode_norm == "skit":
        pass1_tpl["clipped_syllables_or_laughs_check"] = "Verified zero clipped words/laughs at cut boundaries and final 0.3s"
        pass1_tpl["audio_sfx_sync_check"] = "Verified dialogue, bleep/laugh/SFX timing, and room tone continuity"

    template: Dict[str, Any] = {
        "video_sha256": vid_sha,
        "mode": mode_norm,
        "watcher_model": "gemini-4-neon",
        "pass1": pass1_tpl,
        "pass2": {
            "watched_fps2_grid": True,
            "watched_face_hands_strip": True,
            "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
            "challenge_answers": {f"{t:.1f}s": "Concrete visual description from pass2_fps2_grid.jpg (>15 chars)" for t in challenge_ts},
            "pass2_new_catches": ["none_verified (or exact micro-defect caught on Pass 2)"],
            "defect_checks": {k: "PASS" for k in req_defects},
            "defect_notes": {k: "short evidence note" for k in req_defects},
        },
        "overall_verdict": "PASS",
    }
    if mode_norm == "skit" or svf_strip_path:
        p3_tpl: Dict[str, Any] = {
            "rewatched_native_mp4_second_time": True,
            "native_mp4_watch_count": 2,
            "watched_skit_edge_and_cut_grid": bool(edge_cut_grid_path),
            "watched_source_vs_final_strip": bool(svf_strip_path),
            "completed_at": "YYYY-MM-DDTHH:MM:SSZ",
            "pass3_rewatch_catches": ["none_verified (or exact wide-shot/edge/source issue caught on Pass 3 rewatch)"],
        }
        if svf_strip_path:
            p3_tpl["source_fidelity_notes"] = {
                "opening_0s_match": "Verified Cut #1 at 0.0s matches source opening shot framing and action",
                "blocking_and_costar_action": "Verified physical blocking, eye-lines, and co-star actions match source",
                "dialogue_and_gag_continuity": "Verified 100% verbatim lines/gag continuity with zero pre-censoring",
                "lighting_and_audio_energy": "Verified raw iPhone-mic realism (zero studio/boom sheen, loudnorm=false) and pacing parity",
                "source_audio_layers_verified": (
                    "Verified every logged upstream music bed / audience gasp / SFX layer is present & synced in final.mp4: "
                    + ("; ".join(upstream_audio_layers) if upstream_audio_layers else "none_in_source")
                ),
            }
        template["pass3"] = p3_tpl

    (out / "watch_audit_template.json").write_text(json.dumps(template, indent=2), encoding="utf-8")
    return challenge


def verify_audit(audit_dir: str, audit_path: str = "") -> Dict[str, Any]:
    out = Path(audit_dir)
    ch_path = out / "challenge.json"
    if not ch_path.exists():
        return {"ok": False, "fails": [f"missing_challenge_json:{ch_path}"]}

    ch = json.loads(ch_path.read_text(encoding="utf-8"))
    ap = Path(audit_path) if audit_path else (out / "watch_audit.json")
    if not ap.exists():
        return {"ok": False, "fails": [f"missing_watch_audit_json:{ap}"]}

    audit = json.loads(ap.read_text(encoding="utf-8"))
    fails: List[str] = []
    mode_norm = str(ch.get("mode") or "standard").strip().lower()

    # 1. SHA-256 verification against live video on disk
    vid_path = str(ch.get("video_path") or "")
    if not vid_path or not os.path.exists(vid_path):
        fails.append(f"video_missing_on_disk:{vid_path}")
    else:
        live_sha = sha256_file(vid_path)
        if live_sha != ch.get("video_sha256"):
            fails.append("video_changed_since_prepare")
        if audit.get("video_sha256") != live_sha:
            fails.append("audit_sha256_mismatch")

    # 2. Pass 1 verification
    p1 = audit.get("pass1") if isinstance(audit.get("pass1"), dict) else {}
    if not p1:
        fails.append("missing_pass1")
    else:
        if p1.get("watched_native_mp4_with_audio") is not True:
            fails.append("pass1_native_watch_not_confirmed")
        if len(str(p1.get("heard_transcript_or_audio") or "").strip()) < 5:
            fails.append("pass1_missing_heard_transcript_or_audio")
        beats = p1.get("beats")
        if not isinstance(beats, list) or len(beats) < 2:
            fails.append("pass1_requires_at_least_2_beats")
        if not str(p1.get("completed_at") or "").strip():
            fails.append("pass1_missing_completed_at")
        if mode_norm == "skit":
            if len(str(p1.get("clipped_syllables_or_laughs_check") or "").strip()) < 10:
                fails.append("pass1_skit_missing_clipped_syllables_or_laughs_check")
            if len(str(p1.get("audio_sfx_sync_check") or "").strip()) < 10:
                fails.append("pass1_skit_missing_audio_sfx_sync_check")

    # 3. Pass 2 verification
    p2 = audit.get("pass2") if isinstance(audit.get("pass2"), dict) else {}
    p1_ts = str(p1.get("completed_at") or "").strip()
    p2_ts = str(p2.get("completed_at") or "").strip()
    if not p2:
        fails.append("missing_pass2")
    else:
        if p2.get("watched_fps2_grid") is not True:
            fails.append("pass2_fps2_grid_not_confirmed")
        if p2.get("watched_face_hands_strip") is not True:
            fails.append("pass2_face_hands_strip_not_confirmed")
        if not p2_ts:
            fails.append("pass2_missing_completed_at")
        elif p1_ts and p2_ts < p1_ts:
            fails.append("pass2_completed_before_pass1")

        # Challenge timestamp answers
        ans = p2.get("challenge_answers") if isinstance(p2.get("challenge_answers"), dict) else {}
        for t in ch.get("challenge_timestamps_sec") or []:
            key_s = f"{float(t):.1f}s"
            val = str(ans.get(key_s) or ans.get(str(t)) or "").strip()
            if len(val) < 16:
                fails.append(f"pass2_missing_or_short_challenge_answer:{key_s}")

        if "pass2_new_catches" not in p2:
            fails.append("pass2_missing_new_catches_field")

        # Defect lines (7 in standard, 10 in skit)
        req_lines = ch.get("required_defect_lines") or (SKIT_REQUIRED_DEFECT_LINES if mode_norm == "skit" else REQUIRED_DEFECT_LINES)
        dchecks = p2.get("defect_checks") if isinstance(p2.get("defect_checks"), dict) else {}
        failed_lines = []
        for line in req_lines:
            v = str(dchecks.get(line) or "").strip().upper()
            if v not in ("PASS", "FAIL"):
                fails.append(f"pass2_invalid_or_missing_defect_line:{line}")
            elif v == "FAIL":
                failed_lines.append(line)
        if failed_lines:
            fails.append(f"defect_lines_failed:{','.join(failed_lines)}")

    # 4. Pass 3 verification (mandatory on --mode skit or when --source strip was generated)
    has_source_strip = bool(ch.get("source_vs_final_strip_path"))
    if mode_norm == "skit" or has_source_strip:
        p3 = audit.get("pass3") if isinstance(audit.get("pass3"), dict) else {}
        if not p3:
            fails.append("missing_pass3_skit_rewatch")
        else:
            p3_ts = str(p3.get("completed_at") or "").strip()
            if not p3_ts:
                fails.append("pass3_missing_completed_at")
            elif p2_ts and p3_ts < p2_ts:
                fails.append("pass3_completed_before_pass2")

            if mode_norm == "skit":
                if p3.get("rewatched_native_mp4_second_time") is not True:
                    fails.append("pass3_second_native_watch_not_confirmed")
                try:
                    n_watches = int(p3.get("native_mp4_watch_count") or 0)
                except (TypeError, ValueError):
                    n_watches = 0
                if n_watches < 2:
                    fails.append("pass3_requires_at_least_2_native_mp4_watches")
                if p3.get("watched_skit_edge_and_cut_grid") is not True:
                    fails.append("pass3_edge_and_cut_grid_not_confirmed")
                catches = p3.get("pass3_rewatch_catches")
                if not isinstance(catches, list) or not [x for x in catches if str(x).strip()]:
                    fails.append("pass3_missing_rewatch_catches")

            if has_source_strip:
                src_p = str(ch.get("source_video_path") or "")
                if src_p and os.path.exists(src_p):
                    if sha256_file(src_p) != ch.get("source_video_sha256"):
                        fails.append("source_video_changed_since_prepare")
                if p3.get("watched_source_vs_final_strip") is not True:
                    fails.append("pass3_source_vs_final_strip_not_confirmed")
                sfn = p3.get("source_fidelity_notes") if isinstance(p3.get("source_fidelity_notes"), dict) else {}
                g_ver = str(ch.get("gate_version") or "2.0")
                req_sfn = SOURCE_FIDELITY_KEYS if g_ver >= "2.1" else SOURCE_FIDELITY_KEYS[:4]
                for k in req_sfn:
                    if len(str(sfn.get(k) or "").strip()) < 12:
                        fails.append(f"pass3_missing_or_short_source_fidelity:{k}")
                # Hard-enforce <= +-25% pacing parity vs source video (prevents sluggish dead-air bloat)
                src_dur_v = float(ch.get("source_duration_sec") or 0.0)
                fin_dur_v = float(ch.get("duration_sec") or 0.0)
                max_drift = float(ch.get("max_duration_drift_ratio") or MAX_SOURCE_DURATION_DRIFT_RATIO)
                if g_ver >= "2.1" and src_dur_v >= 2.0 and fin_dur_v > 0.0:
                    drift_ratio = abs(fin_dur_v - src_dur_v) / src_dur_v
                    if drift_ratio > max_drift:
                        fails.append(
                            f"pass3_duration_drift_exceeds_{int(max_drift*100)}pct:final={fin_dur_v:.2f}s_src={src_dur_v:.2f}s_drift={drift_ratio*100:.1f}pct"
                        )
                # Hard-enforce upstream logged music beds & audience/reaction SFX are NEVER silently dropped
                up_layers = ch.get("upstream_audio_layers") or []
                if g_ver >= "2.1" and up_layers:
                    sal = str(sfn.get("source_audio_layers_verified") or "").strip().lower()
                    if (not sal) or ("none_in_source" in sal) or ("skipped" in sal) or ("omitted" in sal):
                        fails.append(f"pass3_dropped_upstream_audio_layers:{len(up_layers)}_logged_in_blueprint")

    verdict = str(audit.get("overall_verdict") or "").strip().upper()
    if verdict != "PASS":
        fails.append(f"overall_verdict_not_pass:{verdict or 'missing'}")

    return {
        "ok": len(fails) == 0,
        "mode": mode_norm,
        "video_path": vid_path,
        "video_sha256": ch.get("video_sha256"),
        "overall_verdict": verdict,
        "fails": fails,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Code-Enforced Multi-Pass Reel Watch Gate v2.0 ($0)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="Generate fps=2 grid + face/hands strip (+ skit edge/cut & source comparison)")
    p_prep.add_argument("video_mp4", help="Path to .mp4 to audit")
    p_prep.add_argument("--out", required=True, help="Output audit directory")
    p_prep.add_argument("--mode", choices=["standard", "skit"], default="standard", help="Audit strictness mode")
    p_prep.add_argument("--source", default="", help="Optional original source .mp4 for side-by-side SOURCE vs FINAL strip")

    p_ver = sub.add_parser("verify", help="Verify watch_audit.json against challenge.json and video SHA-256")
    p_ver.add_argument("audit_dir", help="Audit directory created by prepare")
    p_ver.add_argument("--audit", default="", help="Optional path to watch_audit.json")

    args = ap.parse_args()
    if args.cmd == "prepare":
        res = prepare_audit(args.video_mp4, args.out, mode=args.mode, source_mp4=args.source)
        print(json.dumps(res, indent=2))
        return 0
    else:
        res = verify_audit(args.audit_dir, args.audit)
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
