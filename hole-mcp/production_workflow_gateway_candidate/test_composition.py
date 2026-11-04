"""Actual signed/browser/native-Node/planner/ledger/probe composition.

The owned task/plan and upload receipts are synthetic service fixtures, as are
the provider session, DNS and HTTPS transport. Native saved Store reads, exact
recipe compiler, browser decisions, private original files, ffprobe and shared
ledger execute for real. No production key, paid call, network or live state.
"""
from contextlib import closing,contextmanager
import copy
import hashlib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'full_shared_patch/connector'))
import production_studio_native_context_candidate.test_context as context_fixture
from generation_candidate.batch_mcp.assets import AssetStore
from generation_candidate.batch_mcp.contracts import Principal
from generation_candidate.batch_mcp.engine import BatchEngine as FixtureProvisioner
from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_approval_candidate.store import SCHEMA as REVIEW_SCHEMA
from production_approval_candidate.service import NativeHumanBridge
from production_bootstrap_candidate.browser import GrantReviewService
from production_media_candidate.media_pipeline.policy import Endpoint
from production_workflow_review_candidate.review import WorkflowApprovalStore,WorkflowAccess,WorkflowReviewSource,WorkflowReviewService
from .authority import WorkflowAuthority
from .engine import WorkflowEngine
from .inspection import InspectionDrafts,MediaProbe,SCHEMA as INSPECTION_SCHEMA
from .originals import WorkflowOriginals,LedgerOriginals,AcceptedOutputOriginals
from .projector import WorkflowProjector,WorkflowReports
from .provider import StudioWaveSpeed
from .provider_source import LedgerStudioSource
from .studio import StudioSnapshotSource,VerifiedStudioCeilings,WorkflowPaidSource,PaidReceiptAuthority
from .validation import canonical,digest,approval_digest
from .access import WorkflowBrowserAccess
from .assets import ExistingWorkflowAssets
from .factory import compose_workflow
from .worker import OriginalRequestWorker,StudioProviderFactory
from production_studio_native_context_candidate.factory import StudioContextBundle

POOLS={'owner-wavespeed':{'provider':'wavespeed','unit':'usd_micros','cap':1,'ceiling':10000000}}


class CompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ffmpeg=shutil.which('ffmpeg');cls.ffprobe=shutil.which('ffprobe')
        if not cls.ffmpeg or not cls.ffprobe:raise unittest.SkipTest('Actual ffmpeg/ffprobe required; no media-probe substitute')
        cls.holder=tempfile.TemporaryDirectory(prefix='wf-',dir=ROOT)
        cls.video_path=Path(cls.holder.name)/'result.mp4'
        subprocess.run([cls.ffmpeg,'-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=blue:size=720x1280:rate=5',
            '-t','0.4','-an','-c:v','libx264','-pix_fmt','yuv420p','-threads','1','-y',str(cls.video_path)],check=True,capture_output=True,timeout=20)
        cls.video=cls.video_path.read_bytes();cls.ffprobe_hash=hashlib.sha256(Path(cls.ffprobe).read_bytes()).hexdigest()
    @classmethod
    def tearDownClass(cls):
        if hasattr(cls,'holder'):cls.holder.cleanup()

    def setUp(self):
        original_temp=tempfile.TemporaryDirectory
        with patch.object(context_fixture.tempfile,'TemporaryDirectory',side_effect=lambda **_:original_temp(prefix='wc-',dir=ROOT)):
            self.native=context_fixture.ContextTests('test_bound_actual_native_playground_draft_rebuilds_and_never_writes_native_manual_cache_fields');self.native.setUp()
        self.addCleanup(self.native.tearDown)
        self.root,self.lock=self.native.root,self.native.lock
        self.native.auth.scopes|={'generation.vault.read'}
        self.native.auth.profile['scopes']=sorted(self.native.auth.scopes)
        self.native.auth.update('UPDATE grants SET scope=?',(' '.join(sorted(self.native.auth.scopes)),))
        self.access=WorkflowBrowserAccess(self.native.auth.config,self.native.auth.sso,self.native.auth.grants,
            self.native.auth.sources,approved_clients=('fixture-client',),enabled=True)
        self.native.access=self.access;self.native.resolve.access=self.access
        self.native.port.access=self.access;self.native.capture.access=self.access
        self.admission=self.native.store.admission
        self.native.planner.store.admission=self.admission
        self.native.port.admission=self.admission
        self.studio_result=self.native.created();self.sid=self.studio_result['studio_plan_id']
        brief='Create the exact saved native Studio motion study'
        task={'task_id':'synthetic-task','task_revision':digest('task-revision'),'canonical_task_key':'marketing:main:manual-task',
              'source_lineage_digest':digest('source-lineage'),'brief':{'text':brief,'digest':digest(brief)},'task':{'id':'synthetic-task','owner':'ceo'}}
        self.native.owned.update(task=task,queue_items=[{'queue_id':'queue-owned','item':{'id':'queue-owned'},'ec':{},'assets':[]}])
        self.review_path=self.root/'reviews.sqlite';self.inspect_path=self.root/'inspections.sqlite'
        for path,schema in [(self.review_path,REVIEW_SCHEMA),(self.inspect_path,INSPECTION_SCHEMA)]:
            with closing(sqlite3.connect(path)) as db:db.executescript(schema)
        self.session=Session(self.video)
        ceilings={'schema':'studio-exact-cost-ceilings.v1','owner':{'tenant':'main','subject':'main.v'},'studio_plan_id':self.sid,
            'plan_digest':self.studio_result['plan_digest'],'expires_at':int(time.time())+1800,'jobs':[
                {'key':j['key'],'job_digest':j['job_digest'],'model_id':j['model_id'],'pool':'owner-wavespeed','unit':'usd_micros',
                 'max_cost':100000,'pricing_evidence_reference':'synthetic-reviewed-ceiling'} for j in self.studio_result['plan']['jobs']]}
        ceiling_path=self.root/'ceilings.json';ceiling_path.write_text(canonical(ceilings))
        (self.root/'assets').mkdir();self.assets=ExistingWorkflowAssets(self.root/'assets')
        FixtureProvisioner(self.root/'batch.sqlite',self.assets,None,POOLS).configure_wallet_offline('main','main.v','usd_micros',10000000)
        self.native_originals=NativeOriginals(self.native)
        self.native.sources.originals=self.native_originals;self.native.planner.originals=self.native_originals
        self.source=StudioSnapshotSource(self.access,self.native.bound,self.native,self.native.sources,self.native_originals,
            VerifiedStudioCeilings(ceiling_path,hashlib.sha256(ceiling_path.read_bytes()).hexdigest()),POOLS,self.admission,enabled=True)
        self.authority=WorkflowAuthority(self.access,self.source,None,None,POOLS,enabled=True)
        self.engine=WorkflowEngine(self.root/'batch.sqlite',self.assets,self.authority,POOLS,enabled=True)
        class Base:
            tools={};instructions='Existing base'
            def list(s,p):return []
            def call_result(s,p,name,args):raise AssertionError('No base operation in workflow fixture')
        before={path:path.read_bytes() for path in (self.review_path,self.inspect_path,self.root/'batch.sqlite',self.native.auth.native,self.native.auth.grants)}
        self.bundle=compose_workflow(Base(),access=self.access,engine=self.engine,native_originals=self.native_originals,
            admission=self.admission,review_database=self.review_path,inspection_database=self.inspect_path,
            source_guard=self.native.pins,public_origin='https://example.test',ffprobe_binary=self.ffprobe,
            ffprobe_sha256=self.ffprobe_hash,studio_bundle=StudioContextBundle(self.native.bound,self.native.sources,
                self.native.capture,self.native_originals,self.native.port),enabled=True)
        self.assertEqual(before,{path:path.read_bytes() for path in before})
        self.outputs,self.originals,self.accepted=self.bundle.outputs,self.bundle.originals,self.bundle.accepted
        self.inspections=self.bundle.services.inspections;self.probe=self.inspections.probe
        self.projector,self.store=self.bundle.projector,self.bundle.review_store
        self.reviews,self.paid=self.bundle.services.reviews,self.bundle.services.paid

    @contextmanager
    def bound(self):
        # Each synthetic HTTP request has a fresh signed access token for the
        # SAME existing grant/client/session/scopes. Never extend a held request
        # or its browser approval/quote TTL to make a slow fixture pass.
        now=int(time.time())
        with self.access.bind(self.native.auth.token(iat=now,exp=now+300)) as p:yield p
    def batch_principal(self,p):
        g=self.access.for_principal(p)
        return Principal(p.tenant,p.subject,p.scopes,True,g.actor or g.subject,g.client_id)
    def approve(self,service,prepared):
        cookie='holeai_session='+self.native.auth.cookie
        page=service.browser_review(prepared['review_id'],cookie)
        return service.browser_decide(prepared['review_id'],cookie,{**page['form'],'decision':'approve'})

    def test_actual_native_studio_signed_browser_paid_ledger_probe_qa_release_flow(self):
        with self.bound() as p:
            bp=self.batch_principal(p)
            with self.assertRaisesRegex(Exception,'browser_receipt_missing'):self.source.snapshot(bp,self.sid)
            creative=self.reviews.prepare(bp,'accept_workflow_plan',{'studio_plan_id':self.sid},'creative')
        self.approve(self.reviews,creative)
        with self.bound() as p:
            bp=self.batch_principal(p)
            snapshot=self.authority.snapshot(bp,self.sid)
            self.assertEqual(snapshot['jobs'][0]['stage'],'native_studio_video')
            self.engine.resolve_asset(bp,'video')
            plan=self.engine.plan(bp,self.sid,'Native owned Studio fixture','create-batch')
            provider_factory=StudioProviderFactory(self.session,self.source,Uploads(),operator_hosts=('cdn.example.test',),
                enabled=True,credential_reuse_enabled=True,resolver=Resolver(),connector=Connector(self.video))
            worker=OriginalRequestWorker(self.access,self.engine,{'wavespeed':provider_factory},
                check_sources=self.native.pins,enabled=True)
            key=snapshot['jobs'][0]['key']
            paid=self.paid.prepare(bp,'paid_batch',{'batch_id':plan['batch_id'],'expected_revision':1,'job_keys':[key]},'paid')
        self.approve(self.paid,paid)
        with self.bound() as p:
            bp=self.batch_principal(p)
            submitted=self.engine.submit(bp,plan['batch_id'],plan['plan_digest'],[key],1,'same-exact-submit')
            self.assertEqual(self.engine.submit(bp,plan['batch_id'],plan['plan_digest'],[key],1,'same-exact-submit'),submitted)
            dispatched=worker.dispatch_one(self.native.auth.token(iat=int(time.time()),exp=int(time.time())+300),plan['batch_id'])
            self.assertEqual(dispatched['state'],'submitted')
            self.assertEqual({type(v).__name__ for v in self.engine.providers.values()},{'InstalledPrivateWorker'})
            self.assertEqual(self.session.paid,1)
            observed=worker.observe_one(self.native.auth.token(iat=int(time.time()),exp=int(time.time())+300),dispatched['job_id'])
            self.assertEqual(observed['state'],'result_ready')
            collected=worker.collect_one(self.native.auth.token(iat=int(time.time()),exp=int(time.time())+300),dispatched['job_id'])
            sha=collected['assets'][0]['sha256']
            self.assertEqual(sha,hashlib.sha256(self.video).hexdigest())
            source,_,job=self.inspections.job_source(bp,dispatched['job_id'])
            self.assertEqual((source['probe']['width'],source['probe']['height'],source['probe']['duration_ms']),(720,1280,400))
            with self.assertRaisesRegex(Exception,'accepted_intermediate'):self.accepted.open_original(bp,'output_'+job['id'])
            observations={'checks':{k:{'status':'pass','observation':'Synthetic fixture inspection accepted only by browser',
                'evidence_refs':['timecode@0-0.4']} for k in source['request']['required_qa_locks']},'notes':'Test fixture; no real visual judgment claimed'}
            draft=self.inspections.draft(bp,job['id'],job['revision'],observations,0,'draft-observations')
            self.assertFalse(draft['human_accepted'])
            target={'batch_id':plan['batch_id'],'job_id':job['id'],'asset_sha256':sha}
            qa=self.reviews.prepare(bp,'workflow_output_qa',target,'qa')
        qa_decision=self.approve(self.reviews,qa)
        with self.bound() as p:
            bp=self.batch_principal(p)
            with self.engine._read() as db:job=self.engine._job(db,bp,dispatched['job_id'])
            accepted=self.engine.record_qa(bp,job['id'],qa_decision['reference'],job['revision'],'record-qa')
            self.assertEqual(accepted['state'],'qa_pass')
            handle=self.accepted.open_original(bp,'output_'+job['id'])
            self.assertEqual(handle.receipt['schema'],'trusted-batch-output-original.v1');self.assertEqual(b''.join(handle.chunks()),self.video)
            release=self.reviews.prepare(bp,'workflow_release',{'batch_id':plan['batch_id']},'release')
        released=self.approve(self.reviews,release)
        with self.bound() as p:
            bp=self.batch_principal(p)
            with self.engine._read() as db:batch=self.engine._batch(db,bp,plan['batch_id'])
            result=self.engine.release(bp,plan['batch_id'],released['reference'],batch['revision'],'release-record')
            self.assertEqual(result['state'],'released');self.assertFalse(result['published'])
            self.assertEqual(self.session.paid,1)
            self.assertEqual(self.engine.results(bp,plan['batch_id'])['jobs'][0]['assets'][0]['sha256'],sha)


