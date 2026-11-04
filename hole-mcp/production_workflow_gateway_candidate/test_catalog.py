"""Actual signed original access and saved ledger through the additive MCP adapter."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'full_shared_patch/connector'))

from hole_mcp.write_transport import request_authorization
from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from production_access_candidate.test_access import Fixture
from .access import WorkflowBrowserAccess
from .catalog import WorkflowCatalog,WorkflowServices
from .catalog import studio_schema
from jsonschema import Draft202012Validator
from .test_access import NativeModes
from .test_engine import EngineTests

ROOT=Path(__file__).resolve().parent.parent


class Existing:
    instructions='Existing granted tools.'
    def list(self,p):return [{'name':'existing_saved_read'}]
    def call_result(self,p,name,args):return {'isError':False,'structuredContent':{'existing':name}}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.engine_fixture=EngineTests();self.engine_fixture.setUp();self.addCleanup(self.engine_fixture.doCleanups)
        self.engine=self.engine_fixture.engine;self.engine.authority.reconciliation=None
        holder=tempfile.TemporaryDirectory(prefix='gc-',dir=ROOT);self.addCleanup(holder.cleanup)
        self.f=Fixture(holder.name)
        self.f.profile['allowed_tools']+=['generation_capabilities','generation_batch_list','generation_batch_events','generation_batch_results']
        self.access=WorkflowBrowserAccess(self.f.config,self.f.sso,self.f.grants,NativeModes(),approved_clients=('fixture-client',),enabled=True)
        self.guards=0;self.changed=False
        def guard():
            self.guards+=1
            if self.changed:raise ValueError('PRIVATE_SOURCE_DETAIL_MUST_NOT_RETURN')
        self.guard=guard
        self.catalog=WorkflowCatalog(Existing(),WorkflowServices(self.access,self.engine),check_sources=guard,enabled=True)
        self.authorization=self.f.token();self.p,_=self.access.authenticate(self.authorization)
        marker=request_authorization.set(self.authorization);self.addCleanup(lambda:request_authorization.reset(marker))
        bp=BatchPrincipal('main','main.v',self.p.scopes,True,'main.v','fixture-client')
        self.batch=self.engine.plan(bp,'native-owned-1','Synthetic existing batch','catalog-batch')
    def test_actual_saved_status_has_no_journal_auth_or_provider_effect(self):
        before=self.f.snapshot();ledger=self.engine.path.read_bytes() if hasattr(self.engine,'path') else self.engine_fixture.root.joinpath('batch.sqlite').read_bytes()
        names={row['name'] for row in self.catalog.list(self.p)}
        self.assertIn('generation_batch_status',names);self.assertIn('existing_saved_read',names)
        answer=self.catalog.call_result(self.p,'generation_batch_status',{'batch_id':self.batch['batch_id']})
        self.assertFalse(answer['isError'],answer)
        self.assertEqual(answer['structuredContent']['result']['state'],'draft')
        self.assertEqual(before,self.f.snapshot());self.assertEqual(ledger,(self.engine_fixture.root/'batch.sqlite').read_bytes())
        self.assertEqual(self.engine_fixture.provider.sent,[])
    def test_old_scope_token_gets_full_exact_challenge_without_grant_expansion(self):
        token=self.f.token(scope='marketing.read');p,_=self.access.authenticate(token)
        marker=request_authorization.set(token)
        try:
            before=self.f.snapshot();self.assertEqual(self.catalog.list(p),[{'name':'existing_saved_read'}])
            answer=self.catalog.call_result(p,'generation_batch_status',{'batch_id':self.batch['batch_id']})
            self.assertTrue(answer['isError']);self.assertIn('production.read',answer['_meta']['mcp/www_authenticate'][0])
            self.assertEqual(before,self.f.snapshot())
        finally:request_authorization.reset(marker)
    def test_revoked_original_and_tenant_selector_or_forged_owner_fail(self):
        bad=self.catalog.call_result(self.p,'generation_batch_status',{'batch_id':self.batch['batch_id'],'tenant':'other'})
        self.assertEqual(bad['structuredContent']['error']['code'],'invalid_parameters')
        forged=self.catalog.call_result(replace(self.p,owner='Eleanor'),'generation_batch_status',{'batch_id':self.batch['batch_id']})
        self.assertEqual(forged['structuredContent']['error']['code'],'original_request_identity_changed')
        self.f.update('UPDATE grants SET revoked=1')
        result=self.catalog.call_result(self.p,'generation_batch_status',{'batch_id':self.batch['batch_id']})
        self.assertTrue(result['isError']);self.assertEqual(self.engine_fixture.provider.sent,[])
    def test_source_failure_is_bounded_and_never_exposes_original_or_exception(self):
        self.changed=True
        answer=self.catalog.call_result(self.p,'generation_batch_status',{'batch_id':self.batch['batch_id']})
        self.assertTrue(answer['isError']);raw=json.dumps(answer)
        self.assertNotIn('PRIVATE',raw);self.assertNotIn(self.authorization,raw)
        self.assertEqual(self.catalog.call_result(self.p,'existing_saved_read',{}),{'isError':False,'structuredContent':{'existing':'existing_saved_read'}})
    def test_disabled_catalog_preserves_base_without_source_or_native_work(self):
        base=Existing();catalog=WorkflowCatalog(base,None,check_sources=lambda:(_ for _ in ()).throw(AssertionError('disabled source read')))
        self.assertEqual(catalog.list(self.p),base.list(self.p))
        self.assertEqual(catalog.call_result(self.p,'existing_saved_read',{}),base.call_result(self.p,'existing_saved_read',{}))
    def test_all_registered_schemas_scopes_and_effect_annotations_are_exact(self):
        for name,row in self.catalog.rows.items():
            self.assertEqual(row['securitySchemes'],row['_meta']['securitySchemes'])
            self.assertEqual(set(row['annotations']),{'readOnlyHint','destructiveHint','idempotentHint','openWorldHint'})
        self.assertNotIn('generation_job_reconcile',self.catalog.rows)
        self.assertFalse(self.catalog.rows['generation_batch_submit']['annotations']['readOnlyHint'])
        self.assertTrue(self.catalog.rows['generation_batch_status']['annotations']['readOnlyHint'])

    def test_native_slash_model_id_is_admitted_without_url_or_path_selector(self):
        validator=Draft202012Validator(studio_schema())
        request={'native_plan_id':'native-owned-1','expected_native_revision':'a'*64,'mode':'playground',
                 'run':{'modelId':'fixture/video','input':{'duration':4},'assets':{},'characterIds':[],'batch':1}}
        self.assertTrue(validator.is_valid(request))
        for forbidden in ['https://private.example/model','/etc/passwd','../model','@secret','fixture//video']:
            request['run']['modelId']=forbidden;self.assertFalse(validator.is_valid(request),forbidden)

    def test_duplicate_name_is_rejected_before_catalog_can_shadow_base(self):
        base=Existing();base.tools={'generation_batch_status':object()}
        with self.assertRaisesRegex(ValueError,'workflow_name_collision'):
            WorkflowCatalog(base,WorkflowServices(self.access,self.engine),check_sources=self.guard,enabled=True)
        self.catalog.base.list=lambda p:[{'name':'generation_batch_status'}]
        with self.assertRaisesRegex(Exception,'workflow_name_collision'):self.catalog.list(self.p)

    def test_non_json_number_is_rejected_without_effect_or_leak(self):
        before=self.f.snapshot()
        answer=self.catalog.call_result(self.p,'generation_batch_list',{'limit':float('nan')})
        self.assertEqual(answer['structuredContent']['error']['code'],'invalid_parameters')
        self.assertEqual(before,self.f.snapshot());self.assertEqual(self.engine_fixture.provider.sent,[])


if __name__=='__main__':unittest.main(verbosity=2)
