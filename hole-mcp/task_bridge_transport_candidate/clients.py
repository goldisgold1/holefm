"""Private Unix clients with Linux kernel peer credentials and fixed paths.

No connect fallback, proxy, TCP endpoint, caller path or credential reader.
"""
from pathlib import Path,PurePosixPath
import hashlib,os,re,socket,stat,struct,sys,threading,time
from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
from .protocol import NAMESPACE,NAMES,BOUND_TOOL,MAX_REQUEST,MAX_RESPONSE,closed,frame,decode,fail,principal_from_wire,callback_request

from .peer_identity import authenticated_exchange

class ReviewedSources:
    def __init__(self,root,pins,*,required):
        self.root=Path(root).absolute();self.pins=dict(pins);self.required=frozenset(required)
        if not self.required or set(self.pins)!=self.required or any(not isinstance(h,str) or not re.fullmatch('[a-f0-9]{64}',h) for h in self.pins.values()):
            raise ValueError('Exact reviewed task transport source pins required')
        if any(Path(p).is_absolute() or '..' in Path(p).parts for p in self.pins):raise ValueError('Source pins must stay inside their fixed reviewed root')
    # 2026-10-18: a full successful closure check stays valid for 5 s. Before this, every frame of one
    # date/task request re-hashed all pinned files and the request ran out of its deadline.
    _ok_until=0.0
    _pass_lock=threading.Lock()
    def __call__(self):
        if time.monotonic()<self._ok_until:return
        with self._pass_lock:  # 2026-10-25: one full pass at a time; threads that waited reuse its result
            if time.monotonic()<self._ok_until:return
            self._check_all()
            self._ok_until=time.monotonic()+5
    def _check_all(self):
        for relative,expected in self.pins.items():
            path=self.root/relative
            try:
                if any(p.is_symlink() for p in [path,*path.parents]) or not path.is_file() or path.stat().st_size>4_000_000:raise OSError()
                before=path.stat();actual=hashlib.sha256(path.read_bytes()).hexdigest();after=path.stat()
                if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):raise OSError()
            except OSError:fail('task_transport_source_changed','Reviewed private task source is unavailable',503)
            if actual!=expected:fail('task_transport_source_changed','Reviewed private task source changed',503)

