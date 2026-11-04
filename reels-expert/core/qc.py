"""
Pre-spend confidence QC (from the UGC skill packs) — a QUALITY gate in front of the SPEND gate.
Before burning credits, score the plan on 3 dimensions (1-10). Anything below threshold gets
refined (or escalated) instead of generating garbage.

The numeric embedding identity score is objective (identity_qc). The clarity/match/realism scores
are set by Codex at runtime (vision + judgment); this module structures the gate + verdict.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

DIMENSIONS = ("prompt_clarity", "match_to_reference", "realism_confidence")
DEFAULT_MIN = 8

# Post-generation image QA. Codex supplies these scores after visually inspecting the output and
# every role-mapped reference. This stays separate from the objective face-embedding score in
# identity_qc.py because a high face score can still hide a wrong outfit or damaged anatomy.
IMAGE_DIMENSIONS = (
    "identity_match",
    "instruction_match",
    "source_preservation",
    "anatomy_realism",
    "technical_quality",
)


def gate(scores: dict, min_score: int | None = None) -> dict:
    """
    scores: {prompt_clarity:int, match_to_reference:int, realism_confidence:int} (1-10 each),
    set by Codex after inspecting the adapted prompt/ref pic vs the reference.
    Returns {passed, weakest, action}. action: 'proceed' | 'refine' | 'escalate'.
    """
    min_score = min_score or C.get("qc.min_confidence", DEFAULT_MIN)
    vals = {d: int(scores.get(d, 0)) for d in DIMENSIONS}
    weakest = min(vals, key=vals.get)
    low = vals[weakest]
    passed = all(v >= min_score for v in vals.values())
    if passed:
        action = "proceed"
    elif low >= min_score - 2:
        action = "refine"      # close — one targeted fix
    else:
        action = "escalate"    # far off — hand to human
    return {"passed": passed, "scores": vals, "weakest": weakest, "low": low, "action": action,
            "min": min_score}


def image_gate(scores: dict, hard_failures: list[str] | None = None,
               min_score: int | None = None) -> dict:
    """Rate a generated or edited image after visual inspection.

    A result passes only when every IMAGE_DIMENSION meets the configured minimum and there are no
    hard failures. Regenerate from the last accepted stage input; never feed a rejected attempt into
    the next attempt because that compounds identity and composition drift.
    """
    min_score = min_score or C.get("qc.min_image_score", DEFAULT_MIN)
    vals = {d: max(1, min(10, int(scores.get(d, 0)))) for d in IMAGE_DIMENSIONS}
    failures = [str(x).strip() for x in (hard_failures or []) if str(x).strip()]
    weakest = min(vals, key=vals.get)
    passed = not failures and all(v >= min_score for v in vals.values())
    return {
        "passed": passed,
        "scores": vals,
        "average": round(sum(vals.values()) / len(vals), 1),
        "weakest": weakest,
        "low": vals[weakest],
        "hard_failures": failures,
        "action": "accept" if passed else "regenerate",
        "min": min_score,
    }


def realism_checklist() -> list[str]:
    """Fast pre-send checklist (Seedance guide + skill packs). Codex ticks these before spend."""
    return [
        "one action per shot", "one camera move per shot", "a lighting line present",
        "identity block separate from styling", "realism markers present (skin texture, no AI smoothing)",
        "no banned words (fast/epic/beautiful)", "<=7 references", "60-100 words",
    ]


if __name__ == "__main__":
    print("pass:", gate({"prompt_clarity": 9, "match_to_reference": 8, "realism_confidence": 9}))
    print("refine:", gate({"prompt_clarity": 7, "match_to_reference": 8, "realism_confidence": 9}))
    print("escalate:", gate({"prompt_clarity": 4, "match_to_reference": 8, "realism_confidence": 9}))
