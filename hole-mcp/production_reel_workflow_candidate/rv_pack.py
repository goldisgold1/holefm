"""Saved local-RV QA observation drafts for a separate final browser release.

complete=True means all declared files, technical probes and observations are
present/PASS. It is not human acceptance. Root's workflow_release must display
and confirm the entire immutable pack before export_verified can be returned.
"""
import copy
import json
import re
import time
import uuid

from generation_candidate.batch_mcp.validation import digest,canonical
from .contracts import require,identifier
from .local_rv import FILTERS

PACK_SCHEMA="""
CREATE TABLE rv_pack_drafts(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,client_id TEXT,session_hash TEXT,run_id TEXT,
 revision INTEGER,request_id TEXT,request_digest TEXT,packet TEXT,packet_digest TEXT,created REAL,
 UNIQUE(tenant,subject,run_id,revision),UNIQUE(tenant,subject,client_id,request_id));
CREATE TRIGGER rv_pack_drafts_no_update BEFORE UPDATE ON rv_pack_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER rv_pack_drafts_no_delete BEFORE DELETE ON rv_pack_drafts BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""


class RVPackExports:
    def __init__(self,worker,drafts,originals,probe,*,enabled=False):
        self.worker,self.drafts,self.originals,self.probe,self.enabled=worker,drafts,originals,probe,enabled
    def _owner(self,p):
        require(self.enabled is True,"local_rv_pack_exports_disabled")
        self.worker.engine.require(p,"generation.qa")
        return self.drafts.owner(p)
    def _source(self,p,batch_id,run_id,checks):
        self._owner(p)
        status=self.worker.status(p,run_id)
        require(status["state"]=="rendered" and len(status["variants"])==3,"three_rendered_rv_outputs_required")
        with self.worker.store.read() as db:
            run=db.execute("SELECT plan FROM runs WHERE id=? AND tenant=? AND subject=?",(run_id,p.tenant,p.subject)).fetchone()
        require(run is not None,"owned_rendered_rv_run_required")
        plan=json.loads(run[0]);fixed,master=self.drafts.master(p,batch_id,plan["master_job_id"])
        require(plan["master_sha256"]==fixed["master_sha256"],"rv_pack_master_changed")
        prepared=json.loads(master["prepared"]);method=prepared["compiled"]["native_method"]
        with self.worker.engine._read() as db:
            batch=self.worker.engine._batch(db,p,batch_id);snapshot=json.loads(batch["snapshot"])
        require(isinstance(checks,dict) and set(checks)==set(FILTERS),"three_closed_rv_inspections_required")
        variants=[]
        for result in status["variants"]:
            label=result["label"];asset_id="rvoutput_"+run_id+"_"+label
            ref=self.originals.describe(p,asset_id)
            probe=self.probe.inspect(p,ref) # actual reviewed fixed technical worker
            require(set(probe)=={"asset_sha256","width","height","duration_ms","probe_reference"} and probe["asset_sha256"]==result["sha256"] and
                    probe["probe_reference"] and all(type(probe[k]) is int and probe[k]>0 for k in ("width","height","duration_ms")) and
                    abs(probe["width"]/probe["height"]-9/16)<=0.03 and abs(probe["duration_ms"]-fixed["duration_ms"])<=1250,"rv_pack_technical_contract_failed")
            inspection={"output_id":asset_id,"execution_concept_id":plan["ec_id"],"production_route":{"method":method},
                        "intent":snapshot["workflow"]["creative_mode"],"needs_captions":True,"checks":copy.deepcopy(checks[label])}
            native=self.worker.sources.get("core/production_qa.py","required_checks")(inspection)
            require(isinstance(checks[label],dict) and set(checks[label])==set(native),"complete_native_rv_checklist_required")
            for check in checks[label].values():
                require(isinstance(check,dict) and set(check)=={"status","observation","evidence_refs"} and check["status"] in {"PASS","FAIL","UNSCORED"} and
                        isinstance(check["observation"],str) and 0<len(check["observation"].strip())<=2000 and isinstance(check["evidence_refs"],list) and
                        len(check["evidence_refs"])<=32 and all(isinstance(x,str) and 0<len(x)<=1000 for x in check["evidence_refs"]),"literal_rv_qa_observation_draft_required")
                for evidence in check["evidence_refs"]:
                    if evidence=="asset:"+ref["sha256"]:continue
                    stamp=re.fullmatch(r"timecode@([0-9]+(?:\.[0-9]{1,3})?)(?:-([0-9]+(?:\.[0-9]{1,3})?))?",evidence)
                    require(stamp is not None,"hash_or_output_timecode_rv_evidence_required")
                    require(0<=float(stamp[1])<=float(stamp[2] or stamp[1])<=probe["duration_ms"]/1000,"rv_evidence_timecode_out_of_bounds")
            scored=self.worker.sources.get("core/production_qa.py","evaluate")(inspection)
            variants.append({"label":label,"rv_id":result["rv_id"],"asset_sha256":result["sha256"],"original":ref,"probe":probe,
                             "inspection":inspection,"gate_status":scored["gate_status"],"required_checks":scored["required_checks"],"checks":scored["checks"]})
        return {"schema":"local-rv-pack-inspection-draft.v1","batch_id":batch_id,"batch_digest":batch["digest"],"run_id":run_id,
                "master_job_id":plan["master_job_id"],"master_sha256":plan["master_sha256"],"edit_authorisation_reference":plan["reference"],
                "variants":variants,"complete":all(v["gate_status"]=="PASS" for v in variants),"human_pack_review_required":True,
                "output_qa_accepted":False,"export_verified":False,"paid_calls":0,"published":False,"source_manifest_digest":self.worker.sources.digest}
    def create_inspection_draft(self,p,args):
        require(isinstance(args,dict) and set(args)=={"batch_id","run_id","expected_draft_revision","checks","request_id"},"closed_local_rv_pack_draft_required")
        for k in ("batch_id","run_id","request_id"):identifier(args[k])
        require(type(args["expected_draft_revision"]) is int and args["expected_draft_revision"]>=0,"integer_rv_pack_revision_required")
        a=self._owner(p);request=digest(args)
        with self.drafts.store.transaction() as db:
            a=self._owner(p)
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            require({"rv_pack_drafts_no_update","rv_pack_drafts_no_delete"}<=triggers,"rv_pack_drafts_offline_provisioning_required")
            old=db.execute("SELECT * FROM rv_pack_drafts WHERE tenant=? AND subject=? AND client_id=? AND request_id=?",(p.tenant,p.subject,a.client_id,args["request_id"])).fetchone()
            if old:
                require(old["request_digest"]==request and old["session_hash"]==a.session_hash,"rv_pack_draft_request_conflict")
                return {"report_draft_id":old["id"],"revision":old["revision"],"accepted":False,"export_verified":False}
            latest=db.execute("SELECT MAX(revision) FROM rv_pack_drafts WHERE tenant=? AND subject=? AND run_id=?",(p.tenant,p.subject,args["run_id"])).fetchone()[0] or 0
            require(latest==args["expected_draft_revision"],"stale_rv_pack_draft_revision")
            packet=self._source(p,args["batch_id"],args["run_id"],args["checks"])
            rid="rvqa_"+uuid.uuid4().hex
            db.execute("INSERT INTO rv_pack_drafts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(rid,p.tenant,p.subject,a.client_id,a.session_hash,args["run_id"],latest+1,args["request_id"],request,canonical(packet),digest(packet),time.time()))
            return {"report_draft_id":rid,"revision":latest+1,"complete_observations":packet["complete"],"accepted":False,"export_verified":False,"paid_calls":0}
    def _current_run(self,p,batch_id,run_id):
        a=self._owner(p)
        with self.drafts.store.read() as db:
            row=db.execute("SELECT * FROM rv_pack_drafts WHERE tenant=? AND subject=? AND run_id=? ORDER BY revision DESC LIMIT 1",(p.tenant,p.subject,run_id)).fetchone()
        require(row is not None and (row["client_id"],row["session_hash"])==(a.client_id,a.session_hash),"current_original_rv_pack_draft_required")
        packet=json.loads(row["packet"])
        require(digest(packet)==row["packet_digest"] and packet["batch_id"]==batch_id,"rv_pack_draft_changed")
        checks={v["label"]:v["inspection"]["checks"] for v in packet["variants"]}
        fresh=self._source(p,batch_id,run_id,checks)
        require(fresh==packet,"rv_pack_outputs_or_evidence_changed")
        return packet
    def current_for_batch(self,p,batch_id):
        self._owner(p)
        with self.worker.engine._read() as db:
            batch=self.worker.engine._batch(db,p,batch_id)
            jobs=[dict(r) for r in db.execute("SELECT * FROM jobs WHERE batch_id=? ORDER BY position",(batch_id,)) if json.loads(r["request"])["stage"]=="video_master"]
        require(1<=len(jobs)<=16 and all(j["state"]=="qa_pass" for j in jobs),"complete_owned_reel_masters_required")
        packs=[]
        for job in jobs:
            with self.worker.store.read() as db:
                runs=db.execute("SELECT id,plan FROM runs WHERE tenant=? AND subject=? AND state='rendered' ORDER BY created DESC",(p.tenant,p.subject)).fetchall()
            eligible=[]
            for row in runs:
                if json.loads(row["plan"])["master_job_id"]!=job["id"]:continue
                try:self.worker.status(p,row["id"])
                except Exception:continue # old/superseded consent cannot qualify
                eligible.append(row["id"])
            require(len(eligible)==1,"one_current_accepted_rv_edit_run_per_master_required")
            packs.append(self._current_run(p,batch_id,eligible[0]))
        refs=[v["original"] for pack in packs for v in pack["variants"]]
        return {"schema":"reels-local-rv-release.v1","batch_id":batch_id,"batch_digest":batch["digest"],"complete":all(pack["complete"] for pack in packs),
                "originals":refs,"packs":packs,"human_pack_review_required":True,"output_qa_accepted":False,"export_verified":False,"published":False,"paid_calls":0}
