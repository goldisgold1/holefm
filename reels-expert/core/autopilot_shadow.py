"""ap1128 Task 3.2: shadow compare. One line per decision: what the machine would do next to what the person did.

  record(model, stage, would_do, did, evidence, key)   appends one line; the same key twice is one line
  agreement(model, stage, days=14) -> {"n": int, "agree": int}
  ready(model, stage) -> bool                           first decision 7+ days ago AND 10+ decisions (TARGET, plan 3.2);
                                                        asked / preview / not acted / failed lines are not decisions (ap1128 Q)

Not wired yet: nothing calls record() today, so ready() is False for every stage. A stage whose "what the person did" has no
named record cannot be shadowed; the caller says so instead of recording a guess (did=None is refused).

Rules (tests/test_autopilot_shadow_1128.py breaks each once):
 S1 one line per key: recording the same key again (also after a restart) adds nothing
 S2 agree = would_do == did; agreement counts only the last `days` days, per model and stage
 S3 ready needs BOTH 7 days since the first line and 10 decisions; an unknown stage or model is never ready
 S4 a half-written last line or junk line is skipped, never fatal; an append after it starts on a new line
State: state/autopilot_shadow.jsonl. Path follows AUTOPILOT_SHADOW_STATE_DIR (tests use temp dirs)."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("AUTOPILOT_SHADOW_STATE_DIR") or ROOT / "state")
READY_DAYS = 7          # TARGET (plan 3.2): shadow at least 7 days ...
READY_DECISIONS = 10    # ... and at least 10 decisions before a stage may be set to auto


def _file() -> Path:
    return STATE / "autopilot_shadow.jsonl"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stages() -> tuple:
    import autopilot_scope as SC
    return SC.STAGES


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _lines() -> list:
    """Every readable line; junk and a half-written tail are skipped."""
    try:
        raw = _file().read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for ln in raw.splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("key") and _parse(r.get("at")):
            out.append(r)
    return out


def record(model, stage, would_do, did, evidence, key) -> bool:
    """Append one decision. True if a line was written, False if this key is already on record."""
    model, stage, key = str(model or "").strip(), str(stage or "").strip(), str(key or "").strip()
    if not model or not key:
        raise ValueError("autopilot_shadow.record: model and key are required")
    if stage not in _stages():
        raise ValueError(f"autopilot_shadow.record: unknown stage {stage!r}")
    if would_do is None or did is None:
        raise ValueError("autopilot_shadow.record: would_do and did are both required (no record of what the person did = not shadowed)")
    line = {"at": _iso(_now()), "model": model, "stage": stage, "would_do": would_do, "did": did, "agree": would_do == did,
            "evidence": evidence, "key": key}
    data = json.dumps(line, sort_keys=True, default=str)
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a+b") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            if any(r.get("key") == key for r in _lines()):
                return False
            fh.seek(0, os.SEEK_END)
            lead = b""
            if fh.tell() > 0:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    lead = b"\n"   # a half-written tail: start this line on its own
            os.write(fh.fileno(), lead + data.encode("utf-8") + b"\n")   # one write, O_APPEND: a reader sees all or nothing of it
            fh.flush()
            os.fsync(fh.fileno())
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    return True


def _of(model, stage) -> list:
    return [r for r in _lines() if r.get("model") == str(model or "") and r.get("stage") == str(stage or "")]


def agreement(model, stage, days=14) -> dict:
    cut = _now() - timedelta(days=days)
    rows = [r for r in _of(model, stage) if _parse(r["at"]) >= cut]
    return {"n": len(rows), "agree": sum(1 for r in rows if r.get("would_do") == r.get("did"))}


NOT_DECISIONS = ("asked", "preview", "not acted", "failed")   # ap1128 Q: did words of lines that record no decision


def decided(r: dict) -> bool:
    """ap1128 Q (builder K's note): a line is a decision when the machine acted or a person answered. A line that only says the
    machine asked Vincent, previewed, did not act (scope not auto) or failed is not one."""
    did = r.get("did")
    return not (isinstance(did, str) and did.strip().lower().startswith(NOT_DECISIONS))


def ready(model, stage) -> bool:
    if str(stage or "") not in _stages():
        return False
    rows = [r for r in _of(model, stage) if decided(r)]   # ap1128 Q: decisions only; the 7 days run from the first one
    if len(rows) < READY_DECISIONS:
        return False
    first = min(_parse(r["at"]) for r in rows)
    return _now() - first >= timedelta(days=READY_DAYS)


if __name__ == "__main__":
    import autopilot_scope as SC
    ms = sorted({r.get("model") for r in _lines()})
    print(json.dumps({m: {s: {**agreement(m, s), "ready": ready(m, s)} for s in SC.STAGES} for m in ms}, indent=1))
