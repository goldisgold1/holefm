"""Vincent Nov 19: "did you remove the war room stuff? like positioning ... I need to see the big positioning loop". The Z-Z board's
Positioning loop card: the version in force, a draft if any, the validation verdict (PVR on passing clusters vs the rule), each tested
cluster's reach + PVR, and the Pixel lamp (profile visits come only from Pixel)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_events as GE  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

V = {"model": "M1", "model_name": "Scarlett",
     "live": {"pos": "POS-01", "icp": "ICP-01", "bc": "BC-01", "live_at": "2026-11-15T21:06:32Z", "pos_name": "Attentive first-move everyday crush", "icp_name": "Being actively chosen", "bc_name": "Scarlett — Brand Core V1"},
     "draft": None, "change": None,
     "validation": {"rules": {"clusters": 2, "pvr": 2.5, "reach": 3000}, "sets": {"POS-01": {"status": "testing", "plain": "testing: PVR read on 0 passing cluster(s) (0 at 2.5%+, 0 under); needs 2 either way",
         "tested": ["C1", "C2", "C5"], "detail": {"C1": {"reach": 5215, "pvr": 3.28, "attention_pass": True, "passed_stage_a": False}, "C2": {"reach": 1200, "pvr": None, "attention_pass": True}, "C5": {"reach": 900, "pvr": None, "attention_pass": False}}}}},
     "lamps": [{"key": "pixel_reads", "name": "Pixel", "status": "red", "face": "routine OFF; newest read 7 days old", "word": "Needs you"}, {"key": "views", "name": "Views", "status": "green", "face": "ok"}]}
p = GE.build_positioning(V)
check("version in force with names", (p["pos"], p["pos_name"], p["icp_name"], p["bc"]) == ("POS-01", "Attentive first-move everyday crush", "Being actively chosen", "BC-01"))
check("live since date", p["live_at"] == "2026-11-15")
check("no draft", p["draft"] is None)
check("verdict + plain words", p["status"] == "testing" and p["plain"].startswith("testing: PVR read on 0"))
check("rule", p["rule"] == {"clusters": 2, "pvr": 2.5, "reach": 3000})
check("each tested cluster with reach + PVR, in order", p["clusters"] == [{"id": "C1", "reach": 5215, "pvr": 3.28, "attention": True}, {"id": "C2", "reach": 1200, "pvr": None, "attention": True}, {"id": "C5", "reach": 900, "pvr": None, "attention": False}])
check("pixel lamp", p["pixel"] == {"status": "red", "face": "routine OFF; newest read 7 days old"})
d = GE.build_positioning({**V, "draft": {"pos": "POS-02", "pos_name": "x"}})
check("a draft shows", d["draft"] == {"pos": "POS-02", "name": "x"})
check("empty view -> None", GE.build_positioning({}) is None and GE.build_positioning(None) is None)
sys.exit(1 if fails else 0)
