"""game-stats-1118 break-tests: the Z-Z whole-day screen gets business + steering numbers from real hole.fm state, never invented.
Stubs only. Run: python3 tests/test_game_stats_1118.py [core/game_events.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])
spec = importlib.util.spec_from_file_location("ge", SRC); GE = importlib.util.module_from_spec(spec); spec.loader.exec_module(GE)
if not hasattr(GE, "build_stats"):
    case("build_stats exists", False, "missing"); sys.exit(1)
SRCS = {
  "portfolio": {"accounts": [
      {"profile_id": "a", "state": "stage_a", "production_clusters": 0},
      {"profile_id": "b", "state": "production", "production_clusters": 2},
      {"profile_id": "c", "state": "not_started", "production_clusters": 0, "launch_missing": ["x"]}]},
  "supply": {"next": [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}, {"cluster": "NC7", "have": 14, "need": 14}]},
  "tracker": {"wait_vincent": {"status": "red", "value": 6}},
  "steer": {"readings": {"vpr": 178, "pv_rate": None, "pv_target": 2.5, "mode": "Ramp-up"},
            "throttle": {"mode": "ramp-up", "limits": {"prod_reels_per_account_day": 6, "trial_reels_per_account_day": 12, "clusters_per_account": 3}},
            "models": [{"name": "Scarlett", "pos": "POS-01", "status": "live", "changing": False}, {"name": "Vivian", "pos": "", "status": "draft", "changing": False}]},
}
s = GE.build_stats(SRCS)
b, st = s["business"], s["steering"]
case("accounts working counts Production + Stage A only", b["accounts_working"] == 2 and b["accounts_setup"] == 1, b)
case("production clusters and Stage A counts", b["production_clusters"] == 2 and b["stage_a"] == 1, b)
case("decisions waiting from the tracker", b["decisions_waiting"] == 6, b)
case("only short clusters, with have/need", b["supply_short"] == [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}], b)
case("views per Reel and profile visits from steering readings; unread pv stays None", b["vpr"] == 178 and b["pv_rate"] is None and b["pv_target"] == 2.5, b)
case("steering lists each model with its positioning version", st["models"] == [{"name": "Scarlett", "pos": "POS-01", "status": "live", "changing": False}, {"name": "Vivian", "pos": "", "status": "draft", "changing": False}], st)
case("steering mode and limits", st["mode"] == "Ramp-up" and st["limits"] == {"prod": 6, "trial": 12, "clusters": 3}, st)
empty = GE.build_stats({})
case("missing sources invent nothing", empty["business"]["accounts_working"] is None and empty["business"]["vpr"] is None and empty["steering"]["models"] == [] and empty["business"]["supply_short"] == [], empty)
(T / "game_stats.json").write_text(json.dumps(s))
case("payload serves the stored stats", GE._stored_stats() == s, GE._stored_stats())
sys.exit(1 if bad else 0)