class NativeOriginals:
    def __init__(self,fixture):self.fixture=fixture
    def open_original(self,p,asset_id):
        f=self.fixture;receipt=f.describe(p,asset_id)
        class Handle:
            closed=False
            def __init__(self):self.receipt=receipt
            def chunks(self):yield f.originals[asset_id]
            def close(self):self.closed=True
        return Handle()
    def asset(self,p,asset_id):return self.fixture.asset(p,asset_id)
    def describe(self,p,asset_id):return self.fixture.describe(p,asset_id)


class Uploads:
    def receipt(self,p,asset_id,sha):return {'url':'https://cdn.example.test/input.mp4','native_asset_id':asset_id,'sha256':sha}
class Resolver:
    def resolve(self,host,deadline):return [Endpoint(socket.AF_INET,'8.8.8.8')]
class Connector:
    def __init__(self,data):self.data=data
    def open(self,destination,endpoint,deadline,limits):
        class Response:
            status=200
            headers=[('Content-Type','video/mp4'),('Content-Length',str(len(self.data)))]
            def __init__(r):r.stream=io.BytesIO(self.data)
            def read(r,size):return r.stream.read(size)
            def close(r):r.stream.close()
        return Response()
class Session:
    def __init__(self,video):self.paid=0;self.video=video
    def call(self,name,args,timeout):
        if name=='get_model_schema':return {'model_id':args['model'],'required':['video','duration'],
            'properties':{'video':{'type':'string'},'duration':{'type':'integer','minimum':1,'maximum':10}}}
        if name=='get_price':return {'model_id':args['model'],'currency':'USD','price':'.05','estimate':True,'at_base_price':False,'unpriced_inputs':[]}
        if name=='run_model':
            if args['wait_seconds']!=0:raise AssertionError('No blocking provider call')
            self.paid+=1;return {'id':'synthetic-provider-task','status':'created','model':args['model']}
        if name=='get_prediction':return {'id':args['id'],'model':'fixture/video','status':'completed','outputs':['https://cdn.example.test/result.mp4']}
        raise AssertionError('Unexpected provider operation')

if __name__=='__main__':unittest.main(verbosity=2)
