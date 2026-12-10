"""Retired no-op shim (drop-qual-1207): Qualification merged into Stage A (Dec 7 2026)."""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
LIVE_STATE = STATE
STORE = STATE / "qual_flow.json"
DEFAULT_FILE = STATE / "qual_default.json"
STATUS = STATE / "qual_flow_status.json"
BRIEF = STATE / "qual_flow_brief.md"
LOCK = Path("/run/reels-qual-flow.lock")
COPY_LOCK = Path("/run/reels-qual-copy.lock")
ONEOFF = STATE / "wake_oneoffs.json"
ONEOFF_LOCK = Path("/run/reels-wake-oneoffs.lock")
MEDIA_DIR = ROOT / "media"
COPY_DIR = ROOT / "media" / "qual_copies"
STEPS: tuple = ()
LIVE_POST: tuple = ()

RETIRED = True
REASON = "Qualification merged into Stage A (Dec 7 2026)"


def _noop(*args, **kwargs) -> dict:
    return {"retired": True, "reason": REASON}


def _empty_list(*args, **kwargs) -> list:
    return []


class _Locked:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


run = build = view = refresh = facts = cached_facts = store = derive = _noop
default_get = set_default = set_hold = plans = sync_oneoffs = add_copies = make_copies = _noop
carrier = read_acks = _store_save = _save = _load = _empty = _noop
elle_actions = rosie_actions = carrier_rows = suggested_slots = _oneoffs = _empty_list


def tag_of(*args, **kwargs) -> str:
    return ""


def brief_md(*args, **kwargs) -> str:
    return f"# Qualification Flow (Retired)\n\n{REASON}\n"


def lineage_ok(*args, **kwargs) -> bool:
    return False


def lineage_ok_work(*args, **kwargs) -> bool:
    return False


def _gate_on(*args, **kwargs) -> bool:
    return False


def main(argv=None) -> int:
    import json
    print(json.dumps(_noop()))
    return 0


def __getattr__(name: str):
    return _noop


if __name__ == "__main__":
    raise SystemExit(main())
