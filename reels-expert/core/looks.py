"""looks (Market Machine Plan 4; Vincent Nov 26: position = face/body x persona x content).

The look map: what the girl herself looks like, scored ONLY on the codebook's allowed traits (face, build, chest, hair colour, hair
length; R-POSITIONING-CODEBOOK) plus outfit style; look-2 (Vincent Nov 26: "bring back ethnicity, not age but like young or mature on
  a scale") adds the ethnic look and an ADULT-ONLY apparent-age band. Nationality is never a dimension; nothing may suggest under 18.
  Unsure ethnic/age reads say "unclear"; chest always reads "unclear" (ap1128 N: measured unreadable, see NOT_READABLE); Vincent's
  label on a creator (state/look_labels.json: ethnic, age, chest) always wins.
  1. find her in up to 3 kept frames per Reel (frames 0, 2, 4; torchvision Faster R-CNN MobileNet, COCO "person", score >= 0.6),
     crop the largest person with a 10% margin;
  2. score each crop against short trait descriptions with OpenCLIP (softmax per trait);
  3. a Reel's look = mean over frames where she is found; a creator's look = her Reels weighted 1 + log(max(x, 1)).
Owner of state/fingerprints/looks.json. Incremental (frames hash), capped per run. Runs from .venv-embed.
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("FINGERPRINTS_STATE_DIR") or ROOT / "state")
LOOK_V = "look-2"
FRAMES = (0, 2, 4)
DIMS = {
    "face": ["soft", "defined", "balanced"],
    "build": ["petite", "slim", "athletic", "curvy", "plus"],
    "chest": ["small", "medium", "large"],
    "hair_colour": ["blonde", "light_brown", "dark_brown", "black", "red", "dyed_other"],
    "hair_length": ["short", "shoulder", "long"],
    "outfit": ["casual", "gym", "dressy", "swimwear", "lounge", "costume"],
    "ethnic": ["white", "black", "east_asian", "southeast_asian", "south_asian", "latina", "middle_eastern"],
    "age": ["early_20s", "late_20s", "30s_plus"],
}
FIXED = ("face", "build", "chest", "ethnic", "age")      # who she is compared to (never changes on a live model)
LEVER = ("hair_colour", "hair_length", "outfit")         # what an iteration changes
UNSURE = {"ethnic": (0.45, 0.15), "age": (0.5, 0.15)}    # (min top share, min lead over the 2nd) else "unclear" (GUESS)
# ap1128 N: traits this reader measurably cannot tell apart, so it never names a value for them ("unclear"; the raw shares stay stored).
# chest: a real re-read of 10 creators (234 frames, 3 prompt sets x person / torso crops, Nov 28) gave between-creator differences 2.5-4x
# SMALLER than the spread between one creator's own frames, and the wording alone picked the answer (these prompts: ~60% "medium" for any
# photo, so every creator read medium; other wording: nearly all "small"). Vincent's label on a creator (state/look_labels.json) wins.
NOT_READABLE = {"chest": "the look reader cannot tell chest size from Reel frames (measured Nov 28); needs Vincent's label"}
LABELLED = ("ethnic", "age", "chest")   # traits where Vincent's label on a creator wins over the reader
PROMPTS = {
    "face": {"soft": "a woman with soft rounded facial features", "defined": "a woman with sharp defined cheekbones and jawline",
             "balanced": "a woman with balanced classic facial features"},
    "build": {"petite": "a petite small-framed woman", "slim": "a slim slender woman", "athletic": "an athletic toned woman",
              "curvy": "a curvy woman with wide hips", "plus": "a plus-size woman"},
    "chest": {"small": "a woman with a small bust", "medium": "a woman with a medium bust", "large": "a woman with a large bust"},
    "hair_colour": {"blonde": "a woman with blonde hair", "light_brown": "a woman with light brown hair",
                    "dark_brown": "a woman with dark brown hair", "black": "a woman with jet black hair", "red": "a woman with red hair",
                    "dyed_other": "a woman with dyed pink, blue or purple hair"},
    "hair_length": {"short": "a woman with short hair", "shoulder": "a woman with shoulder-length hair", "long": "a woman with long hair"},
    "outfit": {"casual": "a woman in casual everyday clothes", "gym": "a woman in gym clothes or sportswear",
               "dressy": "a woman in a dress or going-out outfit", "swimwear": "a woman in a bikini or swimwear",
               "lounge": "a woman in pajamas or loungewear", "costume": "a woman in a costume or cosplay"},
    "ethnic": {"white": "a photo of a White woman", "black": "a photo of a Black woman", "east_asian": "a photo of an East Asian woman",
               "southeast_asian": "a photo of a Southeast Asian woman", "south_asian": "a photo of a South Asian woman",
               "latina": "a photo of a Latina woman", "middle_eastern": "a photo of a Middle Eastern woman"},
    "age": {"early_20s": "an adult woman in her early twenties", "late_20s": "an adult woman in her late twenties",
            "30s_plus": "an adult woman in her thirties or older"},
}
LABEL = {"light_brown": "Light brown", "dark_brown": "Dark brown", "dyed_other": "Dyed", "shoulder": "Shoulder-length",
         "east_asian": "East Asian", "southeast_asian": "Southeast Asian", "south_asian": "South Asian", "middle_eastern": "Middle Eastern",
         "early_20s": "Early 20s look", "late_20s": "Late 20s look", "30s_plus": "30s+ mature look"}
SCORE_HOOK = None   # tests: fn(list[path]) -> list[profile | None]
_M: dict = {}


def _frames_root() -> Path:
    return Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ------------------------------------------------------------------ models (lazy)
def _models():
    if not _M:
        os.environ.setdefault("HF_HOME", str(ROOT / ".venv-embed" / "hf-cache"))
        os.environ.setdefault("TORCH_HOME", str(ROOT / ".venv-embed" / "torch-cache"))
        import torch
        import torchvision
        import open_clip
        torch.set_num_threads(1)
        det = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_320_fpn(weights="DEFAULT").eval()
        model, _, prep = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        tok = open_clip.get_tokenizer("ViT-B-32")
        model.eval()
        tv = {}
        with torch.no_grad():
            for dim, vals in DIMS.items():
                t = model.encode_text(tok([PROMPTS[dim][v] for v in vals])).float()
                tv[dim] = t / t.norm(dim=-1, keepdim=True)
        _M.update(torch=torch, tvf=torchvision.transforms.functional, det=det, clip=model, prep=prep, tv=tv)
    return _M


def _score_paths(paths: list) -> list:
    if SCORE_HOOK:
        return SCORE_HOOK(paths)
    from PIL import Image
    m = _models()
    torch = m["torch"]
    out = []
    for p in paths:
        with Image.open(p) as im:
            im = im.convert("RGB")
            with torch.no_grad():
                d = m["det"]([m["tvf"].to_tensor(im)])[0]
            boxes = [(b, s) for b, l, s in zip(d["boxes"], d["labels"], d["scores"]) if int(l) == 1 and float(s) >= 0.6]
            if not boxes:
                out.append(None)
                continue
            b = max(boxes, key=lambda t: float((t[0][2] - t[0][0]) * (t[0][3] - t[0][1])))[0].tolist()
            w, h = b[2] - b[0], b[3] - b[1]
            crop = im.crop((max(0, b[0] - 0.1 * w), max(0, b[1] - 0.1 * h), min(im.width, b[2] + 0.1 * w), min(im.height, b[3] + 0.1 * h)))
            with torch.no_grad():
                v = m["clip"].encode_image(m["prep"](crop).unsqueeze(0)).float()
                v = v / v.norm(dim=-1, keepdim=True)
                prof = {}
                for dim, vals in DIMS.items():
                    pr = (100.0 * v @ m["tv"][dim].T).softmax(dim=-1)[0].tolist()
                    prof[dim] = {val: round(x, 4) for val, x in zip(vals, pr)}
            out.append(prof)
    return out


def _mean(profs: list, weights: list | None = None) -> dict | None:
    """look-2: per trait over the reads that carry it (older look-1 reads have no ethnic/age), never a crash."""
    pw = [(p, w) for p, w in zip(profs, weights or [1.0] * len(profs)) if p]
    if not pw:
        return None
    out = {}
    for dim, vals in DIMS.items():
        have = [(p, w) for p, w in pw if isinstance(p.get(dim), dict)]
        if have:
            tot = sum(w for _, w in have) or 1.0
            out[dim] = {v: round(sum(w * float(p[dim].get(v, 0)) for p, w in have) / tot, 4) for v in vals}
    return out


def _top(prof: dict) -> dict:
    t = {}
    for dim in DIMS:
        d = prof.get(dim)
        if dim in NOT_READABLE:
            t[dim] = "unclear"
            continue
        if not d:
            t[dim] = "unclear" if dim in UNSURE else None
            continue
        r = sorted(d.values(), reverse=True)
        top = max(d, key=d.get)
        if dim in UNSURE and (r[0] < UNSURE[dim][0] or (len(r) > 1 and r[0] - r[1] < UNSURE[dim][1])):
            top = "unclear"
        t[dim] = top
    return t


def _vec(m: dict) -> list:
    """One fixed-length list of trait probabilities; a missing trait counts as unknown (uniform)."""
    return [float((m.get(dim) or {}).get(v, 1.0 / len(vals))) for dim, vals in DIMS.items() for v in vals]


# ------------------------------------------------------------------ run
def _frames(handle: str, code: str) -> list:
    d = _frames_root() / str(handle or "").lower() / "frames"
    return [str(d / f"{code}_{n}.jpg") for n in FRAMES if (d / f"{code}_{n}.jpg").exists()]


def run(max_n: int = 600) -> dict:
    STATE.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(STATE / ".looks.lock", "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": True}
        reels = (_read(STATE / "sourcing.json", {}) or {}).get("reels") or {}
        p = STATE / "fingerprints" / "looks.json"
        store = _read(p, {}) or {}
        rows = store.get("reels") or {}
        todo, skipped = [], 0
        for code in sorted(reels, key=lambda c: -float((reels[c] or {}).get("x") or 0)):
            fr = _frames(reels[code].get("creator"), code)
            if not fr:
                continue
            hsh = hashlib.sha1(json.dumps([LOOK_V, [(Path(f).name, os.path.getsize(f)) for f in fr]]).encode()).hexdigest()
            if (rows.get(code) or {}).get("hash") == hsh:
                skipped += 1
                continue
            todo.append((code, fr, hsh))
        todo = todo[:max(0, int(max_n))]
        done = no_person = 0
        for code, fr, hsh in todo:
            profs = _score_paths(fr)
            found = [x for x in profs if x]
            rows[code] = {"hash": hsh, "frames": len(found), "look": _mean(found)}
            done += 1 if found else 0
            no_person += 0 if found else 1
        store.update(schema="looks.v1", look_v=LOOK_V, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), reels=rows)
        (STATE / "fingerprints").mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".lk-", dir=str(STATE / "fingerprints"))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(store, fh, separators=(",", ":"))
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
        return {"done": done, "no_person": no_person, "skipped": skipped, "ms": int((time.time() - t0) * 1000)}


# ------------------------------------------------------------------ reads
def _store() -> dict:
    return (_read(STATE / "fingerprints" / "looks.json", {}) or {}).get("reels") or {}


def reel_look(code: str) -> dict | None:
    r = _store().get(code) or {}
    if not r.get("look"):
        return None
    return {"look": r["look"], "top": _top(r["look"]), "frames": r.get("frames")}


def look_labels() -> dict:
    """Vincent's look labels per creator (state/look_labels.json). sourcing2-1202 C-SL19: a bot-signed row (request id market-, gold-,
    grok-) is never his label."""
    try:
        from answer_key import bot_write
    except ImportError:
        from core.answer_key import bot_write
    return {h: r for h, r in (_read(STATE / "look_labels.json", {}) or {}).items() if isinstance(r, dict) and not bot_write(r)}


LABEL_FIELDS = ("face", "build", "chest", "hair_colour", "hair_length", "ethnic", "age")   # B14: what Vincent labels on a creator
LABEL_BAR, LABEL_MIN = 80, 8   # engineer stage 4: 80% floor (90% target); a field needs 8+ labelled creators for a verdict (GUESS)


def label_save(person: str, handle: str, values: dict, *, path=None, request_id: str | None = None) -> dict:
    """sourcing2-1202 B14: Vincent's face / build / hair / look family / age band label on one creator (the look reader's answer key).
    Vincent only; a bot-signed write (request id market-, gold-, grok-) is refused (A34); every value comes from the reader's own list,
    "unclear" or empty = no label for that field (never a nationality, adult bands only). Atomic; the old row goes to history."""
    try:
        from answer_key import bot_write
    except ImportError:
        from core.answer_key import bot_write
    if person != "Vincent" or bot_write({"request_id": request_id}):
        raise PermissionError("Only Vincent labels a creator's look (bot writes never count).")
    h = str(handle or "").strip().lstrip("@").lower()
    if not h:
        raise ValueError("handle missing")
    row = {}
    for k, v in (values or {}).items():
        if k not in LABEL_FIELDS:
            raise ValueError(f"{k}: not a look field ({', '.join(LABEL_FIELDS)})")
        v = str(v or "").strip().lower()
        if v in ("", "unclear", "cant_tell"):
            continue
        if v not in DIMS[k]:
            raise ValueError(f"{k} must be one of {', '.join(DIMS[k])} or unclear")
        row[k] = v
    p = Path(path or STATE / "look_labels.json")
    d = _read(p, {}) if p.exists() else {}
    if not isinstance(d, dict):
        raise ValueError("look_labels.json cannot be read; nothing saved")
    old = d.get(h) or {}
    hist = list(old.get("history") or [])
    if old:
        hist.append({k: v for k, v in old.items() if k != "history"})
    d[h] = {**row, "by": person, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "history": hist}
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ll-", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)
    return d[h]


def label_score(labels: dict, reads: dict, bar: int = LABEL_BAR, min_n: int = LABEL_MIN) -> dict:
    """B14 (pure): per field, of the creators Vincent labelled that the reader also read, how many reads carry HIS value. Count beside
    the rate; under min_n labelled-and-read creators = no verdict (None), never a pass or a 0."""
    out = {}
    for k in LABEL_FIELDS:
        n = agree = 0
        misses = []
        for h, lab in (labels or {}).items():
            gv, rv = (lab or {}).get(k), ((reads or {}).get(h) or {}).get(k)
            if not gv or not rv:
                continue
            n += 1
            if gv == rv:
                agree += 1
            else:
                misses.append({"handle": "@" + h, "his": gv, "reader": rv})
        pct = round(100 * agree / n) if n else None
        out[k] = {"agree": agree, "n": n, "pct": pct, "bar": bar, "min_n": min_n,
                  "pass": None if n < min_n else pct >= bar, "misses": misses[:10]}
    return out


def _reader_tops() -> dict:
    return creator_tops(with_labels=False)


def label_score_live() -> dict:
    """B14: the look reader against Vincent's labels, on the reader's own values (never the tops his labels already overwrote)."""
    return label_score(look_labels(), _reader_tops())


def creator_look(handle: str) -> dict | None:
    h = str(handle or "").lower()
    reels = (_read(STATE / "sourcing.json", {}) or {}).get("reels") or {}
    st = _store()
    profs, ws = [], []
    for c, r in reels.items():
        if str((r or {}).get("creator") or "").lower() == h and (st.get(c) or {}).get("look"):
            profs.append(st[c]["look"])
            ws.append(1.0 + math.log(max(float(r.get("x") or 1.0), 1.0)))
    m = _mean(profs, ws)
    if not m:
        return None
    out = {"look": m, "top": _top(m), "n_reels": len(profs)}
    lab = look_labels().get(h) or {}   # Vincent's label wins (never a bot's: C-SL19)
    for dim in LABELLED:
        if lab.get(dim) in DIMS[dim]:
            out["top"][dim] = lab[dim]
            out["labelled_by"] = lab.get("by") or "Vincent"
    return out


def creator_vector(handle: str):
    cl = creator_look(handle)
    if not cl:
        return None
    return _vec(cl["look"])


def look_name(cl: dict | None) -> str | None:
    if not cl:
        return None
    t = cl["top"]
    lab = lambda v: LABEL.get(v, v.replace("_", " ").capitalize())
    parts = [lab(t["hair_colour"]), lab(t["hair_length"]) + " hair", lab(t["build"]), lab(t["outfit"])]
    if t.get("ethnic") and t["ethnic"] != "unclear":
        parts.insert(0, lab(t["ethnic"]))
    return " · ".join(parts)


# ------------------------------------------------------------------ ap1128 Task 6.3: the fixed-trait guard
# A look pick may change only the levers (outfit, hair). It is compared to her on EVERY fixed trait; a group that differs on one, or
# whose girls cannot be read clearly on one, is dropped. Her face / build / chest are her codebook picks (model_looks.json "codes",
# written by market_supply.look_save); her ethnic look family and adult age band live in the top-level "fixed" block (fixed_save,
# Vincent only; market_supply rewrites a model's whole row on a save, so the block sits beside "models", never inside a row).
MAJORITY = 0.6          # share of a group's read girls that must agree on a fixed trait (GUESS)
FIXED_NAME = {"face": "face", "build": "build", "chest": "chest", "ethnic": "ethnic look", "age": "age band"}
MODEL_LOOKS = ROOT / "state" / "model_looks.json"
# posmap-1202 C-PS12 (decision A39, Dec 2 2026, under Vincent's "decide the rest yourself all of it base on our goals visions"): a
# group's "unclear" look family or age band no longer holds her picks back; only a clear different value (or "mixed") blocks. Measured
# Dec 1: age band unclear for 35 of 56 creators, so 0-2 groups could open; simulated 5-6 groups (12-13 girls). Face / build unchanged.
UNCLEAR_PASSES = ("ethnic", "age")


def creator_tops(handles=None, with_labels: bool = True) -> dict:
    """{handle: top traits} for creators with a look, in ONE pass (creator_look scans every Reel per call). Same maths and the same
    'Vincent's label wins' as creator_look. handles=None = every creator."""
    want = None if handles is None else {str(h or "").lower() for h in handles}
    reels = (_read(STATE / "sourcing.json", {}) or {}).get("reels") or {}
    st = _store()
    acc: dict = {}
    for c, r in reels.items():
        h = str((r or {}).get("creator") or "").lower()
        if not h or (want is not None and h not in want) or not (st.get(c) or {}).get("look"):
            continue
        a = acc.setdefault(h, ([], []))
        a[0].append(st[c]["look"])
        a[1].append(1.0 + math.log(max(float(r.get("x") or 1.0), 1.0)))
    labels = look_labels() if with_labels else {}
    out = {}
    for h, (profs, ws) in acc.items():
        m = _mean(profs, ws)
        if not m:
            continue
        t = _top(m)
        lab = labels.get(h) or {}
        for dim in LABELLED:
            if lab.get(dim) in DIMS[dim]:
                t[dim] = lab[dim]
        out[h] = t
    return out


