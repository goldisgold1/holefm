#!/usr/bin/env python3
"""
frame_chain_and_stitch.py — Stage 5 Last-Frame Chaining, Beat-Cut Occlusion, Whip-Pan & Dead-Air Trimmer.
Implements deterministic FFmpeg transitions from vargHQ/transition-craft + short-form-ffmpeg-cookbook + smixs.
"""
import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def run_ffmpeg(cmd: list):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({p.returncode}):\n{p.stderr[-1200:]}")
    return p


def probe(path: str) -> dict:
    p = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,width,height,r_frame_rate,avg_frame_rate",
        "-of", "json", path,
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr}")
    d = json.loads(p.stdout or "{}")
    vs = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    aus = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    return {
        "duration": float((d.get("format") or {}).get("duration") or 0.0),
        "width": int(vs.get("width") or 720),
        "height": int(vs.get("height") or 1280),
        "has_audio": len(aus) > 0,
    }


def cmd_extract_last_frame(args):
    src = os.path.abspath(args.video)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = probe(src)
    seek_t = max(0.0, info["duration"] - max(0.06, args.offset_sec))
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{seek_t:.3f}", "-i", src,
        "-frames:v", "1", out,
    ])
    print(json.dumps({"ok": True, "last_frame": out, "extracted_at_sec": round(seek_t, 3), "source_duration": round(info["duration"], 3)}))


