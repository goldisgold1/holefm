"""parked-1125 (Vincent Nov 25 "bad design man"): a render-limit Reel he already answered (Park) stays on Money decisions with its
buttons and a red "already solved" line. An answered Reel is not a decision: it leaves the card."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import decide_view as DV  # noqa: E402
fails = []
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ") + n + ("" if ok else f"  got={got!r}")); fails.append(n) if not ok else None
D = {"C2-PROD-20261027-EC14": {"state": "fix"}, "C2-PROD-20261027-EC15": {"state": "waiting"}}
pc = lambda ec: (2, 2)
probs = [{"key": "hfcap-C2-PROD-20261027-EC14-2", "status": "solved", "resolution_note": "Answered by Vincent (2026-11-24 16:12 ICT): Park",
          "links": {"ec_id": "C2-PROD-20261027-EC14"}},
         {"key": "hfcap-C2-PROD-20261027-EC15-2", "status": "open", "links": {"ec_id": "C2-PROD-20261027-EC15"}}]
ans = DV.answered_caps(probs)
check("P1 a solved cap question counts as answered", ans.get("C2-PROD-20261027-EC14") == "Park", ans)
check("P1 an open one does not", "C2-PROD-20261027-EC15" not in ans, ans)
out = [r["ec"] for r in DV.held_from(D, pc, ans)]
check("P2 the answered Reel leaves the decision", out == ["C2-PROD-20261027-EC15"], out)
check("P3 without answers nothing changes", [r["ec"] for r in DV.held_from(D, pc)] == ["C2-PROD-20261027-EC14", "C2-PROD-20261027-EC15"])
print("ALL OK" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
