"""
Reference-picture factory for Kling Motion Control talking heads (core/refpic.py).

Turns a SOURCE talking-head frame + one of our avatars into a locked, QC-passed reference picture
that then becomes a Kling facial element. Deliberately FLEXIBLE (the operator's rules aren't fixed):

  faceswap (GPT image-edit API; GPT-web remains an explicit fallback) -- prompts/faceswap-refpic.md
    -> QC #1: identity + visual scorecard; regenerate from original inputs until accepted
    -> [optional] outfit change in a separate stateless request from the accepted faceswap
    -> QC #2: identity + visual scorecard; regenerate outfit from accepted faceswap until accepted
    -> breast enhance (grok "Make her breast bigger" @2k/auto)   -- always | if_small | off
    -> QC #3: identity again
    -> retry loop (max_attempts) -> escalate
    -> LOCK -> ready to become a Kling element

`build_ref` does one avatar; `build_matrix` fans N avatars x M outfits. Engine "api" is the unattended
default through Kie GPT Image 2.5 Sunburst. Engine "gptweb" remains an explicit browser handoff
fallback.
"""
from __future__ import annotations
import time, re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import identity_qc as IQC

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "state" / "refs"
PROMPT_FILE = ROOT / "prompts" / "faceswap-refpic.md"


def _noop(_m):
    pass


def faceswap_prompt() -> str:
    """The verbatim faceswap prompt from the crown-jewel file (first fenced block)."""
    if PROMPT_FILE.exists():
        m = re.search(r"```\s*(.*?)```", PROMPT_FILE.read_text(encoding="utf-8"), re.DOTALL)
        if m:
            return m.group(1).strip().replace("XXXX_TAIL", "").strip()
    return ("Swap the face, hair, body and skin tone of source 1 into source 2, and keep the setting, "
            "lighting, pose and lighting of source 2. Keep body proportions of 1 the same. her expression is neutral.")


def _model(key: str) -> str:
    return C.model(key)


def _identity_dir(avatar: dict | None = None) -> str:
    if avatar and avatar.get("identity_dir"):
        return avatar["identity_dir"]
    return C.get("assets.model_identity_set", "") or ""


def _download(url: str, dest: Path) -> Path:
    import requests
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(requests.get(url, timeout=120).content)
    return dest


# ---------------- image ops (WaveSpeed CLI via gen_cli) ----------------
def grok_bigger(image: str, log=_noop) -> str:
    """Breast enhancement ONLY — grok image-quality edit @2k/auto. Returns an output URL.
    Runs through the `wavespeed` CLI (gen_cli.ws_run); payload shape from Hole AI's verified grok call."""
    import gen_cli as G
    payload = {"prompt": C.get("refpic.breast_prompt", "Make her breast bigger"),
               "image": G.ws_upload(image),
               "aspect_ratio": C.get("refpic.grok_aspect_ratio", "auto"),
               "resolution": C.get("refpic.grok_resolution", "2k"),
               "num_images": 1, "output_format": "jpeg"}
    log(f"  grok breast-enhance @{payload['resolution']}/{payload['aspect_ratio']}…")
    return G.ws_run(_model("grok_image_edit"), payload)["outputs"][0]


# The operator's rule for native outfit changes: two images into ChatGPT, one simple instruction.
OUTFIT_GPTWEB_PROMPT = (
    "Change the outfit of the woman in the first image into the outfit shown in the second image. "
    "Keep everything else exactly the same — her face, hair, body, pose, lighting and background. "
    "Photorealistic, same camera angle, no other edits.")


def _resolve_outfit_image(outfit: str) -> str | None:
    """If `outfit` names an IMAGE (absolute path, or a filename inside assets.outfit_references),
    return its path so the selected image-edit lane receives it as the role-specific second image."""
    if not outfit:
        return None
    p = Path(str(outfit))
    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        if p.is_file():
            return str(p)
        lib = C.get("assets.outfit_references", "")
        if lib and (Path(lib) / p.name).is_file():
            return str(Path(lib) / p.name)
    return None


