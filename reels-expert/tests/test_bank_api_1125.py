"""upbank-1125 Phase 3: the bank API the Board cards will call (core/cluster_bank.api_get / api_post; routes /api/bank/v1*). Temp dirs only.
 A1 every write route refuses Elle and bots (403) except Add all passed, which refuses bots only
 A2 Elle's payload has no gate reasons, no evidence, no position words; Vincent's has the notices with can_undo
 A3 no code (NC9, POS-02, camp_1, R-...) in any text a person reads (codes stay in id / cluster fields)
 A4 the review popup (action detail) is Vincent's and carries the evidence
 A5 POST undo through the API restores the cluster
Usage: python tests/test_bank_api_1125.py [core_dir]
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
TMP = Path(tempfile.mkdtemp(prefix="ba-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"bank_gate": True}}))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import source_video_fit as SVF  # noqa: E402
SVF.STORE = TMP / "source_video_fit.json"
SVF.CLUSTERS = TMP / "source_clusters.json"
SVF.CLUSTER_LOG = TMP / "log"
import cluster_bank as CB  # noqa: E402
import plain_names as PN  # noqa: E402
PN.names = lambda: {"NC40": "Kitchen taste test", "NC41": "Car song"}
CB.battlefield = lambda person: {"models": [{"id": "M1", "name": "Scarlett"}], "rows": []}
CB.health_live = lambda now=None: {"rows": [], "faults": [], "polaris": 1}
CB.revive_candidates = lambda *a, **k: []
CB.main_posting = lambda hold=None, camps=None: set()
ST = {"discovered": {"NC40": {"name": "kitchen_taste", "live": False, "bank": {"state": "watch", "have": {"usable": 25, "creators": 6},
                              "weeks": {}, "first_week": "2026-W40"}},
                     "NC41": {"name": "car_song", "live": True, "bank": {"state": "bank", "have": {"usable": 30, "creators": 7}}}},
      "merged": {}, "archived": {}}
SVF.CLUSTERS.write_text(json.dumps(ST))
NOW = datetime.now(timezone.utc)
CB.enter("NC40", CB.AUTO, now=NOW, why="passed the bank gate (NC40, POS-02, R-BANK-GATE)", evidence={"gate": {"pass": True}})
aid = CB.actions()[0]["id"]

# A1
codes = {}
for p, body in (("undo", {"id": aid}), ("override", {"cluster": "NC41", "state": "watch", "words": "because"}), ("release", {"cluster": "NC41"}),
                ("revive", {"cluster": "NC41"}), ("unmerge", {"cluster": "NC41"})):
    codes[p] = (CB.api_post(f"/api/bank/v1/{p}", body, "Elle")[1], CB.api_post(f"/api/bank/v1/{p}", body, "analyst")[1])
ap_bot = CB.api_post("/api/bank/v1/add-passed", {"dry": True}, "strategist")[1]
check("A1 write routes refuse Elle and bots; Add all passed refuses bots only", all(v == (403, 403) for v in codes.values()) and ap_bot == 403, (codes, ap_bot))
# A2 / A3
ve, ce = CB.api_get("/api/bank/v1", {}, "Vincent")
el, cl = CB.api_get("/api/bank/v1", {}, "Elle")
txt_el = json.dumps(el)
check("A2 Elle's payload: no gate reasons, evidence or position words; Vincent's notices carry can_undo",
      cl == 200 and ce == 200 and "why" not in txt_el and "evidence" not in txt_el and "position" not in txt_el.lower()
      and any(n.get("can_undo") for n in ve.get("notices") or []), (el, ve.get("notices")))


def texts(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("id", "cluster", "kind", "at", "by") and isinstance(v, str):
                continue
            texts(v, out)
    elif isinstance(o, list):
        for v in o:
            texts(v, out)
    elif isinstance(o, str):
        out.append(o)
    return out


bad = [t for t in texts(ve, []) + texts(el, []) if re.search(r"\b(NC|C)\d+\b|POS-\d+|camp_\d+|\bR-[A-Z]", t)]
check("A3 no code in any text a person reads", not bad, bad)
# A4
d, c4 = CB.api_get("/api/bank/v1/action", {"id": [aid]}, "Vincent")
d2, c4e = CB.api_get("/api/bank/v1/action", {"id": [aid]}, "Elle")
check("A4 the review popup is Vincent's and carries the evidence", c4 == 200 and (d.get("evidence") or {}).get("gate", {}).get("pass") is True and c4e == 403, (d, c4e))
# A5
r5, c5 = CB.api_post("/api/bank/v1/undo", {"id": aid}, "Vincent")
check("A5 POST undo restores the cluster", c5 == 200 and CB.state_of("NC40", CB.load()) == "watch", (r5, c5))

print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
