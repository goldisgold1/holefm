"""Autopilot wiring, builder O (Nov 28, 2026): an Analyst post-gate item (R-POST-GATE one-off) closed "done" or "failed" while the
check it was for is still unmet (autopost keeps the one-off open: no read saved for that Reel / no "transcript-ok" note) is asked
again ONCE under a new key (<key>:ask2), after autopost has looked again. A "done" answer is checked against the saved read. A saved
read under the US-fit bar is not re-asked (a person decides). A bridge job for the Reel started after the ask = a person looks. After
the second miss: a listed cause for a person (analyst_reask.person_list), never a third wake. Caps: 5 a run, 10 a day.
Script-style: python3 tests/test_wake_analyst_reask_1128.py (in-memory store only, temp files)."""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "core")
import wake_dispatch as WD  # noqa: E402

WE = WD.WE
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
fails = []


def check(name, cond, got=None):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  got={got!r}"))
    if not cond:
        fails.append(name)


def task(rv, sig="read", done=False, added_h=4, bot="analyst", prefix="postgate-"):
    return {"key": f"{prefix}{rv}-{sig}-abc123", "bot": bot, "ref": rv, "rv_id": rv, "ec_id": rv.rsplit("-RV", 1)[0], "sig": sig,
            "note": f"R-POST-GATE: {rv} needs a read", "added_at": iso(added_h), "done": done, "account": "post gate (R-POST-GATE)"}


def orig(t, state="done", closed_h=2, note=""):
    key = "oneoff:" + t["key"]
    return {"id": WE.item_id(key), "key": key, "bot": t["bot"], "event": "oneoff_task", "kind": "oneoff", "ref": t["rv_id"],
            "state": state, "attempts": 1, "created_at": iso(closed_h + 1), "woken_at": iso(closed_h + 0.5),
            "acked_at": iso(closed_h), "done_at": iso(closed_h) if state == "done" else None,
            "rearm_at": iso(closed_h - 12) if state == "failed" else None,
            "last_ack": {"at": iso(closed_h), "state": state, "note": note, "by": "mcp:analyst"}}


def store(items):
    return {"items": {i["id"]: i for i in items}, "bots": {b: {} for b in WD.BOTS}, "wakes": {}, "events": [], "episodes": {}}


NOREAD = lambda rv, ec: None   # noqa: E731


def run(d, tasks, ap_h=0.2, read_of=NOREAD, jobs=(), live=True, now=NOW):
    return WD.analyst_reask(d, now, tasks, autopost_at=(now - timedelta(hours=ap_h)) if ap_h is not None else None,
                            read_of=read_of, jobs=list(jobs) if jobs is not None else None, live=live)


def cand(t):
    return {"key": "oneoff:" + t["key"], "bot": t["bot"], "event": "oneoff_task", "kind": "oneoff", "gone_means": "done"}


cfg = WD.config()

# R1 done answer, check still unmet (one-off open), autopost looked again, grace passed, no read saved -> asked again once
t1 = task("EC-DRAFT-AAAAAAAAAA-RV1")
d = store([orig(t1)])
r = run(d, [t1])
o = d["items"][WE.item_id("oneoff:" + t1["key"])]
ak = "oneoff:" + t1["key"] + WD.REASK_SUFFIX
check("R1 re-asked once", r["reask"] == [t1["rv_id"]] and o.get("reask_key") == ak, r)
check("R1 one candidate under the new key", [c["key"] for c in r["cands"]] == [ak], r["cands"])
check("R1 note says it is the second ask and fits the 200-char payload", bool(r["cands"]) and "second ask" in r["cands"][0]["note"].lower()
      and len(r["cands"][0]["note"]) <= 200, r["cands"])
