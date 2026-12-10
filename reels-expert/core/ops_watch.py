"""Hourly ops watch (PC Claude 2026-11-06; Vincent: "the rest fix all"): runs the read-and-card checks behind leaks
L18 account checks, L16 source need, L24 channel results, L32 funnel chain and L34 new-account setup.
Each part is independent: one failing never stops the others; results go to state/ops_watch.json.
Timer: reels-ops-watch.timer (hourly at :17). Run by hand: .venv/bin/python core/ops_watch.py [--dry]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
PARTS = ["account_checks", "supply_need", "channel_results", "funnel_chain", "setup_watch"]


def main(dry: bool = False) -> dict:
    out = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "parts": {}}
    for name in PARTS:
        t0 = time.time()
        try:
            mod = __import__(name)
            r = mod.run(dry=dry)
            out["parts"][name] = {"ok": True, "s": round(time.time() - t0, 1),
                                  "summary": {k: r.get(k) for k in ("counts", "errors", "subscribers_per_1m", "multiplies", "bank") if k in r}}
        except Exception as e:  # noqa: BLE001
            out["parts"][name] = {"ok": False, "s": round(time.time() - t0, 1), "error": f"{type(e).__name__}: {str(e)[:300]}",
                                  "trace": traceback.format_exc()[-1200:]}
    if not dry:
        fd, tmp = tempfile.mkstemp(prefix=".ops_watch.", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, ensure_ascii=False, default=str)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATE / "ops_watch.json")
    return out


if __name__ == "__main__":
    r = main(dry="--dry" in sys.argv)
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str)[:4000])
    sys.exit(0 if all(p.get("ok") for p in r["parts"].values()) else 1)
