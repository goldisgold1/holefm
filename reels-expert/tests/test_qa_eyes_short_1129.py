"""REVIEWER Nov 29: the short-stretch identity check in core/qa_eyes.py (miss 1 of the backtest: e0208e1a, a different woman in the
opening shot whose face was readable for only ~0.6 s, so the 2 s window diluted it with her own frames and the Reel read CLEAN).
Synthetic frames (no ffmpeg, no dlib): frame index is written into pixel (0,0); the face reader is replaced by one that returns a
fixed distance to the bank per frame. Bank mode (10 bank Reels) and pictures-only mode. Writes nothing. No network, no paid calls.
Usage: .venv/bin/python tests/test_qa_eyes_short_1129.py"""
import os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "core"))
import qa_eyes as Q  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


FPS, N, W, H = 30.0, 360, 540, 960            # 12 s Reel
rng = np.random.default_rng(7)
B = rng.standard_normal(128).astype(np.float32); B /= np.linalg.norm(B)
U = rng.standard_normal(128).astype(np.float32); U -= U.dot(B) * B; U /= np.linalg.norm(U)


def bank(n_reels):
    reels = np.repeat(B[None], n_reels, 0).astype(np.float32)
    return {"pics": B[None].copy(), "reels": reels, "hair": np.zeros((0, 3)), "n_reels": n_reels}


def run(dist_of, bk):
    """dist_of(frame index) -> distance of the one face in that frame to the bank (None = no face)."""
    tex = (np.random.default_rng(11).random((H, W + N, 3)) * 200 + 20).astype(np.uint8)   # textured, never blank, no scene jumps

    def frames(_path, w, h):
        for i in range(N):
            a = np.ascontiguousarray(tex[:h, i:i + w]); a[0, 0, 0] = i % 256; a[0, 1, 0] = i // 256   # slow pan, one pixel a frame
            yield a

    def faces(a):
        i = int(a[0, 0, 0]) + 256 * int(a[0, 1, 0]); d = dist_of(i)
        return [] if d is None else [((200, 300, 340, 440), (B + d * U).astype(np.float32))]
    Q._probe, Q._frames, Q._faces = (lambda p: (W, H, FPS)), frames, faces
    return Q.review("synthetic.mp4", "TEST", bank=bk, ocr=False)


# 1. a different woman for ~0.7 s at 2.0-2.7 s (distance 0.65), her own face (0.30) the rest: the 2 s window alone reads it CLEAN
stranger = lambda i: 0.65 if 60 <= i < 81 else 0.30   # noqa: E731
r = run(stranger, bank(12))
print("  stranger 0.7 s, bank mode ->", r["band"], r["reasons"], r["readings"].get("identity_worst"), r["readings"].get("identity_short"))
check("a different face for ~0.7 s is BROKEN (bank mode)", r["band"] == "BROKEN", r)
import re as _re
_t = [float(m) for x in r["reasons"] if "for about" in x for m in _re.findall(r"around ([0-9.]+) s", x)]
check("the reason names the short stretch and a time touching it (1.0-2.7 s)", bool(_t) and 1.0 <= _t[0] <= 2.7, r["reasons"])

# 2. healthy: her face all through, with one wild frame every 2 s (a blink, a turn): never flagged
blips = lambda i: 0.80 if i % 60 == 0 else 0.30   # noqa: E731
h = run(blips, bank(12))
print("  her face + single wild frames ->", h["band"], h["reasons"])
check("single wild frames are not a stranger (CLEAN)", h["band"] == "CLEAN", h)

# 3. healthy near the measured approvals max (0.45) for a whole second: not broken
near = lambda i: 0.45 if 120 <= i < 150 else 0.30   # noqa: E731
n = run(near, bank(12))
check("1 s at the approvals' worst short reading (0.45) is not BROKEN", n["band"] != "BROKEN", n)

# 4. pictures-only mode (no bank yet): bar 0.65; a 0.73 stranger stretch is BROKEN, 0.55 (approvals max) is not
p1 = run(lambda i: 0.73 if 60 <= i < 81 else 0.35, bank(0))
check("pictures-only: a 0.73 stranger stretch is BROKEN", p1["band"] == "BROKEN", p1)
p2 = run(lambda i: 0.55 if 60 <= i < 90 else 0.35, bank(0))
check("pictures-only: 1 s at 0.55 (approvals max) is not BROKEN by the short check",
      not any("for about" in x for x in p2["reasons"]), p2["reasons"])

# 5. no faces at all in the stretch: nothing invented
nf = run(lambda i: None if i < 90 else 0.30, bank(12))
check("frames with no face never make a short-stretch reason", not any("for about" in x for x in nf["reasons"]), nf["reasons"])

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
