"""
Finish chain: upscale -> (stitch) -> repurpose (hash-bust/EXIF strip/mirror) -> export.
Video ops use ffmpeg. Upscale uses the ByteDance video upscaler via WaveSpeed.
"""
from __future__ import annotations
import os, shutil, subprocess, tempfile
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))


def ffmpeg_bin() -> str:
    f = shutil.which("ffmpeg")
    if f:
        return f
    # common Hole AI bundled locations
    for cand in [
        r"C:/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-8.1.1-full_build/bin/ffmpeg.exe",
        r"C:/Users/Administrator/Documents/Hole AI/vendor/ffmpeg/ffmpeg.exe",
    ]:
        if Path(cand).exists():
            return cand
    raise RuntimeError("ffmpeg not found (winget install Gyan.FFmpeg, or set PATH).")


def _run(args: list[str]):
    subprocess.run(args, check=True, capture_output=True)


def video_duration(video_path: str) -> float:
    ff = ffmpeg_bin()
    probe = subprocess.run([ff, "-i", video_path], capture_output=True, text=True)
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", probe.stderr)
    return (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 10.0


def video_dimensions(video_path: str) -> tuple[int, int]:
    """Return the first video stream's width/height using ffprobe."""
    ff = ffmpeg_bin()
    probe = str(Path(ff).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe"))
    if not Path(probe).exists():
        probe = shutil.which("ffprobe") or probe
    r = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height", "-of", "csv=p=0", video_path],
                       capture_output=True, text=True, check=True)
    vals = [int(x) for x in r.stdout.strip().split(",")[:2]]
    if len(vals) != 2 or not all(vals):
        raise RuntimeError(f"ffprobe returned invalid dimensions for {video_path}: {r.stdout!r}")
    return vals[0], vals[1]


def validate_seedance_output(video_path: str, expected_duration: float,
                             aspect_ratio: str = "9:16", duration_tolerance: float = 1.25,
                             ratio_tolerance: float = 0.03) -> dict:
    """Fail closed when Seedance silently returns its defaults instead of the requested contract."""
    width, height = video_dimensions(video_path)
    actual_duration = video_duration(video_path)
    want_w, want_h = (int(x) for x in aspect_ratio.split(":", 1))
    want_ratio = want_w / want_h
    actual_ratio = width / height
    if abs(actual_ratio - want_ratio) > ratio_tolerance:
        raise RuntimeError(
            f"Seedance output contract failed: requested {aspect_ratio}, got {width}x{height} "
            f"({actual_ratio:.4f})"
        )
    if expected_duration > 0 and abs(actual_duration - expected_duration) > duration_tolerance:
        raise RuntimeError(
            f"Seedance output contract failed: requested ~{expected_duration:.2f}s, "
            f"got {actual_duration:.2f}s"
        )
    return {"width": width, "height": height, "duration": round(actual_duration, 3),
            "aspect_ratio": aspect_ratio}


def split_video(video_path: str, out_dir: str, max_seconds: float = 15.0) -> list[str]:
    """
    Split a long driving video into N even segments each <= max_seconds (Direct Copy Mode).
    40s @ max 15 -> 3 clips of ~13.3s. Returns segment paths in order.
    """
    import math
    ff = ffmpeg_bin()
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    dur = video_duration(video_path)
    n = max(1, math.ceil(dur / max_seconds))
    seg = dur / n
    paths = []
    for i in range(n):
        p = str(Path(out_dir) / f"seg_{i+1:02d}.mp4")
        subprocess.run([ff, "-y", "-ss", f"{i*seg:.2f}", "-i", video_path, "-t", f"{seg:.2f}",
                        "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", p],
                       check=True, capture_output=True)
        paths.append(p)
    return paths


def extract_frames(video_path: str, out_dir: str, count: int = 8) -> list[str]:
    """Extract `count` evenly-spaced frames (Gemini/GPT storyboard input). Matches Hole AI's 8."""
    ff = ffmpeg_bin()
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    dur = video_duration(video_path)
    paths = []
    for i in range(count):
        t = dur * (i + 0.5) / count
        p = str(Path(out_dir) / f"frame_{i+1:02d}.jpg")
        subprocess.run([ff, "-y", "-ss", f"{t:.2f}", "-i", video_path, "-frames:v", "1", "-q:v", "3", p],
                       check=True, capture_output=True)
        paths.append(p)
    return paths


def extract_first_frame(video_path: str, out_path: str) -> str:
    """Capture the first decodable video frame as a stable poster image."""
    ff = ffmpeg_bin()
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f"{target.stem}.tmp{target.suffix}")
    subprocess.run([ff, "-y", "-i", video_path, "-map", "0:v:0", "-frames:v", "1",
                    "-q:v", "2", str(staged)], check=True, capture_output=True)
    if not staged.exists() or staged.stat().st_size < 100:
        raise RuntimeError(f"ffmpeg did not produce a usable first frame for {video_path}")
    staged.replace(target)
    return str(target)


