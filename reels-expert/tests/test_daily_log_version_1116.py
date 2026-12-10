"""steer-1116 R6 (the gauge): every account row of the daily log carries the positioning version live that day and Elle's
hand-typed profile visits, so a version can be judged on its own rows. Pure build_day on stub sources.
Run: python3 tests/test_daily_log_version_1116.py [daily_log.py]"""
import importlib.util, sys
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "daily_log.py"
sys.path[:0] = [str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("dl_under_test", SRC); DL = importlib.util.module_from_spec(spec); spec.loader.exec_module(DL)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
V = {"2026-11-16": {"pos": "POS-02", "icp": "ICP-01", "bc": "BC-01"}, "2026-11-10": {"pos": "POS-01", "icp": "ICP-01", "bc": "BC-01"}}
src = {"accounts": ["ig_1", "ig_2"], "posts": [], "version_fn": lambda d: V.get(d), "pv": {"2026-11-16": {"ig_1": 37}}}
rows = {r.get("account"): r for r in DL.build_day("2026-11-16", src) if r.get("account")}
case("account row carries the live version", rows["ig_1"].get("version", {}).get("pos") == "POS-02", rows["ig_1"])
case("account row carries Elle's profile visits", rows["ig_1"].get("profile_visits") == 37, rows["ig_1"])
case("no number typed = None, never 0", rows["ig_2"].get("profile_visits", "missing") is None, rows["ig_2"])
old = {r.get("account"): r for r in DL.build_day("2026-11-10", src) if r.get("account")}
case("an older day carries the version live then", old["ig_1"]["version"]["pos"] == "POS-01", old["ig_1"])
bare = {r.get("account"): r for r in DL.build_day("2026-11-16", {"accounts": ["ig_1"], "posts": []}) if r.get("account")}
case("no steer sources: row still builds", "posts" in bare["ig_1"], bare)
# ap1128: the phone reader's store (state/phone_metrics.json) fills profile_visits; a typed number stays when the phone has none
ph = dict(src, phone={"2026-11-16": {"ig_2": {"profile_visits": 12, "us_pct": 41.5}, "ig_1": {"profile_visits": None, "us_pct": None}}})
pr = {r.get("account"): r for r in DL.build_day("2026-11-16", ph) if r.get("account")}
case("phone read fills profile visits", pr["ig_2"].get("profile_visits") == 12 and pr["ig_2"].get("us_pct") == 41.5, pr["ig_2"])
case("phone has no number: the typed one stays", pr["ig_1"].get("profile_visits") == 37 and pr["ig_1"].get("us_pct") is None, pr["ig_1"])
sys.exit(1 if bad else 0)
