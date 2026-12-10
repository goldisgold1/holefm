#!/usr/bin/env python3
"""
audio_foley_and_voice.py — Stage 5 Beat-Aligned Music Mixer, Foley SFX Layering, -15 LUFS Mastering & Procedural Ambient Beds.
Implements vargHQ/short-form-ffmpeg-cookbook sidechain ducking + loudness compliance + Higgsfield voice_change audio prep.
"""
import argparse
import json
import math
import os
import re
import subprocess
import wave

import numpy as np


def run_cmd(cmd: list):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_ffmpeg(cmd: list):
    p = run_cmd(cmd)
    if p.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({p.returncode}):\n{p.stderr[-1200:]}")
    return p


def probe(path: str) -> dict:
    p = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,sample_rate,channels,codec_name",
        "-of", "json", path,
    ])
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr}")
    d = json.loads(p.stdout or "{}")
    aus = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    return {
        "duration": float((d.get("format") or {}).get("duration") or 0.0),
        "has_audio": len(aus) > 0,
        "audio_codec": aus[0].get("codec_name", "") if aus else "",
        "sample_rate": int(aus[0].get("sample_rate") or 0) if aus else 0,
    }


def cmd_mix_music(args):
    vid = os.path.abspath(args.video)
    mus = os.path.abspath(args.music)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = probe(vid)
    dur = info["duration"]
    fade_d = min(args.fade_out, max(0.1, dur * 0.2))
    fade_st = max(0.0, dur - fade_d)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", vid]
    if args.music_offset > 0:
        cmd += ["-ss", f"{args.music_offset:.3f}"]
    cmd += ["-stream_loop", "-1", "-i", mus]

    if args.replace_audio or not info["has_audio"]:
        fc = (
            f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={args.music_vol:.3f},"
            f"afade=t=in:st=0:d=0.15,afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
            f"loudnorm=I=-15:TP=-1.5:LRA=11,aformat=sample_rates=48000:channel_layouts=stereo[aout]"
        )
    elif args.duck:
        # Exact vargHQ/short-form-ffmpeg-cookbook sidechain ducking under voice
        fc = (
            f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,asplit=2[voice][key];"
            f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,volume={args.music_vol:.3f},"
            f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[m];"
            f"[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked];"
            f"[voice][ducked]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I=-15:TP=-1.5:LRA=11[aout]"
        )
    elif args.style == "beat_drop_club":
        # Real beat-drop reveal track: filtered moody buildup -> crisp silence/riser -> heavy 808 sub-bass + hi-hat groove right at drop_at!
        drop_t = max(1.0, min(dur - 1.5, float(args.drop_at)))
        bpm = 124.0
        beat_s = 60.0 / bpm
        sig_l = np.zeros(n, dtype=np.float64)
        sig_r = np.zeros(n, dtype=np.float64)
        # Pre-drop soft dark synth pad + rising sweep into drop_t
        pre = t < (drop_t - 0.14)
        tp = t[pre]
        pad = 0.22 * (np.sin(2 * math.pi * 130.81 * tp) + 0.6 * np.sin(2 * math.pi * 196.0 * tp) + 0.5 * np.sin(2 * math.pi * 233.08 * tp))
        riser_prog = np.clip((tp - max(0.0, drop_t - 1.8)) / 1.66, 0.0, 1.0)
        riser = (riser_prog ** 2) * 0.28 * np.sin(2 * math.pi * (180.0 + 700.0 * riser_prog) * tp)
        sig_l[pre] = pad + riser
        sig_r[pre] = pad * 0.96 + riser
        # Post-drop punchy 4-on-the-floor kick + 808 bassline + crisp offbeat hats starting EXACTLY at drop_t
        post = t >= drop_t
        td = t[post] - drop_t
        beat_phase = (td % beat_s) / beat_s
        # Punchy kick drum (150Hz -> 44Hz pitch envelope)
        kick_freq = 44.0 + 110.0 * np.exp(-beat_phase * 28.0)
        kick = 0.72 * np.sin(2 * math.pi * kick_freq * (td % beat_s)) * np.exp(-beat_phase * 9.5)
        # Deep dark club bassline (C2 / G1 / Bb1 / G1)
        bar_idx = ((td / beat_s).astype(int) // 2) % 4
        bass_freqs = np.array([65.41, 49.00, 58.27, 49.00])[bar_idx]
        bass = 0.44 * np.tanh(2.1 * np.sin(2 * math.pi * bass_freqs * td)) * (0.45 + 0.55 * (1.0 - np.exp(-beat_phase * 14.0)))
        # Crisp offbeat closed hi-hat
        hat_phase = ((td + beat_s * 0.5) % beat_s) / beat_s
        hat = 0.14 * rng.normal(0, 1, td.size) * np.exp(-hat_phase * 42.0)
        # Dark glam synth stab on beats 1 and 3
        stab_env = np.exp(-((td % (beat_s * 2.0)) / (beat_s * 2.0)) * 7.0)
        stab_l = 0.24 * stab_env * (np.sin(2 * math.pi * 261.63 * td) + 0.7 * np.sin(2 * math.pi * 311.13 * td) + 0.5 * np.sin(2 * math.pi * 392.0 * td))
        stab_r = 0.24 * stab_env * (np.sin(2 * math.pi * 262.10 * td + 0.4) + 0.7 * np.sin(2 * math.pi * 310.7 * td) + 0.5 * np.sin(2 * math.pi * 392.4 * td))
        fade_out = np.minimum(1.0, (dur - t[post]) / 0.35)
        sig_l[post] = (kick + bass + hat + stab_l) * fade_out
        sig_r[post] = (kick + bass + hat * 0.9 + stab_r) * fade_out
    else:
        fc = (
            f"[1:a]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,volume={args.music_vol:.3f},"
            f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f}[m];"
            f"[0:a][m]amix=inputs=2:duration=first:normalize=0,"
            f"loudnorm=I=-15:TP=-1.5:LRA=11,aformat=sample_rates=48000:channel_layouts=stereo[aout]"
        )

    cmd += [
        "-filter_complex", fc,
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-map_metadata", "-1", "-movflags", "+faststart", out,
    ]
    run_ffmpeg(cmd)
    print(json.dumps({
        "ok": True,
        "out": out,
        "mode": "replace" if (args.replace_audio or not info["has_audio"]) else ("ducked" if args.duck else "flat_bed"),
        "duration_sec": round(dur, 3),
    }))


