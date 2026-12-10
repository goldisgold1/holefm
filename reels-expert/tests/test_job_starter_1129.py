"""ap1129 JS: the server-side Reel job starter (core/job_starter.py) is DORMANT by default and, when switched on, starts a ready
batch item itself through a sender, inside every existing stop. Temp state and a FAKE sender only: the real bridge is never
called (the module's real sender is replaced by a tripwire that fails the test if anything reaches it).
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_job_starter_1129.py"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="js-")
os.environ["JOB_STARTER_STATE_DIR"] = TMP
import job_starter as JS  # noqa: E402

bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


def _tripwire(args):
    raise AssertionError("the REAL bridge sender was reached from a test")


JS.bridge_send = _tripwire
NOW = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
PID = "ig_zernio_aaaa"
PID2 = "ig_zernio_bbbb"


def draft(n, engine="alibaba/wan-3.0", pid=PID):
    return {"job_id": f"job-20261126-camp0015-c2-ec{n:02d}-rv1", "task_id": "holefm-plan-x", "human_owner": "Vincent",
            "workstream": "production", "marketing_test": "camp_0015", "account": "@acc", "cluster": "C2 · x",
            "brief_text": "b", "plan": {"budget": {"cap_usd": 20.0}, "route": {"mode": "direct_copy",
                                                                             "clips": [{"clip": 1, "engine": engine}]}},
            "deliverables": ["reel.mp4"], "reel_cards": [{"ec_id": f"EC-{n:02d}", "rv_id": f"EC-{n:02d}-RV1"}],
            "requested_via": "hole.fm job_draft (server draft from the card, Task 4.3)"}


def item(n, pid=PID, **kw):
    return {"key": f"batch:pb-2026-11-26:{pid}:C2:{n}", "bot": "producer", "event": "reel_job_ready", "kind": "reel_job",
            "account": "@acc", "test_id": "camp_0015", "cluster_id": "C2", "done": False, "held": None, "in_progress": False,
            "job_id": None, "ec_suggested": f"EC-{n:02d}", **kw}


def snap(n_items=3, **over):
    items = [item(i) for i in range(1, n_items + 1)]
    s = {"items": items, "drafts": {JS.item_id(i["key"]): {"complete": True, "missing": [], "args": draft(k + 1),
                                                           "ec_id": f"EC-{k + 1:02d}"} for k, i in enumerate(items)},
         "wake_items": {}, "jobs": [], "autoloop_on": True, "paid_pause": None,
         "models": {PID: "M1", PID2: "M2"}, "scope": {"M1": "auto", "M2": "auto"}, "model_ok": {}, "post_allowed": {},
         "post_cap": 4, "engine": {"live": False, "covers": {"M1": True}}, "measured_credits_today": 0.0,
         "account_keys": {PID: [PID, "@acc", "acc"], PID2: [PID2]}, "posts_today": {PID: 0, PID2: 0}}
    s.update(over)
    return s


def switch(**kw):
    p = Path(TMP) / "job_starter.json"
    if kw.get("_missing"):
        if p.exists():
            p.unlink()
        return
    p.write_text(json.dumps({"on": False, "daily_credit_limit": None, "max_running": 2, **kw}))


def reset_ledger():
    p = Path(TMP) / "job_starter_ledger.json"
    if p.exists():
        p.unlink()


class Fake:
    def __init__(self, fail=None):
        self.calls, self.fail, self.ledger_at_call = [], fail, []

    def __call__(self, args):
        self.ledger_at_call.append(json.loads((Path(TMP) / "job_starter_ledger.json").read_text()))
        self.calls.append(args)
        if self.fail:
            raise self.fail
        return {"job_id": args["job_id"], "state": "queued"}


def go(s, sender, dry=False):
    gathered = []

    def g(now):
        gathered.append(1)
        return s
    r = JS.run(dry=dry, sender=sender, gather=g, now=NOW)
    return r, gathered


def starts(decisions):
    return [d for d in decisions if d["action"] == "start"]


# 1 OFF = sends nothing (file missing, on false, on as a string)
for label, kw in (("missing file", {"_missing": True}), ("on false", {"on": False, "daily_credit_limit": 500}),
                  ("on 'true' string", {"on": "true", "daily_credit_limit": 500})):
    reset_ledger()
    switch(**kw)
    f = Fake()
    r, gathered = go(snap(), f)
    ok(f"off ({label}): nothing sent", f.calls == [] and r.get("refused") and r.get("sent") == [], str(r)[:200])
    ok(f"off ({label}): nothing read or written", gathered == [] and not (Path(TMP) / "job_starter_ledger.json").exists())

# 2 NO LIMIT = sends nothing
for lim in (None, 0, -5, "100", True):
    reset_ledger()
    switch(on=True, daily_credit_limit=lim)
    f = Fake()
    r, gathered = go(snap(), f)
    ok(f"no limit ({lim!r}): nothing sent", f.calls == [] and bool(r.get("refused")), str(r)[:200])

# 3 LIMIT REACHED = refuses (limit 62 = two jobs at 31; a third is refused)
reset_ledger()
switch(on=True, daily_credit_limit=2 * JS.EST_CREDITS_PER_JOB, max_running=10)
f = Fake()
r, _ = go(snap(3), f)
ok("limit: exactly 2 of 3 sent", len(f.calls) == 2, f"{len(f.calls)} sent")
third = [d for d in r["decisions"] if d["action"] == "skip"]
ok("limit: the third says credit limit", third and any("credit" in w for w in third[0]["why"]), str(third)[:300])
f2 = Fake()
r2, _ = go(snap(3), f2)
ok("limit: next run the same day sends nothing (ledger counts today's spend)", f2.calls == [], f"{len(f2.calls)}")
reset_ledger()
f3 = Fake()
r3, _ = go(snap(3, measured_credits_today=2 * JS.EST_CREDITS_PER_JOB - 1), f3)
ok("limit: measured credits already spent today count too", f3.calls == [], f"{len(f3.calls)}")
reset_ledger()
f4 = Fake()
r4, _ = go(snap(3, measured_credits_today=None), f4)
ok("limit: spend unreadable = nothing sent", f4.calls == [] , f"{len(f4.calls)}")

# 4 MAX RUNNING respected
reset_ledger()
switch(on=True, daily_credit_limit=10_000, max_running=2)
running = [{"job_id": "job-x", "state": "running", "workstream": "production", "image_job": False, "account": PID,
            "created_at": NOW.timestamp() - 86400 * 2, "updated_at": NOW.timestamp(), "ec_ids": ["EC-OLD"]}]
f = Fake()
r, _ = go(snap(3, jobs=running), f)
ok("max running 2 with 1 running: exactly 1 sent", len(f.calls) == 1, f"{len(f.calls)}")
reset_ledger()
old_block = [dict(running[0], state="blocked", updated_at=NOW.timestamp() - 3 * 86400)]
f = Fake()
r, _ = go(snap(3, jobs=old_block), f)
ok("a job blocked 24 h+ does not count as running", len(f.calls) == 2, f"{len(f.calls)}")
reset_ledger()
switch(on=True, daily_credit_limit=10_000, max_running=0)
f = Fake()
r, _ = go(snap(3), f)
ok("max running 0: nothing sent", f.calls == [], f"{len(f.calls)}")

# 5 SAME ITEM NEVER TWICE, incl. the uncertain case
reset_ledger()
switch(on=True, daily_credit_limit=10_000, max_running=10)
f = Fake()
go(snap(1), f)
ok("once: 1 sent", len(f.calls) == 1)
ok("key recorded BEFORE sending, marked uncertain",
   f.ledger_at_call and any(v.get("status") == "uncertain" for v in f.ledger_at_call[0]["items"].values()), str(f.ledger_at_call)[:300])
f = Fake()
r, _ = go(snap(1), f)
ok("twice: the second run sends nothing", f.calls == [] and any("already" in w for d in r["decisions"] for w in d["why"]),
   str(r["decisions"])[:300])
reset_ledger()
f = Fake(fail=TimeoutError("bridge did not answer"))
r, _ = go(snap(2), f)
led = json.loads((Path(TMP) / "job_starter_ledger.json").read_text())["items"]
ok("uncertain: a send that may have gone through stays uncertain", any(v["status"] == "uncertain" for v in led.values()), str(led)[:300])
ok("uncertain: the run stops at the first doubtful send", len(f.calls) == 1, f"{len(f.calls)}")
f = Fake()
r, _ = go(snap(2), f)
unc = [d for d in r["decisions"] if any("uncertain" in w for w in d["why"])]
ok("uncertain: never re-sent automatically", unc and all(c["job_id"] != unc[0]["job_id"] for c in f.calls), str(r["decisions"])[:300])


class Rejected(Exception):
    code = "bridge_rejected"


reset_ledger()
f = Fake(fail=Rejected("409: job id exists"))
r, _ = go(snap(1), f)
led = json.loads((Path(TMP) / "job_starter_ledger.json").read_text())["items"]
ok("a clear bridge refusal is recorded as refused", [v["status"] for v in led.values()] == ["refused"], str(led)[:200])
f = Fake()
go(snap(1), f)
ok("a refused item is not re-sent either", f.calls == [])

# 6 HELD / DONE / ACKED / ALREADY A JOB skipped
reset_ledger()
switch(on=True, daily_credit_limit=10_000, max_running=10)
s = snap(6)
s["items"][0]["held"] = "held by Vincent"
s["items"][1]["state_hint"] = "done"
s["items"][1]["done"] = True
s["items"][2]["state_hint"] = "acked"
s["items"][2]["in_progress"] = True
s["items"][3]["job_id"] = "job-already"
s["wake_items"] = {JS.item_id(s["items"][4]["key"]): {"state": "acked", "bot": "producer", "kind": "reel_job"}}
f = Fake()
r, _ = go(s, f)
sent_ec = [c["reel_cards"][0]["ec_id"] for c in f.calls]
ok("held/done/acked/has-job/Producer-acked skipped; only the 6th sent", sent_ec == ["EC-06"], str(sent_ec))
reset_ledger()
s = snap(2)
s["jobs"] = [{"job_id": draft(1)["job_id"], "state": "completed", "workstream": "production", "image_job": False,
              "account": "x", "created_at": 0, "updated_at": 0, "ec_ids": []},
             {"job_id": "job-other", "state": "failed", "workstream": "production", "image_job": False, "account": "x",
              "created_at": 0, "updated_at": 0, "ec_ids": ["EC-02"]}]
f = Fake()
go(s, f)
ok("a draft whose job id or card already has a bridge job is never sent", f.calls == [], str(f.calls)[:200])
reset_ledger()
s = snap(2)
s["items"][0]["state_hint"] = "queued"
s["items"][0]["next_day"] = True
s["drafts"][JS.item_id(s["items"][1]["key"])] = {"complete": False, "missing": ["preflight"], "args": None}
f = Fake()
go(s, f)
ok("not-ready (next day) and incomplete drafts skipped", f.calls == [])

# 7 MANUAL-MODE STAGE skipped (and unknown model)
reset_ledger()
f = Fake()
r, _ = go(snap(2, scope={"M1": "manual"}), f)
ok("production manual: nothing sent", f.calls == [] and all(any("manual" in w for w in d["why"]) for d in r["decisions"]),
   str(r["decisions"])[:300])
reset_ledger()
f = Fake()
go(snap(2, scope={"M1": "shadow"}), f)
ok("production shadow: nothing sent", f.calls == [])
reset_ledger()
f = Fake()
go(snap(2, models={}), f)
ok("account with no model: nothing sent", f.calls == [])

# 8 every other existing stop
for label, over in (("autoloop off", {"autoloop_on": False}), ("paid pause", {"paid_pause": "R4 cap"}),
                    ("bridge jobs unreadable", {"jobs": None}),
                    ("model isolation says no", {"model_ok": {f"batch:pb-2026-11-26:{PID}:C2:{i}": [False, "other model"] for i in (1, 2)}}),
                    ("posting paused for the account", {"post_allowed": {PID: [False, "paused by Elle"]}}),
                    ("posting cap unreadable", {"post_cap": None}),
                    ("engine rule live + Kling draft", {"engine": {"live": True, "covers": {"M1": True}}, "_kling": True})):
    reset_ledger()
    s = snap(2, **{k: v for k, v in over.items() if not k.startswith("_")})
    if over.get("_kling"):
        for d in s["drafts"].values():
            d["args"] = draft(int(d["ec_id"][-2:]), engine="kling-mcp:kling4_0")
    f = Fake()
    go(s, f)
    ok(f"stop: {label} = nothing sent", f.calls == [], f"{len(f.calls)}")
reset_ledger()
s = snap(2, engine={"live": True, "covers": {"M1": True}})
f = Fake()
go(s, f)
ok("engine rule live + Wan draft = sent", len(f.calls) == 2)
reset_ledger()
today = [{"job_id": f"job-t{i}", "state": "completed", "workstream": "production", "image_job": False, "account": "@acc",
          "created_at": NOW.timestamp() - 3600, "updated_at": NOW.timestamp(), "ec_ids": []} for i in range(3)]
f = Fake()
go(snap(3, jobs=today), f)   # making2-1202 SIM-3: the cap counts Reels posted or queued to post, not job starts
ok("posting cap counts posts: 3 jobs made today, none queued -> all 3 sent", len(f.calls) == 3, f"{len(f.calls)}")
reset_ledger()
f = Fake()
go(snap(3, posts_today={PID: 4}), f)
ok("posting cap 4 a day per account: 4 Reels queued to post today -> nothing sent", f.calls == [], f"{len(f.calls)}")

# 9 the payload is the server draft, unchanged in shape
reset_ledger()
f = Fake()
go(snap(1), f)
sent = f.calls[0] if f.calls else {}
d1 = draft(1)
ok("payload has exactly the draft's keys", set(sent) == set(d1), str(sorted(set(sent) ^ set(d1))))
ok("payload values equal the draft except requested_via",
   all(sent.get(k) == d1[k] for k in d1 if k != "requested_via") and "job_starter" in str(sent.get("requested_via")))

# 10 dry run writes nothing and sends nothing even when on
reset_ledger()
f = Fake()
r, _ = go(snap(2), f, dry=True)
ok("dry: plan shows 2 starts, nothing sent, no ledger", len(starts(r["decisions"])) == 2 and f.calls == []
   and not (Path(TMP) / "job_starter_ledger.json").exists())

# 11 live state. Dormant until launch1202 D07 (Dec 1 21:11 UTC, Vincent's Dec 2 delegation #9): switched on with a daily AND a
# monthly credit cap and run by reels-job-starter.timer only. Off = no limit needed, and nothing but that one timer may run it.
live = ROOT / "state" / "job_starter.json"
lsw = JS.switch(path=live)
if lsw["on"]:
    ok("live switch on = daily and monthly credit caps set", lsw["daily_credit_limit"] is not None
       and lsw.get("monthly_credit_limit") is not None, str(lsw))
else:
    ok("live switch off", lsw["on"] is False)
hits = subprocess.run(["grep", "-rl", "job_starter", "/etc/systemd/system", "/etc/cron.d", "/var/spool/cron"],
                      capture_output=True, text=True).stdout.split()
ok("only reels-job-starter.service/.timer run the starter", [h for h in hits if not h.endswith(("/reels-job-starter.service", "/reels-job-starter.timer"))] == [], str(hits))
src = (ROOT / "core" / "job_starter.py").read_text()
callers = subprocess.run(["grep", "-rl", "--include=*.py", "job_starter", str(ROOT / "core"), str(ROOT / "dashboard")],
                         capture_output=True, text=True).stdout.split()
# making2-1202 C-MK12: another module may import the starter only to READ its credit caps (credit_room); nothing else runs it.
import re  # noqa: E402
_IMP = re.compile(r"^\s*(import job_starter\b|from job_starter\b|import core\.job_starter\b|from core\.job_starter\b|from core import job_starter\b)", re.M)
_USE = re.compile(r"\b(?:JS|job_starter)\.(\w+)\s*\(")   # calls only (not the job_starter.json file name)
bad_callers = []
for c in callers:
    if c.endswith("/job_starter.py"):
        continue
    text = Path(c).read_text(encoding="utf-8", errors="replace")
    used = set(_USE.findall(text))
    if _IMP.search(text) and not used <= {"credit_room"}:
        bad_callers.append((c, sorted(used)))
ok("no existing loop runs the starter (importers read credit_room only)", bad_callers == [], str(bad_callers))

print("\n" + ("ALL OK" if not bad else f"{len(bad)} FAILED: {bad}"))
sys.exit(1 if bad else 0)
