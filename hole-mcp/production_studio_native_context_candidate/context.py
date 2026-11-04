"""Current native saved records, immutable catalog and exact Studio bindings.

No constructor provisions tables, files or credentials. Operator composition
provides the existing original-request verifier and native shared admission.
"""
from contextlib import contextmanager
import copy
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import threading
import time

from production_studio_recipe_candidate.service import StudioError, canonical, digest, identifier

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
NATIVE=("server/store.ts","server/keys.ts","server/wavespeed.ts","server/generate.ts")
SOURCE_NAMES=(*NATIVE,"context/native_context.mjs","context/worker.mjs","context/context.py","context/child_exec.py","planner/planner.mjs","planner/source-manifest.json")
TABLES=("studio_context_meta","studio_catalog_requests","studio_catalog_results","studio_context_bindings","studio_context_audit")
SCHEMA="""
CREATE TABLE studio_context_meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO studio_context_meta VALUES('schema','native-studio-context.v1');
CREATE TABLE studio_catalog_requests(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,client_id TEXT NOT NULL,
 request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,grant_binding TEXT NOT NULL,expected_revision INTEGER NOT NULL,
 owner_instruction TEXT NOT NULL,created INTEGER NOT NULL,UNIQUE(tenant,subject,client_id,request_id));
CREATE TABLE studio_catalog_results(request TEXT PRIMARY KEY REFERENCES studio_catalog_requests(id),revision INTEGER NOT NULL,
 capture_digest TEXT,capture_json TEXT,error TEXT,created INTEGER NOT NULL);
CREATE TABLE studio_context_bindings(studio_id TEXT PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,
 native_plan_id TEXT NOT NULL,plan_digest TEXT NOT NULL,request_json TEXT NOT NULL,capture_json TEXT NOT NULL,
 binding_digest TEXT NOT NULL,created INTEGER NOT NULL);
CREATE TABLE studio_context_audit(sequence INTEGER PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,client_id TEXT,
 action TEXT NOT NULL,reference TEXT NOT NULL,details_digest TEXT NOT NULL,created INTEGER NOT NULL);
"""+"\n".join("CREATE TRIGGER "+table+"_no_"+op.lower()+" BEFORE "+op+" ON "+table+" BEGIN SELECT RAISE(ABORT,'immutable'); END;" for table in TABLES for op in ("UPDATE","DELETE"))


def safe(path):
    p=Path(path).absolute()
    if not p.is_file() or p.resolve()!=p or p.is_symlink() or p.stat().st_nlink!=1 or any(a.is_symlink() for a in p.parents):raise StudioError("native_context_path_unsafe")
    return p


