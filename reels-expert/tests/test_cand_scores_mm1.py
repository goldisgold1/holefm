"""Market Machine Plan 1, Task 5 (fingerprint side): each profiled candidate's post thumbnails are fingerprinted and compared with
our watched creators; cand_scores.json says how close she looks to our market and which creator she looks most like. Capped per
night, re-scored only when her profile was re-read, thumbnails never kept after scoring. Stub hooks, temp paths.
Usage: .venv-embed/bin/python tests/test_cand_scores_mm1.py"""
import json, os, sys, tempfile
from pathlib import Path
import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="cs-"))
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
os.environ["FINGERPRINTS_STATE_DIR"] = str(TMP / "state")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import fingerprints as FP  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


if not hasattr(FP, "run_candidates"):
    print("FAIL C0 fingerprints.run_candidates exists")
    sys.exit(1)
ST = TMP / "state"
ST.mkdir(parents=True)


def img_hook(paths):
    out = []
    for p in paths:
        v = np.zeros(8, dtype=np.float32)
        v[Path(p).read_bytes()[0] % 8] = 1.0
        out.append(v)
    return np.stack(out)


fetched = []


def fetch_hook(url):
    fetched.append(url)
    return None if "dead" in url else bytes([int(url.rsplit("/", 1)[-1].split(".")[0]) % 8]) * 4


FP.IMAGE_HOOK, FP.TEXT_HOOK, FP.IMG_FETCH_HOOK = img_hook, (lambda t: np.ones((len(t), 8), dtype=np.float32)), fetch_hook
d = TMP / "competitors" / "anna" / "frames"
d.mkdir(parents=True)
(d / "R1_0.jpg").write_bytes(bytes([1]) * 4)
d2 = TMP / "competitors" / "bea" / "frames"
d2.mkdir(parents=True)
(d2 / "R2_0.jpg").write_bytes(bytes([5]) * 4)
(ST / "sourcing.json").write_text(json.dumps({"handles": {"anna": {}, "bea": {}, "gone": {"removed_at": "x"}},
                                              "reels": {"R1": {"creator": "anna", "x": 1}, "R2": {"creator": "bea", "x": 1}}}))
posts = lambda b, n=3: [{"img": f"https://cdn/{b}.jpg", "views": 100} for _ in range(n)]
cands = {"cands": {
    "likeanna": {"handle": "likeanna", "via": ["anna"], "profiled_at": "2026-11-26T00:00:00Z", "profile": {"posts": posts(1)}},
    "likebea": {"handle": "likebea", "via": ["bea"], "profiled_at": "2026-11-26T00:00:00Z", "profile": {"posts": posts(5)}},
    "noposts": {"handle": "noposts", "via": ["anna"], "profiled_at": "2026-11-26T00:00:00Z", "profile": {"posts": []}},
    "deadlinks": {"handle": "deadlinks", "via": ["anna"], "profiled_at": "2026-11-26T00:00:00Z",
                  "profile": {"posts": [{"img": "https://cdn/dead/1.jpg"}]}},
    "unread": {"handle": "unread", "via": ["anna"]}}}
(ST / "creator_candidates.json").write_text(json.dumps(cands))
FP.run(max_n=50)
r = FP.run_candidates(max_n=60)
sc = json.loads((ST / "fingerprints" / "cand_scores.json").read_text())["scores"]
check("C1 a candidate who looks like anna is scored closest to anna", sc.get("likeanna", {}).get("like") == "anna"
      and sc["likeanna"]["closeness"] > 0.99, sc.get("likeanna"))
check("C2 a candidate who looks like bea is matched to bea", sc.get("likebea", {}).get("like") == "bea", sc.get("likebea"))
check("C3 no posts, dead links or no profile read -> no score, no crash", not ({"noposts", "deadlinks", "unread"} & set(sc)), sc)
check("C4 thumbnails are not kept after scoring", not any((ST / "fingerprints" / "cand").rglob("*.jpg")))
n1 = len(fetched)
FP.run_candidates(max_n=60)
check("C5 an already-scored candidate is not fetched again until her profile is re-read", len(fetched) == n1, len(fetched) - n1)
c2 = json.loads((ST / "creator_candidates.json").read_text())
c2["cands"]["likeanna"]["profiled_at"] = "2026-12-30T00:00:00Z"
(ST / "creator_candidates.json").write_text(json.dumps(c2))
FP.run_candidates(max_n=60)
check("C6 a re-read profile is re-scored", len(fetched) > n1)
FP._SRC.clear()
for i in range(5):
    c2["cands"][f"n{i}"] = {"handle": f"n{i}", "via": ["a"], "profiled_at": "2026-11-26T00:00:00Z", "profile": {"posts": posts(1, 1)}}
(ST / "creator_candidates.json").write_text(json.dumps(c2))
r = FP.run_candidates(max_n=2)
check("C7 the nightly cap holds", r.get("scored") == 2, r)
check("C8 a removed creator is never a match", all(v.get("like") != "gone" for v in json.loads((ST / "fingerprints" / "cand_scores.json").read_text())["scores"].values()))

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
