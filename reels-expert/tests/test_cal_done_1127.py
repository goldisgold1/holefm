"""Vincent Nov 27: "if its done its cross off and is in the calendar when it was done". The calendar reads the day planner ticks:
a ticked block is done (Weekday crosses it out) and keeps its time. Usage: python tests/test_cal_done_1127.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import calendar_board as CB  # noqa: E402
ok = CB._block_done({"id": "source"}, {"source": True}) is True and CB._block_done({"id": "decide"}, {"source": True}) is False \
     and CB._block_done({"id": "x", "done": True}, {}) is True and CB._block_done({"id": "flow"}, {"flow": False}) is False
print(("OK   " if ok else "FAIL ") + "D1 a ticked block is done on the calendar; an unticked one is not")
print("ALL PASS" if ok else "1 FAILED"); sys.exit(0 if ok else 1)
