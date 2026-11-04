"""Fixed private child RPC; original bearer remains in the calling thread only."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from production_access_candidate.access import ExistingClients, GrantBoundSessionAccess
from production_approval_candidate.contracts import ApprovalError, canonical, digest, identifier
from production_admission_candidate.native_admission import writer_admission, held_for
from production_provider_candidate.originals import NativeOriginals
from .consent import PURPOSE, CurrentUploadConsent

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent
SOURCE_NAMES = (
    "native/server/generate.ts", "native/server/store.ts", "native/server/production-upload.mjs", "native/server/keys.ts", "native/server/wavespeed.ts",
    "runtime/runtime.py", "runtime/consent.py", "runtime/runtime_worker.mjs", "runtime/native_upload.mjs", "runtime/child_exec.py",
    "bootstrap/production-upload.mjs", "admission/node_admission.mjs", "admission/native_writers.mjs")


class RuntimePins:
    def __init__(self, native_root, expected):
        self.native_root, self.expected = Path(native_root).absolute(), dict(expected)
        if set(self.expected) != set(SOURCE_NAMES): raise ApprovalError("reviewed_runtime_pins_required", 503)
    def paths(self):
        return {name: (self.native_root / name[7:] if name.startswith("native/") else
                      ROOT / name[8:] if name.startswith("runtime/") else
                      WORK / "production_bootstrap_candidate" / name[10:] if name.startswith("bootstrap/") else
                      WORK / "production_node_admission_candidate" / name[10:]) for name in SOURCE_NAMES}
    def __call__(self):
        for name, path in self.paths().items():
            safe = NativeOriginals._safe(path)
            if hashlib.sha256(safe.read_bytes()).hexdigest() != self.expected[name]: raise ApprovalError("runtime_source_changed", 503)
        return digest(self.expected)


class OriginalRequestRuntime:
    """Service-only composition. No listener, model-callable proof or retry API."""
    def __init__(self, access, review_service, source_pins, *, native_data, upload_journal, native_admission_root,
                 operator_upload_hosts=(), enabled=False, credential_reuse_enabled=False, deadline_seconds=150,
                 admission=None, held_check=None):
        if type(enabled) is not bool or type(credential_reuse_enabled) is not bool or type(deadline_seconds) is not int or not 1 <= deadline_seconds <= 180:
            raise ApprovalError("invalid_runtime_configuration", 503)
        self.access, self.service, self.consent, self.pins = access, review_service, CurrentUploadConsent(review_service), source_pins
        self.data, self.journal, self.native_root = Path(native_data).absolute(), Path(upload_journal).absolute(), Path(native_admission_root).absolute()
        self.hosts, self.enabled, self.credential_reuse, self.deadline = tuple(operator_upload_hosts), enabled, credential_reuse_enabled, deadline_seconds
        self.admission = admission or writer_admission(self.native_root)
        self.held_check = held_check or (lambda: held_for(self.native_root))
        self.last_metrics = None

    def _ready(self):
        if self.enabled is not True: raise ApprovalError("original_runtime_disabled", 503)
        self.pins()
        NativeOriginals._safe(self.data / "workspace.sqlite")
        NativeOriginals._safe(self.journal)
        native_session_database = getattr(self.access.sso, "paths", {}).get("main")
        if native_session_database is None or Path(native_session_database).resolve() != (self.data / "workspace.sqlite").resolve():
            raise ApprovalError("original_session_native_store_mismatch", 503)

    def _principal(self, native_p):
        grant = self.access.for_principal(native_p)
        return BatchPrincipal(native_p.tenant, native_p.subject, native_p.scopes, actor=grant.actor or grant.subject, client_id=grant.client_id)

    def prepare(self, authorization, request, request_id):
        self._ready()
        with self.access.bind(authorization) as incoming:
            p = self._principal(incoming)
            return self.service.prepare(p, PURPOSE, {"request": request}, request_id)

    def _worker(self): return ROOT / "runtime_worker.mjs"

    def _spawn(self, environment):
        if sys.platform != "linux": raise ApprovalError("production_runtime_requires_linux_parent_death_guard", 503)
        node = shutil.which("node")
        if node is None: raise ApprovalError("reviewed_node_runtime_missing", 503)
        command = [sys.executable, "-I", "-B", str(ROOT / "child_exec.py"), str(os.getpid()), str(Path(node).resolve()), str(self._worker())]
        return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", env=environment)

    def _configuration(self, p, proposal):
        if not self.credential_reuse: raise ApprovalError("existing_owner_upload_key_reuse_not_activated", 503)
        return {"schema": "native-original-request.v1", "native_root": str(self.pins.native_root), "native_data": str(self.data),
                "admission_root": str(self.native_root), "upload_journal": str(self.journal), "pins": self.pins.expected,
                "operator_upload_hosts": list(self.hosts), "native_user_id": p.subject[5:], "originals": proposal["originals"],
                "existing_owner_key_reuse": True}

    def execute(self, authorization, review_id):
        """Framework passes original Authorization header; never a tool field.

        One execution only. EOF/deadline never restarts child or retries upload;
        the native journal's intent/uncertain hold governs future attempts.
        """
        self._ready()
        with self.access.bind(authorization) as incoming:
            p = self._principal(incoming)
            with self.consent.hold(p, review_id) as current:
                proposal = json.loads(current["package"].proposal_json)
                configuration = self._configuration(p, proposal)
                reference, proposal_digest = current["reference"], current["row"]["proposal_digest"]
            return self._run(p, review_id, configuration, reference, proposal_digest)

    def _run(self, p, review_id, configuration, reference, proposal_digest):
        # Only this fixed reviewed child is executable. No caller executable,
        # command, environment, path, tenant or URL argument is exposed.
        self.pins()
        allowed_environment = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC", "LANG", "LC_ALL", "TZ", "TEMP", "TMP"}
        environment = {k: v for k, v in os.environ.items() if k.upper() in allowed_environment}
        child = self._spawn(environment)
        messages = queue.Queue(maxsize=4)
        stopped = threading.Event()
        def emit(line):
            while not stopped.is_set():
                try: messages.put(line, timeout=0.1); return
                except queue.Full: pass
        def reader():
            try:
                while True:
                    line = child.stdout.readline(32769)
                    emit(line)
                    if not line: return
                    if len(line.encode()) > 32768: return
            except Exception: emit("")
        thread = threading.Thread(target=reader, daemon=True); thread.start()
        lease, manager = None, None
        deadline, events, proof_checks, admissions = time.monotonic() + self.deadline, 0, 0, 0
        originals = {r["native_asset_id"]: r for r in configuration["originals"]}
        def reply(identifier, data=None, error=False):
            child.stdin.write(canonical({"id": identifier, "ok": not error, "data": data}) + "\n"); child.stdin.flush()
        try:
            child.stdin.write(canonical(configuration) + "\n"); child.stdin.flush()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0: raise ApprovalError("original_runtime_deadline_uncertain", 504)
                try: raw = messages.get(timeout=min(remaining, 0.5))
                except queue.Empty:
                    if child.poll() is not None: raise ApprovalError("original_runtime_reply_lost_uncertain", 503)
                    continue
                if not raw or len(raw.encode()) > 32768: raise ApprovalError("original_runtime_reply_lost_uncertain", 503)
                events += 1
                if events > 256: raise ApprovalError("original_runtime_protocol_bound", 503)
                try: message = json.loads(raw)
                except Exception: raise ApprovalError("original_runtime_protocol_invalid", 503) from None
                if not isinstance(message, dict) or type(message.get("id")) is not int or message["id"] != events:
                    raise ApprovalError("original_runtime_protocol_invalid", 503)
                mid = message["id"]; op = message.get("op")
                if op == "complete":
                    if set(message) != {"id", "op", "result"} or lease is not None: raise ApprovalError("original_runtime_protocol_invalid", 503)
                    result = message["result"]
                    if (not isinstance(result, dict) or set(result) != {"schema", "originals", "provider_upload_calls", "paid_generation_calls"} or
                            result["schema"] != "native-original-results.v1" or result["originals"] != configuration["originals"] or
                            type(result["provider_upload_calls"]) is not int or not 0 <= result["provider_upload_calls"] <= 4 or result["paid_generation_calls"] != 0):
                        raise ApprovalError("original_runtime_result_invalid", 503)
                    with self.admission():
                        self.pins()
                        with self.consent.hold(p, review_id) as current:
                            if current["reference"] != reference or current["row"]["proposal_digest"] != proposal_digest:
                                raise ApprovalError("original_runtime_authorization_changed", 403)
                    self.last_metrics = {"fresh_original_proof_checks": proof_checks, "admissions": admissions, "events": events,
                                         "bearer_in_child_configuration": False, "paid_generation_calls": 0}
                    return {**result, "authorization_reference": reference, "proposal_digest": proposal_digest,
                            "server_time": datetime.now(timezone.utc).isoformat(), "provider_observed_at": None}
                if op == "error": raise ApprovalError("native_original_upload_held", 503)
                if op == "admission_enter":
                    if set(message) != {"id", "op"} or lease is not None: raise ApprovalError("original_runtime_admission_invalid", 503)
                    manager = self.admission(); manager.__enter__()
                    if not self.held_check(): raise ApprovalError("shared_native_runtime_admission_missing", 503)
                    lease = "lease_" + uuid.uuid4().hex; admissions += 1
                    reply(mid, {"schema": "native-parent-admission.v1", "phase": "entered", "lease": lease})
                elif op in {"admission_check", "admission_leave"}:
                    if set(message) != {"id", "op", "lease"} or not lease or message["lease"] != lease or not self.held_check():
                        raise ApprovalError("original_runtime_admission_invalid", 503)
                    # Join the exact existing inode again so replacement is
                    # checked by the frozen alias-safe native admission helper.
                    with self.admission(): self.pins()
                    held = lease
                    if op == "admission_leave": manager.__exit__(None, None, None); manager, lease = None, None
                    reply(mid, {"schema": "native-parent-admission.v1", "phase": "left" if op.endswith("leave") else "held", "lease": held})
                elif op == "current_proof":
                    if set(message) != {"id", "op", "native_user_id", "native_asset_id", "sha256"} or message["native_user_id"] != p.subject[5:]:
                        raise ApprovalError("original_runtime_owner_mismatch", 403)
                    selected = originals.get(message["native_asset_id"])
                    if selected is None or selected["sha256"] != message["sha256"]: raise ApprovalError("original_runtime_asset_mismatch", 403)
                    with self.admission():
                        self.pins()
                        with self.consent.hold(p, review_id) as current:
                            if current["reference"] != reference or current["row"]["proposal_digest"] != proposal_digest:
                                raise ApprovalError("original_runtime_authorization_changed", 403)
                            proof = self.access.upload_proof(message["native_user_id"])
                            key = {"tenant": proof["tenant"], "subject": proof["subject"], "native_asset_id": selected["native_asset_id"], "sha256": selected["sha256"],
                                   "client_id": proof["client_id"], "grant_hash": proof["grant_hash"], "session_hash": proof["session_hash"]}
                            intent_id = "upintent_" + digest(key)
                            self.consent.link_intent(current, intent_id, key)
                            proof_checks += 1; reply(mid, proof)
                else: raise ApprovalError("original_runtime_operation_forbidden", 503)
        finally:
            # Terminate first while still holding any admitted kernel lock.
            # A timeout/error must not leave a child initiating effects after
            # the supervisor released admission. Linux also sets PDEATHSIG.
            stopped.set()
            if child.poll() is None: child.kill()
            try: child.wait(timeout=3)
            except Exception: pass
            if manager is not None: manager.__exit__(None, None, None)
            thread.join(timeout=0.5)
            for stream in (child.stdin, child.stdout):
                if stream is not None: stream.close()
