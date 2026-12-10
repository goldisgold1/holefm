"""ap1129 FAC (Nov 29): one stalled OCR call killed the whole source pack under load (Nov 28 18:13-22:28 UTC+1: 13 runs in a row
'pack failed ...: TimeoutExpired tesseract ... 60 seconds', packs 0), so the video rows of 3 live paid jobs stayed awaiting_source
and the Producer blocked them (6a56ecee4e, 60f09a7e7b, ce170fc0b9). The rule proven here: a sample whose OCR stalls is tried once
more; if it stalls again it borrows its neighbours' words (a caption is never under-masked); more than OCR_UNREAD_MAX of the
samples unread still fails the build exactly as before (TimeoutExpired, so the short retry wait still applies).
SP_PATH = module file to test (default core/source_pack.py)."""
import importlib.util, os, subprocess, sys, tempfile
from pathlib import Path
path = os.environ.get("SP_PATH") or str(Path(__file__).resolve().parent.parent / "core" / "source_pack.py")
spec = importlib.util.spec_from_file_location("sp_under_test", path); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
from PIL import Image
fails = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else info)
    if not ok: fails.append(name)
IM = Image.new("RGB", (72, 128))
S._frame_or_none = lambda p, t, w: IM
S._frame = lambda p, t, w: IM
S._people = lambda im: 1
CAP = [{"t": "hello", "x": 0.2, "y": 0.8, "w": 0.15, "h": 0.04}, {"t": "there", "x": 0.4, "y": 0.8, "w": 0.15, "h": 0.04},
       {"t": "friend", "x": 0.6, "y": 0.8, "w": 0.15, "h": 0.04}]
def run_scan(stall, n_stall=2, dur=5.0):
    """10 samples (0.5 s steps over 5 s); every sample shows the same caption line, except stalled ones."""
    tries = {}
    cur = {"sample": 0, "tries": 0}
    def _read_text(im):
        s = cur["sample"]
        tries[s] = tries.get(s, 0) + 1
        if s in stall and tries[s] <= n_stall:
            raise subprocess.TimeoutExpired(cmd=["tesseract"], timeout=60)
        return [dict(w) for w in CAP]
    S._read_text = _read_text
    real_people = S._people
    def people(im):   # called once per sample, before the OCR: advances the sample index
        cur["sample"] = people.n; people.n += 1
        return 1
    people.n = 0
    S._people = people
    try:
        return S.scan("x.mp4", dur, [{"start": 0.0, "end": dur}]), tries
    finally:
        S._people = real_people
# 1. no stall: one caption window over the whole clip
r, _ = run_scan(set())
check("no stall: one caption window 0-5 s", len(r["windows"]) == 1 and r["windows"][0]["start"] == 0 and r["windows"][0]["end"] >= 4.7, r["windows"])
# 2. one sample stalls twice (both tries): the pack is still built and the caption still covers that second
try:
    r, tries = run_scan({4}, n_stall=2); ok, err = True, ""
except subprocess.TimeoutExpired as e:
    r, ok, err = None, False, repr(e)
check("one stalled sample does not kill the pack", ok, err)
check("the stalled second is still masked (one window 0-5 s)", bool(r) and len(r["windows"]) == 1 and r["windows"][0]["start"] == 0 and r["windows"][0]["end"] >= 4.7, r and r["windows"])
check("the pack says how many samples were unread", bool(r) and r.get("ocr_unread") == 1, r and r.get("ocr_unread"))
# 3. a stall that clears on the second try loses nothing
try:
    r, tries = run_scan({3}, n_stall=1); ok = True
except subprocess.TimeoutExpired:
    r, ok = None, False
check("a stall that clears on retry: built, nothing unread", ok and r.get("ocr_unread") == 0 and tries.get(3) == 2, (r or {}).get("ocr_unread"))
# 4. too many unread samples: fails exactly as before (TimeoutExpired)
try:
    run_scan({1, 4, 7}, n_stall=2); raised = False
except subprocess.TimeoutExpired:
    raised = True
check("3 of 10 unread still fails the build with TimeoutExpired", raised)
print("ALL PASS" if not fails else f"{len(fails)} FAIL: {fails}")
sys.exit(1 if fails else 0)