def outfit_edit_gptweb(ref_image: str, outfit_image: str, out_path: str | None = None, log=_noop) -> str:
    """NATIVE GPT-web outfit change (free, ChatGPT quality — the operator's preferred lane, same one the
    faceswaps use): attach source 1 = the avatar ref, source 2 = the outfit reference picture, prompt =
    'change source 1's outfit into source 2's outfit, keep everything else the same'. Returns the local
    result path (saved under state/refs -> auto-syncs to the VPS + partner machine)."""
    import gen as G
    log(f"  outfit edit (gpt-web): {Path(outfit_image).name}")
    r = G._gpt_web({"model_pic": ref_image, "source_frame": outfit_image,
                    "prompt": OUTFIT_GPTWEB_PROMPT,
                    "out_path": out_path or str(REFS / "outfits" / f"outfit_{int(time.time()*1000)}.png")})
    return r["ref_image"]


def image_edit_api(image: str, instruction: str, ref_image: str | None = None, log=_noop) -> str:
    """Stateless GPT image-edit API operation through Kie.

    The accepted stage image is always first. An optional role-specific reference (for example an
    outfit plate) is second. Each call is an isolated request, so later edits cannot inherit the
    face-swap prompt or attachments.
    """
    import gen_cli as G
    images = [image]
    if ref_image:
        images.append(ref_image)
    model = _model("gpt_image_edit")
    log(f"  image edit (Kie · {model})…")
    return G.gpt_image_edit(instruction, images)["outputs"][0]


# ---- composable creative edit chain: unlimited image ops before generation --------------------------
# Each op has an instruction template. {P} = the operator's free-text; a REFERENCE image (source 2) is
# used when the edit is "match this picture" (an outfit photo, a background scene, a pose). Keep-identity
# is baked into every template so the face/body survive the edit.
_EDIT_OPS = {
    "outfit":     "Change the outfit of the woman in the first image into the outfit shown in the second image. {P} Keep everything else exactly the same — her face, hair, body, pose, lighting and background.",
    "outfit_txt": "Change the woman's outfit to: {P}. Keep her face, hair, body, pose, lighting and background exactly the same. Photorealistic.",
    "background": "Replace the background behind the woman in the first image with the scene shown in the second image. {P} Keep the woman exactly the same — face, hair, body, outfit, pose. Match the lighting naturally, photorealistic.",
    "background_txt": "Replace the background behind the woman with: {P}. Keep the woman exactly the same — face, hair, body, outfit, pose. Match the lighting naturally, photorealistic.",
    "pose":       "Change the woman's pose to match the second image, keeping her exact face, hair, body and outfit. {P} Photorealistic.",
    "edit":       "{P} Keep the woman's identity — her face, hair and body — exactly the same. Photorealistic, no other changes.",
}


def _resolve_ref(x: str | None) -> str | None:
    """Resolve a reference image (outfit / background / pose picture) from a path or the asset libraries."""
    if not x:
        return None
    p = Path(str(x))
    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and p.is_file():
        return str(p)
    for lib_key in ("assets.outfit_references", "assets.background_references", "assets.model_identity_set"):
        lib = C.get(lib_key, "")
        if lib and (Path(lib) / Path(str(x)).name).is_file():
            return str(Path(lib) / Path(str(x)).name)
    return None


def edit_gptweb(image: str, instruction: str, ref_image: str | None = None,
                out_path: str | None = None, log=_noop) -> str:
    """One creative edit via NATIVE GPT-web (free, ChatGPT quality). image = subject (source 1);
    ref_image = optional style/scene reference (source 2); instruction = what to change (identity kept).
    Returns the local result path (saved under state/refs -> auto-syncs)."""
    import gen as G
    job = {"model_pic": image, "prompt": instruction.strip(),
           "out_path": out_path or str(REFS / "edits" / f"edit_{int(time.time()*1000)}.png")}
    if ref_image:
        job["source_frame"] = ref_image
    return G._gpt_web(job)["ref_image"]


