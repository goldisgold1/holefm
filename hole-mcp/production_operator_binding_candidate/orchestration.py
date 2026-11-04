"""Operator binding for assistant-orchestrated WAN on the live Production graph.

Default off: nothing changes unless `assistant_orchestration_runtime` is present
and enabled with 1-3 real owned C5 plan bindings. The server never calls a
provider; the assistant uses its connected WaveSpeed app. This module adds one
owner rule on top of the frozen orchestration package: a WAN task (one batch,
fenced per canonical task, single-use claims, so no silent retries) may not
plan more than `task_cap_micros`, which can never exceed US$30.
"""
import hashlib
import re
from pathlib import Path

KEY = 'assistant_orchestration_runtime'
OWNER_TASK_LIMIT_MICROS = 30_000_000  # Owner instruction: US$30 per requested task/batch incl. retries.
FIELDS = frozenset({'enabled', 'pool', 'task_cap_micros', 'subject', 'bindings'})
BINDING_FIELDS = frozenset({'native_plan_id', 'native_plan_snapshot_digest', 'queue_id', 'queue_revision',
                            'path', 'file_sha256', 'reference'})
HEX = re.compile('[a-f0-9]{64}')
REVIEW_TOOL = 'generation_wan_app_review_prepare'


class OrchestrationError(ValueError):
    pass


def require(condition, code):
    if not condition: raise OrchestrationError(code)


def options(config):
    value = config.get(KEY)
    if value is None: return None
    require(isinstance(value, dict) and type(value.get('enabled')) is bool, 'closed_orchestration_configuration_required')
    if not value['enabled']:
        require(set(value) == {'enabled'}, 'disabled_orchestration_must_be_exactly_disabled')
        return None
    require(set(value) in (FIELDS, FIELDS | {'plan_dir'}), 'closed_orchestration_configuration_required')
    require(value['pool'] == 'wavespeed', 'assistant_wan_uses_existing_wavespeed_pool')
    cap = value['task_cap_micros']
    require(type(cap) is int and 0 < cap <= OWNER_TASK_LIMIT_MICROS, 'task_cap_must_not_exceed_owner_limit')
    require(isinstance(value['subject'], str) and value['subject'].startswith('main.'), 'fixed_owner_subject_required')
    if 'plan_dir' in value:
        # Owner 2026-10-18: plans dropped in plan_dir are bound at service start (a path unit restarts the
        # services when the folder changes); the assistant picks one by queue_id. No plan -> WAN stays off.
        require(value['bindings'] == [] and isinstance(value['plan_dir'], str) and Path(value['plan_dir']).is_absolute(), 'dynamic_c5_plan_dir_required')
        found = directory_bindings(value['plan_dir'])
        if not found: return None
        value = {k: v for k, v in value.items() if k != 'plan_dir'}; value['bindings'] = found
    bindings = value['bindings']
    require(isinstance(bindings, list) and 1 <= len(bindings) <= 3, 'one_to_three_owned_c5_bindings_required')
    for row in bindings:
        require(isinstance(row, dict) and set(row) == BINDING_FIELDS, 'closed_c5_binding_required')
        require(all(isinstance(row[k], str) and row[k] for k in BINDING_FIELDS), 'closed_c5_binding_required')
        require(Path(row['path']).is_absolute() and HEX.fullmatch(row['file_sha256']), 'pinned_absolute_c5_plan_required')
    require(len({r['queue_id'] for r in bindings}) == len(bindings), 'duplicate_c5_queue_binding')
    return value


def directory_bindings(plan_dir):
    """Newest 1-3 complete `<queue_id>.json` + `<queue_id>.binding.json` pairs in plan_dir."""
    import json
    root = Path(plan_dir)
    if not root.is_dir() or root.is_symlink(): return []
    rows = []
    for meta in root.glob('*.binding.json'):
        try:
            if meta.is_symlink() or meta.stat().st_size > 64_000: continue
            row = json.loads(meta.read_text(encoding='utf-8'))
            plan = root / (meta.name[:-len('.binding.json')] + '.json')
            if plan.is_symlink() or not plan.is_file() or not 0 < plan.stat().st_size <= 2_000_000: continue
            keys = ('native_plan_id', 'native_plan_snapshot_digest', 'queue_id', 'queue_revision', 'reference')
            if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row.get(k) for k in keys): continue
            if row['queue_id'] + '.binding.json' != meta.name: continue
            rows.append((meta.stat().st_mtime, {**{k: row[k] for k in keys}, 'path': str(plan.resolve()),
                                                'file_sha256': hashlib.sha256(plan.read_bytes()).hexdigest()}))
        except (OSError, ValueError):
            continue
    rows.sort(key=lambda r: r[0], reverse=True)
    return [r for _, r in rows[:3]]


