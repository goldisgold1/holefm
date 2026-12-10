"""Prepared private Unix workers. Never started by the normal read-only entry point.

Marketing runs as its current file owner; Self runs as its current SQLite owner.
Every tool call revalidates the original OAuth token, current SSO, scope and exact
tool allowlist. A separate verifier runs as the existing read-service user;
neither writer needs read access to HoleAI credentials or the OAuth journal.
"""
import argparse
from dataclasses import asdict
import hashlib,json,os,socket,socketserver,struct,threading
from pathlib import Path
from .backend import Backend
from .catalog import Catalog
from .grant_reader import GrantReader
from .oauth import ExistingSSO
from .security import Authenticator,Fault,Principal
from .write_transport import unix_request
from .write_guard import guarded_marketing_write
from .marketing_combined import TOOL_SCOPES as COMBINED_TOOL_SCOPES, SCOPES as COMBINED_SCOPES, NATIVE_CORE_FILES, authorize_operation, require_operation

MARKETING_TOOLS=frozenset({'marketing_task_create','marketing_task_update','marketing_task_status','marketing_account_status_record','marketing_account_check_record','marketing_account_enroll_fresh','marketing_test_plan_update','marketing_test_archive','marketing_test_restore'})
MARKETING_TOOL_SCOPES={name:('marketing.tasks.write' if name.startswith('marketing_task_') else 'marketing.tests.write' if name.startswith('marketing_test_') else 'marketing.accounts.write') for name in MARKETING_TOOLS}
MARKETING_TOOLS=MARKETING_TOOLS|frozenset(COMBINED_TOOL_SCOPES)
MARKETING_TOOL_SCOPES={**MARKETING_TOOL_SCOPES,**COMBINED_TOOL_SCOPES}
SELF_TOOL_SCOPES={name:'self.tasks.write' for name in ('self_task_create','self_task_update','self_task_archive','self_task_schedule')}
try:
    from planning_candidate.tools import BY_NAME as _PLANNING
except ImportError:
    _PLANNING={}
MARKETING_TOOLS=MARKETING_TOOLS|frozenset(n for n,t in _PLANNING.items() if t.domain=='marketing')
MARKETING_TOOL_SCOPES={**MARKETING_TOOL_SCOPES,**{n:t.scope for n,t in _PLANNING.items() if t.domain=='marketing'}}
SELF_TOOL_SCOPES={**SELF_TOOL_SCOPES,**{n:t.scope for n,t in _PLANNING.items() if t.domain=='self'}}
SELF_TOOLS=frozenset(SELF_TOOL_SCOPES)
WRITE_SCOPES=frozenset(MARKETING_TOOL_SCOPES.values())|frozenset(SELF_TOOL_SCOPES.values())
SOURCE_FILES={'self':{'/opt/transcendence/app/out/server/index.js'},'marketing':{'/opt/hole-mcp/marketing-native/core/'+name for name in ('work_planning.py','state.py','fresh_accounts.py','test_management.py','business_view.py','owner_workflow.py')}|{'/opt/transcendence/app/out/server/index.js'}}
SOURCE_FILES['marketing']=SOURCE_FILES['marketing']|{'/opt/hole-mcp/marketing-native/core/'+name for name in NATIVE_CORE_FILES}|{'/opt/hole-mcp/marketing-native/core/goals.py'}


def source_guard(role,pins):
    if not isinstance(pins,dict) or set(pins)!=SOURCE_FILES[role] or any(not isinstance(value,str) or len(value)!=64 for value in pins.values()):
        raise ValueError('Exact reviewed native write-source pins are required')
    import time as _time
    state={'until':0.0};lock=threading.Lock()
    def check():
        if _time.monotonic()<state['until']:return
        with lock:  # 2026-10-25: one pass at a time, valid 5 s (it re-hashed on every call and starved overlapping reads)
            if _time.monotonic()<state['until']:return
            for path,expected in pins.items():
                try:actual=hashlib.sha256(Path(path).read_bytes()).hexdigest()
                except OSError:raise Fault('source_version_changed','A reviewed native write source is unavailable; no edit was attempted',503) from None
                if actual!=expected:raise Fault('source_version_changed','Native write code changed; reverify the adapter before an edit',503)
            state['until']=_time.monotonic()+5
    check();return check


