"""Pre-publish transcript check (task_v246 item 6, COS 22:48 ICT Oct 29): "Producer audio drift: the wan render changed the spoken
lines from the source (EC03). Add a transcript-vs-source check to the pre-publish audit (flag, do not silently pass)."

- Root timer (reels-prepub-transcript.timer, every 10 min): for every finished, unpublished RV (reel_workspace cards, output
  attached in the last RECENT_DAYS days) the RV video AND its primary source Reel are transcribed by the SAME local engine
  (core/finish._whisper_chunks: faster-whisper base.en on this host, no paid call), so ASR noise does not look like drift. The
  source file comes from the source fetch manifest (/var/lib/reel-sources/manifest.json, keyed by source_reel_id); without a
  local source file the Analyst's stored source transcript is used (basis says so).
- Whisper runs under the reels worker's ASR lock (/home/reels/.dot-bridge/asr.lock, non-blocking: busy = next run), at most
  MAX_PER_RUN RVs a run. One result per RV output (a new output = a new check).
- Verdicts: match (word similarity >= MATCH_MIN), drift (lower: the changed words are listed), speech_missing (the source speaks,
  the RV does not), no_source_speech (nothing to compare: music / silent source), not_checked (no file / no source / error; the
  reason is kept). Everything but match / no_source_speech is a FLAG in core/reel_post (post check warning, or a blocker when the
  post gate is in block mode) and in the Publisher's post_ready note. Nothing here posts, re-renders or changes an RV.
- Store: state/prepub_transcript.json (0644, read by hole-mcp through reel_post.transcript_check).

    python -m core.prepub_transcript run [--rv RV_ID]
    python -m core.prepub_transcript show [RV_ID]
"""
from __future__ import annotations

import argparse
import difflib
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("PT_STATE_DIR") or ROOT / "state")
STORE = STATE / "prepub_transcript.json"
LOCK = STATE / ".prepub_transcript.lock"
MANIFEST = Path(os.environ.get("PT_MANIFEST") or "/var/lib/reel-sources/manifest.json")
ASR_LOCK = Path(os.environ.get("PT_ASR_LOCK") or "/home/reels/.dot-bridge/asr.lock")
SCHEMA = "prepub-transcript.v246"
MATCH_MIN = 0.90          # word-sequence similarity (difflib) at or above = the spoken lines match the source
MIN_WORDS = 3             # fewer source words = no source speech to compare
RECENT_DAYS = 7
MAX_PER_RUN = 4
FLAG_VERDICTS = ("drift", "speech_missing", "not_checked")
OWNER_WORDS = ('COS task_v246 22:48 ICT Oct 29 item 6: "Producer audio drift: the wan render changed the spoken lines from the source '
               '(EC03). Add a transcript-vs-source check to the pre-publish audit (flag, do not silently pass)."')
TRANSCRIBE_HOOK = None    # tests: fn(path) -> text


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).isoformat(timespec="seconds")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("schema", SCHEMA)
    d.setdefault("rvs", {})
    d.setdefault("sources", {})
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".prepub_transcript-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


