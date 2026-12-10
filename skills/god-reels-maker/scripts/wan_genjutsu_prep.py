#!/usr/bin/env python3
"""
wan_genjutsu_prep.py — 3-Mode Pure-3D Open-Source Genjutsu Puppet Prep for Wan 3.0
Ported from sirioberati/Genjustsu-Open-Source-Workflow (MIT) and upgraded for
Zero-Original-RGB IG Reel copies across ALL 3 formats:
  - Mode 1 (`--bg-mode matte`): Static solo/studio shots -> Inferno 3D depth person silhouette
    over pure dark matte (16,16,20). 0% original RGB pixels.
  - Mode 2 (`--bg-mode full_depth`): Walking / moving-camera POVs -> ENTIRE frame rendered as
    Inferno 3D depth map (preserves 3D camera parallax & walk-in motion). Still 0% original RGB!
  - Mode 3 (`--max-faces 1..3`, `--start S --end E`): Multi-cam / multi-person skits -> slices
    exact camera shot timestamps and draws color-coded 478-point MediaPipe Face Meshes
    (Face 0 Teal, Face 1 Yellow, Face 2 Magenta) with coral lips & mint eyes.
  - Default output is SILENT (`genjutsu_3d_silent.mp4`) so Wan 3.0 generates 100% original
    native iPhone-mic room audio (0% competitor audio fingerprint).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import urllib.request
from fractions import Fraction
from pathlib import Path

import av
import cv2
import mediapipe as mp
import numpy as np
import torch
from PIL import Image, ImageDraw

MODEL_DIR = Path.home() / ".holefm" / "models"
FACE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
)
SEG_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite"
)

FACE_COLORS = [
    (50, 170, 205),   # Face 0: Teal (Scarlett / primary speaker)
    (255, 220, 60),   # Face 1: Yellow (co-star 1)
    (230, 90, 230),   # Face 2: Magenta (co-star 2)
]


def ensure_model(url: str, filename: str) -> Path:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    dst = MODEL_DIR / filename
    if not dst.exists() or dst.stat().st_size < 1024:
        tmp = dst.with_suffix(dst.suffix + ".download")
        print(f"Downloading {filename} ...")
        urllib.request.urlretrieve(url, str(tmp))
        tmp.replace(dst)
    return dst


def normalize_frames(
    src: Path,
    out_w: int = 480,
    out_h: int = 854,
    fps: int = 24,
    hflip: bool = True,
    zoom: float = 1.05,
    start_sec: float = 0.0,
    end_sec: float | None = None,
):
    """Decode source slice [start_sec, end_sec] at fixed 24fps with optional hflip + zoom crop."""
    frames_rgb = []
    with av.open(str(src)) as inp:
        vs = inp.streams.video[0]
        total_dur = float(vs.duration * vs.time_base) if vs.duration else float(inp.duration / av.time_base)
        s0 = max(0.0, float(start_sec))
        s1 = min(total_dur, float(end_sec)) if end_sec is not None else total_dur
        if s1 <= s0:
            raise ValueError(f"Invalid slice range: start={s0:.2f}s >= end={s1:.2f}s (total={total_dur:.2f}s)")
        dur = s1 - s0

        it = iter(inp.decode(video=0))
        cur = next(it)
        nxt = next(it, None)
        count = max(1, round(dur * fps))
        for i in range(count):
            t = s0 + i / fps
            while nxt is not None and float(nxt.time or 0.0) <= t:
                cur = nxt
                nxt = next(it, None)
            arr = cur.to_ndarray(format="rgb24")
            if hflip:
                arr = cv2.flip(arr, 1)
            ih, iw = arr.shape[:2]
            if zoom > 1.0:
                nw, nh = int(iw / zoom), int(ih / zoom)
                x0 = (iw - nw) // 2
                y0 = (ih - nh) // 2
                arr = arr[y0 : y0 + nh, x0 : x0 + nw]
            arr = cv2.resize(arr, (out_w, out_h), interpolation=cv2.INTER_AREA)
            frames_rgb.append(arr)
    return frames_rgb, dur


def run_prep(
    src: Path,
    out_dir: Path,
    bg_mode: str = "matte",
    max_faces: int = 1,
    start_sec: float = 0.0,
    end_sec: float | None = None,
    out_w: int = 480,
    out_h: int = 854,
    fps: int = 24,
    hflip: bool = True,
    also_pitched: bool = False,
):
    out_dir.mkdir(parents=True, exist_ok=True)
    face_model = ensure_model(FACE_MODEL_URL, "face_landmarker.task")
    seg_model = ensure_model(SEG_MODEL_URL, "selfie_segmenter.tflite") if bg_mode == "matte" else None

    print(
        f"Decoding {src.name} [{start_sec:.2f}s -> {end_sec if end_sec is not None else 'end'}] "
        f"bg_mode={bg_mode} max_faces={max_faces} hflip={hflip} ..."
    )
    frames_rgb, dur = normalize_frames(
        src, out_w=out_w, out_h=out_h, fps=fps, hflip=hflip, start_sec=start_sec, end_sec=end_sec
    )
    print(f"Decoded {len(frames_rgb)} frames ({dur:.2f}s).")

    print("Loading PyTorch MiDaS_small depth model ...")
    midas = torch.hub.load("intel-isl/MiDaS", "MiDaS_small", trust_repo=True)
    midas.eval()
    midas_transforms = torch.hub.load("intel-isl/MiDaS", "transforms", trust_repo=True)
    transform = midas_transforms.small_transform

    face_opts = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(face_model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=max(1, min(3, int(max_faces))),
        min_face_detection_confidence=0.15,
        min_face_presence_confidence=0.15,
        min_tracking_confidence=0.15,
    )
    connections = mp.tasks.vision.FaceLandmarksConnections

    silent_mp4 = out_dir / "genjutsu_3d_silent.mp4"
    pitched_mp4 = out_dir / "genjutsu_3d_pitched.mp4"
    audit_grid = out_dir / "genjutsu_3d_audit_grid.jpg"

    matte = np.full((out_h, out_w, 3), (16, 16, 20), dtype=np.uint8)
    kernel_dilate = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    ema_depth = None
    tracked_counts = []

    seg_ctx = (
        mp.tasks.vision.ImageSegmenter.create_from_options(
            mp.tasks.vision.ImageSegmenterOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(seg_model)),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                output_category_mask=True,
                output_confidence_masks=True,
            )
        )
        if bg_mode == "matte"
        else None
    )

    print(f"Generating Pure-3D ({bg_mode}) + {max_faces}-Face Mesh frames ...")
    try:
        with mp.tasks.vision.FaceLandmarker.create_from_options(face_opts) as face_det, av.open(str(silent_mp4), "w") as out_c:
            vs = out_c.add_stream("libx264", rate=fps)
            vs.width = out_w
            vs.height = out_h
            vs.pix_fmt = "yuv420p"
            vs.options = {"crf": "18", "preset": "fast"}

            with torch.no_grad():
                for i, rgb in enumerate(frames_rgb):
                    ts_ms = round(i * 1000 / fps)
                    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

                    # 1. Monocular 3D depth -> temporal EMA -> Inferno colormap
                    inp_batch = transform(rgb)
                    pred = midas(inp_batch)
                    pred = torch.nn.functional.interpolate(
                        pred.unsqueeze(1),
                        size=(out_h, out_w),
                        mode="bicubic",
                        align_corners=False,
                    ).squeeze().cpu().numpy()
                    ema_depth = pred if ema_depth is None else (0.65 * pred + 0.35 * ema_depth)

                    p2, p98 = np.percentile(ema_depth, (2, 98))
                    norm = np.clip((ema_depth - p2) / max(1e-5, p98 - p2), 0.0, 1.0)
                    depth_u8 = (norm * 255.0).astype(np.uint8)
                    depth_rgb = cv2.cvtColor(cv2.applyColorMap(depth_u8, cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)

                    # 2. Composite (0% original RGB pixels in BOTH matte and full_depth modes!)
                    if bg_mode == "matte" and seg_ctx is not None:
                        seg_res = seg_ctx.segment_for_video(mp_img, ts_ms)
                        if seg_res.confidence_masks:
                            conf = seg_res.confidence_masks[-1].numpy_view()
                            if conf.ndim == 3:
                                conf = conf[:, :, 0]
                            mask = (conf > 0.35).astype(np.uint8) * 255
                        else:
                            mask = (seg_res.category_mask.numpy_view() > 0).astype(np.uint8) * 255
                        mask = cv2.resize(mask, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                        mask = cv2.dilate(mask, kernel_dilate, iterations=1)
                        mask_f = (cv2.GaussianBlur(mask, (9, 9), 0).astype(np.float32) / 255.0)[:, :, None]
                        comp = (mask_f * depth_rgb.astype(np.float32) + (1.0 - mask_f) * matte.astype(np.float32)).astype(np.uint8)
                    else:
                        comp = depth_rgb

                    # 3. Color-coded 478-point MediaPipe Face Mesh overlay (sorted left-to-right for stable colors)
                    face_res = face_det.detect_for_video(mp_img, ts_ms)
                    faces = sorted(face_res.face_landmarks, key=lambda fl: fl[1].x) if face_res.face_landmarks else []
                    tracked_counts.append(len(faces))
                    if faces:
                        im = Image.fromarray(comp)
                        d = ImageDraw.Draw(im)
                        for f_idx, face in enumerate(faces):
                            mesh_col = FACE_COLORS[f_idx % len(FACE_COLORS)]
                            pts = [(round(l.x * out_w), round(l.y * out_h)) for l in face]
                            for c in connections.FACE_LANDMARKS_TESSELATION:
                                d.line([pts[c.start], pts[c.end]], fill=mesh_col, width=1)
                            for name, col in [
                                ("FACE_LANDMARKS_LIPS", (255, 135, 100)),
                                ("FACE_LANDMARKS_LEFT_EYE", (130, 255, 150)),
                                ("FACE_LANDMARKS_RIGHT_EYE", (130, 255, 150)),
                            ]:
                                for c in getattr(connections, name):
                                    d.line([pts[c.start], pts[c.end]], fill=col, width=2)
                        comp = np.asarray(im)

                    vf = av.VideoFrame.from_ndarray(comp, format="rgb24")
                    vf.pts = i
                    vf.time_base = Fraction(1, fps)
                    for pkt in vs.encode(vf):
                        out_c.mux(pkt)

            for pkt in vs.encode():
                out_c.mux(pkt)
    finally:
        if seg_ctx is not None:
            seg_ctx.close()

    if also_pitched:
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(silent_mp4),
            "-ss", f"{start_sec:.3f}",
            "-i", str(src),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-af", "asetrate=44100*1.189207,aresample=44100,atempo=0.840896",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart",
            str(pitched_mp4),
        ]
        subprocess.run(cmd, check=True)

    # Dynamic contact sheet layout for 0.5s audit
    n_tiles = max(1, int(np.ceil(dur * 2)))
    cols = min(6, n_tiles)
    rows = max(1, int(np.ceil(n_tiles / cols)))
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(silent_mp4),
            "-vf", f"fps=2,scale=240:-1,tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "3",
            str(audit_grid),
        ],
        check=True,
    )

    stats = {
        "source": str(src),
        "bg_mode": bg_mode,
        "max_faces": max_faces,
        "slice": [round(start_sec, 3), round(start_sec + dur, 3)],
        "duration": round(dur, 2),
        "frames": len(tracked_counts),
        "tracked": sum(1 for c in tracked_counts if c > 0),
        "tracked_pct": round(100.0 * sum(1 for c in tracked_counts if c > 0) / max(1, len(tracked_counts)), 1),
        "silent_mp4": str(silent_mp4),
        "audit_grid": str(audit_grid),
    }
    (out_dir / "face-tracking.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("DONE:", json.dumps(stats))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--bg-mode", choices=["matte", "full_depth"], default="matte")
    ap.add_argument("--max-faces", type=int, default=1)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--no-hflip", action="store_true")
    ap.add_argument("--also-pitched", action="store_true")
    args = ap.parse_args()
    run_prep(
        args.source,
        args.out,
        bg_mode=args.bg_mode,
        max_faces=args.max_faces,
        start_sec=args.start,
        end_sec=args.end,
        hflip=not args.no_hflip,
        also_pitched=args.also_pitched,
    )
