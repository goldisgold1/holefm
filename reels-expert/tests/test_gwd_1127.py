"""GWD (Vincent Nov 27: "rename it to GWD (get work done) it push the task hierarchy and push it our current time schedule with a 2 hours
deepwork fill then 1 hours break then 2 hours deepwork then 1 hour break until its done"). Usage: python tests/test_gwd_1127.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import gwd as G  # noqa: E402
except ImportError as exc:
    print("FAIL G0 core/gwd.py exists", repr(exc)); sys.exit(1)

H = lambda s: int(s[:2]) * 60 + int(s[3:])
# order: his 3 first, then the workflow, then the rest by priority / time; ticked and meetings never move
blocks = [
    {"id": "x-late", "title": "Replace handles", "minutes": 30, "prio": 1.5, "start": "14:45", "end": "15:15"},
    {"id": "flow", "shape": "flow", "title": "Daily workflow", "minutes": 45, "start": "09:00", "end": "09:45"},
    {"id": "top-2", "shape": "top3", "top": 2, "title": "Add creators", "minutes": 60, "start": "16:30", "end": "17:30"},
    {"id": "top-1", "shape": "top3", "top": 1, "title": "Reads back", "minutes": 60, "start": "09:45", "end": "10:45"},
    {"id": "w-accounts", "title": "Accounts with Elle", "minutes": 30, "start": "15:15", "end": "15:45"},
    {"id": "done-1", "title": "Already done", "minutes": 30, "start": "08:00", "end": "08:30"},
    {"id": "x-big", "title": "Big task", "minutes": 90, "prio": 2, "start": "11:00", "end": "12:30"},
]
order = [b["id"] for b in G.ordered(blocks, done={"done-1"})]
check("G1 hierarchy: his 3 (by number), then the workflow, then the rest; ticked and meetings are not moved",
      order == ["top-1", "top-2", "flow", "x-late", "x-big"], order)
tasks = [{"id": "a", "minutes": 60}, {"id": "b", "minutes": 60}, {"id": "c", "minutes": 45}, {"id": "d", "minutes": 90}]
placed, left = G.pack(tasks, busy=[], now_min=H("10:02"), bed_min=H("20:00"))
check("G2 starts now (rounded up to 5 min), fills 2 h of deep work, then 1 h break, then the next 2 h",
      placed["a"] == (H("10:05"), H("11:05")) and placed["b"] == (H("11:05"), H("12:05")) and placed["c"] == (H("13:05"), H("13:50"))
      and placed["d"] == (H("16:05"), H("17:35")) and not left, (placed, left))   # d (90 min) does not fit what is left of block 2: next block, never past 2 h
placed, left = G.pack([{"id": "a", "minutes": 60}, {"id": "b", "minutes": 60}], busy=[(H("10:30"), H("11:00"))], now_min=H("10:00"), bed_min=H("20:00"))
check("G3 a meeting inside deep work is worked around", placed["a"] == (H("11:00"), H("12:00")) and placed["b"] == (H("13:00"), H("14:00")), placed)
placed, left = G.pack([{"id": "a", "minutes": 60}, {"id": "b", "minutes": 60}], busy=[], now_min=H("18:40"), bed_min=H("20:00"))
check("G4 nothing past bedtime: what does not fit is left (moves on by itself)", "a" in placed and left == ["b"], (placed, left))
placed, left = G.pack([{"id": "a", "minutes": 200}], busy=[], now_min=H("09:00"), bed_min=H("20:00"))
check("G5 a task longer than 2 h takes one full 2-h block", placed["a"] == (H("09:00"), H("11:00")), placed)
new = G.mit_blocks(["Get the reads back with Elle: no test can be judged", "Add creators on Sourcing + approve good source Reels (Sources is the tightest step)"],
                   [{"id": "x", "title": "Add creators on Sourcing + approve good source Reels (Sources is the tightest step)"}])
check("G6 a MIT with no block today gets a 60-min Top 3 block (in slot order); one that has a block gets none",
      [(b["title"][:12], b["minutes"], b["shape"], b["top"]) for b in new] == [("Get the read", 60, "top3", 1)], new)
order = [b["id"] for b in G.ordered(new + blocks, done={"done-1"})]
check("G7 the new MIT block goes first in GWD", order[0] == new[0]["id"], order)
# gwd-1127c (Vincent: "It should prioritize mits first then push any task to tmr")
mits, rest = G.split(G.ordered(blocks, done={"done-1"}))
check("G8 GWD places only his 3; every other open task goes to tomorrow", [b["id"] for b in mits] == ["top-1", "top-2"] and [b["id"] for b in rest] == ["flow", "x-late", "x-big"], (mits, rest))
placed, left = G.pack([{"id": "m1", "minutes": 60, "shrink": 30}], busy=[(H("16:00"), H("17:00"))], now_min=H("15:20"), bed_min=H("20:00"))
check("G9 a pick shrinks to 30 min to get in before a fixed block", placed.get("m1") == (H("15:20"), H("16:00")), placed)
placed, left = G.pack([{"id": "m1", "minutes": 60, "shrink": 30}], busy=[(H("16:00"), H("17:00"))], now_min=H("15:40"), bed_min=H("16:30"))
check("G10 under 30 min free before bedtime: the pick waits for tomorrow", left == ["m1"], (placed, left))
# gwd-1127d (Vincent: "it suppose to move mits first to the current time ... the habits always come last")
placed, left = G.pack([{"id": "m1", "minutes": 60, "shrink": 30}], busy=[], now_min=H("16:32"), bed_min=H("20:00"))
check("G11 his #1 starts at the current time (habits never block it)", placed["m1"] == (H("16:35"), H("17:35")), placed)
spots = G.after([{"id": "review", "minutes": 30}, {"id": "habit:jkd", "minutes": 60}], busy=[(H("16:35"), H("17:35")), (H("18:30"), H("18:35"))],
                start_min=H("16:35"), bed_min=H("20:00"))
check("G12 what the 3 pushed aside (the review, then habits) goes into the next free time today, in order",
      spots == {"review": (H("17:35"), H("18:05")), "habit:jkd": (H("18:35"), H("19:35"))}, spots)
spots = G.after([{"id": "habit:x", "minutes": 60}], busy=[], start_min=H("19:30"), bed_min=H("20:00"))
check("G13 a habit with no room before bedtime is not squeezed in", spots == {}, spots)
check("G14 workout and sleep are protected (they block like a meeting); the small habits are not",
      G.protected("Workout") and G.protected("Sleep Early") and not G.protected("wind down") and not G.protected("Last meal by 17:30") and not G.protected("Get Water for the day"))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
