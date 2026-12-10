"""Retired no-op shim (drop-qual-1207): Qualification merged into Stage A (Dec 7 2026)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "state" / "qual_autoschedule.log"
PER_ACCOUNT_RUN = 0
TRY_MAX = 0
LIVE = False
DEFAULT_CAPTION = ""
DEFAULT_HOLD_ITEMS: tuple = ()

RETIRED = True
REASON = "Qualification merged into Stage A (Dec 7 2026)"


def run(*args, **kwargs) -> dict:
    return {"retired": True, "reason": REASON}


def main(argv=None) -> int:
    import json
    print(json.dumps(run()))
    return 0


def __getattr__(name: str):
    return run


if __name__ == "__main__":
    raise SystemExit(main())
