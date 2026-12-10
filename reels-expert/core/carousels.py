"""
Carousel feature: scrape a competitor carousel -> recreate each slide with our model's identity
(+ per-slide identity QC) -> assemble a post-ready set with caption.

Reuses: browser_bridge (scrape), stage0 (image edit lanes + identity QC), state (history).
Slide recreation = image edit that swaps identity onto the slide's composition. API lanes:
  gpt_image_edit / wan_image_edit_pro / nano_banana_pro_edit (choose by content).
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import stage0 as ST
import state as S

ROOT = Path(__file__).resolve().parent.parent
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def _ws():
    import gen_cli
    return gen_cli.wavespeed()   # WaveSpeed transport from config (MCP by default)


def recreate_slide(slide_url: str, identity_url: str, prompt: str, model_key: str = "gpt_image_edit") -> str:
    """Recreate one slide: place our model (identity_url) into the slide's composition."""
    model = C.model(model_key)
    import gen_cli as G
    if model_key == "gpt_image_edit" or model == C.model("gpt_image_edit"):
        return G.gpt_image_edit(prompt, [slide_url, identity_url], purpose="carousel")["outputs"][0]
    ws = _ws()
    payload = G.image_edit_payload(model, prompt, [slide_url, identity_url], purpose="carousel")
    res = ws.run(model, payload)
    return res["outputs"][0]


SLIDE_PROMPT = (
    "Recreate this reference image's composition, pose, framing, lighting and vibe, but replace "
    "the person with the woman from the identity reference. Preserve her exact facial identity, "
    "hair and body type. Do not blend faces; the subject must be the identity reference person. "
    # realism markers distilled from the UGC skill packs (see LESSONS.md)
    "Amateur casual smartphone snapshot, low contrast, raw look; "
    "visible skin texture, natural imperfections, no AI smoothing, authentic environment, real lighting."
)


