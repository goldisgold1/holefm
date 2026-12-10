"""popup-1124 rules (each fails on a stub that breaks it):
 P1 a Reel's step comes from its job + Review record: posted > review > scheduled > its job's step; blocked = stuck, running = work
 P2 the views WRITE NOTHING: every state file keeps its mtime after opening each popup
 P3 Elle's test popup carries no positioning numbers (US / PVR values)
 P4 a stranger gets 403, an unknown object 400, an unknown id 404; Vincent and Elle get 200
 P5 a store that can't be read shows 'not read' in its block, the rest of the popup still shows
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import pop_views as PV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


S = PV.step_of
check("P1 posted wins", S("job-x-c1-ec01-rv2", "completed", {"state": "published_as_is"}, None) == ("Posted", "done"))
check("P1 handoff post_url = posted", S("job-x-c1-ec01-rv2", "completed", None, {"post_url": "https://x"})[0] == "Posted")
check("P1 waiting review", S("job-x-c1-ec02-rv1", "completed", {"state": "waiting"}, None)[0] == "Review")
check("P1 blocked render = stuck", S("job-x-c1-ec03-rv2", "blocked", None, None) == ("Render", "stuck"))
check("P1 running first frame = work", S("job-x-c1-ec05-straight-ff", "running", None, None) == ("First frame", "work"))
check("P1 approved = scheduled", S("job-x-c1-ec06-rv1", "completed", {"state": "approved"}, None)[0] == "Scheduled")

# P2: read-only on the live stores: every write the views attempt (open for writing, os.replace, Path.write_text) is recorded
import builtins  # noqa: E402
writes = []
_open, _replace, _wt = builtins.open, os.replace, Path.write_text


def _rec_open(f, mode="r", *a, **k):
    if any(m in str(mode) for m in "wax+") and "state" in str(f):
        writes.append(str(f))
    return _open(f, mode, *a, **k)


builtins.open = _rec_open
os.replace = lambda s, d: (writes.append(str(d)), _replace(s, d))[1]
Path.write_text = lambda self, *a, **k: (writes.append(str(self)), _wt(self, *a, **k))[1]
try:
    for o, oid in (("account", "ig_19"), ("account", "scarlett.rose.i"), ("test", "camp_0017"), ("cluster", "NC9"), ("cluster", "C2")):
        d, c = PV.api_get("Vincent", {"o": o, "id": oid, "fresh": "1"})
        check(f"P4 Vincent {o} {oid} -> 200", c == 200, (c, d.get("error")))
finally:
    builtins.open, os.replace, Path.write_text = _open, _replace, _wt
mine = [w for w in writes if "/state/" in w and not w.endswith((".lock",))]
check("P2 the views write no state file", not mine, mine)

d, c = PV.api_get("Elle", {"o": "test", "id": "camp_0011", "fresh": "1"})
check("P3 Elle's test: no US/PVR numbers", c == 200 and not __import__("re").search(r"(US|PVR)\s*[\d.]+%", str(d.get("why") or "")), d.get("why"))
d, c = PV.api_get("Vincent", {"o": "test", "id": "camp_0011", "fresh": "1"})
check("P3 healthy case: Vincent sees them", c == 200 and "%" in str(d.get("why") or ""), d.get("why"))

check("P4 stranger 403", PV.api_get("Bot", {"o": "account", "id": "ig_19"})[1] == 403)
check("P4 unknown object 400", PV.api_get("Vincent", {"o": "fan", "id": "x"})[1] == 400)
check("P4 unknown id 404", PV.api_get("Vincent", {"o": "cluster", "id": "NC999", "fresh": "1"})[1] == 404)

PV._lanes = lambda: [("M1", "Scarlett", {"handle": "@a", "test": {"id": "t1", "cluster": "C1", "stage": "usr_repair"}, "next": {"cluster": "NC9"}})]
cw = PV.cluster("NC9", "Vincent")
check("P6 a cluster only queued on a lane says 'queued next', not that lane's running stage", cw and cw["where"][0]["stage"] == "queued next", cw and cw["where"])
real = PV.STATE
PV.STATE = Path(tempfile.mkdtemp())
a = PV.account("ig_19", "Vincent")
check("P5 unreadable status -> 'not read', popup still built", a is not None and a["status"] == PV.NA and a["title"], a and a.get("status"))
PV.STATE = real
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
