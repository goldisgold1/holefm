#!/usr/bin/env python3
"""v188: headless port of Vincent's HoleA.I desktop Repurposer + Meta Sanitizer (task_v188, 2026-10-26).

Source of truth: C:/Users/Administrator/Documents/Hole AI (hole-ai-desktop 1.4.30) src/App.tsx
  ffmpegRepurposeVideoFile / ffmpegCleanVideoFile / buildMetaSanitizerVideoFilter / buildMetaSanitizerAudioFilter /
  metaSanitizerStableSeed / META_SANITIZER_STRENGTH_PROFILES (lines ~81-120, 2860-3000), canvasBlobFromImageFile
  (~4140-4220), stripAllMetadataWithExiftool, and src/metaSanitizerEncoder.mjs (run as-is with node).
The app runs them only from its GUI (Electron file picker); here they are one CLI step each. Defaults are the app's
Repurposer defaults: strength 0.35 -> "standard", quality 1 -> CRF 12, mirror off, frame rate "source".

  repurpose  SRC --account ID --out-dir DIR [--strength standard|aggressive|maximum] [--mirror]
             -> DIR/<stem>.<account>.<seed>.mp4|png|jpg : the app's Repurposer (video: sanitizer transform + bitexact
                H.264/AAC re-encode with SEI removed; image: crop/grade by strength + seeded +-amplitude pixel grain).
                Same (file, account, strength) -> same output (idempotent); another account -> another noise seed.
  meta-clean IN [--out OUT] -> the app's metadata pass on a file: exiftool -all= -jumbf:all= (+ the BMFF encoder /
                vendor normaliser for MP4/MOV), verified with exiftool + ffprobe. Writes IN.clean.ext.
  make       SRC --account ID --out-dir DIR   -> repurpose + meta-clean; keeps only the clean copy.
  inspect    FILE                              -> what metadata exiftool / ffprobe / the encoder scan still see.
Every run appends a JSON line to --log (default ./repurpose.log.jsonl). Not ported: the 30/60 FPS interpolation
modes, the social scale/pad presets and the optional phone Make/Model/GPS injection (not part of the Repurposer
defaults).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

VERSION = "v188.3-holeai-1.4.30"
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")
IMAGE = (".jpg", ".jpeg", ".png", ".webp")
HERE = Path(__file__).resolve().parent
ENCODER_JS = HERE / "holeai_meta_encoder.mjs"            # copy of Hole AI src/metaSanitizerEncoder.mjs
ENCODER_CLI = HERE / "holeai_meta_encoder_cli.mjs"
# App.tsx META_SANITIZER_STRENGTH_PROFILES
PROFILES = {
    "standard": {"videoNoise": 0.75, "imageNoise": 1, "audioPitchFactor": 0.998, "audioTempoFactor": 1.002, "encoderPreset": "veryfast"},
    "aggressive": {"videoNoise": 12, "imageNoise": 3, "audioPitchFactor": 0.995, "audioTempoFactor": 1.002, "encoderPreset": "veryfast"},
    "maximum": {"videoNoise": 18, "imageNoise": 8, "audioPitchFactor": 0.992, "audioTempoFactor": 1.003, "encoderPreset": "veryfast"},
}
REPURPOSE_CRF = 12        # ffmpegRepurposeVideoFile: clamp(round(26 - quality*14), 12, 17) with the default quality 1
TIMEOUT = 30 * 60
# ffprobe tags that carry nothing about the source after a clean pass (the app sets the two handler names itself)
HARMLESS = {"major_brand", "minor_version", "compatible_brands", "language"}
HARMLESS_VAL = {"handler_name": {"VideoHandler", "SoundHandler"}, "vendor_id": {"[0][0][0][0]"},
                "encoder": {"H.264"}, "handlerdescription": {"VideoHandler", "SoundHandler"}}   # the app's neutral values
# NOTE (found 2026-10-26): ffmpeg's noise filter takes an integer strength, so the app's "standard" alls=0.75 is 0:
# standard copies of one file are byte-identical whatever the seed. Distinct copies per account need "aggressive"
# (seeded grain 12 + 2 % crop) or "maximum"; core/repost_pipeline.py uses "aggressive".


def strength_of(value) -> str:
    """repurposeStrengthToSanitizerStrength + normalizeMetaSanitizerStrength."""
    if isinstance(value, str) and not re.fullmatch(r"[\d.]+", value):
        v = "aggressive" if value == "thorough" else value
        return v if v in PROFILES else "standard"
    s = max(0.05, min(1.0, float(value or 0.35)))
    return "maximum" if s >= 0.8 else "aggressive" if s >= 0.45 else "standard"


def stable_seed(text: str) -> int:
    """metaSanitizerStableSeed: FNV-1a 32-bit over UTF-16 code units, & 0x7fffffff, never 0."""
    seed = 2166136261
    b = text.encode("utf-16-le")
    for i in range(0, len(b), 2):
        seed = ((seed ^ int.from_bytes(b[i:i + 2], "little")) * 16777619) & 0xFFFFFFFF
    return (seed & 0x7FFFFFFF) or 1


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s))[:60].strip("_") or "x"


def _log(log: Path | None, row: dict) -> None:
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tool": VERSION, **row}) + "\n")


def _run(argv: list[str], timeout: int = TIMEOUT) -> subprocess.CompletedProcess:
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise RuntimeError(f"{Path(argv[0]).name} failed ({p.returncode}): {p.stderr[-800:]}")
    return p


def probe(path: Path) -> dict:
    return json.loads(_run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 60).stdout or "{}")


def _exiftool() -> str:
    x = shutil.which("exiftool")
    if not x:
        raise RuntimeError("ExifTool is required for verified metadata/JUMBF stripping (apt install libimage-exiftool-perl)")
    return x


# ---------------- the app's video transform ----------------

def video_filter(strength: str, noise_seed: int, mirror: bool = False) -> str:
    """buildMetaSanitizerVideoFilter(qualityPreset='original', strength, seed, {frameRateMode: 'source'})."""
    f = []
    if strength == "maximum":
        f.append("eq=brightness=-0.006:contrast=1.002:saturation=1.005")
    f.append(f"noise=alls={PROFILES[strength]['videoNoise']:g}:allf=t+u:all_seed={noise_seed}")
    if strength in ("aggressive", "maximum"):
        f += ["scale=ceil(iw/0.98/2)*2:ceil(ih/0.98/2)*2:flags=lanczos", "crop=trunc(iw*0.98/2)*2:trunc(ih*0.98/2)*2"]
    if mirror:
        f.append("hflip")
    f += ["pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=black", "setsar=0", "format=yuv420p"]
    return ",".join(f)


def audio_filter(strength: str) -> str:
    p = PROFILES[strength]
    pitch, tempo = p["audioPitchFactor"], p["audioTempoFactor"]
    if abs(pitch - 1) < 1e-6 and abs(tempo - 1) < 1e-6:
        return ""
    return f"aresample=44100,asetrate={44100 * pitch:.3f},aresample=44100,atempo={tempo / pitch:.8f}"


def _video(src: Path, out: Path, strength: str, seed: int, mirror: bool, crf: int) -> None:
    argv = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", str(src), "-map", "0:V:0", "-map", "0:a:0?",
            "-vf", video_filter(strength, seed, mirror)]
    af = audio_filter(strength)
    if af:
        argv += ["-af", af]
    argv += ["-c:v", "libx264", "-preset", PROFILES[strength]["encoderPreset"], "-crf", str(crf), "-profile:v", "high",
             "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
             "-color_range", "tv", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
             "-bsf:v", "filter_units=remove_types=6", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
             "-map_metadata", "-1", "-map_chapters", "-1", "-metadata", "encoder=",
             "-brand", "isom", "-movie_timescale", "1000", "-metadata:s:v:0", "handler_name=VideoHandler",
             "-metadata:s:a:0", "handler_name=SoundHandler", "-movflags", "+faststart", "-shortest", "-f", "mp4", str(out)]
    _run(argv)
    if not out.exists() or out.stat().st_size < 1000:
        raise RuntimeError("ffmpeg produced an empty video")


# ---------------- the app's image transform (canvas port) ----------------

def _image(src: Path, out: Path, strength: str, seed: int, mirror: bool) -> None:
    from PIL import Image, ImageEnhance
    import numpy as np
    im = Image.open(src)
    im.load()
    fmt = "JPEG" if out.suffix.lower() in (".jpg", ".jpeg") else "PNG"
    im = im.convert("RGBA" if fmt == "PNG" and im.mode in ("RGBA", "LA", "P") else "RGB")
    w, h = im.size
    crop = 0.02 if strength == "maximum" else 0.008 if strength == "aggressive" else 0
    sx, sy = round(w * crop / 2), round(h * crop / 2)
    if crop:
        im = im.crop((sx, sy, w - sx, h - sy)).resize((w, h), Image.LANCZOS)
    if strength in ("aggressive", "maximum"):     # ctx.filter brightness / contrast / saturate
        b, c, s = (1.0015, 1.006, 1.008) if strength == "aggressive" else (1.004, 1.02, 1.035)
        rgb = im.convert("RGB")
        rgb = ImageEnhance.Color(ImageEnhance.Contrast(ImageEnhance.Brightness(rgb).enhance(b)).enhance(c)).enhance(s)
        im = rgb if im.mode == "RGB" else Image.merge("RGBA", (*rgb.split(), im.split()[3]))
    # seeded +-amplitude grain, the same delta on R, G and B of each pixel (the app's LCG, vectorised)
    a = np.asarray(im).astype(np.int16)
    amp = PROFILES[strength]["imageNoise"]
    n = a.shape[0] * a.shape[1]
    # the app's LCG (seed = seed*1664525 + 1013904223 mod 2^32 per pixel), in blocks: x_{j+k} = A^k*x_j + C_k
    x = np.empty(n, dtype=np.uint64)
    A, C, M = np.uint64(1664525), np.uint64(1013904223), np.uint64(0xFFFFFFFF)
    block = 4096
    powA = np.empty(block, dtype=np.uint64)
    addC = np.empty(block, dtype=np.uint64)
    pa, ac = np.uint64(1), np.uint64(0)
    for k in range(block):
        pa = (pa * A) & M
        ac = (ac * A + C) & M
        powA[k], addC[k] = pa, ac
    cur = np.uint64(seed)
    for start in range(0, n, block):
        m = min(block, n - start)
        x[start:start + m] = (powA[:m] * cur + addC[:m]) & M
        cur = x[start + m - 1]
    delta = np.round(((x >> np.uint64(24)).astype(np.float64) / 255 * 2 - 1) * amp).astype(np.int16).reshape(a.shape[0], a.shape[1])
    for ch in range(3):
        a[..., ch] = np.clip(a[..., ch] + delta, 0, 255)
    im = Image.fromarray(a.astype(np.uint8), im.mode)
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im.save(out, fmt, **({"quality": 100, "subsampling": 0} if fmt == "JPEG" else {}))


def repurpose(src: Path, account: str, out_dir: Path, *, strength="standard", mirror=False, crf=REPURPOSE_CRF,
              log: Path | None = None) -> dict:
    src = Path(src)
    ext = src.suffix.lower()
    if ext not in VIDEO + IMAGE:
        raise ValueError(f"unsupported file type {ext}")
    strength = strength_of(strength)
    src_sha = _sha(src)
    kind = "video" if ext in VIDEO else "image"
    variant = f"{account}:{src_sha[:16]}"
    # the app seeds from name:size:lastModified:strength:variantSeed; lastModified is 0 here so copies are reproducible
    seed = stable_seed(f"{src.name}:{src.stat().st_size}:0:{strength}:{variant}")
    out_ext = ".mp4" if kind == "video" else (".jpg" if ext in (".jpg", ".jpeg") else ".png")
    out = Path(out_dir) / f"{_slug(src.stem)[:40]}.{_slug(account)}.{seed:08x}{out_ext}"
    row = {"step": "repurpose", "src": str(src), "src_sha256": src_sha, "account": account, "strength": strength,
           "seed": seed, "mirror": mirror, "out": str(out)}
    if out.exists() and out.stat().st_size > 0:
        _log(log, {**row, "result": "exists"})
        return {**row, "result": "exists", "ok": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part" + out_ext)
    if kind == "video":
        _video(src, tmp, strength, seed, mirror and (seed & 1) == 0, crf)
    else:
        img_seed = stable_seed(f"{src.name}:{src.stat().st_size}:0:{_img_size(src)}:{strength}:{variant}")
        _image(src, tmp, strength, img_seed, mirror and (img_seed & 1) == 0)
    tmp.replace(out)
    res = {**row, "result": "made", "bytes": out.stat().st_size, "out_sha256": _sha(out), "ok": True}
    _log(log, res)
    return res


def _img_size(src: Path) -> str:
    try:
        from PIL import Image
    except ImportError:                  # v194: Pillow is not installed on the VPS; ffprobe gives the same WxH
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=s=x:p=0", str(src)], capture_output=True, text=True, timeout=60)
        return r.stdout.strip().splitlines()[0]
    with Image.open(src) as im:
        return f"{im.size[0]}x{im.size[1]}"


# ---------------- the app's metadata pass ----------------

def _encoder_normalise(path: Path) -> dict:
    """normalizeMetaSanitizerEncoderBmff(buffer, {capturePlatform:'neutral', containerProfile:'neutral',
    compressorNameMode:'h264'}) from the app's own .mjs, run with node."""
    if not (ENCODER_JS.exists() and ENCODER_CLI.exists() and shutil.which("node")):
        raise RuntimeError("the HoleA.I encoder normaliser (node + holeai_meta_encoder*.mjs) is missing")
    return json.loads(_run(["node", str(ENCODER_CLI), "normalize", str(path)], 120).stdout or "{}")


