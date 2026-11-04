"""One enrolled, bounded original-request application phase; no free scheduler."""
from copy import deepcopy

from jsonschema import Draft202012Validator
from hole_mcp.write_transport import request_authorization
from generation_candidate.batch_mcp.engine import utc
from production_workflow_gateway_candidate.catalog import descriptor,obj,ID,SOURCE
from .protocol import canonical,error,fail

NAME='generation_batch_advance'
REQUIRED=SOURCE|{'generation.run'}


def definition():
    return descriptor(NAME,
        'Advance one phase of one already browser-approved owned batch using this fresh original request: dispatch at most one admitted job, observe one saved task ID, or collect one result. Uses existing exact approval, quota and per-job intent. Repeat the same request_id after an unknown reply; ambiguous jobs remain held and never trigger a second paid call. No provider refresh occurs on saved read tools.',
        obj({'batch_id':ID,'request_id':ID}),REQUIRED,destructive=True,external=True)


class WorkerCatalog:
    def __init__(self,base,worker,guard):
        if NAME in base.rows:raise ValueError('application_tool_name_collision')
        self.base,self.worker,self.guard=base,worker,guard
        self.rows={**base.rows,NAME:definition()}
        self.validator=Draft202012Validator(definition()['inputSchema'])

    def __getattr__(self,name):return getattr(self.base,name)

    def _fresh(self,incoming):
        self.guard();p=self.worker.access.resolve(incoming,REQUIRED)
        if (p.tenant,p.owner,p.role,p.task_owner_id)!=('main','Vincent','owner','ceo') or not {NAME,'generation_batch_submit'}<=p.allowed_tools:
            fail('fixed_production_owner_and_application_tools_required',403)
        self.worker.access.for_principal(p);return p

    def list(self,p):
        current=self.base.list(p)
        if not {NAME,'generation_batch_submit'}<=(p.allowed_tools or frozenset()) or not REQUIRED<=p.scopes:return current
        self._fresh(p)
        return current+[deepcopy(self.rows[NAME])]

    def call_result(self,p,name,args):
        if name!=NAME:return self.base.call_result(p,name,args)
        try:
            if not isinstance(args,dict) or not self.validator.is_valid(args):fail('invalid_arguments',400)
            with self.worker.access.bind(request_authorization.get()) as current:
                from .protocol import identity_matches
                identity_matches(p,current);p=self._fresh(current)
                from .worker import advance_once
                result=advance_once(self.worker,request_authorization.get(),p,args,guard=self.guard)
                self.guard();self.worker.access.for_principal(p)
            body={'ok':True,'result':result,'server_time':utc()}
            return {'isError':False,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
        except Exception as exc:
            body={'ok':False,'error':{'code':error(exc)['code']},'server_time':utc()}
            return {'isError':True,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
