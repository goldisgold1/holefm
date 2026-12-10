"""upbank-1125 Task 2.4 + Owner answer 2: bank-wide weekly dedupe (core/cluster_merge.pairs / apply_pair / unmerge). Temp dirs only.
 D1 two rows with the same structure under different names are paired
 D2 a pair ruled apart is never listed again
 D3 merging keeps every source and every test of both (fit records untouched; ids resolve to the survivor)
 D4 a main-posting cluster as source is refused: the merge goes the other way
 D5 unmerge restores both rows (Vincent only) and the pair is not merged again
 D6 names never decide: same name, different structure -> not paired
 D7 (Owner answer 2) a source with a finished test IS merged by itself, its test untouched, one audit line with Undo
 D8 after a merge source_supply.supply for the surviving id counts the library rows still filed under the old id (switch on)
 D9 switch off: nothing is merged (the answer says when it starts)
 D10 both clusters in use (main posting / running test) -> no merge, one audit line for review
 D11 Undo of the merge action restores both rows
Usage: python tests/test_bank_dedupe_1125.py [core_dir]
"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="dd-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def sw(on):
    (TMP / "upstream.json").write_text(json.dumps({"switches": {"bank_gate": on}}))
    import upstream_switches as US
    US.forget()


sw(True)
import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "source_clusters.log"
import cluster_bank as CB  # noqa: E402
import cluster_merge as CM  # noqa: E402

CAR = {"situation": "she drives a car alone at night", "central_action": "she sings a love song loudly"}
PATS = [{"id": "NC30", "name": "Car song", **CAR}, {"id": "NC34", "name": "Night drive karaoke", "situation": "alone in her car at night she drives",
                                                     "central_action": "she sings loudly a love song"},
        {"id": "NC31", "name": "Car song", "situation": "she cooks pasta in a kitchen", "central_action": "she tastes the sauce"},
        {"id": "NC32", "name": "Dog walk", "situation": "she walks the dog in a park", "central_action": "she waves at the camera"}]
try:
    pr = CM.pairs(PATS, set())
except Exception as e:  # noqa: BLE001
    pr = repr(e)
keys = [tuple(sorted(p[:2])) for p in pr] if isinstance(pr, list) else pr
check("D1 same structure under different names -> paired", isinstance(keys, list) and ("NC30", "NC34") in keys, pr)
check("D6 same name, different structure -> not paired", isinstance(keys, list) and ("NC30", "NC31") not in keys, pr)
try:
    pr2 = CM.pairs(PATS, {("NC30", "NC34")})
except Exception as e:  # noqa: BLE001
    pr2 = repr(e)
check("D2 a pair ruled apart is never listed again", isinstance(pr2, list) and not pr2, pr2)


def row(cid, created, **kw):
    return {"id": cid, "name": cid.lower(), "live": True, "created_at": created, "dna": dict(CAR), "bank": {"state": "watch"}, **kw}


ST = {"discovered": {"NC30": row("NC30", "2026-11-01T00:00:00Z"), "NC34": row("NC34", "2026-11-20T00:00:00Z"),
                     "NC40": row("NC40", "2026-11-02T00:00:00Z"), "NC41": row("NC41", "2026-11-21T00:00:00Z"),
                     "NC50": row("NC50", "2026-11-03T00:00:00Z"), "NC51": row("NC51", "2026-11-22T00:00:00Z")},
      "merged": {}, "archived": {}}
CAMPS = [{"id": "t1", "profile_id": "p1", "strategy_cluster": {"id": "NC34"}, "ofm_stage": "stage_a", "failed": {"at": "x"}},
         {"id": "t2", "profile_id": "p1", "strategy_cluster": {"id": "NC41"}, "ofm_stage": "production"},
         {"id": "t3", "profile_id": "p1", "strategy_cluster": {"id": "NC50"}, "ofm_stage": "production"},
         {"id": "t4", "profile_id": "p2", "strategy_cluster": {"id": "NC51"}, "ofm_stage": "stage_a"}]
RECS = {"R1": {"status": "judged", "fits": {"NC34": 80}}, "R2": {"status": "judged", "fits": {"NC30": 70}}}
SVF.CLUSTERS.write_text(json.dumps(ST))
SVF.STORE.write_text(json.dumps({"records": RECS}))
CM._camps = lambda: copy.deepcopy(CAMPS)
CB.main_posting = lambda hold=None, camps=None: {"NC41", "NC50"}

# ---- D7 + D3
try:
    r7 = CM.apply_pair("NC30", "NC34", True, "same car karaoke", "analyst")
    st = json.loads(SVF.CLUSTERS.read_text())
    acts = [a for a in CB.actions() if a.get("kind") == "merge" and a.get("cluster") == "NC34"]
except Exception as e:  # noqa: BLE001
    r7, st, acts = {"error": repr(e)}, {}, []
check("D7 a source with a finished test is merged by itself (newer into older), one audit line", (st.get("merged") or {}).get("NC34", {}).get("into") == "NC30"
      and len(acts) == 1 and acts[0].get("into") == "NC30", (r7, st.get("merged"), acts))
recs = json.loads(SVF.STORE.read_text())["records"]
check("D3 nothing is rewritten: fit records and the test keep their ids, both resolve to the survivor", recs == RECS and SVF.resolve("NC34") == "NC30"
      and CM._camps()[0]["strategy_cluster"]["id"] == "NC34", (recs, SVF.resolve("NC34")))
# ---- D4
try:
    r4 = CM.apply_pair("NC41", "NC40", True, "same", "analyst")   # NC41 is newer but in main posting -> NC40 into NC41
    st = json.loads(SVF.CLUSTERS.read_text())
except Exception as e:  # noqa: BLE001
    r4, st = {"error": repr(e)}, {}
check("D4 a main-posting cluster is never the source: the merge goes the other way", (st.get("merged") or {}).get("NC40", {}).get("into") == "NC41"
      and "NC41" not in (st.get("merged") or {}), (r4, st.get("merged")))
# ---- D10
n_before = len(CB.actions())
try:
    r10 = CM.apply_pair("NC50", "NC51", True, "same", "analyst")   # NC50 main posting, NC51 in a running test
    st = json.loads(SVF.CLUSTERS.read_text())
except Exception as e:  # noqa: BLE001
    r10, st = {"error": repr(e)}, {}
held = [a for a in CB.actions() if a.get("kind") == "merge_held"]
check("D10 both in use -> no merge, one audit line for review", "NC50" not in (st.get("merged") or {}) and "NC51" not in (st.get("merged") or {})
      and len(held) == 1 and len(CB.actions()) == n_before + 1, (r10, held))
# ---- D5
try:
    CM.unmerge("NC40", "Elle")
    d5a = False
except PermissionError:
    d5a = True
try:
    CM.unmerge("NC40", "Vincent")
    st = json.loads(SVF.CLUSTERS.read_text())
    again = CM.pairs([{"id": "NC40", **CAR}, {"id": "NC41", **CAR}], {tuple(sorted(x)) for x in st.get("apart") or []})
    d5 = ("NC40" not in st["merged"], "NC40" in st["discovered"] and "NC41" in st["discovered"], again)
except Exception as e:  # noqa: BLE001
    d5 = repr(e)
check("D5 unmerge (Vincent only) restores both rows and the pair is not offered again", d5a and d5 == (True, True, []), (d5a, d5))
# ---- D11
mid = next((a["id"] for a in CB.actions() if a.get("kind") == "merge" and a.get("cluster") == "NC34"), None)
try:
    CB.undo(mid, "Vincent")
    st = json.loads(SVF.CLUSTERS.read_text())
    d11 = ("NC34" not in st["merged"], SVF.resolve("NC34"), bool(next(a for a in CB.actions() if a["id"] == mid).get("undone")))
except Exception as e:  # noqa: BLE001
    d11 = repr(e)
check("D11 Undo of the merge restores both rows", d11 == (True, "NC34", True), d11)
# ---- D9
sw(False)
try:
    r9 = CM.apply_pair("NC30", "NC34", True, "same", "analyst")
    st = json.loads(SVF.CLUSTERS.read_text())
    d9 = ("NC34" not in st["merged"], r9.get("applied"))
except Exception as e:  # noqa: BLE001
    d9 = repr(e)
check("D9 switch off: not merged, the answer says it waits for the bank rule", d9 == (True, False), (d9, locals().get("r9")))
sw(True)
# ---- D8
import source_supply as SS  # noqa: E402
st = json.loads(SVF.CLUSTERS.read_text())
st["merged"]["NC34"] = {"into": "NC30"}
SVF.CLUSTERS.write_text(json.dumps(st))
SS.person_picks = lambda: {}
SS.dead_codes = lambda: frozenset()
lib = [{"url": "https://www.instagram.com/reel/AAAAA1/", "normalized_cluster_id": "NC34", "us_fit_score": 70},
       {"url": "https://www.instagram.com/reel/AAAAA2/", "normalized_cluster_id": "NC30", "us_fit_score": 70}]
try:
    sup = SS.supply("NC30", lib, "", 60)
    d8 = sup["usable"]
except Exception as e:  # noqa: BLE001
    d8 = repr(e)
check("D8 the survivor's supply counts library rows filed under the merged id", d8 == 2, d8)

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
