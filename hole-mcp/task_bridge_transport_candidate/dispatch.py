"""Additive dispatch wrappers for the existing authorize and Self UID roles.

Legacy requests go to the unchanged worker. No inherited descriptor is served
until the existing launcher explicitly composes and runs the reviewed wrapper.
"""
from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
import socketserver
from task_bridge_candidate.contracts import validate
from task_bridge_candidate.service import TaskBridgeService,TaskBridgeCatalog
from .protocol import NAMESPACE,NAMES,META_CALLBACKS,BOUND_TOOL,MAX_REQUEST,MAX_RESPONSE,TOOL_SCOPES,closed,callback_shape,frame,decode,fail,principal_wire

from .peer_identity import is_prelude,worker_hello

class TaskAuthorizerDispatch:
    def __init__(self,base,access,sources,*,check_sources,enabled=False,company_enabled=False):
        if base.role!='authorize' or not callable(check_sources) or type(enabled) is not bool or type(company_enabled) is not bool:raise ValueError('Existing verifier role and exact reviewed source guard required')
        self.base,self.access,self.sources=base,access,sources;self.check_sources=check_sources;self.enabled=enabled;self.company_enabled=company_enabled
        self.role='authorize';self.authorize_uids=base.authorize_uids;self.delegate_uids=base.delegate_uids
    def dispatch(self,request,peer_uid):
        if not isinstance(request,dict) or request.get('bridge')!=NAMESPACE:return self.base.dispatch(request,peer_uid)
        if type(peer_uid) is not int or peer_uid not in self.authorize_uids:fail('forbidden','Private caller is not authorized')
        if not self.enabled:fail('activation_required','The task authorizer extension is disabled')
        self.check_sources();callback_shape(request)
        name,op=request['tool'],request['op']
        if name.startswith('self_company_') and not self.company_enabled:fail('capability_unavailable','Company task transport is disabled')
        if not isinstance(request['authorization'],str):fail('invalid_token',status=401)
        marker=request_authorization.set(request['authorization']);tool_marker=BOUND_TOOL.set(name)
        try:
            p=self.access.auth.authenticate(request['authorization'])
            if p.allowed_tools is None or name not in p.allowed_tools:fail('tool_not_granted','This exact task tool was not approved')
            p.require('marketing.read');p.require('self.read')
            self.sources.current_actor(p)
            identity=self.access.current(p)
            if op not in META_CALLBACKS:
                for scope in TOOL_SCOPES[name]:p.require(scope)
            if op in {'admit','current'}:return {'principal':principal_wire(p),'identity':identity}
            if op=='current_actor':return self.sources.current_actor(p)
            if op=='eligible':return {'principal':principal_wire(p),'eligible_scopes':sorted(self.access.eligible_scopes(p))}
            if op=='source':
                packet,team,source=self.sources.packet(p,request['arguments']['task_id'])
                return {'packet':packet,'team':team,'source':source}
            if op=='team':return self.sources.team(p)
            if op=='native_team':return self.sources.native_team(p)
            fail('private_protocol_invalid',status=400)
        finally:BOUND_TOOL.reset(tool_marker);request_authorization.reset(marker)

class TaskSelfDispatch:
    def __init__(self,base,service,*,check_sources,enabled=False):
        if base.role!='self' or not callable(check_sources) or type(enabled) is not bool:raise ValueError('Existing Self worker and reviewed guard required')
        self.base,self.service,self.check_sources,self.enabled=base,service,check_sources,enabled
        self.role='self';self.authorize_uids=base.authorize_uids;self.delegate_uids=base.delegate_uids
    def dispatch(self,request,peer_uid):
        if not isinstance(request,dict) or request.get('name') not in NAMES:return self.base.dispatch(request,peer_uid)
        if type(peer_uid) is not int or peer_uid not in self.delegate_uids:fail('forbidden','Private caller is not authorized')
        if not self.enabled:fail('activation_required','The Self task transport extension is disabled')
        closed(request,{'authorization','name','arguments'});validate(request['name'],request['arguments']);self.check_sources()
        if not isinstance(request['authorization'],str):fail('invalid_token',status=401)
        marker=request_authorization.set(request['authorization']);tool_marker=BOUND_TOOL.set(request['name'])
        try:
            # Only the same-resource verifier consumes the original bearer.
            # The tos role has neither a grant journal nor a HoleAI credential DB.
            p,_identity=self.service.access.admit()
            return self.service.invoke(p,request['name'],request['arguments'])
        finally:BOUND_TOOL.reset(tool_marker);request_authorization.reset(marker)

class DelegatingTaskService(TaskBridgeService):
    """Gateway keeps existing read authority; it acquires no RW Self handle."""
    def invoke(self,p,name,args):
        validate(name,args);self._current(p,name);self.sources.current_actor(p)
        return self.self.call(name,args)

class TaskTransportHandler(socketserver.StreamRequestHandler):
    """Same existing worker framing, with strict JSON and Linux peer proof."""
    timeout=12
    def handle(self):
        import socket,struct,sys
        try:
            if sys.platform!='linux' or not hasattr(socket,'SO_PEERCRED'):fail('unix_transport_unavailable',status=503)
            peer=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
            raw=self.rfile.readline(MAX_REQUEST+1)
            if is_prelude(raw):
                worker_hello(self.request,raw,peer_uid=peer,
                    allowed_uids=self.server.worker.authorize_uids|self.server.worker.delegate_uids,
                    check_sources=self.server.peer_guard)
                raw=self.rfile.readline(MAX_REQUEST+1)
            data=self.server.worker.dispatch(decode(raw,MAX_REQUEST),peer)
            response={'ok':True,'data':data}
        except Fault as e:response={'ok':False,'code':e.code,'status':e.status,'error':str(e)}
        except Exception:response={'ok':False,'code':'task_rejected','status':503,'error':'The private task operation was rejected; retry the same request ID'}
        try:wire=frame(response,MAX_RESPONSE)
        except Fault:wire=frame({'ok':False,'code':'result_too_large','status':413,'error':'Private result exceeds its bound'},MAX_RESPONSE)
        self.wfile.write(wire)

def adapt_inherited_server(existing_socket,dispatch,*,role,descriptor_name,expected_path):
    """Wrap an already listening approved descriptor. Never bind/listen/create.

    The existing Server constructor briefly allocates then closes an unbound
    placeholder socket; no additional descriptor is bound or activated.
    """
    import socket,sys
    if (sys.platform!='linux' or not hasattr(socket,'SO_PEERCRED') or role not in {'authorize','self'} or dispatch.role!=role or
        descriptor_name!=role or existing_socket.family!=socket.AF_UNIX or existing_socket.type&socket.SOCK_STREAM!=socket.SOCK_STREAM or
        existing_socket.getsockname()!=expected_path or expected_path!=f'/run/hole-mcp-write/{role}.sock' or
        not existing_socket.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN)):
        raise ValueError('Exact existing private inherited role descriptor required')
    # The existing native Unix-only module is imported only at this Linux
    # descriptor boundary; non-Linux hosts have no transport fallback.
    from hole_mcp.write_worker import Server
    guard=getattr(dispatch,'guard',None) or getattr(dispatch,'check_sources',None)
    if not callable(guard):raise ValueError('Current source guard is required for worker credential proof')
    server=Server(expected_path,dispatch,inherited=existing_socket);server.RequestHandlerClass=TaskTransportHandler
    server.peer_guard=guard
    return server
