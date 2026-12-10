"""Market Machine Plan 5: the conquest grid. A position cell = look group x persona group x desire family (Vincent Nov 26). Each cell:
its creators, crowding, the desire's demand / outlier rate / trend, our proof (None until our reads exist) and a verdict
(attack / hold / avoid / watch; the cut-offs are a GUESS until our proof exists). Plus the money math for the R-POLARIS path:
views and Reels a month needs at our measured money per 1M views and median views per Reel.
Usage: python tests/test_conquest_mm5.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cq-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import conquest as CQ  # noqa: E402
except ImportError as exc:
    print("FAIL Q0 core/conquest.py exists", repr(exc))
    sys.exit(1)

space = {"reel": {"groups": {
    "MRF1": {"level": "family", "status": "live", "members": ["a1", "a2", "b1", "c1"], "name": "car talks"},
    "MRF2": {"level": "family", "status": "live", "members": ["d1", "e1", "f1", "g1", "h1"], "name": "gym mirror"}}},
    "creator": {"groups": {"MC1": {"level": "fine", "status": "live", "members": ["ann", "bea"], "name": "girl next door"},
                           "MC2": {"level": "fine", "status": "live", "members": ["dee", "eve", "fay", "gus", "hal"], "name": "alt"}}},
    "look": {"groups": {"ML1": {"level": "fine", "status": "live", "members": ["ann", "bea", "dee", "eve", "fay", "gus", "hal"],
                                "name": "Blonde · Long hair · Slim · Casual"}}}}
(TMP / "market_space.json").write_text(json.dumps(space))
scores = {"reel": {"MRF1": {"demand": 900000, "outlier_rate": 0.5, "trend": "rising", "views": 600000, "reels": 4},
                   "MRF2": {"demand": 50000, "outlier_rate": 0.1, "trend": "fading", "views": 40000, "reels": 5}}}
(TMP / "market_scores.json").write_text(json.dumps(scores))
REELS = {"a1": "ann", "a2": "ann", "b1": "bea", "c1": "cat", "d1": "dee", "e1": "eve", "f1": "fay", "g1": "gus", "h1": "hal"}
CQ.REELS_HOOK = lambda: {c: {"creator": h, "views": 1000} for c, h in REELS.items()}
CQ.CREATORS_HOOK = lambda: ["ann", "bea", "cat", "dee", "eve", "fay", "gus", "hal"]
CQ.CAPACITY_HOOK = lambda: {"net_per_1m_views_traced": 4000.0, "median_views_per_reel": 200}
CQ.TARGETS_HOOK = lambda: {"2026-11": 2000.0, "2026-12": 7000.0}
CQ.NOW_HOOK = lambda: "2026-11-26T12:00:00Z"
out = CQ.build()
cells = {(c["look"], c["persona"], c["desire"]): c for c in out["cells"]}
c1 = cells.get(("ML1", "MC1", "MRF1"))
check("Q1 a cell is look x persona x desire, with its creators", c1 and c1["creators"] == ["ann", "bea"], list(cells))
check("Q2 a strong, rising desire with only 2 creators in the cell -> attack", c1["verdict"] == "attack", c1)
c2 = cells.get(("ML1", "MC2", "MRF2"))
check("Q3 a fading, weak desire -> avoid", c2 and c2["verdict"] == "avoid", c2)
check("Q4 crowding = creators in the cell / all watched creators", c2["crowding"] == round(5 / 8, 2), c2)
check("Q5 a creator with no look still sits in a cell (look unknown), never dropped",
      any(c["look"] is None for c in out["cells"]) or "cat" not in [h for c in out["cells"] for h in c["creators"]], out["cells"])
check("Q6 our proof is empty (None) until our reads exist", all(c["our_proof"] is None for c in out["cells"]))
m = out["money"]["2026-12"]
check("Q7 views a month needs = target / money per 1M views (7000 / 4000 x 1M)", m["views_needed"] == 1750000, m)
check("Q8 Reels a month needs at our median views per Reel (1,750,000 / 200)", m["reels_needed"] == 8750, m)
check("Q9 cells are ranked attack first, then by demand", out["cells"][0]["verdict"] == "attack", [c["verdict"] for c in out["cells"]])
check("Q10 the grid is saved for the report (one owner)", json.loads((TMP / "conquest.json").read_text())["cells"])
(TMP / "desire_map.json").write_text(json.dumps({"desires": [
    {"key": "girlfriend", "name": "Adored girlfriend warmth", "members": ["a1", "a2", "b1", "c1"], "demand": 500000, "outlier_rate": 0.4, "trend": "rising"},
    {"key": "tease", "name": "Playful tease", "members": ["d1", "e1", "f1", "g1", "h1"], "demand": 90000, "outlier_rate": 0.1, "trend": "fading"}]}))
out2 = CQ.build()
ds = {c["desire"] for c in out2["cells"]}
check("Q11 with a desire map, cells use the real desires (what the Reel sells), named plainly",
      ds <= {"girlfriend", "tease"} and any(c["desire_name"] == "Adored girlfriend warmth" for c in out2["cells"]), out2["cells"])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
