"""Existing-ledger whole workflow engine with atomic QA/source guard composition."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from generation_candidate.batch_mcp.engine import BatchError
from .engine_v2 import BatchEngine

ROOT=Path(__file__).resolve().parent


def check_engine_sources():
    overlay=json.loads((ROOT/'engine-source-overlay.json').read_text(encoding='utf-8'))
    files={ROOT.parent/overlay['frozen_core_source']:overlay['frozen_core_sha256'],
           ROOT/'engine_v2.py':overlay['prepared_engine_sha256']}
    for path,want in files.items():
        if any(p.is_symlink() for p in [path,*path.parents]) or hashlib.sha256(path.read_bytes()).hexdigest()!=want:
            raise BatchError('workflow_engine_source_changed')


class WorkflowEngine(BatchEngine):
    def __init__(self,*args,enabled=False,**kwargs):
        if type(enabled) is not bool or not enabled:raise BatchError('whole_workflow_not_activated')
        check_engine_sources()
        super().__init__(*args,**kwargs)

    @contextmanager
    def _evidence_guard(self,principal,*,job_id=None,batch_id=None):
        check_engine_sources()
        with self._read() as db:
            if job_id is not None:batch_id=self._job(db,principal,job_id)['batch_id']
            batch=self._batch(db,principal,batch_id)
            snapshot=json.loads(batch['snapshot'])
        with self.authority.guard(principal,snapshot):
            yield

    def record_qa(self,principal,job_id,native_report_id,expected_revision,request_id):
        with self._evidence_guard(principal,job_id=job_id):
            return super().record_qa(principal,job_id,native_report_id,expected_revision,request_id)

    def observe_one(self,principal,job_id):
        with self._evidence_guard(principal,job_id=job_id):
            return super().observe_one(principal,job_id)

    def collect_one(self,principal,job_id):
        with self._evidence_guard(principal,job_id=job_id):
            return super().collect_one(principal,job_id)

    def release(self,principal,batch_id,native_report_id,expected_revision,request_id):
        with self._evidence_guard(principal,batch_id=batch_id):
            return super().release(principal,batch_id,native_report_id,expected_revision,request_id)

    def reconcile(self,principal,job_id,native_report_id):
        with self._evidence_guard(principal,job_id=job_id):
            return super().reconcile(principal,job_id,native_report_id)
