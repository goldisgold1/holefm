"""Closed namespace messages; private credentials never become public results."""
import base64
from dataclasses import asdict
import hashlib
import json
import re
import time

from hole_mcp.security import Fault, Principal
from production_approval_candidate.contracts import ClientGrant

NS = 'hole-mcp-production-workflow.v1'
MAX = 190000
CHUNK = 48 * 1024
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$')
SHA = re.compile(r'^[a-f0-9]{64}$')
CODE = re.compile(r'^[a-z_]{1,96}$')


def fail(code='production_protocol_invalid', status=400):
    raise Fault(code, 'The private production operation is unavailable', status)


def closed(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys): fail()


def canonical(value):
    try: return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, RecursionError): fail()


def bounded(value, maximum=MAX):
    if len(canonical(value).encode()) > maximum: fail('production_frame_bound', 413)
    return value


def error(error):
    code = getattr(error, 'code', '')
    status = getattr(error, 'status', 503)
    return {'code': code if isinstance(code, str) and CODE.fullmatch(code) else 'production_operation_unavailable',
            'status': status if type(status) is int and status in {400,401,403,404,409,410,413,429,503} else 503}


def principal_wire(p):
    return {name: sorted(getattr(p, name)) if name in {'scopes', 'allowed_tools'} else list(p.creator_ids) if name == 'creator_ids' else getattr(p, name)
            for name in ('subject','tenant','owner','scopes','self_account_id','creator_ids','marketing','role','task_owner_id','allowed_tools')}


def principal(row):
    # 2026-10-18 (v66): allowed_tools may hold up to 512 names (the owner list passed 256 with bridge 1.7); scopes and creator_ids stay at 256.
    # 2026-10-28 (v227): 1024 names (the owner / holefm-grok list passed 512 with marketing_system_map).
    closed(row, {'subject','tenant','owner','scopes','self_account_id','creator_ids','marketing','role','task_owner_id','allowed_tools'})
    if (row['tenant'] != 'main' or not isinstance(row['subject'], str) or not re.fullmatch(r'main\.[A-Za-z0-9_.:-]{1,96}', row['subject'])
        or (row['owner'],row['role'],row['task_owner_id']) not in {('Vincent','owner','ceo'),('Eleanor','member','coo')}
        or any(not isinstance(row[k], list) or len(row[k]) > (1024 if k == 'allowed_tools' else 256) or any(not isinstance(x,str) or len(x)>128 for x in row[k]) for k in ('scopes','allowed_tools','creator_ids'))): fail()
    return Principal(row['subject'],row['tenant'],row['owner'],frozenset(row['scopes']),row['self_account_id'],tuple(row['creator_ids']),row['marketing'],row['role'],row['task_owner_id'],frozenset(row['allowed_tools']))


def grant_wire(grant):
    row=asdict(grant);row['scopes']=sorted(grant.scopes);return row


def grant(row):
    closed(row, {'tenant','subject','client_id','session_binding','expires_at','scopes','grant_reference','actor','active'})
    if (row['tenant']!='main' or row['active'] is not True or type(row['expires_at']) is not int or row['expires_at']<=time.time()
        or not isinstance(row['session_binding'],str) or not SHA.fullmatch(row['session_binding'])
        or any(not isinstance(row[k],str) or not ID.fullmatch(row[k]) for k in ('client_id','grant_reference'))
        or not isinstance(row['scopes'],list) or len(row['scopes'])>128):fail('production_authority_invalid',503)
    return ClientGrant(**{**row,'scopes':frozenset(row['scopes'])})


def identity_matches(expected, current,*,narrow_tools=False):
    left,right=principal_wire(expected),principal_wire(current)
    # 2026-10-18: tool lists may be narrowed independently (production profile ceiling on the authorizer side,
    # an owner-approved extra OAuth client limit on the gateway side). The effective list is their intersection,
    # which can only shrink access; every other identity field must still match exactly.
    if narrow_tools:left['allowed_tools']=right['allowed_tools']=sorted(set(left['allowed_tools'])&set(right['allowed_tools']))
    if left!=right: fail('original_request_identity_changed',403)


def envelope(row):
    closed(row, {'namespace','kind','call_id','deadline','context','operation','arguments'})
    bounded(row)
    if (row['namespace']!=NS or row['kind'] not in {'tool','list','authority','browser','app_worker'}
        or not isinstance(row['call_id'],str) or not re.fullmatch('[a-f0-9]{32}',row['call_id'])
        or type(row['deadline']) not in {int,float} or not time.monotonic()<row['deadline']<=time.monotonic()+30
        or not isinstance(row['operation'],str) or not isinstance(row['arguments'],dict)):fail()
    context=row['context']
    if row['kind']=='browser':
        if context!={}:fail()
    else:
        closed(context, {'mode','authorization','name','expected','cookie','client','session_hash','purpose'})
        if context['mode']=='token':
            if (not isinstance(context['authorization'],str) or not context['authorization'].startswith('Bearer ') or len(context['authorization'])>16384
                or any(context[k] is not None for k in ('cookie','client','session_hash','purpose'))):fail()
            if context['expected'] is not None:principal(context['expected'])
        elif context['mode']=='browser':
            if (context['authorization'] is not None or context['expected'] is not None or context['name'] is not None
                or not isinstance(context['cookie'],str) or not 0<len(context['cookie'])<=8192
                or not isinstance(context['client'],str) or not ID.fullmatch(context['client'])
                or not isinstance(context['session_hash'],str) or not SHA.fullmatch(context['session_hash'])
                or context['purpose'] not in {'bind_task_plan','paid_batch'}):fail()
        else:fail()
    return row


def token_context(authorization,name,expected=None):
    return {'mode':'token','authorization':authorization,'name':name,'expected':None if expected is None else principal_wire(expected),
            'cookie':None,'client':None,'session_hash':None,'purpose':None}


def browser_context(cookie,client,session_hash,purpose):
    return {'mode':'browser','authorization':None,'name':None,'expected':None,'cookie':cookie,'client':client,'session_hash':session_hash,'purpose':purpose}


def decode64(value, maximum):
    if not isinstance(value,str) or len(value)>((maximum+2)//3)*4:fail('production_frame_bound',413)
    try:raw=base64.b64decode(value,validate=True)
    except ValueError:fail()
    if len(raw)>maximum:fail('production_frame_bound',413)
    return raw


def b64(value):return base64.b64encode(value).decode('ascii')
