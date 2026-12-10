"""upbank-1125 Task 2.2: check and save a part's result (core/pattern_batch.check_result / save). Stubs + temp dirs only.
 R1 a row pointing at an unknown id is refused
 R2 a new pattern missing payoff is refused
 R3 a near-duplicate new pattern is refused naming the existing one; accepted with differs_from of 30+ characters
 R4 a valid result creates a watch row that is NOT in SVF.judge_ids() and NOT in test_plan.pool
 R5 each Reel has a fit record with analysis_id == request_id; an earlier read's other scores are kept
 R6 the same request_id again returns the first answer and writes nothing
 R7 a result missing 2 Reels is refused whole, names both codes, and writes nothing
 R8 a Reel deleted since the build is accepted as unavailable (no fit record written for it)
 R9 by other than the Analyst / an Analyst Worker is refused
 R10 a pair listed in the part must be answered
Usage: python tests/test_pattern_batch_save_1125.py [core_dir]
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="pbs-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["MT_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import cluster_intelligence as CI  # noqa: E402
import verticals as _VT  # noqa: E402
_VT.MODE_HOOK = lambda: None   # BIRTHGATE: this suite tests the batch mechanics; the birth gate is tests/test_verticals_1130 (V13 / V15)
CI.dataset = lambda *a, **k: {"clusters": [{"id": "C5", "label": "Talking head", "dna": {"situation": "she sits facing the camera",
                                                                                         "central_action": "she talks to him"}}]}
import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "source_clusters.log"
import source_supply as SS  # noqa: E402
SS.active_fit = lambda: {"icp": "ICP-01", "pos": "POS-01"}
import pattern_batch as PB  # noqa: E402

ST = {"discovered": {"NC30": {"id": "NC30", "name": "car_song", "live": False, "bank": {"state": "watch"},
                              "dna": {"situation": "she drives a car alone at night", "central_action": "she sings a love song loudly",
                                      "hook": "pov he is in the passenger seat", "payoff": "he laughs with her"}}},
      "merged": {}, "archived": {}}
SVF.CLUSTERS.write_text(json.dumps(ST))
SVF.STORE.write_text(json.dumps({"records": {"K1": {"status": "judged", "reader": SVF.READER, "fits": {"C5": 40}, "analysis_id": "old",
                                                    "us": {"score": 50}, "icp": {"pass": True}, "positioning": {"pass": True}}}}))
WEEK, K, RID = "2026-W48", 1, "pattern-2026-W48-p1"
PART = {"k": 1, "file": "batch-2026-W48-p1.md", "request_id": RID, "codes": ["K1", "K2", "K3", "K4"], "pairs": [["NC30", "C5"]]}
(TMP / "pattern_batches.json").write_text(json.dumps({"weeks": {WEEK: {"parts": [PART]}}}))


def us(a=25, b=20, c=15):
    return {"language": a, "cultural_specificity": b, "non_primitive_hook": c}


NEWP = {"ref": "new:1", "name": "kitchen taste test", "situation": "she cooks pasta alone in a small kitchen",
        "central_action": "she tastes the sauce and feeds him a spoon", "hook": "pov you walk into the kitchen",
        "format": "pov_skit", "payoff": "he says it is the best he ever had"}


def result(**kw):
    r = {"week": WEEK, "part": 1, "patterns": [dict(NEWP)],
         "reels": [{"code": "K1", "pattern": "C5", "fit": 80, "us": us()}, {"code": "K2", "pattern": "new:1", "fit": 85, "us": us()},
                   {"code": "K3", "pattern": "NC30", "fit": 70, "us": us()}, {"code": "K4", "pattern": "none", "fit": 0, "us": us()}],
         "pairs": [{"a": "NC30", "b": "C5", "same": False, "why": "car singing vs talking head"}]}
    r.update(kw)
    return r


def digest():
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted(TMP.glob("*.json")))).hexdigest()


def refused(res, rid=RID, by="analyst"):
    before = digest()
    try:
        PB.save(res, by=by, request_id=rid)
        return None, digest() == before
    except PB.Refused as e:
        return str(e), digest() == before
    except Exception as e:  # noqa: BLE001
        return f"ERR {type(e).__name__}: {e}", digest() == before


# ---- R1
r1 = result()
r1["reels"][2]["pattern"] = "NC99"
why, clean = refused(r1)
check("R1 an unknown pattern id is refused (nothing written)", bool(why) and "NC99" in why and not why.startswith("ERR") and clean, why)
# ---- R2
r2 = result()
r2["patterns"][0].pop("payoff")
why, clean = refused(r2)
check("R2 a new pattern missing its payoff is refused", bool(why) and "payoff" in why and not why.startswith("ERR") and clean, why)
# ---- R3
dup = dict(NEWP, situation="she drives a car alone at night with him", central_action="she sings a love song loudly to him")
why, clean = refused(result(patterns=[dup]))
check("R3a a near-duplicate new pattern is refused naming the existing pattern", bool(why) and "NC30" in why and not why.startswith("ERR") and clean, why)
why2, _ = refused(result(patterns=[dict(dup, differs_from="too short")]))
check("R3b differs_from under 30 characters is still refused", bool(why2) and "NC30" in why2, why2)
# ---- R7
r7 = result()
r7["reels"] = r7["reels"][:2]
why, clean = refused(r7)
check("R7 a result missing 2 Reels is refused whole, names both, writes nothing", bool(why) and not why.startswith("ERR") and "K3" in why and "K4" in why and clean, why)
# ---- R9
why, clean = refused(result(), by="strategist")
check("R9 a save by another bot is refused", bool(why) and not why.startswith("ERR") and clean, why)
# ---- R10
why, clean = refused(result(pairs=[]))
check("R10 an unanswered pair is refused", bool(why) and "NC30" in why and not why.startswith("ERR") and clean, why)

# ---- R3c + R4 + R5 + R8: a valid save (K3 deleted since the build -> unavailable)
ok_res = result(patterns=[dict(dup, differs_from="she sings to him from the driver seat, not to the camera alone")])
ok_res["reels"][1]["pattern"] = "new:1"
ok_res["reels"][2] = {"code": "K3", "pattern": "unavailable", "note": "deleted"}
try:
    out = PB.save(ok_res, by="Analyst Worker 2", request_id=RID)
except Exception as e:  # noqa: BLE001
    out = {"error": f"{type(e).__name__}: {e}"}
st = json.loads(SVF.CLUSTERS.read_text())
new_id = (out.get("new_patterns") or {}).get("new:1")
row = st["discovered"].get(new_id or "?") or {}
check("R3c accepted with differs_from of 30+ characters", bool(new_id) and row.get("differs_from"), out)
import test_plan as TP  # noqa: E402
pool = TP.pool({"source_clusters": st, "source_supply": {}, "stage_a_hold": {}}, set())
check("R4 the new pattern is a watch row, not judged, not plannable", row.get("bank", {}).get("state") == "watch" and not row.get("live")
      and new_id not in SVF.judge_ids() and new_id not in [o["cluster"] for o in pool], (row, SVF.judge_ids()))
recs = json.loads(SVF.STORE.read_text())["records"]
check("R5 each read Reel has a fit record with analysis_id == request_id", all((recs.get(c) or {}).get("analysis_id") == RID for c in ("K1", "K2", "K4")),
      {c: (recs.get(c) or {}).get("analysis_id") for c in ("K1", "K2", "K4")})
check("R5b the batch read keeps an earlier read's ICP / positioning and updates its fit", (recs.get("K1") or {}).get("fits", {}).get("C5") == 80
      and (recs.get("K1") or {}).get("icp", {}).get("pass") is True, recs.get("K1"))
check("R5c a new pattern's Reel is scored against the new id", (recs.get("K2") or {}).get("fits", {}).get(new_id or "?") == 85, recs.get("K2"))
check("R8 a Reel deleted since the build is accepted as unavailable, no record", "K3" not in recs and "K3" in (out.get("unavailable") or []), out)
# ---- R6
before = digest()
try:
    again = PB.save(ok_res, by="analyst", request_id=RID)
except Exception as e:  # noqa: BLE001
    again = {"error": repr(e)}
check("R6 the same request id again returns the first answer and writes nothing", again.get("new_patterns") == out.get("new_patterns")
      and again.get("again") and digest() == before, again)

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
