"""director-1130: the director step for a Reel remake.

Vincent, Nov 30: "The prompt should be simple lol, what oufit she will be wearing, if the reels involve something like this like an
extra elentmnet like that it also mentions it, it just prompot in a tempaltes way that cause the Wan 3.0 to be dumb, like we need a
real multimodaller prompter like a director" / "it need to look at the video and know what ups".

Seen that day on 4 Wan renders next to their sources: the fixed template never says what she wears or what happens, so a top lifted
over a bikini showed nothing, a lips close-up became a mid shot, an end smirk went blank.

One multimodal call per Reel: the model WATCHES the source clip and LOOKS at her approved first frame, then writes, in plain words,
what she wears (plus any piece the action needs that the frame does not show), the extra elements the action depends on, and what
happens. core/source_pack._video_prompt puts those lines into the video prompt. It never describes a person's face, hair or body.

Never blocks a render: no answer = the template prompt goes out as before. One answer per (source, first frame) is kept in
state/reel_director.json; a failure waits RETRY_S before the next try; MAX_CALLS_DAY stops a runaway.
CLI: python -m core.reel_director <code> <clip.mp4> <first_frame.png>   (one real call, prints the lines)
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

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RD_STATE_DIR") or ROOT / "state")
STORE = STATE / "reel_director.json"
LOCK = STATE / ".reel_director.lock"
MODEL = "gemini-3.1-pro-preview"      # clients/gemini_client's own default; config director_model overrides
FALLBACK_MODEL = "gemini-3.1-flash-lite"   # the label reader's model (state/trend_settings.json label_model), known to answer
MAX_VIDEO_MB = 14                     # same inline limit as the label reader
MAX_CALLS_DAY = 60                    # GUESS: 4 Reels a day x retries, with room; a runaway stops here
RETRY_S = 1800                        # a failed read is tried again after 30 min, not every tick
LINE_MAX = 420                        # characters per written line: the prompt stays short
CALL_HOOK = None                      # tests: fn(text, image_bytes, video_bytes, model) -> (json_text, usage)

ASK = """You are the director of a video remake.
The VIDEO is the source Reel. The IMAGE is the approved first frame of OUR model: she takes the place of the woman in the video.
A video model will get both, plus your words. Your words tell it what it could not guess. Watch the whole video first.

Rules for every field:
- Describe clothes, objects, places, actions and how close the camera is. Plain short sentences.
- NEVER describe any person's face, hair, skin, age or body shape. Call our model "she". Never name the source woman.
- No text overlays, captions or watermarks: do not mention them.

Fields:
- outfit: what she wears in the IMAGE (top, bottoms, shoes, anything in her hands or on her head), one sentence.
- outfit_needed: if what happens in the VIDEO only works with a piece of clothing the IMAGE does not show (something worn
  underneath that gets shown, a piece that is taken off, put on, pulled or opened), say exactly what the piece is (type and colour
  as in the VIDEO), where it is worn and at which moment it shows. Otherwise an empty string.
- extra_elements: the objects, props or other people the action depends on (at most 4). Each: what it is and what happens to it.
  An empty list if there are none.
- action: what happens from start to end, in order, in 2 to 4 sentences. Include how close the camera is at the start, any move
  closer or further, and her last pose and expression.
