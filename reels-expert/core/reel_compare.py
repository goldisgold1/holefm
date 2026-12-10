"""compare-1130: the Review looks at a finished Reel NEXT TO its source.

Vincent, Nov 30: "the review need to look at reel closely snd compare two of the reels should we also use gemini to this".
Seen that day: the machine review passed a render that lost the whole point of its source (a top lifted over a bikini showed
nothing), because it only reads the render on its own (is it her, are there captions, is a frame stuck).

One multimodal call per finished Reel: the model watches the SOURCE and the RENDER, lists what the source depends on (the
director's order is given as a hint when one exists), and says for each thing whether the render kept it.
It never judges the woman's face, hair or body (our model replaces her on purpose) or a changed outfit, unless the action needs
a piece of clothing.

Both videos are sent small (480 px high, no sound): the model samples about one frame a second anyway.
One answer per render file is kept in state/reel_compare.json; a failure waits RETRY_S; MAX_CALLS_DAY stops a runaway.
CLI: python -m core.reel_compare <source.mp4> <render.mp4> [model]     (one real call, prints the answer)
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("RC_STATE_DIR") or ROOT / "state")
STORE = STATE / "reel_compare.json"
LOCK = STATE / ".reel_compare.lock"
MODEL = "gemini-3.1-pro-preview"
FALLBACK_MODEL = "gemini-3.1-flash-lite"
MAX_CALLS_DAY = 40          # GUESS: about 4 Reels a day plus re-reads, with room
RETRY_S = 3600
SMALL_H = 480
MAX_MB = 9                  # per small video; over it the read is skipped
CALL_HOOK = None            # tests: fn(text, source_bytes, render_bytes, model) -> (json_text, usage)
SMALL_HOOK = None           # tests: fn(path) -> bytes

ASK = """You review a video remake. Two videos follow: FIRST the SOURCE, SECOND the RENDER.
The RENDER is meant to be the SOURCE with a different woman in her place. Watch both from start to end.

Do NOT judge: her face, hair, skin or body (she is a different woman on purpose), or that she wears different clothes.
DO judge whether the RENDER kept what the SOURCE depends on:
- how close the camera is at the start, and any move closer or further
- the key gestures and what she does, in the same order
- props, objects and other people the action depends on
- anything that gets shown or revealed (also a piece of clothing, if the action needs it: something worn underneath that is
  shown, a piece taken off or pulled)
- how it ends: her last pose and expression

Fields:
- depends_on: the 2 to 5 things this SOURCE most depends on. For each: thing (short), in_source (what you see in the SOURCE),
  in_render (what you see in the RENDER at the same moment), kept ("yes", "partly" or "no").
- verdict: "kept" if a viewer gets the same video; "partly" if something is weaker; "lost" if the thing the SOURCE is about is
  missing from the RENDER.
- worst: one short sentence naming the most important thing that was lost or weakened, or an empty string."""

SCHEMA = {"type": "OBJECT", "required": ["depends_on", "verdict", "worst"],
          "properties": {"depends_on": {"type": "ARRAY", "maxItems": 5, "items": {
              "type": "OBJECT", "required": ["thing", "in_source", "in_render", "kept"],
              "properties": {"thing": {"type": "STRING"}, "in_source": {"type": "STRING"}, "in_render": {"type": "STRING"},
                             "kept": {"type": "STRING", "enum": ["yes", "partly", "no"]}}}},
              "verdict": {"type": "STRING", "enum": ["kept", "partly", "lost"]}, "worst": {"type": "STRING"}}}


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
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".reel_compare.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STORE)


def key_for(source: str, render: str) -> str:
    def sig(p):
        try:
            st = Path(p).stat()
            return hashlib.sha256(f"{Path(p).name}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:12]
        except OSError:
            return "gone"
    return f"{sig(source)}|{sig(render)}"


def small(path: str) -> bytes:
    """The video at SMALL_H px high, no sound (a temp copy; the original is never touched)."""
    if SMALL_HOOK:
        return SMALL_HOOK(path)
    with tempfile.TemporaryDirectory(prefix="rc-") as td:
        out = Path(td) / "s.mp4"
        subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(path), "-an", "-vf", f"scale=-2:{SMALL_H}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", str(out)], check=True, capture_output=True, timeout=180)
        return out.read_bytes()


def _call(text: str, src: bytes, ren: bytes, model: str) -> tuple[str, dict]:
    if CALL_HOOK:
        return CALL_HOOK(text, src, ren, model)
    import requests
    sys.path.insert(0, str(ROOT))
    from clients.gemini_client import GEN, GeminiClient
    g = GeminiClient(model=model)
    parts = [{"text": text}, {"text": "SOURCE:"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(src).decode()}},
             {"text": "RENDER:"}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(ren).decode()}}]
    cfg = {"responseMimeType": "application/json", "responseSchema": SCHEMA, "maxOutputTokens": 8192, "temperature": 0.1}
    r = g.post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=240)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not r.ok:
        raise RuntimeError(f"Gemini {r.status_code}: {str((data.get('error') or {}).get('message') or r.text)[:200]}")
    out = "".join(p.get("text", "") for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
    return out, data.get("usageMetadata") or {}


PRICE_FACTOR = {MODEL: 1.0, FALLBACK_MODEL: 0.125}   # price-1202: per token vs Pro (core/reviewer_score.PRICE_FACTOR, same values)


def usd(usage: dict | None, model: str) -> float | None:
    """price-1202 (C-RV05: "the compare spends Gemini money that is never counted"): what ONE answered call cost. The bill's own
    figure when the answer carries one (costUsd), else its tokens at Pro's price (core/face_gemini.cost) times the answering
    model's factor; an unknown model is priced as Pro (never under-counted). None = could not be priced."""
    try:
        if (usage or {}).get("costUsd") is not None:
            return round(float(usage["costUsd"]), 6)
        if str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
        import face_gemini as FG
        return round(FG.cost(usage or {}) * PRICE_FACTOR.get(str(model), 1.0), 6)
    except Exception:  # noqa: BLE001
        return None