WD.reconcile(d, [cand(t1)] + r["cands"], NOW, cfg)
a2 = d["items"].get(WE.item_id(ak))
check("R1 reconcile makes the ask2 item ready", bool(a2) and a2["state"] == "ready", a2 and a2["state"])
# R2 safe to run twice: no new ask, same single candidate
r2 = run(d, [t1])
check("R2 run twice: nothing new", r2["reask"] == [] and [c["key"] for c in r2["cands"]] == [ak], r2)
check("R2 day counter counted once", d["bots"]["analyst"].get("reask_n") == 1, d["bots"]["analyst"])

# R3 too soon: closed 10 min ago / autopost has not looked since the close -> wait
t3 = task("EC-DRAFT-BBBBBBBBBB-RV1")
d = store([orig(t3, closed_h=10 / 60)])
r = run(d, [t3], ap_h=0)
check("R3 closed 10 min ago: waits", r["reask"] == [] and t3["rv_id"] in r["wait_check"], r)
d = store([orig(t3, closed_h=2)])
r = run(d, [t3], ap_h=3)
check("R3 autopost not run since the close: waits", r["reask"] == [] and t3["rv_id"] in r["wait_check"], r)
r = run(d, [t3], ap_h=None)
check("R3 autopost run unknown: waits", r["reask"] == [], r)

# R4 the read landed but is under the bar -> no re-ask, a person row
t4 = task("C5-PROD-20261120-EC01-RV1")
d = store([orig(t4)])
r = run(d, [t4], read_of=lambda rv, ec: {"score": 62, "at": iso(1.5), "note": "By-eye estimate"})
rows = {x["rv_id"]: x for x in (d.get("analyst_reask") or {}).get("person_list") or []}
check("R4 under bar: not re-asked", r["reask"] == [] and t4["rv_id"] in r["under_bar"], r)
check("R4 under bar: listed for a person", rows.get(t4["rv_id"], {}).get("cause") == "analyst_under_bar", rows)

# R5 "done, re-saved with transcript-ok" but the newest saved read does not start with transcript-ok -> re-asked
t5 = task("C2-PROD-20261027-EC15-RV1", sig="tx")
d = store([orig(t5, note="Watched vs source: words match. Re-saved read with transcript-ok")])
r = run(d, [t5], read_of=lambda rv, ec: {"score": 70, "at": iso(3), "note": "By-eye. No US cues"})
check("R5 done claim checked against the saved read: re-asked", r["reask"] == [t5["rv_id"]], r)
check("R5 note names the missing transcript-ok", bool(r["cands"]) and "transcript-ok" in r["cands"][0]["note"], r["cands"])

# R6 failed with no note -> re-asked; the original is not offered again by the 12 h rearm (2 asks in all)
t6 = task("EC-DRAFT-CCCCCCCCCC-RV1", sig="read-tx")
d = store([orig(t6, state="failed")])
r = run(d, [t6])
check("R6 failed answer: re-asked", r["reask"] == [t6["rv_id"]], r)
WD.reconcile(d, [cand(t6)] + r["cands"], NOW, cfg)
check("R6 original not re-offered by the rearm", d["items"][WE.item_id("oneoff:" + t6["key"])]["state"] == "failed",
      d["items"][WE.item_id("oneoff:" + t6["key"])]["state"])

# R7 second miss: ask2 closed (done / failed), check still open -> listed for a person, never a third wake
for st in ("done", "failed"):
    t7 = task(f"EC-DRAFT-DDDDDDDD{st[:2].upper()}-RV1")
    o7 = {**orig(t7), "reask_key": "oneoff:" + t7["key"] + WD.REASK_SUFFIX, "reask_at": iso(3)}
    a7 = {**orig(t7, state=st, closed_h=1), "key": o7["reask_key"], "id": WE.item_id(o7["reask_key"])}
    d = store([o7, a7])
    r = run(d, [t7])
    a = d["items"][a7["id"]]
    rows = {x["rv_id"]: x for x in (d.get("analyst_reask") or {}).get("person_list") or []}
    check(f"R7 ask2 {st}: second miss, listed", t7["rv_id"] in r["second_miss"] and a.get("reask_final")
          and rows.get(t7["rv_id"], {}).get("cause") == "analyst_second_miss", (r, rows))
    check(f"R7 ask2 {st}: no third key", r["reask"] == [] and all(c["key"] == o7["reask_key"] for c in r["cands"]), r["cands"])
    WD.reconcile(d, [cand(t7)] + r["cands"], NOW + timedelta(days=1), cfg)
    WD._ctrlfix_rearm(d, NOW + timedelta(days=2))
    check(f"R7 ask2 {st}: never offered again", d["items"][a7["id"]]["state"] == st, d["items"][a7["id"]]["state"])
    r = run(d, [t7])
    check(f"R7 ask2 {st}: run twice still one row",
          [x["rv_id"] for x in d["analyst_reask"]["person_list"]].count(t7["rv_id"]) == 1 and not r["second_miss"], r)