def build_carousel(job: dict, guard=None) -> dict:
    """
    job: {"id","slides":[url,...], "identity_url": url, "caption": "...",
          "model_key":"gpt_image_edit"}
    Recreates each slide, runs identity QC (download+check), assembles into outputs/<id>/.
    Returns per-slide results + QC verdicts + assembled folder.
    """
    import cost as COST
    import finish as F
    guard = guard or COST.BudgetGuard()
    out_dir = ROOT / "outputs" / job["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i, slide in enumerate(job["slides"], 1):
        est = COST.estimate_model(C.model(job.get("model_key", "gpt_image_edit")), input_images=2)
        provider = "kie" if job.get("model_key", "gpt_image_edit") == "gpt_image_edit" else "wavespeed"
        guard.check(est, provider=provider)
        url = recreate_slide(slide, job["identity_url"], job.get("prompt", SLIDE_PROMPT), job.get("model_key", "gpt_image_edit"))
        guard.record(est)
        local = F.download(url, str(out_dir / f"slide_{i:02d}.png")) if not str(url).startswith("data:") else None
        qc = ST.qc_gate(local) if local else {"needs_vision": True, "reason": "no local file"}
        results.append({"slide": i, "url": url, "local": local, "qc": qc})
    manifest = {"id": job["id"], "caption": job.get("caption", ""), "slides": [r["local"] for r in results]}
    (out_dir / "carousel.json").write_text(__import__("json").dumps(manifest, indent=2), encoding="utf-8")
    S.append_history({"job_id": job["id"], "type": "carousel", "slides": len(results), "cost": guard.spent})
    return {"job": job["id"], "out_dir": str(out_dir), "slides": results, "cost": guard.spent,
            "needs_vision_qc": [r["slide"] for r in results if r["qc"].get("needs_vision")]}


def carousel_from_reel(gemini_analysis: dict, n_slides: int = 6) -> list[dict]:
    """
    Q5 one-reel -> carousel auto-variant. Turn a reel's analysis into a slide plan:
    slide 1 = hook frame, last = CTA, each slide one idea. Returns [{n, role, prompt}].
    Slides then go through build_carousel() with the model identity.
    """
    hook = gemini_analysis.get("hook") or gemini_analysis.get("scroll_stop_reason") or "scroll-stopping opener"
    beats = gemini_analysis.get("beatTimeline") or gemini_analysis.get("storyboardGuidance") or []
    cta = gemini_analysis.get("cta") or "follow for more"
    slides = []
    slides.append({"n": 1, "role": "hook", "prompt": f"HOOK slide (stop the scroll): {hook}. {SLIDE_PROMPT}"})
    body_n = max(1, n_slides - 2)
    for i in range(body_n):
        beat = beats[i].get("visual") if i < len(beats) and isinstance(beats[i], dict) else f"key point {i+1}"
        slides.append({"n": i + 2, "role": "body", "prompt": f"Slide (one idea): {beat}. {SLIDE_PROMPT}"})
    slides.append({"n": n_slides, "role": "cta", "prompt": f"CTA slide: {cta}, subject prominent. {SLIDE_PROMPT}"})
    return slides


FULL_REF_PROMPT = (
    "Keep source 2's exact body pose, head angle, hand placement, framing, crop and camera height and distance. "
    "The woman is the person from source 1: same face, hair, skin tone and body proportions. "
    "She wears {look}. The setting is {world}, with its own light. Do not copy source 2's person, clothes or room. "
    "Copy the facial expression of the person in source 2. She is the only person. "   # [Coder 2026-11-05] Elle: Stories/carousels copy the source expression
    "No text, captions, logos or watermarks. Amateur casual smartphone snapshot, visible skin texture, real lighting."
)
CAROUSEL_MODES = ("direct", "full_ref")


def _per_slide(value, n):
    if isinstance(value, (list, tuple)):
        if len(value) != n:
            raise ValueError("give one look / world per slide, or one for the whole set")
        return [str(v) for v in value]
    return [str(value)] * n


def recreate_carousel(slides, identity_pic: str, out_id: str, lane: str = "faceswap_api",
                      prompt: str | None = None, caption: str = "", dry_run: bool = False, log=print,
                      mode: str = "direct", look=None, world=None) -> dict:
    """CONCURRENT carousel recreation — faceswap the model's identity onto each source slide, running UP TO 3
    slides AT THE SAME TIME, using the SAME crown-jewel faceswap prompt as the ref-pic factory.

    slides        : list of source slide image paths/URLs (competitor carousel). Capped at 3 per batch.
    identity_pic  : the model's identity/face image (path or URL) to swap in.
    lane          : 'faceswap_api' (default parallel image API) or explicit 'gpt_web' fallback.
    prompt        : override the faceswap prompt (default = refpic.faceswap_prompt(), the same one we always use).

    Fans the slides across core/genpool (lane-capped at 3), so all 3 recreate concurrently. Returns per-slide
    results + an assembled outputs/<out_id>/ folder with carousel.json.
    """
    import gen, refpic, json
    slides = list(slides)                          # ALL slides (IG allows up to 10) — genpool runs them in
                                                   # waves of 3 (lane cap), so we never lose slides 4+.
    if lane not in ("gpt_web", "faceswap_api"):
        raise ValueError("lane must be 'gpt_web' or 'faceswap_api'")
    # owner 2026-10-25 (skill carousel-factory): direct = faceswap onto each source slide; full_ref = keep the pose,
    # wear the declared look in the declared world (Dot picks both from the look / world lock).
    if mode not in CAROUSEL_MODES:
        raise ValueError("mode must be 'direct' or 'full_ref'")
    if mode == "full_ref":
        if not look or not world:
            raise ValueError("full_ref needs look (outfit) and world (setting); they are never invented")
        prompts = [prompt or FULL_REF_PROMPT.format(look=lk, world=wd)
                   for lk, wd in zip(_per_slide(look, len(slides)), _per_slide(world, len(slides)))]
    else:
        prompts = [prompt or refpic.faceswap_prompt()] * len(slides)    # same faceswap prompt as before
    out_dir = ROOT / "outputs" / out_id
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [{"id": f"{out_id}-s{i}", "lane": lane, "slide": i, "model_pic": identity_pic,
             "image_purpose": "carousel",
             "source_frame": slide, "prompt": prompts[i - 1], "out_path": str(out_dir / f"slide_{i:02d}.png")}
            for i, slide in enumerate(slides, 1)]
    log(f"carousel {out_id}: {len(jobs)} slides concurrently via {lane} (up to 3 at once)")
    results = gen.make_reels(jobs, dry_run=dry_run, log=log)     # genpool.run_batch — concurrent + capped
    slides_out = []
    for r in sorted(results, key=lambda x: x["job"].get("slide", 0)):
        j, res = r["job"], (r.get("result") or {})
        local = res.get("ref_image")
        qc = ST.qc_gate(local) if (local and Path(str(local)).exists()) else {"needs_vision": True}
        qc_ok = qc.get("passed") is not False           # identity-QC verdict (None/absent = not judged, allow)
        good = bool(r["ok"] and local and Path(str(local)).exists() and qc_ok)
        slides_out.append({"slide": j.get("slide"), "ok": bool(r["ok"]), "qc_ok": qc_ok, "delivered": good,
                           "local": local if good else None, "url": res.get("url"),
                           "error": r.get("error"), "qc": qc, "secs": r.get("secs")})
    delivered = [s for s in slides_out if s["delivered"]]
    # IMAGE Post FX (Hole AI ISO renoise): every delivered slide gets grain + hash-bust before staging —
    # kills the too-clean AI look and gives each posted copy a unique image hash. finish.image_post_fx;
    # config finish_chain.image_post_fx_iso ("" disables).
    iso = C.get("finish_chain.image_post_fx_iso", "ISO 400 (Fine)")
    if iso:
        import finish as F2
        for s in delivered:
            try:
                fx = F2.image_post_fx(s["local"], str(out_dir / f"slide_{s['slide']:02d}_post.jpg"), iso=iso)
                s["raw"] = s["local"]; s["local"] = fx
            except Exception as e:
                log(f"  (slide {s['slide']} post-fx skipped: {str(e)[:60]})")
    complete = len(delivered) == len(slides_out) and len(slides_out) > 0
    # manifest carries a real completeness signal — a reader can tell if a slide is missing/off-model.
    manifest = {"id": out_id, "caption": caption, "lane": lane, "carousel_mode": mode,
                "look": look if mode == "full_ref" else None, "world": world if mode == "full_ref" else None,
                "requested": len(slides_out), "delivered": len(delivered), "complete": complete,
                "slides": [s["local"] for s in delivered],
                "per_slide": [{"slide": s["slide"], "ok": s["ok"], "qc_ok": s["qc_ok"],
                               "delivered": s["delivered"], "error": s["error"]} for s in slides_out]}
    (out_dir / "carousel.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    S.append_history({"job_id": out_id, "type": "carousel", "slides": len(slides_out),
                      "delivered": len(delivered), "complete": complete, "lane": lane})
    log(f"carousel {out_id}: {len(delivered)}/{len(slides_out)} slides delivered"
        + ("" if complete else " (INCOMPLETE — some slides failed or missed identity QC)") + f" -> {out_dir}")
    return {"id": out_id, "out_dir": str(out_dir), "lane": lane, "slides": slides_out,
            "delivered": len(delivered), "complete": complete,
            "manifest": str(out_dir / "carousel.json")}


