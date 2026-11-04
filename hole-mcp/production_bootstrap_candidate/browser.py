"""First authoring review, exact original grant and read-only originals."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
import json
import re

from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from production_access_candidate.access import ExistingOwnerAccess, ExistingClients, GrantBoundSessionAccess
from production_approval_candidate.contracts import ApprovalError, SCOPES, token_hash
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_approval_candidate.service import ReviewService
from production_authoring_candidate.authoring import PURPOSE
from production_authoring_candidate.review import AcceptanceAccess, ImageReviewService, ImageReviewHTTP
from production_delivery_candidate.delivery import Response

PREFIX = "/production/authoring-assets/"
PATH = re.compile(r"^/production/authoring-assets/(review_[0-9a-f]{32})/(identity|composition|outfit|environment)/([0-9a-f]{64})$")


class BrowserBoundOwnerAccess(ExistingOwnerAccess):
    """Reuse signed-bearer authentication; narrowly retain a bound browser read.

    No bearer is created/stored for a browser. A pending server row chooses its
    original client+opaque grant/session hash. Every browser operation rereads
    that exact original live grant plus native SSO/Generate/profile rights.
    This context is private server code, never a model-callable proof API.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._browser_request = ContextVar("initial_authoring_browser_" + str(id(self)), default=None)

    def _browser_current(self):
        held = self._browser_request.get()
        if held is None: raise ApprovalError("verified_browser_request_context_missing", 403)
        cookie, original = held
        result = self.browser(cookie)
        if not result: raise ApprovalError("current_browser_session_required", 403)
        identity, binding = result
        rows = self._rows("SELECT id,subject,binding,client_id,resource,scope,expires,revoked FROM grants WHERE id=? LIMIT 1", (original.grant_reference,))
        grant = self._grant(rows[0] if rows else None, identity=identity)
        if (grant != original or binding != grant.session_binding or identity["subject"] != grant.subject):
            raise ApprovalError("original_browser_grant_changed", 403)
        return grant

    @contextmanager
    def bind_browser(self, cookie, fixed_pending_client, fixed_pending_session_hash, verification_purpose="bind_task_plan"):
        if self._request.get() is not None or self._browser_request.get() is not None:
            raise ApprovalError("ambiguous_browser_request_context", 403)
        result = self.browser(cookie)
        if not result: raise ApprovalError("current_browser_session_required", 403)
        identity, binding = result
        # This resolves only the pending row's recorded client. The user/model
        # cannot supply one. Newest eligible grant differing from old pending
        # proof intentionally requires preparing a fresh review.
        if verification_purpose not in SCOPES: raise ApprovalError("original_review_purpose_required", 403)
        grant = super().client_current(identity, binding, fixed_pending_client, verification_purpose)
        expected = token_hash("original-grant-session.v1", binding + "\0" + grant.grant_reference)
        if expected != fixed_pending_session_hash: raise ApprovalError("original_browser_grant_mismatch", 403)
        marker = self._browser_request.set((cookie, grant))
        try:
            self._browser_current()
            yield
        finally: self._browser_request.reset(marker)

    def for_principal(self, principal):
        if self._request.get() is not None: return super().for_principal(principal)
        grant = self._browser_current()
        if (principal.subject, principal.tenant) != (grant.subject, grant.tenant) or not principal.scopes <= grant.scopes:
            raise ApprovalError("native_browser_owner_scope_mismatch", 403)
        return grant

    def client_current(self, identity, binding, client_id, purpose):
        if self._browser_request.get() is None: return super().client_current(identity, binding, client_id, purpose)
        grant = self._browser_current()
        if (identity.get("subject"), binding, client_id) != (grant.subject, grant.session_binding, grant.client_id):
            raise ApprovalError("original_browser_client_mismatch", 403)
        if purpose not in SCOPES or not SCOPES[purpose] <= grant.scopes: raise ApprovalError("original_review_scope_required", 403)
        return grant

    def principal(self, access):
        p = BatchPrincipal(access.tenant, access.subject, access.scopes, True, actor=access.actor, client_id=access.client_id)
        checked = GrantBoundSessionAccess(self, ExistingClients(self), self).for_principal(p, "bind_task_plan")
        if checked != access: raise ApprovalError("original_authoring_access_changed", 403)
        self.resolve(p, {"production.read", "production.bind", "generation.read", "generation.plan", "marketing.read"})
        return p

    def upload_proof(self, native_user_id):
        """Private native upload-authority callback; no model data establishes it.

        A cross-process native adapter is still required to call this existing
        signed request verifier safely. It never emits a bearer or grant ID.
        """
        held = self._request.get()
        if held is None: raise ApprovalError("original_bearer_upload_context_required", 403)
        p, grant = self.authenticate(held[0])
        self.for_principal(p)
        self.resolve(p, {"production.read", "generation.plan", "marketing.read"})
        if p.subject != "main." + native_user_id: raise ApprovalError("native_upload_owner_mismatch", 403)
        return self._upload_material(p, grant)

    @staticmethod
    def _upload_material(p, grant):
        return {"tenant": "main", "subject": p.subject, "owner": "Vincent", "role": "owner", "task_owner_id": "ceo",
                "client_id": grant.client_id, "actor": grant.actor or grant.subject,
                "grant_hash": token_hash("native-original-upload-grant.v1", grant.grant_reference),
                "session_hash": token_hash("native-original-upload-session.v1", grant.session_binding),
                "expires_at_ms": grant.expires_at * 1000}

    def receipt_proof(self, principal):
        grant = self.for_principal(principal)
        p = self.resolve(principal, {"production.read", "generation.plan", "marketing.read"})
        return self._upload_material(p, grant)


