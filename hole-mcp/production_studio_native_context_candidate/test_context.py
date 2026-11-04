"""Actual signed original authority + native RO Store/pure planner fixtures.

Owned task/plan facts and vault stream callbacks are synthetic service fixtures;
root's actual authoring/vault packages own their independent native integration.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"full_shared_patch/connector"))
from production_access_candidate.test_access import Fixture
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_studio_recipe_candidate.service import StudioPlanner,StudioDraftStore,NodeStudioCompiler,OriginalStudioAccess,SCHEMA as DRAFT_SCHEMA,StudioError,digest
from .context import ContextStore,ContextPins,FixedNativeContextPort,CatalogCapture,NativeStudioSources,BoundStudioPlanner,NativeVaultAssets,SCHEMA,SOURCE_NAMES,HERE
from .tools import StudioCatalogTools,descriptor


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="studio-context-synthetic-");self.root=Path(self.temp.name)
        self.auth=Fixture(self.root);self.auth.config["principals"]["main.v"]["allowed_tools"].append("generation_studio_catalog_capture")
        self.access=BrowserBoundOwnerAccess(self.auth.config,self.auth.sso,self.auth.grants,self.auth.sources,approved_clients=("fixture-client",),enabled=True)
        self.resolve=OriginalStudioAccess(self.access);self.lock=threading.RLock() # fixture only; no Linux claim
        self.context=self.root/"context.sqlite";self.draft=self.root/"draft.sqlite"
        for path,schema in ((self.context,SCHEMA),(self.draft,DRAFT_SCHEMA)):
            with closing(sqlite3.connect(path)) as db:db.executescript(schema)
        self.store=ContextStore(self.context,lambda:self.lock)
        self.originals={"video":b"video"};self.closed=0
        self.native_plan={"id":"native-plan","digest":digest([]),"jobs":[],"status":"planned"}
        self.owned={"schema":"native-owned-production-plan.v1","owner":{"tenant":"main","subject":"main.v","native_owner_id":"ceo"},"native_plan":self.native_plan,"native_plan_digest":digest(self.native_plan),"task":{"task_id":"synthetic-task"}}
        self.request={"native_plan_id":"native-plan","expected_native_revision":self.owned["native_plan_digest"],"mode":"playground","run":{"modelId":"fixture/video","input":{"duration":5},"assets":{"video":"video"},"characterIds":[],"batch":1}}
        with closing(sqlite3.connect(self.auth.native)) as db:
            for kind,id,value in [("gen_asset","video",{"id":"video","userId":"v","kind":"video","source":"uploaded","name":"Saved video","mime":"video/mp4","ext":"mp4","size":5,"createdAt":1,"characterIds":[],"collectionIds":[],"manual_unknown":{"keep":True},"wsUrl":"https://private.invalid/do-not-return"}),("gen_settings","v",{})]:db.execute("INSERT INTO records VALUES(?,?,?)",(kind,id,json.dumps(value)))
            db.commit()
        native_root=HERE/"native_source"
        expected={name:hashlib.sha256((HERE/name[8:] if name.startswith("context/") else ROOT/"production_studio_recipe_candidate"/name[8:] if name.startswith("planner/") else native_root/name).read_bytes()).hexdigest() for name in SOURCE_NAMES}
        self.pins=ContextPins(native_root,expected)
        self.port=FixedNativeContextPort(shutil.which("node"),self.pins,self.access,native_data=self.root,admission=lambda:self.lock,held_check=lambda:True,enabled=True)
        class CapturePort:
            def owner(s,*args,**kwargs):return self.port.owner(*args,**kwargs)
            def capture_catalog(s,p):
                self.captures+=1
                if self.capture_error:raise StudioError("synthetic_capture_uncertain")
                return copy.deepcopy(self.catalog)
        self.captures=0;self.capture_error=False
        self.catalog={"schema":"native-studio-catalog-capture.v1","source":"native_WaveSpeed.models.cache","cached_at":int(time.time()*1000),"provider_observed_at":None,"models":[{"modelId":"fixture/video","name":"Synthetic native model","type":"video","basePrice":.25,"params":{"video":{"type":"string","format":"uri"},"duration":{"type":"integer","minimum":1,"maximum":10}},"required":["video","duration"]}],"provider_model_reads":1,"paid_generation_calls":0,"uploads":0}
        self.capture=CatalogCapture(self.store,CapturePort(),self.access,enabled=True)
        self.compiler=NodeStudioCompiler(shutil.which("node"),expected_manifest_sha256=hashlib.sha256((ROOT/"production_studio_recipe_candidate/source-manifest.json").read_bytes()).hexdigest())
        self.sources=NativeStudioSources(self,self.port,self.store,self,self.resolve,self.compiler,enabled=True)
        self.planner=StudioPlanner(StudioDraftStore(self.draft,admission=lambda:self.lock),self.compiler,self.sources,self,self.resolve,enabled=True)
        self.bound=BoundStudioPlanner(self.planner,self.sources,self.store)
    def tearDown(self):self.temp.cleanup()
    def current_owned(self,p,native_plan_id):
        self.access.resolve(p,{"generation.read","generation.plan"});self.assertEqual(native_plan_id,"native-plan")
        return copy.deepcopy(self.owned)
    def describe(self,p,id):
        self.access.resolve(p,{"generation.read"});data=self.originals[id]
        return {"schema":"native-vault-original.v1","tenant":p.tenant,"subject":p.subject,"user_id":"v","native_asset_id":id,"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data),"kind":"video","mime":"video/mp4","metadata_revision":digest(id),"original_bytes_verified":True,"ownership_verified":True,"provider_called":False,"upload_authorized":False}
    def asset(self,p,id):return "video/mp4",iter([self.originals[id]])
    def authorized(self,fn):
        with self.access.bind(self.auth.authorization) as p:return fn(p)
    def captured(self):return self.authorized(lambda p:self.capture.capture(p,0,"capture","Read the native model catalog once for my exact saved Studio work"))
    def created(self):self.captured();return self.authorized(lambda p:self.bound.draft(p,self.request,0,"draft"))
    def count(self,table):
        with self.store.connect() as db:return db.execute("SELECT count(*) FROM "+table).fetchone()[0]

    def test_actual_ro_native_saved_context_and_cold_plan_never_fetch_or_write(self):
        before=hashlib.sha256(self.auth.native.read_bytes()).hexdigest()
        result=self.authorized(lambda p:self.port.read_saved(p,self.request))
        self.assertEqual(result["assets"][0]["id"],"video");self.assertNotIn("https://",json.dumps(result))
        with self.assertRaisesRegex(StudioError,"explicit_native_catalog_capture_required"):self.authorized(lambda p:self.bound.draft(p,self.request,0,"cold"))
        self.assertEqual(self.captures,0);self.assertEqual(self.count("studio_context_audit"),0);self.assertEqual(before,hashlib.sha256(self.auth.native.read_bytes()).hexdigest())

    def test_explicit_catalog_capture_native_price_provenance_immutable_receipt_and_retry(self):
        first=self.captured();again=self.captured()
        self.assertEqual(first["catalog_id"],again["catalog_id"]);self.assertTrue(again["replayed"]);self.assertEqual(self.captures,1)
        self.assertEqual(first["provider_observed_at"],None);self.assertEqual(self.count("studio_catalog_requests"),1);self.assertEqual(self.count("studio_context_audit"),2)
        with self.assertRaisesRegex(StudioError,"idempotency_conflict"):self.authorized(lambda p:self.capture.capture(p,0,"capture","conflicting instruction"))
        with self.assertRaisesRegex(StudioError,"stale_studio_catalog_revision"):self.authorized(lambda p:self.capture.capture(p,0,"stale","Explicit new capture"))
        with self.store.connect(True) as db:
            with self.assertRaisesRegex(sqlite3.IntegrityError,"immutable"):db.execute("DELETE FROM studio_catalog_results")

    def test_uncertain_capture_same_request_never_reissues_provider_read(self):
        self.capture_error=True
        with self.assertRaisesRegex(StudioError,"synthetic_capture_uncertain"):self.captured()
        self.capture_error=False
        with self.assertRaisesRegex(StudioError,"uncertain_no_automatic_retry"):self.captured()
        self.assertEqual(self.captures,1);self.assertEqual(self.count("studio_catalog_results"),1)

    def test_bound_actual_native_playground_draft_rebuilds_and_never_writes_native_manual_cache_fields(self):
        before=self.auth.native.read_bytes();result=self.created()
        self.assertEqual(result["plan"]["native_revision"],digest(self.native_plan));self.assertEqual(result["plan"]["jobs"][0]["output_kind"],"video")
        current=self.authorized(lambda p:self.bound.read_owned(p,result["studio_plan_id"]))
        self.assertEqual(current,result);self.assertEqual(self.count("studio_context_bindings"),1)
        self.assertEqual(self.auth.native.read_bytes(),before);self.assertEqual(self.captures,1)
        self.assertIsNone(result["approval"]);self.assertIsNone(result["plan"]["jobs"][0]["price"]["currency"])

    def test_native_settings_original_and_plan_drift_each_deny_bound_saved_plan(self):
        result=self.created()
        self.auth.update("UPDATE records SET data=? WHERE kind='gen_settings'",(json.dumps({"singleImage":{"prompt":"changed"}}),),native=True)
        with self.assertRaisesRegex(StudioError,"bound_source_changed"):self.authorized(lambda p:self.bound.read_owned(p,result["studio_plan_id"]))
        self.auth.update("UPDATE records SET data='{}' WHERE kind='gen_settings'",native=True)
        self.originals["video"]=b"other"
        with self.assertRaisesRegex(StudioError,"bound_source_changed"):self.authorized(lambda p:self.bound.read_owned(p,result["studio_plan_id"]))
        self.originals["video"]=b"video";self.native_plan["status"]="changed";self.owned["native_plan_digest"]=digest(self.native_plan)
        with self.assertRaisesRegex(StudioError,"stale_owned_native"):self.authorized(lambda p:self.bound.read_owned(p,result["studio_plan_id"]))

    def test_concurrent_capture_and_bound_draft_same_request_are_single_receipts(self):
        with ThreadPoolExecutor(max_workers=2) as pool:captures=list(pool.map(lambda _:self.captured(),range(2)))
        self.assertEqual(captures[0]["catalog_id"],captures[1]["catalog_id"]);self.assertEqual(self.captures,1)
        with ThreadPoolExecutor(max_workers=2) as pool:drafts=list(pool.map(lambda _:self.authorized(lambda p:self.bound.draft(p,self.request,0,"concurrent")),range(2)))
        self.assertEqual(drafts[0],drafts[1]);self.assertEqual(self.count("studio_context_bindings"),1)

    def test_original_scope_grant_tool_and_native_role_revocation_deny(self):
        old=self.auth.token(scope="marketing.read self.read chatting.read overview.read")
        with self.access.bind(old) as p:
            with self.assertRaises(Exception):self.port.read_saved(p,self.request)
        with self.assertRaisesRegex(StudioError,"key_reuse_not_activated"):self.authorized(lambda p:self.port.capture_catalog(p))
        self.access.config["principals"]["main.v"]["allowed_tools"].remove("generation_studio_catalog_capture")
        with self.assertRaisesRegex(StudioError,"tool_not_granted"):self.captured()
        self.auth.update("UPDATE grants SET revoked=1")
        with self.assertRaises(Exception):self.authorized(lambda p:self.port.read_saved(p,self.request))

    def test_orphan_frozen_draft_without_binding_is_held_and_no_implicit_schema_create(self):
        self.captured();result=self.authorized(lambda p:self.planner.draft(p,self.request,0,"orphan"))
        with self.assertRaisesRegex(StudioError,"bound_studio_source_missing"):self.authorized(lambda p:self.bound.read_owned(p,result["studio_plan_id"]))
        missing=self.root/"missing.sqlite"
        with self.assertRaises(StudioError):ContextStore(missing,lambda:self.lock)
        self.assertFalse(missing.exists())

    def test_fixed_context_pins_and_closed_request_reject_without_native_mutation(self):
        expected=dict(self.pins.expected);expected["server/store.ts"]="0"*64;self.pins.expected=expected
        with self.assertRaisesRegex(StudioError,"source_changed"):self.authorized(lambda p:self.port.read_saved(p,self.request))
        self.assertEqual(self.count("studio_catalog_requests"),0)

    def test_catalog_descriptor_and_wrapper_are_exact_and_inactive(self):
        spec=descriptor();self.assertEqual(spec["annotations"],{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":True})
        self.assertEqual(spec["securitySchemes"],[{"type":"oauth2","scopes":["generation.read","generation.plan"]}])
        args={"expected_revision":0,"request_id":"tool","owner_instruction":"Explicit one-time model catalog capture"}
        with self.assertRaisesRegex(StudioError,"tool_disabled"):self.authorized(lambda p:StudioCatalogTools(self.capture).call(p,args))
        with self.assertRaisesRegex(StudioError,"closed_studio_catalog"):self.authorized(lambda p:StudioCatalogTools(self.capture,enabled=True).call(p,{**args,"key":"forbidden"}))
        result=self.authorized(lambda p:StudioCatalogTools(self.capture,enabled=True).call(p,args))
        self.assertEqual(result["provider_model_reads"],1);self.assertEqual(self.captures,1)

    def test_concrete_native_vault_identity_facade_validates_receipt_and_closes(self):
        outer=self
        class Proof:
            def identity(s,name):
                outer.assertEqual(name,"generation_vault_asset_detail")
                original=outer.access._request.get()[1];grant=outer.access.for_principal(original)
                return {"tenant":original.tenant,"subject":original.subject,"user_id":"v","client_id":grant.client_id,"grant_id":grant.grant_reference,"session_hash":digest(grant.session_binding)}
        class Vault:
            tamper=False
            def open_original(s,identity,id):
                outer.assertEqual(identity["subject"],"main.v")
                p=outer.access._request.get()[1];receipt=outer.describe(p,id)
                if s.tamper:receipt["subject"]="main.foreign"
                class Handle:
                    closed=False
                    def __init__(h):h.receipt=receipt
                    def chunks(h):yield outer.originals[id]
                    def close(h):
                        if not h.closed:outer.closed+=1;h.closed=True
                return Handle()
        vault=Vault();assets=NativeVaultAssets(vault,Proof())
        def valid(p):
            receipt=assets.describe(p,"video");self.assertEqual(receipt["sha256"],hashlib.sha256(b"video").hexdigest())
            mime,chunks=assets.asset(p,"video");self.assertEqual(mime,"video/mp4");self.assertEqual(b"".join(chunks),b"video")
        self.authorized(valid);self.assertEqual(self.closed,2)
        vault.tamper=True
        with self.assertRaisesRegex(StudioError,"verified_native_original"):self.authorized(lambda p:assets.describe(p,"video"))
        self.assertEqual(self.closed,3)

    def test_generic_read_guard_remains_fail_closed_for_unstarted_child_no_policy_relaxation(self):
        from hole_mcp.backend import read_guard
        before=self.auth.native.read_bytes()
        with self.assertRaises(PermissionError):
            self.authorized(lambda p:self._under_guard(p,read_guard))
        self.assertEqual(self.auth.native.read_bytes(),before);self.assertEqual(self.captures,0)

    def _under_guard(self,p,read_guard):
        with read_guard():return self.port.read_saved(p,self.request)

    def test_factory_rejects_unverified_factories_before_any_provisioning(self):
        from .factory import build_studio_context
        with self.assertRaisesRegex(StudioError,"reviewed_original_native_studio_factories_required"):
            build_studio_context(access=True,native_plans=None,vault_port=None,vault_proof=None,node=shutil.which("node"),native_source_root=HERE/"native_source",native_data=self.root,draft_database=self.root/"must-not-create.sqlite",context_database=self.root/"must-not-create-context.sqlite",admission_root=self.root,context_pins=self.pins.expected,compiler_manifest_sha256="0"*64)
        self.assertFalse((self.root/"must-not-create.sqlite").exists());self.assertFalse((self.root/"must-not-create-context.sqlite").exists())

    def test_native_day_cache_expiry_holds_instead_of_fetch_and_hash_budget_is_checked_first(self):
        self.captured();self.sources.clock=lambda:self.catalog["cached_at"]/1000+24*3600
        with self.assertRaisesRegex(StudioError,"expired_explicit_capture_required"):self.authorized(lambda p:self.bound.draft(p,self.request,0,"expired"))
        self.assertEqual(self.captures,1)
        self.sources.clock=time.time;self.sources.max_original_total_bytes=4
        def forbidden(*args):raise AssertionError("hashing beyond configured budget must not start")
        self.sources.originals=type("NoRead",(),{"describe":forbidden})()
        with self.assertRaisesRegex(StudioError,"original_hash_budget_exceeded"):self.authorized(lambda p:self.bound.draft(p,self.request,0,"large"))

    def test_actual_factory_types_disabled_composition_and_wrong_native_root_hold(self):
        from types import SimpleNamespace
        from .factory import build_studio_context
        from production_plan_authoring_candidate.service import NativePlanService
        from production_vault_transport_candidate.port import FixedNativeVaultPort
        from production_vault_transport_candidate.proof import NativeRequestProof
        # Concrete constructors are read-only/inactive. Task/queue backends are
        # synthetic and cannot authorize an operation; no app boots or writes.
        plans=NativePlanService(self.access,None,SimpleNamespace(root=self.root),None,None,enabled=False)
        relative=["production_vault_transport_candidate/node_stdio.mjs","production_vault_transport_candidate/port.py","production_vault_transport_candidate/tool-schemas.json","production_vault_transport_candidate/child_exec.py"]
        vault=FixedNativeVaultPort(node=shutil.which("node"),workspace_root=ROOT,native_source_root=HERE/"native_source",dependency_root=HERE,parser_root=HERE,native_database=self.auth.native,media_root=self.root/"absent-media",binding={"tenant":"main","subject":"main.v","user_id":"v"},current=lambda *args:None,check_sources=self.pins,runtime_pins={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in relative})
        proof=NativeRequestProof(self.access,principal=lambda:self.access._request.get()[1],native_public_user=lambda p:{"id":"v","role":"owner"},tools=vault.tools,check_sources=self.pins)
        args=dict(access=self.access,native_plans=plans,vault_port=vault,vault_proof=proof,node=shutil.which("node"),native_source_root=HERE/"native_source",native_data=self.root,draft_database=self.draft,context_database=self.context,admission_root=self.root,context_pins=self.pins.expected,compiler_manifest_sha256=self.compiler.expected)
        before={p:p.read_bytes() for p in (self.context,self.draft,self.auth.native,self.auth.grants)}
        bundle=build_studio_context(**args)
        self.assertFalse(bundle.port.enabled);self.assertFalse(bundle.port.reuse);self.assertFalse(bundle.capture.enabled);self.assertFalse(vault.originals_enabled)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        with self.assertRaisesRegex(StudioError,"shared_admission_root_mismatch"):build_studio_context(**{**args,"admission_root":self.root/"other"})

    def test_actual_signed_original_catalog_private_rpc_native_key_models_with_recording_transport(self):
        import base64
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from . import context as module
        master=bytes([7])*32;iv=bytes([8])*12
        encrypted=AESGCM(master).encrypt(iv,b"synthetic-catalog-key-never-real",None)
        sealed={"iv":base64.b64encode(iv).decode(),"tag":base64.b64encode(encrypted[-16:]).decode(),"data":base64.b64encode(encrypted[:-16]).decode()}
        self.auth.update("INSERT INTO records VALUES('secret','key:wavespeed:workspace',?)",(json.dumps(sealed),),native=True)
        key_file=self.root/"keys.secret";key_file.write_bytes(base64.b64encode(master));key_file.chmod(0o600)
        self.port.reuse=True;capture=CatalogCapture(self.store,self.port,self.access,enabled=True)
        original_popen=module.subprocess.Popen;seen=[]
        def recording(command,**kwargs):
            # The only injected boundary is test transport/process startup.
            # Production hardcodes worker.mjs and its Linux helper refuses this
            # fixture path. Native source and all private proof RPC stay real.
            self.assertEqual(Path(command[-1]).name,"worker.mjs");seen.append(command)
            return original_popen([str(self.port.node),"--experimental-transform-types",str(HERE/"fixtures/recording_worker.mjs")],**kwargs)
        before_native=self.auth.native.read_bytes();before_grants=self.auth.grants.read_bytes();calls=self.auth.sources.calls
        with patch.object(module.subprocess,"Popen",recording):result=self.authorized(lambda p:capture.capture(p,0,"actual-private-capture","Explicit synthetic-only catalog capture"))
        self.assertEqual(len(seen),1);self.assertEqual(result["provider_model_reads"],1)
        self.assertGreater(self.auth.sources.calls,calls+5)
        saved,_=self.authorized(lambda p:self.store.latest(p));self.assertEqual(saved["models"][0]["basePrice"],.25);self.assertEqual(saved["models"][0]["params"]["duration"]["maximum"],10)
        self.assertNotIn("synthetic-catalog-key",json.dumps(saved));self.assertEqual(self.auth.native.read_bytes(),before_native);self.assertEqual(self.auth.grants.read_bytes(),before_grants)


if __name__=="__main__":unittest.main(verbosity=2)
