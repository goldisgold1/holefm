"""steer-detail-1118 (Vincent: "I still don't know in detail what is going on by looking at the 4 steps"; C2 showed "waiting"
when Production had already failed it): validation carries each cluster's real numbers, and a Production fail is "not_held",
never "waiting". Run: python3 tests/test_steer_detail_1118.py [steer.py]"""
import importlib.util, os, sys, tempfile, types
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])
EV = {"C1": {"cluster": "C1", "reach": 5215.0, "attention_pass": True, "passed_stage_a": False, "pvr": 3.279, "pvr_reach": 5215.0, "pvr_test": "camp_0010"},
      "C2": {"cluster": "C2", "reach": 4596.0, "attention_pass": True, "passed_stage_a": True, "pvr": 0.1252, "pvr_reach": 3196.0, "pvr_test": "camp_0011"},
      "C5": {"cluster": "C5", "reach": 0.0, "attention_pass": False, "passed_stage_a": False, "pvr": None, "pvr_reach": None, "pvr_test": None}}
md = types.SimpleNamespace(_is_stub=True, POS={"clusters": 2, "pvr": 2.5, "reach": 3000}, MODEL={})
md.cluster_evidence = lambda: EV
md.pos_rows = lambda d, ev: {"POS-01": {"status": "testing", "plain": "testing", "tested": ["C1", "C2", "C5"], "attention_pass": ["C1", "C2"],
    "passing": [], "awaiting_production_confirmation": ["C2"], "pvr_high": [], "pvr_low": []}}
md.model_check = lambda: {"conditions": []}
pc = types.SimpleNamespace(rows=lambda: {"C2": {"cluster": "C2", "baseline_views": 1502, "window_reels": 9, "window_median": 84, "status": "not_held",
                                                "plain": "Production did not hold: first 9 Reels median 84 < baseline 1,502"}})
if "pc" not in ST.validation.__code__.co_varnames:
    case("validation takes the Production-hold reader", False, "no pc parameter"); sys.exit(1)
S = ST.validation(md=md, pc=pc)["sets"]["POS-01"]
d = S.get("detail") or {}
case("every tested cluster has detail", sorted(d) == ["C1", "C2", "C5"], sorted(d))
case("C2's Production fail is not_held with its numbers, never waiting",
     S.get("not_held") == ["C2"] and S.get("pending") == [] and d["C2"]["production"] == {"status": "not_held", "reels": 9, "median": 84, "baseline": 1502}, (S.get("not_held"), S.get("pending"), d.get("C2")))
case("C1: attention passed but Stage A not passed yet; its profile-visit read is kept", d["C1"]["attention_pass"] is True and d["C1"]["passed_stage_a"] is False
     and d["C1"]["pvr"] == 3.28 and d["C1"]["pvr_reach"] == 5215 and d["C1"]["production"]["status"] == "not_started", d.get("C1"))
case("C5: no reach and no read, never a made-up number", d["C5"]["reach"] == 0 and d["C5"]["pvr"] is None, d.get("C5"))
sys.exit(1 if bad else 0)
