"""USR part credit (leak L12; Vincent 2026-11-06: "fix all").

A USR repair changes Outfit, Background and Presentation together, so one win can't be credited to one part. usr_evidence
already stores all three per Reel. This weekly pass credits ONE part only when the evidence isolates it:
  - 3+ positive Reels (the usr_evidence library rule: USR strictly above 30%, verified geography, known assets) share the item,
  - from 2+ different stories (source Reels / ECs),
  - and at least one of the OTHER two parts varies across those Reels (so the shared item is the constant).
Credited parts become lesson candidates (state/usr_part_credit.json) that lessons_weekly lists for the COS with the other
Monday lessons; nothing here changes a Test, a package or a rule. Correlation, not proof: language, audio and CTA stay
locked to the source and may also explain a high USR.
Run: python -m core.usr_part_credit [--dry]"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
OUT = STATE / "usr_part_credit.json"
PARTS = ("outfit", "background", "presentation")
MIN_REELS, MIN_STORIES = 3, 2


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _item(el: dict) -> str | None:
    if not isinstance(el, dict) or not el.get("known"):
        return None
    return el.get("item_id") or (str(el.get("value") or "")[:80] or None)


def build() -> dict:
    import usr_evidence as UE
    reels = ((_load(STATE / "usr_library.json", {}) or {}).get("evidence") or {}).get("reels") or {}
    rows = []
    for e in reels.values():
        if not isinstance(e, dict):
            continue
        el = e.get("elements") or {}
        ctx = e.get("context") or {}
        story = ctx.get("ec_id") if ctx.get("ec_id") not in (None, "unknown") else (ctx.get("source_reel") if ctx.get("source_reel") not in (None, "unknown") else e.get("reel_url"))
        elig = UE.eligibility(e)
        rows.append({"reel": e.get("reel_url"), "story": story, "positive": elig["positive"], "usr": elig["usr"],
                     "parts": {p: _item(el.get(p)) for p in PARTS},
                     "labels": {p: str((el.get(p) or {}).get("value") or "")[:90] for p in PARTS}})
    credited, watching = [], []
    for fam in PARTS:
        items = {r["parts"][fam] for r in rows if r["parts"][fam]}
        for it in sorted(items):
            used = [r for r in rows if r["parts"][fam] == it]
            pos = [r for r in used if r["positive"]]
            stories = {r["story"] for r in pos if r["story"]}
            others_vary = any(len({r["parts"][g] for r in pos if r["parts"][g]}) >= 2 for g in PARTS if g != fam)
            avg = round(sum(r["usr"] for r in pos if r["usr"] is not None) / len(pos), 1) if pos else None
            row = {"part": fam, "item": it, "label": next((r["labels"][fam] for r in used if r["labels"][fam]), it),
                   "reels_used": len(used), "positive_reels": len(pos), "stories": len(stories),
                   "others_vary": others_vary, "avg_usr_positive": avg,
                   "positive_share": round(len(pos) / len(used) * 100) if used else None}
            if len(pos) >= MIN_REELS and len(stories) >= MIN_STORIES and others_vary:
                credited.append(row)
            elif pos:
                need = []
                if len(pos) < MIN_REELS:
                    need.append(f"{MIN_REELS - len(pos)} more positive Reel(s)")
                if len(stories) < MIN_STORIES:
                    need.append(f"{MIN_STORIES - len(stories)} more story")
                if not others_vary:
                    need.append("a Reel where the other parts differ")
                watching.append({**row, "needs": need})
    return {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "reels": len(rows),
            "positive": sum(1 for r in rows if r["positive"]),
            "rule": f"credit one part only after {MIN_REELS}+ positive Reels from {MIN_STORIES}+ stories with the other parts varying",
            "credited": credited, "watching": sorted(watching, key=lambda w: -w["positive_reels"])[:20]}


def lessons() -> list[dict]:
    """Lesson rows for lessons_weekly (one per credited part)."""
    d = _load(OUT, {}) or {}
    out = []
    for c in d.get("credited") or []:
        out.append({"key": f"usr-part#{c['part']}#{c['item']}", "test_id": "usr-parts", "cluster": "", "stage": "usr", "account": "",
                    "text": (f"USR part credit: {c['part'].title()} '{c['label']}' was on {c['positive_reels']} positive Reels across "
                             f"{c['stories']} stories while the other parts varied (avg US share {c['avg_usr_positive']}%, "
                             f"{c['positive_share']}% of the Reels that used it). Prefer it in the next USR package; the other parts "
                             "earn no credit from these Reels."),
                    "at": d.get("at") or "", "by": "usr_part_credit", "week": ""})
    return out


def run(dry: bool = False) -> dict:
    d = build()
    if not dry:
        fd, tmp = tempfile.mkstemp(prefix=".usr_part_credit.", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return d


if __name__ == "__main__":
    r = run(dry="--dry" in sys.argv)
    print(json.dumps({k: r[k] for k in ("reels", "positive", "rule")} | {"credited": len(r["credited"]), "watching": r["watching"][:5]},
                     indent=1, ensure_ascii=False))
