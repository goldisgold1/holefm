"""Strict MCP registration adapter. DISABLED by default; no public HTTP listener."""
from __future__ import annotations

from copy import deepcopy

from jsonschema import Draft202012Validator

from .engine import BatchEngine, BatchError, utc
from .validation import canonical


def identifier(prefix=""):
    return {"type": "string", "pattern": "^" + prefix + "[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$", "maxLength": 128}


BATCH = identifier("batch_")
JOB = identifier("job_")
ID = identifier()
REVISION = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
DIGEST = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 50, "default": 30}
OFFSET = {"type": "integer", "minimum": 0, "maximum": 128, "default": 0}


def tool(name, description, scope, properties, required, method, read=False, destructive=False, idempotent=True):
    schema = {"type": "object", "additionalProperties": False, "properties": properties, "required": required}
    scopes = [scope] + (["generation.approve"] if name == "generation_batch_submit" else [])
    external_effect = name in {"generation_batch_submit", "generation_batch_resume"}
    security = [{"type": "oauth2", "scopes": scopes}]
    return {"name": name, "description": description, "inputSchema": schema,
            "securitySchemes": security, "_meta": {"securitySchemes": deepcopy(security)},
            "annotations": {"readOnlyHint": read, "destructiveHint": destructive,
                            "idempotentHint": idempotent, "openWorldHint": external_effect},
            "_scope": scope, "_method": method}


