"""vars-1130: the variables card of a source Reel. ONE list, written once, read by everyone.

Vincent, Nov 30: "in ordeer ro to do taht it need to install the reels varibles". Before this the director (writes the video
prompt) and the Review comparison (checks the render against the source) each made up their own list of what matters, so the
maker and the checker could disagree about what the Reel is about.

One multimodal read of the SOURCE per Reel (the strong model): what it is about, how close the camera is, what happens in order,
the 2 to 5 things it depends on, how it ends, and whether a piece of clothing matters. Kept in state/reel_vars.json.
 - core/reel_director gets the card and must cover every item (core/higgsfield_step passes it)
 - core/reel_compare judges the render against the same items (core/machine_review passes it)
 - last_miss(): what the last try of the same card got wrong (the Review's source check, a person's reject reason), so the
   next try is told. It never describes a person's face, hair or body.
Never blocks: no card = both steps work as before. A failure waits RETRY_S; MAX_CALLS_DAY stops a runaway.
CLI: python -m core.reel_vars <code> <clip.mp4>      (one real call, prints the card)
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RV_STATE_DIR") or ROOT / "state")
STORE = STATE / "reel_vars.json"
LOCK = STATE / ".reel_vars.lock"
MODEL = "gemini-3.1-pro-preview"
FALLBACK_MODEL = "gemini-3.1-flash-lite"
VERSION = 1
MAX_VIDEO_MB = 14
MAX_CALLS_DAY = 40          # GUESS: about 4 new sources a day plus older ones met in Review, with room
RETRY_S = 1800
CALL_HOOK = None            # tests: fn(text, video_bytes, model) -> (json_text, usage)

ASK = """You watch one short vertical video (the SOURCE). Another woman will be put in the place of the woman in it, and a
video model will remake it. Write the card of what this video IS, so the maker and the checker work from one list.
Watch it from start to end, with the sound.

Rules: plain short sentences. Describe clothes, objects, places, actions and how close the camera is.
NEVER describe any person's face, hair, skin, age or body shape. Do not mention text overlays, captions or watermarks.

Fields:
- about: one sentence: what this video is about, the reason someone watches it to the end.
- framing: how close the camera is at the start, in concrete words ("so close that only her lips and nose fill the frame",
  "from the waist up", "full body"), and any move closer or further.
- actions: what she does, in order, 2 to 6 short steps.
- depends_on: the 2 to 5 things this video cannot lose. Each: thing (a short name), why (what breaks without it), when (the
  moment it shows). Think of: the camera distance, a key gesture, a prop or another person, something that gets shown or
  revealed, the ending.
- ending: her last pose and expression.
- outfit_matters: true only if the action needs a piece of clothing (something worn underneath that is shown, a piece taken
  off, pulled or opened).
