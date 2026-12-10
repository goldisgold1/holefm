"""The 06:30 planner keeps Workout and sleep free (Vincent Nov 27). Usage: python tests/test_habit_hold_1127.py"""
import os, sys
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import day_shape as DS  # noqa: E402
hab = [{"id": "w", "title": "Workout", "start": "16:00", "minutes": 60, "days": [0, 1, 2, 3, 4, 5]},
       {"id": "s", "title": "Sleep Early", "start": "20:00", "minutes": 10, "days": list(range(7))},
       {"id": "x", "title": "wind down", "start": "19:30", "minutes": 30, "days": list(range(7))},
       {"id": "o", "title": "Workout", "start": "06:00", "minutes": 60, "days": [0], "off": True}]
sat, sun = date(2026, 11, 28), date(2026, 11, 29)
ok1 = DS.habit_holds(hab, sat, {}, {}) == [(960, 1020), (1200, 1210)]
ok2 = DS.habit_holds(hab, sun, {}, {}) == [(1200, 1210)]
ok3 = DS.habit_holds(hab, sat, {}, {"2026-11-28": ["habit:w"]}) == [(1200, 1210)]
ok4 = DS.habit_holds(hab, sat, {"habit:w": ("17:00", "18:00")}, {}) == [(1020, 1080), (1200, 1210)]
for n, ok in (("H1 workout + sleep are held on their days; small habits and switched-off ones are not", ok1),
              ("H2 no workout on Sunday", ok2), ("H3 a habit GWD skipped today is not held", ok3), ("H4 an own move of the workout is held where it was moved", ok4)):
    print(("OK   " if ok else "FAIL ") + n)
bad = not all((ok1, ok2, ok3, ok4))
print("ALL PASS" if not bad else "FAILED"); sys.exit(1 if bad else 0)
