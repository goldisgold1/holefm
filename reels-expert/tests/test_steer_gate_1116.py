"""steer-1116: models.check_test (the job gate job_preflight uses) refuses a Test on an older Position once the new one is live,
and still allows it before go-live. Temp state only. Run: python3 tests/test_steer_gate_1116.py [models.py] [steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
MSRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "models.py"
SSRC = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "steer.py"
MT, STT = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
os.environ["MODELS_STATE_DIR"], os.environ["STEER_STATE_DIR"] = str(MT), str(STT)
sys.path[:0] = [str(ROOT / "core")]
def imp(name, p):
    spec = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m
ST = imp("steer", SSRC)
MD = imp("models_under_test", MSRC)
MD.link_issues = lambda d=None: []          # account-link checks read live profiles; not what this test judges
MD.of_account = lambda acct, d=None: "M1"
MD.role_of = lambda acct, d=None: "money"
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)

OLD = {"id": "camp_a", "profile_id": "ig_1", "position": {"id": "POS-01"}}
NEW = {"id": "camp_b", "profile_id": "ig_1", "position": {"id": "POS-02"}}
(STT / "steer.json").write_text(json.dumps({"live": {"pos": "POS-01", "icp": "ICP-01", "bc": "BC-01", "live_at": "2026-11-01T00:00:00Z"},
                                            "change": {"id": "x", "from": {"pos": "POS-01"}, "to": {"pos": "POS-02"}, "todo": []}}))
case("before go-live: old-position Test passes the gate", MD.check_test(OLD)[0] is True, MD.check_test(OLD))
(STT / "steer.json").write_text(json.dumps({"live": {"pos": "POS-02", "icp": "ICP-01", "bc": "BC-01", "live_at": "2026-11-16T00:00:00Z"}}))
ok, why = MD.check_test(OLD)
case("after go-live: old-position Test refused by check_test", ok is False and "POS-02" in why, (ok, why))
case("after go-live: new-position Test passes", MD.check_test(NEW)[0] is True, MD.check_test(NEW))
(STT / "steer.json").write_text("garbage")
case("broken steer file never blocks", MD.check_test(OLD)[0] is True)
sys.exit(1 if bad else 0)
