"""Immutable owner image drafts. No author-supplied approval/QA facts accepted."""
from contextlib import contextmanager
from dataclasses import asdict
import copy
import hashlib
import json
import re
import time

from production_approval_candidate.contracts import ApprovalError, canonical, digest, identifier
from production_approval_candidate.store import ApprovalStore, SCHEMA as REVIEW_SCHEMA
from production_media_candidate.media_pipeline.download import OwnerContext
from production_media_candidate.media_pipeline.image import MODEL, ROLES, SETTINGS, compile_image
from production_native_candidate.authority import IMAGE_KEYS
from production_native_candidate.contracts import OwnedImageRecord
from production_native_candidate.media_bridge import AcceptedAssetFact, ImageMediaFacts

PURPOSE = "accept_image_plan"
CHECKS = {"identity": "I inspected and accept this exact identity reference.",
          "composition": "I inspected and accept this exact source composition and geometry.",
          "outfit": "I inspected and accept this exact person-free outfit reference.",
          "environment": "I inspected and accept this exact person-free environment reference."}
SCHEMA = REVIEW_SCHEMA + """
INSERT INTO meta VALUES('authoring_schema','owner-image-authoring.v1');
CREATE TABLE image_drafts(
 id TEXT PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,canonical_key TEXT NOT NULL,
 native_plan_id TEXT NOT NULL,revision INTEGER NOT NULL,request_id TEXT NOT NULL,
 request_digest TEXT NOT NULL,packet_digest TEXT NOT NULL,packet_json TEXT NOT NULL,
 UNIQUE(tenant,subject,canonical_key,revision),UNIQUE(tenant,subject,request_id));
CREATE TRIGGER image_drafts_no_update BEFORE UPDATE ON image_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER image_drafts_no_delete BEFORE DELETE ON image_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""


class DraftStore(ApprovalStore):
    def __init__(self, database, *, admission=None):
        super().__init__(database, admission=admission)
        with self.read() as db:
            triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            version = db.execute("SELECT value FROM meta WHERE name='authoring_schema'").fetchone()
            columns = {r[1] for r in db.execute("PRAGMA table_info(image_drafts)")}
            if (not version or version[0] != "owner-image-authoring.v1" or
                    columns != {"id", "tenant", "subject", "canonical_key", "native_plan_id", "revision", "request_id", "request_digest", "packet_digest", "packet_json"} or
                    not {"image_drafts_no_update", "image_drafts_no_delete"} <= triggers):
                raise ApprovalError("authoring_schema_not_provisioned", 503)

    def packet(self, principal, draft_id):
        identifier(draft_id)
        with self.read() as db:
            row = db.execute("SELECT * FROM image_drafts WHERE id=? AND tenant=? AND subject=?", (draft_id, principal.tenant, principal.subject)).fetchone()
        if row is None: raise ApprovalError("image_draft_not_found", 404)
        try:
            packet = json.loads(row["packet_json"])
            if (canonical(packet) != row["packet_json"] or digest(packet) != row["packet_digest"] or packet["draft_id"] != row["id"] or
                    packet["owner"] != {"tenant": principal.tenant, "subject": principal.subject} or
                    packet["revision"] != row["revision"] or packet["request"]["native_plan_id"] != row["native_plan_id"] or
                    packet["proposal"]["task"]["canonical_task_key"] != row["canonical_key"] or
                    digest({"request": packet["request"], "expected_revision": packet["revision"] - 1}) != row["request_digest"]): raise ValueError()
        except (ValueError, KeyError, TypeError): raise ApprovalError("image_draft_integrity_failed", 503) from None
        return row, packet

    def latest(self, db, principal, key):
        return db.execute("SELECT * FROM image_drafts WHERE tenant=? AND subject=? AND canonical_key=? ORDER BY revision DESC LIMIT 1",
                          (principal.tenant, principal.subject, key)).fetchone()

    def package(self, row):
        if row is not None and row["purpose"] == PURPOSE:
            from .review import AcceptancePackage
            package = AcceptancePackage(row["purpose"], row["target_json"], row["proposal_json"], row["view_json"], row["source_json"])
            if package.package_digest != row["package_digest"] or package.proposal_digest != row["proposal_digest"]:
                raise ApprovalError("approval_integrity_failed", 503)
            return package
        return super().package(row)


class ImageAuthoring:
    def __init__(self, store, context, originals, uploads, principal_resolver, source_pins, *, pool, max_cost, unit,
                 operator_upload_hosts=(), enabled=False, clock=time.time):
        self.store, self.context, self.originals, self.uploads = store, context, originals, uploads
        self.resolve, self.source_pins = principal_resolver, source_pins
        self.pool, self.max_cost, self.unit, self.hosts = pool, max_cost, unit, tuple(operator_upload_hosts)
        self.enabled, self.clock, self.acceptances = enabled, clock, None

    def _owner(self, principal):
        if self.enabled is not True: raise ApprovalError("image_authoring_disabled", 503)
        if self.resolve is None: raise ApprovalError("native_owner_resolver_missing", 503)
        p = self.resolve(principal)
        if (p.tenant, p.subject) != (principal.tenant, principal.subject): raise ApprovalError("native_owner_mismatch", 403)
        return p

    @staticmethod
    def validate(request):
        required = {"origin", "task_id", "native_plan_id", "queue_id", "ec_id", "instruction", "prompt", "references"}
        if not isinstance(request, dict) or set(request) != required: raise ApprovalError("closed_image_draft_required", 400)
        if request["origin"] not in {"marketing", "self"}: raise ApprovalError("invalid_origin", 400)
        for key in ("task_id", "native_plan_id", "queue_id", "ec_id"): identifier(request[key])
        for key, maximum in (("instruction", 8000), ("prompt", 20000)):
            if not isinstance(request[key], str) or not request[key] or request[key] != request[key].strip() or len(request[key]) > maximum:
                raise ApprovalError("exact_image_text_required", 400)
            if re.search(r"\b(?:hfm_|hd_|sk-)[A-Za-z0-9_-]{20,}", request[key]): raise ApprovalError("image_text_contains_credential_pattern", 400)
        refs = request["references"]
        if not isinstance(refs, list) or len(refs) != 4: raise ApprovalError("four_native_role_assets_required", 400)
        for role, ref in zip(ROLES, refs):
            if not isinstance(ref, dict) or set(ref) != {"role", "native_asset_id"} or ref["role"] != role:
                raise ApprovalError("exact_native_role_order_required", 400)
            identifier(ref["native_asset_id"])

    @contextmanager
    def build(self, principal, request, revision):
        self.validate(request)
        p = self._owner(principal)
        if self.uploads is None: raise ApprovalError("native_original_upload_receipts_missing", 503)
        if self.source_pins is None: raise ApprovalError("native_image_source_pins_missing", 503)
        if type(self.max_cost) is not int or not 1 <= self.max_cost <= 10**12: raise ApprovalError("configured_image_cost_bound_required", 503)
        identifier(self.pool); identifier(self.unit)
        with self.context.guard(p, request) as context:
            references, inputs, upload_rows = [], [], []
            for ref in request["references"]:
                mime, chunks = self.originals.asset(p, ref["native_asset_id"])
                if mime not in {"image/png", "image/jpeg", "image/webp"}: raise ApprovalError("original_image_required")
                hashed, size = hashlib.sha256(), 0
                for chunk in chunks:
                    if not isinstance(chunk, bytes): raise ApprovalError("original_byte_stream_required", 503)
                    size += len(chunk)
                    if size > 64 * 1024 * 1024: raise ApprovalError("original_image_size_limit")
                    hashed.update(chunk)
                if size < 1: raise ApprovalError("empty_original_image")
                sha = hashed.hexdigest()
                upload = self.uploads.receipt(p, ref["native_asset_id"], ref["role"], sha)
                inputs.append({"role": ref["role"], "asset_id": "asset_" + sha, "sha256": sha})
                references.append({**ref, "sha256": sha, "bytes": size, "mime": mime, "owner_acceptance_required": CHECKS[ref["role"]]})
                upload_rows.append(upload)
            base = {"owner": {"tenant": p.tenant, "subject": p.subject}, "request": copy.deepcopy(request), "revision": revision,
                    "context": context, "references": references, "upload_receipts": [asdict(x) for x in upload_rows]}
            if len(canonical(base).encode()) > 150000: raise ApprovalError("image_draft_size_limit", 413)
            seed = digest(base); draft_id = "idraft_" + seed
            owner_reference, prompt_reference = "image_owner_" + seed, "accepted_prompt_" + seed
            qa = context["qa_profile"]
            images, facts_rows, compiles = [], [], []
            for candidate in (1, 2, 3):
                image = {"key": "image_" + seed[:32] + "_c" + str(candidate), "ec_id": request["ec_id"], "candidate": candidate,
                         "pool": self.pool, "max_cost": self.max_cost, "unit": self.unit, "prompt": request["prompt"], "negative_prompt": "",
                         "settings": dict(SETTINGS), "inputs": copy.deepcopy(inputs), "native_queue_id": request["queue_id"]}
                # Only a digest forecast of the future accepted facts exists
                # before browser confirmation. No AcceptedAssetFact is emitted.
                forecast = [{"tenant": p.tenant, "subject": p.subject, "asset_id": x["asset_id"], "sha256": x["sha256"], "role": x["role"],
                             "receipt_reference": "accepted_asset_" + digest({"draft": seed, "role": x["role"], "sha256": x["sha256"]}),
                             "original_bytes_verified": True, "ownership_verified": True,
                             "identity_accepted": x["role"] == "identity", "source_geometry_accepted": x["role"] == "composition",
                             "person_free_accepted": x["role"] in {"outfit", "environment"}} for x in inputs]
                asset_digest = digest({"accepted_assets": forecast, "uploads": [{k: v for k, v in asdict(x).items() if k != "url"} for x in upload_rows],
                                       "prompt_acceptance_reference": prompt_reference})
                image["evidence"] = {"schema": "native-saved-image-request.v1", "task_brief_digest": context["task"]["canonical_brief"]["brief_digest"],
                                     "creative_digest": context["creative_digest"], "creative_revision": context["creative_revision"],
                                     "episode_digest": context["episode_digest"], "route_digest": context["route_digest"], "prompt_digest": digest(request["prompt"]),
                                     "qa_profile_digest": digest(qa), "asset_receipts_digest": asset_digest, "receipt_reference": "image_request_" + digest({"seed": seed, "candidate": candidate})}
                compiled_request = {k: image[k] for k in ("key", "ec_id", "candidate", "pool", "max_cost", "unit", "prompt", "negative_prompt", "settings", "inputs")}
                compiled_request.update(stage="first_frame", route="image_composite", provider="wavespeed", model=MODEL)
                compiled = compile_image(compiled_request, upload_rows, OwnerContext(p.tenant, p.subject), self.source_pins(), self.hosts, now=self.clock())
                images.append(image); compiles.append(compiled.public_receipt())
                facts_rows.append({"asset_fact_forecast": forecast, "prompt_reference": prompt_reference,
                                   "native_request_digest": digest({k: image[k] for k in IMAGE_KEYS - {"evidence"}})})
            plan = context["native_plan"]
            proof = {"schema": "native-owned-image-plan.v1", "tenant": p.tenant, "subject": p.subject, "native_plan_id": plan["id"],
                     "native_plan_digest": plan["digest"], "receipt_reference": owner_reference, "scope": "native_creator_private_generate",
                     "image_requests_digest": digest(tuple(images)), "qa_profile_digest": digest(qa), "creative_mode": context["creative_mode"]}
            task = context["task"]
            proposal = {"schema": "production-image-plan-acceptance.v1", "owner": base["owner"], "draft_id": draft_id, "draft_revision": revision,
                        "task": {"origin": request["origin"], "task_id": request["task_id"], "task_revision": task["task_revision"],
                                 "canonical_task_key": task["canonical_origin"]["canonical_task_key"], "source_lineage_digest": task["source_lineage_digest"]},
                        "brief": task["canonical_brief"], "native_plan": {"id": plan["id"], "digest": plan["digest"]},
                        "owner_receipt": proof, "images": images, "references": references, "source_gates": context["source_gates"],
                        "qa_profile": qa, "compile_receipts": compiles,
                        "acceptance": {"prompt": request["prompt"], "prompt_sha256": hashlib.sha256(request["prompt"].encode()).hexdigest(),
                                       "role_checks": CHECKS, "not_experiment_or_spending_approval": True}}
            packet = {**base, "draft_id": draft_id, "proposal": proposal, "images": images, "owner_proof": proof, "facts": facts_rows}
            yield p, packet

    def draft(self, principal, request, expected_revision, request_id):
        identifier(request_id)
        if type(expected_revision) is not int or not 0 <= expected_revision < 9007199254740991:
            raise ApprovalError("invalid_draft_revision", 400)
        with self.build(principal, request, expected_revision + 1) as (p, packet):
            key = packet["proposal"]["task"]["canonical_task_key"]
            with self.store.transaction() as db:
                prior = db.execute("SELECT id,request_digest FROM image_drafts WHERE tenant=? AND subject=? AND request_id=?", (p.tenant, p.subject, request_id)).fetchone()
                request_hash = digest({"request": request, "expected_revision": expected_revision})
                if prior:
                    if prior["request_digest"] != request_hash: raise ApprovalError("draft_request_id_conflict")
                    row, saved = self.store.packet(p, prior["id"])
                    return self.public(saved)
                latest = self.store.latest(db, p, key)
                other = db.execute("SELECT canonical_key FROM image_drafts WHERE tenant=? AND subject=? AND native_plan_id=? AND canonical_key<>? LIMIT 1",
                                   (p.tenant, p.subject, request["native_plan_id"], key)).fetchone()
                if other: raise ApprovalError("native_base_plan_already_bound_to_other_image_task")
                if (latest["revision"] if latest else 0) != expected_revision: raise ApprovalError("stale_draft_revision")
                if latest and db.execute("SELECT 1 FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.purpose=? AND d.decision='approve' AND p.target_json=? LIMIT 1",
                                        (PURPOSE, canonical({"draft_id": latest["id"]}))).fetchone():
                    raise ApprovalError("accepted_image_plan_is_immutable")
                db.execute("INSERT INTO image_drafts VALUES(?,?,?,?,?,?,?,?,?,?)", (packet["draft_id"], p.tenant, p.subject, key,
                           request["native_plan_id"], expected_revision + 1, request_id, request_hash, digest(packet), canonical(packet)))
            return self.public(packet)

    @staticmethod
    def public(packet):
        return {"draft_id": packet["draft_id"], "revision": packet["revision"], "proposal_digest": digest(packet["proposal"]),
                "native_plan_id": packet["request"]["native_plan_id"], "canonical_task_key": packet["proposal"]["task"]["canonical_task_key"],
                "state": "awaiting_owner_browser_acceptance", "references": packet["references"], "paid_calls": 0, "ready_for_generation": False}

    def accepted(self, principal, native_plan_id):
        p = self._owner(principal)
        with self.store.read() as db:
            rows = db.execute("SELECT id FROM image_drafts WHERE tenant=? AND subject=? AND native_plan_id=? ORDER BY revision DESC LIMIT 2", (p.tenant, p.subject, native_plan_id)).fetchall()
        if not rows or self.acceptances is None: raise ApprovalError("exact_owner_image_acceptance_missing", 403)
        row, packet = self.store.packet(p, rows[0]["id"])
        self.acceptances.require_current(principal, packet)
        return p, packet

    def read_owned(self, principal, native_plan_id):
        _, packet = self.accepted(principal, native_plan_id)
        context = packet["context"]
        return OwnedImageRecord(copy.deepcopy(context["native_plan"]), copy.deepcopy(packet["owner_proof"]),
                                tuple(copy.deepcopy(packet["images"])), context["creative_mode"], copy.deepcopy(context["qa_profile"]))

    def read(self, principal, native_plan_id, job_key):
        p, packet = self.accepted(principal, native_plan_id)
        index = next((i for i, image in enumerate(packet["images"]) if image["key"] == job_key), None)
        if index is None: raise ApprovalError("owned_image_request_not_found", 404)
        from production_media_candidate.media_pipeline.image import VerifiedUploadReceipt
        facts, context = packet["facts"][index], packet["context"]
        # Only after exact genuine current browser receipt do these become facts.
        assets = tuple(AcceptedAssetFact(**row) for row in facts["asset_fact_forecast"])
        uploads = tuple(VerifiedUploadReceipt(**row) for row in packet["upload_receipts"])
        return ImageMediaFacts(p.tenant, p.subject, native_plan_id, context["native_plan"]["digest"], facts["native_request_digest"],
                              context["task"]["canonical_brief"]["brief_digest"], context["creative_digest"], hashlib.sha256(packet["request"]["prompt"].encode()).hexdigest(),
                              facts["prompt_reference"], assets, uploads)
