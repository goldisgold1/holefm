"""Closed private messages. Bearers are never copied to a Node request."""
from contextvars import ContextVar
from dataclasses import fields
import json,re
from hole_mcp.security import Fault,Principal
from task_bridge_candidate.contracts import TOOLS

NAMESPACE='hole-mcp-task-transport.v1'
NAMES=frozenset({'marketing_task_link_context','marketing_task_add_to_self','self_linked_task_context','self_linked_task_plan',
                 'self_company_task_context','self_company_task_plan','self_company_assignees'})
if {t['name'] for t in TOOLS}!=NAMES:raise ValueError('The reviewed seven-task tool contract changed')
TOOL_SCOPES={t['name']:frozenset(t['scopes']) for t in TOOLS}
CALLBACKS=frozenset({'admit','current','current_actor','source','team','native_team','eligible'})
META_CALLBACKS=frozenset({'current_actor','eligible'})
BOUND_TOOL=ContextVar('hole_mcp_private_task_tool',default='')
MAX_REQUEST=82000
MAX_RESPONSE=260000

def fail(code,message='The private task request was rejected',status=403):raise Fault(code,message,status)
def closed(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):fail('private_protocol_invalid',status=400)
    return value
def frame(value,limit):
    try:wire=json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()+b'\n'
    except (TypeError,ValueError):fail('private_protocol_invalid',status=400)
    if len(wire)>limit:fail('private_size_bound','Private task data exceeds its reviewed bound',413)
    return wire
def decode(raw,limit):
    if not isinstance(raw,bytes) or len(raw)>limit or not raw.endswith(b'\n'):fail('private_protocol_invalid',status=400)
    def pairs(rows):
        result={}
        for k,v in rows:
            if k in result:raise ValueError('Duplicate private field')
            result[k]=v
        return result
    def constant(_):raise ValueError('Nonfinite private number')
    try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)
    except (UnicodeError,ValueError):fail('private_protocol_invalid',status=400)
def principal_wire(p):
    return {field.name:sorted(value) if isinstance(value,(frozenset,tuple)) else value for field in fields(Principal)
            for value in [getattr(p,field.name)]}
def principal_from_wire(row):
    closed(row,{f.name for f in fields(Principal)})
    if (not all(isinstance(row[k],str) and 0<len(row[k])<=200 for k in ['subject','tenant','owner','role']) or
        row['role'] not in {'owner','member'} or type(row['marketing']) is not bool or
        any(row[k] is not None and not isinstance(row[k],str) for k in ['self_account_id','task_owner_id'])):fail('private_identity_invalid',status=503)
    for key,maximum in [('scopes',100),('creator_ids',100),('allowed_tools',1024)]:
        if row[key] is None and key=='allowed_tools':continue
        if not isinstance(row[key],list) or len(row[key])>maximum or len(set(row[key]))!=len(row[key]) or any(not isinstance(v,str) or len(v)>200 for v in row[key]):fail('private_identity_invalid',status=503)
    return Principal(row['subject'],row['tenant'],row['owner'],frozenset(row['scopes']),row['self_account_id'],tuple(row['creator_ids']),
        row['marketing'],row['role'],row['task_owner_id'],None if row['allowed_tools'] is None else frozenset(row['allowed_tools']))
def callback_request(authorization,tool,op,arguments):
    return {'bridge':NAMESPACE,'authorization':authorization,'tool':tool,'op':op,'arguments':arguments}
def callback_shape(request):
    closed(request,{'bridge','authorization','tool','op','arguments'})
    if request['bridge']!=NAMESPACE or request['tool'] not in NAMES or request['op'] not in CALLBACKS:fail('private_protocol_invalid',status=400)
    if request['op']=='source':
        closed(request['arguments'],{'task_id'})
        if not isinstance(request['arguments']['task_id'],str) or not re.fullmatch(r'wp_[a-f0-9]{24}',request['arguments']['task_id']):fail('private_protocol_invalid',status=400)
    else:closed(request['arguments'],set())
    return request
