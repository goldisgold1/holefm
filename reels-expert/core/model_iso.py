"""model-iso-1117: one team for every model, the models kept apart by the server (never by a bot's memory).

Vincent 2026-11-17: "this is diff models so i m scared it might mix things up" -> one shared HoleBot team, isolation by data:
every bridge job carries its model (stamped once by the bridge, see /opt/dot-bridge/bridge/model_iso.py), and each paid or
public step asks "is this the same model?". Where the answer is no, the step is LOGGED (mode "log") or REFUSED (mode "enforce").

Parts and owners
- state/models.json (core/models) owns account -> model and Test -> model. This module only reads it.
- build_map / mirror: hole.fm writes /var/lib/dot-bridge/model_map.json (the bridge cannot read /home), every 10 min.
- flag(): the one switch. state/model_iso.json {"mode": "off" | "log" | "enforce"}; default "log" (TARGET: 2 days, then enforce
  on Vincent's word). Every would-refuse goes to state/model_iso_log.jsonl (last 2000 lines kept).
  C-LH37 (decision D06, Dec 2): "places" in the same file sets a mode per place, e.g. {"mode": "log", "places": {"reel_post":
  "enforce", "carousel_post": "enforce"}}: posts enforce while face checks stay "log" until every face-check caller passes the
  model. "mode" stays the default for every place not named and is what the bridge map carries.
- post_problem(): posting gates (reel_post.check, carousel_post.check) ask it with the account, the Test and the job.
- scan_lines(): the hourly catch for stuck_watch: new jobs with no model, Higgsfield rows made for another model.
Fails safe: an error inside a check is logged as a problem (refused in enforce), never silently passed.
Run: python3 -m core.model_iso --mirror | --scan | --report
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MODEL_ISO_STATE_DIR") or ROOT / "state")
CONFIG = STATE / "model_iso.json"
LOG = STATE / "model_iso_log.jsonl"
BRIDGE_MAP = Path(os.environ.get("MODEL_ISO_BRIDGE_MAP") or "/var/lib/dot-bridge/model_map.json")
BRIDGE_LOG = Path(os.environ.get("MODEL_ISO_BRIDGE_LOG") or "/var/lib/dot-bridge/model_iso_log.jsonl")
QUEUE_DB = os.environ.get("MODEL_ISO_QUEUE_DB") or "/var/lib/dot-bridge/queue.sqlite"
HF_SNAPSHOT = Path(os.environ.get("MODEL_ISO_HF_SNAPSHOT") or "/var/lib/reel-sources/higgsfield/jobs.json")
MODES = ("off", "log", "enforce")
PLACES = ("reel_post", "carousel_post", "adspower_post", "face_check")   # C-LH37: the places that ask flag() today (report only)
LOG_KEEP = 2000


def _M():
    try:
        import models as M
    except ImportError:   # python -m core.x
        from core import models as M
    return M


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def config() -> dict:
    """ap1129 FX2: a MISSING switch file = the default "log" (as before); a file that exists but cannot be read, is half-written or
    names no known mode = "enforce" (a broken safety switch fails closed, never open), with "broken" saying why."""
    try:
        c = json.loads(CONFIG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        c = {}
    except (OSError, ValueError) as exc:
        return {"mode": "enforce", "broken": f"state/{CONFIG.name} is unreadable ({type(exc).__name__})"}
    if not isinstance(c, dict):
        return {"mode": "enforce", "broken": f"state/{CONFIG.name} is not a JSON object"}
    if "mode" not in c:
        c["mode"] = "log"
    elif c.get("mode") not in MODES:
        c = {**c, "mode": "enforce", "broken": f"state/{CONFIG.name} names an unknown mode {str(c.get('mode'))[:20]!r}"}
    if "places" in c and not isinstance(c.get("places"), dict):   # C-LH37: a broken per-place switch fails closed everywhere
        c = {**c, "mode": "enforce", "places": {}, "broken": f"state/{CONFIG.name} places is not a JSON object"}
    return c


def mode(where: str | None = None) -> str:
    """The mode of one place (C-LH37): its own entry under "places", else the default "mode". A place naming an unknown mode
    is "enforce" (fails closed) for that place only. No place = the default mode (what the bridge map carries)."""
    c = config()
    if where and c.get("broken") is None:
        own = (c.get("places") or {}).get(where)
        if own is not None:
            return own if own in MODES else "enforce"
    return c["mode"]


def _append(path: Path, row: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        if path.stat().st_size > 600_000:   # keep the last LOG_KEEP lines
            lines = path.read_text(encoding="utf-8").splitlines()[-LOG_KEEP:]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def flag(where: str, problem: str | None, **ctx) -> bool:
    """True = the step may go on. A problem is always written down; it stops the step only in enforce mode."""
    if not problem:
        return True
    m = mode(where)
    if m == "off":
        return True
    _append(LOG, {"at": _now(), "where": where, "problem": problem, "mode": m,
                  "ctx": {k: (str(v)[:120] if v is not None else None) for k, v in ctx.items()}})
    return m != "enforce"


def job_model(job_id: str | None) -> str | None:
    """The model the bridge stamped on this job (None: not stamped, old job, or unreadable)."""
    if not job_id:
        return None
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        row = db.execute("select payload from jobs where job_id=?", (str(job_id),)).fetchone()
        db.close()
        return (json.loads(row[0] or "{}").get("model_id") or None) if row else None
    except (sqlite3.Error, ValueError):
        return None


def post_problem(account: str | None, test_id: str | None = None, job_id: str | None = None) -> str | None:
    """None = this content may go on this account. The content's model: its job's stamp > its Test > first model."""
    try:
        import model_guard as G
    except ImportError:
        from core import model_guard as G
    try:
        if not G.many():
            return None
        tagged = job_model(job_id)
        ok, why = G.ok(account, test_id=test_id or None, tagged=tagged)
        return None if ok else why
    except Exception as exc:  # noqa: BLE001
        return f"the model check could not run ({type(exc).__name__})"


def _h(v) -> str:
    return str(v or "").strip().lower().lstrip("@")


def build_map(d: dict | None = None) -> dict:
    """Everything the bridge needs to stamp and check a job's model, without reading /home."""
    M = _M()
    d = d or M.load()
    accounts: dict[str, str] = {}
    clash: set[str] = set()

    def put(key, model):
        k = _h(key)
        if not k or not model:
            return
        if accounts.get(k) not in (None, model):
            clash.add(k)
        accounts[k] = model

    for a in M.accounts(d, include_archived=True):
        put(a.get("profile_id"), a.get("model"))
    for p in M._profiles():
        m = M.of_account(str(p.get("id") or ""), d)
        for key in ("id", "ig_handle", "handle", "label"):
            put(p.get(key), m)
    for k in clash:   # one name on two models is unknown, never guessed
        accounts.pop(k, None)
    tests = {}
    for t in M._campaigns():
        tid = str(t.get("id") or "")
        if tid:
            m = M.of_test(tid, d)
            if m:
                tests[tid.lower()] = m
    return {"v": 1, "at": _now(), "mode": mode(), "models": sorted(d["models"]), "default": M.default(d),
            "accounts": accounts, "tests": tests, "shared_accounts": list(M.SHARED_ACCOUNTS)}


