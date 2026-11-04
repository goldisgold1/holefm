"""Bounded saved-native production context, never an execution/approval API.

No caller-supplied path, URL, module, SQL, tenant, user or workspace selector.
No asset resolver or native genqueue planning/approval function is called.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import re

from hole_mcp.backend import read_guard, times
from hole_mcp.security import Fault, clean

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
SOURCE_KEY = re.compile(r"^(?:manual|rule|test|fresh-setup):[A-Za-z0-9_.:@-]{1,195}$")
MAX_JOBS, MAX_ECS, MAX_ASSETS = 24, 12, 64
MAX_RESULT = 220000
MODE = "generate"
AUTHORITY = {"experiment_decision_owner": "human", "qualification_stage_a_decisions": "owner_collaborative",
             "stage_transitions": "owner_collaborative", "stage_b_autopilot": False,
             "context_grants_execution": False, "sending_or_publication_authorized": False}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    """Hash this exact JSON record/text, never an unread media file."""
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def select(value, keys):
    return {k: copy.deepcopy(value[k]) for k in keys if k in (value or {})}


def valid_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Fault("invalid_arguments", "Use a bounded native record identifier", 400)
    return value


def revision(value):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise Fault("native_revision_unavailable", "The native reader did not return its canonical SHA revision", 503)
    return value


def bounded(value, *, limit=MAX_RESULT):
    try:
        raw = canonical(value).encode("utf-8")
    except (ValueError, TypeError):
        raise Fault("native_projection_invalid", "Saved native data does not match the reviewed JSON contract", 503) from None
    if len(raw) > limit:
        raise Fault("source_too_large", "This native context exceeds its fixed response bound", 413)
    return value


def block(code, field, message):
    return {"code": code, "field": field, "message": message}


def brief(task, origin):
    fields = ("details", "title") if origin == "marketing" else ("successCondition", "notes", "title")
    key = next((k for k in fields if isinstance(task.get(k), str) and task[k].strip()), None)
    text = task.get(key, "")
    if len(text) > 16000:
        raise Fault("source_too_large", "The native task brief exceeds the fixed context bound", 413)
    return {"text": text, "source_field": key, "brief_digest": digest(text),
            "digest_kind": "sha256_canonical_json_of_exact_saved_text"}


class NativeSources:
    """Narrow existing reader configuration and fixed native source factories.

    The existing read guard permits only previously approved fixed loopback app
    GETs when the original reader permits them. External providers and all
    mutation/asset resolution are blocked. App constructors are not run here.
    """
    def __init__(self, backend):
        self.backend = copy.copy(backend)
        self.backend.config = dict(getattr(backend, "config", {}))

    @contextmanager
    def guard(self):
        with read_guard(allow_local_bridge=bool(self.backend.config.get("allow_local_bridge_reads", False))):
            yield

    def generate_identity(self, p):
        p.require("production.read")
        if not getattr(self.backend, "node", None):
            raise Fault("identity_check_unavailable", "Current native Generate permission must be checked", 503)
        # Implemented by self_reader.mjs; integration is disabled until reviewed.
        self.backend.node.call("production.identity", p, {})

    def marketing(self, p):
        p.require("marketing.read")
        self.backend._market(p)

    def marketing_task(self, p, task_id):
        self.marketing(p)
        if not p.task_owner_id:
            raise Fault("owner_binding_required", "An existing subject-to-native-task-owner binding is required", 403)
        with self.guard():
            source_alias = task_id if SOURCE_KEY.fullmatch(task_id) else None
            native_id = self.backend._m("work_planning")._source_id(task_id) if source_alias else task_id
            value = self.backend.marketing_task_detail(p, {"task_id": native_id})
        task = value.get("task")
        if not isinstance(task, dict) or task.get("id") != native_id:
            raise Fault("native_identity_mismatch", "Canonical Marketing task identity is unavailable", 503)
        if task.get("owner") != p.task_owner_id:
            raise Fault("forbidden", "This production read is restricted to your bound native task owner", 403)
        source_key = task.get("source_key")
        if not isinstance(source_key, str) or not SOURCE_KEY.fullmatch(source_key):
            raise Fault("source_lineage_ambiguous", "Native Marketing task source key is unavailable or ambiguous", 409)
        with self.guard():
            if self.backend._m("work_planning")._source_id(source_key) != native_id or source_alias and source_key != source_alias:
                raise Fault("source_lineage_ambiguous", "Native task ID does not match its source key", 409)
        revision(value.get("revision"))
        return bounded(value)

    def self_task(self, p, task_id):
        p.require("self.read")
        if not p.self_account_id or not getattr(self.backend, "node", None):
            raise Fault("forbidden", "Your existing personal Self workspace binding is required", 403)
        value = self.backend.node.call("production.self_task", p, {"task_id": task_id})
        if value.get("personal_scope_verified") is not True or value.get("owner") != p.owner:
            raise Fault("forbidden", "The personal Self owner check did not succeed", 403)
        if not isinstance(value.get("task"), dict) or value["task"].get("id") != task_id:
            raise Fault("native_identity_mismatch", "Canonical personal task identity is unavailable", 503)
        revision(value.get("revision"))
        return bounded(value)

    def _module(self, name):
        return self.backend._m(name)

    def _size(self, module, attribute, maximum):
        # The attribute is a fixed source constant, never supplied by a tool.
        path = getattr(module, attribute)
        if path.exists() and path.stat().st_size > maximum:
            raise Fault("source_too_large", "A fixed native state store exceeds its safe read bound", 413)

    def plan(self, p, plan_id):
        self.marketing(p)
        if p.role != "owner":
            raise Fault("unowned_legacy_plan", "Legacy Marketing generation plans have no per-user ownership contract and are owner-only", 403)
        with self.guard():
            state = self._module("state")
            self._size(state, "_GEN_PLANS", 4 * 1024 * 1024)
            value = state.get_gen_plan(plan_id)
        if value is None:
            raise Fault("not_found", "Saved native plan was not found in this Marketing workspace", 404)
        if not isinstance(value, dict) or value.get("id") != plan_id:
            raise Fault("native_identity_mismatch", "The saved native plan identity is inconsistent", 503)
        return bounded(value, limit=750000)

    def queue(self, p):
        self.marketing(p)
        if p.role != "owner":
            raise Fault("unowned_legacy_plan", "Legacy generation queue records are owner-only", 403)
        with self.guard():
            state = self._module("state")
            self._size(state, "_GEN_Q", 4 * 1024 * 1024)
            rows = state.get_gen_queue()
        if not isinstance(rows, list) or len(rows) > 2000:
            raise Fault("source_too_large", "The saved native queue exceeds the fixed context bound", 413)
        return rows

    def plan_digest(self, jobs):
        with self.guard():
            return self._module("genqueue")._digest(jobs)

    def route(self, queued):
        with self.guard():
            job = {**queued, "character_profile": queued.get("character_profile") or (None if queued.get("ec_packet") else "default")}
            return self._module("production_router").route_job(job)

    def card(self, p, ec_id):
        self.marketing(p)
        with self.guard():
            mod = self._module("reel_workspace")
            self._size(mod, "CARDS", 8 * 1024 * 1024)
            row = mod.get_card(ec_id)
        return row

    def creative_digest(self, card):
        with self.guard():
            return self._module("reel_workspace").creative_digest(card)

    def test(self, p, test_id):
        self.marketing(p)
        with self.guard():
            return self.backend.marketing_test_detail(p, {"test_id": test_id})

    def account(self, p, account_id):
        self.marketing(p)
        with self.guard():
            value = self.backend.marketing_account_setup(p, {"account_id": account_id})
        return value

    def storyboard(self, p, package_id):
        self.marketing(p)
        with self.guard():
            mod = self._module("storyboard_pipeline")
            self._size(mod, "PACKAGES_PATH", 4 * 1024 * 1024)
            value = mod.get_package(package_id)
            expected = mod._digest(value) if value is not None else None
        return value, expected


class ProductionContexts:
    def __init__(self, backend, *, sources=None):
        self.config = getattr(backend, "config", {})
        self.sources = sources or NativeSources(backend)

    def _ready(self, p):
        p.require("production.read")
        if not self.config.get("enable_production_context", False):
            raise Fault("activation_required", "The production context read has not been activated", 403)
        if p.tenant != "main" or p.owner not in {"Vincent", "Eleanor"}:
            raise Fault("forbidden", "This reviewed production connector has no binding for that native tenant", 403)
        self.sources.generate_identity(p)

    def _finish(self, data, blockers):
        data.update(schema="production-context.v1", availability="blocked" if blockers else "context_only",
                    blockers=blockers, authority=AUTHORITY,
                    execution_export={"ready": False, "schema": "reels-native-batch-export.v1",
                                      "reason": "This is a saved-data context, not a trusted primitive-stage export or spending authorization."},
                    _freshness={"provider_refresh_performed": False, "provider_observed_at": None,
                                "source": "saved native readers only; server time is not evidence observation time"})
        return bounded(clean(data))

    def _marketing_task(self, p, task_id):
        p.require("marketing.read")  # direct method calls must not bypass Catalog scopes
        raw = self.sources.marketing_task(p, task_id)
        task = raw["task"]
        revision(raw.get("revision"))
        if task.get("owner") != p.task_owner_id or not p.task_owner_id:
            raise Fault("forbidden", "The task belongs to another native owner", 403)
        return raw

    def _task_projection(self, raw, origin, p):
        task = raw["task"]
        fields = ("id", "source_key", "kind", "title", "details", "status", "owner", "owner_label",
                  "scheduled_date", "source_eligible", "source_waiting", "source_constraints", "created_at", "updated_at", "done_checks") if origin == "marketing" else (
                  "id", "title", "status", "priority", "projectId", "taskType", "notes", "successCondition", "deadline", "plannedWeekStart", "holefmRef", "holefmAuto")
        deps = select(task, ("dependencies", "depends_on", "blocked_by"))
        return {"origin": origin, "task": select(task, fields), "task_revision": revision(raw["revision"]),
                "revision_scope": "native_work_planning_view" if origin == "marketing" else "native_self_record_wrapper",
                "owner": {"name": p.owner, "native_owner_id": task.get("owner") if origin == "marketing" else None,
                          "scope": "bound_marketing_task_owner" if origin == "marketing" else "authenticated_personal_self_workspace"},
                "archived": raw.get("archived", False), "dependencies": deps,
                "dependencies_status": "recorded" if deps else "not_recorded_in_this_native_task_schema",
                "brief": brief(task, origin), "observation_times": copy.deepcopy((raw.get("_freshness") or {}).get("observation_times", [])),
                "record_updated_at": (raw.get("_freshness") or {}).get("record_updated_at") or task.get("updated_at")}

    def task_context(self, p, args):
        if not isinstance(args, dict) or set(args) != {"origin", "task_id"} or not isinstance(args["origin"], str) or args["origin"] not in {"marketing", "self"}:
            raise Fault("invalid_arguments", "Use the fixed origin and native task ID arguments", 400)
        task_id = valid_id(args["task_id"])
        p.require("marketing.read" if args["origin"] == "marketing" else "self.read")
        self._ready(p)
        blockers, linked = [], None
        if args["origin"] == "marketing":
            raw = self._marketing_task(p, task_id)
            effective, marketing_raw = raw, raw
            canonical = {"system": "marketing", "task_id": raw["task"]["id"],
                         "canonical_source_key": raw["task"]["source_key"],
                         "canonical_task_key": f"marketing:{p.tenant}:{raw['task']['source_key']}",
                         "lineage_policy": "production-context-lineage.v1"}
        else:
            p.require("self.read")
            raw = self.sources.self_task(p, task_id)
            if raw.get("personal_scope_verified") is not True or raw.get("owner") != p.owner:
                raise Fault("forbidden", "A verified own-workspace native task read is required", 403)
            effective, marketing_raw = raw, None
            ref = raw["task"].get("holefmRef")
            canonical = {"system": "self", "task_id": task_id, "holefmRef": ref,
                         "canonical_source_key": None,
                         "canonical_task_key": f"self:{p.tenant}:{p.subject}:{task_id}",
                         "lineage_policy": "production-context-lineage.v1"}
            if ref:
                match = re.fullmatch(r"plan:([A-Za-z0-9][A-Za-z0-9_.:@-]{0,159})", ref) if isinstance(ref, str) else None
                if not match:
                    canonical["canonical_task_key"] = None
                    blockers.append(block("ambiguous_marketing_reference", "task.holefmRef", "Only the native exact plan:<task-id> mirror can be resolved here; legacy task:/period refs need a native mapping."))
                elif "marketing.read" not in p.scopes:
                    canonical["canonical_task_key"] = None
                    blockers.append(block("marketing_scope_required", "task.holefmRef", "Resolving this saved Marketing mirror also requires marketing.read and its native task-owner binding."))
                else:
                    marketing_raw = self._marketing_task(p, match[1])
                    effective = marketing_raw
                    linked = self._task_projection(marketing_raw, "marketing", p)
                    canonical.update(system="marketing", task_id=marketing_raw["task"]["id"],
                                     canonical_source_key=marketing_raw["task"]["source_key"],
                                     canonical_task_key=f"marketing:{p.tenant}:{marketing_raw['task']['source_key']}")
        data = self._task_projection(raw, args["origin"], p)
        data.update(canonical_origin=canonical, linked_marketing_task=linked,
                    source_lineage_digest=digest({"requested_origin": args["origin"], "requested_task_id": raw["task"]["id"],
                                                 "requested_revision": raw["revision"], "canonical": canonical,
                                                 "linked_marketing_revision": marketing_raw["revision"] if linked else None}))
        if raw.get("archived") or raw["task"].get("status") in {"cancelled", "done", "Done"}:
            blockers.append(block("task_not_open", "task.status", "Archived, completed or cancelled work is not an open production instruction."))
        if effective["task"].get("source_eligible") is False or effective["task"].get("source_waiting") or effective["task"].get("status") in {"waiting", "blocked", "Paused"}:
            blockers.append(block("native_task_waiting_or_ineligible", "task", "The native task is waiting, blocked or no longer source-eligible; this context does not clear it."))
        if marketing_raw:
            links = marketing_raw["task"].get("links") or {}
            data["linked_records"] = self._linked_records(p, links, blockers)
            # Existing task link schema has no authoritative generation-plan ID.
            data["native_plan_link"] = {"status": "not_recorded", "native_plan_id": None}
            blockers.append(block("native_plan_binding_missing", "native_plan_link", "The current task link schema has no native generation-plan binding; do not infer a plan from a matching title, account or creator."))
        else:
            data["linked_records"] = None
            blockers.append(block("native_production_link_missing", "task", "No authoritative Marketing/production plan link is stored for this personal task."))
        data["canonical_brief"] = brief(effective["task"], "marketing" if marketing_raw else "self")
        return self._finish(data, blockers)

    def _linked_records(self, p, links, blockers):
        known = {"profile_id", "test_id", "ec_id", "ec_ids", "reel_batch_id"}
        if not isinstance(links, dict) or set(links) - known:
            raise Fault("native_link_contract_changed", "Native task links require source-contract review", 503)
        ids = links.get("ec_ids", [links["ec_id"]] if links.get("ec_id") else [])
        if not isinstance(ids, list) or len(ids) > MAX_ECS:
            raise Fault("source_too_large", "Too many linked ECs for one fixed context", 413)
        for value in [v for k, v in links.items() if k != "ec_ids"] + ids:
            valid_id(value)
        records = {"ids": copy.deepcopy(links), "account": None, "test": None, "execution_concepts": [],
                   "reel_batch": {"id": links.get("reel_batch_id"), "status": "reference_only"} if links.get("reel_batch_id") else None}
        if links.get("profile_id"):
            account = self.sources.account(p, links["profile_id"])
            profile = account.get("profile") or account.get("account") or {}
            records["account"] = {"id": links["profile_id"], **select(profile, ("id", "label", "platform", "ig_handle", "qualification_status", "qualification_failure", "archived", "role", "job")),
                                  "qualification_status_note": "Account status is separate from a Test result; absent fields remain unknown."}
        if links.get("test_id"):
            records["test"] = self._test_projection(self.sources.test(p, links["test_id"]), links["test_id"])
            profile_id = (records["test"].get("test") or {}).get("profile_id")
            if profile_id and links.get("profile_id") and profile_id != links["profile_id"]:
                blockers.append(block("native_account_test_mismatch", "linked_records", "The native Test account differs from the task account; re-read before any production plan."))
        for ec_id in ids:
            card = self.sources.card(p, ec_id)
            if card is None:
                blockers.append(block("linked_ec_missing", "linked_records.execution_concepts", "A linked native EC is unavailable."))
                records["execution_concepts"].append({"id": ec_id, "status": "missing"})
            else:
                records["execution_concepts"].append(self._card_projection(card, blockers))
        if not ids:
            blockers.append(block("linked_ec_missing", "linked_records", "No explicitly linked EC is recorded in this native task."))
        return records

    @staticmethod
    def _test_projection(value, test_id):
        row = value.get("test") or {}
        return {"id": test_id, "test": select(row, ("id", "name", "profile_id", "stage", "phase", "evidence_domain", "gate_status", "evidence_result", "next_action", "gate_missing", "planned_start", "first_published_at")),
                "evaluation": select(value.get("evaluation") or {}, ("stage", "gate_status", "next_action", "evidence_result", "reason", "missing", "valid")),
                "evidence_freshness": {"observation_times": copy.deepcopy((value.get("_freshness") or {}).get("observation_times", [])),
                                       "provider_observed_at": (value.get("_freshness") or {}).get("provider_observed_at")},
                "note": "No Test decision, rescoring write or stage transition was performed. Views and reach are separate saved metrics."}

    def _card_projection(self, card, blockers):
        bounded(card, limit=350000)
        work = card.get("workspace") or {}
        current_digest = self.sources.creative_digest(card)
        recorded_digest = work.get("creative_digest")
        if recorded_digest and recorded_digest != current_digest:
            blockers.append(block("creative_digest_mismatch", "execution_concept.creative_digest", "The saved creative digest differs from its current native creative payload."))
        if card.get("status") != "approved" or work.get("archived_at") or work.get("deleted_at"):
            blockers.append(block("ec_not_approved_active", "execution_concept", "A linked EC is draft/rejected/archived/trash; no production permission is inferred."))
        variants = card.get("variants") or []
        if not isinstance(variants, list) or len(variants) > 32:
            raise Fault("source_too_large", "An EC variant list exceeds the fixed context bound", 413)
        return {"id": card.get("id"), "status": card.get("status"),
                "card": select(card, ("title", "format", "strategy_cluster", "profile_id", "stage", "dna_mode", "dna", "source_roles", "source_fidelity", "episode_card", "production_choices", "constraints")),
                "workspace": select(work, ("revision", "creative_revision", "test_assignments", "archived_at", "deleted_at", "updated_at")),
                "creative_digest": {"recorded": recorded_digest, "current_native": revision(current_digest),
                                    "match": recorded_digest == current_digest if recorded_digest else None,
                                    "provenance": "native reel_workspace.creative_digest; JSON creative payload, not media bytes"},
                "variants": [select(row, ("id", "status", "qa_status", "creative_revision", "creative_digest", "output_creative_revision", "output_creative_digest", "published_at")) for row in variants],
                "approval_note": "Saved EC approval is not per-job spending authorization or a native primitive-stage export."}

    def plan_context(self, p, args):
        if not isinstance(args, dict) or set(args) != {"native_plan_id"}:
            raise Fault("invalid_arguments", "Use only the saved native plan ID", 400)
        plan_id = valid_id(args["native_plan_id"])
        p.require("marketing.read"); self._ready(p)
        plan = self.sources.plan(p, plan_id)
        # Current native gen_plans has no user ownership field. Do not trust an
        # extra owner/userId field somebody adds to a legacy JSON record.
        if p.role != "owner":
            raise Fault("unowned_legacy_plan", "Legacy Marketing plans are owner-only until native per-user ownership exists", 403)
        jobs = plan.get("jobs")
        if not isinstance(jobs, list) or len(jobs) > MAX_JOBS:
            raise Fault("source_too_large", "The saved plan exceeds this fixed job context bound", 413)
        if any(not isinstance(j, dict) for j in jobs):
            raise Fault("native_projection_invalid", "Saved plan jobs are malformed", 503)
        blockers = [block("primitive_export_missing", "execution_export", "Legacy plans have no reviewed task/owner-bound primitive-stage compiler, complete gate digests or authorized app asset IDs.")]
        recomputed = revision(self.sources.plan_digest(jobs))
        stored = plan.get("digest")
        if not isinstance(stored, str) or not SHA.fullmatch(stored) or stored != recomputed:
            blockers.append(block("native_plan_digest_mismatch", "plan.digest", "Saved job content does not match the native immutable-plan digest."))
        if plan.get("status") not in {"approved", "running"}:
            blockers.append(block("native_plan_not_approved", "plan.status", "This saved native plan is not approved for its exact digest."))
        job_ids = plan.get("job_ids") or []
        if not isinstance(job_ids, list) or job_ids != [j.get("id") for j in jobs] or len(job_ids) != len(set(job_ids)):
            blockers.append(block("native_plan_job_identity_mismatch", "plan.job_ids", "The saved immutable plan job IDs are missing, duplicate or inconsistent."))
        queue = self.sources.queue(p)
        index = {row.get("id"): row for row in queue if isinstance(row, dict)}
        projected, asset_count, tests = [], 0, {}
        for job in jobs:
            q = index.get(job.get("id"))
            approved = bool(q and q.get("approved_plan_id") == plan_id and q.get("approved_digest") == stored and q.get("plan_digest") == stored)
            if not approved:
                blockers.append(block("queue_approval_stale", "jobs." + str(job.get("id")), "The saved queue approval no longer points to this exact native plan digest."))
            assets = self._assets(job)
            asset_count += len(assets)
            if asset_count > MAX_ASSETS:
                raise Fault("source_too_large", "Too many asset references in one fixed plan context", 413)
            if any(row["status"] != "saved_hash_reference_unverified" for row in assets):
                blockers.append(block("unresolved_asset_reference", "jobs." + str(job.get("id")), "Saved path/URL references are unresolved; no bytes were read or hashed and no app asset authorization was inferred."))
            route = job.get("production_route") or {}
            current_route = self.sources.route(q) if q else None
            route_matches = bool(current_route is not None and digest(current_route) == digest(route))
            if not route_matches:
                blockers.append(block("native_route_changed", "jobs." + str(job.get("id")), "The current pure native route projection differs from the saved plan. This read does not approve or replace it."))
            if route.get("missing_inputs") or route.get("route_audit"):
                blockers.append(block("saved_route_blocked", "jobs." + str(job.get("id")), "The saved production route still records missing inputs or an operator audit."))
            test_id = (job.get("iterative_context") or {}).get("test_id")
            test_view = None
            if test_id:
                valid_id(test_id)
                if test_id not in tests:
                    tests[test_id] = self._test_projection(self.sources.test(p, test_id), test_id)
                test_view = tests[test_id]
                current_action = (test_view.get("test") or {}).get("next_action") or (test_view.get("evaluation") or {}).get("next_action")
                saved_action = (job.get("iterative_context") or {}).get("ofm_action")
                if not current_action or saved_action != current_action:
                    blockers.append(block("ofm_action_stale_or_unknown", "jobs." + str(job.get("id")), "The native Test's current action differs from or is missing in the saved plan; the owner must review it."))
            else:
                blockers.append(block("native_ofm_binding_missing", "jobs." + str(job.get("id")), "This legacy job has no saved authoritative Test binding; no stage/Test choice is inferred."))
            projected.append({"id": job.get("id"), "links": select(job.get("iterative_context") or {}, ("test_id", "stage", "execution_concept_id", "reel_variant_id", "position_id", "brand_core_id", "format_id")),
                              "lineage_manifest": select(job.get("lineage_manifest") or {}, ("schema_version", "profile_id", "test_id", "test_version", "execution_concept_id", "reel_variant_id", "creative_revision", "creative_digest", "queue_item_id", "status", "missing")),
                              "saved_route": select(route, ("schema_version", "engine", "lane", "method", "method_id", "policy", "status", "required_inputs", "missing_inputs", "settings", "audio", "route_audit", "preproduction", "postproduction", "warnings")),
                              "route_provenance": "saved immutable plan route; current recommendation is separately labeled and cannot authorize dispatch",
                              "current_native_route_comparison": {"matches_saved": route_matches, "current_digest": digest(current_route) if current_route is not None else None,
                                                                  "provenance": "pure production_router.route_job on saved queue; new recommendation is not approved or persisted"},
                              "saved_route_record_digest": digest(route), "assets": assets,
                              "current_test": test_view,
                              "approval": {"queue_digest_match": approved, "recorded_dispatch_supported": job.get("dispatch_supported"), "current_dispatch_checked": False},
                              "cost": select(job, ("estimated_cost_usd", "max_cost_usd", "cost_note")),
                              "storyboard": self._storyboard_projection(p, job.get("storyboard_plan"), blockers),
                              "saved_prompt": {"present": bool(job.get("generation_prompt")), "text_digest": digest(job.get("generation_prompt") or ""),
                                               "digest_kind": "sha256_canonical_json_of_saved_prompt_text"},
                              "ec_packet": self._packet_projection(job.get("ec_packet"), blockers)})
        return self._finish({"native_plan_id": plan_id, "ownership": {"policy": "legacy_owner_only", "per_user_ownership_recorded": False},
                             "plan": select(plan, ("id", "status", "created_at", "approved_at", "approved_by", "estimated_known_usd", "max_known_usd", "unknown_cost_jobs", "dispatch_blocked_jobs")),
                             "native_digest": {"stored": stored, "current_native_jobs_digest": recomputed, "matches": stored == recomputed,
                                               "provenance": "native genqueue._digest(saved jobs); approval/status are not covered by this jobs digest"},
                             "saved_plan_record_digest": digest(plan), "jobs": projected,
                             "native_origin": {"task_id": None, "task_revision": None, "canonical_task_key": None, "status": "not_recorded_in_legacy_native_plan"}}, blockers)

    @staticmethod
    def _assets(job):
        found = []
        def add(role, row):
            if isinstance(row, str): row = {"saved_reference": row}
            if not isinstance(row, dict): return
            identifier, sha = row.get("asset_id") or row.get("id"), row.get("sha256")
            valid = isinstance(identifier, str) and isinstance(sha, str) and SHA.fullmatch(sha) and identifier == "asset_" + sha
            refs = select(row, ("role", "asset_id", "id", "sha256", "digest", "mime", "name", "kind", "status", "source", "qa_status"))
            # A path/URL string is opaque saved evidence, never a tool input or
            # a fetch/download instruction. Secret query values are omitted.
            reference = row.get("saved_reference") or row.get("path") or row.get("url")
            if isinstance(reference, str):
                if len(reference) > 2048:
                    raise Fault("source_too_large", "Saved asset reference exceeds the fixed metadata bound", 413)
                refs["saved_reference"] = reference.split("?", 1)[0].split("#", 1)[0]
                refs["reference_has_query_or_fragment"] = "?" in reference or "#" in reference
            found.append({"role": role or row.get("role"), "saved": refs,
                          "status": "saved_hash_reference_unverified" if valid else "unresolved_saved_reference",
                          "bytes_read": False, "media_hash_verified": False, "app_asset_access_verified": False})
        for field in ("source_video", "source_asset", "outfit_reference", "setting_reference"):
            if job.get(field): add(field, job[field])
        for row in job.get("reference_assets") or []: add(row.get("role") if isinstance(row, dict) else "reference", row)
        for role, rows in ((job.get("asset_plan") or {}).get("resolved") or {}).items():
            for row in rows if isinstance(rows, list) else [rows]: add(role, row)
        if len(found) > MAX_ASSETS:
            raise Fault("source_too_large", "Too many saved references in one job", 413)
        return found

    def _packet_projection(self, packet, blockers):
        if not packet: return None
        if not isinstance(packet, dict):
            raise Fault("native_projection_invalid", "Saved EC packet is malformed", 503)
        creative = packet.get("creative")
        current = self.sources.creative_digest(creative) if isinstance(creative, dict) else None
        expected = packet.get("creative_digest")
        matches = bool(current and SHA.fullmatch(str(expected or "")) and current == expected)
        if not matches:
            blockers.append(block("packet_creative_digest_mismatch", "job.ec_packet", "The exact saved creative snapshot is absent or does not match its native creative digest."))
        return {**select(packet, ("ec_id", "rv_id", "test_id", "creative_revision", "creative_digest", "profile_id")),
                "current_native_creative_digest": current, "matches": matches}

    def _storyboard_projection(self, p, saved, blockers):
        if not saved: return None
        package_id = saved.get("package_id")
        view = select(saved, ("package_id", "digest", "status", "panel_count", "errors", "warnings"))
        if not package_id:
            return {"saved": view, "current": None}
        valid_id(package_id)
        package, expected = self.sources.storyboard(p, package_id)
        matches = bool(package and expected == package.get("digest") == saved.get("digest"))
        if not matches:
            blockers.append(block("storyboard_stale_or_missing", "job.storyboard", "The saved storyboard package is absent or its native digest changed."))
        return {"saved": view, "current": select(package, ("id", "engine", "status", "digest", "updated_at", "approval", "execution_concept_id", "creative_digest")) if package else None,
                "current_native_digest": expected, "digest_matches": matches,
                "handoff_compiled": False, "assets_resolved": False}
