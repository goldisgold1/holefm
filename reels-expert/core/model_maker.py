"""model_maker (builder MM, Nov 29 2026): "Build a model", AI-assisted (Vincent: "it gives us the inspiration models, face and body,
and a live WaveSpeed API schema where we can prompt and make model ref pics on the spot (nano banana 2.1 and the latest gpt image)").

One easy mix-and-match flow for a DRAFT model (made by "Start a model", core/model_start.py):
  inspirations()  the market's look groups (state/market_space.json "look"), their creators' traits in words (core/looks), the group's
                  view pull (state/sourcing.json views), the creators' already-scraped pictures (competitors/<handle>/frames|profile),
                  and the gaps (winning looks none of our models has). Read-only.
  draft_spec()    her face-and-body spec in the codebook's own fields from the picked creators + his words; where picks disagree the
                  options are shown, never averaged.
  build_prompt()  the default prompt from the spec + the pictures in their slots (face, body, hair, outfit, pose). He edits it freely;
                  the text sent is exactly that template or his text, nothing appended.
  generate()      one WaveSpeed call (allowlisted model ids, params checked against the model's LIVE schema), the result saved under
                  /var/lib/story-images/modelmaker/<draft>/, every call on the ledger with WaveSpeed's own price.
  refine()        image edit of a picture THIS flow made (keep her face, change hair / outfit / pose / background), optionally with
                  market pictures in the body / hair / outfit / pose slots.
  compare()       the candidates side by side (model, prompt, cost, references).
  pick()          the picked pictures become her reference pictures through the existing writer (core/models.save_ref), the spec goes
                  into the codebook fields through the existing writers (core/looks.fixed_save, core/market_supply.look_save,
                  core/models.save_model hair words). Draft models only: a live model's face and body never change here.
Owner rules coded as refusals (tests/test_model_maker_1129.py): Vincent only; draft models only; allowlisted model ids; picture inputs
only from the scraped market set, her kept inspos, or this flow's own pictures; a prompt or spec that explicitly asks for someone under
18 is refused before any call (one silent check, nothing added to prompts); explicit / nude wording is refused (reference pictures are
clothed, non-explicit).
Switch: state/model_maker.on (file exists = ON). Default OFF: the dashboard routes answer 404 and generate / refine refuse.
Once only: every paid call carries a request_id; the call is recorded BEFORE the provider is asked, submitted once (no retry on the
POST), a retry with the same id returns the first result or says it must be reconciled; never a second charge.
Owner of state/model_maker.json (drafts, calls, ledger, schema cache, picture-kind cache). Store dir override: MODEL_MAKER_STATE_DIR.
The WaveSpeed key is only ever read by clients/wavespeed_client.py (pinned, call-only); it is never printed or stored here.
CLI: python3 core/model_maker.py models | inspo | spend
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import statistics
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(HERE), str(ROOT / "clients"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STATE = Path(os.environ.get("MODEL_MAKER_STATE_DIR") or ROOT / "state")
STORE = STATE / "model_maker.json"
LOCKF = STATE / ".model_maker.lock"
SWITCH = STATE / "model_maker.on"
IMG_ROOT = Path(os.environ.get("MODEL_MAKER_IMG_ROOT") or "/var/lib/story-images/modelmaker")
MARKET_ROOT = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")   # the same scraped folder core/looks reads
INSPO_ROOT = Path(os.environ.get("MODEL_MAKER_INSPO_ROOT") or "/var/lib/story-images/inspo")   # her kept market inspos (studio-pics-1112)
MARKET_STATE = Path(os.environ.get("MODEL_MAKER_MARKET_DIR") or ROOT / "state")   # sourcing.json + market_space.json (read only)
LOOKS_PATH = os.environ.get("MODEL_MAKER_LOOKS_PATH") or None   # None = the live state/model_looks.json (its writers' own default)
OWNER = "Vincent"
ICT = timezone(timedelta(hours=7))

# The allowlist (read live from WaveSpeed Nov 29 2026, /root/ap1129/MM/wavespeed_schema.json). The form can only call these ids.
FAMILIES = {
    "nano-banana-2.1": {"label": "Nano Banana 2.1", "t2i": "google/nano-banana-2.1/text-to-image", "edit": "google/nano-banana-2.1/edit"},
    "gpt-image-2.6": {"label": "GPT Image 2.6", "t2i": "openai/gpt-image-2.6-sunburst/text-to-image", "edit": "openai/gpt-image-2.6-sunburst/edit"},
    "seedream-5.5": {"label": "Seedream 5.5", "t2i": None, "edit": "bytedance/seedream-v5.5/edit"},   # the Body tool (edit only)
}
ALLOWED = {fam[k]: (key, k) for key, fam in FAMILIES.items() for k in ("t2i", "edit") if fam[k]}
SCHEMA_TTL_S = 6 * 3600          # TARGET: the live schema is re-read after 6 h; a failed read keeps the last good copy, marked stale
# Never on the form and never accepted: the prompt and pictures are set by the flow; masks / markups / web or image search would bring
# in pictures from outside the allowed set; the GIF-only fields do not make a picture.
HIDDEN = {"prompt", "images", "mask_image", "markup_image", "enable_web_search", "enable_image_search", "frame_count", "frame_duration_ms"}
FORMATS = ("png", "jpeg", "webp")
SLOTS = ("face", "body", "hair", "outfit", "pose")
REFINE_SLOTS = ("body", "hair", "outfit", "pose")
MAX_REFS = 10                    # GUESS: more pictures than this makes the slot wording unreadable (schemas allow 14 / 16)
MAX_PROMPT = 6000
SUBMIT_TIMEOUT_S = 60            # TARGET: the one POST to WaveSpeed
POLL_EVERY_S = 2.0
POLL_MAX_S = 240                 # TARGET: then the call is "uncertain" and is reconciled by its prediction id, never resubmitted
DOWNLOAD_MAX = 25 * 1024 * 1024
REQ_RE = re.compile(r"^[A-Za-z0-9_.:-]{6,120}$")
IMG_ID_RE = re.compile(r"^i[0-9a-f]{12}$")
HANDLE_RE = re.compile(r"^[a-z0-9._]{1,40}$")
MKFILE_RE = re.compile(r"^(frames|profile)/[A-Za-z0-9_.-]{1,80}\.(jpg|jpeg|png|webp)$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")

HTTP_HOOK = None      # tests: fn(method, path, body, timeout) -> (status, json)
UPLOAD_HOOK = None    # tests: fn(local_path) -> url
DOWNLOAD_HOOK = None  # tests: fn(url) -> bytes
SLEEP = time.sleep


class Refused(ValueError):
    """A plain one-line reason; nothing was called and nothing was charged."""


# ------------------------------------------------------------------ the two content checks (silent: they add nothing to any prompt)
_MINOR_WORDS = re.compile(
    r"\b(child|children|teen|teens|teenage|teenager|teenagers|schoolgirl|schoolgirls|underage|under-age|preteen|pre-teen|"
    r"jailbait|loli|lolita|barely legal)\b", re.I)
_MINOR_NOUN = re.compile(r"\bminors?\b(?!\s+(change|changes|tweak|tweaks|edit|edits|detail|details|fix|fixes|adjustment|adjustments|"
                         r"difference|differences|flaw|flaws|touch|touches))", re.I)
_UNDER18 = re.compile(r"\bunder\s*-?\s*18\b", re.I)
_AGE_NUM = re.compile(r"\b(\d{1,2})\s*-?\s*(?:years?\s*-?\s*old|yrs?\s*-?\s*old|y/?o)\b|\baged?\s+(\d{1,2})\b", re.I)
_EXPLICIT = re.compile(
    r"(?<!non-)(?<!non )\b(nudes|nudity|naked|topless|bottomless|nsfw|nipples?|areolas?|genitals?|genitalia|vagina|penis|pussy|explicit|"
    r"porn|porno|pornographic|xxx|erotic|sexual|sex act|undressed|undressing|unclothed|no clothes|without clothes|see-through|"
    r"see through|lingerie|underwear)\b|\bnude\b(?!\s+(lips?|lipstick|makeup|make-up|tones?|colou?rs?|heels?|nails?|beige|shade|palette))",
    re.I)


def minor_hit(text: str) -> str | None:
    """The one silent age check: the text explicitly asks for someone under 18. Ordinary words (petite, young woman, college, girl next
    door, cute, small frame) never trip it."""
    t = str(text or "")
    m = _MINOR_WORDS.search(t) or _MINOR_NOUN.search(t) or _UNDER18.search(t)
    if m:
        return m.group(0)
    for m in _AGE_NUM.finditer(t):
        n = int(m.group(1) or m.group(2))
        if n < 18:
            return m.group(0)
    return None


def explicit_hit(text: str) -> str | None:
    m = _EXPLICIT.search(str(text or ""))
    return m.group(0) if m else None


def check_text(text: str) -> None:
    hit = minor_hit(text)
    if hit:
        raise Refused(f"Refused: '{hit}' asks for someone under 18. Models are adults only.")


# ------------------------------------------------------------------ store
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    for k in ("drafts", "calls", "schema", "pic_kind"):
        d.setdefault(k, {})
    d.setdefault("ledger", [])
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mm-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextlib.contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCKF, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _mutate(fn):
    with _locked():
        d = load()
        out = fn(d)
        _save(d)
        return out


def enabled() -> bool:
    return SWITCH.exists()


# ------------------------------------------------------------------ who and which model
def _models():
    import models as M
    return M


def _owner(by) -> None:
    if by != OWNER:
        raise PermissionError("Only Vincent builds a model's face and body.")


def draft_model(draft_id: str) -> dict:
    """The model record, only if it is a draft. A live (or launching, or retired) model's face and body never change here."""
    M = _models()
    try:
        m = M.get(str(draft_id or ""))
    except Exception:  # noqa: BLE001
        raise Refused("No such model.")
    if m.get("offer_source") == "business_state" or m.get("status") != "draft":
        raise Refused(f"{m.get('name') or draft_id} is {m.get('status') or 'live'}: her face and body never change here. Only a draft model is built.")
    return m


# ------------------------------------------------------------------ WaveSpeed plumbing (the repo's own client holds the key)
def _client():
    from wavespeed_client import WaveSpeedClient   # clients/wavespeed_client.py: loads the key from env/.env, never printed
    return WaveSpeedClient()


