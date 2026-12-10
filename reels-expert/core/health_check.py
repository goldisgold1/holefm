"""Nightly health check (Coder 2026-11-05). Times the big MCP reads; logs to state/health_check.log.jsonl;
on error or > SLOW_S logs ONE Problems card (owner ceo, kind blocker; problems.log merges repeats)."""
import json, subprocess, sys, time, traceback
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
sys.path.insert(0, str(ROOT / "core"))
SLOW_S = 20.0
PY = str(ROOT / ".venv/bin/python")

def t_board():
    import ec_board
    r = ec_board.board("camp_0015")
    return f"{len(r) if hasattr(r, '__len__') else '?'} items"

def t_ops():
    import ops_view
    r = ops_view.build()
    return f"errors={len(r.get('errors') or [])}"

def t_wake(flag):
    def f():
        p = subprocess.run([PY, "core/wake_dispatch.py", flag], cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            raise RuntimeError(f"exit {p.returncode}: {(p.stderr or p.stdout)[-300:]}")
        return f"{len(p.stdout)} bytes"
    return f

CHECKS = [("ec_board.board(camp_0015)", t_board), ("ops_view.build", t_ops),
          ("wake_dispatch --status", t_wake("--status")), ("wake_dispatch --dry-run", t_wake("--dry-run"))]

def main():
    dry = "--no-card" in sys.argv
    rows, bad = [], []
    for name, fn in CHECKS:
        t0 = time.time(); err = None; info = None
        try:
            info = fn()
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:300]}"
        s = round(time.time() - t0, 2)
        row = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "check": name, "seconds": s, "error": err, "info": info}
        rows.append(row)
        if err or s > SLOW_S:
            bad.append(row)
    with open(STATE / "health_check.log.jsonl", "a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    if bad and not dry:
        import problems as PB
        PB.log(title="Nightly health check: a big MCP read failed or ran over 20 s", owner="ceo", raised_by="health_check", kind="blocker",
               severity="normal", key=None, actor="health_check",
               details="; ".join(f"{b['check']}: {b['seconds']}s {b['error'] or 'slow'}" for b in bad) + " (see state/health_check.log.jsonl)",
               recommendation="Coder to check the slow/failing read.")
    print(json.dumps(rows, indent=1)); return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
