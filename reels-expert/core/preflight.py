"""preflight (Market Machine Plan 5): the pre-flight score, in SHADOW (gates nothing).

A logistic regression on Reel fingerprints (core/fingerprints: picture + text, the map's own combined vector) predicts the odds a Reel
becomes an outlier (x >= 3 vs her own median). Accuracy is 5-fold held-out AUC on market Reels, reported with the base rate; under
MIN_TRAIN scored Reels it refuses (None). score_video(path) scores a new video: 6 frames (ffmpeg) -> picture vector -> odds (text half
empty until a read exists). Turning it into a gate on posting slots is a rule change for Vincent, after he has seen it calibrated.
Owner of state/fingerprints/preflight.json + preflight.npz. Runs from .venv-embed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FINGERPRINTS_STATE_DIR") or ROOT / "state")
MIN_TRAIN, OUTLIER = 300, 3.0
DATA_HOOK = VIDEO_HOOK = None   # tests


def _dir() -> Path:
    return STATE / "fingerprints"


def _data():
    if DATA_HOOK:
        return DATA_HOOK()
    import fingerprints as FP
    import market_space as MS
    src = FP._sources(fresh=True)
    reels = src["sourcing"].get("reels") or {}
    st = FP._load_store()["vec"]
    ids, rows, ys, groups = [], [], [], []
    for c, v in st.items():
        r = reels.get(c) or {}
        x = r.get("x")
        vec = MS._combine(v.get("img"), v.get("txt"))
        if x is None or vec is None:
            continue
        ids.append(c); rows.append(vec); ys.append(1 if float(x) >= OUTLIER else 0)
        groups.append(str(r.get("creator") or r.get("handle") or r.get("username") or c))
    if not rows:
        return [], np.zeros((0, 1), np.float32), np.zeros(0, int), []
    d = max(len(r) for r in rows)
    return ids, np.stack([np.pad(r, (0, d - len(r))) for r in rows]), np.asarray(ys), groups


def train() -> dict:
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold, StratifiedKFold, cross_val_predict
    from sklearn.metrics import roc_auc_score
    raw = _data()
    if len(raw) == 4:
        ids, X, y, groups = raw
    else:
        ids, X, y = raw
        groups = list(ids)
    n, pos = len(ids), int(np.sum(y)) if len(ids) else 0
    if n < MIN_TRAIN or pos < 20 or pos == n:
        return {"model": None, "why": f"needs {MIN_TRAIN}+ scored Reels with 20+ outliers (has {n}, {pos} outliers)"}
    clf = LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000)
    p = cross_val_predict(clf, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=0), method="predict_proba")[:, 1]
    auc = round(float(roc_auc_score(y, p)), 3)
    group_auc = None
    uniq_g = len(set(groups))
    if uniq_g >= 5:
        pg = cross_val_predict(clf, X, y, groups=groups, cv=GroupKFold(5), method="predict_proba")[:, 1]
        group_auc = round(float(roc_auc_score(y, pg)), 3)
    clf.fit(X, y)
    _dir().mkdir(parents=True, exist_ok=True)
    np.savez(_dir() / "preflight.npz", coef=clf.coef_[0].astype(np.float32), intercept=np.float32(clf.intercept_[0]))
    meta = {"model": "logreg-v1", "n": n, "outliers": pos, "base_rate": round(pos / n, 3), "auc": auc,
            "group_auc": group_auc, "creators": uniq_g, "gates": False,
            "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "note": "held-out 5-fold AUC (random) + GroupKFold by creator (honest unseen-creator AUC); shadow only"}
    (_dir() / "preflight.json").write_text(json.dumps(meta), encoding="utf-8")
    return meta


def predict(vec) -> float | None:
    try:
        z = np.load(_dir() / "preflight.npz")
    except OSError:
        return None
    v = np.asarray(vec, np.float32)
    coef = z["coef"]
    if len(v) < len(coef):
        v = np.pad(v, (0, len(coef) - len(v)))
    s = float(v[:len(coef)] @ coef + float(z["intercept"]))
    return round(1.0 / (1.0 + np.exp(-s)), 3)


def _video_vec(path: str):
    if VIDEO_HOOK:
        return VIDEO_HOOK(path)
    import fingerprints as FP
    import market_space as MS
    tmp = Path(tempfile.mkdtemp(prefix="pfv-"))
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "fps=1/2,scale=-2:384", "-frames:v", "6", str(tmp / "f%02d.jpg")],
                       check=True, timeout=120)
        frames = sorted(str(p) for p in tmp.glob("f*.jpg"))
        if not frames:
            return None
        img = FP._unit(FP.embed_images(frames).mean(axis=0))
        return MS._combine(img, None)
    finally:
        for p in tmp.glob("*"):
            p.unlink()
        tmp.rmdir()


def score_video(path: str) -> dict | None:
    v = _video_vec(path)
    if v is None:
        return None
    p = predict(v)
    return None if p is None else {"p_outlier": p, "gates": False}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "train":
        print(json.dumps(train()))
    elif len(sys.argv) > 2 and sys.argv[1] == "video":
        print(json.dumps(score_video(sys.argv[2])))
