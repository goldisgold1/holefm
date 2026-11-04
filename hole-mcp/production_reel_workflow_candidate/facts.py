"""Current original-byte/browser/upload facts for the fixed Reels video lanes.

This is a worker-only adapter, not a tool accepting proof dictionaries. The
current original owner, immutable native plan, explicit browser input/creative
instruction, technical probe and original upload journal are all re-read.
Input creative acceptance is not output QA or paid-generation permission.
"""
import math

from generation_candidate.batch_mcp.validation import digest
from .contracts import VideoFacts,VideoInput,require

REF_FIELDS=("native_asset_id","sha256","bytes","mime","kind","metadata_revision")


class BrowserVideoFacts:
    def __init__(self,engine,owned_plans,projection,evidence,originals,probe,uploads=None,*,enabled=False,clock):
        self.engine,self.owned,self.projection,self.evidence=engine,owned_plans,projection,evidence
        self.originals,self.probe,self.uploads,self.enabled,self.clock=originals,probe,uploads,enabled,clock

    def _original(self,p,binding):
        handle=self.originals.open_original(p,binding["native_asset_id"])
        try:
            receipt=handle.receipt
            require(receipt.get("schema")=="native-vault-original.v1" and
                    receipt.get("original_bytes_verified") is True and receipt.get("ownership_verified") is True and
                    (receipt.get("tenant"),receipt.get("subject"))==(p.tenant,p.subject),"verified_owned_video_input_required")
            ref={k:receipt[k] for k in REF_FIELDS}
            require(all(ref[k]==binding[k] for k in ("native_asset_id","sha256","bytes","mime")),"native_video_input_original_changed")
            # The reader hashes the already-open immutable original; consuming it
            # also rechecks the original request/grant while bounded streaming.
            size=0
            import hashlib
            hashed=hashlib.sha256()
            for block in handle.chunks():
                require(isinstance(block,bytes) and 0<len(block)<=1024*1024,"bounded_original_video_chunk_required")
                size+=len(block);require(size<=ref["bytes"]<=100*1024*1024,"bounded_original_video_input_required")
                hashed.update(block)
            require(size==ref["bytes"] and hashed.hexdigest()==ref["sha256"],"native_video_input_original_changed")
            return ref,digest(receipt)
        finally:handle.close()

    @staticmethod
    def _probe(value,ref):
        require(isinstance(value,dict) and set(value)=={"asset_sha256","width","height","duration_ms","probe_reference"} and
                value["asset_sha256"]==ref["sha256"] and isinstance(value["probe_reference"],str) and value["probe_reference"] and
                all(type(value[k]) is int and 0<value[k]<=16384 for k in ("width","height")) and
                type(value["duration_ms"]) is int and 0<=value["duration_ms"]<=120000,"hash_bound_native_input_probe_required")
        require((ref["kind"]=="image" and value["duration_ms"]==0) or
                (ref["kind"]=="video" and value["duration_ms"]>0),"supported_native_video_input_probe_required")
        return value

    def read(self,p,native_plan_id,job_key,resolved_inputs):
        require(self.enabled is True,"browser_video_facts_disabled")
        self.engine.require(p,"generation.run")
        with self.projection.admission():
            fresh_owner=self.projection.resolve(p,frozenset({"production.read","generation.read","generation.run"}))
            require((fresh_owner.tenant,fresh_owner.subject,fresh_owner.owner,fresh_owner.role)==
                    (p.tenant,p.subject,"Vincent","owner"),"current_original_video_owner_required")
            record=self.owned.current_owned(p,native_plan_id)
            accepted=self.evidence.read(p,record) # actual require_current browser service
            details=self.projection.project_native_plan(p,native_plan_id)
            require(accepted.native_plan_snapshot_digest==record["native_plan_digest"] and
                    accepted.gates==details["gates"] and list(accepted.jobs)==details["jobs"],"current_browser_video_source_required")
            matches=[j for j in details["jobs"] if j["key"]==job_key]
            require(len(matches)==1,"one_owned_video_job_required");request=matches[0]
            # Current native export has literal owned inputs. A future DAG export
            # needs an explicit accepted-output binding; no positional guessing.
            require(request["inputs"]==resolved_inputs,"native_video_resolved_inputs_changed_or_unsupported")
            bindings=[r for r in details["input_bindings"] if r["job_key"]==job_key]
            require(len(bindings)==len(resolved_inputs) and 1<=len(bindings)<=16,"ordered_native_video_bindings_required")
            queue_id=job_key.removeprefix("video-")
            routes=[r for r in details["native_routes"] if r["queue_id"]==queue_id]
            require(len(routes)==1,"one_current_native_video_route_required")
            route=routes[0];engine={"wan3":"wan3","seedance":"seedance2","kling_mc":"kling3_mc"}.get(route["route"]["engine"])
            require(engine in {"wan3","seedance2","kling3_mc"},"native_video_lane_not_implemented")
            now=self.clock();require(type(now) in (int,float) and math.isfinite(now),"trusted_clock_required")
            upload_consent=None
            if engine=="kling3_mc":
                upload_consent=self.evidence.reviews.require_current(p,"authorize_workflow_upload",{"native_plan_id":native_plan_id})
                require(upload_consent["expires_at"]>now and upload_consent["proposal"]["details"]==details,
                        "current_kling_original_upload_consent_required")
            facts=[]
            for index,(bound,resolved) in enumerate(zip(bindings,resolved_inputs)):
                require(resolved=={"role":bound["role"],"asset_id":"asset_"+bound["sha256"],"sha256":bound["sha256"]},"native_video_input_role_order_changed")
                original,original_digest=self._original(p,bound)
                path=self.engine.assets.verify(p.tenant,p.subject,bound["sha256"])
                require(path.stat().st_size==bound["bytes"],"app_catalog_video_input_changed")
                probe=self._probe(self.probe.inspect(p,original),original)
                upload=None
                if engine!="kling3_mc":
                    require(self.uploads is not None,"current_original_upload_reader_missing")
                    upload=self.uploads.receipt(p,bound["native_asset_id"],bound["sha256"])
                    require(upload.get("schema")=="verified-workflow-upload.v1" and upload.get("provider")=="wavespeed" and
                            upload.get("original_bytes_verified") is True and upload.get("ownership_verified") is True and
                            all(upload.get(k)==original[k] for k in REF_FIELDS) and upload.get("authorization_reference") and
                            isinstance(upload.get("expires_at"),(int,float)) and upload["expires_at"]>self.clock(),
                            "current_hash_bound_original_upload_required")
                else:
                    approved=[r for r in upload_consent["proposal"]["originals"] if r["native_asset_id"]==original["native_asset_id"]]
                    require(approved==[original],"kling_original_transfer_scope_changed")
                receipt="vfinput_"+digest({"index":index,"binding":bound,"original":original_digest,"probe":probe,
                                          "creative_reference":accepted.evidence_reference})
                facts.append(VideoInput(p.tenant,p.subject,bound["role"],resolved["asset_id"],bound["sha256"],bound["mime"],bound["bytes"],
                    receipt,accepted.evidence_reference,str(path),upload["url"] if upload else "",upload["reference"] if upload else "",
                    bound["sha256"] if upload else "",upload["expires_at"] if upload else 0,probe["duration_ms"],probe["width"],probe["height"]))
            # Do not release facts after slow hashing/probes if any original
            # native source, original grant or browser instruction changed.
            current=self.owned.current_owned(p,native_plan_id)
            final=self.evidence.read(p,current)
            require(current==record and final==accepted,"video_input_authority_changed_during_read")
            if upload_consent is not None:
                again=self.evidence.reviews.require_current(p,"authorize_workflow_upload",{"native_plan_id":native_plan_id})
                require(again==upload_consent and again["expires_at"]>self.clock(),"kling_upload_consent_changed_during_read")
            settings=request["settings"]
            return VideoFacts(p.tenant,p.subject,native_plan_id,record["native_plan"]["digest"],job_key,request["ec_id"],engine,
                "driving_video" if engine=="kling3_mc" else "first_frame" if request["route"]=="wan_one_take" else "multimodal_reference",
                route["route"]["method"],digest(request),accepted.evidence_reference,digest(details["gates"]),tuple(facts),
                settings.get("element_id",""),settings.get("bind_name",""),route.get("verified_element_reference") or "")
