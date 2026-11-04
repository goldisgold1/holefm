"""
Hook / caption generator — the scripting layer we lacked (from script-writer + content-visual packs).

Generates several hook options up front (the reliable pattern: make many, pick the strongest),
following concrete rules, then the strongest becomes the reel's burned caption (finish.burn_captions).

Hook rules (distilled): under ~10 words; open a loop (curiosity), hit an emotion (visceral), or
provoke a reaction (confrontational); sound like a real person on camera; no clichés, no corporate
filler; one idea. Three hook TYPES to vary by: pattern_interrupt, bold_claim, relatable.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C

HOOK_TYPES = {
    "pattern_interrupt": "an unexpected visual/verbal jolt that breaks the scroll",
    "bold_claim": "a confident claim that triggers curiosity or mild skepticism",
    "relatable": "a moment the viewer instantly recognizes in themselves",
}

RULES = ("Under 10 words. Open a curiosity loop, hit an emotion, or provoke a reaction. "
         "Sound like a real person talking on camera. No clichés, no corporate filler, one idea. "
         "Lowercase, casual, no period at the end.")


def generate_hooks(topic_or_analysis: str, n: int = 5, niche_voice: str = "") -> list[str]:
    """Generate n hook options via Gemini. Returns a plain list of strings."""
    from gemini_client import GeminiClient
    g = GeminiClient(model=C.get("gemini.model", "gemini-3.1-pro-preview"))
    types = ", ".join(HOOK_TYPES)
    prompt = (f"Write {n} scroll-stopping short-form video hooks for this reel/topic.\n\n"
              f"TOPIC/ANALYSIS:\n{topic_or_analysis}\n\n"
              f"RULES: {RULES}\n"
              f"Vary across these hook types where natural: {types}.\n"
              f"{('VOICE: ' + niche_voice) if niche_voice else ''}\n"
              f'Return STRICT JSON: {{"hooks":[{{"text":"...","type":"pattern_interrupt|bold_claim|relatable"}}]}}')
    raw = g.generate([{"text": prompt}], json_out=True)
    import json
    try:
        data = json.loads(raw)
        return [h.get("text", "").strip() for h in data.get("hooks", []) if h.get("text")]
    except Exception:
        # fall back: split lines
        return [l.strip("-• ").strip() for l in raw.splitlines() if 3 < len(l.strip()) < 80][:n]


def best_hook(hooks: list[str]) -> str:
    """Pick the strongest by simple heuristics (short, concrete). Codex can override in-agent."""
    if not hooks:
        return ""
    return sorted(hooks, key=lambda h: (abs(8 - len(h.split())), len(h)))[0]


if __name__ == "__main__":
    print("hook rules:", RULES)
    print("types:", list(HOOK_TYPES))
