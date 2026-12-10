"""Vincent Nov 27: "make it a button on the calendar so i can start my day late". Start late = today's work hours start now (the
earlier part is cut), meetings / check-in / his sources slot stay, then today is re-timed by the planner's own path (same blocks and
ticks, his 3 first, what no longer fits spreads to the next days). Usage: python tests/test_late_start_1127.py"""
import os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import late_start as LS  # noqa: E402
except ImportError as exc:
    print("FAIL L0 core/late_start.py exists", repr(exc)); sys.exit(1)

W = [["09:00", "11:30"], ["16:30", "18:30"]]
check("L1 a window that started is cut to now (rounded up to 5 min)", LS.clip(W, 10 * 60 + 2) == [["10:05", "11:30"], ["16:30", "18:30"]], LS.clip(W, 602))
check("L2 a window already over is dropped", LS.clip(W, 12 * 60) == [["16:30", "18:30"]], LS.clip(W, 720))
check("L3 a stub under 15 min is dropped", LS.clip(W, 11 * 60 + 20) == [["16:30", "18:30"]], LS.clip(W, 680))
check("L4 nothing left after the last window", LS.clip(W, 19 * 60) == [], LS.clip(W, 1140))
saved, replans = [], []
LS.TIMES_HOOK = lambda person, day: {"windows": W, "checkin": "18:30", "meetings": "14:30", "sources": "07:50"}
LS.STORE_HOOK = lambda person, day, rec, by: saved.append((person, day, rec, by))
LS.REPLAN_HOOK = lambda now: replans.append(now) or "today's plan re-timed"
now = datetime(2026, 11, 27, 3, 2, tzinfo=timezone.utc)   # 10:02 ICT
r = LS.start_late("Vincent", now)
check("L5 start late saves today's hours from now and keeps meetings, check-in and his sources slot",
      r["ok"] and saved and saved[0][2]["windows"] == [["10:05", "11:30"], ["16:30", "18:30"]] and saved[0][2].get("meetings") == "14:30"
      and saved[0][2].get("checkin") == "18:30" and saved[0][2].get("sources") == "07:50" and saved[0][1] == "2026-11-27", (r, saved))
check("L6 then today is re-timed once by the planner's own path", len(replans) == 1 and "re-timed" in r["replan"], (replans, r))
check("L7 it says what happened in one line", "10:05" in r["line"], r)
saved.clear(); replans.clear()
r = LS.start_late("Vincent", datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc))   # 19:00 ICT
check("L8 after the last work hour: nothing is saved or re-planned, it says so", not r["ok"] and not saved and not replans and r["line"], r)
try:
    LS.start_late("Mallory", now); bad = False
except PermissionError:
    bad = True
check("L9 only Vincent or Elle", bad)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
