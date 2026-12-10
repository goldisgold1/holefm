"""A4 1128 (flow fixes, Wave A): code runs the US-fit read of a finished Reel as one direct model call. usfit-first-1201 (Vincent
Dec 1 2026, "ok fix that"; R-POST-GATE): this read is THE pre-publish US-fit read of its Reel file: reel_post.us_fit_read takes the
code read of that exact file (code_read) over any Analyst read; the Analyst's read counts, and the Analyst is asked
(autopost.analyst_wakes), only when this reader cannot read the file (state_of: off, failed, full). A file that failed once is not
read (or paid for) again (log "failed", by its output link): it goes to the Analyst.

Reused, nothing new: the cheap per-Reel reader core/reel_labels (ffmpeg 6 frames, local faster-whisper under the reels worker's ASR
lock, ONE Gemini text+image call through clients/gemini_client: key + endpoint from the server's own config, never printed, never a
video upload), its model and prices (state/trend_settings.json label_model / label_price_*), and the Analyst's own rubric
(prompts/us-culture-rubric.md, the finished-Reel score = source_video_fit.us_score: (language + cultural_specificity +
non_primitive_hook) / 75 x 100, the same formula reel_observation.save_analysis applies to the Analyst's us_rubric).

Model note (MEASURED Nov 28): the Analyst is the Grok bot; the repo has no direct Grok call (no key, no client). So the code read is
Gemini on frames + transcript, not the Analyst's model. That is why this ships OFF and with a dry comparison first.

Cap: the existing daily label cap (label_spend_cap_usd_day, $1/day): a read runs only while today's label spend (state/reel_labels.json,
read only) plus this module's own spend today is under it, and at most max_per_day reads a day (switch file, TARGET 20).
Gap (needs core/reel_labels, not this builder's file): reel_labels does not count this module's spend, so on a day both run the total
can pass the cap by this module's spend (at most max_per_day x ~$0.009).

Save: through reel_observation.save_analysis (the store and shape the Analyst's read uses), kind observation, content_id
prepubcode_<RV> (its own record, never over the Analyst's GRA-prepub_<RV>), then the record is tagged by: code (prepub_us_fit.by,
model, cost) under the store's own lock. Code never claims "transcript-ok": transcript holds stay the Analyst's.
Idempotent per Reel file (sha256 of the file): a file read once is never read (or paid for) again. Timeout 120 s per call, one retry.

Switch: state/usfit_read.json {"on": false, "max_per_day": 20}; missing or unreadable = OFF.
Log: state/usfit_read_log.json {"reads": {sha: {...}}, "spend": {day: usd}, "count": {day: n}}.
CLI: python core/usfit_read.py read EC RV [--dry]   |   compare [--n 5]   (compare never saves; it spends inside the cap)
     python core/usfit_read.py backfill [--n N] [--dry]   (review2-1202, D08: older finished Reels with no code read, inside the cap)

review2-1202 (D08): every finished, unposted Reel gets its code read, not only the ones autopost holds: core/machine_review.run
gives backfill() USFIT_PER_RUN Reels each run (every 15 min); max_per_day (20) and the label cap are the brake. A read is saved
under the Reel's full id (_content_id), never the shared "RV1".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
SWITCH = STATE / "usfit_read.json"
LOG = STATE / "usfit_read_log.json"
RUBRIC = ROOT / "prompts" / "us-culture-rubric.md"
MAX_PER_DAY = 20          # TARGET: code reads a day (Reels finished a day are ~4-12)
TIMEOUT_S = 120           # reel_labels.gemini's own request timeout
TRIES = 2                 # one call + one retry
PROMPT_VERSION = "usfit-code.v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, d: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def switch() -> dict:
    s = _load(SWITCH, None)
    return s if isinstance(s, dict) else {"on": False}


def is_on() -> bool:
    return switch().get("on") is True


def _log() -> dict:
    d = _load(LOG, None)
    d = d if isinstance(d, dict) else {}
    for k in ("reads", "spend", "count", "failed"):
        d.setdefault(k, {})
    return d


_LOGC: dict = {}


def _log_cached() -> dict:
    """usfit-first-1201: the log for read-only lookups, parsed again only when the file changed (the post gate asks per Reel, per run)."""
    try:
        st = LOG.stat()
        m = (str(LOG), st.st_mtime_ns, st.st_size)
    except OSError:
        return {"reads": {}, "spend": {}, "count": {}, "failed": {}}
    if _LOGC.get("m") != m:
        _LOGC.clear()
        _LOGC.update(m=m, d=_log())
    return _LOGC["d"]


GENERIC_RV = re.compile(r"(?:NEW-)?RV\d+")   # template Reel ids many cards share (autopost.GENERIC_RV): these need the same card


def code_read(ec_id: str, rv_id: str, output: str) -> dict | None:
    """usfit-first-1201: the saved code read of this exact Reel file (its output link, same Reel; a generic id like RV1 also the
    same card), shaped like reel_post.analyst_us_fit's rows with by "code"; None = no code read of this file. Read only."""
    o, rv = str(output or ""), str(rv_id or "")
    if not o:
        return None
    best = None
    for row in (_log_cached().get("reads") or {}).values():
        if (isinstance(row, dict) and row.get("status") == "done" and row.get("saved") and row.get("output") == o
                and isinstance(row.get("score"), (int, float)) and str(row.get("rv_id") or "") == rv
                and (str(row.get("ec_id") or "") == str(ec_id or "") or not GENERIC_RV.fullmatch(rv))
                and (best is None or str(row.get("at") or "") > str(best.get("at") or ""))):
            best = row
    if best is None:
        return None
    return {"score": int(best["score"]), "request_id": best.get("record_id") or "usfit-code", "at": str(best.get("at") or ""),
            "record_id": best.get("record_id"), "basis": "code read (frames + transcript)", "note": str(best.get("note") or "")[:400],
            "tx_ok": False, "tx_ok_at": None, "by": "code"}


