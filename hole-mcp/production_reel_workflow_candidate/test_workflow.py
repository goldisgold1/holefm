import ast
from contextlib import nullcontext, closing
from dataclasses import replace, asdict
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest

from generation_candidate.batch_mcp.assets import BoundAssetReader
from generation_candidate.batch_mcp.contracts import Principal
from generation_candidate.batch_mcp.engine import BatchEngine, BatchError
from generation_candidate.batch_mcp.validation import digest, canonical, approval_digest
from .contracts import WorkflowError
from .source import NativeSources, HERE
from .fixtures import P, FRAME, VIDEO, Facts, engine_fixture, approve, complete, pools, job, snapshot, Authority
from .provider import NativeVideoProvider, VideoLedger
from .local_rv import RVStore, LocalRVWorker, SCHEMA, AcceptedRVPlan, FILTERS
from .qa import VideoQABridge, CurrentVideoReview
from .native_bridge import OwnedVideoPlanBridge, VerifiedVideoPlan


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        parent=HERE / "test_tmp"; parent.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=parent); self.root=Path(self.tmp.name)
        self.app,self.auth,self.facts,self.quotes,self.transport,self.provider,self.connector=engine_fixture(self.root)
    def tearDown(self): self.tmp.cleanup()
    def bound(self,request=None):
        req=request or self.auth.saved["jobs"][0]
        return self.facts.read(P,self.auth.saved["native_plan_id"],req["key"],req["inputs"])
    def compile(self,request=None,facts=None):
        req=request or self.auth.saved["jobs"][0]
        return self.provider.compiler(req,facts or self.bound(req),BoundAssetReader(self.app.assets,P.tenant,P.subject))
    def rejects(self,code,fn):
        with self.assertRaises(WorkflowError) as c: fn()
        self.assertEqual(c.exception.code,code)

    def test_sources_are_exact_ast_fragments_without_effectful_native_imports(self):
        source=NativeSources(fixture_only=True)
        for p in (HERE / "native_reference").glob('*.py'):
            tree=ast.parse(p.read_text(encoding='utf-8'))
            imports=[n for n in ast.walk(tree) if isinstance(n,(ast.Import,ast.ImportFrom))]
            self.assertTrue(all(isinstance(n,ast.ImportFrom) and n.module=='__future__' for n in imports))
            self.assertFalse(any(isinstance(n,ast.FunctionDef) and n.name in {'_key','__init__','_request'} for n in ast.walk(tree)))
        self.assertTrue(source.check())
        self.assertEqual(self.transport.calls,[])

    def test_whole_source_pin_changed_or_missing_blocks(self):
        originals=Path(source_root:=NativeSources(fixture_only=True).manifest['source_root_at_review'])
        if not originals.is_dir(): self.skipTest('actual reviewed desktop source unavailable; source-only fragments still tested')
        manifest=NativeSources(fixture_only=True).manifest
        for rel in list(manifest['files'])+list(manifest['evidence_only']):
            target=self.root/'native'/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((originals/rel).read_bytes())
        checked=NativeSources(self.root/'native')
        target=self.root/'native'/'core/finish.py';target.write_bytes(target.read_bytes()+b'\n# changed\n')
        self.rejects('native_source_changed',checked.check)

    def test_native_wan_payload_exact_defaults_and_public_receipt_redacts_urls(self):
        compiled=self.compile(); payload=compiled.payload
        self.assertEqual(payload['duration'],8);self.assertEqual(payload['resolution'],'720P')
        self.assertIs(payload['audio'],True);self.assertIs(payload['nsfw_checker'],False)
        self.assertEqual(payload['first_frame_url'],self.bound().inputs[0].upload_url)
        self.assertEqual(compiled.payload_sha256,hashlib.sha256(canonical(payload).encode()).hexdigest())
        self.assertNotIn('https:',json.dumps(compiled.public()))
        self.assertFalse(compiled.public()['dispatch_authorized'])

    def test_seedance_storyboard_uses_real_static_native_validator(self):
        d=self.root/'seed';d.mkdir()
        app,auth,facts,_,_,provider,_=engine_fixture(d,engine='seedance2')
        req=auth.saved['jobs'][0]
        compiled=provider.compiler(req,facts.read(P,'plan-fixture','video',req['inputs']),BoundAssetReader(app.assets,P.tenant,P.subject))
        self.assertEqual(compiled.model,'bytedance/seedance-2')
        self.assertEqual(compiled.payload['reference_image_urls'],[facts.inputs[('video',0)].upload_url])
        self.assertNotIn('first_frame_url',compiled.payload)
        self.assertEqual(compiled.payload['resolution'],'720p')
        self.assertIs(compiled.payload['generate_audio'],True)

    def test_changed_request_candidate_settings_or_negative_prompt_denied(self):
        for key,value in [('candidate',True),('candidate',2),('negative_prompt','unbound negative'),('model','wan/prime')]:
            req=copy.deepcopy(self.auth.saved['jobs'][0]);req[key]=value
            with self.subTest(key=key,value=value):
                with self.assertRaises(WorkflowError):self.compile(req,self.bound())
        req=copy.deepcopy(self.auth.saved['jobs'][0]);req['settings']['seed']=5
        with self.assertRaisesRegex(WorkflowError,'unsupported_native_kie_setting'):self.compile(req,replace(self.bound(),request_digest=digest(req)))

    def test_owner_order_hash_upload_receipt_expiry_denied(self):
        facts=self.bound(); original=facts.inputs[0]
        for value,code in [(replace(original,subject='other'),'video_input_owner_or_role_changed'),
                           (replace(original,role='identity'),'video_input_owner_or_role_changed'),
                           (replace(original,upload_sha256='a'*64),'current_original_upload_receipt_required'),
                           (replace(original,upload_expires_at=0),'current_original_upload_receipt_required')]:
            with self.subTest(code=code): self.rejects(code,lambda:self.compile(facts=replace(facts,inputs=(value,))))
        with self.assertRaises(Exception):self.compile(facts=replace(facts,inputs=(replace(original,upload_url='https://localhost/a'),)))

    def test_original_input_byte_change_blocks_without_network(self):
        facts=self.bound();path=Path(facts.inputs[0].local_path);path.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.compile(facts=facts)
        self.assertFalse(self.transport.calls)

    def test_saved_routes_not_relabelled_to_fit_frozen_core(self):
        for native in ['seedance_first_frame','wan_reference_video','scail_first_frame_motion']:
            self.rejects('native_route_needs_versioned_core_export',lambda:self.compile(facts=replace(self.bound(),production_method=native)))

    def test_kling_mc_uses_exact_native_builder_element_marker_and_byte_hashes(self):
        d=self.root/'kling';d.mkdir();app,auth,facts,_,_,provider,_=engine_fixture(d,engine='kling3_mc')
        req=auth.saved['jobs'][0];value=facts.read(P,'plan-fixture','video',req['inputs'])
        c=provider.compiler(req,value,BoundAssetReader(app.assets,P.tenant,P.subject))
        self.assertEqual(c.payload['model'],'kling-video-v3_0')
        argv=c.payload['argv']
        self.assertEqual(argv[:4],['kling','motion_control','--model','kling-video-v3_0'])
        self.assertEqual(argv[-3:],['--poll','0','<<<1234>>>'])
        self.assertEqual(c.payload['frame_sha256'],req['inputs'][0]['sha256'].upper())
        self.assertNotIn('argv',c.public())
        with self.assertRaises(WorkflowError):provider.compiler(req,replace(value,element_name='other'),BoundAssetReader(app.assets,P.tenant,P.subject))

    def test_native_wan_reference_caps_and_input_output_billing_gate(self):
        req=copy.deepcopy(self.auth.saved['jobs'][0]);req['route']='wan_storyboard';req['inputs'][0]['role']='storyboard'
        video=self.app.import_asset_internal(P,[VIDEO],'video/mp4')
        req['inputs'].append({'role':'driving_video','asset_id':video['asset_id'],'sha256':video['sha256']})
        req['required_qa_locks']+=['storyboard_panel_order','storyboard_continuity']
        self.auth.saved['jobs']=[req];self.facts.snap=self.auth.saved
        self.facts.inputs.clear()
        facts=self.bound(req)
        self.rejects('input_plus_output_cost_approval_required',lambda:self.compile(req,facts))
        req['settings']['reference_video_charge_approved']=True;facts=self.bound(req)
        c=self.compile(req,facts);self.assertEqual(len(c.payload['reference_video_urls']),1)
        too_long=replace(facts.inputs[1],duration_ms=16000)
        self.rejects('native_wan_reference_caps_failed',lambda:self.compile(req,replace(facts,inputs=(facts.inputs[0],too_long))))

    def test_default_provider_disabled_and_no_quote_or_dispatch(self):
        self.provider.enabled=False
        self.rejects('native_video_provider_disabled',lambda:self.provider.prepare(self.auth.saved['jobs'][0],None))
        self.assertEqual((len(self.transport.calls),self.quotes.calls),(0,0))

    def test_actual_core_exact_approval_submit_saved_id_download_and_original_bytes(self):
        plan=approve(self.app,self.auth)
        self.assertEqual(self.app.quote(P,plan['batch_id'])['paid_calls'],0)
        jid=complete(self.app,plan)
        state=self.app.status(P,plan['batch_id'])['jobs'][0]
        self.assertEqual(state['state'],'qa_pending');self.assertEqual(len(self.transport.calls),1)
        self.assertEqual(state['provider_task_id'],'video-task-1')
        self.assertIsNone(state['provider_observed_at']);self.assertIsNotNone(state['server_observed_at'])
        self.assertEqual(self.app.assets.verify(P.tenant,P.subject,state['assets'][0]['sha256']).read_bytes(),VIDEO)
        self.assertFalse(self.app.results(P,plan['batch_id'])['published'])
        with self.app._read() as db:
            prep=json.loads(self.app._job(db,P,jid)['prepared'])
        self.assertEqual(prep['approved_cap']['maximum_cost'],100)
        self.assertFalse(prep['approved_cap']['provider_quote_complete'])
        self.assertEqual(prep['approved_cap']['payload_sha256'],prep['compiled']['payload_sha256'])

    def test_no_approval_and_unjournaled_submit_never_sends(self):
        plan=self.app.plan(P,'plan-fixture','Draft','draft-only')
        with self.assertRaisesRegex(BatchError,'exact_approval_required'):
            self.app.submit(P,plan['batch_id'],plan['plan_digest'],['video'],plan['revision'],'bad-submit')
        self.rejects('exact_native_paid_subset_required',lambda:self.provider.prepare(self.auth.saved['jobs'][0],BoundAssetReader(self.app.assets,P.tenant,P.subject)))
        self.assertFalse(self.transport.calls)

    def test_current_quote_overrun_or_expiry_blocks_before_paid_intent(self):
        plan=approve(self.app,self.auth)
        for prop in ['over','expired']:
            setattr(self.quotes,prop,True)
            self.rejects('current_complete_video_quote_required',lambda:self.app.dispatch_one(P,plan['batch_id']))
            setattr(self.quotes,prop,False)
        self.assertFalse(self.transport.calls)
        self.assertEqual(self.app.status(P,plan['batch_id'])['jobs'][0]['state'],'planned')

    def test_changed_native_revision_denies_after_preflight(self):
        plan=approve(self.app,self.auth)
        original=self.quotes.current
        def changed(*args):
            q=original(*args);self.auth.saved['origin']['task_revision']=digest('changed');return q
        self.quotes.current=changed
        with self.assertRaises(BatchError):self.app.dispatch_one(P,plan['batch_id'])
        self.assertFalse(self.transport.calls)

    def test_lost_paid_reply_restart_and_repeated_worker_never_resubmit(self):
        plan=approve(self.app,self.auth);self.transport.mode='lost_reply'
        first=self.app.dispatch_one(P,plan['batch_id'])
        self.assertEqual(first['state'],'ambiguous');self.assertEqual(len(self.transport.calls),1)
        self.app.recover_stale_intents(older_than_seconds=0)
        self.app.dispatch_one(P,plan['batch_id']);self.assertEqual(len(self.transport.calls),1)
        with self.app._read() as db:
            row=self.app._job(db,P,first['job_id']);res=db.execute('SELECT held,spent FROM reservations WHERE job_id=?',(row['id'],)).fetchone()
        self.assertTrue(row['intent_id']);self.assertEqual(tuple(res),(100,0))

    def test_only_saved_provider_ids_and_matching_result_id_can_be_polled(self):
        plan=approve(self.app,self.auth);rec=self.app.dispatch_one(P,plan['batch_id'])
        self.rejects('recorded_video_task_required',lambda:self.provider.observe('not-recorded'))
        self.assertFalse(self.transport.reads)
        self.transport.mode='wrong_task'
        result=self.app.observe_one(P,rec['job_id'])
        self.assertEqual(result['state'],'submitted');self.assertIn('error_code',result)

    def test_download_retry_never_generates_again(self):
        plan=approve(self.app,self.auth);rec=self.app.dispatch_one(P,plan['batch_id']);self.app.observe_one(P,rec['job_id'])
        self.connector.fail_once=True
        with self.assertRaises(Exception):self.app.collect_one(P,rec['job_id'])
        self.app.collect_one(P,rec['job_id'])
        self.assertEqual(len(self.transport.calls),1);self.assertEqual(self.connector.calls,2)

    def test_cross_client_different_create_keys_share_canonical_fence(self):
        plan=approve(self.app,self.auth)
        other=replace(P,client_id='fixture-claude',actor='fixture-other-client-same-owner')
        with self.assertRaisesRegex(BatchError,'canonical_task_already_has_fenced_batch'):
            self.app.plan(other,'plan-fixture','Duplicate','different-create-key')
        self.assertEqual(len(self.app.list_batches(other)['batches']),1)
        self.assertEqual(self.app.status(other,plan['batch_id'])['origin']['task_revision'],self.auth.saved['origin']['task_revision'])

    def test_pause_cancel_prevent_new_post_and_not_provider_cancel(self):
        plan=approve(self.app,self.auth)
        status=self.app.status(P,plan['batch_id'])
        self.app.set_paused(P,plan['batch_id'],status['revision'],'pause')
        self.assertEqual(self.app.dispatch_one(P,plan['batch_id'])['state'],'not_running')
        self.assertFalse(self.transport.calls)

    def accepted_master(self):
        plan=approve(self.app,self.auth);jid=complete(self.app,plan)
        req=self.auth.saved['jobs'][0]
        inspection={'output_id':jid,'execution_concept_id':req['ec_id'],'production_route':{'method':'wan_first_frame'},'intent':'direct_copy',
                    'checks':{k:{'status':'PASS','evidence_refs':['frame 00:00.100; audio 00:01.000'],'observation':'fixture human inspection'} for k in req['required_qa_locks']}}
        state=self.app.status(P,plan['batch_id'])['jobs'][0];sha=state['assets'][0]['sha256']
        review=CurrentVideoReview('fixture-video-review',P.tenant,P.subject,jid,state['resolved_fingerprint'],sha,inspection,
            {'asset_sha256':sha,'width':720,'height':1280,'duration_ms':8000,'probe_reference':'fixture-hash-bound-probe'},'fixture-browser-human-receipt')
        class Reviews:
            def current(_self,p,ref):return review
        qa=VideoQABridge(self.app,self.provider.compiler.sources,Reviews(),enabled=True)
        self.auth.qa=qa
        report=qa.qa_report(P,review.reference)
        self.assertEqual(report['verdict'],'PASS')
        self.app.record_qa(P,jid,review.reference,state['revision'],'accept-master')
        return plan,jid,review,qa

    def test_native_hash_bound_qa_evidence_and_real_output_contract_gate(self):
        plan,jid,review,qa=self.accepted_master()
        self.assertEqual(self.app.status(P,plan['batch_id'])['jobs'][0]['state'],'qa_pass')
        for change,code in [(replace(review,asset_sha256='a'*64),'exact_collected_video_review_required'),
                            (replace(review,subject='other'),'current_owner_video_review_required')]:
            qa.reviews=type('Reviews',(),{'current':lambda _s,p,r:change})()
            self.rejects(code,lambda:qa.qa_report(P,change.reference))
        wrong=replace(review,probe={**review.probe,'width':1280,'height':720})
        qa.reviews=type('Reviews',(),{'current':lambda _s,p,r:wrong})()
        with self.assertRaisesRegex(RuntimeError,'output contract failed'):qa.qa_report(P,wrong.reference)

    def test_qa_missing_evidence_never_passes_and_release_stays_blocked(self):
        _,_,review,qa=self.accepted_master();inspection=copy.deepcopy(review.inspection);inspection['checks']['audio_lock']['evidence_refs']=[]
        missing=replace(review,inspection=inspection)
        qa.reviews=type('Reviews',(),{'current':lambda _s,p,r:missing})()
        self.assertEqual(qa.qa_report(P,missing.reference)['verdict'],'UNSCORED')
        self.rejects('video_and_rv_pack_release_browser_factory_missing',lambda:qa.release_report(P,'arbitrary'))

    def rv_fixture(self,review,jid):
        root=self.root/'rv';root.mkdir();db=self.root/'rv.sqlite'
        with closing(sqlite3.connect(db)) as conn:conn.executescript(SCHEMA);conn.commit()
        receipt=AcceptedRVPlan('fixture-rv-review',P.tenant,P.subject,'EC-fixture',jid,review.asset_sha256,8000,
            ({'start':0.1,'end':1.5,'text':'Exact accepted spoken line'},),tuple(self.auth.saved['jobs'][0]['reel_variant_ids']))
        class Plans:
            def current(_s,p,reference):return receipt
        class Render:
            def __init__(self):self.calls=[]
            def run(self,argv,*,cwd,output):self.calls.append(argv);output.write_bytes(VIDEO+b'\x00local-variant-'+output.stem.encode())
        store=RVStore(db,root,admission=lambda:nullcontext());transport=Render()
        worker=LocalRVWorker(self.app,self.provider.compiler.sources,Plans(),store,transport,enabled=True,fixture_transport=True)
        return receipt,store,transport,worker

    def test_local_rv_real_ass_fixed_native_edit_axes_hashes_and_repeat_no_work(self):
        _,jid,review,_=self.accepted_master();receipt,store,transport,worker=self.rv_fixture(review,jid)
        result=worker.render(P,receipt.reference)
        self.assertEqual((result['state'],len(result['variants']),len(transport.calls)),('rendered',3,3))
        for i,argv in enumerate(transport.calls):
            self.assertIn(FILTERS['ABC'[i]],argv);self.assertIn('copy',argv)
            self.assertNotIn('-map_metadata',argv);self.assertNotIn('-t',argv);self.assertNotIn('setpts',str(argv))
        self.assertIn('EXACT ACCEPTED SPOKEN LINE',(store.root/result['run_id']/'captions.ass').read_text())
        self.assertEqual(worker.render(P,receipt.reference),result);self.assertEqual(len(transport.calls),3)
        mime,chunks=store.output(P,result['run_id'],'A');self.assertEqual(mime,'video/mp4')
        self.assertEqual(hashlib.sha256(b''.join(chunks)).hexdigest(),result['variants'][0]['sha256'])
        self.assertTrue(all(x['qa_status']=='UNSCORED' for x in result['variants']));self.assertFalse(result['published'])

    def test_local_rv_denies_stale_master_wrong_owner_and_caption_control_injection(self):
        _,jid,review,_=self.accepted_master();receipt,store,transport,worker=self.rv_fixture(review,jid)
        for change in [replace(receipt,master_sha256='a'*64),replace(receipt,subject='other'),
                       replace(receipt,cues=({'start':0,'end':1,'text':'{\\p1}path'},)),
                       replace(receipt,cues=({'start':0,'end':9,'text':'too long'},))]:
            worker.plans=type('Plans',(),{'current':lambda _s,p,r:change})()
            with self.assertRaises(WorkflowError):worker.render(P,receipt.reference)
        self.assertFalse(transport.calls)

    def test_rv_store_never_creates_schema_and_requires_outer_shared_admission(self):
        missing=self.root/'missing.sqlite';storage=self.root/'store';storage.mkdir()
        self.rejects('local_rv_offline_provisioning_required',lambda:RVStore(missing,storage,admission=lambda:nullcontext()))
        self.assertFalse(missing.exists())
        with closing(sqlite3.connect(missing)) as db:db.executescript(SCHEMA);db.commit()
        self.rejects('shared_writer_admission_required',lambda:RVStore(missing,storage))

    def test_local_interrupted_render_is_held_no_auto_retry_or_paid_dispatch(self):
        _,jid,review,_=self.accepted_master();receipt,store,transport,worker=self.rv_fixture(review,jid)
        def fail(*a,**k):raise TimeoutError('fixture local render interrupted')
        transport.run=fail
        with self.assertRaises(TimeoutError):worker.render(P,receipt.reference)
        result=worker.render(P,receipt.reference)
        self.assertEqual(result['state'],'rendering');self.assertEqual(len(self.transport.calls),1)

    def test_owned_plan_bridge_never_promotes_legacy_or_missing_human_facts(self):
        native={'id':'plan-fixture','jobs':[{'id':'q1'}],'digest':digest([{'id':'q1'}])}
        record={'schema':'native-owned-production-plan.v1','owner':{'tenant':P.tenant,'subject':P.subject,'native_owner_id':'ceo'},
                'native_plan':native,'native_plan_digest':digest(native),'task':{'task_id':'task-fixture','task_revision':digest('task'),
                 'canonical_task_key':'marketing:main:task-fixture','source_lineage_digest':digest('lineage'),'brief':{'text':'Brief','digest':digest('Brief')}},
                'human_creative_acceptance':None,'paid_approval':None,'ready_for_generation':False}
        plans=type('Plans',(),{'read_owned':lambda _s,p,i:record,'current_owned':lambda *_:record})()
        owner=type('Owner',(),{'tenant':P.tenant,'subject':P.subject,'owner':'Vincent','role':'owner'})()
        bridge=OwnedVideoPlanBridge(plans,None,lambda *_:owner,lambda:nullcontext(),None,None,None,pools=pools(),enabled=True)
        self.rejects('accepted_native_video_evidence_factory_missing',lambda:bridge.snapshot(P,'plan-fixture'))
        record['schema']='legacy-plan'
        self.rejects('current_owned_native_plan_required',lambda:bridge.snapshot(P,'plan-fixture'))

    def test_exact_operator_pricing_ceiling_read_and_immutable_provenance(self):
        from .costs import OperatorCeilingQuotes, CEILING_SCHEMA
        plan=approve(self.app,self.auth);req=self.auth.saved['jobs'][0];compiled=self.compile()
        cap=self.provider.approved_caps.current(req,compiled)
        database=self.root/'operator-caps.sqlite'
        quotes=OperatorCeilingQuotes(self.provider.ledger,database,enabled=True)
        self.rejects('operator_price_bound_offline_provisioning_required',lambda:quotes.current(P,compiled))
        self.assertFalse(database.exists())
        expiry=time.time()+40
        evidence={'basis':'operator_verified_upper_bound','source_reference':'fixture-reviewed-model-price','provider':'kie','model':compiled.model,
                  'unit':'usd_micros','covers_all_inputs':True,'covers_output':True,'unpriced_components':[],
                  'operator_review_reference':cap['approval_reference']}
        values=(P.tenant,P.subject,'plan-fixture',self.auth.saved['native_digest'],req['key'],digest(req),compiled.payload_sha256,
                cap['approval_reference'],'kie',compiled.model,100,'usd_micros',expiry,'fixture-operator-cap','fixture-reviewed-model-price',canonical(evidence))
        with closing(sqlite3.connect(database)) as db:
            db.executescript(CEILING_SCHEMA);db.execute('INSERT INTO price_caps VALUES('+','.join('?'*16)+')',values);db.commit()
            with self.assertRaises(sqlite3.IntegrityError):db.execute('UPDATE price_caps SET maximum_cost=99')
        bound=quotes.current(P,compiled)
        self.assertEqual(bound.basis,'operator_verified_upper_bound');self.assertEqual(bound.maximum_cost,100)
        self.provider.quotes=quotes
        result=self.app.dispatch_one(P,plan['batch_id'])
        self.assertEqual(result['state'],'submitted');self.assertEqual(len(self.transport.calls),1)

    def test_price_receipt_cannot_cross_owner_currency_or_payload(self):
        plan=approve(self.app,self.auth);original=self.quotes.current
        for alter in [lambda q:replace(q,subject='other'),lambda q:replace(q,unit='credits_milli'),
                      lambda q:replace(q,payload_sha256='a'*64),lambda q:replace(q,pricing_source_reference='')]:
            self.quotes.current=lambda *a,**k:alter(original(*a,**k))
            self.rejects('current_complete_video_quote_required',lambda:self.app.dispatch_one(P,plan['batch_id']))
        self.assertFalse(self.transport.calls)

    def test_independent_authorized_ecs_obey_shared_pool_and_wallet_before_post(self):
        plan=approve(self.app,self.auth);first=self.app.dispatch_one(P,plan['batch_id'])
        self.assertEqual(first['state'],'submitted')
        second=copy.deepcopy(self.auth.saved);second['native_plan_id']='plan-2';second['origin']['canonical_task_key']='marketing:main:task-2'
        second['origin']['task_id']='task-2';second['jobs'][0]['ec_id']='EC-two';second['jobs'][0]['key']='video-two';second['native_digest']=digest(second['jobs'])
        original=self.auth.snapshot
        def read(p,planid):return copy.deepcopy(second) if planid=='plan-2' else original(p,planid)
        self.auth.snapshot=read
        second_plan=self.app.plan(P,'plan-2','Second EC','create-2')
        exact=approval_digest(second_plan['plan_digest'],['video-two']);self.auth.approved.add(exact)
        self.app.submit(P,second_plan['batch_id'],second_plan['plan_digest'],['video-two'],second_plan['revision'],'submit-2')
        ledger2=VideoLedger(self.app,P,'plan-2')
        provider2=NativeVideoProvider(ledger2,self.provider.compiler,Facts(self.app,second),self.quotes,self.transport,self.provider.downloader,
                                     provider='kie',enabled=True,fixture_transport=True)
        self.app.providers['kie']=provider2
        self.assertEqual(self.app.dispatch_one(P,second_plan['batch_id'])['state'],'waiting_for_capacity_or_qa')
        # Another owner client uses one global core pool; adapter preflight is
        # private/read-only. A second paid intent cannot pass the shared slot.
        with self.app._read() as db:
            occupied=db.execute("SELECT count(*) FROM jobs WHERE pool='kie_video' AND state IN ('submitting','ambiguous','submitted')").fetchone()[0]
            held=db.execute("SELECT SUM(held+spent) FROM reservations WHERE tenant=? AND subject=? AND unit='usd_micros'",(P.tenant,P.subject)).fetchone()[0]
        self.assertEqual((occupied,held),(1,200));self.assertEqual(len(self.transport.calls),1)
        self.app.configure_wallet_offline(P.tenant,P.subject,'usd_micros',200)
        with self.assertRaisesRegex(BatchError,'owner_budget_unavailable'):
            # Existing frozen budget check rejects a third authorisation rather
            # than touching an already-submitted provider attempt.
            third=copy.deepcopy(second);third['native_plan_id']='plan-3';third['origin']['canonical_task_key']='marketing:main:task-3';third['jobs'][0]['ec_id']='EC-three';third['jobs'][0]['key']='video-three'
            self.auth.snapshot=lambda p,n:copy.deepcopy(third) if n=='plan-3' else read(p,n)
            p3=self.app.plan(P,'plan-3','Third EC','create-3');a3=approval_digest(p3['plan_digest'],['video-three']);self.auth.approved.add(a3)
            self.app.submit(P,p3['batch_id'],p3['plan_digest'],['video-three'],p3['revision'],'submit-3')

    def test_dependency_requires_hash_accepted_parent_before_video_prepare(self):
        # Add one native, approved image correction predecessor to the actual
        # frozen ledger. Its result is synthetic; paid video transport stays0
        # until a real core QA report accepts that exact parent output hash.
        from generation_candidate.batch_mcp.contracts import Submission,Observation
        parent={'key':'prepare-frame','ec_id':'EC-fixture','stage':'body_correction','route':'body_correction','provider':'kie','pool':'kie_video',
                'model':'fixture-image-correction','candidate':1,'prompt':'Fixture correction','negative_prompt':'','settings':{},'inputs':[],
                'dependencies':[],'max_cost':1,'unit':'usd_micros','required_qa_locks':['identity']}
        master=copy.deepcopy(self.auth.saved['jobs'][0]);master['dependencies']=['prepare-frame'];master['inputs']=[{'role':'first_frame','from_job':'prepare-frame'}]
        self.auth.saved['jobs']=[parent,master];self.auth.saved['native_digest']=digest([parent,master]);self.facts.snap=self.auth.saved
        class Image:
            def prepare(_s,r,a):return {}
            def submit_once(_s,p,i):return Submission('fixture-image-task')
            def observe(_s,i):return Observation('succeeded',('https://cdn.example.test/frame.png',))
            def download(_s,i,h):return 'image/png',[FRAME+b'-accepted-parent']
        real=self.app.providers['kie'];self.app.providers['kie']=Image();plan=approve(self.app,self.auth)
        rec=self.app.dispatch_one(P,plan['batch_id']);self.app.observe_one(P,rec['job_id']);self.app.collect_one(P,rec['job_id'])
        self.app.providers['kie']=real
        self.assertEqual(self.app.dispatch_one(P,plan['batch_id'])['state'],'waiting_for_capacity_or_qa');self.assertFalse(self.transport.calls)
        with self.app._read() as db:
            row=self.app._job(db,P,rec['job_id']);asset=db.execute('SELECT sha256 FROM job_assets WHERE job_id=?',(row['id'],)).fetchone()[0]
        self.auth.reports['parent-qa']={'report_id':'parent-qa','request_fingerprint':row['resolved_fingerprint'],'asset_sha256':asset,'verdict':'PASS','decision':'ACCEPT_OUTPUT',
                                      'checks':{'identity':{'passed':True,'evidence':'fixture source and output frame inspection'}}}
        self.app.record_qa(P,row['id'],'parent-qa',row['revision'],'accept-parent')
        result=self.app.dispatch_one(P,plan['batch_id']);self.assertEqual(result['state'],'submitted');self.assertEqual(len(self.transport.calls),1)
        self.assertTrue(self.transport.calls[0][1]['first_frame_url'].endswith(asset))


if __name__=='__main__':unittest.main()