def _http(method: str, path: str, body=None, timeout: float = 60):
    if HTTP_HOOK is not None:
        return HTTP_HOOK(method, path, body, timeout)
    import requests
    c = _client()
    h = dict(c.h)
    if body is not None:
        h["Content-Type"] = "application/json"
    r = requests.request(method, c.base + path, headers=h, json=body, timeout=timeout)
    try:
        j = r.json()
    except ValueError:
        j = {"message": (r.text or "")[:300]}
    return r.status_code, j


def _upload(local: Path) -> str:
    if UPLOAD_HOOK is not None:
        return UPLOAD_HOOK(str(local))
    return _client().upload_file(str(local))   # free; the client's own upload


def _download(url: str) -> bytes:
    if DOWNLOAD_HOOK is not None:
        return DOWNLOAD_HOOK(url)
    import requests
    if not str(url).startswith("https://"):
        raise RuntimeError("WaveSpeed returned a picture link that is not https")
    with requests.get(url, timeout=60, stream=True) as r:
        r.raise_for_status()
        buf = b""
        for chunk in r.iter_content(65536):
            buf += chunk
            if len(buf) > DOWNLOAD_MAX:
                raise RuntimeError("the picture is over 25 MB")
        return buf


def _plain_error(status: int, j: dict, stage: str) -> str:
    msg = str((j or {}).get("message") or (j or {}).get("error") or "")[:200]
    low = msg.lower()
    if status in (401, 403):
        return "WaveSpeed refused the account key. Nothing was made."
    if status == 402 or any(w in low for w in ("balance", "insufficient", "credit", "top up", "top-up")):
        return "The WaveSpeed balance is too low. Top up, then try again. Nothing was made."
    if status >= 500 or status == 0:
        return f"WaveSpeed is down or not answering ({stage}). Try again in a few minutes."
    return f"WaveSpeed said no ({status}): {msg or 'no reason given'}"


# ------------------------------------------------------------------ the live schema
def _form(req: dict) -> list:
    props = (req or {}).get("properties") or {}
    order = list((req or {}).get("x-order-properties") or []) + [k for k in props if k not in ((req or {}).get("x-order-properties") or [])]
    out = []
    for k in order:
        if k in HIDDEN or k not in props:
            continue
        p = props[k]
        f = {"key": k, "type": p.get("type"), "default": p.get("default"), "help": str(p.get("description") or "")[:200]}
        if p.get("enum"):
            f["options"] = [v for v in p["enum"] if k != "output_format" or v in FORMATS]
        for b in ("minimum", "maximum"):
            if b in p:
                f[b[:3]] = p[b]
        out.append(f)
    return out


def _fetch_schema() -> dict:
    st, j = _http("GET", "/models", None, 60)
    if st != 200:
        raise RuntimeError(_plain_error(st, j, "model list"))
    items = j.get("data") if isinstance(j, dict) else j
    if isinstance(items, dict):
        items = items.get("items") or items.get("models") or []
    out = {}
    for m in items or []:
        mid = m.get("model_id") or m.get("id")
        if mid in ALLOWED:
            sch = ((m.get("api_schema") or {}).get("api_schemas") or [{}])[0]
            out[mid] = {"name": m.get("name"), "base_price": m.get("base_price"), "description": str(m.get("description") or "")[:400],
                        "request": sch.get("request_schema") or {}}
    if not out:
        raise RuntimeError("WaveSpeed's model list holds none of the allowed models")
    return out


def models(refresh: bool = False, now: float | None = None) -> dict:
    """The allowed image models with their LIVE input schema (cached SCHEMA_TTL_S). A failed read uses the last good copy, marked stale."""
    now = time.time() if now is None else now
    cache = load()["schema"]
    age = now - float(cache.get("ts") or 0)
    stale, err = False, None
    if refresh or not cache.get("models") or age > SCHEMA_TTL_S:
        try:
            got = _fetch_schema()
            cache = {"ts": now, "at": _now(), "models": got}
            _mutate(lambda d: d.__setitem__("schema", cache))
            age = 0
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:200]
            if not cache.get("models"):
                raise RuntimeError("The WaveSpeed model list could not be read and there is no saved copy: " + err)
            stale = True
    fams = []
    for key, fam in FAMILIES.items():
        row = {"key": key, "label": fam["label"]}
        for k in ("t2i", "edit"):
            s = (cache["models"] or {}).get(fam[k])
            row[k] = None if not s else {"id": fam[k], "price": s.get("base_price"), "form": _form(s["request"]),
                                         "max_images": (((s["request"].get("properties") or {}).get("images") or {}).get("maxItems"))}
        fams.append(row)
    return {"at": cache.get("at"), "age_s": int(age), "stale": stale, "error": err, "families": fams}


def _schema_of(model_id: str) -> dict:
    m = (load()["schema"].get("models") or {}).get(model_id)
    if not m:
        models()
        m = (load()["schema"].get("models") or {}).get(model_id)
    if not m:
        raise Refused("That model is not in WaveSpeed's list right now.")
    return m["request"]


def check_params(model_id: str, params: dict, req: dict | None = None) -> dict:
    """Params checked against the model's live schema: known keys only, enum values, number ranges, booleans."""
    if model_id not in ALLOWED:
        raise Refused("That image model is not on the allowed list.")
    req = req if req is not None else _schema_of(model_id)
    props = req.get("properties") or {}
    out = {}
    for k, v in (params or {}).items():
        if v is None or v == "":
            continue
        if k in HIDDEN or k not in props:
            raise Refused(f"'{k}' is not a setting this model takes here.")
        p = props[k]
        t = p.get("type")
        if t == "boolean":
            if not isinstance(v, bool):
                v = str(v).lower() in ("1", "true", "yes", "on")
        elif t == "integer":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise Refused(f"'{k}' must be a whole number.")
            if ("minimum" in p and v < p["minimum"]) or ("maximum" in p and v > p["maximum"]):
                raise Refused(f"'{k}' must be between {p.get('minimum')} and {p.get('maximum')}.")
        elif t == "string":
            v = str(v)
        if p.get("enum") and v not in p["enum"]:
            raise Refused(f"'{k}' must be one of: {', '.join(map(str, p['enum']))}.")
        if k == "output_format" and v not in FORMATS:
            raise Refused("The picture format must be png, jpeg or webp.")
        out[k] = v
    return out


def quote(model_id: str, payload: dict) -> tuple:
    """WaveSpeed's own price for this exact call (free, no generation). Falls back to the list price, labelled."""
    try:
        st, j = _http("POST", "/model/pricing", {"model_id": model_id, "inputs": payload}, 30)
        if st == 200:
            v = ((j or {}).get("data") or {}).get("unit_price")
            if isinstance(v, (int, float)):
                return float(v), "WaveSpeed price check"
    except Exception:  # noqa: BLE001
        pass
    base = ((load()["schema"].get("models") or {}).get(model_id) or {}).get("base_price")
    return (float(base) if isinstance(base, (int, float)) else None), "WaveSpeed list price (price check did not answer)"


# ------------------------------------------------------------------ pictures: only the market set, her kept inspos, or this flow's own
_MH = {"key": None, "hs": frozenset()}   # ap1129MX: the market handles, kept until sourcing.json / market_space.json change


def _market_handles() -> frozenset:
    """ap1129MX: read once per change of the two files (their mtime + size), not once per market picture the screen shows."""
    files = (MARKET_STATE / "sourcing.json", MARKET_STATE / "market_space.json")
    key = []
    for f in files:
        try:
            st = os.stat(f)
            key.append((str(f), st.st_mtime_ns, st.st_size))
        except OSError:
            key.append((str(f), None, None))
    key = tuple(key)
    if _MH["key"] == key:
        return _MH["hs"]
    reels = (_read(files[0], {}) or {}).get("reels") or {}
    hs = {str((r or {}).get("creator") or "").lower() for r in reels.values()}
    sp = (_read(files[1], {}) or {}).get("look") or {}
    for g in (sp.get("groups") or {}).values():
        hs.update(str(h).lower() for h in g.get("members") or [])
    hs.discard("")
    _MH["key"], _MH["hs"] = key, frozenset(hs)
    return _MH["hs"]


def resolve_pic(pid: str, draft_id: str, d: dict | None = None, handles: set | None = None) -> dict:
    """A picture id -> {id, path, src, handle}. Anything else is refused (links, other folders, other people's pictures)."""
    pid = str(pid or "")
    if pid.startswith("mk:"):
        try:
            _, h, f = pid.split(":", 2)
        except ValueError:
            raise Refused("That picture is not from the market set.")
        if not HANDLE_RE.match(h) or not MKFILE_RE.match(f) or ".." in f:
            raise Refused("That picture is not from the market set.")
        if h not in (handles if handles is not None else _market_handles()):
            raise Refused("That creator is not in the market set.")
        p = (MARKET_ROOT / h / f).resolve()
        if not str(p).startswith(str(MARKET_ROOT.resolve()) + os.sep) or not p.is_file():
            raise Refused("That market picture is not on file.")
        return {"id": pid, "path": str(p), "src": "market", "handle": h}
    if pid.startswith("in:"):
        code = pid[3:]
        if not CODE_RE.match(code):
            raise Refused("That inspo is not one of hers.")
        m = _models().get(draft_id)
        kept = [x for x in (((m.get("workshop") or {}).get("face") or {}).get("inspo") or []) if isinstance(x, dict) and x.get("code") == code]
        p = INSPO_ROOT / str(draft_id) / f"{code}.jpg"
        if not kept or not p.is_file():
            raise Refused("That inspo is not one of hers.")
        return {"id": pid, "path": str(p), "src": "inspo", "handle": str(kept[0].get("handle") or "")}
    if pid.startswith("mm:"):
        iid = pid[3:]
        img = ((d or load())["drafts"].get(str(draft_id)) or {}).get("images", {}).get(iid)
        if not IMG_ID_RE.match(iid) or not img or not Path(img.get("file") or "").is_file():
            raise Refused("Only pictures this flow made for her can be refined.")
        return {"id": pid, "path": img["file"], "src": "ours", "handle": None}
    raise Refused("Only market pictures, her kept inspos or pictures made here can be used.")


# ------------------------------------------------------------------ 1. inspirations (read-only)
def _picture_kind(path: str, cache: dict) -> str:
    """face = a close-up (the biggest face is >= 18% of the picture's height, GUESS), body = anything else. dlib (core/prerender_check)."""
    try:
        st = os.stat(path)
    except OSError:
        return "body"
    key = f"{path}|{st.st_mtime_ns}"
    if key in cache:
        return cache[key]
    kind = "body"
    try:
        import prerender_check as PC
        f = PC.faces(path)
        if f.get("rects"):
            l, t, r, b = f["rects"][0]
            if (b - t) / float(max(1, f["size"][1])) >= 0.18:
                kind = "face"
    except Exception:  # noqa: BLE001
        pass
    cache[key] = kind
    return kind


