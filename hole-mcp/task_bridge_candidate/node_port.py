"""Fixed private process port with live server-side authority/source callbacks.

Neither the bearer nor any arbitrary command, SQL, URL or path comes from tool
arguments. Operator paths/pins are fixed at composition; all flags default off.
"""
from pathlib import Path
import hashlib,json,os,queue,re,subprocess,threading,time
from hole_mcp.security import Fault

MAX=190000

class FixedNativeTaskPort:
    def __init__(self,access,sources,*,node,self_app,self_data,workspace_root,
                 native_pins,code_pins,enabled=False,timeout=20):
        self.access,self.sources=access,sources
        self.node=Path(node).absolute();self.script=Path(__file__).with_name('node_stdio.mjs')
        self.root=Path(workspace_root).absolute();self.native_pins=dict(native_pins);self.code_pins=dict(code_pins)
        self.config={'selfApp':str(Path(self_app).absolute()),'selfData':str(Path(self_data).absolute()),
                     'workspaceRoot':str(self.root),'pins':self.native_pins}
        self.enabled,self.timeout=enabled,timeout
        if type(enabled) is not bool or not 1<=timeout<=30 or not self.code_pins or not self.native_pins:raise ValueError('Explicit fixed pinned process configuration required')
        if not {'task_bridge_candidate/node_stdio.mjs','task_bridge_candidate/self/port.mjs'}<=self.code_pins.keys():raise ValueError('The fixed entrypoint and native port must be pinned')
    def _check(self):
        if not self.enabled:raise Fault('activation_required','Native task process is disabled',403)
        if self.node.is_symlink() or not self.node.is_file():raise Fault('task_runtime_unavailable','The fixed Node runtime is unavailable',503)
        for name,expected in {**self.native_pins,**self.code_pins}.items():
            path=self.root/name
            if (Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink() or not path.is_file() or
                    hashlib.sha256(path.read_bytes()).hexdigest()!=expected):
                raise Fault('native_source_changed','Reviewed task bridge source changed',503)
    def _callback(self,identity,row):
        if set(row)!={'kind','id','op','args'} or type(row.get('id')) is not int or not 1<=row['id']<=48:
            raise Fault('private_protocol_invalid','The private task protocol was rejected',503)
        p=self.access.principal_for(identity)
        if row['op']=='current' and row['args']=={}:
            self.sources.current_actor(p)
            return self.access.current(p)
        if row['op']=='native_team' and row['args']=={}:return self.sources.native_team(p)
        if row['op']=='source' and isinstance(row['args'],dict) and set(row['args'])=={'task_id'}:
            return self.sources.packet(p,row['args']['task_id'])[0]
        raise Fault('private_protocol_invalid','Unsupported private task callback',503)
    @staticmethod
    def _send(stream,row):
        raw=json.dumps(row,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()+b'\n'
        if len(raw)>MAX:raise Fault('native_size_bound','Private task data exceeds its bound',413)
        stream.write(raw);stream.flush()
    def _call(self,identity,op,args):
        self._check();self.access.principal_for(identity)
        env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','LANG','LC_ALL','TZ','TEMP','TMP'}}
        started=time.monotonic();deadline=started+self.timeout
        process=subprocess.Popen([str(self.node),'--disable-warning=ExperimentalWarning',str(self.script)],
            cwd=str(self.root),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,shell=False)
        rows=queue.Queue(maxsize=64)
        def read():
            try:
                while True:
                    raw=process.stdout.readline(MAX+1)
                    if not raw:rows.put(None);return
                    rows.put(raw)
                    if len(raw)>MAX:return
            except (OSError,ValueError):rows.put(None)
        worker=threading.Thread(target=read,daemon=True);worker.start()
        try:
            self._send(process.stdin,{'kind':'request','op':op,'identity':identity,'config':self.config,'args':args})
            for sequence in range(1,50):
                try:raw=rows.get(timeout=max(.001,deadline-time.monotonic()))
                except queue.Empty:raise Fault('task_timeout','Task operation timed out; retry the same request ID',503) from None
                if time.monotonic()>deadline:raise Fault('task_timeout','Task operation timed out; retry the same request ID',503)
                if raw is None or len(raw)>MAX or not raw.endswith(b'\n'):raise Fault('private_protocol_invalid','The native task process returned an invalid response',503)
                try:row=json.loads(raw)
                except (UnicodeError,ValueError):raise Fault('private_protocol_invalid','The native task process returned an invalid response',503) from None
                if not isinstance(row,dict):raise Fault('private_protocol_invalid','The native task response was rejected',503)
                if row.get('kind')=='callback':
                    if row.get('id')!=sequence:raise Fault('private_protocol_invalid','The native callback sequence changed',503)
                    try:
                        self._check();value=self._callback(identity,row)
                        answer={'kind':'callback_result','id':sequence,'ok':True,'data':value}
                    except Fault as e:answer={'kind':'callback_result','id':sequence,'ok':False,'code':e.code,'status':e.status}
                    self._send(process.stdin,answer);continue
                if row.get('kind')!='result' or type(row.get('ok')) is not bool:raise Fault('private_protocol_invalid','The native task response was rejected',503)
                if not row['ok']:
                    code=row.get('code','native_task_unavailable');status=row.get('status',503)
                    if not isinstance(code,str) or not re.fullmatch('[a-z_]{1,80}',code):code='native_task_unavailable'
                    if type(status) is not int or not 400<=status<=599:status=503
                    raise Fault(code,'The native task operation was rejected; read current context before retrying',status)
                self.access.principal_for(identity)
                return row.get('data')
            raise Fault('private_protocol_invalid','The native task callback bound was exceeded',503)
        except (OSError,BrokenPipeError):raise Fault('native_task_unavailable','The native task process is unavailable; retry the same request ID',503) from None
        finally:
            if process.poll() is None:process.kill()
            process.wait(timeout=2)
            process.stdin.close();process.stdout.close();worker.join(timeout=.2)
    def context(self,i,packet):return self._call(i,'context',{'packet':packet})
    def task_context(self,i,self_task_id):return self._call(i,'task_context',{'self_task_id':self_task_id})
    def link(self,i,packet,args):return self._call(i,'link',{'packet':packet,'mutation':args})
    def assignees(self,i,team):return self._call(i,'assignees',{'team':team})
    def plan(self,i,packet,team,args):return self._call(i,'plan',{'packet':packet,'team':team,'mutation':args})