def cmd_add_foley(args):
    vid = os.path.abspath(args.video)
    sfx = os.path.abspath(args.foley)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = probe(vid)
    delay_ms = max(0, int(round(args.at * 1000)))

    if info["has_audio"]:
        fc = (
            f"[1:a]volume={args.vol:.3f},adelay={delay_ms}|{delay_ms},"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[base];"
            f"[base][sfx]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[aout]"
        )
    elif args.style == "beat_drop_club":
        # Real beat-drop reveal track: filtered moody buildup -> crisp silence/riser -> heavy 808 sub-bass + hi-hat groove right at drop_at!
        drop_t = max(1.0, min(dur - 1.5, float(args.drop_at)))
        bpm = 124.0
        beat_s = 60.0 / bpm
        sig_l = np.zeros(n, dtype=np.float64)
        sig_r = np.zeros(n, dtype=np.float64)
        # Pre-drop soft dark synth pad + rising sweep into drop_t
        pre = t < (drop_t - 0.14)
        tp = t[pre]
        pad = 0.22 * (np.sin(2 * math.pi * 130.81 * tp) + 0.6 * np.sin(2 * math.pi * 196.0 * tp) + 0.5 * np.sin(2 * math.pi * 233.08 * tp))
        riser_prog = np.clip((tp - max(0.0, drop_t - 1.8)) / 1.66, 0.0, 1.0)
        riser = (riser_prog ** 2) * 0.28 * np.sin(2 * math.pi * (180.0 + 700.0 * riser_prog) * tp)
        sig_l[pre] = pad + riser
        sig_r[pre] = pad * 0.96 + riser
        # Post-drop punchy 4-on-the-floor kick + 808 bassline + crisp offbeat hats starting EXACTLY at drop_t
        post = t >= drop_t
        td = t[post] - drop_t
        beat_phase = (td % beat_s) / beat_s
        # Punchy kick drum (150Hz -> 44Hz pitch envelope)
        kick_freq = 44.0 + 110.0 * np.exp(-beat_phase * 28.0)
        kick = 0.72 * np.sin(2 * math.pi * kick_freq * (td % beat_s)) * np.exp(-beat_phase * 9.5)
        # Deep dark club bassline (C2 / G1 / Bb1 / G1)
        bar_idx = ((td / beat_s).astype(int) // 2) % 4
        bass_freqs = np.array([65.41, 49.00, 58.27, 49.00])[bar_idx]
        bass = 0.44 * np.tanh(2.1 * np.sin(2 * math.pi * bass_freqs * td)) * (0.45 + 0.55 * (1.0 - np.exp(-beat_phase * 14.0)))
        # Crisp offbeat closed hi-hat
        hat_phase = ((td + beat_s * 0.5) % beat_s) / beat_s
        hat = 0.14 * rng.normal(0, 1, td.size) * np.exp(-hat_phase * 42.0)
        # Dark glam synth stab on beats 1 and 3
        stab_env = np.exp(-((td % (beat_s * 2.0)) / (beat_s * 2.0)) * 7.0)
        stab_l = 0.24 * stab_env * (np.sin(2 * math.pi * 261.63 * td) + 0.7 * np.sin(2 * math.pi * 311.13 * td) + 0.5 * np.sin(2 * math.pi * 392.0 * td))
        stab_r = 0.24 * stab_env * (np.sin(2 * math.pi * 262.10 * td + 0.4) + 0.7 * np.sin(2 * math.pi * 310.7 * td) + 0.5 * np.sin(2 * math.pi * 392.4 * td))
        fade_out = np.minimum(1.0, (dur - t[post]) / 0.35)
        sig_l[post] = (kick + bass + hat + stab_l) * fade_out
        sig_r[post] = (kick + bass + hat * 0.9 + stab_r) * fade_out
    else:
        fc = (
            f"anullsrc=r=48000:cl=stereo:d={info['duration']:.3f}[base];"
            f"[1:a]volume={args.vol:.3f},adelay={delay_ms}|{delay_ms},"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
            f"[base][sfx]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[aout]"
        )

    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", vid, "-i", sfx,
        "-filter_complex", fc,
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
        "-movflags", "+faststart", out,
    ])
    print(json.dumps({"ok": True, "out": out, "foley_at_sec": args.at, "vol": args.vol}))


