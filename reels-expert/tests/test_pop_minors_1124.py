"""popup-1124 deferred minors, now fixed (each RED before the fix):
 M3 an account paused under its HANDLE shows Resume, and Resume posts that same key (else the resume would do nothing)
 M4 opening an account never rebuilds the qualification facts inside the request (cached only; none cached = 'not read')
 M4 a cluster popup reads the analyst truth at most once per 10 min (memo), not on every open
"""
import json
import os
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import pop_views as PV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


tmp = Path(tempfile.mkdtemp())
(tmp / "post_switch.json").write_text(json.dumps({"stopped": None, "paused": {"@scarlett.rose.i": {"by": "Elle", "why": "lock"}}}))
real_state = PV.STATE
PV.STATE = tmp
PV._lanes = lambda: []
calls = {"facts": 0, "truth": 0}
q = types.ModuleType("qual_flow")
q.cached_facts = lambda max_age_s=1800: None
q.facts = lambda *a, **k: calls.__setitem__("facts", calls["facts"] + 1) or {}
q.derive = lambda f, *a, **k: {"accounts": []}
q.view = lambda *a, **k: (calls.__setitem__("facts", calls["facts"] + 1), {"accounts": []})[1]
sys.modules["qual_flow"] = q
a = PV.account("scarlett.rose.i", "Elle")
act = (a or {}).get("actions") or [{}]
check("M3 handle-paused account shows paused", a and a["posting"]["paused"] is True, a and a["posting"])
check("M3 Resume posts the key it is paused under", act[0].get("label") == "Resume posting" and act[0]["body"].get("account") == "@scarlett.rose.i", act)
check("M4 no facts rebuild inside the request", calls["facts"] == 0, calls)
check("M4 no cached facts -> setup 'not read'", a and a["setup"] == PV.NA, a and a["setup"])

sp = types.ModuleType("stagea_page")
sp._store = lambda: ({}, {})
sp._truth_parts = lambda: (calls.__setitem__("truth", calls["truth"] + 1), ({}, set()))[1]
sp.sources = lambda *a, **k: {"reels": []}
sys.modules["stagea_page"] = sp
PV.STATE = real_state
PV.cluster("NC9", "Vincent")
PV.cluster("NC9", "Vincent")
check("M4 analyst truth read once for two opens", calls["truth"] == 1, calls)
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
