"""reel-flaws-1201: does a finished Reel visibly BREAK (a glitch) or does the place behind her break (background)? One Gemini read of
the RENDER, with its SOURCE beside it for reference only.

Why a new question (MEASURED Dec 1, /root/ap1129/AUDIT_ENG/asr/shadow_extra.json, 14 Reels a person decided): the experiment's
"glitch" stopped 5 of 7 approved Reels. Elle approved Reels in which Gemini saw a hand melt into a bag, a hand turn into a stump,
fingers merge with a counter and garbled sign text. Its "background breaks" caught 4 of 7 rejects but stopped 2 of 7 approved (a
far-away truck that came and went; a logo that appeared on a bag). Her glitch / background rejects were bigger: the whole scene
switched, a wall moved, a flag jumped from her head to the wall, a mirror showed a woman with other hair. So this question has ONE
bar: only a flaw a normal viewer notices at normal speed ("clear") can fail a Reel; "minor" never does.
Those "not this" examples were written from the same 14 Reels the answer key holds: on them the score is not blind. Reels decided
after Dec 1 are the blind check.

IN   the Reel file and its source clip (core/machine_review._source_of), both made small (core/reel_compare.small: 480 px high, no
     sound). No source clip = no read (the source is how the model tells a planned cut or camera move from a flaw).
OUT  per (Reel file, source file, question) in state/reel_flaws.json (this module is its only writer): moments (second, flaw, what a
     viewer sees, in_source, level), glitch and background (none / minor / clear, after the evidence check), would (pass / fail /
     unsure), model, tokens, usd. core/machine_review.check_reel_flaws records it beside the verdict. Switch machine_qa_flaws
     (state/upstream.json), OFF as installed: recorded only, never decides. ON: a "clear" flaw is a would-fail; whether that fails
     the Reel alone or sends it to Elle is core/machine_review.gate's call (only a check proven on the answer key decides alone).
GUARDS one read per (Reel file, source file, question), kept; a failure waits RETRY_S; at most MAX_CALLS_DAY calls a day (UTC); a call
     never raises into the review. Google only: one model, no second model, and the OpenRouter fallback stays off
     (state/.gemini_fallback_off, not touched here). Money errors are core/face_gemini.NoCredit (402: paid work stops).
EVIDENCE CHECK (code, not the model): a "clear" verdict needs a "clear" moment of that flaw, inside the Reel, not also in the source;
     a verdict below "clear" next to such a moment contradicts itself. Both are stored as "unsure" (the model's words stay under
     "said"). A moment without words, outside the Reel or of an unknown kind is dropped.
SCORE: core/reviewer_score (one command for every Reel check), never here.
NOT VERIFIED: Google's Gemini 3 documentation was not read this session (no outside network); the call is the same one the source
     comparison and the face check already make (two small videos as inline data, JSON schema, temperature 0.1).
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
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
STATE = Path(os.environ.get("REEL_FLAWS_STATE") or os.environ.get("MACHINE_REVIEW_STATE") or ROOT / "state")
STORE = STATE / "reel_flaws.json"
LOCKF = STATE / ".reel_flaws.lock"
MODEL = "gemini-3.1-pro-preview"   # the same model as the source comparison and the face check; no second model, no fallback
MAX_CALLS_DAY = 40                 # owner's cap for the Gemini checks (Dec 1)
RETRY_S = 3600                     # owner's wait after a failure (Dec 1)
TIMEOUT_S = 150                    # one call; the reviewer service allows 3300 s per run of 2 Reels
EST_USD_CALL = 0.025               # MEASURED Dec 1: mean costUsd of the 14 answered shadow_extra calls ($0.014-0.047; same two videos)
CALL_HOOK = None                   # tests: fn(parts, model) -> (json_text, usageMetadata)
FLAWS = ["glitch", "background"]
LEVELS = ["none", "minor", "clear"]
ORDER = ["moments", "glitch", "background"]

ASK = """You check one finished Instagram Reel for visible flaws. Two videos follow: FIRST the SOURCE (the original video), SECOND
the RENDER (our AI remake of it, with another woman in her place: a different face, hair and clothes on purpose). Judge only the
RENDER. Use the SOURCE only to see what is meant to happen: a cut, a camera move, another person or an object that the SOURCE also
shows at that moment is not a flaw. Never judge her face, hair, body or clothes here.

Watch the RENDER at normal speed, as a viewer scrolling Instagram would, from start to end. Two kinds of flaw:

