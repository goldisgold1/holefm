"""ap1128 N: why every creator read "medium" chest. A real re-read of 10 creators (234 frames, 3 prompt sets x 2 crops, Nov 28) showed the
OpenCLIP reader cannot tell chest size apart: the differences between creators are 2.5 to 4 times SMALLER than the spread between one
creator's own frames, and the prompt wording alone decides the answer (the current prompts give ~60% "medium" to any photo; other wording
gives "small" to nearly all). So the reader's chest says "unclear" (the guard then reports the truth), the raw shares stay stored, and
Vincent's label on a creator (state/look_labels.json) wins, as for ethnic look and age band. Usage: python tests/test_looks_chest_ap1128.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lc-"))
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import looks as LK  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def prof(chest):
    p = {d: {v: 1.0 / len(vs) for v in vs} for d, vs in LK.DIMS.items()}
    p["chest"] = chest
    p["build"] = {"petite": 0.0, "slim": 1.0, "athletic": 0.0, "curvy": 0.0, "plus": 0.0}
    return p


check("C1 a chest read leaning medium (the prompt's bias) says unclear, not medium",
      LK._top(prof({"small": 0.15, "medium": 0.6, "large": 0.25}))["chest"] == "unclear", LK._top(prof({"small": 0.15, "medium": 0.6, "large": 0.25})))
check("C2 even a lopsided read says unclear while the reader is marked unable to tell chest",
      LK._top(prof({"small": 0.02, "medium": 0.08, "large": 0.9}))["chest"] == "unclear" and "chest" in LK.NOT_READABLE)
check("C3 other traits still read as before (build slim)", LK._top(prof({"small": 0.2, "medium": 0.6, "large": 0.2}))["build"] == "slim")
(TMP / "fingerprints").mkdir()
(TMP / "sourcing.json").write_text(json.dumps({"reels": {"A1": {"creator": "ann", "x": 2}, "B1": {"creator": "bea", "x": 1}}}))
(TMP / "fingerprints" / "looks.json").write_text(json.dumps({"reels": {"A1": {"look": prof({"small": 0.1, "medium": 0.6, "large": 0.3})},
                                                                       "B1": {"look": prof({"small": 0.1, "medium": 0.6, "large": 0.3})}}}))
(TMP / "look_labels.json").write_text(json.dumps({"ann": {"chest": "large", "by": "Vincent"}, "bea": {"chest": "huge"}}))
t = LK.creator_tops()
check("C4 Vincent's chest label on a creator wins (creator_tops)", t["ann"]["chest"] == "large", t)
check("C5 a label outside the codebook values is ignored (stays unclear)", t["bea"]["chest"] == "unclear", t)
cl = LK.creator_look("ann")
check("C6 creator_look honours the same label", cl["top"]["chest"] == "large" and cl.get("labelled_by") == "Vincent", cl)
check("C7 the raw chest shares are kept (nothing thrown away)", abs(cl["look"]["chest"]["medium"] - 0.6) < 1e-6, cl["look"])
g = LK.group_fixed(["bea"], t)
# fix1201 7 (Vincent Dec 1 2026, audit pA part K): the guard lets an unreadable chest pass, instead of holding every pick; it still
# never names a false medium match or mismatch (the group's chest stays "unclear").
check("C8 the guard lets the group's unreadable chest pass (no false medium match or mismatch: it stays unclear)",
      g.get("chest") == "unclear" and not any("chest" in w for w in LK.guard({"face": "soft", "build": "slim", "chest": "large", "ethnic": "white", "age": "late_20s"}, g)), g)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