# R8 ask2 acked 7 h with no result: the ack timeout fails it at once (no re-wake); the 24 h and no-answer rules leave it alone
t8 = task("EC-DRAFT-EEEEEEEEEE-RV1")
k8 = "oneoff:" + t8["key"] + WD.REASK_SUFFIX
a8 = {**orig(t8, state="acked", closed_h=7), "key": k8, "id": WE.item_id(k8), "done_at": None}
d = store([a8])
r = WD.ack_timeout(d, NOW, cfg, jobs=[], live=True)
check("R8 ack timeout: ask2 failed, not re-woken", d["items"][a8["id"]]["state"] == "failed" and a8["id"] not in r["rewake"], r)
a8b = {**a8, "state": "acked", "acked_at": iso(30), "id": "x2"}
a8c = {**a8, "state": "woken", "woken_at": iso(8), "acked_at": None, "id": "x3", "unconfirmed": False}
d = store([a8b, a8c])
WD._ctrlfix_rearm(d, NOW)
check("R8 24 h rule leaves ask2 alone", d["items"]["x2"]["state"] == "acked", d["items"]["x2"]["state"])
check("R8 no-answer rule leaves ask2 alone", d["items"]["x3"]["state"] == "woken", d["items"]["x3"]["state"])
# ask2 woken, never answered for 6 h = a miss too
t8d = task("EC-DRAFT-FFFFFFFFFF-RV1")
o8d = {**orig(t8d), "reask_key": "oneoff:" + t8d["key"] + WD.REASK_SUFFIX}
a8d = {**orig(t8d, state="woken"), "key": o8d["reask_key"], "id": WE.item_id(o8d["reask_key"]), "woken_at": iso(7), "last_ack": None}
d = store([o8d, a8d])
r = run(d, [t8d])
check("R8 ask2 woken 7 h, no answer: second miss", t8d["rv_id"] in r["second_miss"], r)

# R9 the bridge check: a job for this Reel started after the ask -> a person looks; job list unreadable -> no re-ask
t9 = task("EC-DRAFT-GGGGGGGGGG-RV1")
d = store([orig(t9)])
job = {"job_id": "job-20261128-camp0016-c5-gggg-rv1", "state": "running", "ec_ids": ["EC-DRAFT-GGGGGGGGGG"],
       "created_at": (NOW - timedelta(hours=1)).timestamp(), "started": True, "spent_usd": 0.0, "made_file": False}
r = run(d, [t9], jobs=[job])
check("R9 job started after the ask: person, no re-ask", r["reask"] == [] and t9["rv_id"] in r["job_running"], r)
old = {**job, "created_at": (NOW - timedelta(hours=40)).timestamp(), "state": "completed", "made_file": True}
r = run(store([orig(t9)]), [t9], jobs=[old])
check("R9 the job that made the Reel (older than the ask) does not block", r["reask"] == [t9["rv_id"]], r)
r = run(store([orig(t9)]), [t9], jobs=None)
check("R9 job list unreadable: no re-ask", r["reask"] == [] and r["no_job_list"], r)

