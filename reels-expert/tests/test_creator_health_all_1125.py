"""upbank-1125 Task 0.6: one creator list (state/sourcing.json) for handle health; every creator is checked, not only workspace ones.
 H1 a creator in sourcing but not in the workspace, newest Reel 20 days old -> flagged (35 of 53 were never checked MEASURED)
 H2 a creator with no scraped Reel and "profile not found" 3 times -> listed as "profile not found"
 H3 model-only misses ("not a fit for this model now") still do not count (R-SOURCE-INVENTORY, existing)
 H4 stuck cross-check creators_one_list: red when a workspace creator is missing from sourcing, green when all are in
 H5 a healthy creator (newest Reel 2 days old) is not flagged
Usage: python tests/test_creator_health_all_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import day_planner as DP  # noqa: E402
import stuck_watch as SW  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="hh-"))
DP.STATE = TMP
DP.HEALTH = TMP / "handle_health.json"
NOW = datetime(2026, 11, 25, 5, tzinfo=timezone.utc)
iso = lambda d: (NOW - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
src = {"handles": {
    "quietgirl": {"handle": "quietgirl", "status": "ok", "last_scrape": iso(1)},
    "gonegirl": {"handle": "gonegirl", "status": "error", "error": "profile not found", "not_found_runs": 3, "last_scrape": iso(1)},
    "finegirl": {"handle": "finegirl", "status": "ok", "last_scrape": iso(1)},
    "pickygirl": {"handle": "pickygirl", "status": "ok", "last_scrape": iso(1)}},
    "reels": {"Q1": {"creator": "quietgirl", "posted_at": iso(20)}, "F1": {"creator": "finegirl", "posted_at": iso(2)},
              "P1": {"creator": "pickygirl", "posted_at": iso(1)}}}
(TMP / "sourcing.json").write_text(json.dumps(src))
(TMP / "research_workspace.json").write_text(json.dumps({"creators": {"finegirl": {"notes": "source_for: C2"}}}))
rows = [{"handle": "@pickygirl", "status": "rejected", "rejected_reason": "ICP: not this man"} for _ in range(6)]
(TMP / "source_filter_queue.json").write_text(json.dumps({"items": rows}))
out = DP.handle_health(NOW, write=False)
fl = {f["handle"]: f for f in out.get("flagged") or []}
check("H1 a sourcing-only creator with a 20-day-old newest Reel is flagged quiet", "@quietgirl" in fl and "quiet" in fl["@quietgirl"]["why"], fl)
check("H2 'profile not found' 3 times, no Reel -> listed as profile not found", "@gonegirl" in fl and "profile not found" in fl["@gonegirl"]["why"], fl)
check("H3 model-only misses do not flag a creator", "@pickygirl" not in fl, fl.get("@pickygirl"))
check("H5 a healthy creator is not flagged", "@finegirl" not in fl, fl.get("@finegirl"))
f = getattr(SW, "creators_one_list", None)
red = f and f({"creators": {"abby": {}, "finegirl": {}}}, src)
green = f and f({"creators": {"finegirl": {}, "quietgirl": {}}}, src)
check("H4 creators_one_list is red when a workspace creator is missing from sourcing", bool(red) and "abby" in str(red), red)
check("H4 creators_one_list is green when every workspace creator is in sourcing", f is not None and green is None, green)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