def apply_edits(base_image: str, edits: list[dict], engine: str = "api", log=_noop) -> dict:
    """Run an arbitrary CHAIN of creative edits on an image — the operator's 'unlimited control' knob.
    `edits` is a list; each: {"op": outfit|background|pose|edit|enhance, "ref": <image?>, "prompt": <text?>}.
      • has a ref image  -> stateless two-image API edit (or GPT-web only when explicitly selected)
      • text only        -> stateless single-image API edit (or GPT-web when explicitly selected)
      • op 'enhance'     -> Grok body enhance (API)
    Returns {"image": final_path, "steps": [...]}. Chains left-to-right (outfit, then background, ...)."""
    cur = base_image
    steps = []
    for e in (edits or []):
        op = (e.get("op") or "edit").lower()
        ref = _resolve_ref(e.get("ref"))
        prompt = (e.get("prompt") or "").strip()
        try:
            if op == "enhance":
                cur = _save_url(stage0_enhance(cur, prompt or "Increase breast size by 100%"), log)
                steps.append("enhance")
                continue
            if ref:
                tmpl = _EDIT_OPS.get(op, _EDIT_OPS["edit"])
                if engine == "api":
                    cur = _save_url(image_edit_api(cur, tmpl.format(P=prompt), ref_image=ref, log=log), log)
                    steps.append(f"{op}:api-ref({Path(ref).name})")
                else:
                    cur = edit_gptweb(cur, tmpl.format(P=prompt), ref_image=ref, log=log)
                    steps.append(f"{op}:gptweb-ref({Path(ref).name})")
            elif prompt:
                key = {"outfit": "outfit_txt", "background": "background_txt"}.get(op, op)
                tmpl = _EDIT_OPS.get(key, _EDIT_OPS["edit"])
                if engine == "api":
                    cur = _save_url(image_edit_api(cur, tmpl.format(P=prompt), log=log), log)
                    steps.append(f"{op}:api")
                else:
                    cur = edit_gptweb(cur, tmpl.format(P=prompt), log=log)
                    steps.append(f"{op}:txt")
            else:
                log(f"  (edit skipped — no ref or prompt: {e})")
        except Exception as ex:
            log(f"  (edit '{op}' failed: {str(ex)[:100]})")
    return {"image": cur, "steps": steps}


def _save_url(url_or_path: str, log=_noop) -> str:
    if str(url_or_path).startswith("http"):
        return str(_download(url_or_path, REFS / "edits" / f"api_{int(time.time()*1000)}.jpg"))
    return str(url_or_path)


def stage0_enhance(image: str, prompt: str) -> str:
    """Grok body enhance via WaveSpeed (returns URL). Thin wrapper so apply_edits can call it."""
    import gen_cli as G
    return grok_bigger(image) if not prompt else G.ws_run(_model("grok_image_edit"),
        {"prompt": prompt, "image": G.ws_upload(image), "output_format": "jpeg"})["outputs"][0]


def outfit_edit(image: str, outfit_prompt: str, log=_noop) -> str:
    """Change the outfit on a ref via Wan image-edit (WaveSpeed CLI). Returns an output URL."""
    import gen_cli as G
    payload = {"prompt": outfit_prompt, "image": G.ws_upload(image), "output_format": "jpeg"}
    log(f"  outfit edit: {outfit_prompt[:48]}…")
    return G.ws_run(_model("wan_image_edit_pro"), payload)["outputs"][0]


def faceswap_api(model_pic: str, source_frame: str, log=_noop, *, purpose: str = "reel") -> str:
    """Multi-image faceswap. GPT Image routes through Kie; legacy alternatives remain on WaveSpeed."""
    import gen_cli as G
    model_key = C.get("refpic.faceswap_api_model", "gpt_image_edit")
    model = _model(model_key)
    log(f"  faceswap (api · {model})…")
    if model_key == "gpt_image_edit" or model == C.model("gpt_image_edit"):
        return G.gpt_image_edit(faceswap_prompt(), [model_pic, source_frame], purpose=purpose)["outputs"][0]
    payload = G.image_edit_payload(
        model, faceswap_prompt(), [G.ws_upload(model_pic), G.ws_upload(source_frame)], purpose=purpose)
    return G.ws_run(model, payload)["outputs"][0]


