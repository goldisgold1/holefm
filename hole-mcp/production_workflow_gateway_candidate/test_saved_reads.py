"""Actual signed/browser/SQLite receipt validation stays pure on source drift."""
import hashlib
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from production_workflow_review_candidate.test_review import ReviewTests
from production_approval_candidate.http_component import PREFIX
from production_approval_candidate.contracts import ApprovalError
from .saved_reads import install_saved_read_policy,check_saved_read_policy
from .browser_http import FullOriginalVideoPreview

ROOT=Path(__file__).resolve().parent.parent


class SavedReadTests(unittest.TestCase):
    def setUp(self):
        self.f=ReviewTests()
        original=tempfile.TemporaryDirectory
        with patch('production_workflow_review_candidate.test_review.tempfile.TemporaryDirectory',
                side_effect=lambda **_:original(prefix='sr-',dir=ROOT)):
            self.f.setUp()
        self.addCleanup(self.f.tearDown)
        install_saved_read_policy(self.f.service)
        check_saved_read_policy(self.f.service)
    def test_stale_current_receipt_denies_without_revocation_audit_or_journal_write(self):
        target={'native_plan_id':'native-fixture'}
        review=self.f.prepare('accept_workflow_plan',target);self.f.approve(review)
        before=self.f.database.read_bytes();self.f.changed=True
        with self.assertRaisesRegex(ApprovalError,'review_source_changed'):
            self.f.bound(lambda p:self.f.service.require_current(p,'accept_workflow_plan',target))
        self.assertEqual(before,self.f.database.read_bytes())
        self.f.changed=False
        self.assertTrue(self.f.bound(lambda p:self.f.service.require_current(p,'accept_workflow_plan',target))['reference'].startswith('human_'))
        self.assertEqual(before,self.f.database.read_bytes())
    def test_actual_browser_prepare_and_decision_keep_native_transactions(self):
        review=self.f.prepare();before=self.f.audit_count();form,_=self.f.form(review)
        self.assertGreater(self.f.audit_count(),before)
        result=self.f.request(self.f.http,PREFIX+review['review_id'],'POST',{**form,'decision':'approve'})
        self.assertEqual(result.status,200)
        proof=self.f.bound(lambda p:self.f.service.require_current(p,'authorize_workflow_upload',{'studio_plan_id':'studio-fixture'}))
        self.assertTrue(proof['reference'].startswith('human_'))
    def test_single_range_returns_full_owned_original_hash_without_audit(self):
        review=self.f.prepare();ref=self.f.refs[1]
        path='/production/workflow-originals/'+review['review_id']+'/video/'+ref['sha256']
        component=FullOriginalVideoPreview(self.f.preview);before=self.f.audit_count()
        for header in ('bytes=0-','bytes=1-4','bytes=-4'):
            response=self.f.request(component,path,Range=header)
            self.assertEqual(response.status,200)
            raw=b''.join(response.body)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),ref['sha256'])
        self.assertEqual(self.f.audit_count(),before)
        self.assertEqual(self.f.opened,self.f.closed)
        for header in ('bytes=0-2,4-5','bytes=9-1','items=0-2','bytes=-0'):
            self.assertEqual(self.f.request(component,path,Range=header).status,400)


if __name__=='__main__':unittest.main(verbosity=2)
