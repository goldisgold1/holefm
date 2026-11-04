"""Four closed app-handoff tools; no arbitrary provider selector or API."""
from copy import deepcopy
from jsonschema import Draft202012Validator
from production_workflow_gateway_candidate.catalog import descriptor,obj,ID,SHA,REV
from production_release_integration_candidate.protocol import canonical,error,bounded
from production_reel_workflow_candidate.contracts import require
from .contract import MOTION,QUERY
from .service import REQUIRED,ConnectedKlingHandoff

PREPARE='generation_kling_mcp_prepare'
CLAIM='generation_kling_mcp_claim'
RECORD='generation_kling_mcp_observation_record'
STATUS='generation_kling_mcp_status'


def definitions():
    result=obj({'generationId':{'type':'string','maxLength':192},'status':{'type':'string','maxLength':32},
        'works':{'type':'array','maxItems':8,'items':{'type':'object','additionalProperties':False,'maxProperties':3,
            'properties':{k:{'type':'string','maxLength':8192} for k in ('url','urlWithoutWatermark','cover')}}},
        'creditsConsumed':{'type':['number','string'],'maxLength':80}},['status'])
    observation=obj({'tool':{'enum':[MOTION,QUERY]},'tool_call_id':{'type':'string','minLength':1,'maxLength':192},
        'app_call_digest':SHA,'result':result,'observed_at':{'type':'number','exclusiveMinimum':0}})
    return [
        descriptor(PREPARE,'Read one owned, already paid-approved Kling Motion Control preparation with native input hashes, exact connected-app schema and complete approved price bound. Releases no executable packet and calls no provider.',obj({'job_id':ID}),REQUIRED,read=True),
        descriptor(CLAIM,'Atomically hold one exact already approved Kling attempt in the app ledger and release a single assistant handoff to the connected official Kling MCP. The VPS does not invoke Kling. A replay never authorizes a second call; unknown exposure stays held.',obj({'job_id':ID,'expected_revision':REV,'prepared_digest':SHA,'request_id':ID}),REQUIRED,destructive=True,external=True),
        descriptor(RECORD,'Record a connected-app response as an explicitly unverified assistant observation. This does not create a verified provider receipt, change the core provider task ID, settle funds, accept QA or release output.',obj({'handoff_id':ID,'expected_revision':REV,'request_id':ID,'observation':observation}),REQUIRED,destructive=True),
        descriptor(STATUS,'Read the saved owned handoff and exposure hold. A known supervisor-observed ID may return a query_tasks packet for the assistant; this read performs no provider refresh.',obj({'handoff_id':ID}),REQUIRED,read=True)]


class HandoffCatalog:
    def __init__(self,base,service,*,approved_tools):
        require(isinstance(service,ConnectedKlingHandoff),'typed_connected_kling_service_required')
        self.base,self.service=base,service
        self.extra={r['name']:r for r in definitions() if r['name']in approved_tools}
        require(not set(self.extra)&set(base.rows),'connected_kling_tool_collision')
        self.rows={**base.rows,**self.extra}
        self.validators={n:Draft202012Validator(r['inputSchema']) for n,r in self.extra.items()}
    def __getattr__(self,name):return getattr(self.base,name)
    def _fresh(self,p,name):
        current,_,_=self.service._fresh(p)
        require(current.allowed_tools and name in current.allowed_tools,'connected_kling_tool_not_granted')
        return current
    def list(self,p):
        rows=self.base.list(p)
        for name,row in self.extra.items():
            if name in (p.allowed_tools or ()) and REQUIRED<=p.scopes:self._fresh(p,name);rows.append(deepcopy(row))
        return rows
    def call_result(self,p,name,args):
        if name not in self.extra:return self.base.call_result(p,name,args)
        try:
            require(isinstance(args,dict) and self.validators[name].is_valid(args),'invalid_arguments')
            p=self._fresh(p,name)
            fn={PREPARE:self.service.prepare,CLAIM:self.service.claim,RECORD:self.service.record_observation,STATUS:self.service.status}[name]
            result=fn(p,**args);bounded(result);self._fresh(p,name)
            body={'ok':True,'result':result}
            return {'isError':False,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
        except Exception as exc:
            body={'ok':False,'error':{'code':error(exc)['code']}}
            return {'isError':True,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
