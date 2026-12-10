"""Vincent Nov 19: "why is 42 reel a heist?" Heists are one-off projects; a recurring quota (N Reels a week, X a day) is the
production line, never a heist. build_heists keeps only one-off targets and says which ones it left out."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402

W = "2026-11-16"
T = [{"week": W, "idx": 0, "text": "Post 42 Reels (6 a day)", "owner": "Elle + Producer"},
     {"week": W, "idx": 1, "text": "Start Stage A on a new cluster (NC8 or NC9)", "owner": "Vincent + Strategist"},
     {"week": W, "idx": 2, "text": "Launch Vivian", "owner": "Vincent + Elle"},
     {"week": W, "idx": 3, "text": "Make 12 trial Reels per account per day", "owner": "Producer"},
     {"week": W, "idx": 4, "text": "Review every Reel within 24 h", "owner": "Elle"}]
fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1
h = GE.build_heists(T, [], W)
titles = [x["title"] for x in h]
check("42 Reels quota is not a heist", "Post 42 Reels (6 a day)" not in titles)
check("per-day trial quota is not a heist", not any("trial" in t for t in titles))
check("within-24h standard is not a heist", not any("24 h" in t for t in titles))
check("one-off projects stay", titles == ["Start Stage A on a new cluster (NC8 or NC9)", "Launch Vivian"])
check("ids keep the Week Board index", [x["id"] for x in h] == [f"heist:{W}:2", f"heist:{W}:3"])
check("is_recurring helper", GE.is_recurring("Post 42 Reels (6 a day)") and not GE.is_recurring("Launch Vivian"))
sys.exit(1 if fails else 0)
