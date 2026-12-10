"""steer-1116 cockpit v2: warning lamps come from the System Tracker's own boxes; the gauge rate uses only days where visits
were typed (never counts an empty day as 0%); the mode is read from the portfolio engine's tracker line, not stored twice.
Run: python3 tests/test_steer_lamps_1116.py [steer.py]"""
import importlib.util, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
TR = {"generated_ict": "Nov 16, 05:38 ICT", "boxes": {"labels_health": {"status": "red", "face": "Gemini is out of credit"},
      "provider_blocks": {"status": "red", "face": "Higgsfield is out of credit"}, "pixel_reads": {"status": "yellow", "face": "x"},
      "lad_3": {"status": "red", "face": "current step: 2 qualified of 5 needed · mode Ramp-up"}}}
L = {l["key"]: l for l in ST.lamps(TR)}
case("Gemini lamp red from the tracker", L["labels_health"]["status"] == "red" and L["labels_health"]["word"] == "Needs you", L)
case("Pixel lamp yellow = Watch", L["pixel_reads"]["word"] == "Watch")
case("missing box = grey, No read (never green)", L["views"]["status"] == "grey" and L["views"]["word"] == "No read", L["views"])
G = [{"day": "a", "views": 1000, "profile_visits": 20}, {"day": "b", "views": 9000, "profile_visits": None}, {"day": "c", "views": 0, "profile_visits": None}]
R = ST.readings(TR, G)
case("rate only from typed days: 20/1000 = 2.0%", R["pv_rate"] == 2.0 and R["pv_days"] == 1, R)
case("no typed day = no rate (None, not 0)", ST.readings(TR, [{"day": "x", "views": 500, "profile_visits": None}])["pv_rate"] is None)
case("mode read from the tracker", R["mode"] == "Ramp-up", R)
sys.exit(1 if bad else 0)