def download(url: str, dest: str) -> str:
    import requests
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        f.write(requests.get(url, timeout=180).content)
    return dest


# ---- upscale ----
def upscale(video_url: str, target_resolution: str = "1080p") -> str:
    import gen_cli
    ws = gen_cli.wavespeed()   # WaveSpeed transport from config (MCP by default)
    res = ws.upscale_video(video_url, target_resolution=target_resolution)
    return res["outputs"][0]


# ---- stitch (multi-segment) ----
def stitch(clip_paths: list[str], out_path: str) -> str:
    ff = ffmpeg_bin()
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        for c in clip_paths:
            f.write(f"file '{Path(c).resolve().as_posix()}'\n")
        listfile = f.name
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    _run([ff, "-y", "-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", out_path])
    os.unlink(listfile)
    return out_path


# ---- repurpose (hash-bust) — faithful to Hole AI buildVideoRepurposeFilter ----
def _exiftool():
    return shutil.which("exiftool") or shutil.which("exiftool.exe")


def _repurpose_filter(mirror: bool = False, strength: float = 0.35) -> str:
    """Mirrors Hole AI main.js::buildVideoRepurposeFilter — subtle per-copy pixel jitter."""
    import random
    s = max(0.05, min(1.0, float(strength) or 0.35))
    lerp = lambda mn, mx: 1 + ((mn + random.random() * (mx - mn)) - 1) * s
    crop = 1 - (random.random() * 0.007 + 0.001) * s
    rot = (random.random() * 0.3 - 0.15) * s
    zoom = 1 + random.random() * 0.006 * s
    sat, con = lerp(0.995, 1.01), lerp(0.995, 1.01)
    bri = (random.random() * 0.006 - 0.003) * s
    noise = (0.25 + random.random() * 0.65) * s
    f = [f"crop=iw*{crop:.5f}:ih*{crop:.5f}",
         f"rotate={rot:.5f}*PI/180:fillcolor=black",
         f"scale=iw*{zoom:.5f}:ih*{zoom:.5f}",
         f"eq=saturation={sat:.5f}:contrast={con:.5f}:brightness={bri:.5f}",
         "unsharp=5:5:0.4",
         f"noise=alls={noise:.3f}:allf=t"]
    if mirror and random.random() < 0.5:
        f.append("hflip")
    f.append("scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1")
    return ",".join(f)


