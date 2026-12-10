"""steer-1116 Supply gauge: the cockpit shows next Stage A clusters x/14 and Production fresh sources from core/supply_refill;
an unreadable source says so. Run: python3 tests/test_steer_supply_1116.py [steer.py]"""
import importlib.util, os, sys, tempfile, types
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
sr = types.SimpleNamespace(view=lambda: {"next": [{"cluster": "NC9", "have": 1, "need": 14, "name": "Goodnight", "dna": {}, "examples": []}],
                                         "production": [{"cluster": "C3", "fresh": 27, "need": 14}], "feeders": ["a", "b"]})
v = ST.supply(sr)
case("next clusters x/14", v["next"] == [{"cluster": "NC9", "have": 1, "need": 14, "name": "Goodnight"}], v)
case("production fresh", v["production"][0]["fresh"] == 27 and v["feeders"] == 2, v)
case("unreadable = error, not zeros", "error" in ST.supply(types.SimpleNamespace(view=lambda: 1 / 0)))
sys.exit(1 if bad else 0)
