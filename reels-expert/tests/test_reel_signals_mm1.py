"""Market Machine Plan 1, Task 3: Reel signals, the machine facts every Reel gets for free (no model, no spend).
x (views / her median), how fast it climbed on its first day, engagement per view, length, and whether we hold its frames.
Velocity uses the first observed history point (history keeps <= 6 points and the 72 h re-scrape makes 24/48 h points rare), so it
is labelled approximate; missing data is None, never 0.
Usage: python tests/test_reel_signals_mm1.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="rs-"))
os.environ["PROOF_FRAMES_ROOT"] = str(TMP / "competitors")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import reel_signals as RS  # noqa: E402
except ImportError as exc:
    print("FAIL S0 core/reel_signals.py exists", repr(exc))
    sys.exit(1)

RS.STATE = TMP
base = {"creator": "anna", "posted_at": "2026-11-20T00:00:00Z", "views": 9000, "likes": 450, "comments": 30, "x": 4.2, "duration": 14}
r1 = dict(base, history=[{"at": "2026-11-20T20:00:00Z", "views": 4000, "likes": 200, "comments": 10}])
s1 = RS.signals("AAA1", r1)
check("S1 velocity = views per first day from the first history point (4000 in 20 h -> 4800)", abs((s1["velocity"] or 0) - 4800) < 1, s1)
check("S1b age of the first point is reported", s1["age_h_first"] == 20.0, s1)
check("S1c x is copied as is", s1["x"] == 4.2, s1)
s2 = RS.signals("AAA2", dict(base, history=[]))
check("S2 no history -> velocity None, not 0", s2["velocity"] is None and s2["v_first"] is None, s2)
s3 = RS.signals("AAA3", dict(base, views=0, history=[]))
check("S3 zero views -> per-view rates None", s3["likes_pv"] is None and s3["comments_pv"] is None, s3)
check("S3b per-view rates on a normal Reel", abs(s1["likes_pv"] - 0.05) < 1e-9 and abs(s1["comments_pv"] - 30 / 9000) < 1e-6, s1)
s4 = RS.signals("AAA4", dict(base, history=[{"at": "2026-11-19T00:00:00Z", "views": 10}]))
check("S4 a history point before posted_at never gives a negative age (age floor 1 h)", (s4["velocity"] or 0) > 0, s4)

fdir = TMP / "competitors" / "anna" / "frames"
fdir.mkdir(parents=True)
(fdir / "AAA1_0.jpg").write_bytes(b"x")
(fdir / "AAA1_1.jpg").write_bytes(b"x")
src = {"handles": {"anna": {}}, "reels": {"AAA1": r1, "AAA2": dict(base, history=[])}}
(TMP / "sourcing.json").write_text(json.dumps(src))
out = RS.build()
data = json.loads((TMP / "reel_signals.json").read_text())
check("S5 build writes one row per Reel", out["n"] == 2 and set(data["reels"]) == {"AAA1", "AAA2"}, out)
check("S6 has_frames true only where frame 0 exists", data["reels"]["AAA1"]["has_frames"] is True and data["reels"]["AAA2"]["has_frames"] is False, data["reels"])
check("S7 load() returns the same rows", set(RS.load()["reels"]) == {"AAA1", "AAA2"})

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
