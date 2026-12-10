"""Hosted speech-to-text with a local fallback (Vincent Dec 1 2026: "let use that" = Whisper Large v3 through OpenRouter).

Why: the host runs faster-whisper base.en (the second-smallest model, English only). It mishears, and the word check then
compares two mishearings. A large hosted model costs about $0.0001 for a 15 s Reel.

- transcribe(path) -> {"text", "engine", "hosted": bool, "seconds", "cost_usd", "why_local"}.
- Hosted first. ANY hosted failure (no key, HTTP error, timeout, daily cap reached) falls back to the local engine and says
  so in "why_local": speech reading never stops, and a fallback is never silent (one row per call in the log).
- Spend guard: DAY_CAP_USD a day (TARGET, not a provider cap). At the cap the rest of the day runs local.
- Callers: core/prepub_transcript (the word check before posting), core/reel_labels (source labels) and through it
  core/usfit_read (the US-fit read of a finished Reel). core/finish.py (captions) is a pinned file and is not touched here.
- preflight1203 (audit part 7: 76 of 198 reads on Dec 1 fell back on OpenRouter 402 and nothing said so): a fallback is loud.
  The result carries fallback=True; mark(path) gives the caller {"asr_fallback": reason} for its own record (word check row,
  label row, US-fit row); and ONE card per outage (fallbacks of one kind in a row: out of credit, our day cap, no key, an
  error) goes to Vincent; the next hosted read that works ends the outage and solves its card. state/asr_outage.json.
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("ASR_STATE_DIR") or ROOT / "state")
LOG = STATE / "asr_hosted_log.jsonl"
OUTAGE = STATE / "asr_outage.json"
OUTAGE_LOCK = STATE / ".asr_outage.lock"
ENV_FILE = Path(os.environ.get("ASR_ENV_FILE") or ROOT / ".env")
URL = "https://openrouter.ai/api/v1/audio/transcriptions"
MODEL = "openai/whisper-large-v3"
USD_PER_SECOND = 0.0000075      # MEASURED from the OpenRouter models list, Dec 1 2026
DAY_CAP_USD = 1.00              # TARGET: about 2,200 minutes of speech a day; over it = local engine
TIMEOUT_S = 40                  # stays inside the label reader's own speech-to-text alarm
MIN_SECONDS = 0.5

TRANSPORT = None                # tests: fn(url, headers, body_dict, timeout) -> (status:int, json:dict)
LOCAL_HOOK = None               # tests: fn(path) -> str
AUDIO_HOOK = None               # tests: fn(path) -> (bytes, seconds)
CARD_HOOK = None                # tests: fn(**problem) -> {"id": ...}; None = core/problems (only on the real state folder)
SOLVE_HOOK = None               # tests: fn(problem_id, note)
FALLBACKS: dict = {}            # this process: file path -> why the hosted read fell back (mark(path) reads it)


def _key() -> str:
    k = os.environ.get("OPENROUTER_API_KEY") or ""
    if not k and ENV_FILE.is_file():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith("OPENROUTER_API_KEY="):
                k = line.split("=", 1)[1].strip().strip('"').strip("'")
    return k


def _audio(path: Path) -> tuple[bytes, float]:
    """The clip's sound as 16 kHz mono FLAC, and its length in seconds."""
    if AUDIO_HOOK:
        return AUDIO_HOOK(path)
    ff = shutil.which("ffmpeg") or "ffmpeg"
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "a.flac"
        subprocess.run([ff, "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", str(out)],
                       capture_output=True, timeout=300)
        if not out.is_file() or out.stat().st_size < 200:
            return b"", 0.0
        pr = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                             "default=nw=1:nk=1", str(out)], capture_output=True, text=True, timeout=60)
        try:
            secs = float((pr.stdout or "0").strip() or 0)
        except ValueError:
            secs = 0.0
        return out.read_bytes(), secs


def _post(url: str, headers: dict, body: dict, timeout: int) -> tuple[int, dict]:
    if TRANSPORT:
        return TRANSPORT(url, headers, body, timeout)
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:  # noqa: BLE001
            return e.code, {}


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def spent_today() -> float:
    if not LOG.is_file():
        return 0.0
    day, total = _today(), 0.0
    for line in LOG.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if str(r.get("at", "")).startswith(day):
            total += float(r.get("cost_usd") or 0)
    return round(total, 6)