def leftover(path: Path) -> dict:
    """Anything still identifying after the clean pass: ffprobe tags, exiftool groups, encoder tool strings."""
    left = {}
    info = probe(path)
    groups = [("format", (info.get("format") or {}).get("tags") or {})]
    groups += [(f"stream{s.get('index')}", s.get("tags") or {}) for s in info.get("streams", [])]
    for where, tags in groups:
        bad = {k: v for k, v in tags.items() if k.lower() not in HARMLESS and str(v) not in HARMLESS_VAL.get(k.lower(), ())}
        if bad:
            left[where] = bad
    x = shutil.which("exiftool")
    if x:
        j = json.loads(subprocess.run([x, "-j", "-G1", "-a", "-s", str(path)], capture_output=True, text=True, timeout=60).stdout or "[{}]")[0]
        ident = {k: v for k, v in j.items() if str(v) not in HARMLESS_VAL.get(k.split(":")[-1].lower(), ()) and re.search(r"(Make|Model|GPS|Location|Software|Author|Artist|Creator|Comment|Title|"
                                                          r"Encoder|XMP|C2PA|JUMBF|Serial|Lens|Description|Keywords)", k, re.I)
                 and not re.search(r"^(ExifTool|System|File)", k.split(":")[0])}
        if ident:
            left["exiftool"] = ident
    if path.suffix.lower() in VIDEO and ENCODER_CLI.exists() and shutil.which("node"):
        scan = json.loads(_run(["node", str(ENCODER_CLI), "scan", str(path)], 120).stdout or "{}")
        if scan.get("identifiers"):
            left["encoder_strings"] = scan["identifiers"]
    return left


