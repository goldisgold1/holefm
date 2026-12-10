"""steer-1116 cockpit: who may press what, freeze opens the changeover at once, a second freeze waits, and the view shows the
progress bar numbers. Temp state + stub business_state. Run: python3 tests/test_steer_cockpit_1116.py [steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
T = Path(tempfile.mkdtemp()); os.environ["STEER_STATE_DIR"] = str(T)
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
A = {"active_position": {"id": "POS-01"}, "active_icp": {"id": "ICP-01"}, "active_brand_core": {"id": "BC-01"}, "parent_drafts": []}
snap = lambda: json.loads(json.dumps(A))
class BS:
    @staticmethod
    def start_parent_version(kind, reason):
        if not reason: raise ValueError("say what changes and why")
        d = {"id": "POS-02xICP-01", "kind": kind, "to": {"position": "POS-02", "icp": "ICP-01"}, "status": "draft", "reason": reason}
        A["parent_drafts"] = [d]; return d
    @staticmethod
    def freeze_parent_version(i):
        A["active_position"] = {"id": "POS-02"}; A["parent_drafts"] = []
    @staticmethod
    def cancel_parent_version(i):
        A["parent_drafts"] = []
n = iter(range(99)); mk = lambda o, t, d, k: {"id": f"t{next(n)}"}; STAT = {}
ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STAT)
for who, body in (("Elle", {"action": "freeze", "id": "x"}), ("Elle", {"action": "throttle", "spend_cap_month": 9}), ("dot", {"action": "start", "reason": "r"})):
    try:
        ST.act(who, body, bs=BS, snapshot=snap, make_card=mk); case(f"{who} refused for {body['action']}", False)
    except PermissionError:
        case(f"{who} refused for {body['action']}", True)
r = ST.act("Elle", {"action": "pv", "account": "ig_19", "day": "2026-11-15", "visits": "12"})
case("Elle types profile visits (string number accepted)", r["pv"].get("ig_19") == 12, r)
try:
    ST.act("Elle", {"action": "pv", "account": "ig_19", "day": "2026-11-15", "visits": "lots"}); case("bad visits refused", False)
except ValueError:
    case("bad visits refused", True)
ST.act("Vincent", {"action": "start", "kind": "POS", "reason": "profile visits 1.2% for 3 weeks"}, bs=BS)
v = ST.view(snapshot=snap)
case("view shows the draft waiting to be frozen", (v.get("draft") or {}).get("to", {}).get("position") == "POS-02", v.get("draft"))
r = ST.act("Vincent", {"action": "freeze", "id": "POS-02xICP-01"}, bs=BS, snapshot=snap, make_card=mk, card_status=lambda: STAT)
case("freeze opens the changeover right away", (r.get("change") or {}).get("to", {}).get("pos") == "POS-02", r)
v = ST.view(snapshot=snap)
case("progress bar: 0 of 4", v["change"]["done"] == 0 and v["change"]["total"] == 4, v["change"])
case("each to-do says what it affects", all(t.get("affects") for t in v["change"]["todo"]), v["change"]["todo"])
try:
    ST.act("Vincent", {"action": "freeze", "id": "y"}, bs=BS, snapshot=snap); case("second freeze waits for the changeover", False)
except ValueError:
    case("second freeze waits for the changeover", True)
STAT[v["change"]["todo"][0]["card"]] = "done"
ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STAT)
case("progress bar: 1 of 4 after a card closes", ST.view(snapshot=snap)["change"]["done"] == 1)
r = ST.act("Vincent", {"action": "throttle", "spend_cap_month": "90", "mode": "steady"})
case("Vincent sets the throttle from the cockpit", r["throttle"]["spend_cap_month"] == 90 and r["throttle"]["mode"] == "steady", r)
case("view has gauge rows and throttle", len(v["gauge"]) == 7 and "limits" in v["throttle"] and "accounts_cap" not in v["throttle"])
sys.exit(1 if bad else 0)
