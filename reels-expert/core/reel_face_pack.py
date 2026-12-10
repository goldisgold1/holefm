"""$0 local CPU InsightFace (buffalo_l ONNX) + visual evidence pack builder for Reel Reviewer.

Extracts 2fps (0.5s) frames + exact opening frames (0.00s, 0.25s), runs SCRFD 10G + ArcFace R50
(intra_op_num_threads=2, inter_op_num_threads=1, Nice=15) against Scarlett's locked refs,
computes deterministic general-purpose signals (closest-to-Scarlett multi-face d_face2,
rolling 1.0s worst drift, d_source unswapped check, opening motion delta, glitch spike,
corner-patch background warp, Tesseract caption garble check, ffprobe audio/duration),
and renders high-clarity visual strips into state/inspector_packs/<pack_id>/:
  - face_strip.jpg  (512x512 tight 1:1 face crops, hair/outfit cropped out)
  - scene_strip.jpg (REEL vs SOURCE timeline + exact first frames + peak glitch)
  - torso_strip.jpg (body_front.png | SOURCE TORSO | REEL TORSO)
  - metrics.json    (deterministic summary, zero answer-key leakage)

Usage:
  .venv/bin/python -m core.reel_face_pack build --video <reel.mp4> [--source <src.mp4>] --pack-id <id>
  .venv/bin/python -m core.reel_face_pack build-key --key state/reel_answer_key_1203.json [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RI_STATE_DIR") or ROOT / "state")
PACKS_DIR = STATE / "inspector_packs"
MODEL_DIR = Path(os.environ.get("INSIGHTFACE_MODEL_DIR") or "/root/.insightface/models/buffalo_l")
REFS_DIR = Path(os.environ.get("SCARLETT_REFS_DIR") or "/var/lib/story-images/refs")

REF_IDENTITY = REFS_DIR / "identity.jpg"
REF_FACE_CLOSE = REFS_DIR / "face_close.jpg"
REF_BODY_FRONT = REFS_DIR / "body_front.png"

# Standard ArcFace 112x112 5-point canonical destination landmarks
_ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)

# Thresholds (generalizable ArcFace buffalo_l cosine distance norms)
DET_SCORE_MIN = 0.60
BBOX_AREA_MIN_RATIO = 0.004  # 0.4% of frame area
HARD_DRIFT_THR = 0.42
BORDERLINE_DRIFT_THR = 0.34
UNSWAPPED_SRC_THR = 0.22
UNSWAPPED_SCARLETT_THR = 0.36


def _set_nice() -> None:
    try:
        cur = os.nice(0)
        if cur < 15:
            os.nice(15 - cur)
    except OSError:
        pass


def _ort_session(path: Path) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = int(os.environ.get("ORT_INTRA_THREADS", "2"))
    so.inter_op_num_threads = 1
    so.log_severity_level = 3
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])


def _umeyama_2d(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Compute 2x3 similarity transform matrix mapping src (5,2) -> dst (5,2)."""
    num = src.shape[0]
    src_mean = src.mean(axis=0)
    dst_mean = dst.mean(axis=0)
    src_demean = src - src_mean
    dst_demean = dst - dst_mean
    A = (dst_demean.T @ src_demean) / num
    d = np.ones((2,), dtype=np.float64)
    if np.linalg.det(A) < 0:
        d[1] = -1.0
    U, S, Vt = np.linalg.svd(A)
    rank = np.linalg.matrix_rank(A)
    T = np.eye(3, dtype=np.float64)
    if rank == 0:
        return np.array([[1, 0, 0], [0, 1, 0]], dtype=np.float32)
    elif rank == 1:
        if np.linalg.det(U) * np.linalg.det(Vt) > 0:
            T[:2, :2] = U @ Vt
        else:
            s = d[1]
            d[1] = -1.0
            T[:2, :2] = U @ np.diag(d) @ Vt
            d[1] = s
    else:
        T[:2, :2] = U @ np.diag(d) @ Vt
    var = np.sum(src_demean ** 2) / num
    scale = float(np.sum(S * d) / max(var, 1e-8))
    T[:2, 2] = dst_mean - scale * (T[:2, :2] @ src_mean)
    T[:2, :2] *= scale
    return T[:2, :].astype(np.float32)


def _warp_face_112(img: Image.Image, kps: np.ndarray) -> Image.Image:
    """Align face to 112x112 using inverse affine transform in PIL."""
    M = _umeyama_2d(kps.astype(np.float64), _ARCFACE_DST.astype(np.float64))
    M3 = np.vstack([M, [0.0, 0.0, 1.0]])
    inv = np.linalg.inv(M3)
    coeffs = (inv[0, 0], inv[0, 1], inv[0, 2], inv[1, 0], inv[1, 1], inv[1, 2])
    return img.transform((112, 112), Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BILINEAR)


def _nms(dets: np.ndarray, thresh: float = 0.4) -> list[int]:
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = np.maximum(0.0, x2 - x1 + 1.0) * np.maximum(0.0, y2 - y1 + 1.0)
    order = scores.argsort()[::-1]
    keep = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1.0)
        h = np.maximum(0.0, yy2 - yy1 + 1.0)
        inter = w * h
        ovr = inter / np.maximum(areas[i] + areas[order[1:]] - inter, 1e-6)
        inds = np.where(ovr <= thresh)[0]
        order = order[inds + 1]
    return keep


