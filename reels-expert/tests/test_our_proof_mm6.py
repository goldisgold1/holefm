"""Write-back (Vincent Nov 26: "our tests judge, results write back"): our own test results per model land on the market map as
"our proof". Source = the cluster bank's battlefield (clusters x models, the Board's squares). Each cluster is tied to the desire most
of its Reels sell; per model and desire: tested / passed / failed. The conquest grid shows our proof on cells of that desire for that
model only (a fail for Scarlett is never global, Vincent Nov 25).
Usage: .venv-embed/bin/python tests/test_our_proof_mm6.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="op-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import our_proof as OP  # noqa: E402
except ImportError as exc:
    print("FAIL P0 core/our_proof.py exists", repr(exc))
    sys.exit(1)

(TMP / "desire_map.json").write_text(json.dumps({"desires": [
    {"key": "warm", "name": "Girlfriend warmth", "members": ["r1", "r2", "r3"]},
    {"key": "tease", "name": "Playful tease", "members": ["r4", "r5"]}]}))
CL = {"r1": "C2", "r2": "C2", "r3": "C5", "r4": "C5", "r5": "C5"}
OP.CLUSTER_HOOK = lambda code: CL.get(code)
OP.BANK_HOOK = lambda: {"models": [{"id": "M1", "name": "Scarlett"}, {"id": "M2", "name": "Vivian"}], "rows": [
    {"cluster": "C2", "name": "Familiar stranger", "cells": {"M1": {"state": "main posting", "tests": [{"test": "t1", "result": "pass"}]}}},
    {"cluster": "C5", "name": "Direct address", "cells": {"M1": {"state": "failed here", "tests": [{"test": "t2", "result": "fail"}]},
                                                          "M2": {"state": "not tried", "tests": []}}},
    {"cluster": "NC9", "name": "Bed goodnight", "cells": {"M1": {"state": "next first test", "tests": []}}}]}
OP.NOW_HOOK = lambda: "2026-11-26T12:00:00Z"
out = OP.build()
m1 = out["models"]["M1"]
check("P1 each tested cluster is copied per model with its state and results", m1["clusters"]["C2"]["state"] == "main posting" and m1["clusters"]["C2"]["results"] == ["pass"], m1)
check("P2 a cluster is tied to the desire most of its Reels sell", m1["clusters"]["C2"]["desire"] == "warm" and m1["clusters"]["C5"]["desire"] == "tease", m1["clusters"])
check("P3 per desire: tested / passed / failed for that model", m1["desires"]["warm"] == {"tested": 1, "passed": 1, "failed": 0} and m1["desires"]["tease"] == {"tested": 1, "passed": 0, "failed": 1}, m1["desires"])
check("P4 a cluster not tried yet is not counted as tested", "NC9" not in m1["desires"].get(None or "", {}) and m1["clusters"]["NC9"]["tested"] is False, m1["clusters"]["NC9"])
check("P5 a fail for Scarlett is never Vivian's", out["models"]["M2"]["desires"] == {}, out["models"]["M2"])
check("P6 saved for the map (one owner file)", json.loads((TMP / "our_proof.json").read_text())["models"]["M1"]["desires"]["warm"]["passed"] == 1)
cell = OP.cell_proof(("ML1", "MC1", "tease"))
check("P7 fix1201: an unstamped cluster result gives a conquest cell no proof (only tests stamped with the cell count)", cell is None, cell)
check("P8 a cell of a desire nobody tested has no proof (None, not 0)", OP.cell_proof(("ML1", "MC1", "other")) is None)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
