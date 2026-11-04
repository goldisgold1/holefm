"""Actual RO native SSO user rows with own Vault-only signed member grants."""
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace

from production_access_candidate.test_access import Fixture
from .access import WorkflowBrowserAccess,VAULT
from .native_identity import NativeGenerateIdentity

ROOT=Path(__file__).resolve().parent.parent


class NativeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='ni-',dir=ROOT);self.addCleanup(self.tmp.cleanup)
        self.f=Fixture(self.tmp.name);self.scopes={'overview.read','marketing.read'}|set(VAULT)
        profile={**self.f.profile,'owner':'Eleanor','role':'member','task_owner_id':'coo','scopes':sorted(self.scopes),
            'allowed_tools':['generation_vault_assets']}
        self.f.config['principals']['main.e']=profile;self.f.sso.principals['main.e']=profile
        self.user={'id':'e','role':'member','modes':['generate','marketing'],'name':'Fixture Eleanor','private_key':'DO_NOT_RETURN'}
        self.f.update('INSERT INTO records VALUES(?,?,?)',('user','e',json.dumps(self.user)),native=True)
        self.f.update('INSERT INTO records VALUES(?,?,?)',('session','e-binding',json.dumps({'userId':'e','expires':(self.f.now+3600)*1000})),native=True)
        self.f.update('INSERT INTO grants VALUES(?,?,?,?,?,?,?,0)',('e-grant','main.e','e-binding','fixture-client',self.f.config['audience'],' '.join(sorted(self.scopes)),self.f.now+3000))
        self.source=NativeGenerateIdentity(self.f.sso,check_sources=lambda:None)
        self.access=WorkflowBrowserAccess(self.f.config,self.f.sso,self.f.grants,self.source,approved_clients=('fixture-client',),enabled=True)
        self.token=self.f.token(sub='main.e',owner='Eleanor',grant_id='e-grant',scope=' '.join(sorted(self.scopes)))

    def test_actual_member_native_mode_with_only_own_vault_scopes_never_needs_production(self):
        before=self.f.snapshot()
        with self.access.bind(self.token) as p:
            self.assertTrue(VAULT<=p.scopes);self.assertNotIn('production.read',p.scopes)
            user=self.source.generate_identity(p);self.assertEqual(user['id'],'e')
            self.assertNotIn('private_key',user);self.assertNotIn('DO_NOT_RETURN',json.dumps(user))
            with self.assertRaises(Exception):self.access.resolve(p,{'generation.run'})
        self.assertEqual(self.f.snapshot(),before)

    def test_live_native_generate_revocation_after_context_blocks_same_original(self):
        with self.access.bind(self.token) as p:
            self.user['modes']=['marketing'];self.f.update("UPDATE records SET data=? WHERE kind='user' AND id='e'",(json.dumps(self.user),),native=True)
            with self.assertRaises(Exception):self.access.for_principal(p)
        with self.assertRaises(Exception):self.access.authenticate(self.token)

    def test_unknown_tenant_and_owner_substitution_cannot_read_a_native_identity(self):
        with self.access.bind(self.token) as p:
            for forged in (replace(p,tenant='agency'),replace(p,owner='Vincent'),replace(p,subject='main.other')):
                with self.assertRaises(Exception):self.source.generate_identity(forged)
