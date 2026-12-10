"""Machine eyes for a finished Reel (builder X2, Nov 29 2026): local math only, no paid model, no network.

OFF: nothing in the repo imports or calls this module. It never blocks, passes, approves, rejects, queues or posts a Reel;
it only returns a reading. Switching it on is a separate, owner-approved wiring change (e.g. a shadow record next to Review).

    review(video_path, model_id) -> {"band": "BROKEN"|"UNSURE"|"CLEAN", "reasons": [...], "flagged_frames": [...], "seconds": float, ...}

Bands (owner's bar, Nov 28): BROKEN only on near-certain faults (0 wrongly broken approvals in the backtest),
UNSURE goes to a person, CLEAN otherwise. What it reads:
  identity  - her face vs a bank (her identity pictures + one centroid per human-approved Reel), worst SUSTAINED 2 s stretch
  hair      - main subject only (largest face): hair colour above the head vs the bank, sustained; mirrors/background are NOT read
  motion    - full frame rate: blank/black runs, frozen stretch inside motion (both UNSURE only; neither caught the 2 glitch rejects)
  captions  - local tesseract (2 frames/s): the same caption line twice at once, garbled (non-English) caption words
Runs in /home/admin/reels-expert/.venv (dlib + numpy + PIL; ffmpeg and tesseract binaries).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

# =====================================================================================================================
# CONFIG: every number below was MEASURED on the Nov 28 backtest (58 tuning Reels with a human Review decision:
# 27 approved, 11 real visual faults = face 5 / hair 1 / glitch 2 / leftover text 3, 20 other rejects).
# Work files: /root/ap1129/X2/ (ident.txt, look.txt, motion*.txt, text.txt, bands.txt). Blind 10 never used for tuning.
# =====================================================================================================================
CONFIG = {
    "width": 540,                    # decode width; the T backtest's per-frame dlib run used 540-wide frames
    "face_per_s": 6,                 # face sampling rate. 6/s with a 2 s window: approvals max 0.393 (8/s: 0.387; 4/s: 0.44) (id2.txt)
    "after_jump_frames": 3,          # also read the 3 frames after each scene jump (new shot = new chance of a wrong face)
    "cut_mult": 6.0, "cut_min_gd": 12.0,  # scene jump on the 48x85 grey thumb: change > max(12 grey levels, 6 x median); fires ~1.4x per Reel
                                          # on the 58 (cutcmp.txt). Only adds face samples, never a reason on its own
    # --- identity (dlib 128-d, distance to nearest bank point; bank = her pictures + centroid of each approved Reel) ---
    "id_window_s": 2.0,              # worst sustained stretch = highest 2 s median. 2 s beat 0.5/1/1.5/3 s on the 58 (ident.txt, id2.txt)
    "id_min_faces_in_window": 3,
    "id_bank_min_reels": 10,         # bank of 26 approved Reels separated rejects; 5 or 3 recent Reels did not (id3.txt: 2/5 vs 3/5)
    "id_broken": 0.45,               # bank mode. approvals max 0.393 (af0c271a); face rejects 0.575, 0.460 above it
    "id_unsure": 0.40,               # bank mode. approvals max 0.393; face reject 4f3e5ae7 = 0.414
                                     # THIN: the real module run read e4f5b7b8 at 0.372 vs 0.316 in the backtest (other jump frames), so
                                     # approvals near 0.39 may land in UNSURE live (realrun.json)
    "id_broken_pics_only": 0.55,     # pictures-only mode (no bank yet). approvals max 0.451; rejects 0.649 (f24e1cb1) above
    "id_unsure_pics_only": 0.455,    # pictures-only: rejects 0.505, 0.459 above approvals max 0.451
    # --- short stretch (REVIEWER Nov 29, miss e0208e1a: a different woman's face readable for ~0.6 s in the opening shot; the 2 s
    #     window mixed it with her own frames and read 0.334). Worst 1.0 s median, >= 3 faces, 6/s + jump frames, leave-one-out bank.
    #     MEASURED on the 58 tuning Reels (/root/ap1129/REVIEWER/an/short_id2.py): bank mode approvals max 0.45 (a5380501), e0208e1a
    #     0.65; pictures-only approvals max 0.551, e0208e1a 0.731. Bars sit 0.10 above the approvals' max. BROKEN only.
    "id_short_window_s": 1.0,
    "id_short_min_faces": 3,
    "id_short_broken": 0.55,
    "id_short_broken_pics_only": 0.65,
    # --- hair (main subject only) ---
    "hair_window_s": 2.0,
    "hair_unsure_dE": 32.0,          # worst 2 s hair-colour distance (Lab dE) to her bank colour. approvals max 29.6 (46ef064e); rejects above:
                                     # f24e1cb1 37.2 (also identity), d548d13c 44.6 (non-visual reject). Bank mode only (look.txt, bands.txt)
    "hlen_unsure": 0.6,              # median hair end below the chin, in face heights. approvals min 1.0 (944a76c6, 7c1b3edf, f01b6cf0);
                                     # look-alike 5acb713f = 0.2 (the slip of Nov 28). ONE example: treat as a first cut (hlen2.txt)
    "hlen_room": 1.0,                # only frames with >= 1 face height visible below the chin (close-ups cannot show length:
                                     # 5180819f read 0.1 without this rule)
    "hlen_min_frames": 5,
    # --- motion (full frame rate, 48x85 grey thumbs) ---
    "blank_luma": 12.0, "blank_std": 2.0,   # a thumb darker than 12/255 or flatter than std 2 = blank frame
    "blank_run_unsure": 3,           # approvals: 0 blank frames in all 27 (motion.txt); one non-visual reject had a 13-frame run
    "freeze_gd": 0.6,                # frame-to-frame change below 0.6 grey levels = no movement (T backtest constant)
    "stall_unsure": 1.0,             # seconds frozen x motion around it; approvals max 0.806 (motion.txt); glitch rejects 0.345, 0.221 (NOT caught)
    # --- captions (tesseract) ---
    "ocr": True,
    "ocr_fps": 2,                    # same recipe as the backtest pass O: 2 frames/s, 720 wide, as-is + white-text mask, tesseract psm 11
    "caption_dup_broken": 2,         # reads (of 2/s) with the same caption line twice at once. approvals 0/27 and other rejects 0/31 had any;
                                     # text rejects 0e05df5b = 5, ab8d8925 = 3 (text.txt)
    "caption_dup_unsure": 1,
    "caption_multi_run_unsure": None,  # two far-apart blocks at once: 0 on all 3 text rejects, so OFF (text.txt)
    "caption_nonwords_unsure": 3,    # distinct non-English caption words (conf>=85, 4+ letters). approvals max 2 (af86a97a), other rejects max 1;
                                     # text rejects ab8d8925 = 3, e4f5b7b8 = 3 ('onyvont'...). Thin margin: UNSURE only (text.txt)
    "vocab_paths": ["/home/admin/reels-expert/.venv-embed/hf-cache/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/"
                    "1110a243fdf4706b3f48f1d95db1a4f5529b4d41/vocab.txt"],
}
FFMPEG = os.environ.get("QA_EYES_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("QA_EYES_FFPROBE", "ffprobe")
TESSERACT = os.environ.get("QA_EYES_TESSERACT", "tesseract")
BANK_DIR = Path(os.environ.get("QA_EYES_BANK_DIR") or "/home/admin/reels-expert/state/qa_eyes")   # bank_<model>.npz; written only by build_bank()
# facelock-1201: a bank in BANK_DIR is used only when the record beside it (bank_<model>.manifest.json: which Reels went in, when,
# by whom, Vincent's word) matches its sha256. The one bank built before this gate (Nov 29 15:24 CET, the REVIEWER builder's one-off
# mkbank.py, 26 approved Reels) is accepted by its exact sha256 below; any rebuild needs build_bank(..., owner_words=<his line>).
BANK_BEFORE_GATE = {"M1": "fa58890f11dac6bff7de315cf582e90ef05908ec40d8e1f3bc2108f4d4e20a9b"}

_DLIB = None


def _dlib():
    global _DLIB
    if _DLIB is None:
        import glob
        import dlib
        base = glob.glob(os.path.join(os.path.dirname(os.path.dirname(dlib.__file__)), "face_recognition_models", "models")) or \
            glob.glob("/home/admin/reels-expert/.venv/lib/python*/site-packages/face_recognition_models/models")
        _DLIB = (dlib.get_frontal_face_detector(), dlib.shape_predictor(base[0] + "/shape_predictor_5_face_landmarks.dat"),
                 dlib.face_recognition_model_v1(base[0] + "/dlib_face_recognition_resnet_model_v1.dat"))
    return _DLIB


def _probe(path: str) -> tuple[int, int, float]:
    out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate",
                          "-of", "json", path], capture_output=True, text=True, timeout=60).stdout
    s = json.loads(out)["streams"][0]
    num, den = (s.get("avg_frame_rate") or s["r_frame_rate"]).split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    if not fps or fps > 240:
        num, den = s["r_frame_rate"].split("/"); fps = float(num) / float(den)
    return int(s["width"]), int(s["height"]), fps


def _frames(path: str, W: int, H: int):
    p = subprocess.Popen([FFMPEG, "-loglevel", "error", "-threads", "1", "-i", path, "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         stdout=subprocess.PIPE)
    import numpy as np
    try:
        while True:
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3:
                break
            yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    finally:
        p.stdout.close(); p.wait()


def _rgb2lab(px):
    import numpy as np
    px = px.astype(np.float64) / 255
    px = np.where(px > 0.04045, ((px + 0.055) / 1.055) ** 2.4, px / 12.92)
    xyz = px @ np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]).T
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def _hair_colour(a, box):
    """Median Lab colour of the band just above the main face (the top of her head)."""
    import numpy as np
    H, W = a.shape[:2]; l, t, r, _b = box; fw = max(1, r - l)
    reg = a[max(0, int(t - 0.45 * fw)):max(0, int(t - 0.05 * fw)), max(0, l + int(0.15 * fw)):min(W, r - int(0.15 * fw))].reshape(-1, 3)
    return None if len(reg) < 30 else np.median(_rgb2lab(reg), 0)


def _hair_length(a, box, hc):
    """How far her hair reaches below the chin, in face heights (walk down beside the face, both sides, rows of 0.1 face height,
    a row counts when >= 30% of its pixels are within dE 14 of her hair colour). None when < CONFIG['hlen_room'] face heights
    are visible below the chin (close-ups: the length cannot be seen)."""
    import numpy as np
    H, W = a.shape[:2]; l, t, r, bt = [int(v) for v in box]; fw = max(1, r - l); fh = max(1, bt - t)
    if hc is None or bt + CONFIG["hlen_room"] * fh >= H:
        return None
    y = t + 0.5 * fh; last = None
    while y < bt + 2.5 * fh and y < H - 2:
        cov = []
        for x0, x1 in ((l - 0.55 * fw, l - 0.02 * fw), (r + 0.02 * fw, r + 0.55 * fw)):
            x0, x1 = int(max(0, x0)), int(min(W, x1))
            if x1 - x0 < 3:
                continue
            row = a[int(y):int(y + max(2, 0.1 * fh)), x0:x1].reshape(-1, 3)
            cov.append(float((np.linalg.norm(_rgb2lab(row) - hc, axis=1) < 14).mean()))
        if cov and max(cov) >= 0.30:
            last = y
        y += 0.1 * fh
    return np.nan if last is None else (last - bt) / fh


def _faces(a):
    """Every face in the frame: (box, 128-d descriptor)."""
    import numpy as np
    det, sp, enc = _dlib()
    out = []
    for f in det(a, 0):
        out.append(((f.left(), f.top(), f.right(), f.bottom()), np.array(enc.compute_face_descriptor(a, sp(a, f), 0), np.float32)))
    return out


def _picture_embs(paths):
    import numpy as np
    from PIL import Image, ImageOps
    det, sp, enc = _dlib(); E = []; HC = []
    for p in paths:
        if not Path(p).is_file():
            continue
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB"); k = 1280 / max(im.size)
        if k < 1:
            im = im.resize((int(im.width * k), int(im.height * k)))
        a = np.array(im); fs = det(a, 1)
        if not fs:
            continue
        f = max(fs, key=lambda r: r.area())
        E.append(np.array(enc.compute_face_descriptor(a, sp(a, f), 1), np.float32))
        hc = _hair_colour(a, (f.left(), f.top(), f.right(), f.bottom()))
        if hc is not None:
            HC.append(hc)
    return E, HC


def _ref_pictures(model_id: str) -> list[str]:
    try:
        try:
            from . import models as _M
        except ImportError:
            import models as _M
        d = _M.refs_dir(model_id)
        return [str(Path(d) / n) for n in ("identity.jpg", "face_close.jpg")]
    except Exception:  # noqa: BLE001 - reading only; no model record = no pictures
        return []


def _bank_record(p: Path) -> Path:
    return p.with_name(p.stem + ".manifest.json")


def _in_bank_dir(p: Path) -> bool:
    return Path(p).resolve().parent == BANK_DIR.resolve()


def _names_vincent(words) -> bool:
    """facelock-1201: the owner word is a typed line naming Vincent (his own words, as the other owner gates here take them)."""
    w = str(words or "").strip()
    return len(w) >= 8 and re.search(r"\bvincent\b", w, re.I) is not None


def _sha256(p) -> str:
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _bank_refusal(model_id: str, p: Path) -> str | None:
    """facelock-1201: None = this live bank may be used; else why not (it is then left out: her pictures only)."""
    try:
        rec = json.loads(_bank_record(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"no record beside {p.name} (which Reels, when, who): rebuild it through build_bank with Vincent's word"
    sha = _sha256(p)
    if rec.get("sha256") != sha:
        return f"{p.name} does not match its record (rebuilt outside the owner gate): not used until a rebuild with Vincent's word"
    if _names_vincent(rec.get("owner_words")) or (rec.get("before_gate") and BANK_BEFORE_GATE.get(model_id) == sha):
        return None
    return f"the record of {p.name} carries no word from Vincent"


def load_bank(model_id: str, bank_path: str | None = None) -> dict:
    """Her reference: identity pictures (+ the bank file of approved-Reel centroids when built)."""
    import numpy as np
    pics, hc = _picture_embs(_ref_pictures(model_id))
    bank = {"pics": np.array(pics, np.float32).reshape(-1, 128), "reels": np.zeros((0, 128), np.float32),
            "hair": np.array(hc).reshape(-1, 3), "n_reels": 0}
    p = Path(bank_path) if bank_path else BANK_DIR / f"bank_{model_id}.npz"
    try:   # facelock-1201: the live bank needs its record; a record that cannot be judged = not used (never a crash)
        why = _bank_refusal(model_id, p) if p.is_file() and _in_bank_dir(p) else None
    except Exception as exc:  # noqa: BLE001
        why = f"the record of {p.name} cannot be read ({type(exc).__name__})"
    if why:
        bank["bank_refused"] = why
    elif p.is_file():
        try:
            z = np.load(p)
            bank["reels"] = z["reels"].astype(np.float32).reshape(-1, 128); bank["n_reels"] = int(len(bank["reels"]))
            if "hair" in z.files and len(z["hair"]):
                bank["hair"] = z["hair"].reshape(-1, 3)
        except Exception:  # noqa: BLE001 - half-written or old file: pictures only
            pass
    return bank


def reel_centroid(video_path: str, pics) -> tuple:
    """One approved Reel -> (median descriptor of her frames, median hair colour). Her frames = within 0.40 of her pictures."""
    import numpy as np
    W0, H0, fps = _probe(video_path); W = CONFIG["width"]; H = int(round(H0 * W / W0 / 2) * 2)
    step = max(1, int(round(fps / CONFIG["face_per_s"]))); E = []; HC = []
    for i, a in enumerate(_frames(video_path, W, H)):
        if i % step:
            continue
        for box, e in _faces(a):
            if len(pics) and float(np.min(np.linalg.norm(pics - e, axis=1))) < 0.40:
                E.append(e); hc = _hair_colour(a, box)
                if hc is not None:
                    HC.append(hc)
    return (np.median(E, 0) if len(E) >= 5 else None), (np.median(HC, 0) if len(HC) >= 5 else None)


def build_bank(model_id: str, approved_videos: list[str], out_path: str | None = None, *, owner_words: str = "",
               by: str = "") -> dict:
    """Builds bank_<model>.npz from human-APPROVED Reels of this model (atomic write; safe to run twice). Not called by anything.
    facelock-1201: the live bank (BANK_DIR) is rebuilt only with Vincent's word (owner_words = a typed line naming him), and the
    record beside it says which Reels went in, when and by whom. Banks written elsewhere (backtests, tests) are not gated."""
    import numpy as np
    p = Path(out_path) if out_path else BANK_DIR / f"bank_{model_id}.npz"
    live = _in_bank_dir(p)
    if live and not _names_vincent(owner_words):
        raise PermissionError("a face bank rebuild needs Vincent's word: owner_words = a typed line naming Vincent (his own words)")
    pics = load_bank(model_id, bank_path="/nonexistent")["pics"]
    R = []; HC = []; used = []
    for v in approved_videos:
        c, h = reel_centroid(v, pics)
        if c is not None:
            R.append(c)
        if h is not None:
            HC.append(h)
        used.append({"video": str(v), "used": c is not None})
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".npz")
    os.close(fd)
    np.savez(tmp, reels=np.array(R, np.float32).reshape(-1, 128), hair=np.array(HC).reshape(-1, 3))
    os.replace(tmp, p)
    if live:   # the record goes after the bank: a crash in between leaves a bank that does not match its record (not used)
        rec = {"schema": "face-bank-record.v1", "model": model_id, "bank": p.name, "sha256": _sha256(p),
               "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "by": str(by or "")[:120],
               "owner_words": str(owner_words).strip()[:1000], "centroids": len(R), "hair_rows": len(HC), "reels": used}
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(rec, h, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, _bank_record(p))
    return {"path": str(p), "reels": len(R)}


def _runs(mask):
    out = []; s = None
    for i, m in enumerate(list(mask) + [False]):
        if m and s is None:
            s = i
        if not m and s is not None:
            out.append((s, i - 1)); s = None
    return out


def _worst_window(t, s, win_s, minn):
    import numpy as np
    best = None; at = None
    for i in range(len(t)):
        m = (t >= t[i]) & (t < t[i] + win_s)
        if m.sum() >= minn:
            v = float(np.median(s[m]))
            if best is None or v > best:
                best, at = v, (round(float(t[i]), 2), round(float(t[i] + win_s), 2))
    return best, at


def motion_read(thumbs, fps: float) -> dict:
    """Full-frame-rate faults from 48x85 grey thumbs: blank runs, frozen stretch inside motion."""
    import numpy as np
    th = np.asarray(thumbs, np.float32); n = len(th); out = {"blank_run": 0, "stall": 0.0, "stall_at": None, "cuts": []}
    if n < 3:
        return out
    gd = np.abs(np.diff(th, axis=0)).mean(axis=(1, 2)); lum = th.mean(axis=(1, 2)); sd = th.std(axis=(1, 2))
    blank = (lum < CONFIG["blank_luma"]) | (sd < CONFIG["blank_std"])
    br = [(s, t) for s, t in _runs(blank)]
    if br:
        s, t = max(br, key=lambda x: x[1] - x[0]); out["blank_run"] = int(t - s + 1); out["blank_at"] = (round(s / fps, 2), round((t + 1) / fps, 2))
    thr = max(CONFIG["cut_min_gd"], CONFIG["cut_mult"] * float(np.median(gd)))
    out["cuts"] = [int(i) + 1 for i in np.where(gd > thr)[0]]
    w = max(3, int(round(fps * 0.5)))
    for s, t in _runs(gd < CONFIG["freeze_gd"]):
        if t - s + 1 < 3:
            continue
        pre = gd[max(0, s - w):s]; post = gd[t + 1:t + 1 + w]
        if len(pre) < 2 or len(post) < 2:
            continue
        sc = ((t - s + 1) / fps) * min(float(np.median(pre)), float(np.median(post)))
        if sc > out["stall"]:
            out["stall"] = round(sc, 3); out["stall_at"] = (round(s / fps, 2), round((t + 1) / fps, 2))
    return out


def review(video_path: str, model_id: str, *, bank: dict | None = None, ocr: bool | None = None) -> dict:
    """Read one finished Reel. Returns the band, plain reasons, the frames that triggered them, and seconds spent (CPU incl. ffmpeg)."""
    import numpy as np
    from PIL import Image
    ot = os.times(); c0 = ot.user + ot.system + ot.children_user + ot.children_system; w0 = time.time()
    res = {"band": "UNSURE", "reasons": [], "flagged_frames": [], "seconds": 0.0, "readings": {}}
    try:
        bank = bank if bank is not None else load_bank(model_id)
        W0, H0, fps = _probe(video_path); W = CONFIG["width"]; H = int(round(H0 * W / W0 / 2) * 2)
        step = max(1, int(round(fps / CONFIG["face_per_s"])))
        use_reels = bank["n_reels"] >= CONFIG["id_bank_min_reels"]
        ref = bank["reels"] if use_reels else bank["pics"]
        thumbs = []; F = []; prev = None; after = 0; gds = []
        for i, a in enumerate(_frames(video_path, W, H)):
            th = np.asarray(Image.fromarray(a).convert("L").resize((48, 85)), np.float32); thumbs.append(th)
            if prev is not None:
                gd = float(np.abs(th - prev).mean()); gds.append(gd)
                med = float(np.median(gds)) if len(gds) >= 5 else gd
                if gd > max(CONFIG["cut_min_gd"], CONFIG["cut_mult"] * med):
                    after = CONFIG["after_jump_frames"]
            prev = th
            if i % step and after <= 0:
                continue
            after -= 1
            fs = _faces(a) if len(ref) else []
            if not fs:
                F.append((i, None, None, None)); continue
            dmin = min(float(np.min(np.linalg.norm(ref - e, axis=1))) for _b, e in fs)
            big = max(fs, key=lambda x: (x[0][2] - x[0][0]) * (x[0][3] - x[0][1]))   # main subject = largest face (mirrors/background ignored)
            hc = _hair_colour(a, big[0])
            F.append((i, dmin, hc, _hair_length(a, big[0], hc)))
        rd = res["readings"]; rd["fps"] = round(fps, 2); rd["frames"] = len(thumbs); rd["bank_reels"] = bank["n_reels"]
        broken = []; unsure = []
        # identity
        fi = [(i, d) for i, d, _h, _b in F if d is not None]
        rd["faces_read"] = len(fi)
        if len(ref) == 0:
            unsure.append("no reference face for this model: identity not checked")
        elif len(fi) >= CONFIG["id_min_faces_in_window"]:
            t = np.array([i / fps for i, _ in fi]); s = np.array([d for _, d in fi])
            v, at = _worst_window(t, s, CONFIG["id_window_s"], CONFIG["id_min_faces_in_window"])
            rd["identity_worst"] = None if v is None else round(v, 3); rd["identity_at"] = at; rd["identity_median"] = round(float(np.median(s)), 3)
            hb, hu = (CONFIG["id_broken"], CONFIG["id_unsure"]) if use_reels else (CONFIG["id_broken_pics_only"], CONFIG["id_unsure_pics_only"])
            if v is not None and v >= hb:
                broken.append(f"not her face for {CONFIG['id_window_s']:.0f} s around {at[0]} s (distance {v:.2f}, bar {hb})")
            elif v is not None and v >= hu:
                unsure.append(f"face may not be her around {at[0]} s (distance {v:.2f}, check {hu})")
            if v is not None and v >= hu:
                res["flagged_frames"] += [{"frame": i, "t_s": round(i / fps, 2), "why": "identity", "value": round(d, 3)}
                                          for i, d in fi if at[0] <= i / fps < at[1] and d >= hu][:8]
            # short stretch: a stranger whose face is readable for under 2 s (REVIEWER Nov 29); only when the 2 s window did not break
            sv, sat = _worst_window(t, s, CONFIG["id_short_window_s"], CONFIG["id_short_min_faces"])
            rd["identity_short"] = None if sv is None else round(sv, 3)
            sb = CONFIG["id_short_broken"] if use_reels else CONFIG["id_short_broken_pics_only"]
            if sv is not None and sv >= sb and not (v is not None and v >= hb):
                broken.append(f"not her face for about {CONFIG['id_short_window_s']:.0f} s around {sat[0]} s (distance {sv:.2f}, bar {sb})")
                res["flagged_frames"] += [{"frame": i, "t_s": round(i / fps, 2), "why": "identity_short", "value": round(d, 3)}
                                          for i, d in fi if sat[0] <= i / fps < sat[1] and d >= sb][:8]
        if len(ref) and len(fi) < CONFIG["id_min_faces_in_window"]:
            unsure.append("her face was not found in the Reel")
        # hair (main subject only)
        hl = [x for _i, _d, _h, x in F if x is not None and not np.isnan(x)]
        if len(hl) >= CONFIG["hlen_min_frames"]:
            rd["hair_length"] = round(float(np.median(hl)), 2)
            if rd["hair_length"] < CONFIG["hlen_unsure"]:
                unsure.append(f"hair looks shorter than hers (ends {rd['hair_length']:.1f} face heights below the chin)")
        if use_reels and CONFIG.get("hair_unsure_dE") and len(bank["hair"]):
            hc = np.median(bank["hair"], 0)
            hh = [(i, float(np.linalg.norm(h - hc))) for i, _d, h, _b in F if h is not None]
            if len(hh) >= 3:
                v, at = _worst_window(np.array([i / fps for i, _ in hh]), np.array([x for _, x in hh]), CONFIG["hair_window_s"], 3)
                rd["hair_dE_worst"] = None if v is None else round(v, 1)
                if v is not None and v >= CONFIG["hair_unsure_dE"]:
                    unsure.append(f"hair colour differs from hers around {at[0]} s (dE {v:.0f})")
                    res["flagged_frames"] += [{"frame": i, "t_s": round(i / fps, 2), "why": "hair", "value": round(x, 1)}
                                              for i, x in hh if at[0] <= i / fps < at[1]][:4]
        # motion
        m = motion_read(thumbs, fps); rd["blank_run"] = m["blank_run"]; rd["stall"] = m["stall"]
        if m["blank_run"] >= CONFIG["blank_run_unsure"]:
            unsure.append(f"{m['blank_run']} blank/black frames in a row at {m['blank_at'][0]} s")
            res["flagged_frames"].append({"frame": int(m["blank_at"][0] * fps), "t_s": m["blank_at"][0], "why": "blank"})
        if m["stall"] >= CONFIG["stall_unsure"]:
            unsure.append(f"picture freezes in the middle of motion {m['stall_at'][0]}-{m['stall_at'][1]} s")
            res["flagged_frames"].append({"frame": int(m["stall_at"][0] * fps), "t_s": m["stall_at"][0], "why": "frozen"})
        # captions
        if (CONFIG["ocr"] if ocr is None else ocr):
            tx = text_read(video_path)
            rd.update({"caption_" + k: tx.get(k) for k in ("text_frames", "dup_frames", "multi_block_run", "nonword_n", "nonwords")})
            b_, u_, ff = text_verdict(tx)
            broken += b_; unsure += u_; res["flagged_frames"] += ff
        res["band"] = "BROKEN" if broken else ("UNSURE" if unsure else "CLEAN")
        res["reasons"] = broken + unsure
    except Exception as e:  # noqa: BLE001 - a reader that cannot read sends the Reel to a person, never passes it
        res["band"] = "UNSURE"; res["reasons"] = [f"machine eyes could not read this Reel: {type(e).__name__}: {e}"[:300]]
    ot = os.times(); res["seconds"] = round(ot.user + ot.system + ot.children_user + ot.children_system - c0, 1); res["wall_seconds"] = round(time.time() - w0, 1)
    return res


# ----------------------------------------------------------------------------------------------------------------- captions
def _tess(im, tag):
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        im.save(f.name)
        out = subprocess.run([TESSERACT, f.name, "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=120,
                             env=dict(os.environ, OMP_THREAD_LIMIT="1")).stdout
    ws = []
    for row in out.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < 60:
            continue
        ws.append([c[11].strip(), round(conf), int(c[6]) / im.width, int(c[7]) / im.height, int(c[8]) / im.width, int(c[9]) / im.height, tag])
    return ws


def text_read(video_path: str) -> dict:
    """OCR words with positions at CONFIG['ocr_fps'] frames/s (same recipe as the backtest pass O)."""
    import numpy as np
    from PIL import Image
    d = tempfile.mkdtemp(prefix="qa_eyes_")
    try:
        subprocess.run([FFMPEG, "-loglevel", "error", "-threads", "1", "-i", video_path, "-vf", f"fps={CONFIG['ocr_fps']},scale=720:-2", d + "/f%04d.png"],
                       timeout=600)
        frames = []
        for i, p in enumerate(sorted(os.listdir(d))):
            im = Image.open(os.path.join(d, p)); g = np.array(im.convert("L").resize((im.width * 2, im.height * 2)))
            white = Image.fromarray(np.where(g > 225, 0, 255).astype(np.uint8))
            frames.append({"t": round(i / CONFIG["ocr_fps"], 2), "w": _tess(im, "n") + _tess(white, "w")})
    finally:
        for p in os.listdir(d):
            os.remove(os.path.join(d, p))
        os.rmdir(d)
    return text_features(frames)


_VOCAB = None


def _vocab():
    """English word list (whole words of the MiniLM WordPiece vocab already on the server). Empty = garbled-word check off."""
    global _VOCAB
    if _VOCAB is None:
        _VOCAB = set()
        for p in CONFIG["vocab_paths"]:
            if os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    _VOCAB = {ln.strip() for ln in fh if ln.strip().isalpha()}
                break
    return _VOCAB


def _tf_norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())

def _tf_iou(a, b):
    ax0, ay0, aw, ah = a; bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0)); iy = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy; u = aw * ah + bw * bh - inter
    return inter / u if u > 0 else 0

def _tf_words(fr, min_conf=70):
    """Merge the two OCR passes: one word box per place."""
    out = []
    for t, conf, l, tp, w, h, tag in sorted(fr["w"], key=lambda x: -x[1]):
        n = _tf_norm(t)
        if conf < min_conf or len(n) < 2 or not any(ch.isalpha() for ch in n): continue
        if h > 0.12 or h < 0.008: continue
        if any(_tf_iou((l, tp, w, h), (o["box"])) > 0.3 for o in out): continue
        out.append({"t": n, "box": (l, tp, w, h), "conf": conf})
    return out

def _tf_lines(ws):
    """Words on the same text row (y-centres within 0.6 x word height) -> lines with box and word list."""
    ws = sorted(ws, key=lambda w: w["box"][1] + w["box"][3] / 2); L = []
    for w in ws:
        cy = w["box"][1] + w["box"][3] / 2
        for ln in L:
            if abs(ln["cy"] - cy) < 0.6 * max(ln["h"], w["box"][3]): ln["w"].append(w); break
        else:
            L.append({"cy": cy, "h": w["box"][3], "w": [w]})
    for ln in L:
        ln["w"].sort(key=lambda w: w["box"][0]); ln["text"] = [w["t"] for w in ln["w"]]
        ln["x0"] = min(w["box"][0] for w in ln["w"]); ln["x1"] = max(w["box"][0] + w["box"][2] for w in ln["w"])
    return L

def _tf_blocks(L):
    """Lines close together vertically (gap < 2.2 line heights) form one caption block."""
    L = sorted(L, key=lambda l: l["cy"]); B = []
    for ln in L:
        if B and ln["cy"] - B[-1]["cy1"] < 2.2 * max(ln["h"], B[-1]["h"]):
            B[-1]["lines"].append(ln); B[-1]["cy1"] = ln["cy"]
        else:
            B.append({"cy0": ln["cy"], "cy1": ln["cy"], "h": ln["h"], "lines": [ln]})
    for b in B:
        b["n"] = sum(len(l["text"]) for l in b["lines"]); b["text"] = [t for l in b["lines"] for t in l["text"]]
    return B

def _tf_features(frames):
    F = {"n_frames": len(frames), "text_frames": 0, "multi_block_frames": 0, "multi_block_run": 0, "dup_frames": 0, "static_run_s": 0.0,
         "block_y": [], "hits": []}
    run = 0; prev_static = None; static_len = 0; best_static = 0
    dt = frames[1]["t"] - frames[0]["t"] if len(frames) > 1 else 0.5
    for fr in frames:
        B = [b for b in _tf_blocks(_tf_lines(_tf_words(fr))) if b["n"] >= 2]
        if B: F["text_frames"] += 1; F["block_y"] += [round((b["cy0"] + b["cy1"]) / 2, 3) for b in B]
        # two separate caption blocks at once (far apart vertically)
        multi = len(B) >= 2 and (max(b["cy0"] for b in B) - min(b["cy1"] for b in B)) > 0.12
        F["multi_block_frames"] += multi; run = run + 1 if multi else 0; F["multi_block_run"] = max(F["multi_block_run"], run)
        # the same words twice on screen at once (two blocks sharing >= 2 words of 3+ letters)
        dup = False
        for i in range(len(B)):
            for j in range(i + 1, len(B)):
                a = {t for t in B[i]["text"] if len(t) >= 3}; b = {t for t in B[j]["text"] if len(t) >= 3}
                if len(a & b) >= 2 or (a and a == b): dup = True
        # the same words twice inside one block (two stacked copies of a caption line)
        for b in B:
            ls = [set(l["text"]) for l in b["lines"]]
            for i in range(len(ls)):
                for j in range(i + 1, len(ls)):
                    gap = abs(b["lines"][j]["cy"] - b["lines"][i]["cy"]); hh = max(b["lines"][i]["h"], b["lines"][j]["h"])
                    if len(ls[i] & ls[j]) >= 2 and (gap < 1.5 * hh or len(ls[i] & ls[j]) >= 3): dup = True
        F["dup_frames"] += dup
        V = _vocab()
        if V:
            for b in B:
                for l in b["lines"]:
                    for w in l["w"]:
                        tt = w["t"].strip("'")
                        if len(tt) >= 4 and w["conf"] >= 85 and tt.isalpha():
                            F["words_checked"] = F.get("words_checked", 0) + 1
                            if tt not in V and tt.rstrip("s") not in V: F["nonwords"] = F.get("nonwords", []) + [tt]
        # static text: same words in the same place frame after frame
        sig = frozenset(t for b in B for t in b["text"] if len(t) >= 3)
        if sig and prev_static is not None and len(sig & prev_static) >= max(2, 0.6 * len(sig | prev_static)): static_len += 1
        else: static_len = 0
        prev_static = sig if sig else None; best_static = max(best_static, static_len)
        if (multi or dup) and len(F["hits"]) < 8: F["hits"].append({"t": fr["t"], "multi": multi, "dup": dup, "blocks": [" ".join(b["text"])[:40] for b in B]})
    F["static_run_s"] = round(best_static * dt, 1)
    nw = F.get("nonwords", []); F["nonword_n"] = len(set(nw)); F["nonword_share"] = round(len(nw) / max(1, F.get("words_checked", 0)), 3); F["nonwords"] = sorted(set(nw))[:12]
    return F


def text_features(frames: list) -> dict:
    """Caption readings from positioned OCR words: duplicated caption lines, two caption blocks at once, garbled words."""
    return _tf_features(frames) if frames else {"n_frames": 0, "text_frames": 0, "multi_block_frames": 0, "multi_block_run": 0, "dup_frames": 0,
                                                 "static_run_s": 0.0, "nonword_n": 0, "nonword_share": 0.0, "nonwords": [], "hits": []}


def text_verdict(tx: dict):
    """-> (broken reasons, unsure reasons, flagged frames). Numbers: CONFIG 'caption_*' (measured, see CONFIG)."""
    br, un, ff = [], [], []
    hit_t = [h["t"] for h in tx.get("hits", [])]
    if tx.get("dup_frames", 0) >= CONFIG["caption_dup_broken"]:
        br.append(f"the same caption is on screen twice at once ({tx['dup_frames']} reads)")
    elif tx.get("dup_frames", 0) >= CONFIG["caption_dup_unsure"]:
        un.append(f"caption may be doubled ({tx['dup_frames']} read)")
    if CONFIG["caption_multi_run_unsure"] and tx.get("multi_block_run", 0) >= CONFIG["caption_multi_run_unsure"]:
        un.append("two separate text blocks on screen at once (leftover caption?)")
    if CONFIG["caption_nonwords_unsure"] and tx.get("nonword_n", 0) >= CONFIG["caption_nonwords_unsure"]:
        un.append("caption has words that are not English: " + ", ".join(tx.get("nonwords", [])[:4]))
    ff += [{"frame": None, "t_s": t, "why": "caption"} for t in hit_t[:4]]
    return br, un, ff
