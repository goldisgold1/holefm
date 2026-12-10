"""Market Machine Plan 2: market proof on every map group (one owner: core/market_scores, state/market_scores.json).
Per group: Reels, creators, total views, median x, outlier rate (x >= 3), weekly fresh supply (new member Reels a week over the last 4
weeks), trend (fix1201: the last two complete weeks vs the two before, only on fully scraped weeks, else unknown), crowding (share of
all watched creators in it), demand (views x (0.5 + outlier rate)).
Our proof stays None until our own reads exist (Insights phone); never a fake 0.
Usage: python tests/test_market_scores_mm2.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sc-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import market_scores as SC  # noqa: E402
except ImportError as exc:
    print("FAIL S0 core/market_scores.py exists", repr(exc))
    sys.exit(1)

groups = {"MR1": {"level": "fine", "status": "live", "members": ["a", "b", "c", "d"], "creators": 3},
          "MR2": {"level": "fine", "status": "forming", "members": ["e"], "creators": 1},
          "MC1": None}
groups.pop("MC1")
(TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": groups}, "creator": {"groups": {
    "MC1": {"level": "fine", "status": "live", "members": ["ann", "bea", "cat"], "creators": 3}}}}))
REELS = {"a": {"creator": "ann", "views": 10000, "x": 5.0, "posted_at": "2026-11-20T00:00:00Z"},
         "b": {"creator": "bea", "views": 2000, "x": 1.0, "posted_at": "2026-11-22T00:00:00Z"},
         "c": {"creator": "cat", "views": 3000, "x": 3.0, "posted_at": "2026-11-05T00:00:00Z"},
         "d": {"creator": "cat", "views": 1000, "x": None, "posted_at": "2026-10-01T00:00:00Z"},
         "e": {"creator": "ann", "views": 500, "x": 1.0, "posted_at": "2026-11-25T00:00:00Z"}}
SC.REELS_HOOK = lambda: REELS
SC.CREATORS_HOOK = lambda: ["ann", "bea", "cat", "dee", "eve", "fay"]
SC.NOW_HOOK = lambda: "2026-11-26T12:00:00Z"
out = SC.build()
g = out["reel"]["MR1"]
check("S1 views, Reels and creators are counted", g["views"] == 16000 and g["reels"] == 4 and g["creators"] == 3, g)
check("S2 outlier rate counts only Reels with a score (2 of 3)", g["outlier_rate"] == 0.67, g)
check("S3 median x of the scored Reels", g["median_x"] == 3.0, g)
check("S4 trend: no read record for these weeks -> unknown, never a guess (fix1201; rising / fading on fully scraped weeks: "
      "tests/test_trend_scraped_1201.py)", g["trend"] == "unknown", g)
check("S5 weekly fresh supply = new members a week over the last 4 weeks (3 / 4)", g["weekly_supply"] == 0.75, g)
check("S6 crowding = creators in it / all watched creators (3 / 6)", g["crowding"] == 0.5, g)
check("S7 demand = views x (0.5 + outlier rate)", g["demand"] == round(16000 * (0.5 + 0.67)), g)
check("S8 our proof stays empty (None), never 0, until our reads exist", g["our_proof"] is None, g)
check("S9 forming groups are scored too, marked forming", out["reel"]["MR2"]["status"] == "forming")
c = out["creator"]["MC1"]
check("S10 a creator group gets its members' Reel totals and crowding", c["views"] == 16500 and c["crowding"] == 0.5, c)
saved = json.loads((TMP / "market_scores.json").read_text())
check("S11 scores are saved for every reader (one owner)", set(saved["reel"]) == {"MR1", "MR2"} and "at" in saved)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
