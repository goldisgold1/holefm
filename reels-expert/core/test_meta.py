"""ap1128 Task 2.1: test facts the pinned test record can't hold.

Tests are created through pinned funnels.create_campaign and carry no model, look version, persona version, sample, wait or rule
version. This side file, keyed by test id, holds those facts. Written only by unpinned callers (auto_tests, autoloop, later),
never by funnels. Not wired into anything yet: nothing reads it to decide today.

  stamp(test_id, *, model, look_version=None, persona_version=None, sample=None, wait_h=None, rule_version=None, by)
  of(test_id) -> dict          unknown test -> {"model": None} (a reader treats that as manual, never as auto)
  sweep() -> dict              fills rows for existing tests from cluster_bank.model_of_test (call-only); never overwrites

Rules (tests/test_test_meta_1128.py breaks each once):
 T1 an unknown test answers {"model": None}
 T2 the start facts (model, look_version, persona_version, rule_version) are write-once: the same value again is a no-op,
    a different value raises; a test keeps the rule version it started with
 T3 sample and wait_h may be corrected; each change is logged on the row
 T4 the sweep fills only tests with no row model, never overwrites a stamped row, and a second sweep changes nothing
 T5 writes are atomic; a missing or half-written file reads as empty and a broken file is kept aside before the next write
State: state/test_meta.json = {"v": 1, "tests": {test_id: {model, look_version, persona_version, sample, wait_h, rule_version,
by, at, source, log[]}}}. Paths follow TEST_META_STATE_DIR (tests use temp dirs)."""
from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = Path(os.environ.get("TEST_META_STATE_DIR") or ROOT / "state")
WRITE_ONCE = ("model", "look_version", "persona_version", "rule_version")
CORRECTABLE = ("sample", "wait_h")
LOG_MAX = 20


def _file() -> Path:
    return STATE / "test_meta.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _read() -> tuple:
    """(data, broken). Missing = empty, not broken. Unparsable or the wrong shape = empty and broken."""
    p = _file()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"v": 1, "tests": {}}, False
    except OSError:
        return {"v": 1, "tests": {}}, True
    try:
        d = json.loads(raw)
    except ValueError:
        return {"v": 1, "tests": {}}, True
    if not isinstance(d, dict) or not isinstance(d.get("tests"), dict):
        return {"v": 1, "tests": {}}, True
    return d, False


def _write(d: dict, broken: bool) -> None:
    p = _file()
    p.parent.mkdir(parents=True, exist_ok=True)
    if broken and p.exists():   # never silently drop a file we could not read: keep it for a person to look at
        os.replace(p, p.with_name(f"{p.name}.broken-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"))
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".test_meta.lock", "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def of(test_id) -> dict:
    """The test's facts; an unknown test (or an unreadable file) answers {"model": None}."""
    d, _broken = _read()
    row = d["tests"].get(str(test_id or ""))
    if not isinstance(row, dict):
        return {"model": None}
    out = {k: v for k, v in row.items() if k != "log"}
    out.setdefault("model", None)
    return out


def _apply(row: dict, facts: dict, by: str, source: str, now: str) -> bool:
    """Merge `facts` (None = not given) into `row`. Raises on a write-once conflict. True if anything changed."""
    changed = False
    for k in WRITE_ONCE:
        v = facts.get(k)
        if v is None:
            continue
        if row.get(k) is None:
            row[k] = v
            changed = True
        elif row[k] != v:
            raise ValueError(f"test_meta: {k} of this test is {row[k]!r}; it never changes mid-test (asked {v!r})")
    for k in CORRECTABLE:
        v = facts.get(k)
        if v is None or row.get(k) == v:
            continue
        if row.get(k) is not None:
            row.setdefault("log", []).append({"at": now, "by": by, "field": k, "was": row[k], "now": v})
            row["log"] = row["log"][-LOG_MAX:]
        row[k] = v
        changed = True
    if changed:
        row.update(by=by, at=now, source=source)
    return changed


def stamp(test_id, *, model, look_version=None, persona_version=None, sample=None, wait_h=None, rule_version=None, by) -> dict:
    """Record a test's facts. Safe to run twice (same facts = no change). Returns the row."""
    tid = str(test_id or "").strip()
    if not tid:
        raise ValueError("test_meta.stamp: test_id is required")
    if not str(by or "").strip():
        raise ValueError("test_meta.stamp: by is required")
    if not str(model or "").strip():
        raise ValueError("test_meta.stamp: model is required (an unknown model is never stamped; it stays unknown)")
    for k, v in (("sample", sample), ("wait_h", wait_h)):
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            raise ValueError(f"test_meta.stamp: {k} must be a number >= 0")
    facts = {"model": str(model), "look_version": look_version, "persona_version": persona_version, "sample": sample,
             "wait_h": wait_h, "rule_version": rule_version}
    with _locked():
        d, broken = _read()
        row = dict(d["tests"].get(tid) or {})
        if _apply(row, facts, str(by), "stamp", _now()) or broken:
            d["tests"][tid] = row
            _write(d, broken)
    return of(tid)


def _tests_and_accounts() -> tuple:
    """Live sources (call-only): the pinned test record through state.get_campaigns, accounts through models.accounts."""
    import models as M
    import state as S
    return list(S.get_campaigns() or []), M.accounts(M.load(), include_archived=True)


def sweep() -> dict:
    """Give every existing test with no model on its row the model cluster_bank.model_of_test finds. Never overwrites."""
    import cluster_bank as CB
    tests, accs = _tests_and_accounts()
    out = {"tests": 0, "filled": 0, "had_model": 0, "unknown": 0, "unknown_ids": [], "by_model": {}}
    now = _now()
    with _locked():
        d, broken = _read()
        changed = broken
        for t in tests:
            if not isinstance(t, dict) or not t.get("id"):
                continue
            tid = str(t["id"])
            out["tests"] += 1
            row = dict(d["tests"].get(tid) or {})
            if row.get("model"):
                out["had_model"] += 1
                out["by_model"][row["model"]] = out["by_model"].get(row["model"], 0) + 1
                continue
            m = CB.model_of_test(t, accs)
            if not m:
                out["unknown"] += 1
                out["unknown_ids"].append(tid)
                continue
            _apply(row, {"model": str(m)}, "sweep", "sweep:cluster_bank.model_of_test", now)
            d["tests"][tid] = row
            changed = True
            out["filled"] += 1
            out["by_model"][str(m)] = out["by_model"].get(str(m), 0) + 1
        if changed:
            _write(d, broken)
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["sweep"]:
        print(json.dumps(sweep(), indent=1))
    elif sys.argv[1:2] == ["of"] and len(sys.argv) > 2:
        print(json.dumps(of(sys.argv[2]), indent=1))
    else:
        print("usage: test_meta.py sweep | of <test_id>")
