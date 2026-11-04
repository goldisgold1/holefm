"""Inactive original-request-bound Studio drafts; never paid authorization.

Trusted composition supplies ExistingOwnerAccess.resolve, a saved native source
guard, NativeOriginals.asset, and the existing shared writer admission factory.
None of these are tool arguments or inferred from owner fields in a plan.
"""
from contextlib import contextmanager
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from dataclasses import dataclass

HERE = Path(__file__).resolve().parent
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$")
SHA = re.compile(r"^[0-9a-f]{64}$")


class StudioError(RuntimeError):pass


def canonical(value):return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):raise StudioError("native_studio_identifier_required")
    return value


@dataclass(frozen=True)
class StudioOwner:
    tenant: str
    subject: str
    owner: str
    role: str
    task_owner_id: str
    scopes: frozenset[str]
    actor: str
    client_id: str


class OriginalStudioAccess:
    """Reuse actual ExistingOwnerAccess original-request verification, no mint."""
    def __init__(self, existing_access):self.access = existing_access
    def __call__(self, incoming, required):
        p = self.access.resolve(incoming, required)
        grant = self.access.for_principal(incoming)
        if grant.subject != p.subject or grant.tenant != p.tenant:raise StudioError("original_studio_grant_binding_changed")
        return StudioOwner(p.tenant,p.subject,p.owner,p.role,p.task_owner_id,p.scopes,grant.actor or grant.subject,grant.client_id)


class NodeStudioCompiler:
    def __init__(self, node_executable, *, expected_manifest_sha256):
        self.node = Path(node_executable).resolve(strict=True)
        if not self.node.is_file() or not isinstance(expected_manifest_sha256, str) or not SHA.fullmatch(expected_manifest_sha256):raise StudioError("reviewed_studio_compiler_configuration_required")
        self.expected = expected_manifest_sha256

    def source_check(self):
        manifest = HERE / "source-manifest.json"
        if hashlib.sha256(manifest.read_bytes()).hexdigest() != self.expected:raise StudioError("studio_source_manifest_changed")
        value = json.loads(manifest.read_text())
        for prefix, field in (("native_source/", "native_source"), ("", "compiler_source")):
            for name, expected in value[field].items():
                path = HERE / (prefix + name)
                if path.is_symlink() or path.resolve() != path or path.stat().st_nlink != 1 or hashlib.sha256(path.read_bytes()).hexdigest() != expected:raise StudioError("studio_compiler_source_changed")
        return digest(value["native_source"])

    def plan(self, request, capture):
        source = self.source_check()
        payload = canonical({"request": request, "capture": capture}).encode()
        if len(payload) > 1600000:raise StudioError("studio_capture_size_limit")
        env = {k: v for k, v in os.environ.items() if k in {"PATH", "SystemRoot", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}}
        env["NODE_NO_WARNINGS"] = "1"
        result = subprocess.run([str(self.node), str(HERE / "worker.mjs")], input=payload, cwd=HERE,
            capture_output=True, timeout=15, env=env)
        if len(result.stdout) > 1600000:raise StudioError("studio_plan_size_limit")
        try:value = json.loads(result.stdout)
        except (ValueError, TypeError):raise StudioError("studio_compiler_result_invalid") from None
        if result.returncode != 0 or value.get("ok") is not True:raise StudioError(value.get("error", "studio_planning_failed"))
        if set(value) != {"ok", "plan"}:raise StudioError("studio_compiler_result_invalid")
        plan = value["plan"]
        if (plan.get("source_digest") != source or self.source_check() != source or
                digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan.get("plan_digest")):
            raise StudioError("studio_plan_integrity_failed")
        return plan


