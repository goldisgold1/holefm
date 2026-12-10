"""Coder 2026-11-16: the COS Friday plan wake item stays planned from Friday 15:00 NY through Saturday, keyed on Friday."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
from datetime import datetime
from zoneinfo import ZoneInfo
import wake_events as WE
NY = ZoneInfo("America/New_York")
def keys(t):
    WE._ny_now = lambda snap, t=t: t
    return [r.get("key") or r.get("ref") for r in WE.det_cos_routines({}) if "friday_plan" in str(r.get("key") or r.get("ref"))]
checks = {
    "Fri 14:00 none": keys(datetime(2026, 11, 13, 14, tzinfo=NY)) == [],
    "Fri 15:00 Friday key": keys(datetime(2026, 11, 13, 15, tzinfo=NY)) == ["friday_plan:2026-11-13"],
    "Sat 00:30 same Friday key": keys(datetime(2026, 11, 14, 0, 30, tzinfo=NY)) == ["friday_plan:2026-11-13"],
    "Sat 23:00 same Friday key": keys(datetime(2026, 11, 14, 23, tzinfo=NY)) == ["friday_plan:2026-11-13"],
    "Sun none": keys(datetime(2026, 11, 15, 10, tzinfo=NY)) == [],
}
bad = [k for k, v in checks.items() if not v]
print("ALL PASS" if not bad else "FAIL " + "; ".join(bad)); sys.exit(1 if bad else 0)