class BuffaloFaceEngine:
    """Pure ONNXRuntime SCRFD 10G + ArcFace R50 engine (no InsightFace pip package required)."""

    def __init__(self, model_dir: Path = MODEL_DIR, det_size: tuple[int, int] = (320, 320)) -> None:
        self.det_size = det_size
        self.det_sess = _ort_session(model_dir / "det_10g.onnx")
        self.rec_sess = _ort_session(model_dir / "w600k_r50.onnx")
        self.det_in = self.det_sess.get_inputs()[0].name
        self.rec_in = self.rec_sess.get_inputs()[0].name
        self._anchors: dict[tuple[int, int, int], np.ndarray] = {}

    def _get_anchors(self, h: int, w: int, stride: int) -> np.ndarray:
        key = (h, w, stride)
        if key not in self._anchors:
            ys, xs = np.mgrid[:h, :w]
            centers = np.stack([xs, ys], axis=-1).astype(np.float32) * stride
            centers = np.repeat(centers.reshape(-1, 2), 2, axis=0)
            self._anchors[key] = centers
        return self._anchors[key]

    def detect_and_embed(self, img: Image.Image, score_thresh: float = 0.5) -> list[dict[str, Any]]:
        rgb = img.convert("RGB")
        orig_w, orig_h = rgb.size
        in_w, in_h = self.det_size
        scale = min(in_w / max(orig_w, 1), in_h / max(orig_h, 1))
        new_w = max(1, int(round(orig_w * scale)))
        new_h = max(1, int(round(orig_h * scale)))
        resized = rgb.resize((new_w, new_h), Image.Resampling.BILINEAR)
        canvas = Image.new("RGB", (in_w, in_h), (0, 0, 0))
        canvas.paste(resized, (0, 0))
        arr = np.asarray(canvas, dtype=np.float32)
        blob = ((arr - 127.5) / 128.0).transpose(2, 0, 1)[None, ...]

        outs = self.det_sess.run(None, {self.det_in: blob})
        fmc = 3
        strides = [8, 16, 32]
        scores_list, bboxes_list, kpss_list = [], [], []
        for idx, stride in enumerate(strides):
            scores = outs[idx].reshape(-1)
            bbox_preds = outs[idx + fmc].reshape(-1, 4) * stride
            kps_preds = outs[idx + fmc * 2].reshape(-1, 10) * stride
            pos = np.where(scores >= score_thresh)[0]
            if pos.size == 0:
                continue
            anchors = self._get_anchors(in_h // stride, in_w // stride, stride)[pos]
            sc = scores[pos]
            bp = bbox_preds[pos]
            kp = kps_preds[pos]
            x1 = anchors[:, 0] - bp[:, 0]
            y1 = anchors[:, 1] - bp[:, 1]
            x2 = anchors[:, 0] + bp[:, 2]
            y2 = anchors[:, 1] + bp[:, 3]
            boxes = np.stack([x1, y1, x2, y2], axis=-1) / scale
            kps = np.empty((pos.size, 5, 2), dtype=np.float32)
            for k in range(5):
                kps[:, k, 0] = (anchors[:, 0] + kp[:, 2 * k]) / scale
                kps[:, k, 1] = (anchors[:, 1] + kp[:, 2 * k + 1]) / scale
            scores_list.append(sc)
            bboxes_list.append(boxes)
            kpss_list.append(kps)

        if not scores_list:
            return []
        all_scores = np.concatenate(scores_list)
        all_boxes = np.concatenate(bboxes_list, axis=0)
        all_kps = np.concatenate(kpss_list, axis=0)
        dets = np.hstack([all_boxes, all_scores[:, None]])
        keep = _nms(dets, 0.4)

        faces: list[dict[str, Any]] = []
        frame_area = float(max(1, orig_w * orig_h))
        for i in keep:
            box = all_boxes[i]
            x1, y1, x2, y2 = [float(v) for v in box]
            area_ratio = max(0.0, (x2 - x1) * (y2 - y1)) / frame_area
            kps = all_kps[i]
            aligned = _warp_face_112(rgb, kps)
            a_arr = np.asarray(aligned, dtype=np.float32)
            rec_blob = ((a_arr - 127.5) / 127.5).transpose(2, 0, 1)[None, ...]
            emb = self.rec_sess.run(None, {self.rec_in: rec_blob})[0].reshape(-1).astype(np.float32)
            n = float(np.linalg.norm(emb))
            if n > 0:
                emb = emb / n
            faces.append(
                {
                    "bbox": [x1, y1, x2, y2],
                    "det_score": float(all_scores[i]),
                    "area_ratio": area_ratio,
                    "kps": kps,
                    "emb": emb,
                }
            )
        return faces


def _cos_dist(a: np.ndarray, b: np.ndarray) -> float:
    return float(1.0 - float(np.dot(a, b)))


def _tight_face_crop(img: Image.Image, bbox: list[float], size: int = 512, margin: float = 0.15) -> Image.Image:
    """Tight 1:1 square face crop with 15% margin (crops out hair halo & outfit)."""
    w, h = img.size
    x1, y1, x2, y2 = bbox
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    side = max(bw, bh) * (1.0 + 2.0 * margin)
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    nx1 = int(round(max(0.0, cx - side / 2.0)))
    ny1 = int(round(max(0.0, cy - side / 2.0)))
    nx2 = int(round(min(float(w), cx + side / 2.0)))
    ny2 = int(round(min(float(h), cy + side / 2.0)))
    crop = img.crop((nx1, ny1, max(nx1 + 2, nx2), max(ny1 + 2, ny2)))
    cw, ch = crop.size
    if cw != ch:
        s = max(cw, ch)
        sq = Image.new("RGB", (s, s), (20, 20, 20))
        sq.paste(crop, ((s - cw) // 2, (s - ch) // 2))
        crop = sq
    return crop.resize((size, size), Image.Resampling.LANCZOS)


def _laplacian_sharpness(img: Image.Image) -> float:
    """Fast numpy Laplacian variance on 128x128 grayscale face crop."""
    g = np.asarray(img.convert("L").resize((128, 128), Image.Resampling.BILINEAR), dtype=np.float32)
    lap = g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4.0 * g[1:-1, 1:-1]
    return float(np.var(lap))


def _ffprobe_info(video_path: Path) -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
                "-of", "json",
                str(video_path),
            ],
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        d = json.loads(out.decode("utf-8", "replace"))
    except Exception:
        return {"duration": 0.0, "has_audio": False, "audio_codec": None, "width": 0, "height": 0}
    dur = float((d.get("format") or {}).get("duration") or 0.0)
    streams = d.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "duration": round(dur, 3),
        "has_audio": a is not None,
        "audio_codec": a.get("codec_name") if a else None,
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
    }


def _audio_silence_ratio(video_path: Path, dur: float) -> float | None:
    if dur <= 0.1:
        return None
    try:
        p = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-i", str(video_path),
                "-vn", "-af", "silencedetect=noise=-45dB:d=0.5",
                "-f", "null", "-",
            ],
            stderr=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            timeout=20,
            text=True,
        )
        sil = sum(float(m) for m in re.findall(r"silence_duration:\s*([0-9.]+)", p.stderr))
        return round(min(1.0, sil / dur), 3)
    except Exception:
        return None