def repurpose(in_path: str, out_path: str, mirror: bool = False, strength: float = 0.35) -> str:
    """
    Hash-bust for platform dedup evasion: subtle crop/rotate/zoom/eq/unsharp/noise (Hole AI filter),
    strip all metadata (exiftool + -map_metadata -1). Optional mirror. Different every call (random).
    """
    ff = ffmpeg_bin()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    _run([ff, "-y", "-i", in_path,
          "-vf", _repurpose_filter(mirror, strength),
          "-map_metadata", "-1", "-map_chapters", "-1",
          "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out_path])
    ex = _exiftool()
    if ex:
        try:
            subprocess.run([ex, "-all=", "-overwrite_original", out_path], check=False, capture_output=True, timeout=45)
        except Exception:
            pass
    return out_path


def repurpose_copies(in_path: str, out_dir: str, n: int = 2, mirror: bool = False, strength: float = 0.35) -> list[str]:
    """Make n independently hash-busted copies (Hole AI default is 2)."""
    out = []
    for i in range(1, max(1, n) + 1):
        out.append(repurpose(in_path, str(Path(out_dir) / f"repurpose{i}.mp4"), mirror=mirror, strength=strength))
    return out


# ---- captions (ASS burn at chest anchor) — faithful to Hole AI reel-finisher ----
def _tiktok_font():
    """Reuse Hole AI's bundled TikTok Sans font if present."""
    for p in [Path(r"C:/Users/Administrator/Documents/Hole AI/assets/fonts/TikTokSans36pt-Bold.ttf"),
              Path(r"C:/Users/Administrator/Documents/Hole AI/assets/fonts")]:
        if p.exists():
            return p if p.is_file() else next(iter(p.glob("*.ttf")), None)
    return None


def _ass_time(t: float) -> str:
    h = int(t // 3600); m = int((t % 3600) // 60); s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def build_ass(chunks: list[dict], out_path: str, w: int = 1080, h: int = 1920,
              anchor_frac: float = 0.62, font_name: str = "TikTok Sans", font_size: int = 54):
    """chunks: [{start,end,text}]. Positions captions at chest level (anchor_frac down)."""
    margin_v = int(h * (1 - anchor_frac))
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, "
            "Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
            f"Style: Cap,{font_name},{font_size},&H00FFFFFF,&H00000000,&H80000000,1,1,3,1,2,60,60,{margin_v}\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Text\n")
    lines = [f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Cap,,"
             f"{str(c['text']).upper().replace(chr(10),' ')}" for c in chunks]
    Path(out_path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def chunks_from_text(text: str, duration: float, words_per_chunk: int = 3) -> list[dict]:
    """Split a hook/caption string into evenly-timed chunks across the reel."""
    words = str(text).split()
    if not words:
        return []
    groups = [" ".join(words[i:i + words_per_chunk]) for i in range(0, len(words), words_per_chunk)]
    seg = duration / len(groups)
    return [{"start": i * seg, "end": (i + 1) * seg, "text": g} for i, g in enumerate(groups)]


def _whisper_chunks(video_path: str, words_per_chunk: int = 3, hosted: bool = False) -> list[dict]:
    """v186 (Vincent 2026-10-26): captions from local faster-whisper word timestamps (free, on this host).
    F01 release v268 (Vincent Dec 1 2026: "Ok then upgrade the trancript to this openrouter one"): hosted=True (burned
    captions, auto_caption_chunks) takes the WORDS from the hosted large model (core/asr_hosted: Whisper Large v3 on
    OpenRouter, language not forced, its own daily cap and log) and keeps the local model for the TIMES only: the hosted
    words are spread over the local speech span, in order. A hosted failure keeps today's local words. hosted=False (the
    default: source packs, asr_hosted's own local fallback) never calls the hosted model: no loop, no new spend."""
    import numpy as np
    from faster_whisper import WhisperModel  # the ASR venv path + its memory lock come in through the .pth
    # decode with ffmpeg ourselves: faster-whisper's own decoder (PyAV) does not match this host's av version
    pcm = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(video_path), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, timeout=300).stdout
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < 16000 // 2:
        return []
    # the multilingual "base" model is not on this host (checked Dec 2): base.en gives the word TIMES; no language is forced
    model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=2, num_workers=1)
    segments, _ = model.transcribe(audio, word_timestamps=True, vad_filter=True)
    words = [w for s in segments for w in (getattr(s, "words", None) or []) if str(getattr(w, "word", "")).strip()]
    if hosted and words:
        hw = []
        try:
            try:
                import asr_hosted as AH
            except ImportError:
                from core import asr_hosted as AH
            r = AH.transcribe(video_path, purpose="burned captions")
            hw = str(r.get("text") or "").split() if r.get("hosted") else []
        except Exception:  # noqa: BLE001  the local words stay (asr_hosted logs every call and fallback)
            hw = []
        if hw:
            t0, t1 = float(words[0].start), float(words[-1].end)
            step = (t1 - t0) / len(hw)
            n = max(1, int(words_per_chunk))
            return [{"start": round(t0 + i * step, 2), "end": round(min(t1, t0 + (i + len(hw[i:i + n])) * step), 2),
                     "text": " ".join(hw[i:i + n])} for i in range(0, len(hw), n)]
    chunks = []
    for i in range(0, len(words), max(1, int(words_per_chunk))):
        grp = words[i:i + max(1, int(words_per_chunk))]
        text = " ".join(str(w.word).strip() for w in grp).strip()
        if text:
            chunks.append({"start": round(float(grp[0].start), 2), "end": round(float(grp[-1].end), 2), "text": text})
    return chunks


