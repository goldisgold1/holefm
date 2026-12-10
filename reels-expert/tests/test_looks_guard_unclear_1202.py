"""posmap-1202 C-PS12 (decision A39, Dec 2, under Vincent's "decide the rest yourself"): in the looks guard a group's "unclear" look
family (ethnic) or age band no longer blocks her picks; only a CLEAR different value blocks (or "mixed": two clear values). Her own
value must still be on record. Face and build keep blocking on "unclear" (unchanged); chest "unclear" already passes (fix1201 7).
The adults-only reject on her age band (fixed_save) stays exactly as it was.
Measured Dec 1 (simulation on live data, AUDIT K re-check): 0-2 groups open today vs 5-6 groups (12-13 girls) with this change.
Usage: .venv/bin/python tests/test_looks_guard_unclear_1202.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lg-"))
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import looks as LK  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


HER = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "late_20s"}
GRP = {"face": "soft", "build": "slim", "chest": "unclear", "ethnic": "white", "age": "late_20s"}

check("L0 a group that matches her on every clear trait passes", LK.guard(HER, GRP) == [], LK.guard(HER, GRP))
g = LK.guard(HER, dict(GRP, ethnic="unclear"))
check("L1 the group's look family 'unclear' no longer blocks", not any("ethnic" in w for w in g), g)
g = LK.guard(HER, dict(GRP, age="unclear"))
check("L2 the group's age band 'unclear' no longer blocks", not any("age band" in w for w in g), g)
g = LK.guard(HER, dict(GRP, ethnic=None, age=""))
check("L2b a group with no look family / age read at all is treated as unclear (passes)", g == [], g)
g = LK.guard(HER, dict(GRP, ethnic="latina"))
check("L3 a CLEAR different look family still blocks", any("ethnic look differs" in w for w in g), g)
g = LK.guard(HER, dict(GRP, age="30s_plus"))
check("L3b a clear different age band still blocks", any("age band differs" in w for w in g), g)
g = LK.guard(HER, dict(GRP, ethnic="mixed"))
check("L4 a mixed look family (two clear values) still blocks", any("mixed" in w for w in g), g)
g = LK.guard(dict(HER, ethnic=None), dict(GRP, ethnic="unclear"))
check("L5 her own look family not on record still blocks", any("her ethnic look is not on record" in w for w in g), g)
g = LK.guard(HER, dict(GRP, face="unclear", build="unclear"))
check("L6 face and build 'unclear' still block (unchanged)", any("face cannot be read" in w for w in g) and
      any("build cannot be read" in w for w in g), g)
check("L8 chest 'unclear' still passes (fix1201 7, unchanged)", not any("chest" in w for w in LK.guard(HER, GRP)), LK.guard(HER, GRP))

# doubt pass Dec 2: "unclear" must mean NO clear read, never "a clear different value too few girls carry"
T = lambda **k: dict(GRP, chest="large", **k)  # noqa: E731
g = LK.group_fixed(list("abcde"), {"a": T(ethnic="latina"), "b": T(ethnic="latina"), "c": T(ethnic="unclear"),
                                    "d": T(ethnic="unclear"), "e": T(ethnic="unclear")})
check("L9 a group whose only clear look-family reads are a DIFFERENT value reads as that value and blocks",
      g["ethnic"] == "latina" and any("ethnic look differs" in w for w in LK.guard(HER, g)), g)
g = LK.group_fixed(list("abcde"), {"a": T(age="30s_plus"), "b": T(age="30s_plus"), "c": T(age="unclear"),
                                    "d": T(age="unclear"), "e": T(age="unclear")})
check("L9b same for the age band (2 clear 30s+ reads, 3 unclear) -> blocks", any("age band differs" in w for w in LK.guard(HER, g)), g)
g = LK.group_fixed(list("abcde"), {"a": T(), "b": T(ethnic="unclear"), "c": T(ethnic="unclear"), "d": T(ethnic="unclear"), "e": T(ethnic="unclear")})
check("L9c only clear read = hers -> her value, passes", g["ethnic"] == "white" and LK.guard(HER, g) == [], g)
g = LK.group_fixed(list("abc"), {"a": T(), "b": T(ethnic="latina"), "c": T(ethnic="unclear")})
check("L9d two different clear reads -> mixed, blocks", g["ethnic"] == "mixed" and LK.guard(HER, g), g)
g = LK.group_fixed(list("abc"), {h: T(ethnic="unclear") for h in "abc"})
check("L9e no clear read at all -> unclear, passes", g["ethnic"] == "unclear" and LK.guard(HER, g) == [], g)
g = LK.group_fixed(list("abcde"), {"a": T(face="defined"), "b": T(face="defined"), "c": T(face="unclear"), "d": T(face="unclear"), "e": T(face="unclear")})
check("L9f face keeps the old majority (unclear reads count): 2 of 5 -> unclear -> blocks (unchanged)",
      g["face"] == "unclear" and any("face" in w for w in LK.guard(HER, g)), g)

p = TMP / "model_looks.json"
p.write_text(json.dumps({"models": {}}), encoding="utf-8")
for bad in ("16", "teen", "under_18"):
    try:
        LK.fixed_save("Vincent", "M1", age=bad, path=p)
        check(f"L7 the adults-only reject refuses age {bad!r} (unchanged)", False, "saved")
    except ValueError:
        check(f"L7 the adults-only reject refuses age {bad!r} (unchanged)", True)
ok = LK.fixed_save("Vincent", "M1", age="early_20s", path=p)
check("L7b an adult band still saves", ok.get("age") == "early_20s", ok)

print()
print("FAILED: " + ", ".join(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
