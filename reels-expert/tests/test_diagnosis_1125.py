"""upbank-1125 (Vincent, Nov 25): the diagnosis grid on the model sheet. Rows = main-posting clusters, columns = look versions; a cell =
PVR from USR-held Reels only (US share 30%+) + its sample; a cell is "enough" at 9 USR-held Reels read 72 h+ (R-PROD window, TARGET).
Verdict, in order:
 D1 not enough proof: a needed cell under sample, or fewer than 2 clusters measured (R-FIT-LADDER gate 2) -> wait / get a 2nd cluster
 D2 one cluster low while another is 2.5%+ on the same look -> the cluster does not fit -> swap that cluster
 D3 all measured clusters low on the same look -> the look does not fit -> next look version on the same clusters
 D4 all clusters low on every version up to persona_versions_before_drop -> face / body -> drop
 D5 ... unless the money guard protects her (rule live) -> blocked, "Protected: making money on path"
 D6 sample gate: Reels under 30% US share or read under 72 h never count toward a cell
 D7 all measured clusters at 2.5%+ -> the look fits
Usage: python tests/test_diagnosis_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="dg-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
(TMP / "upstream.json").write_text(json.dumps({"switches": {"money_guard": True}, "settings": {"persona_versions_before_drop": 3}}))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import persona_reads as PR  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def rs(cluster, version, n, pvr, us=40, read72=True):
    return [{"cluster": cluster, "version": version, "us_pct": us, "reach": 1000, "profile_visits": round(pvr * 1000), "read_72h": read72}
            for _ in range(n)]


g = PR.diag_grid(rs("C5", 1, 9, 0.012) + rs("C2", 1, 5, 0.03))
check("grid cell: PVR from held Reels + sample", g["C5"][1]["pvr"] == 0.012 and g["C5"][1]["n"] == 9 and g["C5"][1]["enough"]
      and not g["C2"][1]["enough"], g)
d = PR.diagnose(g, [1])
check("D1 a needed cell under sample -> wait", d["verdict"] == "wait" and "not enough proof" in d["why"] and "C2" in d["why"], d)
d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.012)), [1])
check("D1b only one cluster measured -> wait, get a 2nd cluster into main posting", d["verdict"] == "wait"
      and d["action"] == "get a 2nd cluster into main posting", d)
d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.012) + rs("C2", 1, 9, 0.031)), [1])
check("D2 one low, one 2.5%+ on the same look -> swap that cluster", d["verdict"] == "cluster" and d["swap"] == ["C5"], d)
d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.012) + rs("C2", 1, 9, 0.014)), [1])   # judge-1203: 1.5% is now the watch band, so "all low" = under 1.5%
check("D3 all low on one look -> next look on the same clusters", d["verdict"] == "look" and d["action"] == "next look version on the same clusters", d)
allv = sum((rs(c, v, 9, 0.01) for c in ("C5", "C2") for v in (1, 2, 3)), [])
d = PR.diagnose(PR.diag_grid(allv), [1, 2, 3], guard={"protected": False})
check("D4 all low on 3 looks (setting 3) -> face / body -> drop", d["verdict"] == "drop" and "face" in d["why"], d)
d = PR.diagnose(PR.diag_grid(allv), [1, 2, 3], guard={"protected": True, "why": "Protected: making money on path"})
check("D5 money on path -> drop blocked", d["verdict"] == "protected" and d["why"] == "Protected: making money on path"
      and d.get("rule_met") == "drop", d)
d = PR.diagnose(PR.diag_grid(sum((rs(c, v, 9, 0.01) for c in ("C5", "C2") for v in (1, 2)), [])), [1, 2], guard={"protected": False})
check("D4b only 2 looks tried (setting 3) -> next look, not drop", d["verdict"] == "look", d)
g6 = PR.diag_grid(rs("C5", 1, 9, 0.012, us=25) + rs("C2", 1, 9, 0.03, read72=False))
check("D6 under 30% or under 72 h never counts", g6["C5"][1]["n"] == 0 and g6["C2"][1]["n"] == 0 and g6["C5"][1]["excluded"] == 9
      and g6["C2"][1]["waiting"] == 9, g6)
check("D6b a cell with no held Reel is clean (no working keys, pvr None)", set(g6["C5"][1]) == {"n", "excluded", "waiting", "pvr", "enough", "need", "reach", "band"}
      and g6["C5"][1]["pvr"] is None, g6["C5"][1])
d = PR.diagnose(PR.diag_grid(rs("C5", 1, 9, 0.03) + rs("C2", 1, 9, 0.026)), [1])
check("D7 all 2.5%+ -> the look fits", d["verdict"] == "fits", d)
# DL live gather (inputs injected): lineage Reels on main-posting clusters -> version on the post day -> current reading
M = {"workshop": {"persona_versions": [{"n": 1, "half": "first", "accounts": [{"profile_id": "A", "from_day": "2026-10-01", "until_day": "2026-11-10"}]},
                                       {"n": 2, "half": "reel", "accounts": [{"profile_id": "A", "from_day": "2026-11-10", "until_day": None}]}]}}
LIN = [{"profile_id": "A", "reel_url": f"https://www.instagram.com/reel/R{i}/", "strategy_cluster_id": "C5" if i % 2 else "C2",
        "published_at": f"2026-11-{5 + i:02d}T00:00:00Z"} for i in range(12)] +       [{"profile_id": "A", "reel_url": "https://www.instagram.com/reel/RX/", "strategy_cluster_id": "NC40", "published_at": "2026-11-12T00:00:00Z"},
       {"profile_id": "Z", "reel_url": "https://www.instagram.com/reel/RZ/", "strategy_cluster_id": "C5", "published_at": "2026-11-12T00:00:00Z"}]
EV = {f"R{i}": {"readings": [{"us_pct": 35, "profile_visits": 20, "reach": 1000, "status": "current"}]} for i in range(12)}
EV["RX"] = EV["R1"]
EV["RZ"] = EV["R1"]
out = PR.diag_live("M1", M, accounts=["A"], main={"C5", "C2"}, lineage=LIN, evidence=EV, today="2026-11-25")
check("DL1 rows = main-posting clusters only, columns = look versions", sorted(out["grid"]) == ["C2", "C5"] and set(out["grid"]["C5"]) == {1, 2},
      out["grid"])
check("DL2 a Reel lands in the look its account wore that day", out["grid"]["C5"][1]["n"] + out["grid"]["C2"][1]["n"] == 5
      and out["grid"]["C5"][2]["n"] + out["grid"]["C2"][2]["n"] == 7, out["grid"])
check("DL3 another model's account never counts", sum(c["n"] for row in out["grid"].values() for c in row.values()) == 12)
check("DL4 the verdict rides along (under sample -> wait)", out["diagnosis"]["verdict"] == "wait", out["diagnosis"])
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
