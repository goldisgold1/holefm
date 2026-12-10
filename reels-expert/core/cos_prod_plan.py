"""COS Production plan trigger (loops audit 2026-11-08, PC Claude). UNPINNED, no model call, no wake_* edit, caps unchanged.

Owner words, Vincent 2026-11-08: "we need to audit our loops if it cover every steps of our business and who in charge of what rn and
it need to show up onto calendar and timeline sync the timeline and calendar"; decided the same day: Production (= Stage B, one
stage) planner = the Chief of Staff (bot id chief).

Why: the COS OpenBot routine "Half-week production + Stage A launch plan (Mon + Thu 08:45)" was created Nov 5 and never ran (0 rows in
projection_routine_runs; first fire Mon Nov 9 08:45 ICT = 1 h 45 min AFTER the 07:00 ICT batch release, core/production_batches).
Now hole.fm itself wakes the COS for the plan BEFORE each Mon / Thu batch: reels-cos-prodplan.timer runs Mon + Thu 05:00 ICT
(Persistent), and this adds ONE tracked one-off wake item (core/wake_events.det_oneoff, same store and lock as sensors_watch.oneoff)
keyed cos-prodplan-<batch id>. The item names the batch; the COS writes its PLAN_ROW production lines (core/plan_rows.py) in the ack.
A late run (after a reboot) still adds it the same ICT day; the old 08:45 routine then finds nothing new (routine_no_update).
  python -m core.cos_prod_plan run [--dry] [--now 2026-11-08T22:00:00Z]   |   show
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
ONEOFF = STATE / "wake_oneoff.json"
LOCK = STATE / ".wake_oneoff.lock"            # the same lock as sensors_watch.oneoff / plan_rows
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
RELEASE_WEEKDAYS = (0, 3)                     # Mon + Thu 00:00 UTC = 07:00 ICT (core/production_batches.RELEASE_WEEKDAYS)
OPEN_FROM_H = 4                               # ICT hour from which the plan item may be added on a release day (timer: 05:00)
KEEP_DAYS = 4                                 # older cos-prodplan items are closed (done) so the file stays small


def next_release(now: datetime) -> datetime:
    """The next batch release at or after now (00:00 UTC Mon / Thu); on a release day before 07:00 ICT that is today's 00:00 UTC."""
    d = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if d < now.astimezone(UTC):
        d += timedelta(days=1)
    while d.weekday() not in RELEASE_WEEKDAYS:
        d += timedelta(days=1)
    return d


def due_batch(now: datetime) -> datetime | None:
    """The batch this run plans: the release of today's ICT date (Mon / Thu), from OPEN_FROM_H ICT on that day."""
    t = now.astimezone(ICT)
    if t.weekday() not in RELEASE_WEEKDAYS or t.hour < OPEN_FROM_H:
        return None
    rel = datetime(t.year, t.month, t.day, tzinfo=UTC)       # 00:00 UTC of the same calendar date = 07:00 ICT
    return rel


def note_for(rel: datetime, now: datetime) -> str:
    bid = "pb-" + rel.date().isoformat()
    when = "before its" if now < rel else "late, after its"
    txt = (f"Plan Production batch {bid} {when} 07:00 ICT release: half-week size per cluster as PLAN_ROW production lines "
           f"(chief_of_staff.md 'Production plan'); Producer: changes only. Ack.")
    assert len(txt) <= 200, len(txt)
    return txt


def _load() -> dict:
    try:
        d = json.loads(ONEOFF.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".wake_oneoff.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        st = ONEOFF.stat()
        os.chmod(tmp, st.st_mode & 0o7777)
        os.chown(tmp, st.st_uid, st.st_gid)
    except OSError:
        pass
    os.replace(tmp, ONEOFF)


CODE_PLANS = True   # judge-1203 part 6 (Vincent Dec 2 "COS plan the batch thats dumb"): code plans; False = the old COS wake


def run(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(UTC)
    rel = due_batch(now)
    if CODE_PLANS:
        if rel is None:
            return {"ok": True, "added": None, "why": "not a Mon / Thu release day after 04:00 ICT", "next_release": next_release(now).isoformat()}
        if str(ROOT / "core") not in sys.path:
            sys.path.insert(0, str(ROOT / "core"))
        import prod_planner as PP   # the code plan + one Strategist wake on exceptions only; no COS wake
        p = PP.run(now, dry=dry)
        return {"ok": True, "added": p.get("strategist_woken"), "code_plan": {k: p.get(k) for k in ("batch", "status", "exceptions")}}
    if rel is None:
        return {"ok": True, "added": None, "why": "not a Mon / Thu release day after 04:00 ICT", "next_release": next_release(now).isoformat()}
    bid = "pb-" + rel.date().isoformat()
    key = f"cos-prodplan-{bid}"
    task = {"key": key, "bot": "chief", "ref": f"production plan {bid}", "account": "Production (COS plan)", "note": note_for(rel, now),
            "due": now.astimezone(ICT).date().isoformat(), "created_at": now.astimezone(UTC).isoformat(timespec="seconds"),
            "by": "core/cos_prod_plan (loops audit Nov 8)"}
    if dry:
        return {"ok": True, "dry": True, "would_add": task}
    with open(LOCK, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        tasks = d.setdefault("tasks", [])
        closed = 0
        cut = (now - timedelta(days=KEEP_DAYS)).astimezone(UTC).isoformat()
        for t in tasks:
            if (isinstance(t, dict) and str(t.get("key", "")).startswith("cos-prodplan-") and not t.get("done")
                    and str(t.get("created_at") or "") < cut):
                t.update(done=True, done_at=now.astimezone(UTC).isoformat(timespec="seconds"), done_why="older than 4 days (next batch planned)")
                closed += 1
        have = any(isinstance(t, dict) and t.get("key") == key for t in tasks)
        if not have:
            tasks.append(task)
        if closed or not have:
            _save(d)
    return {"ok": True, "added": None if have else key, "exists": have, "closed_old": closed}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "show"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--now")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else None
    if a.cmd == "show":
        print(json.dumps([t for t in _load().get("tasks") or [] if str(t.get("key", "")).startswith("cos-prodplan-")], indent=1))
        return 0
    print(json.dumps(run(now, dry=a.dry), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
