"""Four closed purpose policies over unchanged frozen browser decision code."""
from contextlib import contextmanager
from dataclasses import replace
from html import escape
import json
import re

from production_approval_candidate.contracts import ApprovalError, Package, canonical, digest, identifier, sha
from production_approval_candidate.store import ApprovalStore
from production_approval_candidate.service import ReviewService
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_delivery_candidate.delivery import Response as StreamResponse

DURABLE=frozenset({"accept_workflow_plan","workflow_output_qa","workflow_release"})
PURPOSES=frozenset({"authorize_workflow_upload","accept_workflow_plan","workflow_output_qa","workflow_release"})
TARGETS={"authorize_workflow_upload":{"studio_plan_id"},"accept_workflow_plan":{"studio_plan_id"},"workflow_output_qa":{"batch_id","job_id","asset_sha256"},"workflow_release":{"batch_id"}}
EFFECTS=("authorize_original_upload","accept_creative_plan","confirm_output_qa","confirm_release","paid_approval","dispatch","publication","stage_change","experiment_decision")
ACTION=dict(zip(("authorize_workflow_upload","accept_workflow_plan","workflow_output_qa","workflow_release"),EFFECTS[:4]))
PREFIX="/production/workflow-originals/"
PATH=re.compile(r"^/production/workflow-originals/(review_[0-9a-f]{32})/([A-Za-z0-9][A-Za-z0-9_.:-]{0,95})/([a-f0-9]{64})$")


def validate_target(purpose,target):
    variants=(({"studio_plan_id"},{"native_plan_id"},{"batch_id","job_id"}) if purpose=="authorize_workflow_upload" else ({"studio_plan_id"},{"native_plan_id"}) if purpose=="accept_workflow_plan" else (TARGETS.get(purpose,set()),))
    if purpose not in PURPOSES or not isinstance(target,dict) or set(target) not in variants:raise ApprovalError("closed_workflow_review_target_required",400)
    for k,v in target.items():sha(v) if k=="asset_sha256" else identifier(v)
    return target


def effects(purpose):return {key:key==ACTION[purpose] for key in EFFECTS}


def original(ref):
    if not isinstance(ref,dict) or set(ref)!={"native_asset_id","sha256","bytes","mime","kind","metadata_revision"}:raise ApprovalError("exact_workflow_original_required",503)
    identifier(ref["native_asset_id"]);sha(ref["sha256"]);sha(ref["metadata_revision"])
    if (ref["kind"] not in {"image","video","audio"} or type(ref["bytes"]) is not int or not 1<=ref["bytes"]<=1024*1024*1024 or
        ref["mime"] not in {"image/png","image/jpeg","image/webp","image/gif","image/avif","video/mp4","video/webm","video/quicktime","audio/mpeg","audio/wav","audio/mp4"} or not ref["mime"].startswith(ref["kind"]+"/")):
        raise ApprovalError("supported_workflow_original_required",503)
    return ref


class WorkflowAccess:
    def __init__(self,session_access):self.base=session_access
    @staticmethod
    def checked(access,purpose):
        if purpose not in PURPOSES:raise ApprovalError("workflow_review_purpose_required",400)
        if access.tenant!="main" or access.owner!="Vincent" or not access.subject.startswith("main."):raise ApprovalError("current_workflow_owner_required",403)
        if purpose in {"workflow_output_qa","workflow_release"} and "generation.qa" not in access.scopes:raise ApprovalError("workflow_qa_scope_required",403)
        return access
    def for_principal(self,p,purpose):return self.checked(self.base.for_principal(p,"bind_task_plan"),purpose)
    def for_browser(self,cookie,client,purpose):return self.checked(self.base.for_browser(cookie,client,"bind_task_plan"),purpose)


