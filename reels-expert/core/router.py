"""
Compatibility router for older callers.

The authoritative engine decision lives in :mod:`production_router`.  This
module maps its route object onto the legacy lane names still consumed by
`pipeline.py`. Per-Reel recommendations and explicit choices are preserved;
this compatibility layer must never revive the historical "everything else is Kling" rule.

Lanes:
  motion_control     -> Kling MC / AIO MC (browser, exact motion)
  seedance_keep      -> Seedance faceswap, keep original scene (API)
  seedance_replace   -> Seedance faceswap, transplant into our scene (API)
  seedance_storyboard-> Gemini->GPT storyboard->Seedance (API + GPT web)
  kling_web          -> Kling 3.0 web, girl+captions (browser)
"""
from __future__ import annotations

import production_router as PR

LANES = {
    "motion_control":      {"engine": "kling_mc",  "browser": True,  "prompt": None},
    "seedance_keep":       {"engine": "seedance",  "browser": False, "prompt": "prompts/seedance-faceswap-keep-scene.md"},
    "seedance_replace":    {"engine": "seedance",  "browser": False, "prompt": "prompts/seedance-faceswap-replace-scene.md"},
    "seedance_storyboard": {"engine": "seedance",  "browser": True,  "prompt": "prompts/seedance-storyboard.md", "no_video": True},
    "kling_web":           {"engine": "kling_web", "browser": True,  "prompt": None},
    # Kling 3.0 plain generation with a saved ELEMENT (+ Multi-Shot) — no driving video. Operator opt-in
    # only (force_lane/factory); the router never auto-routes here. Same rails as MC (core/kling3.py).
    "kling3":              {"engine": "kling3",    "browser": True,  "prompt": None},
    "carousel":            {"engine": "carousel",  "browser": True,  "prompt": None},
    # Planned engines without an executor in the legacy pipeline.  Keeping them
    # explicit prevents a silent fallback to a different paid provider.
    "wan3":                {"engine": "wan3",      "browser": False, "prompt": None},
    "scail2":              {"engine": "scail2",    "browser": False, "prompt": None},
}


def route(spec: dict, tweak: str = "") -> dict:
    """Return a legacy lane backed by the current production-route decision."""
    fmt = (spec.get("format") or "").lower().replace(" ", "_")
    scene_count = int(spec.get("scene_count") or 1)
    chars = int(spec.get("characters") or (2 if spec.get("multi_character") else 1) or 1)
    motion_is_point = bool(spec.get("motion_is_point") or spec.get("exact_motion_needed"))
    scene_swap = bool(tweak) and any(w in tweak.lower() for w in
                                     ["make it", "in ", "set in", "background", "scene", "place"])

    current = PR.route_job({
        **spec,
        "format": fmt,
        "scene_count": scene_count,
        "characters": chars,
        "exact_motion_needed": motion_is_point,
        "source_video": spec.get("source_video") or
                        ("legacy-driving-video" if spec.get("has_driving_video") else None),
    })
    engine, method = current["engine"], current["method"]
    if engine == "seedance":
        if method == "seedance_storyboard":
            lane = "seedance_storyboard"
        elif scene_swap or (spec.get("prefer_lane") or "").lower() == "replace":
            lane = "seedance_replace"
        else:
            lane = "seedance_keep"
    else:
        lane = {
            "kling_mc": "motion_control",
            "kling3": "kling3",
            "carousel": "carousel",
            "wan3": "wan3",
            "scail2": "scail2",
        }[engine]

    info = dict(LANES[lane])
    info.update({
        "lane": lane,
        "reason": current["reason"],
        "route_audit": current.get("route_audit") or [],
        "status": current.get("status"),
        "production_route": current,
    })
    return info


if __name__ == "__main__":
    for spec, tweak in [
        ({"format": "talking_head"}, ""),
        ({"format": "dancing", "motion_is_point": True}, ""),
        ({"format": "skit", "scene_count": 4}, ""),
        ({"format": "viral"}, "make it beach"),
        ({"format": "captions"}, ""),
        ({}, ""),
    ]:
        r = route(spec, tweak)
        print(f"{spec} + '{tweak}' -> {r['lane']}: {r['reason']}")
