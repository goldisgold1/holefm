"""Connector-owned append-only journal. Constructor never provisions anything."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from .contracts import ApprovalError, Package, canonical, digest

TABLES = ("meta", "pending", "challenges", "decisions", "revocations", "audit")
SCHEMA = """
CREATE TABLE meta(name TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO meta VALUES('schema','production-approval.v1');
CREATE TABLE pending(
 id TEXT PRIMARY KEY, tenant TEXT NOT NULL, subject TEXT NOT NULL, client_id TEXT NOT NULL,
 session_hash TEXT NOT NULL, purpose TEXT NOT NULL, request_id TEXT NOT NULL,
 package_digest TEXT NOT NULL, proposal_digest TEXT NOT NULL,
 target_json TEXT NOT NULL, proposal_json TEXT NOT NULL, view_json TEXT NOT NULL, source_json TEXT NOT NULL,
 created INTEGER NOT NULL, expires INTEGER NOT NULL,
 UNIQUE(tenant,subject,client_id,request_id));
CREATE TABLE challenges(
 id TEXT PRIMARY KEY, review_id TEXT NOT NULL REFERENCES pending(id),
 session_hash TEXT NOT NULL, nonce_hash TEXT NOT NULL, csrf_hash TEXT NOT NULL,
 created INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE decisions(
 review_id TEXT PRIMARY KEY REFERENCES pending(id), reference TEXT UNIQUE NOT NULL,
 decision TEXT NOT NULL CHECK(decision IN ('approve','deny')),
 material_json TEXT NOT NULL, material_digest TEXT NOT NULL, confirmation_json TEXT,
 created INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE revocations(
 review_id TEXT PRIMARY KEY REFERENCES pending(id), reason TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE audit(
 sequence INTEGER PRIMARY KEY, review_id TEXT NOT NULL REFERENCES pending(id),
 action TEXT NOT NULL, actor TEXT, client_id TEXT NOT NULL, created INTEGER NOT NULL,
 payload_digest TEXT NOT NULL);
""" + "\n".join(
    "CREATE TRIGGER " + table + "_no_" + op.lower() + " BEFORE " + op + " ON " + table +
    " BEGIN SELECT RAISE(ABORT,'immutable'); END;" for table in TABLES for op in ("UPDATE", "DELETE"))


class ApprovalStore:
    def __init__(self, database, *, admission=None):
        self.database = Path(database).resolve()
        # Trusted factory for the same outer alias-safe native/global fence.
        # Reads/constructor need no writer; every transaction requires it.
        self.admission = admission
        if not self.database.is_file(): raise ApprovalError("approval_store_not_provisioned", 503)
        try:
            with self.read() as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
                if not set(TABLES) <= tables or not {t + "_no_" + op for t in TABLES for op in ("update", "delete")} <= triggers:
                    raise ApprovalError("approval_schema_not_provisioned", 503)
                if db.execute("SELECT value FROM meta WHERE name='schema'").fetchone()[0] != "production-approval.v1":
                    raise ApprovalError("approval_schema_not_provisioned", 503)
        except ApprovalError: raise
        except Exception: raise ApprovalError("approval_schema_not_provisioned", 503) from None

    def _connect(self, write=False):
        try:
            db = sqlite3.connect(self.database.as_uri() + "?mode=" + ("rw" if write else "ro"), uri=True,
                                 timeout=5, isolation_level=None)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if write: db.execute("PRAGMA synchronous=FULL")
            else: db.execute("PRAGMA query_only=ON")
            return db
        except sqlite3.Error: raise ApprovalError("approval_store_unavailable", 503) from None

    @contextmanager
    def read(self):
        db = self._connect()
        try: yield db
        finally: db.close()

    @contextmanager
    def transaction(self):
        if self.admission is None: raise ApprovalError("shared_approval_admission_missing", 503)
        with self.admission():
            with self._transaction() as db: yield db

    @contextmanager
    def _transaction(self):
        db = self._connect(True)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally: db.close()

    def audit(self, db, row, action, access, now, value=None):
        db.execute("INSERT INTO audit(review_id,action,actor,client_id,created,payload_digest) VALUES(?,?,?,?,?,?)",
                   (row["id"], action, access.actor, access.client_id, now, digest(value or {})))

    def package(self, row):
        if row is None: raise ApprovalError("review_not_found", 404)
        try:
            package = Package(row["purpose"], row["target_json"], row["proposal_json"], row["view_json"], row["source_json"])
            if package.package_digest != row["package_digest"] or package.proposal_digest != row["proposal_digest"]:
                raise ApprovalError("approval_integrity_failed", 503)
            return package
        except ApprovalError: raise
        except Exception: raise ApprovalError("approval_integrity_failed", 503) from None

    def pending(self, review_id):
        with self.read() as db: row = db.execute("SELECT * FROM pending WHERE id=?", (review_id,)).fetchone()
        self.package(row)
        return row

    @staticmethod
    def owned(row, access):
        if row is None or (row["tenant"], row["subject"], row["client_id"], row["session_hash"]) != (
                access.tenant, access.subject, access.client_id, access.session_hash):
            raise ApprovalError("review_not_found", 404)

    def prepare(self, access, package, request_id, now, expiry):
        with self.transaction() as db:
            prior = db.execute("SELECT * FROM pending WHERE tenant=? AND subject=? AND client_id=? AND request_id=?",
                               (access.tenant, access.subject, access.client_id, request_id)).fetchone()
            if prior:
                self.package(prior)
                self.owned(prior, access)
                if prior["package_digest"] != package.package_digest: raise ApprovalError("review_request_id_conflict")
                return prior
            values = ("review_" + uuid.uuid4().hex, access.tenant, access.subject, access.client_id, access.session_hash,
                      package.purpose, request_id, package.package_digest, package.proposal_digest,
                      package.target_json, package.proposal_json, package.view_json, package.source_json, now, expiry)
            db.execute("INSERT INTO pending VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values)
            row = db.execute("SELECT * FROM pending WHERE id=?", (values[0],)).fetchone()
            self.audit(db, row, "review_prepared", access, now, {"package_digest": package.package_digest})
            return row

    @staticmethod
    def revoked(db, review_id):
        return db.execute("SELECT 1 FROM revocations WHERE review_id=?", (review_id,)).fetchone() is not None

    def revoke(self, db, row, access, reason, now):
        if reason not in {"owner_revoked", "source_changed", "upstream_revoked"}: raise ApprovalError("invalid_revocation_reason", 400)
        if not self.revoked(db, row["id"]):
            db.execute("INSERT INTO revocations VALUES(?,?,?)", (row["id"], reason, now))
            self.audit(db, row, "review_revoked", access, now, {"reason": reason})

    def verified_decision(self, row, pending):
        if row is None: return None
        try:
            material = json.loads(row["material_json"])
            if canonical(material) != row["material_json"] or digest(material) != row["material_digest"]:
                raise ValueError()
            if row["reference"] != "human_" + digest(material): raise ValueError()
            expected = {"review_id": pending["id"], "tenant": pending["tenant"], "subject": pending["subject"],
                        "client_id": pending["client_id"], "session_hash": pending["session_hash"], "purpose": pending["purpose"],
                        "proposal_digest": pending["proposal_digest"], "package_digest": pending["package_digest"],
                        "decision": row["decision"], "confirmed_at": row["created"], "expires_at": row["expires"]}
            if any(material.get(k) != v for k, v in expected.items()) or set(material) != set(expected) | {"challenge_id"}:
                raise ValueError()
            if row["decision"] == "approve":
                confirmation = json.loads(row["confirmation_json"])
                if confirmation != {"reference": row["reference"], **{k: material[k] for k in
                        ("tenant", "subject", "purpose", "proposal_digest", "confirmed_at", "expires_at")}}: raise ValueError()
            elif row["confirmation_json"] is not None: raise ValueError()
            return material
        except (ValueError, TypeError, KeyError): raise ApprovalError("approval_integrity_failed", 503) from None
