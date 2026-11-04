"""Real owner price-cap binding from the frozen native-snapshot approval ledger.

An approved maximum is not a current provider quote. Kie's current native API
has no cap parameter/current price endpoint, so no exchange rate/base quote is
invented here. Provider preflight still requires a complete trusted quote.
"""
import json
import time
from contextlib import closing
from pathlib import Path
import sqlite3

from generation_candidate.batch_mcp.validation import approval_digest, digest
from .contracts import require
from .contracts import PriceReceipt

CEILING_SCHEMA = """
CREATE TABLE price_caps(tenant TEXT,subject TEXT,native_plan_id TEXT,native_digest TEXT,job_key TEXT,
 request_digest TEXT,payload_sha256 TEXT,approval_reference TEXT,provider TEXT,model TEXT,maximum_cost INTEGER,
 unit TEXT,expires_at REAL,reference TEXT,pricing_source_reference TEXT,evidence TEXT,
 PRIMARY KEY(tenant,subject,native_plan_id,job_key,payload_sha256,approval_reference));
CREATE TRIGGER caps_no_update BEFORE UPDATE ON price_caps BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER caps_no_delete BEFORE DELETE ON price_caps BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""


class ApprovedNativeCap:
    def __init__(self, ledger, *, clock=time.time):
        self.ledger, self.clock = ledger, clock

    def current(self, request, compiled):
        row, snapshot = self.ledger.request(request)
        require(row["authorization"] is not None, "exact_native_paid_subset_required")
        approval = json.loads(row["authorization"])
        require(set(approval) == {"reference", "digest", "expires_at", "plan_digest", "plan_revision", "job_keys",
                                  "submission_key", "actor", "client_id"} and
                approval["digest"] == approval_digest(approval["plan_digest"], approval["job_keys"]) and
                request["key"] in approval["job_keys"] and approval["expires_at"] > self.clock() and
                self.ledger.engine.authority.still_authorized(self.ledger.p, approval) is True,
                "current_exact_native_price_cap_approval_required")
        with self.ledger.engine._read() as db:
            batch = self.ledger.engine._batch(db, self.ledger.p, row["batch_id"])
            require(batch["digest"] == approval["plan_digest"] and row["max_cost"] == request["max_cost"] and
                    row["unit"] == request["unit"], "approved_native_cap_changed")
        require(compiled.request_digest == digest(request), "approved_native_payload_binding_changed")
        return {"schema": "approved-native-video-cap.v1", "tenant": self.ledger.p.tenant, "subject": self.ledger.p.subject,
                "native_plan_id": snapshot["native_plan_id"], "native_plan_digest": snapshot["native_digest"],
                "batch_id": row["batch_id"], "job_id": row["id"], "job_key": request["key"],
                "approval_reference": approval["reference"], "approval_digest": approval["digest"],
                "plan_revision": approval["plan_revision"], "payload_sha256": compiled.payload_sha256,
                "max_attempts": 1, "maximum_cost": request["max_cost"], "unit": request["unit"],
                "expires_at": approval["expires_at"], "provider_quote_complete": False}


class OperatorCeilingQuotes:
    """Read exact offline-provisioned operator pricing receipts, never MCP args.

    Provisioning/attestation is a separate explicit human operation. Rows must
    contain reviewed source-backed complete upper bounds in an explicit unit;
    a bare amount, account balance or native estimated_cost cannot qualify.
    Constructor never creates schema/file and never blesses existing metadata.
    """
    def __init__(self, ledger, database, *, enabled=False, clock=time.time):
        self.ledger, self.database, self.enabled, self.clock = ledger, Path(database).absolute(), enabled, clock

    def current(self, p, compiled, prior=None):
        require(self.enabled is True, "operator_price_bound_disabled")
        require((p.tenant, p.subject) == (self.ledger.p.tenant, self.ledger.p.subject), "operator_price_bound_not_found")
        snapshot = self.ledger.current()
        matches = []
        with self.ledger.engine._read() as db:
            rows = db.execute("SELECT j.* FROM jobs j JOIN batches b ON b.id=j.batch_id WHERE j.tenant=? AND j.subject=?",
                              (p.tenant, p.subject)).fetchall()
            for row in rows:
                saved = json.loads(row["request"])
                if saved["key"] not in {j["key"] for j in snapshot["jobs"]}: continue
                resolved = self.ledger.engine._resolved(db, p, row)
                if resolved is not None and digest(resolved) == compiled.request_digest:
                    matches.append(resolved)
        require(len(matches) == 1, "operator_price_bound_request_required")
        request = matches[0]
        cap = ApprovedNativeCap(self.ledger, clock=self.clock).current(request, compiled)
        require(self.database.is_file() and not self.database.is_symlink(), "operator_price_bound_offline_provisioning_required")
        with closing(sqlite3.connect(self.database.resolve().as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            require({"caps_no_update", "caps_no_delete"} <= triggers, "immutable_operator_price_bound_schema_required")
            row = db.execute("SELECT * FROM price_caps WHERE tenant=? AND subject=? AND native_plan_id=? AND job_key=? AND payload_sha256=? AND approval_reference=?",
                (p.tenant,p.subject,snapshot["native_plan_id"],request["key"],compiled.payload_sha256,cap["approval_reference"])).fetchone()
        require(row is not None, "operator_price_bound_not_found")
        row = dict(row)
        require(row["native_digest"] == snapshot["native_digest"] and row["request_digest"] == compiled.request_digest and
                row["provider"] == compiled.provider and row["model"] == compiled.model and row["unit"] == request["unit"] and
                type(row["maximum_cost"]) is int and 0 < row["maximum_cost"] <= request["max_cost"] and
                self.clock() < row["expires_at"] <= cap["expires_at"] and row["reference"] and row["pricing_source_reference"],
                "operator_price_bound_changed_or_expired")
        require(len(row["evidence"]) <= 8000, "operator_price_bound_evidence_limit")
        evidence = json.loads(row["evidence"])
        require(set(evidence) == {"basis", "source_reference", "provider", "model", "unit", "covers_all_inputs", "covers_output", "unpriced_components", "operator_review_reference"} and
                evidence["basis"] == "operator_verified_upper_bound" and evidence["source_reference"] == row["pricing_source_reference"] and
                evidence["provider"] == compiled.provider and evidence["model"] == compiled.model and evidence["unit"] == row["unit"] and
                evidence["covers_all_inputs"] is True and evidence["covers_output"] is True and evidence["unpriced_components"] == [] and
                evidence["operator_review_reference"] == cap["approval_reference"], "operator_verified_complete_price_evidence_required")
        result = PriceReceipt(p.tenant,p.subject,compiled.provider,compiled.model,compiled.payload_sha256,row["maximum_cost"],row["unit"],
                              row["expires_at"],row["reference"],"operator_verified_upper_bound",row["pricing_source_reference"])
        require(prior is None or prior == result, "operator_price_bound_receipt_changed")
        return result