class WorkflowPackage(Package):
    def validate(self,access):
        try:
            raws=(self.target_json,self.proposal_json,self.view_json,self.source_json)
            target,proposal,view,source=[json.loads(raw) for raw in raws]
            if any(canonical(value)!=raw for value,raw in zip((target,proposal,view,source),raws)) or sum(len(x.encode()) for x in raws)>160000:raise ValueError()
            validate_target(self.purpose,target)
            if (set(proposal)!={"schema","purpose","owner","target","details","originals"} or proposal["schema"]!="production-workflow-review.v1" or proposal["purpose"]!=self.purpose or
                proposal["owner"]!={"tenant":access.tenant,"subject":access.subject} or proposal["target"]!=target or not isinstance(proposal["details"],dict)):raise ValueError()
            refs=proposal["originals"]
            if not isinstance(refs,list) or len(refs)>64 or len({r["native_asset_id"] for r in refs})!=len(refs):raise ValueError()
            for ref in refs:original(ref)
            if self.purpose=="authorize_workflow_upload" and not refs:raise ValueError()
            if (not isinstance(source,dict) or "source_digest" not in source or not isinstance(source["source_digest"],str)):raise ValueError()
            sha(source["source_digest"])
            if set(view)!={"task","brief","native_plan","ordered_subset","costs","caps","instruction","effects"} or view["effects"]!=effects(self.purpose):raise ValueError()
            if self.purpose=="workflow_output_qa":
                details=proposal["details"]
                if set(details)!={"job_id","resolved_fingerprint","asset_sha256","inspection","probe"} or details["job_id"]!=target["job_id"] or details["asset_sha256"]!=target["asset_sha256"]:raise ValueError()
                sha(details["resolved_fingerprint"])
                if not isinstance(details["inspection"],dict) or not isinstance(details["probe"],dict) or not any(r["sha256"]==details["asset_sha256"] for r in refs):raise ValueError()
        except ApprovalError:raise
        except (ValueError,KeyError,TypeError,AttributeError):raise ApprovalError("invalid_workflow_review_package",503) from None
        return self


class WorkflowApprovalStore(ApprovalStore):
    """Open-only existing immutable review schema; no migrations/new tables."""
    def package(self,row):
        if row is not None and row["purpose"] in PURPOSES:
            value=WorkflowPackage(row["purpose"],row["target_json"],row["proposal_json"],row["view_json"],row["source_json"])
            if value.package_digest!=row["package_digest"] or value.proposal_digest!=row["proposal_digest"]:raise ApprovalError("approval_integrity_failed",503)
            return value
        return super().package(row)


class WorkflowReviewSource:
    def __init__(self,projector,principal_factory):self.projector,self.principal=projector,principal_factory
    @contextmanager
    def guard(self,access,purpose,target,*,phase):
        validate_target(purpose,target)
        if self.projector is None or self.principal is None:raise ApprovalError("native_workflow_projector_missing",503)
        p=self.principal(access)
        if (p.tenant,p.subject)!=(access.tenant,access.subject):raise ApprovalError("workflow_projection_owner_changed",403)
        with self.projector.guard(p,purpose,target,phase=phase) as projection:
            if not isinstance(projection,dict) or set(projection)!={"proposal","view","source"}:raise ApprovalError("closed_native_workflow_projection_required",503)
            value=WorkflowPackage(purpose,canonical(target),canonical(projection["proposal"]),canonical(projection["view"]),canonical(projection["source"]))
            yield value.validate(access)


