"""Research-scoped ID helpers."""
from __future__ import annotations

import base64
import hashlib
import os
import time
import uuid


def _utc_seed(prefix: str | None = None) -> str:
    return f"{prefix or 'research'}:{time.time_ns()}"


def deterministic_id(seed: str, *, prefix: str = "id") -> str:
    raw = hashlib.sha256(seed.encode("utf-8")).digest()
    tag = base64.urlsafe_b64encode(raw[:10]).decode("ascii").rstrip("=")
    return f"{prefix}_{tag}"


def make_request_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("request")
    return deterministic_id(token, prefix="req")


def make_run_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("run")
    return deterministic_id(token, prefix="run")


def make_event_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("event")
    return deterministic_id(token, prefix="evt")


def make_batch_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("batch")
    return deterministic_id(token, prefix="batch")


def make_snapshot_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("snapshot")
    return deterministic_id(token, prefix="snap")


def make_evidence_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("evidence")
    return deterministic_id(token, prefix="e")


def make_row_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("row")
    return deterministic_id(token, prefix="row")


def make_revision_id(seed: str | None = None) -> str:
    token = seed or _utc_seed("revision")
    return deterministic_id(token, prefix="rev")


def random_id(prefix: str = "id") -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def machine_id() -> str:
    host = os.getenv("COMPUTERNAME") or os.getenv("HOSTNAME") or "machine"
    return rebrand_host(host)


def rebrand_host(host: str) -> str:
    value = (host or "machine").strip().lower().replace(" ", "-")
    return f"host-{value}"
