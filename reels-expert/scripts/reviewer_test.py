"""checklist-1203: send the answer-key Reels to the Reel Inspector (HoleBot agent "Reviewer") through its wake route, then score.

The Reels and their sources are already in the Reviewer's workspace (review-test/rk-NN.mp4, rk-NN.source.mp4; the run list is
review-test/RUN-key50.md, written on the bot server, no answers in it). The expected answers live only here:
state/reel_answer_key_1203.json (Elle's and Vincent's real decisions; never in the bot's folder).

    python3 scripts/reviewer_test.py run [--wait-min 90]   check the route, queue ONE wake, wait for the verdicts, print the score
    python3 scripts/reviewer_test.py send                  only queue the wake (prints the run id)
    python3 scripts/reviewer_test.py score --run <id>      score the stored verdicts of that run (verdict tool path)
    python3 scripts/reviewer_test.py score --file <answers.txt>   score an answers file fetched from review-test/ (before the tool)
Refuses to send when the "reviewer" wake route is not set (Vincent's step: the webhook routine in HoleBot). One wake per run, the
normal wake caps apply; no money (the Reviewer reads on Vincent's Gemini plan through HoleBot)."""
from __future__ import annotations

import argparse
import fcntl
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import reel_inspector as RI  # noqa: E402

KEY = ROOT / "state" / "reel_answer_key_1203.json"
ONEOFF = ROOT / "state" / "wake_oneoff.json"
LOCK = ROOT / "state" / ".review_queue.lock"   # the lock review_queue._oneoff_add takes for this file


def _rows() -> list:
    d = json.loads(KEY.read_text(encoding="utf-8"))
    return d.get("rows", d) if isinstance(d, dict) else d


def route_live() -> tuple[bool, str]:
    import wake_config as WC
    if "reviewer" not in WC.BOTS:
        return False, "core/wake_config.py has no bot 'reviewer'"
    ep = WC.endpoint("reviewer")
    if not ep:
        return False, "no wake route for 'reviewer' yet: Vincent creates the Reviewer's webhook routine in HoleBot, then add-wake-hook + wake_config set"
    if ep.get("enabled") is False:
        return False, "the 'reviewer' wake route is disabled"
    return True, "ok"


def send(run: str) -> str:
    note = (f"Answer-key test {run} (skill reel-review): judge each file in review-test/RUN-key50.md; save with marketing_reel_verdict_save"
            f" (request_id reviewer-{run}-<file>) or write review-test/answers-{run}.txt")
    assert len(note) <= 200, len(note)   # the wake payload limit (core/wake_events: note <= 200 chars)
    task = {"key": f"reviewer-test-{run}", "bot": "reviewer", "ref": f"answer-key-{run}", "account": "", "note": note,
            "added_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "by": "scripts/reviewer_test.py (checklist-1203)"}
    with open(LOCK, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        d = json.loads(ONEOFF.read_text(encoding="utf-8")) if ONEOFF.exists() else {"tasks": []}
        d.setdefault("tasks", [])
        if not any(t.get("key") == task["key"] for t in d["tasks"]):
            d["tasks"].append(task)
            tmp = ONEOFF.with_suffix(".json.rt")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            tmp.replace(ONEOFF)
    return "oneoff:" + task["key"]


def run_answers(run: str) -> dict:
    pre = f"reviewer-{run}-"
    out = {}
    p = RI.STATE / RI.STORE_NAME
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if str(r.get("request_id") or "").startswith(pre):
                out[r["item"]] = r
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="reviewer_test")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("send")
    r = sub.add_parser("run")
    r.add_argument("--wait-min", type=int, default=90)
    s = sub.add_parser("score")
    s.add_argument("--run")
    s.add_argument("--file")
    a = ap.parse_args(argv)
    scored = [k for k in _rows() if k.get("role", "score") == "score"]
    if a.cmd in ("send", "run"):
        ok, why = route_live()
        if not ok:
            print("NOT SENT:", why)
            return 2
        run = datetime.now(timezone.utc).strftime("%m%d%H%M")
        print("run", run, "queued", send(run), "for", len(scored), "Reels")
        if a.cmd == "send":
            return 0
        deadline = time.time() + 60 * a.wait_min
        while time.time() < deadline and len(run_answers(run)) < len(scored):
            time.sleep(60)
        ans = run_answers(run)
        print(f"answers stored: {len(ans)} of {len(scored)}")
    elif a.file:
        rows, errs = RI.parse_answers(Path(a.file).read_text(encoding="utf-8"))
        for e in errs:
            print("refused:", e)
        ans = {x["file"]: x for x in rows}
    else:
        ans = run_answers(a.run or "")
    print(RI.table(RI.score(_rows(), {"inspector": ans})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