def _log(row: dict) -> None:
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _local(path: Path) -> str:
    if LOCAL_HOOK:
        return LOCAL_HOOK(path)
    import finish as F                      # pinned module: called, never edited
    return " ".join(c["text"] for c in F._whisper_chunks(str(path), words_per_chunk=12))


def _hosted(path: Path, language: str | None) -> dict:
    key = _key()
    if not key:
        raise RuntimeError("no OpenRouter key on this host")
    if spent_today() >= DAY_CAP_USD:
        raise RuntimeError(f"daily cap ${DAY_CAP_USD:.2f} reached")
    data, secs = _audio(path)
    if not data or secs < MIN_SECONDS:
        return {"text": "", "seconds": secs, "cost_usd": 0.0}       # no sound: nothing to send, nothing to pay
    body = {"model": MODEL, "input_audio": {"data": base64.b64encode(data).decode(), "format": "flac"}, "temperature": 0}
    if language:
        body["language"] = language
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json", "X-Title": "reels speech reader"}
    status, js = 0, {}
    for attempt in range(2):
        status, js = _post(URL, headers, body, TIMEOUT_S)
        if status == 200:
            break
        if status in (429, 500, 502, 503, 504) and attempt == 0:
            time.sleep(3)
            continue
        break
    if status != 200 or "text" not in js:
        msg = str(((js or {}).get("error") or {}).get("message") or "")[:120]
        raise RuntimeError(f"hosted speech service answered {status} {msg}".strip())
    return {"text": str(js.get("text") or "").strip(), "seconds": secs, "cost_usd": round(secs * USD_PER_SECOND, 6)}


def _kind(why: str) -> str:
    w = why.lower()
    if " 402" in w or "credit" in w:
        return "credit"
    if "daily cap" in w:
        return "day_cap"
    if "no openrouter key" in w:
        return "no_key"
    return "error"


_CARD_TEXT = {
    "credit": ("Speech reader out of credit: Reels are read by the small local model",
               "Top up the OpenRouter credit (openrouter.ai, Credits). It ends by itself on the next hosted read that works."),
    "day_cap": ("Speech reader hit its $1 a day cap: the rest of the day is read by the small local model",
                "Nothing to do unless it repeats: it ends at 00:00 UTC. A repeat means the cap in core/asr_hosted.py is too low."),
    "no_key": ("Speech reader has no OpenRouter key on the server: Reels are read by the small local model",
               "The OpenRouter key is missing from the server's .env. It ends by itself once a hosted read works."),
    "error": ("Speech reader failing: Reels are read by the small local model",
              "The hosted reader answers with an error (see state/asr_hosted_log.jsonl). It ends by itself once a hosted read works."),
}


def _real_state() -> bool:
    return STATE.resolve() == (ROOT / "state").resolve()


def _card(kind: str, since: str, why: str, purpose: str):
    title, fix = _CARD_TEXT[kind]
    details = (f"Since {since} UTC the hosted speech reader (OpenRouter, {MODEL}) fails ({why[:160]}), so speech is read by the"
               " small local model (faster-whisper base.en) instead: the word check before posting, the source labels and the"
               " US-fit read of finished Reels (first seen on: " + (purpose or "a read") + "). Captions are not affected (they use"
               " the local model today). Each fallback is logged in state/asr_hosted_log.jsonl (fallback: true) and marked on the"
               " Reel's label row (asr_fallback). " + fix)
    kw = dict(title=title, owner="ceo", kind="spend" if kind == "credit" else "blocker" if kind == "no_key" else "other",
              severity="high" if kind in ("credit", "no_key") else "normal", raised_by="Speech reader (core/asr_hosted)",
              actor="core/asr_hosted outage", details=details, key=f"asr-outage-{kind}-{since[:19]}", merge="exact")
    if CARD_HOOK:
        return CARD_HOOK(**kw)
    if not _real_state():          # a temp state folder (tests): never the real card store
        return None
    import problems as PB
    return PB.log(**kw)


def _solve(pid, note: str) -> None:
    if not pid:
        return
    if SOLVE_HOOK:
        SOLVE_HOOK(pid, note)
        return
    if not _real_state():
        return
    import problems as PB
    PB.update(pid, action="solve", by="server", note=note)