def _cli(argv):
    import argparse, json, time
    ap = argparse.ArgumentParser(prog="carousels", description="Concurrent carousel recreation (up to 3 slides at once).")
    sub = ap.add_subparsers(dest="cmd")
    rc = sub.add_parser("recreate", help="faceswap the model onto competitor carousel slides, 3 at a time")
    rc.add_argument("--slides", nargs="+", required=True, help="source slide images/URLs (up to 3)")
    rc.add_argument("--identity", required=True, help="model identity/face image")
    rc.add_argument("--lane", default="faceswap_api", choices=["gpt_web", "faceswap_api"])
    rc.add_argument("--id", default=None, help="output id (default: carousel-<ts>)")
    rc.add_argument("--caption", default="")
    rc.add_argument("--mode", default="direct", choices=list(CAROUSEL_MODES))
    rc.add_argument("--look", default=None, help="full_ref: the declared outfit")
    rc.add_argument("--world", default=None, help="full_ref: the declared setting")
    rc.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "recreate":
        oid = a.id or f"carousel-{int(time.time())}"
        r = recreate_carousel(a.slides, a.identity, oid, lane=a.lane, caption=a.caption, dry_run=a.dry_run,
                              mode=a.mode, look=a.look, world=a.world)
        print(json.dumps({"id": r["id"], "out_dir": r["out_dir"], "lane": r["lane"],
                          "slides": [(s["slide"], s["ok"], s["local"]) for s in r["slides"]]}, indent=2, default=str))
    else:
        ap.print_help()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        _cli(sys.argv[1:])
    else:
        print("carousel module OK. concurrent recreate: python core/carousels.py recreate --slides s1 s2 s3 --identity id.jpg --lane faceswap_api")
        r = recreate_carousel(["a.jpg", "b.jpg", "c.jpg"], "identity.jpg", "demo_carousel", lane="faceswap_api", dry_run=True)
        print("concurrent dry-run:", [(s["slide"], s["ok"]) for s in r["slides"]])
