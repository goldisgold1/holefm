"""ap1128 N: sheet_picks' wardrobe + hair pick uses the full five-trait guard (iterate_view._guarded: face, build, chest, ethnic look,
adult age band), not build only. A look that breaks one of her fixed traits is never her pick, and when every same-build look is held
out, the reason says why. Usage: python tests/test_sheet_picks_guard_ap1128.py"""
import os, sys, tempfile
from pathlib import Path

os.environ["MARKET_SPACE_STATE_DIR"] = str(Path(tempfile.mkdtemp(prefix="spg-")))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import sheet_picks as SP  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


SP.CANDS_HOOK = lambda: []
SP.LOOKS_HOOK = lambda: [
    {"id": "G0", "look": "her look", "build": "slim", "usd_reel": 100, "growth": None, "members": ["ann"]},
    {"id": "G1", "look": "best but other chest", "build": "slim", "usd_reel": 300, "growth": 1.0, "members": ["bea"]},
    {"id": "G2", "look": "good and keeps all", "build": "slim", "usd_reel": 200, "growth": 0.0, "members": ["cat"]}]
SP.HER_HOOK = lambda mid, looks: looks[0]
SP.MODELS_HOOK = lambda: [{"id": "M1", "name": "Scarlett", "status": "live"}]
SP.BIOS_HOOK = lambda: []
SP.DECIDED_HOOK = lambda: {}
SP.FAILED_HOOK = lambda mid, global_=False: set()
SP.HELD_HOOK = lambda mid: set()
SP.MEMBERS_HOOK = lambda g: []
SP.CREATOR_HOOK = lambda code: None
calls = []


def guard(mid, cands):
    calls.append((mid, [l["id"] for l in cands]))
    return [l for l in cands if l["id"] != "G1"], [{"id": "G1", "look": "best but other chest", "why": ["chest differs: hers large, the group's medium"]}]


check("G0 sheet_picks has a GUARD_HOOK seam for the full guard", hasattr(SP, "GUARD_HOOK"))
SP.GUARD_HOOK = guard
s = SP.view("Vincent")["models"]["M1"]
check("G1 the guard is asked about every better same-build look, for her model", calls and calls[0][0] == "M1" and set(calls[0][1]) == {"G1", "G2"}, calls)
check("G2 a look that breaks a fixed trait is never her pick, even when it pays most", (s.get("look_pick") or {}).get("look") == "good and keeps all", s)
SP.GUARD_HOOK = lambda mid, cands: ([], [{"id": l["id"], "look": l["look"], "why": ["the group's chest cannot be read (unclear)"]} for l in cands])
s = SP.view("Vincent")["models"]["M1"]
check("G3 all held out -> no pick, and the reason names the fixed trait", s.get("look_pick") is None and "chest" in (s.get("look_why") or ""), s)
SP.GUARD_HOOK = None
import iterate_view as IV  # noqa: E402
check("G4 without a hook the default is iterate_view._guarded (the full guard)", SP._guard_fn() is IV._guarded)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