def _words(top: dict) -> str:
    import looks as L
    lab = lambda v: L.LABEL.get(v, str(v).replace("_", " ").capitalize())   # noqa: E731
    parts = []
    for dim in ("ethnic", "hair_colour", "hair_length", "build", "outfit"):
        v = (top or {}).get(dim)
        if v and v not in ("unclear", "mixed", "cant_tell"):
            parts.append(lab(v) + (" hair" if dim == "hair_length" else ""))
    return " · ".join(parts)


def inspirations(max_groups: int = 6, per_group: int = 6, pics_per_creator: int = 3, kinds: bool = True) -> dict:
    """The winning look groups and their creators with real scraped pictures, ranked by the group's view pull; plus the gaps."""
    import looks as L
    sp = (_read(MARKET_STATE / "market_space.json", {}) or {}).get("look") or {}
    reels = (_read(MARKET_STATE / "sourcing.json", {}) or {}).get("reels") or {}
    by_c: dict = {}
    for code, r in reels.items():
        h = str((r or {}).get("creator") or "").lower()
        if h:
            by_c.setdefault(h, []).append((code, r))
    groups = [(gid, g) for gid, g in (sp.get("groups") or {}).items() if g.get("level") == "fine" and g.get("status") == "live"]
    tops = L.creator_tops([h for _, g in groups for h in g.get("members") or []])
    doc = _read(Path(LOOKS_PATH) if LOOKS_PATH else L.MODEL_LOOKS, {}) or {}
    ours = {mid: L.her_fixed(mid, doc) for mid in ((doc.get("models") or {}) if isinstance(doc.get("models"), dict) else {})}
    kc = dict(load()["pic_kind"]) if kinds else {}
    out = []
    for gid, g in groups:
        mem = [str(h).lower() for h in g.get("members") or []]
        rs = [r for h in mem for _, r in by_c.get(h, [])]
        views = sum(int(r.get("views") or 0) for r in rs)
        xs = [float(r["x"]) for r in rs if isinstance(r.get("x"), (int, float))]
        creators = []
        for h in sorted(mem, key=lambda h: -sum(int(r.get("views") or 0) for _, r in by_c.get(h, []))):
            pics = []
            prof = MARKET_ROOT / h / "profile"
            for code, r in sorted(by_c.get(h, []), key=lambda cr: -int(cr[1].get("views") or 0)):
                f = MARKET_ROOT / h / "frames" / f"{code}_0.jpg"
                if f.is_file():
                    pics.append(f"mk:{h}:frames/{code}_0.jpg")
                if len(pics) >= pics_per_creator:
                    break
            if prof.is_dir():
                pics += [f"mk:{h}:profile/{p.name}" for p in sorted(prof.glob("shot_*.jpg"))[:2]]
            if not pics:
                continue
            rows = [{"id": p, "kind": _picture_kind(str(MARKET_ROOT / h / p.split(":", 2)[2]), kc) if kinds else None} for p in pics]
            creators.append({"handle": h, "look": _words(tops.get(h)), "views": sum(int(r.get("views") or 0) for _, r in by_c.get(h, [])),
                             "traits": {k: v for k, v in (tops.get(h) or {}).items() if k in L.DIMS}, "pictures": rows})
            if len(creators) >= per_group:
                break
        fx = L.group_fixed(mem, tops)
        mine = [mid for mid, her in ours.items() if all(her.get(k) and her.get(k) == fx.get(k) for k in ("face", "build"))]
        out.append({"id": gid, "name": g.get("name"), "creators_n": len(mem), "reels": len(rs), "views": views,
                    "median_x": round(statistics.median(xs), 2) if xs else None, "fixed": fx, "ours": mine, "creators": creators})
    out.sort(key=lambda x: -x["views"])
    if kinds:
        _mutate(lambda d: d.__setitem__("pic_kind", dict(list(kc.items())[-2000:])))
    return {"at": sp.get("at"), "basis": "views of the creators' recorded Reels (state/sourcing.json), MEASURED",
            "groups": out[:max_groups], "gaps": [{"id": x["id"], "name": x["name"], "views": x["views"]} for x in out if not x["ours"]][:5]}


# ------------------------------------------------------------------ 2. her spec (codebook fields, options where picks disagree)
SPEC_DIMS = ("face", "build", "chest", "ethnic", "age", "hair_colour", "hair_length")
_SYN = {"brunette": ("hair_colour", "dark_brown"), "blond": ("hair_colour", "blonde"), "redhead": ("hair_colour", "red"),
        "ginger": ("hair_colour", "red"), "long hair": ("hair_length", "long"), "short hair": ("hair_length", "short"),
        "shoulder length": ("hair_length", "shoulder"), "thick": ("build", "curvy"), "toned": ("build", "athletic"), "skinny": ("build", "slim")}


def draft_spec(picks, notes: str = "", tops: dict | None = None) -> dict:
    """Pure-ish: the spec from the picked creators (handles or picture ids) and his words. One value where they agree; options where not."""
    import looks as L
    check_text(notes)
    hs = []
    for p in picks or []:
        p = str(p or "")
        h = p.split(":", 2)[1] if p.startswith("mk:") and p.count(":") >= 2 else (p.lower() if HANDLE_RE.match(p.lower()) else "")
        if h and h not in hs:
            hs.append(h)
    tops = tops if tops is not None else (L.creator_tops(hs) if hs else {})
    spec = {"from": hs}
    for dim in SPEC_DIMS:
        vals = [tops.get(h, {}).get(dim) for h in hs]
        clear = sorted({v for v in vals if v in L.DIMS[dim]})
        spec[dim] = {"value": clear[0] if len(clear) == 1 else None, "options": clear if len(clear) > 1 else [],
                     "allowed": list(L.DIMS[dim])}
    low = " " + str(notes or "").lower() + " "
    for dim in SPEC_DIMS:
        for v in L.DIMS[dim]:
            words = {v.replace("_", " "), L.LABEL.get(v, "").lower()} - {""}
            if dim == "hair_length" and v in ("long", "short"):
                words = {v + " hair"}
            if any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in words):
                spec[dim].update(value=v, options=[], by="his words")
    for w, (dim, v) in _SYN.items():
        if re.search(r"\b" + re.escape(w) + r"\b", low):
            spec[dim].update(value=v, options=[], by="his words")
    spec["features"] = str(notes or "").strip()[:300]
    return spec


def spec_set(spec: dict, field: str, value) -> dict:
    """He taps a chip: one codebook value for one field (adult age bands only, as the codebook has them)."""
    import looks as L
    if field in SPEC_DIMS:
        if value not in L.DIMS[field]:
            raise Refused(f"{field.replace('_', ' ')} is one of: {', '.join(L.DIMS[field])}.")
        spec = dict(spec)
        spec[field] = dict(spec.get(field) or {}, value=value, options=[], by="Vincent")
        return spec
    if field in ("features", "vibe"):
        check_text(value)
        return dict(spec, **{field: str(value or "").strip()[:300]})
    raise Refused("Unknown field.")


def save_spec(draft_id: str, spec: dict, by) -> dict:
    _owner(by)
    draft_model(draft_id)
    check_text(json.dumps(spec, ensure_ascii=False))
    return _mutate(lambda d: d["drafts"].setdefault(str(draft_id), {}).__setitem__("spec", dict(spec, at=_now())) or d["drafts"][str(draft_id)]["spec"])


# ------------------------------------------------------------------ 3. prompts: step 1 = short template (his default, editable); set = the agent
# The ONE config place for the step-1 template (Vincent may change it: config op "template", stored in state/model_maker.json "config").
# {face} {body} {hair} {outfit} {pose} become "image 1", "images 2 and 3" ... in the order the pictures are sent; a part he did not pick
# is left out with its words. One phrasing per model: Nano Banana reads plain sentences, GPT Image takes "image N" roles in a list.
BASE_TEMPLATES = {
    "nano-banana-2.1": "A picture of the woman with the face from {face} and the body from {body}{hair}{outfit}{pose}, as a portrait in a selfie style.",
    "gpt-image-2.6": "Selfie-style portrait of one woman. Face: {face}. Body: {body}.{hair}{outfit}{pose}",
}
_PART = {"nano-banana-2.1": {"hair": ", the hair from {n}", "outfit": ", wearing the outfit from {n}", "pose": ", in the pose from {n}"},
         "gpt-image-2.6": {"hair": " Hair: {n}.", "outfit": " Outfit: {n}.", "pose": " Pose: {n}."}}
BASE_CANDIDATES = 3              # TARGET: one click = 3 candidates (neither live schema has a number-of-images or seed setting: 3 calls)
SET_STEPS = ("face", "body", "sheet")          # the order of the set; all three use ONLY her picked base picture
SET_ROLE = {"face": "face_close", "body": "identity", "sheet": "sheet"}   # core/models.REF_FILES roles the machine reads (pick)
SET_LABEL = {"face": "Face close-up", "body": "Face with body", "sheet": "Body reference sheet"}
WRITER_TIMEOUT_S = 300           # TARGET: the agent writer's one turn; after that the job is "the writer did not answer" (retry)
WRITER_HOOK = None               # tests: fn(prompt, images) -> str


def _nums(ns: list) -> str:
    ns = [str(n) for n in ns]
    return ("image " + ns[0]) if len(ns) == 1 else ("images " + ", ".join(ns[:-1]) + " and " + ns[-1])


def order_refs(refs) -> list:
    """[{slot, id}] in slot order (face, body, hair, outfit, pose); the payload's images follow this order."""
    rows = []
    for r in refs or []:
        if not isinstance(r, dict) or r.get("slot") not in SLOTS or not r.get("id"):
            raise Refused("Each picture needs a slot: face, body, hair, outfit or pose.")
        rows.append({"slot": r["slot"], "id": str(r["id"])})
    rows.sort(key=lambda r: SLOTS.index(r["slot"]))
    if len(rows) > MAX_REFS:
        raise Refused(f"At most {MAX_REFS} pictures at once.")
    return rows


def templates() -> dict:
    cfg = (load().get("config") or {}).get("base_templates") or {}
    return {k: str(cfg.get(k) or v) for k, v in BASE_TEMPLATES.items()}


def set_template(family: str, text: str, by) -> dict:
    _owner(by)
    if family not in FAMILIES:
        raise Refused("Unknown image model.")
    text = str(text or "").strip()
    check_text(text)
    if not text or "{face}" not in text:
        raise Refused("The template needs {face} where the face pictures go.")

    def fn(d):
        c = d.setdefault("config", {}).setdefault("base_templates", {})
        c[family] = text[:600]
        return dict(c)
    return _mutate(fn)


