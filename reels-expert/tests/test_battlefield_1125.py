"""upbank-1125 Task 3.1: squares (cluster x model x position), derived and read-only (core/cluster_bank.squares / battlefield).
 S1 a cluster in main posting for M1 -> that state for M1, "not tried" for M2
 S2 a failed test on an M1 account -> "failed here" for M1 only
 S3 a queued pick -> "next first test"
 S4 a held cluster -> "held here" only for the model in the hold
 S5 a fail under the earlier position with M1 now on the next one -> open ("failed with her earlier position"), history kept
 S6 a draft model has no column
 S7 two merged clusters each with a test -> one row, both tests listed; a pass is never hidden by the other's fail
 S8 Elle's payload has no position text and no test details beyond states
 S9 the function writes no file (temp dir unchanged)
 S10 an account warm-up (qualification) test is not a cluster result
 S11 a carousel test is not a Reel cluster square (the carousel lane is its own)
 S12 before the bank has measured a cluster, its source count falls back to source_supply's usable
Usage: python tests/test_battlefield_1125.py [core_dir]
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="bf-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"per_model": True}}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import cluster_bank as CB  # noqa: E402

MODELS = {"models": {"M1": {"name": "Scarlett", "status": "live"}, "M2": {"name": "Vivian", "status": "launching"},
                     "M3": {"name": "Draft girl", "status": "draft"}}}
ACCS = [{"profile_id": "s1", "model": "M1", "handle": "scar.one"}, {"profile_id": "s2", "model": "M1", "handle": "scar.two"},
        {"profile_id": "v1", "model": "M2", "handle": "viv.one"}]
ST = {"discovered": {"NC40": {"name": "kitchen_taste", "live": True, "bank": {"state": "bank", "have": {"usable": 22}}},
                     "NC41": {"name": "car_song", "live": True, "bank": {"state": "watch", "have": {"usable": 9}}},
                     "NC42": {"name": "old_merged", "live": True}, "NC43": {"name": "held_one", "live": True}},
      "merged": {"NC42": {"into": "NC40"}}, "archived": {},
      "catalog_bank": {"C5": {"state": "bank", "have": {"usable": 134}}}}
CAMPS = [{"id": "t1", "profile_id": "s1", "strategy_cluster": {"id": "C5"}, "ofm_stage": "production", "created_at": "2026-11-01"},
         {"id": "t2", "profile_id": "s2", "strategy_cluster": {"id": "NC41"}, "ofm_stage": "stage_a", "failed": {"at": "x"}, "position": "POS-02",
          "created_at": "2026-11-10"},
         {"id": "t3", "profile_id": "s1", "strategy_cluster": {"id": "NC42"}, "ofm_stage": "stage_a", "failed": {"at": "x"}, "position": "POS-02",
          "created_at": "2026-11-12"},
         {"id": "t4", "profile_id": "s2", "strategy_cluster": {"id": "NC40"}, "ofm_stage": "stage_a", "position": "POS-02",
          "qualification_read": {"decision": {"value": "PASS"}}, "created_at": "2026-11-05"},
         {"id": "t5", "profile_id": "v1", "strategy_cluster": {"id": "NC43"}, "ofm_stage": "stage_a", "failed": {"at": "x"}, "position": "POS-01",
          "created_at": "2026-11-02"},
         {"id": "t6", "profile_id": "v1", "strategy_cluster": {"id": "C5"}, "ofm_stage": "account_qualification", "failed": {"at": "x"},
          "created_at": "2026-11-03"},
         {"id": "t7", "profile_id": "s1", "strategy_cluster": {"id": "CC4"}, "ofm_stage": "stage_a", "name": "Carousel test", "created_at": "2026-11-04"}]
PICKS = {"pick:v1": {"cluster_id": "NC40", "by": "Vincent", "at": "2026-11-20"}}
HOLD = {"models": {"M1": {"old": ["NC43"]}}, "keep": ["C5"]}
POS = {"M1": {"current": "POS-02"}, "M2": {"current": "POS-02"}}
before = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(TMP.glob("*")))).hexdigest()
try:
    sq = CB.squares(copy.deepcopy(CAMPS), MODELS, ST, PICKS, HOLD, POS, accounts=ACCS, supply={"NC43": {"usable": 7}})
except Exception as e:  # noqa: BLE001
    sq = {"error": repr(e), "rows": [], "models": []}
rows = {r["cluster"]: r for r in sq.get("rows") or []}


def cell(c, m):
    return ((rows.get(c) or {}).get("cells") or {}).get(m, {}).get("state")


check("S1 main posting for M1, not tried for M2", cell("C5", "M1") == "main posting" and cell("C5", "M2") == "not tried", (cell("C5", "M1"), cell("C5", "M2")))
check("S2 a failed test on an M1 account -> failed here for M1 only", cell("NC41", "M1") == "failed here" and cell("NC41", "M2") == "not tried",
      (cell("NC41", "M1"), cell("NC41", "M2")))
check("S3 a queued pick -> next first test", cell("NC40", "M2") == "next first test", cell("NC40", "M2"))
check("S4 a held cluster -> held here only for the model in the hold", cell("NC43", "M1") == "held here", (cell("NC43", "M1"), cell("NC43", "M2")))
c5 = ((rows.get("NC43") or {}).get("cells") or {}).get("M2") or {}
check("S5 a fail under her earlier position -> open, history kept", c5.get("state") == "failed with her earlier position" and c5.get("open") is True
      and any(t.get("test") == "t5" for t in c5.get("tests") or []), c5)
check("S6 a draft model has no column", [m["id"] for m in sq.get("models") or []] == ["M1", "M2"], sq.get("models"))
c7 = ((rows.get("NC40") or {}).get("cells") or {}).get("M1") or {}
check("S7 merged clusters: one row, both tests listed, the pass is not hidden by the merged one's fail", "NC42" not in rows and c7.get("state") == "passed here"
      and {t.get("test") for t in c7.get("tests") or []} == {"t3", "t4"}, c7)
check("S10 an account warm-up test is not a cluster result", not any(t.get("test") == "t6" for r in rows.values() for c in r["cells"].values()
                                                                    for t in c.get("tests") or []), rows.get("C5"))
check("S11 a carousel test is not a Reel cluster square", "CC4" not in rows, list(rows))
check("S12 no bank measure yet -> source count from source_supply", (rows.get("NC43") or {}).get("have") == 7 and (rows.get("NC40") or {}).get("have") == 22,
      ((rows.get("NC43") or {}).get("have"), (rows.get("NC40") or {}).get("have")))
try:
    el = CB.squares_for(sq, "Elle")
    txt = json.dumps(el)
    s8 = ("POS-" not in txt and "position" not in txt.lower() and not any(c.get("tests") for r in el["rows"] for c in r["cells"].values())
          and all(set(r) <= {"cluster", "name", "state", "have", "cells"} for r in el["rows"]))
except Exception as e:  # noqa: BLE001
    s8, txt = False, repr(e)
check("S8 Elle's payload: names + states + source counts only, no position text", s8, txt[:400])
after = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(TMP.glob("*")))).hexdigest()
check("S9 squares writes no file", before == after)

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
