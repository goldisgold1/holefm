"""R-LADDER (freeze-1115): a red INSTRUMENT check (a tool or login down) keeps climbing until it is fixed. An ack quiets the owner for
ack_quiet_h only; the owner is woken again every rewake_h; the COS joins at cos_after_h even with an ack; Vincent gets it at
vincent_after_h. Chain and other checks keep the old once-per-opening wake (their tightest step has the goal loop's ladder).
Before: views red 10 days on one ack; Gemini/Higgsfield out with nobody pushed after the first reply.
Run: python3 tests/test_tracker_ladder_freeze1115.py [path to tracker_actions.py]"""
import importlib.util, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "tracker_actions.py"
sys.path.insert(0, str(ROOT / "core"))
spec = importlib.util.spec_from_file_location("ta_under_test", SRC)
TA = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TA)
NOW = datetime(2026, 11, 16, 12, 0, tzinfo=timezone.utc)
iso = lambda h: (NOW - timedelta(hours=h)).isoformat()
CFG = {"wakes": "live", "rewake_h": 12, "ack_quiet_h": 12, "cos_after_h": 24, "vincent_after_h": 72}
CLASSES = {"provider_blocks": "instrument", "views": "chain"}
bad = 0


def card(check, red_h, ack_h=None, state="open"):
    c = {"id": f"TR-{check}", "check": check, "state": state, "opened_at": iso(red_h), "last_red_at": iso(0.05), "label": check,
         "face": "x", "owner": "COS", "bots": ["chief"] if check == "provider_blocks" else ["strategist"], "acks": []}
    if ack_h is not None:
        c["acks"].append({"at": iso(ack_h), "note": "on it", "request_id": "r1"})
    return c


def items(*cards):
    TA.config = lambda cfg=None: dict(CFG)
    TA._read = lambda: {"cards": {c["check"]: c for c in cards}, "wakes": [], "acks": []}
    TA._box_class = lambda check: CLASSES.get(check, "chain")
    return TA.wake_candidates(now=NOW)


def case(name, got, ok):
    global bad
    good = ok(got)
    bad += not good
    print("PASS" if good else "FAIL", name, [(i["bot"], i["key"].split(":", 2)[-1]) for i in got])


own = lambda its: [i for i in its if i["bot"] == "chief" and ":esc:" not in i["key"] and ":vincent:" not in i["key"]]
case("instrument red 13 h, acked 12.5 h ago: the owner is woken again (new key)",
     items(card("provider_blocks", 13, ack_h=12.5)), lambda its: any(i["key"].endswith(":r1") for i in own(its)))
case("instrument acked 2 h ago: quiet", items(card("provider_blocks", 13, ack_h=2)), lambda its: own(its) == [])
case("instrument red 25 h with a fresh ack: the COS joins anyway",
     items(card("provider_blocks", 25, ack_h=2)), lambda its: any(":esc:" in i["key"] for i in its))
case("instrument red 73 h: Vincent gets it", items(card("provider_blocks", 73, ack_h=2)),
     lambda its: any(":vincent:" in i["key"] and i["label"].startswith("For Vincent:") for i in its))
case("chain check acked: unchanged, one wake per opening, no re-wake",
     items(card("views", 240, ack_h=200)), lambda its: [i["key"] for i in its if i["bot"] == "strategist"] == [f"tracker:views:strategist:{iso(240)}"])
case("closed card: nothing", items(card("provider_blocks", 80, state="closed")), lambda its: its == [])
sys.exit(1 if bad else 0)
