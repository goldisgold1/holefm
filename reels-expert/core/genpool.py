"""
Concurrent generation pool (core/genpool.py) — the lane-aware scheduler that lets many reels generate
AT ONCE, respecting each lane's real-world concurrency cap:

  seedance_api : parallel API calls (WaveSpeed)                     — cap ~5
  faceswap_api : parallel GPT image-edit API calls                 — cap 3
  gpt_web      : optional browser fallback                         — cap 3
  kling_web    : parallel Kling web tabs (video-gen / multi-shot)  — cap 2-3
  kling_mc     : Kling Motion Control (Hole AI runs its own 2-lane pool) — cap 2

Lanes run in PARALLEL with each other; WITHIN a lane, work is capped at that lane's slot count. So a
batch of 12 reels can fan across the image, Seedance, and Kling lanes at their configured caps.

`run_batch(jobs, executor)` — jobs each carry a `lane`; `executor(job)->result` is the per-job worker
(WaveSpeed call, or a browser-tab driver / Hole AI dispatch). Returns results as they complete. Pure
scheduling — the executor decides HOW a lane's job is actually run.
"""
from __future__ import annotations
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

DEFAULT_CAPS = {"seedance_api": 5, "gpt_web": 3, "kling_web": 3, "kling_mc": 2, "faceswap_api": 3}


def _noop(_m):
    pass


def caps() -> dict:
    c = dict(DEFAULT_CAPS)
    c.update({k: v for k, v in (C.get("concurrency", {}) or {}).items() if isinstance(v, int)})
    return c


def lane_cap(lane: str) -> int:
    return max(1, caps().get(lane, 1))


def _safe(executor, job, log):
    lane = job.get("lane", "seedance_api")
    t0 = time.time()
    try:
        res = executor(job)
        return {"job": job, "lane": lane, "ok": True, "result": res, "secs": round(time.time() - t0, 1)}
    except Exception as e:
        return {"job": job, "lane": lane, "ok": False, "error": str(e)[:200], "secs": round(time.time() - t0, 1)}


def run_batch(jobs: list[dict], executor, log=_noop) -> list[dict]:
    """Run `jobs` concurrently, capped per lane. Each job must have a `lane`; `executor(job)` runs it.
    Returns a result dict per job (in completion order)."""
    by_lane: dict[str, list] = defaultdict(list)
    for j in jobs:
        by_lane[j.get("lane", "seedance_api")].append(j)
    cp = caps()
    log(f"gen pool: {len(jobs)} jobs across {len(by_lane)} lane(s) "
        + " · ".join(f"{ln}×{min(len(js), cp.get(ln, 1))}" for ln, js in by_lane.items()))

    pools, futures = {}, {}
    for lane, ljobs in by_lane.items():
        pool = ThreadPoolExecutor(max_workers=lane_cap(lane), thread_name_prefix=f"gen-{lane}")
        pools[lane] = pool
        for j in ljobs:
            futures[pool.submit(_safe, executor, j, log)] = j

    results = []
    for fut in as_completed(futures):
        r = fut.result()
        results.append(r)
        tag = "✓" if r["ok"] else "✗"
        log(f"  {tag} [{r['lane']}] {r['job'].get('id', '?')} ({r['secs']}s)" + ("" if r["ok"] else f" — {r['error']}"))
    for p in pools.values():
        p.shutdown(wait=True)
    ok = sum(1 for r in results if r["ok"])
    log(f"gen pool done: {ok}/{len(results)} ok")
    return results


def plan_batch(jobs: list[dict]) -> dict:
    """Preview: how a batch schedules (waves per lane), without running. Wall-clock ≈ ceil(n/cap) waves."""
    by_lane: dict[str, int] = defaultdict(int)
    for j in jobs:
        by_lane[j.get("lane", "seedance_api")] += 1
    return {"total": len(jobs),
            "lanes": {ln: {"jobs": n, "cap": lane_cap(ln), "waves": -(-n // lane_cap(ln))}
                      for ln, n in by_lane.items()}}


if __name__ == "__main__":
    import random  # noqa (illustrative only; not in the runtime path)
    demo = ([{"id": f"sd{i}", "lane": "seedance_api"} for i in range(8)]
            + [{"id": f"gpt{i}", "lane": "gpt_web"} for i in range(5)]
            + [{"id": f"kw{i}", "lane": "kling_web"} for i in range(4)])
    print("plan:", plan_batch(demo))
