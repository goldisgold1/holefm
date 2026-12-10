"""face-gemini-1201: is the woman in a finished Reel HER, and is her hair her current look? One Gemini read per Reel.

Vincent, Dec 1 2026: the face and hair check runs on Gemini, not on local face models. Seen: the local matcher (dlib + face bank +
hair reader, core/qa_eyes) read the Reels Elle rejected as "wrong woman" CLOSER to her pictures than approved Reels (face_gap.py:
the 3 face rejects 0.25-0.31, approved 0.24-0.44). AI look-alikes fool a distance; a model that looks can say what differs.

IN   the Reel file (core/reel_compare.small: 480 px high, no sound), which model it is for, its card id.
     her 2 locked face pictures, identity.jpg + face_close.jpg in the lock folder, read ONLY after core/ref_lock.problems() says
       they match refs.json. Only the model whose pictures live there (the first model: core/models.identity() is None) is read;
       any other model, or a broken lock, = no read (no call, nothing spent).
     her CURRENT hair (hair is a lever: it changes between looks, so it is never judged against the locked pictures):
       1. the hairstyle look this Reel's first frame was made with (render row -> its USR audit picks["hair"] -> look store entry:
          its picture + words). This is what the Reel was built to show.
       2. else the hair words every render prompt for her uses: core/higgsfield_step.brand_core(model)["hair"] (her persona
          hairstyle words when one is picked, else her identity hair line). MEASURED Dec 1: 0 of 161 USR audits picked a hairstyle
          and the look store holds no hairstyle, so today every Reel is judged against "long honey-brown hair with bangs".
          Decision A05 (Dec 2 delegation): her current hair = the hair her recent first frames use. MEASURED Dec 1 22:00 CET: the
          newest M1 render rows name "long honey-brown hair with bangs" (Brand Core BC-01) in their prompts and the look store
          holds 0 hairstyles, so step 2 IS her first frames' hair, recorded once in her Brand Core (state/brand_cores.json).
          A hairstyle picked on her Persona step (workshop.persona.hair_ref, Vincent's) moves the first frames and this check
          together; no second record is kept here.
       NOT used: state/model_looks.json (the battle-map codes light_brown / long: coarser, and not what renders are told) and the
       Reel's own first frame (it can already carry the wrong hair: the first-frame identity gate measured hair faults there).
OUT  per Reel file + model, in state/face_gemini.json (this module is its only writer): face_differences (second + what), same_woman,
     hair_what, hair_matches (yes / no / unsure, evidence first), would (pass / fail / unsure), model, tokens, usd, the hair it used.
     core/machine_review.check_reel_face_gemini records it beside the verdict. Switch machine_qa_face_gemini (state/upstream.json),
     OFF as installed: recorded only, never decides, never holds. ON: a clear "no" fails the Reel; unsure or no answer never holds.
GUARDS one read per (Reel file, model), kept; a failure waits RETRY_S; at most MAX_CALLS_DAY calls a day (UTC); a call never raises.
     Google only: the OpenRouter fallback stays off on purpose (state/.gemini_fallback_off, not touched here).
EVIDENCE CHECK (code, not the model): a "no" without a face difference, or a difference at a second outside the Reel, is stored as
     "unsure" (the model's own words are kept under "said"); a hair "no" without words, or no hair on record, is "unsure".
SCORE (never run without --real; prints the cost first; stops cleanly on a 402):
     python core/face_gemini.py score [--real] [--runs 2] [--limit N] [--out PATH]
     Answer key: every Reel a person (Elle / Vincent) decided, from state/review_log.jsonl (decision, reasons, note, the decided file),
     /root/ap1129/AUDIT_ENG/asr/shadow_eyes.json and machine_review.person_decision. Reports agreement per field with counts,
     how often two runs disagree, and the cost. Writes only its own result file (resumable: finished Reels are not paid twice).
     Its calls are its own budget (printed first), not the Review's 40 a day. Truth rules are in answer_key().
NOT VERIFIED: temperature 0.1 is the house setting for this model (core/reel_compare); Google's Gemini 3 guidance was not read this
     session (no outside network). If the score shows cut-off or looping answers, that is the first knob, changed alone and re-scored.
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
STATE = Path(os.environ.get("FACE_GEMINI_STATE") or os.environ.get("MACHINE_REVIEW_STATE") or ROOT / "state")
SRC = Path(os.environ.get("FACE_GEMINI_SRC") or ROOT / "state")          # the other modules' stores this reads (render rows, audits, looks)
STORE = STATE / "face_gemini.json"
LOCKF = STATE / ".face_gemini.lock"
MODEL = "gemini-3.1-pro-preview"   # the same model the source comparison uses (core/reel_compare.MODEL); no second model, no fallback
MAX_CALLS_DAY = 40                 # owner's cap (Dec 1)
RETRY_S = 3600                     # owner's wait after a failure (Dec 1)
TIMEOUT_S = 150                    # one call; the reviewer service allows 3300 s per run of 2 Reels
PRICE_IN, PRICE_OUT = 2.0, 12.0    # USD per million tokens. MEASURED Dec 1: 2 OpenRouter rows of this model matched to the cent
                                   # (2720 in + 1882 out = $0.028024; 2817 + 936 = $0.016866). Thinking tokens bill as output.
EST_USD_CALL = 0.035               # GUESS for the up-front estimate: ~1,600 video tokens (MEASURED 1,320-1,584 per small Reel) + 2
                                   # pictures (GUESS ~1,100 each) + ~800 text in, ~2,000 thinking + answer out (MEASURED up to 1,882)
SCORE_OUT = Path("/root/ap1129/AUDIT_ENG/facegemini/score.json")
EYES_KEY = Path("/root/ap1129/AUDIT_ENG/asr/shadow_eyes.json")
CALL_HOOK = None      # tests: fn(parts, model) -> (json_text, usageMetadata)
HAIR_WORDS = None     # tests: fn(model) -> her render hair words
DURATION_HOOK = None  # tests: fn(path) -> seconds | None
ORDER = ["face_differences", "same_woman", "hair_what", "hair_matches"]
YNU = ["yes", "no", "unsure"]

ASK = """You check one Instagram Reel of our model, a woman made with AI. You get her 2 locked face pictures (LOCKED PICTURE 1 and
LOCKED PICTURE 2), her current hair, and the Reel (small, no sound). Watch the Reel from start to end, also every mirror or
reflection of her.

