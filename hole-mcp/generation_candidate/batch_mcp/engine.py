"""Durable batch ledger, with no provider or production wiring by default.

SQLite is the single coordinator for all processes sharing this instance. A
submitting/ambiguous request occupies its provider slot until reconciled; time
alone NEVER makes a paid request safe to submit again.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .assets import AssetStore, BoundAssetReader
from .contracts import NativeAuthority, Principal, Provider
from .validation import ID, approval_digest, canonical, digest, fields, integer, text, validate_snapshot


class BatchError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def utc(stamp=None):
    return datetime.fromtimestamp(time.time() if stamp is None else stamp, timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wallets(tenant TEXT, subject TEXT, unit TEXT, ceiling INTEGER NOT NULL,
 PRIMARY KEY(tenant,subject,unit));
CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,title TEXT,
 revision INTEGER NOT NULL DEFAULT 1,state TEXT NOT NULL,digest TEXT NOT NULL,snapshot TEXT NOT NULL,
 approval TEXT,created REAL NOT NULL,updated REAL NOT NULL,release_report TEXT);
CREATE INDEX IF NOT EXISTS owner_batches ON batches(tenant,subject,created);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,batch_id TEXT NOT NULL REFERENCES batches(id),
 tenant TEXT,subject TEXT,local_key TEXT NOT NULL,position INTEGER NOT NULL,fingerprint TEXT NOT NULL,
 request TEXT NOT NULL,pool TEXT NOT NULL,unit TEXT NOT NULL,max_cost INTEGER NOT NULL,
 state TEXT NOT NULL DEFAULT 'planned',revision INTEGER NOT NULL DEFAULT 1,
 intent_id TEXT,worker TEXT,claimed REAL,prepared TEXT,resolved_fingerprint TEXT,provider_task_id TEXT,
 provider_observed_at TEXT,server_observed_at TEXT,artifacts TEXT,error_code TEXT,qa_report TEXT,authorization TEXT,
 UNIQUE(tenant,subject,fingerprint),UNIQUE(batch_id,local_key));
CREATE INDEX IF NOT EXISTS pool_jobs ON jobs(pool,state);
CREATE TABLE IF NOT EXISTS reservations(job_id TEXT PRIMARY KEY REFERENCES jobs(id),pool TEXT,
 tenant TEXT,subject TEXT,unit TEXT,held INTEGER NOT NULL,spent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS assets(tenant TEXT,subject TEXT,sha256 TEXT,size INTEGER,mime TEXT,
 PRIMARY KEY(tenant,subject,sha256));
CREATE TABLE IF NOT EXISTS job_assets(job_id TEXT REFERENCES jobs(id),ordinal INTEGER,sha256 TEXT,
 PRIMARY KEY(job_id,ordinal));
CREATE TABLE IF NOT EXISTS idempotency(tenant TEXT,subject TEXT,operation TEXT,request_id TEXT,
 payload_digest TEXT,response TEXT,PRIMARY KEY(tenant,subject,operation,request_id));
CREATE TABLE IF NOT EXISTS audit(sequence INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT,subject TEXT,
 batch_id TEXT,job_id TEXT,action TEXT,detail TEXT,server_time TEXT NOT NULL,actor TEXT,client_id TEXT);
CREATE TABLE IF NOT EXISTS pool_holds(pool TEXT PRIMARY KEY,reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS origin_fences(tenant TEXT,subject TEXT,canonical_key TEXT,batch_id TEXT REFERENCES batches(id),
 PRIMARY KEY(tenant,subject,canonical_key));
"""


