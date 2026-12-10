"""Identity gate on the first frame (builder B2, Nov 28 2026, plan 2026-11-28-flow-fixes Wave B item B2).

The first frame (the USR audit ref_pic) goes to the paid video render as Image 1. This gate compares it with the model's own
identity pictures BEFORE any signed link goes out, so a frame that is not her is refused at 0 credits.
  FACE  dlib distance of the closest face in the frame to her identity pictures (the same models and reference set as
        core/prerender_check.py and the /root/ap1128/T per-frame reader: reused, not a second face model).
  HAIR  colour distance (CIE Lab, median of the band above the face, the same band the T reader uses) between the frame and
        her identity photo.
Local CPU only, no network, no generation, 0 credits. check() never raises.

Switch: state/identity_gate.on (file exists = ON). Default OFF: higgsfield_step.prepare only RECORDS the verdict on the row
(rec["identity_gate"], shadow) and the row goes on as before. ON: a "fail" closes the row as awaiting_identity_check (no links).
A person lets one row through with state/identity_gate_override.json {"<job>|<ec>" or "<ec>": {"by": "...", "words": "..."}}.
Thresholds: THRESH below, the one config. Every number is a GUESS (see the calibration line).
"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_STATE = Path(os.environ.get("HF_STATE_DIR") or _ROOT / "state")
SWITCH = _STATE / "identity_gate.on"
CACHE = _STATE / "identity_gate.json"
OVERRIDES = _STATE / "identity_gate_override.json"
_CLOCK = _STATE / ".identity_gate.lock"

# GUESS (B2 Nov 28), the one config. Calibration (MEASURED, 30 days of reviewed Reels' first frames, /root/ap1128/B2/spread.txt, drypass.json):
#   face distance: approved n=29 0.115-0.37 (median 0.247); identity-rejected n=8 0.203-0.336 (median 0.27).
#   hair dE:       approved 3.5-34.1 (median 10.1); identity-rejected 4.0-25.5 (median 19.1). Overlapping: weak signal.
THRESH = {
    "face_max_distance": 0.40,   # GUESS: over this = not her face. The face does NOT separate them (approved reach 0.37, rejects 0.20-0.34)
    "hair_max_dE": 19.0,         # GUESS: over this = not her hair colour (dry pass: 4/8 identity rejects, 3/29 approved refused)
    "hair_min_px": 40,                  # fewer hair-band pixels than this = hair not measured (unverified, never a fail)
}
BUDGET_S = 90          # compute per runner pass (TARGET)
MAX_ROWS = 8           # frames computed per runner pass; the rest wait for the next pass
KEEP_ENTRIES = 300
_session: dict = {}


def enabled() -> bool:
    try:
        return SWITCH.is_file()
    except OSError:
        return False


def _pc():
    try:
        from . import prerender_check as PC   # noqa: PLC0415
    except ImportError:
        import prerender_check as PC          # noqa: PLC0415
    return PC


# ---------------------------------------------------------------- measuring
def _lab(px):
    import numpy as np
    px = px.astype(np.float64) / 255
    px = np.where(px > 0.04045, ((px + 0.055) / 1.055) ** 2.4, px / 12.92)
    xyz = px @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def hair_band(rgb, rect) -> list | None:
    """Median Lab of the band above the face (T reader's band: 0.6 face widths above the brow line, 0.2 wider each side)."""
    import numpy as np
    l, t, r, _b = rect
    h, w = rgb.shape[:2]
    fw = r - l
    y0, y1 = max(0, int(t - 0.6 * fw)), max(0, t - int(0.05 * fw))
    x0, x1 = max(0, int(l - 0.2 * fw)), min(w, int(r + 0.2 * fw))
    if y1 <= y0 + 2 or x1 <= x0 + 2:
        return None
    reg = rgb[y0:y1, x0:x1].reshape(-1, 3)
    if len(reg) < THRESH["hair_min_px"]:
        return None
    return [round(float(v), 2) for v in np.median(_lab(reg), 0)]


def _hair_of(path: str) -> list | None:
    import numpy as np
    PC = _pc()
    f = PC.faces(path)
    if not f.get("rects"):
        return None
    return hair_band(np.array(PC._open(path)), f["rects"][0])


def measure(path: str) -> dict:
    """{'faces': n, 'face_distance': d|None, 'hair_dE': e|None, 'hair_lab': [...]} for one image (her refs = the model's)."""
    import numpy as np
    PC = _pc()
    f = PC.faces(path)
    out = {"faces": len(f.get("rects") or []), "face_distance": None, "hair_dE": None, "hair_lab": None}
    if not f.get("rects"):
        return out
    out["face_distance"] = PC.face_distance(path)
    hl = _hair_of(path)
    out["hair_lab"] = hl
    ref_hair = next((h for h in (_hair_of(r) for r in PC._refs() if Path(r).is_file()) if h), None)
    if hl and ref_hair:
        out["hair_dE"] = round(float(np.linalg.norm(np.array(hl) - np.array(ref_hair))), 1)
    return out


def verdict(m: dict) -> dict:
    """Pure: the numbers -> pass / fail / unverified, with the why. A missing number is unverified, never a fail."""
    out = {"verdict": "pass", "failed": [], "unverified": [], "face_distance": m.get("face_distance"), "hair_dE": m.get("hair_dE"),
           "thresholds": dict(THRESH)}
    d, e = m.get("face_distance"), m.get("hair_dE")
    if d is None:
        out["unverified"].append("no frontal face in the first frame: identity not checked")
    elif d > THRESH["face_max_distance"]:
        out["failed"].append(f"face distance {d} > {THRESH['face_max_distance']}")
    if e is None:
        if d is not None:
            out["unverified"].append("hair band not measured")
    elif e > THRESH["hair_max_dE"]:
        out["failed"].append(f"hair colour distance {e} > {THRESH['hair_max_dE']}")
    out["verdict"] = "fail" if out["failed"] else "unverified" if out["unverified"] else "pass"
    return out


def check(path: str) -> dict:
    """Never raises."""
    t0 = time.time()
    if not path or not Path(str(path)).is_file():
        return {"verdict": "unverified", "failed": [], "unverified": ["first frame missing"], "secs": 0}
    try:
        res = verdict(measure(str(path)))
    except Exception as exc:  # noqa: BLE001
        res = {"verdict": "unverified", "failed": [], "unverified": [f"check error: {type(exc).__name__}: {str(exc)[:160]}"]}
    res["secs"] = round(time.time() - t0, 2)
    return res


# ---------------------------------------------------------------- cache (prepare() only looks up; precompute() runs before the lock)
def _sig(p) -> str:
    try:
        st = os.stat(p)
        return f"{p}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return f"{p}:missing"


def cache_key(path: str) -> str:
    try:
        refs = [_sig(r) for r in _pc()._refs()]
    except Exception:  # noqa: BLE001
        refs = ["norefs"]
    return "|".join([_sig(path)] + refs + ["v1", json.dumps(THRESH, sort_keys=True)])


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


def lookup(path: str) -> dict | None:
    try:
        k = cache_key(path)
        return _session.get(k) or (_read_json(CACHE, {}).get("items") or {}).get(k)
    except Exception:  # noqa: BLE001
        return None


def compute_and_store(path: str) -> dict:
    res = check(path)
    res["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    res["image"] = str(path)
    k = cache_key(path)
    _session[k] = res
    try:
        _CLOCK.parent.mkdir(parents=True, exist_ok=True)
        with _CLOCK.open("a+b") as h:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            try:
                d = _read_json(CACHE, {})
                items = d.get("items") or {}
                items[k] = res
                while len(items) > KEEP_ENTRIES:
                    items.pop(next(iter(items)))
                _write_json(CACHE, {"v": 1, "items": items})
            finally:
                fcntl.flock(h.fileno(), fcntl.LOCK_UN)
    except OSError as exc:
        res["cache_write_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return res


def precompute(paths: list, log=print) -> int:
    t0, n = time.time(), 0
    for p in paths:
        if n >= MAX_ROWS or time.time() - t0 > BUDGET_S:
            break
        if lookup(p) is not None:
            continue
        r = compute_and_store(p)
        log(f"identity_gate {Path(str(p)).name}: {r['verdict']} {r.get('failed') or r.get('unverified') or ''} ({r.get('secs')} s)")
        n += 1
    return n


def override_for(key: str, ec_id: str) -> dict | None:
    d = _read_json(OVERRIDES, {}) or {}
    for o in (d.get(key), d.get(ec_id)):
        if isinstance(o, dict) and str(o.get("by") or "").strip() and str(o.get("words") or "").strip():
            return o
    return None


def gate(rec: dict, ref_pic: str, prepass_ok: bool) -> bool:
    """Called by higgsfield_step.prepare (inside models.working_for). True = the row is closed here (no links). Never raises.
    OFF: only records rec['identity_gate'] (shadow) and returns False."""
    try:
        on = enabled()
        res = lookup(ref_pic)
        rec["identity_gate"] = {"switch": "on" if on else "off (shadow)", "verdict": (res or {}).get("verdict", "not computed"),
                                "face_distance": (res or {}).get("face_distance"), "hair_dE": (res or {}).get("hair_dE"),
                                "failed": (res or {}).get("failed"), "unverified": (res or {}).get("unverified"), "at": (res or {}).get("at")}
        if not on:
            return False
        if res is None:
            if not prepass_ok:
                rec["identity_gate"]["verdict"] = "unverified"
                rec["identity_gate"]["unverified"] = ["the identity pre-pass did not run in this process: not checked"]
                return False
            rec.update(status="awaiting_identity_check", ref_pic=ref_pic, message=(
                "the free identity check (her face and hair vs her identity picture, 0 credits) has not run on this first frame yet:"
                " it runs on the next prep pass, no links until then"))
            return True
        if res.get("verdict") != "fail":
            return False
        ov = override_for(rec.get("key", ""), rec.get("ec_id", ""))
        if ov:
            rec["identity_gate"]["override"] = {"by": ov.get("by"), "words": str(ov.get("words"))[:200]}
            return False
        rec.update(status="awaiting_identity_check", ref_pic=ref_pic, message=(
            "first frame refused before any paid render: it does not match her identity picture (" + "; ".join(res.get("failed") or [])
            + "). Make a new first frame (marketing_usr_frame_audit); 0 credits spent"))
        return True
    except Exception as exc:  # noqa: BLE001
        rec["identity_gate"] = {"verdict": "unverified", "unverified": [f"gate error: {type(exc).__name__}: {str(exc)[:160]}"]}
        return False
