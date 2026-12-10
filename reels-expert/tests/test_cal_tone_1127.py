"""Vincent Nov 27: "i want task to be color coded, MIT task are red". Each planned block carries a tone the calendar colours by:
mit (red), meet (violet), plan (orange: the weekly review), routine (gray: workflow / check-in), task (blue). Usage: python tests/test_cal_tone_1127.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import calendar_board as CB  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


check("T1 a Top 3 focus block is mit", CB._tone({"id": "top-1", "shape": "top3", "top": 1}) == "mit")
check("T2 a Top 3 that is a task is still mit", CB._tone({"id": "t-1", "shape": "top3", "key": "pw:x"}) == "mit")
check("T3 a shared meeting is meet", CB._tone({"id": "w-accounts"}) == "meet" and CB._tone({"id": "x", "shape": "meet"}) == "meet")
check("T4 the daily workflow and the check-in are routine", CB._tone({"id": "flow", "shape": "flow"}) == "routine" and CB._tone({"id": "checkin"}) == "routine")
check("T5 the weekly review is plan", CB._tone({"id": "x-1", "note": "focus:review"}) == "plan")
check("T6 anything else is task", CB._tone({"id": "x-2", "title": "Replace 40 flagged creator handles"}) == "task")
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