class BatchEngine:
    def __init__(self, database: Path, assets: AssetStore, authority: NativeAuthority,
                 pool_config: dict, providers: dict[str, Provider] | None = None):
        self.database = Path(database).resolve()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.assets, self.authority = assets, authority
        self.providers = providers or {}
        self.pools = json.loads(canonical(pool_config))
        for pool, config in self.pools.items():
            text(pool, 96, ID)
            fields(config, {"provider", "unit", "cap", "ceiling"})
            if config["provider"] not in {"wavespeed", "kie", "kling", "aio"} or config["unit"] not in {"usd_micros", "credits_milli"}:
                raise BatchError("invalid_pool_configuration")
            integer(config["cap"], 1, 32)
            integer(config["ceiling"], 0, 10**15)
        with self._read() as db:
            db.executescript(SCHEMA)
        with self._transaction() as db:
            existing = db.execute("SELECT value FROM settings WHERE key='pool_config'").fetchone()
            if existing and existing[0] != canonical(self.pools):
                raise BatchError("pool_configuration_conflict")
            db.execute("INSERT OR IGNORE INTO settings VALUES('pool_config',?)", (canonical(self.pools),))

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def _read(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _transaction(self):
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def require(principal, scope):
        if not isinstance(principal, Principal) or not principal.active:
            raise BatchError("unauthorized")
        if scope not in principal.scopes:
            raise BatchError("insufficient_scope")

    @staticmethod
    def _batch(db, principal, batch_id):
        row = db.execute("SELECT * FROM batches WHERE id=? AND tenant=? AND subject=?",
                         (batch_id, principal.tenant, principal.subject)).fetchone()
        if row is None:
            raise BatchError("not_found")
        return row

    @staticmethod
    def _job(db, principal, job_id):
        row = db.execute("SELECT * FROM jobs WHERE id=? AND tenant=? AND subject=?",
                         (job_id, principal.tenant, principal.subject)).fetchone()
        if row is None:
            raise BatchError("not_found")
        return row

    @staticmethod
    def _audit(db, principal, action, batch_id=None, job_id=None, detail=None):
        db.execute("INSERT INTO audit(tenant,subject,batch_id,job_id,action,detail,server_time,actor,client_id) VALUES(?,?,?,?,?,?,?,?,?)",
                   (principal.tenant, principal.subject, batch_id, job_id, action, canonical(detail or {}), utc(), principal.actor or principal.subject, principal.client_id))

    def configure_wallet_offline(self, tenant, subject, unit, ceiling):
        """Operator-only installation API. Never registered as an MCP tool."""
        integer(ceiling, 0, 10**15)
        if unit not in {"usd_micros", "credits_milli"}:
            raise BatchError("unsupported_budget_unit")
        with self._transaction() as db:
            committed = db.execute("SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE tenant=? AND subject=? AND unit=?",
                                   (tenant, subject, unit)).fetchone()[0]
            if committed > ceiling:
                raise BatchError("ceiling_below_existing_commitments")
            db.execute("INSERT INTO wallets VALUES(?,?,?,?) ON CONFLICT(tenant,subject,unit) DO UPDATE SET ceiling=excluded.ceiling",
                       (tenant, subject, unit, ceiling))

    def import_asset_internal(self, principal, chunks, mime):
        """Trusted upload/import bridge only. No file path or URL may enter MCP."""
        if not principal.active:
            raise BatchError("unauthorized")
        record = self.assets.put(principal.tenant, principal.subject, chunks, mime)
        with self._transaction() as db:
            db.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?,?,?)", (principal.tenant, principal.subject,
                       record["sha256"], record["size"], record["mime"]))
        return record

    def _replay(self, db, principal, operation, request_id, payload):
        text(request_id, 96, ID)
        row = db.execute("SELECT payload_digest,response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND request_id=?",
                         (principal.tenant, principal.subject, operation, request_id)).fetchone()
        if row:
            if row[0] != digest(payload):
                raise BatchError("idempotency_conflict")
            return json.loads(row[1])
        return None

    def _remember(self, db, principal, operation, request_id, payload, result):
        db.execute("INSERT INTO idempotency VALUES(?,?,?,?,?,?)", (principal.tenant, principal.subject,
                   operation, request_id, digest(payload), canonical(result)))
        return result

    @staticmethod
    def _revision(batch, expected):
        if type(expected) is not int or batch["revision"] != expected:
            raise BatchError("stale_revision")

    def _verify_input(self, db, principal, row):
        asset = db.execute("SELECT * FROM assets WHERE tenant=? AND subject=? AND sha256=?",
                           (principal.tenant, principal.subject, row["sha256"])).fetchone()
        if not asset:
            raise BatchError("asset_unavailable")
        self.assets.verify(principal.tenant, principal.subject, row["sha256"])

    def plan(self, principal, native_plan_id, title, request_id):
        self.require(principal, "generation.plan")
        text(native_plan_id, 96, ID)
        text(title, 200)
        payload = {"native_plan_id": native_plan_id, "title": title}
        with self._read() as db:
            previous = self._replay(db, principal, "plan", request_id, payload)
            if previous:
                return previous
        # The caller supplies only an authorized native plan ID. Never accepts
        # raw model, prompt, provider, owner, budget policy, or native SQL.
        snapshot = self.authority.snapshot(principal, native_plan_id)
        snapshot = json.loads(canonical(snapshot))
        if snapshot.get("native_plan_id") != native_plan_id:
            raise BatchError("native_plan_identifier_mismatch")
        fingerprints = validate_snapshot(snapshot, self.pools)
        with self.authority.guard(principal, snapshot), self._transaction() as db:
            previous = self._replay(db, principal, "plan", request_id, payload)
            if previous:
                return previous
            canonical_key = snapshot["origin"]["canonical_task_key"]
            if db.execute("SELECT 1 FROM origin_fences WHERE tenant=? AND subject=? AND canonical_key=?",
                          (principal.tenant, principal.subject, canonical_key)).fetchone():
                raise BatchError("canonical_task_already_has_fenced_batch")
            for job in snapshot["jobs"]:
                for row in job["inputs"]:
                    if "asset_id" in row:
                        self._verify_input(db, principal, row)
                if db.execute("SELECT 1 FROM jobs WHERE tenant=? AND subject=? AND fingerprint=?",
                              (principal.tenant, principal.subject, fingerprints[job["key"]])).fetchone():
                    raise BatchError("duplicate_request_already_planned")
            bid = "batch_" + uuid.uuid4().hex
            now = time.time()
            # Includes all ceilings, caps, native gates, request bytes and owner.
            material = {"tenant": principal.tenant, "subject": principal.subject,
                        "snapshot": snapshot, "pool_config": self.pools}
            exact_digest = digest(material)
            db.execute("INSERT INTO batches(id,tenant,subject,title,state,digest,snapshot,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                       (bid, principal.tenant, principal.subject, title, "draft", exact_digest, canonical(snapshot), now, now))
            db.execute("INSERT INTO origin_fences VALUES(?,?,?,?)", (principal.tenant, principal.subject, canonical_key, bid))
            for position, job in enumerate(snapshot["jobs"]):
                db.execute("INSERT INTO jobs(id,batch_id,tenant,subject,local_key,position,fingerprint,request,pool,unit,max_cost) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           ("job_" + uuid.uuid4().hex, bid, principal.tenant, principal.subject, job["key"], position,
                            fingerprints[job["key"]], canonical(job), job["pool"], job["unit"], job["max_cost"]))
            result = {"batch_id": bid, "revision": 1, "state": "draft", "plan_digest": exact_digest,
                      "jobs": len(snapshot["jobs"]), "maximum_cost": self._costs(snapshot["jobs"]),
                      "paid_calls": 0, "requires_exact_human_approval": True}
            self._audit(db, principal, "plan_created", bid, detail={"digest": exact_digest})
            return self._remember(db, principal, "plan", request_id, payload, result)

    @staticmethod
    def _costs(jobs):
        totals = {}
        for job in jobs:
            totals[job["unit"]] = totals.get(job["unit"], 0) + job["max_cost"]
        return totals

    def quote(self, principal, batch_id, offset=0, limit=10):
        """Reviewable exact app plan. No provider query, upload, approval or dispatch."""
        self.require(principal, "generation.read")
        integer(offset, 0, 128)
        integer(limit, 1, 10)
        with self._read() as db:
            batch = self._batch(db, principal, batch_id)
            snapshot = json.loads(batch["snapshot"])
        # guard performs authoritative native reads only; it must not refresh
        # providers or repair native state while validating a plan.
        with self.authority.guard(principal, snapshot):
            validate_snapshot(snapshot, self.pools)
        return {"batch_id": batch_id, "revision": batch["revision"], "plan_digest": batch["digest"],
                "native_plan_id": snapshot["native_plan_id"], "native_digest": snapshot["native_digest"],
                "origin": snapshot["origin"], "brief": snapshot["brief"],
                "workflow": snapshot["workflow"], "gates": snapshot["gates"], "requests": snapshot["jobs"][offset:offset+limit],
                "request_total": len(snapshot["jobs"]), "next_offset": offset+limit if offset+limit < len(snapshot["jobs"]) else None,
                "maximum_cost": self._costs(snapshot["jobs"]),
                "provider_caps": {key: value["cap"] for key, value in self.pools.items()},
                "validation": "valid", "paid_calls": 0, "provider_reads": 0, "publishes": 0,
                "server_time": utc(), "provider_observed_at": None}

    def update_draft(self, principal, batch_id, native_plan_id, title, expected_revision, request_id):
        self.require(principal, "generation.plan")
        text(title, 200)
        text(native_plan_id, 96, ID)
        payload = {"batch_id": batch_id, "native_plan_id": native_plan_id, "title": title, "expected_revision": expected_revision}
        with self._read() as db:
            previous = self._replay(db, principal, "update", request_id, payload)
            if previous:
                return previous
            self._batch(db, principal, batch_id)
        snapshot = json.loads(canonical(self.authority.snapshot(principal, native_plan_id)))
        if snapshot.get("native_plan_id") != native_plan_id:
            raise BatchError("native_plan_identifier_mismatch")
        fingerprints = validate_snapshot(snapshot, self.pools)
        with self.authority.guard(principal, snapshot), self._transaction() as db:
            previous = self._replay(db, principal, "update", request_id, payload)
            if previous:
                return previous
            batch = self._batch(db, principal, batch_id)
            self._revision(batch, expected_revision)
            if snapshot["origin"]["canonical_task_key"] != json.loads(batch["snapshot"])["origin"]["canonical_task_key"]:
                raise BatchError("canonical_origin_change_requires_new_task")
            if batch["state"] not in {"draft", "approved"} or db.execute("SELECT 1 FROM jobs WHERE batch_id=? AND intent_id IS NOT NULL", (batch_id,)).fetchone():
                raise BatchError("draft_update_requires_no_submission_intents")
            for job in snapshot["jobs"]:
                for row in job["inputs"]:
                    if "asset_id" in row:
                        self._verify_input(db, principal, row)
                if db.execute("SELECT 1 FROM jobs WHERE tenant=? AND subject=? AND fingerprint=? AND batch_id<>?",
                              (principal.tenant, principal.subject, fingerprints[job["key"]], batch_id)).fetchone():
                    raise BatchError("duplicate_request_already_planned")
            db.execute("DELETE FROM reservations WHERE job_id IN (SELECT id FROM jobs WHERE batch_id=?)", (batch_id,))
            db.execute("DELETE FROM jobs WHERE batch_id=?", (batch_id,))
            for position, job in enumerate(snapshot["jobs"]):
                db.execute("INSERT INTO jobs(id,batch_id,tenant,subject,local_key,position,fingerprint,request,pool,unit,max_cost) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           ("job_" + uuid.uuid4().hex, batch_id, principal.tenant, principal.subject, job["key"], position,
                            fingerprints[job["key"]], canonical(job), job["pool"], job["unit"], job["max_cost"]))
            exact = digest({"tenant": principal.tenant, "subject": principal.subject, "snapshot": snapshot, "pool_config": self.pools})
            db.execute("UPDATE batches SET title=?,state='draft',snapshot=?,digest=?,approval=NULL,revision=revision+1,updated=? WHERE id=?",
                       (title, canonical(snapshot), exact, time.time(), batch_id))
            self._audit(db, principal, "draft_updated_approval_invalidated", batch_id, detail={"previous_digest": batch["digest"], "new_digest": exact})
            return self._remember(db, principal, "update", request_id, payload,
                                  {"batch_id": batch_id, "state": "draft", "revision": expected_revision + 1,
                                   "plan_digest": exact, "requires_exact_human_approval": True})

    def submit(self, principal, batch_id, plan_digest, job_keys, expected_revision, submission_key):
        """Atomically reserve and enqueue the exact approved subset; no paid call here."""
        self.require(principal, "generation.approve")
        self.require(principal, "generation.run")
        if not isinstance(job_keys, list) or not job_keys or len(set(job_keys)) != len(job_keys):
            raise BatchError("nonempty_distinct_job_subset_required")
        payload = {"batch_id": batch_id, "plan_digest": plan_digest, "job_keys": job_keys, "expected_revision": expected_revision}
        with self._read() as db:
            prior = self._replay(db, principal, "submit", submission_key, payload)
            if prior:
                return prior
            batch = self._batch(db, principal, batch_id)
            snapshot = json.loads(batch["snapshot"])
        by_key = {x["key"]: x for x in snapshot["jobs"]}
        if any(key not in by_key for key in job_keys):
            raise BatchError("unknown_subset_job")
        # Reordering changes the review surface; normalize by native position.
        selected = [x for x in snapshot["jobs"] if x["key"] in job_keys]
        if [x["key"] for x in selected] != job_keys:
            raise BatchError("subset_must_follow_native_order")
        exact_subset_digest = approval_digest(plan_digest, job_keys)
        approval = self.authority.approval(principal, exact_subset_digest, snapshot)
        fields(approval, {"reference", "digest", "expires_at"})
        text(approval["reference"], 200)
        if approval["digest"] != exact_subset_digest or type(approval["expires_at"]) not in (int, float) or approval["expires_at"] <= time.time():
            raise BatchError("exact_approval_required")
        if not self.authority.still_authorized(principal, approval):
            raise BatchError("authorization_expired_or_revoked")
        if any(x["provider"] not in self.providers for x in selected):
            raise BatchError("provider_adapter_not_installed")
        with self.authority.guard(principal, snapshot), self._transaction() as db:
            prior = self._replay(db, principal, "submit", submission_key, payload)
            if prior:
                return prior
            batch = self._batch(db, principal, batch_id)
            self._revision(batch, expected_revision)
            if batch["state"] not in {"draft", "approved", "running", "paused"} or batch["digest"] != plan_digest:
                raise BatchError("approved_digest_required")
            jobs = [x for x in db.execute("SELECT * FROM jobs WHERE batch_id=? ORDER BY position", (batch_id,)) if x["local_key"] in job_keys]
            if any(x["authorization"] is not None or x["state"] != "planned" for x in jobs):
                raise BatchError("subset_contains_previously_authorized_or_dispatched_attempt")
            # Previously approved parents can be outside this increment. They
            # keep their own exact authorization and are never reserved twice.
            for selected_job in selected:
                for dependency in selected_job["dependencies"] + selected_job.get("only_if_failed", []):
                    if dependency not in job_keys:
                        parent = db.execute("SELECT authorization,state FROM jobs WHERE batch_id=? AND local_key=?", (batch_id, dependency)).fetchone()
                        if not parent or not parent["authorization"] or parent["state"] == "cancelled":
                            raise BatchError("subset_must_include_unapproved_dependencies")
            totals = self._costs(jobs)
            for unit, amount in totals.items():
                wallet = db.execute("SELECT ceiling FROM wallets WHERE tenant=? AND subject=? AND unit=?", (principal.tenant, principal.subject, unit)).fetchone()
                spent_reserved = db.execute("SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE tenant=? AND subject=? AND unit=?", (principal.tenant, principal.subject, unit)).fetchone()[0]
                if not wallet or spent_reserved + amount > wallet[0]:
                    raise BatchError("owner_budget_unavailable")
            for pool in {x["pool"] for x in jobs}:
                next_bound = sum(x["max_cost"] for x in jobs if x["pool"] == pool)
                spent_reserved_uncertain = db.execute("SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE pool=?", (pool,)).fetchone()[0]
                if spent_reserved_uncertain + next_bound > self.pools[pool]["ceiling"] or db.execute("SELECT 1 FROM pool_holds WHERE pool=?", (pool,)).fetchone():
                    raise BatchError("shared_provider_budget_unavailable")
            for job in jobs:
                db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,0)", (job["id"], job["pool"], principal.tenant, principal.subject, job["unit"], job["max_cost"]))
            authorization = {**approval, "plan_digest": plan_digest, "plan_revision": expected_revision,
                             "job_keys": job_keys, "submission_key": submission_key,
                             "actor": principal.actor or principal.subject, "client_id": principal.client_id}
            for selected_job in jobs:
                db.execute("UPDATE jobs SET authorization=? WHERE id=?", (canonical(authorization), selected_job["id"]))
            state = "paused" if batch["state"] == "paused" else "running"
            db.execute("UPDATE batches SET state=?,approval=?,revision=revision+1,updated=? WHERE id=?", (state, canonical(authorization), time.time(), batch_id))
            result = {"batch_id": batch_id, "state": state, "revision": expected_revision + 1,
                      "plan_digest": plan_digest, "approval_digest": exact_subset_digest, "submission_key": submission_key,
                      "job_keys": job_keys, "reserved_maximum_cost": totals, "paid_calls_in_request": 0}
            self._audit(db, principal, "approved_subset_enqueued", batch_id, detail={"approval_digest": exact_subset_digest, "reference": approval["reference"], "submission_key": submission_key})
            return self._remember(db, principal, "submit", submission_key, payload, result)

    def set_paused(self, principal, batch_id, expected_revision, request_id, paused=True):
        self.require(principal, "generation.run")
        operation = "pause" if paused else "resume"
        payload = {"batch_id": batch_id, "expected_revision": expected_revision}
        with self._transaction() as db:
            previous = self._replay(db, principal, operation, request_id, payload)
            if previous:
                return previous
            batch = self._batch(db, principal, batch_id)
            self._revision(batch, expected_revision)
            if batch["state"] != ("running" if paused else "paused"):
                raise BatchError("invalid_pause_resume_state")
            if not paused:
                approvals = [json.loads(x[0]) for x in db.execute("SELECT authorization FROM jobs WHERE batch_id=? AND state='planned' AND authorization IS NOT NULL", (batch_id,))]
                if not any(approval["expires_at"] > time.time() and self.authority.still_authorized(principal, approval) for approval in approvals):
                    raise BatchError("authorization_expired_or_revoked")
            state = "paused" if paused else "running"
            db.execute("UPDATE batches SET state=?,revision=revision+1,updated=? WHERE id=?", (state, time.time(), batch_id))
            self._audit(db, principal, operation, batch_id)
            return self._remember(db, principal, operation, request_id, payload,
                                  {"batch_id": batch_id, "state": state, "revision": expected_revision + 1, "inflight_jobs_untouched": True})

    def events(self, principal, batch_id, after_sequence=0, limit=30):
        self.require(principal, "generation.read")
        integer(after_sequence, 0, 2**53 - 1)
        integer(limit, 1, 50)
        with self._read() as db:
            self._batch(db, principal, batch_id)
            rows = [dict(row) for row in db.execute("SELECT sequence,job_id,action,detail,server_time,actor,client_id FROM audit WHERE tenant=? AND subject=? AND batch_id=? AND sequence>? ORDER BY sequence LIMIT ?",
                                                   (principal.tenant, principal.subject, batch_id, after_sequence, limit))]
        for row in rows:
            row["detail"] = json.loads(row["detail"])
        return {"batch_id": batch_id, "server_time": utc(), "events": rows,
                "next_sequence": rows[-1]["sequence"] if rows else after_sequence}

    def results(self, principal, batch_id, offset=0, limit=30):
        result = self.status(principal, batch_id, offset, limit)
        result["jobs"] = [{key: row[key] for key in ("job_id", "key", "state", "assets", "qa_report_id", "provider_task_id", "server_observed_at", "provider_observed_at")} for row in result["jobs"]]
        result["published"] = False
        return result

    def resolve_asset(self, principal, native_asset_id):
        self.require(principal, "generation.plan")
        text(native_asset_id, 96, ID)
        mime, chunks = self.authority.asset(principal, native_asset_id)
        return self.import_asset_internal(principal, chunks, mime)

    def reconcile(self, principal, job_id, native_report_id):
        self.require(principal, "generation.run")
        with self._read() as db:
            self._job(db, principal, job_id)
        evidence = self.authority.reconciliation_report(principal, native_report_id)
        fields(evidence, {"verified", "intent_id", "resolved_fingerprint", "provider_task_id", "report_id"})
        if evidence["report_id"] != native_report_id:
            raise BatchError("reconciliation_evidence_required")
        self.attach_reconciled_id_internal(principal, job_id, evidence["provider_task_id"], evidence)
        return {"job_id": job_id, "state": "submitted", "paid_calls": 0}



    def status(self, principal, batch_id, offset=0, limit=30):
        self.require(principal, "generation.read")
        integer(offset, 0, 128)
        integer(limit, 1, 50)
        with self._read() as db:
            batch = self._batch(db, principal, batch_id)
            rows = db.execute("SELECT * FROM jobs WHERE batch_id=? ORDER BY position LIMIT ? OFFSET ?", (batch_id, limit, offset)).fetchall()
            counts = dict(db.execute("SELECT state,count(*) FROM jobs WHERE batch_id=? GROUP BY state", (batch_id,)))
            return {"batch_id": batch_id, "title": batch["title"], "state": batch["state"], "revision": batch["revision"],
                    "plan_digest": batch["digest"], "server_time": utc(), "counts": counts,
                    "origin": json.loads(batch["snapshot"])["origin"],
                    "next_offset": offset + limit if offset + limit < sum(counts.values()) else None,
                    "generation_is_publication": False, "jobs": [self._public_job(db, row) for row in rows]}

    @staticmethod
    def _public_job(db, row):
        request = json.loads(row["request"])
        authorization = json.loads(row["authorization"] or "null")
        assets = [dict(x) for x in db.execute("SELECT a.sha256,a.size,a.mime FROM job_assets ja JOIN assets a ON a.tenant=? AND a.subject=? AND a.sha256=ja.sha256 WHERE ja.job_id=? ORDER BY ja.ordinal",
                                            (row["tenant"], row["subject"], row["id"]))]
        for asset in assets:
            asset["asset_id"] = "asset_" + asset["sha256"]
        return {"job_id": row["id"], "key": row["local_key"], "ec_id": request["ec_id"], "stage": request["stage"],
                "route": request["route"], "provider": request["provider"], "model": request["model"], "state": row["state"],
                "candidate_index": request["candidate"], "attempt_id": row["intent_id"],
                "reel_variant_ids": request.get("reel_variant_ids", []),
                "input_role_contract_digest": digest(request["inputs"]), "settings_digest": digest(request["settings"]),
                "route_contract_digest": digest({"provider": request["provider"], "route": request["route"], "model": request["model"]}),
                "revision": row["revision"], "request_fingerprint": row["fingerprint"], "resolved_fingerprint": row["resolved_fingerprint"],
                "provider_task_id": row["provider_task_id"], "provider_observed_at": row["provider_observed_at"],
                "server_observed_at": row["server_observed_at"], "error_code": row["error_code"], "assets": assets,
                "max_cost": row["max_cost"], "cost_unit": row["unit"], "qa_report_id": row["qa_report"],
                "authorization": None if not authorization else {key: authorization.get(key) for key in
                    ("reference", "digest", "plan_revision", "submission_key", "expires_at", "actor", "client_id")}}

    def list_batches(self, principal, limit=20):
        self.require(principal, "generation.read")
        integer(limit, 1, 50)
        with self._read() as db:
            rows = [dict(row) for row in db.execute("SELECT id AS batch_id,title,state,revision,digest AS plan_digest,created,snapshot FROM batches WHERE tenant=? AND subject=? ORDER BY created DESC LIMIT ?",
                                                  (principal.tenant, principal.subject, limit))]
        for row in rows:
            row["origin"] = json.loads(row.pop("snapshot"))["origin"]
        return {"server_time": utc(), "batches": rows}

    def _resolved(self, db, principal, job):
        request = json.loads(job["request"])
        for dependency in request["dependencies"]:
            parent = db.execute("SELECT state FROM jobs WHERE batch_id=? AND local_key=?", (job["batch_id"], dependency)).fetchone()
            if parent is None or parent[0] != "qa_pass":
                return None
        if request.get("only_if_failed"):
            for key in request["only_if_failed"]:
                parent = db.execute("SELECT state FROM jobs WHERE batch_id=? AND local_key=?", (job["batch_id"], key)).fetchone()
                # A provider failure is NOT a creative hard-QA failure.
                if parent is None or parent[0] != "qa_fail":
                    return None
        resolved = []
        for row in request["inputs"]:
            if "from_job" in row:
                asset = db.execute("SELECT a.sha256 FROM jobs j JOIN job_assets a ON a.job_id=j.id AND a.ordinal=0 WHERE j.batch_id=? AND j.local_key=? AND j.state='qa_pass'",
                                   (job["batch_id"], row["from_job"])).fetchone()
                if asset is None:
                    return None
                row = {"role": row["role"], "asset_id": "asset_" + asset[0], "sha256": asset[0]}
            self._verify_input(db, principal, row)
            resolved.append(row)
        return {**request, "inputs": resolved}

    def _assert_budget_current(self, db, principal, pool):
        unit = self.pools[pool]["unit"]
        wallet = db.execute("SELECT ceiling FROM wallets WHERE tenant=? AND subject=? AND unit=?",
                            (principal.tenant, principal.subject, unit)).fetchone()
        committed = db.execute("SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE tenant=? AND subject=? AND unit=?",
                               (principal.tenant, principal.subject, unit)).fetchone()[0]
        if wallet is None or committed > wallet[0]:
            raise BatchError("owner_budget_overrun_hold")
        provider_committed = db.execute("SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE pool=?", (pool,)).fetchone()[0]
        if provider_committed > self.pools[pool]["ceiling"]:
            raise BatchError("shared_provider_budget_overrun_hold")

    def dispatch_one(self, principal, batch_id, worker="batch-worker"):
        """Internal worker entry, not an MCP paid-submit or arbitrary provider tool."""
        self.require(principal, "generation.run")
        with self._read() as db:
            batch = self._batch(db, principal, batch_id)
            snapshot = json.loads(batch["snapshot"])
            candidates = db.execute("SELECT * FROM jobs WHERE batch_id=? AND state='planned' AND authorization IS NOT NULL ORDER BY position", (batch_id,)).fetchall()
        if batch["state"] != "running":
            return {"state": "not_running"}
        for candidate in candidates:
            approval = json.loads(candidate["authorization"])
            if approval["expires_at"] <= time.time() or not self.authority.still_authorized(principal, approval):
                raise BatchError("authorization_expired_or_revoked")
            with self._read() as db:
                request = self._resolved(db, principal, candidate)
            if request is None:
                continue
            adapter = self.providers.get(request["provider"])
            if not adapter:
                raise BatchError("provider_adapter_not_installed")
            # Zero-credit input preparation is outside the quota transaction.
            # Native upload routines may upload original bytes; never submit here.
            prepared = adapter.prepare(request, BoundAssetReader(self.assets, principal.tenant, principal.subject))
            canonical(prepared)  # reject non-durable/NaN values before claiming
            with self.authority.guard(principal, snapshot), self._transaction() as db:
                current = self._job(db, principal, candidate["id"])
                current_batch = self._batch(db, principal, batch_id)
                if current["state"] != "planned" or current_batch["state"] != "running":
                    continue
                if not self.authority.still_authorized(principal, approval):
                    raise BatchError("authorization_expired_or_revoked")
                if approval["expires_at"] <= time.time():
                    raise BatchError("authorization_expired_or_revoked")
                resolved = self._resolved(db, principal, current)
                if resolved is None or digest(resolved) != digest(request):
                    raise BatchError("dependency_changed_during_preflight")
                pool = current["pool"]
                self._assert_budget_current(db, principal, pool)
                occupied = db.execute("SELECT count(*) FROM jobs WHERE pool=? AND state IN ('submitting','ambiguous','submitted')", (pool,)).fetchone()[0]
                if occupied >= self.pools[pool]["cap"] or db.execute("SELECT 1 FROM pool_holds WHERE pool=?", (pool,)).fetchone():
                    continue
                reservation = db.execute("SELECT held FROM reservations WHERE job_id=?", (current["id"],)).fetchone()
                if not reservation or reservation[0] != current["max_cost"]:
                    raise BatchError("budget_reservation_missing")
                intent = "intent_" + uuid.uuid4().hex
                db.execute("UPDATE jobs SET state='submitting',intent_id=?,worker=?,claimed=?,prepared=?,resolved_fingerprint=?,revision=revision+1 WHERE id=?",
                           (intent, worker, time.time(), canonical(prepared), digest(request), current["id"]))
                db.execute("UPDATE batches SET revision=revision+1,updated=? WHERE id=?", (time.time(), batch_id))
                self._audit(db, principal, "paid_submission_intent", batch_id, current["id"], {"intent_id": intent, "fingerprint": digest(request)})
            # The durable intent MUST commit before the only paid call.
            try:
                if approval["expires_at"] <= time.time() or not self.authority.still_authorized(principal, approval):
                    raise BatchError("authorization_expired_or_revoked")
                with self.authority.guard(principal, snapshot):
                    if approval["expires_at"] <= time.time():
                        raise BatchError("authorization_expired_or_revoked")
                    with self._read() as db:
                        self._assert_budget_current(db, principal, current["pool"])
                    submission = adapter.submit_once(prepared, intent)
                text(submission.task_id, 192)
                if not all(c.isalnum() or c in "_-." for c in submission.task_id):
                    raise BatchError("invalid_provider_task_identifier")
                with self._transaction() as db:
                    row = self._job(db, principal, current["id"])
                    if row["intent_id"] != intent or row["state"] not in {"submitting", "ambiguous"}:
                        raise BatchError("submission_intent_conflict")
                    db.execute("UPDATE jobs SET state='submitted',provider_task_id=?,error_code=NULL,revision=revision+1 WHERE id=?",
                               (submission.task_id, row["id"]))
                    self._audit(db, principal, "provider_identifier_recorded", batch_id, row["id"], {"intent_id": intent, "provider_task_id": submission.task_id})
                return {"job_id": current["id"], "state": "submitted", "provider_task_id": submission.task_id}
            except Exception:
                with self._transaction() as db:
                    db.execute("UPDATE jobs SET state='ambiguous',error_code='submission_reconciliation_required',revision=revision+1 WHERE id=? AND state='submitting' AND intent_id=?",
                               (current["id"], intent))
                    self._audit(db, principal, "ambiguous_submission_held", batch_id, current["id"], {"intent_id": intent})
                # Never echo provider exception text: it may contain a key, URL,
                # response body or prompt. No automatic paid retry exists.
                return {"job_id": current["id"], "state": "ambiguous", "error_code": "submission_reconciliation_required"}
        return {"state": "waiting_for_capacity_or_qa"}

    def recover_stale_intents(self, older_than_seconds=300):
        """Startup recovery only: uncertain submit -> hold; never -> planned."""
        integer(older_than_seconds, 0, 86400)
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM jobs WHERE state='submitting' AND claimed<=?", (time.time() - older_than_seconds,)).fetchall()
            for row in rows:
                principal = Principal(row["tenant"], row["subject"], frozenset())
                db.execute("UPDATE jobs SET state='ambiguous',error_code='submission_reconciliation_required',revision=revision+1 WHERE id=?", (row["id"],))
                self._audit(db, principal, "restart_held_uncertain_intent", row["batch_id"], row["id"])
            return {"held_uncertain_submissions": len(rows)}

    def attach_reconciled_id_internal(self, principal, job_id, task_id, verified_evidence):
        """Operator reconciliation bridge only; not registered as an MCP tool.

        Evidence must come from the native provider-account reconciliation UI,
        prove ownership and exact request identity, and match this intent. A
        model-supplied ID is insufficient. No 'safe to retry' state is provided.
        """
        self.require(principal, "generation.run")
        text(task_id, 192)
        with self._transaction() as db:
            row = self._job(db, principal, job_id)
            if (verified_evidence.get("intent_id") != row["intent_id"] or
                    verified_evidence.get("resolved_fingerprint") != row["resolved_fingerprint"] or
                    verified_evidence.get("provider_task_id") != task_id or verified_evidence.get("verified") is not True):
                raise BatchError("reconciliation_evidence_required")
            if row["state"] == "submitted" and row["provider_task_id"] == task_id:
                return
            if row["state"] != "ambiguous":
                raise BatchError("reconciliation_state_conflict")
            db.execute("UPDATE jobs SET state='submitted',provider_task_id=?,error_code=NULL,revision=revision+1 WHERE id=?", (task_id, job_id))
            self._audit(db, principal, "provider_reconciliation_attached", row["batch_id"], job_id, {"provider_task_id": task_id})

    def observe_one(self, principal, job_id):
        """Worker-only provider read. Status/results tools never call this."""
        self.require(principal, "generation.run")
        with self._read() as db:
            row = self._job(db, principal, job_id)
        if row["state"] != "submitted" or not row["provider_task_id"]:
            raise BatchError("recorded_submission_required")
        request = json.loads(row["request"])
        try:
            observed = self.providers[request["provider"]].observe(row["provider_task_id"])
            if observed.status not in {"running", "succeeded", "failed"} or len(observed.artifacts) > 8:
                raise ValueError("invalid_provider_observation")
            if observed.status == "succeeded" and not observed.artifacts:
                raise ValueError("provider_output_missing")
            if observed.actual_cost is not None:
                integer(observed.actual_cost, 0, 10**15)
            if observed.provider_observed_at is not None:
                text(observed.provider_observed_at, 80)
        except Exception:
            with self._transaction() as db:
                db.execute("UPDATE jobs SET error_code='provider_read_temporarily_unavailable' WHERE id=? AND state='submitted'", (job_id,))
            return {"job_id": job_id, "state": "submitted", "error_code": "provider_read_temporarily_unavailable"}
        with self._transaction() as db:
            current = self._job(db, principal, job_id)
            if current["state"] != "submitted":
                return {"job_id": job_id, "state": current["state"]}
            state = {"running": "submitted", "succeeded": "result_ready", "failed": "provider_failed"}[observed.status]
            db.execute("UPDATE jobs SET state=?,artifacts=?,provider_observed_at=?,server_observed_at=?,error_code=NULL,revision=revision+1 WHERE id=?",
                       (state, canonical(list(observed.artifacts)), observed.provider_observed_at, utc(), job_id))
            if observed.status != "running":
                # Unknown billing conservatively consumes the full reservation,
                # including failed jobs; never assume a provider refund.
                spent = row["max_cost"] if observed.actual_cost is None else observed.actual_cost
                db.execute("UPDATE reservations SET held=0,spent=? WHERE job_id=?", (spent, job_id))
                if spent > row["max_cost"]:
                    db.execute("INSERT OR REPLACE INTO pool_holds VALUES(?,'cost_exceeded_approved_ceiling')", (row["pool"],))
                self._audit(db, principal, "provider_terminal_observation", row["batch_id"], job_id, {"state": state, "accounted_cost": spent, "unit": row["unit"]})
            return {"job_id": job_id, "state": state}

    def collect_one(self, principal, job_id):
        self.require(principal, "generation.run")
        with self._read() as db:
            row = self._job(db, principal, job_id)
        if row["state"] != "result_ready":
            raise BatchError("recorded_result_required")
        adapter = self.providers[json.loads(row["request"])["provider"]]
        records = []
        # A failed GET or disk write can be retried; it cannot submit a model.
        for handle in json.loads(row["artifacts"]):
            mime, chunks = adapter.download(row["provider_task_id"], handle)
            records.append(self.import_asset_internal(principal, chunks, mime))
        with self._transaction() as db:
            current = self._job(db, principal, job_id)
            if current["state"] not in {"result_ready", "qa_pending"}:
                raise BatchError("result_state_changed")
            for ordinal, record in enumerate(records):
                prior = db.execute("SELECT sha256 FROM job_assets WHERE job_id=? AND ordinal=?", (job_id, ordinal)).fetchone()
                if prior and prior[0] != record["sha256"]:
                    raise BatchError("provider_output_changed")
                db.execute("INSERT OR IGNORE INTO job_assets VALUES(?,?,?)", (job_id, ordinal, record["sha256"]))
            db.execute("UPDATE jobs SET state='qa_pending',revision=revision+1 WHERE id=?", (job_id,))
            self._audit(db, principal, "original_bytes_retained_for_qa", row["batch_id"], job_id,
                        {"assets": [{"sha256": x["sha256"], "size": x["size"]} for x in records]})
        return {"job_id": job_id, "state": "qa_pending", "assets": records}

    def record_qa(self, principal, job_id, native_report_id, expected_revision, request_id):
        self.require(principal, "generation.qa")
        payload = {"job_id": job_id, "native_report_id": native_report_id, "expected_revision": expected_revision}
        with self._read() as db:
            previous = self._replay(db, principal, "qa", request_id, payload)
            if previous:
                return previous
            self._job(db, principal, job_id)
        report = self.authority.qa_report(principal, native_report_id)
        fields(report, {"report_id", "request_fingerprint", "asset_sha256", "verdict", "decision", "checks"})
        with self._transaction() as db:
            previous = self._replay(db, principal, "qa", request_id, payload)
            if previous:
                return previous
            row = self._job(db, principal, job_id)
            if row["revision"] != expected_revision:
                raise BatchError("stale_revision")
            asset = db.execute("SELECT sha256 FROM job_assets WHERE job_id=? AND ordinal=0", (job_id,)).fetchone()
            if (row["state"] != "qa_pending" or not asset or report["report_id"] != native_report_id or
                    report["asset_sha256"] != asset[0] or report["request_fingerprint"] != row["resolved_fingerprint"]):
                raise BatchError("qa_evidence_identity_mismatch")
            self.assets.verify(principal.tenant, principal.subject, asset[0])
            locks = json.loads(row["request"])["required_qa_locks"]
            checks = report["checks"]
            if not isinstance(checks, dict) or set(checks) != set(locks):
                raise BatchError("qa_lock_evidence_missing")
            for check in checks.values():
                fields(check, {"passed", "evidence"})
                if type(check["passed"]) is not bool or not isinstance(check["evidence"], str) or not check["evidence"].strip():
                    raise BatchError("qa_lock_evidence_missing")
            passed = all(x["passed"] for x in checks.values())
            if passed and (report["verdict"], report["decision"]) != ("PASS", "ACCEPT_OUTPUT"):
                raise BatchError("qa_canonical_acceptance_required")
            if not passed and report["verdict"] != "FAIL":
                raise BatchError("qa_failure_verdict_required")
            state = "qa_pass" if passed else "qa_fail"
            db.execute("UPDATE jobs SET state=?,qa_report=?,revision=revision+1 WHERE id=?", (state, native_report_id, job_id))
            db.execute("UPDATE batches SET revision=revision+1,updated=? WHERE id=?", (time.time(), row["batch_id"]))
            self._audit(db, principal, "native_qa_recorded", row["batch_id"], job_id, {"report_id": native_report_id, "state": state, "asset_sha256": asset[0]})
            return self._remember(db, principal, "qa", request_id, payload,
                                  {"job_id": job_id, "state": state, "revision": expected_revision + 1})

    def cancel_pending(self, principal, batch_id, expected_revision, request_id):
        self.require(principal, "generation.run")
        payload = {"batch_id": batch_id, "expected_revision": expected_revision}
        with self._transaction() as db:
            previous = self._replay(db, principal, "cancel", request_id, payload)
            if previous:
                return previous
            row = self._batch(db, principal, batch_id)
            self._revision(row, expected_revision)
            db.execute("UPDATE reservations SET held=0 WHERE job_id IN (SELECT id FROM jobs WHERE batch_id=? AND state='planned')", (batch_id,))
            db.execute("UPDATE jobs SET state='cancelled',revision=revision+1 WHERE batch_id=? AND state='planned'", (batch_id,))
            db.execute("UPDATE batches SET state='cancelled',revision=revision+1,updated=? WHERE id=?", (time.time(), batch_id))
            self._audit(db, principal, "pending_jobs_cancelled", batch_id)
            return self._remember(db, principal, "cancel", request_id, payload,
                                  {"batch_id": batch_id, "state": "cancelled", "revision": expected_revision + 1,
                                   "provider_jobs_cancelled": False, "uncertain_reservations_released": False})

    def release(self, principal, batch_id, native_report_id, expected_revision, request_id):
        self.require(principal, "generation.qa")
        payload = {"batch_id": batch_id, "native_report_id": native_report_id, "expected_revision": expected_revision}
        with self._read() as db:
            previous = self._replay(db, principal, "release", request_id, payload)
            if previous:
                return previous
            self._batch(db, principal, batch_id)
        report = self.authority.release_report(principal, native_report_id)
        fields(report, {"report_id", "batch_digest", "accepted_asset_hashes", "verdict", "decision", "export_verified"})
        with self._transaction() as db:
            previous = self._replay(db, principal, "release", request_id, payload)
            if previous:
                return previous
            batch = self._batch(db, principal, batch_id)
            self._revision(batch, expected_revision)
            jobs = db.execute("SELECT * FROM jobs WHERE batch_id=?", (batch_id,)).fetchall()
            # Conditional fourths are optional only while unsubmitted. No failed
            # initial candidate makes the whole pack releasable by itself. The
            # native final report must attest all required selected deliverables.
            if any(x["state"] in {"submitting", "ambiguous", "submitted", "result_ready", "qa_pending"} for x in jobs):
                raise BatchError("unfinished_generation_or_qa")
            groups = {}
            for row in jobs:
                request = json.loads(row["request"])
                groups.setdefault((request["ec_id"], request["stage"]), []).append(row["state"])
                if row["state"] in {"planned", "cancelled"} and not request.get("only_if_failed"):
                    raise BatchError("unfinished_required_generation")
            if any("qa_pass" not in states for states in groups.values()):
                raise BatchError("required_stage_has_no_accepted_output")
            accepted = [x[0] for x in db.execute("SELECT ja.sha256 FROM job_assets ja JOIN jobs j ON j.id=ja.job_id WHERE j.batch_id=? AND j.state='qa_pass' ORDER BY j.position,ja.ordinal", (batch_id,))]
            if (not accepted or report["report_id"] != native_report_id or report["batch_digest"] != batch["digest"] or
                    report["accepted_asset_hashes"] != accepted or (report["verdict"], report["decision"]) != ("PASS", "ACCEPT_OUTPUT") or report["export_verified"] is not True):
                raise BatchError("final_export_evidence_required")
            # Final native report carries complete creative/variant/pack QA.
            # Preserve unspent optional requests as cancelled; no publish call.
            db.execute("UPDATE reservations SET held=0 WHERE job_id IN (SELECT id FROM jobs WHERE batch_id=? AND state='planned')", (batch_id,))
            db.execute("UPDATE jobs SET state='cancelled',revision=revision+1 WHERE batch_id=? AND state='planned'", (batch_id,))
            db.execute("UPDATE batches SET state='released',release_report=?,revision=revision+1,updated=? WHERE id=?", (native_report_id, time.time(), batch_id))
            self._audit(db, principal, "native_final_export_released", batch_id, detail={"report_id": native_report_id})
            return self._remember(db, principal, "release", request_id, payload,
                                  {"batch_id": batch_id, "state": "released", "revision": expected_revision + 1, "published": False})