class ContextStore:
    def __init__(self,database,admission):
        self.path=safe(database);self.inode=(self.path.stat().st_dev,self.path.stat().st_ino);self.admission=admission
        if not callable(admission):raise StudioError("shared_native_context_admission_required")
        with self.connect() as db:
            row=db.execute("SELECT value FROM studio_context_meta WHERE name='schema'").fetchone()
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not row or row[0]!="native-studio-context.v1" or not {t+"_no_"+op for t in TABLES for op in ("update","delete")}<=triggers:raise StudioError("studio_context_schema_not_provisioned")
    @contextmanager
    def connect(self,write=False):
        p=safe(self.path)
        if (p.stat().st_dev,p.stat().st_ino)!=self.inode:raise StudioError("studio_context_storage_replaced")
        db=sqlite3.connect(p.as_uri()+"?mode="+("rw" if write else "ro"),uri=True,isolation_level=None,timeout=5);db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON");db.execute("PRAGMA synchronous=FULL" if write else "PRAGMA query_only=ON")
        try:yield db
        finally:db.close()
    @contextmanager
    def transaction(self):
        with self.admission(),self.connect(True) as db:
            db.execute("BEGIN IMMEDIATE")
            try:yield db;db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise
    @staticmethod
    def audit(db,p,client,action,ref,details):db.execute("INSERT INTO studio_context_audit(tenant,subject,client_id,action,reference,details_digest,created) VALUES(?,?,?,?,?,?,?)",(p.tenant,p.subject,client,action,ref,digest(details),int(time.time())))
    def latest(self,p):
        with self.connect() as db:
            row=db.execute("SELECT r.capture_json,r.capture_digest,r.revision FROM studio_catalog_results r JOIN studio_catalog_requests q ON q.id=r.request WHERE q.tenant=? AND q.subject=? AND r.error IS NULL ORDER BY r.revision DESC LIMIT 1",(p.tenant,p.subject)).fetchone()
        if row is None:raise StudioError("explicit_native_catalog_capture_required")
        value=json.loads(row["capture_json"])
        if canonical(value)!=row["capture_json"] or digest(value)!=row["capture_digest"]:raise StudioError("studio_catalog_integrity_failed")
        return value,row["revision"]
    def binding(self,p,dag):
        with self.connect() as db:row=db.execute("SELECT * FROM studio_context_bindings WHERE tenant=? AND subject=? AND plan_digest=?",(p.tenant,p.subject,dag["plan_digest"])).fetchone()
        if row is None:raise StudioError("bound_studio_source_missing")
        request,capture=json.loads(row["request_json"]),json.loads(row["capture_json"])
        material={"studio_id":row["studio_id"],"plan_digest":row["plan_digest"],"request":request,"capture":capture}
        if digest(material)!=row["binding_digest"] or canonical(request)!=row["request_json"] or canonical(capture)!=row["capture_json"]:raise StudioError("studio_binding_integrity_failed")
        return row,request,capture


class ContextPins:
    def __init__(self,native_root,expected):
        self.native_root=Path(native_root).absolute();self.expected=dict(expected)
        if set(self.expected)!=set(SOURCE_NAMES):raise StudioError("exact_native_context_source_pins_required")
    def __call__(self):
        for name,expected in self.expected.items():
            p=HERE/name[8:] if name.startswith("context/") else WORK/"production_studio_recipe_candidate"/name[8:] if name.startswith("planner/") else self.native_root/name
            if hashlib.sha256(safe(p).read_bytes()).hexdigest()!=expected:raise StudioError("native_context_source_changed")
        return digest(self.expected)


