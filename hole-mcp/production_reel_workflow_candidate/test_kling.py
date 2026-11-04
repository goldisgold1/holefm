from contextlib import closing,nullcontext
from dataclasses import replace
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest

from generation_candidate.batch_mcp.validation import digest,validate_snapshot
from .contracts import WorkflowError
from .fixtures import P,FRAME,VIDEO,engine_fixture,approve,complete,pools
from .source import NativeSources,HERE
from .kling_transport import NativeKlingCLI
from .elements import NativeElementBindings,ELEMENT_SCHEMA
from .test_projection import fixture


class Process:
    """Actual native JSON response shapes; never launches a process."""
    def __init__(self):self.calls=[];self.wrong_element=False;self.lost=False
    def __call__(self,argv,**kwargs):
        self.calls.append((argv,kwargs));cmd=argv[1]
        if cmd=='--version':return subprocess.CompletedProcess(argv,0,'0.2.0','')
        if cmd=='who_am_i':body={'availableModels':{'motion_control':{'models':[{'model':'kling-video-v3_0',
            'arguments':[{'name':'motionDirection','allowedValues':['motion_direction']},{'name':'resolution','allowedValues':['1080p']},
                         {'name':'keepOriginalSound','allowedValues':['true']},{'name':'elements','maxItems':1}],
            'inputs':[{'name':'image'},{'name':'video'}]}]}}}
        elif cmd=='element_get':body={'id':'999' if self.wrong_element else '1234','name':'scarlett_1','tags':['Characters']}
        elif cmd=='account':body={'availableRemainCredits':20}
        elif cmd=='motion_control':
            if self.lost:raise TimeoutError('synthetic accepted command lost reply')
            body={'generationId':'native-cli-fixture-id','creditsConsumed':0.1}
        elif cmd=='query_tasks':body={'generationId':argv[2],'status':'COMPLETED','works':[{'url':'https://cdn.example.test/original.mp4'}]}
        else:raise AssertionError(cmd)
        return subprocess.CompletedProcess(argv,0,json.dumps({'ok':True,'body':body}),'')


