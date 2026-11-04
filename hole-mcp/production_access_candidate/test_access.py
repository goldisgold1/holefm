"""Actual JWT, existing SSO SQLite, RO grant and request context fixtures."""
from contextlib import closing
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'full_shared_patch/connector'))
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from hole_mcp.oauth import ExistingSSO
from hole_mcp.security import Fault
from production_approval_candidate.access import ExistingSessionAccess
from production_approval_candidate.contracts import ApprovalError
from production_access_candidate.access import ExistingOwnerAccess, ExistingClients, GrantBoundSessionAccess, EXTRA


class Sources:
    def __init__(self): self.active, self.calls = True, 0
    def generate_identity(self, p):
        p.require('production.read')
        self.calls += 1
        if not self.active: raise Fault('forbidden', 'Synthetic native Generate revocation', 403)


class Fixture:
    def __init__(self, directory):
        self.root, self.now = Path(directory), int(time.time())
        self.cookie = 'x'*48
        self.binding = hashlib.sha256(self.cookie.encode()).hexdigest()
        self.scopes = frozenset({'marketing.read', 'self.read', 'chatting.read', 'overview.read'}) | EXTRA
        self.profile = {'tenant':'main','owner':'Vincent','role':'owner','active':True,'task_owner_id':'ceo',
                        'marketing':True,'self_account_id':'personal-v','scopes':sorted(self.scopes),
                        'allowed_tools':['generation_batch_status','generation_batch_submit']}
        self.native = self.root/'workspace.sqlite'
        with closing(sqlite3.connect(self.native)) as db:
            db.execute('CREATE TABLE records(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))')
            db.executemany('INSERT INTO records VALUES(?,?,?)', (
                ('user','v',json.dumps({'id':'v','role':'owner'})),
                ('session',self.binding,json.dumps({'userId':'v','expires':(self.now+7200)*1000}))))
            db.commit()
        self.grants = self.root/'grants.sqlite'
        with closing(sqlite3.connect(self.grants)) as db:
            db.execute('CREATE TABLE grants(id TEXT,subject TEXT,binding TEXT,client_id TEXT,resource TEXT,scope TEXT,expires REAL,revoked INTEGER)')
            db.execute('INSERT INTO grants VALUES(?,?,?,?,?,?,?,0)',
                       ('grant-fixture','main.v',self.binding,'fixture-client','https://example.test/mcp',' '.join(sorted(self.scopes)),self.now+3600))
            db.commit()
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = self.key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        self.config = {'issuer':'https://example.test/oauth','audience':'https://example.test/mcp',
                       'public_keys':{'fixture':public},'principals':{'main.v':self.profile}}
        self.sso = ExistingSSO(self.config['principals'], {'main':self.native})
        self.sources = Sources()
        self.access = ExistingOwnerAccess(self.config,self.sso,self.grants,self.sources,
                                         approved_clients=('fixture-client',),enabled=True)
        self.authorization = self.token()

    def token(self, **changes):
        claims = {'iss':self.config['issuer'],'aud':self.config['audience'],'sub':'main.v','tenant':'main','owner':'Vincent',
                  'iat':self.now,'exp':self.now+300,'grant_id':'grant-fixture','scope':' '.join(sorted(self.scopes)), **changes}
        return 'Bearer '+jwt.encode(claims,self.key,algorithm='RS256',headers={'kid':'fixture'})

    def update(self, statement, params=(), *, native=False):
        with closing(sqlite3.connect(self.native if native else self.grants)) as db:
            db.execute(statement, params); db.commit()

    def snapshot(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir() if p.is_file()}


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='access-',dir=ROOT)
        self.f = Fixture(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def assertCode(self, code, call):
        with self.assertRaises(Exception) as e: call()
        self.assertEqual(getattr(e.exception,'code',None),code)
    def test_actual_sso_and_ro_grant_signed_request_approval_interfaces(self):
        before = self.f.snapshot()
        a = self.f.access
        self.assertNotIn('generation.run',self.f.sso.current('main.v',self.f.binding)['scopes'])
        with a.bind(self.f.authorization) as p:
            identity = a.verify(p,'generation_batch_status')
            self.assertEqual(identity.client_id,'fixture-client')
            self.assertEqual(identity.modes,frozenset({'generate'}))
            self.assertEqual(a.resolve(p,{'generation.read'}).subject,'main.v')
            bridge = ExistingSessionAccess(a,ExistingClients(a),a)
            access = bridge.for_principal(p,'paid_batch')
            self.assertEqual(access.client_id,'fixture-client')
        browser = ExistingSessionAccess(a,ExistingClients(a),a).for_browser('holeai_session='+self.f.cookie,'fixture-client','paid_batch')
        self.assertEqual(browser.subject,'main.v')
        self.assertGreater(self.f.sources.calls,0)
        self.assertEqual(before,self.f.snapshot())
    def test_old_read_token_does_not_gain_generation(self):
        old = 'marketing.read self.read chatting.read overview.read'
        with self.f.access.bind(self.f.token(scope=old)) as p:
            self.assertNotIn('generation.run',p.scopes)
            self.assertCode('insufficient_scope',lambda:self.f.access.resolve(p,{'generation.run'}))
            bridge = ExistingSessionAccess(self.f.access,ExistingClients(self.f.access),self.f.access)
            self.assertCode('current_scope_mapping_required',lambda:bridge.for_principal(p,'paid_batch'))
    def test_wrong_signature_issuer_audience_and_identity_rejected(self):
        for token in (self.f.token(iss='https://foreign.test'),self.f.token(aud='https://foreign.test'),
                      self.f.token(tenant='agency'),self.f.token(owner='Eleanor'),self.f.token(sub='main.e'),
                      self.f.token(exp=self.f.now-60)):
            self.assertCode('invalid_token',lambda:self.f.access.authenticate(token))
    def test_unapproved_or_revoked_grant_client_blocked(self):
        self.f.update('UPDATE grants SET client_id=?',('other-client',))
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
        self.f.update('UPDATE grants SET client_id=?,revoked=1',('fixture-client',))
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
    def test_disabled_removed_or_expired_native_session_blocked(self):
        self.f.update('UPDATE records SET data=? WHERE kind=?',(json.dumps({'id':'v','role':'owner','disabled':True}),'user'),native=True)
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
        self.f.update('UPDATE records SET data=? WHERE kind=?',(json.dumps({'id':'v','role':'owner'}),'user'),native=True)
        self.f.update('UPDATE records SET data=? WHERE kind=?',(json.dumps({'userId':'v','expires':1}),'session'),native=True)
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
    def test_original_request_required_and_no_forged_principal(self):
        p,_ = self.f.access.authenticate(self.f.authorization)
        self.assertCode('original_request_context_required',lambda:self.f.access.for_principal(p))
        with self.f.access.bind(self.f.authorization):
            self.assertCode('original_request_context_invalid',lambda:self.f.access.for_principal(replace(p,subject='main.e')))
            self.assertCode('tool_not_granted',lambda:self.f.access.verify(p,'future_tool'))
        self.assertCode('original_request_context_required',lambda:self.f.access.for_principal(p))
    def test_mid_request_revocation_and_generate_revocation_rechecked(self):
        with self.f.access.bind(self.f.authorization) as p:
            self.f.update('UPDATE grants SET revoked=1')
            self.assertCode('original_request_context_invalid',lambda:self.f.access.for_principal(p))
        self.f.update('UPDATE grants SET revoked=0')
        self.f.sources.active=False
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
    def test_configured_scope_mapping_never_expands_grant(self):
        self.f.update('UPDATE grants SET scope=?',('marketing.read self.read',))
        self.assertCode('invalid_token',lambda:self.f.access.authenticate(self.f.authorization))
        with self.f.access.bind(self.f.token(scope='marketing.read self.read')) as p:
            self.assertEqual(p.scopes,frozenset({'marketing.read','self.read'}))
    def test_browser_wrong_client_or_scope_cannot_select_broader_identity(self):
        bridge=ExistingSessionAccess(self.f.access,ExistingClients(self.f.access),self.f.access)
        self.assertCode('current_approved_client_grant_required',lambda:bridge.for_browser('holeai_session='+self.f.cookie,'other-client','paid_batch'))
        self.assertCode('existing_login_required',lambda:bridge.for_browser('holeai_session=bad','fixture-client','paid_batch'))
    def test_disabled_default_requires_no_database_or_key_access(self):
        a=ExistingOwnerAccess(self.f.config,self.f.sso,self.f.root/'missing.sqlite',self.f.sources,approved_clients=('fixture-client',))
        self.assertCode('owner_access_disabled',lambda:a.authenticate(self.f.authorization))
        self.assertFalse((self.f.root/'missing.sqlite').exists())
    def test_parallel_grant_cannot_keep_original_human_receipt_binding_current(self):
        a=self.f.access
        bridge=GrantBoundSessionAccess(a,ExistingClients(a),a)
        with a.bind(self.f.authorization) as p:
            original=bridge.for_principal(p,'paid_batch')
        self.f.update('INSERT INTO grants SELECT ?,subject,binding,client_id,resource,scope,expires+1,0 FROM grants',('parallel-grant',))
        self.f.update('UPDATE grants SET revoked=1 WHERE id=?',('grant-fixture',))
        latest=bridge.for_browser('holeai_session='+self.f.cookie,'fixture-client','paid_batch')
        self.assertNotEqual(original.session_hash,latest.session_hash)
        self.assertEqual((original.subject,original.client_id),(latest.subject,latest.client_id))


if __name__=='__main__': unittest.main()
