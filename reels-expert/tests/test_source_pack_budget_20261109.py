"""coder_fix Nov 9: source pack timed out and one source failed every run. Fault cases, on a temp store. SP_PATH = module file to test."""
import importlib.util, json, os, subprocess, sys, tempfile, time, types
from pathlib import Path
path = os.environ.get("SP_PATH") or str(Path(__file__).resolve().parent.parent / "core" / "source_pack.py")
spec = importlib.util.spec_from_file_location("sp_under_test", path); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
tmp = Path(tempfile.mkdtemp())
S.STORE, S.LOCK, S.PACKS = tmp / "s.json", tmp / ".l", tmp / "packs"
fails = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name, info if not ok else "")
    if not ok: fails.append(name)
class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t
def setup(codes, cands, build, compare):
    S.STORE.unlink(missing_ok=True)
    hs = types.ModuleType("higgsfield_step"); hs._ro = lambda: types.SimpleNamespace(find_media=lambda c: "/x.mp4")
    pt = types.ModuleType("prepub_transcript"); pt.candidates = lambda: cands; pt.source_file = lambda i: "/s.mp4"
    rp = types.ModuleType("reel_post"); rp._local_file = lambda o: ("/r.mp4", False)
    sys.modules.update(higgsfield_step=hs, prepub_transcript=pt, reel_post=rp)
    S._wanted_codes = lambda: list(codes); S.build = build; S.compare = compare
def run(clock):
    try: return S.run(log=lambda m: None, clock=clock)
    except TypeError: return S.run(log=lambda m: None)
# 1 real file: audio longer than the picture. Asking past the last frame killed the pack.
v = str(tmp / "v.mp4")
subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","testsrc=s=64x64:r=10:d=16","-f","lavfi","-i","sine=d=16.07","-c:v","libx264","-c:a","aac",v],check=True)
try:
    S.make_sheet(v, S.sheet_times(S._duration(v), []), tmp / "sheet.jpg"); ok, err = True, ""
except Exception as e: ok, err = False, repr(e)[:120]
check("sheet survives audio longer than picture", ok and (tmp / "sheet.jpg").stat().st_size > 0, err)
check("duration is the picture, not the audio", abs(S._duration(v) - 16.0) < 0.02, S._duration(v))
try:
    S.make_sheet(v, [0.0, 99.0], tmp / "s2.jpg"); ok, err = True, ""
except Exception as e: ok, err = False, repr(e)[:120]
check("one unreadable sample is skipped", ok, err)
# 2 budget: 4 min packs and 1 min compares must stop before the 900 s kill, and compares still get a turn
clock = Clock(); calls = []
def bld(code, p): clock.t += 240; calls.append(code); return {"code": code, "version": S.PACK_VERSION, "words_from": "audio", "built_at": "2026-11-09T00:00:00Z", "takes": "one_take", "camera": "x"}
def cmp_(a, b, o): clock.t += 60; calls.append("c"); return {"worst_face": 0.1, "sheet": "x", "at": "x"}
cands = [{"rv_id": f"R{i}", "ec_id": "E", "output": "https://x.test/o.mp4", "source_id": "s"} for i in range(4)]
setup([f"A{i}" for i in range(4)], cands, bld, cmp_)
r = run(clock)
check("run ends inside 900 s at 4 min a pack", clock.t < 900, clock.t)
check("slow packs still leave room for a compare", r["compares"] >= 1, r)
check("stops starting packs after the budget", r["packs"] == 2, r)
# 3 a failing source waits instead of leading every run
clock = Clock(); tries = []
def bad(code, p): tries.append(code); raise ValueError("boom")
setup(["BAD"], [], bad, cmp_)
run(clock); run(clock)
check("failed source not retried on next run", len(tries) == 1, tries)
d = json.loads(S.STORE.read_text()) if S.STORE.exists() else {}
check("failure is on record", (d.get("failures") or {}).get("BAD", {}).get("count") == 1, d)
if (d.get("failures") or {}).get("BAD"):
    d["failures"]["BAD"]["ts"] = int(time.time()) - 21601; S.STORE.write_text(json.dumps(d))
run(clock)
check("failed source retried after the wait", len(tries) == 2, tries)
S.build = bld
d = json.loads(S.STORE.read_text()); d["failures"]["BAD"]["ts"] = 0; S.STORE.write_text(json.dumps(d))
run(clock)
check("success clears the failure", "BAD" not in json.loads(S.STORE.read_text()).get("failures", {}))
print("FAILED" if fails else "ALL PASS", len(fails)); sys.exit(1 if fails else 0)
