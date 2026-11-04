"""Exact task/plan bindings and a bounded pure native first-frame authority.

All native service dependencies are injected by trusted integration, never MCP
arguments. Current legacy source integration cannot export executable requests.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
import itertools
import re
import time

from hole_mcp.security import Fault, clean
from generation_candidate.batch_mcp.validation import approval_digest, canonical, digest, validate_snapshot
from .contracts import (CurrentLegacyImageSource, MissingHumanBridge, MissingNativeFence,
                        closed, fail, identifier, sha)


ROLES = ("identity", "composition", "outfit", "environment")
MODEL = "openai/gpt-image-2.5-sunburst/edit"
SETTINGS = {"resolution": "2k", "aspect_ratio": "9:16", "quality": "medium", "output_format": "png"}
IMAGE_KEYS = {"key", "ec_id", "candidate", "pool", "max_cost", "unit", "prompt", "negative_prompt",
              "settings", "inputs", "native_queue_id", "evidence"}
POLICY = {"experiment_decision_owner": "human", "stage_b_autopilot": False,
          "allowed_native_action": "generate_approved_assets", "paid_approval_included": False,
          "publish_or_send_included": False, "delegated_progress_included": False}


class NativeImageAuthority:
    def __init__(self, contexts, store, resolver, *, source=None, human=None, fence=None,
                 pool_config=None, image_compiler=None, enabled=False, clock=time.time):
        # No DB, native data, provider connection, grant or app constructor here.
        self.contexts, self.store, self.resolver = contexts, store, resolver
        self.source = source or CurrentLegacyImageSource(contexts)
        self.human, self.fence = human or MissingHumanBridge(), fence or MissingNativeFence()
        self.pools, self.image_compiler = copy.deepcopy(pool_config or {}), image_compiler
        self.enabled, self.clock = enabled, clock

    def _owner(self, principal, *scopes):
        if not self.enabled: fail("native_authority_not_activated", 403)
        if not getattr(principal, "active", True): fail("native_identity_inactive", 403)
        required = frozenset({"production.read", "marketing.read", "generation.read", *scopes})
        if not required <= principal.scopes: fail("insufficient_scope", 403)
        p = self.resolver.resolve(principal, required)
        if p.tenant != principal.tenant or p.subject != principal.subject or not required <= p.scopes:
            fail("native_identity_binding_mismatch", 403)
        if p.tenant != "main" or p.owner not in {"Vincent", "Eleanor"}:
            fail("native_identity_binding_mismatch", 403)
        # Each direct call enforces data scopes and live native Generate access.
        self.contexts._ready(p)
        self.contexts.sources.marketing(p)
        return p

    def _task(self, p, origin, task_id):
        if origin not in {"marketing", "self"}: fail("invalid_arguments", 400)
        identifier(task_id)
        p.require("marketing.read" if origin == "marketing" else "self.read")
        value = self.contexts.task_context(p, {"origin": origin, "task_id": task_id})
        # These two gaps are precisely what a new exact owner binding proposes
        # to fill; none of the other native eligibility checks are waived.
        gaps = {"native_plan_binding_missing", "native_production_link_missing"}
        blockers = [b for b in value["blockers"] if b["code"] not in gaps]
        if blockers: fail("native_task_blocked:" + blockers[0]["code"])
        if not value.get("canonical_origin", {}).get("canonical_task_key"):
            fail("source_lineage_ambiguous")
        if value.get("archived") or value["task"].get("archived_at"):
            fail("native_task_archived")
        # This narrow lane consumes a native Marketing Test/EC binding. Exact
        # own Self mirrors work; unmirrored tasks still need that native link.
        if not value.get("linked_records"):
            fail("self_native_test_ec_links_missing")
        b = value["canonical_brief"]
        if digest(b["text"]) != b["brief_digest"]: fail("native_brief_digest_mismatch")
        sha(value["task_revision"]); sha(value["source_lineage_digest"])
        return value

    def _record(self, p, native_plan_id):
        identifier(native_plan_id)
        record = self.source.read_owned(p, native_plan_id)
        plan, proof = record.native_plan, record.owner_proof
        closed(proof, {"schema", "tenant", "subject", "native_plan_id", "native_plan_digest",
                       "receipt_reference", "scope", "image_requests_digest", "qa_profile_digest", "creative_mode"})
        if proof["schema"] != "native-owned-image-plan.v1" or proof["scope"] != "native_creator_private_generate":
            fail("native_plan_owner_proof_missing")
        if (proof["tenant"], proof["subject"], proof["native_plan_id"]) != (p.tenant, p.subject, native_plan_id):
            fail("native_plan_owner_mismatch", 403)
        identifier(proof["receipt_reference"])
        if not isinstance(plan, dict) or plan.get("id") != native_plan_id:
            fail("native_plan_identity_mismatch", 503)
        jobs = plan.get("jobs")
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= 3 or len(canonical(plan).encode()) > 750000:
            fail("native_plan_size_limit", 413)
        actual = self.contexts.sources.plan_digest(jobs)
        if actual != sha(plan.get("digest")) or actual != sha(proof["native_plan_digest"]):
            fail("native_plan_digest_mismatch")
        if plan.get("status") not in {"approved", "running"} or plan.get("archived_at") or plan.get("deleted_at"):
            fail("native_plan_not_approved_active")
        if not isinstance(record.images, tuple) or len(record.images) != 3:
            fail("native_image_triplet_required")
        if sorted(x.get("candidate", 0) for x in record.images) != [1, 2, 3]:
            fail("native_image_triplet_required")
        if record.creative_mode not in {"direct_copy", "reference_led", "remix", "original_creative", "matched_retest"}:
            fail("native_creative_mode_missing")
        if (proof["image_requests_digest"] != digest(record.images) or proof["qa_profile_digest"] != digest(record.qa_profile) or
                proof["creative_mode"] != record.creative_mode):
            fail("native_owned_image_receipt_stale")
        return record

    def _proposal(self, p, task, record, instruction):
        if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 8000:
            fail("invalid_arguments", 400)
        if clean(instruction) != instruction: fail("instruction_contains_secret_pattern", 400)
        plan = record.native_plan
        return {"schema": "production-task-plan-binding.v1", "owner": {"tenant": p.tenant, "subject": p.subject},
                "origin": {"system": task["origin"], "task_id": task["task"]["id"],
                           "task_revision": task["task_revision"], "canonical_task_key": task["canonical_origin"]["canonical_task_key"],
                           "source_lineage_digest": task["source_lineage_digest"]},
                "native_plan": {"id": plan["id"], "digest": plan["digest"], "owner_receipt": record.owner_proof["receipt_reference"],
                                "owner_receipt_digest": digest(record.owner_proof), "image_requests_digest": digest(record.images),
                                "qa_profile_digest": digest(record.qa_profile), "creative_mode": record.creative_mode},
                "brief": {"text": task["canonical_brief"]["text"], "digest": task["canonical_brief"]["brief_digest"]},
                "instruction": {"text": instruction, "digest": digest(instruction)}, "policy": POLICY}

    def _check_human(self, p, purpose, proposal_digest, confirmation):
        closed(confirmation, {"reference", "tenant", "subject", "purpose", "proposal_digest", "confirmed_at", "expires_at"})
        identifier(confirmation["reference"])
        if (confirmation["tenant"], confirmation["subject"], confirmation["purpose"], confirmation["proposal_digest"]) != (
                p.tenant, p.subject, purpose, proposal_digest):
            fail("exact_human_confirmation_mismatch", 403)
        now = self.clock()
        first, last = confirmation["confirmed_at"], confirmation["expires_at"]
        if type(first) is not int or type(last) is not int or not first <= now + 5 or not now < last or not 0 < last-first <= 900:
            fail("exact_human_confirmation_expired", 403)
        if not self.human.current(p, confirmation): fail("exact_human_confirmation_revoked", 403)

    def binding_context(self, principal, args):
        closed(args, {"origin", "task_id", "native_plan_id", "instruction"})
        p = self._owner(principal)
        task = self._task(p, args["origin"], args["task_id"])
        record = self._record(p, args["native_plan_id"])
        proposal = self._proposal(p, task, record, args["instruction"])
        return {"schema": "production-binding-review.v1", "proposal": proposal, "proposal_digest": digest(proposal),
                "store_changed": False, "human_confirmation_required": True,
                "ready_for_generation": False, "native_paid_approval_included": False}

    def bind_task(self, principal, args):
        closed(args, {"origin", "task_id", "native_plan_id", "instruction", "expected_task_revision", "expected_native_digest", "request_id"})
        identifier(args["request_id"]); sha(args["expected_task_revision"]); sha(args["expected_native_digest"])
        p = self._owner(principal, "production.bind", "generation.plan")
        identifier(args["native_plan_id"])
        with self.fence.hold(p, args["native_plan_id"]):
            # The fresh source read and durable binding share the real native
            # lock. No task/plan/asset/status schema or data is changed here.
            task = self._task(p, args["origin"], args["task_id"])
            record = self._record(p, args["native_plan_id"])
            if task["task_revision"] != args["expected_task_revision"]: fail("stale_task_revision")
            if record.native_plan["digest"] != args["expected_native_digest"]: fail("stale_native_plan_digest")
            proposal = self._proposal(p, task, record, args["instruction"])
            human = self.human.confirmation(p, "bind_task_plan", digest(proposal))
            self._check_human(p, "bind_task_plan", digest(proposal), human)
            result = self.store.bind(p, proposal, human, args["request_id"],
                                     actor=getattr(principal, "actor", None), client_id=getattr(principal, "client_id", None))
        return {"binding_id": "bind_" + digest(result), "proposal_digest": result["proposal_digest"],
                "canonical_task_key": result["origin"]["canonical_task_key"], "native_plan_id": result["native_plan"]["id"],
                "native_paid_approval_included": False, "native_business_data_changed": False}

    def _bound(self, principal, native_plan_id, *scopes):
        p = self._owner(principal, *scopes)
        binding = self.store.binding(p, native_plan_id)
        if not self.human.current(p, binding["human_confirmation"]):
            fail("native_binding_instruction_revoked", 403)
        task = self._task(p, binding["origin"]["system"], binding["origin"]["task_id"])
        record = self._record(p, native_plan_id)
        current = self._proposal(p, task, record, binding["instruction"]["text"])
        if digest(current) != binding["proposal_digest"]: fail("stale_task_plan_binding")
        # Persisted binding is a historical human instruction, not a new OAuth
        # grant or paid approval. Current identity, owner and gates are separate.
        return p, binding, task, record

    def _export(self, p, binding, task, record):
        if self.image_compiler is None: fail("native_saved_image_compiler_missing", 503)
        sources = self.contexts.sources
        with sources.guard():
            # Native gen_cli.image_edit_payload reads this mutable config key.
            # Use a fresh dotted lookup; do not return the surrounding config.
            config = sources._module("config_loader")
            config.cfg.cache_clear()
            image_ratio = config.get("wavespeed.gpt_image_aspect_ratios.reel")
        if image_ratio != "9:16": fail("native_image_aspect_config_changed")
        ids = task["linked_records"]["ids"]
        test_id, account_id = ids.get("test_id"), ids.get("profile_id")
        if not test_id or not account_id: fail("native_task_account_test_link_missing")
        test = sources.test(p, test_id)
        decision = copy.deepcopy(test.get("evaluation") or {})
        if decision.get("stage") not in {"account_qualification", "stage_a", "production"}:
            fail("native_stage_outside_narrow_image_lane")
        stage = decision["stage"]
        if (test.get("test") or {}).get("profile_id") != account_id:
            fail("native_account_test_mismatch")
        with sources.guard():
            permission = sources._module("business_state").creative_permission(decision)
        if permission.get("allowed") is not True: fail("native_ofm_gate_blocked:" + str(permission.get("code", "unknown")))
        if stage in {"account_qualification", "stage_a"} and record.creative_mode != "direct_copy":
            fail("early_stage_requires_owner_direct_copy")
        jobs, creative_gates, episode_gates, route_gates, asset_gates = [], [], [], [], []
        ecs = {x.get("ec_id") for x in record.images}
        linked_ecs = set(ids.get("ec_ids") or ([ids["ec_id"]] if ids.get("ec_id") else []))
        if len(ecs) != 1 or not ecs <= linked_ecs: fail("native_task_ec_link_mismatch")
        qa = record.qa_profile
        closed(qa, {"schema", "id", "required_locks", "policy_digest"})
        if qa["schema"] != "native-image-qa-profile.v1": fail("native_qa_profile_missing")
        identifier(qa["id"]); sha(qa["policy_digest"])
        if not isinstance(qa["required_locks"], list) or not 1 <= len(qa["required_locks"]) <= 32:
            fail("native_qa_locks_missing")
        queue = {x["id"]: x for x in sources.queue(p)}
        plan_jobs = {x["id"]: x for x in record.native_plan["jobs"]}
        for image in record.images:
            closed(image, IMAGE_KEYS)
            e = image["evidence"]
            closed(e, {"schema", "task_brief_digest", "creative_digest", "creative_revision", "episode_digest",
                       "route_digest", "prompt_digest", "qa_profile_digest", "asset_receipts_digest", "receipt_reference"})
            if e["schema"] != "native-saved-image-request.v1": fail("native_image_evidence_missing")
            if e["task_brief_digest"] != binding["brief"]["digest"]: fail("native_image_brief_mismatch")
            if e["prompt_digest"] != digest(image["prompt"]): fail("native_image_prompt_changed")
            if e["qa_profile_digest"] != digest(qa): fail("native_image_qa_profile_changed")
            if image["settings"] != SETTINGS or image["negative_prompt"] != "": fail("native_image_lane_settings_changed")
            card = sources.card(p, image["ec_id"])
            if not card or card.get("status") != "approved": fail("native_ec_not_approved_active")
            work = card.get("workspace") or {}
            if work.get("archived_at") or work.get("deleted_at"): fail("native_ec_not_approved_active")
            creative = sources.creative_digest(card)
            if (creative != work.get("creative_digest") or creative != e["creative_digest"] or
                    work.get("creative_revision") != e["creative_revision"]): fail("native_creative_evidence_stale")
            assignments = work.get("test_assignments") or []
            if not any(x.get("test_id") == test_id and x.get("profile_id") == account_id and
                       x.get("creative_digest") == creative and x.get("creative_revision") == e["creative_revision"] for x in assignments):
                fail("native_ec_test_assignment_mismatch")
            episode = card.get("episode_card")
            if not isinstance(episode, dict) or not episode or digest(episode) != e["episode_digest"]:
                fail("native_episode_evidence_missing_or_stale")
            qid = image["native_queue_id"]
            saved, current = plan_jobs.get(qid), queue.get(qid)
            if saved is None or current is None: fail("native_queue_binding_missing")
            if (current.get("approved_plan_id"), current.get("approved_digest"), current.get("plan_digest")) != (
                    record.native_plan["id"], record.native_plan["digest"], record.native_plan["digest"]):
                fail("native_queue_approval_pointer_stale")
            route = sources.route(current)
            if route != saved.get("production_route") or digest(route) != e["route_digest"]:
                fail("native_route_stale")
            # Only the first-frame prep of native WAN is compiled here. The
            # generated frame is an output, so its sole missing-input status is
            # expected; any other missing input or routing warning is blocked.
            if (route.get("method") != "wan_first_frame" or "gpt_first_frame_preparation" not in route.get("preproduction", []) or
                    route.get("missing_inputs") not in ([], ["approved_first_frame"]) or route.get("warnings") or route.get("route_audit")):
                fail("native_route_outside_narrow_image_lane")
            if saved.get("intent") != record.creative_mode or current.get("intent") != record.creative_mode:
                fail("native_creative_mode_changed")
            iterative = saved.get("iterative_context") or {}
            if (iterative.get("test_id"), iterative.get("stage"), iterative.get("execution_concept_id"), iterative.get("ofm_action")) != (
                    test_id, stage, image["ec_id"], decision.get("next_action")):
                fail("native_saved_ofm_context_stale")
            inputs = image["inputs"]
            if not isinstance(inputs, list) or len(inputs) != 4 or tuple(x.get("role") for x in inputs) != ROLES:
                fail("native_image_roles_changed")
            # Compiler verifies native source pins, original-byte ownership,
            # source geometry/person-free/role evidence and trusted upload
            # receipts. It performs no upload, asset resolution or provider IO.
            receipt = self.image_compiler(p, image, record)
            closed(receipt, {"schema", "request_digest", "asset_receipts_digest", "receipt_reference"})
            if (receipt["schema"] != "native-image-compile-receipt.v1" or
                    receipt["request_digest"] != digest({k: image[k] for k in IMAGE_KEYS - {"evidence"}}) or
                    receipt["asset_receipts_digest"] != e["asset_receipts_digest"]):
                fail("native_image_compile_receipt_mismatch")
            identifier(receipt["receipt_reference"])
            jobs.append({k: copy.deepcopy(image[k]) for k in ("key", "ec_id", "candidate", "pool", "max_cost", "unit", "prompt", "negative_prompt", "settings", "inputs")})
            jobs[-1].update(stage="first_frame", route="image_composite", provider="wavespeed", model=MODEL,
                            dependencies=[], required_qa_locks=copy.deepcopy(qa["required_locks"]))
            creative_gates.append({"ec_id": image["ec_id"], "digest": creative, "revision": e["creative_revision"]})
            episode_gates.append({"ec_id": image["ec_id"], "episode_digest": e["episode_digest"]})
            route_gates.append({"queue_id": qid, "route": route})
            asset_gates.append(receipt)
        snapshot = {"schema": "reels-native-batch-export.v1", "native_plan_id": record.native_plan["id"],
                    "native_digest": record.native_plan["digest"],
                    "origin": {**binding["origin"], "brief_digest": binding["brief"]["digest"]},
                    "brief": binding["brief"]["text"],
                    "workflow": {"stage": stage, "creative_mode": record.creative_mode, "pack_kind": "approved_assets",
                                 "experiment_decision_owner": "human", "allowed_native_action": "generate_approved_assets",
                                 "account_id": account_id, "test_id": test_id},
                    "gates": {"ec_digest": digest(creative_gates), "episode_digest": digest(episode_gates),
                              "route_digest": digest({"native_routes": route_gates, "image_aspect_ratio": image_ratio}), "assets_digest": digest(asset_gates),
                              "ofm_digest": digest({"decision": decision, "permission": permission}), "qa_profile_digest": digest(qa)}, "jobs": jobs}
        validate_snapshot(snapshot, self.pools)
        if len(canonical(snapshot).encode()) > 160000: fail("native_export_size_limit", 413)
        return snapshot

    def snapshot(self, principal, native_plan_id):
        p, binding, task, record = self._bound(principal, identifier(native_plan_id))
        return self._export(p, binding, task, record)

    @contextmanager
    def guard(self, principal, snapshot):
        identifier(snapshot.get("native_plan_id"))
        p = self._owner(principal)
        with self.fence.hold(p, snapshot["native_plan_id"]):
            fresh = self.snapshot(principal, snapshot["native_plan_id"])
            if canonical(fresh) != canonical(snapshot): fail("stale_native_snapshot")
            yield

    def _paid_proposal(self, p, fresh, binding, batch_digest):
        # Engine passes the subset digest, not its keys. For this fixed triplet
        # the seven possible ordered subsets can be reproduced exactly. Never
        # approve an opaque caller-supplied digest or show different cost keys.
        plan_digest = digest({"tenant": p.tenant, "subject": p.subject,
                              "snapshot": fresh, "pool_config": self.pools})
        all_keys = [x["key"] for x in fresh["jobs"]]
        matches = [list(keys) for count in range(1, len(all_keys)+1)
                   for keys in itertools.combinations(all_keys, count)
                   if approval_digest(plan_digest, list(keys)) == batch_digest]
        if len(matches) != 1: fail("exact_native_subset_digest_mismatch", 403)
        selected = matches[0]
        totals = {}
        for job in fresh["jobs"]:
            if job["key"] in selected:
                totals[job["unit"]] = totals.get(job["unit"], 0) + job["max_cost"]
        return {"schema": "production-exact-paid-approval.v1", "owner": {"tenant": p.tenant, "subject": p.subject},
                "batch_digest": batch_digest, "snapshot_digest": digest(fresh), "binding_digest": digest(binding),
                "limits": {"job_keys": selected, "max_cost_by_unit": totals, "native_plan_id": fresh["native_plan_id"]}}

    def approval(self, principal, batch_digest, native_snapshot):
        sha(batch_digest)
        p = self._owner(principal, "generation.approve")
        native_plan_id = identifier(native_snapshot.get("native_plan_id"))
        with self.fence.hold(p, native_plan_id):
            fresh = self.snapshot(principal, native_plan_id)
            if canonical(fresh) != canonical(native_snapshot): fail("stale_native_snapshot")
            binding = self.store.binding(p, native_plan_id)
            proposal = self._paid_proposal(p, fresh, binding, batch_digest)
            human = self.human.confirmation(p, "paid_batch", digest(proposal))
            self._check_human(p, "paid_batch", digest(proposal), human)
            receipt = self.store.save_paid(p, {**proposal, "human_confirmation": human},
                                           actor=getattr(principal, "actor", None), client_id=getattr(principal, "client_id", None))
        return {"reference": receipt, "digest": batch_digest, "expires_at": human["expires_at"]}

    def still_authorized(self, principal, approval):
        try:
            closed(approval, {"reference", "digest", "expires_at"})
            p = self._owner(principal, "generation.run")
            payload = self.store.paid(p, approval["reference"])
            if payload["batch_digest"] != approval["digest"] or approval["expires_at"] != payload["human_confirmation"]["expires_at"]:
                return False
            if self.clock() >= approval["expires_at"] or not self.human.current(p, payload["human_confirmation"]): return False
            current = self.snapshot(principal, payload["limits"]["native_plan_id"])
            return digest(current) == payload["snapshot_digest"]
        except (Fault, ValueError, KeyError, TypeError): return False

    # QA evidence and original-byte access cannot be inferred from image
    # compilation. Their separate native factories remain mandatory.
    def qa_report(self, *args): fail("native_qa_report_factory_missing", 503)
    def release_report(self, *args): fail("native_release_report_factory_missing", 503)
    def asset(self, *args): fail("native_original_byte_asset_factory_missing", 503)
    def reconciliation_report(self, *args): fail("native_paid_reconciliation_factory_missing", 503)