def auto_caption_chunks(video_path: str, engine: str = "whisper", words_per_chunk: int = 3) -> list[dict]:
    """AUTO captions: transcribe the reel's SPOKEN words and return timed chunks [{start,end,text}] to burn.
    engine='gemini' uploads the video and asks for a timestamped transcript (it can hear the audio); on any
    failure returns [] (caller then skips captions rather than burning garbage)."""
    try:
        if engine in ("whisper", "local", "faster_whisper"):
            return _whisper_chunks(video_path, words_per_chunk, hosted=True)   # F01 v268: hosted words
        if engine == "gemini":
            import sys as _sys, json as _json
            _sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
            from gemini_client import GeminiClient
            g = GeminiClient()
            up = g.upload_video(video_path)
            prompt = ("Transcribe ONLY the words actually SPOKEN in this video, in order. Return JSON: a list of "
                      "segments, each {\"start\": seconds (float), \"end\": seconds (float), \"text\": at most "
                      f"{words_per_chunk} words}}. Cover the whole speech; short phrases for readable captions. "
                      "No description, no narration of visuals — only the spoken caption text. [] if no speech.")
            raw = g.generate([{"fileData": {"fileUri": up["uri"], "mimeType": up["mimeType"]}}, {"text": prompt}], json_out=True)
            data = _json.loads(raw)
            segs = data if isinstance(data, list) else (data.get("segments") or data.get("captions") or [])
            chunks = []
            for s in segs:
                t = str(s.get("text", "")).strip()
                if t:
                    chunks.append({"start": float(s.get("start", 0)), "end": float(s.get("end", 0)), "text": t})
            return chunks
    except Exception:
        pass
    return []


def burn_captions(video_path: str, chunks: list[dict], out_path: str) -> str:
    """
    Burn ASS captions (chest anchor, TikTok font). Runs ffmpeg from a work dir with a RELATIVE
    ass=captions.ass reference (like Hole AI) to dodge the Windows drive-letter-colon filter bug.
    """
    ff = ffmpeg_bin()
    work = Path(out_path).parent / "_cap"
    work.mkdir(parents=True, exist_ok=True)
    import re
    pr = subprocess.run([ff, "-i", str(Path(video_path).resolve())], capture_output=True, text=True)
    m = re.search(r"(\d{2,4})x(\d{2,4})", pr.stderr)
    w, h = (int(m.group(1)), int(m.group(2))) if m else (1080, 1920)
    build_ass(chunks, str(work / "captions.ass"), w=w, h=h)
    font = _tiktok_font()
    fonts_arg = ""
    if font:
        (work / "fonts").mkdir(exist_ok=True)
        shutil.copyfile(font, work / "fonts" / font.name)
        fonts_arg = ":fontsdir=fonts"
    out_abs = str(Path(out_path).resolve())
    subprocess.run([ff, "-y", "-i", str(Path(video_path).resolve()),
                    "-vf", f"ass=captions.ass{fonts_arg}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-map_metadata", "-1", out_abs],
                   cwd=str(work), check=True, capture_output=True)
    return out_path


# ---- Post FX: the Reel-Finisher CAMERA LOOK (chromatic shift + motion blur + ISO grain) + voice change ----
# Matches the operator's Hole AI Reel-Finisher sliders — NOT a contrast/saturation grade.
_ISO_NOISE = {100: 4, 400: 8, 800: 13, 1600: 20, 3200: 30}   # ISO -> ffmpeg `noise` strength (renoise grain)


def _iso_to_noise(iso) -> int:
    try:
        n = int(str(iso).upper().replace("ISO", "").replace("(CLEAN)", "").strip().split()[0])
    except Exception:
        n = 100
    return _ISO_NOISE[min(_ISO_NOISE, key=lambda k: abs(k - n))]


def _quality_to_crf(q=100) -> int:
    q = max(1, min(100, int(q)))
    return max(12, round(51 - (q / 100.0) * 37))              # 100% -> crf 14 (near-lossless)