def base_prompt(family: str, refs, words: str = "") -> str:
    """Step 1: the short template with the picked pictures' roles, then his own words (optional), nothing else."""
    if family not in FAMILIES:
        raise Refused("Unknown image model.")
    rows = order_refs(refs)
    by: dict = {}
    for i, r in enumerate(rows):
        by.setdefault(r["slot"], []).append(1 + i)
    if "face" not in by or "body" not in by:
        raise Refused("Pick at least one face and one body picture.")
    fill = {"face": _nums(by["face"]), "body": _nums(by["body"])}
    for s in ("hair", "outfit", "pose"):
        fill[s] = _PART[family][s].format(n=_nums(by[s])) if s in by else ""
    text = templates()[family].format(**fill)
    w = str(words or "").strip()
    return (text + (" " + w if w else "")).strip()


# -------- the agent writer: the existing vision path (clients/codex_client.run_text: the authenticated Codex CLI, read-only, local
# pictures passed with --image; already used by core/analyst.py and core/kling_mc.py). No new paid integration, no Google project.
_STYLE = {"nano-banana-2.1": "Nano Banana 2.1 (Google): plain, specific sentences; refer to the input picture as 'image 1'; 50-120 words.",
          "gpt-image-2.6": "GPT Image 2.6 (OpenAI): a short structured brief (subject, reference use of 'image 1', framing, light, clothing, "
                           "background, what must stay the same); 70-150 words."}
_SET_FORMAT = {
    "face": "FACE CLOSE-UP: her head and shoulders fill a portrait (3:4) frame, looking into the camera, soft daylight, simple indoor "
            "background, like a close selfie; the exact same face, eyes, lips, skin and hair as image 1.",
    "body": "FACE WITH BODY: a casual phone selfie from mid-thigh up in a bright bedroom or hotel room, portrait (3:4), her face and her "
            "whole body shape both clearly visible, fitted plain top; the exact same woman as image 1.",
    "sheet": "BODY REFERENCE SHEET: one collage on a plain warm light-grey studio backdrop, portrait (4:5): top row three full-body standing "
             "views (front, three-quarter left, three-quarter right), bottom row a full-body back view and a head-and-shoulders close-up; "
             "small panel numbers 1-5 and a caption 'MODEL REFERENCE SHEET' at the bottom; barefoot, a fitted plain athletic set so the body "
             "shape reads; the exact same face, hair and body proportions as image 1 in every panel.",
}


def _writer_brief(family: str, words: str, stage: str, slots: list | None = None) -> str:
    style = _STYLE[family]
    w = str(words or "").strip()
    if stage == "base":
        order = "; ".join(f"image {i + 1} = {s}" for i, s in enumerate(slots or []))
        task = ("Rewrite this into ONE image-generation prompt for one photorealistic picture of one new, original woman (fictional) "
                "made from the attached reference pictures (" + order + "): the face from the face picture(s) as inspiration for a new "
                "face, the body shape from the body picture(s), other pictures only for their part; a portrait in a selfie style. Look at "
                "the pictures and name what you see that matters (face shape, eyes, hair, build, skin tone). Reply with JSON only: "
                '{"base": "<prompt>", "notes": "<one line: what you took from each picture>"}')
    else:
        task = ("Image 1 is her picked base picture. Write THREE image-edit prompts that each use ONLY image 1 as the reference so she stays "
                "the same woman, one per format:\n- face: " + _SET_FORMAT["face"] + "\n- body: " + _SET_FORMAT["body"] + "\n- sheet: "
                + _SET_FORMAT["sheet"] + "\nLook at image 1 and name what must stay the same (face shape, eyes, hair colour and length, "
                "skin tone, build). Reply with JSON only: "
                '{"face": "<prompt>", "body": "<prompt>", "sheet": "<prompt>", "notes": "<one line>"}')
    return ("You write prompts for the image model " + style + "\n" + task + "\nRules: no real person's name; "
            "do not add age words unless his brief has them. His brief (keep every point of it, in his words where you can):\n<<<\n"
            + (w or "(none)") + "\n>>>")


def write_prompts(draft_id: str, family: str, words: str, by, *, stage: str = "set", refs=None, job_id: str = "") -> dict:
    """Record a writer job (status 'writing'); run_writer() does the agent turn. stage 'set' (from her picked base picture) or 'base'
    (the optional 'have the agent rewrite this' button on step 1)."""
    _owner(by)
    draft_model(draft_id)
    if family not in FAMILIES:
        raise Refused("Unknown image model.")
    if stage not in ("set", "base"):
        raise Refused("Unknown step.")
    check_text(words)
    d = load()
    rec = d["drafts"].get(str(draft_id)) or {}
    if stage == "set":
        base = rec.get("base")
        if not base:
            raise Refused("Pick her base picture first.")
        pics = [resolve_pic("mm:" + current_of(rec, base), draft_id, d)]   # her base as it stands after body edits
        slots = ["her base picture"]
    else:
        rows = order_refs(refs)
        handles = _market_handles() if any(r["id"].startswith("mk:") for r in rows) else set()
        pics = [resolve_pic(r["id"], draft_id, d, handles) for r in rows]
        slots = [r["slot"] for r in rows]
        if not pics:
            raise Refused("Pick her face and body pictures first.")
    job_id = job_id or ("w" + uuid.uuid4().hex[:12])
    job = {"job_id": job_id, "kind": "write", "stage": stage, "draft": str(draft_id), "family": family, "words": str(words or ""),
           "images": [p["path"] for p in pics], "image_ids": [p["id"] for p in pics], "slots": slots, "base": rec.get("base"),
           "status": "writing", "by": by, "at": _now(), "writer": "Codex CLI (clients/codex_client.run_text, vision)"}
    _mutate(lambda dd: dd["drafts"].setdefault(str(draft_id), {}).setdefault("writes", {}).__setitem__(job_id, job))
    return job


def run_writer(draft_id: str, job_id: str) -> dict:
    """One agent turn for a writer job. Timeout = 'the writer did not answer' (no template fallback); his words go in as the brief."""
    job = ((load()["drafts"].get(str(draft_id)) or {}).get("writes") or {}).get(job_id)
    if not job:
        raise Refused("No such writer job.")
    if job.get("status") == "done":
        return job
    brief = _writer_brief(job["family"], job["words"], job["stage"], job.get("slots"))
    upd = {}
    try:
        if WRITER_HOOK is not None:
            raw = WRITER_HOOK(brief, job["images"])
        else:
            import codex_client as CC
            raw = CC.run_text(brief, images=job["images"], timeout=WRITER_TIMEOUT_S, cwd=ROOT)
        m = re.search(r"\{.*\}", raw or "", re.DOTALL)
        out = json.loads(m.group(0)) if m else None
        keys = ("base",) if job["stage"] == "base" else SET_STEPS
        if not isinstance(out, dict) or not all(isinstance(out.get(k), str) and out[k].strip() for k in keys):
            upd = {"status": "no_answer", "error": "The writer's answer had no usable prompts. Try again, or type the prompt yourself."}
        else:
            prompts = {k: out[k].strip()[:MAX_PROMPT] for k in keys}
            bad = [k for k, v in prompts.items() if minor_hit(v)]
            if bad:
                upd = {"status": "no_answer", "error": "The writer's prompt broke the content rules. Try again, or type it yourself."}
            else:
                upd = {"status": "done", "prompts": prompts, "notes": str(out.get("notes") or "")[:400], "raw": (raw or "")[-3000:]}
    except Exception as exc:  # noqa: BLE001  (subprocess.TimeoutExpired, Codex not signed in, ...)
        upd = {"status": "no_answer", "error": "The writer did not answer (" + type(exc).__name__ + "). Try again, or type the prompt yourself."}
    upd["done_at"] = _now()

    def fn(d):
        j = d["drafts"][str(draft_id)]["writes"][job_id]
        j.update(upd)
        return dict(j)
    return _mutate(fn)


def spawn(args: list) -> None:
    """Background work (agent turns, paid calls that take minutes) runs in its own process, never inside a dashboard request."""
    import subprocess
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *args], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, cwd=str(ROOT))


# ------------------------------------------------------------------ 4. generate (one paid call, once only)
def spend(now: datetime | None = None) -> dict:
    now = (now or datetime.now(timezone.utc)).astimezone(ICT)
    day = now.strftime("%Y-%m-%d")
    wk0 = (now - timedelta(days=now.weekday())).strftime("%Y-%m-%d")
    t = w = 0.0
    n = 0
    for row in load()["ledger"]:
        c = row.get("cost_usd")
        dd = str(row.get("day") or "")
        if isinstance(c, (int, float)):
            if dd == day:
                t += c
                n += 1
            if dd >= wk0:
                w += c
    return {"today_usd": round(t, 3), "today_calls": n, "week_usd": round(w, 3), "day": day,
            "basis": "WaveSpeed's own price for each call (price check), summed from the ledger"}


def _resolve_model(model: str, has_refs: bool) -> str:
    if model in FAMILIES:
        return FAMILIES[model]["edit" if has_refs else "t2i"]
    if model not in ALLOWED:
        raise Refused("That image model is not on the allowed list.")
    kind = ALLOWED[model][1]
    if has_refs and kind != "edit":
        return FAMILIES[ALLOWED[model][0]]["edit"]
    if not has_refs and kind == "edit":
        raise Refused("Pick at least one picture for this model, or use its text-only version.")
    return model