def _extract_frame_at(video_path: Path, sec: float, tmpdir: Path, name: str) -> Image.Image | None:
    out = tmpdir / f"{name}.jpg"
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{max(0.0, sec):.3f}",
                "-i", str(video_path),
                "-frames:v", "1", "-q:v", "2", str(out),
            ],
            check=True,
            timeout=20,
        )
        if out.exists():
            with Image.open(out) as im:
                return im.convert("RGB")
    except Exception:
        pass
    return None


def _extract_2fps_frames(video_path: Path, tmpdir: Path) -> list[tuple[float, Image.Image]]:
    """Sequential 2fps (0.5s) decode via ffmpeg (no H.264 re-seek overhead)."""
    pat = str(tmpdir / "f_%04d.jpg")
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-threads", "1", "-i", str(video_path),
            "-vf", "fps=2,scale=540:-2", "-q:v", "3", pat,
        ],
        check=True,
        timeout=60,
    )
    files = sorted(tmpdir.glob("f_*.jpg"))
    frames: list[tuple[float, Image.Image]] = []
    for idx, fp in enumerate(files):
        with Image.open(fp) as im:
            frames.append((round(idx * 0.5, 2), im.convert("RGB")))
    return frames


def _l1_diff(a: Image.Image, b: Image.Image) -> float:
    aa = np.asarray(a.resize((160, 284), Image.Resampling.BILINEAR), dtype=np.float32)
    bb = np.asarray(b.resize((160, 284), Image.Resampling.BILINEAR), dtype=np.float32)
    return float(np.mean(np.abs(aa - bb)))


def _corner_bg_warp_score(frames: list[tuple[float, Image.Image]]) -> dict[str, Any]:
    """Compare 4 corner patches (16%x16%) frame-to-frame L1 diffs to detect non-uniform background warping/sliding
    vs uniform handheld camera pan (where all 4 corners move together)."""
    if len(frames) < 4:
        return {"median_corner_diff": 0.0, "max_corner_asym": 0.0, "flag": False}
    asyms = []
    corner_means = []
    prev_arr = None
    for _, im in frames:
        arr = np.asarray(im.convert("L").resize((180, 320), Image.Resampling.BILINEAR), dtype=np.float32)
        if prev_arr is not None:
            h, w = arr.shape
            ch, cw = int(h * 0.16), int(w * 0.16)
            corners = [
                np.mean(np.abs(arr[:ch, :cw] - prev_arr[:ch, :cw])),
                np.mean(np.abs(arr[:ch, w - cw:] - prev_arr[:ch, w - cw:])),
                np.mean(np.abs(arr[h - ch:, :cw] - prev_arr[h - ch:, :cw])),
                np.mean(np.abs(arr[h - ch:, w - cw:] - prev_arr[h - ch:, w - cw:])),
            ]
            c_med = float(np.median(corners))
            c_max = float(np.max(corners))
            c_min = float(np.min(corners))
            corner_means.append(c_med)
            if c_max > 12.0:
                asyms.append((c_max - c_min) / max(c_med, 1.0))
        prev_arr = arr
    max_asym = round(max(asyms), 3) if asyms else 0.0
    med_corner = round(float(np.median(corner_means)), 3) if corner_means else 0.0
    return {
        "median_corner_diff": med_corner,
        "max_corner_asym": max_asym,
        "flag": bool(max_asym >= 2.8 and med_corner >= 4.0),
    }