QUESTION 1: is the woman in the Reel the same woman as in the 2 locked pictures?
NOT a different woman (never answer "no" for these): different clothes; a different camera angle or distance; different light,
colour or filter; different makeup; another facial expression; another hairstyle or hair colour (hair is question 2, never
question 1); a short blur while she moves.
A different woman: clearly a different face shape or jaw; clearly different eyes (shape, size, distance between them); a clearly
different nose; clearly different lips; a skin tone that stays different in normal light (not a colour filter or a warm or cool
light); a clearly different apparent age band (early 20s, late 20s, 30s and over).
If she turns into another woman at some moment, or a mirror or reflection of her shows another face, she is not the same woman.
Other people in the Reel are not her: judge only her.

QUESTION 2: is her hair in the Reel her current hair (given below)? Judge hair only against her current hair, never against the hair
in the locked pictures: her hair can change between looks.
NOT a different hair: a warmer, cooler or lighter shade from the light; hair tied up, under a hat, wet or blown by the wind (then
judge only what you can see).
A different hair: plainly another colour family (for example black, red or platinum blonde against a light brown); plainly another
length (shoulder length against long); also in a mirror or reflection of her.

Write the evidence first, then the answer:
- face_differences: each place where her face differs from the locked pictures in one of the "different woman" ways: the second in
  the Reel (a number) and what differs, for example "nose wider and shorter than in the pictures". Empty if none. Never list
  clothes, light, angle, makeup, expression or hair here.
- same_woman: "yes" if she is the woman in the locked pictures the whole time; "no" only when face_differences shows a different
  woman; "unsure" when her face is never seen clearly enough to tell (too small, turned away, covered).
- hair_what: her hair colour and length in the Reel, then her current hair, in one or two short sentences, in this form:
  "Reel: <colour>, <length>. Current: <colour>, <length>."
- hair_matches: "yes" if the colour and length are her current hair; "no" for a different hair as above; "unsure" when her hair
  cannot be seen."""
ASK_V = hashlib.sha1(ASK.encode()).hexdigest()[:8]

SCHEMA = {"type": "OBJECT", "required": ORDER, "propertyOrdering": ORDER, "properties": {
    "face_differences": {"type": "ARRAY", "maxItems": 6, "items": {
        "type": "OBJECT", "required": ["second", "what"], "propertyOrdering": ["second", "what"],
        "properties": {"second": {"type": "NUMBER"}, "what": {"type": "STRING"}}}},
    "same_woman": {"type": "STRING", "enum": YNU},
    "hair_what": {"type": "STRING"},
    "hair_matches": {"type": "STRING", "enum": YNU}}}


class NoCredit(RuntimeError):
    """Google refused on money: prepaid credit out (402) or a billing / quota refusal. Paid work stops; nothing else is tried."""


class BadAnswer(ValueError):
    """Gemini answered (and billed) but the answer cannot be used: blocked, empty, cut off, not JSON or outside the lists."""

    def __init__(self, msg: str, usd: float = 0.0):
        super().__init__(msg)
        self.usd = usd


def _now(clock=time.time) -> str:
    return datetime.fromtimestamp(clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ inputs
def _first_model_is(model) -> bool:
    """The lock folder holds the FIRST model's pictures (core/models.identity: None = the first model; others have their own folder)."""
    if not model:
        return False
    try:
        import models as MD
        return MD.identity(str(model)) is None
    except Exception:  # noqa: BLE001  unknown model / unreadable registry = not hers
        return False


