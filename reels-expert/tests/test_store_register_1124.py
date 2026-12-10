"""register-1124 rules (each fails on a stub that breaks it):
 R1 every live state/*.json belongs to exactly one domain (none unregistered)
 R2 a new stray file is caught (break-test on a temp folder)
 R3 the popup stores land where the popups read them: models -> Models, qual_flow/post_switch -> Accounts, campaigns -> Tests,
    remake_ok -> Reels, source_clusters -> Sources, problems -> Decisions
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import store_register as SR  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


u = SR.unregistered()
check("R1 no live state file is unregistered", not u, u)
tmp = Path(tempfile.mkdtemp())
(tmp / "models.json").write_text("{}")
(tmp / "brand_new_duplicate_db.json").write_text("{}")
check("R2 a stray new file is caught", SR.unregistered(tmp) == ["brand_new_duplicate_db.json"], SR.unregistered(tmp))
want = {"models": "Models & positioning", "qual_flow": "Accounts", "post_switch": "Accounts", "campaigns": "Tests",
        "remake_ok": "Reels & making", "source_clusters": "Sources & clusters", "problems": "Decisions", "profile_setup": "Accounts",
        "rounds": "Accounts", "decide_threads": "Decisions", "stacked_month": "Money & funnel", "day_windows": "Day, week, bots & system"}
for f, d in want.items():
    o = SR.owner(f + ".json")
    check(f"R3 {f} -> {d}", o and o[0] == d, o)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
