#!/usr/bin/env python3
"""Run the commander-approved C5 composite queue with at most three Kie jobs.

The default is a zero-write, zero-provider-call plan.  Paid execution requires
the explicit ``--execute`` switch and still relies on each per-EC runner's
atomic request claim plus the commander's persisted attempt reservation.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RUNNER = ROOT / "scripts" / "run_c5_composite_test.py"


def commander_plan(bundle: Path, args: argparse.Namespace) -> dict:
    command = [
        sys.executable,
        str(ROOT / "scripts" / "c5_first_frame_commander.py"),
        "--bundle", str(bundle),
        "--kie-cap", str(args.workers),
        "--grok-cap", "0",
        "--qa-agents", "3",
        "--dry-run",
        "--compact",
    ]
    if getattr(args, "runtime_manifest", None):
        command += ["--runtime-manifest", str(args.runtime_manifest)]
    if args.deadline_start:
        command += ["--deadline-start", args.deadline_start]
    if args.elapsed_minutes is not None:
        command += ["--elapsed-minutes", str(args.elapsed_minutes)]
    command += [
        "--dispatch-cutoff-minutes", str(args.dispatch_cutoff_minutes),
        "--deadline-minutes", str(args.deadline_minutes),
    ]
    result = subprocess.run(
        command,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout)[-1000:])
    return json.loads(result.stdout)


def queue_items(plan: dict, selected_jobs: set[str], *, initial_only: bool = False) -> list[dict]:
    provider = plan.get("provider_ready") or {}
    rows = list(provider.get("identity_retry") or []) + list(provider.get("new_composite") or [])
    if selected_jobs:
        rows = [row for row in rows if str(row.get("job")) in selected_jobs]
    if initial_only:
        rows = [row for row in rows if row.get("task") == "new_composite"
                and int(((row.get("request_fingerprint_info") or {}).get("request") or {}).get("attempt_ordinal") or 1) == 1]
    return rows


def run_one(bundle: Path, row: dict, timeout_seconds: int,
            runtime_manifest: Path | None = None,
            approved_request_manifest: Path | None = None) -> dict:
    info = row.get("request_fingerprint_info") or {}
    request = info.get("request") or {}
    attempt = int(request.get("attempt_ordinal") or (2 if row.get("task") == "identity_retry" else 1))
    command = [
        sys.executable,
        str(RUNNER),
        "--bundle", str(bundle),
        "--job", str(row["job"]),
        "--attempt", str(attempt),
    ]
    if runtime_manifest:
        command += ["--runtime-manifest", str(runtime_manifest)]
    if approved_request_manifest:
        command += ["--approved-request-manifest", str(approved_request_manifest)]
    result = subprocess.run(
        command,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
    )
    try:
        payload = json.loads(result.stdout)
    except Exception:
        payload = {"stdout": result.stdout[-1000:]}
    payload.update({
        "job": str(row["job"]),
        "task": str(row.get("task") or ""),
        "attempt": attempt,
        "request_fingerprint": str(info.get("fingerprint") or ""),
        "returncode": result.returncode,
    })
    if result.stderr:
        payload["stderr"] = result.stderr[-800:]
    return payload


def execute_rolling(bundle: Path, args: argparse.Namespace, initial_plan: dict,
                    selected_jobs: set[str]) -> dict:
    """Refill only free Kie slots from the newest finish-first commander plan.

    Do not enqueue the whole batch in ThreadPoolExecutor: doing so would put
    untouched ECs ahead of identity retries that become ready during QA.
    The per-EC runner remains the only paid submitter and owns its atomic claim.
    """
    active: dict[concurrent.futures.Future, dict] = {}
    seen_fingerprints: set[str] = set()
    results: list[dict] = []
    plan = initial_plan
    started = time.monotonic()
    poll = max(0.1, float(args.poll_seconds))
    timeout = max(0, int(args.watch_timeout_seconds))
    timed_out = False
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        while True:
            active_jobs = {str(row.get("job")) for row in active.values()}
            for row in queue_items(plan, selected_jobs,
                                   initial_only=bool(getattr(args, "initial_only", False))):
                if len(active) >= args.workers:
                    break
                job = str(row.get("job") or "")
                fingerprint = str((row.get("request_fingerprint_info") or {}).get("fingerprint") or "")
                if not job or not fingerprint or job in active_jobs or fingerprint in seen_fingerprints:
                    continue
                timeout_seconds = max(60, int(args.job_timeout_seconds))
                runtime_manifest = getattr(args, "runtime_manifest", None)
                attestation = getattr(args, "approved_request_manifest", None)
                future = (pool.submit(run_one, bundle, row, timeout_seconds, runtime_manifest, attestation)
                          if runtime_manifest or attestation else pool.submit(run_one, bundle, row, timeout_seconds))
                active[future] = row
                active_jobs.add(job)
                seen_fingerprints.add(fingerprint)
                print(json.dumps({"event": "kie_worker_started", "job": job,
                                  "request_fingerprint": fingerprint}, ensure_ascii=False), flush=True)

            if active:
                done, _pending = concurrent.futures.wait(
                    tuple(active), timeout=poll, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for future in done:
                    row = active.pop(future)
                    job = str(row.get("job"))
                    try:
                        result = future.result()
                    except Exception as exc:
                        result = {
                            "job": job, "returncode": 2,
                            "error": f"queue_worker_failure: {type(exc).__name__}: {exc}"[:800],
                        }
                    results.append(result)
                    print(json.dumps({"event": "kie_job_complete", **result}, ensure_ascii=False), flush=True)
                plan = commander_plan(bundle, args)
                continue

            # A one-shot invocation drains the currently available work. In
            # watch mode, completed outputs may still be under same-pass QA;
            # keep looking for a new retry without holding a provider slot.
            if not args.watch:
                break
            states = [row for row in (plan.get("states") or [])
                      if not selected_jobs or str(row.get("job")) in selected_jobs]
            terminal = {"complete", "human_review", "blocked", "deferred_after_deadline",
                        "deferred_after_cutoff"}
            if states and all(str(row.get("state")) in terminal for row in states):
                break
            if timeout and time.monotonic() - started >= timeout:
                timed_out = True
                break
            time.sleep(poll)
            plan = commander_plan(bundle, args)

    results.sort(key=lambda row: (str(row.get("job") or ""), int(row.get("attempt") or 0)))
    return {
        "status": "rolling_timeout" if timed_out else "rolling_complete",
        "provider_calls": len(results), "provider_concurrency": args.workers,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--runtime-manifest", type=Path,
                        help="Reviewed derived runtime manifest for exact composite inputs")
    parser.add_argument("--approved-request-manifest", type=Path,
                        help="Hash-approved portable request attestation")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--job", action="append", dest="jobs")
    parser.add_argument("--execute", action="store_true", help="Run approved paid Kie calls.")
    parser.add_argument("--initial-only", action="store_true",
                        help="Never schedule a creative retry; only attempt-1 composites")
    parser.add_argument("--deadline-start")
    parser.add_argument("--elapsed-minutes", type=float)
    parser.add_argument("--dispatch-cutoff-minutes", type=float, default=20.0)
    parser.add_argument("--deadline-minutes", type=float, default=30.0)
    parser.add_argument("--job-timeout-seconds", type=int, default=1200)
    parser.add_argument("--watch", action="store_true", help="Keep polling for QA-released retries.")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    parser.add_argument("--watch-timeout-seconds", type=int, default=1800)
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    workers = max(1, min(int(args.workers), 3))
    args.workers = workers
    plan = commander_plan(bundle, args)
    items = queue_items(plan, set(args.jobs or []), initial_only=args.initial_only)
    summary = {
        "schema_version": "c5-kie-composite-queue.v1",
        "mode": "execute" if args.execute else "dry_run",
        "provider": "kie",
        "provider_concurrency": workers,
        "jobs": [
            {
                "job": row.get("job"),
                "task": row.get("task"),
                "request_fingerprint": (row.get("request_fingerprint_info") or {}).get("fingerprint"),
                "attempt": ((row.get("request_fingerprint_info") or {}).get("request") or {}).get("attempt_ordinal"),
            }
            for row in items
        ],
        "initial_ready_provider_calls": len(items),
        "maximum_provider_calls": (
            len(set(args.jobs)) if args.jobs else int((plan.get("summary") or {}).get("jobs") or len(items))
        ) * (1 if args.initial_only else 2),
        "provider_calls": 0,
        "deadline": (plan.get("policy") or {}).get("deadline"),
        "deferred": plan.get("deferred"),
    }
    if not args.execute or (not items and not args.watch):
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    lock_path = bundle / ".kie-composite-queue.lock"
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise SystemExit(f"another Kie composite queue owns {lock_path}") from exc
    with os.fdopen(descriptor, "w", encoding="ascii") as handle:
        handle.write(str(os.getpid()))

    try:
        execution = execute_rolling(bundle, args, plan, set(args.jobs or []))
    finally:
        lock_path.unlink(missing_ok=True)

    print(json.dumps({**summary, **execution}, ensure_ascii=False))
    return 0 if all(row.get("returncode") == 0 for row in execution["results"]) else 2


if __name__ == "__main__":
    raise SystemExit(main())
