"""REVIEWER Nov 29: a face smaller than 5 % of the picture's width is not read (first live carousel run: dlib found a "face" 3.9 %
wide in a flower wall behind her back, distance 0.85 -> a false reject). MEASURED: the 147 Story pictures with a face had their
largest face at >= 6.3 % of the width. Uses the real slide when it is on the server, else skips that check.
Usage: .venv/bin/python tests/test_machine_review_face_1129.py"""
import os, sys, tempfile
os.environ["MACHINE_REVIEW_STATE"] = tempfile.mkdtemp(prefix="mrf-")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import machine_review as MR  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


check("a 3.9 % wide face is not read", not MR._readable_face(0.039))
check("a 6.3 % wide face is read", MR._readable_face(0.063))
P = "/var/lib/reel-sources/review/content/car-261111-ccopy-cc4-de9sr-ddr4k-6-da0b4c0d.jpg"
if os.path.isfile(P):
    r = MR._face(P, "M1")
    check("the flower-wall back view reads as no face (not a stranger)", r.get("faces") == 0, r)
print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