class FixedNativeContextPort:
    """Private source-pinned child. No bearer or credential is serialized."""
    def __init__(self,node,pins,access,*,native_data,admission,held_check,enabled=False,credential_reuse_enabled=False,timeout=25):
        if any(type(v)is not bool for v in (enabled,credential_reuse_enabled)) or not callable(admission) or not callable(held_check) or type(timeout)is not int or not 1<=timeout<=30:raise StudioError("explicit_native_context_configuration_required")
        self.node=safe(node);self.pins,self.access,self.data,self.admission,self.held=pins,access,Path(native_data).absolute(),admission,held_check
        self.enabled,self.reuse,self.timeout=enabled,credential_reuse_enabled,timeout
    def owner(self,p,*,capture=False):
        if self.enabled is not True:raise StudioError("native_context_disabled")
        self.pins();fresh=self.access.resolve(p,{"generation.read","generation.plan"});grant=self.access.for_principal(p)
        if (fresh.tenant,fresh.owner,fresh.role,fresh.task_owner_id)!=("main","Vincent","owner","ceo") or fresh.subject!=p.subject:raise StudioError("current_original_native_studio_owner_required")
        if capture and (not fresh.allowed_tools or "generation_studio_catalog_capture" not in fresh.allowed_tools):raise StudioError("catalog_capture_tool_not_granted")
        native=getattr(self.access.sso,"paths",{}).get("main")
        if native is None or Path(native).resolve()!=safe(self.data/"workspace.sqlite"):raise StudioError("native_context_sso_store_mismatch")
        return fresh,grant
    def read_saved(self,p,request):return self._run(p,"read_saved",request)
    def capture_catalog(self,p):return self._run(p,"capture_catalog",None)
    def _run(self,p,action,request):
        capture=action=="capture_catalog";self.owner(p,capture=capture)
        if capture and self.reuse is not True:raise StudioError("existing_owner_catalog_key_reuse_not_activated")
        configuration={"schema":"native-studio-context-request.v1","native_root":str(self.pins.native_root),"native_data":str(self.data),"native_user_id":p.subject[5:],"pins":self.pins.expected,"action":action,"request":request,"existing_owner_key_reuse":capture}
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LC_ALL"}}
        command=[str(self.node),"--experimental-transform-types",str(HERE/"worker.mjs")]
        if sys.platform=="linux":
            command=[sys.executable,"-I","-B",str(HERE/"child_exec.py"),str(os.getpid()),str(self.node),str(HERE/"worker.mjs")]
        with self.admission():
            self.owner(p,capture=capture)
            if not self.held():raise StudioError("shared_native_context_admission_missing")
            child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env)
            messages=queue.Queue(maxsize=4);stopped=threading.Event()
            def reader():
                try:
                    while not stopped.is_set():
                        line=child.stdout.readline(17000001)
                        while not stopped.is_set():
                            try:messages.put(line,timeout=.1);break
                            except queue.Full:pass
                        if not line or len(line)>17000000:return
                except Exception:pass
            thread=threading.Thread(target=reader,daemon=True);thread.start();deadline=time.monotonic()+self.timeout;events=0
            try:
                child.stdin.write(canonical(configuration).encode()+b"\n");child.stdin.flush()
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise StudioError("native_catalog_capture_uncertain" if capture else "native_saved_context_timeout")
                    try:line=messages.get(timeout=min(remaining,.5))
                    except queue.Empty:
                        if child.poll()is not None:raise StudioError("native_context_reply_lost")
                        continue
                    if not line or len(line)>17000000:raise StudioError("native_context_reply_lost")
                    value=json.loads(line);events+=1
                    if events>16:raise StudioError("native_context_protocol_bound")
                    if value.get("op")=="complete":
                        if set(value)!={"op","result"}:raise StudioError("native_context_protocol_invalid")
                        self.owner(p,capture=capture);self.pins();return value["result"]
                    if not capture or set(value)!={"id","op","native_user_id"} or value["op"]!="current_catalog_proof" or value["native_user_id"]!=p.subject[5:] or type(value["id"])is not int or value["id"]!=events:raise StudioError("native_context_protocol_invalid")
                    self.owner(p,capture=True)
                    if not self.held():raise StudioError("shared_native_context_admission_missing")
                    child.stdin.write(canonical({"id":value["id"],"ok":True,"data":{"schema":"current-studio-catalog-proof.v1","native_user_id":p.subject[5:],"current":True}}).encode()+b"\n");child.stdin.flush()
            finally:
                stopped.set()
                if child.poll()is None:child.kill()
                try:child.wait(timeout=3)
                except Exception:pass
                thread.join(timeout=.5)
                for stream in (child.stdin,child.stdout):stream.close()


