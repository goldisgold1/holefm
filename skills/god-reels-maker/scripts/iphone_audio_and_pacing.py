#!/usr/bin/env python3
"""God Reels Maker v5.0 — Deterministic Local iPhone-Mic Audio Realism & Fast-Pacing FFmpeg Finisher ($0).

Empirical targets measured from top 442K-4.34M real talking-head IG outliers:
- Loudness: -14.2 LUFS / -0.7 dB peak (real IG talking heads sit at -14.1 to -14.4 LUFS, -0.3 to -0.6 dB peak)
- Pacing: Smart jump-cut silence tightening (trims pauses > threshold down to ~0.11s) + subtle pitch-preserved speed boost (1.05x-1.10x)
- iPhone MEMS Mic Physics: gentle 110Hz HPF + 2.8kHz phone-mic presence bite + 11.5kHz soft rolloff + subtle car/room/outdoor air floor
- Optional soft background music bed (-24 dB under voice) for calm/warm talking heads (DeaOCliv2vT 1.13M pattern)
- Strips all AI metadata (-map_metadata -1) & locks 30fps +faststart.
"""
import argparse
import json
import os
import re
import subprocess
import tempfile


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
        text=True,
    ).strip()
    return float(out)


def detect_silences(path, noise_db=-32, min_dur=0.32):
    p = subprocess.run(
        ["ffmpeg", "-i", path, "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", p.stderr)]
    # Pair cleanly
    spans = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else None
        spans.append((s, e))
    return spans


def compute_keep_segments(dur, silences, keep_gap=0.11, trim_head=True, keep_tail_sec=0.45):
    """Turn silence spans into crisp CapCut-style jump-cut keep intervals."""
    if not silences:
        return [(0.0, dur)]

    cuts = []
    for s, e in silences:
        if e is None:
            e = dur
        # Leading dead air before Word 1 -> trim tightly (leave 0.05s breath)
        if trim_head and s <= 0.08:
            if e > 0.12:
                cuts.append((0.0, max(0.0, e - 0.05)))
            continue
        # Trailing silence at end of video -> keep keep_tail_sec for smirk/loop, cut excess
        if e >= dur - 0.08:
            if (e - s) > keep_tail_sec:
                cuts.append((s + keep_tail_sec, dur))
            continue
        # Internal pause -> keep only `keep_gap` seconds (half before, half after)
        excess = (e - s) - keep_gap
        if excess > 0.05:
            half = keep_gap / 2.0
            cuts.append((s + half, e - half))

    if not cuts:
        return [(0.0, dur)]

    cuts.sort()
    keeps = []
    cur = 0.0
    for cs, ce in cuts:
        if cs > cur + 0.03:
            keeps.append((cur, cs))
        cur = max(cur, ce)
    if dur > cur + 0.03:
        keeps.append((cur, dur))
    return keeps or [(0.0, dur)]


