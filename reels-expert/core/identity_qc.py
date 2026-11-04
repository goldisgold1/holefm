"""
Identity QC gate (Stage 0 hard stop). Two layers:
  1. face-embedding similarity vs her identity set  -> objective score (this module)
  2. Codex vision sanity check                        -> done by the /recreate command at runtime

This module implements the embedding layer with graceful degradation:
  - If a face-embedding backend is available (insightface OR face_recognition), it computes
    cosine similarity of the candidate against every image in the identity set and returns the
    best/mean score.
  - If no backend is installed, it returns {backend: None} and flags needs_vision=True so the
    orchestrator falls back to Codex-vision-only judgment (and can prompt to install a backend).
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def _list_identity_images(identity_dir: str) -> list[Path]:
    d = Path(identity_dir)
    if not d.exists():
        return []
    return [p for p in d.iterdir() if p.suffix.lower() in IMG_EXT]


# ---- backend detection ----
def _load_backend():
    try:
        import insightface  # type: ignore
        from insightface.app import FaceAnalysis  # type: ignore
        app = FaceAnalysis(name="buffalo_l")
        app.prepare(ctx_id=-1, det_size=(640, 640))
        return ("insightface", app)
    except Exception:
        pass
    try:
        import face_recognition  # type: ignore
        return ("face_recognition", face_recognition)
    except Exception:
        pass
    return (None, None)


def _embed(backend, obj, path: Path):
    import numpy as np  # noqa
    if backend == "insightface":
        import cv2  # type: ignore
        img = cv2.imread(str(path))
        faces = obj.get(img)
        if not faces:
            return None
        return faces[0].normed_embedding
    if backend == "face_recognition":
        import numpy as np
        img = obj.load_image_file(str(path))
        encs = obj.face_encodings(img)
        if not encs:
            return None
        v = encs[0]
        return v / (np.linalg.norm(v) + 1e-9)
    return None


def check(candidate_path: str, identity_dir: str, threshold: float = 0.62) -> dict:
    """
    Returns:
      { backend, score, passed, needs_vision, n_reference, reason }
    score in [0,1] (cosine). passed = score >= threshold. If no backend, needs_vision=True.
    """
    refs = _list_identity_images(identity_dir)
    if not refs:
        return {"backend": None, "score": None, "passed": False, "needs_vision": True,
                "n_reference": 0, "reason": f"identity set empty/missing: {identity_dir}"}

    backend, obj = _load_backend()
    if backend is None:
        return {"backend": None, "score": None, "passed": None, "needs_vision": True,
                "n_reference": len(refs),
                "reason": "no face-embedding backend installed (pip install insightface onnxruntime "
                          "OR face_recognition) -> falling back to Codex vision judgment."}

    import numpy as np
    cand = _embed(backend, obj, Path(candidate_path))
    if cand is None:
        return {"backend": backend, "score": 0.0, "passed": False, "needs_vision": True,
                "n_reference": len(refs), "reason": "no face detected in candidate."}

    sims = []
    for r in refs:
        e = _embed(backend, obj, r)
        if e is not None:
            sims.append(float(np.dot(cand, e)))
    if not sims:
        return {"backend": backend, "score": 0.0, "passed": False, "needs_vision": True,
                "n_reference": len(refs), "reason": "no faces detected in identity set."}

    best = max(sims); mean = sum(sims) / len(sims)
    score = round(0.5 * best + 0.5 * mean, 4)  # blend best-match + consistency
    passed = score >= threshold
    return {"backend": backend, "score": score, "best": round(best, 4), "mean": round(mean, 4),
            "passed": passed, "needs_vision": not passed, "n_reference": len(sims),
            "reason": f"{backend} cosine blend={score} (thr {threshold}) -> {'PASS' if passed else 'FAIL'}"}


if __name__ == "__main__":
    b, _ = _load_backend()
    print("face-embedding backend available:", b or "NONE (vision fallback)")
