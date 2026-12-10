"""Dashboard jobs Dot queues through the connector (owner 2026-10-20: "the MCP must cover all areas").

The connector's write worker may not call providers or delete files outside the Marketing state (by design), so the actions
that need that are queued here (state/mcp_jobs.json) and run on the dashboard host by the reels-mcp-jobs timer (every minute):
- zernio_candidates {profile_id, days}: the account's Zernio Reels (the Tests page "Assign Reels" picker); result kept on the job.
- zernio_assign {test_id, profile_id, post_ids}: add those Reels to the test's read (reel_schedule.assign_posts).
- zernio_sync {test_id}: refresh the Zernio numbers of the test's Reels (reel_schedule.sync_from_zernio).
- media_cleanup_apply {report_id}: delete the files of the Storage list the owner saw (media_cleanup.apply).
- reel_edit {rv_id, ec_id, actor, keep|crop|text} (F14, v271): a bot's cut / crop / zoom of one Reel in Review
  (reel_edit.bot_edit, rendered here inline; the connector tool marketing_reel_edit queues it, marketing_reel_edit_status reads it).
One job per request_id; a job runs once (failed jobs are never retried by themselves)."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "mcp_jobs.json"
KINDS = {"zernio_candidates", "zernio_assign", "zernio_sync", "media_cleanup_apply", "reel_edit"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("jobs", [])
    return d


def _write(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    d["jobs"] = d["jobs"][-300:]
    fd, tmp = tempfile.mkstemp(dir=STATE.parent, prefix=".mcp_jobs.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, default=str)
    os.replace(tmp, STATE)


def enqueue(kind: str, args: dict, *, request_id: str, by: str, reason: str = "") -> dict:
    if kind not in KINDS:
        raise ValueError("kind must be one of " + ", ".join(sorted(KINDS)))
    if not re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", str(request_id or "")):
        raise ValueError("request_id must be 6-120 letters, digits or : _ . -")
    args = dict(args or {})
    need = {"zernio_candidates": ["profile_id"], "zernio_assign": ["test_id", "post_ids"], "zernio_sync": ["test_id"],
            "media_cleanup_apply": ["report_id"], "reel_edit": ["rv_id", "ec_id", "actor"]}[kind]
    missing = [k for k in need if not args.get(k)]
    if missing:
        raise ValueError(f"{kind} needs " + ", ".join(missing))
    if kind == "reel_edit":   # F14 (v271): a bot edits under its own name, and says what to change
        if not re.fullmatch(r"bot:[a-z][a-z0-9_.-]{1,40}", str(args["actor"])):
            raise ValueError("reel_edit needs actor bot:<name>: a bot never edits under a person's name")
        if not (args.get("keep") or args.get("crop") or str(args.get("text") or "").strip()):
            raise ValueError("reel_edit needs keep / crop, or text in plain words")
        import reel_edit as RE
        held = RE.bot_hold()
        if held:
            raise ValueError(held)
    d = _read()
    prior = next((j for j in d["jobs"] if j.get("request_id") == request_id), None)
    if prior:
        if (prior.get("kind"), prior.get("args")) != (kind, args):
            raise ValueError("this request_id was already used for a different job")
        return {**prior, "replayed": True}
    job = {"request_id": request_id, "kind": kind, "args": args, "by": str(by)[:80], "reason": str(reason)[:300],
           "at": _now(), "status": "queued"}
    d["jobs"].append(job)
    _write(d)
    return {**job, "replayed": False}


def _run(job: dict):
    k, a = job["kind"], job["args"]
    if k == "zernio_candidates":
        import zernio_insights as Z
        r = Z.test_candidates(a["profile_id"], int(a.get("days") or 90), fresh=True)
        keep = ("id", "post_id", "late_post_id", "reel_url", "caption", "published_at", "views", "reach", "thumbnail_url")
        return {**{x: r.get(x) for x in ("profile_id", "account_id", "handle", "days", "fetched_at")},
                "posts": [{x: p.get(x) for x in keep if p.get(x) is not None} for p in (r.get("posts") or [])][:200]}
    if k == "zernio_assign":
        import reel_schedule as RS
        return RS.assign_posts(a["test_id"], a.get("profile_id") or "", list(a["post_ids"])[:60])
    if k == "zernio_sync":
        import reel_schedule as RS
        return RS.sync_from_zernio(a["test_id"])
    if k == "media_cleanup_apply":
        import media_cleanup as MC
        return MC.apply(a["report_id"])
    if k == "reel_edit":   # F14 (v271): rendered inline (this is a oneshot unit: a detached render would be killed when it exits)
        import reel_edit as RE
        spec = {"keep": a.get("keep"), "crop": a.get("crop")} if (a.get("keep") or a.get("crop")) else None
        r = RE.bot_edit(a["actor"], a["rv_id"], a["ec_id"], spec=spec, text=a.get("text") or "", spawn=RE.run, ai_spawn=RE.ai_run)
        if not r.get("ok"):
            raise ValueError(r.get("error") or "the editor refused this")
        return r
    raise ValueError("unknown job")


def run_queue(limit: int = 10) -> list[dict]:
    out = []
    for job in [j for j in _read()["jobs"] if j.get("status") == "queued"][:limit]:
        d = _read()
        row = next(j for j in d["jobs"] if j["request_id"] == job["request_id"])
        row.update(status="running", started_at=_now())
        _write(d)
        try:
            result, status, err = _run(row), "done", None
        except Exception as exc:  # reported, never retried by itself
            result, status, err = None, "failed", str(exc)[:400]
        d = _read()
        row = next(j for j in d["jobs"] if j["request_id"] == job["request_id"])
        row.update(status=status, result=json.loads(json.dumps(result, default=str)) if result is not None else None,
                   error=err, finished_at=_now())
        _write(d)
        out.append({"request_id": row["request_id"], "kind": row["kind"], "status": status, "error": err})
    return out


def recent(limit: int = 20, request_id: str = "") -> list[dict]:
    jobs = _read()["jobs"]
    if request_id:
        return [j for j in jobs if j.get("request_id") == request_id]
    return jobs[-limit:]


if __name__ == "__main__":
    r = run_queue()
    print(json.dumps(r) if r else "queue empty")
