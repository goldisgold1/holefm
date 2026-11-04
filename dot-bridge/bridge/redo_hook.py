"""Claude Code PostToolUse hook for bridge jobs (owner 2026-10-22: "make pending redos show up in every tool reply so a
running job sees them within seconds and stops working on a rejected frame"). After any tool call it asks the bridge for
this job's gate decisions (at most every 10 s); a redo the job has not been told about yet is added to that tool reply.
Decisions that already existed when the job started are not repeated (the job reads them with gate_status).
Never blocks or fails the tool call: any problem -> no output."""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server"); ap.add_argument("--token-file"); ap.add_argument("--job", required=True)
    ap.add_argument("--gates-file", help="tests: read decisions from this JSON file instead of the bridge")
    ap.add_argument("--every", type=float, default=10)
    a = ap.parse_args()
    try:
        hook = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        hook = {}
    state_file = Path(hook.get("cwd") or ".") / ".redo-hook.json"
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {"seen": [], "init": False, "at": 0}
    if time.time() - float(state.get("at") or 0) < a.every:
        return
    state["at"] = time.time()
    try:
        if a.gates_file:
            data = json.loads(Path(a.gates_file).read_text())
        else:
            token = Path(a.token_file).read_text().strip()
            req = urllib.request.Request(f"{a.server}/bridge/api/pc/gates/{a.job}", headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read())
    except Exception:
        state_file.write_text(json.dumps(state)); return
    rows = (data.get("gates") or data.get("decisions")) if isinstance(data, dict) else data
    rows = [r for r in rows or [] if isinstance(r, dict) and r.get("decision") == "redo"]
    key = lambda r: f"{r.get('ec_id')}|{r.get('gate')}|{r.get('ts')}"
    if not state.get("init"):
        state.update(init=True, seen=[key(r) for r in rows])
        state_file.write_text(json.dumps(state)); return
    new = [r for r in rows if key(r) not in state["seen"]]
    state["seen"] += [key(r) for r in new]
    state_file.write_text(json.dumps(state))
    if not new:
        return
    lines = [f"- {r.get('ec_id')} · gate {r.get('gate')} · by {r.get('by')}: {r.get('note') or ''}" for r in new]
    text = ("NEW GATE DECISION (just now, from the owner/dot): REDO\n" + "\n".join(lines) +
            "\nAct on it now: stop spending on later steps of that Reel that are built on the rejected output (cancel or "
            "ignore its in-flight generations), redo that gate following the note, report it with report_stage, then continue. "
            "Other Reels carry on as they are.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))


if __name__ == "__main__":
    main()
