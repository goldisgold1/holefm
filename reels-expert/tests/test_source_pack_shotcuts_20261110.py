"""Coder 2026-11-10 shotcuts: source cuts / captions / people / Image 1's shot in video_prompt. Temp store, no paid call. SP_PATH = module file to test (default core/source_pack.py)."""
import importlib.util, json, os, shutil, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
path = os.environ.get("SP_PATH") or str(ROOT / "core" / "source_pack.py")
spec = importlib.util.spec_from_file_location("sp_under_test", path); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
import numpy as np, higgsfield_step as HS
tmp = Path(tempfile.mkdtemp())
shutil.copy(ROOT / "state" / "source_packs.json", tmp / "s.json")
S.STORE, S.LOCK, S.PACKS = tmp / "s.json", tmp / ".l", tmp / "packs"
fails = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else info)
    if not ok: fails.append(name)
def gates(p): return HS.legend_check(p) or HS.take_check(p) or HS.no_text_check(p)
# synthetic: grey frames 96x170, 15 fps
rng = np.random.default_rng(1)
def clip(n, spike=None, move=8.0):
    base = rng.integers(60, 180, (170, 96)).astype(np.float32); fr = []
    for i in range(n):
        base = np.clip(base + rng.normal(0, move, base.shape), 0, 255)
        if spike == i: base = rng.integers(0, 255, (170, 96)).astype(np.float32)
        fr.append(base.copy())
    return np.array(fr).astype(np.uint8)
check("cut: a one-frame jump inside handheld motion is found", [c["at_s"] for c in S.source_cuts(clip(60, 30, 14.0), 15)] != [], S.source_cuts(clip(60, 30, 14.0), 15))
check("no cut: a fast sustained move is not a cut", S.source_cuts(clip(60, None, 25.0), 15) == [], S.source_cuts(clip(60, None, 25.0), 15))
# real sources
def real(code):
    f = HS._ro().find_media("ig:" + code)
    return S.build(code, str(f)) if f else None
dc = real("Dc7ZhI5pGwC"); cafe = real("DfTOIYTtkTC")
if not dc or not cafe: print("SKIP real sources missing"); sys.exit(1 if fails else 0)
check("Dc7Z: a hard cut near 2.1 s", any(abs(float(c["at_s"]) - 2.13) < 0.2 for c in dc["cuts"]), dc["cuts"])
check("Dc7Z: shot 1 is 0-2.1 s", len(dc["shots"]) >= 2 and abs(dc["shots"][0]["end"] - 2.13) < 0.2, dc["shots"])
check("Dc7Z: caption 'how it ended' found", any("ended" in c["text"].lower() for c in dc["captions"]), dc["captions"])
check("Dc7Z: shot 1 is not a certain single person", dc["shots"][0]["people"] != 1, dc["shots"])
check("cafe: still one take", cafe["takes"] == "one_take" and cafe["cuts"] == [], cafe["cuts"])
check("cafe: caption 'Rejecting myself' found", any("rejecting" in c["text"].lower() for c in cafe["captions"]), cafe["captions"])
check("cafe: more than one person", (cafe["shots"][0]["people"] or 0) >= 2, cafe["shots"])
check("cafe: hand correction kept", bool(cafe.get("corrected")))
p1 = S.video_prompt(dc, 4.0); p0 = S.video_prompt(dc, 1.0); pn = S.video_prompt(dc, None)
check("Dc7Z prompt: Shot lines + Hard cut", "Shot 1 [0-" in p1 and "Hard cut." in p1 and "Shot 2 [" in p1, p1)
l = {i: [x for x in p1.splitlines() if x.startswith(f"Shot {i} ")] for i in (1, 2)}
check("pose line on the shot Image 1 comes from (t=4.0 -> shot 2)", "exact pose of Image 1" in l[2][0] and "exact pose of Image 1" not in l[1][0], p1)
check("pose line on shot 1 when t is in shot 1", "exact pose of Image 1" in [x for x in p0.splitlines() if x.startswith("Shot 1 ")][0])
check("pose line on shot 1 when no time", "exact pose of Image 1" in [x for x in pn.splitlines() if x.startswith("Shot 1 ")][0])
check("exactly one pose sentence", p1.count("exact pose of Image 1") == 1, p1.count("exact pose of Image 1"))
check("Dc7Z prompt: others line for the kiss shot, no 'No new people'", "stays as they are in this shot" in l[1][0] and "No new people" not in p1, p1)
check("Dc7Z prompt: no 'Generate single shot'", "Generate single shot" not in p1)
pc = S.video_prompt(cafe, 4.0)
check("cafe prompt: single shot + others, no 'No new people'", "Generate single shot" in pc and "Anyone else in Video 1 stays as they are" in pc and "No new people" not in pc, pc)
one = {"version": S.PACK_VERSION, "words_from": "audio", "words": [], "duration_s": 5, "shots": [{"n": 1, "start": 0, "end": 5, "people": 1}], "captions": []}
check("one person everywhere: 'No new people.' stays", "No new people." in S.video_prompt(one, 1.0))
check("people unknown (None) is not read as one", "No new people" not in S.video_prompt({**one, "shots": [{"n": 1, "start": 0, "end": 5, "people": None}]}, 1.0))
for n, p in (("dc t4", p1), ("dc t1", p0), ("dc none", pn), ("cafe", pc), ("one", S.video_prompt(one, 1.0))):
    check(f"gates pass ({n})", gates(p) is None, gates(p))
print(json.dumps({"dc_cuts": dc["cuts"], "dc_shots": dc["shots"], "dc_caps": [c["text"] for c in dc["captions"]], "cafe_shots": cafe["shots"], "cafe_caps": [c["text"] for c in cafe["captions"]]}))
shutil.rmtree(tmp, ignore_errors=True)
print("FAILED" if fails else "ALL PASS", fails)
sys.exit(1 if fails else 0)
