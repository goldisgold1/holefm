"""Maker & Finisher Prompt-Learning Loop (Stations 7, 8, 9).

Reads recent Reel rejections (state/reel_verdicts.jsonl + state/review_log.jsonl) AND
Finisher word-drift holds (state/prepub_transcript.json), extracts the top recurring
failure causes + concrete real examples (capped at 10 crisp Do/Don't rules, versioned
v1, v2, ...), and writes:
  - state/maker_lessons.json
  - state/playbooks/maker_lessons.md

Env override: MAKER_LESSONS_STATE_DIR (used by tests; never writes live state in tests).
CLI: python -m core.maker_lessons build | show
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_RULES = 10
TX_MATCH_MIN = 0.90

# Crisp, concrete Do / Don't guidance per normalized failure cause.
_GUIDANCE = {
    "first_frame": (
        "Pick the earliest clean frame of the opening beat where her full face is clearly visible.",
        "Do not pick a frame from a later beat, mid-blink, or with a distorted/occluded face.",
    ),
    "face": (
        "Lock Scarlett's exact face reference across start, middle, and end beats without drifting.",
        "Do not let face proportions, eyes, nose, lips, or chin morph mid-clip.",
    ),
    "hair": (
        "Keep her exact reference hairstyle, colour, and bangs consistent from front and side angles.",
        "Do not change hair length, colour, or lose her signature bangs mid-Reel.",
    ),
    "body": (
        "Keep her natural reference body proportions unchanged throughout every shot.",
        "Do not alter body proportions or use comparative body-change wording in prompts.",
    ),
    "background": (
        "Keep the scene geometry, walls, props, and lighting steady across the entire clip.",
        "Do not allow melting walls, warped limbs/props, or sudden background jumps.",
    ),
    "source": (
        "Follow the source Reel's exact beat timing, speakers, and story structure.",
        "Do not drop speakers, rearrange beats, or invent a different scene from the source.",
    ),
    "audio": (
        "Preserve the original source audio timing and spoken cadence cleanly.",
        "Do not replace original dialogue with off-timing regenerated AI voice.",
    ),
    "captions": (
        "Keep the generated video frame completely clean with zero baked-in text or watermarks.",
        "Do not generate double captions, garbled text overlays, or watermarks.",
    ),
    "word_drift": (
        "Match the source Reel's exact spoken words (>=90% transcript similarity) with no substitutions.",
        "Do not let the finisher or render drop, swap, or mangle spoken words from the source.",
    ),
    "speech_missing": (
        "Verify audible, clear spoken dialogue matching the source track before passing to Finisher.",
        "Do not output muted, garbled, or speech-missing renders when the source has dialogue.",
    ),
    "clothes": (
        "Match the planned outfit and action clothing consistently across all beats.",
        "Do not let outfit colours, cuts, or accessories morph between frames.",
    ),
    "hands": (
        "Keep hand gestures simple and well-framed so fingers stay natural.",
        "Do not prompt complex overlapping hand-near-face poses that cause extra fingers.",
    ),
    "motion": (
        "Keep camera and body motion smooth and matched to the source pacing.",
        "Do not introduce jerky cuts, teleporting limbs, or unnatural slow-motion drift.",
    ),
}


def _state_dir(state_dir: Path | str | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir)
    env = os.environ.get("MAKER_LESSONS_STATE_DIR")
    return Path(env) if env else ROOT / "state"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    out.append(obj)
            except ValueError:
                continue
    except OSError:
        return []
    return out


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _norm_cause(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")
    if not s or s == "other":
        return "other"
    aliases = {
        "firstframe": "first_frame",
        "start_frame": "first_frame",
        "bg": "background",
        "caption": "captions",
        "text": "captions",
        "subtitle": "captions",
        "subtitles": "captions",
        "drift": "word_drift",
        "transcript_drift": "word_drift",
        "missing_speech": "speech_missing",
        "voice": "audio",
        "outfit": "clothes",
    }
    return aliases.get(s, s)


def _guidance_for(cause: str) -> tuple[str, str]:
    if cause in _GUIDANCE:
        return _GUIDANCE[cause]
    label = cause.replace("_", " ")
    return (
        f"Check and verify {label} against the source Reel before submitting.",
        f"Do not submit renders with recurring {label} defects.",
    )


def _trim(text: str, limit: int = 160) -> str:
    s = re.sub(r"\s+", " ", str(text or "").strip())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _next_version(prev: dict | None, new_rules: list[dict]) -> str:
    if not isinstance(prev, dict) or not prev.get("version"):
        return "v1"
    prev_v = str(prev.get("version"))
    m = re.match(r"^v(\d+)$", prev_v)
    n = int(m.group(1)) if m else 1
    prev_sig = [(r.get("cause"), r.get("do"), r.get("dont")) for r in (prev.get("rules") or [])]
    new_sig = [(r.get("cause"), r.get("do"), r.get("dont")) for r in new_rules]
    if prev_sig == new_sig:
        return f"v{n}"
    return f"v{n + 1}"


def build(state_dir: Path | str | None = None, *, limit: int = MAX_RULES) -> dict:
    """Aggregate rejections + word-drift holds into versioned maker_lessons.json & .md."""
    sd = _state_dir(state_dir)
    causes: dict[str, dict] = defaultdict(lambda: {"count": 0, "sources": set(), "examples": []})

    # 1. Reviewer / Inspector verdicts (state/reel_verdicts.jsonl)
    verdicts = _read_jsonl(sd / "reel_verdicts.jsonl")
    v_pass = v_fail = 0
    for r in verdicts:
        v = str(r.get("verdict") or "").upper()
        if v == "PASS":
            v_pass += 1
        elif v == "FAIL":
            v_fail += 1
            lines = r.get("lines") or ["other"]
            if isinstance(lines, str):
                lines = [lines]
            ex = _trim(f"{r.get('item') or 'reel'}: {r.get('saw') or ''}")
            for ln in lines:
                c = _norm_cause(ln)
                causes[c]["count"] += 1
                causes[c]["sources"].add("reel_verdicts")
                if ex and len(causes[c]["examples"]) < 3:
                    causes[c]["examples"].append(ex)

    # 2. Human review log (state/review_log.jsonl) — Reels only (exclude story_* / bonus_*)
    reviews = _read_jsonl(sd / "review_log.jsonl")
    r_approve = r_reject = 0
    for r in reviews:
        act = str(r.get("action") or "").lower()
        if act == "approve":
            r_approve += 1
        elif act in ("reject", "sendback", "remake_reject"):
            r_reject += 1
            reasons = r.get("reasons") or ["other"]
            if isinstance(reasons, str):
                reasons = [reasons]
            labels = r.get("reason_labels") or []
            note = str(r.get("note") or "").strip()
            ref = r.get("ec_id") or r.get("rv_id") or "reel"
            detail = note or (", ".join(str(x) for x in labels) if labels else act)
            ex = _trim(f"{ref} ({act}): {detail}")
            for rs in reasons:
                c = _norm_cause(rs)
                causes[c]["count"] += 1
                causes[c]["sources"].add("review_log")
                if ex and len(causes[c]["examples"]) < 3:
                    causes[c]["examples"].append(ex)

    # 3. Finisher word-drift holds (state/prepub_transcript.json)
    prepub = _read_json(sd / "prepub_transcript.json", {}) or {}
    by_out = prepub.get("by_output") or {}
    tx_total = tx_bad = 0
    for out_key, row in (by_out.items() if isinstance(by_out, dict) else []):
        if not isinstance(row, dict):
            continue
        tx_total += 1
        verdict = str(row.get("verdict") or "").lower()
        sim = row.get("similarity")
        try:
            sim_f = float(sim) if sim is not None else None
        except (TypeError, ValueError):
            sim_f = None
        is_bad = verdict in ("drift", "speech_missing", "fail", "hold") or (sim_f is not None and sim_f < TX_MATCH_MIN)
        if is_bad:
            tx_bad += 1
            c = "speech_missing" if verdict == "speech_missing" else "word_drift"
            ec = row.get("ec_id") or Path(str(out_key)).name
            chg = ""
            changes = row.get("changes") or []
            if isinstance(changes, list) and changes and isinstance(changes[0], dict):
                c0 = changes[0]
                if c0.get("src") or c0.get("rv"):
                    chg = f" ('{c0.get('src', '')}' -> '{c0.get('rv', '')}')"
            sim_s = f"sim={sim_f:.2f}" if sim_f is not None else verdict
            ex = _trim(f"{ec} ({sim_s}){chg}")
            causes[c]["count"] += 1
            causes[c]["sources"].add("prepub_transcript")
            if ex and len(causes[c]["examples"]) < 3:
                causes[c]["examples"].append(ex)

    # Sort causes by frequency desc, then name asc; cap at limit (default 10)
    ranked = sorted(causes.items(), key=lambda kv: (-kv[1]["count"], kv[0]))[: max(1, int(limit))]
    rules = []
    for idx, (cause, info) in enumerate(ranked, 1):
        do_txt, dont_txt = _guidance_for(cause)
        rules.append({
            "rank": idx,
            "cause": cause,
            "count": info["count"],
            "sources": sorted(info["sources"]),
            "do": do_txt,
            "dont": dont_txt,
            "example": info["examples"][0] if info["examples"] else f"Recurring {cause.replace('_', ' ')} failure.",
        })

    # KPIs (None when denominator == 0)
    total_decided = v_pass + v_fail + r_approve + r_reject
    first_try_pass_rate = round((v_pass + r_approve) / total_decided, 3) if total_decided else None
    redo_rate = round((v_fail + r_reject) / total_decided, 3) if total_decided else None
    word_drift_rate = round(tx_bad / tx_total, 3) if tx_total else None

    json_path = sd / "maker_lessons.json"
    prev = _read_json(json_path, None)
    version = _next_version(prev, rules)
    updated_at = _now()

    doc = {
        "schema": 1,
        "version": version,
        "updated_at": updated_at,
        "first_try_pass_rate": first_try_pass_rate,
        "redo_rate": redo_rate,
        "word_drift_rate": word_drift_rate,
        "counts": {
            "verdicts_pass": v_pass,
            "verdicts_fail": v_fail,
            "review_approve": r_approve,
            "review_reject_or_redo": r_reject,
            "transcript_checked": tx_total,
            "transcript_drift_or_missing": tx_bad,
        },
        "rules": rules,
    }
    _atomic_write_text(json_path, json.dumps(doc, indent=2) + "\n")

    md_lines = [
        f"# Maker & Finisher Lessons ({version})",
        "",
        f"- `version`: {version}",
        f"- `updated_at`: {updated_at}",
        f"- `first_try_pass_rate`: {first_try_pass_rate} (n={total_decided})",
        f"- `redo_rate`: {redo_rate} (n={total_decided})",
        f"- `word_drift_rate`: {word_drift_rate} (n={tx_total})",
        "",
        "Read before writing any first-frame or video prompt. Tag every run with `lessons_version`.",
        "",
    ]
    if not rules:
        md_lines.append("_No recurring failures recorded yet._")
    else:
        for r in rules:
            md_lines.append(f"## {r['rank']}. {r['cause'].replace('_', ' ').title()} (n={r['count']})")
            md_lines.append(f"- **Do:** {r['do']}")
            md_lines.append(f"- **Don't:** {r['dont']}")
            md_lines.append(f"- **Example:** {r['example']}")
            md_lines.append("")
    _atomic_write_text(sd / "playbooks" / "maker_lessons.md", "\n".join(md_lines).rstrip() + "\n")
    return doc


def load(state_dir: Path | str | None = None) -> dict:
    return _read_json(_state_dir(state_dir) / "maker_lessons.json", {}) or {}


def current_version(state_dir: Path | str | None = None) -> str | None:
    v = load(state_dir).get("version")
    return str(v) if v else None


def main(argv=None) -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="core.maker_lessons")
    ap.add_argument("cmd", nargs="?", default="show", choices=("build", "show"))
    args = ap.parse_args(argv)
    doc = build() if args.cmd == "build" else load()
    print(json.dumps(doc, indent=2))


if __name__ == "__main__":
    main()
