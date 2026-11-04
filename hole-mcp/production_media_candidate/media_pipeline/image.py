"""Pure source-pinned compiler for ONE native first-frame image lane.

No config reads, filesystem, DNS, upload, SDK, paid submission or default route
selection occurs here. It cannot authorize an owner, human approval or dispatch.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field

from .download import OwnerContext
from .policy import ExactHosts, MediaError

MODEL = "openai/gpt-image-2.5-sunburst/edit"
ROLES = ("identity", "composition", "outfit", "environment")
SETTINGS = {"resolution": "2k", "aspect_ratio": "9:16", "quality": "medium", "output_format": "png"}
SOURCE_PINS = {
    "core/gen_cli.py:image_edit_payload": "68711fd51ffc0b2e5cb545666a4086e302b52646998319de0cc86ee9d54657ec",
    "scripts/run_c5_composite_test.py:request_fingerprint": "f1969aa76c01c381193613256c8599167eaea38f88c32023bef90b5ecb7c19fa",
    "scripts/c5_composite_wavespeed_queue.py:job_plan": "2fad729eb8fb03fee7418af35ebea626c0c200dbca6dd49e2e2875515487db7a",
}
SHA = re.compile(r"^[0-9a-f]{64}$")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")


def canonical(value, *, ascii=False):
    return json.dumps(value, sort_keys=True, ensure_ascii=ascii, separators=(",", ":"), allow_nan=False)


def hash_object(value, *, ascii=False):
    return hashlib.sha256(canonical(value, ascii=ascii).encode()).hexdigest()


@dataclass(frozen=True)
class VerifiedUploadReceipt:
    """Trusted native upload store fact, never parsed from an MCP argument.

    The booleans are assertions from that verified store, not authentication by
    themselves. The owning native factory must establish their provenance.
    """
    receipt_id: str
    tenant: str
    subject: str
    role: str
    asset_id: str
    sha256: str
    uploaded_original_sha256: str
    provider: str
    url: str = field(repr=False)
    expires_at: float
    original_bytes_verified: bool
    ownership_verified: bool


@dataclass(frozen=True)
class CompiledImage:
    payload_json: str = field(repr=False)
    payload_sha256: str
    native_request_fingerprint: str
    input_role_digest: str
    settings_digest: str
    prompt_sha256: str
    key: str
    ec_id: str
    candidate_index: int
    upload_receipt_ids: tuple[str, ...]

    @property
    def payload(self):
        return json.loads(self.payload_json)  # fresh copy; cannot mutate the receipt

    def public_receipt(self):
        return {"schema": "native-composite-image-compiled.v1", "provider": "wavespeed", "model": MODEL,
                "job_key": self.key, "ec_id": self.ec_id, "candidate_index": self.candidate_index,
                "payload_sha256": self.payload_sha256, "native_request_fingerprint": self.native_request_fingerprint,
                "input_role_digest": self.input_role_digest, "settings_digest": self.settings_digest,
                "prompt_sha256": self.prompt_sha256, "upload_receipt_ids": list(self.upload_receipt_ids),
                "source_pins": dict(SOURCE_PINS), "upload_calls": 0, "paid_calls": 0, "dispatch_authorized": False}


def compile_image(request, upload_receipts, owner_context, source_pins, operator_upload_hosts, *, now):
    """Compile an already-authorized native image request with existing receipts.

    Return CompiledImage. Caller MUST still obtain exact human approval and
    dispatch through the app ledger. All URLs remain private transport fields.
    """
    if (not isinstance(owner_context, OwnerContext) or owner_context.active is not True or
            not isinstance(owner_context.tenant, str) or not owner_context.tenant or
            not isinstance(owner_context.subject, str) or not owner_context.subject):
        raise MediaError("unauthorized")
    if source_pins != SOURCE_PINS:
        raise MediaError("native_image_source_changed")
    if type(now) not in (int, float) or not math.isfinite(now):
        raise MediaError("trusted_server_clock_required")
    required = {"key", "ec_id", "stage", "route", "provider", "model", "candidate", "prompt",
                "negative_prompt", "settings", "inputs"}
    optional = {"pool", "dependencies", "max_cost", "unit", "required_qa_locks", "reel_variant_ids"}
    if not isinstance(request, dict) or required - set(request) or set(request) - required - optional:
        raise MediaError("unsupported_image_request_fields")
    if any(not isinstance(request[key], str) or not ID.fullmatch(request[key]) for key in ("key", "ec_id")):
        raise MediaError("invalid_native_job_identity")
    if (request["stage"], request["route"], request["provider"], request["model"]) != ("first_frame", "image_composite", "wavespeed", MODEL):
        raise MediaError("image_lane_not_supported")
    if type(request["candidate"]) is not int or request["candidate"] not in (1, 2, 3):
        raise MediaError("only_initial_triplet_candidates_supported")
    if ("dependencies" in request and (type(request["dependencies"]) is not list or request["dependencies"])) or request["negative_prompt"] != "":
        raise MediaError("image_dynamic_inputs_or_negative_prompt_not_supported")
    if "pool" in request and (not isinstance(request["pool"], str) or not ID.fullmatch(request["pool"])):
        raise MediaError("invalid_native_ledger_metadata")
    if "unit" in request and (not isinstance(request["unit"], str) or not 1 <= len(request["unit"]) <= 96):
        raise MediaError("invalid_native_ledger_metadata")
    if "max_cost" in request and (type(request["max_cost"]) is not int or not 1 <= request["max_cost"] <= 10**12):
        raise MediaError("invalid_native_ledger_metadata")
    for key, minimum, maximum in (("required_qa_locks", 1, 32), ("reel_variant_ids", 0, 6)):
        if key not in request:
            continue
        values = request[key]
        if (type(values) is not list or not minimum <= len(values) <= maximum or
                any(not isinstance(x, str) or not ID.fullmatch(x) for x in values) or len(set(values)) != len(values)):
            raise MediaError("invalid_native_ledger_metadata")
    prompt = request["prompt"]
    if not isinstance(prompt, str) or not prompt or prompt != prompt.strip() or len(prompt) > 20000:
        raise MediaError("exact_normalized_native_prompt_required")
    settings = request["settings"]
    if not isinstance(settings, dict) or set(settings) - set(SETTINGS) - {"output_count"}:
        raise MediaError("unsupported_image_settings")
    if (any(settings.get(key) != value for key, value in SETTINGS.items()) or
            type(settings.get("output_count", 1)) is not int or settings.get("output_count", 1) != 1):
        raise MediaError("native_image_settings_changed")
    inputs = request["inputs"]
    if not isinstance(inputs, list) or len(inputs) != 4 or not isinstance(upload_receipts, (tuple, list)) or len(upload_receipts) != 4:
        raise MediaError("four_ordered_original_references_required")
    hosts, urls, rows, receipt_ids = ExactHosts(operator_upload_hosts), [], [], []
    for role, reference, receipt in zip(ROLES, inputs, upload_receipts):
        if not isinstance(reference, dict) or set(reference) != {"role", "asset_id", "sha256"} or reference.get("role") != role:
            raise MediaError("native_reference_role_order_changed")
        sha = reference.get("sha256")
        if not isinstance(sha, str) or not SHA.fullmatch(sha) or reference["asset_id"] != "asset_" + sha:
            raise MediaError("original_asset_hash_required")
        if not isinstance(receipt, VerifiedUploadReceipt):
            raise MediaError("trusted_upload_receipt_required")
        if (receipt.tenant != owner_context.tenant or receipt.subject != owner_context.subject or
                receipt.role != role or receipt.asset_id != reference["asset_id"] or
                receipt.sha256 != sha or receipt.uploaded_original_sha256 != sha or
                receipt.provider != "wavespeed" or receipt.original_bytes_verified is not True or receipt.ownership_verified is not True):
            raise MediaError("upload_receipt_owner_or_original_bytes_mismatch")
        if type(receipt.expires_at) not in (float, int) or not math.isfinite(receipt.expires_at) or receipt.expires_at <= now:
            raise MediaError("upload_receipt_expired")
        if not isinstance(receipt.receipt_id, str) or not ID.fullmatch(receipt.receipt_id):
            raise MediaError("invalid_upload_receipt_identifier")
        hosts.destination(receipt.url)  # URL syntax/host only; no DNS/network
        urls.append(receipt.url)
        receipt_ids.append(receipt.receipt_id)
        rows.append({"role": role, "sha256": sha.upper()})
    if len(set(receipt_ids)) != 4:
        raise MediaError("distinct_role_upload_receipts_required")
    payload = {"prompt": prompt, "images": urls, **SETTINGS}
    # Exact native C5 material: uppercase input/prompt SHA and ensure_ascii=True.
    # This is a different domain from the application batch ledger fingerprint.
    prompt_hash = hashlib.sha256(prompt.encode()).hexdigest().upper()
    native_material = {"job": request["ec_id"], "lane": "composite", "attempt_ordinal": request["candidate"],
                       "provider": "wavespeed", "model": MODEL, "prompt_sha256": prompt_hash,
                       "inputs": rows, "settings": dict(SETTINGS)}
    raw = canonical(payload)
    return CompiledImage(raw, hashlib.sha256(raw.encode()).hexdigest(), hash_object(native_material, ascii=True).upper(),
                         hash_object(rows), hash_object(settings), prompt_hash.lower(), request["key"], request["ec_id"],
                         request["candidate"], tuple(receipt_ids))