def cmd_trim_dead_air(args):
    src = os.path.abspath(args.video)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = probe(src)
    dur = info["duration"]
    start_t = args.force_start if args.force_start is not None else 0.0
    end_t = max(0.5, dur - args.tail_cut)

    if args.force_start is None and info["has_audio"]:
        p = subprocess.run([
            "ffmpeg", "-hide_banner", "-i", src,
            "-af", f"silencedetect=noise={args.silence_db}dB:d=0.20",
            "-vn", "-f", "null", "-",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace")
        # Trim dead opening air ONLY if it starts at 0.0s and exceeds 0.65s
        m_start = re.search(r"silence_start:\s*([0-9.]+)", p.stderr or "")
        m_end = re.search(r"silence_end:\s*([0-9.]+)", p.stderr or "")
        if m_start and m_end and float(m_start.group(1)) <= 0.08:
            sil_end = float(m_end.group(1))
            if sil_end >= 0.65 and sil_end < dur - 1.5:
                start_t = max(0.0, sil_end - args.head_pad)

    speed = float(args.speed)
    vf_parts = []
    af_parts = []
    if abs(speed - 1.0) > 0.005:
        vf_parts.append(f"setpts=PTS/{speed:.4f}")
        # atempo supports 0.5..2.0 directly
        af_parts.append(f"atempo={speed:.4f}")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{start_t:.3f}", "-to", f"{end_t:.3f}", "-i", src]
    if vf_parts:
        cmd += ["-vf", ",".join(vf_parts)]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p"]
    if info["has_audio"]:
        if af_parts:
            cmd += ["-af", ",".join(af_parts)]
        cmd += ["-c:a", "aac", "-ar", "48000", "-b:a", "192k"]
    else:
        cmd += ["-an"]
    cmd += ["-map_metadata", "-1", "-movflags", "+faststart", out]
    run_ffmpeg(cmd)
    out_info = probe(out)
    print(json.dumps({
        "ok": True,
        "out": out,
        "trimmed_start_sec": round(start_t, 3),
        "trimmed_end_sec": round(end_t, 3),
        "speed": speed,
        "final_duration_sec": round(out_info["duration"], 3),
    }))


def _norm_clip_filter(idx: int, w: int, h: int, fps: int, has_audio: bool, dur: float, v_lbl: str, a_lbl: str):
    v_f = (
        f"[{idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={w}:{h},setsar=1,fps={fps},format=yuv420p[{v_lbl}]"
    )
    if has_audio:
        a_f = f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[{a_lbl}]"
    else:
        a_f = f"anullsrc=r=48000:cl=stereo:d={dur:.3f}[{a_lbl}]"
    return v_f, a_f


def cmd_concat_hard(args):
    inputs = [os.path.abspath(x) for x in args.inputs]
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    infos = [probe(x) for x in inputs]
    default_w, default_h = (1080, 1920) if infos[0]["width"] <= infos[0]["height"] else (infos[0]["width"], infos[0]["height"])
    w = args.width or default_w
    h = args.height or default_h
    fps = args.fps
    total_dur = sum(i["duration"] for i in infos)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for p in inputs:
        cmd += ["-i", p]

    filters = []
    concat_in = []
    for idx, info in enumerate(infos):
        vf, af = _norm_clip_filter(idx, w, h, fps, info["has_audio"], info["duration"], f"v{idx}", f"a{idx}")
        filters.extend([vf, af])
        concat_in.append(f"[v{idx}][a{idx}]")

    filters.append(f"{''.join(concat_in)}concat=n={len(inputs)}:v=1:a=1[vcat][acat]")
    out_v = "[vcat]"
    if getattr(args, "grain", "iphone_luma") == "iphone_luma":
        filters.append("[vcat]format=yuv420p,noise=c0s=3:c0f=t+u[vout]")
        out_v = "[vout]"
    out_a = "[acat]"
    if args.room_tone_db < 0:
        # Cap lavfi noise with exact duration (vargHQ footage-effects rule)
        amp = 10.0 ** (args.room_tone_db / 20.0)
        filters.append(
            f"anoisesrc=color=pink:r=48000:a={amp:.5f}:d={total_dur:.3f},"
            f"lowpass=f=900,highpass=f=80,aformat=channel_layouts=stereo[rt]"
        )
        filters.append("[acat][rt]amix=inputs=2:duration=first:normalize=0[amix]")
        out_a = "[amix]"

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", out_v, "-map", out_a,
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-map_metadata", "-1", "-movflags", "+faststart", out,
    ]
    run_ffmpeg(cmd)
    out_info = probe(out)
    print(json.dumps({"ok": True, "out": out, "clips_joined": len(inputs), "final_duration_sec": round(out_info["duration"], 3)}))


def cmd_occlusion_cut(args):
    """Lens-occlusion blackout cut (vargHQ transition-craft: peak black hides hard cut + subtle punch-in settle on Clip B)."""
    clip_a = os.path.abspath(args.clip_a)
    clip_b = os.path.abspath(args.clip_b)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ia, ib = probe(clip_a), probe(clip_b)
    default_w, default_h = (1080, 1920) if ia["width"] <= ia["height"] else (ia["width"], ia["height"])
    w = args.width or default_w
    h = args.height or default_h
    fps = args.fps
    blk = max(0.06, min(0.40, args.blackout_sec))
    half = blk / 2.0
    fade_a_st = max(0.0, ia["duration"] - half)

    # Punch-in settle on Clip B (1.08x -> 1.0x over 0.45s, log-smooth feel)
    punch = max(1.0, min(1.25, args.impact_punch))
    settle = 0.45
    vf_a, af_a = _norm_clip_filter(0, w, h, fps, ia["has_audio"], ia["duration"], "va0", "aa")
    vf_b, af_b = _norm_clip_filter(1, w, h, fps, ib["has_audio"], ib["duration"], "vb0", "ab")

    # Apply blackout envelope on tail of A and head of B
    filters = [
        vf_a, af_a, vf_b, af_b,
        f"[va0]fade=t=out:st={fade_a_st:.3f}:d={half:.3f}[va]",
    ]
    if punch > 1.005:
        # Smooth exponential zoom settle from punch -> 1.0x over settle seconds (zoompan d=1 preserves exact fps & duration)
        filters.append(
            f"[vb0]fade=t=in:st=0:d={half:.3f},"
            f"zoompan=z='1+({punch:.3f}-1)*exp(-4*(on/{fps})/{settle:.2f})':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={w}x{h}:fps={fps},setsar=1,format=yuv420p[vb]"
        )
    else:
        filters.append(f"[vb0]fade=t=in:st=0:d={half:.3f}[vb]")

    filters.append("[va][aa][vb][ab]concat=n=2:v=1:a=1[vcat][aout]")
    out_v = "[vcat]"
    if getattr(args, "grain", "iphone_luma") == "iphone_luma":
        filters.append("[vcat]format=yuv420p,noise=c0s=3:c0f=t+u[vout]")
        out_v = "[vout]"
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", clip_a, "-i", clip_b,
        "-filter_complex", ";".join(filters),
        "-map", out_v, "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-map_metadata", "-1", "-movflags", "+faststart", out,
    ])
    oi = probe(out)
    print(json.dumps({
        "ok": True,
        "transition": "occlusion_blackout",
        "out": out,
        "blackout_peak_sec": round(ia["duration"], 3),
        "final_duration_sec": round(oi["duration"], 3),
    }))