def meta_clean(src: Path, out: Path | None = None, log: Path | None = None) -> dict:
    src = Path(src)
    ext = src.suffix.lower()
    out = Path(out) if out else src.with_name(src.stem + ".clean" + ext)
    row = {"step": "meta_clean", "src": str(src), "out": str(out)}
    if out.exists() and out.stat().st_size > 0:
        left = leftover(out)
        _log(log, {**row, "result": "exists", "leftover": left})
        return {**row, "result": "exists", "leftover": left, "ok": not left}
    tmp = out.with_name(out.stem + ".part" + ext)
    if ext in (".mp4", ".m4v", ".mov"):   # v189: a bitexact stream-copy remux writes zero header dates (exiftool can't delete them)
        _run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a?",
              "-c", "copy", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
              "-flags:v", "+bitexact", "-flags:a", "+bitexact", "-movflags", "+faststart",
              "-f", "mov" if ext == ".mov" else "mp4", str(tmp)], 600)
    else:
        shutil.copyfile(src, tmp)
    _run([_exiftool(), "-all=", "-jumbf:all=", "-overwrite_original", str(tmp)], 90)     # stripAllMetadataWithExiftool
    enc = _encoder_normalise(tmp) if ext in VIDEO else {"changed": False}
    tmp.replace(out)
    left = leftover(out)
    res = {**row, "result": "made", "bytes": out.stat().st_size, "out_sha256": _sha(out), "encoder": enc, "leftover": left, "ok": not left}
    _log(log, res)
    return res