def locked_pictures(model) -> tuple[list, str]:
    """([(name, bytes), (name, bytes)], "") for identity + face_close across M1 (ref_lock) and M2+ (models.identity);
    ([], why) otherwise. Reads only."""
    if _first_model_is(model):
        import ref_lock as RL
        paths = [RL.locked_path("identity_ref"), RL.locked_path("face_ref")]
        probs = RL.problems(used=paths)
        if probs:
            return [], "her locked pictures do not match their lock record: " + "; ".join(probs)[:240]
        try:
            return [(Path(p).name, Path(p).read_bytes()) for p in paths], ""
        except OSError as exc:
            return [], f"a locked picture cannot be read ({type(exc).__name__})"
    try:
        import models as MD
        ident = MD.identity(str(model)) if model else None
    except Exception as exc:  # noqa: BLE001
        return [], f"could not load models.identity({model!s}): {type(exc).__name__}"
    if not isinstance(ident, dict) or not ident.get("ready") or not isinstance(ident.get("refs"), dict):
        return [], f"model {model!s} has no ready locked pictures in models.identity()"
    p1, p2 = ident["refs"].get("identity"), ident["refs"].get("face_close")
    paths = [Path(str(p)) for p in (p1, p2) if p and Path(str(p)).is_file()]
    if len(paths) < 2:
        return [], f"model {model!s} is missing identity or face_close ref file"
    try:
        return [(p.name, p.read_bytes()) for p in paths], ""
    except OSError as exc:
        return [], f"a locked picture for {model!s} cannot be read ({type(exc).__name__})"


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _reel_hairstyle(ec_id: str) -> dict | None:
    """The hairstyle look this Reel's first frame was made with: newest render row of the card -> its USR audit picks["hair"]."""
    if not ec_id:
        return None
    rows = [r for r in (_read_json(SRC / "higgsfield_step.json").get("records") or {}).values()
            if isinstance(r, dict) and str(r.get("ec_id")) == str(ec_id) and (r.get("usr_audit") or {}).get("audit_id")]
    if not rows:
        return None
    aid = sorted(rows, key=lambda r: str(r.get("created_at") or ""))[-1]["usr_audit"]["audit_id"]
    au = ((_read_json(SRC / "usr_frame.json").get("audits") or {}).get(str(aid)) or {}).get("audit") or {}
    lid = (au.get("picks") or {}).get("hair")
    e = (_read_json(SRC / "look_library.json").get("entries") or {}).get(str(lid)) if lid else None
    if not e or e.get("family") != "hair":
        return None
    pic = (e.get("image") or {}).get("path")
    return {"words": str(e.get("description") or e.get("tag") or "").strip()[:200],
            "picture": str(pic) if pic and Path(str(pic)).is_file() else None,
            "source": f"the hairstyle this Reel was made with (look store {lid})"}


def _render_hair_words(model) -> str:
    if HAIR_WORDS:
        return str(HAIR_WORDS(model) or "")
    import higgsfield_step as HS
    return str(HS.brand_core(model).get("hair") or "")


def current_hair(model, ec_id: str = "") -> dict:
    """{"words", "picture" (path or None), "source"}: her hair as of her current look. Never the locked pictures."""
    try:
        h = _reel_hairstyle(ec_id)
        if h and (h["words"] or h["picture"]):
            return h
    except Exception:  # noqa: BLE001  an unreadable store = her render words below
        pass
    try:
        w = _render_hair_words(model).strip()
    except Exception:  # noqa: BLE001  a model that is not set up has no hair words
        w = ""
    return {"words": w[:200], "picture": None,
            "source": "her hair words in every render prompt (core/higgsfield_step.brand_core)" if w else "no hair on record"}


def duration(path: str) -> float | None:
    if DURATION_HOOK:
        return DURATION_HOOK(path)
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return round(float(p.stdout.strip()), 2)
    except Exception:  # noqa: BLE001  unknown length = the second check is skipped
        return None


def question(hair: dict) -> str:
    if hair.get("words") or hair.get("picture"):
        line = ("\n\nHer current hair (her look now): " + (hair.get("words") or "see the picture") + "."
                + (" The picture marked CURRENT HAIRSTYLE shows it." if hair.get("picture") else ""))
    else:
        line = '\n\nHer current hair is not on record: answer hair_matches "unsure".'
    return ASK + line


