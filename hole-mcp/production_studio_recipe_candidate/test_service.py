"""Disposable journals/originals and genuine Node planner, zero external effects."""
from contextlib import contextmanager, closing
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import ast
import textwrap
from types import SimpleNamespace
import unittest
from concurrent.futures import ThreadPoolExecutor

from .service import SCHEMA, StudioDraftStore, StudioPlanner, StudioOwner, StudioError, NodeStudioCompiler, OriginalStudioAccess, digest

HERE = Path(__file__).resolve().parent


class StudioServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="studio-synthetic-")
        self.path = Path(self.temp.name) / "studio.sqlite"
        with closing(sqlite3.connect(self.path)) as db:db.executescript(SCHEMA)
        self.lock = threading.RLock()  # synthetic admission, no Linux proof claimed
        self.owner = StudioOwner("main","main.owner1","Vincent","owner","ceo",frozenset({"generation.read","generation.plan"}),"synthetic-owner","synthetic-chatgpt-client")
        self.live = True
        self.resolves = 0
        self.source = {"schema":"native-studio-capture.v1","native_plan_id":"native-plan","native_revision":digest("native-revision"),"native_user_id":"owner1",
            "tenant":"main","subject":"main.owner1","role":"owner","generate_mode":True,"settings":{},"characters":[],"prompts":[],
            "assets":[{"id":"source-video","userId":"owner1","kind":"video","mime":"video/mp4","size":5,"sha256":hashlib.sha256(b"video").hexdigest()}],
            "catalog":{"source":"native_WaveSpeed.models.cache","cached_at":1700000000000,"models":[{"modelId":"fixture/video","name":"Synthetic","type":"video","basePrice":0.5,"params":{"video":{"type":"string","format":"uri"},"duration":{"type":"integer","minimum":1,"maximum":10}},"required":["video","duration"]}]}}
        self.request = {"native_plan_id":"native-plan","expected_native_revision":self.source["native_revision"],"mode":"playground","run":{"modelId":"fixture/video","input":{"duration":5},"assets":{"video":"source-video"},"characterIds":[],"batch":1}}
        self.original = b"video"
        self.original_reads = 0
        self.store = StudioDraftStore(self.path,admission=lambda:self.lock)
        self.compiler = NodeStudioCompiler(shutil.which("node"),expected_manifest_sha256=hashlib.sha256((HERE/"source-manifest.json").read_bytes()).hexdigest())
        self.service = StudioPlanner(self.store,self.compiler,self,self,self.resolve,enabled=True)

    def tearDown(self):self.temp.cleanup()

    def resolve(self,p,required):
        self.resolves += 1
        if not self.live:raise StudioError("original_request_revoked")
        if not required <= self.owner.scopes:raise StudioError("insufficient_scope")
        return self.owner

    @contextmanager
    def guard(self,p,request):
        with self.lock:yield copy.deepcopy(self.source)

    def asset(self,p,asset_id):
        self.assertEqual((p.subject,asset_id),("main.owner1","source-video"));self.original_reads += 1
        return "video/mp4",iter([self.original])

    def rows(self,table):
        with closing(sqlite3.connect(self.path)) as db:return db.execute("SELECT count(*) FROM "+table).fetchone()[0]

    def test_actual_native_video_plan_saved_immutable_atomic_audit_with_no_human_approval(self):
        r=self.service.draft(self.owner,self.request,0,"request-1")
        self.assertEqual(r["state"],"draft");self.assertIsNone(r["approval"]);self.assertEqual(r["revision"],1)
        self.assertEqual(r["plan"]["jobs"][0]["input"]["video"]["native_asset_id"],"source-video")
        self.assertEqual(r["paid_calls"],0);self.assertEqual(self.rows("studio_plans"),1);self.assertEqual(self.rows("studio_audit"),1)
        self.assertEqual(self.service.read_owned(self.owner,r["studio_plan_id"]),r)
        with closing(sqlite3.connect(self.path)) as db:
            with self.assertRaisesRegex(sqlite3.IntegrityError,"immutable"):db.execute("DELETE FROM studio_plans")

    def test_repeated_and_concurrent_request_returns_same_receipt_once(self):
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.service.draft(self.owner,self.request,0,"same-request"),range(2)))
        self.assertEqual(results[0],results[1]);self.assertEqual(self.rows("studio_plans"),1);self.assertEqual(self.rows("studio_audit"),1)
        changed=copy.deepcopy(self.request);changed["run"]["input"]["duration"]=6
        with self.assertRaisesRegex(StudioError,"idempotency_conflict"):self.service.draft(self.owner,changed,0,"same-request")

    def test_stale_local_revision_and_native_revision_do_not_overwrite_saved_plan(self):
        self.service.draft(self.owner,self.request,0,"first")
        with self.assertRaisesRegex(StudioError,"stale_studio_revision"):self.service.draft(self.owner,self.request,0,"stale-local")
        changed=copy.deepcopy(self.request);changed["expected_native_revision"]=digest("old")
        with self.assertRaisesRegex(StudioError,"capture_mismatch"):self.service.draft(self.owner,changed,1,"stale-native")
        self.assertEqual(self.rows("studio_plans"),1)

    def test_original_hash_change_or_revocation_denies_before_atomic_write(self):
        self.original=b"changed"
        with self.assertRaisesRegex(StudioError,"hash_budget|hash_changed"):self.service.draft(self.owner,self.request,0,"bad-original")
        self.assertEqual(self.rows("studio_plans"),0)
        self.live=False
        with self.assertRaisesRegex(StudioError,"revoked"):self.service.draft(self.owner,self.request,0,"revoked")

    def test_native_source_change_before_commit_rolls_back_journal_and_audit(self):
        original=self.compiler.plan
        def changed(request,capture):
            p=original(request,capture);self.source["catalog"]["cached_at"]+=1;return p
        self.compiler.plan=changed
        with self.assertRaisesRegex(StudioError,"capture_changed_before_commit"):self.service.draft(self.owner,self.request,0,"changed-source")
        self.assertEqual(self.rows("studio_plans"),0);self.assertEqual(self.rows("studio_audit"),0)

    def test_original_grant_revoked_during_compile_rolls_back_atomic_draft(self):
        original=self.compiler.plan
        def revoked(request,capture):
            p=original(request,capture);self.live=False;return p
        self.compiler.plan=revoked
        with self.assertRaisesRegex(StudioError,"revoked"):self.service.draft(self.owner,self.request,0,"mid-compile-revoked")
        self.assertEqual(self.rows("studio_plans"),0);self.assertEqual(self.rows("studio_audit"),0)

    def test_wrong_owner_tenant_missing_scope_disabled_integration_and_no_store_provision(self):
        old=self.owner
        for patch in [{"role":"member"},{"tenant":"agency"},{"subject":"main.other"},{"task_owner_id":"coo"},{"scopes":frozenset({"generation.read"})}]:
            self.owner=replace(old,**patch)
            with self.assertRaises(StudioError):self.service.draft(old,self.request,0,"denied")
        self.owner=old;self.service.enabled=False
        with self.assertRaisesRegex(StudioError,"disabled"):self.service.draft(old,self.request,0,"disabled")
        missing=Path(self.temp.name)/"missing.sqlite"
        with self.assertRaisesRegex(StudioError,"preprovisioned"):StudioDraftStore(missing,admission=lambda:self.lock)
        self.assertFalse(missing.exists())

    def test_bad_compiler_source_pin_and_read_owner_denial(self):
        compiler=NodeStudioCompiler(shutil.which("node"),expected_manifest_sha256="0"*64)
        with self.assertRaisesRegex(StudioError,"manifest_changed"):compiler.plan(self.request,self.source)
        r=self.service.draft(self.owner,self.request,0,"owned")
        wrong=replace(self.owner,subject="main.other")
        with self.assertRaisesRegex(StudioError,"owner_required"):self.service.read_owned(wrong,r["studio_plan_id"])

    def test_original_access_wrapper_uses_current_original_grant_and_no_caller_identity(self):
        owner=self.owner
        class Existing:
            def resolve(s,p,required):self.assertEqual(required,frozenset({"generation.plan"}));return owner
            def for_principal(s,p):return SimpleNamespace(tenant=owner.tenant,subject=owner.subject,actor="native-original",client_id="existing-client")
        result=OriginalStudioAccess(Existing())(owner,frozenset({"generation.plan"}))
        self.assertEqual(result.actor,"native-original");self.assertEqual(result.client_id,"existing-client");self.assertEqual(result.subject,owner.subject)

    def test_actual_frozen_core_from_job_requires_qa_pass_then_resolves_original_hash(self):
        path=HERE.parent/"generation_candidate/batch_mcp/engine.py"
        expected=json.loads((HERE/"source-manifest.json").read_text())["frozen_core_reference"]["engine.py"]
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected)
        source=path.read_text(encoding="utf-8")
        fn=next(n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name=="_resolved")
        namespace={"json":json};exec(compile(textwrap.dedent(ast.get_source_segment(source,fn)),"pinned-native-_resolved","exec"),namespace)
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE jobs(id,batch_id,local_key,state)");db.execute("CREATE TABLE job_assets(job_id,ordinal,sha256)")
            db.execute("INSERT INTO jobs VALUES('parent','batch','identity','qa_pending')");db.execute("INSERT INTO job_assets VALUES('parent',0,?)",("a"*64,))
            child={"batch_id":"batch","request":json.dumps({"dependencies":["identity"],"inputs":[{"role":"image","from_job":"identity"}]})}
            checked=[];fake=SimpleNamespace(_verify_input=lambda _db,_p,row:checked.append(row))
            self.assertIsNone(namespace["_resolved"](fake,db,self.owner,child));db.execute("UPDATE jobs SET state='qa_fail'")
            self.assertIsNone(namespace["_resolved"](fake,db,self.owner,child));db.execute("UPDATE jobs SET state='qa_pass'")
            result=namespace["_resolved"](fake,db,self.owner,child)
            self.assertEqual(result["inputs"],[{"role":"image","asset_id":"asset_"+"a"*64,"sha256":"a"*64}]);self.assertEqual(len(checked),1)


if __name__=="__main__":unittest.main(verbosity=2)