# R10 caps: 5 a run, 10 a day (wake caps untouched)
ts = [task(f"EC-DRAFT-{n:010d}-RV1") for n in range(14)]
d = store([orig(t) for t in ts])
r = run(d, ts)
check("R10 per-run cap 5", len(r["reask"]) == WD.REASK["per_run"] == 5 and len(r["waits_cap"]) == 9, (len(r["reask"]), len(r["waits_cap"])))
for _ in range(4):
    r = run(d, ts)
n = sum(1 for i in d["items"].values() if i.get("reask_key"))
check("R10 per-day cap 10", n == WD.REASK["per_day"] == 10, n)
check("R10 wake caps untouched", WD.config()["caps"] == cfg["caps"])

# R11 off: the plan is computed, nothing changes, no candidate
d = store([orig(t1)])
r = run(d, [t1], live=False)
check("R11 off: plan says re-ask", r["reask"] == [t1["rv_id"]], r)
check("R11 off: nothing changed, no candidate", not r["cands"] and not d["items"][WE.item_id("oneoff:" + t1["key"])].get("reask_key"), r["cands"])

# R12 the check is met (one-off closed): no candidate -> reconcile closes the ask2; no person row
t12 = task("EC-DRAFT-HHHHHHHHHH-RV1", done=True)
o12 = {**orig(t12), "reask_key": "oneoff:" + t12["key"] + WD.REASK_SUFFIX}
a12 = {**orig(t12, state="ready"), "key": o12["reask_key"], "id": WE.item_id(o12["reask_key"]), "woken_at": None}
d = store([o12, a12])
r = run(d, [t12])
WD.reconcile(d, r["cands"], NOW, cfg)
check("R12 met: ask2 closed, nothing listed", d["items"][a12["id"]]["state"] in ("cancelled", "done")
      and not (d.get("analyst_reask") or {}).get("person_list"), (d["items"][a12["id"]]["state"], d.get("analyst_reask")))

# R13 other one-offs untouched (another bot, not a post-gate key)
tp = task("EC-DRAFT-IIIIIIIIII-RV1", bot="producer")
tq = task("EC-DRAFT-JJJJJJJJJJ-RV1", prefix="queue-drain-")
d = store([orig(tp), orig(tq)])
r = run(d, [tp, tq])
check("R13 not an Analyst post-gate item: untouched", r["reask"] == [] and not r["cands"], r)

# R14 the tick step reads the shared files (temp copies), tolerates missing / half-written ones
tmp = Path(tempfile.mkdtemp(prefix="reask1128-"))
WD.REASK_SWITCH, WD.ONEOFF_FILE, WD.AUTOPOST_FILE = tmp / "sw.json", tmp / "oneoff.json", tmp / "autopost.json"
d = store([orig(t1)])
rep = WD._reask_step(d, NOW, jobs=[], read_of=NOREAD)
check("R14 files missing: no candidates, no error", rep.get("cands") == [] and not rep.get("error"), rep)
WD.ONEOFF_FILE.write_text(json.dumps({"tasks": [t1]}))
WD.AUTOPOST_FILE.write_text('{"runs": [{"at": "' + iso(0.1) + '", "dry": false}]')   # half-written
rep = WD._reask_step(d, NOW, jobs=[], read_of=NOREAD)
check("R14 autopost half-written: waits (no re-ask)", rep.get("cands") == [] and not (rep.get("would") or {}).get("reask"), rep)
WD.AUTOPOST_FILE.write_text(json.dumps({"runs": [{"at": iso(0.1), "dry": False}]}))
rep = WD._reask_step(d, NOW, jobs=[], read_of=NOREAD)
check("R14 switch missing = off: plan only", rep.get("on") is False and (rep.get("would") or {}).get("reask") == 1 and rep.get("cands") == [], rep)
WD.REASK_SWITCH.write_text(json.dumps({"on": True}))
rep = WD._reask_step(d, NOW, jobs=[], read_of=NOREAD)
check("R14 switch on: one candidate", rep.get("on") is True and len(rep.get("cands") or []) == 1, rep)

print()
print("ALL OK" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
