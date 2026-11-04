"""Fixed one-request Node child, injected source-owner callback, no listener."""
from contextvars import ContextVar
import hashlib
from pathlib import Path
import re
from hole_mcp.security import Fault
from task_bridge_candidate.node_port import FixedNativeTaskPort
from .contracts import TOOLS, validate

_phase = ContextVar('hole_mcp_personal_date_phase', default=None)
_binding = lambda i: tuple(i.get(k) for k in ('tenant', 'subject', 'user_id', 'account_id', 'client_id', 'grant_id'))
FILES = frozenset('personal_date_sync_domain_candidate/' + p for p in
                  ('node_stdio.mjs', 'port.mjs', 'personal.mjs', 'date_sync.mjs', 'write_guard.mjs'))


class FixedNativePersonalDatePort(FixedNativeTaskPort):
    def __init__(self, *args, personal_pins, sync_enabled=False, source_commit=None,
                 check_transport_sources=None, company_native_pins=None, company_code_pins=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company_native_pins = dict(company_native_pins or {})
        self.company_code_pins = dict(company_code_pins or {})
        if bool(self.company_native_pins) != bool(self.company_code_pins):
            raise ValueError('Company date sync needs both the native and the code pins')
        if type(sync_enabled) is not bool or not callable(check_transport_sources):
            raise ValueError('Explicit personal sync flag and reviewed transport guard required')
        self.script = Path(__file__).with_name('node_stdio.mjs')
        self.personal_pins = dict(personal_pins)
        if not FILES <= self.personal_pins.keys():
            raise ValueError('All fixed personal date runtime files must be pinned')
        self.config.update(syncEnabled=sync_enabled)
        if self.company_native_pins:
            self.config.update(companyPins=self.company_native_pins, companyEnabled=True)
        self.source_commit, self.check_transport_sources = source_commit, check_transport_sources

    def _check(self):
        if self.script != Path(__file__).with_name('node_stdio.mjs'):
            raise Fault('native_source_changed', 'The fixed personal date entrypoint changed', 503)
        self.check_transport_sources()
        super()._check()
        for name, expected in {**self.personal_pins, **self.company_native_pins, **self.company_code_pins}.items():
            path = self.root / name
            if (Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink() or not path.is_file()
                    or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
                raise Fault('native_source_changed', 'Reviewed personal date source changed', 503)

    def _callback(self, identity, row):
        if isinstance(row, dict) and row.get('op') == 'source_date_commit':
            if (set(row) != {'kind', 'id', 'op', 'args'} or type(row.get('id')) is not int or not 1 <= row['id'] <= 48
                    or not isinstance(row.get('args'), dict)
                    or set(row['args']) != {'context', 'request', 'expected_source_revision', 'expected_marketing_revision'}):
                raise Fault('private_protocol_invalid', 'Fixed personal date callback required', 503)
            phase, proof = _phase.get(), row['args']
            if (isinstance(proof.get('context'), dict) and (proof['context'].get('task') or {}).get('scope') == 'company'
                    and isinstance(proof.get('request'), dict) and 'adopt_war_map_only' not in proof['request']):
                proof = {**proof, 'request': {**proof['request'], 'adopt_war_map_only': False}}   # Company: no legacy adoption
            if (phase is None or phase['binding'] != _binding(identity)
                    or proof.get('request') != phase['request']
                    or proof.get('expected_source_revision') != phase['expected_source_revision']
                    or proof.get('expected_marketing_revision') != phase['expected_marketing_revision']):
                raise Fault('private_protocol_invalid', 'Date callback must belong to this original request', 503)
            if not callable(self.source_commit):
                raise Fault('date_sync_activation_required', 'Date source callback is inactive', 403)
            p = self.access.principal_for(identity)
            self.sources.current_actor(p); self.access.current(p); self._check()
            phase['started'] = True
            result = self.source_commit(identity, **proof)
            if (isinstance(result, dict) and result.get('schema') == 'marketing-linked-date-receipt.v1'
                    and result.get('source_committed') is True and result.get('request_id') == phase['request_id']
                    and result.get('source_task_id') == proof.get('context', {}).get('source', {}).get('task_id')
                    and result.get('scheduled_date') == proof.get('context', {}).get('task', {}).get('deadline')
                    and result.get('owner_changed') is False and result.get('completion_changed') is False
                    and result.get('calendar_action_performed') is False and result.get('linked_baseline_committed') is False):
                phase['source_committed'] = True
            return result
        return super()._callback(identity, row)

    def _call(self, identity, op, args):
        if _phase.get() is not None:
            raise Fault('nested_self_call_blocked', 'Source callback cannot call another Self worker', 503)
        names = {'sync_context': 'self_linked_task_sync_context', 'sync_date': 'self_linked_task_sync_date'}
        if op not in names or not isinstance(args, dict):
            raise Fault('private_protocol_invalid', 'Unsupported personal date operation', 503)
        tool_args = {'self_task_id': args.get('self_task_id')} if op == 'sync_context' else args.get('mutation')
        tool = validate(names[op], tool_args)
        p = self.access.principal_for(identity)
        if not p.allowed_tools or names[op] not in p.allowed_tools:
            raise Fault('tool_not_granted', 'Exact personal date tool approval required', 403)
        for scope in tool['scopes']:
            p.require(scope)
        if op != 'sync_date':
            return super()._call(identity, op, args)
        request_id = tool_args['request_id']
        normalized = {**tool_args, 'adopt_war_map_only': tool_args.get('adopt_war_map_only', False)}
        phase = {'binding': _binding(identity), 'request_id': request_id, 'started': False, 'source_committed': None,
                 'request': {k: normalized[k] for k in ('self_task_id', 'expected_revision', 'request_id', 'reason', 'adopt_war_map_only')},
                 'expected_source_revision': normalized['expected_source_revision'],
                 'expected_marketing_revision': normalized['expected_marketing_revision']}
        token = _phase.set(phase)
        try:
            return super()._call(identity, op, args)
        except Fault as error:
            if not phase['started']:
                raise
            return {'request_id': request_id, 'source_committed': phase['source_committed'],
                    'linked_baseline_committed': None, 'code': error.code, 'retry_same_request': True}
        finally:
            _phase.reset(token)

    def sync_context(self, identity, packet, self_task_id):
        return self._call(identity, 'sync_context', {'packet': packet, 'self_task_id': self_task_id})

    def sync_date(self, identity, packet, mutation):
        return self._call(identity, 'sync_date', {'packet': packet, 'mutation': mutation})