def state_of(output: str) -> str:
    """usfit-first-1201 (read only): what this reader can do for a Reel file now. "off" = switch off; "done" = read; "failed" = it
    could not read this file; "full" = today's cap is spent; "due" = it reads it next. Only "due" keeps the Analyst from being asked."""
    if not is_on():
        return "off"
    o = str(output or "")
    log = _log_cached()
    if o in (log.get("failed") or {}):
        return "failed"
    if any(isinstance(r, dict) and r.get("status") == "done" and r.get("saved") and r.get("output") == o
           for r in (log.get("reads") or {}).values()):
        return "done"
    try:
        ok, _why = room(log)
    except Exception:  # noqa: BLE001  the cap cannot be read: the Analyst reads it
        return "full"
    return "due" if ok else "full"


def _failed(ec_id: str, rv_id: str, output: str, why: str, keep: bool) -> dict:
    """usfit-first-1201: this reader could not read the file. keep = recorded by its output link, so the Analyst reads it
    (state_of -> "failed") and no second call is made or paid for."""
    row = {"status": "failed", "why": str(why)[:200], "ec_id": ec_id, "rv_id": rv_id, "output": output, "at": _now()}
    if keep:
        log = _log()
        log["failed"][str(output)] = {k: v for k, v in row.items() if k != "status"}
        _save(LOG, log)
    return row


def _labels():
    import reel_labels as RL
    return RL


def _settings() -> dict:
    import market_trends as MT
    return MT.settings()


def room(log: dict | None = None, now: datetime | None = None) -> tuple[bool, str]:
    """(may read now, why not). Inside the existing label cap, together with today's label spend."""
    RL, s = _labels(), _settings()
    day = RL._day(now or datetime.now(timezone.utc))
    log = log if log is not None else _log()
    lab = float((RL.load().get("spend") or {}).get(day) or 0.0)
    mine = float(log["spend"].get(day) or 0.0)
    cap = float(s.get("label_spend_cap_usd_day") or 0)
    if lab + mine >= cap:
        return False, f"daily label cap reached (labels ${lab:.4f} + code reads ${mine:.4f} of ${cap:.2f})"
    n, mx = int(log["count"].get(day) or 0), int(switch().get("max_per_day") or MAX_PER_DAY)
    if n >= mx:
        return False, f"{n} code reads today (max {mx})"
    return True, ""


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def prompt(transcript: str) -> str:
    rub = RUBRIC.read_text(encoding="utf-8")
    return (rub + "\n\n---\nYou are scoring OUR finished Reel before it posts (the Analyst's pre-publish read). The images are frames "
            "of the Reel (frame 1 = the first frame); the text below is its spoken transcript (local speech-to-text, may be imperfect). "
            "Score ONLY axes 1-3 exactly as for a source Reel: language (0-30), cultural_specificity (0-25), non_primitive_hook (0-20); "
            "no look, persona or penalties. Name every US cue you see or hear with its frame number. Answer ONLY with JSON.\n"
            f"Transcript: {json.dumps((transcript or '')[:2000])}")


