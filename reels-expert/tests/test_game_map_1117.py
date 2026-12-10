"""game-map-1117 break-tests: the HUD map is built from real hole.fm state (accounts per model, sources short, credits, decisions),
never invented. Stubs only. Run: python3 tests/test_game_map_1117.py [core/game_events.py]"""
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
if not hasattr(GE, "build_map"):
    case("build_map exists", False, "missing"); sys.exit(1)

SRCS = {
  "portfolio": {"accounts": [
      {"profile_id": "a", "handle": "@scarlett.rose.i", "state": "stage_a", "stage_a_cluster": "C1", "production_clusters": 0, "qualified": True},
      {"profile_id": "b", "handle": "@scarlett.isz.rose", "state": "production", "production_clusters": 2, "qualified": True},
      {"profile_id": "c", "handle": "IG19 scarlett_2_rosie", "state": "not_started", "production_clusters": 0, "qualified": False, "launch_missing": ["x", "y"]},
      {"profile_id": "v", "handle": "@vivian.one", "state": "not_started", "production_clusters": 0, "qualified": False}]},
  "models": {"per_model": {"M1": {"name": "Scarlett", "stage": "production"}, "M2": {"name": "Vivian", "stage": "draft"}}},
  "model_of": {"a": "M1", "b": "M1", "c": "M1", "v": "M2"},
  "supply": {"next": [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14}, {"cluster": "NC7", "have": 14, "need": 14}]},
  "tracker": {"provider_blocks": {"status": "red"}, "labels_health": {"status": "green"}, "wait_vincent": {"status": "red", "value": 5}},
  "bank": {"month": "2026-11", "net": 589.5, "target": 2000},
}
m = GE.build_map(SRCS)
ids = [d["id"] for d in m["districts"]]
case("six district slots in the HUD's ids", ids == ["model", "model2", "sourcing", "bank", "gym", "hq"], ids)
d = {x["id"]: x for x in m["districts"]}
case("first model district is named after her", d["model"]["name"] == "Scarlett", d["model"])
case("model line counts real accounts and clusters", "2 accounts working" in d["model"]["line"] and "Production 2 clusters" in d["model"]["line"], d["model"]["line"])
case("a draft second model is locked", d["model2"]["name"] == "Vivian" and d["model2"].get("locked") is True, d["model2"])
case("bank line is real money vs the month target", d["bank"]["line"] == "November $589.50 of $2,000", d["bank"]["line"])
P = m["properties"]
acc = [p for p in P if p["district"] == "model"]
case("accounts become properties in their model's district", sorted(p["label"] for p in acc) == ["@scarlett.isz.rose", "@scarlett.rose.i", "IG19 scarlett_2_rosie"], acc)
st = {p["label"]: p["state"] for p in P}
case("working accounts are 'working', not started is 'idle'", st["@scarlett.isz.rose"] == "working" and st["@scarlett.rose.i"] == "working" and st["IG19 scarlett_2_rosie"] == "idle", st)
case("Vivian's account sits in model2", any(p["label"] == "@vivian.one" and p["district"] == "model2" for p in P), P)
src = {p["label"]: p for p in P if p["district"] == "sourcing"}
case("short clusters are alerts with have/need, full ones are not shown", set(src) == {"NC9", "NC11"} and src["NC9"]["state"] == "alert" and src["NC9"]["sub"] == "1/14", src)
case("credits out shows as a bank alert; healthy Gemini shows nothing", any(p["label"] == "Reel credits" and p["state"] == "alert" for p in P) and not any(p["label"] == "Gemini" for p in P), P)
case("waiting decisions show in HQ", any(p["district"] == "hq" and "5" in p["sub"] for p in P), [p for p in P if p["district"] == "hq"])
case("max 40 properties", len(P) <= 40)
broken = dict(SRCS); broken["portfolio"] = None
m2 = GE.build_map(broken)
case("a missing source never invents properties and keeps the districts", len(m2["districts"]) == 6 and not any(p["district"] == "model" for p in m2["properties"]), m2)
# payload carries the stored map
(T / "game_map.json").write_text(json.dumps(m))
case("payload serves the stored map", GE._stored_map() == m, GE._stored_map())
sys.exit(1 if bad else 0)