class CatalogCapture:
    TOOL="generation_studio_catalog_capture"
    def __init__(self,store,port,access,*,enabled=False):self.store,self.port,self.access,self.enabled=store,port,access,enabled
    def _owner(self,p):
        if self.enabled is not True:raise StudioError("studio_catalog_capture_disabled")
        fresh,grant=self.port.owner(p,capture=True)
        return fresh,grant
    def capture(self,p,expected_revision,request_id,owner_instruction):
        identifier(request_id)
        if type(expected_revision)is not int or not 0<=expected_revision<9007199254740991 or not isinstance(owner_instruction,str) or not 1<=len(owner_instruction.strip())<=500:raise StudioError("explicit_catalog_capture_instruction_required")
        fresh,grant=self._owner(p)
        fingerprint=digest({"expected_revision":expected_revision,"owner_instruction":owner_instruction})
        binding=digest({"grant":grant.grant_reference,"session":grant.session_binding,"client":grant.client_id})
        with self.store.admission():
            fresh,grant=self._owner(p)
            with self.store.connect() as db:
                prior=db.execute("SELECT * FROM studio_catalog_requests WHERE tenant=? AND subject=? AND client_id=? AND request_id=?",(p.tenant,p.subject,grant.client_id,request_id)).fetchone()
                if prior:
                    if prior["fingerprint"]!=fingerprint or prior["grant_binding"]!=binding:raise StudioError("studio_catalog_idempotency_conflict")
                    result=db.execute("SELECT * FROM studio_catalog_results WHERE request=?",(prior["id"],)).fetchone()
                    if result is None or result["error"]:raise StudioError("studio_catalog_attempt_uncertain_no_automatic_retry")
                    capture=json.loads(result["capture_json"])
                    if digest(capture)!=result["capture_digest"]:raise StudioError("studio_catalog_integrity_failed")
                    self._owner(p);return self._result(prior["id"],result["revision"],capture,True)
                revision=db.execute("SELECT COALESCE(MAX(r.revision),0) FROM studio_catalog_results r JOIN studio_catalog_requests q ON q.id=r.request WHERE q.tenant=? AND q.subject=? AND r.error IS NULL",(p.tenant,p.subject)).fetchone()[0]
                if revision!=expected_revision:raise StudioError("stale_studio_catalog_revision")
            ref="catalog_"+digest({"tenant":p.tenant,"subject":p.subject,"client":grant.client_id,"request_id":request_id})[:40]
            with self.store.transaction() as db:
                db.execute("INSERT INTO studio_catalog_requests VALUES(?,?,?,?,?,?,?,?,?,?)",(ref,p.tenant,p.subject,grant.client_id,request_id,fingerprint,binding,expected_revision,owner_instruction,int(time.time())))
                self.store.audit(db,p,grant.client_id,"explicit_native_catalog_capture_started",ref,{"request_id":request_id,"instruction":owner_instruction})
            try:
                capture=self.port.capture_catalog(p)
                if (not isinstance(capture,dict) or set(capture)!={"schema","source","cached_at","provider_observed_at","models","provider_model_reads","paid_generation_calls","uploads"} or capture["schema"]!="native-studio-catalog-capture.v1" or capture["source"]!="native_WaveSpeed.models.cache" or capture["provider_observed_at"]is not None or capture["provider_model_reads"]!=1 or capture["paid_generation_calls"]!=0 or capture["uploads"]!=0 or type(capture["cached_at"])is not int or not isinstance(capture["models"],list) or not 1<=len(capture["models"])<=4096):raise StudioError("closed_native_catalog_capture_required")
                self._owner(p)
                with self.store.transaction() as db:
                    self._owner(p);db.execute("INSERT INTO studio_catalog_results VALUES(?,?,?,?,?,?)",(ref,revision+1,digest(capture),canonical(capture),None,int(time.time())))
                    self.store.audit(db,p,grant.client_id,"native_catalog_snapshot_saved",ref,{"capture_digest":digest(capture),"models":len(capture["models"])})
                return self._result(ref,revision+1,capture,False)
            except BaseException:
                with self.store.transaction() as db:
                    db.execute("INSERT OR IGNORE INTO studio_catalog_results VALUES(?,?,?,?,?,?)",(ref,expected_revision,None,None,"uncertain",int(time.time())))
                    self.store.audit(db,p,grant.client_id,"native_catalog_capture_held_no_automatic_retry",ref,{"request_id":request_id})
                raise
    @staticmethod
    def _result(ref,revision,capture,replayed):return {"schema":"native-studio-catalog-receipt.v1","catalog_id":ref,"revision":revision,"capture_digest":digest(capture),"cached_at":capture["cached_at"],"provider_observed_at":None,"model_count":len(capture["models"]),"provider_model_reads":0 if replayed else 1,"paid_generation_calls":0,"uploads":0,"replayed":replayed}