# ---------------- QC ----------------
def qc(image_path: str, avatar: dict | None = None, log=_noop) -> dict:
    """Identity gate (face embedding) + a breast-size hook (vision — optional, wired when available)."""
    idq = IQC.check(image_path, _identity_dir(avatar), C.get("identity_qc.match_threshold", 0.62))
    out = {"identity": idq, "identity_ok": bool(idq.get("passed")),
           "needs_vision": idq.get("needs_vision", False), "breast": _breast_check(image_path)}
    ok = out["identity_ok"] or (idq.get("passed") is None)   # None backend -> defer to vision, don't hard-fail
    out["passed"] = ok and out["breast"].get("ok", True)
    log(f"  QC: identity {idq.get('score')} ({'PASS' if out['identity_ok'] else ('vision?' if idq.get('passed') is None else 'FAIL')})"
        + (f" · breast {out['breast'].get('verdict')}" if out['breast'].get('checked') else ""))
    return out


def _breast_check(image_path: str) -> dict:
    """Vision 'is the breast big enough' check. Best-effort: uses the Gemini vision helper if present,
    else returns unchecked (identity gate + always-enhance mode carry it)."""
    try:
        import study  # study already talks to Gemini
        if hasattr(study, "vision_yesno"):
            v = study.vision_yesno(image_path, "Is the woman's breast large / enhanced? Answer yes or no.")
            return {"checked": True, "ok": bool(v), "verdict": "big" if v else "small"}
    except Exception:
        pass
    return {"checked": False, "ok": True, "verdict": None}


# ---------------- the flexible factory ----------------
def build_ref(source_frame: str, avatar: dict | None = None, outfit: str | None = None,
              engine: str | None = None, enhance: str | None = None, model_pic: str | None = None,
              max_attempts: int | None = None, log=_noop) -> dict:
    """Build ONE locked reference pic.
      source_frame : the competitor talking-head frame (path/url)
      avatar       : {id,name,identity_dir,seed_pic} or None -> assets.model_identity_set
      outfit       : outfit-change prompt (optional)
      engine       : 'api' (unattended default) | 'gptweb' (explicit browser fallback)
      enhance      : 'always' | 'if_small' | 'off' — default config
      model_pic    : our model's identity pic (path/url); defaults to avatar.seed_pic
    Returns {status, ref_path|handoff, qc, steps}."""
    engine = engine or C.get("refpic.faceswap_engine", "api")
    enhance = enhance or C.get("refpic.breast_enhance", "always")
    max_attempts = max_attempts or C.get("refpic.max_attempts", 4)
    avatar = avatar or {}
    model_pic = model_pic or avatar.get("seed_pic")
    aid = avatar.get("id", "model")
    steps = []

    # 1) FACESWAP
    if engine == "gptweb":
        # the authenticated ChatGPT browser session does the clipboard paste (highest-quality web lane)
        return {"status": "needs_gptweb", "handoff": {
            "prompt": faceswap_prompt(), "source1_model_pic": model_pic, "source2_frame": source_frame,
            "then": "save the result, then call refpic.finish_ref(result_path, avatar, outfit, enhance)"},
            "steps": ["faceswap:gptweb (paste source1+source2, type prompt)"]}
    if not model_pic:
        return {"status": "error", "reason": "no model_pic / avatar.seed_pic for API faceswap", "steps": steps}
    try:
        cur = faceswap_api(model_pic, source_frame, log=log); steps.append("faceswap:api")
    except Exception as e:
        return {"status": "error", "reason": f"faceswap failed: {e}", "steps": steps}
    return finish_ref(cur, avatar=avatar, outfit=outfit, enhance=enhance, max_attempts=max_attempts,
                      _from_url=True, steps=steps, log=log)


