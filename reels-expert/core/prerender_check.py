"""Free pre-render check (Coder 2026-11-10, job job-20261110-prerender, card PB-87AE8AB4F8; Vincent's COS: "build the free check").

Runs BEFORE a video row hands out signed links (core/higgsfield_step.prepare). Local CPU only: dlib (already used by core/face_check.py)
+ numpy + PIL. 0 credits, no network, no generation.
  FACE    the ref_pic (the frame that goes to the video) has one clear face and it is Scarlett's (distance to the BC-01 refs).
  SETTING the ref_pic background equals the source first frame with the people masked out. Only when the audit mode keeps the scene
          (keep / story_background). A package swap (mode "swap") is meant to change the setting: it is never checked or failed there.
check() never raises: a missing input or an internal error comes back as unverified (the caller keeps the old behaviour and flags the row).
Thresholds are in THRESH, with the calibration numbers in docs/prerender-check.md (and the log line in coder-changes.log).
"""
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
import os
import threading
import time
from pathlib import Path

REFS = ("/var/lib/story-images/refs/identity.jpg", "/var/lib/story-images/refs/face_close.jpg", "/var/lib/story-images/refs/body_front.png")
THRESH = {
    "face_max_distance": 0.40,      # same bar as usr_frame face_max_distance (Scarlett frames 0.21-0.37)
    "extra_face_ratio": 0.35,       # a second face counts when its area >= this share of the biggest face
    "mask_half_w": 1.5,             # person column = face centre +- this many face widths, from above the head to the bottom
    "setting_min_cover": 0.05,      # less background than this left = cannot compare (unverified, never a fail)
    # setting FAILS only when BOTH signals say "another place" (a regenerated frame is often re-composed, so one signal alone is not trusted):
    "setting_min_ncc": 0.20,        # layout match of the masked background. MEASURED: kept scenes >= 0.30 (re-composed 0.445), EC03 loft frames <= 0.02
    "setting_max_dE": 24.0,         # mean colour distance. MEASURED: kept scenes <= 16.2, EC03 loft frames >= 32.6
}
KEEP_MODES = ("keep", "story_background")
_lock = threading.Lock()
_models = None
_cache: dict = {}       # (path, mtime_ns, size, kind) -> value
_CACHE_MAX = 64


def _stat(path: str):
    st = os.stat(path)
    return (path, st.st_mtime_ns, st.st_size)


def _cached(path: str, kind: str, fn):
    key = _stat(path) + (kind,)
    if key in _cache:
        return _cache[key]
    val = fn()
    if len(_cache) >= _CACHE_MAX:
        _cache.pop(next(iter(_cache)))
    _cache[key] = val
    return val


def _load_models():
    global _models
    with _lock:
        if _models is None:
            import dlib
            base = glob.glob("/home/admin/reels-expert/.venv/lib/python*/site-packages/face_recognition_models/models")
            if not base:
                raise RuntimeError("dlib face models not found")
            _models = (dlib.get_frontal_face_detector(), dlib.shape_predictor(base[0] + "/shape_predictor_5_face_landmarks.dat"),
                       dlib.face_recognition_model_v1(base[0] + "/dlib_face_recognition_resnet_model_v1.dat"))
    return _models


def _open(path: str, max_side: int = 1280):
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = im.size
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        im = im.resize((max(1, int(w * s)), max(1, int(h * s))))
    return im


def faces(path: str) -> dict:
    """{'size': (w, h) of the analysed image, 'rects': [(l, t, r, b)...] biggest first, 'emb': embedding of the biggest or None}. Cached by (file, mtime)."""
    def run():
        import numpy as np
        det, sp, enc = _load_models()
        im = _open(path)
        a = np.array(im)
        rs = sorted(det(a, 1), key=lambda r: -r.area())
        embs = [np.array(enc.compute_face_descriptor(a, sp(a, r), 1)) for r in rs]   # [coder-1119 two] every face, biggest first
        return {"size": im.size, "rects": [(r.left(), r.top(), r.right(), r.bottom()) for r in rs], "emb": embs[0] if embs else None, "embs": embs}
    return _cached(path, "faces2", run)


def _refs() -> tuple:
    import models as _MD   # [models-1111] the references of the model being worked for
    return _MD.face_refs(REFS)


def _ref_embs() -> list:
    out = []
    for r in _refs():
        if Path(r).is_file():
            e = faces(r)["emb"]
            if e is not None:
                out.append(e)
    return out