TOOLS = [
    tool("generation_capabilities", "Read this app's implemented batch features, disabled/live state and explicit route blockers. No provider refresh.", "generation.read", {}, [], "capabilities", True),
    tool("generation_asset_register", "Copy an authorized native app asset by ID into private durable storage. Retain original bytes and metadata; return its hash. No URL/path input or generation.", "generation.plan", {"native_asset_id": ID}, ["native_asset_id"], "resolve_asset"),
    tool("generation_batch_draft_create", "Create an app-owned immutable draft from a native reviewed production-plan ID. The native compiler preserves stage, EC, route, source, input roles and quality gates. No generation.", "generation.plan", {"native_plan_id": ID, "title": {"type": "string", "minLength": 1, "maxLength": 200}, "request_id": ID}, ["native_plan_id", "title", "request_id"], "plan"),
    tool("generation_batch_draft_update", "Replace an unsubmitted draft from a newer native plan, requiring its current revision. Invalidates exact approval and releases only unsubmitted reservations. No paid calls.", "generation.plan", {"batch_id": BATCH, "native_plan_id": ID, "title": {"type": "string", "minLength": 1, "maxLength": 200}, "expected_revision": REVISION, "request_id": ID}, ["batch_id", "native_plan_id", "title", "expected_revision", "request_id"], "update_draft"),
    tool("generation_batch_validate_quote", "Read and revalidate exact frozen requests, hashes, candidate counts, dependency gates, caps and maximum budgets. Requests are paginated. Makes zero provider calls and does not approve or dispatch.", "generation.read", {"batch_id": BATCH, "offset": OFFSET, "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 10}}, ["batch_id"], "quote", True),
    tool("generation_batch_submit", "Enqueue the exact human-approved plan digest and ordered job subset with a stable submission key. Atomically reserves the upper-bound budget across batches/processes. Paid calls occur only in the app worker. A plan edit requires new approval. Ambiguous paid submissions are never automatically retried.", "generation.run", {"batch_id": BATCH, "plan_digest": DIGEST, "job_keys": {"type": "array", "items": ID, "minItems": 1, "maxItems": 128, "uniqueItems": True}, "expected_revision": REVISION, "submission_key": ID}, ["batch_id", "plan_digest", "job_keys", "expected_revision", "submission_key"], "submit", destructive=True),
    tool("generation_batch_list", "List only this authenticated owner's app batches. Reads saved state without provider calls.", "generation.read", {"limit": {**LIMIT, "default": 20}}, [], "list_batches", True),
    tool("generation_batch_status", "Read bounded saved batch/job status, server observation time and provider observation time separately. Does not poll, submit or refresh providers.", "generation.read", {"batch_id": BATCH, "offset": OFFSET, "limit": LIMIT}, ["batch_id"], "status", True),
    tool("generation_batch_results", "Read paginated original-byte asset IDs/hashes and explicit QA state. Generated media is not a released export or a published post. No provider calls.", "generation.read", {"batch_id": BATCH, "offset": OFFSET, "limit": LIMIT}, ["batch_id"], "results", True),
    tool("generation_batch_events", "Read bounded owner-scoped audit events after a sequence. No provider calls or secret/private response bodies.", "generation.read", {"batch_id": BATCH, "after_sequence": {"type": "integer", "minimum": 0, "maximum": 2**53 - 1, "default": 0}, "limit": LIMIT}, ["batch_id"], "events", True),
    tool("generation_batch_pause", "Pause new dispatch while keeping provider IDs, inflight slots and reservations. Existing provider jobs can still finish and be collected; no provider cancellation.", "generation.run", {"batch_id": BATCH, "expected_revision": REVISION, "request_id": ID}, ["batch_id", "expected_revision", "request_id"], "pause"),
    tool("generation_batch_resume", "Resume an app batch only while its exact human approval and live native authorization remain valid. This releases approved paid provider work in the app worker.", "generation.run", {"batch_id": BATCH, "expected_revision": REVISION, "request_id": ID}, ["batch_id", "expected_revision", "request_id"], "resume", destructive=True),
    tool("generation_batch_cancel_pending", "Cancel unsubmitted jobs and release only their reservations. Retain uncertain/submitted IDs, costs, assets and audit. Does not promise provider cancellation or refunds.", "generation.run", {"batch_id": BATCH, "expected_revision": REVISION, "request_id": ID}, ["batch_id", "expected_revision", "request_id"], "cancel_pending", destructive=True),
    tool("generation_job_qa_record", "Attach an existing native production-QA report bound to the actual original output hash and resolved request fingerprint. Every required lock needs frame/timecode evidence; only PASS/ACCEPT_OUTPUT releases dependencies. Does not invent QA.", "generation.qa", {"job_id": JOB, "native_report_id": ID, "expected_revision": REVISION, "request_id": ID}, ["job_id", "native_report_id", "expected_revision", "request_id"], "record_qa"),
    tool("generation_job_reconcile", "Attach a task ID only through a native verified account-reconciliation report for this exact uncertain intent. Performs no paid submission and exposes no retry override.", "generation.run", {"job_id": JOB, "native_report_id": ID}, ["job_id", "native_report_id"], "reconcile"),
    tool("generation_batch_release", "Record native final pack/export QA for the exact batch and accepted hashes. Requires completed generation/QA and verified exports. Release never publishes, sends messages, schedules posts or changes an account.", "generation.qa", {"batch_id": BATCH, "native_report_id": ID, "expected_revision": REVISION, "request_id": ID}, ["batch_id", "native_report_id", "expected_revision", "request_id"], "release"),
]


class Registration:
    def __init__(self, engine: BatchEngine, *, enabled=False):
        self.engine, self.enabled = engine, enabled
        self.by_name = {x["name"]: x for x in TOOLS}
        for item in TOOLS:
            Draft202012Validator.check_schema(item["inputSchema"])

    def definitions(self, principal):
        if not self.enabled:
            return []
        self.engine.require(principal, "generation.read")
        return [{key: deepcopy(value) for key, value in item.items() if key not in {"_scope", "_method"}}
                for item in TOOLS if item["_scope"] in principal.scopes and
                (item["name"] != "generation_batch_submit" or "generation.approve" in principal.scopes)]

    def capabilities(self, principal):
        self.engine.require(principal, "generation.read")
        return {"enabled": self.enabled, "state_authority": "application_database", "schema_version": "reels-app-batch-mcp.v1",
                "provider_adapters_installed": sorted(self.engine.providers), "paid_submit_in_tool_request": False,
                "generation_and_publication_separate": True, "media_processing_stages": [],
                "original_bytes_preserved": True, "uncertain_paid_post_auto_retry": False,
                "limits": {"batch_jobs": 128, "page_size": 50, "output_artifacts_per_job": 8},
                "read_tools_refresh_providers": False,
                "activation_required": ["native_owner_authority_export", "human_exact_approval_bridge", "provider_split_adapters",
                                        "provider_account_shared_dispatch_migration", "budget_policy", "new_scoped_oauth_consent"]}

    def call(self, principal, name, arguments):
        if not self.enabled:
            raise BatchError("generation_candidate_disabled")
        item = self.by_name.get(name)
        if item is None:
            raise BatchError("unknown_tool")
        self.engine.require(principal, item["_scope"])
        if list(Draft202012Validator(item["inputSchema"]).iter_errors(arguments)):
            raise BatchError("invalid_parameters")
        if name == "generation_capabilities":
            return self.capabilities(principal)
        if item["_method"] in {"pause", "resume"}:
            return self.engine.set_paused(principal, **arguments, paused=item["_method"] == "pause")
        return getattr(self.engine, item["_method"])(principal, **arguments)

    def call_mcp(self, principal, name, arguments):
        """Optional standard MCP result wrapper; never leak an exception payload."""
        try:
            result = self.call(principal, name, arguments)
            body = {"ok": True, "result": result, "server_time": utc()}
            return {"isError": False, "structuredContent": body,
                    "content": [{"type": "text", "text": canonical(body)}]}
        except BatchError as exc:
            body = {"ok": False, "error": {"code": exc.code}, "server_time": utc()}
        except Exception:
            body = {"ok": False, "error": {"code": "native_operation_unavailable"}, "server_time": utc()}
        return {"isError": True, "structuredContent": body,
                "content": [{"type": "text", "text": canonical(body)}]}


def contract():
    return {"schema": "reels-app-batch-mcp.v1", "enabled": False, "activation_state": "isolated_unregistered_candidate",
            "state_authority": "application_database", "scopes": ["generation.read", "generation.plan", "generation.approve", "generation.run", "generation.qa"],
            "approval_digest_formula": "sha256(canonical_json({\"plan_digest\":\"<64hex>\",\"job_keys\":[\"<key>\",\"...\"]})) ; preserve native job order; sort object keys; UTF-8; no whitespace",
            "approval_digest_golden": {"object": {"plan_digest": "a"*64, "job_keys": ["ec01-image-1", "ec01-image-2", "ec01-image-3"]},
                                       "sha256": "54258db70bdd7f2d3bb3bd8bdba46ad79582cddc515a689bb52fff605daa12c0"},
            "stable_submission_key": "owner+tenant scoped; same key/payload replays; changed payload conflicts",
            "result_wrapper": {"success": "{isError:false, structuredContent:{ok:true,result:{...},server_time}, content:[text JSON]}",
                               "failure": "{isError:true, structuredContent:{ok:false,error:{code},server_time}, content:[text JSON]}"},
            "canonical_origin": "Native bridge normalizes Marketing task source key and Self holefmRef to one owner/tenant canonical_task_key; unique database fence rejects a mirrored duplicate",
            "incremental_approvals": "Per-job immutable exact subset authorizations. Later EC subsets retain previous IDs/reservations; a new key cannot reset an existing attempt",
            "tools": [{key: value for key, value in item.items() if key != "_method"} for item in TOOLS],
            "no_tools_for": ["arbitrary SQL", "shell", "filesystem paths", "arbitrary URLs", "credentials", "publication", "messages", "billing configuration"],
            "worker_only": ["prepare original asset inputs", "durable submission intent", "one paid provider submission",
                            "poll recorded task ID", "download original bytes", "restart uncertain hold"],
            "clocks": {"server_time": "response generation time", "server_observed_at": "last successful provider read by this app",
                       "provider_observed_at": "provider supplied observation timestamp, null if absent"}}
