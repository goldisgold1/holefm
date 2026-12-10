"""upbank-1125 Task 1.1: creator life rules and the weekly intake (pure, core/creator_life.py).
 L1 added today, never scraped -> new          L2 newest Reel 3 days old -> active          L3 31 days -> quiet
 L4 quiet for 61 days -> dropped               L5 not_found_runs 3 -> dropped, why "profile not found"
 L6 a quiet creator with a new Reel -> active  L7 a dropped creator added again by Vincent -> new, her Reels kept
 L8 an add on Monday 00:30 ICT (Sunday 17:30 UTC) counts in the new week     L9 by_niche sums to added
 L10 niche_ok("fitness") passes, niche_ok("korean") raises (codebook banned) L11 active, no outlier / usable in 30 d -> 168 h
 L12 day_cap(0, False) == 20, day_cap(2, False) == 40, a block steps back    L13 low_yield at 30 Reels / 60 d / 0 / 0; not with 1 usable
Usage: python tests/test_creator_life_1125.py [core_dir]
"""
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import creator_life as CL  # noqa: E402
except ImportError as exc:
    print("FAIL L0 core/creator_life.py exists", repr(exc))
    sys.exit(1)
import positioning_codebook as PC  # noqa: E402

NOW = datetime(2026, 11, 25, 5, tzinfo=timezone.utc)
T = NOW.timestamp()
iso = lambda d: (NOW - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
day = lambda d: T - d * 86400  # noqa: E731

check("L0 constants", (CL.QUIET_DAYS, CL.DROP_QUIET_DAYS, CL.DROP_NOT_FOUND, CL.QUIET_RESCRAPE_H, CL.WEEK_TARGET, CL.SCRAPE_DAY_START,
                       CL.SCRAPE_DAY_STEP, CL.YIELD_REELS, CL.YIELD_DAYS) == (30, 60, 3, 336, 20, 20, 10, 30, 60))
s = CL.state({"added_at": iso(0)}, None, T)
check("L1 added today, never scraped -> new", s["state"] == "new", s)
s = CL.state({"added_at": iso(90), "last_scrape": iso(1)}, day(3), T)
check("L2 newest Reel 3 days old -> active", s["state"] == "active", s)
s = CL.state({"added_at": iso(90), "last_scrape": iso(1)}, day(31), T)
check("L3 newest Reel 31 days old -> quiet", s["state"] == "quiet" and s.get("since"), s)
s = CL.state({"added_at": iso(200), "last_scrape": iso(1)}, day(30 + 61), T)
check("L4 quiet for 61 days -> dropped", s["state"] == "dropped" and "quiet" in s["why"], s)
s = CL.state({"added_at": iso(90), "last_scrape": iso(1), "not_found_runs": 3}, day(3), T)
check("L5 3 'profile not found' in a row -> dropped, why profile not found", s["state"] == "dropped" and "profile not found" in s["why"], s)
s = CL.state({"added_at": iso(90), "last_scrape": iso(1), "life": {"state": "quiet", "since": iso(10)}}, day(1), T)
check("L6 a quiet creator with a new Reel -> active again", s["state"] == "active", s)
s = CL.state({"added_at": iso(0), "dropped_at": iso(5), "last_scrape": iso(6), "life": {"state": "dropped"}}, day(100), T)
check("L7 a dropped creator added again -> new", s["state"] == "new", s)
s = CL.state({"added_at": iso(40), "dropped_at": iso(5), "last_scrape": iso(1)}, day(100), T)
check("L7b a creator dropped after her last add stays dropped", s["state"] == "dropped", s)

s = CL.state({"added_at": iso(10), "last_scrape": iso(1)}, day(100), T)
check("L7c a re-added creator with an old newest Reel is quiet, not dropped, for 60 days from the add", s["state"] == "quiet", s)
s = CL.state({"added_at": iso(61), "last_scrape": iso(1)}, day(100), T)
check("L7d ... and dropped after 60 quiet days from the add", s["state"] == "dropped", s)

mon_ict = datetime(2026, 11, 29, 17, 30, tzinfo=timezone.utc)   # Monday Nov 30 00:30 ICT
check("L8 week_key is the ICT ISO week (Mon 00:30 ICT = Sun 17:30 UTC -> W49)", CL.week_key(mon_ict) == "2026-W49"
      and CL.week_key(datetime(2026, 11, 29, 16, 30, tzinfo=timezone.utc)) == "2026-W48", (CL.week_key(mon_ict),))
H = {"a": {"added_at": "2026-11-29T17:30:00Z", "added_by": "Vincent", "niche": "fitness"},
     "b": {"added_at": "2026-11-30T03:00:00Z", "added_by": "Vincent", "niche": "not_sure"},
     "c": {"added_at": "2026-12-01T03:00:00Z", "added_by": "Vincent"},
     "d": {"added_at": "2026-11-29T16:30:00Z", "added_by": "Vincent", "niche": "fitness"},
     "e": {"added_at": "2026-11-30T03:00:00Z", "added_by": "Elle", "status": "suggested", "niche": "goth_alt"},
     "f": {"added_at": "2026-11-30T05:00:00Z", "added_by": "Chief of Staff", "owner_words": "Vincent: add her", "niche": "everyday"}}
w = CL.week_intake(H, "2026-W49")
check("L8 the Monday 00:30 ICT add counts in the new week, the Sunday 23:30 one does not", w["added"] == 4, w)
check("L9 by_niche sums to added; untagged = not sure + missing", sum(w["by_niche"].values()) == w["added"] and w["untagged"] == 2
      and w["target"] == 20, w)
check("L9b a suggestion waiting for Vincent does not count", "goth_alt" not in w["by_niche"], w)
H3 = {"h": {"added_at": "2026-11-30T03:00:00Z", "added_by": "Elle", "status": "new", "niche": "goth_alt"}}
w3 = CL.week_intake(H3, "2026-W49")
check("L9d Elle's direct add counts toward the week's intake", w3["added"] == 1 and w3["by_niche"] == {"goth_alt": 1}, w3)
H2 = {"g": {"added_at": "2026-11-20T03:00:00Z", "added_by": "Elle", "status": "new", "confirmed_by": "Vincent",
            "confirmed_at": "2026-11-30T04:00:00Z", "niche": "fitness"}}
w2 = CL.week_intake(H2, "2026-W49")
check("L9c an Elle suggestion Vincent confirmed counts in the week he confirmed it", w2["added"] == 1, w2)
book = PC.load()
check("L10 niche_ok('fitness') passes", CL.niche_ok("fitness", book) == "fitness")
check("L10 niche_ok('Not sure') and empty -> not_sure", CL.niche_ok("Not sure", book) == "not_sure" and CL.niche_ok("", book) == "not_sure")
try:
    CL.niche_ok("korean", book)
    ok = False
except ValueError:
    ok = True
check("L10 niche_ok('korean') raises (codebook banned)", ok)
try:
    CL.niche_ok("spaceship", book)
    ok = False
except ValueError:
    ok = True
check("L10b an unknown niche raises", ok)
check("L11 rescrape: new 72, active yielding 72, active not yielding 168, quiet 336, dropped None",
      (CL.rescrape_h("new"), CL.rescrape_h("active", True), CL.rescrape_h("active", False), CL.rescrape_h("quiet"), CL.rescrape_h("dropped"))
      == (72, 72, 168, 336, None))
check("L12 day_cap(0)=20, (2)=40, a block steps back one level", (CL.day_cap(0, False), CL.day_cap(2, False), CL.day_cap(2, True),
      CL.day_cap(0, True)) == (20, 40, 30, 20), (CL.day_cap(0, False), CL.day_cap(2, False), CL.day_cap(2, True), CL.day_cap(0, True)))
row = {"added_at": iso(60)}
check("L13 low_yield at 30 Reels / 60 days / 0 usable / 0 outliers", CL.low_yield(row, 30, 0, 0, T) is True)
check("L13 not with one usable source", CL.low_yield(row, 30, 1, 0, T) is False)
check("L13 not before 60 days", CL.low_yield({"added_at": iso(59)}, 30, 0, 0, T) is False)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
