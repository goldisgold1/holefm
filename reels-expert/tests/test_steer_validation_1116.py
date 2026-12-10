"""steer-1116 validation bay: progress per positioning rule comes from market_desire (the rule owner), failures show as
failures (attention-failed clusters, PVR-low clusters, failed verdict), and an unreadable source says so instead of showing 0.
Run: python3 tests/test_steer_validation_1116.py [steer.py]"""
import importlib.util, os, sys, tempfile, types
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
os.environ["STEER_STATE_DIR"] = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
def stub(status, high, low, passing):
    m = types.SimpleNamespace(_is_stub=True, POS={"clusters": 2, "pvr": 2.5, "reach": 3000}, MODEL={})
    m.cluster_evidence = lambda: {}
    m.pos_rows = lambda d, ev: {"POS-01": {"status": status, "plain": status, "tested": ["C1", "C2", "C5"], "attention_pass": ["C1", "C2"],
        "passing": [{"cluster": c} for c in passing], "awaiting_production_confirmation": ["C2"], "pvr_high": high, "pvr_low": low},
        "POS-02": {"status": "none", "plain": "no POS-02 drafted"}}
    m.model_check = lambda: {"suspected": False, "conditions": [{"label": "POS-01 failed", "met": status == "failed", "detail": ""},
                                                               {"label": "30+ days", "met": True, "detail": "31 days"}]}
    return m
v = ST.validation(md=stub("testing", [], [], []))
p = v["sets"]["POS-01"]
case("steps counted: 3 tested, 2 passed attention, C5 failed it", len(p["tested"]) == 3 and len(p["attention"]) == 2 and p["attention_failed"] == ["C5"], p)
case("awaiting Production shown", p["awaiting"] == ["C2"])
case("rule numbers from the owner", v["rules"] == {"clusters": 2, "pvr": 2.5, "reach": 3000}, v["rules"])
f = ST.validation(md=stub("failed", [], ["C1", "C2"], ["C1", "C2"]))["sets"]["POS-01"]
case("failed verdict carries the low clusters", f["status"] == "failed" and f["low"] == ["C1", "C2"], f)
case("model ladder counts met conditions", ST.validation(md=stub("failed", [], ["C1", "C2"], []))["model"]["met"] == 2)
boom = types.SimpleNamespace(cluster_evidence=lambda: 1 / 0)
case("unreadable source says so (no fake zeros)", "error" in ST.validation(md=boom))
sys.exit(1 if bad else 0)
