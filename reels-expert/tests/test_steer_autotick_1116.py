"""steer-1116 Q11: an owner closing their card (status done) ticks that to-do on the next sync; a cancelled card does NOT tick
and is flagged. Temp state only. Run: python3 tests/test_steer_autotick_1116.py [steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
T = Path(tempfile.mkdtemp()); os.environ["STEER_STATE_DIR"] = str(T)
spec = importlib.util.spec_from_file_location("st", SRC); ST = importlib.util.module_from_spec(spec); spec.loader.exec_module(ST)
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else got)
A = {"active_position": {"id": "POS-01"}, "active_icp": {"id": "ICP-01"}, "active_brand_core": {"id": "BC-01"}}
snap = lambda: json.loads(json.dumps(A))
n = iter(range(100))
mk = lambda o, t, d, k: {"id": f"t{next(n)}"}
STATUS = {}
ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STATUS)
A["active_position"] = {"id": "POS-02"}
s = ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STATUS)
ids = {r["item"]: r["card"] for r in s["change"]["todo"]}
STATUS.update({ids["ref_pic"]: "done", ids["profile"]: "cancelled"})
s = ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STATUS)
rows = {r["item"]: r for r in s["change"]["todo"]}
case("closed card ticks its to-do", bool(rows["ref_pic"].get("done_at")) and rows["ref_pic"]["done_by"] == "producer", rows["ref_pic"])
case("cancelled card does not tick, is flagged", not rows["profile"].get("done_at") and rows["profile"].get("card_cancelled"), rows["profile"])
STATUS.update({ids["profile"]: "done", ids["clusters"]: "done", ids["brief"]: "done"})
s = ST.sync(snapshot=snap, make_card=mk, card_status=lambda: STATUS)
case("all cards closed: new version live", s["live"]["pos"] == "POS-02" and not s.get("change"), s.get("live"))
s = ST.sync(snapshot=snap, make_card=mk, card_status=lambda: (_ for _ in ()).throw(RuntimeError("board down")))
case("board unreadable: sync still runs", s["live"]["pos"] == "POS-02")
sys.exit(1 if bad else 0)
