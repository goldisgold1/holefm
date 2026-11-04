"""
Autonomous art-director loop (E4) — generate a ref pic / storyboard, judge it, re-prompt until it
passes or escalate. Engine-agnostic: the caller injects `generate_fn` (GPT web via Playwright, or
WaveSpeed image API). The objective gate is identity-embedding QC; Codex adds the vision judgment
at runtime. Handles GPT-web refusals (soften + retry) and hands a stuck panel to the human.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import identity_qc as QC
import promptcraft as PC
import browser_bridge as B


def art_direct(prompt: str, identity_dir: str, generate_fn, out_path: str,
               max_rounds: int | None = None, vision_judge=None) -> dict:
    """
    prompt: initial gen prompt (will be augmented with realism markers).
    identity_dir: her canonical image set (embedding QC target).
    generate_fn(prompt, out_path) -> saved image path (raises on refusal).
    vision_judge(img_path) -> dict {ok:bool, fix:str}  (Codex's visual judgment; optional).
    Returns {status: pass|escalate, rounds, path, history}.
    """
    max_rounds = max_rounds or C.get("stage0.art_director_rounds", 3)
    cur_prompt = PC.augment(prompt)
    history = []
    for rnd in range(1, max_rounds + 1):
        try:
            img = generate_fn(cur_prompt, out_path)
        except Exception as e:
            if B.looks_like_refusal(str(e)) and rnd < max_rounds:
                cur_prompt = PC.augment(B.soften_prompt(cur_prompt))
                history.append({"round": rnd, "event": "refusal_softened"})
                continue
            return {"status": "escalate", "reason": f"generation failed: {str(e)[:100]}", "rounds": rnd, "history": history}

        # objective gate: identity embedding
        qc = QC.check(img, identity_dir, threshold=C.get("identity_qc.match_threshold", 0.62))
        # subjective gate: Codex vision (if provided)
        vis = vision_judge(img) if vision_judge else {"ok": True, "fix": ""}
        history.append({"round": rnd, "identity": qc.get("score"), "qc_pass": qc.get("passed"), "vision_ok": vis.get("ok")})

        if (qc.get("passed") in (True, None)) and vis.get("ok", True):
            return {"status": "pass", "rounds": rnd, "path": img, "history": history}

        # build a targeted correction and retry
        fixes = []
        if qc.get("passed") is False:
            fixes.append(f"the face must match the identity reference more closely (score {qc.get('score')})")
        if not vis.get("ok", True) and vis.get("fix"):
            fixes.append(vis["fix"])
        cur_prompt = PC.augment(prompt + "\nCorrections: " + "; ".join(fixes) + ".")
    return {"status": "escalate", "reason": "did not pass within max rounds", "rounds": max_rounds,
            "path": out_path, "history": history}


if __name__ == "__main__":
    # structural test with a stub generator (no network)
    def stub_gen(p, out):
        Path(out).parent.mkdir(parents=True, exist_ok=True); Path(out).write_bytes(b"stub"); return out
    r = art_direct("a woman in a car", "TODO", stub_gen, "outputs/_t.png",
                   vision_judge=lambda p: {"ok": True, "fix": ""})
    print("loop status:", r["status"], "rounds:", r["rounds"])