class NativeVaultAssets:
    """Concrete principal -> private six-field native vault identity bridge."""
    def __init__(self,port,proof):self.port,self.proof=port,proof
    def open_original(self,p,asset_id):
        identity=self.proof.identity("generation_vault_asset_detail")
        if (identity.get("tenant"),identity.get("subject"))!=(p.tenant,p.subject):raise StudioError("native_vault_original_owner_changed")
        handle=self.port.open_original(identity,asset_id)
        try:
            r=handle.receipt
            if (r.get("schema")!="native-vault-original.v1" or (r.get("tenant"),r.get("subject"),r.get("user_id"))!=(p.tenant,p.subject,p.subject[5:]) or r.get("native_asset_id")!=asset_id or r.get("original_bytes_verified")is not True or r.get("ownership_verified")is not True or r.get("provider_called")is not False or r.get("upload_authorized")is not False):raise StudioError("verified_native_original_required")
            return handle
        except BaseException:handle.close();raise
    def describe(self,p,asset_id):
        handle=self.open_original(p,asset_id)
        try:
            r=copy.deepcopy(handle.receipt)
            if (r.get("schema")!="native-vault-original.v1" or (r.get("tenant"),r.get("subject"),r.get("user_id"))!=(p.tenant,p.subject,p.subject[5:]) or r.get("native_asset_id")!=asset_id or r.get("original_bytes_verified")is not True or r.get("ownership_verified")is not True or r.get("provider_called")is not False or r.get("upload_authorized")is not False):raise StudioError("verified_native_original_required")
            return r
        finally:handle.close()
    def asset(self,p,asset_id):
        handle=self.open_original(p,asset_id);r=handle.receipt
        def chunks():
            try:yield from handle.chunks()
            finally:handle.close()
        return r["mime"],chunks()


