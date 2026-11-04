"""
Full no-submit feature test. Exercises EVERY feature in dry-run / offline mode:
- No WaveSpeed generation, no uploads, no browser submits, no spend.
- Finish-chain ops run real ffmpeg on a tiny local clip (free, local only).
Run:  python test_all.py
"""
from __future__ import annotations
import sys, time, traceback, os, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core")); sys.path.insert(0, str(ROOT / "clients"))

PASS, FAIL = [], []
def ok(name):  PASS.append(name); print(f"  PASS  {name}")
def bad(name, e): FAIL.append((name, str(e))); print(f"  FAIL  {name}  -> {str(e)[:120]}")
def sec(t): print(f"\n[{t}]")

def _find_src() -> str:
    """First existing mp4: TEST_SRC env, the operator's machine path, or any reel this machine has."""
    cands = [os.environ.get("TEST_SRC", ""), r"C:\Users\Administrator\Desktop\AI OFM\Reeleds\24.5\0524.mp4"]
    for c in cands:
        if c and Path(c).exists():
            return c
    for d in (ROOT / "competitors", ROOT / "uploads", ROOT / "outputs"):
        hit = next(iter(sorted(d.rglob("*.mp4"))), None) if d.exists() else None
        if hit:
            return str(hit)
    return cands[1]

SRC = _find_src()
CLIP = str(ROOT / "outputs" / "_test_clip.mp4")
AUD  = str(ROOT / "outputs" / "_test_audio.m4a")

# ---------- 0. imports ----------
sec("0. module imports")
MODS = ["config_loader","cost","state","router","identity_qc","finish","stage0","browser_bridge",
        "scrape","pipeline","carousels","measure","agent","study","promptcraft","hooks","qc","collect",
        "playwright_driver","clipboard_image","wavespeed_client","gemini_client"]
import importlib
for m in MODS:
    try: importlib.import_module(m); ok(f"import {m}")
    except Exception as e: bad(f"import {m}", e)

import config_loader as C, router as R, cost as CO, finish as F, stage0 as ST, pipeline as P
import carousels, hooks, qc, study, agent, promptcraft as PC, state as S, browser_bridge as B, scrape, collect
import sync as SYNC

# ---------- 1. config + keys ----------
sec("1. config + keys (no network)")
try:
    assert C.get("wavespeed.models.seedance_t2v_refs"); ok("config loads + model paths")
except Exception as e: bad("config", e)
try:
    have = bool(C.key("WAVESPEED_API_KEY")) and bool(C.key("GEMINI_API_KEY")); ok(f"keys present={have}")
except Exception as e: bad("keys", e)
try:
    ck = C.get("browser_lanes.instagram_cookie_file"); assert Path(ROOT/ck).exists(); ok("IG cookie file present")
except Exception as e: bad("IG cookie", e)

# ---------- 2. router ----------
sec("2. router (all formats)")
cases = {"talking_head":"motion_control","dancing":"motion_control","captions":"kling_web",
         "skit":"seedance_storyboard","viral":"seedance_storyboard"}
for fmt,exp in cases.items():
    try:
        got = R.route({"format":fmt,"scene_count":4 if "sk" in fmt or "vir" in fmt else 1,
                       "motion_is_point": fmt=="dancing"})["lane"]
        ok(f"route {fmt}->{got}") if got==exp else bad(f"route {fmt}", f"got {got} exp {exp}")
    except Exception as e: bad(f"route {fmt}", e)

# ---------- 3. cost + budget ----------
sec("3. cost + budget guard")
try:
    est = CO.estimate_job([{"model":C.model("seedance_t2v_refs")},{"model":"bytedance/video-upscaler"}])
    assert est["total"]>0; ok(f"cost estimate ${est['total']}")
except Exception as e: bad("cost estimate", e)
try:
    g = CO.BudgetGuard(cap_usd=1.0)
    try: g.check(5.0); bad("budget cap","did not block")
    except CO.BudgetError: ok("budget cap blocks overspend")
except Exception as e: bad("budget guard", e)

# ---------- 4. pipeline dry-runs (NO spend) ----------
sec("4. pipeline dry-runs (no submit)")
lanes = [
  ("talking_head->kling_mc/HoleAI", {"id":"t1","ref_video":SRC,"ref_id":"a","spec":{"format":"talking_head"},"avatar_id":"car"}),
  ("skit->storyboard", {"id":"t2","ref_video":SRC,"ref_id":"b","spec":{"format":"skit","scene_count":4}}),
  ("direct_copy->seedance", {"id":"t3","ref_video":SRC,"ref_id":"c","mode":"direct_copy","spec":{"format":"viral"}}),
  ("replace(scene tweak)", {"id":"t4","ref_video":SRC,"ref_id":"d","mode":"direct_copy","tweak":"make it beach","spec":{}}),
  ("creative->storyboard", {"id":"t5","ref_video":SRC,"ref_id":"e","mode":"creative","spec":{}}),
]
for name,job in lanes:
    try:
        r = P.recreate(job, dry_run=True)
        assert r.get("status") in ("estimated_only","dropped_to_holeai","human_handoff"); ok(f"dry-run {name} -> {r.get('status')}/{r.get('lane')}")
    except Exception as e: bad(f"dry-run {name}", e)

