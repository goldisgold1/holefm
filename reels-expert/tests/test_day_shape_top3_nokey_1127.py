"""Vincent Nov 27: "why the task isnt auto schedule but show in all day". The shaped day (Top 3 as 60-min focus blocks) crashed in
to_blocks on a Top 3 MIT with no task behind it (KeyError 'key'), so the planner fell back to the old build and the MITs only showed as
all-day reminders. Usage: python tests/test_day_shape_top3_nokey_1127.py"""
import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import day_shape as DS  # noqa: E402

fails = []
rec = {"date": "2026-11-27", "work": True, "blocks": [
    {"id": "top-1", "kind": "top3", "top": 1, "title": "Get the reads back with Elle", "start": "09:45", "end": "10:45", "minutes": 60, "source": "COS"},
    {"id": "t-1", "kind": "top3", "top": 2, "title": "Replace 40 flagged creator handles", "start": "16:30", "end": "17:30", "minutes": 60,
     "key": "pw:w-cleanup:2026-11-27", "source": "COS"}]}
try:
    out = DS.to_blocks("Vincent", date(2026, 11, 27), rec, [], {"minutes": 0, "steps": []})
    ok = [(b.get("id"), b.get("start"), b.get("shape")) for b in out] == [("top-1", "09:45", "top3"), ("t-1", "16:30", "top3")]
    print(("OK   " if ok else "FAIL ") + "T1 a Top 3 MIT with no task behind it becomes a timed focus block (no crash)", "" if ok else out)
    if not ok:
        fails.append("T1")
except Exception as exc:  # noqa: BLE001
    print("FAIL T1 to_blocks crashed:", repr(exc)); fails.append("T1")
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
