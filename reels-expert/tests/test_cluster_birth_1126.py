"""upstream-1126 (Vincent Nov 26 "Yes, plan and build"; plan: "New clusters need 5 Reels from 3 creators, not 3"): 22 of 24 new
clusters were born from exactly 3 Reels, with near-duplicates. Two writers create clusters (the Analyst's discover in
core/source_video_fit.py and core/label_clusters.py) and both used 3 Reels / 2 creators. Rule R-CLUSTER-BIRTH sets ONE bar for both
writers; until it is live in the Monday window both keep the old bar (held behind the upstream switch cluster_birth).
 B1 rule not live -> (3, 2)
 B2 rule live with its value -> (5, 3)
 B3 label_clusters.ready follows the bar
 B4 the Analyst's discover follows the bar (4 Reels from 3 creators: born under the old bar, not under the new one)
Usage: python tests/test_cluster_birth_1126.py"""
import json, os, sys, tempfile, types
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cb-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
os.environ["LABEL_CLUSTERS_STATE_DIR"] = str(TMP)
sys.path.insert(0, "/home/admin/reels-expert/core")
import upstream_switches as US  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


RULES = TMP / "rules_of_record.json"
US.RULES = RULES


def rules(rows):
    RULES.write_text(json.dumps({"rules": rows}))
    US.forget()


LIVE = [{"id": "R-CLUSTER-BIRTH", "value": {"min_reels": 5, "min_creators": 3}}]

rules([])
check("B1 rule not live -> old bar (3, 2)", US.birth_bar((3, 2)) == (3, 2), US.birth_bar((3, 2)))
rules(LIVE)
check("B2 rule live -> (5, 3)", US.birth_bar((3, 2)) == (5, 3), US.birth_bar((3, 2)))

import label_clusters as LC  # noqa: E402
g = {"codes": ["a", "b", "c", "d"], "handles": ["x", "y", "z"]}
rules([])
check("B3 old bar: 4 Reels / 3 creators is ready", LC.ready(g) is True)
rules(LIVE)
check("B3 new bar: 4 Reels / 3 creators is not ready", LC.ready(g) is False)
check("B3 new bar: 5 Reels / 3 creators is ready", LC.ready({"codes": list("abcde"), "handles": ["x", "y", "z"]}) is True)

import source_video_fit as SVF  # noqa: E402
sys.modules["cluster_merge"] = types.SimpleNamespace(similar_new=lambda key, st: None)
recs, items = {}, []
for i, h in enumerate(["x", "x", "y", "z"]):
    code = f"r{i}"
    recs[code] = {"complete": True, "new_pattern": {"key": "mirror outfit reveal", "label": "Mirror reveal"},
                  "dna": {"situation": "mirror", "central_action": "reveal"}, "fits": {}, "judged_against": []}
    items.append({"content_id": f"ig:{code}", "handle": h})
SVF.load = lambda: {"records": recs}
SVF._read = lambda p, default=None: {"items": items}
SVF.is_grok = lambda r: True
SVF.cluster_state = lambda: {"discovered": {}}
rules([])
made_old = SVF.discover(log=lambda *a: None, dry=True)
check("B4 old bar: the Analyst makes the cluster", len(made_old) == 1, made_old)
rules(LIVE)
made_new = SVF.discover(log=lambda *a: None, dry=True)
check("B4 new bar: the Analyst holds it (4 Reels < 5)", made_new == [], made_new)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
