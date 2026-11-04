"""Separate immutable local-edit drafts and genuine browser authorisation.

Only the new accept_local_rv_plan purpose can authorise these three local edits.
It reuses the frozen nonce/CSRF/decision transaction and original-grant access.
Master QA authorises no editing, spending, publication or stage decision.
"""
from contextlib import contextmanager
from dataclasses import asdict,replace
from html import escape
import json
import math
import re
import time
import uuid

from generation_candidate.batch_mcp.validation import digest,canonical
from production_approval_candidate.contracts import ApprovalError,Package,identifier
from production_approval_candidate.store import ApprovalStore,SCHEMA as APPROVAL_SCHEMA
from production_approval_candidate.service import ReviewService
from production_approval_candidate.http_component import ReviewHTTPComponent
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from .contracts import require,RV_PURPOSE
from .local_rv import AcceptedRVPlan,FILTERS,AXES
from .qa import CurrentVideoReview

PURPOSE=RV_PURPOSE
PREVIEW_PREFIX="/production/local-rv-original/"
EFFECTS={"authorise_local_edits":True,"paid_approval":False,"provider_dispatch":False,"publication":False,"output_qa":False,"stage_change":False,"experiment_decision":False}
DRAFT_SCHEMA=APPROVAL_SCHEMA+"""
CREATE TABLE rv_drafts(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,client_id TEXT,session_hash TEXT,master_job_id TEXT,
 revision INTEGER,request_id TEXT,request_digest TEXT,master_digest TEXT,packet TEXT,packet_digest TEXT,created REAL,
 UNIQUE(tenant,subject,master_job_id,revision),UNIQUE(tenant,subject,client_id,request_id));
CREATE TRIGGER rv_drafts_no_update BEFORE UPDATE ON rv_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER rv_drafts_no_delete BEFORE DELETE ON rv_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""


def target(value):
    if not isinstance(value,dict) or set(value)!={"rv_draft_id"}:raise ApprovalError("closed_local_rv_review_target_required",400)
    identifier(value["rv_draft_id"]);return value


class RVAccess:
    def __init__(self,base):self.base=base
    @staticmethod
    def check(a,purpose):
        if purpose!=PURPOSE or a.tenant!="main" or a.owner!="Vincent" or not a.subject.startswith("main."):
            raise ApprovalError("current_local_rv_owner_required",403)
        return a
    def for_principal(self,p,purpose):return self.check(self.base.for_principal(p,"bind_task_plan"),purpose)
    def for_browser(self,cookie,client,purpose):return self.check(self.base.for_browser(cookie,client,"bind_task_plan"),purpose)


class RVPackage(Package):
    def validate(self,a):
        try:
            raw=(self.target_json,self.proposal_json,self.view_json,self.source_json)
            t,p,v,s=[json.loads(x) for x in raw]
            if self.purpose!=PURPOSE or any(canonical(x)!=r for x,r in zip((t,p,v,s),raw)) or sum(len(x.encode()) for x in raw)>160000:raise ValueError()
            target(t)
            if (set(p)!={"schema","purpose","owner","target","details","original"} or p["schema"]!="production-local-rv-review.v1" or p["purpose"]!=PURPOSE or
                p["owner"]!={"tenant":a.tenant,"subject":a.subject} or p["target"]!=t or p["details"]["draft_id"]!=t["rv_draft_id"]):raise ValueError()
            if set(v)!={"task","brief","native_plan","ordered_subset","costs","caps","instruction","effects"} or v["effects"]!=EFFECTS or v["instruction"]!=p["details"]:raise ValueError()
            if set(p["original"])!={"native_asset_id","sha256","bytes","mime","kind","metadata_revision"} or p["original"]["sha256"]!=p["details"]["master_sha256"]:raise ValueError()
            if s!={"source_digest":digest({"details":p["details"],"original":p["original"]})}:raise ValueError()
        except (ValueError,KeyError,TypeError):raise ApprovalError("invalid_local_rv_review_package",503) from None
        return self


class RVDraftStore(ApprovalStore):
    def __init__(self,*a,**k):
        super().__init__(*a,**k)
        with self.read() as db:
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not {"rv_drafts_no_update","rv_drafts_no_delete"}<=triggers:raise ApprovalError("rv_draft_schema_not_provisioned",503)
    def package(self,row):
        if row is not None and row["purpose"]==PURPOSE:
            p=RVPackage(row["purpose"],row["target_json"],row["proposal_json"],row["view_json"],row["source_json"])
            if p.package_digest!=row["package_digest"] or p.proposal_digest!=row["proposal_digest"]:raise ApprovalError("approval_integrity_failed",503)
            return p
        return super().package(row)


class RVDrafts:
    def __init__(self,store,engine,access,video_reviews,originals,sources,*,enabled=False):
        self.store,self.engine,self.access,self.video_reviews,self.originals,self.sources=store,engine,access,video_reviews,originals,sources
        self.enabled=enabled
    def owner(self,p):
        require(self.enabled is True,"local_rv_drafts_disabled")
        self.engine.require(p,"generation.plan")
        return self.access.for_principal(p,PURPOSE)
    def master(self,p,batch_id,job_id):
        self.owner(p);self.sources.check()
        with self.engine._read() as db:
            row=dict(self.engine._job(db,p,job_id));batch=dict(self.engine._batch(db,p,batch_id))
            snapshot=json.loads(batch["snapshot"]);request=json.loads(row["request"])
        require(row["batch_id"]==batch_id and row["state"]=="qa_pass" and request["stage"]=="video_master" and row["qa_report"],"accepted_current_master_required")
        with self.engine.authority.guard(p,snapshot):
            review=self.video_reviews.current(p,row["qa_report"])
            require(isinstance(review,CurrentVideoReview) and review.job_id==job_id and
                    (review.tenant,review.subject)==(p.tenant,p.subject) and review.resolved_fingerprint==row["resolved_fingerprint"],"current_native_master_review_required")
            report=self.engine.authority.qa_report(p,row["qa_report"])
            require(report["asset_sha256"]==review.asset_sha256 and report["request_fingerprint"]==review.resolved_fingerprint and
                    report["verdict"]=="PASS" and report["decision"]=="ACCEPT_OUTPUT","current_native_master_qa_required")
            original=self.originals.open_original(p,"output_"+job_id)
            try:
                receipt=original.receipt
                require(receipt.get("schema")=="native-vault-original.v1" and
                        receipt.get("original_bytes_verified") is True and receipt.get("ownership_verified") is True and
                        (receipt.get("tenant"),receipt.get("subject"))==(p.tenant,p.subject),"verified_owned_master_original_required")
                ref={k:receipt[k] for k in ("native_asset_id","sha256","bytes","mime","kind","metadata_revision")}
            finally:original.close()
            require(ref["sha256"]==review.asset_sha256 and ref["mime"]=="video/mp4","exact_current_master_original_required")
        probe=review.probe
        require(probe["asset_sha256"]==ref["sha256"] and type(probe["duration_ms"]) is int and 0<probe["duration_ms"]<=120000 and probe["probe_reference"],"native_master_probe_required")
        variants=request.get("reel_variant_ids")
        require(isinstance(variants,list) and len(variants)==3 and len(set(variants))==3,"three_native_rv_ids_required")
        fixed={"batch_id":batch_id,"batch_digest":batch["digest"],"native_plan_id":snapshot["native_plan_id"],"origin":snapshot["origin"],"brief":snapshot["brief"],
               "master_job_id":job_id,"master_sha256":ref["sha256"],"request_fingerprint":row["resolved_fingerprint"],"qa_reference":row["qa_report"],
               "qa_report_digest":digest(report),"duration_ms":probe["duration_ms"],"ec_id":request["ec_id"],"reel_variant_ids":variants,"original":ref}
        return fixed,row
    def validate_cues(self,cues,duration_ms):
        require(isinstance(cues,list) and 1<=len(cues)<=200,"bounded_caption_cues_required")
        end=0
        for c in cues:
            require(isinstance(c,dict) and set(c)=={"start","end","text"},"closed_caption_cue_required")
            require(all(type(c[k]) in (int,float) and math.isfinite(c[k]) for k in ("start","end")) and 0<=end<=c["start"]<c["end"]<=duration_ms/1000,"caption_cue_timing_invalid")
            require(isinstance(c["text"],str) and 0<len(c["text"])<=240 and all(ord(x)>=32 for x in c["text"]) and not any(x in c["text"] for x in "{}\\\r\n"),"literal_caption_text_required")
            require(self.sources.get("core/compliance.py","lint_caption")(c["text"])["ok"],"native_caption_lint_failed")
            end=c["end"]
    def create(self,p,args):
        require(isinstance(args,dict) and set(args)=={"batch_id","master_job_id","expected_job_revision","expected_draft_revision","cues","request_id"},"closed_local_rv_draft_required")
        for k in ("batch_id","master_job_id","request_id"):identifier(args[k])
        require(type(args["expected_job_revision"]) is int and args["expected_job_revision"]>=1 and type(args["expected_draft_revision"]) is int and args["expected_draft_revision"]>=0,"integer_local_rv_revisions_required")
        access=self.owner(p);payload_digest=digest(args)
        fixed,row=self.master(p,args["batch_id"],args["master_job_id"]);self.validate_cues(args["cues"],fixed["duration_ms"])
        with self.store.transaction() as db:
            access=self.owner(p)
            prior=db.execute("SELECT * FROM rv_drafts WHERE tenant=? AND subject=? AND client_id=? AND request_id=?",(p.tenant,p.subject,access.client_id,args["request_id"])).fetchone()
            if prior:
                require(prior["request_digest"]==payload_digest and prior["session_hash"]==access.session_hash,"local_rv_draft_request_conflict")
                return self.public(prior)
            fresh,current=self.master(p,args["batch_id"],args["master_job_id"])
            require(fresh==fixed and current["revision"]==args["expected_job_revision"],"stale_local_rv_master")
            latest=db.execute("SELECT MAX(revision) FROM rv_drafts WHERE tenant=? AND subject=? AND master_job_id=?",(p.tenant,p.subject,row["id"])).fetchone()[0] or 0
            require(latest==args["expected_draft_revision"],"stale_local_rv_draft_revision")
            rid="rvdraft_"+uuid.uuid4().hex
            packet={"schema":"local-rv-edit-plan.v1","draft_id":rid,"revision":latest+1,**fixed,"cues":args["cues"],
                    "profile":"c5-spoken-captions-hook-crop.v1","treatments":[{"label":label,"rv_id":fixed["reel_variant_ids"][i],"axis":AXES[label],"filter":FILTERS[label]} for i,label in enumerate(FILTERS)],
                    "source_manifest_digest":self.sources.digest,"paid_calls":0,"published":False}
            db.execute("INSERT INTO rv_drafts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(rid,p.tenant,p.subject,access.client_id,access.session_hash,row["id"],latest+1,args["request_id"],payload_digest,digest(fixed),canonical(packet),digest(packet),time.time()))
            saved=db.execute("SELECT * FROM rv_drafts WHERE id=?",(rid,)).fetchone()
            return self.public(saved)
    @staticmethod
    def public(row):return {"rv_draft_id":row["id"],"revision":row["revision"],"plan_digest":row["packet_digest"],"accepted":False,"paid_calls":0}
    def current(self,p,rv_draft_id):
        identifier(rv_draft_id);a=self.owner(p)
        with self.store.read() as db:
            row=db.execute("SELECT * FROM rv_drafts WHERE id=? AND tenant=? AND subject=?",(rv_draft_id,p.tenant,p.subject)).fetchone()
            require(row is not None and (row["client_id"],row["session_hash"])==(a.client_id,a.session_hash),"local_rv_draft_not_found")
            latest=db.execute("SELECT MAX(revision) FROM rv_drafts WHERE tenant=? AND subject=? AND master_job_id=?",(p.tenant,p.subject,row["master_job_id"])).fetchone()[0]
        packet=json.loads(row["packet"])
        require(digest(packet)==row["packet_digest"] and row["revision"]==latest and packet["draft_id"]==rv_draft_id,"local_rv_draft_superseded_or_changed")
        fixed,_=self.master(p,packet["batch_id"],packet["master_job_id"])
        require(digest(fixed)==row["master_digest"] and packet["source_manifest_digest"]==self.sources.digest,"local_rv_draft_source_changed")
        self.validate_cues(packet["cues"],packet["duration_ms"])
        return packet


class RVReviewSource:
    def __init__(self,drafts,native_access):self.drafts,self.native_access=drafts,native_access
    @contextmanager
    def guard(self,a,purpose,t,*,phase):
        if purpose!=PURPOSE:raise ApprovalError("local_rv_purpose_required",400)
        target(t);p=self.native_access.principal(a)
        with self.drafts.store.admission():
            packet=self.drafts.current(p,t["rv_draft_id"]);original=packet["original"]
            proposal={"schema":"production-local-rv-review.v1","purpose":PURPOSE,"owner":{"tenant":p.tenant,"subject":p.subject},"target":t,"details":packet,"original":original}
            view={"task":packet["origin"],"brief":packet["brief"],"native_plan":{"id":packet["native_plan_id"]},"ordered_subset":packet["treatments"],
                  "costs":{"paid_calls":0},"caps":{"local_edits":3,"provider_jobs":0},"instruction":packet,"effects":EFFECTS}
            value=RVPackage(PURPOSE,canonical(t),canonical(proposal),canonical(view),canonical({"source_digest":digest({"details":packet,"original":original})}))
            yield value.validate(a)


class RVReviewService(ReviewService):
    def __init__(self,*a,native_access,**k):
        super().__init__(*a,**k)
        if not isinstance(native_access,BrowserBoundOwnerAccess):raise ApprovalError("original_local_rv_native_access_required",503)
        self.native_access=native_access
    def prepare(self,p,purpose,t,request_id):
        self._ready();identifier(request_id);target(t)
        if purpose!=PURPOSE:raise ApprovalError("local_rv_purpose_required",400)
        a=self.access.for_principal(p,purpose)
        with self.source.guard(a,purpose,t,phase="prepare") as package:
            package.validate(a)
            if self.access.for_principal(p,purpose)!=a:raise ApprovalError("current_access_changed",403)
            now=self._now();expiry=min(now+self.review_ttl,a.expires_at)
            row=self.store.prepare(a,package,request_id,now,expiry)
        return {"review_id":row["id"],"purpose":purpose,"proposal_digest":row["proposal_digest"],"expires_at":row["expires"],"decision_recorded":False,"paid_calls":0}
    def _browser_context(self,row,cookie):
        if row["purpose"]!=PURPOSE:raise ApprovalError("local_rv_purpose_required",403)
        return self.native_access.bind_browser(cookie,row["client_id"],row["session_hash"],"bind_task_plan")
    def browser_review(self,rid,cookie):
        with self._browser_context(self._pending(rid),cookie):return super().browser_review(rid,cookie)
    def browser_decide(self,rid,cookie,form):
        with self._browser_context(self._pending(rid),cookie):return super().browser_decide(rid,cookie,form)
    @contextmanager
    def _current_package(self,row,access):
        """Read-only source/proof check; never revoke/audit from a status read."""
        expected=self.store.package(row).validate(access)
        try:
            with self.source.guard(access,PURPOSE,json.loads(row["target_json"]),phase="current") as fresh:
                fresh.validate(access)
                if fresh.package_digest!=expected.package_digest:raise ApprovalError("review_source_changed")
                self._live_access(row,access)
                yield fresh
        except ApprovalError:raise
        except Exception:raise ApprovalError("live_source_authority_unavailable",503) from None
    def require_current(self,p,rv_draft_id):
        self._ready();a=self.access.for_principal(p,PURPOSE);t=target({"rv_draft_id":rv_draft_id})
        with self.store.read() as db:
            rows=db.execute("SELECT p.id FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.tenant=? AND p.subject=? AND p.client_id=? AND p.session_hash=? AND p.purpose=? AND p.target_json=? AND d.decision='approve' ORDER BY d.created DESC,p.id DESC LIMIT 4",(a.tenant,a.subject,a.client_id,a.session_hash,PURPOSE,canonical(t))).fetchall()
        for saved in rows:
            row=self._pending(saved["id"])
            with self.store.read() as db:
                if self.store.revoked(db,row["id"]):continue
                decision=db.execute("SELECT * FROM decisions WHERE review_id=?",(row["id"],)).fetchone();self.store.verified_decision(decision,row)
            with self._current_package(row,a) as package:
                self._live_access(row,self.access.for_principal(p,PURPOSE))
                with self.store.read() as db:
                    if self.store.revoked(db,row["id"]):continue
                return {"reference":decision["reference"],"proposal_digest":row["proposal_digest"],"expires_at":decision["expires"],"proposal":json.loads(package.proposal_json)}
        raise ApprovalError("exact_current_local_rv_browser_receipt_missing",403)
    def current_reference(self,p,reference):
        if not isinstance(reference,str) or not re.fullmatch(r"human_[a-f0-9]{64}",reference):raise ApprovalError("local_rv_receipt_not_found",404)
        with self.store.read() as db:
            row=db.execute("SELECT p.target_json FROM pending p JOIN decisions d ON d.review_id=p.id WHERE d.reference=? AND p.purpose=? AND d.decision='approve'",(reference,PURPOSE)).fetchone()
        if not row:raise ApprovalError("local_rv_receipt_not_found",404)
        proof=self.require_current(p,json.loads(row[0])["rv_draft_id"])
        if proof["reference"]!=reference:raise ApprovalError("local_rv_receipt_superseded",403)
        return proof


class RVPlanSource:
    def __init__(self,reviews):self.reviews=reviews
    @staticmethod
    def plan(proof):
        packet=proof["proposal"]["details"]
        return AcceptedRVPlan(proof["reference"],proof["proposal"]["owner"]["tenant"],proof["proposal"]["owner"]["subject"],packet["ec_id"],packet["master_job_id"],
                              packet["master_sha256"],packet["duration_ms"],tuple(packet["cues"]),tuple(packet["reel_variant_ids"]),packet["profile"])
    def for_draft(self,p,rv_draft_id):return self.plan(self.reviews.require_current(p,rv_draft_id))
    def current(self,p,reference):return self.plan(self.reviews.current_reference(p,reference))


class RVReviewHTTP(ReviewHTTPComponent):
    def handle(self,request):
        result=super().handle(request)
        if result.status!=200:return result
        return replace(result,headers=tuple((k,v.replace("default-src 'none';","default-src 'none'; media-src 'self';") if k=="Content-Security-Policy" else v) for k,v in result.headers))
    @staticmethod
    def _render(path,review):
        packet=json.loads(review["package"].proposal_json)["details"]
        html=ReviewHTTPComponent._render(path,review).replace("Review task and plan binding","Review exact three local RV edits").replace("Confirm this binding only","Authorise these local edits only")
        html=html.replace("This binds the displayed task, brief and plan. It does not approve spending.","This authorises only the displayed captions, emphasis and crop treatments. Master QA did not authorise editing.")
        url=PREVIEW_PREFIX+review["row"]["id"]+"/"+packet["master_sha256"]
        video='<video controls preload="metadata" src="'+escape(url,quote=True)+'" style="max-width:100%;max-height:500px"></video>'
        return html.replace('<form method="post"',video+'<form method="post"') if review["form"] else html