# ---------- 5. stage 0 ----------
sec("5. stage 0")
try: ok(f"avatar pick: {Path(ST.pick_avatar('car')).name}")
except Exception as e: bad("avatar pick", e)
try:
    pl = ST.gpt_web_edit_plan([SRC],"x"); assert pl["method"]=="gpt_web_clipboard"; ok("gpt_web clipboard plan")
except Exception as e: bad("gpt_web plan", e)
try:
    p = PC.build_image_prompt("car","blonde bangs","white top"); assert "no AI smoothing" in p; ok("promptcraft realism prompt")
except Exception as e: bad("promptcraft", e)

# ---------- 6. qc / hooks / carousels / study / agent (offline) ----------
sec("6. brains (offline)")
try:
    assert qc.gate({"prompt_clarity":9,"match_to_reference":8,"realism_confidence":9})["action"]=="proceed"
    assert qc.gate({"prompt_clarity":4,"match_to_reference":8,"realism_confidence":9})["action"]=="escalate"; ok("qc gate")
except Exception as e: bad("qc gate", e)
try: assert len(hooks.RULES)>50; ok("hooks rules")
except Exception as e: bad("hooks", e)
try:
    cv = carousels.carousel_from_reel({"hook":"x","cta":"save"},5); assert cv[0]["role"]=="hook" and cv[-1]["role"]=="cta"; ok("carousel auto-variant")
except Exception as e: bad("carousel", e)
try:
    cl = study.cluster([{"format_guess":"talking_head","hook_type":"text_bait","beat_count":1,"camera":"static","has_text_overlay":True,"loopable":False,"_url":"u"}])
    assert cl[0]["format_id"]; ok("study clustering (offline)")
except Exception as e: bad("study cluster", e)
try:
    pl = agent.plan([{"handle":"@x","format_id":"f","url":"u","multiplier":9,"video":SRC,"format_guess":"talking_head","beat_count":1}], budget=100)
    assert "jobs" in pl; ok("agent plan (offline)")