SCHEMA = {"type": "object", "properties": {
    "language": {"type": "integer"}, "cultural_specificity": {"type": "integer"}, "non_primitive_hook": {"type": "integer"},
    "hook": {"type": "string"}, "us_cues": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}},
    "required": ["language", "cultural_specificity", "non_primitive_hook", "hook", "note"]}


def _call(text: str, images: list[bytes]) -> tuple[dict, dict]:
    RL, s = _labels(), _settings()
    err = None
    for _ in range(TRIES):
        try:
            raw, usage = RL.gemini(text, images, str(s.get("label_model")), SCHEMA)
            return json.loads(raw), usage or {}
        except Exception as exc:  # noqa: BLE001  one retry, then the Reel waits for the Analyst
            err = exc
            if RL.outage(exc):
                break
    raise RuntimeError(f"model call failed: {str(err)[:200]}")


def score(ans: dict) -> tuple[int | None, dict]:
    import source_video_fit as SVF
    bd = {k: int(ans.get(k) or 0) for k in ("language", "cultural_specificity", "non_primitive_hook")}
    sc, _parts = SVF.us_score(bd)
    return sc, bd


def read(ec_id: str, rv_id: str, output: str, *, dry: bool = False, force_switch: bool = False, save: bool = True) -> dict:
    """One code US-fit read of this Reel file. dry = say what would run, spend nothing. save=False = read but store nothing
    (the comparison). Returns {status: done | cached | skipped | failed | dry, ...}."""
    if not (force_switch or is_on()):
        return {"status": "skipped", "why": "switch off (state/usfit_read.json)"}
    if save and not dry:   # usfit-first-1201: a file this reader could not read goes to the Analyst; never re-read or paid again
        f = (_log().get("failed") or {}).get(str(output))
        if isinstance(f, dict):
            return {**f, "status": "failed", "cached": True}
    import reel_post as RP
    try:
        path, tmp = RP._local_file(str(output))
    except Exception as exc:  # noqa: BLE001
        return _failed(ec_id, rv_id, output, f"file not readable: {str(exc)[:160]}", save and not dry)
    try:
        if not path or not Path(path).is_file():
            return _failed(ec_id, rv_id, output, "file not on this server", save and not dry)
        sha = _sha(Path(path))
        log = _log()
        done = log["reads"].get(sha)
        if done and done.get("status") == "done" and (save is False or done.get("saved")):
            if save and not dry and (done.get("output"), done.get("ec_id"), done.get("rv_id")) != (output, ec_id, rv_id):
                # usfit-first-1201: the same file under another link or Reel: its read counts there too (code_read finds it)
                log["reads"][f"{sha}|{ec_id}|{rv_id}|{output}"] = {**done, "ec_id": ec_id, "rv_id": rv_id, "output": output,
                                                                   "same_file_as": sha}
                _save(LOG, log)
            return {**done, "status": "cached"}
        ok, why = room(log)
        if not ok:
            return {"status": "skipped", "why": why}
        if dry:
            return {"status": "dry", "would": f"read {rv_id} ({sha[:12]}): 6 frames + transcript, one model call"}
        RL = _labels()
        try:
            tr = RL.transcribe_locked(Path(path))
        except RL.AsrBusy:
            return {"status": "skipped", "why": "ASR busy (a worker job is transcribing): next run"}
        shots = RL.frames(Path(path), 6)
        if not shots:
            return _failed(ec_id, rv_id, output, "no frames", save and not dry)
        t0 = time.time()
        try:
            ans, usage = _call(prompt(tr), shots)
        except Exception as exc:  # noqa: BLE001
            return _failed(ec_id, rv_id, output, str(exc)[:200], save and not dry)
        usd = RL.cost(usage, _settings())
        sc, bd = score(ans)
        day = RL._day(datetime.now(timezone.utc))
        row = {"status": "done", "ec_id": ec_id, "rv_id": rv_id, "output": output, "score": sc, "breakdown": bd,
               "us_cues": (ans.get("us_cues") or [])[:10], "note": str(ans.get("note") or "")[:300], "cost_usd": usd,
               "seconds": round(time.time() - t0, 1), "at": _now(), "saved": False}
        log = _log()   # fresh: another run may have written meanwhile
        log["spend"][day] = round(float(log["spend"].get(day) or 0) + usd, 6)
        log["count"][day] = int(log["count"].get(day) or 0) + 1
        if save and sc is not None:
            row["record_id"] = _store(ec_id, rv_id, ans, sc, bd, usd, usage)
            row["saved"] = True
        log["reads"][sha] = row
        _save(LOG, log)
        return row
    finally:
        if tmp:
            Path(path).unlink(missing_ok=True)