- outfit_is_the_point: true only if showing clothing or what is under it is what the video is about.
- direction: the order you give the video model, written the way a human director would say it after watching the video.
  2 to 5 short sentences. Say what must stay and what changes, with these forms:
    "Keep <thing> exactly as in Video 1."  for a prop, another person, a gesture, how close the camera is, the ending.
    "Switch her outfit to the outfit in Image 1."  her clothes always come from Image 1.
    "but underneath she still wears <piece> from Video 1, shown when <moment>."  only when the action needs a piece Image 1
    does not show.
  Name only what matters for THIS video. A plain talking video with nothing special needs one or two sentences (the camera
  distance and her expression). Do not repeat the spoken words. Use the names Image 1 and Video 1.
  Be concrete: say the distance and the gesture in plain words ("so close that only her lips and nose fill the frame",
  "she sticks out her tongue", "she ends on a smirk at the camera"), never just "her expressions" or "the camera"."""

VERSION = 3   # 2 = the director also writes the order ("direction"); an older read is asked again
SCHEMA = {"type": "OBJECT", "required": ["outfit", "outfit_needed", "extra_elements", "action", "outfit_is_the_point", "direction"],
          "properties": {"outfit": {"type": "STRING"}, "outfit_needed": {"type": "STRING"},
                         "extra_elements": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 4},
                         "action": {"type": "STRING"}, "outfit_is_the_point": {"type": "BOOLEAN"},
                         "direction": {"type": "STRING"}}}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"reads": {}}
    except (OSError, ValueError):
        return {"reads": {}}


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".reel_director.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def key_for(code: str, frame: str, ctx: str = "") -> str:
    try:
        sha = hashlib.sha256(Path(frame).read_bytes()).hexdigest()[:12]
    except OSError:
        sha = "noframe"
    return f"{code}|{sha}|v{VERSION}" + ("|" + hashlib.sha256(ctx.encode("utf-8")).hexdigest()[:8] if ctx else "")   # vars-1130: another card or miss = another read


def failure(code: str, frame: str, card_text: str = "", miss: str = "") -> str:
    """director-hold-1201: why there is no read of this source + first frame ("" = none on record). Reads the store only, no call."""
    try:
        d = load()
        r = (d.get("reads") or {}).get(key_for(code, frame, _ctx(card_text, miss)))
        if isinstance(r, dict) and not r.get("ok"):
            return str(r.get("why") or "the last read failed")[:300]
        if int((d.get("calls") or {}).get(_now()[:10]) or 0) >= MAX_CALLS_DAY:
            return f"the daily cap of {MAX_CALLS_DAY} reads is reached"
    except Exception:  # noqa: BLE001
        pass
    return ""


def _clean(s, n: int = LINE_MAX) -> str:
    s = " ".join(str(s or "").replace('"', "'").split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:") + "."


def lines(r: dict | None) -> list[str]:
    """The plain lines that go into the video prompt. [] = nothing usable (the template goes out as it is)."""
    if not r or not r.get("ok"):
        return []
    order = _clean(r.get("direction"), 700)
    if order:   # director-1130b (Vincent: "keep X the same way, but switch her oufit to the new oufit, but the underlying outfit is
        return ["Direction: " + order]   # still the bikini from the video ... a Smart Prompter instead of just doing tempaltyes")
    out = []
    fit = _clean(r.get("outfit"))
    need = _clean(r.get("outfit_needed"))
    if fit or need:
        out.append("Outfit: " + (fit + " " if fit else "") + (need if need else ""))
    extra = [_clean(x, 160) for x in (r.get("extra_elements") or []) if str(x or "").strip()][:4]
    if extra:
        out.append("Also in Video 1, keep it: " + "; ".join(x.rstrip(".") for x in extra) + ".")
    act = _clean(r.get("action"), 600)
    if act:
        out.append("What happens: " + act)
    return [x.strip() for x in out]


def _call(text: str, image: bytes, video: bytes, model: str) -> tuple[str, dict]:
    if CALL_HOOK:
        return CALL_HOOK(text, image, video, model)
    import requests
    sys.path.insert(0, str(ROOT))
    from clients.gemini_client import GEN, GeminiClient
    g = GeminiClient(model=model)
    parts = [{"text": text},
             {"inlineData": {"mimeType": "image/png" if image[:4] == b"\x89PNG" else "image/jpeg", "data": base64.b64encode(image).decode()}},
             {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(video).decode()}}]
    cfg = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": 8192, "temperature": 0.2}
    r = g.post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=180)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not r.ok:
        raise RuntimeError(f"Gemini {r.status_code}: {str((data.get('error') or {}).get('message') or r.text)[:200]}")
    out = "".join(p.get("text", "") for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
    return out, data.get("usageMetadata") or {}


def _ctx(card_text: str, miss: str) -> str:
    """vars-1130: what the director is told on top of ASK: the source's variables card (core/reel_vars) and the last miss."""
    out = ""
    if card_text:
        out += ("\n\nThe variables card of this source (written once from Video 1; the Review judges the render against these same"
                " items):\n" + card_text + "\nYour direction must cover the camera distance and every item under 'Depends on'.")
    if miss:
        out += ("\n\nThe last try of this same Reel was turned down: " + miss + "\nMake your direction explicit about exactly"
                " that, in concrete words, so it cannot be missed again.")
    return out


def direct(code: str, clip: str, frame: str, *, model: str | None = None, force: bool = False, clock=time.time,
           card_text: str = "", miss: str = "") -> dict | None:
    """The director's read for this source + first frame, from the store or one new call. None = not available now (never raises)."""
    try:
        ctx = _ctx(card_text, miss)
        k = key_for(code, frame, ctx)
        STATE.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as h:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            d = load()
            reads = d.setdefault("reads", {})
            old = reads.get(k)
            if old and old.get("ok") and not force:
                return old
            if old and not old.get("ok") and not force and clock() - float(old.get("tried_ts") or 0) < RETRY_S:
                return None
            day = _now()[:10]
            calls = d.setdefault("calls", {})
            if int(calls.get(day) or 0) >= MAX_CALLS_DAY:
                return None
            vb = Path(clip).read_bytes()
            ib = Path(frame).read_bytes()
            if len(vb) > MAX_VIDEO_MB * 1024 * 1024:
                reads[k] = {"ok": False, "why": f"clip over {MAX_VIDEO_MB} MB", "tried_ts": clock(), "at": _now()}
                _save(d)
                return None
            rec, err = None, ""
            for m in dict.fromkeys([model or MODEL, FALLBACK_MODEL]):
                calls[day] = int(calls.get(day) or 0) + 1
                try:
                    txt, usage = _call(ASK + ctx, ib, vb, m)
                    j = json.loads(txt)
                    if not str(j.get("action") or "").strip():
                        raise ValueError("no action in the answer")
                    rec = {"ok": True, "code": code, "at": _now(), "model": m, "usage": usage,
                           "outfit": str(j.get("outfit") or ""), "outfit_needed": str(j.get("outfit_needed") or ""),
                           "extra_elements": [str(x) for x in (j.get("extra_elements") or [])][:4],
                           "action": str(j.get("action") or ""), "outfit_is_the_point": bool(j.get("outfit_is_the_point")),
                           "direction": str(j.get("direction") or ""), "card_used": bool(card_text), "miss": miss[:300]}
                    break
                except Exception as exc:  # noqa: BLE001  the next model, then give up for RETRY_S
                    err = f"{m}: {str(exc)[:200]}"
            reads[k] = rec or {"ok": False, "why": err, "tried_ts": clock(), "at": _now()}
            _save(d)
            return rec
    except Exception:  # noqa: BLE001  the director never blocks a render
        return None


if __name__ == "__main__":
    r = direct(sys.argv[1], sys.argv[2], sys.argv[3], force="--force" in sys.argv)
    print(json.dumps(r, ensure_ascii=False, indent=1) if r else "no read: " + json.dumps(load().get("reads", {}).get(key_for(sys.argv[1], sys.argv[3])), ensure_ascii=False))
    for ln in lines(r):
        print(ln)
