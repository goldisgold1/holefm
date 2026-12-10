"""blind-reread-1202 (C-SL18; decision A27, Dec 2: "Weekly blind re-read of 10 Reels with a published agreement rate"): how often
the label reader gives the same answer when it reads the same Reel again.

Why: the label reader (core/reel_labels, Gemini, the video read) is the one automatic writer of a Reel's format and vertical
(R-RELABEL, one reader per question, Vincent Dec 1 "ok fix that"). It read each Reel once; its repeatability was never measured.
A reader that answers differently on a second read cannot be trusted to sort Reels into verticals.

What it does, once a week (switch on), or by hand:
  1. picks 10 Reels the LIVE reader labelled in the last 7 days (same reader version: lv, video read, same model; 14 days when
     fewer than 10), whose video can be fetched for free (on this server, or a live preview link: never an Instagram link fetch),
     in a fixed order for the week (sha1 of week + code);
  2. reads each again with the same reader and settings, BLIND: the old answer is not passed in (no old desire), and nothing is
     written: not the label store, not the facts files, not the proof or map frames (switched off in this process for the read);
  3. compares field by field with the stored label; the agreement rate = Reels whose format AND vertical came out the same
     (what other steps decide from), with the count beside it; every field's own rate too;
  4. saves the run in state/blind_reread_log.json (newest 26 runs) and prints one line. Bar (engineer rule): 90% target, 80% floor.
Spend: one label read each (MEASURED Dec 1: ~$0.0018 on Flash-Lite), through the Gemini route (its $5 day cap; a hand test run
under GEMINI_TEST_RUN uses its own capped pass). A provider outage or three failed reads in a row stop the run.
Switch: state/blind_reread.json {"on": false, "n": 10}; missing or unreadable = OFF. tick() runs at most once per ISO week, only
while the 1-minute server load is under LOAD_MAX. Called from the reviewer's timer (core/machine_review.timer_run).
CLI (repo root): .venv/bin/python core/blind_reread.py run [--n 10] [--dry] | tick | summary
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sys
import tempfile
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
STATE = Path(os.environ.get("BLIND_REREAD_STATE") or ROOT / "state")
SWITCH = STATE / "blind_reread.json"
LOG = STATE / "blind_reread_log.json"
N = 10                    # A27
DAYS, MAX_DAYS = 7, 14
FIELDS = ("format_closed", "cluster_guess", "desire", "place", "with_man", "hook", "sound_type")
DECIDES = ("format_closed", "cluster_guess")   # format + vertical: what the vertical sort and Stage A read
BAR = {"target": 0.9, "floor": 0.8}
LOAD_MAX = 20.0           # coordinator Dec 1 23:43 CET: heavy runs only under load 20
KEEP_RUNS = 26
FAILS_STOP = 3
ASR_WAIT_S, ASR_WAITS = 20, 15   # the shared speech-reader lock: wait 20 s and try the same Reel again, at most 15 times a run (TARGET)
SLEEP_HOOK = None         # tests: fn(seconds)
READ_HOOK = None          # tests: fn(code, reel, settings, vocab) -> label dict
LOAD_HOOK = None          # tests: fn() -> float


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _load(p: Path, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _save(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + p.name + ".", suffix=".tmp", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def switch() -> dict:
    return _load(SWITCH, {})


def is_on() -> bool:
    return switch().get("on") is True


def week_of(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def _load_now() -> float:
    if LOAD_HOOK:
        return float(LOAD_HOOK())
    try:
        return os.getloadavg()[0]
    except OSError:
        return 0.0


# ------------------------------------------------------------------------------------------------ the sample
def sample(labels: dict, reels: dict, now: datetime, n: int, model: str, lv: int, free) -> list:
    """Codes of up to n Reels the live reader labelled (same lv, video read, same model), newest window first (7 days, then 14),
    free to fetch, in a fixed order for this week."""
    week = week_of(now)
    out: list = []
    for days in (DAYS, MAX_DAYS):
        since = now - timedelta(days=days)
        cands = [c for c, l in labels.items() if isinstance(l, dict) and l.get("lv") == lv and l.get("read") == "video"
                 and l.get("model") == model and l.get("format_closed") and (_ts(l.get("at")) or since) > since and c in reels]
        cands.sort(key=lambda c: hashlib.sha1(f"{week}|{c}".encode()).hexdigest())
        out = []
        for c in cands:
            if len(out) >= n:
                break
            try:
                ok = free(c, reels[c])
            except Exception:  # noqa: BLE001
                ok = False
            if ok:
                out.append(c)
        if len(out) >= n:
            break
    return out


# ------------------------------------------------------------------------------------------------ the blind read
@contextlib.contextmanager
def _quiet(RL):
    """The label reader's side writes are switched off in THIS process for the blind read: no facts file, no proof frames, no map
    frames. Restored afterwards. The label store is never touched (label_one does not save; only its callers do)."""
    noop = types.SimpleNamespace(store=lambda *a, **k: None, refresh=lambda *a, **k: None)
    keep_ac = RL._analyst_codes
    mods = {m: sys.modules.get(m) for m in ("proof_frames", "video_frames")}
    RL._analyst_codes = lambda: set()
    for m in mods:
        sys.modules[m] = noop
    try:
        yield
    finally:
        RL._analyst_codes = keep_ac
        for m, mod in mods.items():
            if mod is None:
                sys.modules.pop(m, None)
            else:
                sys.modules[m] = mod


def read_blind(code: str, reel: dict, s: dict, v: dict) -> dict:
    """One read by the live reader, with no old answer passed in (no old_desire)."""
    if READ_HOOK:
        return READ_HOOK(code, reel, s, v)
    import reel_labels as RL
    with _quiet(RL):
        return RL.label_one(code, reel, s, v)


def compare(old: dict, new: dict) -> dict:
    """field -> [old, new] for every field; same = equal after trimming (an empty desire equals an empty desire)."""
    def norm(x):
        return x.strip().lower() if isinstance(x, str) else x
    return {f: [old.get(f), new.get(f), norm(old.get(f)) == norm(new.get(f))] for f in FIELDS}


# ------------------------------------------------------------------------------------------------ a run
def _inputs():
    import market_trends as MT
    import reel_labels as RL
    s = MT.settings()
    v = RL.vocab_v4() if RL.reader_v4() else RL.vocab()
    d = RL.load()
    src = RL._read(RL.STATE / "sourcing.json", {}) or {}
    now = _now()

    def free(code, reel):
        return bool(RL._local_video(code)) or not RL.needs_link(reel, now)
    return s, v, d.get("labels") or {}, src.get("reels") or {}, free, RL.LV, RL.outage


def run(now: datetime | None = None, n: int | None = None, dry: bool = False, log=print, inputs=None) -> dict:
    now = now or _now()
    n = int(n or switch().get("n") or N)
    s, v, labels, reels, free, lv, outage = inputs or _inputs()
    model = str(s.get("label_model"))
    codes = sample(labels, reels, now, n, model, lv, free)
    res = {"at": _iso(now), "week": week_of(now), "model": model, "reader": lv, "asked": n, "picked": len(codes), "read": 0,
           "agree": 0, "fields": {f: [0, 0] for f in FIELDS}, "rows": [], "not_read": [], "cost_usd": 0.0, "stopped": None,
           "test_run": os.environ.get("GEMINI_TEST_RUN") or None}
    if dry:
        res["would_read"] = codes
        return res
    fails, waits = 0, 0
    for c in codes:
        while True:   # the speech reader is shared with the production worker (non-blocking lock): wait for it, a few times
            try:
                new = read_blind(c, reels[c], s, v)
                break
            except Exception as exc:  # noqa: BLE001
                if type(exc).__name__ != "AsrBusy" or waits >= ASR_WAITS:
                    new = exc
                    break
                waits += 1
                (SLEEP_HOOK or time.sleep)(ASR_WAIT_S)
        if isinstance(new, Exception):
            exc = new
            res["not_read"].append({"code": c, "why": f"{type(exc).__name__}: {str(exc)[:160]}"})
            fails += 1
            if outage(exc):
                res["stopped"] = "the label provider is out or refused (outage): the run stopped"
                break
            if type(exc).__name__ == "AsrBusy":
                res["stopped"] = f"the speech reader stayed busy ({ASR_WAITS} waits of {ASR_WAIT_S} s): the run stopped"
                break
            if fails >= FAILS_STOP:
                res["stopped"] = f"{FAILS_STOP} failed reads in a row"
                break
            continue
        fails = 0
        cmp_ = compare(labels[c], new)
        same = all(cmp_[f][2] for f in DECIDES)
        res["read"] += 1
        res["agree"] += same
        for f in FIELDS:
            res["fields"][f][0] += cmp_[f][2]
            res["fields"][f][1] += 1
        res["cost_usd"] = round(res["cost_usd"] + float(new.get("cost_usd") or 0), 6)
        res["rows"].append({"code": c, "same": same, "first_at": labels[c].get("at"),
                            "diff": {f: x[:2] for f, x in cmp_.items() if not x[2]}})
        log(f"{c}: {'same' if same else 'DIFFERENT'} format {cmp_['format_closed'][:2]} vertical {cmp_['cluster_guess'][:2]}")
    res["rate"] = round(res["agree"] / res["read"], 3) if res["read"] else None
    res["verdict"] = ("no reads" if not res["read"] else "meets the target" if res["rate"] >= BAR["target"]
                      else "above the floor, under the target" if res["rate"] >= BAR["floor"] else "UNDER THE FLOOR")
    if res["read"]:   # a run that read nothing (speech reader busy, outage) is not the week's run: the next tick tries again
        d = _load(LOG, {})
        d["runs"] = (list(d.get("runs") or []) + [res])[-KEEP_RUNS:]
        _save(LOG, d)
    log(line(res))
    return res


def line(r: dict | None) -> str:
    if not r:
        return "Label reader repeatability: not measured yet."
    if not r.get("read"):
        return f"Label reader repeatability ({r.get('week')}): no Reel read again ({r.get('stopped') or 'nothing to read'})."
    return (f"Label reader repeatability ({r['week']}): {r['agree']} of {r['read']} Reels read the same twice (format + vertical,"
            f" {round(100 * r['rate'])}%): {r['verdict']} (bar 90%, floor 80%); ${r['cost_usd']:.4f}"
            + (f"; stopped: {r['stopped']}" if r.get("stopped") else "") + ".")


def summary() -> str:
    runs = _load(LOG, {}).get("runs") or []
    return line(runs[-1] if runs else None)


def tick(now: datetime | None = None, log=print) -> dict | None:
    """The weekly run (switch on): once per ISO week, only under LOAD_MAX. None = nothing to do."""
    if not is_on():
        return None
    now = now or _now()
    if any(r.get("week") == week_of(now) and not r.get("test_run") for r in _load(LOG, {}).get("runs") or []):
        return None
    ld = _load_now()
    if ld >= LOAD_MAX:
        return {"skipped": f"server load {ld:.1f} (runs under {LOAD_MAX:g})"}
    return run(now, log=log)


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["run"]:
        n = int(a[a.index("--n") + 1]) if "--n" in a else None
        r = run(n=n, dry="--dry" in a)
        print(json.dumps({k: r[k] for k in r if k != "rows"}, indent=1, default=str))
    elif a[:1] == ["tick"]:
        print(json.dumps(tick(), default=str))
    else:
        print(summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
