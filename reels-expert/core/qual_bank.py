"""Retired no-op shim (drop-qual-1207): Qualification merged into Stage A (Dec 7 2026)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "qual_bank.json"
SETTINGS = ROOT / "state" / "qual_bank_settings.json"
MEDIA = ROOT / "media"
ARTIFACTS = ROOT / "artifacts"
DEFAULTS: dict = {"retired": True}

RETIRED = True
REASON = "Qualification merged into Stage A (Dec 7 2026)"


def _noop(*args, **kwargs) -> dict:
    return {"retired": True, "reason": REASON}


settings = _empty = _read = _write = sync = add = plan_batch = batch_build = process = _noop
listing = summary = _counts = _newest = _design = _noop


def find_media(*args, **kwargs):
    return None


def reads_waiting(*args, **kwargs) -> list:
    return []


def criterion(*args, **kwargs) -> bool:
    return False


def main(argv=None) -> int:
    import json
    print(json.dumps(_noop()))
    return 0


def __getattr__(name: str):
    return _noop


if __name__ == "__main__":
    raise SystemExit(main())
