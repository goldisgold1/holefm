"""Explicit v3 engine with the unchanged existing ledger/admission semantics."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

from production_workflow_gateway_candidate.engine import WorkflowEngine,check_engine_sources
from generation_candidate.batch_mcp.engine import BatchError
from .engine_v3 import BatchEngine as Prepared

HERE=Path(__file__).resolve().parent


def check_sources():
    check_engine_sources()
    plan=json.loads((HERE/'engine-source-overlay.json').read_text(encoding='utf-8'))
    for name,key in [('frozen_source','frozen_sha256'),('prepared_source','prepared_sha256')]:
        path=HERE.parent/plan[name]
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=plan[key]:raise BatchError('production_v3_engine_source_changed')


class IntegratedWorkflowEngine(Prepared,WorkflowEngine):
    def __init__(self,*args,enabled=False,**kwargs):
        if type(enabled)is not bool or not enabled:raise BatchError('whole_workflow_not_activated')
        check_sources();Prepared.__init__(self,*args,**kwargs)

    @contextmanager
    def _evidence_guard(self,p,*,job_id=None,batch_id=None):
        check_sources()
        with self._read() as db:
            if job_id is not None:batch_id=self._job(db,p,job_id)['batch_id']
            document=json.loads(self._batch(db,p,batch_id)['snapshot'])
        with self.authority.guard(p,document):yield
        check_sources()

    def record_qa(self,p,job_id,native_report_id,expected_revision,request_id):
        with self._evidence_guard(p,job_id=job_id):return Prepared.record_qa(self,p,job_id,native_report_id,expected_revision,request_id)
    def observe_one(self,p,job_id):
        with self._evidence_guard(p,job_id=job_id):return Prepared.observe_one(self,p,job_id)
    def collect_one(self,p,job_id):
        with self._evidence_guard(p,job_id=job_id):return Prepared.collect_one(self,p,job_id)
    def release(self,p,batch_id,native_report_id,expected_revision,request_id):
        with self._evidence_guard(p,batch_id=batch_id):return Prepared.release(self,p,batch_id,native_report_id,expected_revision,request_id)
    def reconcile(self,p,job_id,native_report_id):
        with self._evidence_guard(p,job_id=job_id):return Prepared.reconcile(self,p,job_id,native_report_id)
