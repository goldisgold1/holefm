#!/usr/bin/env python3
"""
ugc_realism_and_overlays.py — Stage 5 Phone Realism, Clean Metadata & All 5 Empirical Native Overlay Skins.
Built from:
  - 150-Watched-Outlier Overlay Distribution (97.3% covered by 5 skins):
      none | ig_classic_white | active_word_karaoke | small_tiktok_subs | snapchat_bar
  - vargHQ/caption-styles: ITU-R BT.1359 -50ms active-word lead, 9:16 safe box, >=4.5:1 contrast
  - vargHQ/footage-effects: seek-safe handheld micro-shake, temporal grain at CRF 16, text on untreated layer ABOVE grain/shake
  - wiltodelta/remove-ai-watermarks: clean container metadata stripping (-map_metadata -1)
"""
import argparse
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\calibrib.ttf",
    r"C:\Windows\Fonts\seguisb.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONT_REG_CANDIDATES = [
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    cands = FONT_CANDIDATES if bold else FONT_REG_CANDIDATES
    for p in cands:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def probe(path: str) -> dict:
    p = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,width,height,avg_frame_rate,r_frame_rate",
        "-of", "json", path,
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {p.stderr}")
    d = json.loads(p.stdout or "{}")
    vs = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    aus = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    fps_str = vs.get("avg_frame_rate") or vs.get("r_frame_rate") or "30/1"
    try:
        n, den = fps_str.split("/")
        fps = float(n) / max(float(den), 1.0)
    except Exception:
        fps = 30.0
    return {
        "duration": float((d.get("format") or {}).get("duration") or 0.0),
        "width": int(vs.get("width") or 720),
        "height": int(vs.get("height") or 1280),
        "fps": round(fps, 3),
        "has_audio": len(aus) > 0,
    }


