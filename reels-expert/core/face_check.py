"""Free face check before a paid render (Vincent 2026-11-09 "it need to be stricter cause i see Scarlett faced drifts").
Distance from a frame's face to Scarlett's Brand Core references. It catches a clearly different person; it cannot see subtle drift (measured Nov 9:
her frames 0.21-0.37, most source women 0.43+, a few source women 0.25-0.35), so the Analyst's look stays. Runs on the host only (dlib is not in the write worker)."""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import glob
from pathlib import Path

REFS = ("/var/lib/story-images/refs/identity.jpg", "/var/lib/story-images/refs/face_close.jpg", "/var/lib/story-images/refs/body_front.png")
_models = None
_ref_embs = None


def _load():
    global _models
    if _models is None:
        import dlib
        base = glob.glob("/home/admin/reels-expert/.venv/lib/python*/site-packages/face_recognition_models/models")
        _models = (dlib.get_frontal_face_detector(), dlib.shape_predictor(base[0] + "/shape_predictor_5_face_landmarks.dat"),
                   dlib.face_recognition_model_v1(base[0] + "/dlib_face_recognition_resnet_model_v1.dat"))
    return _models


def _emb(path: str, every: bool = False):
    """One descriptor for the largest face (references), or with every=True a list for every face (frames)."""
    import numpy as np
    from PIL import Image, ImageOps
    det, sp, enc = _load()
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = im.size
    if max(w, h) > 1280:
        s = 1280 / max(w, h)
        im = im.resize((int(w * s), int(h * s)))
    a = np.array(im)
    faces = det(a, 1)
    if not faces:
        return None
    if every:   # [coder-ec37-1118] a frame with a man or a second person: measure each face, the closest one is her
        return [np.array(enc.compute_face_descriptor(a, sp(a, f), 1)) for f in faces]
    return np.array(enc.compute_face_descriptor(a, sp(a, max(faces, key=lambda r: r.area())), 1))


def distance(path: str) -> float | None:
    """Closest distance to her references; None = no clear face in the frame. Raises when the check itself cannot run."""
    global _ref_embs
    import numpy as np
    import models as _MD   # [models-1111] the references of the model being worked for; never another model's
    refs = _MD.face_refs(REFS)
    if _ref_embs is None:
        _ref_embs = {}
    if refs not in _ref_embs:
        embs = [e for e in (_emb(r) for r in refs if Path(r).is_file()) if e is not None]
        if not embs:
            raise RuntimeError(f"no usable {_N1} reference" if refs == tuple(REFS) else "no usable reference face for this model")
        _ref_embs[refs] = embs
    es = _emb(path, every=True)   # [coder-ec37-1118] was the largest face only: EC37 split screen measured the man (0.865), she was 0.224
    return None if not es else round(float(min(np.linalg.norm(e - r) for e in es for r in _ref_embs[refs])), 3)
