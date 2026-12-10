"""US signal check v1 (Vincent Nov 26: "we control languages, captions and the background ... subtle US cues"). Shadow: scores SOURCE Reels
(we copy them, so scene, text and audio come from the source) on what the platform can read: caption language, how American the scene
looks, which US cues are visible (CLIP on the kept frames). Audio language is "not read yet" until a local speech model is installed.
One score per Reel + what drags it down. Never blocks anything; incremental; capped.
Usage: .venv-embed/bin/python tests/test_us_check_mm6.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="us-"))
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
    import us_check as US  # noqa: E402
except ImportError as exc:
    print("FAIL U0 core/us_check.py exists", repr(exc))
    sys.exit(1)
ST = TMP / "state"; ST.mkdir(parents=True)
def frame(h, code, n, tag):
    d = TMP / "competitors" / h / "frames"; d.mkdir(parents=True, exist_ok=True); (d / f"{code}_{n}.jpg").write_bytes(tag.encode())
frame("ann", "A1", 0, "us"); frame("ann", "A1", 2, "us")
frame("bea", "B1", 0, "abroad")
(ST / "sourcing.json").write_text(json.dumps({"handles": {}, "reels": {
    "A1": {"creator": "ann", "caption": "when he says he's not jealous 😂 #fyp"},
    "B1": {"creator": "bea", "caption": "cuando él dice que no está celoso"},
    "C1": {"creator": "cat", "caption": "no frames for this one"}}}))
calls = {"n": 0}
def hook(paths):
    calls["n"] += len(paths)
    out = []
    for p in paths:
        t = Path(p).read_bytes().decode()
        out.append({"us_scene": 0.8 if t == "us" else 0.1, "cues": ["Starbucks cup"] if t == "us" else []})
    return out
US.SCORE_HOOK = hook
r = US.run(max_n=10)
a, b = US.get("A1"), US.get("B1")
check("U1 an English caption reads as English, a Spanish one does not", a["caption_english"] is True and b["caption_english"] is False, (a, b))
check("U2 scene US-ness and cues come from the kept frames", a["us_scene"] >= 0.7 and "Starbucks cup" in a["cues"], a)
check("U3 the score is higher for the US-looking English Reel", a["score"] > b["score"], (a["score"], b["score"]))
check("U4 what drags it down is said in plain words", any("caption" in w for w in b["drags"]) and any("scene" in w for w in b["drags"]), b["drags"])
check("U5 audio language says not read yet (never a guess)", a["audio"] == "not read yet", a)
check("U6 a Reel with no frames still gets its caption read, scene unknown (None, not 0)", US.get("C1") and US.get("C1")["us_scene"] is None, US.get("C1"))
n = calls["n"]; US.run(max_n=10)
check("U7 a second run scores nothing again (incremental)", calls["n"] == n)
check("U8 the run is capped", US.run(max_n=0).get("done") == 0)
check("U9 cue words never describe the girl (no ethnicity, age or body words)",
      not any(w in json.dumps(US.CUES + US.SCENES["us"] + US.SCENES["other"]).lower() for w in ("woman", "girl", "young", "body", "skin", "face")), US.CUES)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