def _content_id(ec_id: str, rv_id: str) -> str:
    """review2-1202 (D08): the record is saved under the Reel's FULL id. A generic Reel id (RV1, NEW-RV1) is shared by many cards,
    so it is joined to its card id (MEASURED Dec 1: GRA-prepubcode_RV1 held two Reels, one read overwritten)."""
    rv = str(rv_id or "")
    full = f"{ec_id}-{rv}" if GENERIC_RV.fullmatch(rv) else rv
    c = f"prepubcode_{full}"
    return c if len(c) <= 40 else "prepubcode_" + hashlib.sha1(full.encode()).hexdigest()[:20]


def _store(ec_id: str, rv_id: str, ans: dict, sc: int, bd: dict, usd: float, usage: dict) -> str:
    """The Analyst's store and shape (reel_observation.save_analysis), then tagged by: code under the store's lock."""
    import reel_observation as RO
    rid = f"usfit-code-{rv_id}-{int(time.time())}"
    hook = "code read: " + str(ans.get("hook") or "")[:280]   # never starts with "transcript-ok": words stay the Analyst's
    rec = RO.save_analysis({"kind": "observation", "content_id": _content_id(ec_id, rv_id), "ec_id": ec_id, "rv_id": rv_id,
                            "hook_structure": {"hook": {"value": hook, "status": "shown", "evidence": ["frame 1"]}},
                            "us_rubric": {"breakdown": bd, "score": sc, "note": str(ans.get("note") or "")[:380]},
                            "uncertainties": ["code read (frames + local transcript), not the Analyst"]},
                           by="code:usfit_read", request_id=rid)
    with RO._locked():
        data = RO._read()
        r = data["records"].get(rec["id"])
        if r and isinstance(r.get("prepub_us_fit"), dict):
            r["prepub_us_fit"]["by"] = "code"
            r.update(model=f"code:{_settings().get('label_model')} (frames+transcript)", prompt_version=PROMPT_VERSION,
                     cost_usd=usd, usage=usage or None)
            r["analyzed_by"] = {"bot": "code", "request_id": rid, "by": "code:usfit_read"}
            RO._write(data)
    return rec["id"]


BACKFILL_STOP = re.compile(r"cap reached|code reads today|ASR busy", re.I)   # the day's room is spent, or the speech reader is busy
BACKFILL_LOCK = STATE / ".usfit_backfill.lock"   # one backfill at a time (the reviewer timer vs a hand run): no Reel read twice


def backfill(items: list, n: int | None = None, dry: bool = False, keep=None) -> list:
    """review2-1202 (D08): see _backfill; this holds the one-at-a-time lock."""
    if not is_on():
        return []
    import fcntl
    try:
        fh = open(BACKFILL_LOCK, "a")
    except OSError as exc:
        return [{"status": "skipped", "why": f"lock not writable: {exc}"}]
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return [{"status": "skipped", "why": "another backfill is running"}]
        return _backfill(items, n, dry, keep)
    finally:
        fh.close()


