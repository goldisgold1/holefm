"""steer-1116 R5: the throttle record is the one home for the account cap and Reels per account. capacity_check and next_test
read it; with no record they keep today's numbers (8, 30). Temp state only.
Run: python3 tests/test_throttle_1116.py [capacity_check.py] [next_test.py] [steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
CC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "capacity_check.py"
NT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "next_test.py"
SS = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "core" / "steer.py"
T = Path(tempfile.mkdtemp()); os.environ["STEER_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
def imp(name, p):
    spec = importlib.util.spec_from_file_location(name, p); m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m
imp("steer", SS)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)

c = imp("cc_a", CC)
# Nov 29 decision (owner pick through the lead, ap1129 L1): the rule table's newer number wins, R-PACE / R-POST-CAP = 4 a day per account (was 6)
case("cap-1117: no account cap, pace 4 a day", c.ACCOUNT_CAP is None and c.PACE_PER_ACCOUNT_DAY == 4, (c.ACCOUNT_CAP, c.PACE_PER_ACCOUNT_DAY))
(T / "throttle.json").write_text(json.dumps({"accounts_cap": 12, "reels_per_account_month": 45}))
c = imp("cc_b", CC)
case("an old accounts_cap in the record is ignored", c.ACCOUNT_CAP is None, c.ACCOUNT_CAP)
n = imp("nt_b", NT)
case("next_test reads Reels per account from throttle", n._per_account_month() == 45, n._per_account_month())
(T / "throttle.json").write_text("broken")
n = imp("nt_c", NT)
case("broken throttle: next_test falls back to 30", n._per_account_month() == 30, n._per_account_month())
sys.exit(1 if bad else 0)
