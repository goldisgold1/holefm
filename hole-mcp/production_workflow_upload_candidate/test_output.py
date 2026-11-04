"""Actual root ledger/accepted-output reader plus generic private transfer."""
from contextlib import contextmanager,closing
import copy
import hashlib
from pathlib import Path
import sqlite3
import sys
import unittest

from . import test_upload as fixtures
from .contracts import FIELDS
from .originals import WorkflowOriginals
from production_workflow_gateway_candidate.originals import LedgerOriginals,AcceptedOutputOriginals
from production_workflow_review_candidate.review import VaultWorkflowOriginals

class OutputUploadTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.WorkflowUploadTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        f=self.f;self.b=f.b;self.runtime=f.runtime
        self.job_id='job_'+'a'*32;self.batch_id='batch_'+'b'*32;self.aid='output_'+self.job_id
        raw=b'exact synthetic accepted intermediate image';self.sha=hashlib.sha256(raw).hexdigest()
        self.ledger=self.b.root/'ledger.sqlite';root=self.b.root/'collected';(root/'partition').mkdir(parents=True)
        (root/'partition'/self.sha).write_bytes(raw)
        with closing(sqlite3.connect(self.ledger)) as db,db:
            db.executescript('CREATE TABLE jobs(id TEXT,batch_id TEXT,state TEXT,resolved_fingerprint TEXT,provider_task_id TEXT,qa_report TEXT); CREATE TABLE batches(id TEXT,digest TEXT); CREATE TABLE job_assets(job_id TEXT,ordinal INTEGER,sha256 TEXT); CREATE TABLE assets(tenant TEXT,subject TEXT,sha256 TEXT,size INTEGER,mime TEXT);')
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?)',(self.job_id,self.batch_id,'qa_pass','f'*64,'native-provider-result','qa-fixture'))
            db.execute('INSERT INTO batches VALUES(?,?)',(self.batch_id,'b'*64))
            db.execute('INSERT INTO job_assets VALUES(?,?,?)',(self.job_id,0,self.sha))
            db.execute('INSERT INTO assets VALUES(?,?,?,?,?)',('main','main.v',self.sha,len(raw),'image/png'))
        self.report={'request_fingerprint':'f'*64,'asset_sha256':self.sha,'verdict':'PASS','decision':'ACCEPT_OUTPUT'}
        fixture=self
        class Engine:
            class Assets:
                def partition(self,tenant,subject):
                    if (tenant,subject)!=('main','main.v'):raise ValueError('owner')
                    return 'partition'
            assets=Assets()
            @contextmanager
            def _read(self):
                with closing(sqlite3.connect(fixture.ledger)) as db:db.row_factory=sqlite3.Row;yield db
            def _job(self,db,p,job_id):
                if (p.tenant,p.subject)!=('main','main.v') or job_id!=fixture.job_id:raise ValueError('owner')
                return db.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone()
            def _batch(self,db,p,batch_id):return db.execute('SELECT * FROM batches WHERE id=?',(batch_id,)).fetchone()
            class Authority:
                def qa_report(self,p,reference):
                    fixture.b.native.for_principal(p)
                    if reference!='qa-fixture':raise ValueError('qa')
                    return copy.deepcopy(fixture.report)
            authority=Authority()
        engine=Engine();engine.assets.root=root
        self.outputs=AcceptedOutputOriginals(LedgerOriginals(engine,self.b.native.resolve,enabled=True))
        self.runtime.originals=WorkflowOriginals(VaultWorkflowOriginals(self.b),self.outputs)
        def describe(p):
            handle=self.outputs.open_original(p,self.aid)
            try:return {k:handle.receipt[k] for k in FIELDS}
            finally:handle.close()
        self.ref=self.f.bound(describe);self.b.refs=[self.ref]
        self.f.requested={'batch_id':self.batch_id,'job_id':self.job_id}
    def test_actual_accepted_ledger_original_needs_separate_upload_consent(self):
        with self.assertRaises(Exception):self.f.execute()
        creative=self.b.prepare('accept_workflow_plan',{'native_plan_id':'prior-native-plan'},'creative-only')
        self.b.approve(creative)
        with self.assertRaises(Exception):self.f.execute()
        self.f.consent();result=self.f.execute();self.assertEqual(result['provider_upload_calls'],1)
        self.assertEqual(self.f.transfers()[0]['sha256'],self.sha)
        receipt=self.f.bound(lambda p:self.runtime.read_upload_receipt(p,self.aid,self.sha))
        self.assertEqual(receipt['kind'],'image');self.assertEqual(receipt['native_asset_id'],self.aid)
    def test_pending_failed_or_changed_qa_output_never_becomes_upload_original(self):
        self.f.consent()
        with closing(sqlite3.connect(self.ledger)) as db,db:db.execute("UPDATE jobs SET state='qa_fail'")
        with self.assertRaises(Exception):self.f.execute()
        self.assertEqual(self.f.transfers(),[])
        with closing(sqlite3.connect(self.ledger)) as db,db:db.execute("UPDATE jobs SET state='qa_pass'")
        self.report['verdict']='FAIL'
        with self.assertRaises(Exception):self.f.execute()
        self.assertEqual(self.f.transfers(),[])
    def test_exact_saved_output_hash_is_required_even_with_pass_qa_metadata(self):
        self.f.consent()
        root=self.outputs.outputs.engine.assets.root
        (root/'partition'/self.sha).write_bytes(b'not the saved accepted bytes')
        with self.assertRaises(Exception):self.f.execute()
        self.assertEqual(self.f.transfers(),[])

if __name__=='__main__':unittest.main()
