"""Market Machine Plan 4: the look map. The girl is found and cropped in up to 3 kept frames per Reel; each crop is scored ONLY on the
codebook's allowed look traits (face, build, chest, hair colour, hair length) plus outfit style. Ethnicity, nationality and age are never
a dimension (R-POSITIONING-CODEBOOK). A Reel's look = the mean over frames where she is found; a creator's look = her Reels, outliers
weighted up. Incremental, capped, plain draft names from the top trait values.
Usage: .venv-embed/bin/python tests/test_looks_mm4.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="lk-"))
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP / "state")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import looks as LK  # noqa: E402
except ImportError as exc:
    print("FAIL L0 core/looks.py exists", repr(exc))
    sys.exit(1)
ST = TMP / "state"
ST.mkdir(parents=True)


def frame(h, code, n, tag):
    d = TMP / "competitors" / h / "frames"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{code}_{n}.jpg").write_bytes(tag.encode())


def prof(**top):
    out = {}
    for dim, vals in LK.DIMS.items():
        want = top.get(dim)
        out[dim] = {v: (0.9 if v == want else 0.1 / (len(vals) - 1)) for v in vals}
    return out


BLONDE = prof(hair_colour="blonde", hair_length="long", build="slim", outfit="casual")
BLACK = prof(hair_colour="black", hair_length="short", build="curvy", outfit="gym")
calls = {"n": 0}


def score_hook(paths):
    calls["n"] += len(paths)
    out = []
    for p in paths:
        t = Path(p).read_bytes().decode()
        out.append(None if t == "noperson" else (BLONDE if t == "blonde" else BLACK))
    return out


LK.SCORE_HOOK = score_hook
frame("ann", "A1", 0, "blonde"); frame("ann", "A1", 2, "blonde"); frame("ann", "A1", 4, "noperson")
frame("ann", "A2", 0, "black")
frame("bea", "B1", 0, "noperson")
(ST / "sourcing.json").write_text(json.dumps({"handles": {"ann": {}, "bea": {}}, "reels": {
    "A1": {"creator": "ann", "x": 9.0}, "A2": {"creator": "ann", "x": 1.0}, "B1": {"creator": "bea", "x": 1.0}}}))

# look-2 (Vincent Nov 26: "bring back ethnicity, not age but like young or mature on a scale"): ethnic look + adult-only age bands
check("L1 look traits incl. ethnic look and an adult-only age band; never nationality, never anything under 18",
      set(LK.DIMS) == {"face", "build", "chest", "hair_colour", "hair_length", "outfit", "ethnic", "age"}
      and LK.DIMS["age"] == ["early_20s", "late_20s", "30s_plus"]
      and all("adult" in t for t in LK.PROMPTS["age"].values())
      and not any(k in json.dumps(LK.PROMPTS).lower() for k in ("teen", "girl", "school", "child", "minor", "nationality", "years old")))
check("L1b fixed traits (who she is compared to) vs levers (what we change)",
      set(LK.FIXED) == {"face", "build", "chest", "ethnic", "age"} and set(LK.LEVER) == {"hair_colour", "hair_length", "outfit"})
r = LK.run(max_n=50)
check("L2 a run scores Reels where she is found and skips frames without her", r.get("done") == 2 and r.get("no_person") == 1, r)
a1 = LK.reel_look("A1")
check("L3 a Reel's look comes from the frames where she is found (2 of 3)", a1 and a1["frames"] == 2 and a1["top"]["hair_colour"] == "blonde", a1)
check("L4 a Reel with no frame showing her has no look (not a guess)", LK.reel_look("B1") is None)
cv = LK.creator_look("ann")
check("L5 her look leans to her outlier Reel (x=9 blonde vs x=1 black)", cv and cv["top"]["hair_colour"] == "blonde", cv)
check("L6 the draft name is the top trait values in plain words", "Blonde" in LK.look_name(cv) and "Long" in LK.look_name(cv), LK.look_name(cv))
n = calls["n"]
LK.run(max_n=50)
check("L7 a second run with the same frames scores nothing again", calls["n"] == n)
check("L8 a creator with no look has none (left out of the look map)", LK.creator_look("bea") is None)
v = LK.creator_vector("ann")
check("L9 the creator's look vector is one fixed-length list of trait probabilities", v is not None and len(v) == sum(len(x) for x in LK.DIMS.values()))
flat = {dim: {v: round(1 / len(vals), 4) for v in vals} for dim, vals in LK.DIMS.items()}
check("L10 an unsure ethnic or age read says unclear, never a forced guess", LK._top(flat)["ethnic"] == "unclear" and LK._top(flat)["age"] == "unclear", LK._top(flat))
(ST / "look_labels.json").write_text(json.dumps({"ann": {"ethnic": "east_asian", "age": "late_20s", "by": "Vincent"}}))
cv2 = LK.creator_look("ann")
check("L11 Vincent's label on a creator wins over the reader", cv2["top"]["ethnic"] == "east_asian" and cv2["top"]["age"] == "late_20s" and cv2.get("labelled_by") == "Vincent", cv2)
OLD = {k: v for k, v in BLONDE.items() if k not in ("ethnic", "age")}
check("L12 an older read without the new traits never crashes; the vector keeps its fixed length",
      LK._mean([OLD, BLACK]) is not None and len(LK._vec(LK._mean([OLD]))) == sum(len(x) for x in LK.DIMS.values()))
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