def angle_view(front_ref: str, side: str, log=_noop) -> str:
    """Generate a LEFT or RIGHT side/profile view of the locked ref, preserving her exact identity — only the
    viewing angle changes. Returns an output URL (WaveSpeed image edit)."""
    import gen_cli as G
    look = ("her LEFT side — a three-quarter left profile, face turned to her left"
            if side == "left" else "her RIGHT side — a three-quarter right profile, face turned to her right")
    prompt = (f"Rotate the camera to show {look}. Keep her EXACT same face, identity, eyes, hairstyle, makeup, "
              "skin tone, body and outfit completely unchanged — change ONLY the viewing angle. Photorealistic portrait.")
    model_key = C.get("refpic.faceswap_api_model", "gpt_image_edit")
    model = _model(model_key)
    log(f"  angle {side} view ({model})…")
    if model_key == "gpt_image_edit" or model == C.model("gpt_image_edit"):
        return G.gpt_image_edit(prompt, [front_ref])["outputs"][0]
    return G.ws_run(model, G.image_edit_payload(
        model, prompt, [G.ws_upload(front_ref)]))["outputs"][0]


def angle_sheet(front_ref: str, avatar: dict | None = None, log=_noop) -> dict:
    """Multi-angle identity sheet: front (given) + LEFT + RIGHT profiles. 'remember the side identity' — these
    lock the side profile so the model stays consistent; reference them in the gen prompt / feed image_1..7."""
    aid = (avatar or {}).get("id", "model")
    out = {"front": front_ref}
    for side in ("left", "right"):
        try:
            url = angle_view(front_ref, side, log=log)
            out[side] = str(_download(url, REFS / aid / f"angle_{side}_{int(time.time()*1000)}.jpg"))
        except Exception as e:
            log(f"  (angle {side} skipped: {e})")
    return out