def _name_now() -> str:
    try:
        import models as _MD
        return _MD.name_now()
    except Exception:  # noqa: BLE001
        return f"{_N1}"


def face_distance(path: str) -> float | None:
    import numpy as np
    refs = _ref_embs()
    if not refs:
        raise RuntimeError("no usable " + _name_now() + " reference face")
    es = faces(path).get("embs") or []   # [coder-1119 two] was the biggest face only: EC37 split screen measured the man (0.865)
    return None if not es else round(float(min(np.linalg.norm(e - r) for e in es for r in refs)), 3)


def _significant(rects: list) -> int:
    if not rects:
        return 0
    big = max((r - l) * (b - t) for l, t, r, b in rects)
    return sum(1 for l, t, r, b in rects if (r - l) * (b - t) >= THRESH["extra_face_ratio"] * big)


def check_face(ref_pic: str, source_frame: str | None = None) -> dict:
    res = {"distance": None, "faces": None, "ok": False}
    f = faces(ref_pic)
    res["faces"] = _significant(f["rects"])
    if not f["rects"]:   # dlib sees frontal faces only: a profile, a back view or a tiny far face is unverified, not a fail
        res["unverified"] = "no frontal face found in the first frame (profile, back view or small): identity not checked"
        return res
    res["distance"] = face_distance(ref_pic)
    n_src = None
    if source_frame and Path(source_frame).is_file():
        n_src = _significant(faces(source_frame)["rects"])
        res["source_faces"] = n_src
    allowed = max(1, n_src or 0)
    if n_src is not None and res["faces"] > allowed:
        res["why"] = f"{res['faces']} faces in the first frame (the source has {n_src}): a duplicated or extra person"
        return res
    if res["distance"] > THRESH["face_max_distance"]:
        res["why"] = f"face is not {_name_now()} (distance {res['distance']} > {THRESH['face_max_distance']})"
        return res
    res["ok"] = True
    return res


# ---------------------------------------------------------------- setting
GRID = (36, 64)     # w, h of the comparison image (9:16)


def _person_mask(rects: list, size: tuple):
    """Boolean HxW mask (True = person region) built from the biggest face: head + torso + arms column down to the bottom."""
    import numpy as np
    w, h = size
    m = np.zeros((GRID[1], GRID[0]), bool)
    sx, sy = GRID[0] / w, GRID[1] / h
    if not rects:
        m[:, int(GRID[0] * 0.25):int(GRID[0] * 0.75)] = True
        return m
    for l, t, r, b in rects[:3]:
        fw, fh = r - l, b - t
        cx = (l + r) / 2
        x0, x1 = cx - THRESH["mask_half_w"] * fw, cx + THRESH["mask_half_w"] * fw
        y0 = t - 0.9 * fh
        m[max(0, int(y0 * sy)):, max(0, int(x0 * sx)):int(x1 * sx) + 1] = True
    return m


def _small(path: str):
    """Lab-ish array GRID (float) from a 4x oversample for stable means, plus gray."""
    import numpy as np
    im = _open(path, 1280).resize((GRID[0] * 4, GRID[1] * 4))
    from PIL import Image
    small = im.resize(GRID, Image.BOX)
    rgb = np.asarray(small, dtype=np.float64) / 255.0
    lin = np.where(rgb > 0.04045, ((rgb + 0.055) / 1.055) ** 2.4, rgb / 12.92)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    lab = np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)
    return lab


