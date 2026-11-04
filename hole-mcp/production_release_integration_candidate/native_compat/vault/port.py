"""Fixed one-request native child and typed original stream; no bearer to Node."""
from contextlib import nullcontext
from copy import deepcopy
import base64,hashlib,json,os,queue,re,subprocess,threading,time,sys
from pathlib import Path
from jsonschema import Draft202012Validator
from hole_mcp.security import Fault

MAX=190000
HERE=Path(__file__).resolve().parent
def fail(code,status=403):raise Fault(code,'The fixed native Vault operation was rejected; retain the same request ID',status)
def closed(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):fail('private_protocol_invalid',503)
def decode(raw):
    if len(raw)>MAX or not raw.endswith(b'\n'):fail('private_frame_bound',503)
    def pairs(rows):
        result={}
        for k,v in rows:
            if k in result:fail('private_protocol_invalid',503)
            result[k]=v
        return result
    try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:fail('private_protocol_invalid',503))
    except (ValueError,UnicodeError):fail('private_protocol_invalid',503)

from production_vault_transport_candidate.port import FixedNativeVaultPort as FrozenPort

class FixedNativeVaultPort(FrozenPort):
    def __init__(self,*,node,workspace_root,native_source_root,dependency_root,parser_root,native_database,media_root,binding,current,check_sources,
                 runtime_pins,with_admission=None,enabled=False,write_enabled=False,originals_enabled=False,max_original_bytes=512*1024*1024,timeout=20,original_timeout=120,fixture_windows=False):
        if any(type(x)is not bool for x in (enabled,write_enabled,originals_enabled,fixture_windows)) or not callable(current) or not callable(check_sources):raise ValueError('Explicit fixed source/current policy required')
        if not 1<=timeout<=30 or not 1<=original_timeout<=120 or not 1<=max_original_bytes<=1024*1024*1024:raise ValueError('Bounded native stream policy required')
        self.node=Path(node).absolute();self.root=Path(workspace_root).absolute();self.script=HERE/'node_stdio.mjs';self.pins=dict(runtime_pins);self.current=current;self.check_sources=check_sources;self.admission=with_admission
        self.enabled,self.write_enabled,self.originals_enabled=enabled,write_enabled,originals_enabled;self.timeout,self.original_timeout=timeout,original_timeout
        self.fixture_windows=fixture_windows
        if fixture_windows and(sys.platform!='win32'or not Path(native_database).resolve().is_relative_to((HERE/'_test_tmp').resolve())):raise ValueError('Windows noop guard is restricted to this candidate disposable fixture root')
        self.config={'sourceRoot':str(Path(native_source_root).absolute()),'dependencyRoot':str(Path(dependency_root).absolute()),'parserRoot':str(Path(parser_root).absolute()),
                     'nativeDatabase':str(Path(native_database).absolute()),'mediaRoot':str(Path(media_root).absolute()),'binding':deepcopy(binding),
                     'writeEnabled':write_enabled,'originalsEnabled':originals_enabled,'maxOriginalBytes':max_original_bytes}
        if set(binding)!={'tenant','subject','user_id'} or binding['subject']!=binding['tenant']+'.'+binding['user_id']:raise ValueError('One fixed native owner is required')
        self.tools=json.loads((HERE/'tool-schemas.json').read_text())
        required={'production_release_integration_candidate/native_compat/vault/'+name for name in ('node_stdio.mjs','port.py','tool-schemas.json','child_exec.py','native.mjs')}
        if not required<=self.pins.keys():raise ValueError('Every fixed transport runtime must be pinned')
    def _check(self):
        if not self.enabled:fail('activation_required')
        if self.node.is_symlink() or not self.node.is_file() or self.script!=HERE/'node_stdio.mjs':fail('native_runtime_unavailable',503)
        self.check_sources()
        for relative,expected in self.pins.items():
            p=self.root/relative
            if Path(relative).is_absolute() or '..'in Path(relative).parts or p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected:fail('native_transport_source_changed',503)
    def _proof(self,identity,name):
        self._check();proof=self.current(identity,name)
        closed(identity,{'tenant','subject','user_id','client_id','grant_id','session_hash'})
        closed(proof,{'active','tenant','subject','user_id','client_id','grant_id','session_hash','scopes','allowed_tools','user'})
        for k in ('tenant','subject','user_id','client_id','grant_id','session_hash'):
            if not isinstance(identity.get(k),str) or proof.get(k)!=identity[k]:fail('identity_binding_mismatch')
        if proof.get('active')is not True or name not in proof.get('allowed_tools',[]) or self.tools[name]['scope']not in proof.get('scopes',[]):fail('insufficient_scope')
        if(not isinstance(proof['user'],dict)or set(proof['user'])-{'id','username','name','role','modes','title','teamRole','permissions','accountIds'}or
           len(json.dumps(proof,allow_nan=False).encode())>30000):fail('native_public_user_required',503)
        return proof
    def _validate(self,name,args):
        if name not in self.tools:fail('unknown_tool',404)
        if list(Draft202012Validator(self.tools[name]['inputSchema']).iter_errors(args)):fail('invalid_arguments',400)
    def call(self,identity,name,args):
        self._validate(name,args);self._proof(identity,name);write=not self.tools[name]['read']
        if write and (not self.write_enabled or not callable(self.admission)):fail('native_write_admission_required',503)
        if write and sys.platform!='linux'and not self.fixture_windows:fail('linux_writer_guard_required',503)
        with self.admission()if write else nullcontext():
            session=_Session(self,identity,name,args,'call',self.timeout,write)
            try:
                row=session.receive()
                closed(row,{'kind','ok','data'}if row.get('ok')is True else {'kind','ok','code','status'})
                if row['kind']!='result':fail('private_protocol_invalid',503)
                if row['ok']is not True:session.negative=True;fail(row['code'],row['status'])
                try:self._proof(identity,name)
                except Fault as e:
                    if session.committed or row['data'].get('data_committed')is True:return {'data_committed':True,'request_id':args['request_id'],'media_cleanup_complete':None,'code':e.code,'retry_same_request':True}
                    raise
                return row['data']
            except Fault as e:
                if write and session.started and(not session.negative or session.committed):return {'data_committed':True if session.committed else None,'request_id':args['request_id'],'media_cleanup_complete':None,'code':e.code,'retry_same_request':True}
                raise
            finally:session.close()
    def open_original(self,identity,native_asset_id):
        name='generation_vault_asset_detail';args={'asset_id':native_asset_id};self._validate(name,args);self._proof(identity,name)
        if not self.originals_enabled:fail('original_reader_disabled')
        session=_Session(self,identity,name,args,'original',self.original_timeout,False)
        try:
            row=session.receive()
            if row.get('kind')=='result'and row.get('ok')is False:fail(row['code'],row['status'])
            closed(row,{'kind','receipt'})
            if row['kind']!='original':fail('private_protocol_invalid',503)
            receipt=row['receipt']
            required={'schema','tenant','subject','user_id','native_asset_id','sha256','bytes','mime','kind','ext','width','height','metadata_revision','original_bytes_verified','ownership_verified','mime_source','duration_seconds','duration_verified','source_pins','provider_called','upload_authorized'}
            closed(receipt,required)
            if(receipt['schema']!='native-vault-original.v1'or receipt['native_asset_id']!=native_asset_id or any(receipt[k]!=identity[k]for k in ('tenant','subject','user_id'))or
               not re.fullmatch('[a-f0-9]{64}',receipt['sha256'])or not re.fullmatch('[a-f0-9]{64}',receipt['metadata_revision'])or type(receipt['bytes'])is not int or not 1<=receipt['bytes']<=self.config['maxOriginalBytes']or
               receipt['original_bytes_verified']is not True or receipt['ownership_verified']is not True or receipt['provider_called']is not False or receipt['upload_authorized']is not False):fail('native_original_receipt_invalid',503)
            self._proof(identity,name);return NativeOriginalStream(session,receipt)
        except Exception:session.close();raise