- outfit_piece: if outfit_matters, exactly which piece (type and colour), where it is worn and when it shows. Else empty."""

SCHEMA = {"type": "OBJECT", "required": ["about", "framing", "actions", "depends_on", "ending", "outfit_matters", "outfit_piece"],
          "properties": {"about": {"type": "STRING"}, "framing": {"type": "STRING"},
                         "actions": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 6},
                         "depends_on": {"type": "ARRAY", "maxItems": 5, "items": {
                             "type": "OBJECT", "required": ["thing", "why", "when"],
                             "properties": {"thing": {"type": "STRING"}, "why": {"type": "STRING"}, "when": {"type": "STRING"}}}},
                         "ending": {"type": "STRING"}, "outfit_matters": {"type": "BOOLEAN"}, "outfit_piece": {"type": "STRING"}}}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"cards": {}}
    except (OSError, ValueError):
        return {"cards": {}}


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".reel_vars.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def key_for(code: str) -> str:
    return f"{code}|v{VERSION}"


def _s(x, n: int = 300) -> str:
    return " ".join(str(x or "").replace('"', "'").split())[:n]


def _call(text: str, video: bytes, model: str) -> tuple[str, dict]:
    if CALL_HOOK:
        return CALL_HOOK(text, video, model)
    import requests
    sys.path.insert(0, str(ROOT))
    from clients.gemini_client import GEN, GeminiClient
    g = GeminiClient(model=model)
    parts = [{"text": text}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(video).decode()}}]
    cfg = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": 8192, "temperature": 0.1}
    r = g.post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=180)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not r.ok:
        raise RuntimeError(f"Gemini {r.status_code}: {str((data.get('error') or {}).get('message') or r.text)[:200]}")
    out = "".join(p.get("text", "") for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
    return out, data.get("usageMetadata") or {}


def cached(code: str) -> dict | None:
    c = (load().get("cards") or {}).get(key_for(str(code or "")))
    return c if c and c.get("ok") else None


def card(code: str, clip: str, *, model: str | None = None, force: bool = False, clock=time.time) -> dict | None:
    """The card of this source, from the store or one new call. None = not available now (never raises)."""
    try:
        if not code:
            return None
        k = key_for(code)
        STATE.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as h:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            d = load()
            cards = d.setdefault("cards", {})
            old = cards.get(k)
            if old and old.get("ok") and not force:
                return old
            if old and not old.get("ok") and not force and clock() - float(old.get("tried_ts") or 0) < RETRY_S:
                return None
            day = _now()[:10]
            calls = d.setdefault("calls", {})
            if int(calls.get(day) or 0) >= MAX_CALLS_DAY:
                return None
            vb = Path(clip).read_bytes()
            if len(vb) > MAX_VIDEO_MB * 1024 * 1024:
                cards[k] = {"ok": False, "why": f"clip over {MAX_VIDEO_MB} MB", "tried_ts": clock(), "at": _now()}
                _save(d)
                return None
            rec, err = None, ""
            for m in dict.fromkeys([model or MODEL] + ([] if model else [FALLBACK_MODEL])):
                calls[day] = int(calls.get(day) or 0) + 1
                try:
                    txt, usage = _call(ASK, vb, m)
                    j = json.loads(txt)
                    dep = [{"thing": _s(x.get("thing"), 80), "why": _s(x.get("why"), 200), "when": _s(x.get("when"), 160)}
                           for x in (j.get("depends_on") or []) if isinstance(x, dict) and _s(x.get("thing"))][:5]
                    if not dep or not _s(j.get("about")):
                        raise ValueError("no card in the answer")
                    rec = {"ok": True, "code": code, "at": _now(), "model": m, "usage": usage, "about": _s(j.get("about")),
                           "framing": _s(j.get("framing")), "actions": [_s(x, 200) for x in (j.get("actions") or [])][:6],
                           "depends_on": dep, "ending": _s(j.get("ending")), "outfit_matters": bool(j.get("outfit_matters")),
                           "outfit_piece": _s(j.get("outfit_piece")) if j.get("outfit_matters") else ""}
                    break
                except Exception as exc:  # noqa: BLE001  the next model, then wait RETRY_S
                    err = f"{m}: {str(exc)[:200]}"
            cards[k] = rec or {"ok": False, "why": err, "tried_ts": clock(), "at": _now()}
            _save(d)
            return rec
    except Exception:  # noqa: BLE001  the card never blocks a render or a review
        return None


def text(c: dict | None) -> str:
    """The card as a short plain block for another model's instructions. "" = no card."""
    if not c or not c.get("ok"):
        return ""
    out = ["About: " + c.get("about", ""), "Camera: " + c.get("framing", "")]
    if c.get("actions"):
        out.append("What happens, in order: " + " / ".join(c["actions"]))
    out.append("Depends on:")
    out += [f"  {i}. {x['thing']} ({x.get('when') or 'throughout'}): {x.get('why', '')}" for i, x in enumerate(c.get("depends_on") or [], 1)]
    out.append("Ending: " + c.get("ending", ""))
    if c.get("outfit_matters") and c.get("outfit_piece"):
        out.append("A piece of clothing matters: " + c["outfit_piece"])
    return "\n".join(out)


def last_miss(ec_id) -> str:
    """What the last try of this card got wrong, in one plain line ("" = nothing on record).
    The newest Review verdict of the card: its source check said something was lost. Plus a person's reject reason, when one
    was written (the bare tick "other" says nothing and is left out)."""
    out = []
    try:
        v = (json.loads((STATE / "machine_review.json").read_text(encoding="utf-8")).get("verdicts") or {})
        rows = [x for x in (v.values() if isinstance(v, dict) else v)
                if isinstance(x, dict) and x.get("kind") == "reel" and str(x.get("id") or "").startswith(str(ec_id) + "-RV")]
        rows.sort(key=lambda x: str(x.get("at") or ""))
        if rows:
            for c in rows[-1].get("checks") or []:
                rd = c.get("readings") or {}
                if c.get("name") == "source" and rd.get("would") == "fail" and rd.get("why"):
                    out.append(_s(rd["why"], 240))
    except Exception:  # noqa: BLE001
        pass
    try:
        q = json.loads((STATE / "review_queue.json").read_text(encoding="utf-8"))
        items = q.get("items") if isinstance(q, dict) else q
        items = list(items.values()) if isinstance(items, dict) else (items or [])
        rj = [x["rejected"] for x in items if isinstance(x, dict) and x.get("state") == "rejected"
              and isinstance(x.get("rejected"), dict) and str(x.get("ec_id")) == str(ec_id)]
        rj.sort(key=lambda x: str(x.get("at") or ""))
        if rj:
            why = [str(r) for r in (rj[-1].get("reasons") or []) if str(r).strip().lower() != "other"]
            note = _s(rj[-1].get("note"), 200)
            said = "; ".join(why + ([note] if note else []))
            if said:
                out.append("a person turned it down: " + said)
    except Exception:  # noqa: BLE001
        pass
    return " | ".join(out)[:400]


if __name__ == "__main__":
    c = card(sys.argv[1], sys.argv[2], force="--force" in sys.argv)
    print(text(c) if c else "no card: " + json.dumps(load().get("cards", {}).get(key_for(sys.argv[1])), ensure_ascii=False))
    if c:
        print("tokens:", c.get("usage"))
