"""Inactive native contract: owner-directed LOCAL Preparing Stage A drafts only.

No provider/top-up code is called. All source measurements already exist on the
chosen qualification Test. A baseline snapshot, Test, seed, audit and retry receipt
commit in one campaigns transaction. Source evidence and account status are never
edited. This contract layers on the frozen marketing-admin-data.v1 candidate.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

try:
    from . import mcp_admin_data as N, test_reels as TR, state as S, fresh_accounts as FA
    from . import funnels as F, usr_workflow as U, work_planning as WP, cluster_intelligence as CI
    from . import test_design as TD
except ImportError:
    import mcp_admin_data as N
    import test_reels as TR
    import state as S
    import fresh_accounts as FA
    import funnels as F
    import usr_workflow as U
    import work_planning as WP
    import cluster_intelligence as CI
    import test_design as TD

CONTRACT_VERSION = "stage-a-local-preparing.v1"
PARENTS = {"icp": "active_icp", "position": "active_position", "brand_core": "active_brand_core",
    "face": "active_face", "relationship_role": "active_relationship_role"}
SELECT = ("account_id", "qualification_test_id", "strategy_cluster_id", "format_id")
CREATE = set(SELECT) | {"name", "owner_instruction", "expected_revision", "account_revision",
    "qualification_test_revision", "business_revision", "selection_digest", "baseline_id", "evidence_digest",
    "request_id", "reason", "planned_start"}


class StageAError(ValueError):
    def __init__(self, message, code="INVALID_REQUEST", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def digest(value):
    return N._digest(value)


def _strict(path, default=None):
    path = Path(path)
    if not path.exists() and default is not None:
        return copy.deepcopy(default)
    try:
        if path.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("bounded source read exceeded")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate key")
                result[key] = value
            return result
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
        if not isinstance(data, dict):
            raise ValueError("object required")
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise StageAError("A saved native evidence/catalog source cannot be read safely", "SOURCE_UNAVAILABLE", 503) from exc


def _stamp(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})", value):
        raise ValueError("an explicit observation offset is required")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_.:@-]{1,160}", value))


def _issue(issues, code, message):
    issues.append({"code": code, "message": message})


def _catalog():
    report = _strict(CI.REPORT_PATH)
    overlay = _strict(CI.OVERRIDES_PATH, CI._empty_state())
    rows = report.get("clusters")
    if (not isinstance(rows, list) or any(not isinstance(r, dict) or not _id(r.get("id")) for r in rows) or
            len({r["id"] for r in rows}) != len(rows) or
            any(not isinstance(overlay.get(k), dict) for k in ("cluster_overrides", "custom_clusters"))):
        raise StageAError("The native Cluster catalog is malformed", "SOURCE_UNAVAILABLE", 503)
    # Same merge order as cluster_intelligence.dataset; no media scan or writes.
    merged = {r["id"]: CI._deep_merge(r, overlay["cluster_overrides"].get(r["id"], {})) for r in rows}
    for key, row in overlay["custom_clusters"].items():
        if not isinstance(row, dict) or row.get("id") != key:
            raise StageAError("A saved custom Cluster identity is malformed", "SOURCE_UNAVAILABLE", 503)
        merged[key] = CI._deep_merge(row, overlay["cluster_overrides"].get(key, {}))
    return merged, digest({"report": report, "overlay": overlay})


def _baseline(parent, account, issues):
    before = len(issues)
    read = parent.get("qualification_read") or {}
    rows = read.get("rows")
    # The qualification Test's own design decides its shape: 9 distinct ECs x 1 for historical tests,
    # ECs x RVs (e.g. 3 x 2 = 6) for tests created with the configurable Test design.
    design = TD.of(parent)
    want_rows = design["reels"] if design else 9
    want_ecs = design["ecs"] if design else 9
    if not isinstance(rows, list) or len(rows) != want_rows or any(not isinstance(r, dict) for r in rows):
        _issue(issues, "BASELINE_ROWS_REQUIRED", f"Exactly {want_rows} saved qualification rows are required (the qualification "
               "Test's declared design); no provider top-up is allowed.")
        return None
    if any(r.get("status") == "removed" for r in rows):
        _issue(issues, "BASELINE_REMOVED_ROW", "A removed qualification Reel cannot enter the frozen baseline.")
    posts = [r.get("post_id") for r in rows]
    ecs = [r.get("ec_id") for r in rows]
    numbers = [r.get("n") for r in rows]
    if (not all(_id(v) for v in posts) or len(set(str(v) for v in posts)) != want_rows or
            any(type(n) is not int for n in numbers) or len(set(str(n) for n in numbers)) != want_rows):
        _issue(issues, "BASELINE_IDENTITIES_REQUIRED", f"The {want_rows} saved rows need distinct post IDs and row identities.")
    if not all(_id(v) for v in ecs) or len(set(str(v) for v in ecs)) != want_ecs:
        _issue(issues, "QUALIFICATION_EC_IDENTITIES_REQUIRED", f"Qualification must retain {want_ecs} distinct saved EC identities "
               "as declared; no remapping is inferred.")
    elif design and any(sum(str(v) == str(e) for v in ecs) != design["rvs_per_ec"] for e in set(ecs)):
        _issue(issues, "QUALIFICATION_EC_IDENTITIES_REQUIRED", f"Each qualification EC needs exactly {design['rvs_per_ec']} saved RV rows.")
    schedule = parent.get("qualification_schedule") or {}
    if schedule and (not isinstance(schedule.get("post_ids"), list) or set(schedule["post_ids"]) != set(posts)):
        _issue(issues, "QUALIFICATION_MEMBERSHIP_CHANGED", "Saved qualification membership must match these exact baseline post IDs.")
    try:
        TR.RS._validate_read_accounts(parent, rows)
    except ValueError:
        _issue(issues, "BASELINE_ACCOUNT_MISMATCH", "Saved provider-linked rows do not match the native account mapping.")
    try:
        minimum, maximum = U.read_policy(parent)
        if minimum < TR.RS.READ_AGE_HOURS:
            raise ValueError("policy younger than the native 72-hour baseline")
    except (ValueError, TypeError):
        _issue(issues, "SAVED_READ_POLICY_REQUIRED", "A saved native timed read policy at or after the native 72-hour baseline is required.")
        minimum = maximum = None
    observations = []
    now = datetime.now(timezone.utc)
    for row in rows:
        n = row.get("n")
        for field in ("views", "reach"):
            value = TR.RS._num(row.get(field))
            if (field == "reach" and value is None) or isinstance(row.get(field), bool) or (value is not None and (not math.isfinite(value) or value < 0)):
                _issue(issues, "BASELINE_METRIC_MISSING_OR_INVALID", f"Saved baseline row {n} has missing/invalid {field}; no number is invented.")
        try:
            published, locked = _stamp(row.get("published_at")), _stamp(row.get("locked_at"))
            age = (locked - published).total_seconds() / 3600
            if published > locked or locked > now or (minimum is not None and not minimum <= age <= maximum):
                raise ValueError("saved read outside declared native window")
            declared = TR.RS._num(row.get("read_age_hours"))
            if declared is not None and (not math.isfinite(declared) or abs(declared - age) > .11):
                raise ValueError("saved age conflicts with saved timestamps")
            observations.append({"post_id": row.get("post_id"), "ec_id": row.get("ec_id"),
                "published_at": row["published_at"], "native_locked_at": row["locked_at"],
                "native_read_age_hours": age, "provider_updated_at": row.get("zernio_updated_at"),
                "provider_observed_at": None, "observation_provenance": "saved native freeze time; provider observation time is not inferred"})
        except (ValueError, TypeError):
            _issue(issues, "SAVED_OBSERVATION_TIME_REQUIRED", f"Saved row {n} needs a native freeze/publication time within its declared read window; late/backfilled observations are not inferred.")
    try:
        recorded = _stamp(read.get("recorded_at"))
        if recorded > now or any(_stamp(r["native_locked_at"]) > recorded for r in observations):
            raise ValueError("read record predates its observations")
    except (ValueError, TypeError):
        _issue(issues, "SAVED_READ_RECORD_TIME_REQUIRED", "The saved qualification read needs its original recorded_at time.")
    if len(issues) != before:
        return None
    # Unchanged native row extraction + median formula. Additional proof below
    # never substitutes a metric, qualification decision or readiness flag.
    base = TR.stage_a_saved_attention_rows(parent)
    native = TR.stage_a_frozen_attention_baseline(parent, base, frozen_at=read["recorded_at"])
    if native["reach_median"] <= 0:
        _issue(issues, "BASELINE_NOT_COMPARABLE", "A zero-reach median cannot provide a usable attention comparison.")
        return None
    evidence = {"qualification_test_id": parent["id"], "account_id": account["id"],
        "qualification_read": read, "measurement_policy": parent.get("measurement_policy"),
        "qualification_membership": schedule, "native_observations": observations,
        "metric_provenance": {"views": "saved qualification rows", "reach": "saved qualification rows"}}
    proof = digest(evidence)
    return {"baseline_id": "baseline_" + proof, "evidence_digest": proof,
        "native_medians": {k: native[k] for k in ("reels", "views_median", "reach_median", "source")},
        "persisted_baseline": False, "source_observations_already_saved_and_frozen": True,
        "source_read_digest": digest(read), "source_read_recorded_at": read["recorded_at"],
        "observations": observations, "distinct_ecs": want_ecs, "rows": want_rows,
        "_evidence_packet": copy.deepcopy(evidence),
        "provider_refresh_performed": False}


def _snapshot(selection):
    if set(selection) != set(SELECT) or any(not _id(v) for v in selection.values()):
        raise StageAError("Select exact native account, qualification Test, saved Cluster and Format IDs")
    campaigns, accounts, business = N._test_context_data()
    catalog, catalog_digest = _catalog()
    issues = []
    account = next((r for r in accounts["profiles"] if r["id"] == selection["account_id"]), None)
    parent = next((r for r in campaigns["campaigns"] if r["id"] == selection["qualification_test_id"]), None)
    cluster = catalog.get(selection["strategy_cluster_id"])
    if not account or account.get("archived") or account.get("discarded") or account.get("active") is False or account.get("enabled") is False or N.OW.qualification_failed(account):
        _issue(issues, "ACCOUNT_INELIGIBLE", "The exact native account must be active and free of an account-level qualification failure.")
    if (not parent or parent.get("profile_id") != selection["account_id"] or
            parent.get("ofm_stage") != "account_qualification" or parent.get("evidence_domain", "reel") != "reel" or
            parent.get("archived") or parent.get("failed") or parent.get("active") is False):
        _issue(issues, "QUALIFICATION_PARENT_INELIGIBLE", "Choose an existing, unarchived, nonfailed Reel qualification Test on this exact account.")
    if not cluster or cluster.get("id") != selection["strategy_cluster_id"] or not isinstance(cluster.get("label"), str) or not cluster["label"].strip() or cluster.get("archived") or cluster.get("deleted_at") or cluster.get("enabled") is False:
        _issue(issues, "SAVED_CLUSTER_REQUIRED", "The chosen Strategy Cluster must already exist in the native catalog.")
    if parent:
        if not TR.stage_a_qualification_passes(parent):
            _issue(issues, "QUALIFICATION_NOT_PASSED", "The native qualification evaluator or an already-recorded owner Qualify call must establish eligibility; this tool never makes that call.")
        for field, active_key in PARENTS.items():
            source_id = (parent.get(field) or {}).get("id")
            current_id = (business.get(active_key) or {}).get("id")
            if not _id(source_id) or source_id != current_id:
                _issue(issues, "PARENT_RECIPE_CHANGED", "Saved qualification ICP/Position/Brand Core/Face/relationship-role IDs must match the current native parent versions.")
        if (parent.get("format") or {}).get("id") != selection["format_id"]:
            _issue(issues, "FORMAT_PARENT_MISMATCH", "Initial Stage A keeps the qualification parent's exact saved control Format.")
    running = [c["id"] for c in campaigns["campaigns"] if c.get("profile_id") == selection["account_id"] and
        c.get("evidence_domain", "reel") == "reel" and not c.get("failed") and not c.get("archived") and
        c.get("active") is not False and c.get("ofm_stage") in {"stage_a", "usr_repair", "pvr_repair"}]
    if running:
        _issue(issues, "STAGE_A_OR_REPAIR_ALREADY_DECLARED", "An existing Stage A/repair keeps its native Test ID; no duplicate experiment is created.")
    baseline = _baseline(parent, account, issues) if parent and account else None
    recipe = {k: copy.deepcopy((parent or {}).get(k)) for k in (*PARENTS, "format")}
    recipe["strategy_cluster"] = {"id": cluster["id"], "label": cluster["label"]} if cluster else None
    context = {"contract_version": CONTRACT_VERSION, **selection,
        "revision": digest({"campaigns": campaigns, "accounts": accounts, "business": business, "catalog_digest": catalog_digest}),
        "account_revision": digest(account), "qualification_test_revision": digest(parent),
        "business_revision": digest(business), "selection_digest": digest({"selection": selection, "recipe": recipe, "catalog_digest": catalog_digest}),
        "recipe": recipe, "baseline": baseline, "eligible": not issues and baseline is not None,
        "blocking_reasons": issues, "provider_refresh_performed": False, "launch_performed": False,
        "readiness_set_automatically": False,
        "_freshness": {"source_read_recorded_at": (baseline or {}).get("source_read_recorded_at"),
            "provider_observed_at": None, "note": "Server read/freeze time differs from provider observation; missing provider timestamps stay unknown."}}
    return context, campaigns, accounts, business


@S.campaigns_serialized
def creation_context(selection, *, actor):
    N._actor(actor)
    public = copy.deepcopy(_snapshot(selection)[0])
    if public.get("baseline"):
        public["baseline"].pop("_evidence_packet", None)
    return public


def _result(data, test_id, replayed):
    camp = next((r for r in data["campaigns"] if r["id"] == test_id), None)
    if camp is None:
        raise StageAError("The saved draft is missing; it will not be recreated", "RECEIPT_TARGET_MISSING", 409)
    baseline = (camp.get("ofm_metrics") or {}).get("attention_baseline") or {}
    return {"ok": True, "test_id": test_id, "test_revision": digest(camp), "profile_id": camp.get("profile_id"),
        "ofm_stage": camp.get("ofm_stage"), "workflow_status": camp.get("workflow_status"),
        "planning_task_id": (camp.get("work_planning_seed") or {}).get("id"),
        "planning_task_owner": (camp.get("work_planning_seed") or {}).get("owner"),
        "baseline_id": baseline.get("baseline_id"), "evidence_digest": baseline.get("evidence_digest"),
        "qualification_test_id": baseline.get("qualification_test_id"), "replayed": replayed,
        "provider_refresh_performed": False, "launch_performed": False, "account_registry_changed": False,
        "active_business_pointer_changed": False,
        "native_projection_note": "Native boards may show the new planned Stage A card; it is not running, launched or passed.",
        "readiness_set_automatically": False}


@S.campaigns_serialized
def create(args, *, actor):
    N._actor(actor)
    required = CREATE - {"planned_start"}
    if not isinstance(args, dict) or set(args) - CREATE or not required <= set(args):
        raise StageAError("Supply the exact selection, revisions, saved baseline proof and owner instruction")
    selection = {k: args[k] for k in SELECT}
    for key in ("account_revision", "qualification_test_revision", "business_revision", "selection_digest", "evidence_digest"):
        if not re.fullmatch(r"[a-f0-9]{64}", str(args[key])):
            raise StageAError("Read the exact native context revisions first", "REVISION_REQUIRED", 409)
    if not re.fullmatch(r"baseline_[a-f0-9]{64}", str(args["baseline_id"])):
        raise StageAError("An immutable saved-evidence baseline ID is required")
    N._text(args["name"], "name", 240, True)
    N._text(args["owner_instruction"], "owner_instruction", 2000, True)
    if "planned_start" in args:
        WP._date(args["planned_start"])
    fingerprint = N._request("test.create_local_stage_a_draft", args, args["expected_revision"],
        args["request_id"], args["reason"], actor, args["qualification_test_id"])
    data = S.read_campaigns_strict()
    prior = N._prior(data, args["request_id"], fingerprint)
    if prior:
        return _result(data, prior["record_id"], True)
    context, data, accounts, business = _snapshot(selection)
    if args["expected_revision"] != context["revision"] or any(args[k] != context[k] for k in
            ("account_revision", "qualification_test_revision", "business_revision", "selection_digest")):
        raise StageAError("A native account/parent/evidence/selection source changed; reread and review before creating", "REVISION_CONFLICT", 409)
    if not context["eligible"]:
        raise StageAError("Saved evidence is incomplete or ineligible; owner review is required", "BASELINE_INELIGIBLE", 409)
    proof = context["baseline"]
    if args["baseline_id"] != proof["baseline_id"] or args["evidence_digest"] != proof["evidence_digest"]:
        raise StageAError("The requested immutable baseline proof does not match saved native evidence", "BASELINE_PROOF_CONFLICT", 409)
    parent = next(r for r in data["campaigns"] if r["id"] == selection["qualification_test_id"])
    FA.require_campaign_ready({"profile_id": selection["account_id"], "evidence_domain": "reel"})
    frozen_at = U.stamp()
    baseline = TR.stage_a_frozen_attention_baseline(parent, TR.stage_a_saved_attention_rows(parent), frozen_at=frozen_at)
    baseline.update({k: copy.deepcopy(proof[k]) for k in ("baseline_id", "evidence_digest", "observations", "source_read_digest", "source_read_recorded_at", "distinct_ecs")})
    baseline.update(qualification_test_id=parent["id"], qualification_test_revision=context["qualification_test_revision"],
        account_id=selection["account_id"], provider_refresh_performed=False,
        frozen_evidence=copy.deepcopy(proof["_evidence_packet"]),
        freeze_provenance=f"native median over the exact {proof.get('rows', 9)} already-saved qualification EC/post observations")
    payload = {"name": args["name"], "profile_id": selection["account_id"], "evidence_domain": "reel",
        "ofm_stage": "stage_a", "mode": "reels", "test_timezone": parent.get("test_timezone") or "America/New_York",
        **copy.deepcopy(context["recipe"]), "ofm_metrics": {"attention_baseline": baseline},
        "ofm_validation": {"tracking_valid": None, "account_healthy": None, "fixed_conditions_valid": None}}
    camp = F._campaign_candidate(payload, campaign_id=F.next_campaign_id(), business_state=copy.deepcopy(business))
    camp.update(workflow_status="preparing", planned_start=args.get("planned_start"))
    camp["work_planning_seed"] = WP.test_task_seed(camp)
    event = N._audit(actor, args["request_id"], fingerprint, "create_local_stage_a_draft", args["reason"], args["expected_revision"],
        {"test": {"before": None, "after": {"id": camp["id"], "profile_id": camp["profile_id"], "workflow_status": "preparing", "baseline_id": baseline["baseline_id"]}}})
    event.update(owner_instruction=args["owner_instruction"], source_parent_test_id=parent["id"],
        source_parent_revision=context["qualification_test_revision"], evidence_digest=proof["evidence_digest"],
        selection_digest=context["selection_digest"], launch_authorized=False)
    camp["management_history"] = [event]
    # Recheck the unmodified source snapshot immediately before the one-file
    # commit. Business/catalog are snapshot-bound references, never co-mutated.
    current = _snapshot(selection)[0]
    if current["revision"] != context["revision"]:
        raise StageAError("A referenced native source changed during preparation", "REVISION_CONFLICT", 409)
    with S.campaigns_transaction() as transaction:
        if transaction != data:
            raise StageAError("Test storage changed before its atomic commit", "REVISION_CONFLICT", 409)
        transaction["campaigns"].append(camp)
        transaction[N._RECEIPTS] = [*N._receipts(transaction), {"request_id": args["request_id"], "fingerprint": fingerprint,
            "record_id": camp["id"], "action": "test.create_local_stage_a_draft"}]
    return _result(transaction, camp["id"], False)
