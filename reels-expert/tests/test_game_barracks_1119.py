"""barracks-1119: Elle's per-account Barracks list (stage, day in stage, next step, owner) on the COO board."""
import sys
from datetime import datetime, timezone
sys.path.insert(0, "core")
import game_events as GE

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


NOW = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
ACCTS = [
    {"profile_id": "a1", "handle": "@prod", "state": "production", "production_clusters": 2, "last_test": "t1", "launch_missing": []},
    {"profile_id": "a2", "handle": "@sa", "state": "stage_a", "stage_a_cluster": "C1", "stage_a_test": "t2", "last_test": "t2", "launch_missing": []},
    {"profile_id": "a3", "handle": "@new", "state": "not_started", "launch_missing": ["Posting schedule and read ages declared", "x", "y"]},
    {"profile_id": "a4", "handle": "@gone", "state": "archived"},
    {"profile_id": "a5", "handle": "@q", "state": "qualified", "last_test": "t5", "launch_missing": []},
]
TESTS = [{"id": "t1", "created": "2026-11-12T12:00:00Z"}, {"id": "t2", "created": "2026-11-17T00:00:00Z"},
         {"id": "t5", "created": "2026-11-18T12:00:00"}]

rows = GE.build_barracks(ACCTS, TESTS, NOW)
by = {r["handle"]: r for r in rows}
check("archived accounts are left out", "@gone" not in by and len(rows) == 4)
check("setup account: Elle finishes setup, red, says how many left", by["@new"]["owner"] == "Elle" and by["@new"]["state"] == "red"
      and "3 left" in by["@new"]["next"])
check("Stage A account names its vertical (never its code) and the day in stage", "Stage A on" in by["@sa"]["next"] and "C1" not in by["@sa"]["next"] and by["@sa"]["day"] == 3)
check("Production account: day from its last test", by["@prod"]["day"] == 8 and by["@prod"]["stage"] == "Production")
check("qualified account waits on Vincent's Stage A pick (gold)", by["@q"]["owner"] == "Vincent" and by["@q"]["state"] == "gold")
check("red rows first", rows[0]["handle"] == "@new")
check("no accounts -> empty list, never invented", GE.build_barracks(None, [], NOW) == [])
check("a test date with no timezone still gives a day", by["@q"]["day"] == 2)
sys.exit(1 if fails else 0)