class NativeStudioSources:
    def __init__(self,native_plans,port,store,originals,owner_resolver,compiler,*,enabled=False,max_original_total_bytes=256*1024*1024,clock=time.time):
        if type(enabled)is not bool or type(max_original_total_bytes)is not int or not 1<=max_original_total_bytes<=1024*1024*1024:raise StudioError("bounded_native_studio_context_configuration_required")
        self.plans,self.port,self.store,self.originals,self.resolve,self.compiler,self.enabled=native_plans,port,store,originals,owner_resolver,compiler,enabled
        self.max_original_total_bytes,self.clock=max_original_total_bytes,clock
    def owner(self,p):
        if self.enabled is not True:raise StudioError("native_studio_sources_disabled")
        fresh=self.resolve(p,{"generation.read","generation.plan"})
        if (fresh.tenant,fresh.subject,fresh.owner,fresh.role,fresh.task_owner_id)!=("main",p.subject,"Vincent","owner","ceo"):raise StudioError("current_original_native_studio_owner_required")
        return fresh
    def _capture(self,p,request):
        self.owner(p);identifier(request.get("native_plan_id"))
        owned=self.plans.current_owned(p,request["native_plan_id"])
        if (owned.get("schema")!="native-owned-production-plan.v1" or owned.get("owner")!={"tenant":p.tenant,"subject":p.subject,"native_owner_id":"ceo"} or owned.get("native_plan_digest")!=digest(owned["native_plan"]) or owned["native_plan"]["id"]!=request["native_plan_id"] or request.get("expected_native_revision")!=owned["native_plan_digest"]):raise StudioError("stale_owned_native_studio_plan")
        saved=self.port.read_saved(p,request)
        if saved.get("schema")!="native-studio-saved-records.v1" or saved.get("native_user_id")!=p.subject[5:]:raise StudioError("native_studio_saved_owner_changed")
        catalog,_revision=self.store.latest(p)
        # Native WaveSpeed.models uses DAY=24*3600_000. A saved planning read
        # holds when that cache would expire; it never performs native refresh.
        age=int(self.clock()*1000)-catalog["cached_at"]
        if not 0<=age<24*3600_000:raise StudioError("saved_native_catalog_expired_explicit_capture_required")
        wanted=set(saved["model_ids"]);models=[m for m in catalog["models"] if m["modelId"] in wanted]
        if request["mode"]=="playground" and len(models)!=1:raise StudioError("explicit_native_model_capture_missing")
        if not models or len(models)>128:raise StudioError("bounded_captured_native_models_required")
        if sum(row["size"] for row in saved["assets"])>self.max_original_total_bytes:raise StudioError("native_studio_context_original_hash_budget_exceeded")
        assets=[]
        for row in saved["assets"]:
            r=self.originals.describe(p,row["id"])
            if (r["native_asset_id"],r["bytes"],r["mime"],r["kind"])!=(row["id"],row["size"],row["mime"],row["kind"]):raise StudioError("native_studio_original_metadata_changed")
            assets.append({**row,"sha256":r["sha256"]})
        return {"schema":"native-studio-capture.v1","native_plan_id":request["native_plan_id"],"native_revision":owned["native_plan_digest"],"native_user_id":p.subject[5:],"tenant":p.tenant,"subject":p.subject,"role":"owner","generate_mode":True,"settings":saved["settings"],"assets":assets,"characters":saved["characters"],"prompts":saved["prompts"],"catalog":{"source":"native_WaveSpeed.models.cache","cached_at":catalog["cached_at"],"models":models}}
    @contextmanager
    def guard(self,p,request):
        with self.store.admission():
            self.owner(p);capture=self._capture(p,request)
            yield copy.deepcopy(capture)
            self.owner(p)
    @contextmanager
    def guard_plan(self,p,dag):
        with self.store.admission():
            self.owner(p);row,request,capture=self.store.binding(p,dag)
            if dag["native_plan_id"]!=row["native_plan_id"] or dag["native_revision"]!=request["expected_native_revision"]:raise StudioError("bound_native_studio_plan_changed")
            current=self._capture(p,request)
            if canonical(current)!=canonical(capture) or canonical(self.compiler.plan(request,current))!=canonical(dag):raise StudioError("native_studio_bound_source_changed")
            yield
            self.owner(p)
            if canonical(self._capture(p,request))!=canonical(capture):raise StudioError("native_studio_bound_source_changed")
    guard_owned=guard_plan


class BoundStudioPlanner:
    """Keep the frozen draft bytes; an orphan without binding is unusable."""
    def __init__(self,planner,sources,store):self.planner,self.sources,self.store=planner,sources,store
    def draft(self,p,request,expected_revision,request_id):
        with self.store.admission(),self.sources.guard(p,request) as capture:
            result=self.planner.draft(p,request,expected_revision,request_id)
            if canonical(self.planner.compiler.plan(request,capture))!=canonical(result["plan"]):raise StudioError("studio_draft_capture_changed")
            material={"studio_id":result["studio_plan_id"],"plan_digest":result["plan_digest"],"request":request,"capture":capture}
            with self.store.transaction() as db:
                row=db.execute("SELECT binding_digest FROM studio_context_bindings WHERE studio_id=?",(result["studio_plan_id"],)).fetchone()
                if row:
                    if row[0]!=digest(material):raise StudioError("studio_binding_request_conflict")
                else:
                    self.sources.owner(p)
                    if canonical(self.sources._capture(p,request))!=canonical(capture):raise StudioError("native_studio_capture_changed_before_binding")
                    db.execute("INSERT INTO studio_context_bindings VALUES(?,?,?,?,?,?,?,?,?)",(result["studio_plan_id"],p.tenant,p.subject,request["native_plan_id"],result["plan_digest"],canonical(request),canonical(capture),digest(material),int(time.time())))
                    self.store.audit(db,p,getattr(self.sources.owner(p),"client_id",None),"studio_source_binding_saved",result["studio_plan_id"],material)
            return result
    def read_owned(self,p,studio_plan_id):
        result=self.planner.read_owned(p,studio_plan_id)
        with self.sources.guard_plan(p,result["plan"]):return result
