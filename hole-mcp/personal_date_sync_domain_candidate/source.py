"""Fixed own-source date CAS. No Self handle, private token or public selector.

Saved detail policy is preserved: fresh operating-state rules admit unrelated
noncritical errors, while control/camps errors remain fatal. The rules wrapper
is process-local and ContextVar bound; no native Marketing source is edited.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import date
import re

from hole_mcp.security import Fault
from hole_mcp.task_origin import task_origin
from task_bridge_candidate.marketing_source import digest

NAME = 'self_linked_task_sync_date'
SCOPES = frozenset({'marketing.read', 'marketing.tasks.write', 'self.read', 'self.tasks.write'})
HEX = re.compile(r'^[a-f0-9]{64}$')
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$')
SOURCE_ID = re.compile(r'^wp_[a-f0-9]{24}$')
_rules = ContextVar('hole_mcp_personal_date_saved_rules', default=None)
_active = ContextVar('hole_mcp_personal_date_last_commit', default=None)


def fail(code, status=409):
    raise Fault(code, 'The personal linked date sync was rejected; read both current task contexts before retrying', status)


def source_revision(task):
    return digest({k: task.get(k) for k in ('id', 'source_key', 'title', 'details', 'owner', 'scheduled_date',
        'status', 'links', 'source_eligible', 'source_waiting', 'history', 'updated_at', 'done_checks', 'done_evidence')})


def install_commit_check(planner):
    original = planner._write
    if getattr(original, '_hole_mcp_personal_date_guard', False) is True:
        return
    def write(data):
        current = _active.get()
        if current is not None:
            current['check']()
            matches = [t for t in data.get('tasks', []) if t.get('id') == current['task_id']]
            if len(matches) != 1 or matches[0].get('owner') != current['owner']:
                fail('source_owner_changed', 403)
            row = matches[0]
            if row.get('scheduled_date') != current['date'] or row.get('status') in {'done', 'cancelled'}:
                fail('source_task_changed')
            history = row.get('history') or []
            if not history or history[-1].get('request_id') != current['request_id']:
                fail('native_audit_contract_changed', 503)
        return original(data)
    write._hole_mcp_personal_date_guard = True
    if getattr(original, '_hole_mcp_task_origin', False) is True:
        write._hole_mcp_task_origin = True
    planner._write = write


def validate_request(request):
    if (not isinstance(request, dict) or set(request) != {'self_task_id', 'expected_revision', 'request_id', 'reason', 'adopt_war_map_only'}
            or not isinstance(request['self_task_id'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}', request['self_task_id'])
            or not HEX.fullmatch(request['expected_revision'] if isinstance(request['expected_revision'], str) else '')
            or not ID.fullmatch(request['request_id'] if isinstance(request['request_id'], str) else '')
            or not isinstance(request['reason'], str) or not request['reason'].strip() or len(request['reason']) > 500
            or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', request['reason'])
            or type(request['adopt_war_map_only']) is not bool):
        fail('invalid_arguments', 400)


def selected_date(context, request):
    validate_request(request)
    if isinstance(context, dict) and context.get('schema') == 'self-linked-sharing-context.v1':
        return _company_selected_date(context, request)
    if not isinstance(context, dict) or context.get('schema') != 'self-personal-linked-date-context.v1':
        fail('linked_guard_required', 403)
    task, native, source = (context.get(k) for k in ('task', 'native', 'source'))
    if not all(isinstance(v, dict) for v in (task, native, source)):
        fail('linked_guard_required', 403)
    if (context.get('revision') != request['expected_revision'] or task.get('self_task_id') != request['self_task_id']
            or task.get('archived') is not False or task.get('scope') != 'personal'
            or task.get('status') in {'Done', 'Cancelled', 'Canceled'}):
        fail('linked_revision_conflict')
    if (not SOURCE_ID.fullmatch(source.get('task_id', '')) or task.get('holefmRef') != 'plan:' + source['task_id']
            or source.get('holefmRef') != task['holefmRef'] or not HEX.fullmatch(source.get('revision', ''))):
        fail('source_binding_mismatch')
    policy, present, fields = (native.get(k) for k in ('holefmPlanCalendarPolicy', 'policy_present', 'calendar_fields_present'))
    if (type(present) is not bool or fields != [] or not (policy == 'war_map_only' and present
            or policy is None and present is False and request['adopt_war_map_only'] is True)):
        fail('war_map_date_sync_required')
    value = task.get('deadline')
    if value is not None:
        try:
            if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                raise ValueError()
            date.fromisoformat(value)
        except ValueError:
            fail('invalid_planned_date', 400)
    return value


def _company_selected_date(context, request):
    """Company-scoped linked task (native Company bridge context): war_map_only policy already set, no adoption."""
    task, native, source = (context.get(k) for k in ('task', 'native', 'source'))
    if not all(isinstance(v, dict) for v in (task, native, source)):
        fail('linked_guard_required', 403)
    if (context.get('revision') != request['expected_revision'] or task.get('self_task_id') != request['self_task_id']
            or task.get('archived') is not False or task.get('scope') != 'company'
            or task.get('status') in {'Done', 'Cancelled', 'Canceled'}):
        fail('linked_revision_conflict')
    if (not SOURCE_ID.fullmatch(source.get('task_id', '')) or task.get('holefmRef') != 'plan:' + source['task_id']
            or source.get('holefmRef') != task['holefmRef'] or not HEX.fullmatch(source.get('revision', ''))):
        fail('source_binding_mismatch')
    if native.get('holefmPlanCalendarPolicy') != 'war_map_only' or request['adopt_war_map_only'] is not False:
        fail('war_map_date_sync_required')
    value = task.get('deadline')
    if value is not None:
        try:
            if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
                raise ValueError()
            date.fromisoformat(value)
        except ValueError:
            fail('invalid_planned_date', 400)
    return value


@contextmanager
def saved_rules(planner, rules):
    original = planner.rule_snapshot
    if getattr(original, '_hole_mcp_personal_date_rules', False) is not True:
        def current():
            bound = _rules.get()
            return deepcopy(bound['rules']) if bound is not None and bound['planner'] is planner else original()
        current._hole_mcp_personal_date_rules = True
        planner.rule_snapshot = current
    token = _rules.set({'planner': planner, 'rules': deepcopy(rules)})
    try:
        yield
    finally:
        _rules.reset(token)


class SourceDateCommit:
    """Only callable within the guarded original authenticated source-owner role.

    write_guard must deny unreviewed filesystem/syscalls in the owning role.
    assert_current, when supplied, may recheck authority only; it must not call
    Marketing packet/read methods, Self, Node or another locked native service.
    """
    def __init__(self, access, sources, planner, state, *, enabled=False, write_guard=None):
        if type(enabled) is not bool:
            raise ValueError('Explicit personal sync flag required')
        self.access, self.sources, self.planner, self.state = access, sources, planner, state
        self.enabled, self.write_guard = enabled, write_guard

    def _authority(self, identity):
        if not self.enabled:
            fail('activation_required', 403)
        p = self.access.principal_for(identity)
        if not p.allowed_tools or NAME not in p.allowed_tools:
            fail('tool_not_granted', 403)
        for scope in SCOPES:
            p.require(scope)
        if (p.tenant != 'main' or {'Vincent': ('owner', 'ceo'), 'Eleanor': ('member', 'coo')}.get(p.owner)
                != (p.role, p.task_owner_id)):
            fail('native_owner_binding_required', 403)
        self.access.current(p)
        actor = self.sources.current_actor(p)  # Native user projection only; no Marketing snapshot/lock.
        if not isinstance(actor, dict) or not {'marketing', 'self'} <= set(actor.get('modes') or []):
            fail('current_native_identity_required', 403)
        return p

    def _fresh_rules(self, p):
        backend = self.sources.backend
        # Same fixed fields and critical-error rule as saved marketing_task_detail,
        # built under the existing campaigns lock and without its 10s cache.
        with backend._read_context():
            snapshot = backend._m('operating_state').build(include_work_plan=False)
        if not isinstance(snapshot, dict) or {'control', 'camps'}.intersection(snapshot.get('errors', {})):
            fail('source_unavailable', 503)
        return {k: deepcopy(snapshot.get(k)) for k in ('tasks', 'accounts', 'tests', 'reads', 'generated_at')}

    def commit(self, identity, *, context, request, expected_source_revision, expected_marketing_revision, assert_current=None):
        if isinstance(context, dict) and (context.get('task') or {}).get('scope') == 'company' and isinstance(request, dict):
            request = {**request, 'adopt_war_map_only': request.get('adopt_war_map_only', False)}
        value = selected_date(context, request)
        if (context.get('task') or {}).get('scope') == 'company':
            cp = self.access.principal_for(identity) if hasattr(self.access, 'principal_for') else None
            if cp is not None:
                cp.require('self.company.read'); cp.require('self.company.tasks.write')
        if (not isinstance(expected_source_revision, str) or not HEX.fullmatch(expected_source_revision)
                or not isinstance(expected_marketing_revision, str) or not HEX.fullmatch(expected_marketing_revision)):
            fail('invalid_arguments', 400)
        if assert_current is not None and not callable(assert_current):
            fail('linked_guard_required', 403)
        p = self._authority(identity)
        planner, task_id, backend = self.planner, context['source']['task_id'], self.sources.backend
        if backend._m('work_planning') is not planner or backend._m('state') is not self.state:
            fail('native_module_binding_changed', 503)
        if backend.write_client is not None:
            fail('source_owner_role_required', 503)
        self.sources.check()
        if not callable(self.write_guard):
            fail('native_write_guard_required', 503)

        def fresh():
            if assert_current is not None:
                assert_current()
            self.sources.check()
            if self._authority(identity) != p:
                fail('identity_binding_mismatch', 403)

        args = {'task_id': task_id, 'patch': {'scheduled_date': value}, 'expected_revision': expected_marketing_revision,
                'request_id': request['request_id'], 'reason': request['reason'].strip()}
        fingerprint = planner._digest({'action': 'update', **{k: v for k, v in args.items() if k != 'request_id'}})
        _install_no_bridge()
        no_bridge = _NO_BRIDGE.set(True)
        try:
            return self._commit_locked(p, planner, task_id, backend, context, request, args, fingerprint, value,
                                       expected_source_revision, fresh)
        finally:
            _NO_BRIDGE.reset(no_bridge)

    def _commit_locked(self, p, planner, task_id, backend, context, request, args, fingerprint, value,
                       expected_source_revision, fresh):
        with self.write_guard():
            with self.state.campaigns_lock():
                fresh()
                rules = self._fresh_rules(p)
                with saved_rules(planner, rules):
                    with backend._read_context():
                        try:
                            view = planner.view(task_id=task_id, rules=rules)
                        except planner.WorkPlanningError as e:
                            fail(e.code, e.status)
                    task = view['task']
                    if (task.get('id') != task_id or planner._source_id(task.get('source_key', '')) != task_id
                            or task.get('source_key') != context['source']['canonical_source_key']):
                        fail('source_binding_mismatch')
                    if task.get('owner') != p.task_owner_id:
                        fail('forbidden', 403)
                    if task.get('archived_at') or task.get('deleted_at') or task.get('status') in {'done', 'cancelled'}:
                        fail('source_task_closed')
                    with planner._lock():
                        store = planner._store()
                        matches = [r for r in store['receipts'] if r.get('request_id') == request['request_id']]
                    if len(matches) > 1:
                        fail('native_receipt_invalid', 503)
                    receipt = matches[0] if matches else None
                    if receipt is not None:
                        if receipt.get('fingerprint') != fingerprint or receipt.get('task_id') != task_id:
                            fail('request_conflict')
                    else:
                        if context['source']['revision'] != expected_source_revision or source_revision(task) != expected_source_revision:
                            fail('source_revision_conflict')
                        if context['native'].get('holefmPlanDate') != task.get('scheduled_date'):
                            fail('marketing_date_changed')
                        if task.get('source_eligible') is not True:
                            fail('source_ineligible')
                    fresh()
                    with task_origin(planner, p, args):
                        install_commit_check(planner)
                        token = _active.set({'task_id': task_id, 'owner': p.task_owner_id, 'date': value,
                                             'request_id': request['request_id'], 'check': fresh})
                        try:
                            result = planner.apply('update', **args)
                        except planner.WorkPlanningError as e:
                            if e.code == 'revision_conflict':
                                _log_revision_conflict(planner, task_id, args['expected_revision'])
                            fail(e.code, e.status)
                        finally:
                            _active.reset(token)
        # Immutable source receipt replay returns the current native source task.
        # A later human date wins and must never advance a stale linked baseline.
        saved = result['task']
        return {'schema': 'marketing-linked-date-receipt.v1', 'source_committed': True, 'replayed': result.get('replayed') is True,
                'request_id': request['request_id'], 'source_task_id': task_id, 'scheduled_date': value,
                'current_scheduled_date': saved.get('scheduled_date'), 'source_still_matches': saved.get('scheduled_date') == value,
                'marketing_plan_revision': result['revision'], 'source_revision': source_revision(saved),
                'owner_changed': False, 'completion_changed': False, 'calendar_action_performed': False,
                'linked_baseline_committed': False}


def _log_revision_conflict(planner, task_id, expected):
    """2026-10-18 diagnostic: which part of the Marketing plan revision moved (hashes only)."""
    import sys, json as _json
    try:
        sources, rules = planner.source_snapshot(), planner.rule_snapshot()
        sources = planner._source_contexts(sources, rules)
        with planner._lock():
            data = planner._store()
            tasks = planner._effective(data, sources, rules)
            rev = planner._revision(data, tasks, sources)
        target = next((t for t in tasks if t.get('id') == task_id), {})
        print(_json.dumps({'date_sync_revision_conflict': {
            'expected': expected[:12], 'now': rev[:12],
            'tasks': planner._digest({'t': tasks})[:12], 'receipts': planner._digest({'r': data['receipts']})[:12],
            'choices': planner._digest({'c': planner._choices(sources, tasks)})[:12], 'n_tasks': len(tasks),
            'per_task': {t['id']: planner._digest({'x': t})[:10] for t in tasks},
            'target': {k: target.get(k) for k in ('scheduled_date', 'status', 'source_eligible', 'source_waiting', 'owner')}}}),
            file=sys.stderr, flush=True)
    except Exception as e:
        print('date_sync_revision_conflict diagnostic failed: %s' % type(e).__name__, file=sys.stderr, flush=True)


# 2026-10-18: the authorizer builds the linked source packet (and its Marketing plan
# revision) without the link-in-bio bridge tokens, so it sees "bridge not connected".
# The source commit must judge the same plan, otherwise bridge-derived route tasks
# make every commit a revision_conflict. Only the committed task itself is saved.
from contextvars import ContextVar as _ContextVar
_NO_BRIDGE = _ContextVar('hole_mcp_date_commit_no_bridge', default=False)


def _install_no_bridge():
    import importlib, sys
    for name in ('bridge_admin', 'core.bridge_admin'):
        module = sys.modules.get(name)
        if module is None:
            try:
                module = importlib.import_module(name)
            except ImportError:
                continue
        if getattr(module, '_hole_mcp_no_bridge', False):
            continue
        token, pages = module._token, module.pages_by_account
        def _token(kind, _orig=token):
            return '' if _NO_BRIDGE.get() else _orig(kind)
        def pages_by_account(max_age=60, _orig=pages):
            return {} if _NO_BRIDGE.get() else _orig(max_age)
        module._token, module.pages_by_account = _token, pages_by_account
        module._hole_mcp_no_bridge = True
