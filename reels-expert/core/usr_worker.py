"""Opt-in VPS collector. Nothing starts from dashboard import or daily logger."""
from __future__ import annotations
import argparse
import time
from pathlib import Path
from . import usr_workflow as U


def collect(job):
    from . import reel_insights_collector as I
    result = I.collect_profile(job["profile_id"], urls=[job["reel_url"]])
    rows = result.get("reels") or result.get("results") or []
    if not rows:
        raise ValueError("collector returned no per-Reel measurement")
    return rows[0].get("instagram_insights") or rows[0]


def tick(collector=collect, now=None):
    results = []
    # One process owns the browser; duplicate workers fail rather than double-collect.
    for job in U.due_jobs(now):
        # A preceding job may pause this account during the same tick.
        if job["profile_id"] in U.read()["paused"]:
            continue
        try:
            measurement = collector(job)
        except Exception as exc:
            measurement = {"status": "ERROR", "captured_at": U.stamp(), "error_type": type(exc).__name__}
        results.append(U.snapshot(job["id"], measurement))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enabled", action="store_true", help="Explicitly enable live Insights collection")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not args.enabled:
        parser.error("worker is disabled; --enabled requires an authorized VPS runtime")
    lock = U.STORE.with_name("usr_worker.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a+b") as handle:
        handle.seek(0); handle.write(b"0"); handle.flush(); handle.seek(0)
        if __import__("os").name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            tick()
            if args.once:
                break
            time.sleep(60)


if __name__ == "__main__":
    main()
