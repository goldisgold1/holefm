"""Stamp Test controls inside the existing campaigns atomic commit, in-process only."""
from contextlib import contextmanager
from contextvars import ContextVar
from .security import Fault
from .task_origin import ORIGIN,POLICY

_context=ContextVar('hole_mcp_test_origin',default=None)

def install(module):
    original=module._write_campaigns_atomic
    if getattr(original,'_hole_mcp_test_origin',False) is True:return
    def write(data):
        context=_context.get()
        if context:
            matches=[row for row in data.get('campaigns',[]) if row.get('id')==context['test_id'] and (row.get('management_history') or [{}])[-1].get('request_id')==context['request_id']]
            if len(matches)!=1:raise Fault('origin_contract_changed','Native Test audit changed; no Test was saved',503)
            matches[0]['management_history'][-1].update(origin=ORIGIN,calendar_policy=POLICY,origin_scope='test_management',actor_role='owner',actor_owner_id=context['owner'])
        return original(data)
    write._hole_mcp_test_origin=True;module._write_campaigns_atomic=write

@contextmanager
def test_origin(module,principal,args):
    if principal.tenant!='main' or principal.role!='owner' or not principal.task_owner_id:raise Fault('forbidden','An approved owner binding is required for Test controls',403)
    install(module);token=_context.set({'test_id':args['test_id'],'request_id':args['request_id'],'owner':principal.task_owner_id})
    try:yield
    finally:_context.reset(token)
