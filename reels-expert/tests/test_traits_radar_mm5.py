"""Market Machine Plan 5: trait weights + trend radar.
Trait weights: inside each live content group (and the whole market), which look traits (core/looks) show up more in outliers (x >= 3)
than in the other Reels: ratio = outlier share / other share, with both sample sizes; nothing reported under 10 outliers.
Trend radar: a weekly snapshot per group; rising = more Reels in the last 14 days than the 14 before from 3+ creators; fading = crowding
up and outlier rate down since the last snapshot. Plain lines, Vincent only.
Usage: python tests/test_traits_radar_mm5.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="tr-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import trait_weights as TW  # noqa: E402
    import trend_radar as TR  # noqa: E402
except ImportError as exc:
    print("FAIL T0 core/trait_weights.py + core/trend_radar.py exist", repr(exc))
    sys.exit(1)

codes = [f"r{i}" for i in range(40)]
REELS = {c: {"creator": f"h{i % 5}", "x": (5.0 if i < 12 else 1.0), "views": 1000} for i, c in enumerate(codes)}
TOPS = {c: {"hair_colour": ("blonde" if i < 10 else "black"), "build": "slim", "outfit": "casual", "hair_length": "long",
            "face": "soft", "chest": "medium"} for i, c in enumerate(codes)}
TW.REELS_HOOK = lambda: REELS
TW.TOPS_HOOK = lambda: TOPS
(TMP / "market_space.json").write_text(json.dumps({"reel": {"groups": {
    "MR1": {"level": "fine", "status": "live", "members": codes, "name": "car talks"},
    "MR2": {"level": "fine", "status": "live", "members": codes[:15], "name": "tiny"}}}}))
out = TW.build()
g = out["groups"].get("MR1") or {}
bl = next((t for t in g.get("traits", []) if t["trait"] == "hair_colour" and t["value"] == "blonde"), None)
check("T1 blonde over-indexes in MR1's outliers (10 of 12 outliers vs 0 of 28 others)", bl and bl["outliers_n"] == 12 and bl["ratio"] is not None
      and bl["ratio"] > 5, bl)
check("T2 every ratio carries its sample sizes", bl and bl["others_n"] == 28, bl)
check("T3 a trait present in everyone (slim) is not reported as a lift", not any(t["value"] == "slim" for t in g.get("traits", [])), g.get("traits"))
check("T4 a group with under 10 other Reels to compare against -> nothing reported", "MR2" not in out["groups"] or not out["groups"]["MR2"].get("traits"), out["groups"].get("MR2"))
check("T5 the whole market gets the same read", any(t["value"] == "blonde" for t in out["market"]["traits"]), out["market"])

TR.SCORES_HOOK = lambda: {"reel": {"MR1": {"level": "fine", "status": "live", "name": "car talks", "trend": "rising", "creators": 5,
                                           "crowding": 0.2, "outlier_rate": 0.4},
                                   "MR3": {"level": "fine", "status": "live", "name": "gym mirror", "trend": "steady", "creators": 6,
                                           "crowding": 0.3, "outlier_rate": 0.3}}}
TR.NOW_HOOK = lambda: "2026-11-23T00:00:00Z"
TR.build()
TR.SCORES_HOOK = lambda: {"reel": {"MR1": {"level": "fine", "status": "live", "name": "car talks", "trend": "rising", "creators": 5,
                                           "crowding": 0.2, "outlier_rate": 0.4},
                                   "MR3": {"level": "fine", "status": "live", "name": "gym mirror", "trend": "steady", "creators": 9,
                                           "crowding": 0.45, "outlier_rate": 0.1}}}
TR.NOW_HOOK = lambda: "2026-11-30T00:00:00Z"
rad = TR.build()
check("T6 a rising group from 3+ creators is on the radar as rising", any(r["group"] == "MR1" and r["move"] == "rising" for r in rad["moves"]), rad)
check("T7 crowding up and outliers down since last week -> fading", any(r["group"] == "MR3" and r["move"] == "fading" for r in rad["moves"]), rad)
check("T8 each move is one plain line with the group's name", all(r["line"] and "MR" not in r["line"] for r in rad["moves"]), rad["moves"])
check("T9 one snapshot a week is kept (2 weeks here)", len(json.loads((TMP / "trend_radar.json").read_text())["snapshots"]) == 2)
# ap1128 Task 0.5: rows with different trait lists (old look rows had no `ethnic`) never break the read; ethnicity and age are never a lift
TOPS2 = {c: dict(TOPS[c]) for c in codes}
for i, c in enumerate(codes):
    if i < 12 and i != 5:
        TOPS2[c]["ethnic"], TOPS2[c]["age"] = "white", "late_20s"
TOPS2[codes[13]].pop("outfit")
TW.TOPS_HOOK = lambda: TOPS2
try:
    out2, err = TW.build(), None
except Exception as exc:  # noqa: BLE001
    out2, err = None, exc
check("T10 rows with different trait lists -> no KeyError (the trait list is the union over rows)", err is None, err)
g2 = ((out2 or {}).get("groups") or {}).get("MR1") or {}
check("T11 the read still finds blonde after the union", any(t["value"] == "blonde" for t in g2.get("traits", [])), g2)
check("T12 ethnicity and age are never reported as a lift (outliers-only here)",
      out2 is not None and not any(t["trait"] in ("ethnic", "age") for t in (out2["market"]["traits"] + g2.get("traits", []))), out2)
TW.TOPS_HOOK = lambda: TOPS
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