def question(hint: str = "") -> str:
    """The words sent with the two videos (one home: the Review and core/reviewer_score ask the same question)."""
    return ASK + (("\n\nThe variables card of this SOURCE (written once; the maker worked from it):\n" + hint + "\nJudge every item"
                   " under 'Depends on' as one entry of depends_on, with the same names, and the camera distance. Add one more"
                   " entry only if something else the SOURCE is about is missing from the RENDER.") if hint else "")   # vars-1130


def compare(source: str, render: str, *, hint: str = "", model: str | None = None, force: bool = False, keep: bool = True,
            clock=time.time) -> dict | None:
    """The comparison for this source + render, from the store or one new call. None = not available now (never raises)."""
    try:
        k = key_for(source, render)
        STATE.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as h:
            fcntl.flock(h.fileno(), fcntl.LOCK_EX)
            d = load()
            reads = d.setdefault("reads", {})
            old = reads.get(k)
            if keep and old and old.get("ok") and not force:
                return old
            if keep and old and not old.get("ok") and not force and clock() - float(old.get("tried_ts") or 0) < RETRY_S:
                return None
            day = _now()[:10]
            calls = d.setdefault("calls", {})
            if int(calls.get(day) or 0) >= MAX_CALLS_DAY:
                return None
            sb, rb = small(source), small(render)
            if max(len(sb), len(rb)) > MAX_MB * 1024 * 1024:
                if keep:
                    reads[k] = {"ok": False, "why": f"a video is over {MAX_MB} MB even small", "tried_ts": clock(), "at": _now()}
                    _save(d)
                return None
            text = question(hint)
            rec, err, billed = None, "", 0.0
            for m in dict.fromkeys([model or MODEL] + ([] if model else [FALLBACK_MODEL])):
                calls[day] = int(calls.get(day) or 0) + 1
                usage = None
                try:
                    txt, usage = _call(text, sb, rb, m)
                    j = json.loads(txt)
                    if j.get("verdict") not in ("kept", "partly", "lost"):
                        raise ValueError("no verdict in the answer")
                    rec = {"ok": True, "at": _now(), "model": m, "usage": usage, "usd": usd(usage, m), "verdict": j["verdict"],
                           "worst": str(j.get("worst") or ""), "depends_on": [x for x in (j.get("depends_on") or []) if isinstance(x, dict)][:5],
                           "source": str(source), "render": str(render), "hinted": bool(hint)}
                    break
                except Exception as exc:  # noqa: BLE001
                    err = f"{m}: {str(exc)[:200]}"
                    if usage is not None:   # price-1202: answered (billed) but unusable: its price still counts
                        billed += float(usd(usage, m) or 0.0)
            if rec is not None and billed:
                rec["usd_failed_before"] = round(billed, 6)
            if keep or rec is None:
                reads[k] = rec or {"ok": False, "why": err, "tried_ts": clock(), "at": _now(), "usd": round(billed, 6)}
            _save(d)
            return rec
    except Exception:  # noqa: BLE001  the comparison never breaks the review
        return None


def reason(r: dict | None) -> str:
    """One plain line for the Review."""
    if not r or not r.get("ok") or r.get("verdict") == "kept":
        return ""
    lost = [str(x.get("thing")) for x in r.get("depends_on") or [] if x.get("kept") == "no"]
    weak = [str(x.get("thing")) for x in r.get("depends_on") or [] if x.get("kept") == "partly"]
    head = "lost from the source" if r["verdict"] == "lost" else "weaker than the source"
    what = "; ".join(lost + weak)[:200]
    return f"{head}: {what or r.get('worst')}"[:300]


if __name__ == "__main__":
    r = compare(sys.argv[1], sys.argv[2], model=(sys.argv[3] if len(sys.argv) > 3 else None), keep=False)
    print(json.dumps(r, ensure_ascii=False, indent=1) if r else "no read")
