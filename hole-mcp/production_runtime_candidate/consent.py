"""Exact browser upload authorization; never a model-provided approval flag."""
from contextlib import contextmanager
from dataclasses import replace
from html import escape
import json
import re

from production_access_candidate.access import ExistingClients, GrantBoundSessionAccess
from production_approval_candidate.contracts import ApprovalError, Package, canonical, digest, identifier
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_approval_candidate.service import ReviewService
from production_authoring_candidate.authoring import DraftStore, ImageAuthoring
from production_authoring_candidate.review import AcceptancePackage
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_delivery_candidate.delivery import NativeInputPreview, Response

PURPOSE = "authorize_original_upload"
PREFIX = "/production/upload-originals/"
PATH = re.compile(r"^/production/upload-originals/(review_[0-9a-f]{32})/(identity|composition|outfit|environment)/([0-9a-f]{64})$")
ROLES = ("identity", "composition", "outfit", "environment")
ENDPOINT = "https://api.wavespeed.ai/api/v3/media/upload/binary"


class UploadAccess:
    def __init__(self, access): self.base = access
    def for_principal(self, p, purpose):
        if purpose != PURPOSE: raise ApprovalError("original_upload_purpose_required", 400)
        return self.base.for_principal(p, "bind_task_plan")
    def for_browser(self, cookie, client_id, purpose):
        if purpose != PURPOSE: raise ApprovalError("original_upload_purpose_required", 400)
        return self.base.for_browser(cookie, client_id, "bind_task_plan")


class UploadPackage(Package):
    def validate(self, access):
        try:
            values = [json.loads(raw) for raw in (self.target_json, self.proposal_json, self.view_json, self.source_json)]
            if any(canonical(v) != raw for v, raw in zip(values, (self.target_json, self.proposal_json, self.view_json, self.source_json))): raise ValueError()
            if sum(len(raw.encode()) for raw in (self.target_json, self.proposal_json, self.view_json, self.source_json)) > 160000: raise ValueError()
            target, proposal, view, source = values
            ImageAuthoring.validate(target["request"])
            if set(target) != {"request"} or self.purpose != PURPOSE or proposal["schema"] != "production-original-upload-authorization.v1": raise ValueError()
            if proposal["owner"] != {"tenant": access.tenant, "subject": access.subject}: raise ValueError()
            if proposal["provider"] != {"id": "wavespeed", "endpoint": ENDPOINT, "credential": "existing owner workspace WaveSpeed key only"}: raise ValueError()
            if tuple(r["role"] for r in proposal["originals"]) != ROLES or len(proposal["originals"]) != 4: raise ValueError()
            for ref, requested in zip(proposal["originals"], target["request"]["references"]):
                if ref["native_asset_id"] != requested["native_asset_id"] or ref["role"] != requested["role"]: raise ValueError()
                if set(ref) != {"role", "native_asset_id", "sha256", "bytes", "mime"} or not re.fullmatch(r"[a-f0-9]{64}", ref["sha256"]): raise ValueError()
                if type(ref["bytes"]) is not int or not 1 <= ref["bytes"] <= 64*1024*1024 or ref["mime"] not in {"image/png", "image/jpeg", "image/webp"}: raise ValueError()
            if set(view) != {"task", "brief", "native_plan", "ordered_subset", "costs", "caps", "instruction", "effects"}: raise ValueError()
            if view["ordered_subset"] != proposal["originals"] or view["effects"] != {"upload_exact_originals": True, "creative_acceptance": False, "paid_generation": False, "publication": False, "stage_change": False}: raise ValueError()
            if source["source_digest"] != proposal["source_digest"]: raise ValueError()
        except (ValueError, KeyError, TypeError, AttributeError): raise ApprovalError("invalid_original_upload_package", 503) from None
        return self


class UploadApprovalStore(DraftStore):
    """Existing immutable approval/draft schema; no migration or creation."""
    def package(self, row):
        if row is not None and row["purpose"] == PURPOSE:
            result = UploadPackage(row["purpose"], row["target_json"], row["proposal_json"], row["view_json"], row["source_json"])
            if result.package_digest != row["package_digest"] or result.proposal_digest != row["proposal_digest"]:
                raise ApprovalError("approval_integrity_failed", 503)
            return result
        return super().package(row)