def cmd_extract_audio(args):
    vid = os.path.abspath(args.video)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ext = os.path.splitext(out)[1].lower()
    codec = ["-c:a", "libmp3lame", "-b:a", "192k"] if ext == ".mp3" else ["-c:a", "pcm_s16le"]
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", vid, "-vn", "-ar", "48000", "-ac", "2", *codec, out,
    ])
    print(json.dumps({"ok": True, "out": out, "bytes": os.path.getsize(out)}))


def cmd_measure_lufs(args):
    vid = os.path.abspath(args.video)
    info = probe(vid)
    if not info["has_audio"]:
        print(json.dumps({"ok": True, "has_audio": False, "integrated_lufs": None, "true_peak_dbtp": None}))
        return
    p = run_cmd(["ffmpeg", "-hide_banner", "-i", vid, "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"])
    txt = p.stderr or ""
    m_i = re.findall(r"I:\s*(-?[0-9.]+)\s*LUFS", txt)
    m_tp = re.findall(r"Peak:\s*(-?[0-9.]+)\s*dBFS", txt)
    m_lra = re.findall(r"LRA:\s*([0-9.]+)\s*LU", txt)
    print(json.dumps({
        "ok": True,
        "has_audio": True,
        "integrated_lufs": float(m_i[-1]) if m_i else None,
        "true_peak_dbfs": float(m_tp[-1]) if m_tp else None,
        "lra_lu": float(m_lra[-1]) if m_lra else None,
    }, indent=2))