class Worker:
    def __init__(self,role,authenticator,catalog,*,delegate_uids,authorize_uids=(),check_sources=None,combined_enabled=False):
        if role not in {'marketing','self','authorize'}:raise ValueError('Unsupported private worker role')
        self.role,self.auth,self.catalog=role,authenticator,catalog
        self.delegate_uids=frozenset(delegate_uids);self.authorize_uids=frozenset(authorize_uids)
        self.check_sources=check_sources
        self.combined_enabled=combined_enabled is True

    def dispatch(self,request,peer_uid):
        if not isinstance(request,dict):raise Fault('invalid_arguments','Invalid private request')
        if self.role=='authorize':
            if peer_uid not in self.authorize_uids:raise Fault('forbidden','Private caller is not authorized',403)
            if request.get('scope') in COMBINED_SCOPES:
                if not self.combined_enabled:raise Fault('activation_required','The new Marketing operation verifier is inactive',403)
                return authorize_operation(self.auth,request)
            if set(request)!={'authorization','scope'} or request['scope'] not in WRITE_SCOPES:raise Fault('invalid_arguments','Unsupported grant check')
            p=self.auth.authenticate(request['authorization']);p.require(request['scope'])
            tool_scopes={**SELF_TOOL_SCOPES,**MARKETING_TOOL_SCOPES}
            if not p.allowed_tools or not any(tool_scopes.get(name)==request['scope'] for name in p.allowed_tools):raise Fault('tool_not_granted','No matching write tool was approved',403)
            return {'subject':p.subject,'owner':p.owner,'self_account_id':p.self_account_id}
        if peer_uid not in self.delegate_uids:raise Fault('forbidden','Private caller is not authorized',403)
        if set(request)!={'authorization','name','arguments'}:raise Fault('invalid_arguments','Unexpected private fields')
        allowed=MARKETING_TOOLS if self.role=='marketing' else SELF_TOOLS
        if request['name'] not in allowed:raise Fault('unknown_tool','This operation is outside the private worker',404)
        if request['name'] in COMBINED_TOOL_SCOPES and not self.combined_enabled:raise Fault('activation_required','New Marketing operations are inactive',403)
        _token_context.name=request['name']
        _token_context.scope=({**MARKETING_TOOL_SCOPES,**SELF_TOOL_SCOPES})[request['name']]
        try:p=self.auth.authenticate(request['authorization'])
        finally:_token_context.scope='';_token_context.name=''
        if not p.allowed_tools or request['name'] not in p.allowed_tools:raise Fault('tool_not_granted','This exact write tool was not approved',403)
        if request['name'] in COMBINED_TOOL_SCOPES:require_operation(p,request['name'])
        if self.check_sources:self.check_sources()
        if self.role=='marketing':
            with guarded_marketing_write(self.catalog.backend.marketing_root/'state'):
                result=self.catalog.call(p,request['name'],request['arguments'])
                if request['name'] in COMBINED_TOOL_SCOPES and isinstance(result['data'],dict):
                    return {**result['data'],'_freshness':result['freshness']}
                return result['data']
        return self.catalog.call(p,request['name'],request['arguments'])['data']


class Server(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):
    daemon_threads=True
    def __init__(self,address,worker,*,inherited=None):
        self.worker=worker;self.slots=threading.BoundedSemaphore(8)
        if inherited is None:super().__init__(address,Handler)
        else:
            super().__init__(address,Handler,bind_and_activate=False)
            self.socket.close();self.socket=inherited;self.server_address=address
    def process_request(self,request,client_address):
        if not self.slots.acquire(False):self.shutdown_request(request);return
        try:super().process_request(request,client_address)
        except Exception:self.slots.release();raise
    def process_request_thread(self,request,client_address):
        try:super().process_request_thread(request,client_address)
        finally:self.slots.release()
    def handle_error(self,*_):pass


