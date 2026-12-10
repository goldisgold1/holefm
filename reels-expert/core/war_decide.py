"""war-room v5 (Nov 15, Vincent: grilled Q1-Q3, "implement now"): the Decide button on a test that is ready to judge.

ONE place that checks WHO decides (the existing verdict writes record only "owner"), then calls ONE existing write:
  qualifying (ofm_stage account_qualification): pass = QUALIFY, iterate = V2, fail = REPLACE  (reel_schedule.set_decision)
  stage_a:     pass = start Production (funnels.start_production_from_a, only when it is the active Test ID), fail = fail the test
  production / stage_b / other: fail = fail the test; pass ("keep running") and iterate are logged only (the next version is
               made on the Tests page, it needs the recipe).
Who: Elle decides qualifying tests only (R-Q3, Vincent Nov 15: "c"); Vincent decides every stage. The person is the signed-in
one (the route never trusts the body). Log: state/warroom_decisions.json (newest 500), with the numbers at that moment and the
size of the change (Imperium: size the change to the miss). Once only: the same test + outcome within 10 minutes is refused.
A write that fails is not logged as decided. UNPINNED.
"""
from __future__ import annotations

import fcntl
import json
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "state" / "warroom_decisions.json"
PEOPLE = ("Vincent", "Elle")
OUTCOMES = ("pass", "fail", "iterate")
SIZES = ("slight", "moderate", "complete")
DEDUPE = timedelta(minutes=10)
KEEP = 500
_TLOCK = threading.Lock()   # the server is threaded: one decision at a time (with the file lock for other processes)
QUAL = {"pass": "QUALIFY", "iterate": "V2", "fail": "REPLACE"}


def stage_of(camp: dict) -> str:
    s = str((camp or {}).get("ofm_stage") or "")
    return "qualifying" if s == "account_qualification" else (s or "test")


def may_decide(person: str | None, stage: str) -> bool:
    if person == "Vincent":
        return True
    return person == "Elle" and stage == "qualifying"


def _default_writers() -> dict:
    def qual_decision(tid, value, basis):
        import reel_schedule as RS
        return RS.set_decision(tid, value, basis)

    def fail_test(tid, reason):
        import funnels as F
        return F.fail_campaign(tid, reason, True)

    def start_production(tid):
        import funnels as F
        import state as S
        if str(S.get_business_state().get("test_id") or "") != str(tid):
            raise ValueError("Activate this Stage A Test ID before starting Production (the Tests page)")
        c = F.start_production_from_a(tid)
        if c:
            import business_state as BS
            BS.bind_campaign(c)
        return c
    return {"qual_decision": qual_decision, "fail_test": fail_test, "start_production": start_production}


def _default_ready(camp: dict) -> dict | None:
    """The War Room page's own readiness for this test's account (war_room.readiness on today's battle brief unit); None = unknown."""
    try:
        import battle_brief as BB
        import war_room as WR
        cur, _ = BB.today_and_before("M1")
        u = ((cur or {}).get("units") or {}).get(str((camp or {}).get("profile_id") or ""))
        return WR.readiness(u.get("why"), u.get("window")) if u else None
    except Exception:  # noqa: BLE001
        return None


def _default_campaign(tid):
    import state as S
    return S.get_campaign(tid)


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"decisions": []}