def generate(draft_id: str, model: str, params: dict | None, prompt: str, by, *, refs=None, request_id: str = "",
             shot: str = "sheet", kind: str = "make", parent: str | None = None) -> dict:
    """One WaveSpeed call for a draft model. Refuses before any call on: switch off, not Vincent, not a draft, a model off the allowlist,
    a setting the live schema does not have, a picture from outside the allowed set, an explicit under-18 or explicit-content prompt."""
    if not enabled():
        raise Refused("The model maker is switched off.")
    _owner(by)
    if not REQ_RE.match(str(request_id or "")):
        raise Refused("Each Generate press needs its own request id.")
    draft_model(draft_id)
    text = str(prompt or "").strip()
    if not text:
        raise Refused("The prompt is empty.")
    if len(text) > MAX_PROMPT:
        raise Refused(f"The prompt is over {MAX_PROMPT} characters.")
    check_text(text)
    rows = order_refs(refs)
    mid = _resolve_model(model, bool(rows))
    cleaned = check_params(mid, params or {})
    d0 = load()
    prior = d0["calls"].get(request_id)
    if prior:
        if prior.get("status") == "done":
            return dict(prior["result"], replayed=True)
        if prior.get("status") == "failed" and not prior.get("charged"):
            raise Refused("That press already failed: " + str(prior.get("error") or "") + " Press Generate again for a new try.")
        raise Refused("That press is still open at WaveSpeed (" + str(prior.get("status")) + "). It is checked by its prediction id, "
                      "never sent twice.")
    handles = _market_handles() if any(r["id"].startswith("mk:") for r in rows) else set()
    pics = [dict(resolve_pic(r["id"], draft_id, d0, handles), slot=r["slot"]) for r in rows]

    def claim(d):
        if request_id in d["calls"]:
            raise Refused("That press is already being made.")
        d["calls"][request_id] = {"status": "uploading", "at": _now(), "draft": str(draft_id), "model": mid, "by": by}
    _mutate(claim)

    def mark(**kw):
        _mutate(lambda d: d["calls"][request_id].update(kw, at=_now()))

    try:
        urls = [_upload(Path(p["path"])) for p in pics]
    except Exception as exc:  # noqa: BLE001
        mark(status="failed", charged=False, error="a picture could not be sent to WaveSpeed: " + str(exc)[:120])
        raise Refused("A picture could not be sent to WaveSpeed. Nothing was made or charged.")
    payload = {"prompt": text, **cleaned}
    if urls:
        payload["images"] = urls
    cost, cost_src = quote(mid, payload)
    mark(status="submitting", cost_usd=cost, cost_source=cost_src)
    try:
        st, j = _http("POST", "/" + mid, payload, SUBMIT_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001  (a timeout here may still have been accepted: uncertain, never resubmitted)
        mark(status="uncertain", error="no answer to the submit: " + type(exc).__name__)
        _ledger(request_id, draft_id, mid, cleaned, text, pics, None, cost, cost_src, by, kind, parent, "uncertain")
        raise Refused("WaveSpeed did not answer. It may still make the picture; it is checked, never sent twice.")
    if st != 200:
        err = _plain_error(st, j, "submit")
        mark(status="failed", charged=False, error=err)
        raise Refused(err)
    data = (j or {}).get("data") or j or {}
    pred = data.get("id")
    mark(status="submitted", prediction_id=pred)
    outs = _outs(data)
    waited = 0.0
    while not outs:
        if str(data.get("status") or "").lower() in ("failed", "error", "cancelled"):
            err = "WaveSpeed could not make it: " + str(data.get("error") or "no reason given")[:200]
            mark(status="failed", charged=False, error=err)
            raise Refused(err)
        if waited >= POLL_MAX_S or not pred:
            mark(status="uncertain", error="still running after %ds" % int(waited))
            _ledger(request_id, draft_id, mid, cleaned, text, pics, pred, cost, cost_src, by, kind, parent, "uncertain")
            raise Refused("WaveSpeed is still making it. It is checked by its id later, never sent twice.")
        SLEEP(POLL_EVERY_S)
        waited += POLL_EVERY_S
        try:
            st, j = _http("GET", f"/predictions/{pred}/result", None, 30)
        except Exception:  # noqa: BLE001
            continue
        data = (j or {}).get("data") or j or {}
        outs = _outs(data)
    try:
        raw = _download(outs[0])
        f = _store_image(draft_id, raw)
    except Exception as exc:  # noqa: BLE001
        mark(status="uncertain", error="made but not saved: " + str(exc)[:120], output=outs[0])
        _ledger(request_id, draft_id, mid, cleaned, text, pics, pred, cost, cost_src, by, kind, parent, "made, not saved")
        raise Refused("WaveSpeed made it but it could not be saved here. It is kept on the ledger to fetch again.")
    iid = f.stem
    img = {"id": iid, "file": str(f), "model": mid, "family": ALLOWED[mid][0], "params": cleaned, "prompt": text, "shot": shot,
           "refs": [{"slot": p["slot"], "id": p["id"], "handle": p.get("handle")} for p in pics], "cost_usd": cost, "cost_source": cost_src,
           "prediction_id": pred, "request_id": request_id, "kind": kind, "parent": parent, "by": by, "at": _now()}
    result = {"ok": True, "image": img, "spend": None}

    def done(d):
        d["drafts"].setdefault(str(draft_id), {}).setdefault("images", {})[iid] = img
        d["calls"][request_id].update(status="done", result={"ok": True, "image": img}, at=_now())
    _mutate(done)
    _ledger(request_id, draft_id, mid, cleaned, text, pics, pred, cost, cost_src, by, kind, parent, "done", iid)
    result["spend"] = spend()
    return result


def _outs(data: dict) -> list:
    v = (data or {}).get("outputs") or (data or {}).get("output")
    if isinstance(v, str):
        return [v]
    return [x if isinstance(x, str) else (x or {}).get("url") for x in (v or []) if x]


def _store_image(draft_id: str, raw: bytes) -> Path:
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    im.load()
    ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(im.format or "", ".png")
    folder = IMG_ROOT / str(draft_id)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / ("i" + uuid.uuid4().hex[:12] + ext)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_bytes(raw)
    os.chmod(tmp, 0o644)
    os.replace(tmp, f)
    return f


def _ledger(rid, draft_id, mid, params, prompt, pics, pred, cost, cost_src, by, kind, parent, status, image_id=None):
    now = datetime.now(timezone.utc)
    row = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": now.astimezone(ICT).strftime("%Y-%m-%d"), "request_id": rid,
           "draft": str(draft_id), "model": mid, "params": params, "prompt": prompt[:2000],
           "refs": [{"slot": p["slot"], "id": p["id"]} for p in pics], "prediction_id": pred, "cost_usd": cost,
           "cost_source": cost_src, "by": by, "kind": kind, "parent": parent, "status": status, "image": image_id}

    def add(d):
        if any(r.get("request_id") == rid and r.get("status") == status for r in d["ledger"]):
            return
        d["ledger"].append(row)
        d["ledger"] = d["ledger"][-5000:]
    _mutate(add)


# ------------------------------------------------------------------ 5. step 1: her base picture (3 candidates a click), then pick it
def make_base(draft_id: str, family: str, prompt: str, refs, by, *, request_id: str, params=None, n: int = BASE_CANDIDATES) -> dict:
    """One click = n candidates (n calls: neither model's live schema has a number-of-images or seed setting). Each call has its own
    once-only key (<request_id>.1 .. .n); a failed call stops the click and keeps the finished ones."""
    if family not in FAMILIES:
        raise Refused("Unknown image model.")
    if not order_refs(refs):
        raise Refused("Pick at least one face and one body picture.")
    made, err = [], None
    for i in range(1, max(1, min(int(n), BASE_CANDIDATES)) + 1):
        try:
            r = generate(draft_id, family, params, prompt, by, refs=refs, request_id=f"{request_id}.{i}", kind="base")
            made.append(r["image"]["id"])
        except Refused as exc:
            err = str(exc)
            break
    return {"ok": not err, "images": made, "error": err, "spend": spend()}


def _tree(rec: dict, root: str) -> dict:
    return ((rec.get("edits") or {}).get(root)) or {"root": root, "steps": [], "cursor": root, "redo": []}


def current_of(rec: dict, root: str) -> str:
    """The picture as it stands after his body edits (the cursor of its history); the original when never edited."""
    return _tree(rec, root).get("cursor") or root


def pick_base(draft_id: str, image_id: str, by) -> dict:
    _owner(by)
    draft_model(draft_id)
    d = load()
    img = ((d["drafts"].get(str(draft_id)) or {}).get("images") or {}).get(str(image_id))
    if not img or img.get("kind") not in ("base", "body") or not IMG_ID_RE.match(str(image_id)):
        raise Refused("Pick one of her step-1 pictures as her base.")
    _mutate(lambda dd: dd["drafts"].setdefault(str(draft_id), {}).update(base=str(image_id), base_at=_now()))
    return {"ok": True, "base": str(image_id), "set_stale": set_status(draft_id)["stale"]}


def set_status(draft_id: str) -> dict:
    """The set and whether it was made from an older picture (a new base pick, or a body edit on the base after the set was made)."""
    rec = load()["drafts"].get(str(draft_id)) or {}
    base = rec.get("base")
    cur = current_of(rec, base) if base else None
    s = rec.get("set") or {}
    stale = bool(s.get("from") and cur and s.get("from") != cur)
    return {"base": base, "base_now": cur, "set": s, "stale": stale,
            "why": "made from an older picture of her" if stale else None}


# ------------------------------------------------------------------ 6. step 2: one click makes her set from ONLY her base picture
def make_set(draft_id: str, family: str, prompts: dict, by, *, request_id: str, steps=SET_STEPS, params=None, job_id: str | None = None) -> dict:
    """face close-up, face with body, body sheet, in that order, each an image edit of her CURRENT base picture (after body edits) only.
    A failed step stops the set there with its error; finished steps stay. Each step has its own once-only key."""
    rec = load()["drafts"].get(str(draft_id)) or {}
    base = rec.get("base")
    if not base:
        raise Refused("Pick her base picture first.")
    src = current_of(rec, base)
    steps = [s for s in SET_STEPS if s in (steps or ())]
    if not steps:
        raise Refused("Nothing to make.")
    for s in steps:
        if not str((prompts or {}).get(s) or "").strip():
            raise Refused(f"The {SET_LABEL[s].lower()} prompt is empty: let the writer write it, or type it.")
    done, err = {}, None
    for s in steps:
        try:
            r = generate(draft_id, family, params, prompts[s], by, refs=[{"slot": "face", "id": "mm:" + src}],
                         request_id=f"{request_id}.{s}", kind="set:" + s, parent=src)
            done[s] = r["image"]["id"]
        except Refused as exc:
            err = f"{SET_LABEL[s]} failed: {exc}"
            break

    def fn(d):
        rr = d["drafts"].setdefault(str(draft_id), {})
        cur = dict(rr.get("set") or {})
        if cur.get("from") != src:
            cur = {"from": src, "base": base, "slots": {}}
        for s, iid in done.items():
            cur["slots"].setdefault(s, [])
            if any(e.get("image") == iid for e in cur["slots"][s]):   # a retried press (same key) is recorded once
                continue
            cur["slots"][s].append({"image": iid, "prompt_job": job_id, "family": family, "request_id": f"{request_id}.{s}", "at": _now()})
        cur["at"], cur["error"] = _now(), err
        rr["set"] = cur
        return cur
    out = _mutate(fn)
    return {"ok": not err, "made": done, "error": err, "set": out, "spend": spend()}