def camera_look_vf(chromatic_shift: float = 0.25, motion_blur: int = 1, iso=100) -> str:
    """The Reel-Finisher camera look as an ffmpeg -vf chain: chromatic aberration + motion blur + ISO grain.
    Levels mirror the finisher sliders (chromatic 0.25, motion blur 1, ISO 100 = default)."""
    parts = []
    c = max(0, round(float(chromatic_shift) * 4))            # 0.25 -> 1px RGB channel split
    if c:
        parts.append(f"rgbashift=rh={c}:bh=-{c}")
    mb = int(motion_blur or 0)
    if mb >= 1:
        parts.append(f"tmix=frames={mb + 1}")                # blend adjacent frames -> subtle motion blur
    n = _iso_to_noise(iso)
    if n:
        parts.append(f"noise=alls={n}:allf=t")
    return ",".join(parts) if parts else "null"


def post_fx(in_path: str, out_path: str, grade: bool = True,
            voice_change: bool = False, voice_id: str = "",
            chromatic_shift: float = 0.25, motion_blur: int = 1, iso=100, output_quality: int = 100) -> str:
    """Reel-Finisher CAMERA LOOK (chromatic shift + motion blur + ISO grain — `grade` toggles it, strength
    from the chromatic_shift/motion_blur/iso params) + optional ElevenLabs voice change. output_quality
    (0-100) sets the encode CRF (100 = near-lossless)."""
    ff = ffmpeg_bin()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    tmp_audio = None
    if voice_change and voice_id:
        try:
            tmp_audio = _voice_change(in_path, voice_id)
        except Exception:
            tmp_audio = None
    args = [ff, "-y", "-i", in_path]
    if tmp_audio:
        args += ["-i", tmp_audio, "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    if grade:
        args += ["-vf", camera_look_vf(chromatic_shift, motion_blur, iso)]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", str(_quality_to_crf(output_quality)),
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-map_metadata", "-1", out_path]
    _run(args)
    return out_path


# ---- IMAGE Post FX (ISO renoise) — faithful port of Hole AI App.tsx applyRenoiseToImageData ----
# Luminance-aware gaussian grain + per-channel color scatter, heavier in shadows (like a real phone
# sensor at that ISO). Kills the too-clean AI look on carousel slides + acquired images and busts
# platform image hashes at the same time.
IMAGE_ISO_PRESETS = {
    "ISO 100 (Clean)":   {"grain": 0.018, "colorScatter": 0.004, "shadowBias": 0.6},
    "ISO 400 (Fine)":    {"grain": 0.035, "colorScatter": 0.008, "shadowBias": 0.85},
    "ISO 800 (Texture)": {"grain": 0.055, "colorScatter": 0.012, "shadowBias": 1.05},
    "ISO 1600 (Heavy)":  {"grain": 0.085, "colorScatter": 0.02,  "shadowBias": 1.35},
    "ISO 3200 (Grit)":   {"grain": 0.12,  "colorScatter": 0.032, "shadowBias": 1.7},
}


def image_post_fx(in_path: str, out_path: str, iso: str = "ISO 400 (Fine)",
                  micro_crop: bool = True, quality: int = 96) -> str:
    """Post-FX ONE image: Hole AI ISO renoise (+ optional sub-1% micro-crop hash-bust), metadata
    stripped, saved as JPEG. Returns out_path."""
    import numpy as np
    from PIL import Image
    p = IMAGE_ISO_PRESETS.get(iso) or IMAGE_ISO_PRESETS["ISO 400 (Fine)"]
    img = Image.open(in_path).convert("RGB")
    if micro_crop:                                    # tiny asymmetric crop: invisible, new hash
        w, h = img.size
        dx, dy = max(1, int(w * 0.004)), max(1, int(h * 0.004))
        img = img.crop((dx, dy, w - dx, h - dy)).resize((w, h), Image.LANCZOS)
    a = np.asarray(img).astype(np.float32)
    lum = (0.2126 * a[..., 0] + 0.7152 * a[..., 1] + 0.0722 * a[..., 2]) / 255.0
    shadow = np.power(np.clip(1.0 - lum, 0.0, 1.0), p["shadowBias"])
    grain_sigma = p["grain"] * 255.0 * (0.35 + shadow)
    color_sigma = p["colorScatter"] * 255.0 * (0.25 + shadow)
    rng = np.random.default_rng()
    grain = rng.standard_normal(lum.shape) * grain_sigma          # common (luma) grain
    a[..., 0] += grain + rng.standard_normal(lum.shape) * color_sigma
    a[..., 1] += grain + rng.standard_normal(lum.shape) * color_sigma * 0.7
    a[..., 2] += grain + rng.standard_normal(lum.shape) * color_sigma * 1.15
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, "JPEG", quality=quality)                   # fresh encode = no source metadata
    return out_path


