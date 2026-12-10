"""Market Machine Plan 1, Task 4: fingerprints. Every Reel gets a picture vector (mean of its kept frames) and a text vector (the
Analyst's DNA + what happened, else the label's facts + caption + transcript); a creator's vector is the outlier-weighted mean of her
Reels. Incremental (input hash), capped per run, locked, re-embeds all when the model version changes. Stub hooks, temp paths only.
Usage: .venv-embed/bin/python tests/test_fingerprints_mm1.py"""
import json, os, sys, tempfile
from pathlib import Path
import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="fp-"))
import atexit, shutil  # noqa: E401 - sourcing2-1202 C-SL10-fix: the test removes its own temp folder (17 were left in /tmp)
atexit.register(shutil.rmtree, str(TMP), True)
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
    import fingerprints as FP  # noqa: E402
except ImportError as exc:
    print("FAIL F0 core/fingerprints.py exists", repr(exc))
    sys.exit(1)

ST = TMP / "state"
ST.mkdir(parents=True)
calls = {"img": 0, "txt": 0}


def img_hook(paths):
    calls["img"] += len(paths)
    out = []
    for p in paths:
        b = Path(p).read_bytes()
        v = np.zeros(8, dtype=np.float32)
        v[b[0] % 8] = 1.0
        out.append(v)
    return np.stack(out)


def txt_hook(texts):
    calls["txt"] += len(texts)
    out = []
    for t in texts:
        v = np.zeros(8, dtype=np.float32)
        v[len(t) % 8] = 1.0
        out.append(v)
    return np.stack(out)


FP.IMAGE_HOOK, FP.TEXT_HOOK = img_hook, txt_hook


def frame(h, code, n, byte):
    d = TMP / "competitors" / h / "frames"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{code}_{n}.jpg").write_bytes(bytes([byte]) * 4)


# Reel A: frames + Analyst text; B: frames only; C: label text only; D: nothing; E: big outlier of anna with frames
frame("anna", "A", 0, 1); frame("anna", "A", 1, 1)
frame("anna", "B", 0, 2)
frame("anna", "E", 0, 5)
src = {"handles": {"anna": {}, "bea": {}}, "reels": {
    "A": {"creator": "anna", "x": 1.0, "caption": "hi"},
    "B": {"creator": "anna", "x": 1.0},
    "C": {"creator": "bea", "x": 2.0, "caption": "car talk"},
    "D": {"creator": "bea", "x": 1.0},
    "E": {"creator": "anna", "x": 10.0}}}
(ST / "sourcing.json").write_text(json.dumps(src))
(ST / "source_video_fit.json").write_text(json.dumps({"records": {"A": {"reader": "grok", "complete": True,
    "dna": {"situation": "mirror", "central_action": "outfit reveal"}, "what_happened": "she turns"}}}))
(ST / "reel_labels.json").write_text(json.dumps({"labels": {"C": {"v": 3, "facts": {"what_happened": "talks in car", "frames_seen": ["1 @0s: car"]}}}}))

r = FP.run(max_n=50)
check("F1 a run embeds what it can and counts the rest", r.get("done") == 4 and r.get("no_input") == 1, r)
va, vb, vc = FP.reel_vector("A"), FP.reel_vector("B"), FP.reel_vector("C")
check("F2 frames + text Reel gets both vectors", va["img"] is not None and va["txt"] is not None, va)
check("F3 frames-only Reel: picture vector, no text vector", vb["img"] is not None and vb["txt"] is None, vb)
check("F4 text-only Reel: text vector, no picture vector", vc["img"] is None and vc["txt"] is not None, vc)
check("F5 a Reel with nothing has no vector and did not crash the run", FP.reel_vector("D") is None)
check("F6 the picture vector is unit length (mean of frames, normalised)", abs(float(np.linalg.norm(va["img"])) - 1.0) < 1e-5, va["img"])
before = dict(calls)
r2 = FP.run(max_n=50)
check("F7 a second run with unchanged inputs embeds nothing", calls == before and r2.get("skipped") == 4, (calls, r2))
frame("anna", "B", 1, 3)
r3 = FP.run(max_n=50)
check("F8 a changed input (new frame) re-embeds only that Reel", r3.get("done") == 1, r3)
FP.MODEL_V = FP.MODEL_V + "-test2"
r4 = FP.run(max_n=2)
check("F9 a model version change re-embeds, capped by max_n", r4.get("done") == 2, r4)
lk = open(ST / ".fingerprints.lock", "a+")
import fcntl
fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
check("F10 a second run while one holds the lock refuses", FP.run(max_n=5).get("busy") is True)
fcntl.flock(lk, fcntl.LOCK_UN); lk.close()
FP.run(max_n=50)
cv = FP.creator_vector("anna")
e = FP.reel_vector("E")["img"]
others = np.mean([FP.reel_vector(c)["img"] for c in ("A", "B")], axis=0)
check("F11 the creator vector leans toward her outlier Reel (x=10)",
      cv is not None and float(cv["img"] @ e) > float(cv["img"] @ (others / np.linalg.norm(others))), cv)
check("F12 a creator with no vectors gives None, not a zero vector", FP.creator_vector("nobody") is None)
check("F13 nothing was written outside the temp dirs", not (Path(HERE).parent / "state" / "fingerprints" / "index.json.test").exists())

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