def cmd_make_ambient_bed(args):
    """Synthesize a clean, royalty-free warm lo-fi chord / intimate room-tone stereo WAV bed (zero external files needed)."""
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sr = 48000
    dur = max(1.0, float(args.duration))
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    rng = np.random.default_rng(seed=42)

    if args.style == "warm_lofi":
        # Warm intimate Rhodes-like major-9th chord swell + ultra-soft vinyl/room air (great for POV warmth Reels!)
        # Chord progression: Fmaj9 (0..half) -> Em7 (half..end)
        half = dur / 2.0
        env = np.minimum(1.0, t / 0.6) * np.minimum(1.0, (dur - t) / 0.8)
        sig_l = np.zeros(n, dtype=np.float64)
        sig_r = np.zeros(n, dtype=np.float64)
        chords = [
            (0.0, half, [174.61, 220.00, 261.63, 329.63, 392.00]),
            (half, dur, [164.81, 196.00, 246.94, 293.66, 392.00]),
        ]
        for c_st, c_en, freqs in chords:
            mask = (t >= c_st) & (t < c_en)
            lt = t[mask] - c_st
            cdur = max(0.1, c_en - c_st)
            c_env = np.minimum(1.0, lt / 0.35) * np.minimum(1.0, (cdur - lt) / 0.35)
            trem = 0.88 + 0.12 * np.sin(2 * math.pi * 2.1 * lt)
            chord_l = np.zeros_like(lt)
            chord_r = np.zeros_like(lt)
            for idx, f in enumerate(freqs):
                det = 1.0 + (0.002 if idx % 2 == 0 else -0.002)
                w_tone = 0.16 / (1.0 + 0.2 * idx)
                chord_l += w_tone * (np.sin(2 * math.pi * f * lt) + 0.22 * np.sin(4 * math.pi * f * lt))
                chord_r += w_tone * (np.sin(2 * math.pi * f * det * lt + 0.3) + 0.22 * np.sin(4 * math.pi * f * det * lt))
            sig_l[mask] += chord_l * c_env * trem
            sig_r[mask] += chord_r * c_env * trem
        # Subtle warm room air
        air = np.cumsum(rng.normal(0, 1, n))
        air = (air - np.mean(air)) / (np.max(np.abs(air)) + 1e-6) * 0.015
        sig_l = (sig_l + air) * env
        sig_r = (sig_r + air * 0.9) * env
    elif args.style == "beat_drop_club":
        # Real beat-drop reveal track: filtered moody buildup -> crisp silence/riser -> heavy 808 sub-bass + hi-hat groove right at drop_at!
        drop_t = max(1.0, min(dur - 1.5, float(args.drop_at)))
        bpm = 124.0
        beat_s = 60.0 / bpm
        sig_l = np.zeros(n, dtype=np.float64)
        sig_r = np.zeros(n, dtype=np.float64)
        # Pre-drop soft dark synth pad + rising sweep into drop_t
        pre = t < (drop_t - 0.14)
        tp = t[pre]
        pad = 0.22 * (np.sin(2 * math.pi * 130.81 * tp) + 0.6 * np.sin(2 * math.pi * 196.0 * tp) + 0.5 * np.sin(2 * math.pi * 233.08 * tp))
        riser_prog = np.clip((tp - max(0.0, drop_t - 1.8)) / 1.66, 0.0, 1.0)
        riser = (riser_prog ** 2) * 0.28 * np.sin(2 * math.pi * (180.0 + 700.0 * riser_prog) * tp)
        sig_l[pre] = pad + riser
        sig_r[pre] = pad * 0.96 + riser
        # Post-drop punchy 4-on-the-floor kick + 808 bassline + crisp offbeat hats starting EXACTLY at drop_t
        post = t >= drop_t
        td = t[post] - drop_t
        beat_phase = (td % beat_s) / beat_s
        # Punchy kick drum (150Hz -> 44Hz pitch envelope)
        kick_freq = 44.0 + 110.0 * np.exp(-beat_phase * 28.0)
        kick = 0.72 * np.sin(2 * math.pi * kick_freq * (td % beat_s)) * np.exp(-beat_phase * 9.5)
        # Deep dark club bassline (C2 / G1 / Bb1 / G1)
        bar_idx = ((td / beat_s).astype(int) // 2) % 4
        bass_freqs = np.array([65.41, 49.00, 58.27, 49.00])[bar_idx]
        bass = 0.44 * np.tanh(2.1 * np.sin(2 * math.pi * bass_freqs * td)) * (0.45 + 0.55 * (1.0 - np.exp(-beat_phase * 14.0)))
        # Crisp offbeat closed hi-hat
        hat_phase = ((td + beat_s * 0.5) % beat_s) / beat_s
        hat = 0.14 * rng.normal(0, 1, td.size) * np.exp(-hat_phase * 42.0)
        # Dark glam synth stab on beats 1 and 3
        stab_env = np.exp(-((td % (beat_s * 2.0)) / (beat_s * 2.0)) * 7.0)
        stab_l = 0.24 * stab_env * (np.sin(2 * math.pi * 261.63 * td) + 0.7 * np.sin(2 * math.pi * 311.13 * td) + 0.5 * np.sin(2 * math.pi * 392.0 * td))
        stab_r = 0.24 * stab_env * (np.sin(2 * math.pi * 262.10 * td + 0.4) + 0.7 * np.sin(2 * math.pi * 310.7 * td) + 0.5 * np.sin(2 * math.pi * 392.4 * td))
        fade_out = np.minimum(1.0, (dur - t[post]) / 0.35)
        sig_l[post] = (kick + bass + hat + stab_l) * fade_out
        sig_r[post] = (kick + bass + hat * 0.9 + stab_r) * fade_out
    else:
        # Soft pink-ish room tone / car cabin ambience
        white = rng.normal(0, 1, n)
        b = np.cumsum(white)
        b = b - np.convolve(b, np.ones(400) / 400.0, mode="same")
        b = b / (np.max(np.abs(b)) + 1e-6) * 0.06
        sig_l = b
        sig_r = np.roll(b, 17)

    peak = max(np.max(np.abs(sig_l)), np.max(np.abs(sig_r)), 1e-6)
    scale = 0.85 / peak if args.style == "beat_drop_club" else (0.72 / peak if args.style == "warm_lofi" else 0.15 / peak)
    stereo = np.stack([sig_l * scale, sig_r * scale], axis=1)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(out, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print(json.dumps({"ok": True, "out": out, "style": args.style, "duration_sec": dur, "bytes": os.path.getsize(out)}))


def main():
    ap = argparse.ArgumentParser(description="God Reels Maker v3.0 Audio, Music Ducking, Foley & Mastering CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_mix = sub.add_parser("mix-music", help="Mix or replace music bed with optional sidechain ducking + -15 LUFS")
    p_mix.add_argument("--video", required=True)
    p_mix.add_argument("--music", required=True)
    p_mix.add_argument("--out", required=True)
    p_mix.add_argument("--duck", action="store_true", help="Sidechain duck music whenever voice speaks")
    p_mix.add_argument("--replace-audio", action="store_true", help="Replace video audio completely with music track")
    p_mix.add_argument("--music-vol", type=float, default=0.35)
    p_mix.add_argument("--music-offset", type=float, default=0.0)
    p_mix.add_argument("--fade-out", type=float, default=0.55)
    p_mix.set_defaults(func=cmd_mix_music)

    p_sfx = sub.add_parser("add-foley", help="Layer timestamped foley SFX into video audio at exact second")
    p_sfx.add_argument("--video", required=True)
    p_sfx.add_argument("--foley", required=True)
    p_sfx.add_argument("--at", type=float, required=True, help="Timestamp in seconds")
    p_sfx.add_argument("--out", required=True)
    p_sfx.add_argument("--vol", type=float, default=0.55)
    p_sfx.set_defaults(func=cmd_add_foley)

    p_ext = sub.add_parser("extract-audio", help="Extract clean 48kHz stereo WAV/MP3 from video")
    p_ext.add_argument("--video", required=True)
    p_ext.add_argument("--out", required=True)
    p_ext.set_defaults(func=cmd_extract_audio)

    p_lufs = sub.add_parser("measure-lufs", help="Audit EBU R128 loudness (-14 to -15 LUFS target)")
    p_lufs.add_argument("--video", required=True)
    p_lufs.set_defaults(func=cmd_measure_lufs)

    p_bed = sub.add_parser("make-ambient-bed", help="Generate clean royalty-free warm_lofi, beat_drop_club, or room_tone WAV bed")
    p_bed.add_argument("--out", required=True)
    p_bed.add_argument("--duration", type=float, default=10.0)
    p_bed.add_argument("--style", choices=["warm_lofi", "beat_drop_club", "room_tone"], default="warm_lofi")
    p_bed.add_argument("--drop-at", type=float, default=4.5, help="Exact beat-drop timestamp in seconds (beat_drop_club only)")
    p_bed.set_defaults(func=cmd_make_ambient_bed)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