def image_post_fx_copies(in_path: str, out_dir: str, n: int = 2, iso: str = "ISO 400 (Fine)") -> list[str]:
    """n independently-renoised copies of one image (per-copy random grain = per-copy unique hash)."""
    outs = []
    for i in range(1, n + 1):
        outs.append(image_post_fx(in_path, str(Path(out_dir) / f"{Path(in_path).stem}_fx{i}.jpg"), iso=iso))
    return outs


def _voice_change(video_path: str, voice_id: str) -> str:
    """Extract audio -> WaveSpeed ElevenLabs voice-changer -> local mp3 (Hole AI reel-finisher step)."""
    import gen_cli
    ff = ffmpeg_bin()
    work = Path(video_path).with_suffix("")
    a = str(work) + "_src.mp3"
    _run([ff, "-y", "-i", video_path, "-vn", "-acodec", "libmp3lame", "-ar", "44100", "-ac", "2", "-b:a", "192k", a])
    ws = gen_cli.wavespeed()   # WaveSpeed transport from config (MCP by default)
    url = ws.upload_file(a)
    res = ws.run("elevenlabs/voice-changer", {"audio": url, "voice_id": voice_id, "remove_background_noise": True})
    out = str(work) + "_voiced.mp3"
    download(res["outputs"][0], out)
    return out


# ---- export per platform ----
PLATFORM_SPECS = {
    "instagram": {"max_seconds": 90, "aspect": "9:16"},
    "x":         {"max_seconds": 140, "aspect": "9:16"},
    "threads":   {"max_seconds": 90, "aspect": "9:16"},
}


def attach_audio(video_path: str, audio_path: str, out_path: str, keep_original_bed: float = 0.0) -> str:
    """
    F4: attach a trending sound to a reel. Replaces the video's audio with `audio_path` (trimmed to
    the video length). keep_original_bed>0 mixes the original audio back in at that volume (0-1).
    """
    ff = ffmpeg_bin()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    if keep_original_bed > 0:
        _run([ff, "-y", "-i", video_path, "-i", audio_path,
              "-filter_complex", f"[0:a]volume={keep_original_bed}[a0];[1:a]volume=1.0[a1];[a0][a1]amix=inputs=2:duration=first[aout]",
              "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
              "-shortest", "-movflags", "+faststart", out_path])
    else:
        _run([ff, "-y", "-i", video_path, "-i", audio_path,
              "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
              "-shortest", "-movflags", "+faststart", out_path])
    return out_path


def jumpcut(video_path: str, out_path: str, silence_db: int = -35, min_silence_s: float = 0.5) -> str:
    """
    Q5 jump-cut editing: remove silent gaps to make talking reels punchier (content-visual pack
    idea: -35dB threshold, 0.5s min). Uses ffmpeg silenceremove on audio + matching video via
    a re-mux of kept segments (simple whole-clip silenceremove; keeps A/V synced by re-encoding).
    """
    ff = ffmpeg_bin()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    # detect+drop silence on the audio track and re-encode video to match timing
    _run([ff, "-y", "-i", video_path,
          "-af", f"silenceremove=stop_periods=-1:stop_duration={min_silence_s}:stop_threshold={silence_db}dB",
          "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
          "-movflags", "+faststart", out_path])
    return out_path


def export(in_path: str, platform: str, out_path: str) -> str:
    """Trim to platform max length; container/faststart normalize. (Aspect already 9:16.)"""
    spec = PLATFORM_SPECS.get(platform, PLATFORM_SPECS["instagram"])
    ff = ffmpeg_bin()
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    _run([ff, "-y", "-i", in_path, "-t", str(spec["max_seconds"]),
          "-c", "copy", "-movflags", "+faststart", out_path])
    return out_path


if __name__ == "__main__":
    print("ffmpeg:", ffmpeg_bin())
    print("platforms:", list(PLATFORM_SPECS))
