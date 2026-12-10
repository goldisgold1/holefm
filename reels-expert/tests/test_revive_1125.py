"""upbank-1125 Task 3.2 + Owner answer 2: archived clusters come back per model, BY THEMSELVES when the rule passes. Temp dirs only.
 V1 an archived cluster that passes the gate and has an open square for a live model comes back by itself (into the bank), once
 V1b one that every live model already failed stays archived (nothing to gain)
 V2 Vincent's revive of one that misses the gate puts it on the watch list, not in the bank
 V3 revive by Elle is refused
 V4 after the comeback the M1 cell still shows its old fail and M2 shows "not tried"
 V5 a merged id is never offered
 V6 Undo of a comeback puts it back in the archive (its archive line restored)
 V7 switch off: nothing comes back (listed under would)
Usage: python tests/test_revive_1125.py [core_dir]
"""
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="rv-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def sw(on):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"bank_gate": on, "per_model": True}}))
    import upstream_switches as US
    US.forget()


sw(True)
import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "log"
import cluster_bank as CB  # noqa: E402

NOW = datetime(2026, 11, 26, 5, 0, tzinfo=timezone.utc)
MODELS = {"models": {"M1": {"name": "Scarlett", "status": "live"}, "M2": {"name": "Vivian", "status": "launching"}}}
ACCS = [{"profile_id": "s1", "model": "M1"}, {"profile_id": "v1", "model": "M2"}]


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


REELS, RECS = {}, {}
n = 0
for cid in ("NC60", "NC61"):
    for back in range(1, 6):
        for j in range(5):
            n += 1
            code = f"{cid}-{n:03d}"
            REELS[code] = {"code": code, "creator": f"c{n % 6}", "posted_at": iso(NOW - timedelta(days=7 * back)), "duration": 12}
            RECS[code] = {"status": "judged", "fits": {cid: 80}, "us": {"score": 70}}
DNA = {"situation": "she sits in a parked car", "central_action": "she reads his texts out loud"}
ST = {"discovered": {"NC60": {"id": "NC60", "name": "car_texts", "live": False, "dna": DNA}, "NC61": {"id": "NC61", "name": "car_texts_2", "live": False, "dna": DNA},
                     "NC62": {"id": "NC62", "name": "thin_one", "live": False, "dna": DNA}, "NC63": {"id": "NC63", "name": "gone", "live": False, "dna": DNA}},
      "merged": {"NC63": {"into": "NC60"}},
      "archived": {"NC60": {"at": "2026-10-27T13:55:00Z", "by": "F.M-2q", "why": "old"}, "NC61": {"at": "2026-10-27", "by": "x", "why": "old"},
                   "NC62": {"at": "2026-10-27", "by": "x", "why": "old"}, "NC63": {"at": "2026-10-27", "by": "x", "why": "old"}}}
CAMPS = [{"id": "t1", "profile_id": "s1", "strategy_cluster": {"id": "NC60"}, "ofm_stage": "stage_a", "failed": {"at": "x"}},
         {"id": "t2", "profile_id": "s1", "strategy_cluster": {"id": "NC61"}, "ofm_stage": "stage_a", "failed": {"at": "x"}},
         {"id": "t3", "profile_id": "v1", "strategy_cluster": {"id": "NC61"}, "ofm_stage": "stage_a", "failed": {"at": "x"}}]
import models as M  # noqa: E402
M.load = lambda: copy.deepcopy(MODELS)
M.accounts = lambda d=None, include_archived=False: copy.deepcopy(ACCS)


def inputs():
    return {"recs": RECS, "reels": REELS, "supply": {}, "picks": {}, "st": CB.load(), "camps": CAMPS, "accounts": ACCS, "dead": frozenset(),
            "hold": {"keep": []}}


SVF.CLUSTERS.write_text(json.dumps(ST))
try:
    cands = CB.revive_candidates(CB.load(), NOW, inputs())
    cids = [c["cluster"] for c in cands]
except Exception as e:  # noqa: BLE001
    cands, cids = repr(e), []
check("V5 a merged id is never offered", "NC63" not in cids and "NC60" in cids, cands)
sw(False)
try:
    o7 = CB.auto_run(now=NOW, inputs=inputs())
    v7 = (CB.state_of("NC60", CB.load()), any("revive" == m["kind"] and m["cluster"] == "NC60" for m in o7.get("would") or []))
except Exception as e:  # noqa: BLE001
    v7 = repr(e)
check("V7 switch off: nothing comes back; the move is listed under would", v7 == ("archived", True), v7)
sw(True)
try:
    CB.auto_run(now=NOW, inputs=inputs())
    st1 = CB.load()
    CB.auto_run(now=NOW + timedelta(hours=1), inputs=inputs())
    revs = [a for a in CB.actions() if a.get("kind") == "revive"]
    v1 = (CB.state_of("NC60", st1), CB.state_of("NC61", st1), [a["cluster"] for a in revs])
except Exception as e:  # noqa: BLE001
    v1 = repr(e)
check("V1 an archived cluster passing the gate with an open square comes back by itself, once", isinstance(v1, tuple) and v1[0] == "bank" and v1[2] == ["NC60"], v1)
check("V1b one every live model already failed stays archived", isinstance(v1, tuple) and v1[1] == "archived", v1)
a = next((x for x in CB.actions() if x.get("kind") == "revive"), {})
check("V1c its line says who it is open for", "Vivian" in str(a.get("why")) or "Vivian" in json.dumps(a.get("evidence")), a)
sq = CB.squares(CAMPS, MODELS, CB.load(), {}, {}, {"M1": {}, "M2": {}}, accounts=ACCS)
row = next((r for r in sq["rows"] if r["cluster"] == "NC60"), {})
check("V4 after the comeback M1 still shows its old fail, M2 shows not tried", (row.get("cells") or {}).get("M1", {}).get("state") == "failed here"
      and (row.get("cells") or {}).get("M2", {}).get("state") == "not tried", row)
try:
    CB.revive("NC62", "Elle")
    v3 = False
except PermissionError:
    v3 = True
check("V3 revive by Elle is refused", v3)
try:
    r2 = CB.revive("NC62", "Vincent", words="bring it back to watch")
    v2 = CB.state_of("NC62", CB.load())
except Exception as e:  # noqa: BLE001
    v2 = repr(e)
check("V2 Vincent's revive of one that misses the gate -> watch list", v2 == "watch", v2)
try:
    CB.undo(a.get("id"), "Vincent")
    st6 = CB.load()
    v6 = (CB.state_of("NC60", st6), (st6.get("archived") or {}).get("NC60", {}).get("by"))
except Exception as e:  # noqa: BLE001
    v6 = repr(e)
check("V6 Undo of a comeback re-archives it with its old archive line", v6 == ("archived", "F.M-2q"), v6)

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
