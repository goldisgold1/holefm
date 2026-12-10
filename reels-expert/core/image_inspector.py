"""storycar-1203 part 4: the image Inspector in shadow (Vincent Dec 3 2026: the Reviewer also checks Story and carousel pictures;
shadow first, like Reels). The checklist's PIC_* lines are the rulebook (state/playbooks/reel_checklist.md, one home); the verdicts
go through the same tool and store as Reels (core/reel_inspector.verdict_save, item img:<job>:<image_NN>, kind image).

- pending(): finished Story / carousel image jobs (bridge artifacts job-*-img-*/image_NN.jpg) whose pictures have no Inspector
  verdict yet. The bot server mirrors those files (holefm-sync: Shared/holefm-sync/artifacts/<job>/image_NN.jpg).
- wake_rows(): one row per such job for the Reviewer (event image_review_due), held under R-LAUNCH-HOLD and while the switch
  state/image_inspector.json {"wake": true} is off (default off: shadow wakes start only when switched on).
- answer_key(): Elle's own Story picture decisions in HoleBot Review (state/content_ok.json: approved = PASS, fix = FIX,
  skipped = FAIL, her words kept) as the verdict-level answer key the Inspector is scored on (core/reel_inspector score).
Nothing here posts, blocks or spends.

    python -m core.image_inspector pending | wakes | key [--out FILE]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("II_STATE_DIR") or ROOT / "state")
ARTIFACTS = Path(os.environ.get("II_ARTIFACTS") or "/var/lib/dot-bridge/artifacts")
SWITCH = STATE / "image_inspector.json"
SINCE_DAYS = 14                 # only recent jobs are offered (older pictures were judged by Elle)
PER_WAKE = 40                   # pictures named in one wake (a job above this is split)
_IMG = re.compile(r"^(?:image|slide)_(\d{2})\.(?:jpe?g|png)$", re.I)
JOB_GLOBS = ("job-*-img-*", "job-*-ccopy-*")   # Story picture jobs and carousel copy jobs (core/carousel_sourcing.job_id_for)
HOLD_HOOK = None                # tests: fn() -> hold reason or None
VERDICTS_HOOK = None            # tests: fn() -> {item: verdict row}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def item_id(job: str, image: str) -> str:
    return f"img:{job}:{image}"


def _verdicts() -> dict:
    if VERDICTS_HOOK:
        return VERDICTS_HOOK()
    import reel_inspector as RI
    return RI.stored_answers("inspector", kind="image")


def switch_on() -> bool:
    try:
        return bool(json.loads(SWITCH.read_text(encoding="utf-8")).get("wake"))
    except (OSError, ValueError):
        return False


def launch_hold() -> str | None:
    if HOLD_HOOK:
        return HOLD_HOOK()
    try:
        import wake_dispatch as WD
        return WD.launch_hold()
    except Exception:  # noqa: BLE001
        return "production held until launch (R-LAUNCH-HOLD; the hold could not be read)"


def pending(now: datetime | None = None) -> list[dict]:
    """[{job, images: [image_NN...], items: [img:...]}] for recent image jobs with pictures and no Inspector verdict yet."""
    now = now or _now()
    done = _verdicts()
    out = []
    if not ARTIFACTS.is_dir():
        return out
    for jd in sorted(x for g in JOB_GLOBS for x in ARTIFACTS.glob(g)):
        try:
            if now.timestamp() - jd.stat().st_mtime > SINCE_DAYS * 86400:
                continue
        except OSError:
            continue
        imgs = sorted(f.name.rsplit(".", 1)[0] for f in jd.iterdir() if _IMG.match(f.name))
        todo = [i for i in imgs if item_id(jd.name, i) not in done]
        if todo:
            out.append({"job": jd.name, "images": todo, "items": [item_id(jd.name, i) for i in todo]})
    return out


def wake_rows(now: datetime | None = None) -> list[dict]:
    now = now or _now()
    day = now.date().isoformat()
    rows = []
    for p in pending(now):
        for k in range(0, len(p["images"]), PER_WAKE):
            part = p["images"][k:k + PER_WAKE]
            rows.append({"key": f"imgreview:{p['job']}:{k // PER_WAKE}", "bot": "reviewer", "event": "image_review_due",
                         "kind": "image_review", "ref": p["job"], "account": "Story / carousel pictures", "cluster": "", "due": day,
                         "gone_means": "done",
                         "note": (f"check {len(part)} pictures of {p['job']} ({part[0]}..{part[-1]}): item img:{p['job']}:image_NN")[:200]})
    held = launch_hold() or (None if switch_on() else "image Inspector wakes are off (state/image_inspector.json wake false: shadow not started)")
    if held:
        for r in rows:
            r["held"] = held
    return rows


INSTRUCTION = ("Image check (skill 'reel-review', section Pictures): open each named picture in Shared/holefm-sync/artifacts/<job>/,"
               " judge it on the checklist PIC_* lines and save one verdict per picture with marketing_reel_verdict_save"
               " (item img:<job>:image_NN, second '-'). Then ack." "
               "Enforce CHECKLIST.md v2026-12-09.1 PIC_REAL (Anti-Bot Realism: raw 9:16 iPhone Smart HDR feel, locked model face/body parity, 50/50 Home Base Bedroom / Miami Candid world, zero AI uncanny tells, zero leftover stickers/watermarks).")


def carousel_gate_on() -> bool:
    """storycar-1203: the Inspector replaces the Analyst's US-fit 70+ audit as the finished carousel's QA only when
    state/image_inspector.json carousel_gate is exactly true (default off = shadow: the Analyst audit still gates)."""
    try:
        return json.loads(SWITCH.read_text(encoding="utf-8")).get("carousel_gate") is True
    except (OSError, ValueError):
        return False


def carousel_qa(job_id: str, slide_names: list, ec: str = "EC-1") -> dict | None:
    """The finished carousel's QA from the Inspector's slide verdicts (core/carousel_post reads it in place of the Analyst audit when
    the gate is on). None = gate off (the caller keeps the Analyst audit). Every slide PASS = approved; any FAIL = rejected (drop);
    any FIX = fix (one change asked); a slide with no verdict or UNSURE = awaiting inspector (nothing posts)."""
    if not carousel_gate_on():
        return None
    v = _verdicts()
    names = [str(n).rsplit("/", 1)[-1].rsplit(".", 1)[0] for n in slide_names or []]
    if not names:
        return {ec: "awaiting inspector (no slides)"}
    got = [(v.get(item_id(job_id, n)) or {}).get("verdict") for n in names]
    if "FAIL" in got:
        return {ec: "rejected (inspector)"}
    if "FIX" in got:
        return {ec: "fix (inspector)"}
    if all(g == "PASS" for g in got):
        return {ec: "approved"}
    return {ec: f"awaiting inspector ({sum(1 for g in got if g == 'PASS')} of {len(got)} slides passed)"}


def answer_key(path: Path | None = None) -> list[dict]:
    """Elle's Story picture decisions -> verdict-level key rows {file, decision, lines, words, at}. Lines stay empty: she gave
    words, not checklist lines; the per-line key needs her line labels (a later step)."""
    try:
        d = json.loads((path or STATE / "content_ok.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    m = {"approved": "PASS", "fix": "FIX", "skipped": "FAIL"}
    rows = []
    for k, v in (d.get("items") or {}).items():
        if v.get("kind") != "story" or v.get("state") not in m:
            continue
        rows.append({"file": "img:" + k, "decision": m[v["state"]], "lines": [], "words": str(v.get("note") or "")[:300],
                     "at": v.get("at"), "both": (v.get("both") or [None])[0], "role": "score"})
    return sorted(rows, key=lambda r: str(r["at"] or ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="image_inspector")
    ap.add_argument("cmd", choices=["pending", "wakes", "key"])
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd == "pending":
        out = pending()
    elif a.cmd == "wakes":
        out = wake_rows()
    else:
        out = answer_key()
        if a.out:
            Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
            out = {"rows": len(out), "by_decision": {x: sum(1 for r in out if r["decision"] == x) for x in ("PASS", "FIX", "FAIL")},
                   "written": a.out}
    print(json.dumps(out, indent=1, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
