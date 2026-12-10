"""steer-models-1117 break-tests: one wheel per model, the gate per model, version per account's model, throttle shares.
Temp state, stubbed models + business_state + card maker; no live file is read or written.
Run: python3 tests/test_steer_models_1117.py [path to steer.py]"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "steer.py"
TMP = Path(tempfile.mkdtemp())
os.environ["STEER_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("steer_mm", SRC)
ST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ST)

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

ACTIVE = {"active_position": {"id": "POS-01"}, "active_icp": {"id": "ICP-01"}, "active_brand_core": {"id": "BC-01"}}
VIV = {"pos": "VPOS-01", "icp": "VICP-01", "bc": "BC-M2"}
CARDS = []
def maker(owner, title, details, key):
    CARDS.append({"owner": owner, "title": title, "key": key, "id": f"t{len(CARDS)}"})
    return {"id": CARDS[-1]["id"]}
snap = lambda: json.loads(json.dumps(ACTIVE))
MODELS = lambda: [{"id": "M1", "name": "Scarlett", "first": True, "status": "live"},
                  {"id": "M2", "name": "Vivian", "first": False, "status": "draft", "pair": dict(VIV)}]
TESTS = {"camp_1": "M1", "camp_2": "M2"}
ACCTS = {"ig_a": "M1", "ig_b": "M2"}

try:
    s = ST.sync(snapshot=snap, make_card=maker, models=MODELS)
except TypeError as e:
    case("sync takes the model list (one wheel per model)", False, repr(e))
    sys.exit(1)
case("first sync adopts each model's own positioning as live",
     s["live"]["pos"] == "POS-01" and ((s.get("models") or {}).get("M2") or {}).get("live", {}).get("pos") == "VPOS-01", s)
case("adopting opens no cards", CARDS == [], CARDS)

VIV["pos"] = "VPOS-02"
s = ST.sync(snapshot=snap, make_card=maker, models=MODELS)
ch2 = ((s.get("models") or {}).get("M2") or {}).get("change") or {}
case("Vivian's new positioning opens HER changeover", ch2.get("to", {}).get("pos") == "VPOS-02", s.get("models"))
case("Scarlett's wheel is untouched by it", not s.get("change") and s["live"]["pos"] == "POS-01", s)
case("Vivian's 4 cards name her and have their own keys",
     len(CARDS) == 4 and all("Vivian" in c["title"] for c in CARDS) and all("-M2-" in c["key"] for c in CARDS), CARDS)

# gate: a Test is judged against ITS model's live positioning
ok1, _ = ST.may_start({"id": "camp_1", "position": {"id": "POS-01"}}, model_of_test=TESTS.get)
case("Scarlett's Test on her live POS-01 may start", ok1)
ok2, why2 = ST.may_start({"id": "camp_2", "position": {"id": "VPOS-01"}}, model_of_test=TESTS.get)
case("Vivian's Test on her own live VPOS-01 is NOT refused for not being POS-01", ok2, why2)
ok3, why3 = ST.may_start({"id": "camp_1", "position": {"id": "POS-00"}}, model_of_test=TESTS.get)
case("Scarlett's Test on an old positioning is still refused", not ok3 and "POS-01" in why3, why3)
st = ST.load()
for r in st["models"]["M2"]["change"]["todo"]:
    r["done_at"] = "x"
ST._maybe_live(st["models"]["M2"])
ST._write(ST.STORE, st)
ok4, why4 = ST.may_start({"id": "camp_2", "position": {"id": "VPOS-01"}}, model_of_test=TESTS.get)
case("after Vivian goes live on VPOS-02 her old-positioning Test is refused", not ok4 and "VPOS-02" in why4, why4)

# version per account's model
case("version_on: Vivian's account gets her version", ST.version_on("2099-01-01", model="M2").get("pos") == "VPOS-02",
     ST.version_on("2099-01-01", model="M2"))
case("version_on: no model = Scarlett (old callers unchanged)", ST.version_on("2099-01-01").get("pos") == "POS-01")

# throttle: business caps + per-model shares, shares never exceed the business cap
t = ST.throttle()
case("no shares set: the first model has the whole business throttle", ST.throttle(model="M1")["spend_cap_month"] == t["spend_cap_month"],
     ST.throttle(model="M1"))
case("no shares set: a second model has nothing until Vincent gives her a share", ST.throttle(model="M2")["spend_cap_month"] == 0,
     ST.throttle(model="M2"))
ST.set_throttle("Vincent", shares={"M2": {"spend_cap_month": 50, "reels_per_day": 12}})
case("a share for Vivian is hers", ST.throttle(model="M2")["spend_cap_month"] == 50 and ST.throttle(model="M2")["reels_per_day"] == 12,
     ST.throttle(model="M2"))
case("Scarlett keeps the rest", ST.throttle(model="M1")["spend_cap_month"] == t["spend_cap_month"] - 50
     , ST.throttle(model="M1"))
try:
    ST.set_throttle("Vincent", shares={"M2": {"spend_cap_month": t["spend_cap_month"] + 1}})
    case("shares above the business cap are refused", False, "accepted")
except ValueError:
    case("shares above the business cap are refused", True)
try:
    ST.set_throttle("Elle", shares={"M2": {"spend_cap_month": 10}})
    case("only Vincent sets shares", False, "accepted")
except PermissionError:
    case("only Vincent sets shares", True)

# cockpit view: a model list and the chosen model's wheel
v = ST.view(snapshot=snap, model="M2", models=MODELS)
case("view lists both models", [m["id"] for m in v.get("models") or []] == ["M1", "M2"], v.get("models"))
case("view(model=M2) shows Vivian's wheel", v.get("model") == "M2" and v["live"].get("pos") == "VPOS-02", v.get("live"))
v1 = ST.view(snapshot=snap, models=MODELS)
case("view() with no model is Scarlett's (old page unchanged)", v1.get("model") == "M1" and v1["live"].get("pos") == "POS-01", v1.get("live"))
sys.exit(1 if bad else 0)
