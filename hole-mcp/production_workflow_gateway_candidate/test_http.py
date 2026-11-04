"""Actual browser/cookie/current source through the closed purpose mux."""
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import production_workflow_review_candidate.test_review as fixture
from production_approval_candidate.http_component import Request,PREFIX,response
from .browser_http import FullOriginalVideoPreview
from .http import WorkflowHTTP
from .saved_reads import install_saved_read_policy

ROOT=Path(__file__).resolve().parent.parent


class WorkflowHTTPTests(unittest.TestCase):
    def setUp(self):
        original=tempfile.TemporaryDirectory;self.f=fixture.ReviewTests()
        with patch.object(fixture.tempfile,'TemporaryDirectory',side_effect=lambda **_:original(prefix='wh-',dir=ROOT)):
            self.f.setUp()
        self.addCleanup(self.f.tearDown);install_saved_read_policy(self.f.service)
        outer=self
        class Paid:
            service=SimpleNamespace(store=self.f.store)
            def handle(s,request):raise AssertionError('A workflow purpose must never use the paid handler')
        self.paid=Paid();self.guards=0
        def check():self.guards+=1
        self.mux=WorkflowHTTP(self.f.http,self.paid,FullOriginalVideoPreview(self.f.preview),enabled=True,check_sources=check)

    def test_actual_workflow_purpose_in_shared_paid_store_is_not_a_false_collision(self):
        prepared=self.f.prepare('accept_workflow_plan',{'native_plan_id':'native-fixture'})
        page=self.f.request(self.mux,PREFIX+prepared['review_id']);self.assertEqual(page.status,200)
        parsed=fixture.Form();parsed.feed(page.body.decode())
        decided=self.f.request(self.mux,PREFIX+prepared['review_id'],'POST',{**parsed.fields,'decision':'approve'})
        self.assertEqual(decided.status,200)
        proof=self.f.bound(lambda p:self.f.service.require_current(p,'accept_workflow_plan',{'native_plan_id':'native-fixture'}))
        self.assertTrue(proof['reference'].startswith('human_'))
        self.f.auth.update('UPDATE grants SET revoked=1')
        self.assertEqual(self.f.request(self.mux,PREFIX+prepared['review_id']).status,403)

    def test_preview_range_remains_original_and_selector_or_bearer_is_denied(self):
        prepared=self.f.prepare();ref=self.f.refs[1]
        path='/production/workflow-originals/'+prepared['review_id']+'/video/'+ref['sha256']
        before=self.f.audit_count();out=self.f.request(self.mux,path,Range='bytes=0-')
        self.assertEqual(out.status,200);self.assertEqual(hashlib.sha256(b''.join(out.body)).hexdigest(),ref['sha256'])
        self.assertEqual(self.f.audit_count(),before)
        self.assertEqual(self.f.request(self.mux,path+'?tenant=other').status,404)
        self.assertEqual(self.f.request(self.mux,path,Authorization=self.f.auth.authorization).status,400)

    def test_unknown_routes_and_inactive_mux_do_not_open_service_or_create_proof(self):
        before=self.f.database.read_bytes()
        self.assertEqual(self.f.request(self.mux,'/production/review/review_'+'0'*32).status,404)
        self.assertEqual(self.f.request(self.mux,'/production/review/../../etc/passwd').status,404)
        disabled=WorkflowHTTP(None,None,None,check_sources=lambda:(_ for _ in ()).throw(AssertionError('disabled source read')))
        self.assertEqual(disabled.handle(Request('GET','/production/review/review_'+'0'*32,())).status,404)
        self.assertEqual(self.f.database.read_bytes(),before)

    def test_source_error_never_exposes_private_detail_or_original_bearer(self):
        self.mux.check=lambda:(_ for _ in ()).throw(ValueError('PRIVATE hidden detail '+self.f.auth.authorization))
        out=self.f.request(self.mux,'/production/review/review_'+'0'*32)
        self.assertEqual(out.status,503);self.assertNotIn(b'PRIVATE',out.body);self.assertNotIn(self.f.auth.authorization.encode(),out.body)


if __name__=='__main__':unittest.main(verbosity=2)
