"""Actual native queue functions, SQLite origin journal and signed-token checks."""
from contextlib import contextmanager,closing
import copy
from functools import wraps
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'oauth_discovery_candidate/payload'))
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from hole_mcp.oauth import ExistingSSO,OAuthStore
from hole_mcp.security import Fault
from production_access_candidate.access import ExistingOwnerAccess
from .assets import SavedNativeAssets
from .contracts import TOOLS,BASE,digest,definitions
from .native import NativeQueuePort,SOURCE_FILES
from .journal import OriginJournal,SCHEMA
from .service import NativePlanService


class NativeAuthoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.holder=tempfile.TemporaryDirectory(prefix='native-source-',dir=HERE)
        cls.root=Path(cls.holder.name).resolve();(cls.root/'core').mkdir();(cls.root/'state').mkdir()
        source=ROOT/'_inspect/marketing-write-current/core'
        for file in source.rglob('*.py'):
            target=cls.root/'core'/file.relative_to(source);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(file,target)
        (cls.root/'config.json').write_text('{}')
        sys.path[:0]=[str(cls.root/'core'),str(cls.root)]
        cls.modules={name:importlib.import_module(name) for name in ['state','config_loader','genqueue','reel_workspace','production_router']}
        cls.modules['config_loader'].load_env=lambda:{}
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    @classmethod
    def tearDownClass(cls):cls.holder.cleanup()
    def setUp(self):
        for file in (self.root/'state').glob('*.json'):file.unlink()
        self.state=self.modules['state'];self.gen=self.modules['genqueue'];self.rw=self.modules['reel_workspace']
        self.state._save(self.state._GEN_Q,{'items':[{'id':'g1','status':'queued','ref_url':'legacy','manual_note':'preserve','archived_at':'existing-archive'}]})
        self.state._save(self.state._GEN_PLANS,{'plans':[]})
        self.temp=tempfile.TemporaryDirectory(prefix='actor-',dir=HERE);self.addCleanup(self.temp.cleanup);self.data=Path(self.temp.name).resolve()
        self.native=self.data/'workspace.sqlite';media=self.data/'generate/media';media.mkdir(parents=True)
        with closing(sqlite3.connect(self.native)) as db,db:
            db.execute('CREATE TABLE records(kind TEXT,id TEXT,creator_id TEXT,data TEXT,PRIMARY KEY(kind,id))')
            for kind,identifier,data in [('user','owner',{'id':'owner','username':'vincent','role':'owner'}),
                ('session','binding',{'userId':'owner','expires':(time.time()+3600)*1000})]:
                db.execute('INSERT INTO records VALUES(?,?,?,?)',(kind,identifier,'owner',json.dumps(data)))
            for aid,owner in [('asset_image','owner'),('foreign_image','other')]:
                raw=b'synthetic-image-'+aid.encode();(media/(aid+'.png')).write_bytes(raw)
                row={'id':aid,'userId':owner,'ext':'png','mime':'image/png','size':len(raw)}
                db.execute('INSERT INTO records VALUES(?,?,?,?)',('gen_asset',aid,owner,json.dumps(row)))
        source=self.data/'native-source/server';source.mkdir(parents=True)
        # Actual native source bytes, not a mock provider or app constructor.
        for name in ['generate.ts','store.ts']:shutil.copyfile(ROOT/'_inspect/holeai/server'/name,source/name)
        pins={str('server/'+n):hashlib.sha256((source/n).read_bytes()).hexdigest() for n in ['generate.ts','store.ts']}
        self.assets=SavedNativeAssets(self.native,media,source.parent,pins,enabled=True)
        self.task={'id':'wp_task','source_key':'manual:task','owner':'ceo','title':'Prepare this owned Reel',
            'details':'Create an offline native draft plan','status':'todo','source_eligible':True,'links':{}}
        fixture=self
        class Sources:
            def generate_identity(_,p):
                if not fixture.generate_enabled:raise Fault('generate_mode_revoked','Generate unavailable',403)
            def marketing(_,p):
                if not p.marketing or p.tenant!='main':raise Fault('forbidden','Marketing unavailable',403)
            def marketing_task(_,p,task_id):
                if task_id!=fixture.task['id']:raise Fault('not_found','Not found',404)
                return {'task':copy.deepcopy(fixture.task),'revision':digest(fixture.task)}
            def card(_,p,ec_id):return fixture.rw.get_card(ec_id)
        self.sources=Sources();self.generate_enabled=True
        scopes=BASE+['generation.plan'];names=[t['name'] for t in TOOLS]
        public=self.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        profile={'active':True,'tenant':'main','owner':'Vincent','role':'owner','task_owner_id':'ceo','marketing':True,
            'scopes':scopes,'allowed_tools':names,'self_account_id':'00000000-0000-4000-8000-000000000001'}
        self.auth={'issuer':'https://fixture.invalid/oauth','audience':'https://fixture.invalid/mcp','public_keys':{'fixture':public},'principals':{'main.owner':profile}}
        self.grants=self.data/'grants.sqlite';store=OAuthStore(str(self.grants),initialize=True)
        store.db.execute('INSERT INTO grants VALUES(?,?,?,?,?,?,?,?,?)',('grant','main.owner','binding','client','https://chatgpt.com/connector_platform_oauth_redirect',self.auth['audience'],' '.join(scopes),time.time()+3600,0))
        store.db.close()
        self.access=ExistingOwnerAccess(self.auth,ExistingSSO(self.auth['principals'],{'main':str(self.native)}),self.grants,self.sources,approved_clients=['client'],enabled=True)
        now=int(time.time());self.authorization='Bearer '+jwt.encode({'sub':'main.owner','tenant':'main','owner':'Vincent','scope':' '.join(scopes),
            'iss':self.auth['issuer'],'aud':self.auth['audience'],'exp':now+600,'iat':now,'grant_id':'grant'},self.key,algorithm='RS256',headers={'kid':'fixture'})
        class Backend:
            marketing_root=self.root
            def _m(_,name):return importlib.import_module(name)
        self.port=NativeQueuePort(Backend(),{n:hashlib.sha256((self.root/n).read_bytes()).hexdigest() for n in SOURCE_FILES},enabled=True)
        self.lock=threading.RLock()
        @contextmanager
        def admission():
            with self.lock:yield
        self.journal_path=self.data/'origins.sqlite'
        with closing(sqlite3.connect(self.journal_path)) as db:db.executescript(SCHEMA)
        self.journal=OriginJournal(self.journal_path,admission=admission)
        self.service=NativePlanService(self.access,self.sources,self.port,self.journal,self.assets,admission=admission,enabled=True)
        self.bound=self.access.bind(self.authorization);self.p=self.bound.__enter__();self.addCleanup(lambda:self.bound.__exit__(None,None,None))
    def call(self,name,args,**kw):return self.service.call(self.p,name,args,**kw)
    def context(self,queue_id=None):return self.call('generation_inbox_context',{'task_id':'wp_task',**({'queue_id':queue_id} if queue_id else {})})
    def create(self,request_id='create',**extra):
        context=self.context();args={'task_id':'wp_task','expected_task_revision':context['task']['task_revision'],
            'expected_queue_revision':context['queue_revision'],'request_id':request_id,'reason':'Explicit synthetic native authoring',
            'source':'manual','assets':{'source_video_asset_id':None,'references':[{'role':'identity','native_asset_id':'asset_image'}]},
            'options':{'instructions':'A source-linked simple motion study','lane':'wan3','method':'first_frame','format':'complex_solo'},**extra}
        return self.call('generation_inbox_item_create',args),args
    def make_plan(self,qid,request_id='plan'):
        context=self.call('generation_native_plan_context',{'task_id':'wp_task','queue_ids':[qid]})
        args={'task_id':'wp_task','queue_ids':[qid],'expected_task_revision':context['task']['task_revision'],
            'expected_queue_revision':context['queue_revision'],'expected_plan_revision':context['plan_revision'],
            'expected_item_revisions':{qid:context['items'][0]['item']['item_revision']},'request_id':request_id,'reason':'Save exact synthetic plan'}
        return self.call('generation_native_plan_create',args),args
    def test_actual_native_create_edit_plan_owned_record_and_legacy_preservation(self):
        before=copy.deepcopy(self.state.get_gen_queue()[0]);created,_=self.create();qid=created['queue_ids'][0]
        context=self.context(qid)
        edited=self.call('generation_inbox_item_edit',{'task_id':'wp_task','queue_id':qid,'expected_task_revision':context['task']['task_revision'],
            'expected_queue_revision':context['queue_revision'],'expected_item_revision':context['items'][0]['item_revision'],
            'request_id':'edit','reason':'Explicit native prompt edit','patch':{'negative_prompt':'No text overlays'}})
        self.assertEqual(edited['state'],'committed')
        planned,_=self.make_plan(qid);self.assertEqual(planned['state'],'committed')
        native=self.state.get_gen_plan(planned['native_plan_id']);self.assertEqual(native['status'],'awaiting_approval')
        owned=self.service.read_owned(self.p,native['id']);self.assertEqual(owned['native_plan'],native)
        self.assertEqual(owned['native_plan']['digest'],self.gen._digest(native['jobs']))
        self.assertEqual(owned['owner']['native_owner_id'],'ceo');self.assertIsNone(owned['paid_approval'])
        public=self.call('generation_owned_plan_context',{'native_plan_id':native['id']})
        self.assertNotIn(str(self.data),json.dumps(public));self.assertEqual(public['jobs'][0]['assets'][0]['native_asset_id'],'asset_image')
        self.assertEqual(self.state.get_gen_queue()[0],before)
    def test_reads_do_not_call_planning_resolution_or_any_write(self):
        created,_=self.create();qid=created['queue_ids'][0];before=self.port.snapshot()
        with patch.object(self.gen,'_plan_item',side_effect=AssertionError('Read cannot plan')),patch.object(self.gen,'_resolve_video',side_effect=AssertionError('Read cannot resolve')), \
             patch.object(self.gen,'create_plan',side_effect=AssertionError('Read cannot save plan')):
            self.context(qid);self.call('generation_native_plan_context',{'task_id':'wp_task','queue_ids':[qid]})
        self.assertEqual(self.port.snapshot(),before)
    def test_same_request_replay_is_exact_and_does_not_save_again(self):
        result,args=self.create();before=self.port.snapshot()
        with patch.object(self.port,'commit',side_effect=AssertionError('Exact retry cannot write')):
            replay=self.call('generation_inbox_item_create',args)
        self.assertTrue(replay['replayed']);self.assertEqual(self.port.snapshot(),before)
        args['options']['instructions']='Different request'
        with self.assertRaises(Fault) as error:self.call('generation_inbox_item_create',args)
        self.assertEqual(error.exception.code,'native_authoring_request_conflict')
    def test_stale_revisions_cross_owner_unknown_selectors_and_foreign_asset_denied(self):
        _,args=self.create();args['request_id']='other';args['expected_queue_revision']='0'*64
        with self.assertRaises(Fault):self.call('generation_inbox_item_create',args)
        args['tenant']='other'
        with self.assertRaises(Fault):self.call('generation_inbox_item_create',args)
        context=self.context();args.pop('tenant');args['expected_queue_revision']=context['queue_revision'];args['assets']['references'][0]['native_asset_id']='foreign_image'
        with self.assertRaises(Fault) as error:self.call('generation_inbox_item_create',args)
        self.assertEqual(error.exception.code,'native_asset_unavailable')
        self.task['owner']='coo'
        with self.assertRaises(Fault):self.context()
    def test_current_grant_generate_mode_and_scope_rechecked(self):
        self.generate_enabled=False
        with self.assertRaises(Fault):self.context()
        self.generate_enabled=True
        with closing(sqlite3.connect(self.grants)) as db,db:db.execute('UPDATE grants SET revoked=1')
        with self.assertRaises(Fault):self.context()
    def test_legacy_rows_and_plans_cannot_be_adopted(self):
        with self.assertRaises(Fault):self.call('generation_native_plan_context',{'task_id':'wp_task','queue_ids':['g1']})
        self.state.save_gen_plan({'id':'legacy_plan','digest':'0'*64,'jobs':[]})
        with self.assertRaises(Fault):self.service.read_owned(self.p,'legacy_plan')
    def test_lost_native_save_reply_recovers_exact_phase_without_new_item(self):
        original=self.port.commit;first=True
        def lost(step):
            nonlocal first
            value=original(step)
            if first:first=False;raise OSError('synthetic lost response')
            return value
        with patch.object(self.port,'commit',side_effect=lost):result,args=self.create()
        self.assertEqual(result['state'],'uncertain');self.assertEqual(len(self.state.get_gen_queue()),2)
        result=self.call('generation_inbox_item_create',args)
        self.assertEqual(result['state'],'committed');self.assertEqual(len(self.state.get_gen_queue()),2)
    def test_plan_retention_never_prunes_saved_history(self):
        created,_=self.create();qid=created['queue_ids'][0]
        self.state._save(self.state._GEN_PLANS,{'plans':[{'id':'legacy_'+str(n)} for n in range(200)]})
        before=self.port.snapshot()
        with self.assertRaises(Fault) as error:self.make_plan(qid)
        self.assertEqual(error.exception.code,'native_plan_retention_would_prune_history');self.assertEqual(self.port.snapshot(),before)
    def test_origin_constructor_does_not_provision_and_rows_are_immutable(self):
        missing=self.data/'missing.sqlite'
        with self.assertRaises(Fault):OriginJournal(missing)
        self.assertFalse(missing.exists());self.create()
        with closing(sqlite3.connect(self.journal_path)) as db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM intents')
    def test_closed_tool_schemas_and_annotations(self):
        metadata=definitions();self.assertEqual(len(metadata),6)
        for tool,raw in zip(metadata,TOOLS):
            self.assertFalse(tool['inputSchema']['additionalProperties'])
            self.assertEqual(tool['annotations']['readOnlyHint'],raw['read'])
            self.assertEqual(tool['securitySchemes'],tool['_meta']['securitySchemes'])

    def test_actual_ec_queue_variant_and_creative_packet_are_retained(self):
        card={'id':'ec1','format':'complex_solo','stage':'production','story':'An explicit saved source story',
            'variants':[{'id':'rv1','treatment':'Control'}],
            'workspace':{'source_url':'https://www.instagram.com/reel/SYNTHETIC/','profile_id':'acct1','status':'approved','revision':2,'creative_revision':1}}
        snapshot=self.rw._creative_snapshot(card,1)
        card['workspace'].update(creative_digest=snapshot['digest'],creative_versions=[snapshot],approved_creative_revisions=[1],
            test_assignments=[{'test_id':'test1','profile_id':'acct1','stage':'production','creative_revision':1,'creative_digest':snapshot['digest']}])
        self.state._save(self.rw.CARDS,{'version':1,'cards':[card]})
        self.state._save(self.state.CAMPAIGNS,{'version':1,'campaigns':[{'id':'test1','ofm_version':'iterative-ofm.v1','ofm_stage':'production',
            'evidence_domain':'reel','profile_id':'acct1','format':'complex_solo'}]})
        self.task['links']={'ec_id':'ec1','test_id':'test1','profile_id':'acct1'}
        context=self.context()
        args={'task_id':'wp_task','expected_task_revision':context['task']['task_revision'],'expected_queue_revision':context['queue_revision'],
            'request_id':'ec-create','reason':'Queue the actual approved synthetic EC','source':'execution_concept','ec_id':'ec1','rv_id':'rv1',
            'assets':{'source_video_asset_id':None,'references':[]},'options':{}}
        result=self.call('generation_inbox_item_create',args);qid=result['queue_ids'][0]
        stored=next(row for row in self.state.get_gen_queue() if row['id']==qid)
        self.assertEqual(stored['ec_packet'],self.rw.production_packet(card,'test1','rv1'))
        planned,_=self.make_plan(qid);owned=self.service.read_owned(self.p,planned['native_plan_id'])
        self.assertEqual(owned['queue_items'][0]['ec']['creative_digest'],snapshot['digest'])
        self.assertEqual(owned['native_plan']['jobs'][0]['ec_packet'],stored['ec_packet'])

    def test_revocation_after_native_save_returns_redacted_partial(self):
        original=self.port.commit
        def revoked(step):
            result=original(step)
            with closing(sqlite3.connect(self.grants)) as db,db:db.execute('UPDATE grants SET revoked=1')
            return result
        with patch.object(self.port,'commit',side_effect=revoked):result,_=self.create()
        self.assertEqual(result['state'],'uncertain');self.assertEqual(result['native_steps_committed'],1)
        text=json.dumps(result)
        for secret in [self.authorization,'asset_image',str(self.data),'Prepare this owned Reel']:self.assertNotIn(secret,text)

    def test_revocation_after_asset_hash_blocks_before_first_native_save(self):
        original=self.assets.resolve;calls=0;before=self.port.snapshot()
        def revoked(*args):
            nonlocal calls
            result=original(*args);calls+=1
            if calls==2:
                with closing(sqlite3.connect(self.grants)) as db,db:db.execute('UPDATE grants SET revoked=1')
            return result
        with patch.object(self.assets,'resolve',side_effect=revoked),self.assertRaises(Fault):self.create()
        self.assertEqual(self.port.snapshot(),before)

    def test_partial_plan_save_resumes_without_duplicate_native_plan(self):
        created,_=self.create();qid=created['queue_ids'][0]
        original=self.port.commit;calls=0
        def lost(step):
            nonlocal calls
            result=original(step);calls+=1
            if calls==2:raise OSError('synthetic queue response loss after native plan saved')
            return result
        with patch.object(self.port,'commit',side_effect=lost):result,args=self.make_plan(qid)
        self.assertEqual(result['state'],'uncertain');self.assertEqual(len(self.state.get_gen_plans()),1)
        result=self.call('generation_native_plan_create',args)
        self.assertEqual(result['state'],'committed');self.assertEqual(len(self.state.get_gen_plans()),1)

    def test_manual_change_and_archive_are_never_overwritten(self):
        created,_=self.create();qid=created['queue_ids'][0];context=self.context(qid)
        self.state.update_gen_item(qid,{'manual_note':'human edit','archived_at':'native archive'})
        before=self.port.snapshot()
        with self.assertRaises(Fault):self.call('generation_inbox_item_edit',{'task_id':'wp_task','queue_id':qid,
            'expected_task_revision':context['task']['task_revision'],'expected_queue_revision':context['queue_revision'],
            'expected_item_revision':context['items'][0]['item_revision'],'request_id':'stale-edit','reason':'Must preserve archive','patch':{'instructions':'other'}})
        self.assertEqual(self.port.snapshot(),before)

    def test_source_pin_and_owned_asset_drift_block_current_plan(self):
        created,_=self.create();planned,_=self.make_plan(created['queue_ids'][0]);plan_id=planned['native_plan_id']
        asset=self.data/'generate/media/asset_image.png';asset.write_bytes(b'changed')
        with self.assertRaises(Fault):self.service.current_owned(self.p,plan_id)
        source=self.root/'core/production_router.py';original=source.read_bytes()
        try:
            source.write_bytes(original+b'\n# changed reviewed source\n')
            with self.assertRaises(Fault):self.context()
        finally:source.write_bytes(original)

    def test_no_download_provider_or_approval_calls_during_native_authoring(self):
        with patch('socket.socket',side_effect=AssertionError('No network')), \
             patch.object(self.gen,'_resolve_video',side_effect=AssertionError('No media resolution')), \
             patch.object(self.gen,'approve_plan',side_effect=AssertionError('No native approval')), \
             patch.object(self.gen,'run',side_effect=AssertionError('No generation')):
            created,_=self.create();self.make_plan(created['queue_ids'][0])

    def test_prepared_native_domain_wrappers_retain_actual_original_function_globals(self):
        def admission_wrapper(function):
            @wraps(function)
            def wrapped(*args,**kwargs):
                raise AssertionError('Staging must not execute outer native mutation wrapper')
            return wrapped
        with patch.object(self.gen,'add_manual',admission_wrapper(self.gen.add_manual)), \
             patch.object(self.gen,'edit_item',admission_wrapper(self.gen.edit_item)), \
             patch.object(self.gen,'create_plan',admission_wrapper(self.gen.create_plan)):
            created,_=self.create();planned,_=self.make_plan(created['queue_ids'][0])
        self.assertEqual(planned['state'],'committed')

    def test_closed_native_settings_are_saved_and_planned_without_paid_approval(self):
        settings={'duration':8,'resolution':'720p','aspect_ratio':'9:16','audio':True,'generate_audio':True}
        created,_=self.create(options={'instructions':'Exact offline native planning','lane':'wan3','method':'first_frame',
            'settings_overrides':settings})
        planned,_=self.make_plan(created['queue_ids'][0]);record=self.service.read_owned(self.p,planned['native_plan_id'])
        self.assertEqual(record['queue_items'][0]['item']['settings_overrides'],settings)
        job=record['native_plan']['jobs'][0]
        for key,value in settings.items():self.assertEqual(job['production_route']['settings'][key],value)
        self.assertIsNone(record['paid_approval'])

    def test_explicit_first_frame_binding_is_distinct_from_identity_role_and_not_acceptance(self):
        created,_=self.create(assets={'source_video_asset_id':None,
            'references':[{'role':'identity','native_asset_id':'asset_image'}],
            'first_frame_asset_id':'asset_image','storyboard_asset_id':'asset_image'})
        qid=created['queue_ids'][0];item=next(row for row in self.state.get_gen_queue() if row['id']==qid)
        path=str(self.data/'generate/media/asset_image.png')
        self.assertEqual(item['first_frame'],path);self.assertEqual(item['storyboard'],path)
        planned,_=self.make_plan(qid);record=self.service.read_owned(self.p,planned['native_plan_id'])
        roles={row['role'] for row in record['queue_items'][0]['assets']}
        self.assertEqual(roles,{'identity','first_frame','storyboard'})
        self.assertTrue(all(not row['human_accepted'] for row in record['queue_items'][0]['assets']))
        self.assertIsNone(record['human_creative_acceptance'])


if __name__=='__main__':unittest.main()
