"""Vincent Nov 27: "how task on my calendar fall into all day instead of being schedule to a time everyday". Once a MIT has its own
timed block in the day's plan, the calendar must not ALSO show it as an all-day "MIT:" reminder. Usage: python tests/test_cal_mit_slot_1127.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import calendar_board as CB  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


blocks = [{"title": "Get the reads back with Elle: no test can be judged until the Pixel reads return", "at": "09:45"},
          {"title": "Daily workflow", "at": "09:00"}]
check("C1 a MIT with a timed block of the same words has a slot", CB._mit_has_slot("Get the reads back with Elle: no test can be judged until the Pixel reads return", blocks))
check("C2 small differences (case, carried note) still match", CB._mit_has_slot("get the reads back with Elle: no test can be judged until the pixel reads return (carried 1 day)", blocks))
check("C3 a MIT with no block keeps its all-day reminder", not CB._mit_has_slot("Add creators on Sourcing + approve good source Reels", blocks))
check("C4 no plan for the day -> keeps the reminder", not CB._mit_has_slot("Get the reads back with Elle", []))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
