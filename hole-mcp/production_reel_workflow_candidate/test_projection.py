"""Actual projection/receipt bridge over synthetic saved native source records."""
from contextlib import nullcontext
import copy
from dataclasses import replace
import time
import unittest

from generation_candidate.batch_mcp.validation import digest, validate_snapshot
from .fixtures import P, FRAME, pools
from .contracts import WorkflowError
from .source import NativeSources
from .projection import NativeVideoProjection, BrowserVideoEvidence
from .native_bridge import OwnedVideoPlanBridge


def fixture():
    asset={"native_asset_id":"native-first-frame","role":"first_frame","mime":"image/png","bytes":len(FRAME),
           "sha256":__import__('hashlib').sha256(FRAME).hexdigest(),"native_record_digest":digest('native-asset'),
           "location":"private/native-input-original.png","identity":{"fixture":True},"human_accepted":False,"paid_approval":False}
    route={"schema_version":"production-route.v1","engine":"wan3","method":"wan_first_frame","missing_inputs":[],"warnings":[],"route_audit":[],
           "settings":{"provider":"kie","model":"wan-3.0","duration":8,"resolution":"720p","aspect_ratio":"9:16"}}
    item={"id":"q-fixture","execution_concept_id":"EC-fixture","reel_variant_id":"RV-A","intent":"direct_copy","engine_policy":"locked",
          "first_frame":asset['location']}
    saved={**item,"production_route":route,"settings":route['settings'],"generation_prompt":"Exact source-bound approved plan prompt.","negative_prompt":"",
           "source_video":"private/source.mp4","iterative_context":{"test_id":"test-fixture","stage":"account_qualification","execution_concept_id":"EC-fixture","ofm_action":"FINISH_DECLARED_SAMPLE"}}
    native={"id":"plan-fixture","jobs":[saved],"digest":digest([saved]),"status":"awaiting_approval"}
    task={"task_id":"task-fixture","task_revision":digest('task-revision'),"canonical_task_key":"marketing:main:task-fixture",
          "source_lineage_digest":digest('lineage'),"brief":{"text":"Exact bounded production task","digest":digest('Exact bounded production task')}}
    record={"schema":"native-owned-production-plan.v1","owner":{"tenant":P.tenant,"subject":P.subject,"native_owner_id":"ceo"},"task":task,
            "native_plan":native,"native_plan_digest":digest(native),"queue_items":[{"queue_id":item['id'],"item":item,"assets":[asset],
             "ec":{"creative_digest":digest('creative'),"creative_revision":2}}],"human_creative_acceptance":None,"paid_approval":None,"ready_for_generation":False}
    context={"task_revision":task['task_revision'],"canonical_origin":{"canonical_task_key":task['canonical_task_key']},"blockers":[{"code":"native_plan_binding_missing"}],
             "linked_records":{"ids":{"test_id":"test-fixture","profile_id":"account-fixture","ec_ids":["EC-fixture"]}}}
    card={"status":"approved","workspace":{"creative_digest":digest('creative'),"creative_revision":2,
          "test_assignments":[{"test_id":"test-fixture","profile_id":"account-fixture","creative_digest":digest('creative'),"creative_revision":2}]},
          "episode_card":{"hook":"Exact source hook","central_action":"Exact action"},"variants":[{"id":"RV-A"},{"id":"RV-B"},{"id":"RV-C"}]}
    class Plans:
        def current_owned(self,p,n):return copy.deepcopy(record)
        read_owned=current_owned
    class Sources:
        def test(self,p,n):return {'test':{'profile_id':'account-fixture'},'evaluation':{'stage':'account_qualification','gate_status':'WAIT','next_action':'FINISH_DECLARED_SAMPLE','missing':['reels 0/9']}}
        def card(self,p,n):return copy.deepcopy(card)
        def creative_digest(self,c):return c['workspace']['creative_digest']
        def route(self,q):return copy.deepcopy(route)
    class Context:
        sources=Sources()
        def task_context(self,p,args):return copy.deepcopy(context)
    owner=type('Owner',(),{'tenant':P.tenant,'subject':P.subject,'owner':'Vincent','role':'owner'})()
    caps={('kie','wan_one_take'):{'pool':'kie_video','unit':'usd_micros','maximum_cost':100,'reference':'operator-proposal-cap'}}
    projection=NativeVideoProjection(Plans(),Context(),lambda *a:owner,lambda:nullcontext(),NativeSources(fixture_only=True),pools=pools(),cost_caps=caps,enabled=True)
    return projection,record,context,card,route