class KlingTests(unittest.TestCase):
    def setUp(self):
        temporary=HERE/'test_tmp';temporary.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=temporary);self.root=Path(self.temp.name)
        self.app,self.auth,self.facts,self.quotes,self.transport,self.provider,self.connector=engine_fixture(self.root,engine='kling3_mc')
        binary=self.root/'fake-cli-binary';binary.write_bytes(b'synthetic non-executable fixture')
        self.process=Process()
        self.cli=NativeKlingCLI(self.provider.compiler.sources,[str(binary)],[hashlib.sha256(binary.read_bytes()).hexdigest()],enabled=True,run=self.process)
    def tearDown(self):self.temp.cleanup()

    def test_actual_native_preflight_then_exact_split_core_submit_query_collect(self):
        self.provider.transport=self.cli;plan=approve(self.app,self.auth);jid=complete(self.app,plan)
        commands=[argv[1] for argv,_ in self.process.calls]
        self.assertEqual(commands,['--version','who_am_i','element_get','account','motion_control','query_tasks'])
        self.assertEqual(commands.count('motion_control'),1)
        self.assertTrue(all(not k.get('shell') for _,k in self.process.calls))
        self.assertEqual(self.app.status(P,plan['batch_id'])['jobs'][0]['state'],'qa_pending')

    def test_wrong_live_saved_element_never_reaches_paid_command(self):
        self.provider.transport=self.cli;self.process.wrong_element=True;plan=approve(self.app,self.auth)
        with self.assertRaisesRegex(WorkflowError,'current_model_element_account_check_failed'):
            self.app.dispatch_one(P,plan['batch_id'])
        self.assertNotIn('motion_control',[a[1] for a,_ in self.process.calls])

    def test_native_lost_reply_retains_core_ambiguous_one_attempt(self):
        self.provider.transport=self.cli;self.process.lost=True;plan=approve(self.app,self.auth)
        result=self.app.dispatch_one(P,plan['batch_id']);self.assertEqual(result['state'],'ambiguous')
        self.app.dispatch_one(P,plan['batch_id']);self.app.recover_stale_intents(0)
        self.assertEqual(sum(a[1]=='motion_control' for a,_ in self.process.calls),1)

    def test_binary_and_packet_tampering_block(self):
        plan=approve(self.app,self.auth)
        req=self.auth.saved['jobs'][0]
        from generation_candidate.batch_mcp.assets import BoundAssetReader
        compiled=self.provider.compiler(req,self.facts.read(P,'plan-fixture','video',req['inputs']),BoundAssetReader(self.app.assets,P.tenant,P.subject))
        bad=compiled.payload;bad['argv'][-1]='arbitrary motion prompt'
        with self.assertRaisesRegex(WorkflowError,'native_kling_packet_changed'):self.cli.preflight(bad)
        Path(self.cli.prefix[0]).write_bytes(b'changed binary')
        with self.assertRaisesRegex(WorkflowError,'kling_executable_changed'):self.cli.preflight(compiled.payload)
        self.assertFalse(self.process.calls)

    def binding_fixture(self):
        projection,record,context,card,route=fixture()
        item=record['queue_items'][0]['item'];saved=record['native_plan']['jobs'][0]
        route.update(engine='kling_mc',method='kling_motion_control',settings={'resolution':'1080p','duration':8,'aspect_ratio':'match_source'})
        saved['production_route']=copy.deepcopy(route);saved['settings']=copy.deepcopy(route['settings']);saved['generation_prompt']=''
        item['character_profile']='fixture-character'
        frame=self.root/'frame.png';frame.write_bytes(FRAME)
        source=self.root/'motion.mp4';source.write_bytes(VIDEO)
        a=record['queue_items'][0]['assets'][0];a['location']=str(frame);item['first_frame']=str(frame)
        v={**a,'native_asset_id':'native-motion','role':'motion','location':str(source),'mime':'video/mp4','bytes':len(VIDEO),
           'sha256':hashlib.sha256(VIDEO).hexdigest(),'native_record_digest':digest('video-native-record')}
        record['queue_items'][0]['assets'].append(v);item['source_video']=str(source)
        saved['source_video']=str(source)
        record['native_plan']['digest']=digest(record['native_plan']['jobs']);record['native_plan_digest']=digest(record['native_plan'])
        registry={'element_id':'1234','element_name':'scarlett_1','identity_img':'private/reference.png','created':'synthetic'}
        native_sources=projection.contexts.sources
        native_sources.guard=lambda:nullcontext()
        native_sources._module=lambda name:type('State',(),{'element_for':staticmethod(lambda profile:copy.deepcopy(registry))})()
        database=self.root/'elements.sqlite'
        with closing(sqlite3.connect(database)) as db:db.executescript(ELEMENT_SCHEMA);db.commit()
        bindings=NativeElementBindings(projection.owned,projection.contexts,projection.resolve,projection.admission,self.provider.compiler.sources,self.cli,database,enabled=True)
        projection.elements=bindings
        projection.caps[('kling','kling_motion_control')]={'pool':'kling_video','unit':'credits_milli','maximum_cost':100,'reference':'operator-native-credit-bound'}
        return projection,record,registry,bindings

    def test_current_native_registry_query_journal_then_owned_kling_projection(self):
        projection,record,registry,bindings=self.binding_fixture()
        with self.assertRaisesRegex(WorkflowError,'verified_element_observation_missing'):
            projection.project_native_plan(P,'plan-fixture')
        captured=bindings.capture_for_plan(P,'plan-fixture','q-fixture')
        self.assertEqual([a[1] for a,_ in self.process.calls],['--version','who_am_i','element_get','account'])
        details=projection.project_native_plan(P,'plan-fixture')
        j=details['jobs'][0]
        self.assertEqual((j['provider'],j['model'],j['prompt']),('kling','kling-video-v3_0','<<<1234>>>'))
        self.assertEqual([r['role'] for r in j['inputs']],['first_frame','driving_video'])
        self.assertEqual(j['unit'],'credits_milli');self.assertIs(j['settings']['keep_original_sound'],True)
        self.assertEqual(details['native_routes'][0]['verified_element_reference'],captured['reference'])
        before=len(self.process.calls);projection.project_native_plan(P,'plan-fixture');self.assertEqual(len(self.process.calls),before)
        registry['element_id']='9999'
        with self.assertRaisesRegex(WorkflowError,'verified_element_observation_missing'):projection.project_native_plan(P,'plan-fixture')

    def test_element_journal_offline_provision_owner_and_source_hash_bound(self):
        projection,record,registry,bindings=self.binding_fixture()
        bindings.capture_for_plan(P,'plan-fixture','q-fixture')
        with closing(sqlite3.connect(bindings.database)) as db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE element_observations SET receipt_digest='bad'")
        record['queue_items'][0]['assets'][0]['sha256']='a'*64
        with self.assertRaisesRegex(WorkflowError,'verified_element_observation_missing'):bindings.current(P,record,'q-fixture')
        missing=self.root/'unprovisioned.sqlite';bindings.database=missing
        with self.assertRaisesRegex(WorkflowError,'offline_provisioning_required'):bindings.current(P,record,'q-fixture')
        self.assertFalse(missing.exists())

    def test_observation_age_does_not_strand_paid_collection_but_fresh_preflight_stays_mandatory(self):
        projection,record,registry,bindings=self.binding_fixture()
        captured=bindings.capture_for_plan(P,'plan-fixture','q-fixture')
        bindings.clock=lambda:captured['expires_at']+1
        self.assertEqual(bindings.current(P,record,'q-fixture').reference,captured['reference'])
        with self.assertRaisesRegex(WorkflowError,'native_element_observation_freshness_required'):
            bindings.current(P,record,'q-fixture',require_fresh=True)
        before=len(self.process.calls);projection.project_native_plan(P,'plan-fixture')
        self.assertEqual(len(self.process.calls),before)
        request=self.auth.saved['jobs'][0]
        reqfacts=self.facts.read(P,'plan-fixture','video',request['inputs'])
        from generation_candidate.batch_mcp.assets import BoundAssetReader
        compiled=self.provider.compiler(request,reqfacts,BoundAssetReader(self.app.assets,P.tenant,P.subject))
        stale={'schema':'native-kling-preflight.v1','model':compiled.model,'element_id':'1234','element_name':'scarlett_1',
               'available_credits':20,'checked_at':time.time()-70,'expires_at':time.time()-10}
        with self.assertRaisesRegex(WorkflowError,'current_kling_declaration_element_balance_required'):
            self.provider._kling_preflight(stale,request,compiled)


if __name__=='__main__':unittest.main()
