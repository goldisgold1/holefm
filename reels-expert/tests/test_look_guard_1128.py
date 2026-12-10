"""ap1128 Task 6.3 (guard): a look pick is compared on EVERY fixed trait (face, build, chest, ethnic look family, adult age band), not
build only. Her fixed traits: face / build / chest from her codebook picks (model_looks.json "codes", market_supply owns them), ethnic
look + adult age band from the new "fixed" block (looks.fixed_save, Vincent only). A group's trait = what most of its girls read as;
unclear or mixed = cannot be confirmed = dropped. Her trait not on record = dropped. Ages are adult bands only.
Usage: python tests/test_look_guard_1128.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lg-"))
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP / "state")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import looks as LK  # noqa: E402

for fn in ("guard", "group_fixed", "her_fixed", "fixed_save", "creator_tops"):
    check(f"G0 looks.{fn} exists", hasattr(LK, fn))
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)

T = lambda **k: {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s", **k}  # noqa: E731
HER = {"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "early_20s"}
same = LK.group_fixed(["a", "b", "c"], {"a": T(), "b": T(), "c": T()})
check("G1 a group whose girls share all her fixed traits passes", LK.guard(HER, same) == [], LK.guard(HER, same))
for dim, other in (("face", "defined"), ("build", "curvy"), ("chest", "medium"), ("ethnic", "latina"), ("age", "late_20s")):
    g = LK.group_fixed(["a", "b", "c"], {h: T(**{dim: other}) for h in "abc"})
    why = LK.guard(HER, g)
    check(f"G2 a group that differs on {dim} only is dropped, and says why", len(why) == 1 and dim in why[0].lower(), why)
g = LK.group_fixed(["a", "b", "c"], {"a": T(age="unclear"), "b": T(age="unclear"), "c": T(age="early_20s")})
check("G3 (A39, Dec 2) unclear age reads do not count: the one clear read (early_20s, hers) decides, the group passes", g["age"] == "early_20s" and LK.guard(HER, g) == [], g)
g = LK.group_fixed(["a", "b", "c"], {"a": T(face="unclear"), "b": T(face="unclear"), "c": T()})
check("G3b a face most girls read as unclear cannot be confirmed -> still dropped", g["face"] == "unclear" and LK.guard(HER, g), g)
g = LK.group_fixed(["a", "b", "c", "d"], {"a": T(build="slim"), "b": T(build="slim"), "c": T(build="curvy"), "d": T(build="curvy")})
check("G4 a group split on build is 'mixed' -> dropped", g["build"] == "mixed" and LK.guard(HER, g), g)
g = LK.group_fixed(["a", "b", "c", "d", "e"], {"a": T(), "b": T(), "c": T(), "d": T(), "e": T(ethnic="unclear")})
check("G5 4 of 5 is a clear majority (one unclear read does not sink it)", g["ethnic"] == "white" and LK.guard(HER, g) == [], g)
why = LK.guard(dict(HER, ethnic=None, age=None), same)
check("G6 her trait not on record -> dropped with 'not on record' (never assumed to match)",
      len(why) == 2 and all("not on record" in w for w in why), why)
why = LK.guard(dict(HER, age="teen"), same)
check("G7 a non-adult band on her side is never matched", why and any("age" in w for w in why), why)
g = LK.group_fixed(["a", "b", "c"], {"a": T(hair_colour="blonde", outfit="dressy"), "b": T(hair_colour="blonde"), "c": T()})
check("G8 levers (hair colour, length, outfit) never enter the guard", LK.guard(HER, g) == [], LK.guard(HER, g))
check("G9 a group with no reads at all is unclear on every fixed trait",
      all(v == "unclear" for k, v in LK.group_fixed(["x"], {}).items() if k in LK.FIXED), LK.group_fixed(["x"], {}))

doc = {"models": {"M1": {"codes": {"persona": "everyday", "face": "soft", "build": "slim", "chest": "large"}}}}
hf = LK.her_fixed("M1", doc)
check("G10 her_fixed takes face/build/chest from her codebook picks; ethnic/age not on record -> None",
      hf == {"face": "soft", "build": "slim", "chest": "large", "ethnic": None, "age": None}, hf)
p = TMP / "model_looks.json"
p.write_text(json.dumps(doc, indent=1))
for bad in ({"ethnic": "white", "age": "teen"}, {"ethnic": "white", "age": "17"}, {"ethnic": "american"}):
    try:
        LK.fixed_save("Vincent", "M1", path=p, **bad)
        check(f"G11 refused {bad}", False, "saved")
    except ValueError:
        check(f"G11 refused {bad} (adult bands and look families only, never nationality)", True)
try:
    LK.fixed_save("Elle", "M1", ethnic="white", age="early_20s", path=p)
    check("G12 only Vincent records her ethnic look and age band", False, "saved")
except PermissionError:
    check("G12 only Vincent records her ethnic look and age band", True)
r = LK.fixed_save("Vincent", "M1", ethnic="white", age="early_20s", path=p)
d = json.loads(p.read_text())
check("G13 saved in a top-level 'fixed' block; her codes row (market_supply's) is untouched",
      d["fixed"]["M1"]["ethnic"] == "white" and d["fixed"]["M1"]["age"] == "early_20s" and d["models"] == doc["models"], d)
check("G14 her_fixed now carries all five", LK.her_fixed("M1", d) == HER, LK.her_fixed("M1", d))
before = p.read_text()
LK.fixed_save("Vincent", "M1", ethnic="white", age="early_20s", path=p)
check("G15 the same save twice changes nothing", p.read_text() == before)
d["models"]["M1"] = {"codes": {"face": "soft"}, "by": "Elle"}   # market_supply.look_save rewrites the whole row: the block survives
p.write_text(json.dumps(d))
check("G16 her row being rewritten by its owner keeps the fixed block", LK.her_fixed("M1", json.loads(p.read_text()))["ethnic"] == "white")
p.write_text('{"models": {')
try:
    LK.fixed_save("Vincent", "M1", ethnic="white", age="early_20s", path=p)
    check("G17 a half-written file is never overwritten blind", False, "saved")
except ValueError:
    check("G17 a half-written file is never overwritten blind", True)
check("G18 her_fixed on an unreadable doc = nothing on record", LK.her_fixed("M1", None) == {k: None for k in LK.FIXED})

# creator_tops == creator_look (one pass instead of one scan per creator)
ST = TMP / "state"
ST.mkdir(parents=True, exist_ok=True)
prof = lambda **top: {dim: {v: (0.9 if v == top.get(dim) else 0.1 / (len(vals) - 1)) for v in vals} for dim, vals in LK.DIMS.items()}  # noqa: E731
(ST / "fingerprints").mkdir(exist_ok=True)
(ST / "fingerprints" / "looks.json").write_text(json.dumps({"reels": {
    "A1": {"look": prof(build="slim", ethnic="white", age="early_20s")}, "B1": {"look": prof(build="curvy")}}}))
(ST / "sourcing.json").write_text(json.dumps({"reels": {"A1": {"creator": "Ann", "x": 3}, "B1": {"creator": "bea", "x": 1}}}))
(ST / "look_labels.json").write_text(json.dumps({"bea": {"age": "late_20s", "by": "Vincent"}}))
tops = LK.creator_tops(["ann", "bea", "cat"])
check("G19 creator_tops gives the same tops as creator_look (labels win), none for a girl with no reads",
      tops.get("ann") == LK.creator_look("ann")["top"] and tops.get("bea") == LK.creator_look("bea")["top"] and "cat" not in tops, tops)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
