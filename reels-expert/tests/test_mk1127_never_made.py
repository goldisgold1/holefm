"""mk1127 fix 2 (Vincent 2026-11-27 "Yes, fix all"): batch items acked but never made (no bridge job) stop hogging the day's room.
Stub clock + stub slots; the real core/wake_dispatch.reconcile moves the item states (no file is read or written).
 N1 acked 10 h ago, no job: still takes room (a fresh slot waits for the next day when the room is 1)
 N2 acked 25 h ago, no job: takes NO room (the fresh slot is released) and is re-offered (state ready, redos 1, task_id in the text)
 N3 a re-offered item sorts after never-offered ones: room 1 goes to the fresh slot
 N4 re-offered at most 2 times; the third time 24 h+ with no job it goes to held with a reason (after one more tick)
 N5 a held never-made item that gets its bridge job goes back to acked (in progress)
 N6 an acked item WITH a bridge job is never re-offered
Usage: python3 tests/test_mk1127_never_made.py [core_dir]
"""
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import production_autorelease as AR  # noqa: E402
import wake_events as WE  # noqa: E402
import wake_dispatch as WD  # noqa: E402

AR.newest_sources = lambda *a, **k: ["SRC1"]
AR.task_for_test = lambda tid, cache=None: "holefm-plan-TEST"
T0 = datetime(2026, 11, 26, 0, 12, tzinfo=timezone.utc)
CFG = {"max_attempts": 3}


def slot(n, job=None):
    return {"key": f"batch:pb-T:prof:C5:{n}", "bot": "producer", "event": "reel_job_ready", "kind": "reel_job",
            "ref": job or "camp_P", "job_id": job, "job_state": "running" if job else None, "account": "@a", "cluster": "C5 x",
            "test_id": "camp_P", "due": "2026-11-26", "ready_at": WE.iso(T0 - timedelta(minutes=12)), "n": n, "of": 2, "held": None,
            "week": "pb-T", "done": False, "in_progress": bool(job), "gone_means": "cancelled", "cluster_id": "C5", "open": not job}


SLOTS = {}
WE.quota = lambda snap: [dict(s) for s in SLOTS.values()]


def item(n, state, acked_at=None, redos=0):
    k = f"batch:pb-T:prof:C5:{n}"
    return {"id": WE.item_id(k), "key": k, "bot": "producer", "event": "reel_job_ready", "kind": "reel_job", "ref": "camp_P",
            "state": state, "acked_at": WE.iso(acked_at) if acked_at else None, "redos": redos, "attempts": 1,
            "gone_means": "cancelled", "created_at": WE.iso(T0), "ready_since": WE.iso(T0)}


def tick(d, now, room=1):
    snap = {"now": now, "autorelease": {"on": True, "batch_mode": False}, "room": {"n": room}, "reel_jobs_open": 0,
            "reel_jobs_woken": set(), "supply": {}, "wake_items": {k: dict(v) for k, v in d["items"].items()}}
    cands = WE.det_reel_job_ready(snap)
    WD.reconcile(d, cands, now, CFG)
    return {c["n"]: c for c in cands}


def st(d, n):
    return d["items"][WE.item_id(f"batch:pb-T:prof:C5:{n}")]


# N1: acked 10 h ago, room 1 -> it keeps its room, slot 2 waits
SLOTS = {1: slot(1), 2: slot(2)}
d = {"items": {}, "episodes": {}}
for it in (item(1, "acked", T0), item(2, "queued")):
    d["items"][it["id"]] = it
c = tick(d, T0 + timedelta(hours=10))
check("N1 fresh acked (<24 h) keeps its room: slot 2 waits for the next day", c[2].get("next_day") is True, c[2])
check("N1 fresh acked item stays acked", st(d, 1)["state"] == "acked", st(d, 1)["state"])

# N2: 25 h later -> slot 1 takes no room (slot 2 released) and slot 1 is re-offered
c = tick(d, T0 + timedelta(hours=25))
check("N2 stale acked takes no room: slot 2 released", not c[2].get("next_day"), c[2])
check("N2 stale acked re-offered: state ready, redos 1", st(d, 1)["state"] == "ready" and st(d, 1).get("redos") == 1,
      (st(d, 1)["state"], st(d, 1).get("redos")))
check("N2 re-offer text names the task id and the reason", "task_id: holefm-plan-TEST" in str(st(d, 1).get("redo_note"))
      and "never made" in str(st(d, 1).get("redo_note")), st(d, 1).get("redo_note"))

# N3: slot 1 (re-offered, ready) and slot 2 (fresh, ready again) compete for room 1 -> slot 2 first
st(d, 2)["state"] = "ready"
c = tick(d, T0 + timedelta(hours=25, minutes=5))
check("N3 re-offered item sorts after the fresh one", not c[2].get("next_day") and c[1].get("next_day") is True,
      (c[1].get("next_day"), c[2].get("next_day")))

# N4: woken + acked again, 25 h with no job -> second re-offer; again -> give up -> held
now = T0 + timedelta(hours=26)
st(d, 1).update(state="acked", acked_at=WE.iso(now))
now += timedelta(hours=25)
tick(d, now, room=5)
check("N4 second re-offer (redos 2)", st(d, 1)["state"] == "ready" and st(d, 1).get("redos") == 2, (st(d, 1)["state"], st(d, 1).get("redos")))
st(d, 1).update(state="acked", acked_at=WE.iso(now))
now += timedelta(hours=25)
tick(d, now, room=5)
check("N4 third stale ack is not re-offered (no ready)", st(d, 1)["state"] != "ready", st(d, 1)["state"])
tick(d, now + timedelta(minutes=1), room=5)
check("N4 then held with a reason", st(d, 1)["state"] == "held" and "never made" in str(st(d, 1).get("held_reason")),
      (st(d, 1)["state"], st(d, 1).get("held_reason")))
tick(d, now + timedelta(minutes=2), room=5)
check("N4 stays held on the next tick", st(d, 1)["state"] == "held", st(d, 1)["state"])

# N5: its bridge job shows up -> acked again
SLOTS[1] = slot(1, job="job-x")
tick(d, now + timedelta(minutes=3), room=5)
check("N5 held never-made item with a job -> acked", st(d, 1)["state"] == "acked", st(d, 1)["state"])

# N6: an acked item with a job, 3 days old -> left alone
SLOTS = {3: slot(3, job="job-y")}
d = {"items": {}, "episodes": {}}
it = item(3, "acked", T0)
d["items"][it["id"]] = it
tick(d, T0 + timedelta(hours=72))
check("N6 acked with a bridge job is never re-offered", st(d, 3)["state"] == "acked" and not st(d, 3).get("redos"), st(d, 3))

print(f"\n{len(fails)} failed" if fails else "\nALL OK")
sys.exit(1 if fails else 0)