class _Session:
    def __init__(self,port,identity,name,args,op,timeout,admission):
        self.port,self.identity,self.name,self.args=port,deepcopy(identity),name,deepcopy(args);self.deadline=time.monotonic()+timeout;self.callbacks=0;self.committed=False;self.started=False;self.closed=False;self.negative=False
        env={k:v for k,v in os.environ.items()if k.upper()in {'PATH','SYSTEMROOT','LANG','LC_ALL','TZ','TEMP','TMP'}}
        command=([str(Path(sys.executable).resolve()),str(HERE/'child_exec.py'),str(os.getpid()),str(port.node),str(port.script)]if sys.platform=='linux'else[str(port.node),'--disable-warning=ExperimentalWarning',str(port.script)])
        self.process=subprocess.Popen(command,cwd=port.root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,shell=False)
        self.rows=queue.Queue(maxsize=4)
        def reader():
            try:
                while True:
                    raw=self.process.stdout.readline(MAX+1)
                    if not raw:break
                    self.rows.put(raw,timeout=timeout)
            except Exception:pass
            finally:
                try:self.rows.put(None,timeout=1)
                except queue.Full:pass
        self.thread=threading.Thread(target=reader,daemon=True);self.thread.start()
        try:self.send({'schema':'native-vault-private.v1','op':op,'identity':identity,'name':name,'arguments':args,'config':port.config,'admission_held':admission});self.started=True
        except Exception:self.close();raise
    def send(self,row):
        raw=json.dumps(row,separators=(',',':'),allow_nan=False).encode()+b'\n'
        if len(raw)>MAX:fail('private_frame_bound',413)
        try:self.process.stdin.write(raw);self.process.stdin.flush()
        except(OSError,ValueError):fail('native_worker_closed',503)
    def receive(self):
        while True:
            remaining=self.deadline-time.monotonic()
            if remaining<=0:fail('native_worker_timeout',503)
            try:raw=self.rows.get(timeout=remaining)
            except queue.Empty:fail('native_worker_timeout',503)
            if raw is None:fail('native_worker_closed',503)
            row=decode(raw)
            if not isinstance(row,dict):fail('private_protocol_invalid',503)
            if row.get('kind')=='phase':
                closed(row,{'kind','request_id','data_committed'})
                if self.port.tools[self.name]['read']or row['request_id']!=self.args['request_id']or row['data_committed']is not True:fail('private_protocol_invalid',503)
                self.committed=True;continue
            if row.get('kind')!='current':return row
            closed(row,{'kind','id','name'});self.callbacks+=1
            if type(row['id'])is not int or row['id']!=self.callbacks or self.callbacks>4096 or row['name']!=self.name:fail('private_callback_bound',503)
            try:
                proof=self.port._proof(self.identity,self.name)
                if time.monotonic()>=self.deadline:fail('native_worker_timeout',503)
                answer={'kind':'current_result','id':row['id'],'ok':True,'proof':proof}
            except Fault as e:answer={'kind':'current_result','id':row['id'],'ok':False,'code':e.code,'status':e.status}
            self.send(answer)
    def close(self):
        if self.closed:return
        self.closed=True
        try:self.process.stdin.close()
        except(OSError,ValueError):pass
        try:self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=2)
        self.process.stdout.close();self.thread.join(timeout=1)

