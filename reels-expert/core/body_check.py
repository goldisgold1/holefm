"""body-check-1202: her chest size and her hair length in a finished Reel. One Gemini read per Reel file. SILENT until scored.

Decision A06 (PC Claude under Vincent's Dec 2 delegation, "decide the rest yourself"): "add a body (breast size) check and a
hair-length lock as SILENT scored checks; no blocking until they pass the bar". Why: breast size is the top Story reject (22 of
174) and Elle turned Reels down for it ("ngực nhỏ quá", "Too big"); hair length caught the one wrong woman the old local check
caught. No check looked at either.

IN   the Reel (core/reel_compare.small: 480 px high, no sound); her 2 locked pictures (core/face_gemini.locked_pictures: only after
     core/ref_lock says they are intact, else no read); her current hair words (core/face_gemini.current_hair: the hair her first
     frames are made with). The locked pictures are the body truth (her build and chest are fixed traits, R-POSITIONING-CODEBOOK);
     hair is judged only against her current hair words, never against the pictures.
OUT  body_what, chest_matches, hair_length_what, hair_length_matches (yes / no / unsure, evidence first), body_would and
     hair_length_would (pass / fail / unsure), model, usd. A "no" without its evidence words is stored as "unsure".
     state/body_check.json keeps one answer per (Reel file, model); this module is its only writer.
SILENT core/machine_review.check_reel_body records it beside the verdict and it ALWAYS passes: never in the gate, never a "worth a
     look". Its live read runs only with the switch machine_qa_body_read on (off as installed: nothing is spent; the switch is not
     yet in core/upstream_switches.GATES, so turning it on is a one-line release). core/reviewer_score scores it as two checks,
     "body" (own reason: Body size) and "hair_length" (own reason: Wrong hair), from ONE call per run, on Pro.
GUARDS one read per (file, model), kept; a failure waits RETRY_S; MAX_CALLS_DAY a day; Google only (core/clients route: the owner's
     pause and the test pass apply); a read never raises.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import mimetypes
import os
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
STATE = Path(os.environ.get("BODY_CHECK_STATE") or os.environ.get("MACHINE_REVIEW_STATE") or ROOT / "state")
STORE = STATE / "body_check.json"
LOCKF = STATE / ".body_check.lock"
MODEL = "gemini-3.1-pro-preview"   # the model of the other Review reads (core/face_gemini.MODEL); no fallback
MAX_CALLS_DAY = 40                 # TARGET, the same cap as the face read
RETRY_S = 3600
TIMEOUT_S = 150
EST_USD_CALL = 0.035               # GUESS: the face read's estimate (same 2 pictures + the same small Reel in, a short answer out)
CALL_HOOK = None                   # tests: fn(parts, model) -> (json_text, usageMetadata)
ORDER = ["body_what", "chest_matches", "hair_length_what", "hair_length_matches"]
YNU = ["yes", "no", "unsure"]

ASK = """You check one Instagram Reel of our model, a woman made with AI. You get her 2 locked pictures (LOCKED PICTURE 1 and
LOCKED PICTURE 2), the length of her current hair, and the Reel (small, no sound). Watch the Reel from start to end. Judge only
her, never other people in the Reel.

QUESTION 1: is her chest size in the Reel the chest size she has in the locked pictures?
NOT a different size (never answer "no" for these): different clothes, a push-up or a loose top; a different camera angle,
distance or lens; her pose or a moment of movement; light and shadow.
A different size: her breasts are plainly bigger or plainly smaller than in the locked pictures for the same kind of view.

QUESTION 2: is her hair length in the Reel the length of her current hair (given below)?
NOT a different length: hair tied up, braided, under a hat, wet or blown by the wind (then judge only what you can see); a
different colour or style (colour is not this question).
A different length: plainly another length class (short, shoulder length, long), also in a mirror or reflection of her.

Write the evidence first, then the answer:
- body_what: her chest in the Reel and in the locked pictures, in one short sentence.
- chest_matches: "yes" if it is her size; "no" only for a plainly different size as above; "unsure" when her chest is never seen
  clearly enough (covered, cropped, too far).
