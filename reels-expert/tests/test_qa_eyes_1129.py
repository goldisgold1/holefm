"""X2 Nov 29: core/qa_eyes.py (machine eyes for a finished Reel, OFF = not wired anywhere).
Small synthetic clips made from a still picture with a slow pan: clean, frozen stretch in the middle of motion, black frames,
plus: a missing file goes to a person (never passes), and no other module imports qa_eyes.
Uses her identity picture read-only when present (else a plain picture: identity is then 'no face', which must not be CLEAN).
Writes only to a temp folder. No paid calls, no network. Usage: .venv/bin/python tests/test_qa_eyes_1129.py"""
import os, subprocess, sys, tempfile
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "core"))
import qa_eyes as Q  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


TMP = tempfile.mkdtemp(prefix="qae-")
PIC = "/var/lib/story-images/refs/identity.jpg"
HAVE_FACE = os.path.isfile(PIC)


def base_picture():
    if HAVE_FACE:
        im = Image.open(PIC).convert("RGB")
    else:
        rng = np.random.default_rng(1); im = Image.fromarray((rng.random((1280, 960, 3)) * 255).astype(np.uint8))
    return im.resize((720, 960))


def clip(name, frozen=None, black=None, n=90, fps=30):
    """n frames of a slow pan across the picture; frozen=(a,b) repeats frame a until b; black=(a,b) black frames."""
    im = np.array(base_picture()); out = os.path.join(TMP, name + ".mp4")
    p = subprocess.Popen([Q.FFMPEG, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "540x960", "-r", str(fps), "-i", "-",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", out], stdin=subprocess.PIPE)
    last = None
    for i in range(n):
        x = int(i * 1.8) % 180
        fr = im[:, x:x + 540].copy()
        fr = (fr.astype(np.int16) + int(6 * np.sin(i / 3))).clip(0, 255).astype(np.uint8)   # light breathing so frames always differ
        if frozen and frozen[0] <= i < frozen[1]:
            fr = last if last is not None else fr
        elif black and black[0] <= i < black[1]:
            fr = np.zeros_like(fr)
        else:
            last = fr
        if frozen and i == frozen[0]:
            last = fr
        p.stdin.write(np.ascontiguousarray(fr).tobytes())
    p.stdin.close(); p.wait()
    return out


# a bank made from the same picture: her face in the clip sits at distance ~0 -> identity clean
if HAVE_FACE:
    pics, hair = Q._picture_embs([PIC])
    BANK = {"pics": np.array(pics, np.float32).reshape(-1, 128), "reels": np.zeros((0, 128), np.float32), "hair": np.array(hair).reshape(-1, 3), "n_reels": 0}
else:
    BANK = {"pics": np.zeros((0, 128), np.float32), "reels": np.zeros((0, 128), np.float32), "hair": np.zeros((0, 3)), "n_reels": 0}

clean = Q.review(clip("clean"), "TEST", bank=BANK, ocr=False)
print("  clean ->", clean["band"], clean["reasons"], clean["seconds"], "s")
if HAVE_FACE:
    check("clean clip of her picture is CLEAN", clean["band"] == "CLEAN", clean)
    check("clean clip read her face", clean["readings"].get("faces_read", 0) >= 3, clean["readings"])
else:
    check("no reference face is never CLEAN", clean["band"] != "CLEAN", clean)
check("clean clip has no blank frames", clean["readings"]["blank_run"] == 0, clean["readings"])
check("clean clip has no frozen stretch", clean["readings"]["stall"] < Q.CONFIG["stall_unsure"], clean["readings"])
check("seconds reported", isinstance(clean["seconds"], float) and clean["seconds"] >= 0, clean["seconds"])

fro = Q.review(clip("frozen", frozen=(30, 66)), "TEST", bank=BANK, ocr=False)
print("  frozen ->", fro["band"], fro["reasons"])
check("frozen 1.2 s in the middle of motion goes to a person", fro["band"] == "UNSURE" and any("freezes" in r for r in fro["reasons"]), fro)
check("frozen stretch is flagged at about 1.0 s", any(f["why"] == "frozen" and 0.8 <= f["t_s"] <= 1.3 for f in fro["flagged_frames"]), fro["flagged_frames"])
check("frozen is not BROKEN (motion checks never break a Reel alone)", fro["band"] != "BROKEN", fro["band"])

blk = Q.review(clip("black", black=(40, 50)), "TEST", bank=BANK, ocr=False)
print("  black ->", blk["band"], blk["reasons"])
check("10 black frames go to a person", blk["band"] == "UNSURE" and any("blank" in r for r in blk["reasons"]), blk)
check("black run length read", blk["readings"]["blank_run"] >= 8, blk["readings"])

miss = Q.review(os.path.join(TMP, "nope.mp4"), "TEST", bank=BANK, ocr=False)
check("unreadable file goes to a person, never CLEAN", miss["band"] == "UNSURE" and miss["reasons"], miss)

# identity bar: a bank of a different face must not read as her
if HAVE_FACE:
    other = {"pics": (BANK["pics"] + 0.12 * np.sign(np.random.default_rng(3).standard_normal(BANK["pics"].shape))).astype(np.float32),
             "reels": np.zeros((0, 128), np.float32), "hair": BANK["hair"], "n_reels": 0}
    o = Q.review(os.path.join(TMP, "clean.mp4"), "TEST", bank=other, ocr=False)
    print("  other-face bank ->", o["band"], o["readings"].get("identity_worst"))
    check("a far-away reference face is BROKEN", o["band"] == "BROKEN" and any("not her face" in r for r in o["reasons"]), o)

# bank build is atomic and re-runnable
if HAVE_FACE:
    import types
    Q._ref_pictures = lambda m: [PIC]
    bp = os.path.join(TMP, "bank_TEST.npz")
    r1 = Q.build_bank("TEST", [os.path.join(TMP, "clean.mp4")], bp); r2 = Q.build_bank("TEST", [os.path.join(TMP, "clean.mp4")], bp)
    b = Q.load_bank("TEST", bp)
    check("build_bank twice gives the same bank", r1["reels"] == r2["reels"] == 1 and b["n_reels"] == 1, (r1, r2, b["n_reels"]))
    check("no temp files left by build_bank", not [f for f in os.listdir(TMP) if f.startswith("tmp")], os.listdir(TMP))

# captions: features on hand-made OCR words (no tesseract needed)
W = lambda t, x, y: [t, 95, x, y, 0.08, 0.03, "n"]
one = [{"t": i / 2, "w": [W("hello", 0.3, 0.70), W("there", 0.45, 0.70)]} for i in range(6)]
two = [{"t": i / 2, "w": [W("hello", 0.3, 0.70), W("there", 0.45, 0.70), W("hello", 0.3, 0.30), W("there", 0.45, 0.30)]} for i in range(6)]
f1 = Q.text_features(one); f2 = Q.text_features(two)
b1 = Q.text_verdict(f1); b2 = Q.text_verdict(f2)
check("one caption block is not a caption fault", not b1[0] and not b1[1], b1)
check("the same caption twice at once is flagged", bool(b2[0] or b2[1]), (f2, b2))

# OFF: nothing imports or calls qa_eyes
cmd = ["grep", "-rlE", r"qa_eyes", "--include=*.py", "--include=*.js", "--include=*.sh", "--include=*.service", "--include=*.timer"]
cmd += [f"--exclude-dir={d}" for d in (".venv", ".venv-embed", "uploads", "node_modules", "backups", "deploy_backups", "tests", "outputs", "output", "cache", "logs", ".git")]
hits = subprocess.run(cmd + [ROOT, "/etc/systemd/system"], capture_output=True, text=True, timeout=300).stdout.split()
hits = [h for h in hits if not h.endswith("qa_eyes.py") and ".bak-" not in h]
# REVIEWER Nov 29: the machine reviewer is the one caller (core/machine_review.py, behind its switches); nothing else may import it
hits = [h for h in hits if not h.endswith("core/machine_review.py")]
import re as _re   # a file that only NAMES qa_eyes in its notes (prepost_shape) is not a caller
hits = [h for h in hits if _re.search(r"^\s*(from\s+\S+\s+)?import\s+[^\n]*\bqa_eyes\b", open(h, errors="ignore").read(), _re.M)]
check("only core/machine_review.py imports qa_eyes", not hits, hits)

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
