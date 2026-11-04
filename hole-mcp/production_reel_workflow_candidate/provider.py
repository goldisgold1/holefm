"""Fixed split video adapters. The frozen application ledger is sole dispatcher.

No constructor loads a key or creates a provider client. Runtime factories for
owned native video facts, current complete quotes and saved Element declarations
are mandatory. No native implementation is falsely claimed for those gaps.
"""
from contextvars import ContextVar
from dataclasses import asdict
import json
import time
from decimal import Decimal

from generation_candidate.batch_mcp.contracts import Observation, Submission
from generation_candidate.batch_mcp.assets import BoundAssetReader
from generation_candidate.batch_mcp.validation import canonical, digest
from production_media_candidate.media_pipeline.download import OwnerContext, RecordedArtifact
from .contracts import PriceReceipt, require
from .costs import ApprovedNativeCap


class VideoLedger:
    def __init__(self, engine, principal, native_plan_id):
        self.engine, self.p, self.plan_id = engine, principal, native_plan_id
        self._collection = ContextVar("owned-video-original-collection", default=None)

    def current(self):
        self.engine.require(self.p, "generation.run")
        snapshot = self.engine.authority.snapshot(self.p, self.plan_id)
        with self.engine.authority.guard(self.p, snapshot):
            return snapshot

    def request(self, request, *, intent=None):
        snapshot = self.current()
        require(snapshot["native_plan_id"] == self.plan_id, "native_plan_changed")
        with self.engine._read() as db:
            rows = db.execute("SELECT j.*,b.snapshot FROM jobs j JOIN batches b ON b.id=j.batch_id WHERE j.tenant=? AND j.subject=? AND j.local_key=?",
                              (self.p.tenant, self.p.subject, request.get("key"))).fetchall()
            matches = [r for r in rows if json.loads(r["snapshot"])["native_plan_id"] == self.plan_id]
            require(len(matches) == 1, "owned_recorded_video_request_required")
            row = matches[0]
            require(canonical(json.loads(row["snapshot"])) == canonical(snapshot), "native_snapshot_changed")
            resolved = self.engine._resolved(db, self.p, row)
            require(resolved is not None and canonical(resolved) == canonical(request), "native_or_dependency_request_changed")
            if intent is not None:
                require(row["state"] == "submitting" and row["intent_id"] == intent and
                        row["resolved_fingerprint"] == digest(request), "durable_video_intent_required")
            return dict(row), snapshot

    def task(self, task_id, provider, *, needs_result=False):
        self.current()
        require(isinstance(task_id, str) and 1 <= len(task_id) <= 192 and
                all(c.isalnum() or c in "_-." for c in task_id), "recorded_video_task_required")
        with self.engine._read() as db:
            rows = db.execute("SELECT j.*,b.snapshot FROM jobs j JOIN batches b ON b.id=j.batch_id WHERE j.tenant=? AND j.subject=? AND j.provider_task_id=?",
                              (self.p.tenant, self.p.subject, task_id)).fetchall()
        rows = [r for r in rows if json.loads(r["snapshot"])["native_plan_id"] == self.plan_id]
        require(len(rows) == 1, "recorded_video_task_required")
        row = dict(rows[0]); request = json.loads(row["request"])
        require(request["provider"] == provider and request["stage"] == "video_master", "recorded_video_task_required")
        if needs_result:
            require(row["state"] in {"result_ready", "qa_pending", "qa_pass", "qa_fail"}, "recorded_video_result_required")
        return row

    def reference(self, task_id, handle, provider):
        row = self.task(task_id, provider, needs_result=True)
        handles = json.loads(row["artifacts"])
        require(isinstance(handles, list) and 1 <= len(handles) <= 8 and handles.count(handle) == 1, "recorded_video_artifact_required")
        ordinal = handles.index(handle)
        key = "artifact_" + digest({"tenant": self.p.tenant, "subject": self.p.subject, "provider": provider,
                                    "task": task_id, "ordinal": ordinal, "url": handle})
        return RecordedArtifact(key, self.p.tenant, self.p.subject, provider, task_id, ordinal, handle)

    def resolve(self, owner, artifact_id):
        require((owner.tenant, owner.subject) == (self.p.tenant, self.p.subject), "artifact_not_found")
        bound = self._collection.get()
        require(bound is not None and bound.artifact_id == artifact_id, "artifact_not_found")
        require(self.reference(bound.provider_task_id, bound.url, bound.provider) == bound, "artifact_not_found")
        return bound