def decide(person: str | None, test_id: str, outcome: str, size: str = "", reason: str = "", numbers: dict | None = None,
           now: datetime | None = None, writers: dict | None = None, get_campaign=None, path: Path | None = None,
           ready_fn=None) -> dict:
    now = now or datetime.now(timezone.utc)
    path = path or LOG
    if person not in PEOPLE:
        raise PermissionError("Sign in as Vincent or Elle to decide a test.")
    outcome, size, reason = str(outcome or "").lower(), str(size or "").lower(), str(reason or "").strip()[:300]
    if outcome not in OUTCOMES:
        raise ValueError("Pick Pass, Iterate or Fail.")
    if outcome == "iterate" and size not in SIZES:
        raise ValueError("Say how big the change is: slight, moderate or complete.")
    if outcome == "fail" and not reason:
        raise ValueError("Say why the test failed.")
    camp = (get_campaign or _default_campaign)(str(test_id or ""))
    if not camp:
        raise ValueError("Test not found.")
    stage = stage_of(camp)
    if not may_decide(person, stage):
        raise PermissionError("Vincent decides Stage A, Production and Stage B tests (Elle decides qualifying tests).")
    # freeze-1115 (doctor.md step 4, R-CHANGE-GATE): a result counts only when its sample and wait are met. Pass / Iterate need a
    # ready test; Fail is allowed once the window is over (a test that can't fill its sample), never while it is still collecting.
    r = (ready_fn or _default_ready)(camp)
    if r and r.get("state") != "ready":
        have = f"{r.get('n')} of {r.get('of')} Reels" + (f", day {r.get('day')} of {r.get('wait')}" if r.get("wait") else "")
        if outcome in ("pass", "iterate") or r.get("state") == "running":
            raise ValueError(f"Not ready to judge yet: {have}. A result counts only when the sample and the wait are both met"
                             + ("." if r.get("state") == "running" else "; Fail it with a reason if it can never fill."))
    with _TLOCK, open(str(path) + ".lock", "a") as lk:   # review fix Nov 15: check, write and log as one step
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            return _decide_locked(person, camp, stage, outcome, size, reason, numbers, now, writers, path)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _decide_locked(person, camp, stage, outcome, size, reason, numbers, now, writers, path) -> dict:
    d = _read(path)
    for x in reversed(d.get("decisions") or []):
        if x.get("test_id") == camp["id"] and x.get("outcome") == outcome:
            try:
                at = datetime.fromisoformat(str(x.get("at")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if timedelta(0) <= now - at < DEDUPE:
                raise ValueError(f"Already decided ({outcome}) by {x.get('by')} a few minutes ago.")
            break
    w = writers or _default_writers()
    basis = f"War Room: {person}" + (f" · {size} change" if size else "") + (f" · {reason}" if reason else "")
    write = None
    if stage == "qualifying":
        write = "qual_decision"
        w[write](camp["id"], QUAL[outcome], basis)
    elif stage == "stage_a" and outcome == "pass":
        write = "start_production"
        w[write](camp["id"])
    elif outcome == "fail":
        write = "fail_test"
        w[write](camp["id"], reason)
    rec = {"id": "wd_" + uuid.uuid4().hex[:10], "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "by": person, "test_id": camp["id"],
           "profile_id": camp.get("profile_id"), "cluster": (camp.get("strategy_cluster") or {}).get("id"), "stage": stage,
           "outcome": outcome, "size": size or None, "reason": reason or None, "write": write, "numbers": numbers or {}}
    d["decisions"] = ((d.get("decisions") or []) + [rec])[-KEEP:]
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return rec


def recent(n: int = 20, path: Path | None = None) -> list:
    return list(reversed((_read(path or LOG).get("decisions") or [])[-n:]))


def declare(person: str | None, test_id: str, changed: list, hypothesis: str = "", get_campaign=None, declare_fn=None) -> dict:
    """Nov 15 (Vincent "yes all"): declare what a running test changes (Imperium: one needle mover, the rest constant), from the
    War Room. Same rights as Decide (Vincent all stages, Elle qualifying only); the write is test_variables.declare, which keeps
    the history and checks the field names. The owner is the signed-in person."""
    if person not in PEOPLE:
        raise PermissionError("Sign in as Vincent or Elle to declare variables.")
    changed = [str(x) for x in (changed or []) if str(x).strip()]
    camp = (get_campaign or _default_campaign)(str(test_id or ""))
    if not camp:
        raise ValueError("Test not found.")
    # review fix: a Production / Stage B run repeats the recipe for volume (Nov 6 "we just spam volume"): "nothing changes" is a
    # real declaration there (every field held); a test stage must change something
    if not changed and stage_of(camp) not in ("production", "stage_b"):
        raise ValueError("Pick at least one thing this test changes.")
    if not may_decide(person, stage_of(camp)):
        raise PermissionError("Vincent declares Stage A, Production and Stage B tests.")
    if declare_fn is None:
        import test_variables as TV
        declare_fn = TV.declare
    return declare_fn(camp["id"], owner=person, changed=changed, hypothesis=str(hypothesis or "")[:500])