GLITCH: the picture itself breaks.
  Clear (a normal viewer notices it at normal speed): her face or body changes shape in plain view (stretches, melts, bends); a
  body part, a person, or a thing she holds or uses vanishes or appears from nothing; the picture jumps, flickers, freezes or
  smears in the middle of a movement.
  NOT a clear glitch (at most "minor"): hands or fingers that blur, warp or merge with what they touch for a moment while she moves
  or grabs something; a tiny shimmer on skin, hair, fabric or water; compression blocks; motion blur; small text or a logo on a
  sign, a bag or clothes that is garbled or changes; a cut that the SOURCE also has.

BACKGROUND: the place around her breaks.
  Clear: walls, doors, floor, furniture or the building move, bend or change shape; the whole place changes; a person appears or
  vanishes behind her; an object jumps from one place to another, or appears from nothing close to her; a mirror or reflection
  shows another person, other hair or other clothes than hers, or moves differently from her.
  NOT a background flaw: the camera moves, turns, zooms or shakes (the background then moves on screen: that is normal, above all
  when the SOURCE moves the same way); things that move in real life (cars driving, people walking, trees, water, a screen); light
  that changes. At most "minor": a small or far-away detail that appears, vanishes or changes (a car far down the street, a print
  or a logo on a bag).

Write the evidence first, then the verdicts:
- moments: each flaw you see in the RENDER: second (a number, from the start of the RENDER), flaw ("glitch" or "background"),
  what (what a viewer sees, in a few words), in_source ("yes" if the SOURCE shows the same thing at that moment, else "no"),
  level ("minor" or "clear"). Empty if there is none.
- glitch: "none", "minor" or "clear": the worst glitch moment that is not in the SOURCE.
- background: "none", "minor" or "clear": the worst background moment that is not in the SOURCE."""
ASK_V = hashlib.sha1(ASK.encode()).hexdigest()[:8]

SCHEMA = {"type": "OBJECT", "required": ORDER, "propertyOrdering": ORDER, "properties": {
    "moments": {"type": "ARRAY", "maxItems": 8, "items": {
        "type": "OBJECT", "required": ["second", "flaw", "what", "in_source", "level"],
        "propertyOrdering": ["second", "flaw", "what", "in_source", "level"],
        "properties": {"second": {"type": "NUMBER"}, "flaw": {"type": "STRING", "enum": FLAWS}, "what": {"type": "STRING"},
                       "in_source": {"type": "STRING", "enum": ["yes", "no"]},
                       "level": {"type": "STRING", "enum": ["minor", "clear"]}}}},
    "glitch": {"type": "STRING", "enum": LEVELS},
    "background": {"type": "STRING", "enum": LEVELS}}}


def _fg():
    import face_gemini as FG   # one home for the money errors, the price and the clip length
    return FG


def _now(clock=time.time) -> str:
    return datetime.fromtimestamp(clock(), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ the one call
def _call(parts: list, model: str) -> tuple[str, dict]:
    """The same call as core/face_gemini._call, with this module's schema."""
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
        raise FG.BadAnswer(f"no answer (finishReason {cand.get('finishReason')},"
                           f" blockReason {(data.get('promptFeedback') or {}).get('blockReason')})", FG.cost(usage))
    return out, usage


def checked(j: dict, dur: float | None) -> dict:
    """The evidence check. Raises ValueError on an answer outside the closed lists."""
    said = {f: j.get(f) for f in FLAWS}
    if any(v not in LEVELS for v in said.values()):
        raise ValueError(f"answer outside none/minor/clear: {said!r}")
    raw = [x for x in (j.get("moments") or []) if isinstance(x, dict)]
    moments = []
    for x in raw:
        try:
            s = float(x.get("second"))
        except (TypeError, ValueError):
            continue
        what = str(x.get("what") or "").strip()
        if not what or s < 0 or (dur is not None and s > dur + 1.0) or x.get("flaw") not in FLAWS \
                or x.get("level") not in ("minor", "clear"):
            continue
        moments.append({"second": round(s, 1), "flaw": x["flaw"], "what": what[:200],
                        "in_source": "yes" if x.get("in_source") == "yes" else "no", "level": x["level"]})
    final = {}
    for f in FLAWS:
        backed = [m for m in moments if m["flaw"] == f and m["level"] == "clear" and m["in_source"] == "no"]
        final[f] = "unsure" if (said[f] == "clear") != bool(backed) else said[f]
    would = "fail" if "clear" in final.values() else ("unsure" if "unsure" in final.values() else "pass")
    return {"moments": moments[:8], **final, "would": would, "said": said, "dropped": len(raw) - len(moments)}


