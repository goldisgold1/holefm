"""upbank-1125 Task 0.2: source_video_fit._join_key joins close pattern keys whatever the separator (Analyst keys use spaces; the old
split("_") never joined them: 0 joins MEASURED). Threshold stays JOIN = 0.6.
 J1 "bed goodnight pov" joins "goodnight bed pov girl"   J2 underscore keys still join   J3 unrelated key returns itself   J4 empty key returns itself
Usage: python tests/test_join_key_1125.py [core_dir]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import source_video_fit as SVF  # noqa: E402
import verticals as _BG_VT  # noqa: E402
import upstream_switches as _BG_US  # noqa: E402
# BIRTHGATE Nov 30: this suite tests the duplicate / format / lane mechanics of a birth and was written before the Nov 30 bind
# (R-CLUSTER-BIRTH gate + 5 / 3 floor and the format_level switch). It is pinned to the pre-bind mode here; the birth gate itself is proved in
# tests/test_verticals_1130 (V1-V15).
_BG_SAVED = (_BG_VT.MODE_HOOK, _BG_US.birth_bar, _BG_US.on)
_BG_VT.MODE_HOOK = lambda: None
_BG_US.birth_bar = lambda default: tuple(default)
_BG_US.on = lambda name, *a, **k: False if name == "format_level" else _BG_SAVED[2](name, *a, **k)   # the format switch as before the bind

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


g = {"goodnight bed pov girl": []}
r = SVF._join_key("bed goodnight pov", g)
check("J1 space keys join", r == "goodnight bed pov girl", r)
r = SVF._join_key("bed_goodnight_pov", {"goodnight_bed_pov_x": []})
check("J2 underscore keys still join", r == "goodnight_bed_pov_x", r)
r = SVF._join_key("mirror outfit check", {"goodnight bed pov girl": [], "car singing": []})
check("J3 unrelated key returns itself", r == "mirror outfit check", r)
r = SVF._join_key("", {"goodnight bed pov girl": []})
check("J4 empty key returns itself", r == "", r)
r = SVF._join_key("Bed-Goodnight POV", g)
check("J5 case and dashes do not block a join", r == "goodnight bed pov girl", r)
check("J6 threshold unchanged", SVF.JOIN == 0.6, SVF.JOIN)

# J7/J8: a group that exists only because of the new join is never born as a cluster here (birth moves to the gate in Phase 2);
# an exact-key group of 3 Reels from 2 creators is born as before (dry run, stubs, no file touched).
def _recs(keys):
    return {f"c{i}": {"complete": True, "new_pattern": {"key": k, "label": k}, "fits": {}, "judged_against": [],
                      "dna": {"situation": "in bed at night", "central_action": "says goodnight"}} for i, k in enumerate(keys)}


SVF.is_grok = lambda r: True
SVF._read = lambda p, d: {"items": [{"content_id": f"ig:c{i}", "handle": "@a" if i % 2 else "@b"} for i in range(3)]}
SVF.cluster_state = lambda: {"discovered": {}, "merged": {}, "archived": []}
logs = []
SVF.load = lambda: {"records": _recs(["bed goodnight pov", "goodnight bed pov", "pov bed goodnight"])}
made = SVF.discover(log=logs.append, dry=True)
check("J7 a join-only group (3 different keys) is not born", made == [], [m.get("key") for m in made])
SVF.load = lambda: {"records": _recs(["dinner table tease"] * 3)}
made = SVF.discover(log=logs.append, dry=True)
check("J8 an exact-key group of 3 Reels / 2 creators is still born (no change)", [m.get("key") for m in made] == ["dinner table tease"],
      [m.get("key") for m in made])
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