def make(src: Path, account: str, out_dir: Path, *, strength="standard", mirror=False, log: Path | None = None,
         keep_intermediate: bool = False) -> dict:
    """repurpose + meta_clean; keeps only the clean copy. Idempotent on the clean copy."""
    r = repurpose(src, account, out_dir, strength=strength, mirror=mirror, log=log) if not _clean_exists(src, account, out_dir, strength) else None
    if r is None:
        clean = _clean_path(src, account, out_dir, strength)
        c = meta_clean(clean.with_name(clean.name.replace(".clean", "")), clean, log)
        return {"repurpose": {"result": "exists"}, "meta_clean": c, "file": str(clean), "ok": c["ok"]}
    rp = Path(r["out"])
    c = meta_clean(rp, rp.with_name(rp.stem + ".clean" + rp.suffix), log)
    if c["ok"] and not keep_intermediate:
        rp.unlink(missing_ok=True)
    return {"repurpose": r, "meta_clean": c, "file": c["out"], "ok": c["ok"]}


def _clean_path(src: Path, account: str, out_dir: Path, strength) -> Path:
    src = Path(src)
    strength = strength_of(strength)
    seed = stable_seed(f"{src.name}:{src.stat().st_size}:0:{strength}:{account}:{_sha(src)[:16]}")
    ext = src.suffix.lower()
    out_ext = ".mp4" if ext in VIDEO else (".jpg" if ext in (".jpg", ".jpeg") else ".png")
    return Path(out_dir) / f"{_slug(src.stem)[:40]}.{_slug(account)}.{seed:08x}.clean{out_ext}"