class NativeOriginalStream:
    def __init__(self,session,receipt):self.session,self.receipt=session,deepcopy(receipt);self.complete=False
    def close(self):self.session.close()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
    def chunks(self):
        digest=hashlib.sha256();total=0;sequence=0
        try:
            while True:
                self.session.port._proof(self.session.identity,self.session.name);sequence+=1;self.session.send({'kind':'next','sequence':sequence});row=self.session.receive()
                if row.get('kind')=='result'and row.get('ok')is False:fail(row['code'],row['status'])
                if row.get('kind')=='end':
                    closed(row,{'kind','sequence','bytes','sha256'})
                    if row['sequence']!=sequence or row['bytes']!=total or total!=self.receipt['bytes']or row['sha256']!=self.receipt['sha256']or digest.hexdigest()!=self.receipt['sha256']:fail('native_original_transport_changed',503)
                    self.session.port._proof(self.session.identity,self.session.name);self.complete=True;return
                closed(row,{'kind','sequence','base64'})
                if row['kind']!='chunk'or row['sequence']!=sequence or not isinstance(row['base64'],str)or len(row['base64'])>87384:fail('private_protocol_invalid',503)
                try:chunk=base64.b64decode(row['base64'],validate=True)
                except ValueError:fail('private_protocol_invalid',503)
                if not 1<=len(chunk)<=65536:fail('private_frame_bound',413)
                total+=len(chunk)
                if total>self.receipt['bytes']:fail('native_original_transport_changed',503)
                digest.update(chunk);self.session.port._proof(self.session.identity,self.session.name);yield chunk
        finally:self.close()
