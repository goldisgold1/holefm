#!/usr/bin/env python3
"""
outlier_forensics.py — Stage 1 Beat, Scene-Cut, Silence & Format Forensics for God Reels Maker v3.0.
Extracts deterministic FFmpeg/FFprobe + librosa/RMS beat-drop telemetry from any reference outlier .mp4,
dumps keyframe stills, writes forensics.json + VIDEO.md, and recommends the Wave-1 Kling 4.0 playbook.
"""
import argparse
import json
import math
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

try:
    import librosa  # type: ignore
    HAS_LIBROSA = True
except Exception:
    HAS_LIBROSA = False


def run_cmd(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe_video(video_path: str) -> dict:
    p = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,bit_rate,size",
        "-show_entries", "stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels",
        "-of", "json",
        video_path,
    ])
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr.strip()}")
    raw = json.loads(p.stdout or "{}")
    v_stream = next((s for s in raw.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in raw.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps_str = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "30/1"
    try:
        num, den = fps_str.split("/")
        fps = round(float(num) / max(float(den), 1.0), 3)
    except Exception:
        fps = 30.0
    duration = float((raw.get("format") or {}).get("duration") or 0.0)
    return {
        "duration_sec": round(duration, 3),
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "fps": fps,
        "video_codec": v_stream.get("codec_name", ""),
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name", "") if a_stream else "",
        "audio_sample_rate": int(a_stream.get("sample_rate") or 0) if a_stream else 0,
        "size_bytes": int((raw.get("format") or {}).get("size") or 0),
    }


def detect_scene_cuts(video_path: str, threshold: float = 0.30) -> list:
    p = run_cmd([
        "ffmpeg", "-hide_banner", "-i", video_path,
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-an", "-f", "null", "-",
    ])
    cuts = []
    for line in (p.stderr or "").splitlines():
        m = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
        if m:
            t = round(float(m.group(1)), 3)
            if t > 0.15 and (not cuts or t - cuts[-1] > 0.25):
                cuts.append(t)
    return cuts


def detect_silences(video_path: str, duration_sec: float, noise_db: float = -32.0, min_dur: float = 0.25) -> dict:
    p = run_cmd([
        "ffmpeg", "-hide_banner", "-i", video_path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}",
        "-vn", "-f", "null", "-",
    ])
    silences = []
    cur_start = None
    for line in (p.stderr or "").splitlines():
        ms = re.search(r"silence_start:\s*([0-9.]+)", line)
        if ms:
            cur_start = float(ms.group(1))
        me = re.search(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line)
        if me:
            end_t = float(me.group(1))
            dur = float(me.group(2))
            start_t = cur_start if cur_start is not None else max(0.0, end_t - dur)
            silences.append({"start": round(start_t, 3), "end": round(end_t, 3), "duration": round(dur, 3)})
            cur_start = None
    if cur_start is not None and duration_sec > cur_start:
        silences.append({
            "start": round(cur_start, 3),
            "end": round(duration_sec, 3),
            "duration": round(duration_sec - cur_start, 3),
        })

    # Invert silences -> active audio/speech windows
    active = []
    cursor = 0.0
    for s in silences:
        if s["start"] - cursor >= 0.08:
            active.append({"start": round(cursor, 3), "end": round(s["start"], 3), "duration": round(s["start"] - cursor, 3)})
        cursor = max(cursor, s["end"])
    if duration_sec - cursor >= 0.08:
        active.append({"start": round(cursor, 3), "end": round(duration_sec, 3), "duration": round(duration_sec - cursor, 3)})

    opening_dead = silences[0]["duration"] if silences and silences[0]["start"] <= 0.05 else 0.0
    trailing_dead = silences[-1]["duration"] if silences and abs(silences[-1]["end"] - duration_sec) <= 0.15 else 0.0
    return {
        "silences": silences,
        "active_audio_windows": active,
        "opening_dead_air_sec": round(opening_dead, 3),
        "trailing_dead_air_sec": round(trailing_dead, 3),
    }


def analyze_beats_and_drop(video_path: str, has_audio: bool, fps: float) -> dict:
    if not has_audio:
        return {"bpm": 0.0, "beats_sec": [], "strongest_drop_sec": None, "recommended_cut_sec": None, "method": "no_audio"}

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = tf.name
    try:
        p = run_cmd([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", video_path, "-vn", "-ac", "1", "-ar", "22050", "-acodec", "pcm_s16le", wav_path,
        ])
        if p.returncode != 0 or not os.path.exists(wav_path) or os.path.getsize(wav_path) < 100:
            return {"bpm": 0.0, "beats_sec": [], "strongest_drop_sec": None, "recommended_cut_sec": None, "method": "extract_failed"}

        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        y = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if y.size < sr * 0.5:
            return {"bpm": 0.0, "beats_sec": [], "strongest_drop_sec": None, "recommended_cut_sec": None, "method": "too_short"}

        frame_sec = 1.0 / max(fps, 24.0)
        if HAS_LIBROSA:
            tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
            bpm_val = float(np.atleast_1d(tempo)[0])
            beats = [round(float(t), 3) for t in librosa.frames_to_time(beat_frames, sr=sr)]
            onset_env = librosa.onset.onset_strength(y=y, sr=sr)
            rms = librosa.feature.rms(y=y)[0]
            hop = 512
            # Drop score = sharp positive jump in RMS * onset strength (skip first 1.0s & last 0.8s)
            rms_diff = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
            n = min(len(onset_env), len(rms_diff))
            score = onset_env[:n] * (rms_diff[:n] + 1e-4)
            times = librosa.frames_to_time(np.arange(n), sr=sr, hop_length=hop)
            mask = (times >= 1.0) & (times <= max(1.2, (len(y) / sr) - 0.8))
            drop_t = None
            if np.any(mask):
                idx = int(np.argmax(np.where(mask, score, -1.0)))
                drop_t = round(float(times[idx]), 3)
            # Per vargHQ transition-craft rule 2: cut peaks on downbeat or 1 frame early to jolt
            rec_cut = round(max(0.0, drop_t - frame_sec), 3) if drop_t is not None else None
            return {
                "bpm": round(bpm_val, 1),
                "beats_sec": beats[:60],
                "strongest_drop_sec": drop_t,
                "recommended_cut_sec": rec_cut,
                "method": "librosa",
            }

        # Pure numpy fallback (zero external DSP dependency)
        hop = 512
        win = 1024
        n_frames = max(1, (len(y) - win) // hop)
        rms = np.array([math.sqrt(float(np.mean(y[i * hop:i * hop + win] ** 2)) + 1e-12) for i in range(n_frames)])
        flux = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
        times = np.arange(n_frames) * (hop / sr)
        mask = (times >= 1.0) & (times <= max(1.2, (len(y) / sr) - 0.8))
        drop_t = round(float(times[int(np.argmax(np.where(mask, flux, -1.0)))]), 3) if np.any(mask) else None
        rec_cut = round(max(0.0, drop_t - frame_sec), 3) if drop_t is not None else None
        return {
            "bpm": 0.0,
            "beats_sec": [],
            "strongest_drop_sec": drop_t,
            "recommended_cut_sec": rec_cut,
            "method": "numpy_rms_fallback",
        }
    finally:
        if os.path.exists(wav_path):
            try:
                os.remove(wav_path)
            except OSError:
                pass


def extract_keyframes(video_path: str, out_dir: Path, duration_sec: float, cuts: list) -> list:
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    # Sample 0.05s, 25%, 50%, 75%, end-0.15s, plus up to 4 scene cuts
    targets = [0.05, duration_sec * 0.25, duration_sec * 0.50, duration_sec * 0.75, max(0.05, duration_sec - 0.15)]
    for c in cuts[:4]:
        targets.append(min(duration_sec - 0.05, c + 0.08))
    # Deduplicate timestamps within 0.35s
    clean_targets = []
    for t in sorted(max(0.0, min(t, max(0.05, duration_sec - 0.05))) for t in targets):
        if not clean_targets or t - clean_targets[-1] >= 0.35:
            clean_targets.append(round(t, 2))
    saved = []
    for i, t in enumerate(clean_targets, 1):
        fp = frames_dir / f"kf_{i:02d}_{t:05.2f}s.jpg"
        p = run_cmd([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{t:.3f}", "-i", video_path, "-frames:v", "1", "-q:v", "3", str(fp),
        ])
        if p.returncode == 0 and fp.exists():
            saved.append({"index": i, "time_sec": t, "path": str(fp)})
    # Also save default competitor pose/camera anchor (0.10s) and post-drop frame (if cut exists) for v3.2 Frame Swap
    if saved:
        import shutil
        shutil.copy2(saved[0]["path"], out_dir / "comp_pose_ref.jpg")
        if cuts:
            post_kf = next((k for k in saved if k["time_sec"] > cuts[0]), None)
            if post_kf:
                shutil.copy2(post_kf["path"], out_dir / "comp_pose_after.jpg")
    return saved


def classify_pacing(meta: dict, cuts: list, sil: dict, beats: dict) -> dict:
    dur = meta["duration_sec"]
    n_cuts = len(cuts)
    if n_cuts == 0:
        cut_style = "single_take_0_cuts"
    elif n_cuts <= 2 and dur <= 16.0:
        cut_style = "beat_drop_hard_cut_or_2shot"
    elif n_cuts <= 5:
        cut_style = "micro_jump_cuts"
    else:
        cut_style = "multi_clip_montage"

    if dur <= 12.0 and n_cuts == 0:
        duration_strategy = "single_kling4_take (6-12s)"
        kling_mode = "Mode 1: Single-Take Lock (kling_4_0_flash if silent / kling4_0 if spoken)"
    elif n_cuts == 1 and dur <= 16.0:
        duration_strategy = "2_clip_beat_stitch (Clip A + Clip B on drop)"
        kling_mode = "Mode 3: Lens-Blackout / Whip-Pan Match Cut (frame_chain_and_stitch.py)"
    elif dur > 12.0 and n_cuts <= 2:
        duration_strategy = "kling4_long_take_or_last_frame_chain (12-25s)"
        kling_mode = "Mode 1 Long Take OR frame_chain_and_stitch.py extract-last-frame chain"
    else:
        duration_strategy = "multi_cut_assembly_or_wave2_review"
        kling_mode = "Inspect VIDEO.md frames: check if Wave-1 simplify or Wave-3 defer"

    return {
        "cut_style": cut_style,
        "cut_count": n_cuts,
        "avg_shot_sec": round(dur / max(1, n_cuts + 1), 2),
        "duration_strategy": duration_strategy,
        "recommended_kling_mode": kling_mode,
        "needs_dead_air_trim": sil["opening_dead_air_sec"] > 0.6 or sil["trailing_dead_air_sec"] > 0.35,
        "beat_drop_detected": beats.get("strongest_drop_sec"),
    }


def write_video_md(out_dir: Path, video_path: str, report: dict) -> Path:
    m = report["meta"]
    p = report["pacing"]
    b = report["beats"]
    s = report["silence"]
    lines = [
        f"# Outlier Forensics — `{Path(video_path).name}`",
        "",
        "## 1. Technical Telemetry",
        f"- **Resolution / FPS:** `{m['width']}x{m['height']}` @ `{m['fps']} fps` (`{m['video_codec']}`)",
        f"- **Duration:** `{m['duration_sec']}s` · **Audio:** `{'YES (' + m['audio_codec'] + ', ' + str(m['audio_sample_rate']) + 'Hz)' if m['has_audio'] else 'SILENT'}`",
        f"- **Cut Style:** `{p['cut_style']}` (`{p['cut_count']}` scene cuts, avg shot `{p['avg_shot_sec']}s`)",
        f"- **Scene Cut Timestamps:** `{report['scene_cuts_sec'] or 'None (Continuous Single Take)'}`",
        f"- **BPM / Drop:** `{b['bpm']} BPM` ({b['method']}) · Strongest Energy Drop: `{b['strongest_drop_sec']}s` · Peak Cut Target (1 frame early): `{b['recommended_cut_sec']}s`",
        f"- **Dead Air:** Opening `{s['opening_dead_air_sec']}s` · Trailing `{s['trailing_dead_air_sec']}s`",
        "",
        "## 2. God Reels v3.0 Routing Recommendation",
        f"- **Duration Strategy:** {p['duration_strategy']}",
        f"- **Execution Mode:** {p['recommended_kling_mode']}",
        "",
        "## 3. Active Audio / Speech Windows",
    ]
    if s["active_audio_windows"]:
        for w in s["active_audio_windows"]:
            lines.append(f"- `{w['start']:05.2f}s – {w['end']:05.2f}s` (`{w['duration']:.2f}s`)")
    else:
        lines.append("- None detected (silent or ultra-quiet).")

    lines += ["", "## 4. Extracted Keyframes (Watch Visually via `read_file`)"]
    for kf in report["keyframes"]:
        lines.append(f"- `{kf['time_sec']:05.2f}s`: `{kf['path']}`")

    md_path = out_dir / "VIDEO.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md_path


def main():
    ap = argparse.ArgumentParser(description="God Reels Maker v3.0 Outlier Forensics (beats, cuts, silences, keyframes, VIDEO.md)")
    ap.add_argument("--video", required=True, help="Path to source outlier .mp4")
    ap.add_argument("--out-dir", required=True, help="Output directory for forensics.json, VIDEO.md, and frames/")
    ap.add_argument("--scene-threshold", type=float, default=0.30, help="FFmpeg scene cut threshold (default 0.30)")
    ap.add_argument("--silence-db", type=float, default=-32.0, help="Silence threshold in dB (default -32.0)")
    ap.add_argument("--silence-min", type=float, default=0.25, help="Minimum silence duration in sec (default 0.25)")
    ap.add_argument("--no-frames", action="store_true", help="Skip keyframe JPEG extraction")
    args = ap.parse_args()

    video_path = os.path.abspath(args.video)
    if not os.path.isfile(video_path):
        raise SystemExit(f"ERROR: Video not found: {video_path}")
    out_dir = Path(os.path.abspath(args.out_dir))
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_video(video_path)
    cuts = detect_scene_cuts(video_path, threshold=args.scene_threshold)
    sil = detect_silences(video_path, meta["duration_sec"], noise_db=args.silence_db, min_dur=args.silence_min) if meta["has_audio"] else {
        "silences": [], "active_audio_windows": [], "opening_dead_air_sec": 0.0, "trailing_dead_air_sec": 0.0
    }
    beats = analyze_beats_and_drop(video_path, meta["has_audio"], meta["fps"])
    keyframes = [] if args.no_frames else extract_keyframes(video_path, out_dir, meta["duration_sec"], cuts)
    pacing = classify_pacing(meta, cuts, sil, beats)

    report = {
        "source_video": video_path,
        "meta": meta,
        "scene_cuts_sec": cuts,
        "silence": sil,
        "beats": beats,
        "pacing": pacing,
        "keyframes": keyframes,
    }
    json_path = out_dir / "forensics.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path = write_video_md(out_dir, video_path, report)

    print(json.dumps({
        "ok": True,
        "forensics_json": str(json_path),
        "video_md": str(md_path),
        "duration_sec": meta["duration_sec"],
        "cut_style": pacing["cut_style"],
        "cut_count": pacing["cut_count"],
        "bpm": beats["bpm"],
        "strongest_drop_sec": beats["strongest_drop_sec"],
        "recommended_kling_mode": pacing["recommended_kling_mode"],
        "keyframes_saved": len(keyframes),
    }, indent=2))


if __name__ == "__main__":
    main()