def _clean_exists(src, account, out_dir, strength) -> bool:
    p = _clean_path(src, account, out_dir, strength)
    return p.exists() and p.stat().st_size > 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", default="repurpose.log.jsonl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("repurpose", "make"):
        s = sub.add_parser(name)
        s.add_argument("src")
        s.add_argument("--account", required=True)
        s.add_argument("--out-dir", required=True)
        s.add_argument("--strength", default="standard")
        s.add_argument("--mirror", action="store_true")
    s = sub.add_parser("meta-clean")
    s.add_argument("src")
    s.add_argument("--out")
    s = sub.add_parser("inspect")
    s.add_argument("src")
    a = ap.parse_args(argv)
    log = Path(a.log) if a.log else None
    try:
        if a.cmd == "repurpose":
            out = repurpose(Path(a.src), a.account, Path(a.out_dir), strength=a.strength, mirror=a.mirror, log=log)
        elif a.cmd == "make":
            out = make(Path(a.src), a.account, Path(a.out_dir), strength=a.strength, mirror=a.mirror, log=log)
        elif a.cmd == "meta-clean":
            out = meta_clean(Path(a.src), Path(a.out) if a.out else None, log)
        else:
            left = leftover(Path(a.src))
            out = {"file": a.src, "leftover": left, "ok": not left}
    except Exception as exc:
        _log(log, {"step": a.cmd, "src": getattr(a, "src", None), "result": "error", "error": str(exc)[:500]})
        print(json.dumps({"ok": False, "error": str(exc)[:500]}))
        return 1
    print(json.dumps(out, indent=1))
    return 0 if out.get("ok", True) else 3


if __name__ == "__main__":
    sys.exit(main())
