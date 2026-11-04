"""One bounded original RPC deadline; no provider retry or background work."""
from contextlib import contextmanager
from contextvars import ContextVar
import math
import time
from production_reel_workflow_candidate.contracts import require

_end=ContextVar('connected_kling_original_deadline',default=None)


def remaining():
    end=_end.get()
    # Trusted in-process callers have no IPC row. They still get a finite probe
    # bound; deployed entrypoints always establish the original RPC deadline.
    value=18.0 if end is None else end-time.monotonic()
    require(value>0,'connected_kling_original_deadline_expired')
    return value


@contextmanager
def request_deadline(end):
    require(type(end)in(int,float) and math.isfinite(end),'original_connected_kling_deadline_required')
    current=_end.get()
    bounded=min(end,time.monotonic()+18.0,current if current is not None else float('inf'))
    require(bounded>time.monotonic(),'connected_kling_original_deadline_expired')
    token=_end.set(bounded)
    try:yield
    finally:_end.reset(token)


from production_release_integration_candidate.dispatch import ProductionDispatch
from production_release_integration_candidate.clients import WorkflowRPC


class DeadlineWorkflowRPC(WorkflowRPC):
    def message(self,kind,context,operation,arguments):
        row=super().message(kind,context,operation,arguments)
        row['deadline']=min(row['deadline'],time.monotonic()+remaining())
        return row


class HandoffDispatch(ProductionDispatch):
    def dispatch(self,row,peer):
        with request_deadline(row.get('deadline') if isinstance(row,dict) else None):
            result=super().dispatch(row,peer)
            remaining()
            return result

    def browser(self,row,peer):
        with request_deadline(row.get('deadline') if isinstance(row,dict) else None):
            result=super().browser(row,peer)
            remaining()
            return result