class WorkflowReviewService(ReviewService):
    def __init__(self,*args,native_access,**kwargs):
        super().__init__(*args,**kwargs)
        if not isinstance(native_access,BrowserBoundOwnerAccess):raise ApprovalError("original_workflow_native_access_required",503)
        self.native_access=native_access
    def prepare(self,principal,purpose,target,request_id):
        self._ready();identifier(request_id);validate_target(purpose,target)
        access=self.access.for_principal(principal,purpose)
        with self.source.guard(access,purpose,target,phase="prepare") as package:
            package.validate(access)
            if self.access.for_principal(principal,purpose)!=access:raise ApprovalError("current_access_changed",403)
            now=self._now();expiry=min(now+self.review_ttl,access.expires_at)
            if expiry<=now:raise ApprovalError("current_access_required",403)
            row=self.store.prepare(access,package,request_id,now,expiry)
        return {"review_id":row["id"],"purpose":purpose,"proposal_digest":row["proposal_digest"],"expires_at":row["expires"],"decision_recorded":False,"paid_calls":0}
    def _browser_context(self,row,cookie):
        if row["purpose"] not in PURPOSES:raise ApprovalError("workflow_review_purpose_required",403)
        return self.native_access.bind_browser(cookie,row["client_id"],row["session_hash"],"bind_task_plan")
    def browser_review(self,review_id,cookie):
        row=self._pending(review_id)
        with self._browser_context(row,cookie):return super().browser_review(review_id,cookie)
    def browser_decide(self,review_id,cookie,form):
        row=self._pending(review_id)
        with self._browser_context(row,cookie):return super().browser_decide(review_id,cookie,form)
    def require_current(self,principal,purpose,target):
        """Purpose-exact browser proof; durable instructions retain original UI expiry.

        Creative/QA/release survive that UI TTL only while the same original
        grant/session/client and immutable source stay current. Upload is a
        short transfer consent. No expiry is renewed and no grant is changed.
        """
        self._ready();validate_target(purpose,target)
        access=self.access.for_principal(principal,purpose)
        with self.store.read() as db:
            rows=db.execute("SELECT p.id FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.tenant=? AND p.subject=? AND p.client_id=? AND p.session_hash=? AND p.purpose=? AND p.target_json=? AND d.decision='approve' ORDER BY d.created DESC,p.id DESC LIMIT 4",(access.tenant,access.subject,access.client_id,access.session_hash,purpose,canonical(target))).fetchall()
        for item in rows:
            row=self._pending(item["id"])
            with self.store.read() as db:
                if self.store.revoked(db,row["id"]):continue
                decision=db.execute("SELECT * FROM decisions WHERE review_id=?",(row["id"],)).fetchone();self.store.verified_decision(decision,row)
                if purpose not in DURABLE and self.clock()>=decision["expires"]:continue
            with self._fresh(row,access,phase="current") as package:
                self._live_access(row,self.access.for_principal(principal,purpose))
                with self.store.read() as db:
                    if self.store.revoked(db,row["id"]) or purpose not in DURABLE and self.clock()>=decision["expires"]:continue
                return {"reference":decision["reference"],"proposal_digest":row["proposal_digest"],"expires_at":decision["expires"],"proposal":json.loads(package.proposal_json)}
        raise ApprovalError("exact_current_workflow_browser_receipt_missing",403)
    def current_reference(self,principal,reference,purpose):
        self._ready()
        if not isinstance(reference,str) or not re.fullmatch(r"human_[a-f0-9]{64}",reference):raise ApprovalError("workflow_receipt_not_found",404)
        with self.store.read() as db:
            row=db.execute("SELECT p.target_json,p.purpose FROM pending p JOIN decisions d ON d.review_id=p.id WHERE d.reference=? AND d.decision='approve'",(reference,)).fetchone()
        if not row or row["purpose"]!=purpose:raise ApprovalError("workflow_receipt_not_found",404)
        proof=self.require_current(principal,purpose,json.loads(row["target_json"]))
        if proof["reference"]!=reference:raise ApprovalError("workflow_receipt_superseded",403)
        return proof


class WorkflowReviewHTTP(ReviewHTTPComponent):
    def handle(self,request):
        result=super().handle(request)
        if result.status!=200:return result
        return replace(result,headers=tuple((k,v.replace("default-src 'none';","default-src 'none'; img-src 'self'; media-src 'self';") if k=="Content-Security-Policy" else v) for k,v in result.headers))
    @staticmethod
    def _render(path,review):
        purpose=review["row"]["purpose"];proposal=json.loads(review["package"].proposal_json)
        titles={"authorize_workflow_upload":"Authorize exact workflow original uploads","accept_workflow_plan":"Accept exact workflow creative plan","workflow_output_qa":"Confirm exact output QA evidence","workflow_release":"Confirm exact workflow release evidence"}
        html=ReviewHTTPComponent._render(path,review).replace("Review task and plan binding",titles[purpose]).replace("Confirm this binding only",titles[purpose]).replace("This binds the displayed task, brief and plan. It does not approve spending.","This records only the displayed purpose and exact source. Spending and publication require separate approval.")
        media=[]
        for ref in proposal["originals"]:
            url=PREFIX+review["row"]["id"]+"/"+ref["native_asset_id"]+"/"+ref["sha256"]
            tag="img" if ref["kind"]=="image" else ref["kind"]
            node=('<img src="'+escape(url,quote=True)+'" alt="Exact original" style="max-width:100%;max-height:400px">' if tag=="img" else '<'+tag+' controls preload="metadata" src="'+escape(url,quote=True)+'" style="max-width:100%;max-height:400px"></'+tag+'>')
            media.append('<figure><figcaption>'+escape(ref["native_asset_id"]+" · "+ref["mime"]+" · SHA256 "+ref["sha256"])+"</figcaption>"+node+"</figure>")
        return html.replace('<form method="post"',"".join(media)+'<form method="post"') if review["form"] else html


class VaultWorkflowOriginals:
    """Consume actual native vault's closed owned FD/receipt handle, no paths."""
    def __init__(self,native_vault):self.vault=native_vault
    def open(self,p,ref):
        original(ref)
        handle=self.vault.open_original(p,ref["native_asset_id"])
        try:
            r=handle.receipt
            if (r.get("schema")!="native-vault-original.v1" or (r.get("tenant"),r.get("subject"),r.get("user_id"))!=(p.tenant,p.subject,p.subject[5:]) or
                r.get("original_bytes_verified") is not True or r.get("ownership_verified") is not True or r.get("provider_called") is not False or r.get("upload_authorized") is not False or
                any(r.get(k)!=v for k,v in ref.items())):raise ApprovalError("current_owned_workflow_original_required",403)
            return handle
        except BaseException:handle.close();raise


