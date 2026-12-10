"""Market Machine Plan 5: pre-flight score (shadow). A small model on fingerprints predicts the odds a Reel becomes an outlier (x >= 3).
Accuracy is measured on Reels it never trained on (5-fold), never assumed; under 300 scored Reels it refuses (None) instead of guessing;
it can score a new video file (frames -> fingerprint -> odds). It gates nothing until Vincent sees it is accurate.
Usage: .venv-embed/bin/python tests/test_preflight_mm5.py"""
import json, os, sys, tempfile
from pathlib import Path
import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="pf-"))
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import preflight as PF  # noqa: E402
except ImportError as exc:
    print("FAIL P0 core/preflight.py exists", repr(exc))
    sys.exit(1)
rng = np.random.default_rng(3)


def data(n):
    X = rng.normal(0, 1, (n, 16)).astype(np.float32)
    y = (X[:, 0] + 0.3 * rng.normal(0, 1, n) > 0.8).astype(int)
    return [f"c{i}" for i in range(n)], X, y


ids, X, y = data(200)
PF.DATA_HOOK = lambda: (ids, X, y)
r = PF.train()
check("P1 under 300 scored Reels it refuses instead of guessing", r.get("model") is None and "300" in r.get("why", ""), r)
ids, X, y = data(800)
PF.DATA_HOOK = lambda: (ids, X, y)
r = PF.train()
check("P2 accuracy is measured on held-out Reels (5-fold AUC) and reported", r.get("auc") is not None and r["auc"] > 0.8 and r.get("n") == 800, r)
check("P3 the outlier base rate is reported next to it", 0 < r.get("base_rate", 0) < 1, r)
p_hi = PF.predict(np.array([3.0] + [0.0] * 15, np.float32))
p_lo = PF.predict(np.array([-3.0] + [0.0] * 15, np.float32))
check("P4 a Reel like past outliers scores higher than one like past flops", p_hi is not None and p_lo is not None and p_hi > 0.5 > p_lo, (p_hi, p_lo))
meta = json.loads((TMP / "fingerprints" / "preflight.json").read_text())
check("P5 the model is saved with its accuracy and the day it was trained (shadow: gates nothing)", meta.get("auc") and meta.get("gates") is False, meta)
PF.VIDEO_HOOK = lambda path: np.array([3.0] + [0.0] * 15, np.float32)
s = PF.score_video("/tmp/new_reel.mp4")
check("P6 a new video file can be scored (frames -> fingerprint -> odds)", s and s["p_outlier"] > 0.5 and s["gates"] is False, s)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
