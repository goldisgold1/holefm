"""empire-hud-1117 Task 1 step 5 break-test: System Tracker box sale_feed (yellow over 20 min, red over 60 min, grey with no read).
Temp state dir with a stub sale_feed_health.json; the live tracker config's sale_feed thresholds are read, nothing is written.
Run: python3 tests/test_sale_feed_tracker_1117.py [path to system_tracker.py]"""
import importlib.util, json, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "system_tracker.py"
CFG = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "state" / "system_tracker_config.json"
TMP = Path(tempfile.mkdtemp())
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

spec = importlib.util.spec_from_file_location("st_t", SRC)
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)
ST.STATE = TMP
box = (json.loads(CFG.read_text()).get("boxes") or {}).get("sale_feed")
case("config has a sale_feed box with 20 / 60 min lines", bool(box) and box.get("yellow_over_min") == 20 and box.get("red_over_min") == 60, box)
fn = ST.CHECKS.get("sale_feed")
case("a sale_feed check is written", callable(fn), sorted(ST.CHECKS)[:5])
if not (box and callable(fn)):
    sys.exit(1)

def run(health):
    (TMP / "sale_feed_health.json").write_text(json.dumps(health))
    cx = ST.Ctx()
    cx.seen = set()
    return fn(cx, box)

def ago(m):
    return (datetime.now(timezone.utc) - timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")

case("read 5 min ago = green", run({"read_at": ago(5)})["status"] == "green")
r = run({"read_at": ago(30), "error": "OSError: connection refused"})
case("read 30 min ago = yellow, with the error", r["status"] == "yellow" and "connection refused" in r["face"], r)
case("read 90 min ago = red (feed down an hour)", run({"read_at": ago(90)})["status"] == "red")
case("never read = grey, not green", run({"read_at": None, "error": "x"})["status"] == "grey")
sys.exit(1 if bad else 0)