class UploadReviewSource:
    def __init__(self, native_draft_context, original_inputs, principal_factory, source_pins):
        self.context, self.inputs, self.principal, self.pins = native_draft_context, original_inputs, principal_factory, source_pins
    @contextmanager
    def guard(self, access, purpose, target, *, phase):
        if purpose != PURPOSE or not isinstance(target, dict) or set(target) != {"request"}: raise ApprovalError("original_upload_target_required", 400)
        request = target["request"]; ImageAuthoring.validate(request)
        p = self.principal(access)
        with self.context.guard(p, request) as context:
            originals = []
            for ref in request["references"]:
                mime, chunks = self.inputs.originals.asset(p, ref["native_asset_id"])
                import hashlib
                h, size = hashlib.sha256(), 0
                for chunk in chunks:
                    size += len(chunk)
                    if size > 64*1024*1024: raise ApprovalError("original_image_size_limit", 413)
                    h.update(chunk)
                sha = h.hexdigest()
                exact = self.inputs.describe(p, ref["native_asset_id"], sha)
                originals.append({**ref, "sha256": sha, "bytes": exact["size"], "mime": exact["mime"]})
            task, plan = context["task"], context["native_plan"]
            proposal = {"schema": "production-original-upload-authorization.v1", "owner": {"tenant": p.tenant, "subject": p.subject},
                "task": {"origin": request["origin"], "task_id": request["task_id"], "task_revision": task["task_revision"],
                         "canonical_task_key": task["canonical_origin"]["canonical_task_key"], "source_lineage_digest": task["source_lineage_digest"]},
                "brief": task["canonical_brief"], "native_plan": {"id": plan["id"], "digest": plan["digest"]},
                "originals": originals, "provider": {"id": "wavespeed", "endpoint": ENDPOINT, "credential": "existing owner workspace WaveSpeed key only"},
                "source_digest": self.pins(), "source_gates_digest": digest(context), "instruction": request["instruction"]}
            view = {"task": proposal["task"], "brief": proposal["brief"], "native_plan": proposal["native_plan"], "ordered_subset": originals,
                "costs": {"paid_generation_approved": False}, "caps": {"originals_maximum": 4, "bytes_per_original_maximum": 64*1024*1024, "generation_requests": 0},
                "instruction": {"destination": ENDPOINT, "credential_reuse": "existing owner workspace WaveSpeed key only", "owner_instruction": request["instruction"]},
                "effects": {"upload_exact_originals": True, "creative_acceptance": False, "paid_generation": False, "publication": False, "stage_change": False}}
            yield UploadPackage(PURPOSE, canonical(target), canonical(proposal), canonical(view), canonical({"source_digest": proposal["source_digest"]})).validate(access)


class UploadReviewService(ReviewService):
    def __init__(self, *args, native_access, **kwargs):
        super().__init__(*args, **kwargs)
        if not isinstance(native_access, BrowserBoundOwnerAccess): raise ApprovalError("original_native_access_required", 503)
        self.native_access = native_access
    def prepare(self, principal, purpose, target, request_id):
        self._ready(); identifier(request_id)
        if purpose != PURPOSE: raise ApprovalError("original_upload_purpose_required", 400)
        access = self.access.for_principal(principal, purpose)
        with self.source.guard(access, purpose, target, phase="prepare") as package:
            package.validate(access)
            if self.access.for_principal(principal, purpose) != access: raise ApprovalError("current_access_changed", 403)
            now = self._now(); expiry = min(now + self.review_ttl, access.expires_at)
            if expiry <= now: raise ApprovalError("current_access_required", 403)
            row = self.store.prepare(access, package, request_id, now, expiry)
        return {"review_id": row["id"], "purpose": PURPOSE, "proposal_digest": row["proposal_digest"], "expires_at": row["expires"], "decision_recorded": False, "paid_calls": 0}
    def _browser_context(self, row, cookie):
        if row["purpose"] != PURPOSE: raise ApprovalError("original_upload_purpose_required", 403)
        return self.native_access.bind_browser(cookie, row["client_id"], row["session_hash"])
    def browser_review(self, review_id, cookie):
        row = self._pending(review_id)
        with self._browser_context(row, cookie): return super().browser_review(review_id, cookie)
    def browser_decide(self, review_id, cookie, form):
        row = self._pending(review_id)
        with self._browser_context(row, cookie): return super().browser_decide(review_id, cookie, form)


class UploadReviewHTTP(ReviewHTTPComponent):
    def handle(self, request):
        out = super().handle(request)
        if out.status != 200: return out
        return replace(out, headers=tuple((k, v.replace("default-src 'none';", "default-src 'none'; img-src 'self';") if k == "Content-Security-Policy" else v) for k, v in out.headers))
    @staticmethod
    def _render(path, review):
        proposal = json.loads(review["package"].proposal_json)
        base = ReviewHTTPComponent._render(path, review).replace("Review task and plan binding", "Authorize these exact original uploads")
        base = base.replace("Confirm this binding only", "Upload these exact originals to WaveSpeed")
        base = base.replace("This binds the displayed task, brief and plan. It does not approve spending.", "This sends the exact originals below to WaveSpeed using the existing owner key. It does not accept the creative plan or approve paid generation.")
        media = "<section><p>Destination: " + escape(ENDPOINT) + ". No generation, QA, stage or publication decision.</p>"
        for ref in proposal["originals"]:
            url = PREFIX + review["row"]["id"] + "/" + ref["role"] + "/" + ref["sha256"]
            media += '<figure><figcaption>' + escape(ref["role"]) + ' — SHA256 ' + ref["sha256"] + '</figcaption><img style="max-width:100%;max-height:360px" src="' + url + '" alt="Exact original"></figure>'
        media += "</section>"
        return base.replace('<form method="post"', media + '<form method="post"') if review["form"] else base


