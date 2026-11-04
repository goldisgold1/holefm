"""Fresh signed original context and per-invocation private provider isolation."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'full_shared_patch/connector'))
import production_workflow_gateway_candidate.test_engine as engine_fixture
from production_access_candidate.test_access import Fixture
from .access import WorkflowBrowserAccess
from .test_access import NativeModes
from .worker import OriginalRequestWorker,StudioProviderFactory


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.e=engine_fixture.EngineTests();self.e.setUp();self.addCleanup(self.e.doCleanups)
        self.tmp=tempfile.TemporaryDirectory(prefix='wo-',dir=ROOT);self.addCleanup(self.tmp.cleanup)
        self.f=Fixture(self.tmp.name);self.f.scopes|={'generation.vault.read'}
        self.f.profile['scopes']=sorted(self.f.scopes);self.f.update('UPDATE grants SET scope=?',(' '.join(sorted(self.f.scopes)),))
        self.access=WorkflowBrowserAccess(self.f.config,self.f.sso,self.f.grants,NativeModes(),approved_clients=('fixture-client',),enabled=True)
        self.factory=StudioProviderFactory(None,None,None,operator_hosts=('cdn.example.test',),enabled=True,credential_reuse_enabled=True)
        self.e.engine.providers={}
        self.worker=OriginalRequestWorker(self.access,self.e.engine,{'wavespeed':self.factory},check_sources=lambda:None,enabled=True)
        self.auth=self.f.token()

    def test_disabled_or_incomplete_original_scopes_never_construct_a_provider(self):
        with patch.object(self.factory,'build',side_effect=AssertionError('No provider construction')):
            self.worker.enabled=False
            with self.assertRaisesRegex(Exception,'disabled'):self.worker.dispatch_one(self.auth,'batch_missing')
            self.worker.enabled=True
            with self.assertRaises(Exception):self.worker.dispatch_one(self.f.token(scope='marketing.read'),'batch_missing')
        self.assertEqual(self.e.provider.sent,[])

    def test_revoked_original_and_removed_exact_tool_allowlist_deny_before_provider(self):
        with patch.object(self.factory,'build',side_effect=AssertionError('No provider construction')):
            self.access.config['principals']['main.v']['allowed_tools'].remove('generation_batch_submit')
            with self.assertRaisesRegex(Exception,'tool_not_granted'):self.worker.dispatch_one(self.auth,'batch_missing')
            self.access.config['principals']['main.v']['allowed_tools'].append('generation_batch_submit');self.f.update('UPDATE grants SET revoked=1')
            with self.assertRaises(Exception):self.worker.dispatch_one(self.auth,'batch_missing')

    def test_owned_ledger_selection_uses_request_local_clone_and_never_replaces_shared_providers(self):
        with self.access.bind(self.auth) as p:
            grant=self.access.for_principal(p)
            from generation_candidate.batch_mcp.contracts import Principal
            bp=Principal(p.tenant,p.subject,p.scopes,True,grant.actor,grant.client_id)
            batch=self.e.engine.plan(bp,'native-owned-1','Original owner test','worker-draft')
        before=self.f.snapshot();shared=dict(self.e.engine.providers);seen=[]
        def build(engine,p,snapshot,provider):
            seen.append((engine,p,snapshot,provider));return self.e.provider
        with patch.object(self.factory,'build',side_effect=build):
            result=self.worker.dispatch_one(self.auth,batch['batch_id'])
        self.assertEqual(result['state'],'not_running');self.assertEqual(len(seen),1)
        self.assertIsNot(seen[0][0],self.e.engine);self.assertEqual(seen[0][1].subject,'main.v')
        self.assertEqual(self.e.engine.providers,shared);self.assertEqual(self.f.snapshot(),before)
        self.assertEqual(self.e.provider.sent,[])


if __name__=='__main__':unittest.main(verbosity=2)
