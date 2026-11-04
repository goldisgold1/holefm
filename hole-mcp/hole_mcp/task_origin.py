"""Stamp connector-only origin inside the native atomic planning transaction.

The callable adapter exists only in this connector process. No shared Marketing
source is changed or propagated. Public MCP parameters cannot supply this marker.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from .security import Fault

ORIGIN='holefm_private_mcp'
POLICY='war_map_only'
_context=ContextVar('hole_mcp_task_origin',default=None)

def install(module):
    original=module._write
    if getattr(original,'_hole_mcp_task_origin',False) is True:return
    def write(data):
        context=_context.get()
        if context:
            matches=[]
            for task in data.get('tasks',[]):
                history=task.get('history') or []
                if history and history[-1].get('request_id')==context['request_id']:
                    if not context.get('any_owner') and task.get('owner') not in context.get('owner_ids',{context['owner_id']}):raise Fault('forbidden','Native task ownership changed before the atomic save',403)
                    matches.append(history[-1])
            if len(matches)!=1:raise Fault('origin_contract_changed','Native atomic task audit changed; no task was saved',503)
            matches[0].update(origin=ORIGIN,calendar_policy=POLICY,actor_owner_id=context['owner_id'])
        return original(data)
    write._hole_mcp_task_origin=True
    module._write=write

@contextmanager
def task_origin(module,principal,args):
    if principal.tenant!='main' or not principal.task_owner_id:raise Fault('forbidden','An approved main-agency task-owner binding is required',403)
    install(module)
    # 2026-10-25: a Grok bot may hand a new card to another bot (marketing_task_create owner); nothing else changes
    bot=args.get('owner') if args.get('owner') in ('chief','strategist','producer','publisher','analyst','growth') else None
    token=_context.set({'request_id':args['request_id'],'owner_id':principal.task_owner_id,
                        'owner_ids':{principal.task_owner_id}|({bot} if bot else set()),
                        # v187 owner 2026-10-26 (X2): the owner identity (ceo = Vincent) may edit any card
                        'any_owner':principal.role=='owner' and principal.task_owner_id=='ceo'})
    try:yield
    finally:_context.reset(token)