class CurrentUploadConsent:
    def __init__(self, service): self.service = service
    @contextmanager
    def hold(self, principal, review_id):
        service = self.service; service._ready()
        access = service.access.for_principal(principal, PURPOSE)
        row = service._pending(review_id)
        if row["purpose"] != PURPOSE: raise ApprovalError("original_upload_purpose_required", 403)
        service._live_access(row, access)
        with service.store.read() as db:
            decision = db.execute("SELECT * FROM decisions WHERE review_id=? AND decision='approve'", (review_id,)).fetchone()
            if decision is None or service.store.revoked(db, review_id): raise ApprovalError("explicit_original_upload_authorization_required", 403)
            service.store.verified_decision(decision, row)
            if service.clock() >= decision["expires"]: raise ApprovalError("original_upload_authorization_expired", 403)
        with service._fresh(row, access, phase="current") as package:
            fresh = service.access.for_principal(principal, PURPOSE); service._live_access(row, fresh)
            with service.store.read() as db:
                if service.store.revoked(db, review_id) or service.clock() >= decision["expires"]: raise ApprovalError("original_upload_authorization_revoked_or_expired", 403)
            yield {"row": row, "reference": decision["reference"], "package": package, "access": access, "expires": decision["expires"]}

    def link_intent(self, current, intent_id, material):
        row, service = current["row"], self.service
        action, value = "original_upload_intent:" + intent_id, digest({"authorization_reference": current["reference"], "intent": material})
        with service.store.transaction() as db:
            previous = db.execute("SELECT payload_digest FROM audit WHERE review_id=? AND action=?", (row["id"], action)).fetchone()
            if previous and previous[0] != value: raise ApprovalError("original_upload_audit_conflict", 503)
            if not previous:
                db.execute("INSERT INTO audit(review_id,action,actor,client_id,created,payload_digest) VALUES(?,?,?,?,?,?)",
                           (row["id"], action, current["access"].actor, current["access"].client_id, service._now(), value))


class UploadOriginalPreviewHTTP:
    """Read-only initial preview before upload authorization or any upload."""
    def __init__(self, service, *, public_origin, enabled=False):
        checked = ReviewHTTPComponent(service, public_origin=public_origin, enabled=enabled)
        self.service, self.origin, self.host, self.enabled = service, public_origin, checked.host, enabled
    @staticmethod
    def error(status):
        data = b"Original upload preview unavailable"
        return Response(status, (("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store")), (data,))
    def handle(self, request):
        if self.enabled is not True: return self.error(404)
        try:
            found = PATH.fullmatch(request.path)
            if found is None: raise ApprovalError("upload_preview_not_found", 404)
            review_id, role, sha = found.groups()
            if request.method not in {"GET", "HEAD"}: raise ApprovalError("method_not_allowed", 405)
            headers = ReviewHTTPComponent._headers(request)
            if (headers.get("host") != self.host or headers.get("origin") not in {None, self.origin} or headers.get("sec-fetch-site") not in {None, "same-origin", "none"}):
                raise ApprovalError("same_origin_required", 403)
            if request.body or any(k in headers for k in ("authorization", "range", "transfer-encoding")) or headers.get("content-length", "0") != "0":
                raise ApprovalError("invalid_preview_request", 400)
            service = self.service; row = service._pending(review_id); cookie = headers.get("cookie", "")
            def live():
                a = service.access.for_browser(cookie, row["client_id"], PURPOSE); service._live_access(row, a)
                with service.store.read() as db:
                    if service.store.revoked(db, review_id): raise ApprovalError("review_revoked", 403)
                    d = db.execute("SELECT decision,expires FROM decisions WHERE review_id=?", (review_id,)).fetchone()
                    if d and d["decision"] == "deny": raise ApprovalError("review_denied", 403)
                    if service.clock() >= (d["expires"] if d else row["expires"]): raise ApprovalError("review_expired", 410)
                return a
            with service._browser_context(row, cookie):
                access = live(); expected = service.store.package(row).validate(access)
                with service.source.guard(access, PURPOSE, json.loads(row["target_json"]), phase="current") as fresh:
                    if fresh.package_digest != expected.package_digest: raise ApprovalError("upload_preview_source_changed")
                    ref = next((r for r in json.loads(fresh.proposal_json)["originals"] if r["role"] == role and r["sha256"] == sha), None)
                    if ref is None: raise ApprovalError("upload_preview_not_found", 404)
                    p = service.native_access.principal(access)
                    record = service.source.inputs.describe(p, ref["native_asset_id"], sha)
            def chunks():
                with service._browser_context(row, cookie):
                    for chunk in service.source.inputs.chunks(p, record): live(); yield chunk
            headers = (("Content-Type", record["mime"]), ("Content-Length", str(record["size"])), ("Content-Disposition", "inline"),
                       ("Cache-Control", "private, no-store"), ("Pragma", "no-cache"), ("Referrer-Policy", "no-referrer"),
                       ("Cross-Origin-Resource-Policy", "same-origin"), ("X-Content-Type-Options", "nosniff"),
                       ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; sandbox"), ("X-Asset-SHA256", sha))
            return Response(200, headers, () if request.method == "HEAD" else chunks())
        except Exception as error: return self.error(getattr(error, "status", 503))
