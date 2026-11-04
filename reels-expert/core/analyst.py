"""
Codex-as-orchestrator — the MASTER ANALYST layer.

The Python pipeline collects raw datapoints without classifying new reels: saved frames, metrics,
and manual format assignments. When explicitly invoked, this module hands categorized data to Codex
(`codex exec`), which can summarize and cluster reels into a SMALL, intuitive set of content formats
(Talking Head / Dancing / Thirst Trap / Viral …), label them, read the niches, and pick the next move.

Codex decides the taxonomy dynamically (like a human analyst) — so 20 competitors never explode into
1000 labels. Results are cached to `state/codex_analysis.json`; the dashboard reads that.

analyze()  -> run Codex over the current datapoints, cache + return the structured analysis
load()     -> the cached analysis (dashboard reads this; None if never run)
"""
from __future__ import annotations
import json, re, time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import state as S

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "state" / "codex_analysis.json"
LEGACY_CACHE = ROOT / "state" / "claude_analysis.json"


def gather() -> list[dict]:
    """Flatten every COMPETITOR outlier reel into a compact datapoint for Codex (our own accounts are
    excluded — they belong to the Funnel/Insights side, not the competitor market analysis)."""
    import config_loader as C
    ours = {("@" + x.lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
    reels = []
    for f in S.get_formats().get("formats", []):
        for e in f.get("outlier_examples", []):
            if not e.get("url") or (e.get("handle") or "").lower() in ours:
                continue
            reels.append({
                "url": e.get("url"), "handle": e.get("handle"),
                "mult": e.get("multiplier"), "us_fit": e.get("us_fit"),
                "raw_format": e.get("format_type") or e.get("format_guess"),
                "talking": e.get("is_talking"), "on_screen_text": e.get("on_screen_text"),
                "persona": e.get("persona"), "summary": (e.get("summary") or "")[:100],
            })
    return reels


def analyze(reels: list[dict] | None = None, timeout: int = 300) -> dict:
    """Hand datapoints to Codex, with a deterministic fallback when Codex is unavailable."""
    reels = reels if reels is not None else gather()
    if not reels:
        out = {"formats": [], "niches": [], "recommendation": "No reels scanned yet — scan competitors first.",
               "_generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "_reels": 0}
        _write(out)
        return out
    data = json.dumps(reels[:180], ensure_ascii=False)
    prompt = (
        "You are the MASTER ANALYST and orchestrator for an AI-model (Fanvue) reels intelligence system. "
        "Audience = USA/Western men; content controls geography (primitive/wordless = global, non-primitive "
        "English+US-context = filters for USA). Below is JSON of outlier reels scraped across competitors — "
        "each has a ROUGH per-reel format guess, a us_fit (0-100), and a performance multiplier.\n\n"
        "Cluster ALL of them into a SMALL, intuitive set of canonical CONTENT FORMATS — choose from: "
        "Talking Head, Captioned Movement, Dancing, Thirst Trap, Viral. Pick the natural set that actually "
        "appears, keep it to AT MOST 6 human-readable buckets, and NEVER invent a unique label per reel.\n"
        "CRITICAL distinction (each reel has `talking` and `on_screen_text` flags to help):\n"
        "  • Talking Head = the model is SPEAKING to camera (talking=true). \n"
        "  • Captioned Movement = she is NOT talking (talking=false) but there is static on-screen TEXT to read "
        "over movement/posing (on_screen_text=true). This is NOT a talking head even though it has text.\n"
        "Assign every reel to exactly one format by its url.\n\n"
        "Return STRICT JSON ONLY (no prose, no code fence):\n"
        '{"formats":[{"name":"Talking Head","insight":"one line: why this format works + who it converts",'
        '"momentum":"rising|steady|fading","reel_urls":["<url>", "..."]}],'
        '"niches":["2-4 dominant niche one-liners across the field"],'
        '"recommendation":"the single best format + hook WE should create next, grounded in this data + US-fit"}\n\n'
        "REELS:\n" + data)
    try:
        sys.path.insert(0, str(ROOT / "clients"))
        import codex_client as CC
        raw = CC.run_text(prompt, timeout=timeout, cwd=ROOT)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            raise ValueError(f"Codex returned no JSON object: {raw[:160]}")
        out = json.loads(m.group(0))
        out["_engine"] = "codex"
    except Exception as e:
        out = _fallback(reels, str(e))
    out["_generated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out["_reels"] = len(reels)
    _write(out)
    return out


def _write(out: dict):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def load() -> dict | None:
    source = CACHE if CACHE.exists() else LEGACY_CACHE
    if source.exists():
        try:
            return json.loads(source.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _fallback(reels: list[dict], error: str = "") -> dict:
    """Keep VPS automation useful when no authenticated Codex CLI is installed there."""
    import niche
    groups: dict[str, list[dict]] = {}
    for reel in reels:
        bucket = niche.canonical_format({
            "url": reel.get("url"), "format_type": reel.get("raw_format"),
            "is_talking": reel.get("talking"), "on_screen_text": reel.get("on_screen_text"),
        })
        groups.setdefault(bucket, []).append(reel)
    formats = []
    for name, items in groups.items():
        avg_us = [r.get("us_fit") for r in items if isinstance(r.get("us_fit"), (int, float))]
        insight = f"{len(items)} observed reel(s)"
        if avg_us:
            insight += f"; average US-fit {round(sum(avg_us) / len(avg_us))}"
        formats.append({"name": name, "insight": insight, "momentum": "steady",
                        "reel_urls": [r["url"] for r in items if r.get("url")]})
    best = max(reels, key=lambda r: ((r.get("us_fit") or 0), (r.get("mult") or 0)), default={})
    best_name = niche.canonical_format({"url": best.get("url"), "format_type": best.get("raw_format"),
                                        "is_talking": best.get("talking"),
                                        "on_screen_text": best.get("on_screen_text")}) if best else "No format"
    return {"formats": formats, "niches": [],
            "recommendation": f"Fallback analysis: prioritize {best_name}; run Codex locally for a reasoned hook.",
            "_engine": "heuristic", "_engine_error": error[:240]}


if __name__ == "__main__":
    a = analyze()
    print("formats:", [(f["name"], len(f.get("reel_urls", []))) for f in a.get("formats", [])])
    print("recommendation:", a.get("recommendation"))