class Handler(socketserver.StreamRequestHandler):
    timeout=12
    def handle(self):
        try:
            peer=struct.unpack('3i',self.request.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
            raw=self.rfile.readline(82001)
            if len(raw)>82000 or not raw.endswith(b'\n'):raise Fault('invalid_arguments','Invalid private request size',413)
            data=self.server.worker.dispatch(json.loads(raw),peer)
            response={'ok':True,'data':data}
        except Fault as error:response={'ok':False,'code':error.code,'status':error.status,'error':str(error)}
        except Exception:response={'ok':False,'code':'write_rejected','status':503,'error':'The private operation was rejected; retry the same request ID'}
        wire=json.dumps(response,ensure_ascii=False,default=str).encode()+b'\n'
        if len(wire)>260000:wire=b'{"ok":false,"code":"result_too_large","status":413,"error":"Private result exceeds its bound"}\n'
        self.wfile.write(wire)


def build_worker(role,config):
    # Worker config contains public verification data and binding metadata only.
    # Private OAuth signing keys, .env and all provider credentials are excluded.
    if any(key in config for key in ('oauth_private_key','private_key','private_key_path')):raise ValueError('Signing keys are forbidden in worker configuration')
    if role=='authorize':
        sso=ExistingSSO(config['auth']['principals'],config['tenant_databases'])
        # 2026-10-18: grants also carry the configured production/generation profile scopes
        # (same rule as the R5 profile-scoped SSO); without this every legacy private write is refused.
        profiles=((config.get('production_workflow_runtime') or {}).get('scope_mapping') or {}).get('profiles') or {}
        extra={s:frozenset(r.get('scopes',[])) for s,r in profiles.items() if isinstance(r,dict)}
        if extra:
            base_sso=sso
            class _ProfileScoped:
                def current(self,subject,binding):
                    live=base_sso.current(subject,binding)
                    return {**live,'scopes':sorted(set(live['scopes'])|extra.get(subject,frozenset()))} if live else live
                def __getattr__(self,name):return getattr(base_sso,name)
            sso=_ProfileScoped()
        checker=GrantReader(config['grant_store_path'],sso).active
    else:
        def checker(claims):
            # Signature verification happens in Authenticator before this callback.
            authorization=_token_context.token
            scope=getattr(_token_context,'scope','')
            if scope not in WRITE_SCOPES:return False
            payload={'authorization':authorization,'scope':scope}
            name=getattr(_token_context,'name','')
            if scope in COMBINED_SCOPES:
                if name not in COMBINED_TOOL_SCOPES or COMBINED_TOOL_SCOPES[name]!=scope:return False
                payload['name']=name
            data=unix_request(config['authorize_socket'],payload,timeout=15)
            if scope in COMBINED_SCOPES:
                binding=config['auth']['principals'][claims['sub']]
                if any(data.get(k)!=v for k,v in {'name':name,'scope':scope,'tenant':binding['tenant'],'role':binding['role'],'task_owner_id':binding['task_owner_id']}.items()):return False
            return data.get('subject')==claims['sub'] and data.get('owner')==claims['owner'] and data.get('self_account_id')==config['auth']['principals'][claims['sub']]['self_account_id']
    auth=Authenticator(config['auth'],checker)
    if role!='authorize':
        original=auth.authenticate
        def authenticate(authorization):
            _token_context.token=authorization
            try:return original(authorization)
            finally:_token_context.token=''
        auth.authenticate=authenticate
    if role=='authorize':return Worker('authorize',auth,None,delegate_uids=(),authorize_uids=config['authorize_uids'],combined_enabled=config.get('enable_marketing_combined_candidate') is True),None
    backend=Backend(config['backend'])
    return Worker(role,auth,Catalog(backend),delegate_uids=config['delegate_uids'],check_sources=source_guard(role,config['source_pins']),combined_enabled=config.get('enable_marketing_combined_candidate') is True),backend


_token_context=threading.local()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--config',type=Path,required=True);parser.add_argument('--role',choices=['marketing','self','authorize'],required=True);args=parser.parse_args()
    config=json.loads(args.config.read_text())
    if config.get('activation_approved') is not True:raise ValueError('The prepared worker has not been approved for activation')
    if int(os.environ.get('LISTEN_PID','0'))!=os.getpid():raise ValueError('Only approved systemd Unix socket activation is supported')
    names=os.environ.get('LISTEN_FDNAMES','').split(':')
    expected={args.role}
    if set(names)!=expected or len(names)!=len(expected) or int(os.environ.get('LISTEN_FDS','0'))!=len(expected):raise ValueError('Unexpected activation sockets')
    worker,backend=build_worker(args.role,config);servers=[]
    try:
        for index,name in enumerate(names):
            sock=socket.socket(fileno=3+index)
            if sock.family!=socket.AF_UNIX:raise ValueError('Only private Unix sockets are allowed')
            selected=worker if name!='authorize' else Worker('authorize',worker.auth,None,delegate_uids=(),authorize_uids=config['authorize_uids'],combined_enabled=worker.combined_enabled)
            server=Server(sock.getsockname(),selected,inherited=sock);servers.append(server)
            if index<len(names)-1:threading.Thread(target=server.serve_forever,daemon=True).start()
        servers[-1].serve_forever()
    finally:
        for server in servers:server.server_close()
        if backend:backend.close()

if __name__=='__main__':main()
