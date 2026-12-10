"""Stage A proposer fix (Vincent Nov 25/26: "we can't test low volume"; walkthrough Nov 26: 3-Reel flukes topped the list).
New cluster candidates pass the volume gate first (18+ usable sources, 4+ new a week, 5+ creators), are ranked by hit rate x supply x trend
(never hit rate alone), carry how much of them the bank already covers, and say when supply is undercounted (small watch list).
Usage: python tests/test_stagea_gate_mm6.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    from market_space_report import gate_rank  # noqa: E402
except ImportError as exc:
    print("FAIL S0 market_space_report.gate_rank exists", repr(exc))
    sys.exit(1)

cands = [{"group": "FLUKE", "size": 3, "creators": 2, "outlier_rate": 1.0, "covered": 0.0},
         {"group": "BIG", "size": 32, "creators": 8, "outlier_rate": 0.38, "covered": 0.1},
         {"group": "RISING", "size": 26, "creators": 12, "outlier_rate": 0.32, "covered": 0.0},
         {"group": "DRY", "size": 74, "creators": 19, "outlier_rate": 0.7, "covered": 0.2}]
scores = {"FLUKE": {"weekly_supply": 0, "trend": "steady"}, "BIG": {"weekly_supply": 7.5, "trend": "fading"},
          "RISING": {"weekly_supply": 2.75, "trend": "rising"}, "DRY": {"weekly_supply": 0.25, "trend": "fading"}}
GATE = {"usable": 18, "new_per_week": 4, "weeks": 4, "creators": 5}   # R-BANK-GATE numbers (ap1128: passed in, the module holds none)
out = gate_rank(cands, scores, watched=49, cfg=GATE)
by = {c["group"]: c for c in out}
check("S1 the volume gate: 18+ sources, 4+ new a week, 5+ creators", by["BIG"]["gate"] is True and by["FLUKE"]["gate"] is False and by["DRY"]["gate"] is False, by)
check("S2 gate-passing candidates come first; a 3-Reel 100% fluke never tops the list", out[0]["group"] == "BIG" and out[-1]["group"] == "FLUKE", [c["group"] for c in out])
check("S3 a failing candidate says why, in plain words", "4+ new a week" in by["DRY"]["why"] and "18+" in by["FLUKE"]["why"], (by["DRY"]["why"], by["FLUKE"]["why"]))
check("S4 bank overlap is shown as a percentage", by["BIG"]["bank_overlap_pct"] == 10, by["BIG"])
check("S5 supply is flagged undercounted while the watch list is small", by["RISING"]["supply_undercounted"] is True, by["RISING"])
check("S6 with a big watch list the flag is off", gate_rank(cands, scores, watched=300, cfg=GATE)[0]["supply_undercounted"] is False)
check("S7 among failing ones, rising + closer to the gate ranks above a dry fading wave", [c["group"] for c in out].index("RISING") < [c["group"] for c in out].index("DRY"), [c["group"] for c in out])
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
