"""upbank-1125 Task 0.3: clear_loop re-arms itself 24 h after a stall stop and knows "nothing readable" (stubs, no live file).
 C1 stopped 25 h ago + Reels waiting with facts -> one Analyst wake, stopped cleared, fresh set, rearmed True
 C2 stopped 2 h ago -> no wake
 C3 Reels waiting but none has facts -> no_facts, no wake, stalls unchanged, no Coder wake
 C4 two re-arms inside 24 h are impossible (stopped again after a re-arm: a call inside the window returns stopped)
 C5 the re-arm wake is fresh (stalls 0); two dead wakes after it stop the loop again (Coder woken)
Usage: python tests/test_clear_rearm_1125.py [core_dir]
"""
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import source_video_fit as F  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


store = {"records": {"r1": {"complete": True, "judged_at": "2026-11-18T19:58:19Z"}}, "clear_loop": {}}
F.load = lambda: store
F._write = lambda d: store.update(d)


class L:
    def __enter__(self): return self
    def __exit__(self, *a): return False


F._StoreLock = L
F.is_grok = lambda r: True
F._close_old_clear_wakes = lambda *a, **k: 0
F.clear_note = lambda n: f"{n} waiting"
woke = []
W = lambda key, bot, ref, acc, note, dry: woke.append((bot, key)) or True  # noqa: E731
F.todo = lambda *a, **k: [{"content_id": "ig:A1", "status": "unreviewed"}, {"content_id": "ig:A2", "status": "unreviewed"}]
HAS = {"A1"}
F.facts_for = lambda code: ({"what_happened": "x"} if code in HAS else None)
NOW = 2_000_000_000.0
F._now = lambda: iso(NOW_[0])
NOW_ = [NOW]


def setstop(hours_ago, **extra):
    store["clear_loop"] = {"n": 6, "at_ts": NOW - hours_ago * 3600 - 60, "reads": 1, "last": "2026-11-18T19:58:19Z", "stalls": 2,
                           "stopped": iso(NOW - hours_ago * 3600), **extra}


check("C0 CLEAR_REARM_H is 24", getattr(F, "CLEAR_REARM_H", None) == 24, getattr(F, "CLEAR_REARM_H", None))
setstop(25)
woke.clear()
r = F.clear_loop(now=NOW, wake=W)
cl = store["clear_loop"]
check("C1 stopped 25 h ago -> one Analyst wake", [b for b, _ in woke] == ["analyst"], (r, woke))
check("C1 stopped cleared, fresh set, rearmed", not cl.get("stopped") and r.get("rearmed") is True and cl.get("rearmed_at"), (r, cl))
setstop(2)
woke.clear()
r = F.clear_loop(now=NOW, wake=W)
check("C2 stopped 2 h ago -> no wake, returns stopped", woke == [] and r.get("stopped"), (r, woke))
setstop(25)
HAS.clear()
woke.clear()
r = F.clear_loop(now=NOW, wake=W)
check("C3 nothing readable -> no_facts, no wake (no Coder either)", r.get("no_facts") is True and woke == [], (r, woke))
check("C3 stalls unchanged and still stopped", store["clear_loop"].get("stalls") == 2 and store["clear_loop"].get("stopped"),
      store["clear_loop"])
store["clear_loop"] = {"n": 1, "at_ts": NOW - 3600, "reads": 1, "last": "2026-11-18T19:58:19Z", "stalls": 1}
woke.clear()
r = F.clear_loop(now=NOW, wake=W)
check("C3b running loop, nothing readable -> no wake, stalls not moved", woke == [] and r.get("no_facts") and store["clear_loop"]["stalls"] == 1,
      (r, woke, store["clear_loop"]))
HAS.add("A1")
# C4: re-armed 3 h ago, stopped again 1 h ago (stopped 'long ago' cannot be faked: rearmed_at guards)
setstop(30, rearmed_at=iso(NOW - 3 * 3600))
woke.clear()
r = F.clear_loop(now=NOW, wake=W)
check("C4 a second re-arm inside 24 h of the first is refused", woke == [] and r.get("stopped"), (r, woke))
# C5: the re-arm wake is "fresh" (stalls 0); two more wakes with no read stop the loop again and wake the Coder (protection kept)
setstop(25)
woke.clear()
r0 = F.clear_loop(now=NOW, wake=W)
r1 = F.clear_loop(now=NOW + F.CLEAR_EVERY_MIN * 60 + 5, wake=W)
r2 = F.clear_loop(now=NOW + 2 * (F.CLEAR_EVERY_MIN * 60 + 5), wake=W)
check("C5 re-arm wake stalls 0, next 1, then stalled with a Coder wake", r0.get("stalls") == 0 and r1.get("stalls") == 1
      and r2.get("stalled") == 2 and [b for b, _ in woke] == ["analyst", "analyst", "coder"], (r0, r1, r2, woke))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