class BootstrapReviewService(ImageReviewService):
    def __init__(self, *args, native_access=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not isinstance(native_access, BrowserBoundOwnerAccess): raise ApprovalError("exact_browser_native_access_required", 503)
        self.native_access = native_access

    def _browser_context(self, row, cookie):
        if row["purpose"] != PURPOSE: raise ApprovalError("initial_authoring_purpose_required", 403)
        return self.native_access.bind_browser(cookie, row["client_id"], row["session_hash"])

    def browser_review(self, review_id, cookie_header):
        row = self._pending(review_id)
        with self._browser_context(row, cookie_header): return super().browser_review(review_id, cookie_header)

    def browser_decide(self, review_id, cookie_header, form):
        row = self._pending(review_id)
        with self._browser_context(row, cookie_header): return super().browser_decide(review_id, cookie_header, form)


class GrantReviewService(ReviewService):
    """Same browser principal bridge for the frozen binding/paid source only."""
    def __init__(self, *args, native_access=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not isinstance(native_access, BrowserBoundOwnerAccess): raise ApprovalError("exact_browser_native_access_required", 503)
        self.native_access = native_access
    def _context(self, row, cookie):
        if row["purpose"] not in SCOPES: raise ApprovalError("original_review_purpose_required", 403)
        return self.native_access.bind_browser(cookie, row["client_id"], row["session_hash"], row["purpose"])
    def browser_review(self, review_id, cookie_header):
        row = self._pending(review_id)
        with self._context(row, cookie_header): return super().browser_review(review_id, cookie_header)
    def browser_decide(self, review_id, cookie_header, form):
        row = self._pending(review_id)
        with self._context(row, cookie_header): return super().browser_decide(review_id, cookie_header, form)


class AuthoringPreviews:
    def __init__(self, native_input_preview, principal_factory): self.inputs, self.principal_factory = native_input_preview, principal_factory
    def path(self, access, native_asset_id, sha):
        if self.inputs is None or self.principal_factory is None: raise ApprovalError("initial_authoring_preview_missing", 503)
        self.inputs.describe(self.principal_factory(access), native_asset_id, sha)
        # The frozen source contract binds this internal path. The renderer
        # adds the immutable review/role binding without changing the proposal.
        return "/production/review-assets/" + native_asset_id + "/" + sha


class BootstrapReviewHTTP(ImageReviewHTTP):
    @staticmethod
    def _render(path, review):
        html = ImageReviewHTTP._render(path, review)
        for ref in json.loads(review["package"].source_json)["preview_paths"]:
            target = PREFIX + review["row"]["id"] + "/" + ref["role"] + "/" + ref["sha256"]
            html = html.replace(ref["path"], target)
        return html


class AuthoringPreviewHTTP:
    """No route/listener installed. GET/HEAD never append a journal row."""
    def __init__(self, service, inputs, *, public_origin, enabled=False):
        checked = ReviewHTTPComponent(service, public_origin=public_origin, enabled=enabled)
        self.service, self.inputs, self.host, self.origin, self.enabled = service, inputs, checked.host, public_origin, enabled

    @staticmethod
    def error(status):
        data = b"Authoring original unavailable"
        return Response(status, (("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store")), (data,))

    def handle(self, request):
        if self.enabled is not True: return self.error(404)
        try:
            found = PATH.fullmatch(request.path)
            if found is None: raise ApprovalError("authoring_preview_not_found", 404)
            review_id, role, sha = found.groups()
            if request.method not in {"GET", "HEAD"}: raise ApprovalError("method_not_allowed", 405)
            headers = ReviewHTTPComponent._headers(request)
            if (headers.get("host") != self.host or headers.get("origin") not in {None, self.origin} or
                    headers.get("sec-fetch-site") not in {None, "same-origin", "none"}): raise ApprovalError("same_origin_required", 403)
            if request.body or any(k in headers for k in ("authorization", "range", "transfer-encoding")) or headers.get("content-length", "0") != "0":
                raise ApprovalError("invalid_preview_request", 400)
            row = self.service._pending(review_id)
            cookie = headers.get("cookie", "")
            with self.service._browser_context(row, cookie):
                a = self.service.access.for_browser(cookie, row["client_id"], PURPOSE)
                self.service._live_access(row, a)
                with self.service.store.read() as db:
                    if self.service.store.revoked(db, row["id"]): raise ApprovalError("review_revoked", 403)
                    decision = db.execute("SELECT decision FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                    if decision and decision[0] == "deny": raise ApprovalError("review_denied", 403)
                    if not decision and self.service.clock() >= row["expires"]: raise ApprovalError("review_expired", 410)
                expected = self.service.store.package(row).validate(a)
                # Do not call _fresh(): its mismatch path writes a revocation.
                # A preview is strictly read-only; POST/current proof handles it.
                with self.service.source.guard(a, PURPOSE, json.loads(row["target_json"]), phase="current") as fresh:
                    if fresh.package_digest != expected.package_digest: raise ApprovalError("authoring_source_changed")
                    refs = [r for r in json.loads(fresh.proposal_json)["references"] if r["role"] == role and r["sha256"] == sha]
                    if len(refs) != 1: raise ApprovalError("authoring_preview_not_found", 404)
                    p = self.service.native_access.principal(a)
                    record = self.inputs.describe(p, refs[0]["native_asset_id"], sha)
            def chunks():
                with self.service._browser_context(row, cookie):
                    for chunk in self.inputs.chunks(p, record):
                        again = self.service.access.for_browser(cookie, row["client_id"], PURPOSE)
                        self.service._live_access(row, again)
                        with self.service.store.read() as db:
                            if self.service.store.revoked(db, row["id"]): raise ApprovalError("review_revoked", 403)
                        yield chunk
            out = (("Content-Type", record["mime"]), ("Content-Length", str(record["size"])), ("Content-Disposition", "inline"),
                   ("Cache-Control", "private, no-store"), ("Pragma", "no-cache"), ("Referrer-Policy", "no-referrer"),
                   ("X-Content-Type-Options", "nosniff"), ("Cross-Origin-Resource-Policy", "same-origin"),
                   ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; sandbox"), ("X-Asset-SHA256", sha))
            return Response(200, out, () if request.method == "HEAD" else chunks())
        except ApprovalError as error: return self.error(error.status)
        except Exception as error: return self.error(getattr(error, "status", 503))
