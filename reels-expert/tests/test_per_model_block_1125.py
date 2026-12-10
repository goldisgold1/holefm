"""upbank-1125 Task 0.8: a test blocks a cluster only for its own model (the global-kill places). Stubs + temp files only.
 P1 a cluster tested on a Scarlett account is "tested before" for Scarlett and plannable for Vivian (pool(..., model="M2") ready)
 P2 _hold_old("M1") returns the held ids, _hold_old("M2") is empty
 P3 rank_clusters for an M2 account ranks a cluster held + parked for M1 (and the M1 account does not)
 P4 the archive proposal counts only accounts of the same model and words it "failed with <model>", never "archive"
 P5 autoloop._park writes parked_for: <model> on the campaign (S.upsert_campaign, call only) and its line names the model
 P6 the hold migration is idempotent and moves today's "old" list under M1 (keep kept)
 P7 one live model: pools, next_short, stagea_ready skip and _no_new_clusters are the same as before (flat vs migrated hold)
 P8 switch off (R-CLUSTER-PER-MODEL not live): the old global block runs unchanged (held + tested for every model, old archive step)
Usage: python tests/test_per_model_block_1125.py [core_dir]
"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="pm-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text('{"switches": {"per_model": true}}')   # on: R-CLUSTER-PER-MODEL not live yet
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import models as M  # noqa: E402
MODELS = {"models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live"}, "M2": {"id": "M2", "name": "Vivian", "status": "launching"}},
          "accounts": {}}
ACCS = [{"profile_id": "s1", "model": "M1"}, {"profile_id": "s2", "model": "M1"}, {"profile_id": "v1", "model": "M2"}]
M.load = lambda: copy.deepcopy(MODELS)
M.accounts = lambda d=None, include_archived=False: copy.deepcopy(ACCS)
import cluster_bank as CB  # noqa: E402
import test_plan as TP  # noqa: E402
import next_test as NT  # noqa: E402

FLAT = {"keep": ["C2", "C5"], "old": ["C1", "C3", "NC3", "NC9"], "at": "2026-11-12T19:50:41Z"}
TESTS = [{"id": "t1", "profile_id": "s1", "strategy_cluster": {"id": "NC11"}, "name": "Stage A"},
         {"id": "t2", "profile_id": "s1", "strategy_cluster": {"id": "NC9"}, "failed": {"at": "x"}, "parked": True}]
SRC = {"source_clusters": {"discovered": {"NC11": {"live": True, "name": "bed_goodnight_pov"}, "NC12": {"live": True, "name": "car_song"},
                                          "NC9": {"live": True, "name": "old_one"}}, "archived": {}},
       "source_supply": {"NC11": {"usable": 16, "in_use": 0}, "NC12": {"usable": 15, "in_use": 0}, "NC9": {"usable": 20, "in_use": 0}},
       "stage_a_hold": copy.deepcopy(FLAT)}

# ---- P1
import state as S  # noqa: E402
import tests_board as TB  # noqa: E402
S.get_campaigns = lambda *a, **k: copy.deepcopy(TESTS)
try:
    t_all, t_m1, t_m2 = TP.tested_live(), TP.tested_live("M1"), TP.tested_live("M2")
except TypeError as exc:
    t_all = t_m1 = t_m2 = {"error": repr(exc)}
check("P1 tested_live(model): Scarlett's tests count for Scarlett only", t_m1 == {"NC11", "NC9"} and t_m2 == set() and t_all == {"NC11", "NC9"},
      (t_all, t_m1, t_m2))
try:
    p1 = {o["cluster"]: o for o in TP.pool(SRC, t_m1, {}, model="M1")}
    p2 = {o["cluster"]: o for o in TP.pool(SRC, t_m2, {}, model="M2")}
except TypeError as exc:
    p1 = p2 = {"error": repr(exc)}
check("P1 Scarlett: NC11 tested before", (p1.get("NC11") or {}).get("why") == "tested before", p1)
check("P1 Vivian: NC11 ready", (p2.get("NC11") or {}).get("ready") is True, p2)
check("P1 Vivian: NC9 (held + parked for Scarlett) is in her pool and ready", (p2.get("NC9") or {}).get("ready") is True, p2)
check("P1 Scarlett: NC9 held, not in her pool", "NC9" not in p1, sorted(p1))

# ---- P2
hf = TMP / "stage_a_hold.json"
hf.write_text(json.dumps(FLAT))
NT.HOLD_FILE = hf
try:
    h1, h2 = NT._hold_old("M1"), NT._hold_old("M2")
except TypeError as exc:
    h1 = h2 = {"error": repr(exc)}
check("P2 _hold_old('M1') = the held ids, _hold_old('M2') empty", h1 == {"C1", "C3", "NC3", "NC9"} and h2 == set(), (h1, h2))

# ---- P3
import cluster_intelligence as CI  # noqa: E402
CI.dataset = lambda *a, **k: {"clusters": [{"id": "NC9", "label": "Old one", "evidence_level": "UNPROVEN"},
                                           {"id": "NC12", "label": "Car song", "evidence_level": "UNPROVEN"}]}
try:
    import job_exclusions as JX  # noqa: E402
    JX.clusters = lambda: []
except Exception:  # noqa: BLE001
    pass
r_v = [x["cluster_id"] for x in NT.rank_clusters("v1", copy.deepcopy(TESTS), None, set(), limit=10)]
r_s = [x["cluster_id"] for x in NT.rank_clusters("s2", copy.deepcopy(TESTS), None, set(), limit=10)]
check("P3 a Vivian account ranks NC9 (held + parked for Scarlett)", "NC9" in r_v, r_v)
check("P3 a Scarlett account does not rank NC9 (held for her)", "NC9" not in r_s and "NC12" in r_s, r_s)

# ---- P4
pt = [{"id": "a", "profile_id": "s1", "strategy_cluster": {"id": "NC12"}}, {"id": "b", "profile_id": "s2", "strategy_cluster": {"id": "NC12"}},
      {"id": "c", "profile_id": "s1", "strategy_cluster": {"id": "NC11"}}, {"id": "d", "profile_id": "v1", "strategy_cluster": {"id": "NC11"}}]
ver = {k: {"next_action": "PARK_CANDIDATE"} for k in "abcd"}
st = NT.archive_steps(pt, ver)
txt = json.dumps(st)
check("P4 parked on 2 Scarlett accounts -> one step naming Scarlett", len(st) == 1 and "Scarlett" in txt and "NC12" in txt, st)
check("P4 one Scarlett + one Vivian account -> no step (different models)", "NC11" not in txt, st)
check("P4 the step never says archive", "rchive" not in " ".join(str(s.get("title", "")) + " " + str(s.get("why", s.get("detail", ""))) for s in st), st)

# ---- P5
import autoloop as AL  # noqa: E402
import funnels as F  # noqa: E402
ups = []
F.fail_campaign = lambda tid, why, flag: {"id": tid}
S.get_campaign = lambda tid: {"id": tid, "profile_id": "s1", "failed": {"at": "x"}, "strategy_cluster": {"id": "NC12"}}
S.upsert_campaign = lambda c: ups.append(c) or c
line = AL._park("t9", "big miss")
check("P5 _park writes parked_for: M1", any(u.get("parked_for") == "M1" for u in ups), ups)
check("P5 the log line names the model", "Scarlett" in line, line)

# ---- P6
m1 = CB.migrate_hold(copy.deepcopy(FLAT))
m2 = CB.migrate_hold(copy.deepcopy(m1))
check("P6 migration moves old under M1, keeps keep", m1.get("models", {}).get("M1", {}).get("old") and "old" not in m1
      and set(m1["models"]["M1"]["old"]) == set(FLAT["old"]) and m1.get("keep") == FLAT["keep"], m1)
check("P6 migration is idempotent", m1 == m2, (m1, m2))

# ---- P7: one live model
MODELS["models"]["M2"]["status"] = "draft"
SRC_M = copy.deepcopy(SRC)
SRC_M["stage_a_hold"] = copy.deepcopy(m1)
check("P7 pool with a migrated hold == pool with the flat hold (Scarlett)", TP.pool(SRC_M, t_m1, {}, model="M1") == TP.pool(SRC, t_m1, {}, model="M1")
      == TP.pool(SRC, t_m1, {}), TP.pool(SRC_M, t_m1, {}))
import supply_refill as SR  # noqa: E402
check("P7 next_short is the same with the flat and the migrated hold", SR.next_short(SRC) == SR.next_short(SRC_M), (SR.next_short(SRC), SR.next_short(SRC_M)))
check("P7 held_all with one live model == Scarlett's list", CB.held_all(m1) == {"C1", "C3", "NC3", "NC9"}, CB.held_all(m1))
MODELS["models"]["M2"]["status"] = "live"
check("P7b two live models: a cluster held only for Scarlett is open in the model-free view", CB.held_all(m1) == set(), CB.held_all(m1))

# ---- P8: switch off -> the old global block until the rule goes live
import upstream_switches as US  # noqa: E402
(TMP / "upstream.json").write_text('{"switches": {"per_model": false}}')
US.forget()
p2 = {o["cluster"]: o for o in TP.pool(SRC_M, TP.tested_live("M2"), {}, model="M2")}
check("P8 switch off: no NC9 in the second model's pool (held for all) and NC11 is tested before", "NC9" not in p2
      and (p2.get("NC11") or {}).get("why") == "tested before", p2)
check("P8 switch off: _hold_old('M2') is the global hold", NT._hold_old("M2") == {"C1", "C3", "NC3", "NC9"}, NT._hold_old("M2"))
st = NT.archive_steps(pt, ver)
check("P8 switch off: the old archive step (any 2 accounts)", len(st) == 2 and all(x["title"].startswith("Archive cluster") for x in st), st)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
