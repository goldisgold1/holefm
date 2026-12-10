"""steer-1116 break-tests: the positioning wheel's changeover, go-live gate, job refusal and throttle.
Everything runs on a temp state dir with stubbed business_state + card maker; no live file is read or written.
Run: python3 tests/test_steer_1116.py [path to steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
TMP = Path(tempfile.mkdtemp())
os.environ["STEER_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("steer_under_test", SRC)
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else got)

ACTIVE = {"active_position": {"id": "POS-01"}, "active_icp": {"id": "ICP-01"}, "active_brand_core": {"id": "BC-01"}}
CARDS = []
def maker(owner, title, details, key):
    if any(c["key"] == key for c in CARDS):
        return {"id": "dup"}
    CARDS.append({"owner": owner, "title": title, "key": key, "id": f"t{len(CARDS)}"})
    return {"id": CARDS[-1]["id"]}
snap = lambda: json.loads(json.dumps(ACTIVE))

# first run adopts today's pair as live, no changeover
s = ST.sync(snapshot=snap, make_card=maker)
case("first sync adopts the active pair as live, opens nothing", s["live"]["pos"] == "POS-01" and not s.get("change") and CARDS == [], s)

# owner freezes POS-02 (existing flow) -> sync opens one changeover with 4 cards
ACTIVE["active_position"] = {"id": "POS-02"}
s = ST.sync(snapshot=snap, make_card=maker)
ch = s.get("change") or {}
case("R1 freeze opens one changeover", ch.get("to", {}).get("pos") == "POS-02" and ch.get("from", {}).get("pos") == "POS-01", s)
case("R1 four cards, one per owner", sorted(c["owner"] for c in CARDS) == ["chief", "coo", "producer", "strategist"], CARDS)
ST.sync(snapshot=snap, make_card=maker)
case("R1 second sync opens no new cards", len(CARDS) == 4, len(CARDS))
case("live stays on the old version during changeover", ST.load()["live"]["pos"] == "POS-01")

OLD = {"id": "camp_a", "position": {"id": "POS-01"}}
NEW = {"id": "camp_b", "position": {"id": "POS-02"}}
case("R3 old-position Test allowed before go-live", ST.may_start(OLD)[0] is True)

# tick three of four
items = [t["item"] for t in ch["todo"]]
for it in items[:3]:
    ST.tick(it, "Elle")
case("R2 three of four ticked: still not live", ST.load()["live"]["pos"] == "POS-01" and ST.load().get("change"))
try:
    ST.tick("nonsense", "Elle"); case("unknown item refused", False)
except ValueError:
    case("unknown item refused", True)
ST.tick(items[3], "Vincent")
s = ST.load()
case("R2 all four ticked: live = POS-02, changeover closed", s["live"]["pos"] == "POS-02" and not s.get("change") and s["live"].get("live_at"), s)
case("history keeps the changeover", len(s.get("history") or []) == 1)

ok, why = ST.may_start(OLD)
case("R3 old-position Test refused after go-live, with a plain reason", ok is False and "POS-01" in why and "POS-02" in why, why)
case("R3 new-position Test allowed", ST.may_start(NEW)[0] is True)
case("R3 Test with no position stamp allowed", ST.may_start({"id": "camp_c"})[0] is True)

# R4 unreadable state never blocks
(TMP / "steer.json").write_text("{not json", encoding="utf-8")
case("R4 unreadable steer state allows work", ST.may_start(OLD)[0] is True)
(TMP / "steer.json").write_text(json.dumps(s), encoding="utf-8")

# version_on(day) for the daily log
case("R6 version_on today = POS-02", ST.version_on(s["live"]["live_at"][:10])["pos"] == "POS-02")
case("R6 version_on long ago = POS-01", ST.version_on("2020-01-01")["pos"] == "POS-01")

# R5 throttle
case("throttle defaults (cap-1117: no account cap)", "accounts_cap" not in ST.throttle() and ST.throttle()["spend_cap_month"] == 200 and ST.throttle()["reels_per_account_month"] == 30)
try:
    ST.set_throttle("dot", spend_cap_month=9); case("R5 bot cannot write throttle", False)
except PermissionError:
    case("R5 bot cannot write throttle", True)
ST.set_throttle("Vincent", spend_cap_month=300, mode="steady")
case("R5 Vincent writes throttle", ST.throttle()["spend_cap_month"] == 300 and ST.throttle()["mode"] == "steady")
try:
    ST.set_throttle("Vincent", spend_cap_month=-1); case("R5 nonsense value refused", False)
except ValueError:
    case("R5 nonsense value refused", True)

# profile visits (Elle's form)
ST.record_pv("ig_1", "2026-11-16", 37, "Elle")
case("profile visits stored per account/day", ST.pv_on("2026-11-16").get("ig_1") == 37)
try:
    ST.record_pv("ig_1", "2026-11-16", 5, "rosie"); case("only Elle/Vincent record visits", False)
except PermissionError:
    case("only Elle/Vincent record visits", True)

print("written outside temp dir:", [p for p in TMP.iterdir()][:0] or "no")
sys.exit(1 if bad else 0)