except Exception as e: bad("agent plan", e)
try:
    sc,base,sig = scrape.score_outliers([{"plays":v,"likes":v//10,"url":f"r{v}"} for v in [1000,1100,900,8000,1050]],14)
    assert sig=="plays" and sc[0]["url"]=="r8000"; ok("scrape outlier math (offline)")
except Exception as e: bad("scrape math", e)
try:
    old_state, old_ctrl = S.STATE, S._FMT_CTRL
    with tempfile.TemporaryDirectory() as td:
        S.STATE = Path(td)
        S._FMT_CTRL = S.STATE / "format_controls.json"
        reel = {"url": "https://www.instagram.com/demo/reel/ABC123/", "views": 9000,
                "likes": 900, "comments": 20, "multiplier": 8.0, "frame": "saved.jpg"}
        first = study.ingest_uncategorized("@demo", "2026-07-27T00:00:00", [reel])
        second = study.ingest_uncategorized("@demo", "2026-07-27T00:01:00", [reel])
        saved = S.get_formats()["formats"]
        assert len(first["added"]) == 1 and first["model_calls"] == 0
        assert len(second["added"]) == 0 and sum(len(f.get("outlier_examples", [])) for f in saved) == 1
        S.set_format_override(reel["url"], "Talking Head")
        assert study.NICHE.canonical_format(saved[0]["outlier_examples"][0]) == "Talking Head"
        ok("manual Uncategorized intake + override (zero model calls)")
except Exception as e:
    bad("manual Uncategorized intake", e)
finally:
    S.STATE, S._FMT_CTRL = old_state, old_ctrl

# ---------- 7. finish chain (real ffmpeg, local only) ----------
sec("7. finish chain (local ffmpeg, no API)")
try:
    ff = F.ffmpeg_bin()
    import subprocess
    # Always add a silent audio stream so the fixture is portable across source clips. The VPS's
    # first identity video is video-only, while this PC's source happens to include audio.
    subprocess.run([ff,"-y","-ss","0","-t","2","-i",SRC,
                    "-f","lavfi","-t","2","-i","anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-map","0:v:0","-map","1:a:0","-vf","scale=-2:480","-c:v","libx264",
                    "-crf","30","-c:a","aac","-shortest",CLIP],check=True,capture_output=True)
    subprocess.run([ff,"-y","-i",CLIP,"-vn","-c:a","aac",AUD],check=True,capture_output=True)
    ok(f"test clip made ({os.path.getsize(CLIP)//1024}KB)")
except Exception as e: bad("test clip", e); CLIP=None
if CLIP:
    for fn,call in [
      ("repurpose", lambda: F.repurpose(CLIP, str(ROOT/"outputs/_t_rp.mp4"))),
      ("post_fx",   lambda: F.post_fx(CLIP, str(ROOT/"outputs/_t_fx.mp4"))),
      ("jumpcut",   lambda: F.jumpcut(CLIP, str(ROOT/"outputs/_t_jc.mp4"))),
      ("captions",  lambda: F.burn_captions(CLIP, F.chunks_from_text("test hook here", 2.0), str(ROOT/"outputs/_t_cap.mp4"))),
      ("attach_audio", lambda: F.attach_audio(CLIP, AUD, str(ROOT/"outputs/_t_aud.mp4"))),
      ("extract_frames", lambda: F.extract_frames(CLIP, str(ROOT/"outputs/_t_frames"), 8)),
      ("split_video", lambda: F.split_video(CLIP, str(ROOT/"outputs/_t_seg"), 1.0)),
      ("export",    lambda: F.export(CLIP, "instagram", str(ROOT/"outputs/_t_exp.mp4"))),
    ]:
        try: call(); ok(f"finish.{fn}")
        except Exception as e: bad(f"finish.{fn}", e)

# ---------- 8. state / bridge / collect / clipboard ----------
sec("8. state / bridge / collect / clipboard (no submit)")
try:
    S.register_element("_test_av","el-test",when="t"); assert S.element_for("_test_av");
    d=S.get_elements(); d["avatars"].pop("_test_av",None); S._save(S.ELEMENTS,d); ok("state element register/read")
except Exception as e: bad("state element", e)
try:
    merged = SYNC._merge_account(
        {"niche": {"diagnosed_at": "2026-01-01", "persona": "remote-old",
                   "hero_frame": "competitors/x/frames/face.jpg", "hero_face_visible": True,
                   "hero_engine": "codex-cli", "hero_reviewed_at": "2026-07-27T07:00:00+00:00"}},
        {"niche": {"diagnosed_at": "2026-07-01", "persona": "local-new",
                   "hero_frame": "", "hero_face_visible": False}},
    )
    assert merged["niche"]["persona"] == "local-new"
    assert merged["niche"]["hero_face_visible"] is True
    assert merged["niche"]["hero_engine"] == "codex-cli"
    ok("sync preserves newer Codex hero independently")
except Exception as e: bad("sync hero merge", e)
try:
    legacy = {"handle": "@demo", "url": None, "when": "2026-07-01",
              "summary": "legacy reel without a permalink", "format_type": "talking_head"}
    store = {"version": 1, "formats": [
        {"id": "talking-head", "seen_on": ["@demo"], "outlier_examples": [legacy]}
    ]}
    once = SYNC._merge_formats(store, store)
    twice = SYNC._merge_formats(once, once)
    assert len(once["formats"][0]["outlier_examples"]) == 1
    assert len(twice["formats"][0]["outlier_examples"]) == 1
    ok("sync URL-less examples remain idempotent")
except Exception as e: bad("sync URL-less dedupe", e)
try:
    hits = B.sweep_holeai_review(); ok(f"bridge sweep review folder ({len(hits)} files)")
except Exception as e: bad("bridge sweep", e)
try:
    r = collect.collect(when_iso="t"); ok(f"collect (imported {len(r['imported'])} / scanned {r['scanned']})")
except Exception as e: bad("collect", e)
try:
    import clipboard_image; clipboard_image.set_clipboard_image(SRC.replace(".mp4",".mp4")) if False else None
    ok("clipboard_image importable (set skipped - no paste target)")
except Exception as e: bad("clipboard", e)

# ---------- summary ----------
print(f"\n{'='*50}\n  {len(PASS)} PASS   {len(FAIL)} FAIL\n{'='*50}")
if FAIL:
    print("FAILURES:")
    for n,e in FAIL: print(f"  - {n}: {e[:100]}")
# cleanup test artifacts
for p in ROOT.glob("outputs/_t_*"):
    try:
        import shutil
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    except Exception: pass
for p in [CLIP, AUD]:
    try: Path(p).unlink()
    except Exception: pass
sys.exit(1 if FAIL else 0)