TABLES = ("studio_meta", "studio_plans", "studio_audit")
SCHEMA = """
CREATE TABLE studio_meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO studio_meta VALUES('schema','native-studio-drafts.v1');
CREATE TABLE studio_plans(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,subject TEXT NOT NULL,
 native_plan_id TEXT NOT NULL,revision INTEGER NOT NULL,request_id TEXT NOT NULL,
 request_digest TEXT NOT NULL,plan_digest TEXT NOT NULL,plan_json TEXT NOT NULL,
 created INTEGER NOT NULL,UNIQUE(tenant,subject,request_id),UNIQUE(tenant,subject,native_plan_id,revision));
CREATE TABLE studio_audit(sequence INTEGER PRIMARY KEY,plan_id TEXT NOT NULL REFERENCES studio_plans(id),
 action TEXT NOT NULL,actor TEXT,client_id TEXT,request_digest TEXT NOT NULL,created INTEGER NOT NULL);
""" + "\n".join("CREATE TRIGGER " + table + "_no_" + op.lower() + " BEFORE " + op + " ON " + table + " BEGIN SELECT RAISE(ABORT,'immutable'); END;" for table in TABLES for op in ("UPDATE", "DELETE"))


class StudioDraftStore:
    def __init__(self, database, *, admission):
        self.path = Path(database).absolute()
        self.admission = admission
        if (not self.path.is_file() or self.path.resolve() != self.path or self.path.is_symlink() or
                self.path.stat().st_nlink != 1 or not callable(admission)):raise StudioError("preprovisioned_studio_store_and_admission_required")
        with self.connect() as db:
            row = db.execute("SELECT value FROM studio_meta WHERE name='schema'").fetchone()
            triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not row or row[0] != "native-studio-drafts.v1" or not {t + "_no_" + op for t in TABLES for op in ("update", "delete")} <= triggers:raise StudioError("studio_schema_not_provisioned")

    @contextmanager
    def connect(self, write=False):
        if self.path.is_symlink() or self.path.resolve() != self.path or not self.path.is_file():raise StudioError("studio_store_changed")
        db = sqlite3.connect(self.path.as_uri() + "?mode=" + ("rw" if write else "ro"), uri=True, isolation_level=None, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL" if write else "PRAGMA query_only=ON")
        try:yield db
        finally:db.close()

    @contextmanager
    def transaction(self):
        with self.admission(), self.connect(True) as db:
            db.execute("BEGIN IMMEDIATE")
            try:yield db;db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise

    @staticmethod
    def result(row):
        plan = json.loads(row["plan_json"])
        if canonical(plan) != row["plan_json"] or plan["plan_digest"] != row["plan_digest"] or digest({k:v for k,v in plan.items() if k!="plan_digest"}) != plan["plan_digest"]:raise StudioError("studio_draft_integrity_failed")
        return {"studio_plan_id": row["id"], "revision": row["revision"], "state": "draft", "approval": None,
            "plan_digest": row["plan_digest"], "plan": plan, "paid_calls": 0, "native_writes": 0}

    @staticmethod
    def replay(db, p, request_id, fingerprint):
        row = db.execute("SELECT * FROM studio_plans WHERE tenant=? AND subject=? AND request_id=?", (p.tenant, p.subject, request_id)).fetchone()
        if row:
            if row["request_digest"] != fingerprint:raise StudioError("studio_idempotency_conflict")
            return StudioDraftStore.result(row)


class StudioPlanner:
    def __init__(self, store, compiler, native_sources, originals, owner_resolver, *, enabled=False, max_original_total_bytes=256*1024*1024):
        self.store, self.compiler, self.sources, self.originals, self.resolve = store, compiler, native_sources, originals, owner_resolver
        self.enabled, self.max_bytes = enabled, max_original_total_bytes
        if type(enabled) is not bool or type(max_original_total_bytes) is not int or not 1 <= max_original_total_bytes <= 1024*1024*1024:raise StudioError("invalid_studio_configuration")

    def _owner(self, principal):
        if not self.enabled or self.resolve is None or self.sources is None or self.originals is None:raise StudioError("native_studio_integration_disabled")
        p = self.resolve(principal, frozenset({"generation.read", "generation.plan"}))
        if ((p.tenant, p.subject) != (principal.tenant, principal.subject) or p.tenant != "main" or p.role != "owner" or
                p.owner != "Vincent" or p.task_owner_id != "ceo" or not p.subject.startswith("main.") or
                not {"generation.read", "generation.plan"} <= p.scopes):raise StudioError("current_original_native_studio_owner_required")
        return p

    def draft(self, principal, request, expected_revision, request_id):
        p = self._owner(principal);identifier(request_id)
        if type(expected_revision) is not int or not 0 <= expected_revision < 9007199254740991:raise StudioError("studio_revision_required")
        if not isinstance(request, dict) or set(request) - {"native_plan_id", "expected_native_revision", "mode", "recipe", "run"}:raise StudioError("closed_studio_fields_required")
        identifier(request.get("native_plan_id"))
        fingerprint = digest({"request": request, "expected_revision": expected_revision})
        with self.sources.guard(p, request) as capture:
            capture = copy.deepcopy(capture)
            if (capture.get("native_plan_id") != request["native_plan_id"] or capture.get("native_revision") != request.get("expected_native_revision") or
                    capture.get("subject") != p.subject or capture.get("tenant") != p.tenant or capture.get("native_user_id") != p.subject[5:]):raise StudioError("current_native_studio_capture_mismatch")
            with self.store.connect() as db:
                previous = self.store.replay(db, p, request_id, fingerprint)
            if previous:
                self.compiler.source_check();self._owner(principal);return previous
            plan = self.compiler.plan(request, capture)
            total = 0
            for ref in plan["owned_assets"]:
                mime, chunks = self.originals.asset(p, ref["native_asset_id"])
                hashed, size = hashlib.sha256(), 0
                for chunk in chunks:
                    if not isinstance(chunk, bytes) or len(chunk) > 4*1024*1024:raise StudioError("bounded_original_byte_stream_required")
                    size += len(chunk);total += len(chunk)
                    if size > ref["bytes"] or total > self.max_bytes:raise StudioError("studio_original_hash_budget_exceeded")
                    hashed.update(chunk)
                if size != ref["bytes"] or hashed.hexdigest() != ref["sha256"] or mime != ref["mime"]:raise StudioError("owned_original_studio_hash_changed")
            with self.store.transaction() as db:
                previous = self.store.replay(db, p, request_id, fingerprint)
                if previous:return previous
                latest = db.execute("SELECT MAX(revision) FROM studio_plans WHERE tenant=? AND subject=? AND native_plan_id=?", (p.tenant,p.subject,request["native_plan_id"])).fetchone()[0] or 0
                if latest != expected_revision:raise StudioError("stale_studio_revision")
                revision = latest + 1
                sid = "studio_" + digest({"tenant":p.tenant,"subject":p.subject,"request":fingerprint})[:40]
                now = int(time.time())
                db.execute("INSERT INTO studio_plans VALUES(?,?,?,?,?,?,?,?,?,?)", (sid,p.tenant,p.subject,request["native_plan_id"],revision,request_id,fingerprint,plan["plan_digest"],canonical(plan),now))
                db.execute("INSERT INTO studio_audit(plan_id,action,actor,client_id,request_digest,created) VALUES(?,?,?,?,?,?)", (sid,"studio_draft_created",getattr(p,"actor",None),getattr(p,"client_id",None),fingerprint,now))
                self._owner(principal);self.compiler.source_check()
                with self.sources.guard(p, request) as fresh:
                    if digest(fresh) != digest(capture):raise StudioError("native_studio_capture_changed_before_commit")
                row = db.execute("SELECT * FROM studio_plans WHERE id=?", (sid,)).fetchone()
                return self.store.result(row)

    def read_owned(self, principal, studio_plan_id):
        p = self._owner(principal);identifier(studio_plan_id);self.compiler.source_check()
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM studio_plans WHERE id=? AND tenant=? AND subject=?", (studio_plan_id,p.tenant,p.subject)).fetchone()
        if row is None:raise StudioError("studio_plan_not_found")
        self._owner(principal);return self.store.result(row)
