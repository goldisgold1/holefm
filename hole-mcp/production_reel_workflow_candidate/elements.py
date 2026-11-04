"""Saved native Element verification for an exact owned Reels plan.

No Element ID is accepted from a tool. The fixed native state.element_for lookup
selects the existing Character; the reviewed native CLI preflight verifies it.
Capture is a service-only explicit read/receipt operation, never a paid submit.
Projection only reads this journal and never refreshes a provider.
"""
from contextlib import closing
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sqlite3
import time

from generation_candidate.batch_mcp.validation import canonical,digest
from .contracts import require,identifier

ELEMENT_SCHEMA="""
CREATE TABLE element_observations(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,native_plan_id TEXT,queue_id TEXT,material_digest TEXT,
 receipt_json TEXT,receipt_digest TEXT,created REAL);
CREATE TRIGGER elements_no_update BEFORE UPDATE ON element_observations BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER elements_no_delete BEFORE DELETE ON element_observations BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""


@dataclass(frozen=True)
class SavedElementReceipt:
    reference:str
    tenant:str
    subject:str
    native_plan_id:str
    native_plan_digest:str
    queue_id:str
    character_profile:str
    element_id:str
    element_name:str
    frame_sha256:str
    source_sha256:str
    registry_digest:str
    model:str
    checked_at:float
    expires_at:float
    source_manifest_digest:str


class NativeElementBindings:
    def __init__(self,owned_plans,contexts,resolver,admission,sources,transport,database,*,enabled=False,clock=time.time):
        self.owned,self.contexts,self.resolve,self.admission,self.sources,self.transport=owned_plans,contexts,resolver,admission,sources,transport
        self.database,self.enabled,self.clock=Path(database).absolute(),enabled,clock

    def _owner(self,p):
        require(self.enabled is True,"native_element_bindings_disabled")
        self.sources.check()
        value=self.resolve(p,frozenset({"production.read","generation.plan"}))
        require((value.tenant,value.subject)==(p.tenant,p.subject) and (value.tenant,value.owner,value.role)==("main","Vincent","owner"),"owned_native_generate_required")
        return value

    def _material(self,p,record,queue_id):
        native=self._owner(p)
        require(record["owner"]=={"tenant":p.tenant,"subject":p.subject,"native_owner_id":"ceo"},"current_owned_native_plan_required")
        selected=[r for r in record["queue_items"] if r["queue_id"]==queue_id]
        saved=[r for r in record["native_plan"]["jobs"] if r["id"]==queue_id]
        require(len(selected)==len(saved)==1,"native_element_queue_binding_required")
        q=selected[0];item=q["item"];route=saved[0].get("production_route") or {}
        require(route.get("engine")=="kling_mc" and route.get("method")=="kling_motion_control" and item.get("engine_policy")=="locked", "native_element_requires_locked_kling_motion")
        profile=identifier(item.get("character_profile"))
        # Actual native saved registry; no list-all or arbitrary file selector.
        with self.contexts.sources.guard():
            registry=self.contexts.sources._module("state").element_for(profile)
        require(isinstance(registry,dict) and str(registry.get("element_id") or "").isdigit() and registry.get("element_name")=="scarlett_1", "native_saved_character_element_required")
        assets=q["assets"]
        def original(field,role):
            location=item.get(field);rows=[a for a in assets if a["location"]==location and a["role"]==role]
            require(len(rows)==1 and rows[0].get("sha256") and rows[0].get("bytes"),"owned_native_kling_original_binding_required")
            return rows[0]
        frame,source=original("first_frame","first_frame"),original("source_video","motion")
        require(frame["mime"].startswith("image/") and source["mime"].startswith("video/"),"native_kling_original_media_kinds_required")
        material={"tenant":p.tenant,"subject":p.subject,"native_plan_id":record["native_plan"]["id"],"native_plan_digest":record["native_plan"]["digest"],
                  "queue_id":queue_id,"character_profile":profile,"element_id":str(registry["element_id"]),"element_name":registry["element_name"],
                  "frame_sha256":frame["sha256"],"source_sha256":source["sha256"],"registry_digest":digest(registry),"source_manifest_digest":self.sources.digest}
        return material,frame,source

    def _db(self):
        require(self.database.is_file() and not self.database.is_symlink(),"native_element_journal_offline_provisioning_required")
        db=sqlite3.connect(self.database,timeout=3,isolation_level=None);db.row_factory=sqlite3.Row
        try:
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            require({"elements_no_update","elements_no_delete"}<=triggers,"native_element_immutable_schema_required")
            return db
        except BaseException:db.close();raise

    def capture_for_plan(self,p,native_plan_id,queue_id):
        """Private explicit worker operation; zero credits, no public MCP entry."""
        require(callable(self.admission),"shared_native_admission_required")
        identifier(native_plan_id);identifier(queue_id)
        with self.admission():
            record=self.owned.current_owned(p,native_plan_id)
            material,frame,source=self._material(p,record,queue_id)
            with closing(self._db()):pass
        selected=next(q for q in record["queue_items"] if q["queue_id"]==queue_id)
        row={"normalized_engine":"kling3_mc","method":"driving_video","ec_id":selected["item"]["execution_concept_id"],
             "request_fingerprint":digest(material),"reuse_element":material["element_name"],"prompt":{"text":"<<<"+material["element_id"]+">>>"},
             "accepted_first_frame":{"path":frame["location"],"sha256":frame["sha256"]},"source_video":{"local_path":source["location"],"sha256":source["sha256"]}}
        packet=self.sources.get("scripts/c5_kling_cli_adapter.py","build_request")(row,element_id=material["element_id"],element_name=material["element_name"])
        observed=self.transport.preflight(packet) # read-only actual native queries; no generation
        require(observed["model"]=="kling-video-v3_0" and observed["element_id"]==material["element_id"] and observed["element_name"]==material["element_name"] and
                self.clock()-60<=observed["checked_at"]<=self.clock(),"native_element_current_observation_required")
        reference="kobs_"+digest({"material":material,"observed":observed})
        receipt=SavedElementReceipt(reference,**{k:v for k,v in material.items() if k!="source_manifest_digest"},model="kling-video-v3_0",
                                    checked_at=observed["checked_at"],expires_at=min(self.clock()+900,observed["checked_at"]+900),source_manifest_digest=self.sources.digest)
        raw=canonical(asdict(receipt))
        with self.admission(),closing(self._db()) as db:
            current=self.owned.current_owned(p,native_plan_id);fresh,_,_=self._material(p,current,queue_id)
            require(fresh==material,"native_element_source_changed_during_query")
            db.execute("PRAGMA synchronous=FULL");db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("INSERT OR IGNORE INTO element_observations VALUES(?,?,?,?,?,?,?,?,?)",(reference,p.tenant,p.subject,native_plan_id,queue_id,digest(material),raw,digest(asdict(receipt)),self.clock()))
                db.commit()
            except BaseException:db.rollback();raise
        return asdict(receipt)

    def current(self,p,record,queue_id,*,require_fresh=False):
        """Current native binding to a historical saved provider observation.

        Its observation TTL does not expire the immutable plan or strand an
        already-paid task's poll/collection. Actual paid admission independently
        requires a fresh native model/Element/account preflight (at most60s).
        A service explicitly requesting fresh discovery may require_fresh=True;
        this read never refreshes a provider or renews approval.
        """
        require(callable(self.admission),"shared_native_admission_required")
        with self.admission():
            current=self.owned.current_owned(p,record["native_plan"]["id"])
            require(current==record,"native_element_owned_plan_changed")
            material,_,_=self._material(p,current,queue_id)
            with closing(self._db()) as db:
                rows=db.execute("SELECT receipt_json,receipt_digest FROM element_observations WHERE tenant=? AND subject=? AND native_plan_id=? AND queue_id=? AND material_digest=? ORDER BY created DESC LIMIT 1",
                    (p.tenant,p.subject,record["native_plan"]["id"],queue_id,digest(material))).fetchall()
            require(len(rows)==1,"native_verified_element_observation_missing")
            raw=json.loads(rows[0]["receipt_json"])
            require(digest(raw)==rows[0]["receipt_digest"] and type(raw["checked_at"]) in (int,float) and
                    raw["checked_at"]<=self.clock() and raw["checked_at"]<raw["expires_at"]<=raw["checked_at"]+900 and
                    all(raw.get(k)==v for k,v in material.items()),"native_element_observation_expired_or_changed")
            require(not require_fresh or raw["expires_at"]>self.clock(),"native_element_observation_freshness_required")
            return SavedElementReceipt(**raw)
