"""allday-1122 (Vincent Nov 22: "the all day task i cant move them"): an all-day heist task dragged to another day in Weekday moves
the Week Board task to that day (no time); dropped back on its own day it stays an all-day task there."""
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import week_clock as WC  # noqa: E402
import week_targets as WT  # noqa: E402

fails = 0


def check(n, c, got=None):
    global fails
    print(("ok  " if c else "FAIL"), n, "" if c or got is None else str(got)[:400])
    fails += 0 if c else 1


tmp = Path(tempfile.mkdtemp())
WC.STATE, WC.FILE, WC.LOCKF = tmp, tmp / "week_clock.json", tmp / ".lock"
WC._MEMO.update(m=None, d=None)
WC.sync_plan = lambda person, day, restore=None: []


class FakeCB:
    @staticmethod
    def _json_file(p, d):
        return {"days": {}}


WC._cb = lambda: FakeCB
WC._today = lambda: date(2026, 11, 22)
SAVES = []
WT.save = lambda person, body, today=None: SAVES.append((person, body)) or {"ok": True}
# all-day = local midnight to next midnight (Weekday sends ISO in UTC; ICT is +7)
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": "heisttask:Vincent:2026-11-24:ab12cd", "allDay": True,
                                                     "start": "2026-11-25T17:00:00.000Z", "end": "2026-11-26T17:00:00.000Z"}, "Vincent")
check("an all-day heist task dragged to another day is saved (200)", code == 200, (res, code))
check("... the Week Board task gets the new day and no time", SAVES == [("Vincent", {"op": "edit", "id": "ab12cd", "day": "2026-11-26", "time": ""})], SAVES)
SAVES.clear()
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": "heisttask:Vincent:2026-11-24:ab12cd", "allDay": True,
                                                     "start": "2026-11-23T17:00:00.000Z", "end": "2026-11-24T17:00:00.000Z"}, "Vincent")
check("dropped back on its own day: stays, no Week Board write", code == 200 and SAVES == [], (res, code, SAVES))
res, code = WC.api("POST", "/api/weekclock/v1", {}, {"op": "event_move", "id": "heisttask:Elle:2026-11-24:ab12cd", "allDay": True,
                                                     "start": "2026-11-25T17:00:00.000Z", "end": "2026-11-26T17:00:00.000Z"}, "Vincent")
check("another person's task is still refused", code == 403, (res, code))
sys.exit(1 if fails else 0)