def _backfill(items: list, n: int | None = None, dry: bool = False, keep=None) -> list:
    """review2-1202 (D08; Vincent Dec 1 2026 "Yes, switch on"): finished, unposted Reels whose file has no code read yet get one,
    inside the day's room (max_per_day + the label cap: room()), at most n this call. Order: Reels with no US read at all first
    (they cannot post), then the ones only the Analyst read; newest first inside each. Left alone: a file already read, a file this
    reader could not read before (state_of "failed"), a file not on this server, and any Reel keep(item) says no to (asked only
    right before its read). items: [{id, ec_id, file_ref, path, done_at}] (core/machine_review.pending_reels). dry = spend nothing.
    One backfill at a time (BACKFILL_LOCK); a second one returns at once with "another backfill is running"."""
    import reel_post as RP

    def analyst_read(it) -> bool:
        try:
            return bool(RP.analyst_us_fit(str(it["id"]), str(it["ec_id"]), bot_only=True))
        except Exception:  # noqa: BLE001  unknown: after the Reels that surely have no read
            return True
    cand = [it for it in items or [] if it.get("id") and it.get("ec_id") and it.get("file_ref") and it.get("path")
            and state_of(str(it["file_ref"])) == "due"]
    cand.sort(key=lambda it: str(it.get("done_at") or ""), reverse=True)
    cand.sort(key=analyst_read)   # stable: no read first, newest first inside each group
    out = []
    for it in cand:
        if n is not None and len(out) >= n:
            break
        if keep is not None and not keep(it):
            continue
        r = read(str(it["ec_id"]), str(it["id"]), str(it["file_ref"]), dry=dry)
        out.append({"rv_id": it["id"], "ec_id": it["ec_id"], **{k: r.get(k) for k in ("status", "score", "why", "cost_usd", "record_id")}})
        if r.get("status") == "skipped" and BACKFILL_STOP.search(str(r.get("why") or "")):
            break
    return out


def compare(n: int = 5) -> dict:
    """Dry comparison: up to n finished Reels that already have an Analyst read; code score vs bot score. Saves no read."""
    import reel_post as RP
    import reel_workspace as RW
    out = {"at": _now(), "rows": [], "cost_usd": 0.0}
    for card in RW._read()["cards"]:
        for v in card.get("variants") or []:
            if len(out["rows"]) >= n:
                return out
            a = RP.analyst_us_fit(str(v.get("id") or ""), str(card.get("id") or "")) if v.get("output") else None
            if not a or a.get("by") == "code":
                continue
            r = read(card["id"], v["id"], v["output"], force_switch=True, save=False)
            out["rows"].append({"rv_id": v["id"], "bot": a.get("score"), "code": r.get("score"), "status": r["status"],
                                "why": r.get("why"), "diff": (r["score"] - a["score"]) if isinstance(r.get("score"), int) else None,
                                "cost_usd": r.get("cost_usd")})
            out["cost_usd"] = round(out["cost_usd"] + float(r.get("cost_usd") or 0), 6)
            if r["status"] == "skipped" and "cap" in str(r.get("why")):
                out["stopped"] = r["why"]
                return out
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["compare"]:
        n = int(a[a.index("--n") + 1]) if "--n" in a else 5
        print(json.dumps(compare(n), indent=1))
    elif a[:1] == ["backfill"]:   # review2-1202 (D08): by hand, the same path the reviewer's run takes
        import machine_review as MR
        n = int(a[a.index("--n") + 1]) if "--n" in a else MR.USFIT_PER_RUN
        print(json.dumps(MR.usfit_backfill(n=n, dry="--dry" in a), indent=1))
    elif a[:1] == ["read"] and len(a) >= 3:
        import reel_workspace as RW
        c = RW.get_card(a[1]) or {}
        v = next((x for x in c.get("variants") or [] if x.get("id") == a[2]), {})
        print(json.dumps(read(a[1], a[2], str(v.get("output") or ""), dry="--dry" in a), indent=1))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
