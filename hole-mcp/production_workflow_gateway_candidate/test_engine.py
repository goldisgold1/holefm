from contextlib import contextmanager,closing
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from generation_candidate.batch_mcp.assets import AssetStore
from generation_candidate.batch_mcp.contracts import Principal,Submission,Observation
from generation_candidate.batch_mcp.engine import BatchEngine as OriginalEngine,BatchError
from generation_candidate.batch_mcp.validation import canonical,digest,approval_digest
from .engine import WorkflowEngine,check_engine_sources
from .validation import validate_snapshot,SCHEMA

POOLS={'owner-wavespeed':{'provider':'wavespeed','unit':'usd_micros','cap':1,'ceiling':10000000}}


def snapshot(asset):
    jobs=[]
    for i in range(2):
        template={'prompt':'literal native prompt','image':{'native_asset_id':'source','sha256':asset['sha256']}}
        inputs=[{'role':'asset0','asset_id':asset['asset_id'],'sha256':asset['sha256']}]
        deps=[]
        if i:template['image']={'from_job':'identity-still','requires':'qa_pass'};inputs=[{'role':'asset0','from_job':'identity-still'}];deps=['identity-still']
        jobs.append({'key':['identity-still','motion-video'][i],'ec_id':'native-studio-owned',
                     'stage':['native_studio_image','native_studio_video'][i],
                     'route':['studio_image','studio_video'][i],'provider':'wavespeed','pool':'owner-wavespeed',
                     'model':['native/image-edit','native/motion-control'][i],'candidate':1,'prompt':'literal native prompt',
                     'negative_prompt':'','settings':{'output_count':1},'inputs':inputs,'dependencies':deps,
                     'max_cost':100000,'unit':'usd_micros','required_qa_locks':['identity','source_fidelity'],
                     'studio':{'native_kind':'clone_video','native_job_digest':digest({'job':i}),
                               'catalog_digest':digest('catalog'),'model_digest':digest({'model':i}),'input_template':template}})
    brief='Saved explicit native Studio request'
    return {'schema':SCHEMA,'native_plan_id':'native-owned-1','native_digest':digest('native plan'),
            'origin':{'system':'marketing','task_id':'task-1','task_revision':digest('rev'),
                      'brief_digest':digest(brief),'canonical_task_key':'main:marketing:task-1','source_lineage_digest':digest('lineage')},
            'brief':brief,'workflow':{'stage':'untethered_approved','creative_mode':'original_creative',
                'pack_kind':'native_studio_saved_plan','experiment_decision_owner':'human','allowed_native_action':'generate_approved_assets'},
            'gates':{k:digest(k) for k in ['ec_digest','episode_digest','route_digest','assets_digest','ofm_digest','qa_profile_digest']},'jobs':jobs}


class Authority:
    def __init__(self,document):self.document=document;self.live=True;self.reports={};self.guards=0
    def snapshot(self,p,ident):
        if not self.live:raise BatchError('revoked')
        return copy.deepcopy(self.document)
    @contextmanager
    def guard(self,p,document):
        if not self.live or document!=self.document:raise BatchError('source_changed')
        self.guards+=1
        try:yield
        finally:self.guards-=1
    def approval(self,p,plan_digest,document):return {'reference':'browser-exact','digest':plan_digest,'expires_at':time.time()+300}
    def still_authorized(self,p,approval):return self.live
    def qa_report(self,p,ident):
        if not self.guards:raise AssertionError('actual QA report not under native guard')
        return self.reports[ident]


