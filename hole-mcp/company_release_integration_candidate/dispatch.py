"""Original signed request at gateway, authorizer and own native Self role."""
from contextlib import contextmanager
from copy import deepcopy
import re
import secrets
import time
from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
from personal_runtime_candidate.leases import code_request
from company_activation_candidate.service import CompanyService, safe_code
from company_activation_candidate.contracts import TOOLS, validate
from .protocol import NS, BOUND, AUTH_OPS, envelope, bound, closed, same, digest, principal_wire, wire_ok, wire_fault, fail

@contextmanager
def original(e):
    marker=BOUND.set(deepcopy(e));bearer=request_authorization.set(e['authorization'])
    try:yield
    finally:request_authorization.reset(bearer);BOUND.reset(marker)

def initial(dispatch,peer):
    if type(peer) is not int or peer not in dispatch.allowed_uids:fail('forbidden')

class AuthorizerDispatch:
    def __init__(self,base,access,sources,guard,*,enabled=False):
        self.base,self.access,self.sources,self.guard,self.enabled=base,access,sources,guard,enabled
        self.role='authorize';self.authorize_uids,self.delegate_uids=base.authorize_uids,base.delegate_uids;self.allowed_uids=self.authorize_uids
    def dispatch(self,row,peer):
        if not isinstance(row,dict) or row.get('bridge')!=NS:return self.base.dispatch(row,peer)
        initial(self,peer);self.guard()
        if not self.enabled:fail('activation_required')
        closed(row,{'bridge','kind','envelope','op','arguments'});e=envelope(row['envelope'])
        if row['kind']!='authority' or row['op'] not in AUTH_OPS:fail('private_protocol_invalid',400)
        op,args=row['op'],row['arguments']
        if op=='source':
            closed(args,{'task_id'})
            if not isinstance(args['task_id'],str) or not re.fullmatch('wp_[a-f0-9]{24}',args['task_id']):fail('private_protocol_invalid',400)
        elif args!={}:fail('private_protocol_invalid',400)
        with original(e):
            p=self.access.auth.authenticate(e['authorization'])
            if not p.allowed_tools or e['name'] not in p.allowed_tools:fail('tool_not_granted')
            tool=validate(e['name'],e['arguments'])
            for scope in tool['scopes']:p.require(scope)
            self.sources.current_actor(p);identity=self.access.current(p);same(e['identity'],identity)
            def reply(data):return {'principal':principal_wire(p),'identity':identity,'data':data}
            if op in {'admit','current'}:return reply(None)
            if op=='current_actor':return reply(self.sources.current_actor(p))
            if op=='eligible':return reply(sorted(self.access.eligible_scopes(p)))
            if op=='source':
                packet,team,source=self.sources.packet(p,args['task_id']);return reply({'packet':packet,'team':team,'source':source})
            if op=='team':return reply(self.sources.team(p))
            if op=='native_team':return reply(self.sources.native_team(p))
            fail('private_protocol_invalid',400)

class SelfDispatch:
    def __init__(self,base,service,guard,*,enabled=False):
        self.base,self.service,self.guard,self.enabled=base,service,guard,enabled
        self.role='self';self.authorize_uids,self.delegate_uids=base.authorize_uids,base.delegate_uids;self.allowed_uids=self.delegate_uids
    def dispatch(self,row,peer):
        if not isinstance(row,dict) or row.get('bridge')!=NS:return self.base.dispatch(row,peer)
        initial(self,peer);self.guard()
        if not self.enabled:fail('activation_required')
        closed(row,{'bridge','kind','envelope'});e=envelope(row['envelope'])
        if row['kind']!='invoke':fail('private_protocol_invalid',400)
        with original(e):
            p,identity=self.service.access.admit();same(e['identity'],identity)
            value=self.service.invoke(p,e['name'],e['arguments']);self.guard();return value

class GatewayService(CompanyService):
    modern_peer_stream_v1=True
    def __init__(self,access,sources,relay,guard,*,enabled=False):
        super().__init__(access,sources,object(),object(),enabled=enabled,check_sources=guard);self.relay=relay
    def invoke(self,p,name,args):
        tool=validate(name,args);identity=self._current(p,tool)
        e={'call_id':secrets.token_hex(16),'authorization':request_authorization.get(),'name':name,
           'arguments':deepcopy(args),'arguments_digest':digest(args),'identity':identity,'deadline':time.monotonic()+18}
        envelope(e);value=self.relay.invoke(e)
        try:self._current(p,tool)
        except Fault as error:
            if not tool['read'] and isinstance(value,dict) and value.get('self_committed') is True:
                return {'phase_only':True,'request_id':args['request_id'],'self_committed':True,
                    'company_publication':'unknown','code':safe_code(error.code),'retry_same_request':True}
            raise
        return value

def serve_channel(dispatch,channel,peer,row=None):
    """Exact Route.serve under serve_mux's fresh per-IPC code-byte lease.

    Do not open another nested lease here: the mux already verifies source
    bytes before reading this original request. Authority is never leased.
    """
    initial(dispatch,peer);dispatch.guard()
    row=channel.receive() if row is None else row
    raw=row.get('envelope') if isinstance(row,dict) else None
    call_id=raw.get('call_id','') if isinstance(raw,dict) else ''
    try:
        if not isinstance(row,dict) or row.get('bridge')!=NS:fail('private_protocol_invalid',400)
        e=envelope(row.get('envelope'))
        if hasattr(channel,'deadline'):channel.deadline=min(channel.deadline,e['deadline'])
        value=dispatch.dispatch(row,peer);dispatch.guard();channel.send(wire_ok(call_id,value))
    except Fault as error:channel.send(wire_fault(call_id,error))
    except Exception:channel.send({'bridge':NS,'kind':'result','call_id':call_id,'ok':False,'code':'company_task_rejected','status':503})
