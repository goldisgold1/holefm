"""Two closed tools over existing private roles; no general RPC namespace."""
from contextvars import ContextVar
from copy import deepcopy
import hashlib
import json
import math
import re
import time

from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
from task_bridge_transport_candidate.protocol import closed, decode, frame, principal_wire, principal_from_wire
from personal_date_sync_domain_candidate.contracts import TOOLS, NAMES, validate
from personal_date_sync_domain_candidate.source import selected_date

NS = 'hole-mcp-personal-date-relay.v1'
MAX = 190000
CALLBACK_LIMIT = 48
AUTH_OPS = frozenset({'admit', 'current', 'current_actor', 'source', 'native_team', 'eligible'})
BOUND = ContextVar('hole_mcp_personal_date_envelope', default=None)
SELF_STREAM = ContextVar('hole_mcp_personal_date_stream', default=None)
HEX = re.compile(r'^[a-f0-9]{64}$')
CALL = re.compile(r'^[a-f0-9]{32}$')


def fail(code, status=403):
    raise Fault(code, 'The personal date operation was rejected; retain the same request ID', status)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def normalized(name, args):
    validate(name, args)
    value = deepcopy(args)
    if name == 'self_linked_task_sync_date':
        value.setdefault('adopt_war_map_only', False)
    return value


def identity_binding(identity):
    closed(identity, {'active', 'tenant', 'subject', 'user_id', 'account_id', 'client_id', 'grant_id', 'scopes'})
    if (identity.get('active') is not True or not all(isinstance(identity.get(k), str)
        and 0 < len(identity[k]) <= 200 for k in ('tenant', 'subject', 'user_id', 'account_id', 'client_id', 'grant_id'))
        or identity['subject'] != identity['tenant'] + '.' + identity['user_id']
        or not isinstance(identity.get('scopes'), list) or len(identity['scopes']) > 100
        or any(not isinstance(scope, str) or len(scope) > 100 for scope in identity['scopes'])
        or len(set(identity['scopes'])) != len(identity['scopes'])):
        fail('private_identity_invalid', 503)
    return digest(identity)


def envelope(value):
    closed(value, {'call_id', 'authorization', 'name', 'arguments', 'arguments_digest', 'identity', 'deadline'})
    if (not isinstance(value.get('call_id'), str) or not CALL.fullmatch(value['call_id'])
        or not isinstance(value.get('name'), str) or value['name'] not in NAMES
        or not isinstance(value.get('authorization'), str) or not value['authorization'].startswith('Bearer ')
        or len(value['authorization']) > 16000):
        fail('private_protocol_invalid', 400)
    if value['arguments'] != normalized(value['name'], value['arguments']):
        fail('private_request_binding')
    if (type(value['deadline']) not in (int, float) or not math.isfinite(value['deadline'])
        or value['deadline'] > time.monotonic() + 30):
        fail('private_protocol_invalid', 400)
    if value['deadline'] <= time.monotonic():
        fail('task_timeout', 503)
    if value['arguments_digest'] != digest(value['arguments']):
        fail('private_request_binding')
    identity_binding(value['identity'])
    frame(value, MAX)
    return value


def same(expected, current):
    if identity_binding(expected) != identity_binding(current):
        fail('identity_binding_mismatch')


def bound():
    row = BOUND.get()
    if row is None or request_authorization.get() != row['authorization']:
        fail('original_request_required', 401)
    return envelope(row)


def source_proof(e, proof):
    if e['name'] != 'self_linked_task_sync_date':
        fail('source_callback_forbidden')
    closed(proof, {'context', 'request', 'expected_source_revision', 'expected_marketing_revision'})
    if (isinstance(proof.get('context'), dict) and (proof['context'].get('task') or {}).get('scope') == 'company'
            and isinstance(proof.get('request'), dict) and 'adopt_war_map_only' not in proof['request']):
        proof = {**proof, 'request': {**proof['request'], 'adopt_war_map_only': False}}
    expected = {key: e['arguments'][key] for key in
        ('self_task_id', 'expected_revision', 'request_id', 'reason', 'adopt_war_map_only')}
    if proof['request'] != expected or any(proof[key] != e['arguments'][key]
        for key in ('expected_source_revision', 'expected_marketing_revision')):
        fail('private_request_binding')
    selected_date(proof['context'], proof['request'])
    source = proof['context']['source']
    if source.get('revision') != proof['expected_source_revision'] or not isinstance(source.get('canonical_source_key'), str):
        fail('private_request_binding')
    if proof['context']['task'].get('scope') not in ('personal', 'company'):
        fail('personal_scope_required')
    frame(proof, MAX)
    return proof


def source_receipt(e, proof, row):
    keys = {'schema', 'source_committed', 'replayed', 'request_id', 'source_task_id', 'scheduled_date',
        'current_scheduled_date', 'source_still_matches', 'marketing_plan_revision', 'owner_changed',
        'completion_changed', 'calendar_action_performed', 'linked_baseline_committed'}
    if not isinstance(row, dict) or set(row) not in (keys, keys | {'source_revision'}):
        fail('source_receipt_invalid', 503)
    if (row.get('schema') != 'marketing-linked-date-receipt.v1' or row.get('source_committed') is not True
        or row.get('request_id') != e['arguments']['request_id']
        or row.get('source_task_id') != proof['context']['source']['task_id']
        or row.get('scheduled_date') != proof['context']['task']['deadline']
        or not HEX.fullmatch(row.get('marketing_plan_revision', ''))
        or any(row.get(key) is not False for key in ('owner_changed', 'completion_changed',
            'calendar_action_performed', 'linked_baseline_committed'))
        or type(row.get('replayed')) is not bool or type(row.get('source_still_matches')) is not bool
        or row['source_still_matches'] != (row['current_scheduled_date'] == row['scheduled_date'])
        or ('source_revision' in row and not HEX.fullmatch(row['source_revision']))):
        fail('source_receipt_invalid', 503)
    frame(row, MAX)
    return row


def phase_result(e, phase, code):
    return {'request_id': e['arguments'].get('request_id'), 'source_committed': phase.get('source_committed'),
        'linked_baseline_committed': None, 'code': code, 'retry_same_request': True}


def wire_ok(call_id, data):
    return {'bridge': NS, 'kind': 'result', 'call_id': call_id, 'ok': True, 'data': data}


def wire_fault(call_id, error):
    return {'bridge': NS, 'kind': 'result', 'call_id': call_id, 'ok': False, 'code': error.code, 'status': error.status}


def result(row, call_id):
    if (not isinstance(row, dict) or row.get('bridge') != NS or row.get('kind') != 'result'
        or row.get('call_id') != call_id or type(row.get('ok')) is not bool):
        fail('private_protocol_invalid', 503)
    closed(row, {'bridge', 'kind', 'call_id', 'ok', 'data'} if row['ok'] else
        {'bridge', 'kind', 'call_id', 'ok', 'code', 'status'})
    if not row['ok']:
        if (not isinstance(row['code'], str) or not re.fullmatch('[a-z_]{1,80}', row['code'])
            or type(row['status']) is not int or not 400 <= row['status'] <= 599):
            fail('private_protocol_invalid', 503)
        fail(row['code'], row['status'])
    return row['data']