- hair_length_what: her hair length in the Reel, then her current hair length, in this form: "Reel: <length>. Current: <length>."
- hair_length_matches: "yes" if the length class is the same; "no" for another length class; "unsure" when it cannot be seen."""
ASK_V = hashlib.sha1(ASK.encode()).hexdigest()[:8]
SCHEMA = {"type": "OBJECT", "required": ORDER, "propertyOrdering": ORDER, "properties": {
    "body_what": {"type": "STRING"}, "chest_matches": {"type": "STRING", "enum": YNU},
    "hair_length_what": {"type": "STRING"}, "hair_length_matches": {"type": "STRING", "enum": YNU}}}


def _fg():
    import face_gemini as FG
    return FG


def _now(clock=time.time) -> str:
    return datetime.fromtimestamp(clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def question(hair_words: str) -> str:
    return ASK + ("\n\nHer current hair: " + hair_words.strip() + "." if str(hair_words or "").strip()
                  else '\n\nHer current hair is not on record: answer hair_length_matches "unsure".')


def _call(parts: list, model: str) -> tuple[str, dict]:
    if CALL_HOOK:
        return CALL_HOOK(parts, model)
    FG = _fg()
    from clients.gemini_client import GeminiClient
    from clients.gemini_route import MONEY_WORDS
    cfg = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": 8192, "temperature": 0.1}
    r = GeminiClient(model=model).post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=TIMEOUT_S)
    data = r.json() if str(r.headers.get("content-type", "")).startswith("application/json") else {}
    if not r.ok:
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        msg = str(err.get("message") or r.text or "")[:200]
        if r.status_code == 402 or (r.status_code in (403, 429) and MONEY_WORDS.search(msg)):
            raise FG.NoCredit(f"Gemini {r.status_code}: {msg}")
        raise RuntimeError(f"Gemini {r.status_code}: {msg}")
    cand = (data.get("candidates") or [{}])[0]
    out = "".join(p.get("text", "") for p in ((cand.get("content") or {}).get("parts") or []) if not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    if not out.strip():
        raise FG.BadAnswer(f"no answer (finishReason {cand.get('finishReason')})", FG.cost(usage))
    return out, usage


def checked(j: dict, has_hair: bool) -> dict:
    """The evidence check (code, not the model). Raises ValueError on an answer outside the closed lists."""
    chest, hl = j.get("chest_matches"), j.get("hair_length_matches")
    if chest not in YNU or hl not in YNU:
        raise ValueError(f"answer outside yes/no/unsure: {chest!r} / {hl!r}")
    bw, hw = str(j.get("body_what") or "").strip()[:300], str(j.get("hair_length_what") or "").strip()[:300]
    c2 = "unsure" if chest == "no" and not bw else chest
    h2 = "unsure" if not has_hair or (hl == "no" and not hw) else hl
    would = {"yes": "pass", "no": "fail", "unsure": "unsure"}
    return {"body_what": bw, "chest_matches": c2, "hair_length_what": hw, "hair_length_matches": h2,
            "body_would": would[c2], "hair_length_would": would[h2], "said": {"chest_matches": chest, "hair_length_matches": hl}}


def ask(video: bytes, pics: list, hair_words: str, model: str = MODEL) -> dict:
    """One call. Raises on failure (NoCredit on money; BadAnswer, with its cost, on an answer that cannot be used)."""
    import reel_compare as RC
    FG = _fg()
    if len(video) > RC.MAX_MB * 1024 * 1024:
        raise ValueError(f"the Reel is over {RC.MAX_MB} MB even small")
    parts = [{"text": question(hair_words)}]
    for i, (name, b) in enumerate(pics, 1):
        parts += [{"text": f"LOCKED PICTURE {i}:"},
                  {"inlineData": {"mimeType": mimetypes.guess_type(name)[0] or "image/jpeg", "data": base64.b64encode(b).decode()}}]
    parts += [{"text": "THE REEL:"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(video).decode()}}]
    txt, usage = _call(parts, model)
    try:
        j = json.loads(txt)
        if not isinstance(j, dict):
            raise ValueError("the answer is not an object")
        c = checked(j, bool(str(hair_words or "").strip()))
    except (ValueError, TypeError) as exc:
        raise FG.BadAnswer(f"{type(exc).__name__}: {str(exc)[:160]}", FG.cost(usage)) from exc
    return {**c, "model": model, "ask": ASK_V, "usd": FG.cost(usage),
            "usage": {k: usage.get(k) for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "costUsd") if k in usage}}


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    d.setdefault("reads", {})
    d.setdefault("calls", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".body_check.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def read(video: str, model, *, ec_id: str = "", clock=time.time) -> dict:
    """The answer for this Reel file + model: from the store, or one new call. {"ok": False, "why"} when there is none. Never raises."""
    try:
        FG = _fg()
        if not Path(str(video)).is_file():
            return {"ok": False, "why": "the Reel file is not on the server"}
        pics, why = FG.locked_pictures(model)
        if not pics:
            return {"ok": False, "why": why}
        k = FG.key_for(str(video), model)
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
                hair = FG.current_hair(model, ec_id)
                d["calls"][day] = int(d["calls"].get(day) or 0) + 1
                d["reads"][k] = {"ok": False, "why": "a call was started and no answer was saved", "tried_ts": clock(), "at": _now(clock)}
                _save(d)   # counted before the call: a process stopped mid-call still counts and still waits
                rec = {"ok": True, "at": _now(clock), **ask(small, pics, hair.get("words") or ""), "hair": hair, "video": str(video)}
            except Exception as exc:  # noqa: BLE001  recorded, waits RETRY_S; a billed answer keeps its cost
                rec = {"ok": False, "why": f"{type(exc).__name__}: {str(exc)[:200]}", "tried_ts": clock(), "at": _now(clock),
                       "usd": float(getattr(exc, "usd", 0.0) or 0.0)}
            d["reads"][k] = rec
            _save(d)
            return rec
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "why": f"read failed: {type(exc).__name__}"}


def review_result(r: dict | None) -> dict:
    """What core/machine_review records. SILENT: always "pass"; what it saw is kept under readings."""
    if not r or not r.get("ok"):
        return {"result": "pass", "reason": "", "silent": True,
                "readings": {"read": False, "why": str((r or {}).get("why") or "no answer")[:240]}}
    return {"result": "pass", "reason": "", "silent": True,
            "readings": {"read": True, "body_would": r.get("body_would"), "hair_length_would": r.get("hair_length_would"),
                         "chest_matches": r.get("chest_matches"), "hair_length_matches": r.get("hair_length_matches"),
                         "body_what": r.get("body_what"), "hair_length_what": r.get("hair_length_what"),
                         "model": r.get("model"), "usd": r.get("usd"), "at": r.get("at")}}