class ProjectionTests(unittest.TestCase):
    def test_native_compiler_source_version_is_inside_the_frozen_core_gates(self):
        projection,record,*_=fixture();before=projection.project_native_plan(P,'plan-fixture')
        self.assertEqual(before['gates']['route_digest'],digest({'native_routes':before['native_routes'],'native_compiler_source':projection.sources.digest}))
        projection.sources.manifest['reviewed_fixture_revision']='different-explicit-review-version'
        after=projection.project_native_plan(P,'plan-fixture')
        self.assertEqual(before['jobs'],after['jobs'])
        self.assertNotEqual(before['gates']['route_digest'],after['gates']['route_digest'])

    def test_current_owned_native_route_test_gate_and_explicit_frame_compile_to_core(self):
        projection,record,*_=fixture();details=projection.project_native_plan(P,'plan-fixture')
        self.assertEqual(details['jobs'][0]['key'],'video-q-fixture')
        self.assertEqual(details['jobs'][0]['settings']['duration_seconds'],8)
        self.assertEqual(details['input_bindings'][0]['native_asset_id'],'native-first-frame')
        self.assertNotIn('private/',str(details));self.assertNotIn('location',details['input_bindings'][0])
        self.assertIsNone(record['human_creative_acceptance'])
        class Review:
            def require_current(self,p,purpose,target):
                self.called=(p,purpose,target)
                proposal={'target':target,'details':details}
                return {'reference':'fixture-browser-confirmation','proposal_digest':digest(proposal),'expires_at':time.time()+20,'proposal':proposal}
        service=Review();evidence=BrowserVideoEvidence(service,projection)
        bridge=OwnedVideoPlanBridge(projection.owned,evidence,projection.resolve,projection.admission,None,None,None,pools=pools(),enabled=True)
        snapshot=bridge.snapshot(P,'plan-fixture');validate_snapshot(snapshot,pools())
        with bridge.guard(P,snapshot):pass
        self.assertEqual(service.called[1:],('accept_workflow_plan',{'native_plan_id':'plan-fixture'}))
        self.assertEqual(snapshot['native_digest'],record['native_plan']['digest'])

    def test_unresolved_native_duration_or_identity_reference_never_becomes_video(self):
        for mutation in ['duration','first_frame']:
            projection,record,*_=fixture()
            if mutation=='duration':record['native_plan']['jobs'][0]['settings']['duration']='match_source'
            else:record['queue_items'][0]['item'].pop('first_frame')
            record['native_plan']['digest']=digest(record['native_plan']['jobs']);record['native_plan_digest']=digest(record['native_plan'])
            with self.assertRaises(WorkflowError):projection.project_native_plan(P,'plan-fixture')

    def test_test_stage_gate_and_ec_revision_source_changes_block(self):
        for mutation in ['task','ec','gate']:
            projection,record,context,card,_=fixture()
            if mutation=='task':context['task_revision']=digest('changed')
            if mutation=='ec':card['workspace']['creative_revision']=3
            if mutation=='gate':projection.contexts.sources.test=lambda *_:{'test':{'profile_id':'account-fixture'},'evaluation':{'stage':'account_qualification','gate_status':'MATURING','next_action':'WAIT'}}
            with self.assertRaises(WorkflowError):projection.project_native_plan(P,'plan-fixture')

    def test_browser_acceptance_is_current_exact_snapshot_not_agent_approved_flag(self):
        projection,record,*_=fixture();details=projection.project_native_plan(P,'plan-fixture')
        class Review:
            def require_current(self,p,purpose,target):
                proposal={'target':target,'details':{**details,'jobs':[]}}
                return {'reference':'fixture-stale-human','proposal_digest':digest(proposal),'expires_at':time.time()+20,'proposal':proposal}
        with self.assertRaisesRegex(WorkflowError,'browser_video_native_source_changed'):
            BrowserVideoEvidence(Review(),projection).read(P,record)
        class AgentBoolean:
            def require_current(self,*a):return {'approved':True}
        with self.assertRaisesRegex(WorkflowError,'current_browser_video_acceptance_required'):
            BrowserVideoEvidence(AgentBoolean(),projection).read(P,record)

    def test_saved_storyboard_order_is_exact_native_handoff_not_recommendation(self):
        projection,record,_,_,route=fixture()
        route['engine']='seedance';route['method']='seedance_storyboard'
        saved=record['native_plan']['jobs'][0];saved['production_route']=copy.deepcopy(route)
        assets=record['queue_items'][0]['assets'];assets[0]['role']='storyboard'
        assets.extend([{**assets[0],'native_asset_id':'identity-'+str(i),'role':'identity','location':'private/id-'+str(i),'sha256':digest('image-'+str(i)),
                        'native_record_digest':digest('meta-'+str(i))} for i in (1,2)])
        roles=[{'index':i+1,'role':role,'url':a['location']} for i,(role,a) in enumerate(zip(['storyboard','identity_front_or_primary','identity_alternate_view'],assets))]
        saved['storyboard_plan']={'handoff':{'ready_to_submit':True,'provider':'kie','model':'bytedance/seedance-2','reference_roles':roles,
            'input':{'prompt':'Saved native header plus analysis body.','duration':8,'aspect_ratio':'9:16','resolution':'720p','generate_audio':False,
                     'reference_image_urls':[r['url'] for r in roles],'reference_video_urls':[],'reference_audio_urls':[],'nsfw_checker':False}}}
        record['native_plan']['digest']=digest(record['native_plan']['jobs']);record['native_plan_digest']=digest(record['native_plan'])
        projection.caps[('kie','seedance_storyboard')]={'pool':'kie_video','unit':'usd_micros','maximum_cost':100,'reference':'source-bound-operator-cap'}
        details=projection.project_native_plan(P,'plan-fixture')
        self.assertEqual(details['jobs'][0]['prompt'],'Saved native header plus analysis body.')
        self.assertEqual([r['role'] for r in details['jobs'][0]['inputs']],[r['role'] for r in roles])
        self.assertEqual(details['jobs'][0]['settings']['audio_mode'],'no_generation_audio')
        saved['storyboard_plan']['handoff']['reference_roles'].reverse()
        record['native_plan']['digest']=digest(record['native_plan']['jobs']);record['native_plan_digest']=digest(record['native_plan'])
        with self.assertRaises(WorkflowError):projection.project_native_plan(P,'plan-fixture')


if __name__=='__main__':unittest.main()
