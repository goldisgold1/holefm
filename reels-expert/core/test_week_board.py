"""Checks for core/week_board.py (run from the app root: python3 core/test_week_board.py). Read-only: day_planner's live lookups are stubbed,
so blocks_for never touches the board, the scorecard file or the network.
1. CADENCE matches day_planner.blocks_for (ids + minutes per person, each weekday and the 1st of the month).
2. Meeting times match day_planner.build's shared 14:30 afternoon timeline.
3. build() runs on the real state and returns both people, 7 days, meetings, a job and a study card."""
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import day_planner as DP  # noqa: E402
import week_board as WB  # noqa: E402

for name, val in {"_decisions": lambda o: [], "_handle_needs": lambda: ([], []), "_red": lambda now: [], "_volume": lambda: [],
                  "_setup": lambda: [], "_health_rows": lambda now: [], "_pixel_request": lambda: False, "_approvals_waiting": lambda: 0,
                  "_qc_posts": lambda d, n=3: [], "_items": lambda d, p=None: [], "_study": lambda h: None,
                  "ops_scorecard": lambda now=None, write=True: {"tiles": []}, "handle_health": lambda now=None, write=True: {"flagged": []}}.items():
    setattr(DP, name, val)

fails = 0


def check(ok, msg):
    global fails
    print(("PASS " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


now = datetime.now(timezone.utc)
for d in [date(2026, 11, 9 + i) for i in range(7)] + [date(2026, 12, 1)]:
    for person in WB.ROLES:
        real = {b["id"]: b["minutes"] for b in DP.blocks_for(person, d, now, {}) if b["id"].startswith(("w-", "m-"))}
        mine = {c["id"]: c["who"][person] for c in WB.CADENCE if person in c["who"]
                and (c["when"] == d.weekday() or (c["when"] == "first" and d.day == 1))}
        check(real == mine, f"{d} {d:%a} {person}: planner {real} == board {mine}")
    # times: day_planner.build's afternoon slots vs the board's
    raw = {p: DP.blocks_for(p, d, now, {}) for p in DP.PEOPLE}
    at, t = {}, datetime.strptime(DP.AFTERNOON, "%H:%M")
    for bid in DP.AFTERNOON_ORDER:
        mins = [b["minutes"] for bl in raw.values() for b in bl if b["id"] == bid]
        if mins:
            at[bid] = t.strftime("%H:%M")
            t = t + timedelta(minutes=max(mins))
    cad = WB._cadence_for(d)
    for p in cad:
        for b in cad[p]:
            if b["id"] in at:
                check(b["start"] == at[b["id"]], f"{d} {p} {b['id']} starts {b['start']} == planner {at[b['id']]}")
check(WB.AFTERNOON == DP.AFTERNOON and tuple(WB.AFTERNOON_ORDER) == tuple(DP.AFTERNOON_ORDER), "afternoon timeline constants match")

t0 = time.time()
v = WB.build()
dt = time.time() - t0
check(set(v["people"]) == {"Vincent", "Elle"}, "both people")
for p, me in v["people"].items():
    check(len(me["days"]) == 7, f"{p}: 7 days ({v['label']})")
    check(bool(me["meetings"]), f"{p}: {len(me['meetings'])} meetings, next = {(me['next'] or {}).get('title')} {(me['next'] or {}).get('date')}")
    check(len(me["role"]["daily"]) == 5 and me["role"]["weekly"], f"{p}: job has daily {len(me['role']['daily'])}, weekly {len(me['role']['weekly'])}, monthly {len(me['role']['monthly'])}")
    check(bool(me["study"]["card"]), f"{p}: study today = {(me['study']['card'] or {}).get('id')} {(me['study']['card'] or {}).get('name')}")
check(dt < 2.0, f"build took {dt:.2f}s (< 2 s)")
print(f"---- {fails} failed")
sys.exit(1 if fails else 0)
