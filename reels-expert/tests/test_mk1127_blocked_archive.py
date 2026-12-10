"""mk1127 fix 3 (Vincent 2026-11-27 "Yes, fix all"): bridge jobs blocked 72 h+ are archived through the bridge's own archive API
(POST /bridge/api/jobs/<id>/archive, the same call as the connector's bridge_archive_job). Stub jobs, stub poster, stub clock, temp log.
 A1 dry: lists only blocked jobs blocked 72 h+ that are not archived yet, posts nothing, writes no log
 A2 live: posts each one once with a "by" naming the cleanup and the job's own block reason; logs job, reason, result
 A3 cap: at most `cap` per run (default 50)
 A4 idempotent: jobs already archived are skipped; a second run posts nothing
 A5 a refused archive (409) is logged as refused and does not stop the run
Usage: python3 tests/test_mk1127_blocked_archive.py [core_dir]
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


import production_autorelease as AR  # noqa: E402

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
H = 3600


def job(jid, state="blocked", age_h=100.0, archived=None, reason="claude_blocked", details="# BLOCKED\nno source file"):
    t = NOW.timestamp() - age_h * H
    return {"job_id": jid, "state": state, "created_at": t - H, "updated_at": t, "archived_at": archived,
            "result": json.dumps({"reason": reason, "details": details})}


JOBS = [job("j-old-1"), job("j-old-2", reason="budget", details="Reason: budget"), job("j-new", age_h=10),
        job("j-done", state="completed"), job("j-arch", archived=NOW.timestamp() - 5 * H), job("j-refused")]
LOG = Path(tempfile.mkdtemp(prefix="mk1127a-")) / "bridge_archive_log.jsonl"
POSTS = []


def post(jid, by):
    POSTS.append((jid, by))
    if jid == "j-refused":
        return 409, {"error": "job is running"}
    for j in JOBS:
        if j["job_id"] == jid:
            j["archived_at"] = NOW.timestamp()
    return 200, {"job_id": jid, "archived_at": NOW.timestamp()}


fn = getattr(AR, "archive_blocked", None)
check("A0 archive_blocked exists", callable(fn))
if callable(fn):
    r = fn(dry=True, now=NOW, jobs=lambda: [dict(j) for j in JOBS], post=post, log=LOG)
    ids = sorted(x["job_id"] for x in r["would_archive"])
    check("A1 dry lists the 3 blocked 72 h+ jobs only", ids == ["j-old-1", "j-old-2", "j-refused"], ids)
    check("A1 dry posts nothing and writes no log", not POSTS and not LOG.exists(), (POSTS, LOG.exists()))
    check("A1 dry carries each job's own reason", any("budget" in x["reason"] for x in r["would_archive"]), r["would_archive"])

    r = fn(dry=False, now=NOW, jobs=lambda: [dict(j) for j in JOBS], post=post, log=LOG, cap=2)
    check("A3 cap 2 -> 2 posts", len(POSTS) == 2, POSTS)
    r = fn(dry=False, now=NOW, jobs=lambda: [dict(j) for j in JOBS], post=post, log=LOG)
    posted = [p[0] for p in POSTS]
    check("A2 each old blocked job posted exactly once", sorted(posted) == ["j-old-1", "j-old-2", "j-refused"], posted)
    check("A2 'by' names the cleanup and the reason", all("blocked 72 h+" in p[1] for p in POSTS)
          and any("budget" in p[1] for p in POSTS), POSTS)
    rows = [json.loads(x) for x in LOG.read_text().splitlines()]
    check("A2 log has job, reason, result", all({"job_id", "reason", "result", "at"} <= set(x) for x in rows) and len(rows) == 3, rows)
    check("A5 409 logged as refused, run went on", any(x["job_id"] == "j-refused" and x["result"] == "refused" for x in rows), rows)
    n = len(POSTS)
    r = fn(dry=False, now=NOW, jobs=lambda: [dict(j) for j in JOBS if j["job_id"] != "j-refused"], post=post, log=LOG)
    check("A4 second run posts nothing", len(POSTS) == n and not r["archived"], (POSTS[n:], r))

print(f"\n{len(fails)} failed" if fails else "\nALL OK")
sys.exit(1 if fails else 0)
