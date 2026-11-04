"""
Stage 0 — reference picture factory + Identity QC gate.

Produces the identity/scene reference image(s) the video lane needs, then HARD-STOPS on the
identity QC gate (embedding score + Codex vision). QC runs after EVERY edit, since an outfit
or enhancement pass can drift the face.

Paths:
  gpt_api    : GPT Image 2.5 Sunburst through Kie — default unattended image-edit path
  gpt_web    : optional ChatGPT web browser fallback
  avatar     : pick a premade avatar from the library (no gen)
  wan_outfit : Wan 2.7 image-edit-pro (outfit / slightly-revealing) — WaveSpeed API
  grok_boost : Grok breast enhancement ONLY — WaveSpeed API
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C
import identity_qc as QC


def _ws():
    import gen_cli
    return gen_cli.wavespeed()   # CLI-backed WaveSpeed (config wavespeed.transport)


def qc_gate(candidate_path: str) -> dict:
    """Run the identity gate. Returns QC result dict; caller decides regen/escalate/vision."""
    if not C.get("identity_qc.enabled", True):
        return {"passed": True, "skipped": True, "reason": "identity_qc disabled"}
    id_set = C.get("assets.model_identity_set", "")
    thr = C.get("identity_qc.match_threshold", 0.62)
    if not id_set or str(id_set).startswith("TODO"):
        return {"passed": None, "needs_vision": True, "reason": "model_identity_set not set (run /onboard)"}
    return QC.check(candidate_path, id_set, threshold=thr)


# ---- API image ops (return output URL) ----
def wan_outfit_edit(image_url: str, prompt: str) -> str:
    res = _ws().run(C.model("wan_image_edit_pro"),
                    {"prompt": prompt, "images": [image_url], "enable_base64_output": False})
    return res["outputs"][0]


def grok_enhance(image_url: str, prompt: str = "Increase breast size by 100%") -> str:
    res = _ws().run(C.model("grok_image_edit"),
                    {"prompt": prompt, "image": image_url, "aspect_ratio": "auto",
                     "resolution": "1k", "num_images": 1, "output_format": "jpeg"})
    return res["outputs"][0]


def gpt_api_edit(image_url: str, prompt: str) -> str:
    import gen_cli as G
    res = G.gpt_image_edit(prompt, [image_url])
    return res["outputs"][0]


def pick_avatar(name_hint: str = "") -> str:
    """Return a path from the avatar library, optionally matching a hint (e.g. 'car')."""
    lib = Path(C.asset("avatar_library"))
    cands = [p for p in lib.rglob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}]
    if name_hint:
        hit = [p for p in cands if name_hint.lower() in p.name.lower()]
        if hit:
            return str(hit[0])
    if not cands:
        raise RuntimeError(f"No avatars in {lib}")
    return str(cands[0])


def gpt_web_edit_plan(image_paths: list, prompt: str) -> dict:
    """
    GPT-web image-to-image via clipboard paste (no login / no API / no file_upload wall).
    Python part = set each image on the clipboard; the AGENT executes the paste/type/send via the
    Chrome extension (see prompts/gpt-web-refs.md). Returns the runtime step plan.
    """
    from clipboard_image import set_clipboard_image  # noqa: F401  (import validates availability)
    imgs = [str(Path(p).resolve()) for p in (image_paths or [])]
    return {"method": "gpt_web_clipboard", "images": imgs, "prompt": prompt,
            "runtime": "agent drives extension per prompts/gpt-web-refs.md",
            "steps": [f"set_clipboard_image({Path(p).name}); Ctrl+V; wait~4s" for p in imgs]
                     + ["type prompt", "send", "save result"]}


def build_reference(plan: dict) -> dict:
    """
    plan example:
      {"method": "avatar", "hint": "car", "outfit_prompt": "white top, grey cardigan",
       "enhance": false}
    Returns {"ref_local_or_url": ..., "qc": {...}, "steps": [...]}.
    API paths return a URL; avatar path returns a local file (upload happens in pipeline).
    QC is run at the end; upload-to-check handled by caller when only a URL exists.
    """
    steps = []
    method = plan.get("method", "avatar")

    if method == "avatar":
        ref = pick_avatar(plan.get("hint", ""))
        steps.append(f"picked avatar {Path(ref).name}")
    elif method == "gpt_api":
        # requires a seed image url in plan['seed_url']
        ref = gpt_api_edit(plan["seed_url"], plan.get("prompt", ""))
        steps.append("gpt-image-2.5-sunburst edit")
    elif method == "gpt_web":
        # GPT-web image-to-image via CLIPBOARD PASTE (no login, no API, no file_upload wall).
        # Python sets the clipboard per image; the AGENT pastes+prompts+sends via the extension.
        plan = gpt_web_edit_plan(plan.get("ref_images") or ([plan["seed"]] if plan.get("seed") else []),
                                 plan.get("prompt", ""))
        return {"ref": None, "qc": {"needs_vision": True, "reason": "gpt_web result judged by agent"},
                "steps": ["gpt_web clipboard-paste plan"], "is_local": False, "gpt_web_plan": plan}
    else:
        raise ValueError(f"unknown Stage0 method: {method}")

    # optional outfit edit (API) — only valid when we have a URL; avatars are local, caller uploads
    if plan.get("outfit_prompt") and method != "avatar":
        ref = wan_outfit_edit(ref, plan["outfit_prompt"])
        steps.append("wan outfit edit")

    if plan.get("enhance") and method != "avatar":
        ref = grok_enhance(ref)
        steps.append("grok enhance")

    qc = qc_gate(ref) if Path(str(ref)).exists() else {"passed": None, "needs_vision": True,
                                                       "reason": "ref is a URL; QC after download in pipeline"}
    return {"ref": ref, "qc": qc, "steps": steps, "is_local": Path(str(ref)).exists()}


if __name__ == "__main__":
    print("identity backend:", QC._load_backend()[0] or "vision-fallback")
    try:
        print("sample avatar:", pick_avatar("car"))
    except Exception as e:
        print("avatar lib:", e)