def setting_metrics(ref_pic: str, source_frame: str) -> dict:
    import numpy as np
    a, b = _cached(ref_pic, "lab", lambda: _small(ref_pic)), _cached(source_frame, "lab", lambda: _small(source_frame))
    fa, fb = faces(ref_pic), faces(source_frame)
    mask = _person_mask(fa["rects"], fa["size"]) | _person_mask(fb["rects"], fb["size"])
    keep = ~mask
    cover = float(keep.mean())
    if cover < THRESH["setting_min_cover"]:
        raise RuntimeError(f"no background left to compare once the people are masked ({cover:.0%})")
    dE = np.sqrt(((a - b) ** 2).sum(-1))[keep]
    # lightness structure: normalised correlation of L (tolerates brightness shifts, sees layout)
    la, lb = a[..., 0][keep], b[..., 0][keep]
    la, lb = la - la.mean(), lb - lb.mean()
    d = np.sqrt((la ** 2).sum() * (lb ** 2).sum())
    ncc = float((la * lb).sum() / d) if d > 1e-9 else 0.0
    # framing-tolerant colour measures (a regenerated frame is often re-composed, so position-by-position matching is not enough):
    # distance between the mean background colours, and the overlap of the background colour histograms (1 = same palette)
    ma, mb = a[keep].mean(0), b[keep].mean(0)
    dmean = float(np.sqrt(((ma - mb) ** 2).sum()))
    edges = [np.linspace(0, 100, 6), np.linspace(-60, 60, 7), np.linspace(-60, 60, 7)]
    ha, _ = np.histogramdd(a[keep], bins=edges)
    hb, _ = np.histogramdd(b[keep], bins=edges)
    hist = float(np.minimum(ha / ha.sum(), hb / hb.sum()).sum())
    return {"ncc": round(ncc, 3), "dE": round(float(dE.mean()), 2), "dE_med": round(float(np.median(dE)), 2),
            "dmean": round(dmean, 2), "hist": round(hist, 3), "bg_cover": round(cover, 2)}


def check_setting(ref_pic: str, source_frame: str) -> dict:
    m = setting_metrics(ref_pic, source_frame)
    m["ok"] = not (m["ncc"] < THRESH["setting_min_ncc"] and m["dE"] > THRESH["setting_max_dE"])
    if not m["ok"]:
        m["why"] = (f"the background is not the source's: layout match {m['ncc']} (fails under {THRESH['setting_min_ncc']}) and colour distance"
                    f" {m['dE']} (fails over {THRESH['setting_max_dE']})")
    return m


FRAMING_MIN = 0.65   # framing-1130. MEASURED Nov 30 on 60 first frames next to their source frames: 39 at 0.83-1.2 (same distance),
                     # 13 under 0.7, 6 under 0.6. By eye on 4: 0.48 = a lips close-up that became head-and-chest (lost), 0.69 = "framed
                     # wider", 0.83 and 0.96 = fine. The face detector moves in steps of about 1.2x, so 0.65 sits between two steps.


def framing(ref_pic: str, source_frame: str) -> dict:
    """framing-1130 (Vincent Nov 30, the lips Reel): is the camera as close in the first frame as in the source frame?
    Her face height as a share of the picture height, first frame / source frame. 1.0 = the same distance; under FRAMING_MIN the
    picture model zoomed out (seen: to show the new outfit). RECORDED ONLY: it never fails a row."""
    fa, fb = faces(ref_pic), faces(source_frame)
    if not fa["rects"] or not fb["rects"]:
        return {"unverified": "no frontal face in one of the two pictures"}

    def share(f):
        _l, t, _r, b = f["rects"][0]
        return (b - t) / float(f["size"][1])
    a, b = share(fa), share(fb)
    ratio = round(a / b, 2) if b else None
    return {"frame_share": round(a, 3), "source_share": round(b, 3), "ratio": ratio,
            "would": "fail" if ratio is not None and ratio < FRAMING_MIN else "pass"}


def framing_counts() -> bool:
    """framing-counts-1202 (Vincent Dec 2 2026): a first frame much wider than its source fails the free check. Switch
    prerender_framing_counts in state/factory_settings.json (default on; off = recorded only, as framing-1130)."""
    try:
        import factory_settings as _FS
        return bool(_FS.get("prerender_framing_counts"))
    except Exception:  # noqa: BLE001 - the default (on) when the settings module cannot be read
        return True


