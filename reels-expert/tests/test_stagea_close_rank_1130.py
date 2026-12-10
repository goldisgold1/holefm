"""Nov 30 (Vincent: "upgrade the stage a ranking": rank Stage A by girls close to her on the market map).
 R1 closeness of a vertical for a model = the share of its source creators who are girls like her (own look group 1.0, same build 0.5)
 R2 under MIN_CREATORS creators = unknown (None), never a 1.0 from one girl
 R3 setting off: annotate_rank adds nothing, the final order is the old one (score first)
 R4 setting on: the final order is closeness first, the old score breaks ties; unknown closeness sorts as 0
 R5 no look for her / a read error: nothing added, the old order stays (never blocks a pick)
 R6 only in act mode (picks_stage_a on + her sourcing scope auto)
Hooks only: no live state is read or written.
Usage: python tests/test_stagea_close_rank_1130.py"""
import os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="close-rank-"))
for k in ("UPBANK_STATE_DIR", "LABEL_CLUSTERS_STATE_DIR", "MARKET_SPACE_STATE_DIR", "AUTOPILOT_SHADOW_STATE_DIR", "AUTOPILOT_SCOPE_STATE_DIR"):
    os.environ[k] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "core")]
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import sheet_picks as SP  # noqa: E402
import next_test as NT  # noqa: E402
import upstream_switches as US  # noqa: E402

LOOKS = [{"id": "L1", "build": "slim", "members": ["a", "b", "c"]},
         {"id": "L2", "build": "slim", "members": ["d", "e"]},
         {"id": "L3", "build": "curvy", "members": ["f", "g", "h", "i", "j"]}]
SP.LOOKS_HOOK = lambda: LOOKS
SP.HER_HOOK = lambda mid, looks: looks[0] if mid == "M1" else None
CODES = {"C2": ["r1", "r2", "r3", "r4", "r5", "r6"],      # creators a b c f g h -> 3 of 6 her own group = 0.5
         "C5": ["r7", "r8", "r9", "r10", "r11"],           # creators f g h i j -> 0
         "NC9": ["r12", "r13"],                             # creators a b -> all like her, but only 2 creators = unknown
         "NC7": ["r14", "r15", "r16", "r17", "r18"]}       # creators a b d e f -> (1+1+.5+.5+0)/5 = 0.6
WHO = dict(zip([f"r{i}" for i in range(1, 19)], list("abcfgh") + list("fghij") + list("ab") + list("abdef")))
SP.CODES_HOOK = lambda cids: {c: CODES.get(c, []) for c in cids}
SP.CREATOR_HOOK = lambda code: WHO.get(code)
SP.FAILED_HOOK = lambda mid, g: set()
SP.DECIDED_HOOK = lambda: {}

got = SP.closeness_for("M1", ["C2", "C5", "NC9", "NC7"])
check("R1 share of her own look group", got["C2"]["closeness"] == 0.5 and got["C2"]["creators"] == 6, got["C2"])
check("R1 same build counts half", got["NC7"]["closeness"] == 0.6, got["NC7"])
check("R1 nobody like her = 0", got["C5"]["closeness"] == 0.0, got["C5"])
check("R2 under the creator minimum = unknown, never 1.0", got["NC9"]["closeness"] is None and got["NC9"]["creators"] == 2, got["NC9"])


def rows():
    return [{"cluster_id": "C5", "score": 30}, {"cluster_id": "C2", "score": 20}, {"cluster_id": "NC9", "score": 25},
            {"cluster_id": "NC7", "score": 10}]


def order(model="M1"):
    out = rows()
    SP.annotate_rank(out, model, [])
    out.sort(key=NT._final_key)
    return [x["cluster_id"] for x in out], out


MODE = {"v": "act"}
US.pick_mode = lambda name, model, stage="sourcing": MODE["v"]
SP.RANK_HOOK = lambda: False
ids, out = order()
check("R3 setting off: the old order (score first)", ids == ["C5", "NC9", "C2", "NC7"], ids)
check("R3 setting off: nothing added to the rows", not any("rank_close" in x or "closeness" in x for x in out), out)
SP.RANK_HOOK = lambda: True
ids, out = order()
check("R4 setting on: closeness first, unknown as 0 with score breaking the tie", ids == ["NC7", "C2", "C5", "NC9"], ids)
c2 = next(x for x in out if x["cluster_id"] == "C2")
check("R4 the row says why", c2.get("closeness") == 0.5 and "3 of 6" in str(c2.get("closeness_why")), c2)
nc9 = next(x for x in out if x["cluster_id"] == "NC9")
check("R4 unknown says so", nc9.get("closeness") is None and "too few" in str(nc9.get("closeness_why")), nc9)
ids, out = order("M2")
check("R5 no look for her: old order, nothing added", ids == ["C5", "NC9", "C2", "NC7"] and not any("rank_close" in x for x in out), ids)
SP.CODES_HOOK = lambda cids: 1 / 0
ids, out = order()
check("R5 a read error: old order, never blocks", ids == ["C5", "NC9", "C2", "NC7"] and not any("rank_close" in x for x in out), ids)
SP.CODES_HOOK = lambda cids: {c: CODES.get(c, []) for c in cids}
MODE["v"] = "record"
ids, out = order()
check("R6 not in act mode: old order", ids == ["C5", "NC9", "C2", "NC7"], ids)

print("\nFAILED: " + ", ".join(fails) if fails else "\nALL OK")
sys.exit(1 if fails else 0)
