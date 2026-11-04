"""RO native original-upload evidence factory; URL cache is never proof."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

from production_approval_candidate.contracts import ApprovalError, canonical, digest, identifier
from production_delivery_candidate.delivery import NativeInputPreview
from production_media_candidate.media_pipeline.image import ROLES, VerifiedUploadReceipt
from production_media_candidate.media_pipeline.policy import ExactHosts
from production_provider_candidate.originals import NativeOriginals


class UploadSourcePins:
    def __init__(self, native_root, expected):
        self.root, self.expected = Path(native_root).absolute(), dict(expected)
        if set(expected) != {"server/generate.ts", "server/store.ts", "server/production-upload.mjs"}:
            raise ApprovalError("reviewed_bootstrap_source_pins_required", 503)
    def __call__(self):
        for name, sha in self.expected.items():
            path = NativeOriginals._safe(self.root / name)
            if not re.fullmatch("[0-9a-f]{64}", sha) or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                raise ApprovalError("bootstrap_native_source_changed", 503)
        return digest(self.expected)


class PinnedBootstrapOriginals(NativeOriginals):
    """Only replace obsolete whole-source pins; reuse all original byte checks."""
    def __init__(self, *args, bootstrap_pins=None, **kwargs):
        super().__init__(*args, **kwargs)
        if bootstrap_pins is None: raise ApprovalError("bootstrap_original_source_pins_missing", 503)
        self.bootstrap_pins = bootstrap_pins
    def _owner(self, principal):
        if self.enabled is not True: raise ApprovalError("native_original_reader_disabled", 503)
        p = self.authority._owner(principal, "generation.plan")
        if (p.tenant, p.owner, p.role) != ("main", "Vincent", "owner") or not p.subject.startswith("main."):
            raise ApprovalError("native_original_not_found", 404)
        user = p.subject[5:]
        if not re.fullmatch("[A-Za-z0-9_-]{1,96}", user): raise ApprovalError("native_original_not_found", 404)
        self.bootstrap_pins()
        return p, user


class RecordedUploadReceipts:
    def __init__(self, database, originals, current_identity, source_pins, *, operator_hosts=(), enabled=False, clock=time.time):
        self.database, self.originals, self.identity, self.pins = Path(database).absolute(), originals, current_identity, source_pins
        self.hosts, self.enabled, self.clock = ExactHosts(operator_hosts), enabled, clock
        if type(enabled) is not bool: raise ApprovalError("explicit_upload_receipt_activation_required", 503)
        self.preview = NativeInputPreview(originals, enabled=enabled)
        # No schema, file, directory, grant or native app constructor.
        if enabled: self._validate_schema()

    def _read(self):
        try:
            path = NativeOriginals._safe(self.database)
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1.5)
            db.row_factory = sqlite3.Row; db.execute("PRAGMA query_only=ON")
            return db
        except Exception: raise ApprovalError("upload_journal_not_provisioned", 503) from None

    def _validate_schema(self):
        try:
            with closing(self._read()) as db:
                if db.execute("SELECT value FROM metadata WHERE name='schema'").fetchone()[0] != "native-original-upload-journal.v1": raise ValueError()
                triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
                if not {t + "_no_" + op for t in ("metadata", "upload_intents", "upload_results", "upload_audit") for op in ("update", "delete")} <= triggers: raise ValueError()
        except ApprovalError: raise
        except Exception: raise ApprovalError("native_upload_schema_not_provisioned", 503) from None

    def receipt(self, principal, native_asset_id, role, original_sha256):
        if self.enabled is not True: raise ApprovalError("recorded_upload_receipts_disabled", 503)
        identifier(native_asset_id)
        if role not in ROLES or not re.fullmatch("[0-9a-f]{64}", original_sha256): raise ApprovalError("exact_upload_role_hash_required", 400)
        if self.identity is None or self.pins is None: raise ApprovalError("native_upload_current_authority_missing", 503)
        proof, source = self.identity(principal), self.pins()
        original = self.preview.describe(principal, native_asset_id, original_sha256)
        key = {"tenant": proof["tenant"], "subject": proof["subject"], "native_asset_id": native_asset_id, "sha256": original_sha256,
               "client_id": proof["client_id"], "grant_hash": proof["grant_hash"], "session_hash": proof["session_hash"]}
        id = "upintent_" + digest(key)
        with closing(self._read()) as db:
            row = db.execute("SELECT i.*,r.state,r.material_json AS result_json,r.material_digest AS result_digest FROM upload_intents i "
                             "JOIN upload_results r ON r.intent_id=i.id WHERE i.id=? AND i.tenant=? AND i.subject=? AND length(i.material_json)<16000 AND length(r.material_json)<16000",
                             (id, principal.tenant, principal.subject)).fetchone()
            if row is None or row["state"] != "committed": raise ApprovalError("trusted_native_original_upload_receipt_missing")
            try:
                intent, record = json.loads(row["material_json"]), json.loads(row["result_json"])
                if digest(intent) != row["material_digest"] or digest(record) != row["result_digest"]: raise ValueError()
                if set(intent) != set(key) | {"schema", "proof", "bytes", "mime", "source_digest", "started_ms"}: raise ValueError()
                if set(record) != set(key) | {"schema", "intent_id", "proof", "bytes", "mime", "provider", "url", "source_digest", "completed_ms", "expires_at_ms"}: raise ValueError()
                if intent["schema"] != "native-original-upload-intent.v1" or record["bytes"] != original["size"] or record["mime"] != original["mime"]: raise ValueError()
                if record["schema"] != "native-original-upload.v1" or record["intent_id"] != id or record["proof"] != proof or record["source_digest"] != source: raise ValueError()
                if any(row[k] != v for k, v in key.items()): raise ValueError()
                if any(record[k] != v for k, v in key.items()) or record["provider"] != "wavespeed": raise ValueError()
                if (intent["proof"] != proof or intent["source_digest"] != source or intent["bytes"] != record["bytes"] or intent["mime"] != record["mime"] or
                        intent["started_ms"] > record["completed_ms"] or record["completed_ms"] > self.clock() * 1000 or
                        not self.clock() * 1000 < record["expires_at_ms"] <= min(proof["expires_at_ms"], record["completed_ms"] + 6 * 3600 * 1000)): raise ValueError()
                audit = db.execute("SELECT event,payload_digest FROM upload_audit WHERE intent_id=? ORDER BY sequence", (id,)).fetchall()
                if [(r[0], r[1]) for r in audit] != [("intent", digest(intent)), ("committed", digest(record))]: raise ValueError()
            except (ValueError, TypeError, KeyError): raise ApprovalError("native_upload_receipt_integrity_failed", 503) from None
        self.hosts.destination(record["url"])
        if self.identity(principal) != proof or self.pins() != source: raise ApprovalError("native_upload_authority_changed", 403)
        receipt_id = "uprole_" + digest({"intent_id": id, "role": role})
        return VerifiedUploadReceipt(receipt_id, proof["tenant"], proof["subject"], role, "asset_" + original_sha256,
            original_sha256, original_sha256, "wavespeed", record["url"], record["expires_at_ms"] / 1000, True, True)
