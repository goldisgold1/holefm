"""Real signed original grant/native SSO + frozen review HTTP/SQLite machinery.

Vault/projection/probe/inspection are explicitly synthetic fixtures. No actual
human review, visual QA, provider or native application operation is claimed.
"""
from contextlib import closing, contextmanager
import copy
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"full_shared_patch/connector"))
from production_access_candidate.test_access import Fixture
from production_access_candidate.access import ExistingClients,GrantBoundSessionAccess
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_approval_candidate.contracts import ApprovalError,digest
from production_approval_candidate.http_component import Request,PREFIX
from production_approval_candidate.store import SCHEMA
from .review import WorkflowAccess,WorkflowApprovalStore,WorkflowReviewSource,WorkflowReviewService,WorkflowReviewHTTP,WorkflowOriginalPreviewHTTP,VaultWorkflowOriginals,VideoReviewAdapter,effects,validate_target
from .tools import WorkflowReviewTools,descriptor


class Form(HTMLParser):
    def __init__(self):super().__init__();self.fields={}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="input":self.fields[a["name"]]=a["value"]


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="workflow-review-synthetic-");self.root=Path(self.temp.name)
        self.auth=Fixture(self.root)
        self.native=BrowserBoundOwnerAccess(self.auth.config,self.auth.sso,self.auth.grants,self.auth.sources,approved_clients=("fixture-client",),enabled=True)
        self.database=self.root/"review.sqlite"
        with closing(sqlite3.connect(self.database)) as db:db.executescript(SCHEMA)
        self.lock=threading.RLock() # synthetic admission, not real Linux evidence
        self.store=WorkflowApprovalStore(self.database,admission=lambda:self.lock)
        self.base=GrantBoundSessionAccess(self.native,ExistingClients(self.native),self.native)
        self.access=WorkflowAccess(self.base)
        self.media={"image":b"synthetic-image","video":b"synthetic-video","audio":b"synthetic-audio"}
        self.refs=[{"native_asset_id":kind,"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data),"mime":{"image":"image/png","video":"video/mp4","audio":"audio/mpeg"}[kind],"kind":kind,"metadata_revision":digest(kind)} for kind,data in self.media.items()]
        self.changed=False;self.opened=0;self.closed=0;self.serve_tamper=False
        self.source=WorkflowReviewSource(self,self.native.principal)
        self.service=WorkflowReviewService(self.store,self.access,self.source,native_access=self.native,enabled=True)
        self.http=WorkflowReviewHTTP(self.service,public_origin="https://example.test",enabled=True)
        self.preview=WorkflowOriginalPreviewHTTP(self.service,VaultWorkflowOriginals(self),public_origin="https://example.test",enabled=True)

    def tearDown(self):self.temp.cleanup()

    @contextmanager
    def guard(self,p,purpose,target,*,phase):
        with self.lock:
            self.assertEqual((p.tenant,p.subject),("main","main.v"))
            details={"instruction":"Exact synthetic fixture only"}
            if purpose=="workflow_output_qa":
                details={"job_id":target["job_id"],"resolved_fingerprint":"f"*64,"asset_sha256":target["asset_sha256"],"inspection":{"output_id":target["job_id"],"execution_concept_id":"EC-fixture","checks":{}},"probe":{"asset_sha256":target["asset_sha256"],"width":720,"height":1280,"duration_ms":10000,"probe_reference":"probe-fixture"}}
            proposal={"schema":"production-workflow-review.v1","purpose":purpose,"owner":{"tenant":p.tenant,"subject":p.subject},"target":target,"details":details,"originals":self.refs}
            view={"task":{"id":"fixture-task"},"brief":"Fixture only; no real QA", "native_plan":{"id":"fixture-plan"},"ordered_subset":self.refs,"costs":{"paid_approval":False},"caps":{"dispatch":False},"instruction":details,"effects":effects(purpose)}
            yield {"proposal":proposal,"view":view,"source":{"source_digest":digest("changed" if self.changed else "source")}}

    def open_original(self,p,asset_id):
        ref=next(copy.deepcopy(r) for r in self.refs if r["native_asset_id"]==asset_id)
        self.opened+=1;outer=self
        class Handle:
            receipt={"schema":"native-vault-original.v1","tenant":p.tenant,"subject":p.subject,"user_id":"v",**ref,"original_bytes_verified":True,"ownership_verified":True,"provider_called":False,"upload_authorized":False,"duration_seconds":None,"duration_verified":False}
            def chunks(s):yield outer.media[asset_id]
            def close(s):outer.closed+=1
        if self.serve_tamper:Handle.receipt["subject"]="main.other"
        return Handle()

    def bound(self,fn):
        with self.native.bind(self.auth.authorization) as p:return fn(p)

    def prepare(self,purpose="authorize_workflow_upload",target=None,rid="prepare"):
        if target is None:target={"studio_plan_id":"studio-fixture"}
        return self.bound(lambda p:self.service.prepare(p,purpose,target,rid))

    def request(self,component,path,method="GET",form=None,**changes):
        data=urlencode(form).encode() if form is not None else b""
        headers={"Host":"example.test","Cookie":"holeai_session="+self.auth.cookie}
        if method=="POST":headers.update({"Origin":"https://example.test","Content-Type":"application/x-www-form-urlencoded","Content-Length":str(len(data))})
        headers.update(changes)
        return component.handle(Request(method,path,tuple(headers.items()),data))

    def form(self,review):
        page=self.request(self.http,PREFIX+review["review_id"]);self.assertEqual(page.status,200,page.body)
        parser=Form();parser.feed(page.body.decode());return parser.fields,page

    def approve(self,review):
        form,page=self.form(review)
        result=self.request(self.http,PREFIX+review["review_id"],"POST",{**form,"decision":"approve"});self.assertEqual(result.status,200,result.body)
        return form,page

    def audit_count(self):
        with self.store.read() as db:return db.execute("SELECT count(*) FROM audit").fetchone()[0]

    def test_prepare_preview_image_video_audio_has_no_decision_or_journal_writes(self):
        review=self.prepare();before=self.audit_count()
        for ref in self.refs:
            path="/production/workflow-originals/"+review["review_id"]+"/"+ref["native_asset_id"]+"/"+ref["sha256"]
            out=self.request(self.preview,path);self.assertEqual(out.status,200);self.assertEqual(b"".join(out.body),self.media[ref["native_asset_id"]])
            head=self.request(self.preview,path,"HEAD");self.assertEqual(head.status,200);self.assertEqual(tuple(head.body),())
        self.assertEqual(self.audit_count(),before);self.assertEqual(self.opened,self.closed)
        with self.assertRaisesRegex(ApprovalError,"receipt_missing"):self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}))
        self.assertFalse(review["decision_recorded"])

    def test_all_four_real_frozen_browser_decisions_produce_exact_current_purpose_receipt(self):
        for i,(purpose,target) in enumerate([("authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}),("accept_workflow_plan",{"native_plan_id":"native-fixture"}),("workflow_output_qa",{"batch_id":"batch-fixture","job_id":"job-fixture","asset_sha256":self.refs[1]["sha256"]}),("workflow_release",{"batch_id":"batch-fixture"})]):
            review=self.prepare(purpose,target,"review-"+str(i));form,page=self.approve(review)
            self.assertIn(b"<video",page.body);self.assertIn(b"<audio",page.body)
            proof=self.bound(lambda p:self.service.require_current(p,purpose,target));self.assertEqual(proof["proposal"]["target"],target);self.assertTrue(proof["reference"].startswith("human_"))
            again=self.request(self.http,PREFIX+review["review_id"],"POST",{**form,"decision":"approve"});self.assertEqual(again.status,200)
            with self.assertRaises(ApprovalError):self.bound(lambda p:self.service.current_reference(p,proof["reference"],"paid_batch"))

    def test_wrong_origin_csrf_nonce_and_model_approved_boolean_cannot_decide(self):
        review=self.prepare();form,_=self.form(review)
        wrong={**form,"decision":"approve","csrf":"x"*43}
        self.assertEqual(self.request(self.http,PREFIX+review["review_id"],"POST",wrong).status,403)
        self.assertEqual(self.request(self.http,PREFIX+review["review_id"],"POST",{**form,"decision":"approve"},Origin="https://evil.invalid").status,403)
        with self.assertRaises(ApprovalError):self.prepare(target={"studio_plan_id":"studio-fixture","approved":True},rid="bad")
        with self.assertRaises(ApprovalError):self.prepare(target={"studio_plan_id":"one","native_plan_id":"two"},rid="ambiguous")

    def test_tamper_and_source_drift_previews_are_read_only_and_current_receipts_revoke(self):
        review=self.prepare();self.approve(review);self.changed=True;before=self.audit_count()
        ref=self.refs[0];path="/production/workflow-originals/"+review["review_id"]+"/image/"+ref["sha256"]
        self.assertEqual(self.request(self.preview,path).status,409);self.assertEqual(self.audit_count(),before)
        with self.assertRaisesRegex(ApprovalError,"source_changed"):self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}))
        self.assertGreater(self.audit_count(),before)

    def test_original_grant_session_native_generate_and_owner_revocation_are_current(self):
        review=self.prepare();self.approve(review)
        self.auth.update("UPDATE grants SET revoked=1")
        with self.assertRaises(Exception):self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}))
        self.assertEqual(self.request(self.http,PREFIX+review["review_id"]).status,403)

    def test_parallel_new_grant_cannot_preserve_old_receipt_cookie_binding(self):
        review=self.prepare();self.approve(review)
        self.auth.update("INSERT INTO grants SELECT ?,subject,binding,client_id,resource,scope,expires+1,0 FROM grants",("parallel",))
        self.auth.update("UPDATE grants SET revoked=1 WHERE id='grant-fixture'")
        self.assertEqual(self.request(self.http,PREFIX+review["review_id"]).status,403)

    def test_old_read_only_token_missing_qa_and_wrong_tenant_cannot_gain_purposes(self):
        old=self.auth.token(scope="marketing.read self.read chatting.read overview.read")
        with self.native.bind(old) as p:
            with self.assertRaises(Exception):self.service.prepare(p,"authorize_workflow_upload",{"studio_plan_id":"x"},"old")
        with self.assertRaises(ApprovalError):validate_target("workflow_output_qa",{"batch_id":"x","job_id":"y","asset_sha256":"not-a-hash"})
        self.auth.update("UPDATE grants SET scope=?",(" ".join(sorted(self.auth.scopes-{"generation.qa"})),))
        self.auth.authorization=self.auth.token(scope=" ".join(sorted(self.auth.scopes-{"generation.qa"})))
        with self.assertRaisesRegex(ApprovalError,"qa_scope"):self.prepare("workflow_release",{"batch_id":"x"})

    def test_denial_expiry_and_fake_or_superseded_reference_never_current(self):
        review=self.prepare();form,_=self.form(review)
        self.assertEqual(self.request(self.http,PREFIX+review["review_id"],"POST",{**form,"decision":"deny"}).status,200)
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}))
        another=self.prepare(rid="another");self.approve(another);self.service.clock=lambda:self.auth.now+1000
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",{"studio_plan_id":"studio-fixture"}))

    def test_durable_creative_qa_release_survive_ui_ttl_but_upload_and_new_decision_do_not(self):
        purposes=[("accept_workflow_plan",{"native_plan_id":"native-fixture"}),("workflow_output_qa",{"batch_id":"batch-fixture","job_id":"job-fixture","asset_sha256":self.refs[1]["sha256"]}),("workflow_release",{"batch_id":"batch-fixture"}),("authorize_workflow_upload",{"studio_plan_id":"studio-fixture"})]
        proofs=[]
        for i,(purpose,target) in enumerate(purposes):
            review=self.prepare(purpose,target,"durable-"+str(i));self.approve(review)
            proofs.append(self.bound(lambda p:self.service.require_current(p,purpose,target)))
        pending=self.prepare("accept_workflow_plan",{"native_plan_id":"pending"},"late")
        form,_=self.form(pending)
        self.service.clock=lambda:self.auth.now+1000
        for i,(purpose,target) in enumerate(purposes[:3]):
            current=self.bound(lambda p:self.service.require_current(p,purpose,target))
            self.assertEqual(current,proofs[i]);self.assertLess(current["expires_at"],self.service.clock())
        with self.assertRaises(ApprovalError):self.bound(lambda p:self.service.require_current(p,*purposes[-1]))
        self.assertEqual(self.request(self.http,PREFIX+pending["review_id"],"POST",{**form,"decision":"approve"}).status,410)
        self.auth.sources.active=False
        for purpose,target in purposes[:3]:
            with self.assertRaises(Exception):self.bound(lambda p:self.service.require_current(p,purpose,target))

    def test_native_session_and_owner_changes_invalidate_durable_receipt(self):
        target={"native_plan_id":"native-fixture"}
        review=self.prepare("accept_workflow_plan",target);self.approve(review)
        for changed in ({"id":"v","role":"owner","disabled":True},{"id":"v","role":"member"}):
            self.auth.update("UPDATE records SET data=? WHERE kind='user'",(json.dumps(changed),),native=True)
            with self.assertRaises(Exception):self.bound(lambda p:self.service.require_current(p,"accept_workflow_plan",target))
        self.auth.update("UPDATE records SET data=? WHERE kind='user'",(json.dumps({"id":"v","role":"owner"}),),native=True)
        self.auth.update("UPDATE records SET data=? WHERE kind='session'",(json.dumps({"userId":"v","expires":1}),),native=True)
        with self.assertRaises(Exception):self.bound(lambda p:self.service.require_current(p,"accept_workflow_plan",target))

    def test_owned_vault_receipt_tamper_and_range_host_reject_without_leak(self):
        review=self.prepare();ref=self.refs[0];path="/production/workflow-originals/"+review["review_id"]+"/image/"+ref["sha256"]
        self.assertEqual(self.request(self.preview,path,Range="bytes=0-2").status,400)
        self.assertEqual(self.request(self.preview,path,Host="foreign.invalid").status,403)
        self.serve_tamper=True;self.assertEqual(self.request(self.preview,path).status,403);self.assertEqual(self.opened,self.closed)

    def test_typed_current_video_review_adapter_bound_to_real_browser_receipt_and_report(self):
        target={"batch_id":"batch-fixture","job_id":"job-fixture","asset_sha256":self.refs[1]["sha256"]}
        review=self.prepare("workflow_output_qa",target);self.approve(review)
        proof=self.bound(lambda p:self.service.require_current(p,"workflow_output_qa",target))
        current=self.bound(lambda p:VideoReviewAdapter(self.service).current(p,proof["reference"]))
        self.assertEqual(current.asset_sha256,target["asset_sha256"]);self.assertEqual(current.human_receipt_reference,proof["reference"])
        self.assertEqual(current.probe["duration_ms"],10000)

    def test_accepted_output_upload_target_is_closed_and_does_not_create_creative_receipt(self):
        target={"batch_id":"batch-fixture","job_id":"job-fixture"}
        review=self.prepare("authorize_workflow_upload",target);self.approve(review)
        proof=self.bound(lambda p:self.service.require_current(p,"authorize_workflow_upload",target))
        self.assertEqual(proof["proposal"]["target"],target)
        with self.assertRaises(ApprovalError):validate_target("accept_workflow_plan",target)
        with self.assertRaises(ApprovalError):validate_target("authorize_workflow_upload",{**target,"asset_sha256":self.refs[0]["sha256"]})

    def test_prepare_tool_metadata_and_disabled_strict_registration(self):
        spec=descriptor()
        self.assertEqual(spec["annotations"],{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False})
        self.assertEqual(spec["securitySchemes"],[{"type":"oauth2","scopes":["generation.plan"]}])
        args={"purpose":"accept_workflow_plan","target":{"native_plan_id":"native-fixture"},"request_id":"tool"}
        with self.assertRaisesRegex(ApprovalError,"tool_disabled"):self.bound(lambda p:WorkflowReviewTools(self.service).prepare(p,args))
        before=self.audit_count()
        with self.assertRaises(ApprovalError):self.bound(lambda p:WorkflowReviewTools(self.service,enabled=True).prepare(p,{**args,"approved":True}))
        self.assertEqual(before,self.audit_count())
        result=self.bound(lambda p:WorkflowReviewTools(self.service,enabled=True).prepare(p,args))
        self.assertFalse(result["decision_recorded"])
        self.assertEqual(spec["name"],"generation_workflow_review_prepare")

    def test_preview_does_not_rebuild_or_rehash_entire_source_for_each_chunk(self):
        review=self.prepare();ref=self.refs[0]
        guard=self.source.guard;calls=[]
        @contextmanager
        def counted(*args,**kwargs):
            calls.append(kwargs["phase"])
            with guard(*args,**kwargs) as value:yield value
        self.source.guard=counted
        old=self.open_original
        def many(p,aid):
            handle=old(p,aid)
            handle.chunks=lambda:iter(self.media[aid][i:i+1] for i in range(len(self.media[aid])))
            return handle
        self.open_original=many
        self.preview.originals=VaultWorkflowOriginals(self)
        path="/production/workflow-originals/"+review["review_id"]+"/image/"+ref["sha256"]
        result=self.request(self.preview,path);self.assertEqual(b"".join(result.body),self.media["image"])
        self.assertEqual(calls,["current","current","current"])
        self.assertEqual(self.opened,self.closed)

    def test_preview_stream_rechecks_current_source_and_closes_before_any_changed_bytes(self):
        review=self.prepare();ref=self.refs[0]
        path="/production/workflow-originals/"+review["review_id"]+"/image/"+ref["sha256"]
        response=self.request(self.preview,path);self.assertEqual(response.status,200)
        self.changed=True;before=self.audit_count()
        with self.assertRaises(ApprovalError):b"".join(response.body)
        self.assertEqual(self.opened,self.closed);self.assertEqual(before,self.audit_count())


if __name__=="__main__":unittest.main(verbosity=2)