def cmd_whip_pan_cut(args):
    """Fast directional whip-pan cut with horizontal motion blur hiding the hard cut (vargHQ transition-craft rule 3)."""
    clip_a = os.path.abspath(args.clip_a)
    clip_b = os.path.abspath(args.clip_b)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ia, ib = probe(clip_a), probe(clip_b)
    default_w, default_h = (1080, 1920) if ia["width"] <= ia["height"] else (ia["width"], ia["height"])
    w = args.width or default_w
    h = args.height or default_h
    fps = args.fps
    td = max(0.10, min(0.35, args.duration))
    offset = max(0.10, ia["duration"] - td)
    xf = "slideleft" if args.direction == "left" else "slideright"

    vf_a, af_a = _norm_clip_filter(0, w, h, fps, ia["has_audio"], ia["duration"], "va0", "aa")
    vf_b, af_b = _norm_clip_filter(1, w, h, fps, ib["has_audio"], ib["duration"], "vb0", "ab")

    # Apply heavy horizontal motion blur ONLY during the whip-pan window
    blur_a = f"[va0]avgblur=sizeX=24:sizeY=1:enable='gte(t,{max(0.0, offset - 0.04):.3f})'[va]"
    blur_b = f"[vb0]avgblur=sizeX=24:sizeY=1:enable='lte(t,{td + 0.05:.3f})'[vb]"
    filters = [
        vf_a, af_a, vf_b, af_b, blur_a, blur_b,
        f"[va][vb]xfade=transition={xf}:duration={td:.3f}:offset={offset:.3f}[vcat]",
        f"[aa][ab]acrossfade=d={td:.3f}:c1=tri:c2=tri[aout]",
    ]
    out_v = "[vcat]"
    if getattr(args, "grain", "iphone_luma") == "iphone_luma":
        filters.append("[vcat]format=yuv420p,noise=c0s=3:c0f=t+u[vout]")
        out_v = "[vout]"
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", clip_a, "-i", clip_b,
        "-filter_complex", ";".join(filters),
        "-map", out_v, "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-map_metadata", "-1", "-movflags", "+faststart", out,
    ])
    oi = probe(out)
    print(json.dumps({
        "ok": True,
        "transition": f"whip_pan_{args.direction}",
        "out": out,
        "whip_offset_sec": round(offset, 3),
        "final_duration_sec": round(oi["duration"], 3),
    }))


def main():
    ap = argparse.ArgumentParser(description="God Reels Maker v3.0 Last-Frame Chaining & Beat-Cut Stitcher")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_last = sub.add_parser("extract-last-frame", help="Extract crisp last usable frame for 15-25s Kling 4.0 chaining")
    p_last.add_argument("--video", required=True)
    p_last.add_argument("--out", required=True)
    p_last.add_argument("--offset-sec", type=float, default=0.08)
    p_last.set_defaults(func=cmd_extract_last_frame)

    p_trim = sub.add_parser("trim-dead-air", help="Trim opening dead air + trailing 0.18s loop tail (+ optional smixs speed ramp)")
    p_trim.add_argument("--video", required=True)
    p_trim.add_argument("--out", required=True)
    p_trim.add_argument("--head-pad", type=float, default=0.08)
    p_trim.add_argument("--tail-cut", type=float, default=0.18)
    p_trim.add_argument("--silence-db", type=float, default=-32.0)
    p_trim.add_argument("--force-start", type=float, default=None)
    p_trim.add_argument("--speed", type=float, default=1.0, help="e.g. 1.12 for crisp smixs hand-motion tightening")
    p_trim.set_defaults(func=cmd_trim_dead_air)

    p_cat = sub.add_parser("concat-hard", help="Hard-cut concatenate normalized 9:16 clips with optional continuous room tone")
    p_cat.add_argument("--inputs", nargs="+", required=True)
    p_cat.add_argument("--out", required=True)
    p_cat.add_argument("--width", type=int, default=0)
    p_cat.add_argument("--height", type=int, default=0)
    p_cat.add_argument("--fps", type=int, default=30)
    p_cat.add_argument("--room-tone-db", type=float, default=-34.0, help="Continuous room tone dB (0 to disable)")
    p_cat.add_argument("--grain", choices=["none", "iphone_luma"], default="iphone_luma")
    p_cat.set_defaults(func=cmd_concat_hard)

    p_occ = sub.add_parser("occlusion-cut", help="Lens-blackout beat-drop match cut (Deo9L-Gh-Om 28.9x outfit reveal)")
    p_occ.add_argument("--clip-a", required=True)
    p_occ.add_argument("--clip-b", required=True)
    p_occ.add_argument("--out", required=True)
    p_occ.add_argument("--blackout-sec", type=float, default=0.16)
    p_occ.add_argument("--impact-punch", type=float, default=1.06)
    p_occ.add_argument("--width", type=int, default=0)
    p_occ.add_argument("--height", type=int, default=0)
    p_occ.add_argument("--fps", type=int, default=30)
    p_occ.add_argument("--grain", choices=["none", "iphone_luma"], default="iphone_luma")
    p_occ.set_defaults(func=cmd_occlusion_cut)

    p_whip = sub.add_parser("whip-pan-cut", help="Directional motion-blur whip-pan cut (DgCjBbbHEMw street reveal)")
    p_whip.add_argument("--clip-a", required=True)
    p_whip.add_argument("--clip-b", required=True)
    p_whip.add_argument("--out", required=True)
    p_whip.add_argument("--duration", type=float, default=0.22)
    p_whip.add_argument("--direction", choices=["left", "right"], default="left")
    p_whip.add_argument("--width", type=int, default=0)
    p_whip.add_argument("--height", type=int, default=0)
    p_whip.add_argument("--fps", type=int, default=30)
    p_whip.add_argument("--grain", choices=["none", "iphone_luma"], default="iphone_luma")
    p_whip.set_defaults(func=cmd_whip_pan_cut)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
