from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'full_shared_patch/connector'))
from production_access_candidate.test_access import Fixture
from production_workflow_gateway_candidate.access import WorkflowAccess, VAULT
from hole_mcp.security import Fault


class NativeModes:
    def __init__(self):self.allowed = {'main.v', 'main.e'}
    def generate_identity(self, p):
        if p.subject not in self.allowed:raise Fault('forbidden', 'Native Generate unavailable', 403)


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='wa-', dir=ROOT)
        self.f = Fixture(self.temp.name)
        self.f.scopes |= VAULT
        self.f.profile['scopes'] = sorted(self.f.scopes)
        self.f.config['principals']['main.v'] = self.f.profile
        self.f.update('UPDATE grants SET scope=?', (' '.join(sorted(self.f.scopes)),))
        self.sources = NativeModes()
        self.a = WorkflowAccess(self.f.config, self.f.sso, self.f.grants, self.sources,
                                approved_clients=('fixture-client',), enabled=True)
    def tearDown(self):self.temp.cleanup()
    def rejects(self, fn):
        with self.assertRaises(Exception):fn()
    def eleanor(self):
        scopes = {'overview.read', 'marketing.read'} | set(VAULT)
        profile = {**self.f.profile, 'owner':'Eleanor', 'role':'member', 'task_owner_id':'coo', 'scopes':sorted(scopes),
                   'allowed_tools':['generation_vault_assets']}
        self.f.config['principals']['main.e'] = profile
        self.f.sso.principals['main.e'] = profile
        self.f.update('INSERT INTO records VALUES(?,?,?)', ('user','e',json.dumps({'id':'e','role':'member','modes':['generate','marketing']})), native=True)
        self.f.update('INSERT INTO records VALUES(?,?,?)', ('session','e-binding',json.dumps({'userId':'e','expires':(self.f.now+3600)*1000})), native=True)
        self.f.update('INSERT INTO grants VALUES(?,?,?,?,?,?,?,0)', ('e-grant','main.e','e-binding','fixture-client',self.f.config['audience'],' '.join(sorted(scopes)),self.f.now+3000))
        self.a = WorkflowAccess(self.f.config,self.f.sso,self.f.grants,self.sources,approved_clients=('fixture-client',),enabled=True)
        return self.f.token(sub='main.e', owner='Eleanor', grant_id='e-grant', scope=' '.join(sorted(scopes)))
    def test_signed_owner_scope_intersection_and_readonly_grants(self):
        before = self.f.snapshot()
        with self.a.bind(self.f.token()) as p:
            self.assertTrue(VAULT <= p.scopes)
            self.assertEqual(self.a.resolve(p, VAULT).owner, 'Vincent')
        self.assertEqual(before, self.f.snapshot())
    def test_signed_eleanor_own_scope_never_paid_owner_scopes(self):
        token = self.eleanor()
        with self.a.bind(token) as p:
            self.assertEqual((p.owner,p.role,p.task_owner_id),('Eleanor','member','coo'))
            self.assertTrue(VAULT <= p.scopes)
            self.assertNotIn('generation.run',p.scopes)
            self.rejects(lambda:self.a.resolve(p,{'generation.run'}))
            self.rejects(lambda:self.a.verify(p,'generation_batch_submit'))
        self.rejects(lambda:self.a.authenticate(self.f.token(sub='main.e',owner='Vincent',grant_id='e-grant')))
    def test_original_grant_native_mode_and_session_revocation(self):
        token = self.eleanor()
        with self.a.bind(token) as p:
            self.sources.allowed.remove('main.e')
            self.rejects(lambda:self.a.for_principal(p))
        self.sources.allowed.add('main.e')
        self.f.update('UPDATE grants SET revoked=1 WHERE id=?',('e-grant',))
        self.rejects(lambda:self.a.authenticate(token))
    def test_old_token_and_member_config_cannot_gain_production(self):
        with self.a.bind(self.f.token(scope='marketing.read')) as p:
            self.assertFalse(VAULT & p.scopes)
        token = self.eleanor()
        self.a.config['principals']['main.e']['scopes'].append('generation.run')
        self.f.update('UPDATE grants SET scope=scope || ? WHERE id=?',(' generation.run','e-grant'))
        self.rejects(lambda:self.a.authenticate(token))
    def test_unknown_profile_disabled_and_forged_context_fail(self):
        self.a.enabled=False
        self.rejects(lambda:self.a.authenticate(self.f.token()))
        self.a.enabled=True
        self.rejects(lambda:self.a._profile('agency.v'))
        p,_=self.a.authenticate(self.f.token())
        self.rejects(lambda:self.a.resolve(p,VAULT))

if __name__=='__main__':unittest.main()