class NativeVideoProvider:
    def __init__(self, ledger, compiler, facts, quotes, transport, downloader, *, provider,
                 enabled=False, fixture_transport=False, clock=time.time):
        require(provider in {"kie", "kling"}, "unsupported_video_provider")
        self.ledger, self.compiler, self.facts, self.quotes = ledger, compiler, facts, quotes
        self.transport, self.downloader, self.provider = transport, downloader, provider
        self.enabled, self.fixture_transport, self.clock = enabled, fixture_transport, clock
        self.approved_caps = ApprovedNativeCap(ledger, clock=clock)

    def _ready(self):
        require(self.enabled is True, "native_video_provider_disabled")
        require(not self.compiler.sources.fixture_only or self.fixture_transport is True, "fixture_source_not_runtime_authority")
        self.compiler.sources.check()
        self.ledger.current()

    def _compile(self, request, assets):
        row, snapshot = self.ledger.request(request)
        facts = self.facts.read(self.ledger.p, self.ledger.plan_id, request["key"], request["inputs"])
        require((facts.tenant, facts.subject) == (self.ledger.p.tenant, self.ledger.p.subject) and
                facts.native_plan_id == self.ledger.plan_id and facts.native_plan_digest == snapshot["native_digest"] and
                facts.source_gates_digest == digest(snapshot["gates"]), "native_video_evidence_binding_changed")
        compiled = self.compiler(request, facts, assets)
        require(compiled.provider == self.provider, "native_video_provider_changed")
        return row, compiled

    def _quote(self, request, compiled, prior=None):
        quote = self.quotes.current(self.ledger.p, compiled, prior)
        require(isinstance(quote, PriceReceipt) and (quote.tenant, quote.subject) == (self.ledger.p.tenant, self.ledger.p.subject) and
                quote.provider == self.provider and quote.model == compiled.model and quote.payload_sha256 == compiled.payload_sha256 and
                type(quote.maximum_cost) is int and 0 < quote.maximum_cost <= request["max_cost"] and
                quote.unit == request["unit"] and quote.expires_at > self.clock() and quote.reference and
                quote.basis in {"provider_complete_quote", "operator_verified_upper_bound"} and quote.pricing_source_reference,
                "current_complete_video_quote_required")
        return quote

    def prepare(self, request, assets):
        self._ready()
        _, compiled = self._compile(request, assets)
        cap = self.approved_caps.current(request, compiled)
        quote = self._quote(request, compiled)
        preflight = self.transport.preflight(compiled.payload) if self.provider == "kling" else None
        if self.provider == "kling": self._kling_preflight(preflight,request,compiled)
        return {"schema": "native-video-prepared.v1", "request": request, "compiled": compiled.public(),
                "payload": compiled.payload, "approved_cap": cap, "quote": asdict(quote), "native_preflight": preflight}

    def _kling_preflight(self, preflight, request, compiled):
        require(isinstance(preflight,dict) and set(preflight)=={"schema","model","element_id","element_name","available_credits","checked_at","expires_at"} and
                preflight["schema"]=="native-kling-preflight.v1" and preflight["model"]==compiled.model and
                preflight["element_id"]==request["settings"]["element_id"] and preflight["element_name"]==request["settings"]["bind_name"] and
                preflight["checked_at"]<=self.clock()<preflight["expires_at"]<=preflight["checked_at"]+60 and
                request["unit"]=="credits_milli" and Decimal(str(preflight["available_credits"]))*1000>=request["max_cost"],
                "current_kling_declaration_element_balance_required")

    def submit_once(self, prepared, intent_id):
        self._ready()
        require(set(prepared) == {"schema", "request", "compiled", "payload", "approved_cap", "quote", "native_preflight"} and
                prepared["schema"] == "native-video-prepared.v1", "durable_video_preparation_required")
        row, _ = self.ledger.request(prepared["request"], intent=intent_id)
        require(canonical(json.loads(row["prepared"])) == canonical(prepared), "durable_video_preparation_changed")
        assets = BoundAssetReader(self.ledger.engine.assets, self.ledger.p.tenant, self.ledger.p.subject)
        _, fresh = self._compile(prepared["request"], assets)
        require(fresh.public() == prepared["compiled"] and fresh.payload == prepared["payload"], "prepared_video_changed")
        require(self.approved_caps.current(prepared["request"], fresh) == prepared["approved_cap"], "approved_native_cap_changed")
        self._quote(prepared["request"], fresh, PriceReceipt(**prepared["quote"]))
        if self.provider == "kling": self._kling_preflight(prepared["native_preflight"],prepared["request"],fresh)
        # One call only. Core has already fsynced intent/reservation. Every
        # exception after this boundary is an uncertain paid attempt; no retry.
        if self.provider == "kie":
            result = self.transport.create_task(fresh.payload, model=fresh.model)
            task_id = result.get("task_id")
        else:
            result = self.transport.submit(fresh.payload)
            task_id = result.get("generationId")
        require(isinstance(task_id, str) and task_id and len(task_id) <= 192 and
                all(c.isalnum() or c in "_-." for c in task_id), "video_submission_id_missing_reconcile")
        return Submission(task_id)

    def observe(self, task_id):
        self._ready()
        self.ledger.task(task_id, self.provider)
        raw = self.transport.get_task(task_id)
        if self.provider == "kie":
            require(not raw.get("taskId") or raw["taskId"] == task_id, "provider_video_identity_changed")
            state = str(raw.get("state") or "").lower()
            running, success, failed = {"waiting", "queuing", "generating"}, {"success"}, {"fail"}
            result = raw.get("resultJson")
            result = json.loads(result) if isinstance(result, str) else result
            outputs = (result or {}).get("resultUrls", []) if isinstance(result, dict) else []
        else:
            require(str(raw.get("generationId")) == task_id, "provider_video_identity_changed")
            state = str(raw.get("status") or "").lower()
            running, success, failed = {"queued", "queuing", "submitted", "running", "generating", "processing", "pending", "waiting"}, {"completed", "succeed", "succeeded", "success"}, {"failed", "cancelled", "canceled", "error"}
            works = raw.get("works") or []
            outputs = [w.get("url") for w in works if isinstance(w, dict)]
        if state in running: return Observation("running")
        if state in failed: return Observation("failed")
        require(state in success and isinstance(outputs, list) and 1 <= len(outputs) <= 8 and
                all(isinstance(x, str) for x in outputs) and len(set(outputs)) == len(outputs), "unrecognized_video_observation")
        for url in outputs: self.downloader.hosts.destination(url)
        # No provider-observation clock in these exact native response contracts.
        return Observation("succeeded", tuple(outputs), None, None)

    def download(self, task_id, handle):
        self._ready()
        artifact = self.ledger.reference(task_id, handle, self.provider)
        token = self.ledger._collection.set(artifact)
        try: stream = self.downloader.open(OwnerContext(self.ledger.p.tenant, self.ledger.p.subject), artifact.artifact_id)
        finally: self.ledger._collection.reset(token)
        require(stream.mime in {"video/mp4", "video/webm"}, "provider_video_mime_required")
        def chunks():
            try:
                for chunk in stream:
                    self._ready()
                    yield chunk
            finally: stream.close()
        return stream.mime, chunks()