def check(ref_pic: str, source_frame: str | None, mode: str | None, override: dict | None = None) -> dict:
    """Never raises. Returns {'verdict': 'pass'|'fail'|'unverified'|'override', 'failed': [...], 'face': {...}, 'setting': {...}|None, 'secs': n}.
    A person's override (who + words) turns a fail into 'override': the numbers are still recorded."""
    t0 = time.time()
    out = {"verdict": "pass", "failed": [], "unverified": [], "mode": mode, "face": None, "setting": None}
    if not ref_pic or not Path(str(ref_pic)).is_file():
        out.update(verdict="unverified", unverified=["ref_pic missing"])
        return out
    try:
        out["face"] = check_face(ref_pic, source_frame)
        if out["face"].get("unverified"):
            out["unverified"].append("face: " + out["face"]["unverified"])
        elif not out["face"]["ok"]:
            out["failed"].append("face")
    except Exception as exc:  # noqa: BLE001
        out["unverified"].append(f"face: {type(exc).__name__}: {str(exc)[:160]}")
    if mode in KEEP_MODES:
        if not source_frame or not Path(str(source_frame)).is_file():
            out["unverified"].append("setting: source frame missing")
        else:
            try:
                out["setting"] = check_setting(ref_pic, source_frame)
                if not out["setting"]["ok"]:
                    out["failed"].append("setting")
            except Exception as exc:  # noqa: BLE001
                out["unverified"].append(f"setting: {type(exc).__name__}: {str(exc)[:160]}")
    elif mode == "swap":
        out["setting"] = {"skipped": "package swap under 75: the setting is meant to change"}
    else:
        out["setting"] = {"skipped": f"audit mode {mode!r} is not keep/story_background: setting not checked"}
    try:   # framing-1130: recorded beside the verdict. framing-counts-1202 (Vincent Dec 2): much wider than the source = a fail
        if source_frame and Path(str(source_frame)).is_file():
            out["framing"] = framing(ref_pic, source_frame)
            if out["framing"].get("would") == "fail" and framing_counts():
                out["failed"].append("framing")
    except Exception:  # noqa: BLE001
        pass
    if out["failed"]:
        out["verdict"] = "fail"
        if override and override.get("by") and override.get("words"):
            out["verdict"] = "override"
    elif out["unverified"]:
        out["verdict"] = "unverified"
    out["secs"] = round(time.time() - t0, 2)
    return out


# ---------------------------------------------------------------- persistent cache, overrides, runner helpers
# higgsfield-step runs as a fresh process every 2 min, so results are cached on disk by (file, mtime, size) of every input.
# prepare() only LOOKS UP (never computes, it runs under the state lock); precompute() runs before the lock is taken.
import fcntl
import json
import tempfile

_ROOT = Path(__file__).resolve().parent.parent
_STATE = Path(os.environ.get("HF_STATE_DIR") or _ROOT / "state")
CACHE = _STATE / "prerender_check.json"
OVERRIDES = _STATE / "prerender_override.json"
_CLOCK = _STATE / ".prerender_check.lock"
_session: dict = {}     # this process's results: used when the disk cache cannot be written, so a row never waits on a broken cache
BUDGET_S = 120          # total compute per runner pass (TARGET: ~20 s per row, measured 2-10 s on a busy host)
MAX_ROWS = 8            # rows computed per runner pass; the rest wait for the next 2-min run
KEEP_ENTRIES = 300


def _sig(p) -> str:
    try:
        st = os.stat(p)
        return f"{p}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return f"{p}:missing"


def cache_key(ref_pic: str, source_frame: str | None, mode: str | None) -> str:
    return "|".join([_sig(ref_pic), _sig(source_frame) if source_frame else "nosrc", str(mode)] + [_sig(r) for r in _refs()])


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.stem + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h, ensure_ascii=False, indent=1)
        os.chmod(name, 0o640)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def lookup(ref_pic: str, source_frame: str | None, mode: str | None) -> dict | None:
    """Cached result or None (not computed yet). Never computes, never raises."""
    try:
        k = cache_key(ref_pic, source_frame, mode)
        return _session.get(k) or (_read_json(CACHE, {}).get("items") or {}).get(k)
    except Exception:  # noqa: BLE001
        return None


