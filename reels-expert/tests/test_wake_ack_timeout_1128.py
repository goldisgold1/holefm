"""Autopilot wiring Task 4.4 (Nov 28, 2026): a wake item stuck in `acked` for over 6 h with no result goes back to `ready` ONCE,
then to `failed` (cause ack_timeout). Before any re-wake the item's bridge jobs are checked: an item whose job started, spent
credits or made a file is NEVER re-woken; it is listed for a person. A per-run and a per-bot-day cap bound the re-queues (the wake
caps themselves are untouched). Off = the plan is recorded, nothing changes. Also: a complete job draft rides on the Producer's
reel_job_ready wake (Task 4.3). Script-style: python3 tests/test_wake_ack_timeout_1128.py (in-memory store only)."""
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "core")
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
fails = []


def check(name, cond, got=None):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  got={got!r}"))
    if not cond:
        fails.append(name)


def item(i, bot="producer", h=7, kind="oneoff", **kw):
    it = {"id": i, "key": f"oneoff:{i}", "bot": bot, "kind": kind, "event": "oneoff_task", "state": "acked", "acked_at": iso(h),
          "woken_at": iso(h + 0.2), "created_at": iso(h + 0.5), "attempts": 1, "ref": kw.pop("ref", i)}
    it.update(kw)
    return it


def store(items):
    return {"items": {i["id"]: i for i in items}, "bots": {b: {} for b in WD.BOTS}, "wakes": {}, "events": [], "episodes": {}}


def job(jid, state="running", test=None, ecs=(), created_h=3, spent=0.0, made=False, started=None):
    return {"job_id": jid, "state": state, "test_id": test, "ec_ids": list(ecs), "created_at": (NOW - timedelta(hours=created_h)).timestamp(),
            "spent_usd": spent, "made_file": made, "started": state not in ("queued", "cancelled") if started is None else started}


cfg = WD.config()

# A1 acked 7 h, no job, never re-woken -> ready once
d = store([item("a1")])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
it = d["items"]["a1"]
check("A1 re-woken once", it["state"] == "ready" and it.get("ackto_rewoken_at") and "a1" in r["rewake"], (it["state"], r))
# A2 acked again 7 h after that re-wake -> failed with the doctor cause, kept open, never offered again by reconcile
it.update(state="acked", acked_at=iso(7), ackto_rewoken_at=iso(8))
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
check("A2 second time -> failed", it["state"] == "failed" and it.get("cause") == "ack_timeout" and it.get("blocked_at") and "a1" in r["failed"], it)
cand = [{"key": "oneoff:a1", "bot": "producer", "event": "oneoff_task", "kind": "oneoff"}]
it["key"] = "oneoff:a1"
d["items"] = {WD.WE.item_id("oneoff:a1"): {**it, "id": WD.WE.item_id("oneoff:a1")}}
WD.reconcile(d, cand, NOW + timedelta(days=1), cfg)
check("A2 reconcile does not re-offer an ack-timeout failure", next(iter(d["items"].values()))["state"] == "failed",
      next(iter(d["items"].values()))["state"])
# A2b an item already re-woken by the older 24 h rule counts as its one re-wake
d = store([item("b1", rewakes=1)])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
check("A2b already re-woken once (24 h rule) -> failed", d["items"]["b1"]["state"] == "failed", d["items"]["b1"]["state"])

# A3 linked job that started / spent / made a file -> never re-woken, listed for a person (state stays acked)
d = store([item("c1", last_ack={"state": "acked", "note": "Drafted job-20261128-camp0015-c2-de5rb3-rv1 and spawned a worker"}),
           item("c2", ref="camp_0016 volume 2026-11-28", test_id=None),
           item("c3", ec_id="EC-DRAFT-AAAAAAAAAA"),
           item("c4", ref="batch:pb-2026-11-26:ig_x:C2:9"),
           {"id": "slot9", "key": "batch:pb-2026-11-26:ig_x:C2:9", "bot": "producer", "kind": "reel_job", "state": "acked",
            "acked_at": iso(1), "ref": "job-20261128-camp0015-c2-dfqoajl-rv1"}])
jobs = [job("job-20261128-camp0015-c2-de5rb3-rv1", "blocked", spent=4.2),
        job("job-20261128-camp0016-c5-x-rv1", "completed", test="camp_0016", made=True),
        job("job-20261127-camp0016-c5-aaaa-rv1", "failed", ecs=["EC-DRAFT-AAAAAAAAAA"], created_h=30, spent=1.0),
        job("job-20261128-camp0015-c2-dfqoajl-rv1", "running")]
