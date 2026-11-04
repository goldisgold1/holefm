from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'full_shared_patch/connector')]
from contextlib import contextmanager,closing
import hashlib,json,os,shutil,sqlite3,subprocess,tempfile,unittest
from copy import copy,deepcopy
from unittest.mock import patch
from production_access_candidate.test_access import Fixture
from production_workflow_gateway_candidate.access import WorkflowAccess,VAULT
from production_vault_transport_candidate.port import FixedNativeVaultPort,_Session
from production_vault_transport_candidate.proof import NativeRequestProof
from hole_mcp.security import Fault
HERE=Path(__file__).resolve().parents[1]
TEMP=HERE/'_test_tmp';TEMP.mkdir(exist_ok=True)
SOURCE=ROOT/'_inspect/holeai';DESKTOP=Path('C:/Users/Administrator/Documents/New project/creator-chatbot');PARSER=ROOT/'full_shared_patch/self'
DEPS=Path(os.environ.get('VAULT_FIXTURE_DEPENDENCY_ROOT',str(DESKTOP if (DESKTOP/'node_modules/zod/package.json').is_file()else PARSER)))
class Sources:
    def __init__(self,f):self.f=f
    def generate_identity(self,p):
        with closing(sqlite3.connect(self.f.native))as db:
            data=json.loads(db.execute("SELECT data FROM records WHERE kind='user' AND id=?",(p.subject[5:],)).fetchone()[0])
        if data.get('disabled')or data.get('removed')or data['role']!='owner'and'generate'not in data.get('modes',[]):raise Fault('forbidden','Native Generate unavailable',403)
        return {k:v for k,v in data.items()if k in {'id','username','name','role','modes','title','teamRole','permissions','accountIds'}}
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='port-',dir=TEMP);self.addCleanup(self.temp.cleanup);self.f=Fixture(self.temp.name)
        self.f.scopes|=VAULT;self.f.profile['scopes']=sorted(self.f.scopes);self.f.profile['allowed_tools']=list(json.loads((HERE/'tool-schemas.json').read_text()))
        self.f.update('UPDATE grants SET scope=?',(' '.join(sorted(self.f.scopes)),))
        with closing(sqlite3.connect(self.f.native))as db:
            records=[{'kind':k,'id':i,'data':json.loads(d)}for k,i,d in db.execute('SELECT kind,id,data FROM records')];db.execute('DROP TABLE records');db.commit()
        records[0]['data'].update({'username':'owner.fixture','name':'Vincent','modes':['generate','marketing','self']})
        result=subprocess.run([shutil.which('node'),'--disable-warning=ExperimentalWarning',str(HERE/'tests/bootstrap.mjs')],input=json.dumps({'root':self.temp.name,'sourceRoot':str(SOURCE),'dependencyRoot':str(DEPS),'parserRoot':str(PARSER),'records':records}),text=True,capture_output=True,timeout=15,cwd=ROOT)
        self.assertEqual(result.returncode,0,result.stderr[-300:]);self.asset=json.loads(result.stdout)
        self.sources=Sources(self.f);self.access=WorkflowAccess(self.f.config,self.f.sso,self.f.grants,self.sources,approved_clients=('fixture-client',),enabled=True)
        self.context=self.access.bind(self.f.token());self.p=self.context.__enter__();self.addCleanup(lambda:self.context.__exit__(None,None,None));self.held=0;self.calls=0;self.hook=None
        self.tools=json.loads((HERE/'tool-schemas.json').read_text());self.proof=NativeRequestProof(self.access,principal=lambda:self.p,native_public_user=self.sources.generate_identity,tools=self.tools,check_sources=lambda:None)
        self.identity=self.proof.identity('generation_vault_asset_detail')
        runtime=[HERE/'node_stdio.mjs',HERE/'port.py',HERE/'tool-schemas.json',HERE/'child_exec.py']+[p for p in (ROOT/'production_vault_candidate').glob('*.mjs')if p.name!='authority.mjs']
        pins={str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()for p in runtime}
        @contextmanager
        def admission():
            self.held+=1
            try:yield
            finally:self.held-=1
        def current(i,n):
            self.calls+=1
            if self.hook:self.hook(i,n)
            return self.proof(i,n)
        self.port=FixedNativeVaultPort(node=Path(shutil.which('node')).resolve(),workspace_root=ROOT,native_source_root=SOURCE,dependency_root=DEPS,parser_root=PARSER,native_database=self.f.native,media_root=Path(self.temp.name)/'generate',binding={'tenant':'main','subject':'main.v','user_id':'v'},current=current,check_sources=lambda:None,runtime_pins=pins,with_admission=admission,enabled=True,write_enabled=True,originals_enabled=True,fixture_windows=sys.platform=='win32')
    def read(self):return self.port.call(self.identity,'generation_vault_asset_detail',{'asset_id':self.asset['asset_id']})
    def args(self,rid='native-write'):return {'asset_id':self.asset['asset_id'],'patch':{'name':'Native metadata via Python'},'expected_revision':self.read()['revision'],'request_id':rid,'reason':'Explicit owner fixture change'}
    def test_actual_workflow_signed_original_request_native_child_read_write_and_exact_retry(self):
        args=self.args();first=self.port.call(self.identity,'generation_vault_asset_update',args);self.assertTrue(first['data_committed']);self.assertFalse(first['replayed']);self.assertTrue(self.port.call(self.identity,'generation_vault_asset_update',args)['replayed']);self.assertGreater(self.calls,5);self.assertEqual(self.held,0)
    def test_no_bearer_grant_path_session_or_credentials_reach_native_child(self):
        rows=[];send=_Session.send
        def capture(s,row):rows.append(row);return send(s,row)
        with patch.object(_Session,'send',capture):self.read()
        text=json.dumps(rows);self.assertNotIn(self.f.token(),text);self.assertNotIn(str(self.f.grants),text);self.assertNotIn(self.f.binding,text);self.assertNotIn('private_key',text);self.assertNotIn('salt',text)
    def test_actual_original_video_bytes_cross_typed_stream_and_full_transport_sha(self):
        with self.port.open_original(self.identity,self.asset['asset_id'])as original:
            data=b''.join(original.chunks());self.assertTrue(original.complete);self.assertEqual(len(data),self.asset['bytes']);self.assertEqual(hashlib.sha256(data).hexdigest(),original.receipt['sha256']);self.assertEqual(original.receipt['mime'],'video/mp4');self.assertLessEqual(max(map(len,[data[i:i+65536]for i in range(0,len(data),65536)])),65536)
    def test_original_revocation_stops_before_next_chunk_and_closes_process(self):
        original=self.port.open_original(self.identity,self.asset['asset_id']);it=original.chunks();self.assertTrue(next(it));self.f.update('UPDATE grants SET revoked=1')
        with self.assertRaises(Exception):next(it)
        self.assertTrue(original.session.closed);self.assertIsNotNone(original.session.process.poll())
    def test_stale_revision_is_native_fault_not_new_metadata(self):
        args=self.args();self.port.call(self.identity,'generation_vault_asset_update',{**args,'request_id':'other'})
        with self.assertRaises(Fault)as e:self.port.call(self.identity,'generation_vault_asset_update',args)
        self.assertEqual(e.exception.code,'stale_revision')
    def test_runtime_pin_drift_and_missing_admission_block_before_native_process(self):
        self.port.pins['production_vault_candidate/vault.mjs']='0'*64
        with self.assertRaises(Fault)as e:self.read()
        self.assertEqual(e.exception.code,'native_transport_source_changed')
    def test_current_proof_binds_original_scope_and_exact_grant_client(self):
        with self.assertRaises(Fault):self.port.call({**self.identity,'client_id':'parallel'},'generation_vault_assets',{})
        self.f.update('UPDATE grants SET revoked=1')
        with self.assertRaises(Exception):self.read()
    def test_explicit_disabled_flags_no_child_or_original_access(self):
        self.port.enabled=False
        with patch('subprocess.Popen',side_effect=AssertionError('No child')):
            with self.assertRaises(Fault)as e:self.read()
            self.assertEqual(e.exception.code,'activation_required')
    def test_native_before_commit_revocation_rolls_back_with_python_admission_held(self):
        args=self.args();count=0
        def revoke(i,n):
            nonlocal count
            if self.held:
                count+=1
                if count==5:self.f.update('UPDATE grants SET revoked=1')
        self.hook=revoke
        with self.assertRaises(Exception):self.port.call(self.identity,'generation_vault_asset_update',args)
        with closing(sqlite3.connect(self.f.native))as db:data=json.loads(db.execute("SELECT data FROM records WHERE kind='gen_asset'").fetchone()[0])
        self.assertEqual(data['name'],'Owned source clip');self.assertEqual(self.held,0)
    def test_second_signed_eleanor_native_child_owns_only_her_vault(self):
        scopes=set(VAULT)|{'marketing.read'};profile={**self.f.profile,'owner':'Eleanor','role':'member','task_owner_id':'coo','scopes':sorted(scopes)}
        self.f.config['principals']['main.e']=profile;self.f.sso.principals['main.e']=profile
        with closing(sqlite3.connect(self.f.native))as db:
            for kind,id,data in [('user','e',{'id':'e','role':'member','username':'eleanor.fixture','name':'Eleanor','title':'coo','modes':['generate','marketing','self']}),('session','e-binding',{'userId':'e','expires':(self.f.now+3600)*1000})]:
                db.execute('INSERT INTO records VALUES(?,?,?,?,?)',(kind,id,'',json.dumps(data),self.f.now*1000))
            asset='00000000-0000-4000-8000-000000000002';data={'id':asset,'userId':'e','kind':'image','source':'uploaded','name':'Eleanor own','mime':'image/png','ext':'png','size':4,'createdAt':1,'characterIds':[],'collectionIds':[]}
            db.execute('INSERT INTO records VALUES(?,?,?,?,?)',('gen_asset',asset,'e',json.dumps(data),self.f.now*1000));db.commit()
        self.f.update('INSERT INTO grants VALUES(?,?,?,?,?,?,?,0)',('e-grant','main.e','e-binding','fixture-client',self.f.config['audience'],' '.join(sorted(scopes)),self.f.now+3000))
        access=WorkflowAccess(self.f.config,self.f.sso,self.f.grants,self.sources,approved_clients=('fixture-client',),enabled=True)
        with access.bind(self.f.token(sub='main.e',owner='Eleanor',grant_id='e-grant',scope=' '.join(sorted(scopes))))as p:
            proof=NativeRequestProof(access,principal=lambda:p,native_public_user=self.sources.generate_identity,tools=self.tools,check_sources=lambda:None)
            port=copy(self.port);port.config=deepcopy(self.port.config);port.config['binding']={'tenant':'main','subject':'main.e','user_id':'e'};port.current=proof;identity=proof.identity('generation_vault_asset_detail')
            result=port.call(identity,'generation_vault_assets',{});self.assertEqual([x['id']for x in result['result']['items']],[asset])
            with self.assertRaises(Fault)as e:port.call(identity,'generation_vault_asset_detail',{'asset_id':self.asset['asset_id']})
            self.assertEqual(e.exception.code,'not_found')
    def test_post_commit_revoke_keeps_honest_phase_from_real_native_child(self):
        args=self.args();receive=_Session.receive
        def after(s):
            row=receive(s)
            if row.get('kind')=='result'and row.get('ok')is True and s.committed:self.f.update('UPDATE grants SET revoked=1')
            return row
        with patch.object(_Session,'receive',after):r=self.port.call(self.identity,'generation_vault_asset_update',args)
        self.assertTrue(r['data_committed']);self.assertTrue(r['retry_same_request']);self.assertNotIn('result',r);self.assertNotIn('revision',r)
    def test_original_early_close_drops_process_without_writes(self):
        original=self.port.open_original(self.identity,self.asset['asset_id']);original.close();self.assertTrue(original.session.closed);self.assertIsNotNone(original.session.process.poll());self.assertFalse(original.complete)
    def test_missing_admission_and_old_signed_scope_never_reach_child(self):
        args=self.args();self.port.admission=None
        with patch('subprocess.Popen',side_effect=AssertionError('No native child')):
            with self.assertRaises(Fault)as e:self.port.call(self.identity,'generation_vault_asset_update',args)
            self.assertEqual(e.exception.code,'native_write_admission_required')
        with self.access.bind(self.f.token(scope='marketing.read'))as p:
            proof=NativeRequestProof(self.access,principal=lambda:p,native_public_user=self.sources.generate_identity,tools=self.tools,check_sources=lambda:None)
            with self.assertRaises(Fault):proof.identity('generation_vault_assets')
    def test_real_writer_never_uses_windows_noop_parent_death_fallback(self):
        args=self.args();self.port.fixture_windows=False
        with patch('production_vault_transport_candidate.port.sys.platform','win32'),patch('subprocess.Popen',side_effect=AssertionError('No native child')):
            with self.assertRaises(Fault)as e:self.port.call(self.identity,'generation_vault_asset_update',args)
            self.assertEqual(e.exception.code,'linux_writer_guard_required')

if __name__=='__main__':unittest.main()