def mirror(path: Path | None = None) -> dict:
    path = Path(path or BRIDGE_MAP)
    m = build_map()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return {"models": m["models"], "accounts": len(m["accounts"]), "tests": len(m["tests"]), "mode": m["mode"]}


def scan(hours: float = 48, now: float | None = None) -> list[dict]:
    """Hourly catch: bridge jobs created in the window with no model stamp (only once stamping exists), and Higgsfield rows whose
    model is not their account's."""
    now = now or time.time()
    out: list[dict] = []
    stamp_since = float(config().get("stamp_since") or 0)
    try:
        db = sqlite3.connect(f"file:{QUEUE_DB}?mode=ro", uri=True, timeout=5)
        rows = db.execute("select job_id, payload, created_at from jobs where created_at > ?",
                          (max(now - hours * 3600, stamp_since),)).fetchall()
        db.close()
        for jid, payload, _ in rows:
            if stamp_since and not (json.loads(payload or "{}").get("model_id")):
                out.append({"kind": "job_no_model", "job_id": jid, "text": f"bridge job {jid} carries no model"})
    except (sqlite3.Error, ValueError):
        pass
    try:
        snap = json.loads(HF_SNAPSHOT.read_text(encoding="utf-8"))
        M = _M()
        d = M.load()
        for key, r in (snap.get("records") or {}).items():
            fm, acct = r.get("for_model"), r.get("account")
            if not fm or not acct:
                continue
            am = M.of_account(str(acct), d) or M._by_handle(str(acct), d)
            if am and am != fm:
                out.append({"kind": "hf_other_model", "job_id": r.get("job_id"),
                            "text": f"Higgsfield row {key} is made for {fm} but its account {acct} is {am}'s"})
    except (OSError, ValueError):
        pass
    return out


def scan_lines() -> list[str]:
    try:
        return [x["text"] for x in scan()][:6]
    except Exception as exc:  # noqa: BLE001
        return [f"model check scan could not run ({type(exc).__name__})"]


def report(hours: float = 24) -> dict:
    cut = time.time() - hours * 3600
    rows = []
    for p in (LOG, BRIDGE_LOG):
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if datetime.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() >= cut:
                    rows.append(r)
        except (OSError, ValueError, KeyError):
            continue
    by = {}
    for r in rows:
        by[r.get("where")] = by.get(r.get("where"), 0) + 1
    places = {w: mode(w) for w in sorted(set((config().get("places") or {}).keys()) | set(PLACES))}
    return {"mode": mode(), "places": places, "hours": hours, "problems": len(rows), "by_where": by, "last": rows[-5:]}


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--mirror" in a:
        print(json.dumps(mirror()))
    elif "--scan" in a:
        print(json.dumps(scan(), indent=1))
    else:
        print(json.dumps(report(), indent=1))