def group_fixed(members, tops: dict) -> dict:
    """A look group's fixed traits from its girls' reads: the value at least MAJORITY of the read girls share, else 'mixed' (two or
    more clear values) or 'unclear' (no clear value, or one value too few girls agree on). Levers too (most common, for display)."""
    read = [tops[str(h).lower()] for h in members or [] if str(h).lower() in tops]
    out = {}
    for dim in FIXED + LEVER:
        vals = [t.get(dim) for t in read]
        clear = [v for v in vals if v not in (None, "", "unclear", "cant_tell")]
        if not clear:
            out[dim] = "unclear"
            continue
        top = max(sorted(set(clear)), key=clear.count)
        base = len(clear) if dim in UNCLEAR_PASSES else len(vals)   # posmap-1202: unclear = no clear read (A39 + doubt pass)
        if clear.count(top) / base >= MAJORITY:
            out[dim] = top
        else:
            out[dim] = "mixed" if len(set(clear)) > 1 else "unclear"
    out["read"] = len(read)
    return out


def her_fixed(mid: str, doc) -> dict:
    """Her five fixed traits from the model_looks.json document; anything not on record (or not a codebook / adult value) = None."""
    doc = doc if isinstance(doc, dict) else {}
    codes = (((doc.get("models") or {}).get(mid) or {}).get("codes") or {}) if isinstance(doc.get("models"), dict) else {}
    fx = ((doc.get("fixed") or {}).get(mid) or {}) if isinstance(doc.get("fixed"), dict) else {}
    out = {}
    for dim in FIXED:
        v = (fx if dim in ("ethnic", "age") else codes).get(dim)
        out[dim] = v if v in DIMS[dim] else None
    return out


