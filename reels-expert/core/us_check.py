"""us_check v1 (Vincent Nov 26: "we control languages, captions and the background ... add subtle US cues ... to maximize the push to US").

Shadow. Scores SOURCE Reels (we copy them, so their scene, text and audio carry into ours) on what the platform can read:
  - caption language (English or not; simple word check, no outside call);
  - how American the scene looks and which US cues are visible: OpenCLIP (the look reader's model) on the kept frames, scene/object
    prompts only, never words about the girl;
  - audio language: "not read yet" until a local speech model is installed.
One score 0..1 + what drags it down. Never blocks; incremental (frames + caption hash); capped per run. Owner of state/us_check.json.
Our own USR readings decide later which signals matter (weights are a GUESS until then).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FINGERPRINTS_STATE_DIR") or ROOT / "state")
US_V = "us-1b"
FRAMES = (0, 2, 4)
SCORE_HOOK = None   # tests: fn(list[path]) -> list[{"us_scene": float, "cues": [str]}]
CUES = ["Starbucks cup", "Target shopping bag", "Walmart bag", "American flag", "US license plate", "DoorDash bag",
        "American pickup truck", "US street sign", "American football jersey", "Dunkin cup"]
SCENES = {"us": ["an American suburban house", "an American kitchen", "the inside of an American car", "an American shopping mall",
                 "an American college dorm room", "an American diner"],
          "other": ["a European city street", "an Asian city street with Asian signage", "a Latin American street with Spanish signs",
                    "a Middle Eastern city street", "a Russian apartment"]}
CUE_MIN = 0.93      # a cue counts only when it clearly beats "no such object" (GUESS; first live run over-fired at 0.61)
CUE_TOP = 2         # at most this many cues per frame
EN_WORDS = set("the a an and you i he she it is are was when my me your to of in on for with not no yes so what this that do does "
               "dont don't im i'm he's she's be just like love him her his we they at if why how who all can get got".split())
W = {"caption": 0.35, "scene": 0.4, "cues": 0.25}   # GUESS until USR readings calibrate it


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _frames_root() -> Path:
    return Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")


def english(text: str) -> bool | None:
    words = re.findall(r"[a-zA-Z']+", str(text or "").lower())
    words = [w for w in words if not w.startswith("#")]
    if len(words) < 2:
        return None
    if re.search(r"[áéíóúñ¿¡ãõçàèìòù]", str(text).lower()):
        return False
    hits = sum(1 for w in words if w in EN_WORDS)
    return hits / len(words) >= 0.2


_M: dict = {}


def _models():
    if not _M:
        import looks as LK
        m = LK._models()
        import open_clip
        torch = m["torch"]
        tok = open_clip.get_tokenizer("ViT-B-32")
        with torch.no_grad():
            def enc(xs):
                t = m["clip"].encode_text(tok(xs)).float()
                return t / t.norm(dim=-1, keepdim=True)
            _M.update(m=m, scene=enc(SCENES["us"] + SCENES["other"]), cue=enc([f"a photo with a {c} in it" for c in CUES]),
                      none=enc(["a photo with no brand logos, signs or flags"]))
    return _M


def _score_paths(paths: list) -> list:
    if SCORE_HOOK:
        return SCORE_HOOK(paths)
    from PIL import Image
    M = _models(); m = M["m"]; torch = m["torch"]
    out = []
    for p in paths:
        with Image.open(p) as im:
            with torch.no_grad():
                v = m["clip"].encode_image(m["prep"](im.convert("RGB")).unsqueeze(0)).float()
                v = v / v.norm(dim=-1, keepdim=True)
                sc = (100.0 * v @ M["scene"].T).softmax(dim=-1)[0].tolist()
                us = sum(sc[:len(SCENES["us"])])
                hits = []
                for i, c in enumerate(CUES):
                    pair = torch.cat([M["cue"][i:i + 1], M["none"]])
                    pr = (100.0 * v @ pair.T).softmax(dim=-1)[0].tolist()[0]
                    if pr >= CUE_MIN:   # must clearly beat "no such object"
                        hits.append((pr, c))
                cues = [c for _, c in sorted(hits, reverse=True)[:CUE_TOP]]
        out.append({"us_scene": round(us, 3), "cues": cues})
    return out


def _frames(h: str, code: str) -> list:
    d = _frames_root() / str(h or "").lower() / "frames"
    return [str(d / f"{code}_{n}.jpg") for n in FRAMES if (d / f"{code}_{n}.jpg").exists()]


def _score(rec: dict) -> tuple[float, list]:
    drags, parts = [], []
    ce = rec["caption_english"]
    if ce is False:
        drags.append("caption is not English")
    parts.append(W["caption"] * (1.0 if ce else 0.5 if ce is None else 0.0))
    s = rec["us_scene"]
    if s is not None:
        if s < 0.5:
            drags.append("scene does not read as American")
        parts.append(W["scene"] * s)
    else:
        parts.append(W["scene"] * 0.5)
    if rec["cues"]:
        parts.append(W["cues"])
    else:
        drags.append("no US cue visible")
    return round(sum(parts), 3), drags


def run(max_n: int = 600) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".us_check.lock", "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"busy": True}
        p = STATE / "us_check.json"
        store = _read(p, {}) or {}
        rows = store.setdefault("reels", {})
        reels = (_read(STATE / "sourcing.json", {}) or {}).get("reels") or {}
        done = skipped = 0
        for code, r in reels.items():
            if done >= max_n:
                break
            fr = _frames(r.get("creator"), code)
            hsh = hashlib.sha1(json.dumps([US_V, [Path(f).name for f in fr], r.get("caption") or ""]).encode()).hexdigest()
            if (rows.get(code) or {}).get("hash") == hsh:
                skipped += 1
                continue
            res = [x for x in (_score_paths(fr) if fr else []) if x]
            rec = {"hash": hsh, "caption_english": english(r.get("caption")), "audio": "not read yet",
                   "us_scene": round(sum(x["us_scene"] for x in res) / len(res), 3) if res else None,
                   "cues": sorted({c for x in res for c in x["cues"]})}
            rec["score"], rec["drags"] = _score(rec)
            rows[code] = rec
            done += 1
        store["v"] = US_V
        fd, tmp = tempfile.mkstemp(prefix=".us-", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, separators=(",", ":"))
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    return {"done": done, "skipped": skipped}


# ---- launch1202 C-RR03 (plans_rules row 15; Vincent Nov 26 "WE control the background means we add subtle US cues"): the same
# check on OUR finished Reels before they post. Shadow, never blocks; its reader is reel_post.check() (a note on the Reel's post
# check, so the Publisher, Review and the post gate show it). No Gemini, no paid call:
#   scene + US cues   OpenCLIP on 6 frames of the Reel file (the look reader's model, local CPU, .venv-embed)
#   caption           english() of the caption its queued post carries (none queued yet = not read)
#   audio language    english() of the transcript the word check already made of THIS file (core/prepub_transcript by_output).
#                     Only the hosted large model (asr-1201, language not forced) can hear another language; a transcript from the
#                     English-only local engine says "not read". Never a new speech call here.
# Runs in the nightly market-machine job (core/fingerprints.nightly), at most OWN_MAX files a night, each file read once (the
# frames part, keyed by its output link); the caption and audio parts are refreshed every run (cheap, no model).
OWN_V = "own-1"
OWN_MAX = 40          # TARGET: files a night (CPU only)
FRAMES_HOOK = None    # tests: fn(path) -> [jpg paths]
LOCAL_HOOK = None     # tests: fn(output) -> (path, is_temporary)
TARGETS_HOOK = None   # tests: fn() -> [{"ec_id", "rv_id", "output", "caption"}]
POSTED = ("uploading", "sent", "scheduled", "published", "unknown")


def audio_language(output: str) -> dict:
    d = _read(STATE / "prepub_transcript.json", {}) or {}
    r = (d.get("by_output") or {}).get(str(output or "")) or {}
    text, eng = str(r.get("rv_text") or ""), str(r.get("engine") or "")
    if not text.strip():
        return {"audio": "not read yet", "audio_english": None}
    if "large" not in eng.lower() and "openrouter" not in eng.lower():
        return {"audio": "not read: only the English-only local engine heard it", "audio_english": None, "audio_engine": eng[:60]}
    e = english(text)
    return {"audio": "English" if e else ("not English" if e is False else "too few words to tell"), "audio_english": e,
            "audio_engine": eng[:60]}


def own_targets() -> list:
    """Our finished Reel files that have not gone to Instagram yet, queued ones first (with the caption their post carries)."""
    if TARGETS_HOOK:
        return TARGETS_HOOK()
    import reel_post as RP
    import reel_workspace as RW
    posts = RP._read()["posts"]
    went = {(p.get("ec_id"), p.get("rv_id")) for p in posts if p.get("status") in POSTED and p.get("kind") != "bonus"}
    cap = {(p.get("ec_id"), p.get("rv_id")): p.get("caption") for p in posts if p.get("status") == "queued" and p.get("kind") != "bonus"}
    out = []
    for c in RW._read()["cards"]:
        w = c.get("workspace") or {}
        if w.get("archived_at") or w.get("deleted_at"):
            continue
        for v in c.get("variants") or []:
            k = (c.get("id"), v.get("id"))
            if v.get("output") and k not in went and v.get("qa_status") != "failed":
                out.append({"ec_id": k[0], "rv_id": k[1], "output": v["output"], "caption": cap.get(k)})
    return sorted(out, key=lambda t: t["caption"] is None)


def _own_frames(path) -> list:
    import subprocess
    tmp = Path(tempfile.mkdtemp(prefix="usown-"))
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "fps=1/2,scale=-2:384", "-frames:v", "6", str(tmp / "f%02d.jpg")],
                   check=True, timeout=120)
    return sorted(str(p) for p in tmp.glob("f*.jpg"))


def _own_rec(t: dict, frames_part: dict) -> dict:
    rec = {"v": OWN_V, "ec_id": t.get("ec_id"), "rv_id": t.get("rv_id"), **frames_part,
           "caption_english": english(t["caption"]) if t.get("caption") else None, **audio_language(t["output"])}
    rec["score"], rec["drags"] = _score(rec)
    if rec.get("audio_english") is False:
        rec["drags"].append("she does not speak English")
    return rec


def own(max_n: int = OWN_MAX) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".us_check.lock", "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"busy": True}
        p = STATE / "us_check.json"
        store = _read(p, {}) or {}
        rows = store.setdefault("own", {})
        done = refreshed = failed = 0
        for t in own_targets():
            old = rows.get(t["output"])
            if old and old.get("v") == OWN_V and "us_scene" in old:
                rows[t["output"]] = {**_own_rec(t, {k: old.get(k) for k in ("us_scene", "cues", "frames_n", "at")})}
                refreshed += 1
                continue
            if done + failed >= max_n:
                continue
            path = temp = frames = None
            try:
                path, temp = (LOCAL_HOOK or __import__("reel_post")._local_file)(t["output"])
                if not LOCAL_HOOK and not (path and Path(path).exists()):
                    raise FileNotFoundError("the Reel file is not on this host")
                frames = (FRAMES_HOOK or _own_frames)(path)
                res = [x for x in (_score_paths(frames) if frames else []) if x]
                part = {"us_scene": round(sum(x["us_scene"] for x in res) / len(res), 3) if res else None,
                        "cues": sorted({c for x in res for c in x["cues"]}), "frames_n": len(res),
                        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                rows[t["output"]] = _own_rec(t, part)
                done += 1
            except Exception as exc:  # noqa: BLE001  one file never stops the others; it is tried again next night
                rows[t["output"]] = {"v": "failed", "ec_id": t.get("ec_id"), "rv_id": t.get("rv_id"),
                                     "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
                failed += 1
            finally:
                if temp and path:
                    Path(path).unlink(missing_ok=True)
                if frames and not FRAMES_HOOK:
                    for f in frames:
                        Path(f).unlink(missing_ok=True)
                    try:
                        Path(frames[0]).parent.rmdir()
                    except OSError:
                        pass
        fd, tmp = tempfile.mkstemp(prefix=".us-", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, separators=(",", ":"))
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    return {"read": done, "refreshed": refreshed, "failed": failed}


def own_get(output: str) -> dict | None:
    r = ((_read(STATE / "us_check.json", {}) or {}).get("own") or {}).get(str(output or ""))
    return r if isinstance(r, dict) and r.get("v") == OWN_V else None


def own_line(r: dict) -> str:
    ce = r.get("caption_english")
    return ("US check of this file (shadow, never blocks): score " + str(r.get("score")) + ", scene "
            + (f"{r['us_scene']:.2f}" if isinstance(r.get("us_scene"), (int, float)) else "not read")
            + ", US cues " + (", ".join(r.get("cues") or []) or "none")
            + ", caption " + ("English" if ce else "not English" if ce is False else "not read")
            + ", audio " + str(r.get("audio") or "not read yet"))


def get(code: str) -> dict | None:
    return ((_read(STATE / "us_check.json", {}) or {}).get("reels") or {}).get(code)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        print(json.dumps(run(int(sys.argv[2]) if len(sys.argv) > 2 else 600)))
