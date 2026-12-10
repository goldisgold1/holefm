"""heistleft-1128 calendar side: a heist task the planner already put on a coming day shows there (timed) and NOT again as an all-day
event today; a task on no plan still shows all-day (ready to drag). Usage: python3 tests/test_heist_cal_spread_1128.py"""
import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import week_clock as WC  # noqa: E402
import day_shape as DS  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
T = date(2026, 11, 28)
heists = [{"id": "heist:2026-11-16:1", "title": "Start Stage A", "steps": [
    {"id": "aaa", "text": "Approve Stage A", "owner": "Vincent", "done": False, "day": "2026-11-16"},
    {"id": "bbb", "text": "Vivian photos", "owner": "Vincent", "done": False}]}]
planned = {"2026-11-30": [{"id": "x1", "kind": "task", "key": "wt:aaa", "start": "10:00", "end": "11:00"}]}
DS.calendar_blocks = lambda person, ds: planned.get(ds, []) if person == "Vincent" else []
out = WC.tag_events([], T, T, heists, {}, {"people": {}}, T)
ids = [e["id"] for e in out]
check("S1 a task planned on a coming day is not also an all-day event today", not any(":aaa" in i for i in ids), ids)
check("S2 a task on no plan still shows all-day today", any(i == "heisttask:Vincent:2026-11-28:bbb" for i in ids), ids)
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
