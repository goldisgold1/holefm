"""
Generation executor layer (core/gen.py) — the per-lane workers the concurrent pool (core/genpool.py)
drives. genpool schedules + caps; THIS decides how a lane actually runs a job.

Lanes:
  seedance_api : WaveSpeed Seedance via the `wavespeed` CLI (gen_cli.ws_run). i2v + ref-video faceswap. Parallel.
  faceswap_api : GPT Image 2.5 Sunburst through Kie. Default unattended image-prep lane. Parallel.
  gpt_web      : optional GPT-web fallback via AdsPower 'ChatGPT-gen' profile + Playwright.
  kling_web    : Kling video-gen via the `kling` CLI (gen_cli.kling_run, image_to_video, membership credits).
                 Replaces the old AdsPower 'Kling-gen' browser lane — no browser, auto-uploads local frames.
  kling_mc     : Kling Motion Control (kling_mc.py handoff — drive-with-video, not a CLI command).

`make_reels(jobs, dry_run)` = the one call: fan a batch of reel jobs across lanes, capped, concurrently.
Pass dry_run=True (or env GEN_DRYRUN=1) to exercise the whole pool→executor→routing plumbing with ZERO spend.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C


# ---------------- Seedance (WaveSpeed) ----------------
def _seedance(job: dict) -> dict:
    """Seedance generation. Reference-video motion control uses WaveSpeed's JSON API; generic
    image-to-video remains CLI-backed. Two shapes, auto-routed:
      • ref-video faceswap  → seedance_t2v_refs (reference_videos + reference_images + prompt)
      • image→video         → seedance_i2v (image + prompt)   [job: image|start_image]
    Local paths are uploaded to the WaveSpeed CDN first (ws_upload)."""
    import gen_cli as G
    res_res = job.get("resolution", "720p")
    if job.get("ref_video_url") or job.get("ref_videos"):
        vids = job.get("ref_videos") or [job["ref_video_url"]]
        imgs = job.get("ref_images") or [x for x in [job.get("identity_url"), job.get("scene_url")] if x]
        client = G.wavespeed()
        payload = {"prompt": job["prompt"],
                   "reference_videos": [client.upload_file(v) for v in vids],
                   "reference_images": [client.upload_file(i) for i in imgs],
                   "resolution": res_res,
                   "duration": job.get("duration", 5),
                   "aspect_ratio": job.get("aspect_ratio", "9:16"),
                   "reference_audios": [], "enable_web_search": False,
                   "generate_audio": job.get("generate_audio", True)}
        model = C.get("wavespeed.models.seedance_t2v_refs", "bytedance/seedance-2.0/text-to-video")
        out = client.run(model, payload)
    else:
        start = job.get("image") or job.get("start_image") or job.get("identity_url")
        inputs = {"prompt": job["prompt"], "image": G.ws_upload(start),
                  "last_image": G.ws_upload(job["last_image"]) if job.get("last_image") else None,
                  "resolution": res_res, "duration": job.get("duration", 5),
                  "aspect_ratio": job.get("aspect_ratio", "9:16")}
        model = C.get("wavespeed.models.seedance_i2v", "bytedance/seedance-2.0/image-to-video")
        out = G.ws_run(model, inputs)
    if not out.get("outputs"):        # CLI can exit 0 with an unparseable payload — don't report a phantom success
        raise RuntimeError(f"seedance produced no output (cmd={out.get('cmd')})")
    return {"outputs": out.get("outputs", []), "engine": "seedance", "cmd": out.get("cmd")}


# ---------------- AdsPower browser lanes (tune-after-login) ----------------
_open_lock = __import__("threading").Lock()
_send_lock = __import__("threading").Lock()   # ChatGPT draft-sync guard: one compose+send at a time


def _adspower_open(profile_key: str, close_all: bool = True):
    """Open (or attach to) an AdsPower profile. The OPEN is serialized: when concurrent lane jobs share
    one profile (3-slide carousel), the first caller boots it and the rest attach to the running
    session — racing three /browser/start calls hands someone an empty CDP endpoint."""
    import adspower as A
    import funnel_scan as FS
    with _open_lock:
        uid = A.resolve(C.get(profile_key, ""))
        if not uid:
            raise RuntimeError(f"AdsPower profile for {profile_key} not set/resolvable")
        return FS._adspower_page(uid, close_all=close_all)   # (closer, page) over CDP — the proven path


def _localize(img: str) -> str:
    """Ensure a local file path for set_input_files (download if it's a URL)."""
    if not str(img).startswith("http"):
        return str(img)
    import requests, tempfile, os
    r = requests.get(img, timeout=60)
    fd, p = tempfile.mkstemp(suffix=".jpg"); os.write(fd, r.content); os.close(fd)
    return p


def _gpt_web(job: dict) -> dict:
    """GPT-web image operation (headless via AdsPower 'ChatGPT-gen'): new chat → attach source1(model)+
    source2(frame) via the hidden file input → type the faceswap prompt → send → wait for the result
    image → download it. job: {model_pic, source_frame, prompt?, out_path?}. VERIFIED DOM: composer
    #prompt-textarea + input[type=file]; the result-image selector + timing get confirmed on the first
    live run with real images."""
    import refpic, time
    from pathlib import Path
    close, page = _adspower_open("refpic.gpt_adspower_profile", close_all=False)  # concurrent-safe: own tab only
    try:
        # THE SEND PHASE IS SERIALIZED (one job at a time attaches+types+sends). ChatGPT syncs the UNSENT
        # draft across tabs of a brand-new chat, so two concurrent jobs type into the SAME composer and the
        # interleaved prompt never sends (seen live: doubled text stuck in the box). Once a message is sent
        # the chat gets its own /c/<id> URL — after that, the long generation WAITS overlap freely.
        with _send_lock:
            # Every operation and every retry starts a fresh chat. This keeps a later outfit/background
            # edit from inheriting the face-swap attachments, prompt, or rejected result history.
            page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)
            if "auth" in page.url or "login" in page.url:
                raise RuntimeError("ChatGPT not logged in — open AdsPower 'ChatGPT-gen' and sign in once")
            # 1 or 2 images: two-image = faceswap / outfit / background transfer (source2 = the reference);
            # single-image = a freeform edit driven purely by the prompt (add props, change bg by text…).
            imgs = [_localize(job["model_pic"])] + (
                [_localize(job["source_frame"])] if job.get("source_frame") else [])
            fi = page.query_selector("input[type=file]")
            if not fi:
                raise RuntimeError("ChatGPT file input not found (DOM changed)")
            fi.set_input_files(imgs)
            page.wait_for_timeout(8000)                          # let both thumbnails finish uploading
            prompt = (job.get("prompt") or refpic.faceswap_prompt()).replace("\n", " ").strip()
            comp = page.query_selector("#prompt-textarea") or page.query_selector("[contenteditable=true]") or page.query_selector("textarea")
            comp.click()
            page.wait_for_timeout(300)
            # snapshot existing image srcs (the 2 input thumbnails + UI) BEFORE we send, so we can spot the NEW result
            before = set(page.eval_on_selector_all("img", "els => els.map(e => e.src || '')"))
            page.keyboard.insert_text(prompt)   # atomic insert — avoids the fast-type scramble + newline-submit
            page.wait_for_timeout(600)
            # send + CONFIRM it left: the chat URL flips to /c/<id> once the message is accepted.
            # Enter can be swallowed while attachments are still processing — retry with the send button.
            sent = False
            for attempt in range(6):
                if page.query_selector('[data-testid="send-button"]:not([disabled])'):
                    page.click('[data-testid="send-button"]', timeout=3000)
                else:
                    page.keyboard.press("Enter")
                page.wait_for_timeout(4000)
                if "/c/" in page.url:
                    sent = True
                    break
            if not sent:
                dbg = str(Path(job.get("out_path", "outputs/gpt_debug.png")).with_suffix("")) + "_send_debug.png"
                try:
                    page.screenshot(path=dbg)
                except Exception:
                    pass
                raise RuntimeError(f"message never sent (composer stuck) — see {dbg}")
        # wait for a NEW large generated image (not one of the inputs). ChatGPT image gen runs 1-5 min
        # (longer when several run at once on one account) and previews via blob: URLs before the CDN src
        # lands — accept both. Wait budget: refpic.gpt_result_wait_s (default 420s).
        img_url = None
        wait_s = int(C.get("refpic.gpt_result_wait_s", 420))
        for _ in range(max(1, wait_s // 2)):
            page.wait_for_timeout(2000)
            fresh = page.eval_on_selector_all(
                "img",
                "(els, before) => els.filter(e => e.naturalWidth >= 400 && ((e.src||'').startsWith('http') || (e.src||'').startsWith('blob:')) && !before.includes(e.src)).map(e => e.src)",
                list(before))
            if fresh:
                page.wait_for_timeout(2500)   # let it settle to the final render
                # prefer an http src (final CDN render) if one appeared by now
                fresh2 = page.eval_on_selector_all(
                    "img",
                    "(els, before) => els.filter(e => e.naturalWidth >= 400 && (e.src||'').startsWith('http') && !before.includes(e.src)).map(e => e.src)",
                    list(before))
                img_url = (fresh2 or fresh)[-1]
                break
        out = job.get("out_path") or str(Path(job.get("out_dir", "state/refs")) / f"gpt_{int(time.time())}.png")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        if not img_url:
            # leave a debug trail: what did the page look like when we gave up?
            try:
                dbg = str(Path(out).with_suffix("")) + "_timeout_debug.png"
                page.screenshot(path=dbg, full_page=False)
            except Exception:
                dbg = "(screenshot failed)"
            raise RuntimeError(f"no result image after {wait_s}s — see {dbg}")
        if img_url.startswith("blob:"):
            # blob: can't be fetched over HTTP — screenshot the rendered element instead
            el = page.query_selector(f'img[src="{img_url}"]')
            if not el:
                raise RuntimeError("result image element vanished before capture")
            el.screenshot(path=out)
        else:
            Path(out).write_bytes(page.request.get(img_url).body())  # reuse the session cookies to fetch
        return {"ref_image": out, "engine": "gpt_web", "chat_url": page.url}
    finally:
        try:
            close()
        except Exception:
            pass


def _kling_web(job: dict) -> dict:
    """Kling video-gen via the `kling` CLI (image_to_video, membership credits — same cost as web).
    The CLI auto-uploads a local `image` path and --poll waits for the finished URL. No browser.
      job: {image|ref_path|start_image, prompt, model?, duration?, poll?, kling_args?}
    `--omni` picks the omni model unless job.model is set. kling_args passes any model-declared params."""
    import gen_cli as G
    image = job.get("image") or job.get("ref_path") or job.get("start_image")
    if not image:
        raise ValueError("kling_web job needs an image/ref_path (image_to_video)")
    extra = dict(job.get("kling_args") or {})
    if job.get("duration"):
        extra.setdefault("duration", job["duration"])
    out = G.kling_run("image_to_video", job["prompt"], image=image,
                      model=job.get("model"), omni=not job.get("model"),
                      poll=job.get("poll", C.get("kling.poll_seconds", 300)), extra=extra)
    gid = out.get("generation_id")
    if not out.get("outputs") and not gid:   # neither a finished URL nor a poll handle -> real failure
        raise RuntimeError(f"kling_web produced no output (cmd={out.get('cmd')})")
    return {"outputs": out.get("outputs", []), "generation_id": gid,
            "engine": "kling_cli", "cmd": out.get("cmd")}


# ONE Generate-click at a time on the shared Kling profile from THIS lane (genpool caps kling_mc at 2 —
# without the lock + concurrent tabs, the first job to finish A.stop()'d the shared browser and killed its
# sibling mid-generation, and unserialized clicks could cross-grab work-ids: audit-verified).
_kmc_gen_lock = __import__("threading").Lock()


def _kling_mc(job: dict) -> dict:
    """Native Kling Motion Control lane: faceswap the driving video's first frame -> element -> generate
    1080p -> no-watermark download. job: {source_reel, identity|ref_path, teeth?, avatar?, out_path?}.
    (Was calling kling_mc.enqueue/dispatch — functions that don't exist; this uses the real API.)"""
    import kling_mc, state as ST, time as _t
    teeth = job.get("teeth") or C.get("kling.motion_control.teeth_reference", "assets/refs/scarlett_teeth.jpg")
    identity = job.get("identity") or job.get("ref_path") or C.get("kling.motion_control.character_reference")
    # create-once element reuse: if this avatar already paid for an element, use it (audit: this caller
    # bypassed the registry entirely and re-paid a multishot every run)
    avatar = job.get("avatar")
    reuse = job.get("reuse_element")
    if avatar and not reuse:
        reuse = (ST.element_for(avatar) or {}).get("element_name") or None
    res = kling_mc.recreate_reel(job["source_reel"], identity, teeth,
                                 element_name=avatar, reuse_element=reuse,
                                 concurrent=True, gen_lock=_kmc_gen_lock)
    wid = res.get("work_id")
    if wid and not res.get("ok") is False:
        # persist the submission so a download failure below can never strand the paid reel
        try:
            ST.append_history({"type": "kling_mc_submitted", "job_id": job.get("id", ""), "work_id": wid,
                               "element": res.get("element"), "when": _t.strftime("%Y-%m-%dT%H:%M:%S")})
        except Exception:
            pass
    out = kling_mc.download_result(wid, job.get("out_path") or f"outputs/kmc_{wid}.mp4",
                                   concurrent=True) if wid else None
    return {"work_id": wid, "element": res.get("element"), "final": out, "outputs": [out] if out else [],
            "engine": "kling_mc"}


def _faceswap_api(job: dict) -> dict:
    """Parallel GPT image-edit faceswap through Kie.
    job: {model_pic, source_frame, out_path?}. This is the default unattended image-prep lane."""
    import refpic
    from pathlib import Path
    url = refpic.faceswap_api(
        job["model_pic"], job["source_frame"], purpose=job.get("image_purpose", "reel"))
    out = job.get("out_path")
    if out:
        import finish as F
        F.download(url, out)
        return {"ref_image": out, "url": url, "engine": "faceswap_api"}
    return {"url": url, "engine": "faceswap_api"}


EXECUTORS = {"seedance_api": _seedance, "gpt_web": _gpt_web, "kling_web": _kling_web,
             "kling_mc": _kling_mc, "faceswap_api": _faceswap_api}


def executor(job: dict):
    if job.get("dry_run"):
        return {"lane": job.get("lane"), "id": job.get("id"), "dry_run": True, "would_run": job.get("lane")}
    fn = EXECUTORS.get(job.get("lane"))
    if not fn:
        raise ValueError(f"no executor for lane {job.get('lane')}")
    return fn(job)


def make_reels(jobs: list[dict], dry_run: bool = False, log=print) -> list[dict]:
    """Fan a batch of reel jobs across lanes, concurrently + capped. Each job needs a `lane` + `id`."""
    import genpool
    for j in jobs:
        j.setdefault("dry_run", dry_run)
    return genpool.run_batch(jobs, executor, log=log)


if __name__ == "__main__":
    # DRY-RUN: prove the pool→executor→lane routing with no spend / no browser
    demo = ([{"id": f"sd{i}", "lane": "seedance_api"} for i in range(6)]
            + [{"id": f"gpt{i}", "lane": "gpt_web"} for i in range(4)]
            + [{"id": f"kw{i}", "lane": "kling_web"} for i in range(3)])
    res = make_reels(demo, dry_run=True, log=print)
    print("dry-run ok:", sum(1 for r in res if r["ok"]), "/", len(res))
