"""Four original-authority Company tools; no callback or general RPC route."""
from contextvars import ContextVar
from copy import deepcopy
import math
import re
import time
from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
from personal_date_sync_release_candidate.protocol import closed, decode, frame, digest, identity_binding, same, principal_wire, principal_from_wire
from company_activation_candidate.contracts import NAMES, TOOLS, validate

NS='hole-mcp-company-tasks.v1'
MAX=190000
AUTH_OPS=frozenset({'admit','current','current_actor','source','team','native_team','eligible'})
BOUND=ContextVar('hole_mcp_company_original_envelope',default=None)

def fail(code,status=403):
    raise Fault(code,'Company task request rejected; retain the same request ID',status)

def envelope(value):
    closed(value,{'call_id','authorization','name','arguments','arguments_digest','identity','deadline'})
    if (not isinstance(value.get('call_id'),str) or not re.fullmatch('[a-f0-9]{32}',value['call_id'])
        or value.get('name') not in NAMES or not isinstance(value.get('authorization'),str)
        or not value['authorization'].startswith('Bearer ') or len(value['authorization'])>16000):
        fail('private_protocol_invalid',400)
    validate(value['name'],value['arguments'])
    if (type(value['deadline']) not in (int,float) or not math.isfinite(value['deadline'])
        or value['deadline']>time.monotonic()+30):fail('private_protocol_invalid',400)
    if value['deadline']<=time.monotonic():fail('task_timeout',503)
    if value['arguments_digest']!=digest(value['arguments']):fail('private_request_binding')
    identity_binding(value['identity']);frame(value,MAX);return value

def bound():
    value=BOUND.get()
    if value is None or request_authorization.get()!=value['authorization']:fail('original_request_required',401)
    return envelope(value)

def wire_ok(call_id,data):return {'bridge':NS,'kind':'result','call_id':call_id,'ok':True,'data':data}
def wire_fault(call_id,error):
    code=error.code if isinstance(error.code,str) and re.fullmatch('[a-z_]{1,80}',error.code) else 'company_task_rejected'
    status=error.status if type(error.status) is int and 400<=error.status<=599 else 503
    return {'bridge':NS,'kind':'result','call_id':call_id,'ok':False,'code':code,'status':status}
def result(value,call_id):
    if (not isinstance(value,dict) or value.get('bridge')!=NS or value.get('kind')!='result'
        or value.get('call_id')!=call_id or type(value.get('ok')) is not bool):fail('private_protocol_invalid',503)
    closed(value,{'bridge','kind','call_id','ok','data'} if value['ok'] else {'bridge','kind','call_id','ok','code','status'})
    if not value['ok']:
        if (not isinstance(value['code'],str) or not re.fullmatch('[a-z_]{1,80}',value['code'])
            or type(value['status']) is not int or not 400<=value['status']<=599):fail('private_protocol_invalid',503)
        fail(value['code'],value['status'])
    return value['data']