# ------------------------------------------------------------------------------------------------ the one call
def _call(parts: list, model: str) -> tuple[str, dict]:
    if CALL_HOOK:
        return CALL_HOOK(parts, model)
    from clients.gemini_client import GeminiClient
    from clients.gemini_route import MONEY_WORDS
    cfg = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": 8192, "temperature": 0.1}
    r = GeminiClient(model=model).post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=TIMEOUT_S)
    data = r.json() if str(r.headers.get("content-type", "")).startswith("application/json") else {}
    if not r.ok:
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        msg = str(err.get("message") or r.text or "")[:200]
        if r.status_code == 402 or (r.status_code in (403, 429) and MONEY_WORDS.search(msg)):
            raise NoCredit(f"Gemini {r.status_code}: {msg}")
        raise RuntimeError(f"Gemini {r.status_code}: {msg}")
    cand = (data.get("candidates") or [{}])[0]
    out = "".join(p.get("text", "") for p in ((cand.get("content") or {}).get("parts") or []) if not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    if not out.strip():   # blocked or empty: keep why and what it cost
        raise BadAnswer(f"no answer (finishReason {cand.get('finishReason')},"
                        f" blockReason {(data.get('promptFeedback') or {}).get('blockReason')})", cost(usage))
    return out, usage


def cost(usage: dict) -> float:
    if usage.get("costUsd") is not None:
        return round(float(usage["costUsd"]), 6)
    out = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
    return round((int(usage.get("promptTokenCount") or 0) * PRICE_IN + out * PRICE_OUT) / 1e6, 6)


def checked(j: dict, dur: float | None, has_hair: bool) -> dict:
    """The evidence check. Raises ValueError on an answer outside the closed lists."""
    same, hair = j.get("same_woman"), j.get("hair_matches")
    if same not in YNU or hair not in YNU:
        raise ValueError(f"answer outside yes/no/unsure: {same!r} / {hair!r}")
    raw = [x for x in (j.get("face_differences") or []) if isinstance(x, dict)]
    diffs = []
    for x in raw:
        try:
            s = float(x.get("second"))
        except (TypeError, ValueError):
            continue
        what = str(x.get("what") or "").strip()
        if what and s >= 0 and (dur is None or s <= dur + 1.0):
            diffs.append({"second": round(s, 1), "what": what[:200]})
    hw = str(j.get("hair_what") or "").strip()[:300]
    s2 = "unsure" if same == "no" and not diffs else same
    h2 = "unsure" if not has_hair or (hair == "no" and not hw) else hair
    would = "fail" if "no" in (s2, h2) else ("unsure" if "unsure" in (s2, h2) else "pass")
    return {"face_differences": diffs[:6], "same_woman": s2, "hair_what": hw, "hair_matches": h2, "would": would,
            "said": {"same_woman": same, "hair_matches": hair}, "dropped": len(raw) - len(diffs)}


def ask(video: bytes, pics: list, hair: dict, dur: float | None, model: str = MODEL) -> dict:
    """One Gemini call: the question, her 2 locked pictures, [her current hairstyle picture], the small Reel. Raises on failure
    (NoCredit on money; BadAnswer, with its cost, on an answer that cannot be used)."""
    import reel_compare as RC
    if len(video) > RC.MAX_MB * 1024 * 1024:   # one size bar for the Review and the scorer; never sent
        raise ValueError(f"the Reel is over {RC.MAX_MB} MB even small")
    parts = [{"text": question(hair)}]
    for i, (name, b) in enumerate(pics, 1):
        parts += [{"text": f"LOCKED PICTURE {i} ({'her identity photo' if 'identity' in name else 'her face close-up'}):"},
                  {"inlineData": {"mimeType": mimetypes.guess_type(name)[0] or "image/jpeg", "data": base64.b64encode(b).decode()}}]
    if hair.get("picture"):
        hp = Path(hair["picture"])
        parts += [{"text": "CURRENT HAIRSTYLE (her current hair, not her face):"},
                  {"inlineData": {"mimeType": mimetypes.guess_type(hp.name)[0] or "image/jpeg",
                                  "data": base64.b64encode(hp.read_bytes()).decode()}}]
    parts += [{"text": "THE REEL:"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(video).decode()}}]
    txt, usage = _call(parts, model)
    try:
        j = json.loads(txt)
        if not isinstance(j, dict):
            raise ValueError("the answer is not an object")
        c = checked(j, dur, bool(hair.get("words") or hair.get("picture")))
    except (ValueError, TypeError) as exc:
        raise BadAnswer(f"{type(exc).__name__}: {str(exc)[:160]}", cost(usage)) from exc
    return {**c, "model": model, "ask": ASK_V,
            "usage": {k: usage.get(k) for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "costUsd") if k in usage},
            "usd": cost(usage), "seconds": dur}