# ------------------------------------------------------------------ 7. refine (his words, exactly) on a picture this flow made
def refine(draft_id: str, image_id: str, instruction: str, family: str, by, *, refs=None, params=None, request_id: str = "") -> dict:
    """Image edit of a picture THIS flow made (image 1); market pictures may join only in body / hair / outfit / pose. The prompt sent is
    exactly his instruction."""
    _owner(by)
    if not IMG_ID_RE.match(str(image_id or "")):
        raise Refused("Only pictures this flow made for her can be refined.")
    resolve_pic("mm:" + image_id, draft_id)
    extra = order_refs(refs)
    if any(r["slot"] not in REFINE_SLOTS for r in extra):
        raise Refused("When refining, extra pictures go in body, hair, outfit or pose.")
    if not str(instruction or "").strip():
        raise Refused("Say what to change.")
    rows = [{"slot": "face", "id": "mm:" + image_id}] + extra
    return generate(draft_id, family, params, str(instruction).strip(), by, refs=rows, request_id=request_id, kind="refine", parent=image_id)


# ------------------------------------------------------------------ 8. the Body tool: Seedream edits the same picture, with a history
BODY_FAMILY = "seedream-5.5"
BODY_PARTS = {
    "chest": {-2: "a clearly smaller bust", -1: "a slightly smaller bust", 1: "a slightly fuller bust", 2: "a clearly fuller bust"},
    "waist": {-2: "a clearly narrower waist", -1: "a slightly narrower waist", 1: "a slightly wider waist", 2: "a clearly wider waist"},
    "hips": {-2: "clearly narrower hips", -1: "slightly narrower hips", 1: "slightly wider, fuller hips", 2: "clearly wider, fuller hips"},
}
BODY_NAMES = {"chest": "bust", "waist": "waist", "hips": "hips"}


def body_instruction(controls: dict, extra: str = "") -> str:
    """The edit text built from his steps (-2..+2 per part): only the named parts change; face, pose, outfit, light, background stay."""
    picked = []
    for part, v in (controls or {}).items():
        if part not in BODY_PARTS:
            raise Refused("Body controls are chest, waist and hips.")
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise Refused("Each body control is a step from -2 to +2.")
        if v < -2 or v > 2:
            raise Refused("Each body control is a step from -2 to +2.")
        if v:
            picked.append((part, v))
    extra = str(extra or "").strip()
    check_text(extra)
    if not picked and not extra:
        raise Refused("Move a control or write what to change.")
    names = [BODY_NAMES[p] for p, _ in picked]
    text = "Edit image 1."
    if picked:
        text += " Give her " + ", ".join(BODY_PARTS[p][v] for p, v in picked) + ". Change only her " + ", ".join(names) + "."
    if extra:
        text += " " + extra.rstrip(".") + "."
    text += " Keep her face, identity, pose, outfit, lighting, background and framing exactly the same."
    return text


def body_edit(draft_id: str, image_id: str, controls: dict, by, *, extra: str = "", family: str = BODY_FAMILY, request_id: str = "",
              params=None) -> dict:
    """One Apply: the picture he is looking at (the cursor of that picture's history) is edited; the result becomes the new cursor.
    image_id = the ORIGINAL picture (the history root) or any step in its history (branch from there)."""
    _owner(by)
    d = load()
    rec = d["drafts"].get(str(draft_id)) or {}
    root, start = _root_of(rec, str(image_id)), str(image_id)
    if not root:
        raise Refused("The Body tool only edits pictures this flow made for her.")
    if start == root:
        start = current_of(rec, root)
    text = body_instruction(controls, extra)
    r = generate(draft_id, family, params, text, by, refs=[{"slot": "body", "id": "mm:" + start}], request_id=request_id,
                 kind="body", parent=start)
    iid = r["image"]["id"]

    def fn(dd):
        rr = dd["drafts"].setdefault(str(draft_id), {})
        t = _tree(rr, root)
        if any(s["image"] == iid for s in t["steps"]):
            return t
        t["steps"].append({"image": iid, "parent": start, "controls": {k: int(v) for k, v in (controls or {}).items() if int(v)},
                           "extra": str(extra or "").strip(), "instruction": text, "model": r["image"]["model"],
                           "cost_usd": r["image"]["cost_usd"], "file": r["image"]["file"], "request_id": request_id, "at": _now()})
        t["cursor"], t["redo"] = iid, []
        rr.setdefault("edits", {})[root] = t
        return t
    t = _mutate(fn)
    return {"ok": True, "image": r["image"], "history": t, "set_stale": set_status(draft_id)["stale"], "spend": spend()}


def _root_of(rec: dict, image_id: str) -> str | None:
    imgs = rec.get("images") or {}
    if image_id in (rec.get("edits") or {}):
        return image_id
    for root, t in (rec.get("edits") or {}).items():
        if any(s["image"] == image_id for s in t.get("steps") or []):
            return root
    return image_id if image_id in imgs else None


def history(draft_id: str, image_id: str, action: str, by, *, to: str | None = None) -> dict:
    """undo (back one step), redo (forward again), original (back to the untouched picture), go (to any step: the next edit branches
    from there). Moves the cursor only: no call, no cost, nothing deleted."""
    _owner(by)
    draft_model(draft_id)

    def fn(d):
        rr = d["drafts"].setdefault(str(draft_id), {})
        root = _root_of(rr, str(image_id))
        if not root:
            raise Refused("No such picture.")
        t = _tree(rr, root)
        by_img = {s["image"]: s for s in t["steps"]}
        cur = t["cursor"]
        if action == "undo":
            if cur == root:
                raise Refused("Nothing to undo.")
            t["redo"] = [cur] + list(t.get("redo") or [])
            t["cursor"] = by_img[cur]["parent"]
        elif action == "redo":
            if not t.get("redo"):
                raise Refused("Nothing to redo.")
            nxt = t["redo"][0]
            if by_img.get(nxt, {}).get("parent") != cur:
                t["redo"] = []
                raise Refused("Nothing to redo.")
            t["cursor"], t["redo"] = nxt, t["redo"][1:]
        elif action == "original":
            t["redo"], t["cursor"] = ([cur] if cur != root else []), root
        elif action == "go":
            if to != root and to not in by_img:
                raise Refused("That step is not in this picture's history.")
            t["cursor"], t["redo"] = to, []
        else:
            raise Refused("Unknown history action.")
        rr.setdefault("edits", {})[root] = t
        return dict(t)
    t = _mutate(fn)
    return {"ok": True, "history": t, "set_stale": set_status(draft_id)["stale"]}


# ------------------------------------------------------------------ 9. compare
def compare(draft_id: str) -> dict:
    d = load()
    rec = d["drafts"].get(str(draft_id)) or {}
    fam = {k: v["label"] for k, v in FAMILIES.items()}
    url = lambda i: f"/api/model-maker/v1/img?draft={draft_id}&id=mm:{i}"   # noqa: E731
    row = lambda x: {"id": x["id"], "model": fam.get(x.get("family"), x.get("model")), "model_id": x.get("model"),   # noqa: E731
                     "prompt": x.get("prompt"), "cost_usd": x.get("cost_usd"), "refs": x.get("refs"), "kind": x.get("kind"),
                     "parent": x.get("parent"), "at": x.get("at"), "url": url(x["id"])}
    imgs = sorted((rec.get("images") or {}).values(), key=lambda x: x.get("at") or "")
    st = set_status(draft_id)
    refined: dict = {}   # ap1129MX: refine results, under the picture they came from (the screen shows them under that picture)
    for x in imgs:
        if x.get("kind") == "refine" and x.get("parent"):
            refined.setdefault(str(x["parent"]), []).append(row(x))
    writes = rec.get("writes") or {}
    runs = []            # ap1129MX: background runs still running, so a reload (or another browser) finds a press in flight
    for r in (rec.get("runs") or {}).values():
        if r.get("status") != "running":
            continue
        a = r.get("args") or {}
        runs.append({"run": r.get("run"), "kind": r.get("kind"), "at": r.get("at"), "request_id": a.get("request_id"),
                     "image": a.get("image"), "steps": a.get("steps"), "job_id": a.get("job_id"),
                     "stage": (writes.get(a.get("job_id")) or {}).get("stage") if r.get("kind") == "write" else None})
    return {"draft": str(draft_id), "base": st["base"], "base_now": st["base_now"], "set_stale": st["stale"],
            "base_candidates": [row(x) for x in imgs if x.get("kind") == "base"],
            "set": {s: [row(rec["images"][e["image"]]) for e in ((st["set"].get("slots") or {}).get(s) or []) if e["image"] in rec["images"]]
                    for s in SET_STEPS},
            "refined": refined, "runs": runs,
            "edits": rec.get("edits") or {}, "picked": rec.get("picked"), "writes": writes, "spend": spend()}


# ------------------------------------------------------------------ 10. pick her reference pictures
def pick(draft_id: str, picks: dict, by, *, spec: dict | None = None, persona: str | None = None) -> dict:
    """picks = {face: image, body: image, sheet: image} (any of them) -> face_close / identity / sheet through core/models.save_ref, the
    files every render reads for her face. A picked picture is taken as it stands after his body edits. Draft models only."""
    _owner(by)
    m = draft_model(draft_id)
    if not isinstance(picks, dict) or not picks or set(picks) - set(SET_STEPS):
        raise Refused("Pick her pictures as: face, body, sheet.")
    d = load()
    rec = d["drafts"].get(str(draft_id)) or {}
    files = {}
    for k, v in picks.items():
        root = _root_of(rec, str(v))
        files[k] = resolve_pic("mm:" + (current_of(rec, root) if root == str(v) else str(v)), draft_id, d)
    M = _models()
    saved = {}
    for k, p in files.items():
        draft_model(draft_id)   # checked again right before each write: a model that went live meanwhile is never touched
        saved[SET_ROLE[k]] = M.save_ref(draft_id, SET_ROLE[k], Path(p["path"]).read_bytes(), OWNER)
    wrote = []
    spec = spec if spec is not None else (rec.get("spec") or {})
    val = lambda k: (spec.get(k) or {}).get("value") if isinstance(spec.get(k), dict) else None   # noqa: E731
    import looks as L
    if val("ethnic") or val("age"):
        L.fixed_save(OWNER, draft_id, ethnic=val("ethnic"), age=val("age"), path=LOOKS_PATH)
        wrote.append("ethnic look and age band")
    doc = _read(Path(LOOKS_PATH) if LOOKS_PATH else L.MODEL_LOOKS, {}) or {}
    cur = (((doc.get("models") or {}).get(draft_id) or {}).get("codes") or {})
    per = persona or cur.get("persona")
    if per and val("face") and val("build"):
        import market_supply as MSU
        body = {"persona": per, "face": val("face"), "build": val("build"), "chest": val("chest") or "cant_tell"}
        for k in ("hair_colour", "hair_length"):
            if val(k):
                body[k] = val(k)
        MSU.look_save(OWNER, draft_id, body, path=Path(LOOKS_PATH) if LOOKS_PATH else None)
        wrote.append("face, build, chest, hair codes")
    hair = " ".join(L.LABEL.get(v, v.replace("_", " ")).lower() for v in (val("hair_length"), val("hair_colour")) if v)
    if hair:
        M.save_model(draft_id, OWNER, hair_words=hair + " hair")
        wrote.append("hair words")
    def keep(dd):   # ap1129MX: a pick adds to the slots picked before (each save_ref above only replaced its own file)
        rr = dd["drafts"].setdefault(str(draft_id), {})
        pics = dict((rr.get("picked") or {}).get("pics") or {})
        pics.update({k: v["id"] for k, v in files.items()})
        rr["picked"] = {"pics": pics, "by": OWNER, "at": _now(), "spec_saved": wrote}
    _mutate(keep)
    return {"ok": True, "model": draft_id, "name": m.get("name"), "pictures": saved, "spec_saved": wrote}