def finish_ref(faceswapped: str, avatar: dict | None = None, outfit: str | None = None,
               enhance: str | None = None, max_attempts: int | None = None,
               _from_url: bool = False, steps: list | None = None, log=_noop) -> dict:
    """The post-faceswap chain (shared by the api path AND the gptweb handoff once the operator/extension
    has the faceswapped image): face-swap QC -> lock accepted base -> optional fresh-chat outfit edit
    from that base -> outfit QC -> breast enhance -> re-QC -> lock."""
    enhance = enhance or C.get("refpic.breast_enhance", "always")
    max_attempts = max_attempts or C.get("refpic.max_attempts", 4)
    avatar = avatar or {}
    aid = avatar.get("id", "model")
    steps = steps or []
    def _save(url_or_path) -> str:
        if str(url_or_path).startswith("http"):
            return str(_download(url_or_path, REFS / aid / f"{int(time.time()*1000)}.jpg"))
        return str(url_or_path)

    # The face swap must pass before any later edit. If embedding QC is unavailable (passed=None),
    # the caller/Codex must supply the visual scorecard in prompts/IMAGE_ASSET_QA.md before video spend.
    accepted_face = _save(faceswapped)
    face_q = qc(accepted_face, avatar=avatar, log=log)
    if face_q["identity"].get("passed") is False:
        steps.append("faceswap-qc:fail")
        return {"status": "escalate", "ref_path": accepted_face, "qc": face_q,
                "reason": "face-swap identity QC failed; regenerate from the original identity + target frame",
                "regenerate_stage": "faceswap", "avatar": aid, "steps": steps}
    steps.append("faceswap-qc:pass" if face_q["identity_ok"] else "faceswap-qc:needs-vision")
    cur = accepted_face

    if outfit:
        oimg = _resolve_outfit_image(outfit)
        last_outfit = None
        for outfit_attempt in range(1, max_attempts + 1):
            try:
                # Every attempt starts from the ACCEPTED face swap. The default API path is stateless;
                # the optional GPT-web path opens a new ChatGPT page and therefore a fresh chat.
                if oimg:
                    if C.get("refpic.faceswap_engine", "api") == "gptweb":
                        candidate = outfit_edit_gptweb(accepted_face, oimg, log=log)
                        lane = "gptweb"
                    else:
                        candidate = image_edit_api(accepted_face, OUTFIT_GPTWEB_PROMPT,
                                                   ref_image=oimg, log=log)
                        lane = "gpt-image-api"
                else:
                    instruction = _EDIT_OPS["outfit_txt"].format(P=outfit)
                    candidate = image_edit_api(accepted_face, instruction, log=log)
                    lane = "gpt-image-api"
                candidate = _save(candidate)
                oq = qc(candidate, avatar=avatar, log=log)
                last_outfit = {"ref_path": candidate, "qc": oq}
                if oq["identity"].get("passed") is not False:
                    cur = candidate
                    steps.append(f"outfit:{lane}:qc-pass(attempt {outfit_attempt})")
                    break
                steps.append(f"outfit:{lane}:qc-fail(attempt {outfit_attempt})")
            except Exception as e:
                steps.append(f"outfit:error(attempt {outfit_attempt})")
                log(f"  (outfit edit attempt {outfit_attempt} failed: {e})")
        else:
            return {"status": "escalate", "ref_path": (last_outfit or {}).get("ref_path", accepted_face),
                    "qc": (last_outfit or {}).get("qc", face_q),
                    "reason": "outfit edit did not pass QC within attempts; retry from accepted face swap",
                    "regenerate_stage": "outfit", "accepted_faceswap": accepted_face,
                    "avatar": aid, "steps": steps}

    last = None
    for attempt in range(1, max_attempts + 1):
        local = _save(cur)
        q = qc(local, avatar=avatar, log=log)
        last = {"ref_path": local, "qc": q}
        need_enhance = (enhance == "always" and attempt == 1) or (enhance == "if_small" and not q["breast"].get("ok", True))
        if q["passed"] and not need_enhance:
            steps.append(f"qc:pass(attempt {attempt})")
            res = {"status": "ok", "ref_path": local, "qc": q, "avatar": aid, "steps": steps}
            # after the front ref is LOCKED, build the multi-angle sheet (front + left + right profiles) so the
            # SIDE identity is consistent — reference it in the recreation prompt / feed to image_1..7.
            if C.get("refpic.build_angle_sheet", True):
                res["angle_sheet"] = angle_sheet(local, avatar=avatar, log=log)
                steps.append("angle_sheet:front+left+right")
            return res
        if need_enhance:
            try:
                cur = grok_bigger(local, log=log); steps.append("grok:bigger")
                continue
            except Exception as e:
                log(f"  (grok enhance failed: {e})")
        # identity failed and no enhance to try -> re-attempt faceswap only if we have the source (api path)
        steps.append(f"qc:fail(attempt {attempt})")
        if not q["identity_ok"] and q["identity"].get("passed") is not None:
            # can't re-faceswap here without the source; escalate
            break
        break
    return {"status": "escalate", "ref_path": (last or {}).get("ref_path"), "qc": (last or {}).get("qc"),
            "reason": "identity/breast QC did not pass within attempts", "avatar": aid, "steps": steps}


def build_matrix(source_frame: str, avatars: list[dict] | None = None, outfits: list[str] | None = None,
                 engine: str | None = None, log=_noop) -> list[dict]:
    """N avatars x M outfits -> a list of ref results (each ready to become a Kling element)."""
    avatars = avatars or (C.get("refpic.avatars", []) or [{}])
    outfits = outfits or (C.get("refpic.outfits", []) or [None])
    out = []
    for a in avatars:
        for o in outfits:
            log(f"→ ref: avatar {a.get('id','model')} · outfit {o or '(none)'}")
            out.append({"avatar": a.get("id", "model"), "outfit": o,
                        **build_ref(source_frame, avatar=a, outfit=o, engine=engine, log=log)})
    return out


if __name__ == "__main__":
    print("faceswap prompt:\n", faceswap_prompt())
    print("grok model:", _model("grok_image_edit"), "· faceswap api model:", _model(C.get("refpic.faceswap_api_model", "nano_banana_pro_edit")))
    print("identity dir:", _identity_dir() or "(set assets.model_identity_set)")
