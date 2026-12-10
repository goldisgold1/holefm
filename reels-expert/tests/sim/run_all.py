"""Whole-machine simulator (builder SIM, Nov 29): run every scenario on a throwaway copy, print one line each.

  .venv/bin/python tests/sim/run_all.py [--scenario ID[,ID]] [--group A] [--seed N] [--days N] [--seeds N] [--out DIR] [--keep]

Exit code 0 only when every scenario passes. A PASS means: the machine's real code, run on fakes in a sandbox, did what the scenario
expects and every invariant held after every step. It is not a real run (no real posts, phones, bots or money)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="")
    ap.add_argument("--group", default="")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--out", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--timeout", type=int, default=150)
    ap.add_argument("--jobs", type=int, default=1, help="run the scenarios in N separate processes (each its own sandbox)")
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    if a.jobs > 1:
        return parallel(a, argv if argv is not None else sys.argv[1:])
    work = Path(tempfile.mkdtemp(prefix="holesim-"))
    import harness
    import scenarios
    import guard
    runner = harness.Runner(work)
    man = runner.man
    opts = {"seed": a.seed, "days": a.days, "seeds": a.seeds}
    todo = scenarios.select(a.scenario, a.group, opts)
    print(f"sandbox {runner.root} | code files {len(man['code'])} | warm modules {len(runner.warm_list)} | {len(todo)} scenarios", flush=True)
    results = []
    for sc in todo:
        r = runner.run(sc, opts, timeout_s=sc.get("timeout", a.timeout))
        results.append(r)
        print(f"{r['status']:4} {r['id']:<34} {r.get('seconds', 0):>6}s  {r.get('reason', '')[:900]}", flush=True)
    n_pass = sum(1 for r in results if r["status"] == "PASS")
    total = time.monotonic() - t0
    summary = {"scenarios": len(results), "pass": n_pass, "fail": len(results) - n_pass, "seconds": round(total, 1),
               "invariants": scenarios.INVARIANTS, "not_simulable": scenarios.NOT_SIMULABLE,
               "code_copied": len(man["code"]), "code_unreadable_as_admin": man.get("code_unreadable"),
               "state_copied": len(man["state"]), "state_left_out": {k: (len(v) if isinstance(v, list) else v) for k, v in man["state_left_out"].items()}}
    print(f"\n{n_pass}/{len(results)} PASS, {len(results) - n_pass} FAIL, {total:.1f} s", flush=True)
    guard.off()
    summary["redirected_outside_paths"] = len(__import__("machine").REDIRECTED)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, default=str))
        with open(out / "results.txt", "w") as fh:
            for r in results:
                fh.write(f"{r['status']:4} {r['id']:<34} {r.get('reason', '')}\n")
            fh.write(f"\n{n_pass}/{len(results)} PASS, {len(results) - n_pass} FAIL, {total:.1f} s\n")
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print("kept:", work)
    return 0 if n_pass == len(results) else 1


def parallel(a, argv) -> int:
    """Split the scenarios over N child runs of this script (separate sandboxes), then merge their results. Runs before any guard."""
    import subprocess
    import scenarios
    t0 = time.monotonic()
    opts = {"seed": a.seed, "days": a.days, "seeds": a.seeds}
    ids = [s["id"] for s in scenarios.select(a.scenario, a.group, opts)]
    ids.sort(key=lambda i: (not i.startswith("K"), i))
    parts = [ids[k::a.jobs] for k in range(a.jobs)]
    out = Path(a.out or tempfile.mkdtemp(prefix="holesim-par-"))
    out.mkdir(parents=True, exist_ok=True)
    base = list(argv)
    clean, skip = [], False
    for x in base:   # drop --scenario/--group/--out/--jobs values; each child gets its own list
        if skip:
            skip = False
            continue
        if x in ("--scenario", "--group", "--out", "--jobs"):
            skip = True
            continue
        if x.startswith(("--scenario=", "--group=", "--out=", "--jobs=")):
            continue
        clean.append(x)
    procs = []
    for k, p in enumerate(parts):
        if not p:
            continue
        cmd = [sys.executable, str(Path(__file__).resolve()), "--scenario", ",".join(p), "--out", str(out / f"part{k}")] + clean
        procs.append(subprocess.Popen(cmd, stdout=open(out / f"part{k}.log", "w"), stderr=subprocess.STDOUT))
    for pr in procs:
        pr.wait()
    results, summary = [], None
    for k in range(len(parts)):
        f = out / f"part{k}" / "results.json"
        if f.exists():
            d = json.loads(f.read_text())
            results += d["results"]
            summary = summary or d["summary"]
    order = {i: n for n, i in enumerate(sorted(ids, key=lambda i: (i.startswith("K"), i)))}
    results.sort(key=lambda r: order.get(r["id"], 9999))
    n_pass = sum(1 for r in results if r["status"] == "PASS")
    total = time.monotonic() - t0
    for r in results:
        print(f"{r['status']:4} {r['id']:<34} {r.get('seconds', 0):>6}s  {r.get('reason', '')[:900]}", flush=True)
    missing = sorted(set(ids) - {r["id"] for r in results})
    for m in missing:
        results.append({"id": m, "status": "FAIL", "reason": "no result (the worker run died)"})
        print(f"FAIL {m:<34} no result (the worker run died)")
    n_all = len(results)
    print(f"\n{n_pass}/{n_all} PASS, {n_all - n_pass} FAIL, {total:.1f} s (wall, {a.jobs} jobs)", flush=True)
    summary = dict(summary or {}, scenarios=n_all, **{"pass": n_pass, "fail": n_all - n_pass, "seconds": round(total, 1), "jobs": a.jobs})
    (out / "results.json").write_text(json.dumps({"summary": summary, "results": results}, indent=1, default=str))
    with open(out / "results.txt", "w") as fh:
        for r in results:
            fh.write(f"{r['status']:4} {r['id']:<34} {r.get('reason', '')}\n")
        fh.write(f"\n{n_pass}/{n_all} PASS, {n_all - n_pass} FAIL, {total:.1f} s (wall, {a.jobs} jobs)\n")
    return 0 if n_pass == n_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