# ------------------------------------------------------------------ background runs (an Apply / click never waits inside a request)
def _queue(draft_id: str, kind: str, args: dict, by) -> dict:
    rid = "r" + uuid.uuid4().hex[:12]
    run = {"run": rid, "kind": kind, "args": args, "by": by, "status": "running", "at": _now()}
    _mutate(lambda d: d["drafts"].setdefault(str(draft_id), {}).setdefault("runs", {}).__setitem__(rid, run))
    spawn(["run", str(draft_id), rid])
    return run


def do_run(draft_id: str, rid: str) -> dict:
    run = (((load()["drafts"].get(str(draft_id)) or {}).get("runs") or {}).get(rid)) or {}
    if run.get("status") != "running":
        return run
    a, by = run["args"], run["by"]
    try:
        if run["kind"] == "write":
            out = run_writer(draft_id, a["job_id"])
        elif run["kind"] == "base":
            out = make_base(draft_id, a["family"], a["prompt"], a["refs"], by, request_id=a["request_id"], params=a.get("params"))
        elif run["kind"] == "set":
            out = make_set(draft_id, a["family"], a["prompts"], by, request_id=a["request_id"], steps=a.get("steps") or SET_STEPS,
                           params=a.get("params"), job_id=a.get("job_id"))
        elif run["kind"] == "body":
            out = body_edit(draft_id, a["image"], a.get("controls") or {}, by, extra=a.get("extra") or "", family=a.get("family") or BODY_FAMILY,
                            request_id=a["request_id"])
        elif run["kind"] == "refine":
            out = refine(draft_id, a["image"], a["instruction"], a["family"], by, refs=a.get("refs"), request_id=a["request_id"])
        else:
            raise Refused("Unknown run.")
        upd = {"status": "done", "result": out}
    except (Refused, PermissionError, RuntimeError) as exc:
        upd = {"status": "failed", "error": str(exc)[:300]}
    upd["done_at"] = _now()
    return _mutate(lambda d: d["drafts"][str(draft_id)]["runs"][rid].update(upd) or dict(d["drafts"][str(draft_id)]["runs"][rid]))


# ------------------------------------------------------------------ dashboard routes (switch OFF = 404; Vincent only)
def img_file(q: dict, person) -> Path | None:
    if not enabled() or person != OWNER:
        return None
    one = lambda k: str(((q.get(k) or [""])[0]) if isinstance(q.get(k), list) else (q.get(k) or ""))   # noqa: E731
    try:
        return Path(resolve_pic(one("id"), one("draft"))["path"])
    except Exception:  # noqa: BLE001
        return None


def api_get(person, q: dict) -> tuple:
    if not enabled():
        return {"error": "not found"}, 404
    if person != OWNER:
        return {"error": "Only Vincent builds a model."}, 403
    one = lambda k: str(((q.get(k) or [""])[0]) if isinstance(q.get(k), list) else (q.get(k) or ""))   # noqa: E731
    part = one("part") or "view"
    try:
        if part == "models":
            return models(refresh=one("refresh") == "1"), 200
        if part == "inspo":
            return inspirations(), 200
        if part == "run":
            return ((load()["drafts"].get(one("draft")) or {}).get("runs") or {}).get(one("run")) or {"error": "no such run"}, 200
        if part == "compare":
            draft_model(one("draft"))
            return compare(one("draft")), 200
        M = _models()
        drafts = [{"id": m["id"], "name": m.get("name")} for m in M.all_models() if m.get("status") == "draft"
                  and m.get("offer_source") != "business_state"]
        return {"drafts": drafts, "slots": list(SLOTS), "templates": templates(), "body_parts": list(BODY_PARTS),
                "set_steps": [{"key": s, "label": SET_LABEL[s]} for s in SET_STEPS], "spend": spend(), "models": models()}, 200
    except Refused as exc:
        return {"error": str(exc)}, 400
    except RuntimeError as exc:
        return {"error": str(exc)[:300]}, 503


def api_post(person, body: dict) -> tuple:
    if not enabled():
        return {"error": "not found"}, 404
    body = body if isinstance(body, dict) else {}
    op, draft = str(body.get("op") or ""), str(body.get("draft") or "")
    g = lambda k, dflt=None: body.get(k, dflt)   # noqa: E731
    try:
        _owner(person)
        draft_model(draft) if op != "template" else None
        if op == "template":
            return {"ok": True, "templates": set_template(str(g("family") or ""), str(g("text") or ""), person)}, 200
        if op == "base_prompt":
            return {"ok": True, "prompt": base_prompt(str(g("family") or ""), g("refs") or [], str(g("words") or ""))}, 200
        if op == "spec":
            spec = draft_spec(g("picks") or [], str(g("notes") or ""))
            for f, v in (g("set") or {}).items():
                spec = spec_set(spec, f, v)
            return {"ok": True, "spec": save_spec(draft, spec, person)}, 200
        if op == "write":   # the agent: the set prompts (from her base picture) or the optional step-1 rewrite
            job = write_prompts(draft, str(g("family") or ""), str(g("words") or ""), person, stage=str(g("stage") or "set"), refs=g("refs"))
            return {"ok": True, "job": job, "run": _queue(draft, "write", {"job_id": job["job_id"]}, person)}, 200
        if op in ("base", "set", "body", "refine"):
            check_text(json.dumps({k: g(k) for k in ("prompt", "prompts", "extra", "instruction")}, ensure_ascii=False))
            if not REQ_RE.match(str(g("request_id") or "")):
                raise Refused("Each press needs its own request id.")
            if op == "base":
                order_refs(g("refs") or [])
            if op == "set" and not (load()["drafts"].get(draft) or {}).get("base"):
                raise Refused("Pick her base picture first.")
            if op == "body":
                body_instruction(g("controls") or {}, str(g("extra") or ""))
            keys = {"base": ("family", "prompt", "refs", "params"), "set": ("family", "prompts", "steps", "params", "job_id"),
                    "body": ("image", "controls", "extra", "family"), "refine": ("image", "instruction", "family", "refs")}[op]
            args = {k: g(k) for k in keys}
            args["request_id"] = str(g("request_id"))
            return {"ok": True, "run": _queue(draft, op, args, person)}, 200
        if op == "pick_base":
            return pick_base(draft, str(g("image") or ""), person), 200
        if op == "history":
            return history(draft, str(g("image") or ""), str(g("action") or ""), person, to=g("to")), 200
        if op == "pick":
            return pick(draft, g("picks") or {}, person, persona=g("persona")), 200
        return {"error": "unknown op"}, 400
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except Refused as exc:
        return {"error": str(exc)}, 400
    except RuntimeError as exc:
        return {"error": str(exc)[:300]}, 503



# ------------------------------------------------------------------ 11. Bird's-Eye Cockpit v2 Studio extension (live hair/look + draft face/body)
LIVE_ALLOWED_SLOTS = ("hair", "outfit", "look")
BIRTH_SLOTS = ("face", "body", "sheet")
DEFAULT_PRICES = {
    "nano-banana-2.1": 0.03,
    "gpt-image-2.6": 0.04,
    "seedream-5.5": 0.028,
}


def studio_model(model_id: str, slot: str) -> tuple[dict, bool]:
    """Resolve model for Cockpit v2 Studio.
    Live models (e.g. M1 Scarlett) are STRICTLY restricted to hair/look edits — locked face/body can NEVER be mutated.
    Draft models (e.g. M2 Vivian) allow both face/body birth AND hair/look edits."""
    M = _models()
    try:
        m = M.get(str(model_id or ""))
    except Exception:  # noqa: BLE001
        raise Refused("No such model.")
    sl = str(slot or "").strip().lower()
    if sl not in LIVE_ALLOWED_SLOTS + BIRTH_SLOTS:
        raise Refused("Studio slot must be hair, face, or body.")
    is_live = m.get("offer_source") == "business_state" or m.get("status") != "draft"
    if is_live and sl in BIRTH_SLOTS:
        raise Refused(
            f"{m.get('name') or model_id} is {m.get('status') or 'live'}: her locked face and body never change here. "
            "Only hair/look edits are allowed on live models."
        )
    return m, is_live


def live_face_ref(model_id: str) -> Path | None:
    """Primary locked face reference file for a model (M1 uses /var/lib/story-images/refs; M2+ uses refs/<model_id>)."""
    M = _models()
    try:
        m = M.get(str(model_id or ""))
    except Exception:  # noqa: BLE001
        return None
    rdir = M.refs_dir(str(model_id))
    candidates = [rdir / "face_close.jpg", rdir / "identity.jpg"]
    if m.get("offer_source") == "business_state":
        candidates.append(ROOT / "assets" / "refs" / "scarlett_ref.jpg")
    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def studio_catalog(refresh: bool = False) -> list[dict]:
    """Allowed WaveSpeed AI models with live cached per-call prices (zero paid calls; safe fallback if offline)."""
    cached = None
    try:
        cached = models(refresh=refresh)
    except Exception:  # noqa: BLE001
        cached = None
    by_key = {f["key"]: f for f in (cached or {}).get("families") or [] if isinstance(f, dict)}
    out = []
    for key, fam in FAMILIES.items():
        row = by_key.get(key) or {}
        edit_info = row.get("edit") or {}
        t2i_info = row.get("t2i") or {}
        price = edit_info.get("price") if isinstance(edit_info.get("price"), (int, float)) else (
            t2i_info.get("price") if isinstance(t2i_info.get("price"), (int, float)) else DEFAULT_PRICES.get(key, 0.03)
        )
        out.append({
            "key": key,
            "label": fam["label"],
            "edit_id": fam["edit"],
            "t2i_id": fam["t2i"],
            "price_usd": round(float(price), 4),
            "supports_edit": bool(fam["edit"]),
            "supports_t2i": bool(fam["t2i"]),
        })
    return out


