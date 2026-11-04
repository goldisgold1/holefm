"""Pure adapter to the peer's real source-pinned native image compiler.

Only internal app-owned fact factories may supply these dataclasses. Neither a
tool's booleans nor an asset-shaped ID proves ownership, bytes or accepted QA.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import time
from typing import Protocol

from production_media_candidate.media_pipeline.download import OwnerContext
from production_media_candidate.media_pipeline.image import compile_image, MODEL, VerifiedUploadReceipt
from production_media_candidate.media_pipeline.policy import MediaError
from generation_candidate.batch_mcp.validation import digest
from .authority import IMAGE_KEYS, ROLES
from .contracts import closed, fail, identifier, sha


@dataclass(frozen=True)
class AcceptedAssetFact:
    tenant: str
    subject: str
    asset_id: str
    sha256: str
    role: str
    receipt_reference: str
    original_bytes_verified: bool
    ownership_verified: bool
    # Saved accepted native QA facts; these are not computed or inferred here.
    identity_accepted: bool = False
    source_geometry_accepted: bool = False
    person_free_accepted: bool = False


@dataclass(frozen=True)
class ImageMediaFacts:
    tenant: str
    subject: str
    native_plan_id: str
    native_plan_digest: str
    native_request_digest: str
    brief_digest: str
    creative_digest: str
    prompt_sha256: str
    prompt_acceptance_reference: str
    assets: tuple[AcceptedAssetFact, ...]
    uploads: tuple[VerifiedUploadReceipt, ...]


class MediaFactSource(Protocol):
    def read(self, principal, native_plan_id: str, job_key: str) -> ImageMediaFacts:
        """Bounded trusted native accepted prompt/asset/upload receipt store.

        No constructor, file download, asset import, provider upload or refresh.
        This factory is absent in the currently inspected legacy native app.
        """


def asset_facts_digest(facts):
    # Private URLs are transport fields. This digest covers the byte/owner/role
    # and upload-store receipts, including their expiry, without returning URLs.
    return digest({"accepted_assets": [asdict(x) for x in facts.assets],
                   "uploads": [{k: v for k, v in asdict(x).items() if k != "url"} for x in facts.uploads],
                   "prompt_acceptance_reference": facts.prompt_acceptance_reference})


class ReceiptImageCompiler:
    def __init__(self, facts, source_pins_factory, operator_upload_hosts, *, clock=time.time):
        self.facts, self.source_pins_factory = facts, source_pins_factory
        self.operator_upload_hosts, self.clock = tuple(operator_upload_hosts), clock

    def __call__(self, p, image, record):
        facts = self.facts.read(p, record.native_plan["id"], image["key"])
        if not isinstance(facts, ImageMediaFacts): fail("trusted_native_media_fact_factory_required", 503)
        request_digest = digest({k: image[k] for k in IMAGE_KEYS - {"evidence"}})
        if (facts.tenant, facts.subject, facts.native_plan_id, facts.native_plan_digest, facts.native_request_digest) != (
                p.tenant, p.subject, record.native_plan["id"], record.native_plan["digest"], request_digest):
            fail("native_media_receipt_owner_or_plan_mismatch", 403)
        if (facts.brief_digest != image["evidence"]["task_brief_digest"] or
                facts.creative_digest != image["evidence"]["creative_digest"] or
                facts.prompt_sha256 != hashlib.sha256(image["prompt"].encode()).hexdigest()):
            fail("native_accepted_prompt_evidence_stale")
        identifier(facts.prompt_acceptance_reference)
        if len(facts.assets) != 4 or len(facts.uploads) != 4: fail("native_original_asset_facts_missing")
        for role, reference, fact in zip(ROLES, image["inputs"], facts.assets):
            if not isinstance(fact, AcceptedAssetFact): fail("trusted_native_asset_fact_required", 503)
            if (fact.tenant, fact.subject, fact.role, fact.asset_id, fact.sha256) != (
                    p.tenant, p.subject, role, reference["asset_id"], reference["sha256"]):
                fail("native_asset_fact_owner_or_hash_mismatch", 403)
            sha(fact.sha256); identifier(fact.receipt_reference)
            if fact.original_bytes_verified is not True or fact.ownership_verified is not True:
                fail("native_original_asset_fact_not_verified")
            if role == "identity" and fact.identity_accepted is not True: fail("native_identity_evidence_missing")
            if role == "composition" and fact.source_geometry_accepted is not True: fail("native_source_geometry_evidence_missing")
            if role in {"outfit", "environment"} and fact.person_free_accepted is not True:
                fail("native_person_free_reference_evidence_missing")
        receipts_digest = asset_facts_digest(facts)
        if image["evidence"]["asset_receipts_digest"] != receipts_digest: fail("native_asset_receipts_changed")
        # The trusted source pin factory must verify actual local code source,
        # not return these constants as an assertion. The media compiler also
        # requires the exact currently reviewed three native function hashes.
        pins = self.source_pins_factory()
        request = {k: image[k] for k in ("key", "ec_id", "candidate", "prompt", "negative_prompt", "settings", "inputs",
                                       "pool", "max_cost", "unit")}
        request.update(stage="first_frame", route="image_composite", provider="wavespeed", model=MODEL)
        try:
            compiled = compile_image(request, facts.uploads, OwnerContext(p.tenant, p.subject, True), pins,
                                     self.operator_upload_hosts, now=self.clock())
        except MediaError as e:
            fail("native_image_compile_blocked:" + e.code)
        if compiled.key != image["key"] or compiled.ec_id != image["ec_id"]:
            fail("native_image_compile_identity_mismatch", 503)
        # The public compiler receipt has no transport URLs. Bind its fingerprint
        # to native source evidence; never expose the private provider payload.
        compiler_digest = digest(compiled.public_receipt())
        return {"schema": "native-image-compile-receipt.v1", "request_digest": request_digest,
                "asset_receipts_digest": receipts_digest, "receipt_reference": "ic_" + compiler_digest}
