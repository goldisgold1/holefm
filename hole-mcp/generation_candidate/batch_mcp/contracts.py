"""Narrow native-service contracts. None of these accept a URL, path or shell command."""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Iterable, Protocol


@dataclass(frozen=True)
class Principal:
    tenant: str
    subject: str
    scopes: frozenset[str]
    active: bool = True
    actor: str | None = None  # verified request actor, never an owner selector
    client_id: str | None = None  # verified OAuth client; ChatGPT/Claude share app state


class NativeAuthority(Protocol):
    def snapshot(self, principal: Principal, native_plan_id: str) -> dict:
        """Read an owner-authorized immutable native plan and compiled stage requests.

        The request export MUST come from the native router/EC/asset/OFM compiler,
        not from model-supplied JSON. See INTEGRATION.md for its closed schema.
        """

    def guard(self, principal: Principal, snapshot: dict) -> AbstractContextManager:
        """Recheck native revision, live owner/tenant rights and route gates.

        Hold the relevant native read/approval lock until dispatch intent is
        committed. Recheck the immutable authorization on the paid call itself.
        """

    def approval(self, principal: Principal, batch_digest: str, native_snapshot: dict) -> dict:
        """Verify a genuine exact human approval; never infer it from a tool argument.

        Return {reference, digest, expires_at}. An unavailable confirmation bridge
        MUST reject. A native plan's creative approval alone is insufficient.
        """

    def still_authorized(self, principal: Principal, approval: dict) -> bool:
        """Live grant/session and exact approval remain valid at dispatch time."""

    def qa_report(self, principal: Principal, report_id: str) -> dict:
        """Read a native evidence-backed production_qa report for this owner's asset."""

    def release_report(self, principal: Principal, report_id: str) -> dict:
        """Read final native pack/export QA, separate from generation and posting."""

    def asset(self, principal: Principal, native_asset_id: str) -> tuple[str, Iterable[bytes]]:
        """Resolve an app-owned asset ID to its original bytes; enforce ownership."""

    def reconciliation_report(self, principal: Principal, report_id: str) -> dict:
        """Verified native account reconciliation, never a model's invented task ID."""


@dataclass(frozen=True)
class Submission:
    task_id: str


@dataclass(frozen=True)
class Observation:
    status: str  # running | succeeded | failed
    artifacts: tuple[str, ...] = ()  # internal provider handles, NEVER tool inputs
    provider_observed_at: str | None = None
    actual_cost: int | None = None  # integer in the job's frozen unit


class Provider(Protocol):
    def prepare(self, request: dict, assets: Any) -> dict:
        """Zero-credit native payload compile/upload preflight; no paid submission.

        Verify ordered asset hashes, allowed model/route/settings and current
        provider schema. Output is private and is journaled before submit_once.
        """

    def submit_once(self, prepared: dict, intent_id: str) -> Submission:
        """Exactly one paid call. No HTTP/MCP retry, including timeouts/5xx.

        intent_id is a local trace, NOT a claim of provider idempotency support.
        """

    def observe(self, task_id: str) -> Observation:
        """One bounded read for the recorded provider task, with no submission."""

    def download(self, task_id: str, artifact_handle: str) -> tuple[str, Iterable[bytes]]:
        """Read original response bytes for a handle returned by observe.

        Enforce trusted provider/CDN destinations, bounded size/time and SSRF
        protections in the concrete native downloader. No transformation.
        """


class UnavailableAuthority:
    """Default wiring is deliberately non-operational."""
    def _deny(self, *args, **kwargs):
        raise RuntimeError("native_authorization_adapter_not_installed")
    snapshot = guard = approval = still_authorized = qa_report = release_report = asset = reconciliation_report = _deny
