"""This Marketing instance's own connections (owner 2026-10-14: agency accounts get their own Marketing). An agency's
instance tracks its creators' Instagram accounts with its own Zernio account: Settings → Connections saves its Zernio API key into
this instance's .env. Keys are write-only from the page: it shows whether one is set and its last 4 characters, never more."""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
KEYS = {"ZERNIO_API_KEY": "Zernio API key (tracks your Instagram accounts' Reels and stats)"}


def _read() -> dict:
    out = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def status() -> dict:
    env = _read()
    return {"keys": [{"name": k, "label": label, "set": bool(env.get(k) or os.environ.get(k)),
                      "last4": (env.get(k) or os.environ.get(k) or "")[-4:] or None} for k, label in KEYS.items()],
            "tenant": bool(os.environ.get("HOLEAI_TENANT") or env.get("HOLEAI_TENANT"))}


def set_key(name: str, value: str) -> dict:
    if name not in KEYS:
        raise ValueError("unknown setting")
    value = str(value or "").strip()
    if value and not re.fullmatch(r"[A-Za-z0-9_\-.:]{8,300}", value):
        raise ValueError("that does not look like an API key")
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    lines = [x for x in lines if not x.startswith(name + "=")]
    if value:
        lines.append(f"{name}={value}")
    tmp = ENV.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, ENV)
    try:
        os.chmod(ENV, 0o600)
    except OSError:
        pass
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)
    return status()