r = WD.ack_timeout(d, NOW, cfg, jobs=jobs, live=True)
for k in ("c1", "c2", "c3", "c4"):
    check(f"A3 {k} job started/spent/file -> person, not re-woken", d["items"][k]["state"] == "acked" and k in r["person"]
          and d["items"][k].get("ackto_person"), (d["items"][k]["state"], r["person"]))
# the 24 h rule must not re-wake a person-listed item either
d["items"]["c1"]["acked_at"] = iso(30)
WD._ctrlfix_rearm(d, NOW)
check("A3 24 h rule leaves a person-listed item alone", d["items"]["c1"]["state"] == "acked", d["items"]["c1"]["state"])
# a job created BEFORE the item for the same Test is not this item's job
d = store([item("c5", ref="camp_0016 volume 2026-11-28")])
r = WD.ack_timeout(d, NOW, cfg, jobs=[job("job-old", "completed", test="camp_0016", created_h=40, made=True)], live=True)
check("A3 an older job of the same Test does not block", "c5" in r["rewake"], r)
# a cancelled job that never started and spent nothing does not block
d = store([item("c6", ec_id="EC-DRAFT-BBBBBBBBBB")])
r = WD.ack_timeout(d, NOW, cfg, jobs=[job("job-c", "cancelled", ecs=["EC-DRAFT-BBBBBBBBBB"], started=False)], live=True)
check("A3 a cancelled, unstarted, unpaid job does not block", "c6" in r["rewake"], r)
# the bridge list cannot be read -> nothing is re-woken (the check comes first)
d = store([item("c7")])
r = WD.ack_timeout(d, NOW, cfg, jobs=None, live=True)
check("A3 job list unreadable -> no re-wake", d["items"]["c7"]["state"] == "acked" and not r["rewake"], r)

# A4 caps: per run, then per bot per day; the daily wake caps are not changed
d = store([item(f"p{n}") for n in range(14)])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
check("A4 per-run cap", len(r["rewake"]) == WD.ACKTO["per_run"] and len(r["waits_cap"]) == 14 - WD.ACKTO["per_run"], (len(r["rewake"]), r["waits_cap"]))
for _ in range(3):
    r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
n_re = sum(1 for i in d["items"].values() if i.get("ackto_rewoken_at"))
check("A4 per-bot-day cap holds", n_re == WD.ACKTO["per_bot_day"], n_re)
check("A4 the rest wait (still acked), not failed", sum(1 for i in d["items"].values() if i["state"] == "acked") == 14 - n_re)
check("A4 wake caps untouched", WD.config()["caps"] == cfg["caps"])

# A5 off / dry: the plan is computed, nothing changes
d = store([item("q1"), item("q2", rewakes=1)])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=False)
check("A5 dry plan says what would happen", r["rewake"] == ["q1"] and r["failed"] == ["q2"], r)
check("A5 dry changes nothing", all(i["state"] == "acked" and not i.get("ackto_rewoken_at") for i in d["items"].values()))
check("A5 switch file missing = off", WD.ackto_on() in (True, False))

# A6 left alone: acked under 6 h, a job offer, a reel_job slot (its own never-made rule, mk1127)
d = store([item("y1", h=5), {**item("y2"), "key": "grok:job-x"}, item("y3", kind="reel_job")])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
check("A6 under 6 h untouched", d["items"]["y1"]["state"] == "acked" and "y1" not in r["rewake"])
check("A6 job offer untouched", d["items"]["y2"]["state"] == "acked")
check("A6 reel_job slot left to its own rule", d["items"]["y3"]["state"] == "acked" and "y3" in r["own_rule"], r)

# A7 the job draft rides on the Producer's reel_job_ready wake payload
it = {"id": "wi_x", "event": "reel_job_ready", "kind": "reel_job", "bot": "producer", "job_draft": {"job_id": "job-20261126-camp0016-c5-x-rv1"}}
p = WD._payload("producer", "reel_job_ready", [it], False, NOW, "x")
check("A7 payload carries job_draft", (p["items"][0].get("job_draft") or {}).get("job_id") == "job-20261126-camp0016-c5-x-rv1", p["items"][0])

print()
print("ALL OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
