"""Actual generic owner browser final release + real frozen core composition.

Media, codec/probe observations and the already accepted master are explicitly
synthetic fixtures. Signed identity, current original grants, nonce/CSRF journal,
native scorer, local render ledger and final release code execute for real.
"""
from contextlib import closing
from html.parser import HTMLParser
import copy
import sqlite3
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'full_shared_patch/connector'))
from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_approval_candidate.store import SCHEMA
from production_approval_candidate.http_component import PREFIX
from production_workflow_review_candidate.review import WorkflowAccess,WorkflowApprovalStore,WorkflowReviewSource,WorkflowReviewService,WorkflowReviewHTTP
from production_workflow_gateway_candidate.projector import WorkflowProjector,WorkflowReports
from production_workflow_gateway_candidate.originals import WorkflowOriginals
from . import test_rv_review as rv_fixture
from .rv_originals import RVWorkflowOriginals
from .review_mux import RVWorkflowReviewHTTP


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.rv=rv_fixture.RVReviewTests('test_separate_actual_browser_approval_then_three_local_edits_no_paid_call')
        self.rv.setUp();self.addCleanup(self.rv.tearDown)
        rv=self.rv
        path=rv.root/'workflow-reviews.sqlite'
        with closing(sqlite3.connect(path)) as db:db.executescript(SCHEMA)
        self.originals=RVWorkflowOriginals(WorkflowOriginals(None,rv.outputs),rv.originals)
        self.projector=WorkflowProjector(rv.native,None,None,None,self.originals,None,None,rv.app,lambda:rv.lock,rv_exports=rv.exports,enabled=True)
        self.store=WorkflowApprovalStore(path,admission=lambda:rv.lock)
        base=GrantBoundSessionAccess(rv.native,ExistingClients(rv.native),rv.native)
        self.reviews=WorkflowReviewService(self.store,WorkflowAccess(base),WorkflowReviewSource(self.projector,rv.native.principal),native_access=rv.native,enabled=True)
        self.http=WorkflowReviewHTTP(self.reviews,public_origin='https://example.test',enabled=True)
        self.mux=RVWorkflowReviewHTTP(self.http,rv.http,rv.preview,enabled=True)
        self.reports=WorkflowReports(rv.app,self.reviews,rv.master_qa)
        rv.auth.release_report=self.reports.release_report

    def completed_pack(self):
        rv=self.rv;draft=rv.draft();edit=rv.prepare(draft);rv.accept(edit);run=rv.render(draft)
        locks=rv.provider.compiler.sources.get('core/production_qa.py','required_checks')({'production_route':{'method':'wan_first_frame'},'intent':'direct_copy','needs_captions':True})
        checks={label:{key:{'status':'PASS','observation':'Synthetic evidence draft, awaiting actual fixture owner decision','evidence_refs':['timecode@0-8']} for key in locks} for label in 'ABC'}
        rv.bound(lambda p:rv.exports.create_inspection_draft(p,{'batch_id':rv.plan['batch_id'],'run_id':run['run_id'],'expected_draft_revision':0,'checks':checks,'request_id':'full-pack-inspection'}))
        return run

    def test_exact_rv_pack_preview_then_genuine_final_browser_receipt_and_core_release(self):
        rv=self.rv;run=self.completed_pack()
        target={'batch_id':rv.plan['batch_id']}
        prepared=rv.bound(lambda p:self.reviews.prepare(p,'workflow_release',target,'final-pack-release'))
        with self.assertRaises(Exception):rv.bound(lambda p:self.reviews.require_current(p,'workflow_release',target))
        page=rv.request(self.mux,PREFIX+prepared['review_id']);self.assertEqual(page.status,200,page.body)
        self.assertIn(b'Confirm exact workflow release evidence',page.body)
        self.assertIn(b'rvoutput_',page.body);self.assertIn(run['variants'][0]['sha256'].encode(),page.body)
        parsed=rv_fixture.Form();parsed.feed(page.body.decode())
        approved=rv.request(self.mux,PREFIX+prepared['review_id'],'POST',{**parsed.fields,'decision':'approve'})
        self.assertEqual(approved.status,200,approved.body)
        proof=rv.bound(lambda p:self.reviews.require_current(p,'workflow_release',target))
        report=rv.bound(lambda p:self.reports.release_report(p,proof['reference']))
        self.assertTrue(report['export_verified']);self.assertEqual(report['accepted_asset_hashes'],[rv.master_review.asset_sha256])
        with rv.app._read() as db:revision=rv.app._batch(db,rv_fixture.P,rv.plan['batch_id'])['revision']
        result=rv.bound(lambda p:rv.app.release(p,rv.plan['batch_id'],proof['reference'],revision,'release-record'))
        self.assertEqual(result['state'],'released')
        self.assertEqual(len(rv.transport.calls),1);self.assertEqual(len(rv.ffmpeg.calls),3)
        self.assertIs(proof['proposal']['details']['published'],False)
        self.assertIs(proof['proposal']['details']['exports']['export_verified'],False) # evidence itself never became approval
        mime,chunks=rv.bound(lambda p:self.originals.asset(p,'rvoutput_'+run['run_id']+'_A'))
        # Consume inside original-request binding just like the actual delivery middleware.
        content=rv.bound(lambda p:b''.join(chunks));self.assertEqual(mime,'video/mp4');self.assertTrue(content)

    def test_changed_pack_observation_or_revoked_edit_invalidates_final_browser_receipt(self):
        rv=self.rv;self.completed_pack();target={'batch_id':rv.plan['batch_id']}
        prepared=rv.bound(lambda p:self.reviews.prepare(p,'workflow_release',target,'final-pack-release'))
        page=rv.request(self.mux,PREFIX+prepared['review_id']);parsed=rv_fixture.Form();parsed.feed(page.body.decode())
        self.assertEqual(rv.request(self.mux,PREFIX+prepared['review_id'],'POST',{**parsed.fields,'decision':'approve'}).status,200)
        proof=rv.bound(lambda p:self.reviews.require_current(p,'workflow_release',target))
        with rv.store.read() as db:edit=db.execute("SELECT id FROM pending WHERE purpose='accept_local_rv_plan'").fetchone()[0]
        rv.bound(lambda p:rv.reviews.revoke(p,edit))
        with self.assertRaises(Exception):rv.bound(lambda p:self.reports.release_report(p,proof['reference']))
        self.assertEqual(len(rv.transport.calls),1);self.assertEqual(len(rv.ffmpeg.calls),3)


if __name__=='__main__':unittest.main()
