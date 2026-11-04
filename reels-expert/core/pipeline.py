"""
The recreate executor (Roadmap H1). Ties everything together:
  route -> Stage 0 ref pic (+ identity QC) -> generate (lane) -> finish (upscale/stitch/repurpose)
  -> save + history, under a budget guard.

2026-07-10 — generation runs through the CLIs (core/gen_cli.py): WaveSpeed (Seedance keep/replace/
storyboard + upscale) via the configured WaveSpeed transport (gen_cli.wavespeed()), and
Kling creative video-gen via the `kling` CLI (image_to_video). Kling Motion Control stays on the
Hole-AI relay and GPT-web storyboard stays a web/human step — both return a HANDOFF spec if unavailable
so nothing crashes. Toggle WaveSpeed back to raw HTTP with config wavespeed.transport='http'.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import cost as COST
import router as R
import stage0 as ST
import finish as F
import state as S
import browser_bridge as B
import gen_cli as GC

ROOT = Path(__file__).resolve().parent.parent

# ONE Generate-click at a time per process on the shared Kling profile (audit: unserialized clicks from the
# dashboard's worker threads / /batch could cross-grab work-ids — the exact bug kling_mc's docstring warns
# about). fast_batch has its own lock; this covers the pipeline/genqueue/dashboard callers.
import threading as _threading
_KMC_GEN_LOCK = _threading.Lock()


def _pw_profile_ready() -> bool:
    """True if the Playwright persistent profile exists with a logged-in session."""
    prof = ROOT / ".browser-profile"
    return prof.exists() and any(prof.iterdir())


def _ensure_ref_video(job: dict, dry_run: bool = False) -> None:
    """A reel travels between machines as its URL + frames — never as the mp4 (sync excludes */videos).
    So fetch the driving video ONLY here, at the moment we actually recreate it; a dry run just needs to
    know one is obtainable. Leaves the job untouched if there's nothing to fetch (the router then sees no
    ref_video, exactly as before)."""
    import re
    ref = str(job.get("ref_video") or "")
    if ref and Path(ref).exists():
        return
    url = ref if ref.startswith(("http", "/")) else str(job.get("ref_id") or "")
    if not re.search(r"/(reel|p|tv)/[A-Za-z0-9_-]+", url):
        return
    if dry_run:                                  # no network on an estimate — a URL is proof enough
        job["ref_video"] = url if url.startswith("http") else "https://www.instagram.com" + url
        return
    import browser_scan as BS
    got = BS.ensure_video(url)
    if got:
        job["ref_video"] = got


def load_prompt(prompt_file: str) -> str:
    """Load a verbatim prompt body (from '@image1' onward for the seedance prompts)."""
    if not prompt_file:
        raise ValueError("load_prompt: no prompt file for this lane (a non-Seedance lane leaked into the "
                         "Seedance path — check routing)")
    txt = (ROOT / prompt_file).read_text(encoding="utf-8")
    if "@image1" in txt:
        return "@image1" + txt.split("@image1", 1)[1].strip()
    return txt


def recreate(job: dict, guard: COST.BudgetGuard | None = None, dry_run: bool = False) -> dict:
    """
    job:
      {
        "id": "job_001",
        "ref_video": "C:/.../ref.mp4",   # local path or url
        "ref_id": "competitor_reel_123",
        "spec": {...},                    # Gemini/format analysis for routing
        "tweak": "make it beach",         # optional
        "stage0": {"method":"avatar","hint":"car"},
        "identity_img": "C:/.../CAR.png", # if already have the ref pic (skip Stage 0)
        "scene_img": "C:/.../scene.png",  # for replace-scene
        "duration_s": 5
      }
    """
    guard = guard or COST.BudgetGuard()
    out_dir = ROOT / "outputs" / job["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    spec_for_route = {
        **(job.get("spec", {}) or {}),
        "source_video": job.get("ref_video") or job.get("ref_url"),
        "has_driving_video": bool(job.get("ref_video") or job.get("ref_url")),
    }
    route = R.route(spec_for_route, job.get("tweak", ""))
    # ---- force_lane: operator picked a specific generation method in the Create queue (overrides router) ----
    _FL = {"kling_mc": "motion_control", "motion_control": "motion_control",
           # operator picking "Seedance" in the Create queue means: recreate THIS reel with our girl ->
           # Direct-Copy (split -> faceswap -> stitch). The storyboard lane stays an explicit opt-in.
           "seedance": "seedance_keep", "seedance_storyboard": "seedance_storyboard",
           "seedance_keep": "seedance_keep", "seedance_replace": "seedance_replace",
           "kling_web": "kling_web", "carousel": "carousel", "kling3": "kling3"}
    fl = _FL.get((job.get("force_lane") or "").lower())
    if fl:
        route = {**R.LANES[fl], "lane": fl, "reason": f"operator-forced lane -> {fl}"}
    # ---- mode override: direct_copy (video faceswap) vs creative (storyboard) ----
    # mode override is EXPLICIT-ONLY. With no mode, honor the router's lane (talking-head/dance ->
    # motion_control/Kling; only seedance formats -> Seedance). direct_copy/creative are Seedance opt-ins.
    mode = None if fl else job.get("mode")
    if mode == "direct_copy":
        lane = "seedance_replace" if (job.get("scene_img") or job.get("tweak")) else "seedance_keep"
        route = {**R.LANES[lane], "lane": lane, "reason": f"direct_copy mode -> {lane}"}
    elif mode == "creative":
        route = {**R.LANES["seedance_storyboard"], "lane": "seedance_storyboard", "reason": "creative mode -> storyboard"}
    # Preserve any future unresolved route audit before media work. Current
    # overlap choices are resolved per Reel through immutable-plan approval.
    if route.get("route_audit") and not fl and not mode:
        return {
            "job": job["id"], "lane": route["lane"], "mode": route["lane"],
            "reason": route["reason"], "steps": [], "cost": 0.0,
            "status": "needs_route_audit", "route_audit": route["route_audit"],
        }
    # WAN and SCAIL are represented in the current plan, but this legacy
    # pipeline has no compatible executor for them.  Never substitute Kling or
    # Seedance merely because those handlers happen to exist here.
    if route["lane"] in {"wan3", "scail2"}:
        return {
            "job": job["id"], "lane": route["lane"], "mode": route["lane"],
            "reason": route["reason"], "steps": [], "cost": 0.0,
            "status": "needs_executor",
            "error": f"{route['lane']} executor is not installed in the legacy pipeline",
        }
    _ensure_ref_video(job, dry_run)              # the other machine's scan left us the url, not the mp4
    # storyboard lane with NO prepared storyboard: if we hold the driving video, degrade to Direct-Copy
    # Seedance (split -> faceswap -> stitch) instead of dead-ending at a human handoff — the Create
    # queue and autopilot never hand-build storyboards. Explicit storyboard callers are unaffected.
    if (route["lane"] == "seedance_storyboard" and not job.get("storyboard_img")
            and job.get("ref_video") and mode != "creative"):   # explicit creative KEEPS the storyboard lane
        route = {**R.LANES["seedance_keep"], "lane": "seedance_keep",
                 "reason": route["reason"] + " -> no storyboard prepared; direct-copying the ref video"}
    plan = {"job": job["id"], "lane": route["lane"], "mode": mode or route["lane"], "reason": route["reason"], "steps": [], "cost": 0.0}

    # ---- storyboard lane: images only (storyboard + identity), NO video ----
    if route["lane"] == "seedance_storyboard" and job.get("storyboard_img") and job.get("identity_img"):
        ws = GC.wavespeed()
        seed_model = C.model("seedance_t2v_refs")
        est = COST.estimate_model(seed_model, job.get("duration_s", 5)) + COST.estimate_model("bytedance/video-upscaler")
        plan["estimate"] = round(est, 3)
        if dry_run:
            plan["status"] = "estimated_only"; return plan
        guard.check(est)
        sb_url = job["storyboard_img"] if str(job["storyboard_img"]).startswith("http") else ws.upload_file(job["storyboard_img"])
        id_url = job["identity_img"] if str(job["identity_img"]).startswith("http") else ws.upload_file(job["identity_img"])
        res = ws.seedance_storyboard(sb_url, id_url, job.get("gemini_json", ""),
                                     duration=job.get("duration_s", 5), resolution="720p")
        guard.record(COST.estimate_model(seed_model, job.get("duration_s", 5)))
        raw_url = res["outputs"][0]
        raw_path = F.download(raw_url, str(out_dir / "v1_raw_720p.mp4"))
        final, steps = _finish_chain(ws, raw_path, out_dir, guard, job)
        plan.update({"status": "done", "cost": guard.spent, "outputs": {"final": final}, "steps": plan.get("steps", []) + [{"finish": steps}]})
        S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "seedance_storyboard",
                          "model": seed_model, "cost": guard.spent, "final": final})
        return plan

    # ---- Kling creative video-gen -> `kling` CLI (image_to_video, membership credits, NO browser) ----
    if route["engine"] == "kling_web":
        start = job.get("identity_img") or job.get("start_frame") or job.get("scene_img")
        vprompt = job.get("prompt") or job.get("caption") or "natural motion, subtle expression, cinematic vertical"
        plan["estimate"] = 0.0   # Kling = flat membership credits, no per-gen $ (see cost.py)
        if dry_run:
            plan["status"] = "estimated_only"; plan["note"] = "kling_web via kling CLI image_to_video"; return plan
        if not start:
            plan["status"] = "human_handoff"
            plan["handoff"] = {"lane": "kling_web", "reason": "needs a start frame (identity_img / stage0 ref)"}
            return plan
        r = GC.kling_run("image_to_video", vprompt, image=start, poll=C.get("kling.poll_seconds", 300))
        outs = r.get("outputs", [])
        if not outs:
            plan.update({"status": "pending_kling", "generation_id": r.get("generation_id"),
                         "note": "submitted to Kling; poll query_tasks for the result URL"})
            return plan
        raw_path = F.download(outs[0], str(out_dir / "v1_kling_raw.mp4"))
        final, steps = _finish_chain(GC.wavespeed(), raw_path, out_dir, guard, job, upscale=False)  # Kling = already 1080p
        plan.update({"status": "done", "lane": "kling_web", "outputs": {"final": final}, "steps": [{"finish": steps}]})
        S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "kling_web", "final": final})
        return plan

    # ---- browser lanes -> native Kling MC / Hole AI / Playwright -> handoff ----
    # ---- Kling 3.0 plain generation (element + prompt + optional Multi-Shot; NO driving video) ----
    if route["engine"] == "kling3":
        if dry_run:
            plan["status"] = "estimated_only"; plan["note"] = "kling3 (element + prompt + multishot, no MC)"
            return plan
        try:
            import kling3 as K3
            avatar = job.get("avatar_id") or job.get("avatar", "")
            res = K3.run_kling3(job.get("prompt") or job.get("caption") or "natural motion, cinematic vertical",
                                avatar=(avatar or None), element=job.get("element"),
                                image=job.get("identity_img") or job.get("start_frame"),
                                multishot=bool(job.get("multishot")), submit=not job.get("prepare_only", False),
                                concurrent=True, gen_lock=_KMC_GEN_LOCK, log=lambda m: None)
            wid = res.get("work_id")
            if res.get("flagged"):
                plan.update({"status": "flagged", "lane": "kling3", "error": f"flagged: {res['flagged']}"})
                return plan
            if res.get("prepared"):
                plan.update({"status": "prepared", "lane": "kling3", "element": res.get("element")})
                return plan
            import kling_mc as KMC
            raw = KMC.download_result(wid, str(out_dir / "v1_kling3.mp4"), concurrent=True) if wid else None
            if raw:
                final, steps = _finish_chain(GC.wavespeed(), raw, out_dir, guard, job, upscale=False)
                plan.update({"status": "done", "lane": "kling3", "element": res.get("element"),
                             "outputs": {"final": final}, "steps": [{"finish": steps}]})
                S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "kling3", "final": final})
                return plan
            plan.update({"status": "submitted", "lane": "kling3", "work_id": wid, "element": res.get("element"),
                         "note": "kling3 reel submitted; collect pass downloads it"})
            return plan   # run_kling3 already appended the kling_mc_submitted record
        except Exception as e:
            import kling_mc as KMC
            if isinstance(e, KMC.KlingPostSpendError):
                plan.update({"status": "submitted", "lane": "kling3", "work_id": e.work_id, "element": e.element,
                             "note": f"post-spend failure ({str(e)[:80]}); collect pass resolves"})
                return plan
            plan.update({"status": "error", "lane": "kling3", "error": str(e)[:160]})
            return plan   # NO fallback lane for kling3 — nothing else can make this reel

    if route["engine"] in ("kling_mc", "kling_web") or route["lane"] == "seedance_storyboard":
        # 0. Kling MC via the NATIVE Playwright port (PRIMARY, validated 2026-07-11): GPT-faceswap the driving
        #    video's FIRST FRAME -> element (AI Multi-Shot + identity-QC best row + delete back-facing + teeth
        #    + AUTO) -> generate 1080p -> download no-watermark -> finish. Falls through on error.
        if route["engine"] == "kling_mc":
            if dry_run:
                plan["status"] = "estimated_only"
                plan["note"] = "kling_mc native (first-frame faceswap -> element -> generate -> no-wm download)"
                return plan
            try:
                import kling_mc as KMC
                def _abs(p):
                    p = str(p)
                    return p if p.startswith("http") or Path(p).is_absolute() else str(ROOT / p)
                ident = _abs(job.get("identity_img") or job.get("model_pic")
                             or C.get("kling.motion_control.character_reference", "assets/refs/scarlett_ref.jpg"))
                teeth = _abs(C.get("kling.motion_control.teeth_reference", "assets/refs/scarlett_teeth.jpg"))
                avatar = job.get("avatar_id") or job.get("avatar", "")  # factory passes 'avatar'; keep both
                saved = S.element_for(avatar) if avatar else None       # reuse a saved element if we have one
                reuse = (saved or {}).get("element_name") or None
                # DEFAULT: the ref image (our avatar) IS the element — create it directly, no faceswap.
                # FACESWAP MODE (opt-in via job['faceswap']): GPT-faceswap the ref onto the reel's first
                # frame and use THAT as the element ref. Only when the operator explicitly asks for it.
                _kw = dict(element_name=(avatar or None), reuse_element=reuse, log=lambda m: None,
                           concurrent=True, gen_lock=_KMC_GEN_LOCK)   # audit: shared-profile siblings need the lock
                if job.get("faceswap"):
                    res = KMC.recreate_reel(str(job["ref_video"]), ident, teeth, **_kw)
                else:
                    res = KMC.run_motion_control(str(job["ref_video"]), ident, teeth, **_kw)
                wid = res.get("work_id")
                if avatar and not reuse and res.get("element"):        # create-once: remember the new element
                    try:
                        from datetime import datetime, timezone
                        S.register_element(avatar, res["element"], datetime.now(timezone.utc).isoformat(),
                                           identity_img=ident, teeth_ref=teeth)
                    except Exception:
                        pass
                if res.get("flagged"):
                    # content-flagged BEFORE any render: terminal, never falls to a fallback lane (the same
                    # flagged video would just spend again). Operator picks a different driving reel.
                    plan.update({"status": "flagged", "lane": "kling_mc", "element": res.get("element"),
                                 "error": f"driving video flagged by Kling: {res['flagged']}"})
                    return plan
                raw = KMC.download_result(wid, str(out_dir / "v1_kling_mc.mp4"), concurrent=True) if wid else None
                if raw:
                    final, steps = _finish_chain(GC.wavespeed(), raw, out_dir, guard, job, upscale=False)  # Kling MC = already 1080p
                    plan.update({"status": "done", "lane": "kling_mc", "element": res.get("element"),
                                 "outputs": {"final": final}, "steps": [{"finish": steps}]})
                    S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "kling_mc", "final": final})
                    return plan
                # SUBMITTED (rendered later): PERSIST the work_id (audit: it was dropped here — the paid reel
                # was stranded with no collector able to find it). collect.collect_kling_mc() downloads these.
                plan.update({"status": "submitted", "lane": "kling_mc", "work_id": wid,
                             "element": res.get("element"), "note": "MC reel submitted; collect pass downloads it"})
                S.append_history({"type": "kling_mc_submitted", "job_id": job["id"], "ref": job.get("ref_id"),
                                  "work_id": wid, "element": res.get("element"),
                                  "when": __import__("time").strftime("%Y-%m-%dT%H:%M:%S")})
                return plan
            except KMC.KlingPostSpendError as e:
                # POST-SPEND: the paid Generate ALREADY fired — record submitted + persist what we know and
                # STOP. Never fall through to Hole AI / legacy (that re-submits the same reel = double spend).
                plan.update({"status": "submitted", "lane": "kling_mc", "work_id": e.work_id,
                             "element": e.element, "note": f"post-spend failure ({str(e)[:80]}); collect pass resolves"})
                S.append_history({"type": "kling_mc_submitted", "job_id": job["id"], "ref": job.get("ref_id"),
                                  "work_id": e.work_id, "element": e.element, "post_spend_error": str(e)[:120],
                                  "when": __import__("time").strftime("%Y-%m-%dT%H:%M:%S")})
                return plan
            except Exception as e:
                plan["kling_mc_native_error"] = str(e)[:160]           # PRE-spend only: safe to fall through
        # 1. Kling MC via HOLE AI automation (legacy fallback): its supervisor does the local
        #    upload + element create/select + Kling MC + finish. The extension can't upload; Hole AI can.
        if route["engine"] == "kling_mc" and C.get("browser_lanes.holeai_inbox_folder"):
            if dry_run:
                plan["status"] = "estimated_only"
                plan["note"] = "kling_mc via Hole AI (element creation + upload happen inside Hole AI)"
                return plan
            try:
                avatar = job.get("avatar_id") or job.get("avatar", "")  # factory passes 'avatar'; keep both
                el = S.element_for(avatar) if avatar else None
                drop = B.drop_to_holeai_inbox(str(job["ref_video"]), meta={
                    "job": job["id"], "avatar_id": avatar, "element": el,
                    "identity_img": job.get("identity_img"), "mode": "motion_control"})
                plan.update({"status": "dropped_to_holeai", "element_reused": bool(el),
                             "note": "Hole AI supervisor: face-swap -> element create/select -> Kling MC -> finish; poll review folder",
                             **drop})
                return plan
            except Exception as e:
                plan["holeai_error"] = str(e)[:160]  # fall through
        # 2. Playwright fallback (raw MC generate only; no element creation)
        if route["engine"] == "kling_mc" and C.get("browser_lanes.playwright_enabled", False) and _pw_profile_ready():
            if dry_run:
                plan["status"] = "estimated_only"; plan["note"] = "kling_mc via playwright fallback"; return plan
            try:
                from playwright_driver import PWDriver
                raw = str(out_dir / "v1_kling_mc.mp4")
                with PWDriver() as d:
                    d.kling_motion_control(str(job["ref_video"]), str(job.get("identity_img") or ""), raw)
                final, steps = _finish_chain(GC.wavespeed(), raw, out_dir, guard, job, upscale=False)  # Kling MC = already 1080p
                plan.update({"status": "done", "lane": "kling_mc", "outputs": {"final": final}, "steps": [{"finish": steps}]})
                S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "kling_mc", "final": final})
                return plan
            except Exception as e:
                plan["playwright_error"] = str(e)[:160]
        # 3. human handoff
        plan["status"] = "human_handoff"
        plan["handoff"] = {"lane": route["lane"], "instructions": _handoff_instructions(route, job),
                           "drop_output_to": str(out_dir)}
        return plan

    # ---- carousel lane: static image + captions -> concurrent per-slide faceswap (no video) ----
    if route["engine"] == "carousel":
        if dry_run:
            plan["status"] = "estimated_only"; plan["note"] = "carousel (per-slide faceswap, no video)"
            return plan
        slides = job.get("slides") or ([job["scene_img"]] if job.get("scene_img") else [])
        if not slides:
            plan["status"] = "human_handoff"
            plan["handoff"] = {"lane": "carousel", "instructions": "Provide the carousel's source slide images "
                               "in job['slides'] (list of image paths/URLs).", "drop_output_to": str(out_dir)}
            return plan
        try:
            import carousels
            identity = job.get("identity_img") or C.get("kling.motion_control.character_reference")
            r = carousels.recreate_carousel(slides, identity, job["id"], caption=job.get("caption", ""),
                                            lane=job.get("carousel_lane", "faceswap_api"), log=lambda m: None,
                                            mode=job.get("carousel_mode") or "direct", look=job.get("look"),
                                            world=job.get("world"))
            plan.update({"status": "done" if r.get("complete") else "partial", "lane": "carousel",
                         "outputs": {"carousel": r.get("manifest"), "slides": r.get("delivered")},
                         "note": f"{r.get('delivered')}/{len(slides)} slides delivered"})
            S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": "carousel",
                              "final": r.get("manifest")})
        except Exception as e:
            plan["status"] = "error"; plan["error"] = str(e)[:160]
        return plan

    # ---- API lane: Seedance keep / replace (Direct Copy) ----
    import math
    ws = GC.wavespeed()

    def as_url(p):
        return p if str(p).startswith("http") else ws.upload_file(p)

    # 1. probe duration -> segment count (NO uploads/gen yet, so dry-run stays cheap)
    local_ref = job["ref_video"] if Path(str(job["ref_video"])).exists() else None
    max_clip = C.get("modes.direct_copy.max_clip_seconds", 15)
    dur = F.video_duration(local_ref) if local_ref else float(job.get("duration_s", 5))
    n_seg = max(1, math.ceil(dur / max_clip))

    seed_model = C.model("seedance_t2v_refs")
    if C.get("orchestration.draft_mode"):
        seed_model = C.get("wavespeed.models.seedance_i2v_fast", seed_model)
    per_seg = COST.estimate_model(seed_model, int(min(max_clip, dur / n_seg)))
    est = per_seg * n_seg + COST.estimate_model("bytedance/video-upscaler")
    plan.update({"segments": n_seg, "duration_s": round(dur, 1), "estimate": round(est, 3)})
    if dry_run:
        plan["status"] = "estimated_only"
        return plan
    guard.check(est)

    # 2. identity picture (Stage 0 may cost money -> only past the gate)
    identity_img = job.get("identity_img")
    if not identity_img:
        st = ST.build_reference(job.get("stage0", {"method": "avatar"}))
        plan["steps"].append({"stage0": st["steps"], "qc": st.get("qc")})
        identity_img = st["ref"]
    img_url = as_url(identity_img)
    scene_url = as_url(job["scene_img"]) if (route["lane"] == "seedance_replace" and job.get("scene_img")) else None
    if local_ref is None:
        local_ref = F.download(as_url(job["ref_video"]), str(out_dir / "_ref.mp4"))
        dur = F.video_duration(local_ref)

    # 3. split, faceswap each segment against its slice, then stitch
    segments = F.split_video(local_ref, str(out_dir / "segments"), max_clip) if n_seg > 1 else [local_ref]
    # Jobs may provide a concise, reel-specific prompt; otherwise use the canonical lane template.
    # This keeps the long library prompt available while preventing unrelated template sections from
    # being pasted into a single-shot motion-control request.
    prompt = load_prompt(job.get("prompt_file") or route["prompt"])
    seg_outputs = []
    seg_dur = int(max(1, round(dur / len(segments))))
    for i, seg in enumerate(segments, 1):
        seg_url = as_url(seg)
        r = ws.seedance_faceswap(seg_url, img_url, prompt, scene_img_url=scene_url,
                                 aspect_ratio="9:16", duration=min(int(max_clip), seg_dur),
                                 resolution="720p")
        guard.record(per_seg)
        seg_out = F.download(r["outputs"][0], str(out_dir / f"seg_out_{i:02d}.mp4"))
        # WaveSpeed can return a successful prediction while silently using its default 16:9/5s
        # settings. Validate before paying for upscale/post-FX or reporting a completed reel.
        contract = F.validate_seedance_output(seg_out, expected_duration=seg_dur, aspect_ratio="9:16")
        seg_outputs.append(seg_out)
        plan["steps"].append({"segment": i, "of": len(segments), "contract": contract})

    raw_path = str(out_dir / "v1_raw_720p.mp4")
    if len(seg_outputs) == 1:
        Path(seg_outputs[0]).replace(raw_path)
    else:
        F.stitch(seg_outputs, raw_path)
        plan["steps"].append({"stitched": len(seg_outputs)})

    # 5. finish chain: upscale -> post_fx -> captions(if provided) -> repurpose -> export
    ig, steps = _finish_chain(ws, raw_path, out_dir, guard, job)
    plan["steps"].append({"finish": steps, "final": ig})
    plan["cost"] = guard.spent
    plan["status"] = "done"
    plan["outputs"] = {"raw": raw_path, "final": ig}

    # 6. history
    S.append_history({"job_id": job["id"], "ref": job.get("ref_id"), "lane": route["lane"],
                      "model": seed_model, "cost": guard.spent, "final": ig,
                      "format_id": job.get("spec", {}).get("format")})
    return plan


def _finish_chain(ws, raw_path: str, out_dir, guard, job: dict, upscale: bool = True):
    """Shared finisher: upscale -> post_fx -> captions(if job['caption']) -> repurpose -> export.
    `upscale` is a Seedance-only step (it renders sub-1080p then WaveSpeed-upscales). Kling MC already
    outputs 1080p, so its caller passes upscale=False — no point paying WaveSpeed to re-upscale 1080p."""
    fc = C.get("finish_chain", {})
    steps, cur = [], raw_path
    if upscale and fc.get("upscale", {}).get("enabled", True):
        up_in = ws.upload_file(cur)
        up_url = F.upscale(up_in, target_resolution=fc["upscale"].get("target_resolution", "1080p"))
        guard.record(COST.estimate_model("bytedance/video-upscaler"))
        cur = F.download(up_url, str(out_dir / "v2_upscaled.mp4")); steps.append("upscale")
    pfx = fc.get("post_fx", {})
    if pfx.get("enabled", True):
        cur = F.post_fx(cur, str(out_dir / "v3_postfx.mp4"), grade=pfx.get("grade", True),
                        voice_change=pfx.get("voice_change", False), voice_id=pfx.get("voice_id", ""),
                        chromatic_shift=pfx.get("chromatic_shift", 0.25), motion_blur=pfx.get("motion_blur", 1),
                        iso=pfx.get("iso", 100), output_quality=pfx.get("output_quality", 100)); steps.append("post_fx")
    # CAPTIONS — OFF by default; a batch turns them on per-job via job["captions"]=True. When on: use the
    # provided caption text/chunks, else auto-transcribe the speech (config finish_chain.captions.auto).
    caps = fc.get("captions", {})
    if job.get("captions"):
        chunks = job.get("caption_chunks")
        if not chunks and job.get("caption"):
            chunks = F.chunks_from_text(job["caption"], F.video_duration(cur))
        if not chunks and caps.get("auto", False):
            chunks = F.auto_caption_chunks(cur, engine=caps.get("engine", "gemini"))
        if chunks:
            cur = F.burn_captions(cur, chunks, str(out_dir / "v4_captioned.mp4")); steps.append("captions")
    rp = fc.get("repurpose", {})
    if rp.get("enabled", True):
        cur = F.repurpose(cur, str(out_dir / "v5_repurposed.mp4"),
                          mirror=rp.get("mirror", False), strength=rp.get("strength", 0.35)); steps.append("repurpose")
    final = F.export(cur, "instagram", str(out_dir / "final_instagram.mp4")); steps.append("export")
    return final, steps


def _handoff_instructions(route: dict, job: dict) -> list[str]:
    if route["lane"] == "seedance_storyboard":
        return ["Gemini-analyze the ref (prompts/gemini-describe.md Variant B).",
                "GPT-web: build storyboard (prompts/gpt-storyboard.md, amateur-snapshot line).",
                "Seedance each panel; stitch; then re-run finish."]
    if route["engine"] == "kling_mc":
        avatar = job.get("avatar_id") or job.get("avatar", "")  # factory passes 'avatar'; keep both
        el = S.element_for(avatar) if avatar else None
        if el:
            elem_step = f"REUSE existing element '{el['element_name']}' for avatar '{avatar}' (do NOT recreate)."
        else:
            elem_step = (f"CREATE a new Kling element for avatar '{avatar or '?'}' (needs identity pic + a "
                         f"Teeth/Smile reference): multi-shot -> judge best -> name -> Create Facial Element -> "
                         f"bind, then state.register_element(...). See methods/01_motion_control/rubric.md.")
        return ["Open Kling MC via Hole AI automation (uploads local files; extension can't).",
                elem_step,
                f"Load driving video {Path(str(job.get('ref_video',''))).name} + identity, 1080p, generate, download."]
    return ["Open Kling web, write the caption/hook prompt, attach start frame, generate, download."]


if __name__ == "__main__":
    # dry-run routing + estimate, no spend
    demo = {"id": "demo", "ref_video": "x.mp4", "ref_id": "demo1",
            "spec": {"format": "talking_head"}, "identity_img": "y.png"}
    print(recreate(demo, dry_run=True))
