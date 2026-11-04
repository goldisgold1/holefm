"""
End-to-end integration verification (no live APIs, no ffmpeg). Stubs the external boundaries
(WaveSpeed, downloads, ffmpeg finish ops) and proves the ORCHESTRATION is correct:
route -> Stage 0 -> generate -> segment -> finish chain -> state logging -> cost tracking, plus
router/cost/qc/carousel/agent logic. Run:  python verify.py
"""
from __future__ import annotations
import sys, types, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core")); sys.path.insert(0, str(ROOT / "clients"))

RESULTS = []
def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}  {detail if not cond else ''}")

# ---- stub external boundaries ----
import wavespeed_client as WS
def _stub_upload(self, p): return "http://stub/" + Path(p).name
def _stub_run(self, model, payload, **k): return {"status": "completed", "outputs": ["http://stub/out.mp4"]}
def _stub_faceswap(self, v, i, prompt, scene_img_url=None, **k): return {"outputs": ["http://stub/gen.mp4"]}
def _stub_storyboard(self, s, i, g, **k): return {"outputs": ["http://stub/sb.mp4"]}
def _stub_upscale(self, url, target_resolution="1080p"): return {"outputs": ["http://stub/up.mp4"]}
WS.WaveSpeedClient.upload_file = _stub_upload
WS.WaveSpeedClient.run = _stub_run
WS.WaveSpeedClient.seedance_faceswap = _stub_faceswap
WS.WaveSpeedClient.seedance_storyboard = _stub_storyboard
WS.WaveSpeedClient.upscale_video = _stub_upscale

import finish as F
def _w(dest):  # write a tiny dummy file, return path
    Path(dest).parent.mkdir(parents=True, exist_ok=True); Path(dest).write_bytes(b"stub"); return str(dest)
F.video_duration = lambda p: 5.0
F.download = lambda url, dest, **k: _w(dest)
F.upscale = lambda url, target_resolution="1080p": "http://stub/up.mp4"
F.split_video = lambda p, d, m: [_w(str(Path(d) / "seg_01.mp4"))]
F.stitch = lambda clips, out: _w(out)
F.post_fx = lambda i, o, **k: _w(o)
F.repurpose = lambda i, o, **k: _w(o)
F.export = lambda i, plat, o: _w(o)
F.burn_captions = lambda v, c, o: _w(o)

import cost as COST
COST.balance = lambda: 100.0            # plenty for the budget guard

# ---- 1. unit logic ----
print("\n[1] unit logic")
import router, qc, carousels, hooks, promptcraft
from clients.kie_client import KieClient
check("router talking_head->motion_control", router.route({"format": "talking_head"})["lane"] == "motion_control")
check("router skit->storyboard", router.route({"format": "skit", "scene_count": 4})["lane"] == "seedance_storyboard")
check("qc gate escalate on low", qc.gate({"prompt_clarity": 3, "match_to_reference": 9, "realism_confidence": 9})["action"] == "escalate")
check("carousel auto-variant shape", [s["role"] for s in carousels.carousel_from_reel({"hook": "h", "cta": "c"}, 4)] == ["hook", "body", "body", "cta"])
check("promptcraft realism footer idempotent", promptcraft.augment(promptcraft.augment("x")) == promptcraft.augment("x"))
check("kie nsfw_checker defaults off", KieClient.validate_input({"prompt": "x"})["nsfw_checker"] is False)
check("kie nsfw_checker can turn on", KieClient.validate_input({"prompt": "x", "nsfw_checker": True})["nsfw_checker"] is True)

# ---- 2. cost + budget ----
print("\n[2] cost + budget")
est = COST.estimate_model("bytedance/seedance-2.0/text-to-video", 5)
check("seedance est ~2.30", 2.0 <= est <= 2.6, f"got {est}")
g = COST.BudgetGuard(cap_usd=10.0); g.record(3.0)
try:
    g.check(20.0); check("budget cap blocks overspend", False)
except COST.BudgetError:
    check("budget cap blocks overspend", True)

# ---- 3. full pipeline recreate (seedance keep, stubbed) ----
print("\n[3] pipeline recreate (stubbed end-to-end)")
import state as S, pipeline as P
hist_before = len(S.get_history())
job = {"id": "verify_job", "ref_video": str(ROOT / "verify.py"),  # any existing file (duration stubbed)
       "ref_id": "verify_ref_1", "mode": "direct_copy", "spec": {"format": "viral"},
       "identity_img": str(ROOT / "verify.py")}
plan = P.recreate(dict(job))
check("pipeline status done", plan.get("status") == "done", f"got {plan.get('status')}")
check("pipeline produced final output", bool((plan.get("outputs") or {}).get("final")))
check("finish chain ran steps", any("finish" in s for s in plan.get("steps", [])))
check("history logged", len(S.get_history()) == hist_before + 1)
check("cost tracked", plan.get("cost", 0) > 0)

# ---- 4. storyboard lane (images-only) ----
print("\n[4] storyboard lane")
sb = P.recreate({"id": "verify_sb", "ref_video": str(ROOT / "verify.py"), "ref_id": "sb1",
                 "mode": "creative", "spec": {"format": "skit", "scene_count": 4},
                 "storyboard_img": str(ROOT / "verify.py"), "identity_img": str(ROOT / "verify.py"),
                 "gemini_json": "{}"})
check("storyboard status done", sb.get("status") == "done", f"got {sb.get('status')}")

# ---- 5. agent plan/gate (no spend) ----
print("\n[5] agent plan")
import agent
cands = [{"handle": "@x", "format_id": "f1", "new_format": True, "url": "u1", "multiplier": 9.0,
          "video": str(ROOT / "verify.py"), "format_guess": "viral", "beat_count": 1}]
pl = agent.plan(cands, max_n=3, budget=100.0, mode="direct_copy")
check("agent plan selects within budget", pl["selected"] >= 1, f"selected {pl['selected']}")

# ---- summary ----
passed = sum(1 for _, ok, _ in RESULTS if ok)
print(f"\n==== {passed}/{len(RESULTS)} checks passed ====")
sys.exit(0 if passed == len(RESULTS) else 1)