def descriptors(config):
    if options(config) is None: return []
    from production_assistant_orchestration_candidate.wan_catalog import definitions
    return definitions()


def names(config):
    return frozenset(row['name'] for row in descriptors(config))


class CappedCatalog:
    """Delegating catalog: refuses a WAN review above the owner task cap before any page is prepared."""
    def __init__(self, base, cap):
        self._base, self._cap = base, cap

    def __getattr__(self, name):
        return getattr(self._base, name)

    def call_result(self, p, name, arguments, *args, **kwargs):
        if name == REVIEW_TOOL:
            total = _planning_total(arguments)
            require(total is not None and total <= self._cap, 'owner_task_spend_limit_exceeded')
        return self._base.call_result(p, name, arguments, *args, **kwargs)


def _planning_total(arguments):
    if not isinstance(arguments, dict): return None
    target = arguments.get('target', arguments)
    if not isinstance(target, dict): return None
    caps = target.get('child_maximum_micros')
    total = target.get('maximum_planning_micros')
    if type(total) is not int or not isinstance(caps, dict) or any(type(v) is not int for v in caps.values()):
        return None
    return max(total, sum(caps.values()))


def cap_service(service, cap):
    """Second, binding gate at the only point that reserves exposure."""
    original = service.authorize_parent

    def authorize_parent(p, batch_id, expected_revision, request_id):
        payload = {'batch_id': batch_id, 'expected_revision': expected_revision}
        with service.engine._read() as db:
            if service.engine._replay(db, p, 'assistant_wan_authorize_v2', request_id, payload):
                return original(p, batch_id, expected_revision, request_id)  # exact replay, already within cap
            batch, snap = service._snapshot(db, p, batch_id)
        receipt = service._approval(p, batch, snap)
        total = sum(receipt['proposal']['child_maximum_micros'].values())
        require(total <= cap, 'owner_task_spend_limit_exceeded')
        return original(p, batch_id, expected_revision, request_id)

    service.authorize_parent = authorize_parent
    return service


def bind_private(dispatch, config, *, marketing_root, guard, role_policy, ffprobe, ffprobe_sha256, pinned):
    """Wrap the existing Production dispatch (Marketing role) with WAN orchestration."""
    value = options(config)
    if value is None: return dispatch
    from production_release_integration_candidate.dispatch import ProductionDispatch
    from production_assistant_orchestration_candidate.factory import bind_wan
    from production_assistant_orchestration_candidate.contract import POLICY
    from production_connected_evidence_v2_candidate.native.probes import FixedFFprobe
    from production_wan_apps_handoff_candidate.source import NativeC5Planning
    from production_wan_apps_handoff_candidate.bindings import C5PlanFile, FixedC5PlanFiles
    from production_kling_mcp_handoff_candidate.deadline import HandoffDispatch
    require(isinstance(dispatch, ProductionDispatch) and dispatch.app_worker is None, 'saved_only_production_dispatch_required')
    c5 = NativeC5Planning(marketing_root, enabled=True)
    files = FixedC5PlanFiles([C5PlanFile('main', value['subject'], r['native_plan_id'], r['native_plan_snapshot_digest'],
                                         r['queue_id'], r['queue_revision'], Path(r['path']), r['file_sha256'], r['reference'])
                              for r in value['bindings']], enabled=True)

    def check_execution_policy(path, sha256):
        role_policy.verify()
        pinned(path, sha256)

    composed, service = bind_wan(dispatch.bundle, c5_sources=c5, bindings=files, pool=value['pool'],
                                 ffprobe_config=FixedFFprobe(Path(ffprobe), ffprobe_sha256),
                                 check_execution_policy=check_execution_policy, check_sources=guard,
                                 evidence_policy=POLICY, enabled=True)
    cap_service(service, value['task_cap_micros'])
    from dataclasses import replace
    composed = replace(composed, catalog=CappedCatalog(composed.catalog, value['task_cap_micros']))
    approved = frozenset(dispatch.approved_tools or ()) | names(config)
    return HandoffDispatch(dispatch.base, composed, dispatch.guard, enabled=True, approved_tools=approved)


def bind_authorizer(dispatch, config):
    if options(config) is None: return dispatch
    from production_assistant_orchestration_candidate.factory import bind_authorizer_reads
    return bind_authorizer_reads(dispatch, enabled=True)


def gateway_client(client_class, config):
    if options(config) is None: return client_class
    from production_kling_mcp_handoff_candidate.deadline import DeadlineWorkflowRPC
    return DeadlineWorkflowRPC
