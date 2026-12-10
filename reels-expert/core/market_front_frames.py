"""Whole-market front-facing frame indexer & query engine ($0 local CPU).

Scans /home/admin/reels-expert/competitors/<handle>/frames/*.jpg using InsightFace
buffalo_l ONNX models (det_10g.onnx + 1k3d68.onnx via onnxruntime, Nice=15,
OMP_NUM_THREADS=2) to pick the #1 cleanest front-facing frame per Reel while
rejecting side profiles, back-of-head shots, and extreme forehead-only zooms.

Public API (for dashboard / cockpit-backend):
  - query_market_frames(model_id="M1", mode="outfit", scope="all", q="", limit=60, offset=0) -> dict
  - vertical_top_frames(vertical_key, limit=3) -> list[dict]
  - get_frame_entry(frame_rel) -> dict | None
  - creator_similarity_map(model_id="M1") -> dict[str, float]

CLI:
  .venv/bin/python -m core.market_front_frames --limit 50
  .venv/bin/python -m core.market_front_frames --workers 3
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(os.environ.get("REELS_EXPERT_ROOT") or Path(__file__).resolve().parent.parent)
STATE = Path(os.environ.get("MFF_STATE_DIR") or ROOT / "state")
COMPETITORS_DIR = Path(os.environ.get("MFF_COMPETITORS_DIR") or ROOT / "competitors")
MODEL_DIR = Path(os.environ.get("INSIGHTFACE_MODEL_DIR") or "/root/.insightface/models/buffalo_l")
INDEX_PATH = Path(os.environ.get("MFF_INDEX_PATH") or STATE / "front_facing_market_frames.json")
DEDUP_CACHE_PATH = Path(os.environ.get("MFF_DEDUP_CACHE_PATH") or STATE / "outfit_dedup_cache.json")

# Outfit visual deduplication thresholds
DEDUP_FULL_DHASH_MAX = 10
DEDUP_TORSO_DHASH_MAX = 12
DEDUP_COMBINED_SIM_MIN = 0.87
DEDUP_CROSS_CREATOR_DHASH_MAX = 6

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))

# Hard front-facing quality criteria
DET_SCORE_MIN = 0.65
YAW_MAX_DEG = 22.0
PITCH_MAX_DEG = 25.0
ROLL_MAX_DEG = 35.0
SYM_MIN = 0.28
SYM_MAX = 0.72
FACE_BOTTOM_FRAC_MAX = 0.65
FACE_AREA_FRAC_MIN = 0.012
SIMILAR_THRESHOLD = 0.55

# Symmetrized canonical frontal 3D facial landmarks from buffalo_l 1k3d68.onnx
# Indices correspond to iBUG 68-pt rigid cranial anchor subset:
# [17, 21, 22, 26, 27, 30, 31, 33, 35, 36, 39, 42, 45, 48, 54]
_RIGID_68_IDX = [17, 21, 22, 26, 27, 30, 31, 33, 35, 36, 39, 42, 45, 48, 54]
_CANONICAL_RIGID_3D = np.array(
    [
        [-0.8403, -0.8397, -0.0266],
        [-0.2797, -0.8591, -0.3005],
        [0.2797, -0.8591, -0.3005],
        [0.8403, -0.8397, -0.0266],
        [0.0000, -0.4651, -0.3052],
        [0.0000, -0.0509, -0.4101],
        [-0.2170, 0.1685, -0.2129],
        [0.0000, 0.1894, -0.2989],
        [0.2170, 0.1685, -0.2129],
        [-0.6970, -0.5643, -0.0615],
        [-0.3030, -0.5269, -0.1753],
        [0.3030, -0.5269, -0.1753],
        [0.6970, -0.5643, -0.0615],
        [-0.3241, 0.5404, -0.1778],
        [0.3241, 0.5404, -0.1778],
    ],
    dtype=np.float64,
)

_CACHE_LOCK = threading.Lock()
_INDEX_CACHE: dict[str, Any] = {"mtime": -1.0, "path": "", "data": None, "by_rel": {}}
_DEDUP_CACHE: dict[str, Any] = {"mtime": -1.0, "path": "", "data": None}
_SIM_CACHE: dict[str, Any] = {"at": 0.0, "by_model": {}}
_VERT_CACHE: dict[str, Any] = {"at": 0.0, "dir": "", "map": None}
_CACHE_TTL = 120.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _set_low_priority() -> None:
    try:
        cur = os.nice(0)
        if cur < 15:
            os.nice(15 - cur)
    except OSError:
        pass


def _nms(dets: np.ndarray, thresh: float = 0.4) -> list[int]:
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = np.maximum(0.0, x2 - x1 + 1.0) * np.maximum(0.0, y2 - y1 + 1.0)
    order = scores.argsort()[::-1]
    keep: list[int] = []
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


def solve_head_pose_3d(lmk68: np.ndarray) -> tuple[float, float, float]:
    """Compute (pitch, yaw, roll) in degrees via 3D Kabsch rotation of rigid 68-pt landmarks."""
    dst = np.asarray(lmk68[_RIGID_68_IDX], dtype=np.float64)
    src = _CANONICAL_RIGID_3D
    src_c = src - src.mean(axis=0)
    dst_c = dst - dst.mean(axis=0)
    H = src_c.T @ dst_c
    U, _S, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1.0
        R = Vt.T @ U.T
    sy = float(math.sqrt(R[0, 0] * R[0, 0] + R[1, 0] * R[1, 0]))
    if sy > 1e-6:
        pitch = math.degrees(math.atan2(R[2, 1], R[2, 2]))
        yaw = math.degrees(math.atan2(-R[2, 0], sy))
        roll = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    else:
        pitch = math.degrees(math.atan2(-R[1, 2], R[1, 1]))
        yaw = math.degrees(math.atan2(-R[2, 0], sy))
        roll = 0.0
    return (round(float(pitch), 2), round(float(yaw), 2), round(float(roll), 2))


def compute_hair_crop_box(bbox: list[float], img_w: int, img_h: int) -> list[int]:
    """Compute generous hairstyle bounding box [x1, y1, x2, y2] clamped to image bounds."""
    x1, y1, x2, y2 = [float(v) for v in bbox]
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    hx1 = max(0, int(round(x1 - 0.70 * bw)))
    hy1 = max(0, int(round(y1 - 0.85 * bh)))
    hx2 = min(img_w, int(round(x2 + 0.70 * bw)))
    hy2 = min(img_h, int(round(y2 + 0.85 * bh)))
    if hx2 <= hx1 + 4:
        hx1, hx2 = 0, img_w
    if hy2 <= hy1 + 4:
        hy1, hy2 = 0, img_h
    return [hx1, hy1, hx2, hy2]


def evaluate_face_front_quality(
    *,
    det_score: float,
    bbox: list[float],
    kps: np.ndarray | list[list[float]],
    pose: tuple[float, float, float],
    img_w: int,
    img_h: int,
    large_face_count: int = 1,
) -> dict[str, Any]:
    """Pure deterministic front-facing quality gate and composite scorer.

    Returns dict with keys: passed, reason, front_score, symmetry,
    face_bottom_frac, face_area_frac, yaw, pitch, roll, det_score,
    face_bbox, hair_crop_box.
    """
    pitch, yaw, roll = float(pose[0]), float(pose[1]), float(pose[2])
    x1, y1, x2, y2 = [float(v) for v in bbox]
    bw = max(0.0, x2 - x1)
    bh = max(0.0, y2 - y1)
    img_w_f = float(max(1, img_w))
    img_h_f = float(max(1, img_h))
    face_bottom_frac = round(y2 / img_h_f, 4)
    face_area_frac = round((bw * bh) / (img_w_f * img_h_f), 5)

    kp_arr = np.asarray(kps, dtype=np.float64)
    left_eye_x = float(kp_arr[0, 0])
    right_eye_x = float(kp_arr[1, 0])
    nose_x = float(kp_arr[2, 0])
    eye_span = right_eye_x - left_eye_x
    symmetry = round((nose_x - left_eye_x) / max(1.0, eye_span), 4) if eye_span > 1.0 else -1.0

    hair_box = compute_hair_crop_box([x1, y1, x2, y2], img_w, img_h)
    base = {
        "passed": False,
        "reason": "",
        "front_score": 0.0,
        "det_score": round(float(det_score), 4),
        "yaw": round(yaw, 2),
        "pitch": round(pitch, 2),
        "roll": round(roll, 2),
        "symmetry": symmetry,
        "face_bottom_frac": face_bottom_frac,
        "face_area_frac": face_area_frac,
        "face_bbox": [int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))],
        "hair_crop_box": hair_box,
    }

    if det_score < DET_SCORE_MIN:
        base["reason"] = "det_score"
        return base
    if face_area_frac < FACE_AREA_FRAC_MIN or bw < 20.0 or bh < 20.0:
        base["reason"] = "face_too_small"
        return base
    if face_bottom_frac >= FACE_BOTTOM_FRAC_MAX:
        base["reason"] = "face_bottom_frac"
        return base
    if eye_span <= 4.0 or not (SYM_MIN <= symmetry <= SYM_MAX):
        base["reason"] = "symmetry_fail"
        return base
    if abs(yaw) > YAW_MAX_DEG:
        base["reason"] = "yaw_exceeded"
        return base
    if abs(pitch) > PITCH_MAX_DEG:
        base["reason"] = "pitch_exceeded"
        return base
    if abs(roll) > ROLL_MAX_DEG:
        base["reason"] = "roll_exceeded"
        return base

    # Composite front_score in [0, 1]
    yaw_s = 1.0 - min(abs(yaw), YAW_MAX_DEG) / YAW_MAX_DEG
    pitch_s = 1.0 - min(abs(pitch), PITCH_MAX_DEG) / PITCH_MAX_DEG
    sym_s = 1.0 - min(abs(symmetry - 0.50), 0.22) / 0.22
    det_s = min(1.0, max(0.0, (det_score - DET_SCORE_MIN) / 0.30))

    # Torso space: ideal face_bottom_frac in [0.30, 0.52]
    if 0.30 <= face_bottom_frac <= 0.52:
        torso_s = 1.0
    elif face_bottom_frac < 0.30:
        torso_s = max(0.25, 1.0 - (0.30 - face_bottom_frac) / 0.25)
    else:
        torso_s = max(0.0, 1.0 - (face_bottom_frac - 0.52) / (FACE_BOTTOM_FRAC_MAX - 0.52))

    # Face size: ideal 0.025..0.14
    if 0.025 <= face_area_frac <= 0.14:
        size_s = 1.0
    elif face_area_frac < 0.025:
        size_s = max(0.2, (face_area_frac - FACE_AREA_FRAC_MIN) / (0.025 - FACE_AREA_FRAC_MIN))
    else:
        size_s = max(0.3, 1.0 - (face_area_frac - 0.14) / 0.20)

    comp = (
        0.35 * yaw_s
        + 0.15 * pitch_s
        + 0.15 * sym_s
        + 0.15 * det_s
        + 0.15 * torso_s
        + 0.05 * size_s
    )
    if large_face_count > 1:
        comp *= 0.90

    base["passed"] = True
    base["reason"] = "ok"
    base["front_score"] = round(float(comp), 4)
    return base


class FrontFaceDetector:
    """Fast CPU-only InsightFace buffalo_l (det_10g + 1k3d68) front-face analyzer."""

    def __init__(self, model_dir: Path = MODEL_DIR, det_size: tuple[int, int] = (320, 320), threads: int = 2) -> None:
        import onnxruntime as ort

        self.det_size = det_size
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, int(threads))
        so.inter_op_num_threads = 1
        so.log_severity_level = 3
        self.det_sess = ort.InferenceSession(str(model_dir / "det_10g.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.lmk_sess = ort.InferenceSession(str(model_dir / "1k3d68.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.det_in = self.det_sess.get_inputs()[0].name
        self.lmk_in = self.lmk_sess.get_inputs()[0].name
        self._anchors: dict[tuple[int, int, int], np.ndarray] = {}

    def _get_anchors(self, h: int, w: int, stride: int) -> np.ndarray:
        key = (h, w, stride)
        if key not in self._anchors:
            ys, xs = np.mgrid[:h, :w]
            centers = np.stack([xs, ys], axis=-1).astype(np.float32) * stride
            centers = np.repeat(centers.reshape(-1, 2), 2, axis=0)
            self._anchors[key] = centers
        return self._anchors[key]

    def _detect_faces(self, rgb: Image.Image, score_thresh: float = 0.50) -> list[dict[str, Any]]:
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
            pos = np.where(scores >= score_thresh)[0]
            if pos.size == 0:
                continue
            bbox_preds = outs[idx + fmc].reshape(-1, 4)[pos] * stride
            kps_preds = outs[idx + fmc * 2].reshape(-1, 10)[pos] * stride
            anchors = self._get_anchors(in_h // stride, in_w // stride, stride)[pos]
            sc = scores[pos]
            x1 = anchors[:, 0] - bbox_preds[:, 0]
            y1 = anchors[:, 1] - bbox_preds[:, 1]
            x2 = anchors[:, 0] + bbox_preds[:, 2]
            y2 = anchors[:, 1] + bbox_preds[:, 3]
            boxes = np.stack([x1, y1, x2, y2], axis=-1) / scale
            kps = np.empty((pos.size, 5, 2), dtype=np.float32)
            for k in range(5):
                kps[:, k, 0] = (anchors[:, 0] + kps_preds[:, 2 * k]) / scale
                kps[:, k, 1] = (anchors[:, 1] + kps_preds[:, 2 * k + 1]) / scale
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
        frame_area = float(max(1, orig_w * orig_h))
        faces = []
        for i in keep:
            x1, y1, x2, y2 = [float(v) for v in all_boxes[i]]
            area_frac = max(0.0, (x2 - x1) * (y2 - y1)) / frame_area
            faces.append(
                {
                    "bbox": [x1, y1, x2, y2],
                    "det_score": float(all_scores[i]),
                    "area_frac": area_frac,
                    "kps": all_kps[i],
                }
            )
        return faces

    def _estimate_pose(self, rgb: Image.Image, bbox: list[float]) -> tuple[float, float, float]:
        x1, y1, x2, y2 = bbox
        bw = max(1.0, x2 - x1)
        bh = max(1.0, y2 - y1)
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        sc = 192.0 / (max(bw, bh) * 1.5)
        coeffs = (1.0 / sc, 0.0, cx - 96.0 / sc, 0.0, 1.0 / sc, cy - 96.0 / sc)
        crop = rgb.transform((192, 192), Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BILINEAR)
        arr = np.asarray(crop, dtype=np.float32)
        inp = arr.transpose(2, 0, 1)[None, ...]
        pred = self.lmk_sess.run(None, {self.lmk_in: inp})[0].reshape(-1, 3)
        lmk68 = pred[-68:]
        return solve_head_pose_3d(lmk68)

    def analyze_image(self, path: Path) -> dict[str, Any]:
        """Analyze one frame image and return best primary-face front quality record."""
        try:
            with Image.open(path) as im:
                orig_w, orig_h = im.size
                if orig_w <= 0 or orig_h <= 0:
                    return {"passed": False, "reason": "unreadable", "width": 0, "height": 0}
                # Fast libjpeg DCT draft scaling (~4x faster decode while preserving crisp 192x192 face crops)
                try:
                    im.draft("RGB", (640, 640))
                except Exception:
                    pass
                rgb = im.convert("RGB")
                dw, dh = rgb.size
        except Exception:
            return {"passed": False, "reason": "unreadable", "width": 0, "height": 0}

        faces = self._detect_faces(rgb, score_thresh=0.50)
        if not faces:
            return {"passed": False, "reason": "no_face", "width": orig_w, "height": orig_h}

        sx = float(orig_w) / float(max(1, dw))
        sy = float(orig_h) / float(max(1, dh))

        faces.sort(key=lambda f: -(f["det_score"] * math.sqrt(max(f["area_frac"], 1e-6))))
        large_count = sum(1 for f in faces if f["area_frac"] >= FACE_AREA_FRAC_MIN and f["det_score"] >= 0.55)

        best_pass: dict[str, Any] | None = None
        first_fail: dict[str, Any] | None = None

        for f in faces[:2]:
            bbox_d = f["bbox"]
            det_s = f["det_score"]
            kps_d = f["kps"]
            area_frac = f["area_frac"]
            bot_frac = bbox_d[3] / float(max(1, dh))

            # Map bbox/kps back to true original image coordinates
            bbox_orig = [bbox_d[0] * sx, bbox_d[1] * sy, bbox_d[2] * sx, bbox_d[3] * sy]
            kps_orig = kps_d.copy()
            kps_orig[:, 0] *= sx
            kps_orig[:, 1] *= sy

            eye_span = float(kps_orig[1, 0] - kps_orig[0, 0])
            sym = (float(kps_orig[2, 0]) - float(kps_orig[0, 0])) / max(1.0, eye_span) if eye_span > 1.0 else -1.0

            # Fast 2D pre-check BEFORE paying ~95ms for 1k3d68.onnx (kills low-conf, tiny, zoomed, & side-profile faces immediately!)
            if (
                det_s < DET_SCORE_MIN
                or area_frac < FACE_AREA_FRAC_MIN
                or bot_frac >= FACE_BOTTOM_FRAC_MAX
                or eye_span <= 4.0
                or not (SYM_MIN <= sym <= SYM_MAX)
            ):
                ev = evaluate_face_front_quality(
                    det_score=det_s,
                    bbox=bbox_orig,
                    kps=kps_orig,
                    pose=(0.0, 0.0, 0.0),
                    img_w=orig_w,
                    img_h=orig_h,
                    large_face_count=large_count,
                )
            else:
                pose = self._estimate_pose(rgb, bbox_d)
                ev = evaluate_face_front_quality(
                    det_score=det_s,
                    bbox=bbox_orig,
                    kps=kps_orig,
                    pose=pose,
                    img_w=orig_w,
                    img_h=orig_h,
                    large_face_count=large_count,
                )
            ev["width"] = orig_w
            ev["height"] = orig_h
            if ev["passed"]:
                if best_pass is None or ev["front_score"] > best_pass["front_score"]:
                    best_pass = ev
            elif first_fail is None:
                first_fail = ev

        return best_pass if best_pass is not None else (first_fail or {"passed": False, "reason": "no_face", "width": orig_w, "height": orig_h})


# ---- Worker process global engine (for multiprocessing pool) ----
_WORKER_ENGINE: FrontFaceDetector | None = None


def _init_worker(model_dir_str: str, det_size: tuple[int, int], threads: int) -> None:
    global _WORKER_ENGINE
    os.environ["OMP_NUM_THREADS"] = str(threads)
    os.environ["OPENBLAS_NUM_THREADS"] = str(threads)
    os.environ["MKL_NUM_THREADS"] = str(threads)
    _set_low_priority()
    _WORKER_ENGINE = FrontFaceDetector(model_dir=Path(model_dir_str), det_size=det_size, threads=threads)


def _ordered_reel_frames(frame_rels: list[str]) -> list[str]:
    """Order frames to inspect spread-out mid-reel frames first before sequential fill."""
    n = len(frame_rels)
    if n <= 3:
        return list(frame_rels)
    priority_idx: list[int] = []
    for cand in (1, n // 2, 0, (3 * n) // 4, 2, n - 1):
        if 0 <= cand < n and cand not in priority_idx:
            priority_idx.append(cand)
    for i in range(n):
        if i not in priority_idx:
            priority_idx.append(i)
    return [frame_rels[i] for i in priority_idx]


def _process_reel_task(task: tuple[str, str, list[str], str]) -> dict[str, Any]:
    """Process frames of a single (handle, code) reel in a worker process."""
    handle, code, frame_rels, comp_root_str = task
    eng = _WORKER_ENGINE
    if eng is None:
        eng = FrontFaceDetector(det_size=(320, 320), threads=2)
    comp_root = Path(comp_root_str)
    best: dict[str, Any] | None = None
    best_fail: dict[str, Any] | None = None
    frames_scanned = 0

    ordered = _ordered_reel_frames(frame_rels)
    for rel in ordered:
        frames_scanned += 1
        res = eng.analyze_image(comp_root / rel)
        if res.get("passed"):
            if best is None or float(res["front_score"]) > float(best["front_score"]):
                best = dict(res)
                best["frame_rel"] = rel
            # Elite dead-on front-facing early-stop after checking >=2 frames of this Reel
            if (
                frames_scanned >= 2
                and float(best["front_score"]) >= 0.80
                and abs(float(best["yaw"])) <= 10.0
                and abs(float(best["pitch"])) <= 14.0
                and float(best["det_score"]) >= 0.78
            ):
                break
        else:
            if best_fail is None or (best_fail.get("reason") == "no_face" and res.get("reason") != "no_face"):
                best_fail = dict(res)
                best_fail["frame_rel"] = rel

    if best is not None:
        return {
            "key": f"{handle}/{code}",
            "handle": handle,
            "code": code,
            "passed": True,
            "frames_scanned": frames_scanned,
            "item": {
                "handle": handle,
                "code": code,
                "frame_rel": best["frame_rel"],
                "width": int(best["width"]),
                "height": int(best["height"]),
                "det_score": float(best["det_score"]),
                "yaw": float(best["yaw"]),
                "pitch": float(best["pitch"]),
                "roll": float(best["roll"]),
                "symmetry": float(best["symmetry"]),
                "face_bottom_frac": float(best["face_bottom_frac"]),
                "face_area_frac": float(best["face_area_frac"]),
                "face_bbox": best["face_bbox"],
                "hair_crop_box": best["hair_crop_box"],
                "front_score": float(best["front_score"]),
            },
        }
    return {
        "key": f"{handle}/{code}",
        "handle": handle,
        "code": code,
        "passed": False,
        "frames_scanned": frames_scanned,
        "fail": {
            "handle": handle,
            "code": code,
            "frame_rel": (best_fail or {}).get("frame_rel", frame_rels[0] if frame_rels else ""),
            "reason": (best_fail or {}).get("reason", "no_face"),
            "det_score": (best_fail or {}).get("det_score"),
            "yaw": (best_fail or {}).get("yaw"),
            "pitch": (best_fail or {}).get("pitch"),
            "symmetry": (best_fail or {}).get("symmetry"),
            "face_bottom_frac": (best_fail or {}).get("face_bottom_frac"),
        },
    }


def _parse_frame_filename(fn: str) -> tuple[str, int] | None:
    """Parse '<code_with_optional_underscores>_<idx>.jpg' -> (code, sort_order)."""
    low = fn.lower()
    if low.endswith(".tmp.jpg") or not low.endswith((".jpg", ".jpeg", ".png")):
        return None
    stem = os.path.splitext(fn)[0]
    parts = stem.rsplit("_", 1)
    if len(parts) == 2 and parts[0]:
        code, suf = parts[0], parts[1]
        if suf.isdigit():
            return (code, int(suf))
        if suf == "thumbnail":
            return (code, 9999)
        m = re.match(r"^s(\d+)$", suf, re.I)
        if m:
            return (code, 1000 + int(m.group(1)))
        return (code, 5000)
    return (stem, 0)


def discover_competitor_reels(comp_dir: Path = COMPETITORS_DIR) -> tuple[list[tuple[str, str, list[str]]], int, int]:
    """Scan competitors/<handle>/frames/*.jpg and group by (handle, code).

    Returns (reels_list, creators_count, total_frames_count).
    Each entry in reels_list is (handle, code, [frame_rel, ...]).
    """
    if not comp_dir.is_dir():
        return ([], 0, 0)
    reels: list[tuple[str, str, list[str]]] = []
    creators = 0
    total_frames = 0
    for handle in sorted(os.listdir(comp_dir)):
        fdir = comp_dir / handle / "frames"
        if not fdir.is_dir():
            continue
        grouped: dict[str, list[tuple[int, str]]] = {}
        for fn in os.listdir(fdir):
            parsed = _parse_frame_filename(fn)
            if not parsed:
                continue
            code, order = parsed
            rel = f"{handle}/frames/{fn}"
            grouped.setdefault(code, []).append((order, rel))
            total_frames += 1
        if grouped:
            creators += 1
            for code in sorted(grouped):
                fs = [rel for _, rel in sorted(grouped[code], key=lambda t: (t[0], t[1]))]
                reels.append((handle, code, fs))
    return (reels, creators, total_frames)


def _norm_vid(raw: Any) -> str:
    if not raw:
        return ""
    try:
        import vertical_id as VID
        nid = VID.norm_id(raw)
        if nid:
            return nid
    except Exception:
        pass
    s = str(raw).strip()
    m = re.match(r"^(V-?\d+|N?C\d+)\b", s, re.I)
    if m:
        t = m.group(1).upper()
        return ("V-" + t[1:]) if (t.startswith("V") and not t.startswith("V-")) else t
    return s


def load_reel_metadata_join(state_dir: Path = STATE, comp_dir: Path = COMPETITORS_DIR) -> dict[str, dict[str, Any]]:
    """Build code -> {views, likes, outlier_x, vertical, verticals, caption} from state files."""
    meta: dict[str, dict[str, Any]] = {}

    def ensure(code: str) -> dict[str, Any]:
        rec = meta.get(code)
        if rec is None:
            rec = {"views": 0, "likes": 0, "outlier_x": 0.0, "vertical": "", "verticals": [], "caption": ""}
            meta[code] = rec
        return rec

    def add_vert(rec: dict[str, Any], v: Any) -> None:
        nv = _norm_vid(v)
        if not nv or nv.lower() in ("new", "none", "unsorted", "unknown", "does_not_fit"):
            return
        if nv not in rec["verticals"]:
            rec["verticals"].append(nv)
        if not rec["vertical"]:
            rec["vertical"] = nv

    # 1. sourcing.json (views, likes, x, caption)
    sourcing = _read_json(state_dir / "sourcing.json", {})
    for code, r in (sourcing.get("reels") or {}).items():
        if not isinstance(r, dict):
            continue
        rec = ensure(code)
        views = r.get("views")
        if views is None and isinstance(r.get("plays"), dict):
            views = r["plays"].get("play_count")
        rec["views"] = int(views or 0)
        rec["likes"] = int(r.get("likes") or 0)
        rec["outlier_x"] = round(float(r.get("x") or 0.0), 2)
        cap = str(r.get("caption") or "").strip()
        if cap:
            rec["caption"] = cap[:280]

    # 2. source_supply.json (usable_ids & uses -> canonical clusters)
    ss = _read_json(state_dir / "source_supply.json", {})
    for cid, cdata in (ss.get("clusters") or {}).items():
        if not isinstance(cdata, dict):
            continue
        for code in cdata.get("usable_ids") or []:
            add_vert(ensure(str(code)), cid)
        for code in (cdata.get("uses") or {}).keys():
            add_vert(ensure(str(code)), cid)

    # 3. source_video_fit.json (fits >= 60)
    svf = _read_json(state_dir / "source_video_fit.json", {})
    for code, r in (svf.get("records") or {}).items():
        if not isinstance(r, dict):
            continue
        fits = r.get("fits") or {}
        for cid, sc in sorted(fits.items(), key=lambda kv: -(kv[1] if isinstance(kv[1], (int, float)) else 0)):
            if isinstance(sc, (int, float)) and sc >= 60:
                add_vert(ensure(str(code)), cid)

    # 4. source_clusters.json (discovered examples -> NC*)
    sc = _read_json(state_dir / "source_clusters.json", {})
    for cid, d in (sc.get("discovered") or {}).items():
        if not isinstance(d, dict):
            continue
        for ex in d.get("examples") or []:
            if isinstance(ex, dict) and ex.get("code"):
                add_vert(ensure(str(ex["code"])), cid)

    # 5. reel_labels.json (vertical, cluster_guess, what_happens)
    rl = _read_json(state_dir / "reel_labels.json", {})
    for code, r in (rl.get("labels") or {}).items():
        if not isinstance(r, dict):
            continue
        rec = ensure(str(code))
        v = r.get("vertical")
        cg = r.get("cluster_guess")
        if v:
            add_vert(rec, v)
        if cg:
            add_vert(rec, cg)
        if not rec["caption"]:
            wh = str(r.get("what_happens") or r.get("words") or "").strip()
            if wh:
                rec["caption"] = wh[:280]

    # 6. reel_observations.json (what_happened fallback caption)
    ro = _read_json(state_dir / "reel_observations.json", {})
    ro_recs = ro.get("records") or {}
    for code, oid in (ro.get("by_post") or {}).items():
        r = ro_recs.get(oid)
        if not isinstance(r, dict):
            continue
        rec = ensure(str(code))
        if not rec["caption"]:
            wh = str(r.get("what_happened") or "").strip()
            if wh:
                rec["caption"] = wh[:280]

    # 7. market_space.json (reel groups MR*)
    ms = _read_json(state_dir / "market_space.json", {})
    for gid, grp in ((ms.get("reel") or {}).get("groups") or {}).items():
        if not isinstance(grp, dict):
            continue
        for code in grp.get("members") or []:
            rec = meta.get(str(code))
            if rec is not None and gid not in rec["verticals"]:
                rec["verticals"].append(str(gid))

    # 8. Optional local metadata/<code>.json caption fallback
    if comp_dir.is_dir():
        for h in os.listdir(comp_dir):
            mdir = comp_dir / h / "metadata"
            if not mdir.is_dir():
                continue
            for fn in os.listdir(mdir):
                if not fn.endswith(".json"):
                    continue
                code = fn[:-5]
                rec = meta.get(code)
                if rec is not None and rec["caption"]:
                    continue
                d = _read_json(mdir / fn, {})
                if not isinstance(d, dict):
                    continue
                cap = str(d.get("caption") or "").strip()
                if cap:
                    ensure(code)["caption"] = cap[:280]

    return meta


def enrich_items_with_metadata(items: list[dict[str, Any]], meta: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    for it in items:
        m = meta.get(str(it.get("code") or ""), {})
        it["views"] = int(m.get("views") or 0)
        it["likes"] = int(m.get("likes") or 0)
        it["outlier_x"] = float(m.get("outlier_x") or 0.0)
        it["vertical"] = str(m.get("vertical") or "")
        it["verticals"] = list(m.get("verticals") or ([] if not it["vertical"] else [it["vertical"]]))
        it["caption"] = str(m.get("caption") or "")
    return items


def run_index(
    *,
    comp_dir: Path = COMPETITORS_DIR,
    state_dir: Path = STATE,
    index_path: Path = INDEX_PATH,
    model_dir: Path = MODEL_DIR,
    det_size: tuple[int, int] = (320, 320),
    workers: int = 3,
    threads_per_worker: int = 2,
    checkpoint_every: int = 250,
    limit: int | None = None,
    resume: bool = True,
    verbose: bool = True,
) -> dict[str, Any]:
    """Scan competitor frames on CPU, pick #1 front-facing frame per Reel, save checkpoints."""
    _set_low_priority()
    t0 = time.time()
    reels, creators_total, frames_total = discover_competitor_reels(comp_dir)

    existing = _read_json(index_path, {}) if resume and index_path.exists() else {}
    items_by_key: dict[str, dict[str, Any]] = {}
    for it in existing.get("items") or []:
        if isinstance(it, dict) and it.get("handle") and it.get("code"):
            items_by_key[f"{it['handle']}/{it['code']}"] = it
    processed_keys: set[str] = set(existing.get("processed_keys") or [])
    processed_keys.update(items_by_key.keys())
    reject_reasons: dict[str, int] = dict(((existing.get("stats") or {}).get("reject_reasons") or {}))
    rejected_samples: list[dict[str, Any]] = list(existing.get("rejected_samples") or [])
    frames_scanned_so_far = int(((existing.get("stats") or {}).get("frames_scanned") or 0))

    todo = [(h, c, fs, str(comp_dir)) for (h, c, fs) in reels if f"{h}/{c}" not in processed_keys]
    if limit is not None and limit >= 0:
        todo = todo[:limit]

    meta = load_reel_metadata_join(state_dir=state_dir, comp_dir=comp_dir)

    def _build_payload(final: bool = False) -> dict[str, Any]:
        items_list = sorted(items_by_key.values(), key=lambda x: (x["handle"], x["code"]))
        enrich_items_with_metadata(items_list, meta)
        n_proc = len(processed_keys)
        n_pass = len(items_list)
        n_rej = max(0, n_proc - n_pass)
        return {
            "schema": "front-facing-market-frames.v1",
            "generated_at": _now_iso(),
            "complete": bool(final and len(processed_keys) >= len(reels)),
            "engine": "buffalo_l:det_10g+1k3d68",
            "det_size": [det_size[0], det_size[1]],
            "thresholds": {
                "det_score_min": DET_SCORE_MIN,
                "yaw_max_deg": YAW_MAX_DEG,
                "pitch_max_deg": PITCH_MAX_DEG,
                "roll_max_deg": ROLL_MAX_DEG,
                "symmetry_min": SYM_MIN,
                "symmetry_max": SYM_MAX,
                "face_bottom_frac_max": FACE_BOTTOM_FRAC_MAX,
                "face_area_frac_min": FACE_AREA_FRAC_MIN,
            },
            "stats": {
                "creators_total": creators_total,
                "reels_total": len(reels),
                "frames_total": frames_total,
                "reels_scanned": n_proc,
                "frames_scanned": frames_scanned_so_far,
                "reels_passed": n_pass,
                "reels_rejected": n_rej,
                "retention_pct": round((100.0 * n_pass / n_proc), 2) if n_proc else 0.0,
                "reject_reasons": reject_reasons,
                "elapsed_s": round(time.time() - t0, 1),
            },
            "processed_keys": sorted(processed_keys),
            "items": items_list,
            "rejected_samples": rejected_samples[:250],
        }

    if verbose:
        print(
            f"[market_front_frames] total_reels={len(reels)} already_processed={len(processed_keys)} "
            f"todo={len(todo)} workers={workers} det_size={det_size}",
            flush=True,
        )

    done_in_run = 0
    if todo:
        if workers <= 1:
            _init_worker(str(model_dir), det_size, threads_per_worker)
            for task in todo:
                res = _process_reel_task(task)
                processed_keys.add(res["key"])
                frames_scanned_so_far += int(res.get("frames_scanned") or 0)
                if res["passed"]:
                    items_by_key[res["key"]] = res["item"]
                else:
                    fail = res["fail"]
                    rsn = str(fail.get("reason") or "no_face")
                    reject_reasons[rsn] = reject_reasons.get(rsn, 0) + 1
                    if len(rejected_samples) < 250 and (rsn != "no_face" or len(rejected_samples) < 30):
                        rejected_samples.append(fail)
                done_in_run += 1
                if done_in_run % checkpoint_every == 0:
                    payload = _build_payload(final=False)
                    _write_json_atomic(index_path, payload)
                    if verbose:
                        st = payload["stats"]
                        print(
                            f"  checkpoint {done_in_run}/{len(todo)} | scanned={st['reels_scanned']}/{st['reels_total']} "
                            f"passed={st['reels_passed']} ({st['retention_pct']}%) elapsed={st['elapsed_s']}s",
                            flush=True,
                        )
        else:
            with concurrent.futures.ProcessPoolExecutor(
                max_workers=workers,
                initializer=_init_worker,
                initargs=(str(model_dir), det_size, threads_per_worker),
            ) as pool:
                for start in range(0, len(todo), checkpoint_every):
                    batch = todo[start : start + checkpoint_every]
                    for res in pool.map(_process_reel_task, batch, chunksize=4):
                        processed_keys.add(res["key"])
                        frames_scanned_so_far += int(res.get("frames_scanned") or 0)
                        if res["passed"]:
                            items_by_key[res["key"]] = res["item"]
                        else:
                            fail = res["fail"]
                            rsn = str(fail.get("reason") or "no_face")
                            reject_reasons[rsn] = reject_reasons.get(rsn, 0) + 1
                            if len(rejected_samples) < 250 and (rsn != "no_face" or len(rejected_samples) < 30):
                                rejected_samples.append(fail)
                        done_in_run += 1
                    payload = _build_payload(final=False)
                    _write_json_atomic(index_path, payload)
                    if verbose:
                        st = payload["stats"]
                        print(
                            f"  checkpoint {done_in_run}/{len(todo)} | scanned={st['reels_scanned']}/{st['reels_total']} "
                            f"passed={st['reels_passed']} ({st['retention_pct']}%) elapsed={st['elapsed_s']}s",
                            flush=True,
                        )

    payload = _build_payload(final=True)
    _write_json_atomic(index_path, payload)
    if verbose:
        st = payload["stats"]
        print(
            f"[market_front_frames] DONE scanned={st['reels_scanned']}/{st['reels_total']} "
            f"passed={st['reels_passed']} ({st['retention_pct']}%) elapsed={st['elapsed_s']}s",
            flush=True,
        )
    return payload


# ---------------------------------------------------------------------------
# Fast cached loaders & public query API for cockpit-backend
# ---------------------------------------------------------------------------

def _load_index(index_path: Path = INDEX_PATH) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    p_str = str(index_path)
    try:
        mtime = index_path.stat().st_mtime
    except OSError:
        return ({"items": [], "stats": {}}, {})
    with _CACHE_LOCK:
        if _INDEX_CACHE["data"] is not None and _INDEX_CACHE["path"] == p_str and _INDEX_CACHE["mtime"] == mtime:
            return (_INDEX_CACHE["data"], _INDEX_CACHE["by_rel"])
    data = _read_json(index_path, {"items": [], "stats": {}})
    by_rel: dict[str, dict[str, Any]] = {}
    for it in data.get("items") or []:
        if isinstance(it, dict) and it.get("frame_rel"):
            by_rel[str(it["frame_rel"])] = it
    with _CACHE_LOCK:
        _INDEX_CACHE.update(mtime=mtime, path=p_str, data=data, by_rel=by_rel)
    return (data, by_rel)


def get_frame_entry(frame_rel: str, *, index_path: Path = INDEX_PATH) -> dict[str, Any] | None:
    """O(1) lookup of an indexed frame entry (including hair_crop_box / face_bbox)."""
    if not frame_rel:
        return None
    norm = str(frame_rel).replace("\\", "/").lstrip("/")
    _, by_rel = _load_index(index_path)
    return by_rel.get(norm)


def _aggregate_creator_looks(state_dir: Path = STATE) -> dict[str, dict[str, Any]]:
    """Fast batch aggregation of creator looks from state/fingerprints/looks.json + sourcing.json."""
    fp = _read_json(state_dir / "fingerprints" / "looks.json", {})
    reels_looks = fp.get("reels") or {}
    sourcing = _read_json(state_dir / "sourcing.json", {})
    s_reels = sourcing.get("reels") or {}
    look_labels = _read_json(state_dir / "look_labels.json", {})
    if isinstance(look_labels, dict) and isinstance(look_labels.get("creators"), dict):
        look_labels = look_labels["creators"]

    by_creator: dict[str, list[tuple[dict[str, Any], float]]] = {}
    for code, r in s_reels.items():
        if not isinstance(r, dict):
            continue
        lk = (reels_looks.get(code) or {}).get("look")
        if not isinstance(lk, dict):
            continue
        h = str(r.get("creator") or "").strip().lstrip("@").lower()
        if not h:
            continue
        w = 1.0 + math.log(max(float(r.get("x") or 1.0), 1.0))
        by_creator.setdefault(h, []).append((lk, w))

    out: dict[str, dict[str, Any]] = {}
    for h, pairs in by_creator.items():
        total_w = sum(w for _, w in pairs)
        if total_w <= 0:
            continue
        agg: dict[str, dict[str, float]] = {}
        for lk, w in pairs:
            for dim, dist in lk.items():
                if not isinstance(dist, dict):
                    continue
                d_agg = agg.setdefault(dim, {})
                for k, v in dist.items():
                    if isinstance(v, (int, float)):
                        d_agg[k] = d_agg.get(k, 0.0) + float(v) * w
        for dim, d_agg in agg.items():
            for k in list(d_agg.keys()):
                d_agg[k] = round(d_agg[k] / total_w, 4)
        lab = look_labels.get(h) if isinstance(look_labels, dict) else None
        if isinstance(lab, dict):
            for dim in ("ethnic", "age", "chest"):
                val = lab.get(dim)
                if val and isinstance(agg.get(dim), dict):
                    agg[dim] = {k: (1.0 if k == val else 0.0) for k in agg[dim]}
                    agg[dim][val] = 1.0
        out[h] = {"look": agg}
    return out


def _get_model_look(model_id: str, state_dir: Path = STATE) -> dict[str, Any]:
    ml = _read_json(state_dir / "model_looks.json", {})
    row = ((ml.get("models") or {}).get(model_id) or {})
    codes = dict(row.get("codes") or {})
    fixed = ((ml.get("fixed") or {}).get(model_id) or {})
    if isinstance(fixed, dict):
        for k in ("ethnic", "age"):
            if fixed.get(k):
                codes[k] = fixed[k]
    return codes


def creator_similarity_map(model_id: str = "M1", *, state_dir: Path = STATE) -> dict[str, float]:
    """Compute creator handle (lowercase) -> similarity in [0, 1] for model_id.

    Uses core/persona_outfit_propose._similarity_score + state/model_looks.json +
    state/fingerprints/looks.json + state/market_space.json + state/persona_map.json.
    """
    now = time.time()
    cache_key = f"{state_dir}:{model_id}"
    with _CACHE_LOCK:
        if now - _SIM_CACHE["at"] < _CACHE_TTL and cache_key in _SIM_CACHE["by_model"]:
            return dict(_SIM_CACHE["by_model"][cache_key])

    try:
        import persona_outfit_propose as POP
        sim_fn = POP._similarity_score
    except Exception:
        def sim_fn(m_look: dict, c_look: dict) -> float:
            if not m_look or not isinstance(c_look, dict):
                return 0.0
            lk = c_look.get("look") if isinstance(c_look.get("look"), dict) else c_look
            if not isinstance(lk, dict):
                return 0.0
            weights = {"face": 1.5, "build": 1.5, "chest": 1.2, "hair_colour": 1.3, "hair_length": 1.0, "ethnic": 1.0, "age": 0.8}
            tw, sc = 0.0, 0.0
            for dim, w in weights.items():
                t = m_look.get(dim)
                d = lk.get(dim)
                if t and isinstance(d, dict):
                    tw += w
                    sc += w * float(d.get(t, 0.0))
            return round(sc / tw, 4) if tw > 0 else 0.0

    def _relative_trait_match(m_look: dict, c_look: dict) -> float:
        """Ratio-to-top-trait match in [0, 1] compensating for OpenCLIP multi-class softmax entropy."""
        if not m_look or not isinstance(c_look, dict):
            return 0.0
        lk = c_look.get("look") if isinstance(c_look.get("look"), dict) else c_look
        if not isinstance(lk, dict):
            return 0.0
        weights = {"face": 1.5, "build": 1.5, "chest": 0.6, "hair_colour": 1.3, "hair_length": 1.0, "ethnic": 1.0, "age": 0.8}
        tw, sc = 0.0, 0.0
        for dim, w in weights.items():
            t = m_look.get(dim)
            d = lk.get(dim)
            if not t or not isinstance(d, dict) or not d:
                continue
            mx = max(float(v) for v in d.values() if isinstance(v, (int, float)))
            if mx <= 1e-6:
                continue
            tw += w
            sc += w * min(1.0, float(d.get(t, 0.0)) / mx)
        return round(sc / tw, 4) if tw > 0 else 0.0

    model_look = _get_model_look(model_id, state_dir)
    creator_looks = _aggregate_creator_looks(state_dir)
    sims: dict[str, float] = {}
    for handle, clook in creator_looks.items():
        raw_s = float(sim_fn(model_look, clook))
        rel_s = _relative_trait_match(model_look, clook)
        # Blend exact persona_outfit_propose._similarity_score with entropy-compensated trait match
        sims[handle] = round(min(1.0, 0.45 * raw_s + 0.55 * rel_s), 4)

    ms = _read_json(state_dir / "market_space.json", {})
    pm = _read_json(state_dir / "persona_map.json", {})

    def _propagate_from_groups(groups: dict[str, Any], discount: float) -> None:
        if not isinstance(groups, dict):
            return
        for grp in groups.values():
            if not isinstance(grp, dict):
                continue
            members = [str(m).strip().lstrip("@").lower() for m in (grp.get("members") or []) if m]
            known = [sims[m] for m in members if m in sims and sims[m] > 0]
            if not known:
                continue
            avg = round(sum(known) / len(known) * discount, 4)
            for m in members:
                if m not in sims or sims[m] == 0.0:
                    sims[m] = avg

    _propagate_from_groups(((ms.get("look") or {}).get("groups") or {}), 0.94)
    _propagate_from_groups(((ms.get("creator") or {}).get("groups") or {}), 0.88)
    _propagate_from_groups((pm.get("groups_pass2") or pm.get("groups") or {}), 0.86)

    target_persona = str(model_look.get("persona") or "").strip().lower()
    if target_persona:
        reads_root = pm.get("reads") or {}
        reads = reads_root.get("2") or reads_root.get("1") or {}
        for h, rec in reads.items():
            hl = str(h).strip().lstrip("@").lower()
            if hl in sims and isinstance(rec, dict):
                txt = str(rec.get("who_she_is") or "").lower()
                if target_persona == "everyday" and any(w in txt for w in ("girl next door", "everyday", "relatable", "casual")):
                    sims[hl] = round(min(1.0, sims[hl] + 0.025), 4)

    with _CACHE_LOCK:
        if now - _SIM_CACHE["at"] >= _CACHE_TTL:
            _SIM_CACHE["by_model"] = {}
            _SIM_CACHE["at"] = now
        _SIM_CACHE["by_model"][cache_key] = dict(sims)
    return sims


def _media_url(kind: str, path_rel: str) -> str:
    return f"/api/birdseye/v2/media?kind={kind}&path={path_rel}"


def _format_frame_item(
    raw: dict[str, Any],
    sim: float,
    recommended: bool = False,
    *,
    display_handle: str | None = None,
    outfit_cluster_id: str = "",
    duplicate_count: int = 1,
    duplicate_codes: list[str] | None = None,
) -> dict[str, Any]:
    rel = str(raw.get("frame_rel") or "")
    h_raw = str(raw.get("handle") or "")
    code_s = str(raw.get("code") or "")
    d_handle = str(display_handle or h_raw).strip().lstrip("@") or h_raw
    dup_n = max(1, int(duplicate_count or 1))
    dup_list = list(duplicate_codes) if duplicate_codes else ([code_s] if code_s else [])
    return {
        "handle": h_raw,
        "display_handle": d_handle,
        "code": code_s,
        "frame_rel": rel,
        "media_url": _media_url("comp", rel),
        "hair_url": _media_url("hair", rel),
        "width": int(raw.get("width") or 0),
        "height": int(raw.get("height") or 0),
        "face_bbox": list(raw.get("face_bbox") or []),
        "hair_crop_box": list(raw.get("hair_crop_box") or []),
        "front_score": float(raw.get("front_score") or 0.0),
        "det_score": float(raw.get("det_score") or 0.0),
        "yaw": float(raw.get("yaw") or 0.0),
        "pitch": float(raw.get("pitch") or 0.0),
        "roll": float(raw.get("roll") or 0.0),
        "similarity": round(float(sim), 4),
        "similar": bool(sim >= SIMILAR_THRESHOLD),
        "recommended": bool(recommended),
        "views": int(raw.get("views") or 0),
        "likes": int(raw.get("likes") or 0),
        "outlier_x": float(raw.get("outlier_x") or 0.0),
        "vertical": str(raw.get("vertical") or ""),
        "caption": str(raw.get("caption") or ""),
        "outfit_cluster_id": str(outfit_cluster_id or ""),
        "duplicate_count": dup_n,
        "duplicate_codes": dup_list,
    }


# ---------------------------------------------------------------------------
# Fast CPU Visual Outfit Deduplication (torso Lab+HSV + dHash + repost collapse)
# ---------------------------------------------------------------------------

def compute_torso_crop_box(face_bbox: list[float] | tuple[float, ...] | None, img_w: int, img_h: int) -> tuple[int, int, int, int]:
    """Compute torso/outfit crop box below face_bbox, clamped safely with lower-center fallback."""
    w = max(1, int(img_w))
    h = max(1, int(img_h))
    if isinstance(face_bbox, (list, tuple)) and len(face_bbox) == 4:
        try:
            fx1, fy1, fx2, fy2 = [float(v) for v in face_bbox]
            fw = max(1.0, fx2 - fx1)
            fh = max(1.0, fy2 - fy1)
            face_cx = (fx1 + fx2) / 2.0
            face_y2 = fy2
            x1 = max(0, min(w - 1, int(round(face_cx - 1.5 * fw))))
            x2 = max(0, min(w, int(round(face_cx + 1.5 * fw))))
            y1 = max(0, min(h - 1, int(round(face_y2 + 0.04 * fh))))
            y2 = max(0, min(h, int(round(face_y2 + 2.8 * fh))))
            if (x2 - x1) >= 16 and (y2 - y1) >= 16:
                return (x1, y1, x2, y2)
        except Exception:
            pass
    # Fallback lower-center torso box
    x1 = max(0, int(round(w * 0.15)))
    x2 = min(w, int(round(w * 0.85)))
    y1 = max(0, int(round(h * 0.38)))
    y2 = min(h, int(round(h * 0.92)))
    if x2 <= x1 + 4:
        x1, x2 = 0, w
    if y2 <= y1 + 4:
        y1, y2 = 0, h
    return (x1, y1, x2, y2)


def _rgb_to_lab_centered(rgb_u8: np.ndarray) -> np.ndarray:
    """Fast vectorized sRGB uint8 -> centered CIE Lab (L-50, a*, b*) for cosine similarity."""
    arr = rgb_u8.astype(np.float32) / 255.0
    lin = np.where(arr > 0.04045, ((arr + 0.055) / 1.055) ** 2.4, arr / 12.92)
    X = (lin[..., 0] * 0.4124564 + lin[..., 1] * 0.3575761 + lin[..., 2] * 0.1804375) / 0.95047
    Y = lin[..., 0] * 0.2126729 + lin[..., 1] * 0.7151522 + lin[..., 2] * 0.0721750
    Z = (lin[..., 0] * 0.0193339 + lin[..., 1] * 0.1191920 + lin[..., 2] * 0.9503041) / 1.08883

    def _f(t: np.ndarray) -> np.ndarray:
        return np.where(t > 0.008856, np.cbrt(t), (903.3 * t + 16.0) / 116.0)

    fx, fy, fz = _f(X), _f(Y), _f(Z)
    L = (116.0 * fy - 16.0) - 50.0
    a = 500.0 * (fx - fy)
    b = 200.0 * (fy - fz)
    return np.stack([L, a, b], axis=-1)


def _dhash64(im: Image.Image) -> int:
    """Compute 64-bit horizontal difference hash (9x8 grayscale -> 8x8 bits)."""
    g = np.asarray(im.resize((9, 8), Image.Resampling.BILINEAR).convert("L"), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).reshape(-1)
    h = 0
    for b in bits:
        h = (h << 1) | int(b)
    return int(h)


def compute_outfit_signature(
    img_or_path: Image.Image | Path | str,
    face_bbox: list[float] | tuple[float, ...] | None = None,
) -> dict[str, Any] | None:
    """Compute compact visual outfit signature: 12x12 Lab spatial + 24-bin HSV hist + torso/full dHash."""
    try:
        if isinstance(img_or_path, Image.Image):
            rgb = img_or_path.convert("RGB")
        else:
            with Image.open(img_or_path) as im:
                rgb = im.convert("RGB")
        w, h = rgb.size
        if w <= 0 or h <= 0:
            return None
        box = compute_torso_crop_box(face_bbox, w, h)
        torso = rgb.crop(box)

        full_dh = _dhash64(rgb)
        torso_dh = _dhash64(torso)

        # 12x12 centered CIE Lab spatial color vector (L2-normalized)
        t12 = np.asarray(torso.resize((12, 12), Image.Resampling.BILINEAR), dtype=np.uint8)
        spatial = _rgb_to_lab_centered(t12).reshape(-1).astype(np.float32)
        sn = float(np.linalg.norm(spatial))
        if sn > 1e-8:
            spatial /= sn

        # 24-bin HSV histogram (12 H bins weighted by S + 6 S bins + 6 V bins, L2-normalized)
        t64 = np.asarray(torso.resize((64, 64), Image.Resampling.BILINEAR).convert("HSV"), dtype=np.float32)
        h_ch = t64[..., 0].reshape(-1)
        s_ch = t64[..., 1].reshape(-1)
        v_ch = t64[..., 2].reshape(-1)
        h_mask = s_ch >= 32.0
        if np.any(h_mask):
            h_hist, _ = np.histogram(h_ch[h_mask], bins=12, range=(0.0, 256.0), weights=s_ch[h_mask] / 255.0)
        else:
            h_hist = np.zeros(12, dtype=np.float32)
        s_hist, _ = np.histogram(s_ch, bins=6, range=(0.0, 256.0))
        v_hist, _ = np.histogram(v_ch, bins=6, range=(0.0, 256.0))
        h_hist = h_hist.astype(np.float32)
        s_hist = s_hist.astype(np.float32)
        v_hist = v_hist.astype(np.float32)
        for arr in (h_hist, s_hist, v_hist):
            an = float(np.linalg.norm(arr))
            if an > 1e-8:
                arr /= an
        hist = np.concatenate([h_hist, s_hist, v_hist])
        hn = float(np.linalg.norm(hist))
        if hn > 1e-8:
            hist /= hn

        return {
            "spatial": spatial,
            "hist": hist,
            "torso_dhash": torso_dh,
            "full_dhash": full_dh,
        }
    except Exception:
        return None


def resolve_display_handles(
    items: list[dict[str, Any]],
    state_dir: Path = STATE,
    comp_dir: Path = COMPETITORS_DIR,
) -> dict[str, str]:
    """Resolve folder handles (especially numeric IG IDs like 15436729155) to @username when known."""
    handles_all: set[str] = set()
    numeric_handles: set[str] = set()
    codes_by_handle: dict[str, set[str]] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        h = str(it.get("handle") or "").strip()
        if not h:
            continue
        handles_all.add(h)
        if h.isdigit():
            numeric_handles.add(h)
            c = str(it.get("code") or "").strip()
            if c:
                codes_by_handle.setdefault(h, set()).add(c)

    resolved: dict[str, str] = {h: h for h in handles_all}
    if not numeric_handles:
        return resolved

    code_to_user: dict[str, str] = {}
    sourcing = _read_json(state_dir / "sourcing.json", {})
    for code, rec in (sourcing.get("reels") or {}).items():
        if not isinstance(rec, dict):
            continue
        cr = str(rec.get("creator") or "").strip().lstrip("@")
        if cr and not cr.isdigit():
            code_to_user[str(code)] = cr

    rl = _read_json(state_dir / "reel_labels.json", {})
    for code, rec in (rl.get("labels") or {}).items():
        if not isinstance(rec, dict) or str(code) in code_to_user:
            continue
        cr = str(rec.get("creator") or rec.get("handle") or "").strip().lstrip("@")
        if cr and not cr.isdigit():
            code_to_user[str(code)] = cr

    for h in numeric_handles:
        votes: dict[str, int] = {}
        for code in codes_by_handle.get(h, ()):
            u = code_to_user.get(code)
            if u:
                votes[u] = votes.get(u, 0) + 1
        if not votes and comp_dir.is_dir():
            mdir = comp_dir / h / "metadata"
            if mdir.is_dir():
                for fn in os.listdir(mdir):
                    if not fn.endswith(".json"):
                        continue
                    d = _read_json(mdir / fn, {})
                    if isinstance(d, dict):
                        u = str(d.get("username") or d.get("owner_username") or d.get("creator") or "").strip().lstrip("@")
                        if u and not u.isdigit():
                            votes[u] = votes.get(u, 0) + 1
                            break
        if votes:
            best_u = sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            resolved[h] = best_u

    return resolved


def _dedup_rep_score(item: dict[str, Any]) -> float:
    front = float(item.get("front_score") or 0.0)
    views = max(0, int(item.get("views") or 0))
    view_norm = min(1.0, math.log1p(views) / 16.0)
    return front * 0.6 + view_norm * 0.4


def build_outfit_dedup_cache(
    *,
    index_path: Path = INDEX_PATH,
    comp_dir: Path = COMPETITORS_DIR,
    state_dir: Path = STATE,
    cache_path: Path = DEDUP_CACHE_PATH,
    workers: int = 4,
    verbose: bool = True,
) -> dict[str, Any]:
    """Build state/outfit_dedup_cache.json via fast CPU visual clustering + cross-creator repost collapse."""
    _set_low_priority()
    t0 = time.time()
    data = _read_json(index_path, {"items": [], "generated_at": ""})
    items = [it for it in (data.get("items") or []) if isinstance(it, dict) and it.get("frame_rel")]
    idx_gen = str(data.get("generated_at") or "")
    disp_map = resolve_display_handles(items, state_dir=state_dir, comp_dir=comp_dir)

    if verbose:
        print(f"[outfit_dedup] extracting signatures for {len(items)} frames (workers={workers})...", flush=True)

    def _sig_task(it: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        rel = str(it.get("frame_rel") or "")
        return (rel, compute_outfit_signature(comp_dir / rel, it.get("face_bbox")))

    sigs_by_rel: dict[str, dict[str, Any]] = {}
    if workers <= 1 or len(items) < 20:
        for it in items:
            rel, sig = _sig_task(it)
            if sig is not None:
                sigs_by_rel[rel] = sig
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
            for rel, sig in pool.map(_sig_task, items):
                if sig is not None:
                    sigs_by_rel[rel] = sig

    # Group items by creator handle (exact folder handle)
    by_creator: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        by_creator.setdefault(str(it.get("handle") or ""), []).append(it)

    # Phase 1: Per-creator greedy clustering (best representative first)
    # Each cluster: {"id": str, "handle": str, "rep": dict, "members": [dict, ...]}
    all_clusters: list[dict[str, Any]] = []
    same_creator_removed = 0

    for handle in sorted(by_creator.keys()):
        c_items = sorted(
            by_creator[handle],
            key=lambda x: (-_dedup_rep_score(x), -int(x.get("views") or 0), -float(x.get("front_score") or 0.0), str(x.get("code") or "")),
        )
        local_clusters: list[dict[str, Any]] = []
        for it in c_items:
            rel = str(it["frame_rel"])
            sg = sigs_by_rel.get(rel)
            best_cl: dict[str, Any] | None = None
            best_sim = -1.0
            if sg is not None:
                for cl in local_clusters:
                    rsg = sigs_by_rel.get(str(cl["rep"]["frame_rel"]))
                    if rsg is None:
                        continue
                    fd = (sg["full_dhash"] ^ rsg["full_dhash"]).bit_count()
                    td = (sg["torso_dhash"] ^ rsg["torso_dhash"]).bit_count()
                    sp_c = float(np.dot(sg["spatial"], rsg["spatial"]))
                    hi_c = float(np.dot(sg["hist"], rsg["hist"]))
                    comb = 0.55 * sp_c + 0.45 * hi_c
                    if fd <= DEDUP_FULL_DHASH_MAX or td <= DEDUP_TORSO_DHASH_MAX or comb >= DEDUP_COMBINED_SIM_MIN:
                        if comb > best_sim:
                            best_sim = comb
                            best_cl = cl
            if best_cl is not None:
                best_cl["members"].append(it)
                same_creator_removed += 1
            else:
                cid = f"OC-{handle}-{len(local_clusters) + 1:03d}"
                local_clusters.append({"id": cid, "handle": handle, "rep": it, "members": [it]})
        all_clusters.extend(local_clusters)

    # Phase 2: Cross-creator exact-repost collapse (full-frame dHash Hamming <= 6)
    all_clusters.sort(
        key=lambda cl: (
            -_dedup_rep_score(cl["rep"]),
            1 if str(cl["handle"]).isdigit() else 0,
            -int(cl["rep"].get("views") or 0),
            str(cl["rep"].get("code") or ""),
        )
    )
    surviving_clusters: list[dict[str, Any]] = []
    surviving_full_dh: list[int | None] = []
    cross_creator_removed = 0

    for cl in all_clusters:
        rep_rel = str(cl["rep"]["frame_rel"])
        sg = sigs_by_rel.get(rep_rel)
        fd_val = sg["full_dhash"] if sg is not None else None
        merged_into: dict[str, Any] | None = None
        if fd_val is not None:
            best_hd = DEDUP_CROSS_CREATOR_DHASH_MAX + 1
            for s_cl, s_fd in zip(surviving_clusters, surviving_full_dh):
                if s_fd is None or s_cl["handle"] == cl["handle"]:
                    continue
                hd = (fd_val ^ s_fd).bit_count()
                if hd <= DEDUP_CROSS_CREATOR_DHASH_MAX and hd < best_hd:
                    best_hd = hd
                    merged_into = s_cl
        if merged_into is not None:
            merged_into["members"].extend(cl["members"])
            cross_creator_removed += 1
        else:
            surviving_clusters.append(cl)
            surviving_full_dh.append(fd_val)

    # Build entries keyed by frame_rel
    entries: dict[str, dict[str, Any]] = {}
    for cl in surviving_clusters:
        rep_rel = str(cl["rep"]["frame_rel"])
        cid = cl["id"]
        codes: list[str] = []
        seen_c: set[str] = set()
        for m in cl["members"]:
            mc = str(m.get("code") or "")
            if mc and mc not in seen_c:
                seen_c.add(mc)
                codes.append(mc)
        dup_count = max(1, len(cl["members"]))
        for m in cl["members"]:
            m_rel = str(m["frame_rel"])
            m_handle = str(m.get("handle") or "")
            entries[m_rel] = {
                "outfit_cluster_id": cid,
                "canonical_frame_rel": rep_rel,
                "is_canonical": bool(m_rel == rep_rel),
                "duplicate_count": dup_count,
                "duplicate_codes": codes,
                "display_handle": disp_map.get(m_handle, m_handle),
            }

    numeric_resolved = sum(1 for h, d in disp_map.items() if h.isdigit() and d != h)
    elapsed = round(time.time() - t0, 2)
    payload = {
        "schema": "outfit-dedup-cache.v1",
        "generated_at": _now_iso(),
        "index_generated_at": idx_gen,
        "thresholds": {
            "full_dhash_max": DEDUP_FULL_DHASH_MAX,
            "torso_dhash_max": DEDUP_TORSO_DHASH_MAX,
            "combined_sim_min": DEDUP_COMBINED_SIM_MIN,
            "cross_creator_dhash_max": DEDUP_CROSS_CREATOR_DHASH_MAX,
        },
        "stats": {
            "raw_frames": len(items),
            "signatures_computed": len(sigs_by_rel),
            "canonical_outfits": len(surviving_clusters),
            "dedup_removed_count": max(0, len(items) - len(surviving_clusters)),
            "same_creator_removed": same_creator_removed,
            "cross_creator_removed": cross_creator_removed,
            "creators_total": len(by_creator),
            "numeric_handles_resolved": numeric_resolved,
            "elapsed_s": elapsed,
        },
        "display_handles": disp_map,
        "entries": entries,
    }
    _write_json_atomic(cache_path, payload)
    with _CACHE_LOCK:
        _DEDUP_CACHE.update(mtime=-1.0, path="", data=None)
    if verbose:
        st = payload["stats"]
        print(
            f"[outfit_dedup] DONE raw={st['raw_frames']} -> canonical={st['canonical_outfits']} "
            f"(removed={st['dedup_removed_count']}: same_creator={st['same_creator_removed']}, "
            f"cross_creator={st['cross_creator_removed']}) numeric_resolved={numeric_resolved} elapsed={elapsed}s",
            flush=True,
        )
    return payload


def _load_dedup_cache(cache_path: Path, index_generated_at: str) -> dict[str, Any] | None:
    p_str = str(cache_path)
    try:
        mtime = cache_path.stat().st_mtime
    except OSError:
        return None
    data: dict[str, Any] | None = None
    with _CACHE_LOCK:
        if _DEDUP_CACHE["data"] is not None and _DEDUP_CACHE["path"] == p_str and _DEDUP_CACHE["mtime"] == mtime:
            data = _DEDUP_CACHE["data"]
    if data is None:
        loaded = _read_json(cache_path, None)
        if not isinstance(loaded, dict):
            return None
        with _CACHE_LOCK:
            _DEDUP_CACHE.update(mtime=mtime, path=p_str, data=loaded)
        data = loaded
    cache_gen = str(data.get("index_generated_at") or "")
    if index_generated_at and cache_gen and cache_gen != index_generated_at:
        return None
    return data


def _mode_quality_boost(item: dict[str, Any], mode: str) -> float:
    front = float(item.get("front_score") or 0.0)
    if mode == "hair":
        det = float(item.get("det_score") or 0.0)
        yaw_s = 1.0 - min(abs(float(item.get("yaw") or 0.0)), YAW_MAX_DEG) / YAW_MAX_DEG
        return 0.55 * front + 0.25 * det + 0.20 * yaw_s
    fb = float(item.get("face_bottom_frac") or 0.42)
    torso = 1.0 if 0.28 <= fb <= 0.52 else 0.75
    return 0.80 * front + 0.20 * torso


def _market_lift_score(item: dict[str, Any], mode: str) -> float:
    views = max(0, int(item.get("views") or 0))
    ox = max(0.0, float(item.get("outlier_x") or 0.0))
    view_norm = min(1.0, math.log1p(views) / 16.0)
    ox_norm = min(1.0, math.log1p(ox) / 3.5)
    q_s = _mode_quality_boost(item, mode)
    return 0.42 * q_s + 0.33 * ox_norm + 0.25 * view_norm


def query_market_frames(
    model_id: str = "M1",
    mode: str = "outfit",
    scope: str = "all",
    q: str = "",
    limit: int = 60,
    offset: int = 0,
    dedup: bool = True,
    diverse: bool = True,
    creator: str = "",
    persona: str = "",
    *,
    index_path: Path = INDEX_PATH,
    state_dir: Path = STATE,
    dedup_cache_path: Path | None = None,
) -> dict[str, Any]:
    """Query indexed front-facing whole-market frames with visual dedup & fair all-models wave interleaving.

    NEVER locks out the rest of the market when scope="all":
      - Girls similar to model_id (similarity >= 0.55) come FIRST
      - Followed by the entire rest of the market via round-robin Wave 1, Wave 2, ...
    """
    mode_norm = str(mode or "outfit").strip().lower()
    if mode_norm not in ("outfit", "hair", "birth"):
        mode_norm = "outfit"
    scope_norm = str(scope or "all").strip().lower()
    if scope_norm not in ("all", "similar", "outliers"):
        scope_norm = "all"
    limit_n = max(1, min(int(limit or 60), 200))
    offset_n = max(0, int(offset or 0))
    q_norm = str(q or "").strip().lower()
    creator_norm = str(creator or "").strip().lstrip("@").lower()
    # realpersona-1210: real-world Persona filter & creator metadata
    persona_norm = str(persona or "").strip().lower()
    rp_by_h: dict[str, dict[str, Any]] = {}
    try:
        import real_personas as _RP
        rp_by_h = _RP.all_creator_personas(state_dir=state_dir)
        if persona_norm == "target":
            persona_norm = str(_RP.get_model_target_persona(model_id, state_dir=state_dir).get("primary") or "")
    except Exception:
        rp_by_h = {}
    def _rp_for(h_raw_s: str, d_s: str) -> dict[str, Any]:
        return rp_by_h.get(d_s.lower()) or rp_by_h.get(h_raw_s.strip().lstrip("@").lower()) or {}
    dedup_on = bool(dedup)
    diverse_on = bool(diverse)

    data, _ = _load_index(index_path)
    raw_items = [r for r in (data.get("items") or []) if isinstance(r, dict)]
    idx_gen = str(data.get("generated_at") or "")
    sim_map = creator_similarity_map(model_id, state_dir=state_dir)

    resolved_cache_path = (
        dedup_cache_path
        if dedup_cache_path is not None
        else (DEDUP_CACHE_PATH if state_dir == STATE else state_dir / "outfit_dedup_cache.json")
    )
    dedup_cache = _load_dedup_cache(resolved_cache_path, idx_gen)
    dedup_entries = (dedup_cache or {}).get("entries") or {}
    disp_map = (dedup_cache or {}).get("display_handles") or {}

    # Single pass over all raw items to compute creator directory & annotated records
    # Record tuple: (raw, sim, lift, display_handle, is_canonical, cluster_id, dup_count, dup_codes)
    creators_agg: dict[str, dict[str, Any]] = {}
    all_records: list[tuple[dict[str, Any], float, float, str, bool, str, int, list[str]]] = []

    for raw in raw_items:
        h_raw = str(raw.get("handle") or "")
        h_key = h_raw.strip().lstrip("@").lower()
        rel = str(raw.get("frame_rel") or "")
        code_s = str(raw.get("code") or "")
        ent = dedup_entries.get(rel) if isinstance(dedup_entries, dict) else None

        d_handle = str((ent or {}).get("display_handle") or disp_map.get(h_raw) or h_raw).strip().lstrip("@") or h_raw
        d_key = d_handle.lower()

        sim = float(sim_map.get(h_key, 0.0))
        if sim == 0.0 and d_key and d_key != h_key:
            sim = float(sim_map.get(d_key, 0.0))
        lift = _market_lift_score(raw, mode_norm)

        if isinstance(ent, dict):
            is_canon_cached = bool(ent.get("is_canonical", True))
            cluster_id = str(ent.get("outfit_cluster_id") or "")
            cached_dup_count = max(1, int(ent.get("duplicate_count") or 1))
            cached_dup_codes = list(ent.get("duplicate_codes") or ([code_s] if code_s else []))
        else:
            is_canon_cached = True
            cluster_id = ""
            cached_dup_count = 1
            cached_dup_codes = [code_s] if code_s else []

        # Aggregate creator directory (always reflects full index so selector lists all models)
        c_rec = creators_agg.get(h_key)
        if c_rec is None:
            c_rec = {
                "handle": h_raw,
                "display_handle": d_handle,
                "distinct_outfits": 0,
                "raw_reels": 0,
                "similarity": round(sim, 4),
                "similar": bool(sim >= SIMILAR_THRESHOLD),
                "sample_media_url": _media_url("comp", rel),
                "_best_score": -1.0,
            }
            creators_agg[h_key] = c_rec
        c_rec["raw_reels"] += 1
        if is_canon_cached:
            c_rec["distinct_outfits"] += 1
        cand_score = (2.0 if is_canon_cached else 0.0) + lift
        if cand_score > c_rec["_best_score"]:
            c_rec["_best_score"] = cand_score
            c_rec["sample_media_url"] = _media_url("comp", rel)

        all_records.append(
            (
                raw,
                sim,
                lift,
                d_handle,
                is_canon_cached if dedup_on else True,
                cluster_id,
                cached_dup_count if dedup_on else 1,
                cached_dup_codes if dedup_on else ([code_s] if code_s else []),
            )
        )

    creators_list: list[dict[str, Any]] = []
    for c_rec in creators_agg.values():
        _cp = _rp_for(c_rec["handle"], c_rec["display_handle"])
        creators_list.append(
            {
                "handle": c_rec["handle"],
                "display_handle": c_rec["display_handle"],
                "distinct_outfits": int(c_rec["distinct_outfits"]),
                "raw_reels": int(c_rec["raw_reels"]),
                "similarity": float(c_rec["similarity"]),
                "similar": bool(c_rec["similar"]),
                "sample_media_url": c_rec["sample_media_url"],
                "real_persona": _cp.get("primary_persona") or "",
                "real_persona_label": _cp.get("primary_label") or "",
                "real_persona_short": _cp.get("primary_short") or "",
                "polish": _cp.get("polish") or "",
                "polish_label": _cp.get("polish_label") or "",
                "fashion_summary": _cp.get("fashion_summary") or "",
                "hair_summary": _cp.get("hair_summary") or "",
                "feeling_summary": _cp.get("feeling_summary") or "",
            }
        )
    creators_list.sort(
        key=lambda c: (
            0 if c["similar"] else 1,
            -c["similarity"] if c["similar"] else 0.0,
            -c["distinct_outfits"],
            -c["raw_reels"],
            c["display_handle"].lower(),
        )
    )
    unique_creators_total = len(creators_list)

    # Apply q and creator filters
    filtered_raw: list[tuple[dict[str, Any], float, float, str, bool, str, int, list[str]]] = []
    for rec in all_records:
        raw, sim, lift, d_handle, is_canon, cluster_id, dup_n, dup_codes = rec
        h_key = str(raw.get("handle") or "").strip().lstrip("@").lower()
        d_key = d_handle.lower()
        if creator_norm and creator_norm not in (h_key, d_key):
            continue
        if persona_norm:
            _cp_f = _rp_for(h_key, d_key)
            if _cp_f.get("primary_persona") != persona_norm and persona_norm not in (_cp_f.get("secondary_personas") or []):
                continue
        if q_norm:
            hay = " ".join(
                [
                    str(raw.get("handle") or ""),
                    d_handle,
                    str(raw.get("code") or ""),
                    str(raw.get("vertical") or ""),
                    " ".join(str(v) for v in (raw.get("verticals") or [])),
                    str(raw.get("caption") or ""),
                ]
            ).lower()
            if q_norm not in hay:
                continue
        filtered_raw.append(rec)

    similar_count = sum(1 for r in filtered_raw if r[1] >= SIMILAR_THRESHOLD and (r[4] if dedup_on else True))

    if scope_norm == "similar":
        scope_raw = [r for r in filtered_raw if r[1] >= SIMILAR_THRESHOLD]
    else:
        scope_raw = filtered_raw

    raw_total = len(scope_raw)
    if dedup_on:
        working = [r for r in scope_raw if r[4]]
        dedup_removed_count = max(0, raw_total - len(working))
    else:
        working = list(scope_raw)
        dedup_removed_count = 0

    unique_creators_in_scope = len({str(r[0].get("handle") or "").strip().lstrip("@").lower() for r in working})

    def _flat_sort(recs: list[tuple[dict[str, Any], float, float, str, bool, str, int, list[str]]]) -> list[tuple[dict[str, Any], float, float, str, bool, str, int, list[str]]]:
        if scope_norm == "similar":
            return sorted(recs, key=lambda t: (-t[1], -t[2], -int(t[0].get("views") or 0), t[0].get("code") or ""))
        if scope_norm == "outliers":
            return sorted(
                recs,
                key=lambda t: (
                    -(float(t[0].get("outlier_x") or 0.0)),
                    -(int(t[0].get("views") or 0)),
                    -t[2],
                    t[0].get("code") or "",
                ),
            )
        return sorted(
            recs,
            key=lambda t: (
                0 if t[1] >= SIMILAR_THRESHOLD else 1,
                -(round(t[1], 2) * 0.65 + t[2] * 0.35) if t[1] >= SIMILAR_THRESHOLD else -t[2],
                -int(t[0].get("views") or 0),
                -float(t[0].get("front_score") or 0.0),
                t[0].get("code") or "",
            ),
        )

    if creator_norm or not diverse_on:
        ordered = _flat_sort(working)
    else:
        # Group by creator handle and sort each creator's outfits best-first
        grouped: dict[str, list[tuple[dict[str, Any], float, float, str, bool, str, int, list[str]]]] = {}
        for r in working:
            hk = str(r[0].get("handle") or "").strip().lstrip("@").lower()
            grouped.setdefault(hk, []).append(r)

        for hk, lst in grouped.items():
            if scope_norm == "outliers":
                lst.sort(
                    key=lambda t: (
                        -(float(t[0].get("outlier_x") or 0.0)),
                        -(int(t[0].get("views") or 0)),
                        -t[2],
                        -float(t[0].get("front_score") or 0.0),
                        t[0].get("code") or "",
                    )
                )
            else:
                lst.sort(
                    key=lambda t: (
                        -t[2],
                        -(int(t[0].get("views") or 0)),
                        -float(t[0].get("front_score") or 0.0),
                        t[0].get("code") or "",
                    )
                )

        # Order creators per scope, then emit Round-Robin Wave 1, Wave 2, ...
        creator_keys = list(grouped.keys())
        if scope_norm == "outliers":
            creator_keys.sort(
                key=lambda hk: (
                    -(float(grouped[hk][0][0].get("outlier_x") or 0.0)),
                    -(int(grouped[hk][0][0].get("views") or 0)),
                    -grouped[hk][0][2],
                    hk,
                )
            )
        elif scope_norm == "similar":
            creator_keys.sort(
                key=lambda hk: (
                    -grouped[hk][0][1],
                    -grouped[hk][0][2],
                    -(int(grouped[hk][0][0].get("views") or 0)),
                    hk,
                )
            )
        else:
            creator_keys.sort(
                key=lambda hk: (
                    0 if grouped[hk][0][1] >= SIMILAR_THRESHOLD else 1,
                    -(round(grouped[hk][0][1], 2) * 0.65 + grouped[hk][0][2] * 0.35)
                    if grouped[hk][0][1] >= SIMILAR_THRESHOLD
                    else -grouped[hk][0][2],
                    -(int(grouped[hk][0][0].get("views") or 0)),
                    hk,
                )
            )

        ordered_groups = [grouped[hk] for hk in creator_keys]
        max_len = max((len(g) for g in ordered_groups), default=0)
        ordered = []
        for wave in range(max_len):
            for g in ordered_groups:
                if wave < len(g):
                    ordered.append(g[wave])

    rec_pool = sorted(
        working,
        key=lambda t: (
            0 if t[1] >= SIMILAR_THRESHOLD else 1,
            -(t[1] * 0.58 + t[2] * 0.42),
            -float(t[0].get("front_score") or 0.0),
        ),
    )
    recommended: list[dict[str, Any]] = []
    rec_rels: set[str] = set()
    seen_handles: set[str] = set()
    for raw, sim, _, d_handle, _, cluster_id, dup_n, dup_codes in rec_pool:
        h = str(raw.get("handle") or "").lower()
        if h in seen_handles:
            continue
        seen_handles.add(h)
        rec_rels.add(str(raw.get("frame_rel") or ""))
        recommended.append(
            _format_frame_item(
                raw,
                sim,
                recommended=True,
                display_handle=d_handle,
                outfit_cluster_id=cluster_id,
                duplicate_count=dup_n,
                duplicate_codes=dup_codes,
            )
        )
        if len(recommended) >= 6:
            break
    if len(recommended) < 6:
        for raw, sim, _, d_handle, _, cluster_id, dup_n, dup_codes in rec_pool:
            rel = str(raw.get("frame_rel") or "")
            if rel in rec_rels:
                continue
            rec_rels.add(rel)
            recommended.append(
                _format_frame_item(
                    raw,
                    sim,
                    recommended=True,
                    display_handle=d_handle,
                    outfit_cluster_id=cluster_id,
                    duplicate_count=dup_n,
                    duplicate_codes=dup_codes,
                )
            )
            if len(recommended) >= 6:
                break

    page = ordered[offset_n : offset_n + limit_n]
    items_out = [
        _format_frame_item(
            raw,
            sim,
            recommended=(str(raw.get("frame_rel") or "") in rec_rels),
            display_handle=d_handle,
            outfit_cluster_id=cluster_id,
            duplicate_count=dup_n,
            duplicate_codes=dup_codes,
        )
        for raw, sim, _, d_handle, _, cluster_id, dup_n, dup_codes in page
    ]

    for _arr in (recommended, items_out):
        for _it in _arr:
            _cp_i = _rp_for(str(_it.get("handle") or ""), str(_it.get("display_handle") or ""))
            _it["real_persona"] = _cp_i.get("primary_persona") or ""
            _it["real_persona_label"] = _cp_i.get("primary_label") or ""
            _it["real_persona_short"] = _cp_i.get("primary_short") or ""
            _it["polish"] = _cp_i.get("polish") or ""
            _it["polish_label"] = _cp_i.get("polish_label") or ""
            _it["fashion_summary"] = _cp_i.get("fashion_summary") or ""
            _it["hair_summary"] = _cp_i.get("hair_summary") or ""
            _it["feeling_summary"] = _cp_i.get("feeling_summary") or ""
    return {
        "ok": True,
        "model_id": model_id,
        "mode": mode_norm,
        "scope": scope_norm,
        "active_persona": persona_norm,
        "q": q,
        "limit": limit_n,
        "offset": offset_n,
        "total": len(ordered),
        "raw_total": raw_total,
        "dedup_removed_count": dedup_removed_count,
        "dedup_enabled": dedup_on,
        "diverse_enabled": diverse_on,
        "active_creator": creator_norm,
        "unique_creators_total": unique_creators_total,
        "unique_creators_in_scope": unique_creators_in_scope,
        "similar_count": similar_count,
        "indexed_reels": int((data.get("stats") or {}).get("reels_scanned") or len(raw_items)),
        "creators": creators_list,
        "recommended": recommended,
        "items": items_out,
    }


def _build_vertical_code_map(state_dir: Path = STATE) -> dict[str, set[str]]:
    """Build normalized vertical_key (upper/lower/slug) -> set of member Reel codes."""
    now = time.time()
    cache_key = str(state_dir)
    with _CACHE_LOCK:
        if _VERT_CACHE["map"] is not None and _VERT_CACHE.get("dir") == cache_key and (now - _VERT_CACHE["at"]) < _CACHE_TTL:
            return _VERT_CACHE["map"]

    vmap: dict[str, set[str]] = {}

    def link(key: Any, code: Any) -> None:
        if not key or not code:
            return
        k_raw = str(key).strip()
        c = str(code).strip()
        if not k_raw or not c:
            return
        vmap.setdefault(k_raw.upper(), set()).add(c)
        nk = _norm_vid(k_raw)
        if nk:
            vmap.setdefault(nk.upper(), set()).add(c)

    vj = _read_json(state_dir / "verticals.json", {})
    pile_to_vid: dict[str, str] = {}
    for vid, vd in (vj.get("approved") or {}).items():
        if not isinstance(vd, dict):
            continue
        pile = str(vd.get("from_pile") or "").strip().lower()
        if pile:
            pile_to_vid[pile] = vid
        fmt = str(vd.get("format") or "").strip().lower()
        des = str(vd.get("desire") or "").strip().lower()
        if fmt and des:
            pile_to_vid[f"{fmt}|{des}"] = vid

    rl = _read_json(state_dir / "reel_labels.json", {})
    for code, r in (rl.get("labels") or {}).items():
        if not isinstance(r, dict):
            continue
        if r.get("vertical"):
            link(r["vertical"], code)
        if r.get("cluster_guess"):
            link(r["cluster_guess"], code)
        fmt = str(r.get("format_closed") or r.get("format") or "").strip().lower()
        des = str(r.get("desire") or "").strip().lower()
        if fmt and des:
            pile = f"{fmt}|{des}"
            link(pile, code)
            if pile in pile_to_vid:
                link(pile_to_vid[pile], code)

    ss = _read_json(state_dir / "source_supply.json", {})
    for cid, cdata in (ss.get("clusters") or {}).items():
        if not isinstance(cdata, dict):
            continue
        for code in cdata.get("usable_ids") or []:
            link(cid, code)
        for code in (cdata.get("uses") or {}).keys():
            link(cid, code)

    svf = _read_json(state_dir / "source_video_fit.json", {})
    for code, r in (svf.get("records") or {}).items():
        if not isinstance(r, dict):
            continue
        for cid, sc in (r.get("fits") or {}).items():
            if isinstance(sc, (int, float)) and sc >= 60:
                link(cid, code)

    sc = _read_json(state_dir / "source_clusters.json", {})
    for cid, d in (sc.get("discovered") or {}).items():
        if not isinstance(d, dict):
            continue
        for ex in d.get("examples") or []:
            if isinstance(ex, dict) and ex.get("code"):
                link(cid, ex["code"])
                if d.get("name"):
                    link(d["name"], ex["code"])
                if d.get("key"):
                    link(d["key"], ex["code"])

    ms = _read_json(state_dir / "market_space.json", {})
    for gid, grp in ((ms.get("reel") or {}).get("groups") or {}).items():
        if not isinstance(grp, dict):
            continue
        parent = grp.get("parent")
        for code in grp.get("members") or []:
            link(gid, code)
            if parent:
                link(parent, code)
            for al in grp.get("aliases") or []:
                link(al, code)

    msr = _read_json(state_dir / "market_space_report.json", {})
    for row in msr.get("clusters") or []:
        if not isinstance(row, dict):
            continue
        cid = str(row.get("cluster") or "").strip().upper()
        gid = str(row.get("group") or "").strip().upper()
        if cid and gid:
            g_codes = set(vmap.get(gid) or ())
            c_codes = set(vmap.get(cid) or ())
            if g_codes:
                vmap.setdefault(cid, set()).update(g_codes)
            if c_codes:
                vmap.setdefault(gid, set()).update(c_codes)

    with _CACHE_LOCK:
        _VERT_CACHE.update(at=now, dir=cache_key, map=vmap)
    return vmap


def vertical_top_frames(
    vertical_key: str,
    limit: int = 3,
    *,
    index_path: Path = INDEX_PATH,
    state_dir: Path = STATE,
) -> list[dict[str, Any]]:
    """Return up to `limit` front-facing winning Reel frames for a Stage A vertical."""
    if not vertical_key:
        return []
    lim = max(1, min(int(limit or 3), 24))
    data, _ = _load_index(index_path)
    items = data.get("items") or []
    if not items:
        return []

    vmap = _build_vertical_code_map(state_dir)
    key_raw = str(vertical_key).strip().upper()
    key_norm = _norm_vid(vertical_key).upper()

    candidate_codes: set[str] = set()
    if key_raw in vmap:
        candidate_codes.update(vmap[key_raw])
    if key_norm and key_norm in vmap:
        candidate_codes.update(vmap[key_norm])

    matches: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        code = str(it.get("code") or "")
        verts_u = {str(v).upper() for v in (it.get("verticals") or [])}
        if it.get("vertical"):
            verts_u.add(str(it["vertical"]).upper())
        if (code in candidate_codes) or (key_raw in verts_u) or (key_norm and key_norm in verts_u):
            matches.append(it)

    matches.sort(
        key=lambda x: (
            -(float(x.get("outlier_x") or 0.0)),
            -(int(x.get("views") or 0)),
            -(float(x.get("front_score") or 0.0)),
            str(x.get("code") or ""),
        )
    )

    out: list[dict[str, Any]] = []
    used_codes: set[str] = set()
    seen_handles: set[str] = set()
    for it in matches:
        h = str(it.get("handle") or "").lower()
        if h in seen_handles:
            continue
        seen_handles.add(h)
        used_codes.add(str(it.get("code") or ""))
        rel = str(it.get("frame_rel") or "")
        out.append(
            {
                "handle": str(it.get("handle") or ""),
                "code": str(it.get("code") or ""),
                "frame_rel": rel,
                "media_url": _media_url("comp", rel),
                "views": int(it.get("views") or 0),
                "likes": int(it.get("likes") or 0),
                "outlier_x": float(it.get("outlier_x") or 0.0),
                "vertical": key_norm or str(it.get("vertical") or ""),
                "front_score": float(it.get("front_score") or 0.0),
                "yaw": float(it.get("yaw") or 0.0),
                "det_score": float(it.get("det_score") or 0.0),
                "width": int(it.get("width") or 0),
                "height": int(it.get("height") or 0),
                "hair_crop_box": list(it.get("hair_crop_box") or []),
            }
        )
        if len(out) >= lim:
            break

    if len(out) < lim:
        for it in matches:
            code = str(it.get("code") or "")
            if code in used_codes:
                continue
            used_codes.add(code)
            rel = str(it.get("frame_rel") or "")
            out.append(
                {
                    "handle": str(it.get("handle") or ""),
                    "code": code,
                    "frame_rel": rel,
                    "media_url": _media_url("comp", rel),
                    "views": int(it.get("views") or 0),
                    "likes": int(it.get("likes") or 0),
                    "outlier_x": float(it.get("outlier_x") or 0.0),
                    "vertical": key_norm or str(it.get("vertical") or ""),
                    "front_score": float(it.get("front_score") or 0.0),
                    "yaw": float(it.get("yaw") or 0.0),
                    "det_score": float(it.get("det_score") or 0.0),
                    "width": int(it.get("width") or 0),
                    "height": int(it.get("height") or 0),
                    "hair_crop_box": list(it.get("hair_crop_box") or []),
                }
            )
            if len(out) >= lim:
                break

    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Index front-facing market frames on CPU (InsightFace buffalo_l).")
    ap.add_argument("--limit", type=int, default=None, help="Process at most N unprocessed Reels")
    ap.add_argument("--workers", type=int, default=3, help="Parallel worker processes (default 3)")
    ap.add_argument("--threads", type=int, default=2, help="ONNX intra-op threads per worker (default 2)")
    ap.add_argument("--checkpoint", type=int, default=250, help="Checkpoint interval in Reels (default 250)")
    ap.add_argument("--fresh", action="store_true", help="Ignore existing checkpoint and rebuild from scratch")
    ap.add_argument("--build-dedup", action="store_true", help="Build visual outfit deduplication cache only")
    ap.add_argument("--quiet", action="store_true", help="Suppress progress output")
    args = ap.parse_args(argv)
    if args.build_dedup:
        build_outfit_dedup_cache(workers=max(1, args.workers), verbose=not args.quiet)
        return 0
    run_index(
        workers=max(1, args.workers),
        threads_per_worker=max(1, args.threads),
        checkpoint_every=max(1, args.checkpoint),
        limit=args.limit,
        resume=not args.fresh,
        verbose=not args.quiet,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
