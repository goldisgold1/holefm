"""Retired no-op shim (drop-qual-1207): Qualification merged into Stage A (Dec 7 2026)."""
from __future__ import annotations

ACTOR = "qual-attach"
CAMPAIGN_HOOK = None
MAX_CARDS_PER_RUN = 0
WAITING: tuple = ()
FAILED: tuple = ()

RETIRED = True
REASON = "Qualification merged into Stage A (Dec 7 2026)"


def _noop(*args, **kwargs) -> dict:
    return {"retired": True, "reason": REASON}


def on(*args, **kwargs) -> bool:
    return False


def card_id(*args, **kwargs) -> str:
    return ""


def outputs_index(*args, **kwargs) -> dict:
    return {}


plan_account = attach = _payload = _noop


def main(argv=None) -> int:
    import json
    print(json.dumps(_noop()))
    return 0


def __getattr__(name: str):
    return _noop


if __name__ == "__main__":
    raise SystemExit(main())
