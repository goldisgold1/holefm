"""
Prompt-craft rules distilled from the UGC/content skill packs (see LESSONS.md). Systematizes the
anti-AI-gloss look our single "amateur snapshot" line only gestured at.

Core rules (convergent across ugc-decoder / ugc-builder / gpt-image-prompt / content-visual):
  1. Realism markers in EVERY image/video prompt.
  2. Identity described by visual markers only (no demographics/names/brands), SEPARATE from styling.
  3. Camera style matched to platform.
  4. Mood is a first-class element.
Use build_image_prompt() for Stage 0 ref pics, and augment() to add the realism footer to any
existing gen prompt (idempotent).
"""
from __future__ import annotations

REALISM_MARKERS = ("visible skin texture, natural imperfections, no AI smoothing, "
                   "authentic environment, real lighting")

PLATFORM_CAMERA = {
    "reels":        "candid iPhone photo, slightly handheld, natural light, not staged, not studio lit, slight shake",
    "tiktok":       "phone-held handheld, natural light, slight shake, casual framing",
    "mirror_selfie": "phone held at arm's length, selfie angle, natural indoor light",
    "podcast":      "desk-height static camera, window or ring light, eye-level framing",
}


def realism_footer(platform: str = "reels") -> str:
    cam = PLATFORM_CAMERA.get(platform, PLATFORM_CAMERA["reels"])
    return f"\nCamera: {cam}.\nRealism: {REALISM_MARKERS}."


def augment(prompt: str, platform: str = "reels") -> str:
    """Append the realism/camera footer to any gen prompt (idempotent)."""
    if "no AI smoothing" in (prompt or ""):
        return prompt
    return (prompt or "").rstrip() + realism_footer(platform)


def build_image_prompt(scene: str, identity_markers: str, styling: str = "",
                       mood: str = "candid, raw", platform: str = "reels") -> str:
    """
    Structured Stage-0 ref-pic prompt: scene → person(visual markers only) → styling → mood → realism.
    identity_markers: hair color/texture, skin tone, face shape, eye color, energy, body language —
      NO demographic labels, NO names. styling: outfit/accessories/props as a separate block.
    """
    parts = [f"Scene / lighting / atmosphere: {scene}",
             f"Person (visual markers only, no names or demographic labels): {identity_markers}"]
    if styling:
        parts.append(f"Styling (separate from identity): {styling}")
    parts.append(f"Mood: {mood}")
    return "\n".join(parts) + realism_footer(platform)


# storyboard style line, upgraded from the single amateur-snapshot line
STORYBOARD_STYLE = ("amateur casual smartphone snapshot, low contrast, raw look; " + REALISM_MARKERS)


if __name__ == "__main__":
    print(build_image_prompt(
        scene="luxury car cabin, sunroof, soft morning window light, slightly blurred background",
        identity_markers="strawberry-blonde straight hair with wispy bangs, fair skin, soft round face, warm brown eyes, calm confident energy",
        styling="white scoop-neck top, grey ribbed zip cardigan, thin silver necklace",
        mood="confident, candid"))