def detect_speech_windows(video_path: str, duration: float) -> list:
    p = subprocess.run([
        "ffmpeg", "-hide_banner", "-i", video_path,
        "-af", "silencedetect=noise=-32dB:d=0.20", "-vn", "-f", "null", "-",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    silences = []
    cur = None
    for line in (p.stderr or "").splitlines():
        ms = re.search(r"silence_start:\s*([0-9.]+)", line)
        if ms:
            cur = float(ms.group(1))
        me = re.search(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line)
        if me:
            end_t = float(me.group(1))
            dur = float(me.group(2))
            st = cur if cur is not None else max(0.0, end_t - dur)
            silences.append((st, end_t))
            cur = None
    if cur is not None and duration > cur:
        silences.append((cur, duration))
    windows = []
    pos = 0.0
    for st, en in silences:
        if st - pos >= 0.12:
            windows.append((pos, st))
        pos = max(pos, en)
    if duration - pos >= 0.12:
        windows.append((pos, duration))
    return windows or [(0.15, max(0.5, duration - 0.15))]


def build_word_timings_from_transcript(transcript: str, windows: list, lead_ms: int = 50) -> list:
    """Distribute transcript words proportionally across active speech windows with ITU-R BT.1359 early lead."""
    tokens = [w for w in transcript.strip().split() if w]
    if not tokens:
        return []
    total_active = sum(max(0.05, en - st) for st, en in windows)
    weights = [max(2, len(re.sub(r"[^a-zA-Z0-9]", "", tok))) for tok in tokens]
    total_w = float(sum(weights))
    lead = lead_ms / 1000.0

    # Flatten active timeline -> real timestamps
    def map_t(u: float) -> float:
        acc = 0.0
        for st, en in windows:
            seg = max(0.05, en - st)
            if acc + seg >= u:
                return st + (u - acc)
            acc += seg
        return windows[-1][1]

    out = []
    u_cur = 0.0
    for tok, wt in zip(tokens, weights):
        u_next = u_cur + total_active * (wt / total_w)
        st_real = max(0.0, map_t(u_cur) - lead)
        en_real = max(st_real + 0.12, map_t(u_next) - lead * 0.4)
        out.append({"word": tok, "start": round(st_real, 3), "end": round(en_real, 3)})
        u_cur = u_next
    return out


def wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list:
    words = text.split()
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), test, font=font)
        if cur and (bbox[2] - bbox[0]) > max_w:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def draw_text_with_stroke(draw: ImageDraw.ImageDraw, xy, text: str, font, fill, stroke_w=3, stroke_fill=(0, 0, 0, 230)):
    x, y = xy
    # Soft drop shadow + crisp stroke
    draw.text((x + 2, y + 3), text, font=font, fill=(0, 0, 0, 150))
    draw.text((x, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def render_static_overlay_png(
    w: int,
    h: int,
    skin: str,
    hook_text: str,
    choices: list,
    y_pct: float,
    out_png: str,
    twitch_hud: bool = False,
    bar_y_frac: float = 0.55,
):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    safe_w = int(w * 0.72)  # 9:16 safe box (~68-72% W, keeps away from IG right buttons)

    if skin in ("snapchat_bar", "snapchat-bar") and hook_text:
        font_sz = max(24, int(h * 0.026))
        font = load_font(font_sz, bold=False)
        lines = wrap_lines(draw, hook_text, font, int(w * 0.88))
        line_metrics = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
        line_h = int(font_sz * 1.32)
        pad_y = int(font_sz * 0.48)
        bar_h = len(lines) * line_h + pad_y * 2
        anchor_y = y_pct if y_pct > 0 else bar_y_frac
        cy = int(h * anchor_y)
        y0 = max(int(h * 0.12), min(int(h * 0.88) - bar_h, cy - bar_h // 2))
        # Full-width translucent dark bar rgba(0, 0, 0, 0.58) -> alpha 148
        draw.rectangle([0, y0, w, y0 + bar_h], fill=(0, 0, 0, 148))
        for i, (line, bb) in enumerate(zip(lines, line_metrics)):
            tw = bb[2] - bb[0]
            th = bb[3] - bb[1]
            tx = (w - tw) // 2 - bb[0]
            slot_top = y0 + pad_y + i * line_h
            ty = slot_top + (line_h - th) // 2 - bb[1]
            draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))

    elif skin == "ig_classic_white" and hook_text:
        font_sz = max(28, int(h * 0.036))
        font = load_font(font_sz, bold=True)
        lines = wrap_lines(draw, hook_text, font, safe_w)
        line_h = int(font_sz * 1.24)
        total_h = len(lines) * line_h
        cy = int(h * (y_pct if y_pct > 0 else 0.22))
        y0 = max(int(h * 0.15), min(int(h * 0.64) - total_h, cy - total_h // 2))
        stroke_w = max(2, int(font_sz * 0.08))
        for i, line in enumerate(lines):
            bb = draw.textbbox((0, 0), line, font=font)
            tw = bb[2] - bb[0]
            tx = int(w * 0.47) - tw // 2  # Slightly left-weighted inside IG 9:16 safe box (right 18% has buttons)
            tx = max(int(w * 0.10), min(w - int(w * 0.16) - tw, (w - tw) // 2))
            draw_text_with_stroke(draw, (tx, y0 + i * line_h), line, font, (255, 255, 255, 255), stroke_w=stroke_w)

    elif skin == "small_tiktok_subs" and hook_text:
        font_sz = max(22, int(h * 0.028))
        font = load_font(font_sz, bold=True)
        lines = wrap_lines(draw, hook_text, font, safe_w)
        line_h = int(font_sz * 1.35)
        cy = int(h * (y_pct if y_pct > 0 else 0.60))
        y0 = cy - (len(lines) * line_h) // 2
        for i, line in enumerate(lines):
            bb = draw.textbbox((0, 0), line, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = (w - tw) // 2
            ty = y0 + i * line_h
            pad_x, pad_y = int(font_sz * 0.45), int(font_sz * 0.22)
            # 66% dark box gives >=6.8:1 WCAG contrast over worst-case white frame (vargHQ rule)
            draw.rounded_rectangle(
                [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + th + pad_y + 4],
                radius=10, fill=(10, 10, 12, 175),
            )
            draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))

    # Optional floating choice chips (for interactive_loop_or_quiz format #7)
    if choices:
        c_font_sz = max(24, int(h * 0.029))
        c_font = load_font(c_font_sz, bold=True)
        start_y = int(h * 0.30)
        for idx, label in enumerate(choices[:4]):
            bb = draw.textbbox((0, 0), label, font=c_font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = int(w * 0.14) if idx % 2 == 0 else int(w * 0.80) - tw
            ty = start_y + idx * int(c_font_sz * 2.1)
            pad_x, pad_y = int(c_font_sz * 0.55), int(c_font_sz * 0.28)
            draw.rounded_rectangle(
                [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + th + pad_y + 4],
                radius=16, fill=(255, 255, 255, 238),
            )
            draw.text((tx, ty), label, font=c_font, fill=(18, 18, 22, 255))

    if twitch_hud:
        # Subtle authentic IRL livestream top-left LIVE pill + viewer count + bottom-left mini chat strip (Format #11)
        hud_f = load_font(max(18, int(h * 0.017)), bold=True)
        chat_f = load_font(max(17, int(h * 0.016)), bold=False)
        draw.rounded_rectangle([int(w * 0.05), int(h * 0.08), int(w * 0.19), int(h * 0.112)], radius=6, fill=(225, 29, 72, 235))
        draw.text((int(w * 0.075), int(h * 0.085)), "LIVE", font=hud_f, fill=(255, 255, 255, 255))
        draw.rounded_rectangle([int(w * 0.21), int(h * 0.08), int(w * 0.37), int(h * 0.112)], radius=6, fill=(10, 10, 14, 175))
        draw.text((int(w * 0.235), int(h * 0.085)), "14.2K", font=hud_f, fill=(255, 255, 255, 240))
        chat_lines = [("kyle_tx:", "no way she just said that 💀"), ("marcus99:", "W cameraman"), ("j_miller:", "bro froze instantly")]
        cy_chat = int(h * 0.72)
        for user, msg in chat_lines:
            draw.rounded_rectangle([int(w * 0.05), cy_chat - 4, int(w * 0.62), cy_chat + int(h * 0.026)], radius=6, fill=(0, 0, 0, 125))
            draw.text((int(w * 0.065), cy_chat), f"{user} {msg}", font=chat_f, fill=(245, 245, 255, 235))
            cy_chat += int(h * 0.032)

    img.save(out_png)


def load_word_timings_from_json(path: str, lead_ms: int = 50) -> list:
    """Supports both simple [{word,start,end}] AND ElevenLabs Scribe / creative_transcribe_audio JSON ({words:[{text,start,end,type}]})."""
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    items = raw
    if isinstance(raw, dict):
        if "words" in raw:
            items = raw["words"]
        elif "transcripts" in raw and raw["transcripts"]:
            items = raw["transcripts"][0].get("words", [])
    lead = lead_ms / 1000.0
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if it.get("type") and it.get("type") != "word":
            continue
        tok = str(it.get("word") or it.get("text") or "").strip()
        if not tok:
            continue
        st = max(0.0, float(it.get("start", 0.0)) - lead)
        en = max(st + 0.08, float(it.get("end", st + 0.25)) - lead * 0.4)
        out.append({"word": tok, "start": round(st, 3), "end": round(en, 3)})
    return out


def render_karaoke_cards(
    w: int, h: int, words: list, skin: str, y_pct: float, pill_rgb: tuple, trigger_words: set, tmp_dir: Path
) -> list:
    """Group words into 2-4 word pages (<=1.3s or gap >0.4s) and render one crisp Pillow RGBA PNG per active word state."""
    pages = []
    cur = []
    for item in words:
        if cur and (len(cur) >= 3 or (item["start"] - cur[-1]["end"]) > 0.38 or (item["end"] - cur[0]["start"]) > 1.45):
            pages.append(cur)
            cur = [item]
        else:
            cur.append(item)
    if cur:
        pages.append(cur)

    font_sz = max(28, int(h * (0.040 if skin == "active_word_karaoke" else 0.028)))
    font = load_font(font_sz, bold=True)
    cy = int(h * (y_pct if y_pct > 0 else 0.59))
    stroke_w = max(2, int(font_sz * 0.09))
    pad_x = int(font_sz * 0.28)
    pad_y = int(font_sz * 0.16)
    space_w = int(font_sz * 0.32)

    events = []
    ev_idx = 0
    for page in pages:
        for active_i, active_tok in enumerate(page):
            st = active_tok["start"]
            en = page[active_i + 1]["start"] if active_i + 1 < len(page) else (active_tok["end"] + 0.18)
            if en <= st + 0.04:
                en = st + 0.12

            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)

            # Measure total row width (shrink slightly if >74% W)
            boxes = [draw.textbbox((0, 0), t["word"], font=font) for t in page]
            widths = [b[2] - b[0] for b in boxes]
            heights = [b[3] - b[1] for b in boxes]
            total_w = sum(widths) + space_w * (len(page) - 1)
            row_h = max(heights) if heights else font_sz
            x = (w - total_w) // 2
            y = cy - row_h // 2

            if skin == "small_tiktok_subs":
                line_text = " ".join(t["word"] for t in page)
                bb = draw.textbbox((0, 0), line_text, font=font)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                lx = (w - tw) // 2
                draw.rounded_rectangle(
                    [lx - pad_x * 2, y - pad_y, lx + tw + pad_x * 2, y + th + pad_y + 4],
                    radius=10, fill=(10, 10, 12, 178),
                )
                draw.text((lx, y), line_text, font=font, fill=(255, 255, 255, 255))
            else:
                for i, tok in enumerate(page):
                    tw = widths[i]
                    clean_tok = re.sub(r"[^a-z0-9]", "", tok["word"].lower())
                    is_active = (i == active_i)
                    is_trigger = clean_tok in trigger_words
                    if is_active:
                        bg_col = (255, 230, 0, 245) if is_trigger else (*pill_rgb, 242)
                        txt_col = (12, 12, 16, 255) if (bg_col[0] * 0.299 + bg_col[1] * 0.587 + bg_col[2] * 0.114) > 165 else (255, 255, 255, 255)
                        draw.rounded_rectangle(
                            [x - pad_x, y - pad_y, x + tw + pad_x, y + row_h + pad_y + 4],
                            radius=max(10, font_sz // 4),
                            fill=bg_col,
                        )
                        draw.text((x, y), tok["word"], font=font, fill=txt_col)
                    else:
                        draw_text_with_stroke(draw, (x, y), tok["word"], font, (255, 255, 255, 255), stroke_w=stroke_w)
                    x += tw + space_w

            ev_idx += 1
            png_path = tmp_dir / f"cap_{ev_idx:04d}.png"
            img.save(png_path)
            events.append({"start": round(st, 3), "end": round(en, 3), "png": str(png_path)})
            if skin == "small_tiktok_subs":
                # Only one static card per page for small_tiktok_subs
                events[-1]["end"] = round(page[-1]["end"] + 0.18, 3)
                break
    return events


def parse_hex_rgb(hex_str: str) -> tuple:
    h = hex_str.lstrip("#")
    if len(h) == 6:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return (236, 72, 153)


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def main():
    ap = argparse.ArgumentParser(description="God Reels Maker v3.1 UGC Phone Realism & 5-Skin Native Overlays (Image + Video)")
    ap.add_argument("--video", "--input", dest="video", required=True, help="Input video (.mp4/.mov) or image (.png/.jpg/.webp)")
    ap.add_argument("--out", required=True, help="Output video (.mp4) or image (.png/.jpg/.webp)")
    ap.add_argument(
        "--skin",
        choices=["none", "ig_classic_white", "active_word_karaoke", "small_tiktok_subs", "snapchat_bar", "snapchat-bar"],
        default="none",
    )
    ap.add_argument("--hook-text", "--caption", "--text", dest="hook_text", default="", help="Static hook/caption text (ig_classic_white / snapchat-bar / small_tiktok_subs)")
    ap.add_argument("--bar-y-frac", type=float, default=0.55, help="Vertical center fraction for snapchat-bar overlay (default 0.55)")
    ap.add_argument("--transcript", default="", help="Spoken transcript for auto-timed active_word_karaoke / small_tiktok_subs")
    ap.add_argument("--captions-json", default="", help="Optional JSON file with [{word,start,end}, ...] or ElevenLabs Scribe JSON")
    ap.add_argument("--scribe-json", default="", help="Alias for ElevenLabs creative_transcribe_audio / Scribe word-timestamp JSON")
    ap.add_argument("--hook-end-sec", type=float, default=0.0, help="Hide static hook text after this timestamp (e.g. vanish right on beat drop!)")
    ap.add_argument("--twitch-hud", action="store_true", help="Overlay subtle IRL livestream LIVE badge & chat strip (Format #11)")
    ap.add_argument("--trigger-words", default="", help="Comma-separated trigger words highlighted yellow (#FFE600)")
    ap.add_argument("--choices", default="", help="Pipe-separated floating quiz labels e.g. '1 hr|45 mins|20 mins'")
    ap.add_argument("--pill-color", default="#EC4899", help="Active word pill hex color (default #EC4899)")
    ap.add_argument("--y-pct", type=float, default=0.0, help="Override vertical center (0.0 = skin default / --bar-y-frac)")
    ap.add_argument("--lead-ms", type=int, default=50, help="ITU-R BT.1359 early caption lead in ms (default 50ms)")
    ap.add_argument("--shake", choices=["none", "subtle", "handheld"], default="subtle")
    ap.add_argument("--grain", choices=["none", "iphone_luma", "light", "night"], default="iphone_luma")
    ap.add_argument("--target-res", choices=["1080p", "native"], default="1080p", help="Target output resolution for video (default 1080p via $0 Lanczos)")
    ap.add_argument("--strip-metadata", action="store_true", default=True, help="Strip AI container metadata cleanly")
    ap.add_argument("--crf", type=int, default=16, help="x264 CRF (14-16 keeps temporal grain crisp)")
    args = ap.parse_args()

    # Normalize alias snapchat-bar -> snapchat_bar
    skin_norm = "snapchat_bar" if args.skin == "snapchat-bar" else args.skin
    src = os.path.abspath(args.video)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    is_image_in = Path(src).suffix.lower() in IMAGE_EXTS
    is_image_out = Path(out).suffix.lower() in IMAGE_EXTS
    is_still = is_image_in or is_image_out

    info = probe(src)
    w, h, dur = info["width"], info["height"], info["duration"]

    # 1. Build phone realism filter chain (ALWAYS applied BEFORE text overlay!)
    base_filters = []
    if not is_still and args.target_res == "1080p":
        target_w, target_h = (1080, 1920) if w <= h else (1920, 1080)
        if (w, h) != (target_w, target_h):
            base_filters.append(f"scale={target_w}:{target_h}:flags=lanczos")
            w, h = target_w, target_h
    base_filters.append("setsar=1")
    if not is_still and args.shake != "none":
        amp = 0.008 if args.shake == "subtle" else 0.016
        scale_up = 1.0 + amp * 2.6
        sw = int(round(w * scale_up / 2.0) * 2)
        sh = int(round(h * scale_up / 2.0) * 2)
        mx = max(2, (sw - w) // 2)
        my = max(2, (sh - h) // 2)
        # Seek-safe deterministic organic handheld frequency (1.7 Hz + 2.9 Hz, zero black borders)
        base_filters.append(f"scale={sw}:{sh}:flags=lanczos")
        base_filters.append(
            f"crop={w}:{h}:"
            f"x='round({mx}*(1+0.55*sin(2*PI*1.35*t)+0.35*sin(2*PI*2.45*t+1.1)))':"
            f"y='round({my}*(1+0.55*cos(2*PI*1.15*t+0.5)+0.35*sin(2*PI*2.15*t)))'"
        )
    if not is_still:
        if args.grain == "iphone_luma":
            base_filters.append("format=yuv420p,noise=c0s=3:c0f=t+u")
        elif args.grain == "light":
            base_filters.append("format=yuv420p,noise=c0s=5:c0f=t+u")
        elif args.grain == "night":
            base_filters.append("format=yuv420p,noise=c0s=9:c0f=t+u")

    choices = [c.strip() for c in args.choices.split("|") if c.strip()]
    trigger_set = {re.sub(r"[^a-z0-9]", "", t.strip().lower()) for t in args.trigger_words.split(",") if t.strip()}
    pill_rgb = parse_hex_rgb(args.pill_color)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src]
        fc_parts = [f"[0:v]{','.join(base_filters)}[vbase]"]
        cur_v = "vbase"
        overlay_count = 0

        # Static overlay (hook text / snapchat bar / choice chips / optional Twitch HUD)
        need_static = (
            (skin_norm in ("ig_classic_white", "snapchat_bar") and args.hook_text)
            or (skin_norm == "small_tiktok_subs" and args.hook_text and not args.transcript and not args.captions_json and not args.scribe_json)
            or bool(choices)
            or bool(args.twitch_hud)
        )
        if need_static:
            st_png = str(tmp / "static_overlay.png")
            render_static_overlay_png(
                w, h, skin_norm, args.hook_text, choices, args.y_pct, st_png,
                twitch_hud=args.twitch_hud, bar_y_frac=args.bar_y_frac,
            )
            cmd += ["-i", st_png]
            enable_clause = f":enable='lte(t,{args.hook_end_sec:.3f})'" if (not is_still and args.hook_end_sec > 0) else ""
            fc_parts.append(f"[{cur_v}][1:v]overlay=0:0:format=auto{enable_clause}[vst]")
            cur_v = "vst"
            overlay_count += 1

        # Timed word karaoke / dynamic subtitles (video only)
        ts_json = args.scribe_json or args.captions_json
        if not is_still and skin_norm in ("active_word_karaoke", "small_tiktok_subs") and (ts_json or args.transcript):
            if ts_json and os.path.isfile(ts_json):
                words = load_word_timings_from_json(ts_json, lead_ms=args.lead_ms)
            else:
                windows = detect_speech_windows(src, dur) if info["has_audio"] else [(0.2, max(0.6, dur - 0.2))]
                words = build_word_timings_from_transcript(args.transcript, windows, lead_ms=args.lead_ms)

            events = render_karaoke_cards(w, h, words, skin_norm, args.y_pct, pill_rgb, trigger_set, tmp)
            if events:
                # Build transparent overlay video track via concat demuxer (scales to unlimited words cleanly!)
                concat_lines = []
                blank_png = tmp / "blank.png"
                Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(blank_png)
                cursor = 0.0
                for ev in events:
                    if ev["start"] > cursor + 0.01:
                        concat_lines.append(f"file '{blank_png.as_posix()}'")
                        concat_lines.append(f"duration {ev['start'] - cursor:.4f}")
                    concat_lines.append(f"file '{Path(ev['png']).as_posix()}'")
                    concat_lines.append(f"duration {max(0.04, ev['end'] - ev['start']):.4f}")
                    cursor = max(cursor, ev["end"])
                if dur > cursor + 0.02:
                    concat_lines.append(f"file '{blank_png.as_posix()}'")
                    concat_lines.append(f"duration {dur - cursor:.4f}")
                concat_lines.append(f"file '{blank_png.as_posix()}'")
                concat_txt = tmp / "overlay_seq.txt"
                concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

                ov_idx = 1 + overlay_count
                cmd += ["-f", "concat", "-safe", "0", "-i", str(concat_txt)]
                fc_parts.append(f"[{cur_v}][{ov_idx}:v]overlay=0:0:shortest=1:format=auto[vcap]")
                cur_v = "vcap"
                overlay_count += len(events)

        if is_still:
            cmd += ["-filter_complex", ";".join(fc_parts), "-map", f"[{cur_v}]", "-frames:v", "1"]
            if args.strip_metadata:
                cmd += ["-map_metadata", "-1"]
            cmd += [out]
        else:
            fc_parts.append(f"[{cur_v}]format=yuv420p[vout]")
            cmd += ["-filter_complex", ";".join(fc_parts), "-map", "[vout]"]
            if info["has_audio"]:
                cmd += ["-map", "0:a", "-c:a", "copy"]
            else:
                cmd += ["-an"]
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(args.crf), "-pix_fmt", "yuv420p"]
            if args.strip_metadata:
                cmd += ["-map_metadata", "-1", "-map_chapters", "-1"]
            cmd += ["-movflags", "+faststart", out]

        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0:
            raise RuntimeError(f"FFmpeg overlay/realism failed:\n{p.stderr[-1500:]}")

    oi = probe(out)
    print(json.dumps({
        "ok": True,
        "out": out,
        "mode": "image" if is_still else "video",
        "skin": args.skin,
        "bar_y_frac": args.bar_y_frac if skin_norm == "snapchat_bar" else None,
        "shake": "none" if is_still else args.shake,
        "grain": "none" if is_still else args.grain,
        "overlay_cards": overlay_count,
        "metadata_stripped": bool(args.strip_metadata),
        "width": oi["width"],
        "height": oi["height"],
        "duration_sec": round(oi["duration"], 3),
    }, indent=2))


if __name__ == "__main__":
    main()