def ask(render: bytes, source: bytes, dur: float | None, model: str = MODEL) -> dict:
    """One Gemini call: the question, the small SOURCE, the small RENDER. Raises on failure (NoCredit on money; BadAnswer, with its
    cost, on an answer that cannot be used)."""
    import reel_compare as RC
    FG = _fg()
    if max(len(render), len(source)) > RC.MAX_MB * 1024 * 1024:   # one size bar for the Review and the scorer; never sent
        raise ValueError(f"a video is over {RC.MAX_MB} MB even small")
    parts = [{"text": ASK},
             {"text": "SOURCE (reference only):"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(source).decode()}},
             {"text": "RENDER (judge this one):"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(render).decode()}}]
    txt, usage = _call(parts, model)
    try:
        j = json.loads(txt)
        if not isinstance(j, dict):
            raise ValueError("the answer is not an object")
        c = checked(j, dur)
    except (ValueError, TypeError) as exc:
        raise FG.BadAnswer(f"{type(exc).__name__}: {str(exc)[:160]}", FG.cost(usage)) from exc
    return {**c, "model": model, "ask": ASK_V,
            "usage": {k: usage.get(k) for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "costUsd") if k in usage},
            "usd": FG.cost(usage), "seconds": dur}


# ------------------------------------------------------------------------------------------------ the guarded read (the Review)
def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load() -> dict:
    d = _read_json(STORE)
    d.setdefault("reads", {})
    d.setdefault("calls", {})
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".reel_flaws.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def _sig(p: str) -> str:
    st = Path(p).stat()
    return hashlib.sha256(f"{Path(p).name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:12]


def key_for(video: str, source: str) -> str:
    return f"{_sig(video)}|{_sig(source)}|{ASK_V}"


def read(video: str, source: str | None, *, clock=time.time) -> dict:
    """The answer for this Reel file + source file: from the store, or one new call. {"ok": False, "why"} when there is none now.
    Never raises."""
    try:
        if not video or not Path(str(video)).is_file():
            return {"ok": False, "why": "the Reel file is not on the server"}
        if not source or not Path(str(source)).is_file():
            return {"ok": False, "why": "no source clip on record for this Reel"}
        k = key_for(str(video), str(source))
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
                ren, src = RC.small(str(video)), RC.small(str(source))
                if max(len(ren), len(src)) > RC.MAX_MB * 1024 * 1024:
                    raise ValueError(f"a video is over {RC.MAX_MB} MB even small")
                dur = _fg().duration(str(video))
                d["calls"][day] = int(d["calls"].get(day) or 0) + 1
                d["reads"][k] = {"ok": False, "why": "a call was started and no answer was saved (the process stopped)",
                                 "tried_ts": clock(), "at": _now(clock)}
                _save(d)   # counted and marked before the call: a process stopped mid-call still counts and still waits RETRY_S
                rec = {"ok": True, "at": _now(clock), **ask(ren, src, dur), "video": str(video), "source": str(source)}
            except Exception as exc:  # noqa: BLE001  recorded, waits RETRY_S; a billed answer keeps its cost
                rec = {"ok": False, "why": f"{type(exc).__name__}: {str(exc)[:200]}", "tried_ts": clock(), "at": _now(clock),
                       "usd": float(getattr(exc, "usd", 0.0) or 0.0)}
            d["reads"][k] = rec
            _save(d)
            return rec
    except Exception as exc:  # noqa: BLE001  a read never breaks the review
        return {"ok": False, "why": f"read failed: {type(exc).__name__}"}


def reason(r: dict) -> str:
    """One plain line for the Review: the clear flaws, with the second."""
    out = []
    for f, word in (("glitch", "glitch"), ("background", "background breaks")):
        if r.get(f) == "clear":
            m = next((x for x in r.get("moments") or [] if x["flaw"] == f and x["level"] == "clear" and x["in_source"] == "no"), {})
            out.append(f"{word} at {m.get('second')} s: {m.get('what')}")
    return "; ".join(out)[:300]


def review_result(r: dict | None, counted: bool) -> dict:
    """What core/machine_review records. Counted (switch on) = a clear flaw fails; anything else passes. Off = never decides."""
    if not r or not r.get("ok"):
        return {"result": "pass", "reason": "", "readings": {"read": False, "why": str((r or {}).get("why") or "no answer")[:240]}}
    why = reason(r)
    fail = bool(counted) and r.get("would") == "fail"
    return {"result": "fail" if fail else "pass", "reason": why if fail else "",
            "readings": {"read": True, "would": r.get("would"), "counted": bool(counted), "why": why,
                         "glitch": r.get("glitch"), "background": r.get("background"), "moments": (r.get("moments") or [])[:8],
                         "said": r.get("said"), "model": r.get("model"), "usd": r.get("usd"), "at": r.get("at")}}