# ------------------------------------------------------------------------------------------------ the guarded read (the Review)
def load() -> dict:
    d = _read_json(STORE)
    d.setdefault("reads", {})
    d.setdefault("calls", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".face_gemini.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def key_for(video: str, model) -> str:
    st = Path(video).stat()
    return hashlib.sha256(f"{Path(video).name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:12] + "|" + str(model)


def read(video: str, model, *, ec_id: str = "", clock=time.time) -> dict:
    """The answer for this Reel file + model: from the store, or one new call. {"ok": False, "why"} when there is none now.
    Never raises."""
    try:
        if not Path(str(video)).is_file():
            return {"ok": False, "why": "the Reel file is not on the server"}
        pics, why = locked_pictures(model)
        if not pics:
            return {"ok": False, "why": why}
        k = key_for(str(video), model)
        STATE.mkdir(parents=True, exist_ok=True)
        with LOCKF.open("a+b") as lk:
            fcntl.flock(lk.fileno(), fcntl.LOCK_EX)
            d = load()
            old = d["reads"].get(k)
            if old and old.get("ok"):
                return old
            if old and clock() - float(old.get("tried_ts") or 0) < RETRY_S:
                return {**old, "why": str(old.get("why")) + " (waits an hour after a failure)"}
            day = _now(clock)[:10]
            if int(d["calls"].get(day) or 0) >= MAX_CALLS_DAY:
                return {"ok": False, "why": f"daily cap of {MAX_CALLS_DAY} calls reached"}
            try:
                import reel_compare as RC
                small = RC.small(str(video))
                if len(small) > RC.MAX_MB * 1024 * 1024:
                    raise ValueError(f"the Reel is over {RC.MAX_MB} MB even small")
                hair = current_hair(model, ec_id)
                dur = duration(str(video))
                d["calls"][day] = int(d["calls"].get(day) or 0) + 1
                d["reads"][k] = {"ok": False, "why": "a call was started and no answer was saved (the process stopped)",
                                 "tried_ts": clock(), "at": _now(clock)}
                _save(d)   # counted and marked before the call: a process stopped mid-call still counts and still waits RETRY_S
                rec = {"ok": True, "at": _now(clock), **ask(small, pics, hair, dur), "hair": hair, "video": str(video)}
            except Exception as exc:  # noqa: BLE001  recorded, waits RETRY_S; a billed answer keeps its cost
                rec = {"ok": False, "why": f"{type(exc).__name__}: {str(exc)[:200]}", "tried_ts": clock(), "at": _now(clock),
                       "usd": float(getattr(exc, "usd", 0.0) or 0.0)}
            d["reads"][k] = rec
            _save(d)
            return rec
    except Exception as exc:  # noqa: BLE001  a read never breaks the review
        return {"ok": False, "why": f"read failed: {type(exc).__name__}"}


def reason(r: dict) -> str:
    """One plain line for the Review."""
    out = []
    if r.get("same_woman") == "no":
        d = (r.get("face_differences") or [{}])[0]
        out.append(f"not her face: at {d.get('second')} s {d.get('what')}")
    if r.get("hair_matches") == "no":
        out.append(f"hair is not her current look: {r.get('hair_what')}")
    return "; ".join(out)[:300]


def review_result(r: dict | None, counted: bool) -> dict:
    """What core/machine_review records. Counted (switch on) = a clear "no" fails; anything else passes. Off = never decides."""
    if not r or not r.get("ok"):
        return {"result": "pass", "reason": "", "readings": {"read": False, "why": str((r or {}).get("why") or "no answer")[:240]}}
    why = reason(r)
    fail = bool(counted) and r.get("would") == "fail"
    return {"result": "fail" if fail else "pass", "reason": why if fail else "",
            "readings": {"read": True, "would": r.get("would"), "counted": bool(counted), "why": why,
                         "same_woman": r.get("same_woman"), "hair_matches": r.get("hair_matches"),
                         "face_differences": (r.get("face_differences") or [])[:6], "hair_what": r.get("hair_what"),
                         "said": r.get("said"), "hair_source": (r.get("hair") or {}).get("source"), "model": r.get("model"),
                         "usd": r.get("usd"), "at": r.get("at")}}


# ------------------------------------------------------------------------------------------------ scoring on the answer key
DECIDED = {"approve": "approved", "remake_approve": "approved", "remake_publish": "approved", "reject": "rejected",
           "remake_reject": "rejected", "sendback": "fix"}
REEL_ID = re.compile(r"^(EC-DRAFT-[0-9A-F]{6,}|(?:V-\d+|N?C\d+)-[A-Z]+-\d{8}-EC\d+)-RV\d+$")   # drafts, PROD and REPAIR Reels
# A note counts as "not her" only when it says "does not look like" AND names her face or her: "doesnt look like scarlett",
# "the face doesnt lool like scarlett", "mặt kh giống scarlett" (not "doesn't look like the source").
NOTE_NOT_LIKE = re.compile(r"(?:n['’]?t|not)\s+(?:\w+\s+)?lo+[lk]\s*like|kh(?:ông|ong)?\.?\s+gi[ốo]ng", re.I)
NOTE_FACE = r"\bface\b|\bidentity\b|\bmặt\b"
# A note counts as "wrong hair" only when it names her hair AND a colour or length: "tóc nó màu đen" (not "hair ok").
NOTE_HAIR = re.compile(r"\bhair|\btóc\b", re.I)
NOTE_HAIR_BAD = re.compile(r"\b(?:black|red|blonde?|ginger|platinum|brown|grey|gray|short|colou?r|đen|đỏ|vàng|nâu|ngắn|màu)\b", re.I)


def _model_names() -> list:
    try:
        import models as MD
        return [str(m.get("name") or "").lower() for m in MD.load()["models"].values() if m.get("name")]
    except Exception:  # noqa: BLE001
        return []


def _not_her(note: str, names: list) -> bool:
    if not NOTE_NOT_LIKE.search(note):
        return False
    return bool(re.search(NOTE_FACE + "".join(r"|\b" + re.escape(n) + r"\b" for n in names), note, re.I))


def _render_models() -> dict:
    """card id -> model_id of its newest render row (the Reel's own record of who it was made for)."""
    out = {}
    rows = [r for r in (_read_json(SRC / "higgsfield_step.json").get("records") or {}).values() if isinstance(r, dict)]
    for r in sorted(rows, key=lambda r: str(r.get("created_at") or "")):
        if r.get("ec_id") and r.get("model_id"):
            out[str(r["ec_id"])] = str(r["model_id"])
    return out


def _decided_file(ref) -> str | None:
    ref = str(ref or "")
    if not ref:
        return None
    if ref.startswith("/") and Path(ref).is_file():
        return ref
    try:
        import review_queue as RQ
        p = RQ._local(ref)
        return str(p) if p and Path(p).is_file() else None
    except Exception:  # noqa: BLE001
        return None


def _labels(v) -> list:
    if isinstance(v, str):
        try:
            v = json.loads(v.replace("'", '"'))
        except ValueError:
            v = [v]
    return [str(x).lower() for x in (v or []) if x]


def answer_key(log_path: Path | None = None, eyes_path: Path | None = None, verdicts: dict | None = None) -> tuple[list, list]:
    """(rows, skipped). One row per Reel a PERSON (Elle / Vincent) decided whose decided file is on this server. Truth per field:
    same_woman "no" = reason "wrong woman or face" (the label also covers a broken face: the row's note is printed), or a note
    saying she does not look like her that names her face or her name; hair "no" = a note naming her hair AND a colour or length;
    approved = "yes" for both; "first frame (neutral face)" (an expression) and other rejects carry no truth (reported apart).
    Model = the verdict's, else the Reel's own render row, else the one live model."""
    import machine_review as MR
    log_path = Path(log_path or ROOT / "state" / "review_log.jsonl")
    last = {}
    for line in log_path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("rv_id") and r.get("action") in DECIDED and r.get("person") in MR.PEOPLE:
            last[str(r["rv_id"])] = r
    eyes = {}
    try:
        eyes = {str(x["rv"]): x for x in json.loads(Path(eyes_path or EYES_KEY).read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if verdicts is None:
        verdicts = {v.get("id"): v for v in (MR._load().get("verdicts") or {}).values() if v.get("kind") == "reel"}
    rows, skipped, names, made_for = [], [], _model_names(), _render_models()
    for rv in sorted(set(last) | set(eyes) | set(verdicts)):
        lr, v = last.get(rv) or {}, verdicts.get(rv) or {}
        if not REEL_ID.match(rv):
            skipped.append(f"{rv}: not a full Reel id")
            continue
        pd = MR.person_decision("reel", rv, v.get("file_ref")) if v else None
        decision = DECIDED.get(lr.get("action")) or ((pd or {}).get("decision") if (pd or {}).get("same_file") else None) \
            or (eyes.get(rv) or {}).get("person")
        if not decision:
            continue
        path = _decided_file(lr.get("output")) if lr else None
        if not path and (not lr or (pd or {}).get("same_file")):
            path = _decided_file(v.get("media"))
        if not path:
            skipped.append(f"{rv}: the decided file is not on this server")
            continue
        ec = re.sub(r"-RV\d+$", "", rv)
        rows.append(key_row(rv, decision, lr, path, v.get("model") or made_for.get(ec) or MR._only_model(), names))
    return rows, skipped


def key_row(rv: str, decision: str, lr: dict, path: str, model, names: list) -> dict:
    """One answer-key row from a person's decision row (its reasons, note and decided file): the truth rules above.
    history-rows-1202: also used by core/reviewer_score for the earlier decided files of a Reel (one home for the rules)."""
    lr = lr or {}
    reasons = _labels(lr.get("reasons")) + _labels(lr.get("reason_labels"))
    note = str(lr.get("note") or "")
    not_her = "face" in reasons or "wrong woman or face" in reasons or _not_her(note, names)
    hair_bad = bool(NOTE_HAIR.search(note)) and bool(NOTE_HAIR_BAD.search(note))
    if decision == "approved":
        truth, group = {"same_woman": "yes", "hair": "yes"}, "approved"
    else:
        truth = {"same_woman": "no" if not_her else None, "hair": "no" if hair_bad else None}
        group = ("face reject" if not_her else "hair reject" if hair_bad
                 else "first frame (neutral face)" if "first_frame" in reasons or "first frame (neutral face)" in reasons
                 else "other reject")
    return {"rv": rv, "ec_id": re.sub(r"-RV\d+$", "", rv), "decision": decision, "by": lr.get("person"), "path": path,
            "model": model, "reasons": reasons, "note": note[:160], "truth": truth, "group": group}


def _tally(results: dict, field: str, tf: str, run: int) -> dict:
    """Per truth value: how many said yes / no / unsure in this run."""
    t = {}
    for r in results.values():
        runs = r.get("runs") or []
        truth = (r.get("truth") or {}).get(tf)
        if len(runs) <= run or not runs[run].get("ok"):
            continue
        g = truth or r.get("group")
        t.setdefault(g, {"yes": 0, "no": 0, "unsure": 0})[runs[run][field]] += 1
    return t


def report(results: dict, runs: int) -> list:
    lines = []
    for field, tf, bad in (("same_woman", "same_woman", "face"), ("hair_matches", "hair", "hair")):
        lines.append(f"-- {field} --")
        for i in range(runs):
            t = _tally(results, field, tf, i)
            no, yes = t.get("no", {}), t.get("yes", {})
            n_no, n_yes = sum(no.values()), sum(yes.values())
            agree = no.get("no", 0) + yes.get("yes", 0)
            lines.append(f"run {i + 1}: {bad} rejects said no: {no.get('no', 0)} of {n_no} (unsure {no.get('unsure', 0)})"
                         f" | approved said yes: {yes.get('yes', 0)} of {n_yes} (no = false alarm {yes.get('no', 0)},"
                         f" unsure {yes.get('unsure', 0)}) | agreement {agree} of {n_no + n_yes}")
            for g in sorted(k for k in t if k not in ("yes", "no")):
                lines.append(f"       {g}: yes {t[g]['yes']} | no {t[g]['no']} | unsure {t[g]['unsure']} (no truth on this field)")
    lines.append("-- repeatability (two runs of the same Reel) --")
    for field in ("same_woman", "hair_matches"):
        two = [r for r in results.values() if len([x for x in r.get("runs") or [] if x.get("ok")]) >= 2]
        diff = sum(1 for r in two if len({x[field] for x in r["runs"] if x.get("ok")}) > 1)
        lines.append(f"{field}: {diff} of {len(two)} Reels differ between runs")
    calls = [x for r in results.values() for x in r.get("runs") or [] if x.get("ok")]
    usd = sum(float(x.get("usd") or 0) for x in calls)
    bad_n = sum(int(r.get("failed_billed") or 0) for r in results.values())
    bad_usd = sum(float(r.get("failed_usd") or 0) for r in results.values())
    lines.append(f"cost ${usd:.3f} for {len(calls)} answered calls" + (f" (${usd / len(calls):.4f} a call)" if calls else "")
                 + (f" + ${bad_usd:.3f} for {bad_n} billed answers that could not be used" if bad_n else ""))
    return lines


def score(real: bool = False, runs: int = 2, limit: int | None = None, out: Path = SCORE_OUT, key=None, log=print) -> int:
    """0 done | 2 refused (no --real) | 3 stopped: no credit (402) | 4 stopped: Gemini keeps failing."""
    rows, skipped = key or answer_key()
    rows = rows[:limit] if limit is not None else rows
    out = Path(out)
    done = (_read_json(out).get("results") or {}) if out.is_file() else {}
    todo = sum(max(0, runs - len([x for x in (done.get(r["rv"]) or {}).get("runs") or [] if x.get("ok")])) for r in rows)
    from clients import gemini_route as GR
    fb = "fallback off" if not GR.enabled() else "FALLBACK ON: calls may be answered and billed by OpenRouter"
    log(f"Estimated cost: {todo} calls x ~${EST_USD_CALL} = ~${todo * EST_USD_CALL:.2f} (GUESS; prices MEASURED ${PRICE_IN}/M in,"
        f" ${PRICE_OUT}/M out). {len(rows)} Reels x {runs} runs, model {MODEL}, Google first ({fb}).")
    groups = {}
    for r in rows:
        groups[r["group"]] = groups.get(r["group"], 0) + 1
    log("Answer key: " + ", ".join(f"{g} {n}" for g, n in sorted(groups.items())) + f" | skipped {len(skipped)}")
    for want in ("EC-DRAFT-885239A023-RV1", "EC-DRAFT-67D4177385-RV1", "C2-PROD-20261027-EC19-RV1"):
        hit = next((r for r in rows if r["rv"] == want), None)
        log(f"  {want}: " + (f"in the key as '{hit['group']}' (reasons {hit['reasons']}, note {hit['note'][:60]!r})" if hit else "NOT in the key"))
    if not real:
        log("Refused: nothing was sent. Add --real to spend (paid Gemini calls).")
        return 2
    results = {**done}
    pics_by_model, errors = {}, 0

    def save():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": _now(), "ask": ASK_V, "model": MODEL, "results": results}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, out)

    import reel_compare as RC
    for r in rows:
        res = results.setdefault(r["rv"], {k: r[k] for k in ("rv", "decision", "by", "group", "truth", "reasons", "note", "path", "model")})
        have = [x for x in res.get("runs") or [] if x.get("ok")]
        if len(have) >= runs:
            continue
        res["runs"] = have
        try:
            if r["model"] not in pics_by_model:
                pics_by_model[r["model"]] = locked_pictures(r["model"])
            pics, why = pics_by_model[r["model"]]
            if not pics:
                raise RuntimeError(why)
            small, hair, dur = RC.small(r["path"]), current_hair(r["model"], r["ec_id"]), duration(r["path"])
        except Exception as exc:  # noqa: BLE001
            res["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
            log(f"{r['rv']}: not read ({res['error']})")
            save()
            continue
        while len(res["runs"]) < runs:
            try:
                a = ask(small, pics, hair, dur)
                res["runs"].append({"ok": True, **{k: a[k] for k in ("same_woman", "hair_matches", "would", "face_differences",
                                                                       "hair_what", "said", "dropped", "usd", "usage")}})
                res["hair_source"] = hair["source"]
                errors = 0
            except NoCredit as exc:
                save()
                log(f"STOPPED: {exc}. No more calls were sent. {sum(len(x.get('runs') or []) for x in results.values())} runs are"
                    f" saved in {out}; run the same command after the top-up (finished Reels are skipped).")
                for line in report(results, runs):
                    log(line)
                return 3
            except Exception as exc:  # noqa: BLE001
                errors += 1
                res["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                if getattr(exc, "usd", 0):   # billed, not usable: still in the cost
                    res["failed_billed"] = int(res.get("failed_billed") or 0) + 1
                    res["failed_usd"] = round(float(res.get("failed_usd") or 0) + float(exc.usd), 6)
                log(f"{r['rv']}: call failed ({res['error']})")
                save()
                if errors >= 3:
                    log(f"STOPPED: Gemini failed 3 times in a row. Results so far: {out}")
                    for line in report(results, runs):
                        log(line)
                    return 4
                break
            save()
        rr = res.get("runs") or []
        log(f"{r['rv']:28} {r['group']:28} " + " | ".join(f"run {i + 1}: face {x['same_woman']}, hair {x['hair_matches']}"
                                                         for i, x in enumerate(rr)))
    for line in report(results, runs):
        log(line)
    log(f"Results: {out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="face_gemini", description="Gemini face + hair check (shadow) and its scoring")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("score", help="score the check on the Reels a person decided (paid; needs --real)")
    sc.add_argument("--real", action="store_true", help="send the paid calls (without it: prints the plan and the cost only)")
    sc.add_argument("--runs", type=int, default=2)
    sc.add_argument("--limit", type=int, default=None)
    sc.add_argument("--out", default=str(SCORE_OUT))
    a = ap.parse_args(argv)
    return score(real=a.real, runs=max(1, a.runs), limit=a.limit, out=Path(a.out))


if __name__ == "__main__":
    sys.exit(main())