class Provider:
    def __init__(self):self.sent=[]
    def prepare(self,request,assets):
        for ref in request['inputs']:assets.verified_path(ref['sha256'])
        return copy.deepcopy(request)
    def submit_once(self,prepared,intent):self.sent.append(prepared);return Submission('provider-'+str(len(self.sent)))
    def observe(self,ident):return Observation('succeeded',('internal-output-'+ident,),None,50000)
    def download(self,ident,handle):return ('image/png' if ident.endswith('1') else 'video/mp4'),[('synthetic-output-'+ident).encode()]


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='wg-',dir=Path(__file__).resolve().parent.parent);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.assets=AssetStore(self.root/'assets')
        self.p=Principal('main','main.v',frozenset({'generation.read','generation.plan','generation.run','generation.approve','generation.qa'}),actor='v',client_id='existing-client')
        original=OriginalEngine(self.root/'batch.sqlite',self.assets,None,POOLS)
        original.configure_wallet_offline('main','main.v','usd_micros',10000000)
        self.asset=original.import_asset_internal(self.p,[b'original exact bytes'],'image/png')
        self.document=snapshot(self.asset);self.authority=Authority(self.document);self.provider=Provider()
        self.engine=WorkflowEngine(self.root/'batch.sqlite',self.assets,self.authority,POOLS,{'wavespeed':self.provider},enabled=True)

    def test_complete_identity_then_qa_then_video_uses_same_ledger_budget(self):
        planned=self.engine.plan(self.p,'native-owned-1','Native clone','create-1')
        self.assertEqual(self.engine.plan(self.p,'native-owned-1','Native clone','create-1'),planned)
        keys=[j['key'] for j in self.document['jobs']]
        # Exact core envelope uses immutable ordered subset digest.
        exact=approval_digest(planned['plan_digest'],keys)
        self.engine.submit(self.p,planned['batch_id'],planned['plan_digest'],keys,planned['revision'],'submit-1')
        first=self.engine.dispatch_one(self.p,planned['batch_id'])
        self.assertEqual(len(self.provider.sent),1)
        self.assertEqual(self.engine.dispatch_one(self.p,planned['batch_id'])['state'],'waiting_for_capacity_or_qa')
        self.engine.observe_one(self.p,first['job_id']);collected=self.engine.collect_one(self.p,first['job_id'])
        with self.engine._read() as db:row=self.engine._job(db,self.p,first['job_id'])
        self.authority.reports['qa1']={'report_id':'qa1','request_fingerprint':row['resolved_fingerprint'],
            'asset_sha256':collected['assets'][0]['sha256'],'verdict':'PASS','decision':'ACCEPT_OUTPUT',
            'checks':{k:{'passed':True,'evidence':'fixture exact output evidence'} for k in ['identity','source_fidelity']}}
        self.engine.record_qa(self.p,first['job_id'],'qa1',row['revision'],'qa-request-1')
        second=self.engine.dispatch_one(self.p,planned['batch_id']);self.assertEqual(second['state'],'submitted')
        self.assertEqual(len(self.provider.sent),2)
        self.assertEqual(self.provider.sent[1]['inputs'][0]['sha256'],collected['assets'][0]['sha256'])
        self.assertEqual(exact,approval_digest(planned['plan_digest'],keys))

    def test_reads_do_not_write_or_create_ledger(self):
        before=(self.root/'batch.sqlite').read_bytes()
        self.assertEqual(self.engine.list_batches(self.p)['batches'],[])
        self.assertEqual((self.root/'batch.sqlite').read_bytes(),before)
        missing=self.root/'missing.sqlite'
        with self.assertRaises((BatchError,FileNotFoundError)):WorkflowEngine(missing,self.assets,self.authority,POOLS,enabled=True)
        self.assertFalse(missing.exists())

    def test_disabled_and_schema_drift_are_rejected_without_migration(self):
        with self.assertRaisesRegex(BatchError,'not_activated'):WorkflowEngine(self.root/'batch.sqlite',self.assets,self.authority,POOLS)
        with closing(sqlite3.connect(self.root/'batch.sqlite')) as db:db.execute('CREATE TABLE unexpected(value TEXT)');db.commit()
        with self.assertRaisesRegex(BatchError,'schema_required'):WorkflowEngine(self.root/'batch.sqlite',self.assets,self.authority,POOLS,enabled=True)
        with closing(sqlite3.connect(self.root/'batch.sqlite')) as db:self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='unexpected'").fetchone())

    def test_native_studio_cannot_bypass_bound_media_or_original_reel_policy(self):
        for change in ['url','unbound','route','cost','qa','workflow']:
            value=copy.deepcopy(self.document)
            if change=='url':value['jobs'][0]['studio']['input_template']['image']='https://untrusted.invalid/a'
            if change=='unbound':value['jobs'][1]['studio']['input_template']['image']['from_job']='missing'
            if change=='route':value['jobs'][1]['provider']='kie'
            if change=='cost':value['jobs'][1]['max_cost']=0
            if change=='qa':value['jobs'][1]['required_qa_locks']=[]
            if change=='workflow':value['workflow']['stage']='stage_a'
            with self.assertRaises(ValueError,msg=change):validate_snapshot(value,POOLS)
        value=copy.deepcopy(self.document);value['schema']='reels-native-batch-export.v1'
        with self.assertRaises(ValueError):validate_snapshot(value,POOLS)

    def test_revocation_blocks_before_any_provider_effect(self):
        self.authority.live=False
        with self.assertRaisesRegex(BatchError,'revoked'):self.engine.plan(self.p,'native-owned-1','Native clone','denied')
        self.assertEqual(self.provider.sent,[])
        check_engine_sources()

    def test_lost_studio_submit_stays_ambiguous_and_never_retries(self):
        planned=self.engine.plan(self.p,'native-owned-1','Native clone','create-lost')
        self.engine.submit(self.p,planned['batch_id'],planned['plan_digest'],[j['key'] for j in self.document['jobs']],1,'submit-lost')
        attempts=[]
        def uncertain(prepared,intent):attempts.append(intent);raise TimeoutError('synthetic lost provider reply')
        self.provider.submit_once=uncertain
        result=self.engine.dispatch_one(self.p,planned['batch_id'])
        self.assertEqual(result['state'],'ambiguous')
        self.assertEqual(self.engine.dispatch_one(self.p,planned['batch_id'])['state'],'waiting_for_capacity_or_qa')
        self.assertEqual(len(attempts),1)
        with self.engine._read() as db:
            held=db.execute('SELECT held FROM reservations WHERE job_id=?',(result['job_id'],)).fetchone()[0]
        self.assertEqual(held,100000)

if __name__=='__main__':unittest.main()
