"""Coder 2026-11-16: a carousel job made for "@handle" matches the Test's account whose ig_handle is "handle"; another account still blocks."""
import sys; sys.path.insert(0, "/home/admin/reels-expert/core")
import carousel_post as C
J = "job-20261116-ccopy-cc4-de9sr-ddr4k-rosei"
ready = C._ready()
acct_block = lambda r: [b for b in r["blockers"] if "right Test, right account" in b and "was made for account" in b]
r1 = C.check(J, "EC-1", "camp_0028", caption="x", ready=ready)
bad = {"jobs": {J: dict(ready["jobs"][J], account="@scarlett.isz.rose")}}
r2 = C.check(J, "EC-1", "camp_0028", caption="x", ready=bad)
checks = {"@scarlett.rose.i on its own Test: no account blocker": not acct_block(r1),
          "another account still blocked": bool(acct_block(r2))}
fail = [k for k, v in checks.items() if not v]
print("ALL PASS" if not fail else "FAIL " + "; ".join(fail)); sys.exit(1 if fail else 0)
