"""Real signed/SSO/original-grant browser decisions; synthetic master/media only."""
from contextlib import closing,contextmanager
from dataclasses import replace
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import urlencode

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'full_shared_patch/connector'))
from production_access_candidate.test_access import Fixture
from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_approval_candidate.contracts import ApprovalError
from production_approval_candidate.http_component import Request,PREFIX
from production_workflow_gateway_candidate.originals import LedgerOriginals
from .contracts import WorkflowError
from .fixtures import P,VIDEO,engine_fixture
from . import test_workflow as workflow_fixture
from .source import HERE
from .local_rv import RVStore,LocalRVWorker,SCHEMA
from .rv_review import RVDraftStore,DRAFT_SCHEMA,RVAccess,RVDrafts,RVReviewSource,RVReviewService,RVReviewHTTP,RVPlanSource,PURPOSE,PREVIEW_PREFIX
from .rv_originals import RVReviewPreviewHTTP,RVOriginals
from .rv_pack import RVPackExports,PACK_SCHEMA
from generation_candidate.batch_mcp.validation import canonical


class Form(HTMLParser):
    def __init__(self):super().__init__();self.fields={}
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if t=='input':self.fields[a['name']]=a['value']


class RVReviewTests(unittest.TestCase):
    def setUp(self):
        parent=HERE/'test_tmp';parent.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=parent);self.root=Path(self.tmp.name)
        self.app,self.auth,self.facts,self.quotes,self.transport,self.provider,self.connector=engine_fixture(self.root)
        self.plan,self.jid,self.master_review,self.master_qa=workflow_fixture.WorkflowTests.accepted_master(self)
        authdir=self.root/'auth';authdir.mkdir();self.identity=Fixture(authdir)
        self.native=BrowserBoundOwnerAccess(self.identity.config,self.identity.sso,self.identity.grants,self.identity.sources,approved_clients=('fixture-client',),enabled=True)
        self.access=RVAccess(GrantBoundSessionAccess(self.native,ExistingClients(self.native),self.native))
        self.lock=threading.RLock() # synthetic lock; no false Linux flock claim
        database=self.root/'rv-review.sqlite'
        with closing(sqlite3.connect(database)) as db:db.executescript(DRAFT_SCHEMA+PACK_SCHEMA);db.commit()
        self.store=RVDraftStore(database,admission=lambda:self.lock)
        self.outputs=LedgerOriginals(self.app,lambda p,scopes:self.native.resolve(p,scopes),enabled=True)
        self.drafts=RVDrafts(self.store,self.app,self.access,self.master_qa.reviews,self.outputs,self.provider.compiler.sources,enabled=True)
        self.source=RVReviewSource(self.drafts,self.native)
        self.reviews=RVReviewService(self.store,self.access,self.source,native_access=self.native,enabled=True)
        self.http=RVReviewHTTP(self.reviews,public_origin='https://example.test',enabled=True)
        self.preview=RVReviewPreviewHTTP(self.reviews,self.outputs,public_origin='https://example.test',enabled=True)
        rvdb=self.root/'rv.sqlite';rvroot=self.root/'local-rv';rvroot.mkdir()
        with closing(sqlite3.connect(rvdb)) as db:db.executescript(SCHEMA);db.commit()
        self.rvs=RVStore(rvdb,rvroot,admission=lambda:self.lock)
        outer=self
        class FFmpeg:
            def __init__(self):self.calls=[]
            def run(s,argv,*,cwd,output):s.calls.append(argv);output.write_bytes(VIDEO+b'\x00local-render-'+output.stem.encode())
        self.ffmpeg=FFmpeg()
        self.plans=RVPlanSource(self.reviews)
        self.worker=LocalRVWorker(self.app,self.provider.compiler.sources,self.plans,self.rvs,self.ffmpeg,enabled=True,fixture_transport=True)
        self.originals=RVOriginals(self.worker,enabled=True)
        class Probe:
            def inspect(s,p,ref):
                # Technical observation fixture, not a real codec decode/QA.
                outer.app.assets.verify(p.tenant,p.subject,ref['sha256'])
                return {'asset_sha256':ref['sha256'],'width':720,'height':1280,'duration_ms':8000,'probe_reference':'fixture-probe-'+ref['sha256']}
        self.exports=RVPackExports(self.worker,self.drafts,self.originals,Probe(),enabled=True)
    def tearDown(self):self.tmp.cleanup()
    def bound(self,fn):
        with self.native.bind(self.identity.authorization) as raw:
            access=GrantBoundSessionAccess(self.native,ExistingClients(self.native),self.native).for_principal(raw,'bind_task_plan')
            return fn(self.native.principal(access))
    def draft(self,rid='rv-cues',expected=0,cues=None):
        with self.app._read() as db:row=self.app._job(db,P,self.jid)
        args={'batch_id':self.plan['batch_id'],'master_job_id':self.jid,'expected_job_revision':row['revision'],'expected_draft_revision':expected,
              'cues':cues or [{'start':0.1,'end':1.5,'text':'Exact spoken fixture line'}],'request_id':rid}
        return self.bound(lambda p:self.drafts.create(p,args))
    def prepare(self,draft,rid='rv-review'):
        return self.bound(lambda p:self.reviews.prepare(p,PURPOSE,{'rv_draft_id':draft['rv_draft_id']},rid))
    def request(self,component,path,method='GET',form=None,**changes):
        body=urlencode(form).encode() if form is not None else b''
        headers={'Host':'example.test','Cookie':'holeai_session='+self.identity.cookie}
        if method=='POST':headers.update({'Origin':'https://example.test','Content-Type':'application/x-www-form-urlencoded','Content-Length':str(len(body))})
        headers.update(changes)
        return component.handle(Request(method,path,tuple(headers.items()),body))
    def form(self,review):
        page=self.request(self.http,PREFIX+review['review_id']);self.assertEqual(page.status,200,page.body)
        parsed=Form();parsed.feed(page.body.decode());return parsed.fields,page
    def accept(self,review):
        form,page=self.form(review)
        result=self.request(self.http,PREFIX+review['review_id'],'POST',{**form,'decision':'approve'});self.assertEqual(result.status,200,result.body)
        return form,page
    def render(self,draft):
        plan=self.bound(lambda p:self.plans.for_draft(p,draft['rv_draft_id']))
        return self.bound(lambda p:self.worker.render(p,plan.reference))

    def test_closed_cues_saved_draft_is_not_edit_or_human_proof(self):
        draft=self.draft();self.assertFalse(draft['accepted']);self.assertFalse(self.ffmpeg.calls)
        self.assertEqual(self.draft(),draft)
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.plans.for_draft(p,draft['rv_draft_id']))
        with self.assertRaises(WorkflowError):self.draft('bad',1,[{'start':0,'end':1,'text':'{\\p1}inline control'}])
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.reviews.prepare(p,PURPOSE,{'rv_draft_id':draft['rv_draft_id'],'approved':True},'bad-review'))

    def test_separate_actual_browser_approval_then_three_local_edits_no_paid_call(self):
        from .tools import RVRegistration
        draft=self.draft();adapter=RVRegistration(self.drafts,self.reviews,self.plans,self.worker,self.exports,enabled=True)
        def call(name,args):
            reply=self.bound(lambda p:adapter.call_mcp(p,name,args))
            self.assertFalse(reply['isError'],reply);self.assertIn('server_time',reply['structuredContent'])
            return reply['structuredContent']['result']
        review=call('local_rv_review_prepare',{'rv_draft_id':draft['rv_draft_id'],'request_id':'rv-through-fixed-tool'})
        self.assertTrue(review['human_decision_required']);self.assertFalse(self.ffmpeg.calls)
        self.accept(review)
        result=call('local_rv_render',{'rv_draft_id':draft['rv_draft_id']})
        self.assertEqual((result['state'],len(result['variants']),len(self.ffmpeg.calls)),('rendered',3,3))
        self.assertEqual(call('local_rv_render',{'rv_draft_id':draft['rv_draft_id']}),result);self.assertEqual(len(self.ffmpeg.calls),3)
        self.assertEqual(call('local_rv_status',{'run_id':result['run_id']}),result)
        self.assertEqual(len(self.transport.calls),1) # only synthetic master
        self.assertFalse(result['published']);self.assertTrue(all(r['qa_status']=='UNSCORED' for r in result['variants']))
        for item in result['variants']:
            asset='rvoutput_'+result['run_id']+'_'+item['label']
            def read(p):
                h=self.originals.open_original(p,asset)
                try:return h.receipt,b''.join(h.chunks())
                finally:h.close()
            receipt,data=self.bound(read)
            self.assertEqual(receipt['sha256'],hashlib.sha256(data).hexdigest());self.assertEqual(receipt['provenance'],'recorded_local_rv_output')
            self.assertIs(receipt['upload_authorized'],False)

    def test_master_preview_is_read_only_bound_to_cookie_original_grant_and_hash(self):
        draft=self.draft();review=self.prepare(draft)
        path=PREVIEW_PREFIX+review['review_id']+'/'+self.master_review.asset_sha256
        with self.store.read() as db:before=db.execute('SELECT COUNT(*) FROM audit').fetchone()[0]
        response=self.request(self.preview,path);self.assertEqual(response.status,200);self.assertEqual(b''.join(response.body),VIDEO)
        head=self.request(self.preview,path,'HEAD');self.assertEqual(head.status,200);self.assertEqual(tuple(head.body),())
        for byte_range in ['bytes=0-','bytes=0-7','bytes=-8']:
            ranged=self.request(self.preview,path,Range=byte_range)
            self.assertEqual(ranged.status,200);self.assertEqual(b''.join(ranged.body),VIDEO)
            self.assertEqual(dict(ranged.headers)['Accept-Ranges'],'none')
        self.assertEqual(self.request(self.preview,path,Range='bytes=0-1,4-5').status,400)
        with self.store.read() as db:after=db.execute('SELECT COUNT(*) FROM audit').fetchone()[0];decisions=db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0]
        self.assertEqual((before,decisions),(after,0))
        self.assertEqual(self.request(self.preview,path,Origin='https://foreign.test').status,403)
        self.assertEqual(self.request(self.preview,path,Cookie='holeai_session=wrong').status,403)

    def test_csrf_null_foreign_origin_and_wrong_session_never_authorise_edit(self):
        draft=self.draft();review=self.prepare(draft);form,_=self.form(review)
        for changes in [{'Origin':'null'},{'Origin':'https://foreign.test'},{'Cookie':'holeai_session=wrong'}]:
            self.assertEqual(self.request(self.http,PREFIX+review['review_id'],'POST',{**form,'decision':'approve'},**changes).status,403)
        self.assertEqual(self.request(self.http,PREFIX+review['review_id'],'POST',{**form,'csrf':'x'*43,'decision':'approve'}).status,403)
        self.assertFalse(self.ffmpeg.calls)
        with self.assertRaises(ApprovalError):self.render(draft)

    def test_escaped_cue_text_and_exact_treatments_displayed(self):
        draft=self.draft(cues=[{'start':0,'end':1,'text':'<script>alert(1)</script>'}]);review=self.prepare(draft);_,page=self.form(review)
        self.assertNotIn(b'<script>',page.body);self.assertIn(b'&lt;script&gt;',page.body)
        for word in [b'spoken_captions_control',b'opening_spoken_line_emphasis',b'restrained_center_crop']:
            self.assertIn(word,page.body)
        self.assertIn(b'<video',page.body)

    def test_replayed_decision_revocation_and_original_grant_replacement(self):
        draft=self.draft();review=self.prepare(draft);form,_=self.accept(review)
        again=self.request(self.http,PREFIX+review['review_id'],'POST',{**form,'decision':'approve'});self.assertEqual(again.status,200)
        self.bound(lambda p:self.reviews.revoke(p,review['review_id']))
        with self.assertRaises(ApprovalError):self.render(draft)
        self.assertFalse(self.ffmpeg.calls)

    def test_parallel_grant_and_master_source_change_fail_closed(self):
        draft=self.draft();review=self.prepare(draft);self.accept(review)
        self.identity.update('INSERT INTO grants SELECT ?,subject,binding,client_id,resource,scope,expires+1,0 FROM grants',('parallel',))
        self.identity.update("UPDATE grants SET revoked=1 WHERE id='grant-fixture'")
        self.assertEqual(self.request(self.http,PREFIX+review['review_id']).status,403)
        with self.assertRaises(Exception):self.render(draft)
        self.assertFalse(self.ffmpeg.calls)

    def test_new_cue_revision_supersedes_old_browser_edit_receipt(self):
        first=self.draft();review=self.prepare(first);self.accept(review)
        second=self.draft('new-cues',1,[{'start':0.1,'end':2,'text':'Explicit revised spoken cue'}])
        self.assertEqual(second['revision'],2)
        with self.assertRaises(Exception):self.render(first)
        with self.assertRaises(Exception):self.render(second)
        self.assertFalse(self.ffmpeg.calls)

    def test_stale_saved_status_checks_are_read_only_even_for_valid_changed_review_view(self):
        draft=self.draft();review=self.prepare(draft);self.accept(review);run=self.render(draft)
        before_guard=self.source.guard
        @contextmanager
        def changed_view(*args,**kwargs):
            with before_guard(*args,**kwargs) as package:
                view=json.loads(package.view_json);view['native_plan']['changed_source_display']=True
                yield replace(package,view_json=canonical(view))
        self.source.guard=changed_view
        with self.store.read() as db:
            before=tuple(db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in ['audit','revocations','decisions','challenges'])
        with self.assertRaisesRegex(ApprovalError,'review_source_changed'):
            self.bound(lambda p:self.worker.status(p,run['run_id']))
        with self.store.read() as db:
            after=tuple(db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0] for name in ['audit','revocations','decisions','challenges'])
        self.assertEqual(before,after);self.assertEqual(len(self.ffmpeg.calls),3)

    def test_pack_requires_all_probes_and_native_observation_evidence_before_final_review(self):
        draft=self.draft();review=self.prepare(draft);self.accept(review);result=self.render(draft)
        with self.assertRaises(WorkflowError):self.bound(lambda p:self.exports.current_for_batch(p,self.plan['batch_id']))
        inspection={'production_route':{'method':'wan_first_frame'},'intent':'direct_copy','needs_captions':True}
        locks=self.provider.compiler.sources.get('core/production_qa.py','required_checks')(inspection)
        checks={label:{key:{'status':'PASS','observation':'Synthetic draft observation; requires browser final review','evidence_refs':['timecode@0-8']} for key in locks} for label in 'ABC'}
        saved=self.bound(lambda p:self.exports.create_inspection_draft(p,{'batch_id':self.plan['batch_id'],'run_id':result['run_id'],'expected_draft_revision':0,'checks':checks,'request_id':'pack-observations'}))
        self.assertFalse(saved['accepted']);self.assertFalse(saved['export_verified'])
        pack=self.bound(lambda p:self.exports.current_for_batch(p,self.plan['batch_id']))
        self.assertTrue(pack['complete']);self.assertEqual(len(pack['originals']),3);self.assertFalse(pack['export_verified']);self.assertTrue(pack['human_pack_review_required'])
        checks['B']['caption_safe_area']['evidence_refs']=[]
        self.bound(lambda p:self.exports.create_inspection_draft(p,{'batch_id':self.plan['batch_id'],'run_id':result['run_id'],'expected_draft_revision':1,'checks':checks,'request_id':'incomplete-observations'}))
        self.assertFalse(self.bound(lambda p:self.exports.current_for_batch(p,self.plan['batch_id']))['complete'])


if __name__=='__main__':unittest.main()
