"""fingerprints (Market Machine Plan 1, Task 4; Vincent Nov 26: "lets map out our new market systems").

A fingerprint is a list of numbers that says how a Reel looks (picture vector) and what happens in it (text vector); close numbers =
same vibe. Local CPU models only (no API, no spend, nothing leaves the server):
  pictures  OpenCLIP ViT-B-32 (laion2b_s34b_b79k), mean of the Reel's kept frames (core/proof_frames: competitors/<h>/frames)
  text      all-MiniLM-L6-v2 over the Analyst's DNA + what happened (complete Grok read), else the label's facts + caption + transcript
A creator's vector = her Reels' vectors weighted by 1 + log(max(x, 1)) (outliers count more).

Owner of state/fingerprints/ (reels.npz + index.json). Incremental: a Reel is re-embedded only when its inputs' hash changes or
MODEL_V changes. One run at a time (flock), max_n Reels a run, outliers first. Runs from .venv-embed (never the main .venv):
  .venv-embed/bin/python -m core.fingerprints run [max_n]
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:   # the timer runs "-m core.fingerprints": sibling modules (market_space) must import (Nov 26 timer-path check)
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FINGERPRINTS_STATE_DIR") or ROOT / "state")
MODEL_V = "clip-b32+minilm-1"
IMAGE_HOOK = None   # tests: fn(list[path]) -> np.ndarray[n, d]
TEXT_HOOK = None    # tests: fn(list[str]) -> np.ndarray[n, d]
MAX_TEXT = 2000
BATCH = 16
CHUNK = 50          # Reels embedded per chunk (memory stays flat; measure gate Nov 26)
_MODELS: dict = {}
_FR_RE = re.compile(r"^(.+)_(\d{1,3})\.jpg$")


def _fp_dir() -> Path:
    return STATE / "fingerprints"


def _frames_root() -> Path:
    return Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ models (lazy; never loaded in tests)
def _clip():
    if "clip" not in _MODELS:
        os.environ.setdefault("HF_HOME", str(ROOT / ".venv-embed" / "hf-cache"))
        import open_clip
        import torch
        torch.set_num_threads(1)   # measure gate Nov 26: 2 threads slowed the dashboard p95 by 55%
        model, _, prep = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        model.eval()
        _MODELS["clip"] = (model, prep, torch)
    return _MODELS["clip"]


def _minilm():
    if "minilm" not in _MODELS:
        os.environ.setdefault("HF_HOME", str(ROOT / ".venv-embed" / "hf-cache"))
        from sentence_transformers import SentenceTransformer
        _MODELS["minilm"] = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
    return _MODELS["minilm"]


def embed_images(paths: list) -> np.ndarray:
    if IMAGE_HOOK:
        return np.asarray(IMAGE_HOOK(paths), dtype=np.float32)
    from PIL import Image
    model, prep, torch = _clip()
    out = []
    for i in range(0, len(paths), BATCH):
        ims = []
        for p in paths[i:i + BATCH]:
            with Image.open(p) as im:
                ims.append(prep(im.convert("RGB")))
        with torch.no_grad():
            out.append(model.encode_image(torch.stack(ims)).float().numpy())
    return np.concatenate(out) if out else np.zeros((0, 512), dtype=np.float32)


def embed_texts(texts: list) -> np.ndarray:
    if TEXT_HOOK:
        return np.asarray(TEXT_HOOK(texts), dtype=np.float32)
    return np.asarray(_minilm().encode(texts, batch_size=BATCH, show_progress_bar=False), dtype=np.float32)


def _unit(v):
    v = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else None


# ------------------------------------------------------------------ inputs
_SRC: dict = {}


def _sources(fresh: bool = False) -> dict:
    if fresh or not _SRC:
        _SRC.clear()
        _SRC["sourcing"] = _read(STATE / "sourcing.json", {}) or {}
        _SRC["svf"] = (_read(STATE / "source_video_fit.json", {}) or {}).get("records") or {}
        _SRC["labels"] = (_read(STATE / "reel_labels.json", {}) or {}).get("labels") or {}
        _SRC["frames"] = {}
    return _SRC


def _frames_of(handle: str, code: str) -> list:
    src = _sources()
    h = str(handle or "").strip().lstrip("@").lower()
    if h not in src["frames"]:
        idx: dict = {}
        d = _frames_root() / h / "frames"
        try:
            for n in os.listdir(d):
                m = _FR_RE.match(n)
                if m:
                    idx.setdefault(m.group(1), []).append((int(m.group(2)), str(d / n)))
        except OSError:
            pass
        src["frames"][h] = idx
    return [p for _, p in sorted(src["frames"][h].get(str(code), []))]


def reel_inputs(code: str) -> dict:
    src = _sources()
    r = (src["sourcing"].get("reels") or {}).get(code) or {}
    frames = _frames_of(r.get("creator"), code)
    a = src["svf"].get(code) or {}
    parts = []
    if a.get("complete"):
        dna = a.get("dna") or {}
        parts += [dna.get("situation"), dna.get("central_action"), a.get("what_happened")]
    else:
        lab = src["labels"].get(code) or {}
        f = lab.get("facts") or {}
        parts += [f.get("what_happened"), " ".join(str(x) for x in (f.get("frames_seen") or [])), lab.get("transcript")]
    if parts and any(parts):
        parts.append(r.get("caption"))
    text = " ".join(str(p).strip() for p in parts if p and str(p).strip())[:MAX_TEXT]
    sig = [(Path(p).name, os.path.getsize(p)) for p in frames if os.path.exists(p)]
    h = hashlib.sha1(json.dumps([MODEL_V, sig, text]).encode()).hexdigest()
    return {"frames": frames, "text": text, "hash": h, "creator": r.get("creator"), "x": r.get("x")}


# ------------------------------------------------------------------ store
def _load_store() -> dict:
    idx = _read(_fp_dir() / "index.json", {}) or {}
    rows = idx.get("reels") or {}
    try:
        z = np.load(_fp_dir() / "reels.npz", allow_pickle=False)
        codes = list(z["codes"])
        img, txt, hi, ht = z["img"], z["txt"], z["has_img"], z["has_txt"]
        vec = {c: {"img": img[i].astype(np.float32) if hi[i] else None, "txt": txt[i].astype(np.float32) if ht[i] else None}
               for i, c in enumerate(codes)}
    except (OSError, ValueError, KeyError):
        vec = {}
    return {"rows": rows, "vec": vec, "model_v": idx.get("model_v")}


def _save_store(store: dict) -> None:
    d = _fp_dir()
    d.mkdir(parents=True, exist_ok=True)
    codes = sorted(c for c, v in store["vec"].items() if v["img"] is not None or v["txt"] is not None)
    di = next((len(v["img"]) for v in store["vec"].values() if v["img"] is not None), 1)
    dt = next((len(v["txt"]) for v in store["vec"].values() if v["txt"] is not None), 1)
    img = np.zeros((len(codes), di), dtype=np.float16)
    txt = np.zeros((len(codes), dt), dtype=np.float16)
    hi = np.zeros(len(codes), dtype=bool)
    ht = np.zeros(len(codes), dtype=bool)
    for i, c in enumerate(codes):
        v = store["vec"][c]
        if v["img"] is not None:
            img[i], hi[i] = v["img"], True
        if v["txt"] is not None:
            txt[i], ht[i] = v["txt"], True
    fd, tmp = tempfile.mkstemp(prefix=".fp-", suffix=".npz", dir=str(d))
    os.close(fd)
    np.savez(tmp, codes=np.array(codes), img=img, txt=txt, has_img=hi, has_txt=ht)
    os.chmod(tmp, 0o644)
    os.replace(tmp, d / "reels.npz")
    fd, tmp = tempfile.mkstemp(prefix=".fpi-", dir=str(d))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"schema": "fingerprints.v1", "model_v": MODEL_V, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "reels": store["rows"]}, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, d / "index.json")
    _STORE_MEMO.clear()


# ------------------------------------------------------------------ run
def run(max_n: int = 600) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(STATE / ".fingerprints.lock", "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": True}
        src = _sources(fresh=True)
        store = _load_store()
        reels = src["sourcing"].get("reels") or {}
        order = sorted(reels, key=lambda c: -float((reels[c] or {}).get("x") or 0))
        todo, skipped, no_input = [], 0, 0
        for code in order:
            inp = reel_inputs(code)
            if not inp["frames"] and not inp["text"]:
                no_input += 1
                continue
            if (store["rows"].get(code) or {}).get("hash") == inp["hash"] and code in store["vec"]:
                skipped += 1
                continue
            todo.append((code, inp))
        todo = todo[:max(0, int(max_n))]
        for k in range(0, len(todo), CHUNK):   # measure gate Nov 26: 300 at once peaked 1.7 GB; chunks keep memory flat
            part = todo[k:k + CHUNK]
            paths = [p for _, inp in part for p in inp["frames"]]
            texts = [inp["text"] for _, inp in part if inp["text"]]
            iv = embed_images(paths) if paths else None
            tv = embed_texts(texts) if texts else None
            pi = ti = 0
            for code, inp in part:
                img = txt = None
                if inp["frames"]:
                    img = _unit(iv[pi:pi + len(inp["frames"])].mean(axis=0))
                    pi += len(inp["frames"])
                if inp["text"]:
                    txt = _unit(tv[ti])
                    ti += 1
                store["vec"][code] = {"img": img, "txt": txt}
                store["rows"][code] = {"hash": inp["hash"], "frames": len(inp["frames"]), "text_chars": len(inp["text"])}
            del iv, tv
            import gc
            gc.collect()
        if todo:
            _save_store(store)
        return {"done": len(todo), "skipped": skipped, "no_input": no_input, "ms": int((time.time() - t0) * 1000),
                "left": max(0, len(order) - no_input - skipped - len(todo))}


# ------------------------------------------------------------------ reads
_STORE_MEMO: dict = {}


def _store_cached() -> dict:
    hit = _STORE_MEMO.get("s")
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    s = _load_store()
    _STORE_MEMO["s"] = (time.time(), s)
    return s


def reel_vector(code: str) -> dict | None:
    v = _store_cached()["vec"].get(code)
    return dict(v) if v else None


def creator_vector(handle: str) -> dict | None:
    h = str(handle or "").strip().lstrip("@").lower()
    reels = (_sources().get("sourcing", {}).get("reels") or {})
    vec = _store_cached()["vec"]
    acc = {"img": [], "txt": []}
    n = 0
    for code, r in reels.items():
        if str((r or {}).get("creator") or "").lower() != h or code not in vec:
            continue
        w = 1.0 + math.log(max(float(r.get("x") or 1.0), 1.0))
        n += 1
        for k in ("img", "txt"):
            if vec[code][k] is not None:
                acc[k].append(w * vec[code][k])
    if not n:
        return None
    out = {k: (_unit(np.sum(acc[k], axis=0)) if acc[k] else None) for k in ("img", "txt")}
    out["n_reels"] = n
    return out


# ------------------------------------------------------------------ universe tier: candidate closeness (plan1 T5)
IMG_FETCH_HOOK = None   # tests: fn(url) -> bytes | None
FETCH_TIMEOUT_S = 20


def _fetch(url: str) -> bytes | None:
    if IMG_FETCH_HOOK:
        return IMG_FETCH_HOOK(url)
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as r:
            b = r.read(3_000_000)
        return b or None
    except Exception:  # noqa: BLE001  a dead CDN link is normal (they expire); the candidate just waits for a re-read
        return None


def run_candidates(max_n: int = 60) -> dict:
    """Score how close each profiled candidate looks to our watched creators (picture vectors, cosine) -> cand_scores.json
    {handle: {closeness, like, n_posts, scored_at}}. Only candidates read since their last score; thumbnails are deleted after."""
    import shutil
    src = _sources(fresh=True)
    cands = (_read(STATE / "creator_candidates.json", {}) or {}).get("cands") or {}
    out_p = _fp_dir() / "cand_scores.json"
    doc = _read(out_p, {}) or {}
    scores = doc.get("scores") or {}
    tried = doc.get("tried") or {}   # handle -> profiled_at of a read that gave no usable thumbnails (dead links): wait for a re-read
    watched = [h for h, r in (src["sourcing"].get("handles") or {}).items() if not (r or {}).get("removed_at")]
    _STORE_MEMO.clear()
    mine = {}
    for h in watched:
        cv = creator_vector(h)
        if cv and cv.get("img") is not None:
            mine[h] = cv["img"]
    todo = [r for r in cands.values() if (r.get("profile") or {}).get("posts") and r.get("profiled_at")
            and (scores.get(r["handle"]) or {}).get("profiled_at") != r["profiled_at"] and tried.get(r["handle"]) != r["profiled_at"]]
    todo.sort(key=lambda r: (-len(r.get("via") or []), r["handle"]))
    scored = 0
    for r in todo[:max(0, int(max_n))]:
        h = r["handle"]
        d = _fp_dir() / "cand" / h
        d.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, p in enumerate((r.get("profile") or {}).get("posts")[:12]):
            b = _fetch(p.get("img") or "")
            if b:
                f = d / f"{i}.jpg"
                f.write_bytes(b)
                paths.append(str(f))
        try:
            if not paths:
                tried[h] = r["profiled_at"]
                continue
            if not mine:
                continue
            v = _unit(embed_images(paths).mean(axis=0))
            if v is None:
                continue
            best_h, best = max(((k, float(v @ m)) for k, m in mine.items()), key=lambda t: t[1])
            scores[h] = {"closeness": round(best, 3), "like": best_h, "n_posts": len(paths), "profiled_at": r["profiled_at"],
                         "scored_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            scored += 1
        finally:
            shutil.rmtree(d, ignore_errors=True)
    _fp_dir().mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".cs-", dir=str(_fp_dir()))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"schema": "cand-scores.v1", "model_v": MODEL_V, "scores": scores, "tried": tried}, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, out_p)
    return {"scored": scored, "waiting": max(0, len(todo) - scored)}


UNREAD_SWITCH = "market_unread_steps"   # fix1201: state/upstream.json switch; absent = off
UNREAD_STEPS = ("traits", "radar", "preflight")


def nightly() -> dict:
    """The nightly market-machine job (reels-fingerprints.service): Reels, then candidates.
    fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 4): look trait weights, the trend radar and the pre-flight retrain have no reader
    (checked Dec 1: core/, dashboard/, the HUD feeds, /opt/hole-mcp, /opt/holeai code): they run only while the switch
    market_unread_steps is on (absent = off); the code stays. The result lists them under "off"."""
    out = {"reels": run(600)}
    if not out["reels"].get("busy"):
        try:
            out["candidates"] = run_candidates(60)
        except Exception as exc:  # noqa: BLE001
            out["candidates_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        try:   # plan1 T6: the market map (shadow) is rebuilt from tonight's vectors
            import market_space as MS
            out["map"] = {k: len(MS.build(k)["groups"]) for k in ("reel", "creator")}
            out["named"] = {k: MS.draft_names(k) for k in ("reel", "creator")}   # plan1 T7: draft names for new live groups
        except Exception as exc:  # noqa: BLE001
            out["map_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        # Plans 2-5 (shadow): scores -> conquest grid -> trait weights -> trend radar -> pre-flight retrain; each step on its own
        try:
            import upstream_switches as _US
            unread_on = _US.on(UNREAD_SWITCH)
        except Exception:  # noqa: BLE001 - unreadable switches = off (the default)
            unread_on = False
        if not unread_on:
            out["off"] = list(UNREAD_STEPS)
        for name, step in (("scores", lambda: len(__import__("market_scores").build()["reel"])),
                           ("desires", lambda: len(__import__("desire_map").build()["desires"])),
                           ("bot_names", lambda: __import__("group_namer").run(40).get("named")),
                           ("our_proof", lambda: len(__import__("our_proof").build()["models"])),   # write-back-1126
                           ("conquest", lambda: __import__("conquest").build()["verdicts"]),
                           ("traits", lambda: len(__import__("trait_weights").build()["groups"])),
                           ("radar", lambda: len(__import__("trend_radar").build()["moves"])),
                           ("preflight", lambda: __import__("preflight").train().get("auc"))):
            if name in UNREAD_STEPS and not unread_on:
                continue
            try:
                out[name] = step()
            except Exception as exc:  # noqa: BLE001
                out[name + "_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        # launch1202 C-RR03 / C-RR04: our own Reels, read every night (each has a reader: the post check's note, the calibration log).
        # Only on the live state: a run whose state dir was moved (a test) never reads our real Reel files.
        if STATE.resolve() == (ROOT / "state").resolve():
            for name, step in (("us_own", lambda: __import__("us_check").own()),
                               ("preflight_own", lambda: __import__("preflight_log").run())):
                try:
                    out[name] = step()
                except Exception as exc:  # noqa: BLE001
                    out[name + "_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        else:
            out["own_skipped"] = "state dir moved (a test): our own Reels are not read"
    keep_nightly(out)
    return out


NIGHTLY_LAST = "nightly_last.json"


def keep_nightly(out: dict) -> None:
    """ap1128 Task 0.5: tonight's result on record (state/fingerprints/nightly_last.json, this module is its one writer), so a failed
    step (a `<step>_error` key; the unit still exits 0) reaches the Doctor (core/doctor.nightly_causes). Atomic; never breaks the run."""
    try:
        d = _fp_dir()
        d.mkdir(parents=True, exist_ok=True)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "errors": {k[:-len("_error")]: str(v)[:200] for k, v in out.items() if str(k).endswith("_error")}, "result": out}
        fd, tmp = tempfile.mkstemp(prefix=".nl-", dir=str(d))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, separators=(",", ":"), default=str)
        os.chmod(tmp, 0o644)
        os.replace(tmp, d / NIGHTLY_LAST)
    except Exception:  # noqa: BLE001  the record never stops the nightly
        pass


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        print(json.dumps(run(int(sys.argv[2]) if len(sys.argv) > 2 else 600)))
    elif len(sys.argv) > 1 and sys.argv[1] == "nightly":
        print(json.dumps(nightly()))
