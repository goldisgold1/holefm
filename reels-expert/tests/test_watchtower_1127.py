"""watchtower-1127 (Vincent 2026-11-27 "Yes, fix all"): two watch-tower faults that hid stalls.
FIX 1  blocked work was recorded as done: reconcile() closed a woken item that left its detector as done even when the bot
       answered skipped / failed or wrote "Blocked"; ack() took state done whatever the note said. Now both are stored as
       failed (the open state stuck_watch shows as "bot answered failed" and the Doctor reads), with the note and the owner kept.
FIX 2  the Doctor named "parked by the producer" for notes about a missing task id or a missing / wrong Reel version id; the
       caption-gate re-check is a source-file check and says so.
Stubs only, nothing live is written. Run: python3 tests/test_watchtower_1127.py"""
import contextlib
import copy
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

os.environ["DOCTOR_STATE_DIR"] = tempfile.mkdtemp(prefix="wt1127_")
sys.path.insert(0, "/home/admin/reels-expert/core")
import wake_dispatch as WD  # noqa: E402
import doctor as DR  # noqa: E402

bad = 0
def case(n, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:400])

NOW = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
OLD = WD._iso(NOW - timedelta(hours=8))
CFG = WD.config()

def item(i, state="acked", la=None, bot="producer"):
    it = {"id": i, "key": f"k:{i}", "bot": bot, "event": "reel_job_ready", "kind": "reel_job_ready", "state": state, "woken_at": OLD,
          "acked_at": OLD, "created_at": OLD, "attempts": 1, "gone_means": "done", "wake_id": "W1"}
    if la:
        it["last_ack"] = {"at": OLD, "state": la[0], "note": la[1], "by": bot}
    return it

# ---- FIX 1a: reconcile, item left its detector after the wake
D = {"items": {"ok": item("ok", "acked", ("acked", "Drafting the job now")),
               "sk": item("sk", "skipped", ("skipped", "Waiting items lack task ids")),
               "fl": item("fl", "failed", ("failed", "attach refused")),
               "bl": item("bl", "acked", ("acked", "Blocked, no worker spawned. bridge_draft_job needs a HoleOS task_id")),
               "nd": item("nd", "acked", ("acked", "Not done. Finished jobs need RV id + https link to attach")),
               "nm": item("nm", "acked", ("acked", "No Reel made, no worker started.")),
               "wk": item("wk", "woken")},
     "episodes": {}, "bots": {}, "wakes": {}}
rep = WD.reconcile(D, [], NOW, CFG)
I = D["items"]
case("healthy: acked item that left its detector is done", I["ok"]["state"] == "done", I["ok"])
case("healthy: woken item with no answer that left its detector is done", I["wk"]["state"] == "done", I["wk"])
for k in ("sk", "fl", "bl", "nd", "nm"):
    case(f"blocked ({k}): not done, kept open as failed with note + owner", I[k]["state"] == "failed" and I[k]["bot"] == "producer"
         and I[k].get("last_ack", {}).get("note") and "blocked" in str(I[k].get("why")).lower(), I[k])
case("report counts the blocked ones", rep.get("blocked") == 5, rep)
# a second reconcile keeps them open (no flip to done), no re-wake while off the detector
rep2 = WD.reconcile(D, [], NOW + timedelta(hours=1), CFG)
case("blocked stays failed on the next reconcile", all(I[k]["state"] == "failed" for k in ("sk", "fl", "bl", "nd", "nm")), [I[k]["state"] for k in I])
case("no ready / re-wake for blocked items off the detector", not any(I[k]["state"] == "ready" for k in I), [I[k]["state"] for k in I])
# after the keep window a blocked item is closed unfinished (cancelled), never done
WD.reconcile(D, [], NOW + timedelta(days=8), CFG)
case("blocked item past the keep window is cancelled, not done", I["bl"]["state"] == "cancelled", I["bl"])
# back on its detector: offered again through the normal rearm cap
D2 = {"items": {"x": item("x", "acked", ("skipped", "Blocked: no task id"))}, "episodes": {}, "bots": {}, "wakes": {}}
D2["items"]["x"]["key"] = "k:x"
WD.reconcile(D2, [], NOW, CFG)
iid = list(D2["items"])[0]
case("blocked item gets a rearm time", D2["items"][iid].get("rearm_at"), D2["items"][iid])

# ---- FIX 1b: ack(state=done) with a blocked note
S = {"wakes": {"W1": {"bot": "producer", "item_ids": ["a", "b", "c"]}},
     "items": {"a": item("a", "woken"), "b": item("b", "woken"), "c": item("c", "woken")}, "bots": {}, "events": []}
@contextlib.contextmanager
def fake_lock():
    yield S
WD._locked = fake_lock
WD._event = lambda *a, **k: None
WD.ack("W1", ["a"], "done", "producer", note="Blocked: copy cards carry no HoleOS task id")
WD.ack("W1", ["b"], "done", "producer", note="Not done. Needs RV id to attach")
WD.ack("W1", ["c"], "done", "producer", note="Posted 3 Reels, all live")
case("ack done + Blocked note -> stored as failed (blocked)", S["items"]["a"]["state"] == "failed" and "blocked" in S["items"]["a"]["why"].lower(), S["items"]["a"])
case("ack done + Not done note -> stored as failed (blocked)", S["items"]["b"]["state"] == "failed", S["items"]["b"])
case("healthy: ack done + real done note -> done", S["items"]["c"]["state"] == "done", S["items"]["c"])
case("blocked ack keeps the bot note", S["items"]["a"]["last_ack"]["note"].startswith("Blocked"), S["items"]["a"])
case("note helper: unblocked / fixed notes are not blocked", not getattr(WD, "note_blocked", bool)("Unblocked now, posted") and not getattr(WD, "note_blocked", bool)("Fixed: the post that was blocked is live"), "")

# ---- FIX 2: Doctor causes
c = DR.classify("Blocked, no worker spawned. bridge_draft_job needs a HoleOS task_id; copy cards carry none")
case("task id note -> its own cause, owner Strategist", c and c["id"] == "no_task_id" and c["owner"] == "strategist", c)
c = DR.classify("C5 Dg* cards still have no task id, so nothing to draft")
case("no task id (plain) -> same cause", c and c["id"] == "no_task_id", c)
c = DR.classify("Not done. Finished jobs need RV id + https link to attach")
case("RV id / attach note -> its own cause, owner code", c and c["id"] == "rv_attach" and c["owner"] == "code", c)
c = DR.classify("attach refused: RV3 does not belong to this EC")
case("does not belong to this EC -> rv cause", c and c["id"] == "rv_attach", c)
c = DR.classify("No worker started.")
case("unrelated note still falls through", c is None, c)
import re as _re
for cc in DR.CAUSES:
    if cc["id"] in ("no_task_id", "rv_attach"):
        txt = cc["label"] + " " + cc["fix"]
        case(f"plain words on screen ({cc["id"]})", not _re.search(r"\b(EC|RV|task_id|HoleOS)\b", txt), txt)
cg = [x for x in DR.CAUSES if x["id"] == "caption_gate"][0]
case("caption re-check is marked as a source check", "source" in str(cg.get("recheck_note", "")).lower(), cg)

print("ALL PASS" if not bad else f"{bad} FAIL")
sys.exit(1 if bad else 0)