def guard(her: dict, grp: dict) -> list:
    """Why a look group may NOT be proposed for her ([] = it keeps every fixed trait). Never assumes a match it cannot see, except
    on a trait the reader is measured unable to read (NOT_READABLE: chest): there "unclear" passes (fix1201 7, Vincent Dec 1 2026,
    audit pA part K: "chest always unclear" held every grid pick). Her own trait must still be on record; mixed or a different
    value (Vincent's labels on creators) still blocks."""
    why = []
    for dim in FIXED:
        n, h, g = FIXED_NAME[dim], (her or {}).get(dim), (grp or {}).get(dim)
        if h not in DIMS[dim]:
            why.append(f"her {n} is not on record" if h in (None, "") else f"her {n} '{h}' is not an allowed value")
        elif g in (None, "", "unclear", "cant_tell"):
            if dim not in NOT_READABLE and dim not in UNCLEAR_PASSES:
                why.append(f"the group's {n} cannot be read (unclear)")
        elif g == "mixed":
            why.append(f"the group's {n} is mixed")
        elif g != h:
            why.append(f"{n} differs: hers {LABEL.get(h, h)}, the group's {LABEL.get(g, g)}")
    return why


def fixed_save(person: str, mid: str, *, ethnic=None, age=None, path=None) -> dict:
    """Vincent records her ethnic look family and adult age band (look-2 keys only; never nationality, never under 18).
    Writes only the top-level "fixed" block, atomically; a file it cannot read is never overwritten. Same values twice = no write."""
    if person != "Vincent":
        raise PermissionError("Only Vincent records a model's ethnic look and age band.")
    if ethnic is not None and ethnic not in DIMS["ethnic"]:
        raise ValueError(f"ethnic look must be one of {', '.join(DIMS['ethnic'])} (a look family, never a nationality)")
    if age is not None and age not in DIMS["age"]:
        raise ValueError(f"age band must be one of {', '.join(DIMS['age'])} (adult bands only)")
    p = Path(path or MODEL_LOOKS)
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        raw = '{"models": {}}'
    try:
        d = json.loads(raw)
        if not isinstance(d, dict):
            raise ValueError
    except ValueError:
        raise ValueError("model_looks.json cannot be read; nothing saved (it is kept for a person to look at)")
    fx = d.setdefault("fixed", {})
    cur = dict(fx.get(mid) or {})
    new = {k: v for k, v in (("ethnic", ethnic), ("age", age)) if v is not None}
    if all(cur.get(k) == v for k, v in new.items()):
        return cur
    hist = list(cur.pop("history", []) or [])
    if cur:
        hist.append({k: cur.get(k) for k in ("ethnic", "age", "by", "at")})
    fx[mid] = {**{k: cur.get(k) for k in ("ethnic", "age")}, **new, "by": person,
               "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "history": hist[-10:]}
    fd, tmp = tempfile.mkstemp(prefix=".ml-", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)
    return fx[mid]


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        print(json.dumps(run(int(sys.argv[2]) if len(sys.argv) > 2 else 600)))
