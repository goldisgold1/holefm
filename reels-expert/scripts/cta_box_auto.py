#!/home/admin/reels-expert/.venv/bin/python
"""Auto-compute face-safe CTA link sticker bounding box ({x, y, w, h} normalized 0..1).

Finds Scarlett's face via OpenCV Haar cascade (frontal + profile), then scores candidate
sticker zones (lower-left, lower-center, lower-right, upper-left, upper-right) that NEVER
intersect the face box + 18% safety margin, picking the cleanest (lowest edge variance) spot.

All returned boxes are strictly clamped to the Instagram Story safe zone:
  x in [0.18..0.82], x + w <= 0.82, y >= 0.16, y + h <= 0.86 (NEVER top header 0.02..0.06).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

IG_SAFE_X_MIN = 0.18
IG_SAFE_X_MAX = 0.82
IG_SAFE_Y_MIN = 0.16
IG_SAFE_Y_MAX = 0.86
DEFAULT_SAFE_BOX = {"x": 0.25, "y": 0.75, "w": 0.50, "h": 0.08}


def clamp_cta_box(box: dict | None) -> dict:
    """Strictly clamp a normalized {x, y, w, h} CTA box into IG safe zone.

    Guarantees:
      0.18 <= x <= 0.82, x + w <= 0.82, y >= 0.16, y + h <= 0.86.
    Extra metadata keys (zone, faces, method, etc.) are preserved.
    """
    extra = {}
    if isinstance(box, dict):
        extra = {k: v for k, v in box.items() if k not in ("x", "y", "w", "h")}
        try:
            x = float(box["x"])
            y = float(box["y"])
            w = float(box["w"])
            h = float(box["h"])
        except (KeyError, TypeError, ValueError):
            x, y, w, h = DEFAULT_SAFE_BOX["x"], DEFAULT_SAFE_BOX["y"], DEFAULT_SAFE_BOX["w"], DEFAULT_SAFE_BOX["h"]
    else:
        x, y, w, h = DEFAULT_SAFE_BOX["x"], DEFAULT_SAFE_BOX["y"], DEFAULT_SAFE_BOX["w"], DEFAULT_SAFE_BOX["h"]

    max_w = IG_SAFE_X_MAX - IG_SAFE_X_MIN
    max_h = IG_SAFE_Y_MAX - IG_SAFE_Y_MIN
    w = max(0.10, min(w, min(0.55, max_w)))
    h = max(0.05, min(h, min(0.16, max_h)))
    x = max(IG_SAFE_X_MIN, min(x, IG_SAFE_X_MAX - w))
    # Top-header collisions (y < 0.16) relocate down to lower safe zone rather than hugging the top edge
    if y < IG_SAFE_Y_MIN:
        y = DEFAULT_SAFE_BOX["y"]
    y = max(IG_SAFE_Y_MIN, min(y, IG_SAFE_Y_MAX - h))
    return {"x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": round(h, 3), **extra}


def _detect_faces(gray: np.ndarray) -> list[tuple[float, float, float, float]]:
    h, w = gray.shape[:2]
    boxes = []
    for xml in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        p = Path(cv2.data.haarcascades) / xml
        if not p.exists():
            continue
        clf = cv2.CascadeClassifier(str(p))
        det = clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(int(min(w, h) * 0.08), int(min(w, h) * 0.08)))
        for (fx, fy, fw, fh) in det:
            boxes.append((fx / w, fy / h, fw / w, fh / h))
    return boxes


def _intersects(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.18) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw < bx - pad or ax > bx + bw + pad or ay + ah < by - pad or ay > by + bh + pad)


def compute_cta_box(img_path: str | Path) -> dict:
    img = cv2.imread(str(img_path))
    if img is None:
        return clamp_cta_box({"x": 0.25, "y": 0.74, "w": 0.50, "h": 0.08, "zone": "fallback_unreadable", "method": "fallback_unreadable"})
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    faces = _detect_faces(gray)

    # Candidate sticker boxes (x, y, w, h) normalized — ALL strictly inside IG safe area:
    # x in [0.18..0.82], x + w <= 0.82, y >= 0.16, y + h <= 0.86
    candidates = [
        (0.25, 0.75, 0.50, 0.08, "lower_center"),
        (0.18, 0.75, 0.42, 0.08, "lower_left"),
        (0.40, 0.75, 0.42, 0.08, "lower_right"),
        (0.25, 0.68, 0.50, 0.08, "mid_lower_center"),
        (0.18, 0.20, 0.42, 0.08, "upper_left"),
        (0.40, 0.20, 0.42, 0.08, "upper_right"),
        (0.25, 0.18, 0.50, 0.08, "upper_center"),
    ]

    edges = cv2.Canny(gray, 60, 150)
    scored = []
    for (cx, cy, cw, ch, name) in candidates:
        if any(_intersects((cx, cy, cw, ch), fb, pad=0.18) for fb in faces):
            continue
        x0, y0 = int(cx * w), int(cy * h)
        x1, y1 = min(w, int((cx + cw) * w)), min(h, int((cy + ch) * h))
        patch = edges[y0:y1, x0:x1]
        clutter = float(patch.mean()) if patch.size else 999.0
        # Slight preference for lower-third spots (natural IG thumb tap zone)
        bonus = 0.0 if "lower" in name else 12.0
        scored.append((clutter + bonus, cx, cy, cw, ch, name))

    if scored:
        scored.sort(key=lambda r: r[0])
        _, bx, by, bw, bh, name = scored[0]
        return clamp_cta_box({"x": round(bx, 3), "y": round(by, 3), "w": round(bw, 3), "h": round(bh, 3), "zone": name, "faces": len(faces), "method": "cta_box_auto"})
    return clamp_cta_box({"x": 0.25, "y": 0.76, "w": 0.50, "h": 0.08, "zone": "fallback_lower", "faces": len(faces), "method": "cta_box_auto"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    args = ap.parse_args()
    out = {p: compute_cta_box(p) for p in args.images}
    print(json.dumps(out, indent=2))