def _resolve_market_frame(frame_rel: str) -> dict:
    """Validate and resolve a market frame path under MARKET_ROOT without path traversal."""
    rel = str(frame_rel or "").strip().replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/") or chr(0) in rel:
        raise Refused("Invalid market inspiration frame path.")
    p = (MARKET_ROOT / rel).resolve()
    root_res = MARKET_ROOT.resolve()
    if not str(p).startswith(str(root_res) + os.sep) or not p.is_file():
        raise Refused("That market inspiration frame is not on file.")
    if p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise Refused("Market inspiration must be an image file.")
    handle = rel.split("/", 1)[0]
    return {"id": f"frame:{rel}", "path": str(p), "src": "market_frame", "handle": handle}


def studio_generations(model_id: str, slot: str | None = None) -> list[dict]:
    """List saved studio/modelmaker generations for model_id (newest first)."""
    d = load()
    rec = d["drafts"].get(str(model_id)) or {}
    fam_labels = {k: v["label"] for k, v in FAMILIES.items()}
    imgs = sorted((rec.get("images") or {}).values(), key=lambda x: x.get("at") or "", reverse=True)
    out = []
    for x in imgs:
        fpath = Path(str(x.get("file") or ""))
        if not fpath.is_file():
            continue
        xslot = x.get("slot") or (str(x.get("kind") or "").split(":", 1)[1] if str(x.get("kind") or "").startswith("studio:") else x.get("kind") or "face")
        if slot and xslot != slot and not (slot == "face" and xslot in ("base", "set:face", "face", "refine")):
            continue
        try:
            rel = fpath.resolve().relative_to(IMG_ROOT.resolve()).as_posix()
        except ValueError:
            rel = f"{model_id}/{fpath.name}"
        out.append({
            "id": x["id"],
            "slot": xslot,
            "model": fam_labels.get(x.get("family"), x.get("model")),
            "family": x.get("family"),
            "model_id": x.get("model"),
            "prompt": x.get("prompt"),
            "cost_usd": x.get("cost_usd"),
            "frame_rel": x.get("frame_rel"),
            "at": x.get("at"),
            "url": f"/api/birdseye/v2/media?kind=modelmaker&path={rel}",
        })
    return out


def studio_generate(model_id: str, slot: str, family: str, prompt: str, by, *,
                    frame_rel: str = "", params: dict | None = None, request_id: str = "") -> dict:
    """Run ONE WaveSpeed generation for Bird's-Eye Cockpit v2 Studio.
    - Vincent only, switch enabled, strict content checks, once-only idempotent request_id.
    - Live models (e.g. M1 Scarlett): ONLY hair/look edits using her locked face ref (NEVER mutates face/body).
    - Draft models (e.g. M2 Vivian): face/body birth AND hair/look edits."""
    if not enabled():
        raise Refused("The model maker is switched off.")
    _owner(by)
    m, is_live = studio_model(model_id, slot)
    sl = str(slot).strip().lower()
    if not request_id:
        request_id = "be2-" + uuid.uuid4().hex[:12]
    if not REQ_RE.match(str(request_id)):
        raise Refused("Each Generate press needs a valid request id.")
    text = str(prompt or "").strip()
    if not text:
        raise Refused("The prompt is empty.")
    if len(text) > MAX_PROMPT:
        raise Refused(f"The prompt is over {MAX_PROMPT} characters.")
    check_text(text)
    if family not in FAMILIES:
        raise Refused("Choose one of: nano-banana-2.1, gpt-image-2.6, seedream-5.5.")

    d0 = load()
    prior = d0["calls"].get(request_id)
    if prior:
        if prior.get("status") == "done":
            return dict(prior["result"], replayed=True)
        if prior.get("status") == "failed" and not prior.get("charged"):
            raise Refused("That press already failed: " + str(prior.get("error") or ""))
        raise Refused("That press is still open at WaveSpeed (" + str(prior.get("status")) + ").")

    pics = []
    face_p = live_face_ref(model_id)
    if sl in LIVE_ALLOWED_SLOTS:
        if face_p is None:
            raise Refused(f"{m.get('name') or model_id} has no locked face reference on file yet.")
        pics.append({"id": "ref:face", "path": str(face_p), "src": "locked_face", "handle": None, "slot": "face"})
    elif face_p is not None:
        pics.append({"id": "ref:face", "path": str(face_p), "src": "draft_face", "handle": None, "slot": "face"})
    if str(frame_rel or "").strip():
        mf = _resolve_market_frame(frame_rel)
        mf["slot"] = sl if sl in SLOTS else "hair"
        pics.append(mf)

    mid = _resolve_model(family, bool(pics))
    cleaned = check_params(mid, params) if params else {}

    def claim(d):
        if request_id in d["calls"]:
            raise Refused("That press is already being made.")
        d["calls"][request_id] = {"status": "uploading", "at": _now(), "draft": str(model_id), "model": mid, "slot": sl, "by": by}
    _mutate(claim)

    def mark(**kw):
        _mutate(lambda d: d["calls"][request_id].update(kw, at=_now()))

    try:
        urls = [_upload(Path(p["path"])) for p in pics]
    except Exception as exc:  # noqa: BLE001
        mark(status="failed", charged=False, error="a picture could not be sent to WaveSpeed: " + str(exc)[:120])
        raise Refused("A picture could not be sent to WaveSpeed. Nothing was made or charged.")

    payload = {"prompt": text, **cleaned}
    if urls:
        payload["images"] = urls
    cost, cost_src = quote(mid, payload)
    mark(status="submitting", cost_usd=cost, cost_source=cost_src)
    try:
        st, j = _http("POST", "/" + mid, payload, SUBMIT_TIMEOUT_S)
    except Exception as exc:  # noqa: BLE001
        mark(status="uncertain", error="no answer to the submit: " + type(exc).__name__)
        _ledger(request_id, model_id, mid, cleaned, text, pics, None, cost, cost_src, by, f"studio:{sl}", None, "uncertain")
        raise Refused("WaveSpeed did not answer. It may still make the picture; it is checked, never sent twice.")
    if st != 200:
        err = _plain_error(st, j, "submit")
        mark(status="failed", charged=False, error=err)
        raise Refused(err)
    data = (j or {}).get("data") or j or {}
    pred = data.get("id")
    mark(status="submitted", prediction_id=pred)
    outs = _outs(data)
    waited = 0.0
    while not outs:
        if str(data.get("status") or "").lower() in ("failed", "error", "cancelled"):
            err = "WaveSpeed could not make it: " + str(data.get("error") or "no reason given")[:200]
            mark(status="failed", charged=False, error=err)
            raise Refused(err)
        if waited >= POLL_MAX_S or not pred:
            mark(status="uncertain", error="still running after %ds" % int(waited))
            _ledger(request_id, model_id, mid, cleaned, text, pics, pred, cost, cost_src, by, f"studio:{sl}", None, "uncertain")
            raise Refused("WaveSpeed is still making it. It is checked by its id later, never sent twice.")
        SLEEP(POLL_EVERY_S)
        waited += POLL_EVERY_S
        try:
            st, j = _http("GET", f"/predictions/{pred}/result", None, 30)
        except Exception:  # noqa: BLE001
            continue
        data = (j or {}).get("data") or j or {}
        outs = _outs(data)
    try:
        raw = _download(outs[0])
        f = _store_image(model_id, raw)
    except Exception as exc:  # noqa: BLE001
        mark(status="uncertain", error="made but not saved: " + str(exc)[:120], output=outs[0])
        _ledger(request_id, model_id, mid, cleaned, text, pics, pred, cost, cost_src, by, f"studio:{sl}", None, "made, not saved")
        raise Refused("WaveSpeed made it but it could not be saved here.")
    iid = f.stem
    try:
        rel = f.resolve().relative_to(IMG_ROOT.resolve()).as_posix()
    except ValueError:
        rel = f"{model_id}/{f.name}"
    img = {
        "id": iid, "file": str(f), "url": f"/api/birdseye/v2/media?kind=modelmaker&path={rel}",
        "model": mid, "family": ALLOWED[mid][0], "model_label": FAMILIES[ALLOWED[mid][0]]["label"],
        "params": cleaned, "prompt": text, "slot": sl, "frame_rel": str(frame_rel or "").strip() or None,
        "refs": [{"slot": p["slot"], "id": p["id"], "handle": p.get("handle")} for p in pics],
        "cost_usd": cost, "cost_source": cost_src, "prediction_id": pred, "request_id": request_id,
        "kind": f"studio:{sl}", "is_live_model": is_live, "parent": None, "by": by, "at": _now(),
    }

    def done(d):
        d["drafts"].setdefault(str(model_id), {}).setdefault("images", {})[iid] = img
        d["calls"][request_id].update(status="done", result={"ok": True, "image": img}, at=_now())
    _mutate(done)
    _ledger(request_id, model_id, mid, cleaned, text, pics, pred, cost, cost_src, by, f"studio:{sl}", None, "done", iid)
    return {"ok": True, "image": img, "spend": spend()}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "models"
    if cmd == "run" and len(sys.argv) == 4:
        do_run(sys.argv[2], sys.argv[3])
    elif cmd == "models":
        r = models(refresh="--refresh" in sys.argv)
        print(json.dumps({"at": r["at"], "age_s": r["age_s"], "stale": r["stale"],
                          "families": [{"key": f["key"], "t2i": (f["t2i"] or {}).get("id"), "edit": (f["edit"] or {}).get("id"),
                                        "fields": [x["key"] for x in ((f["edit"] or {}).get("form") or [])]} for f in r["families"]]}, indent=1))
    elif cmd == "inspo":
        print(json.dumps(inspirations(kinds="--kinds" in sys.argv), indent=1, ensure_ascii=False)[:6000])
    elif cmd == "spend":
        print(json.dumps(spend(), indent=1))