def _ocr_caption_check(frames: list[tuple[float, Image.Image]], tmpdir: Path) -> dict[str, Any]:
    """Run local Tesseract on sampled frames to inspect on-screen captions for garbled/doubled text."""
    if not Path("/usr/bin/tesseract").exists() or not frames:
        return {"available": False, "samples": [], "garble_hits": 0, "garble_flag": False}
    texts = []
    garble_hits = 0
    step = max(1, len(frames) // 4)
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    for idx in range(0, len(frames), step):
        t, im = frames[idx]
        w, h = im.size
        band = im.crop((0, int(h * 0.12), w, int(h * 0.88))).convert("L")
        if band.width > 540:
            nh = max(1, int(band.height * 540 / band.width))
            band = band.resize((540, nh), Image.Resampling.BILINEAR)
        p = tmpdir / f"ocr_{idx}.png"
        band.save(p)
        try:
            out = subprocess.check_output(
                ["tesseract", str(p), "stdout", "--psm", "6", "-l", "eng"],
                stderr=subprocess.DEVNULL,
                timeout=8,
                env=env,
            ).decode("utf-8", "replace")
        except Exception:
            continue
        lines = [ln.strip() for ln in out.splitlines() if len(ln.strip()) >= 3]
        clean = " | ".join(lines[:4])[:180]
        if clean:
            texts.append({"t": t, "text": clean})
            alnum = sum(c.isalnum() or c.isspace() for c in clean)
            if len(clean) >= 12 and (alnum / len(clean)) < 0.72:
                garble_hits += 1
    return {
        "available": True,
        "samples": texts[:6],
        "garble_hits": garble_hits,
        "garble_flag": garble_hits >= 2,
    }


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _stamp_tile(
    tile: Image.Image,
    header: str,
    banner: str | None = None,
    banner_bg: tuple[int, int, int] = (30, 30, 30),
) -> Image.Image:
    out = tile.copy()
    draw = ImageDraw.Draw(out)
    w, h = out.size
    font = _load_font(max(14, w // 26))
    font_sm = _load_font(max(11, w // 36))
    draw.rectangle([0, 0, w, 34], fill=(15, 15, 15))
    draw.text((8, 7), header[:58], fill=(255, 255, 255), font=font)
    if banner:
        draw.rectangle([0, h - 32, w, h], fill=banner_bg)
        draw.text((8, h - 25), banner[:62], fill=(255, 255, 255), font=font_sm)
    return out


def _status_banner(d: float) -> tuple[str, tuple[int, int, int]]:
    if d >= HARD_DRIFT_THR:
        return ("HARD_FACE_DRIFT", (180, 25, 25))
    if d >= BORDERLINE_DRIFT_THR:
        return ("BORDERLINE_DRIFT", (185, 110, 15))
    return ("CLOSE_DISTANCE_INSPECT_EYES_NOSE_LIPS_FOR_WARP_OR_SWAP", (30, 95, 145))


def _fit_tile(img: Image.Image, w: int, h: int) -> Image.Image:
    im = img.convert("RGB")
    iw, ih = im.size
    scale = min(w / max(iw, 1), h / max(ih, 1))
    nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
    rs = im.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (w, h), (18, 18, 18))
    canvas.paste(rs, ((w - nw) // 2, (h - nh) // 2))
    return canvas


def _torso_crop(img: Image.Image, bbox: list[float] | None, w: int = 420, h: int = 640) -> Image.Image:
    """Crop full torso (from head down to waist/hips) for BODY & CLOTHES comparison."""
    iw, ih = img.size
    if bbox:
        x1, y1, x2, y2 = bbox
        cx = (x1 + x2) / 2.0
        fh = max(20.0, y2 - y1)
        tx1 = max(0, int(cx - fh * 2.2))
        tx2 = min(iw, int(cx + fh * 2.2))
        ty1 = max(0, int(y1 - fh * 0.3))
        ty2 = min(ih, int(y2 + fh * 4.8))
        crop = img.crop((tx1, ty1, max(tx1 + 10, tx2), max(ty1 + 10, ty2)))
        return _fit_tile(crop, w, h)
    return _fit_tile(img, w, h)


class PackBuilder:
    def __init__(self) -> None:
        _set_nice()
        self.engine = BuffaloFaceEngine()
        self.ref_id_img = Image.open(REF_IDENTITY).convert("RGB")
        self.ref_fc_img = Image.open(REF_FACE_CLOSE).convert("RGB")
        self.ref_body_img = Image.open(REF_BODY_FRONT).convert("RGB")
        self.ref_id_face = self._largest_face(self.ref_id_img)
        self.ref_fc_face = self._largest_face(self.ref_fc_img)
        if not self.ref_id_face or not self.ref_fc_face:
            raise RuntimeError("Failed to detect face in Scarlett reference images")
        self.id_emb = self.ref_id_face["emb"]
        self.fc_emb = self.ref_fc_face["emb"]
        self.ref_id_crop = _tight_face_crop(self.ref_id_img, self.ref_id_face["bbox"], 512)
        self.ref_fc_crop = _tight_face_crop(self.ref_fc_img, self.ref_fc_face["bbox"], 512)

    def _largest_face(self, img: Image.Image) -> dict[str, Any] | None:
        faces = self.engine.detect_and_embed(img, score_thresh=0.4)
        if not faces:
            return None
        return max(faces, key=lambda f: f["area_ratio"] * f["det_score"])

    def _pick_scarlett_face(self, faces: list[dict[str, Any]]) -> tuple[dict[str, Any], float] | None:
        """Multi-face fix: among faces with det_score>=0.60 and bbox_area>=0.4%, pick minimum d_face2."""
        valid = [f for f in faces if f["det_score"] >= DET_SCORE_MIN and f["area_ratio"] >= BBOX_AREA_MIN_RATIO]
        if not valid:
            return None
        best_f, best_d = None, 99.0
        for f in valid:
            d = min(_cos_dist(f["emb"], self.id_emb), _cos_dist(f["emb"], self.fc_emb))
            if d < best_d:
                best_d, best_f = d, f
        return (best_f, best_d) if best_f is not None else None

    def build_pack(
        self,
        video_path: Path,
        pack_id: str,
        source_path: Path | None = None,
        out_dir: Path | None = None,
    ) -> dict[str, Any]:
        t0 = time.time()
        dest = (out_dir or PACKS_DIR) / pack_id
        dest.mkdir(parents=True, exist_ok=True)
        vinfo = _ffprobe_info(video_path)
        sinfo = _ffprobe_info(source_path) if (source_path and source_path.exists()) else None
        dur = vinfo["duration"]
        sdur = sinfo["duration"] if sinfo else 0.0

        with tempfile.TemporaryDirectory(prefix="rfpack_") as td:
            tmpdir = Path(td)
            frames = _extract_2fps_frames(video_path, tmpdir)
            if not frames:
                raise RuntimeError(f"No frames decoded from {video_path}")

            f000 = _extract_frame_at(video_path, 0.00, tmpdir, "r000") or frames[0][1]
            f025 = _extract_frame_at(video_path, 0.25, tmpdir, "r025") or frames[0][1]
            f050 = frames[1][1] if len(frames) > 1 else f025
            f100 = frames[2][1] if len(frames) > 2 else f050

            src_frames: dict[str, Image.Image] = {}
            src_face_emb: np.ndarray | None = None
            src_face_crop: Image.Image | None = None
            src_torso_img: Image.Image | None = None
            src_f000_has_face = False
            if source_path and source_path.exists() and sdur > 0:
                src_times = {
                    "0.00": 0.0,
                    "0.25": min(0.25, max(0.0, sdur - 0.1)),
                    "0.50": min(0.50, max(0.0, sdur - 0.1)),
                    "1.00": min(1.00, max(0.0, sdur - 0.1)),
                    "50%": sdur * 0.50,
                    "85%": sdur * 0.85,
                    "end": max(0.0, sdur - 0.3),
                }
                best_src_score = -1.0
                for label, st in src_times.items():
                    im = _extract_frame_at(source_path, st, tmpdir, f"src_{label.replace('%', 'p').replace('.', '_')}")
                    if im is not None:
                        src_frames[label] = im
                        sf = self._largest_face(im)
                        if label == "0.00" and sf and sf["det_score"] >= DET_SCORE_MIN:
                            src_f000_has_face = True
                        if sf and sf["det_score"] >= 0.60:
                            sc = sf["det_score"] * sf["area_ratio"]
                            if sc > best_src_score:
                                best_src_score = sc
                                src_face_emb = sf["emb"]
                                src_face_crop = _tight_face_crop(im, sf["bbox"], 512)
                                src_torso_img = _torso_crop(im, sf["bbox"])

            samples: list[dict[str, Any]] = []
            frame_diffs: list[tuple[float, float, int]] = []
            for idx, (sec, im) in enumerate(frames):
                if idx > 0:
                    d_l1 = _l1_diff(frames[idx - 1][1], im)
                    frame_diffs.append((sec, d_l1, idx))
                faces = self.engine.detect_and_embed(im, score_thresh=0.5)
                picked = self._pick_scarlett_face(faces)
                if picked is None:
                    samples.append({"t": sec, "idx": idx, "face": False})
                    continue
                f, d_face2 = picked
                d_src = _cos_dist(f["emb"], src_face_emb) if src_face_emb is not None else None
                crop = _tight_face_crop(im, f["bbox"], 512)
                sharp = _laplacian_sharpness(crop)
                samples.append(
                    {
                        "t": sec,
                        "idx": idx,
                        "face": True,
                        "d_face2": round(d_face2, 4),
                        "d_source": round(d_src, 4) if d_src is not None else None,
                        "det_score": round(f["det_score"], 3),
                        "area_ratio": round(f["area_ratio"], 4),
                        "sharpness": round(sharp, 1),
                        "bbox": [round(x, 1) for x in f["bbox"]],
                        "_crop": crop,
                    }
                )

            face_rows = [s for s in samples if s["face"]]
            d_vals = [s["d_face2"] for s in face_rows]
            median_d = round(statistics.median(d_vals), 4) if d_vals else None
            p90_d = round(float(np.percentile(d_vals, 90)), 4) if d_vals else None
            clear_rows = [s for s in face_rows if s["det_score"] >= 0.72 and s["area_ratio"] >= 0.012]
            clear_n = len(clear_rows)
            clear_median_d = round(statistics.median([s["d_face2"] for s in clear_rows]), 4) if clear_rows else None

            worst_1s_d = None
            worst_1s_sec = None
            worst_1s_sample = None
            for i in range(len(samples) - 1):
                a, b = samples[i], samples[i + 1]
                if a["face"] and b["face"]:
                    pair_sustained = min(a["d_face2"], b["d_face2"])
                    if worst_1s_d is None or pair_sustained > worst_1s_d:
                        worst_1s_d = round(pair_sustained, 4)
                        worst_1s_sample = a if a["d_face2"] >= b["d_face2"] else b
                        worst_1s_sec = worst_1s_sample["t"]
            if worst_1s_sample is None and face_rows:
                worst_1s_sample = max(face_rows, key=lambda s: s["d_face2"])
                worst_1s_d = worst_1s_sample["d_face2"]
                worst_1s_sec = worst_1s_sample["t"]

            d_src_vals = [s["d_source"] for s in face_rows if s["d_source"] is not None]
            median_d_src = round(statistics.median(d_src_vals), 4) if d_src_vals else None
            unswapped_source = bool(
                median_d_src is not None
                and median_d is not None
                and median_d_src < UNSWAPPED_SRC_THR
                and median_d > UNSWAPPED_SCARLETT_THR
            )

            r000_faces = self.engine.detect_and_embed(f000, score_thresh=0.5)
            r000_picked = self._pick_scarlett_face(r000_faces)
            open_0_25 = round(_l1_diff(f000, f025), 2)
            open_0_50 = round(_l1_diff(f000, f050), 2)
            open_vs_src = round(_l1_diff(f000, src_frames["0.00"]), 2) if "0.00" in src_frames else None
            first_frame_info = {
                "reel_000_has_face": r000_picked is not None,
                "reel_000_d_face2": round(r000_picked[1], 4) if r000_picked else None,
                "source_000_has_face": src_f000_has_face,
                "motion_0_to_025": open_0_25,
                "motion_0_to_050": open_0_50,
                "diff_vs_source_000": open_vs_src,
                "static_opening_flag": bool(open_0_50 < 2.2),
                "missing_face_at_000_flag": bool(src_f000_has_face and r000_picked is None),
            }

            if frame_diffs:
                med_diff = statistics.median([x[1] for x in frame_diffs])
                peak_sec, peak_val, peak_idx = max(frame_diffs, key=lambda x: x[1])
                peak_ratio = round(peak_val / max(med_diff, 1.0), 2)
                glitch_info = {
                    "median_l1": round(med_diff, 2),
                    "peak_sec": peak_sec,
                    "peak_l1": round(peak_val, 2),
                    "peak_ratio": peak_ratio,
                    "flag": bool(peak_val >= 32.0 and peak_ratio >= 3.2),
                }
            else:
                peak_sec, peak_idx = 0.0, 0
                glitch_info = {"median_l1": 0.0, "peak_sec": 0.0, "peak_l1": 0.0, "peak_ratio": 0.0, "flag": False}

            bg_info = _corner_bg_warp_score(frames)
            cap_info = _ocr_caption_check(frames, tmpdir)
            sil_ratio = _audio_silence_ratio(video_path, dur) if vinfo["has_audio"] else 1.0
            audio_info = {
                "has_audio": vinfo["has_audio"],
                "audio_codec": vinfo["audio_codec"],
                "reel_dur_s": dur,
                "source_dur_s": sdur if sinfo else None,
                "dur_ratio": round(dur / sdur, 3) if (sinfo and sdur > 0.1) else None,
                "silence_ratio": sil_ratio,
                "no_audio_flag": not vinfo["has_audio"],
                "silent_audio_flag": bool(sil_ratio is not None and sil_ratio >= 0.85),
            }

            flags: list[str] = []
            if unswapped_source:
                flags.append("UNSWAPPED_SOURCE")
            if clear_median_d is not None and clear_median_d >= 0.342 and clear_n >= 6:
                flags.append("HARD_FACE_DRIFT_MEDIAN")
            elif clear_n < 5:
                flags.append("LOW_CLEAR_FACE_COUNT_VISUAL_CHECK")
            if first_frame_info["static_opening_flag"]:
                flags.append("STATIC_OPENING")
            if first_frame_info["missing_face_at_000_flag"]:
                flags.append("FIRST_FRAME_MISSING_FACE")
            if audio_info["no_audio_flag"] or audio_info["silent_audio_flag"]:
                flags.append("AUDIO_MISSING_OR_SILENT")

            self._render_face_strip(dest / "face_strip.jpg", face_rows, worst_1s_sample, src_face_crop)
            self._render_scene_strip(dest / "scene_strip.jpg", frames, f000, f025, f050, f100, peak_idx, peak_sec, src_frames)
            mid_face_row = face_rows[len(face_rows) // 2] if face_rows else None
            reel_mid_im = frames[mid_face_row["idx"]][1] if mid_face_row else frames[len(frames) // 2][1]
            reel_torso_img = _torso_crop(reel_mid_im, mid_face_row["bbox"] if mid_face_row else None)
            self._render_torso_strip(dest / "torso_strip.jpg", src_torso_img, reel_torso_img)

            clean_samples = [{k: v for k, v in s.items() if k != "_crop"} for s in samples]
            metrics = {
                "pack_id": pack_id,
                "build_sec": round(time.time() - t0, 2),
                "total_frames_2fps": len(frames),
                "face_detected_frames": len(face_rows),
                "clear_frontal_frames": clear_n,
                "clear_median_d_face2": clear_median_d,
                "median_d_face2": median_d,
                "p90_d_face2": p90_d,
                "worst_1s_d_face2": worst_1s_d,
                "worst_1s_sec": worst_1s_sec,
                "median_d_source": median_d_src,
                "unswapped_source": unswapped_source,
                "first_frame": first_frame_info,
                "glitch": glitch_info,
                "background": bg_info,
                "captions": cap_info,
                "audio": audio_info,
                "flags": flags,
                "samples": clean_samples,
            }
            (dest / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
            return metrics

    def _render_face_strip(
        self,
        out_path: Path,
        face_rows: list[dict[str, Any]],
        worst_sample: dict[str, Any] | None,
        src_face_crop: Image.Image | None,
    ) -> None:
        tile = 512
        cols = 4
        canvas = Image.new("RGB", (tile * cols, tile * 3), (12, 12, 12))
        canvas.paste(_stamp_tile(self.ref_id_crop, "REF: SCARLETT identity.jpg", "SCARLETT GROUND TRUTH", (25, 115, 55)), (0, 0))
        canvas.paste(_stamp_tile(self.ref_fc_crop, "REF: SCARLETT face_close.jpg", "SCARLETT GROUND TRUTH", (25, 115, 55)), (tile, 0))
        if src_face_crop is not None:
            canvas.paste(
                _stamp_tile(src_face_crop, "SOURCE WOMAN - MUST NOT MATCH", "REJECT IF REEL FACE MATCHES THIS", (160, 30, 30)),
                (tile * 2, 0),
            )

        slots: list[tuple[str, dict[str, Any] | None]] = []
        if face_rows:
            n = len(face_rows)

            def _at(frac: float) -> dict[str, Any]:
                return face_rows[min(n - 1, max(0, int(round((n - 1) * frac))))]

            lowest_sharp = min(face_rows, key=lambda r: r["sharpness"])
            slots = [
                ("FIRST CLEAR", face_rows[0]),
                ("15%", _at(0.15)),
                ("35%", _at(0.35)),
                ("50%", _at(0.50)),
                ("75%", _at(0.75)),
                ("LAST CLEAR", face_rows[-1]),
                ("WORST DRIFT", worst_sample or max(face_rows, key=lambda r: r["d_face2"])),
                ("LOWEST SHARPNESS", lowest_sharp),
            ]
        else:
            slots = [("NO FACE DETECTED", None)] * 8

        for idx, (label, row) in enumerate(slots[:8]):
            r = 1 + (idx // cols)
            c = idx % cols
            if row is None:
                blank = Image.new("RGB", (tile, tile), (25, 25, 25))
                stamped = _stamp_tile(blank, label, "NO FACE DETECTED", (140, 60, 20))
            else:
                d = row["d_face2"]
                btxt, bcol = _status_banner(d)
                hdr = f"{label} @ {row['t']}s | d={d:.3f}"
                if row.get("d_source") is not None:
                    hdr += f" | d_src={row['d_source']:.2f}"
                stamped = _stamp_tile(row["_crop"], hdr, btxt, bcol)
            canvas.paste(stamped, (c * tile, r * tile))

        canvas.save(out_path, "JPEG", quality=88)

    def _render_scene_strip(
        self,
        out_path: Path,
        frames: list[tuple[float, Image.Image]],
        f000: Image.Image,
        f025: Image.Image,
        f050: Image.Image,
        f100: Image.Image,
        peak_idx: int,
        peak_sec: float,
        src_frames: dict[str, Image.Image],
    ) -> None:
        tw, th = 270, 480
        n = len(frames)
        reel_items = [
            ("REEL 0.00s (1ST)", f000),
            ("REEL 0.25s", f025),
            ("REEL 0.50s", f050),
            ("REEL 1.00s", f100),
            ("REEL 50%", frames[n // 2][1]),
            ("REEL 85%", frames[min(n - 1, int(n * 0.85))][1]),
            ("REEL END", frames[-1][1]),
            (f"PEAK DIFF @{peak_sec}s", frames[min(n - 1, peak_idx)][1]),
        ]
        src_keys = ["0.00", "0.25", "0.50", "1.00", "50%", "85%", "end", "end"]
        cols = len(reel_items)
        canvas = Image.new("RGB", (tw * cols, th * 2), (14, 14, 14))
        for i, (lbl, im) in enumerate(reel_items):
            canvas.paste(_stamp_tile(_fit_tile(im, tw, th), lbl), (i * tw, 0))
            sk = src_keys[i]
            if i == cols - 1:
                prev_im = frames[max(0, peak_idx - 1)][1]
                t2 = _stamp_tile(_fit_tile(prev_im, tw, th), f"PREV ({frames[max(0, peak_idx - 1)][0]}s)")
            elif sk in src_frames:
                t2 = _stamp_tile(_fit_tile(src_frames[sk], tw, th), f"SOURCE {sk}")
            else:
                t2 = _stamp_tile(Image.new("RGB", (tw, th), (22, 22, 22)), f"SOURCE {sk} (N/A)")
            canvas.paste(t2, (i * tw, th))
        canvas.save(out_path, "JPEG", quality=85)

    def _render_torso_strip(self, out_path: Path, src_torso: Image.Image | None, reel_torso: Image.Image) -> None:
        tw, th = 420, 640
        canvas = Image.new("RGB", (tw * 3, th), (14, 14, 14))
        canvas.paste(_stamp_tile(_fit_tile(self.ref_body_img, tw, th), "REF: body_front.png", "SCARLETT BODY REF", (25, 115, 55)), (0, 0))
        if src_torso is not None:
            canvas.paste(_stamp_tile(src_torso, "SOURCE TORSO", "SOURCE OUTFIT / POSE", (50, 70, 110)), (tw, 0))
        else:
            canvas.paste(_stamp_tile(Image.new("RGB", (tw, th), (24, 24, 24)), "SOURCE TORSO (N/A)"), (tw, 0))
        canvas.paste(_stamp_tile(reel_torso, "REEL TORSO", "CHECK BODY & CLOTHES", (110, 65, 25)), (tw * 2, 0))
        canvas.save(out_path, "JPEG", quality=86)


def _cmd_build(args: argparse.Namespace) -> int:
    b = PackBuilder()
    m = b.build_pack(
        Path(args.video),
        args.pack_id,
        Path(args.source) if args.source else None,
        Path(args.out_dir) if args.out_dir else None,
    )
    summary = {
        k: m[k]
        for k in ("pack_id", "build_sec", "median_d_face2", "worst_1s_d_face2", "worst_1s_sec", "median_d_source", "unswapped_source", "flags")
    }
    print(json.dumps(summary, indent=2))
    return 0


def _cmd_build_key(args: argparse.Namespace) -> int:
    d = json.loads(Path(args.key).read_text(encoding="utf-8"))
    rows = d.get("rows", d) if isinstance(d, dict) else d
    if args.only:
        want = set(args.only.split(","))
        rows = [r for r in rows if r["file"] in want or Path(r["file"]).stem in want]
    if args.shard:
        idx_s, tot_s = (int(x) for x in args.shard.split("/"))
        rows = [r for i, r in enumerate(rows) if (i % tot_s) == (idx_s - 1)]
    if args.limit:
        rows = rows[: args.limit]
    b = PackBuilder()
    for i, r in enumerate(rows, 1):
        stem = Path(r["file"]).stem
        if not args.force and (PACKS_DIR / stem / "metrics.json").exists():
            print(f"[{i}/{len(rows)}] {stem}: CACHED", flush=True)
            continue
        src = Path(r["src"])
        source = Path(r["source"]) if r.get("source") else None
        m = b.build_pack(src, stem, source)
        print(
            f"[{i}/{len(rows)}] {stem}: med={m['median_d_face2']} w1s={m['worst_1s_d_face2']}@{m['worst_1s_sec']}s "
            f"dsrc={m['median_d_source']} flags={m['flags']} ({m['build_sec']}s)",
            flush=True,
        )
    return 0




# ---------------------------------------------------------------------------- Switch C: live waiting rv-* pack builder
LIVE_QUEUE_CACHE = STATE / "inspector_live_queue.json"
PACK_TMP_ROOT = STATE / ".inspector_packs_tmp"
PACK_LOCK = STATE / ".reel_face_pack.lock"
REQUIRED_PACK_FILES = ("face_strip.jpg", "scene_strip.jpg", "torso_strip.jpg", "metrics.json")


def _decode_media_url(url: str | None) -> Path | None:
    """Decode signed /media/h/<b64>.<sig> URL into its local filesystem Path."""
    if not url or "/media/h/" not in str(url):
        return None
    import base64
    tok = str(url).split("/media/h/", 1)[1].split(".", 1)[0]
    tok += "=" * (-len(tok) % 4)
    try:
        raw = json.loads(base64.urlsafe_b64decode(tok).decode("utf-8")).get("p")
        return Path(raw) if raw else None
    except Exception:  # noqa: BLE001
        return None


def pack_is_fresh(pack_id: str, output: str = "", packs_dir: Path | None = None) -> bool:
    """True iff all 4 evidence pack files exist and (when manifest.json is present) output matches."""
    dest = (packs_dir or PACKS_DIR) / pack_id
    if not all((dest / fn).exists() for fn in REQUIRED_PACK_FILES):
        return False
    mf = dest / "manifest.json"
    if output and mf.exists():
        try:
            meta = json.loads(mf.read_text(encoding="utf-8"))
            if meta.get("output") and meta.get("output") != output:
                return False
        except (OSError, ValueError):
            return False
    return True


def live_waiting_reels(include_verdicted: bool = False) -> list[dict[str, Any]]:
    """Return deduplicated live waiting Reels from review_queue with local video & source paths."""
    from collections import Counter
    if str(ROOT / "core") not in sys.path:
        sys.path.insert(0, str(ROOT / "core"))
    import review_queue as RQ
    import reel_inspector as RI

    done = set() if include_verdicted else set(RI.stored_answers("inspector", kind="reel").keys())
    rq = RQ.build()
    raw_waiting = [
        r
        for rows in (rq.get("tabs") or {}).values()
        for r in (rows or [])
        if isinstance(r, dict) and (r.get("review") or {}).get("state") in ("new", "redo_ready")
    ]
    counts = Counter(str(r.get("rv_id") or "").strip() for r in raw_waiting)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in raw_waiting:
        rv_id = str(r.get("rv_id") or "").strip()
        if not rv_id or rv_id in seen or rv_id in done:
            continue
        # Skip ambiguous bare collisions (e.g. multiple legacy rows all named "RV1")
        if counts[rv_id] > 1:
            continue
        vid = _decode_media_url(r.get("video"))
        if not (vid and vid.exists()):
            loc = RQ._local(r.get("output") or "")
            vid = Path(loc) if loc else None
        if not (vid and vid.exists()):
            continue
        src = _decode_media_url(r.get("source_video"))
        if src and not src.exists():
            src = None
        seen.add(rv_id)
        out.append({
            "rv_id": rv_id,
            "ec_id": str(r.get("ec_id") or ""),
            "account": str(r.get("account") or ""),
            "tab": str(r.get("tab") or ""),
            "stage": str(r.get("stage") or ""),
            "title": str(r.get("title") or "")[:180],
            "output": str(r.get("output") or ""),
            "video_path": str(vid),
            "source_path": str(src) if src else None,
        })
    # Prioritize newest EC-DRAFT production/stage_a items first, deterministic tie-break
    out.sort(key=lambda x: (0 if x["rv_id"].startswith("EC-DRAFT-") else 1, x["rv_id"]))
    return out


def _write_live_queue_cache(rows: list[dict[str, Any]]) -> None:
    from datetime import datetime, timezone
    payload = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(rows),
        "items": [
            {"rv_id": r["rv_id"], "ec_id": r["ec_id"], "account": r["account"], "tab": r["tab"], "output": r["output"]}
            for r in rows
        ],
    }
    tmp = LIVE_QUEUE_CACHE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(LIVE_QUEUE_CACHE)


def build_live_packs(
    limit: int | None = None,
    force: bool = False,
    shard: str | None = None,
    stage_sync: bool = False,
) -> dict[str, Any]:
    """Build InsightFace + visual evidence packs for all live waiting Reels into state/inspector_packs/<rv_id>/."""
    import fcntl
    import shutil
    from datetime import datetime, timezone

    lock_name = f".reel_face_pack.{shard.replace('/', '_')}.lock" if shard else ".reel_face_pack.lock"
    lock_path = STATE / lock_name
    lock_f = open(lock_path, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_f.close()
        return {"skipped_locked": True, "built": 0, "cached": 0, "errors": 0}

    try:
        all_rows = live_waiting_reels(include_verdicted=False)
        _write_live_queue_cache(all_rows)
        rows = list(all_rows)
        if shard:
            idx_s, tot_s = (int(x) for x in shard.split("/"))
            rows = [r for i, r in enumerate(rows) if (i % tot_s) == (idx_s - 1)]

        to_build: list[dict[str, Any]] = []
        cached = 0
        for r in rows:
            rv_id = r["rv_id"]
            if not force and pack_is_fresh(rv_id, r["output"]):
                # Backfill manifest.json if missing on an already-fresh pack
                mf = PACKS_DIR / rv_id / "manifest.json"
                if not mf.exists():
                    mf.write_text(json.dumps({
                        "rv_id": rv_id,
                        "ec_id": r["ec_id"],
                        "account": r["account"],
                        "tab": r["tab"],
                        "stage": r["stage"],
                        "title": r["title"],
                        "output": r["output"],
                        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                cached += 1
            else:
                to_build.append(r)

        if limit is not None and limit > 0:
            to_build = to_build[:limit]

        built = 0
        errors: list[str] = []
        if to_build:
            PACKS_DIR.mkdir(parents=True, exist_ok=True)
            PACK_TMP_ROOT.mkdir(parents=True, exist_ok=True)
            builder = PackBuilder()
            for i, r in enumerate(to_build, 1):
                rv_id = r["rv_id"]
                tmp_parent = PACK_TMP_ROOT / f"run-{os.getpid()}-{rv_id}"
                if tmp_parent.exists():
                    shutil.rmtree(tmp_parent, ignore_errors=True)
                tmp_parent.mkdir(parents=True, exist_ok=True)
                try:
                    m = builder.build_pack(
                        Path(r["video_path"]),
                        pack_id=rv_id,
                        source_path=Path(r["source_path"]) if r.get("source_path") else None,
                        out_dir=tmp_parent,
                    )
                    built_dir = tmp_parent / rv_id if (tmp_parent / rv_id / "metrics.json").exists() else tmp_parent
                    (built_dir / "manifest.json").write_text(json.dumps({
                        "rv_id": rv_id,
                        "ec_id": r["ec_id"],
                        "account": r["account"],
                        "tab": r["tab"],
                        "stage": r["stage"],
                        "title": r["title"],
                        "output": r["output"],
                        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                    dest = PACKS_DIR / rv_id
                    if dest.exists():
                        old = PACK_TMP_ROOT / f"{rv_id}.old.{os.getpid()}"
                        if old.exists():
                            shutil.rmtree(old, ignore_errors=True)
                        dest.rename(old)
                        built_dir.rename(dest)
                        shutil.rmtree(old, ignore_errors=True)
                    else:
                        built_dir.rename(dest)
                    shutil.rmtree(tmp_parent, ignore_errors=True)
                    built += 1
                    print(
                        f"[{i}/{len(to_build)}] {rv_id}: med={m['median_d_face2']} w1s={m['worst_1s_d_face2']}@{m['worst_1s_sec']}s "
                        f"dsrc={m['median_d_source']} flags={m['flags']} ({m['build_sec']}s)",
                        flush=True,
                    )
                except Exception as exc:  # noqa: BLE001
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    errors.append(f"{rv_id}: {type(exc).__name__}: {exc}")
                    print(f"[{i}/{len(to_build)}] {rv_id}: ERROR {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

        if stage_sync and built > 0:
            stage_sh = Path("/usr/local/sbin/holefm-sync-stage.sh")
            if stage_sh.exists():
                subprocess.run([str(stage_sh)], stdin=subprocess.DEVNULL, check=False, timeout=120)

        return {
            "total_waiting": len(all_rows),
            "shard_count": len(rows),
            "cached": cached,
            "built": built,
            "remaining": max(0, len(rows) - cached - built),
            "errors": errors,
        }
    finally:
        try:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        lock_f.close()


def _cmd_build_live(args: argparse.Namespace) -> int:
    res = build_live_packs(
        limit=args.limit,
        force=args.force,
        shard=args.shard,
        stage_sync=args.stage_sync,
    )
    print(json.dumps(res, indent=2))
    return 0 if not res.get("errors") else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="reel_face_pack")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--video", required=True)
    b.add_argument("--source")
    b.add_argument("--pack-id", required=True)
    b.add_argument("--out-dir")
    bk = sub.add_parser("build-key")
    bk.add_argument("--key", default="state/reel_answer_key_1203.json")
    bk.add_argument("--only", help="Comma-separated stems/filenames to build")
    bk.add_argument("--shard", help="i/n shard (1-based)")
    bk.add_argument("--force", action="store_true")
    bk.add_argument("--limit", type=int)
    bl = sub.add_parser("build-live")
    bl.add_argument("--limit", type=int)
    bl.add_argument("--shard", help="i/n shard (1-based)")
    bl.add_argument("--force", action="store_true")
    bl.add_argument("--stage-sync", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        return _cmd_build(a)
    if a.cmd == "build-live":
        return _cmd_build_live(a)
    return _cmd_build_key(a)


if __name__ == "__main__":
    sys.exit(main())
