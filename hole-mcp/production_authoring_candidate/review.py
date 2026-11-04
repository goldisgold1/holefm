"""Narrow accept_image_plan policy extension; frozen decision core unchanged."""
from contextlib import contextmanager
from dataclasses import replace
from html import escape
import json
import re

from production_approval_candidate.contracts import ApprovalError, Package, canonical, digest, identifier
from production_approval_candidate.http_component import Response, ReviewHTTPComponent
from production_approval_candidate.service import ReviewService
from .authoring import PURPOSE, CHECKS


class AcceptanceAccess:
    """Same existing authorized binding/planning scopes; no grant expansion."""
    def __init__(self, reviewed_session_access): self.base = reviewed_session_access
    @staticmethod
    def _purpose(purpose):
        if purpose != PURPOSE: raise ApprovalError("image_acceptance_purpose_required", 400)
    def for_principal(self, p, purpose):
        self._purpose(purpose)
        return self.base.for_principal(p, "bind_task_plan")
    def for_browser(self, cookie, client_id, purpose):
        self._purpose(purpose)
        return self.base.for_browser(cookie, client_id, "bind_task_plan")


class AcceptancePackage(Package):
    def validate(self, access):
        try:
            proposal, view = json.loads(self.proposal_json), json.loads(self.view_json)
            for raw in (self.target_json, self.proposal_json, self.view_json, self.source_json):
                if canonical(json.loads(raw)) != raw: raise ValueError()
            if sum(len(raw.encode()) for raw in (self.target_json, self.proposal_json, self.view_json, self.source_json)) > 160000: raise ValueError()
            if self.purpose != PURPOSE or proposal["schema"] != "production-image-plan-acceptance.v1": raise ValueError()
            if proposal["owner"] != {"tenant": access.tenant, "subject": access.subject}: raise ValueError()
            if set(view) != {"task", "brief", "native_plan", "ordered_subset", "costs", "caps", "instruction", "effects"}: raise ValueError()
            if view["ordered_subset"] != proposal["images"] or proposal["acceptance"]["role_checks"] != CHECKS: raise ValueError()
            if any(view[k] != proposal[k] for k in ("task", "brief", "native_plan")): raise ValueError()
            if view["effects"] != {"accept_exact_prompt_and_role_references": True, "paid_approval": False, "dispatch": False,
                                   "publication": False, "experiment_decision": False, "stage_change": False}: raise ValueError()
        except (ValueError, TypeError, KeyError): raise ApprovalError("invalid_owner_image_review_package", 503) from None
        return self


class ImageReviewSource:
    def __init__(self, authoring, principal_factory, *, previews=None):
        self.authoring, self.principal_factory, self.previews = authoring, principal_factory, previews

    @contextmanager
    def guard(self, access, purpose, target, *, phase):
        if purpose != PURPOSE or not isinstance(target, dict) or set(target) != {"draft_id"}:
            raise ApprovalError("image_acceptance_target_required", 400)
        if self.previews is None: raise ApprovalError("authenticated_original_browser_preview_missing", 503)
        if self.principal_factory is None: raise ApprovalError("native_principal_factory_missing", 503)
        p = self.principal_factory(access)
        if (p.tenant, p.subject) != (access.tenant, access.subject): raise ApprovalError("native_owner_mismatch", 403)
        row, saved = self.authoring.store.packet(p, target["draft_id"])
        with self.authoring.store.read() as db:
            latest = self.authoring.store.latest(db, p, row["canonical_key"])
            if latest["id"] != row["id"]: raise ApprovalError("stale_image_draft_revision")
        with self.authoring.build(p, saved["request"], saved["revision"]) as (_, fresh):
            if phase == "prepare" and digest(fresh["proposal"]) != digest(saved["proposal"]):
                raise ApprovalError("stale_image_draft_source")
            proposal = fresh["proposal"]
            # preview URLs are a fixed server-owned, authenticated native-byte
            # route supplied by reviewed integration, never a request selector.
            preview_paths = []
            for reference in fresh["references"]:
                path = self.previews.path(access, reference["native_asset_id"], reference["sha256"])
                expected = "/production/review-assets/" + reference["native_asset_id"] + "/" + reference["sha256"]
                if path != expected: raise ApprovalError("fixed_authenticated_preview_path_required", 503)
                preview_paths.append({"role": reference["role"], "native_asset_id": reference["native_asset_id"],
                                      "sha256": reference["sha256"], "path": path})
            costs = {}
            for image in fresh["images"]: costs[image["unit"]] = costs.get(image["unit"], 0) + image["max_cost"]
            view = {"task": proposal["task"], "brief": proposal["brief"], "native_plan": proposal["native_plan"],
                    "ordered_subset": proposal["images"], "costs": costs,
                    "caps": {"paid_approval_required_separately": True, "reservation_created": False},
                    "instruction": {"owner_instruction": saved["request"]["instruction"], "required_role_acceptances": CHECKS,
                                    "accepted_prompt": saved["request"]["prompt"]},
                    "effects": {"accept_exact_prompt_and_role_references": True, "paid_approval": False, "dispatch": False,
                                "publication": False, "experiment_decision": False, "stage_change": False}}
            package = AcceptancePackage(PURPOSE, canonical(target), canonical(proposal), canonical(view),
                                        canonical({"source_digest": digest(fresh["context"]), "preview_paths": preview_paths}))
            yield package.validate(access)