# ------------------------------------------------------------------ comparison (pure)
def words(text: str) -> list[str]:
    t = str(text or "").lower().replace("’", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    return [w.strip("'") for w in t.split() if w.strip("'")]


def compare(src_text: str, rv_text: str) -> dict:
    s, r = words(src_text), words(rv_text)
    if len(s) < MIN_WORDS:
        return {"verdict": "no_source_speech", "similarity": None, "src_words": len(s), "rv_words": len(r), "changes": []}
    if len(r) < MIN_WORDS:
        return {"verdict": "speech_missing", "similarity": 0.0, "src_words": len(s), "rv_words": len(r),
                "changes": [{"op": "delete", "src": " ".join(s)[:200], "rv": ""}]}
    sm = difflib.SequenceMatcher(None, s, r, autojunk=False)
    sim = round(sm.ratio(), 3)
    ch = [{"op": op, "src": " ".join(s[a:b])[:120], "rv": " ".join(r[c:e])[:120]}
          for op, a, b, c, e in sm.get_opcodes() if op != "equal"][:10]
    return {"verdict": "match" if sim >= MATCH_MIN else "drift", "similarity": sim, "src_words": len(s), "rv_words": len(r), "changes": ch}


def summary_line(res: dict) -> str:
    v = res.get("verdict")
    if v == "drift":
        bits = []
        for c in res.get("changes") or []:
            bits.append({"replace": f"'{c['src']}' -> '{c['rv']}'", "delete": f"'{c['src']}' dropped",
                         "insert": f"'{c['rv']}' added"}.get(c["op"], ""))
        return f"spoken lines differ from the source (similarity {res.get('similarity')}): " + "; ".join(b for b in bits if b)[:220]
    if v == "speech_missing":
        return "the source speaks but this Reel has no speech"
    if v == "not_checked":
        return "transcript vs source not checked yet: " + str(res.get("reason") or "")[:120]
    if v == "match":
        return f"spoken lines match the source (similarity {res.get('similarity')})"
    return "the source has no speech to compare"


# ------------------------------------------------------------------ inputs (root)
def _rw():
    import reel_workspace as RW
    return RW


def candidates(now: datetime | None = None) -> list[dict]:
    """Finished, unpublished RVs attached in the last RECENT_DAYS days: {ec_id, rv_id, output, source_id}."""
    now = now or _now()
    RW = _rw()
    pub = RW._publication_index()
    out = []
    for c in RW._read().get("cards") or []:
        src = next((r.get("source_reel_id") for r in c.get("source_references") or [] if isinstance(r, dict)
                    and r.get("role") == "primary"), None) or next(
            (r.get("source_reel_id") for r in c.get("source_references") or [] if isinstance(r, dict) and r.get("source_reel_id")), None)
        for v in c.get("variants") or []:
            o = str(v.get("output") or "")
            if not o or v.get("published_url") or any(p.get("rv_id") == v.get("id") for p in pub.get(c.get("id"), [])):
                continue
            try:
                at = datetime.fromisoformat(str(v.get("completed_at") or "").replace("Z", "+00:00"))
                if at.tzinfo is None:
                    at = at.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if now - at > timedelta(days=RECENT_DAYS):
                continue
            out.append({"ec_id": c.get("id"), "rv_id": v.get("id"), "output": o, "source_id": src, "completed_at": _iso(at)})
    return out


def source_file(source_id: str | None) -> Path | None:
    if not source_id:
        return None
    row = ((_read(MANIFEST, {}) or {}).get("items") or {}).get(source_id) or {}
    p = Path(row["path"]) if row.get("path") else None
    return p if p and p.is_file() else None


def stored_source_text(source_id: str | None) -> str | None:
    """The Analyst's stored source transcript (source_video_fit / GRA- record) when no local source file exists."""
    if not source_id:
        return None
    code = source_id.split(":", 1)[-1]
    recs = (_read(STATE / "source_video_fit.json", {}) or {}).get("records") or {}
    r = recs.get(code) if isinstance(recs, dict) else None
    for x in ((r or {}).get("transcript") or []), ((((_read(STATE / "reel_observations.json", {}) or {}).get("records") or {}).get("GRA-" + code)
                                                     or {}).get("transcript") or []):
        if x:
            return " ".join(str(s.get("text") if isinstance(s, dict) else s) for s in x)
    return None


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def transcribe(path: Path) -> str:
    if TRANSCRIBE_HOOK:
        return TRANSCRIBE_HOOK(path)
    import finish as F                      # pinned module: called, never edited
    return " ".join(c["text"] for c in F._whisper_chunks(str(path), words_per_chunk=12))


class _AsrBusy(Exception):
    pass


def _asr_lock():
    """The reels worker's Whisper lock (memory: one Whisper at a time on this host). Non-blocking: busy = try next run."""
    if TRANSCRIBE_HOOK or not ASR_LOCK.parent.exists():
        return None
    fh = open(ASR_LOCK, "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise _AsrBusy("ASR busy (a worker job is transcribing)")
    return fh


def check_one(c: dict, d: dict, log=print) -> dict:
    import reel_post as RP
    res = {"ec_id": c["ec_id"], "output": c["output"], "source_id": c.get("source_id"), "at": _iso()}
    tmp = False
    try:
        path, tmp = RP._local_file(c["output"])
    except Exception as exc:  # noqa: BLE001  expired link / no file: a flag, not a pass
        return {**res, "verdict": "not_checked", "reason": f"RV video not readable here: {str(exc)[:160]}"}
    try:
        res["rv_sha"] = _sha(path)
        sp = source_file(c.get("source_id"))
        if sp:
            key = f"{c['source_id']}|{_sha(sp)}"
            if key not in d["sources"]:
                d["sources"][key] = {"text": transcribe(sp), "path": str(sp), "at": _iso()}
            src_text, basis = d["sources"][key]["text"], "same engine on the source file"
        else:
            src_text, basis = stored_source_text(c.get("source_id")), "stored Analyst source transcript (no local source file)"
        if src_text is None:
            return {**res, "verdict": "not_checked", "reason": f"no source transcript for {c.get('source_id') or 'this EC'}"}
        rv_text = transcribe(path)
        return {**res, **compare(src_text, rv_text), "basis": basis, "engine": "faster-whisper base.en (core/finish)",
                "src_text": src_text[:1200], "rv_text": rv_text[:1200]}
    finally:
        if tmp:
            Path(path).unlink(missing_ok=True)


def run(only_rv: str | None = None, log=print, now: datetime | None = None) -> dict:
    out = {"checked": [], "skipped": 0}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another run"}
        d = load()
        def due(c):
            prev = d["rvs"].get(c["rv_id"]) or {}
            if only_rv:
                return c["rv_id"] == only_rv              # a person asked: always re-check
            if prev.get("output") != c["output"]:
                return True                               # new RV or a new output (e.g. the 1080p re-attach)
            return prev.get("verdict") == "not_checked" and (_now() - datetime.fromisoformat(prev["at"])).total_seconds() > 3600
        todo = [c for c in candidates(now) if due(c)]
        out["skipped"] = max(0, len(todo) - MAX_PER_RUN)
        if not todo:
            return out
        try:
            asr = _asr_lock()
        except _AsrBusy as exc:
            return {**out, "busy": str(exc)}
        try:
            for c in todo[:MAX_PER_RUN]:
                try:
                    r = check_one(c, d, log)
                except Exception as exc:  # noqa: BLE001
                    r = {"ec_id": c["ec_id"], "output": c["output"], "source_id": c.get("source_id"), "at": _iso(),
                         "verdict": "not_checked", "reason": f"{type(exc).__name__}: {str(exc)[:160]}"}
                r["summary"] = summary_line(r)
                d["rvs"][c["rv_id"]] = r
                out["checked"].append({"rv_id": c["rv_id"], "verdict": r["verdict"], "similarity": r.get("similarity")})
                log(f"{c['rv_id']}: {r['summary']}")
                _write(d)
        finally:
            if asr:
                asr.close()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--rv")
    s = sub.add_parser("show")
    s.add_argument("rv", nargs="?")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(a.rv), indent=1, default=str))
    else:
        d = load()
        print(json.dumps(d["rvs"].get(a.rv) if a.rv else {k: v.get("summary") for k, v in d["rvs"].items()}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
