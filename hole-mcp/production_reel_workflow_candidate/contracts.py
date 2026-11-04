from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re

from generation_candidate.batch_mcp.validation import canonical, digest

SHA = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
RV_PURPOSE = "accept_local_rv_plan"


class WorkflowError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(value, code):
    if not value:
        raise WorkflowError(code)


def identifier(value):
    require(isinstance(value, str) and ID.fullmatch(value), "invalid_native_identifier")
    return value


def sha(value):
    require(isinstance(value, str) and SHA.fullmatch(value), "invalid_hash")
    return value


@dataclass(frozen=True)
class VideoInput:
    """A trusted factory's original-byte, owner and QA receipt; never an MCP arg.

    Paths/URLs stay private. Metadata must come from a hash-bound original-byte
    probe, not Vault metadata. A dataclass constructor alone proves nothing.
    """
    tenant: str
    subject: str
    role: str
    asset_id: str
    sha256: str
    mime: str
    size: int
    receipt_id: str
    qa_reference: str
    local_path: str = field(default="", repr=False)
    upload_url: str = field(default="", repr=False)
    upload_reference: str = ""
    upload_sha256: str = ""
    upload_expires_at: float = 0
    duration_ms: int = 0
    width: int = 0
    height: int = 0


@dataclass(frozen=True)
class VideoFacts:
    """Only a reviewed current native/source factory may return this value."""
    tenant: str
    subject: str
    native_plan_id: str
    native_plan_digest: str
    job_key: str
    ec_id: str
    engine: str                    # wan3 | seedance2 | kling3_mc
    method: str                    # first_frame | multimodal_reference | driving_video
    production_method: str         # exact saved production_router method
    request_digest: str            # exact resolved core request
    evidence_reference: str
    source_gates_digest: str
    inputs: tuple[VideoInput, ...]
    element_id: str = ""
    element_name: str = ""
    element_reference: str = ""


@dataclass(frozen=True)
class PriceReceipt:
    """Trusted worker-only complete quote or explicit operator verified bound."""
    tenant: str
    subject: str
    provider: str
    model: str
    payload_sha256: str
    maximum_cost: int
    unit: str
    expires_at: float
    reference: str
    basis: str = "provider_complete_quote"
    pricing_source_reference: str = ""


@dataclass(frozen=True)
class CompiledVideo:
    provider: str
    model: str
    payload_json: str = field(repr=False)
    payload_sha256: str
    request_digest: str
    facts_digest: str
    input_role_digest: str
    evidence_reference: str
    native_method: str

    @property
    def payload(self):
        import json
        return json.loads(self.payload_json)

    def public(self):
        return {"schema": "reels-native-video-compiled.v1", "provider": self.provider,
                "model": self.model, "payload_sha256": self.payload_sha256,
                "request_digest": self.request_digest, "facts_digest": self.facts_digest,
                "input_role_digest": self.input_role_digest, "evidence_reference": self.evidence_reference,
                "native_method": self.native_method, "upload_calls": 0, "paid_calls": 0,
                "dispatch_authorized": False, "publication_authorized": False}


def bytes_hash(value):
    return hashlib.sha256(value).hexdigest()