def _outage(fell_back: bool, why: str = "", purpose: str = "", at: str = "") -> None:
    """One episode per run of fallbacks of one kind: the first raises the card, the rest are counted; a hosted read that works
    ends it (its card solved). Never raises: speech reading never stops on this."""
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(OUTAGE_LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                d = json.loads(OUTAGE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                d = {}
            d = d if isinstance(d, dict) else {}
            cur = d.get("open")
            todo = None
            if not fell_back:
                if not cur:
                    return
                d["open"] = None
                d["history"] = (d.get("history") or [])[-19:] + [{**cur, "ended_at": at}]
                todo = ("solve", cur)
            else:   # an outage = fallbacks in a row until a hosted read works; a second kind inside it is counted, no new card
                kind = _kind(why)
                if cur:
                    kinds = cur.setdefault("kinds", {})
                    kinds[kind] = int(kinds.get(kind) or 0) + 1
                    cur.update(count=int(cur.get("count") or 0) + 1, last_at=at, last_why=why[:200])
                else:
                    cur = d["open"] = {"kind": kind, "since": at, "count": 1, "kinds": {kind: 1}, "last_at": at,
                                       "last_why": why[:200], "first_purpose": purpose}
                if not cur.get("card_id"):   # the outage's one card (same key: the card store merges a second try into it)
                    try:
                        c = _card(cur["kind"], cur["since"], cur.get("last_why") or why, cur.get("first_purpose") or purpose)
                        c = c or {}
                        cur["card_id"] = (c.get("problem") or c).get("id")   # core/problems.log answers {"problem": {...}, ...}
                        cur.pop("card_error", None)
                    except Exception as exc:  # noqa: BLE001
                        cur["card_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
            tmp = OUTAGE.with_name(OUTAGE.name + ".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(OUTAGE)
        if todo:
            old = todo[1]
            _solve(old.get("card_id"), f"the hosted speech reader works again ({at} UTC); {old.get('count')} reads fell back"
                                       f" to the local model during this outage")
    except Exception:  # noqa: BLE001
        pass


def mark(path) -> dict:
    """For the caller's record: {"asr_fallback": why} when a hosted read of this file fell back in this process, else {}."""
    why = FALLBACKS.get(str(Path(path)))
    return {"asr_fallback": why} if why else {}


def transcribe(path, language: str | None = None, purpose: str = "", force_local: bool = False) -> dict:
    """Hosted Whisper Large v3, else the local engine with the reason. Never raises for a hosted failure.
    force_local: the caller needs the local engine (a pair of clips must be read by ONE engine)."""
    path = Path(path)
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "file": path.name, "purpose": purpose}
    try:
        if force_local:
            raise RuntimeError("local asked by the caller")
        h = _hosted(path, language)
        out = {"text": h["text"], "engine": f"{MODEL} (OpenRouter)", "hosted": True, "seconds": h["seconds"],
               "cost_usd": h["cost_usd"], "why_local": None, "fallback": False}
    except Exception as exc:  # noqa: BLE001  the hosted path must never stop speech reading
        why = f"{type(exc).__name__}: {str(exc)[:160]}"
        out = {"text": _local(path), "engine": "faster-whisper base.en (local fallback)", "hosted": False, "seconds": None,
               "cost_usd": 0.0, "why_local": why, "fallback": not force_local}
    if out["fallback"]:   # preflight1203: loud (the Reel's record + one card per outage)
        if len(FALLBACKS) > 500:
            FALLBACKS.clear()
        FALLBACKS[str(path)] = out["why_local"]
        _outage(True, out["why_local"], purpose, row["at"])
    elif out["hosted"] and float(out.get("seconds") or 0) >= MIN_SECONDS:   # a real hosted call worked (a silent clip sends nothing)
        _outage(False, at=row["at"])
    _log({**row, "engine": out["engine"], "hosted": out["hosted"], "seconds": out["seconds"], "cost_usd": out["cost_usd"],
          "why_local": out["why_local"], "fallback": out["fallback"], "words": len(out["text"].split())})
    return out


def text(path, language: str | None = None, purpose: str = "") -> str:
    return transcribe(path, language, purpose)["text"]