def compute_and_store(ref_pic: str, source_frame: str | None, mode: str | None) -> dict:
    res = check(ref_pic, source_frame, mode)
    res["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    res["inputs"] = {"ref_pic": ref_pic, "source_frame": source_frame}
    _session[cache_key(ref_pic, source_frame, mode)] = res
    try:
        _CLOCK.parent.mkdir(parents=True, exist_ok=True)
        with _CLOCK.open("a+b") as h:          # lock only around the tiny read-modify-write, never around the compute
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            try:
                d = _read_json(CACHE, {})
                items = d.get("items") or {}
                items[cache_key(ref_pic, source_frame, mode)] = res
                while len(items) > KEEP_ENTRIES:
                    items.pop(next(iter(items)))
                _write_json(CACHE, {"v": 1, "items": items})
            finally:
                fcntl.flock(h.fileno(), fcntl.LOCK_UN)
    except OSError as exc:   # the result still holds for this process (_session); the next run recomputes
        res["cache_write_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return res


def precompute(todo: list, log=print) -> int:
    """todo = [(ref_pic, source_frame, mode)], newest first. Free CPU work, outside any state lock. Returns how many were computed."""
    t0, n = time.time(), 0
    for ref, src, mode in todo:
        if n >= MAX_ROWS or time.time() - t0 > BUDGET_S:
            break
        if lookup(ref, src, mode) is not None:
            continue
        try:
            r = compute_and_store(ref, src, mode)
            log(f"prerender_check {Path(str(ref)).name}: {r['verdict']} {r.get('failed') or r.get('unverified') or ''} ({r.get('secs')} s)")
        except Exception as exc:  # noqa: BLE001
            log(f"prerender_check error {Path(str(ref)).name}: {type(exc).__name__}: {str(exc)[:160]}")
            _session[cache_key(ref, src, mode)] = {"verdict": "unverified", "failed": [], "mode": mode, "face": None, "setting": None,
                                                 "unverified": [f"check error: {type(exc).__name__}: {str(exc)[:160]}"]}
        n += 1
    return n


def override_for(key: str, ec_id: str, row_override: dict | None = None) -> dict | None:
    """A person's override (who + words): on the row (prerender_override), or in state/prerender_override.json under '<job>|<ec>' or the EC id."""
    for o in (row_override, (_read_json(OVERRIDES, {}) or {}).get(key), (_read_json(OVERRIDES, {}) or {}).get(ec_id)):
        if isinstance(o, dict) and str(o.get("by") or "").strip() and str(o.get("words") or "").strip():
            return o
    return None


def audit_inputs(au: dict) -> tuple:
    """(ref_pic, source_frame, mode) of a USR audit: what the free check compares."""
    ref = au.get("ref_pic")
    src = au.get("source_frame")
    if not src or not Path(str(src)).is_file():
        src = (au.get("source_frame_check") or {}).get("pick") or src
    mode = "story_background" if au.get("story_background") else (au.get("audit") or {}).get("mode")
    return ref, src, mode


def summary(res: dict) -> dict:
    f, s = res.get("face") or {}, res.get("setting") or {}
    return {"verdict": res.get("verdict"), "failed": res.get("failed"), "unverified": res.get("unverified"), "mode": res.get("mode"),
            "face_distance": f.get("distance"), "faces": f.get("faces"), "setting_ncc": s.get("ncc"), "setting_dE": s.get("dE"),
            "setting_skipped": s.get("skipped"), "at": res.get("at"), "framing": res.get("framing")}


def fail_message(res: dict) -> str:
    bits = []
    if "face" in (res.get("failed") or []):
        bits.append("face: " + str((res.get("face") or {}).get("why")))
    if "setting" in (res.get("failed") or []):
        bits.append("setting: " + str((res.get("setting") or {}).get("why")))
    if "framing" in (res.get("failed") or []):   # framing-counts-1202
        f = res.get("framing") or {}
        bits.append(f"framing: the camera is much wider than in the source (her face is {f.get('frame_share')} of the picture height,"
                    f" {f.get('source_share')} in the source; ratio {f.get('ratio')}, the bar is {FRAMING_MIN}). The new first frame must be"
                    " as close as the source frame: closer, her face as large as in the source")
    return ("free pre-render check FAILED (0 credits, no links): " + "; ".join(bits)
            + ". Make a new first frame (marketing_usr_frame_audit), or a person lets this row through with prerender_override"
              " (by + words) in state/prerender_override.json")


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    _mid = None
    if "--model" in a:   # lights2-1202 C-LH41: check ... --model M runs for one model, never unscoped
        i = a.index("--model")
        _mid = a[i + 1] if i + 1 < len(a) else None
        a = a[:i] + a[i + 2:]
    if len(a) >= 3 and a[0] == "check":
        import models as _MD
        with _MD.working_for(_mid):
            print(json.dumps(check(a[1], a[2] if a[2] != "-" else None, a[3] if len(a) > 3 else "keep"), indent=1, default=str))
    elif len(a) >= 4 and a[0] == "override":   # override <job|ec key or EC id> <who> <words...>
        d = _read_json(OVERRIDES, {})
        d[a[1]] = {"by": a[2], "words": " ".join(a[3:]), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        _write_json(OVERRIDES, d)
        print("override saved for", a[1])
    else:
        print("usage: python -m core.prerender_check check REF SRC|- [mode] | override KEY WHO WORDS...")