def build_iphone_audio_filter(env_mode, speed):
    """Build realistic iPhone front-mic EQ + AGC + subtle cabin/room floor filtergraph."""
    # Pitch-preserving speed
    chain = []
    if abs(speed - 1.0) > 0.005:
        chain.append(f"atempo={speed:.4f}")

    # Authentic iPhone MEMS mic frequency curve (kills sterile studio TTS feel)
    chain.extend([
        "highpass=f=110",
        "equalizer=f=2800:t=q:w=1.4:g=2.4",
        "equalizer=f=6500:t=q:w=1.6:g=1.2",
        "lowpass=f=11500",
    ])

    # Tiny natural physical enclosure reflection (not cheesy studio reverb)
    if env_mode in ("car_night", "car_day"):
        chain.append("aecho=0.92:0.88:16:0.14")
    elif env_mode == "bedroom":
        chain.append("aecho=0.94:0.90:24:0.10")

    # Gentle iPhone AGC compression + Instagram -14.2 LUFS loudness target
    chain.extend([
        "acompressor=threshold=-19dB:ratio=2.6:attack=6:release=85:makeup=2.2",
        "loudnorm=I=-14.2:TP=-0.7:LRA=8.0",
        "alimiter=limit=0.92:attack=3:release=40",
    ])
    return ",".join(chain)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--env", choices=["car_night", "car_day", "bedroom", "outdoor", "clean"], default="car_night")
    ap.add_argument("--speed", type=float, default=1.00, help="1.00 = raw continuous UGC speed (default); only increase if explicitly requested")
    ap.add_argument("--trim-pauses", action="store_true", help="OPT-IN ONLY (OFF by default — real UGC talking heads keep natural continuous breaths)")
    ap.add_argument("--pause-threshold", type=float, default=0.34, help="Silence duration threshold in seconds")
    ap.add_argument("--keep-gap", type=float, default=0.12, help="Remaining breath gap inside trimmed pauses")
    ap.add_argument("--keep-tail", type=float, default=0.70, help="Keep up to N seconds of ending smirk/silent beat")
    ap.add_argument("--ambient-db", type=float, default=-33.0, help="Subtle cabin/room air floor dB (-35 to -30, 0 to disable)")
    ap.add_argument("--music-bed", default="", help="Optional path to soft background music track (-24 dB under voice)")
    ap.add_argument("--music-db", type=float, default=-24.0)
    args = ap.parse_args()

    dur = get_duration(args.input)
    silences = detect_silences(args.input, noise_db=-32, min_dur=args.pause_threshold) if args.trim_pauses else []
    keeps = compute_keep_segments(dur, silences, keep_gap=args.keep_gap, trim_head=True, keep_tail_sec=args.keep_tail)

    with tempfile.TemporaryDirectory() as td:
        stage_in = args.input

        # Step 1: Optional smart silence-trim jump-cut tightening
        if args.trim_pauses and (len(keeps) > 1 or (len(keeps) == 1 and (keeps[0][0] > 0.05 or keeps[0][1] < dur - 0.05))):
            trimmed = os.path.join(td, "trimmed.mp4")
            v_parts, a_parts, concat_in = [], [], []
            for idx, (s, e) in enumerate(keeps):
                v_parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{idx}]")
                a_parts.append(f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS[a{idx}]")
                concat_in.append(f"[v{idx}][a{idx}]")
            fc = ";".join(v_parts + a_parts) + f";{''.join(concat_in)}concat=n={len(keeps)}:v=1:a=1[vout][aout]"
            subprocess.run([
                "ffmpeg", "-y", "-v", "error", "-i", args.input,
                "-filter_complex", fc, "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", trimmed
            ], check=True)
            stage_in = trimmed

        # Step 2: Speed tightening + iPhone MEMS Mic EQ/AGC + subtle physical air floor / optional music bed
        cur_dur = get_duration(stage_in)
        out_dur = cur_dur / max(args.speed, 0.5)
        v_filt = f"setpts=PTS/{args.speed:.4f},fps=30" if abs(args.speed - 1.0) > 0.005 else "fps=30"
        a_voice = build_iphone_audio_filter(args.env, args.speed)

        inputs = ["-i", stage_in]
        f_parts = [f"[0:v]{v_filt}[vfin]", f"[0:a]{a_voice}[voice]"]
        mix_labels = ["[voice]"]

        # Subtle synthetic physical air/cabin floor (brown/pink filtered noise at -33 dB -> kills sterile TTS silence!)
        if args.env != "clean" and args.ambient_db < -10:
            amp = 10 ** (args.ambient_db / 20.0)
            if args.env in ("car_night", "car_day"):
                # Low warm parked-car cabin idling/vent hum (40-320 Hz shaped brown noise)
                f_parts.append(
                    f"anoisesrc=d={out_dur + 0.5:.2f}:c=brown:r=44100:a={amp:.6f},"
                    f"highpass=f=45,lowpass=f=360,aformat=channel_layouts=stereo[amb]"
                )
            elif args.env == "outdoor":
                # Gentle outdoor air breeze (90-2200 Hz shaped pink noise)
                f_parts.append(
                    f"anoisesrc=d={out_dur + 0.5:.2f}:c=pink:r=44100:a={amp:.6f},"
                    f"highpass=f=90,lowpass=f=2200,aformat=channel_layouts=stereo[amb]"
                )
            else:
                # Quiet bedroom room-tone air (60-900 Hz)
                f_parts.append(
                    f"anoisesrc=d={out_dur + 0.5:.2f}:c=pink:r=44100:a={amp * 0.75:.6f},"
                    f"highpass=f=60,lowpass=f=900,aformat=channel_layouts=stereo[amb]"
                )
            mix_labels.append("[amb]")

        # Optional quiet background music bed (e.g. -24 dB soft R&B/violin under calm talking head)
        if args.music_bed and os.path.exists(args.music_bed):
            inputs.extend(["-stream_loop", "-1", "-i", args.music_bed])
            f_parts.append(
                f"[1:a]atrim=0:{out_dur + 0.3:.2f},volume={args.music_db}dB,"
                f"highpass=f=80,lowpass=f=9000,afade=t=in:st=0:d=0.35,afade=t=out:st={max(0.1, out_dur - 0.5):.2f}:d=0.45[mus]"
            )
            mix_labels.append("[mus]")

        if len(mix_labels) > 1:
            f_parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
                f"alimiter=limit=0.93[afin]"
            )
        else:
            f_parts.append("[voice]anull[afin]")

        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        cmd = [
            "ffmpeg", "-y", "-v", "error", *inputs,
            "-filter_complex", ";".join(f_parts),
            "-map", "[vfin]", "-map", "[afin]",
            "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-ac", "2",
            "-map_metadata", "-1", "-movflags", "+faststart",
            args.output,
        ]
        subprocess.run(cmd, check=True)

    final_dur = get_duration(args.output)
    print(json.dumps({
        "input": args.input,
        "output": args.output,
        "orig_dur": round(dur, 2),
        "final_dur": round(final_dur, 2),
        "speed": args.speed,
        "env": args.env,
        "trimmed_segments": len(keeps),
        "silences_found": len(silences),
    }, indent=2))


if __name__ == "__main__":
    main()
