"""
Cost estimation + budget guard for the PAID lane only. Given Seedance is $2.30/5s, never burn balance blindly.

Two spend regimes — only ONE is dollar-capped:
  • Kie/WaveSpeed API generations = PAY-PER-GEN in USD → tracked here and
    guarded by BudgetGuard against orchestration.run_budget_cap_usd (+ the live WaveSpeed balance).
  • Kling video-gen = FLAT MEMBERSHIP CREDITS → NO dollar cost and NO $ cap BY DESIGN. Kling volume is
    gated by KPI logic (the weekly-KPI / campaign engine decides how much to make), not a spend ceiling.
    Intentionally absent from COSTS → estimate_model() returns $0 for Kling. Do NOT add a Kling $ cap.
  • GPT-web faceswap = free (browser) → also $0 here.

MEASURED costs are marked; others are estimates to refine as we observe real spend.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))

# USD per generation unit. duration_scaled=True => cost scales with seconds/5.
COSTS = {
    # video (WaveSpeed)
    "bytedance/seedance-2.0/text-to-video":        {"base": 0.60, "unit": "5s@720p", "measured": True,  "duration_scaled": True},
    "bytedance/seedance-2.0/image-to-video":       {"base": 0.60, "unit": "5s@720p", "measured": True,  "duration_scaled": True},
    "bytedance/seedance-2.0-fast/image-to-video":  {"base": 0.60, "unit": "5s@720p", "measured": False, "duration_scaled": True},
    "bytedance/seedance-2.0/image-to-video-turbo": {"base": 0.60, "unit": "5s@720p", "measured": False, "duration_scaled": True},
    "bytedance/video-upscaler":                    {"base": 0.0072,"unit": "per clip","measured": True,  "duration_scaled": False},
    # image edits (WaveSpeed) — cheap
    "alibaba/wan-2.7/image-edit-pro":              {"base": 0.06, "unit": "per img", "measured": False, "duration_scaled": False},
    "x-ai/grok-imagine-image-quality/edit":        {"base": 0.05, "unit": "per img", "measured": False, "duration_scaled": False},
    "google/nano-banana-pro/edit":                 {"base": 0.05, "unit": "per img", "measured": False, "duration_scaled": False},
    "openai/gpt-image-2/edit":                     {"base": 0.08, "unit": "per img", "measured": False, "duration_scaled": False},
    "openai/gpt-image-2.5-sunburst/edit":           {"base": 0.055, "unit": "medium 2k with one input", "measured": False, "duration_scaled": False, "additional_input": 0.015},
    "openai/gpt-image-2.5-sunburst/text-to-image":  {"base": 0.04, "unit": "medium 2k", "measured": False, "duration_scaled": False},
    # Kie GPT Image 2.5 public platform price at 2K (checked 2026-09-20).
    "gpt-image-2-5-sunburst-image-to-image":        {"base": 0.05, "unit": "2K image", "measured": False, "duration_scaled": False},
    "gpt-image-2-5-sunburst-text-to-image":         {"base": 0.05, "unit": "2K image", "measured": False, "duration_scaled": False},
    # gemini analysis — negligible (billed separately on Google key)
    "gemini-analysis":                             {"base": 0.02, "unit": "per reel","measured": False, "duration_scaled": False},
    # ⚠️ VIDEO-REF SURCHARGE (operator-measured 2026-07-11): the base prices above are for NO-reference gens
    # (storyboard / image-to-video). A Seedance faceswap WITH a reference VIDEO (keep-scene / replace-scene —
    # our STORY-REEL recreations) costs ~$4/reel — the reference-video processing IS the cost, not base×duration.
    "seedance-faceswap-video-ref":                 {"base": 4.00, "unit": "per reel","measured": True,  "duration_scaled": False},
    # NOTE: Kling video-gen (flat membership credits) + GPT-web faceswap (free) are intentionally NOT
    # listed → estimate_model()=$0 for them. No dollar cap on Kling; its volume is KPI-gated (see docstring).
}


def estimate_model(model_path: str, duration_s: int = 5, input_images: int = 1) -> float:
    c = COSTS.get(model_path)
    if not c:
        return 0.0
    base = c["base"]
    if c["duration_scaled"]:
        base *= max(1, duration_s) / 5.0
    if c.get("additional_input"):
        base += max(0, int(input_images or 0) - 1) * float(c["additional_input"])
    return round(base, 4)


def estimate_job(steps: list[dict]) -> dict:
    """steps: [{model, duration_s?}]. Returns {total, lines:[...]}."""
    lines, total = [], 0.0
    for s in steps:
        c = estimate_model(s["model"], s.get("duration_s", 5), s.get("input_images", 1))
        total += c
        lines.append({"model": s["model"], "usd": round(c, 4), "measured": COSTS.get(s["model"], {}).get("measured", False)})
    return {"total": round(total, 4), "lines": lines}


def balance() -> float | None:
    import config_loader as C
    import requests
    k = C.key("WAVESPEED_API_KEY")
    if not k:
        return None
    try:
        r = requests.get("https://api.wavespeed.ai/api/v3/balance",
                         headers={"Authorization": f"Bearer {k}"}, timeout=20)
        return r.json().get("data", {}).get("balance")
    except Exception:
        return None


class BudgetError(RuntimeError):
    pass


class BudgetGuard:
    """Enforce a per-run cap and refuse to start a step that would overspend."""
    def __init__(self, cap_usd: float | None = None):
        # cap from config.orchestration if not passed
        if cap_usd is None:
            try:
                import config_loader as C
                cap_usd = C.get("orchestration.run_budget_cap_usd")
            except Exception:
                cap_usd = None
        self.cap = cap_usd
        self.spent = 0.0

    def check(self, next_cost: float, provider: str = "wavespeed"):
        # Kie credits are a separate balance. The shared USD run cap still applies; the provider
        # rejects an insufficient Kie balance at submission instead of consulting WaveSpeed here.
        bal = balance() if provider == "wavespeed" else None
        if bal is not None and next_cost > bal:
            raise BudgetError(f"Next step ${next_cost:.2f} exceeds WaveSpeed balance ${bal:.2f}.")
        if self.cap is not None and (self.spent + next_cost) > self.cap:
            raise BudgetError(f"Next step ${next_cost:.2f} would exceed run cap ${self.cap:.2f} (spent ${self.spent:.2f}).")

    def record(self, cost: float):
        self.spent = round(self.spent + cost, 4)


if __name__ == "__main__":
    est = estimate_job([
        {"model": "openai/gpt-image-2.5-sunburst/edit", "input_images": 2},
        {"model": "bytedance/seedance-2.0/text-to-video", "duration_s": 5},
        {"model": "bytedance/video-upscaler"},
    ])
    print("Example keep-scene reel estimate:", est)
    print("Balance:", balance())
