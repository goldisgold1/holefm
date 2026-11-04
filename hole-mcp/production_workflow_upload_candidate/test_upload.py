"""Real signed authority/browser decisions, native prototypes, private byte RPC.

Original providers and the remote upload transport are explicit local synthetic
fixtures. No live key, provider, network, listener or business data is touched.
"""
from contextlib import closing,contextmanager
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent;ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'oauth_discovery_candidate/payload'))
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from production_workflow_review_candidate import test_review as review_fixtures
from production_workflow_review_candidate.review import VaultWorkflowOriginals
from production_approval_candidate.contracts import ApprovalError,digest
from production_admission_candidate.native_admission import writer_admission,held_for
from .contracts import originals,target,MAX_BYTES
from .sources import WorkflowPins,NAMES,NATIVE
from .originals import WorkflowOriginals
from .runtime import WorkflowOriginalRuntime

class Admission:
    def __init__(self,root):self.root,self.lock,self.depth=root,threading.RLock(),0
    @contextmanager
    def __call__(self):
        with self.lock:
            self.depth+=1
            try:
                if sys.platform=='linux':
                    with writer_admission(self.root)():yield
                else:yield
            finally:self.depth-=1
    def held(self):return held_for(self.root) if sys.platform=='linux' else self.depth>0

class FixtureRuntime(WorkflowOriginalRuntime):
    def _worker(self):return HERE/'fixture_worker.mjs'
    def _configuration(self,*args):
        result=super()._configuration(*args);self.captured=copy.deepcopy(result);return result
    def _spawn(self,environment):
        environment={**environment,'WORKFLOW_FIXTURE_LOG':str(self.log),'WORKFLOW_FIXTURE_MODE':self.mode}
        if sys.platform=='linux':child=super()._spawn(environment)
        else:child=subprocess.Popen(['node','--experimental-transform-types','--disable-warning=ExperimentalWarning',str(self._worker())],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',env=environment)
        self.last_child=child;return child

class WorkflowUploadTests(unittest.TestCase):
    def setUp(self):
        actual_temp=tempfile.TemporaryDirectory
        def local(*args,**kwargs):kwargs['dir']=HERE;return actual_temp(*args,**kwargs)
        with patch('tempfile.TemporaryDirectory',local):self.b=review_fixtures.ReviewTests();self.b.setUp()
        self.addCleanup(self.b.tearDown);b=self.b
        self.admission=Admission(b.root);b.store.admission=self.admission
        (b.root/'state').mkdir();lock=b.root/'state/.production-admission.lock';lock.write_bytes(b'');os.chmod(lock,0o600)
        self.journal=b.root/'uploads.sqlite'
        with closing(sqlite3.connect(self.journal)) as db:db.executescript((ROOT/'production_bootstrap_candidate/upload-schema.sql').read_text())
        self.source=b.root/'native-source';(self.source/'server').mkdir(parents=True)
        for name in NATIVE:shutil.copyfile(ROOT/'production_combined_runtime_candidate/native_payload/server'/name,self.source/'server'/name)
        self.pins=WorkflowPins(self.source,{name:'0'*64 for name in NAMES})
        self.pins.expected={name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in self.pins.paths().items()}
        self.pins()
        # Ephemeral existing-key fixture; the runtime never constructs/provisions
        # Store/Keys, nor can it fall back to environment credentials.
        master,iv=b'\x07'*32,b'\x04'*12;encrypted=AESGCM(master).encrypt(iv,b'fixture-owner-upload-key-only',None)
        sealed={'iv':base64.b64encode(iv).decode(),'tag':base64.b64encode(encrypted[-16:]).decode(),
            'data':base64.b64encode(encrypted[:-16]).decode(),'last4':'only','setAt':int(time.time()*1000)}
        with closing(sqlite3.connect(b.auth.native)) as db,db:db.execute('INSERT INTO records VALUES(?,?,?)',('secret','key:wavespeed:workspace',json.dumps(sealed)))
        masterfile=b.root/'keys.secret';masterfile.write_text(base64.b64encode(master).decode());os.chmod(masterfile,0o600)
        self.runtime=self.make_runtime(FixtureRuntime,enabled=True,credential_reuse_enabled=True)
        self.runtime.log=b.root/'transfers.log';self.runtime.mode='ok'
        self.requested={'studio_plan_id':'studio-fixture'}
    def make_runtime(self,cls=WorkflowOriginalRuntime,**changes):
        return cls(self.b.native,self.b.service,self.pins,WorkflowOriginals(VaultWorkflowOriginals(self.b)),
            native_data=self.b.root,upload_journal=self.journal,native_admission_root=self.b.root,
            operator_upload_hosts=('uploads.example.org',),admission=self.admission,held_check=self.admission.held,**changes)
    def consent(self,requested=None,rid='upload-consent'):
        requested=requested or self.requested
        review=self.runtime.prepare(self.b.auth.authorization,requested,rid);self.b.approve(review);return review
    def execute(self,requested=None):return self.runtime.execute(self.b.auth.authorization,requested or self.requested)
    def transfers(self):return [json.loads(line) for line in self.runtime.log.read_text().splitlines()] if self.runtime.log.exists() else []
    def journal_rows(self):
        with closing(sqlite3.connect(self.journal)) as db:return db.execute('SELECT state,material_json FROM upload_results').fetchall()
    def bound(self,fn):
        with self.b.native.bind(self.b.auth.authorization) as p:return fn(p)
    def one_original(self,kind='image'):self.b.refs=[ref for ref in self.b.refs if ref['native_asset_id']==kind]
    def test_real_signed_browser_native_prototypes_generic_originals_and_internal_receipt(self):
        self.consent();result=self.execute()
        self.assertEqual(result['provider_upload_calls'],3);self.assertEqual(result['paid_generation_calls'],0)
        self.assertEqual([r['mime'] for r in self.transfers()],['image/png','video/mp4','audio/mpeg'])
        self.assertEqual([r['sha256'] for r in self.transfers()],[r['sha256'] for r in self.b.refs])
        for ref in self.b.refs:
            receipt=self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
            self.assertTrue(receipt['url'].startswith('https://uploads.example.org/'))
            self.assertEqual(receipt['native_asset_id'],ref['native_asset_id'])
        ref=self.b.refs[0]
        with self.b.service.store.read() as db:before=db.execute('SELECT count(*) FROM audit').fetchone()[0]
        first=self.bound(lambda p:self.runtime.record_input_provenance(p,ref['native_asset_id'],ref['sha256']))
        second=self.bound(lambda p:self.runtime.record_input_provenance(p,ref['native_asset_id'],ref['sha256']))
        self.assertEqual(first,second);self.assertTrue(first['audit_recorded'])
        with self.b.service.store.read() as db:self.assertEqual(db.execute('SELECT count(*) FROM audit').fetchone()[0],before+1)
        config=json.dumps(self.runtime.captured)
        for secret in [self.b.auth.authorization,'grant-fixture','fixture-owner-upload-key-only']:self.assertNotIn(secret,config)
        self.assertFalse(self.runtime.last_metrics['bearer_in_child_configuration'])
        self.assertFalse(self.runtime.last_metrics['raw_original_paths_in_child'])
        self.assertEqual(self.b.opened,self.b.closed)
    def test_replay_only_reuses_committed_original_receipt_without_new_post(self):
        self.one_original()
        self.consent();self.execute();count=len(self.transfers());second=self.execute()
        self.assertEqual(second['provider_upload_calls'],0);self.assertEqual(len(self.transfers()),count)
        self.assertEqual(len(self.journal_rows()),1)
    def test_byte_protocol_splits_large_owned_chunks_without_transforming(self):
        self.one_original('video')
        self.b.media['video']=b'opaque-video-original' *9000
        ref=self.b.refs[0];ref.update(bytes=len(self.b.media['video']),sha256=hashlib.sha256(self.b.media['video']).hexdigest())
        self.consent();self.execute()
        self.assertEqual(self.transfers()[0]['sha256'],ref['sha256']);self.assertEqual(self.transfers()[0]['bytes'],len(self.b.media['video']))
    def test_fixed_arbitrary_count_above_four_has_no_role_assumption(self):
        for i in range(2):
            aid='extra'+str(i);raw=('extra'+str(i)).encode();self.b.media[aid]=raw
            self.b.refs.append({'native_asset_id':aid,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
                'mime':'audio/mpeg','kind':'audio','metadata_revision':digest(aid)})
        self.consent();self.assertEqual(self.execute()['provider_upload_calls'],5)
    def test_missing_upload_consent_or_wrong_purpose_blocks_before_child(self):
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No child before consent')):
            with self.assertRaises(ApprovalError):self.execute()
            self.b.prepare('accept_workflow_plan',self.requested,'creative-only')
            with self.assertRaises(ApprovalError):self.execute()
        self.assertEqual(self.transfers(),[])
    def test_default_disabled_and_key_reuse_disabled_do_not_read_key_or_spawn(self):
        disabled=self.make_runtime()
        with patch.object(disabled,'_spawn',side_effect=AssertionError('Disabled child')),self.assertRaises(ApprovalError):disabled.execute(self.b.auth.authorization,self.requested)
        self.consent();self.runtime.credential_reuse=False
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No key grant')),self.assertRaises(ApprovalError):self.execute()
        self.assertEqual(self.transfers(),[])
    def test_lost_response_has_durable_uncertain_hold_and_never_retries(self):
        self.consent();self.runtime.mode='lost'
        with self.assertRaises(ApprovalError):self.execute()
        self.assertEqual(len(self.transfers()),1);self.assertEqual(self.journal_rows()[0][0],'uncertain')
        self.runtime.mode='ok'
        with self.assertRaises(ApprovalError):self.execute()
        self.assertEqual(len(self.transfers()),1)
        ref=self.b.refs[0]
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
    def test_redirect_or_unapproved_upload_destination_never_becomes_receipt(self):
        self.consent();self.runtime.mode='bad_host'
        with self.assertRaises(ApprovalError):self.execute()
        self.assertEqual(len(self.transfers()),1);self.assertEqual(self.journal_rows()[0][0],'uncertain')
    def test_original_grant_revocation_after_stream_before_post_denies_transfer(self):
        self.consent();check=self.runtime._check_original
        def revoke(*args,**kwargs):
            result=check(*args,**kwargs);self.b.auth.update('UPDATE grants SET revoked=1');return result
        with patch.object(self.runtime,'_check_original',side_effect=revoke),self.assertRaises(Exception):self.execute()
        self.assertEqual(self.transfers(),[])
        self.assertIsNotNone(self.runtime.last_child.poll());self.assertEqual(self.admission.depth,0)
    def test_revocation_after_remote_receipt_withholds_url_and_never_retries(self):
        self.consent();self.runtime.mode='delayed';done=threading.Event()
        def revoke():
            until=time.monotonic()+self.runtime.deadline+2
            while time.monotonic()<until and not done.wait(.01):
                if self.runtime.log.exists():self.b.auth.update('UPDATE grants SET revoked=1');return
        worker=threading.Thread(target=revoke);worker.start()
        try:
            with self.assertRaises(Exception):self.execute()
        finally:done.set();worker.join(timeout=1)
        self.assertEqual(len(self.transfers()),1)
        self.assertFalse(any(row[0]=='committed' for row in self.journal_rows()))
    def test_upload_ttl_and_source_change_block_existing_url(self):
        self.one_original()
        self.consent();self.execute();ref=self.b.refs[0]
        original_clock=self.b.service.clock;self.b.service.clock=lambda:original_clock()+1000
        with self.assertRaises(Exception):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
        self.b.service.clock=original_clock;self.b.changed=True
        with self.assertRaises(Exception):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
    def test_current_media_byte_drift_and_owner_mismatch_block(self):
        self.one_original()
        self.consent();self.execute();ref=self.b.refs[0];self.b.media['image']=b'changed'
        with self.assertRaises(Exception):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
        self.b.serve_tamper=True
        with self.assertRaises(Exception):self.execute()
    def test_exact_source_tamper_or_missing_preprovisioned_journal_blocks_before_child(self):
        self.consent();path=self.source/'server/store.ts';path.write_bytes(path.read_bytes()+b'\n// unreviewed\n')
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('Source before child')),self.assertRaises(ApprovalError):self.execute()
        missing=self.b.root/'never-created.sqlite'
        with self.assertRaises(Exception):WorkflowOriginalRuntime(self.b.native,self.b.service,self.pins,self.runtime.originals,
            native_data=self.b.root,upload_journal=missing,native_admission_root=self.b.root,enabled=True)
        self.assertFalse(missing.exists())
    def test_closed_target_count_mime_size_and_unknown_selectors(self):
        for value in [{'studio_plan_id':'one','native_plan_id':'two'},{'path':'anything'},{'batch_id':'x','job_id':'y','tenant':'other'}]:
            with self.assertRaises(Exception):target(value)
        for rows in [[],self.b.refs*11,[{**self.b.refs[0],'bytes':MAX_BYTES+1}],[{**self.b.refs[0],'mime':'application/octet-stream'}],
            [{**self.b.refs[0],'url':'https://anywhere.invalid'}]]:
            with self.assertRaises(Exception):originals(rows)
    def test_production_runtime_rejects_windows_instead_of_unprotected_exec(self):
        if sys.platform=='linux':self.skipTest('Windows-specific fail-closed check')
        runtime=self.make_runtime(enabled=True,credential_reuse_enabled=True)
        with self.assertRaisesRegex(ApprovalError,'linux_parent_death_guard'):runtime._spawn({})

    def test_another_original_grant_cannot_reuse_prior_receipt_or_upload_consent(self):
        self.one_original()
        self.consent();self.execute();before=len(self.transfers());ref=self.b.refs[0]
        self.b.auth.update('INSERT INTO grants SELECT ?,subject,binding,client_id,resource,scope,expires,0 FROM grants WHERE id=?',('parallel','grant-fixture'))
        self.b.auth.update("UPDATE grants SET revoked=1 WHERE id='grant-fixture'")
        self.b.auth.authorization=self.b.auth.token(grant_id='parallel')
        with self.assertRaises(Exception):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No child under a different grant')),self.assertRaises(Exception):self.execute()
        self.assertEqual(len(self.transfers()),before)

    def test_loaded_dependency_path_cannot_point_to_untested_reference_copy(self):
        import production_runtime_candidate.runtime as original_runtime
        with patch.object(original_runtime,'__file__',str(self.b.root/'reference/runtime.py')),self.assertRaises(ApprovalError):self.pins()

    def test_explicit_browser_upload_revocation_blocks_committed_url_and_new_execution(self):
        self.one_original()
        review=self.consent();self.execute();ref=self.b.refs[0];count=len(self.transfers())
        def revoke(p):
            row=self.b.service._pending(review['review_id']);access=self.b.service.access.for_principal(p,'authorize_workflow_upload')
            with self.b.store.transaction() as db:self.b.store.revoke(db,row,access,'owner_revoked',self.b.service._now())
        self.bound(revoke)
        with self.assertRaises(Exception):self.bound(lambda p:self.runtime.read_upload_receipt(p,ref['native_asset_id'],ref['sha256']))
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No child after revoked consent')),self.assertRaises(Exception):self.execute()
        self.assertEqual(len(self.transfers()),count)

    def test_different_review_admission_or_missing_host_allowlist_blocks_before_child(self):
        self.consent()
        shared=self.b.store.admission;self.b.store.admission=lambda:threading.RLock()
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No child with split fences')),self.assertRaises(ApprovalError):self.execute()
        self.b.store.admission=shared;self.runtime.hosts=()
        with patch.object(self.runtime,'_spawn',side_effect=AssertionError('No upload before host configuration')),self.assertRaises(ApprovalError):self.execute()

if __name__=='__main__':unittest.main()