class ImageReviewService(ReviewService):
    def prepare(self, principal, purpose, target, request_id):
        self._ready(); identifier(request_id)
        if purpose != PURPOSE: raise ApprovalError("image_acceptance_purpose_required", 400)
        access = self.access.for_principal(principal, purpose)
        with self.source.guard(access, purpose, target, phase="prepare") as package:
            package.validate(access)
            if self.access.for_principal(principal, purpose) != access: raise ApprovalError("current_access_changed", 403)
            now = self._now(); expiry = min(now + self.review_ttl, access.expires_at)
            if expiry <= now: raise ApprovalError("current_access_required", 403)
            row = self.store.prepare(access, package, request_id, now, expiry)
        return {"review_id": row["id"], "purpose": PURPOSE, "proposal_digest": row["proposal_digest"], "expires_at": row["expires"], "decision_recorded": False, "paid_calls": 0}


class ImageReviewHTTP(ReviewHTTPComponent):
    def handle(self, request):
        result = super().handle(request)
        if result.status != 200: return result
        headers = [(key, value.replace("default-src 'none';", "default-src 'none'; img-src 'self';") if key == "Content-Security-Policy" else value)
                   for key, value in result.headers]
        return Response(result.status, tuple(headers), result.body)

    @staticmethod
    def _render(path, review):
        source = json.loads(review["package"].source_json)
        media = ["<section><h2>Inspect each exact original reference</h2><p>Confirm only after inspecting all four originals and the exact prompt. This is creative acceptance, not spending approval.</p>"]
        for ref in source["preview_paths"]:
            media += ["<figure><figcaption>" + escape(ref["role"]) + " · SHA256 " + escape(ref["sha256"]) + "</figcaption>",
                      '<img style="max-width:100%;max-height:360px" src="' + escape(ref["path"], quote=True) + '" alt="Exact ' + escape(ref["role"], quote=True) + ' original">',
                      "<p>" + escape(CHECKS[ref["role"]]) + "</p></figure>"]
        media.append("</section>")
        base = ReviewHTTPComponent._render(path, review)
        base = base.replace("Review task and plan binding", "Accept exact image plan and references")
        base = base.replace("Confirm this binding only", "Accept this exact prompt and all displayed references")
        base = base.replace("This binds the displayed task, brief and plan. It does not approve spending.", "This accepts only this exact image plan, prompt and reference facts. It does not approve spending or create the later task binding.")
        return base.replace('<form method="post"', "".join(media) + '<form method="post"') if review["form"] else base


class PlanAcceptanceReader:
    """Owner fact admission, purpose-exact and separate from binding/paid proof."""
    def __init__(self, review_service): self.service = review_service

    def require_current(self, principal, packet):
        service = self.service
        service._ready()
        access = service.access.for_principal(principal, PURPOSE)
        proposal_digest = digest(packet["proposal"])
        with service.store.read() as db:
            rows = db.execute("SELECT p.id FROM pending p JOIN decisions d ON p.id=d.review_id WHERE p.tenant=? AND p.subject=? AND p.client_id=? "
                              "AND p.session_hash=? AND p.purpose=? AND p.proposal_digest=? AND d.decision='approve' ORDER BY d.created DESC LIMIT 4",
                              (access.tenant, access.subject, access.client_id, access.session_hash, PURPOSE, proposal_digest)).fetchall()
        for entry in rows:
            row = service.store.pending(entry["id"])
            with service.store.read() as db:
                if service.store.revoked(db, row["id"]): continue
                decision = db.execute("SELECT * FROM decisions WHERE review_id=?", (row["id"],)).fetchone()
                service.store.verified_decision(decision, row)
            with service._fresh(row, access, phase="current"):
                service._live_access(row, service.access.for_principal(principal, PURPOSE))
                with service.store.read() as db:
                    if service.store.revoked(db, row["id"]): continue
                return json.loads(decision["confirmation_json"])
        raise ApprovalError("exact_owner_image_acceptance_missing", 403)