class PinnedUnixClient:
    def __init__(self,path,*,socket_owner_uid,socket_owner_gid,server_uid,parent_owner_uid=0,socket_mode=0o600,timeout=20,check_sources=None):
        self.path=PurePosixPath(path);self.socket_owner_uid=socket_owner_uid;self.server_uid=server_uid;self.parent_owner_uid=parent_owner_uid
        self.mode=socket_mode;self.timeout=timeout;self.check_sources=check_sources
        self.socket_owner_gid=socket_owner_gid
        if (not self.path.is_absolute() or self.path.parent!=PurePosixPath('/run/hole-mcp-write') or self.path.name not in {'self.sock','authorize.sock'} or
            any(type(uid) is not int or uid<0 for uid in [socket_owner_uid,socket_owner_gid,server_uid,parent_owner_uid]) or socket_mode not in {0o600,0o660} or
            server_uid<=0 or not 1<=timeout<=30 or not callable(check_sources)):raise ValueError('Exact existing Unix socket ownership/path and source policy required')
    def _socket_proof(self):
        try:
            path=Path(str(self.path))
            for parent in [path.parent,*path.parent.parents]:
                row=parent.lstat()
                if not stat.S_ISDIR(row.st_mode) or stat.S_ISLNK(row.st_mode) or row.st_uid!=self.parent_owner_uid or row.st_mode&0o022:raise OSError()
            row=path.lstat()
            if not stat.S_ISSOCK(row.st_mode) or stat.S_ISLNK(row.st_mode) or row.st_uid!=self.socket_owner_uid or row.st_gid!=self.socket_owner_gid or stat.S_IMODE(row.st_mode)!=self.mode:raise OSError()
            return row.st_dev,row.st_ino
        except OSError:fail('private_socket_policy','Existing private socket failed its ownership/path policy',503)
    def request(self,payload):
        if sys.platform!='linux' or not hasattr(socket,'SO_PEERCRED'):fail('unix_transport_unavailable','The private task boundary requires Linux peer credentials',503)
        self.check_sources();proof=self._socket_proof();wire=frame(payload,MAX_REQUEST)
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
                deadline=time.monotonic()+self.timeout
                connection.settimeout(self.timeout);connection.connect(str(self.path))
                raw=authenticated_exchange(connection,wire,server_uid=self.server_uid,deadline=deadline,
                    proof=proof,check_socket=self._socket_proof,check_sources=self.check_sources,response_limit=MAX_RESPONSE)
                response=decode(raw,MAX_RESPONSE)
            if self._socket_proof()!=proof:fail('private_peer_rejected','The private socket changed',403)
        except (OSError,ValueError):fail('task_worker_unavailable','The isolated task worker is unavailable; retry the same request ID',503)
        if not isinstance(response,dict):fail('private_protocol_invalid',status=503)
        closed(response,{'ok','data'} if response.get('ok') is True else {'ok','code','status','error'})
        if response['ok'] is not True:
            code=response['code'];status=response['status']
            if not isinstance(code,str) or not re.fullmatch('[a-z_]{1,80}',code) or type(status) is not int or not 400<=status<=599:fail('private_protocol_invalid',status=503)
            # Messages are deliberately not relayed from an unexpected process.
            raise Fault(code,'The private task operation was rejected; read current context before retrying',status)
        return response['data']

class AuthorizerClient:
    def __init__(self,transport):self.transport=transport
    def call(self,op,arguments=None):
        tool=BOUND_TOOL.get();authorization=request_authorization.get()
        if tool not in NAMES or not authorization:fail('original_request_required','The exact original task request is required',401)
        return self.transport.request(callback_request(authorization,tool,op,arguments or {}))

class RemoteTaskAccess:
    """No grant journal, JWT parser, signing key or HoleAI DB in the tos role."""
    def __init__(self,client,*,resource):self.client=client;self.config={'audience':resource}
    def admit(self):
        row=self.client.call('admit');closed(row,{'principal','identity'});return principal_from_wire(row['principal']),row['identity']
    def current(self,incoming):
        row=self.client.call('current');closed(row,{'principal','identity'})
        if principal_from_wire(row['principal'])!=incoming:fail('identity_binding_mismatch','The original authenticated task principal changed')
        return row['identity']
    def principal_for(self,identity):
        p,current=self.admit()
        if current!=identity:fail('identity_binding_mismatch','The exact original grant/session/client changed')
        return p
    def eligible_scopes(self,p):
        row=self.client.call('eligible');closed(row,{'principal','eligible_scopes'})
        if principal_from_wire(row['principal'])!=p:fail('identity_binding_mismatch')
        return frozenset(row['eligible_scopes'])

class RemoteMarketingSource:
    def __init__(self,access):self.access=access
    def _same(self,p):self.access.current(p)
    def current_actor(self,p):self._same(p);return self.access.client.call('current_actor')
    def packet(self,p,task_id):
        self._same(p);row=self.access.client.call('source',{'task_id':task_id});closed(row,{'packet','team','source'});return row['packet'],row['team'],row['source']
    def team(self,p):self._same(p);return self.access.client.call('team')
    def native_team(self,p):self._same(p);return self.access.client.call('native_team')

class TaskWorkerClient:
    def __init__(self,transport):self.transport=transport
    def call(self,name,args):
        if name not in NAMES:fail('unknown_tool',status=404)
        authorization=request_authorization.get()
        if not authorization:fail('original_request_required','The original OAuth request is required',401)
        return self.transport.request({'authorization':authorization,'name':name,'arguments':args})
