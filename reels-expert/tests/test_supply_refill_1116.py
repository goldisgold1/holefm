"""supply-refill-1116 (Vincent "Ok" to Q1-Q3, Nov 16): the next 3 short Stage A clusters get their founding creators re-scraped
(R-SOURCE-RESULTS amended), a weekly card per short cluster, never an automatic creator add. Temp state only.
Run: python3 tests/test_supply_refill_1116.py [supply_refill.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "supply_refill.py"
T = Path(tempfile.mkdtemp()); os.environ["SUPPLY_REFILL_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("sr", SRC); SR = importlib.util.module_from_spec(spec); spec.loader.exec_module(SR)
import supply_need as _SN; _SN._not_vertical = lambda k: False   # READY 1130: these fixtures run with the verticals switch off
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
ex = lambda *hs: [{"code": f"c{i}", "handle": h} for i, h in enumerate(hs)]
SC = {"discovered": {
    "NC8": {"live": True, "examples": ex("@florenci.7", "@lisaphan.13"), "dna": {"situation": "wall", "central_action": "asks yes/no"}, "name": "Yes or No"},
    "NC9": {"live": True, "examples": ex("@lisaphan.13", "@k8.tierain"), "dna": {"situation": "in bed", "central_action": "says goodnight"}, "name": "Goodnight POV"},
    "NC11": {"live": True, "examples": ex("@britneysmoody"), "dna": {}},
    "NC12": {"live": True, "examples": ex("@x1")},
    "NC13": {"live": True, "examples": ex("@ready1")},
    "NC10": {"live": False, "examples": ex("@dead")},
    "C3": {"live": True, "examples": ex("@prod")}},
    "archived": {"NC12": {}}}
SUP = {"NC8": {"usable": 0, "in_use": 0, "threshold": 14}, "NC9": {"usable": 1, "in_use": 0, "threshold": 14},
       "NC11": {"usable": 0, "in_use": 0, "threshold": 14}, "NC13": {"usable": 20, "in_use": 0, "threshold": 14},
       "C3": {"usable": 32, "in_use": 5, "threshold": 14, "production": True}}
HOLD = {}
WS = {"florenci.7": {}, "lisaphan.13": {}, "k8.tierain": {}, "britneysmoody": {}, "prod": {}}
src = {"source_clusters": SC, "source_supply": SUP, "stage_a_hold": HOLD, "workspace": WS}

short = SR.next_short(src)
ids = [s["cluster"] for s in short]
case("short = live, not archived, not production, under threshold; closest first", ids == ["NC9", "NC11", "NC8"], ids)
case("a ready cluster is not short", "NC13" not in ids)
f = SR.feeders(src)
case("feeders = founding creators of the short clusters, deduped, only ones we already watch", sorted(f) == ["britneysmoody", "florenci.7", "k8.tierain", "lisaphan.13"], f)
case("feeder cap: at most 3 clusters x 4 handles", len(SR.feeders(src, max_clusters=1)) <= 4)
HOLD["old"] = ["NC9"]
case("a held-old cluster is skipped", "NC9" not in [s["cluster"] for s in SR.next_short(src)])
HOLD.clear()

cards = []
mk = lambda owner, title, details, key: (cards.append({"owner": owner, "title": title, "details": details, "key": key}) or {"id": f"t{len(cards)}"})
r = SR.weekly_cards(src, make_card=mk, week="2026-W47")
case("one card per short cluster", len(cards) == 3 and all(c["key"].startswith("supply-") for c in cards), [c["key"] for c in cards])
nc9 = next(c for c in cards if "NC9" in c["title"])
case("card says how many more and what format to look for", "13 more" in nc9["title"] and "says goodnight" in nc9["details"], nc9)
case("card never adds creators itself (people add on Sourcing)", "#sourcing" in nc9["details"] and "Only Vincent or Elle add" in nc9["details"])
SR.weekly_cards(src, make_card=mk, week="2026-W47")
case("same week: no second card", len(cards) == 3, len(cards))
SR.weekly_cards(src, make_card=mk, week="2026-W48")
case("next week: a fresh card", len(cards) == 6, len(cards))
v = SR.view(src)
case("view: next clusters x/14 and production fresh", any(x["cluster"] == "NC9" and x["have"] == 1 and x["need"] == 14 for x in v["next"])
     and any(x["cluster"] == "C3" and x["fresh"] == 27 for x in v["production"]), v)
sys.exit(1 if bad else 0)
