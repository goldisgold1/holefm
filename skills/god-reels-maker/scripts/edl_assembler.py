#!/usr/bin/env python3
"""Deterministic $0 FFmpeg Multi-Cam & Comedic-Rhythm EDL Assembler.

Compiles a JSON Edit Decision List (EDL) into a clean, normalized, metadata-stripped
vertical Reel (.mp4) supporting:
  - Multi-cam shot-reverse-shot (`type: "single"`)
  - Comedic digital punch-in zooms (`zoom_scale`, `zoom_y_frac`)
  - Top/bottom split-screen reaction panels (`type: "split_v"`, `divider_px` black bar)
  - Independent audio/video cuts for L-cuts & J-cuts (`audio_cuts`)
  - Built-in procedural SFX: `bleep_1khz` (mutes voice underneath + 1kHz censor beep)
    and `vine_boom` (punchy decaying sub-bass boom), plus local SFX files
  - Optional BGM bed with auto-ducking (`sidechaincompress`) & dead-silence `mute_windows`
  - Clean ZERO burnt-in captions by default (when `subtitles` / `top_banner` are omitted or empty)
  - Optional Pillow RGBA PNG overlays for `top_banner` & timed `subtitles` (true per-line centering, 82% auto-wrap, soft drop-shadow + thin stroke, zero raw FFmpeg `drawtext`)
  - Optional per-cut `eq` (`brightness`, `contrast`, `saturation`) on `single` cuts and `split_v` `top`/`bottom` panels
  - `-14.2 LUFS` loudness normalization (toggleable via `loudnorm`, default `True`) + `-map_metadata -1`

Subcommands:
  assemble <edl.json> --out <final.mp4> [--workdir <tmp_dir>]
  probe-speech <video.mp4>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple


OVERLAY_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\seguisb.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def _load_overlay_font(fontsize: int):
    from PIL import ImageFont

    size = max(8, int(fontsize))
    for path in OVERLAY_FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _parse_rgba_color(color_spec: str, default: Tuple[int, int, int, int] = (255, 255, 255, 255)) -> Tuple[int, int, int, int]:
    from PIL import ImageColor

    raw = str(color_spec or "").strip()
    if not raw:
        return default
    try:
        rgb = ImageColor.getrgb(raw)
        if len(rgb) == 4:
            return (int(rgb[0]), int(rgb[1]), int(rgb[2]), int(rgb[3]))
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]), 255)
    except Exception:
        return default


def _wrap_text_lines(draw: Any, text: str, font: Any, max_width: int, stroke_width: int) -> List[str]:
    wrapped: List[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            wrapped.append("")
            continue
        words = stripped.split()
        cur = words[0]
        for word in words[1:]:
            candidate = f"{cur} {word}"
            bbox = draw.textbbox((0, 0), candidate, font=font, stroke_width=stroke_width)
            if (bbox[2] - bbox[0]) <= max_width:
                cur = candidate
            else:
                wrapped.append(cur)
                cur = word
        wrapped.append(cur)
    return wrapped


def _render_text_overlay_png(
    out_png: str,
    text: str,
    width: int,
    height: int,
    y_frac: float,
    fontsize: int,
    fontcolor: str = "white",
) -> None:
    from PIL import Image, ImageDraw

    font = _load_overlay_font(fontsize)
    stroke_width = 2
    max_text_w = max(32, int(round(width * 0.82)))
    fill_rgba = _parse_rgba_color(fontcolor)
    shadow_rgba = (0, 0, 0, 150)
    stroke_rgba = (0, 0, 0, 220)

    probe_img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    probe_draw = ImageDraw.Draw(probe_img)
    lines = _wrap_text_lines(probe_draw, text, font, max_text_w, stroke_width)
    if not lines:
        probe_img.save(out_png, "PNG")
        return

    try:
        ascent, descent = font.getmetrics()
        base_line_h = max(int(fontsize), ascent + descent)
    except Exception:
        base_line_h = int(round(fontsize * 1.2))
    line_spacing = max(6, int(round(fontsize * 0.2)))
    step_y = base_line_h + line_spacing
    total_h = base_line_h + step_y * (len(lines) - 1)

    y_start = int(round(height * y_frac))
    y_start = max(4, min(y_start, max(4, height - total_h - 4)))

    shadow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow_layer)
    text_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    text_draw = ImageDraw.Draw(text_layer)

    for idx, line in enumerate(lines):
        if not line:
            continue
        bbox = probe_draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)
        line_w = bbox[2] - bbox[0]
        x_pos = int(round((width - line_w) / 2.0 - bbox[0]))
        y_pos = y_start + idx * step_y
        shadow_draw.text(
            (x_pos + 2, y_pos + 3),
            line,
            font=font,
            fill=shadow_rgba,
            stroke_width=stroke_width,
            stroke_fill=shadow_rgba,
        )
        text_draw.text(
            (x_pos, y_pos),
            line,
            font=font,
            fill=fill_rgba,
            stroke_width=stroke_width,
            stroke_fill=stroke_rgba,
        )

    composed = Image.alpha_composite(shadow_layer, text_layer)
    composed.save(out_png, "PNG")


def _render_image_overlay_png(
    out_png: str,
    src_img_path: str,
    canvas_w: int,
    canvas_h: int,
    x_frac: float = 0.5,
    y_frac: float = 0.68,
    width_frac: float = 0.45,
) -> None:
    from PIL import Image, ImageDraw

    if not os.path.exists(src_img_path):
        raise FileNotFoundError(f"Image overlay file not found: {src_img_path}")
    with Image.open(src_img_path) as raw:
        im = raw.convert("RGBA")
        target_w = max(16, int(round(canvas_w * max(0.05, min(0.95, float(width_frac))))))
        scale = target_w / max(1.0, float(im.width))
        target_h = max(16, int(round(im.height * scale)))
        if target_h > int(canvas_h * 0.85):
            scale = (canvas_h * 0.85) / max(1.0, float(im.height))
            target_h = max(16, int(round(im.height * scale)))
            target_w = max(16, int(round(im.width * scale)))
        resized = im.resize((target_w, target_h), Image.Resampling.LANCZOS)

    cx = int(round(canvas_w * max(0.0, min(1.0, float(x_frac)))))
    cy = int(round(canvas_h * max(0.0, min(1.0, float(y_frac)))))
    left = max(4, min(canvas_w - target_w - 4, cx - target_w // 2))
    top = max(4, min(canvas_h - target_h - 4, cy - target_h // 2))

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(canvas)
    shadow_draw.rectangle(
        [left + 4, top + 6, left + target_w + 4, top + target_h + 6],
        fill=(0, 0, 0, 115),
    )
    canvas.alpha_composite(resized, dest=(left, top))
    canvas.save(out_png, "PNG")


def _eq_filter_clause(eq_cfg: Any) -> str:
    if not isinstance(eq_cfg, dict) or not eq_cfg:
        return ""
    brightness = float(eq_cfg.get("brightness") if eq_cfg.get("brightness") is not None else 0.0)
    contrast = float(eq_cfg.get("contrast") if eq_cfg.get("contrast") is not None else 1.0)
    saturation = float(eq_cfg.get("saturation") if eq_cfg.get("saturation") is not None else 1.0)
    if abs(brightness) <= 1e-4 and abs(contrast - 1.0) <= 1e-4 and abs(saturation - 1.0) <= 1e-4:
        return ""
    return f",eq=brightness={brightness:.3f}:contrast={contrast:.3f}:saturation={saturation:.3f}"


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
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {
        "path": os.path.abspath(path),
        "duration_sec": round(dur, 3),
        "width": int(v.get("width") or 0) if v else 0,
        "height": int(v.get("height") or 0) if v else 0,
        "has_audio": has_audio,
    }


def probe_speech(path: str, noise_db: float = -32.0, min_silence: float = 0.22) -> Dict[str, Any]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Video not found: {path}")
    meta = probe_video(path)
    dur = float(meta["duration_sec"])
    if not meta["has_audio"] or dur <= 0.0:
        return {**meta, "speech_windows": [], "silence_windows": []}

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        path,
        "-af",
        f"silencedetect=n={noise_db}dB:d={min_silence}",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    text = res.stderr or ""
    silences: List[Tuple[float, float]] = []
    cur_start = None
    for line in text.splitlines():
        m_s = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_s:
            cur_start = float(m_s.group(1))
        m_e = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_e:
            e_v = float(m_e.group(1))
            s_v = cur_start if cur_start is not None else 0.0
            silences.append((max(0.0, s_v), min(dur, e_v)))
            cur_start = None
    if cur_start is not None:
        silences.append((max(0.0, cur_start), dur))

    speech: List[Dict[str, float]] = []
    cursor = 0.0
    for s0, s1 in sorted(silences):
        if s0 - cursor >= 0.06:
            speech.append({"start_sec": round(cursor, 3), "end_sec": round(s0, 3)})
        cursor = max(cursor, s1)
    if dur - cursor >= 0.06:
        speech.append({"start_sec": round(cursor, 3), "end_sec": round(dur, 3)})

    return {
        **meta,
        "speech_windows": speech,
        "silence_windows": [{"start_sec": round(a, 3), "end_sec": round(b, 3)} for a, b in silences],
    }


def _norm_single_video_expr(
    in_label: str,
    out_label: str,
    in_sec: float,
    out_sec: float,
    w: int,
    h: int,
    fps: int,
    zoom_scale: float = 1.0,
    zoom_y_frac: float = 0.35,
    eq: Any = None,
) -> str:
    base = (
        f"[{in_label}]trim=start={in_sec:.3f}:end={out_sec:.3f},"
        f"setpts=PTS-STARTPTS,fps={fps},"
        f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}"
    )
    if zoom_scale and zoom_scale > 1.01:
        zw = max(2, int(round(w * zoom_scale)) // 2 * 2)
        zh = max(2, int(round(h * zoom_scale)) // 2 * 2)
        cx = max(0, (zw - w) // 2)
        cy = max(0, min(zh - h, int(round((zh - h) * max(0.0, min(1.0, zoom_y_frac))))))
        base += f",scale={zw}:{zh}:flags=lanczos,crop={w}:{h}:{cx}:{cy}"
    base += _eq_filter_clause(eq)
    base += f",setsar=1,format=yuv420p[{out_label}]"
    return base


def _generate_vine_boom_wav(out_wav: str, duration_sec: float = 1.1) -> None:
    # Procedural punchy sub-bass boom (75Hz -> 38Hz exponential pitch/amp decay + lowpass)
    expr = (
        "0.92*sin(2*PI*(38+44*exp(-7.5*t))*t)*exp(-3.4*t)"
        "+0.25*sin(2*PI*110*t)*exp(-14*t)"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"aevalsrc='{expr}':s=48000:c=stereo:d={duration_sec:.3f}",
        "-af",
        "lowpass=f=220,afade=t=in:st=0:d=0.006,afade=t=out:st="
        f"{max(0.05, duration_sec - 0.15):.3f}:d=0.15",
        out_wav,
    ]
    subprocess.run(cmd, check=True)


def _generate_bleep_wav(out_wav: str, duration_sec: float = 0.35) -> None:
    d = max(0.08, float(duration_sec))
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=1000:sample_rate=48000:duration={d:.3f}",
        "-af",
        f"aformat=channel_layouts=stereo,volume=-4dB,afade=t=in:st=0:d=0.008,afade=t=out:st={max(0.01, d - 0.01):.3f}:d=0.01",
        out_wav,
    ]
    subprocess.run(cmd, check=True)


def assemble_edl(edl_path: str, out_mp4: str, workdir: str = "") -> Dict[str, Any]:
    if not os.path.exists(edl_path):
        raise FileNotFoundError(f"EDL JSON not found: {edl_path}")
    edl = json.loads(Path(edl_path).read_text(encoding="utf-8"))

    canvas = edl.get("canvas") or {}
    w = int(canvas.get("width") or 1080)
    h = int(canvas.get("height") or 1920)
    fps = int(canvas.get("fps") or 30)

    sources = edl.get("sources") or {}
    if not isinstance(sources, dict) or not sources:
        raise ValueError("EDL requires non-empty 'sources' dict")

    # Resolve source paths & map to FFmpeg input indices
    src_keys = list(sources.keys())
    src_idx: Dict[str, int] = {}
    src_meta: Dict[str, Dict[str, Any]] = {}
    ffmpeg_inputs: List[str] = []
    for i, key in enumerate(src_keys):
        p = str(sources[key])
        if not os.path.exists(p):
            raise FileNotFoundError(f"EDL source '{key}' missing on disk: {p}")
        src_idx[key] = i
        src_meta[key] = probe_video(p)
        ffmpeg_inputs.extend(["-i", p])

    video_cuts = edl.get("video_cuts") or []
    if not video_cuts:
        raise ValueError("EDL requires non-empty 'video_cuts' list")

    created_tmp = False
    if workdir:
        wdir = Path(workdir)
        wdir.mkdir(parents=True, exist_ok=True)
    else:
        wdir = Path(tempfile.mkdtemp(prefix="edl_asm_"))
        created_tmp = True

    try:
        filter_parts: List[str] = []
        v_labels: List[str] = []
        auto_audio_cuts: List[Dict[str, Any]] = []
        timeline_cursor = 0.0

        for idx, cut in enumerate(video_cuts):
            ctype = str(cut.get("type") or "single").strip().lower()
            vlab = f"vseg{idx}"
            if ctype == "single":
                skey = str(cut["src"])
                if skey not in src_idx:
                    raise KeyError(f"Unknown video_cuts[{idx}].src '{skey}'")
                t0 = float(cut["in_sec"])
                t1 = float(cut["out_sec"])
                dur = max(0.05, t1 - t0)
                zoom_scale = float(cut.get("zoom_scale") or 1.0)
                zoom_y_frac = float(cut.get("zoom_y_frac") if cut.get("zoom_y_frac") is not None else 0.35)
                filter_parts.append(
                    _norm_single_video_expr(
                        f"{src_idx[skey]}:v", vlab, t0, t1, w, h, fps, zoom_scale, zoom_y_frac, eq=cut.get("eq")
                    )
                )
                v_labels.append(f"[{vlab}]")
                auto_audio_cuts.append(
                    {
                        "src": skey,
                        "in_sec": t0,
                        "out_sec": t1,
                        "timeline_start_sec": timeline_cursor,
                        "gain_db": float(cut.get("gain_db") or 0.0),
                        "fade_ms": int(cut.get("fade_ms") or 15),
                    }
                )
                timeline_cursor += dur

            elif ctype == "split_v":
                top = cut["top"]
                bot = cut["bottom"]
                t_key, b_key = str(top["src"]), str(bot["src"])
                if t_key not in src_idx or b_key not in src_idx:
                    raise KeyError(f"Unknown split_v src in video_cuts[{idx}]")
                t0_top, t1_top = float(top["in_sec"]), float(top["out_sec"])
                t0_bot, t1_bot = float(bot["in_sec"]), float(bot["out_sec"])
                dur = min(max(0.05, t1_top - t0_top), max(0.05, t1_bot - t0_bot))
                t1_top = t0_top + dur
                t1_bot = t0_bot + dur

                div_px = int(cut.get("divider_px") if cut.get("divider_px") is not None else 6)
                div_px = max(0, div_px // 2 * 2)
                panel_h = ((h - div_px) // 2) // 2 * 2
                # Ensure exact total height h
                bot_h = h - panel_h - div_px

                top_lab = f"vtop{idx}"
                bot_lab = f"vbot{idx}"
                div_lab = f"vdiv{idx}"

                top_y_frac = float(top.get("crop_y_frac") if top.get("crop_y_frac") is not None else 0.06)
                bot_y_frac = float(bot.get("crop_y_frac") if bot.get("crop_y_frac") is not None else 0.06)
                top_y_frac = max(0.0, min(1.0, top_y_frac))
                bot_y_frac = max(0.0, min(1.0, bot_y_frac))

                top_eq = _eq_filter_clause(top.get("eq"))
                bot_eq = _eq_filter_clause(bot.get("eq"))

                filter_parts.append(
                    f"[{src_idx[t_key]}:v]trim=start={t0_top:.3f}:end={t1_top:.3f},"
                    f"setpts=PTS-STARTPTS,fps={fps},"
                    f"scale={w}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop={w}:{panel_h}:(in_w-{w})/2:(in_h-{panel_h})*{top_y_frac:.3f}{top_eq},setsar=1,format=yuv420p[{top_lab}]"
                )
                filter_parts.append(
                    f"[{src_idx[b_key]}:v]trim=start={t0_bot:.3f}:end={t1_bot:.3f},"
                    f"setpts=PTS-STARTPTS,fps={fps},"
                    f"scale={w}:{bot_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop={w}:{bot_h}:(in_w-{w})/2:(in_h-{bot_h})*{bot_y_frac:.3f}{bot_eq},setsar=1,format=yuv420p[{bot_lab}]"
                )
                if div_px > 0:
                    filter_parts.append(
                        f"color=c=black:s={w}x{div_px}:r={fps}:d={dur:.3f},format=yuv420p[{div_lab}]"
                    )
                    filter_parts.append(
                        f"[{top_lab}][{div_lab}][{bot_lab}]vstack=inputs=3,setsar=1,format=yuv420p[{vlab}]"
                    )
                else:
                    filter_parts.append(
                        f"[{top_lab}][{bot_lab}]vstack=inputs=2,setsar=1,format=yuv420p[{vlab}]"
                    )
                v_labels.append(f"[{vlab}]")

                audio_choice = str(cut.get("audio_src") or "top").strip().lower()
                if audio_choice == "bottom":
                    auto_audio_cuts.append(
                        {
                            "src": b_key,
                            "in_sec": t0_bot,
                            "out_sec": t1_bot,
                            "timeline_start_sec": timeline_cursor,
                            "gain_db": float(cut.get("gain_db") or 0.0),
                            "fade_ms": int(cut.get("fade_ms") or 15),
                        }
                    )
                else:
                    auto_audio_cuts.append(
                        {
                            "src": t_key,
                            "in_sec": t0_top,
                            "out_sec": t1_top,
                            "timeline_start_sec": timeline_cursor,
                            "gain_db": float(cut.get("gain_db") or 0.0),
                            "fade_ms": int(cut.get("fade_ms") or 15),
                        }
                    )
                timeline_cursor += dur
            else:
                raise ValueError(f"Unsupported video_cuts[{idx}].type '{ctype}'")

        total_dur = round(timeline_cursor, 3)

        # Concat video track
        if len(v_labels) == 1:
            v_cur = v_labels[0].strip("[]")
        else:
            v_cur = "vconcat"
            filter_parts.append(f"{''.join(v_labels)}concat=n={len(v_labels)}:v=1:a=0[{v_cur}]")

        # Optional $0 iPhone luma-only sensor grain BEFORE overlays so text/graphics stay crisp
        grain = str(edl.get("grain") if edl.get("grain") is not None else "iphone_luma").strip().lower()
        grain_map = {"iphone_luma": 3, "light": 5, "night": 9}
        if grain in grain_map:
            filter_parts.append(f"[{v_cur}]format=yuv420p,noise=c0s={grain_map[grain]}:c0f=t+u[vgrained]")
            v_cur = "vgrained"

        # Optional timed image_overlays (Director prop / graphic card cut-ins)
        next_input_idx = len(src_keys)
        for iidx, img_ov in enumerate(edl.get("image_overlays") or []):
            src_img = str(img_ov.get("file") or "").strip()
            if not src_img:
                continue
            ov_png = str((wdir / f"img_overlay_{iidx:03d}.png").resolve())
            _render_image_overlay_png(
                out_png=ov_png,
                src_img_path=src_img,
                canvas_w=w,
                canvas_h=h,
                x_frac=float(img_ov.get("x_frac") if img_ov.get("x_frac") is not None else 0.5),
                y_frac=float(img_ov.get("y_frac") if img_ov.get("y_frac") is not None else 0.68),
                width_frac=float(img_ov.get("width_frac") if img_ov.get("width_frac") is not None else 0.45),
            )
            ffmpeg_inputs.extend(["-i", ov_png])
            ov_idx = next_input_idx
            next_input_idx += 1
            v_next = f"vimg{iidx}"
            enable_clause = ""
            if img_ov.get("start_sec") is not None and img_ov.get("end_sec") is not None:
                enable_clause = (
                    f":enable='between(t,{float(img_ov['start_sec']):.3f},{float(img_ov['end_sec']):.3f})'"
                )
            filter_parts.append(
                f"[{v_cur}][{ov_idx}:v]overlay=0:0:eof_action=repeat{enable_clause}[{v_next}]"
            )
            v_cur = v_next

        # Optional Pillow RGBA PNG overlays (top_banner + subtitles).
        # Clean ZERO burnt-in captions is the default when omitted or empty.
        draw_items: List[Dict[str, Any]] = []
        top_banner = edl.get("top_banner")
        if isinstance(top_banner, dict) and str(top_banner.get("text") or "").strip():
            draw_items.append(
                {
                    "text": str(top_banner["text"]).strip(),
                    "y_frac": float(top_banner.get("y_frac") if top_banner.get("y_frac") is not None else 0.08),
                    "fontsize": int(top_banner.get("fontsize") or 46),
                    "fontcolor": str(top_banner.get("fontcolor") or "white"),
                    "start_sec": None,
                    "end_sec": None,
                }
            )
        for sub in edl.get("subtitles") or []:
            txt = str(sub.get("text") or "").strip()
            if not txt:
                continue
            draw_items.append(
                {
                    "text": txt,
                    "y_frac": float(sub.get("y_frac") if sub.get("y_frac") is not None else 0.72),
                    "fontsize": int(sub.get("fontsize") or 42),
                    "fontcolor": str(sub.get("fontcolor") or "white"),
                    "start_sec": float(sub["start_sec"]),
                    "end_sec": float(sub["end_sec"]),
                }
            )

        for tidx, item in enumerate(draw_items):
            ov_png = str((wdir / f"overlay_{tidx:03d}.png").resolve())
            _render_text_overlay_png(
                out_png=ov_png,
                text=item["text"],
                width=w,
                height=h,
                y_frac=item["y_frac"],
                fontsize=item["fontsize"],
                fontcolor=item["fontcolor"],
            )
            ffmpeg_inputs.extend(["-i", ov_png])
            ov_idx = next_input_idx
            next_input_idx += 1
            v_next = f"vov{tidx}"
            enable_clause = ""
            if item["start_sec"] is not None and item["end_sec"] is not None:
                enable_clause = f":enable='between(t,{item['start_sec']:.3f},{item['end_sec']:.3f})'"
            filter_parts.append(
                f"[{v_cur}][{ov_idx}:v]overlay=0:0:eof_action=repeat{enable_clause}[{v_next}]"
            )
            v_cur = v_next

        # Audio track assembly (supports independent L-cuts & J-cuts!)
        audio_cuts = edl.get("audio_cuts") if edl.get("audio_cuts") else auto_audio_cuts
        a_mix_labels: List[str] = []

        # Base silence bed of exact total_dur so amix always spans full video length
        filter_parts.append(
            f"anullsrc=r=48000:cl=stereo:d={total_dur:.3f}[abase_sil]"
        )
        a_mix_labels.append("[abase_sil]")

        for aidx, ac in enumerate(audio_cuts):
            skey = str(ac["src"])
            if skey not in src_idx:
                raise KeyError(f"Unknown audio_cuts[{aidx}].src '{skey}'")
            if not src_meta[skey]["has_audio"]:
                continue
            t0 = float(ac["in_sec"])
            t1 = float(ac["out_sec"])
            dur = max(0.05, t1 - t0)
            tl_start = max(0.0, float(ac.get("timeline_start_sec") or 0.0))
            gain_db = float(ac.get("gain_db") or 0.0)
            fade_sec = min(dur * 0.25, max(0.005, float(ac.get("fade_ms") or 15) / 1000.0))
            delay_ms = int(round(tl_start * 1000.0))
            alab = f"aseg{aidx}"
            chain = (
                f"[{src_idx[skey]}:a]atrim=start={t0:.3f}:end={t1:.3f},"
                f"asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
                f"afade=t=in:st=0:d={fade_sec:.3f},afade=t=out:st={max(0.0, dur - fade_sec):.3f}:d={fade_sec:.3f}"
            )
            if abs(gain_db) > 0.05:
                chain += f",volume={gain_db:.1f}dB"
            if delay_ms > 0:
                chain += f",adelay={delay_ms}|{delay_ms}"
            chain += f"[{alab}]"
            filter_parts.append(chain)
            a_mix_labels.append(f"[{alab}]")

        # Mix voice bus
        filter_parts.append(
            f"{''.join(a_mix_labels)}amix=inputs={len(a_mix_labels)}:duration=first:dropout_transition=0:normalize=0[avoice_raw]"
        )

        # Process SFX (bleep_1khz mutes voice underneath; vine_boom & file overlay cleanly)
        sfx_list = edl.get("sfx") or []
        bleep_windows: List[Tuple[float, float]] = []
        sfx_labels: List[str] = []

        for sidx, sfx in enumerate(sfx_list):
            stype = str(sfx.get("type") or "file").strip().lower()
            s_start = max(0.0, float(sfx.get("start_sec") or 0.0))
            gain_db = float(sfx.get("gain_db") or 0.0)
            delay_ms = int(round(s_start * 1000.0))

            if stype == "bleep_1khz":
                sdur = max(0.08, float(sfx.get("duration_sec") or 0.35))
                bleep_wav = str((wdir / f"sfx_bleep_{sidx}.wav").resolve())
                _generate_bleep_wav(bleep_wav, sdur)
                ffmpeg_inputs.extend(["-i", bleep_wav])
                bleep_windows.append((s_start, s_start + sdur))
                in_i = next_input_idx
                next_input_idx += 1
            elif stype == "vine_boom":
                sdur = max(0.4, float(sfx.get("duration_sec") or 1.1))
                boom_wav = str((wdir / f"sfx_boom_{sidx}.wav").resolve())
                _generate_vine_boom_wav(boom_wav, sdur)
                ffmpeg_inputs.extend(["-i", boom_wav])
                in_i = next_input_idx
                next_input_idx += 1
            else:
                sf_path = str(sfx.get("file") or "")
                if not sf_path or not os.path.exists(sf_path):
                    raise FileNotFoundError(f"SFX file not found: {sf_path}")
                ffmpeg_inputs.extend(["-i", sf_path])
                in_i = next_input_idx
                next_input_idx += 1

            slab = f"asfx{sidx}"
            schain_parts: List[str] = []
            if stype not in ("bleep_1khz", "vine_boom"):
                has_in = sfx.get("in_sec") is not None
                has_out = sfx.get("out_sec") is not None
                trim_dur = None
                if has_in and has_out:
                    t_in = max(0.0, float(sfx["in_sec"]))
                    t_out = max(t_in + 0.05, float(sfx["out_sec"]))
                    trim_dur = t_out - t_in
                    schain_parts.append(f"atrim=start={t_in:.3f}:end={t_out:.3f},asetpts=PTS-STARTPTS")
                elif has_in:
                    t_in = max(0.0, float(sfx["in_sec"]))
                    schain_parts.append(f"atrim=start={t_in:.3f},asetpts=PTS-STARTPTS")
                elif has_out:
                    t_out = max(0.05, float(sfx["out_sec"]))
                    trim_dur = t_out
                    schain_parts.append(f"atrim=start=0.000:end={t_out:.3f},asetpts=PTS-STARTPTS")

            schain_parts.append("aformat=sample_rates=48000:channel_layouts=stereo")

            if stype not in ("bleep_1khz", "vine_boom"):
                pitch_st = float(sfx.get("pitch_semitones") or 0.0)
                if abs(pitch_st) > 0.01:
                    pfac = 2.0 ** (pitch_st / 12.0)
                    atmp = max(0.5, min(2.0, 1.0 / pfac))
                    schain_parts.append(f"asetrate=48000*{pfac:.5f},aresample=48000,atempo={atmp:.5f}")
                fi_ms = int(sfx.get("fade_in_ms") or 0)
                fo_ms = int(sfx.get("fade_out_ms") or 0)
                if fi_ms > 0:
                    schain_parts.append(f"afade=t=in:st=0:d={fi_ms / 1000.0:.3f}")
                if fo_ms > 0:
                    fo_sec = fo_ms / 1000.0
                    if trim_dur is not None:
                        schain_parts.append(f"afade=t=out:st={max(0.0, trim_dur - fo_sec):.3f}:d={fo_sec:.3f}")
                    else:
                        sf_dur = float(probe_video(str(sfx.get("file") or ""))["duration_sec"])
                        if sf_dur > fo_sec:
                            schain_parts.append(f"afade=t=out:st={max(0.0, sf_dur - fo_sec):.3f}:d={fo_sec:.3f}")

            if abs(gain_db) > 0.05:
                schain_parts.append(f"volume={gain_db:.1f}dB")
            if delay_ms > 0:
                schain_parts.append(f"adelay={delay_ms}|{delay_ms}")
            schain = f"[{in_i}:a]" + ",".join(schain_parts) + f"[{slab}]"
            filter_parts.append(schain)
            sfx_labels.append(f"[{slab}]")

        # Apply bleep mute windows to voice bus if any
        if bleep_windows:
            cond = "+".join([f"between(t,{a:.3f},{b:.3f})" for a, b in bleep_windows])
            filter_parts.append(f"[avoice_raw]volume=enable='{cond}':volume=0[avoice]")
        else:
            filter_parts.append("[avoice_raw]anull[avoice]")

        # Optional BGM with auto-ducking & dead-silence comedic mute_windows
        bgm = edl.get("bgm")
        final_bus_inputs = ["[avoice]"] + sfx_labels
        if isinstance(bgm, dict) and str(bgm.get("file") or "").strip():
            bgm_path = str(bgm["file"])
            if not os.path.exists(bgm_path):
                raise FileNotFoundError(f"BGM file not found: {bgm_path}")
            ffmpeg_inputs.extend(["-stream_loop", "-1", "-i", bgm_path])
            bgm_i = next_input_idx
            next_input_idx += 1
            bgm_gain = float(bgm.get("gain_db") if bgm.get("gain_db") is not None else -18.0)
            bchain = (
                f"[{bgm_i}:a]atrim=start=0:end={total_dur:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,volume={bgm_gain:.1f}dB"
            )
            mute_wins = bgm.get("mute_windows") or []
            if mute_wins:
                mcond = "+".join([f"between(t,{float(a):.3f},{float(b):.3f})" for a, b in mute_wins])
                bchain += f",volume=enable='{mcond}':volume=0"
            bchain += "[abgm_prep]"
            filter_parts.append(bchain)

            if bgm.get("duck_under_voice", True):
                filter_parts.append("[avoice]asplit=2[avoice_mix][avoice_sc]")
                filter_parts.append(
                    "[abgm_prep][avoice_sc]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=250[abgm_duck]"
                )
                final_bus_inputs = ["[avoice_mix]", "[abgm_duck]"] + sfx_labels
            else:
                final_bus_inputs.append("[abgm_prep]")

        use_loudnorm = bool(edl.get("loudnorm", True))
        norm_filter = "loudnorm=I=-14.2:TP=-1.5:LRA=11" if use_loudnorm else "anull"
        if len(final_bus_inputs) == 1:
            filter_parts.append(
                f"{final_bus_inputs[0]}atrim=start=0:end={total_dur:.3f},"
                f"{norm_filter}[aout]"
            )
        else:
            filter_parts.append(
                f"{''.join(final_bus_inputs)}amix=inputs={len(final_bus_inputs)}:duration=first:dropout_transition=0:normalize=0,"
                f"atrim=start=0:end={total_dur:.3f},{norm_filter}[aout]"
            )

        filter_script = wdir / "filter_complex.txt"
        filter_script.write_text(";\n".join(filter_parts), encoding="utf-8")

        Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            *ffmpeg_inputs,
            "-filter_complex_script",
            str(filter_script),
            "-map",
            f"[{v_cur}]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            str(int(edl.get("crf") or 16)),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-map_metadata",
            "-1",
            out_mp4,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg EDL assembly failed:\n{res.stderr}")

        out_meta = probe_video(out_mp4)
        return {
            "ok": True,
            "out_mp4": os.path.abspath(out_mp4),
            "expected_duration_sec": total_dur,
            "actual_duration_sec": out_meta["duration_sec"],
            "width": out_meta["width"],
            "height": out_meta["height"],
            "has_audio": out_meta["has_audio"],
            "bytes": os.path.getsize(out_mp4),
        }
    finally:
        if created_tmp:
            shutil.rmtree(wdir, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic $0 FFmpeg Multi-Cam & Comedic-Rhythm EDL Assembler")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_asm = sub.add_parser("assemble", help="Compile EDL JSON into final .mp4")
    p_asm.add_argument("edl_json", help="Path to EDL JSON file")
    p_asm.add_argument("--out", required=True, help="Output .mp4 path")
    p_asm.add_argument("--workdir", default="", help="Optional persistent temp directory for filter scripts")

    p_prb = sub.add_parser("probe-speech", help="Detect exact speech & silence timestamps via silencedetect")
    p_prb.add_argument("video_mp4", help="Path to .mp4")

    args = ap.parse_args()
    if args.cmd == "assemble":
        res = assemble_edl(args.edl_json, args.out, args.workdir)
        print(json.dumps(res, indent=2))
        return 0
    else:
        res = probe_speech(args.video_mp4)
        print(json.dumps(res, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