class WorkflowOriginalPreviewHTTP:
    def __init__(self,service,originals,*,public_origin,enabled=False):
        checked=ReviewHTTPComponent(service,public_origin=public_origin,enabled=enabled)
        self.service,self.originals,self.host,self.origin,self.enabled=service,originals,checked.host,public_origin,enabled
    @staticmethod
    def error(status):
        data=b"Workflow original unavailable"
        return StreamResponse(status,(("Content-Type","text/plain; charset=utf-8"),("Content-Length",str(len(data))),("Cache-Control","no-store")),(data,))
    def handle(self,request):
        if self.enabled is not True:return self.error(404)
        try:
            found=PATH.fullmatch(request.path)
            if not found:raise ApprovalError("workflow_preview_not_found",404)
            if request.method not in {"GET","HEAD"}:raise ApprovalError("method_not_allowed",405)
            headers=ReviewHTTPComponent._headers(request)
            if headers.get("host")!=self.host or headers.get("origin") not in {None,self.origin} or headers.get("sec-fetch-site") not in {None,"same-origin","none"}:raise ApprovalError("same_origin_required",403)
            if request.body or any(k in headers for k in ("authorization","range","transfer-encoding")) or headers.get("content-length","0")!="0":raise ApprovalError("invalid_workflow_preview_request",400)
            rid,aid,expected_sha=found.groups();s=self.service;row=s._pending(rid);cookie=headers.get("cookie","")
            def live():
                a=s.access.for_browser(cookie,row["client_id"],row["purpose"]);s._live_access(row,a)
                with s.store.read() as db:
                    decision=db.execute("SELECT decision,expires FROM decisions WHERE review_id=?",(rid,)).fetchone()
                    if s.store.revoked(db,rid) or decision and decision["decision"]=="deny":raise ApprovalError("workflow_preview_denied",403)
                    if (not decision or row["purpose"] not in DURABLE) and s.clock()>=(decision["expires"] if decision else row["expires"]):raise ApprovalError("review_expired",410)
                return a
            def check():
                a=live();expected=s.store.package(row).validate(a)
                # Deliberately do not call _fresh: stale preview must not write
                # even the frozen component's source-change revocation row.
                with s.source.guard(a,row["purpose"],json.loads(row["target_json"]),phase="current") as fresh:
                    if fresh.package_digest!=expected.package_digest:raise ApprovalError("workflow_preview_source_changed",409)
                    refs=[r for r in json.loads(fresh.proposal_json)["originals"] if r["native_asset_id"]==aid and r["sha256"]==expected_sha]
                    if len(refs)!=1:raise ApprovalError("workflow_preview_not_found",404)
                    return s.native_access.principal(a),refs[0]
            with s._browser_context(row,cookie):p,ref=check();handle=self.originals.open(p,ref);handle.close()
            def chunks():
                with s._browser_context(row,cookie):
                    p,ref=check();opened=self.originals.open(p,ref)
                    try:
                        for chunk in opened.chunks():
                            # The vault checks its held FD/inode/hash facts and
                            # original authority per chunk. Rebuilding a whole
                            # plan/catalog here would rehash large videos for
                            # every 64 KiB and make previews unusable.
                            live();yield chunk
                        check()
                    finally:opened.close()
            out=(("Content-Type",ref["mime"]),("Content-Length",str(ref["bytes"])),("Content-Disposition","inline"),("Cache-Control","private, no-store"),("Referrer-Policy","no-referrer"),("Cross-Origin-Resource-Policy","same-origin"),("X-Content-Type-Options","nosniff"),("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'; sandbox"),("X-Asset-SHA256",expected_sha))
            return StreamResponse(200,out,() if request.method=="HEAD" else chunks())
        except Exception as error:return self.error(getattr(error,"status",503))


class VideoReviewAdapter:
    """Typed bridge over exact current browser-reviewed native QA evidence."""
    def __init__(self,service):self.service=service
    def current(self,p,reference):
        proof=self.service.current_reference(p,reference,"workflow_output_qa")
        d=proof["proposal"]["details"]
        from production_reel_workflow_candidate.qa import CurrentVideoReview
        return CurrentVideoReview(reference,p.tenant,p.subject,d["job_id"],d["resolved_fingerprint"],d["asset_sha256"],d["inspection"],d["probe"],proof["reference"])
