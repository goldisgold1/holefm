"""Intercept the existing review prepare tool, retaining its exact descriptor."""
from copy import deepcopy
import re

from jsonschema import Draft202012Validator
from hole_mcp.write_transport import request_authorization
from hole_mcp.security import Fault
from generation_candidate.batch_mcp.engine import utc
from production_workflow_gateway_candidate.catalog import WorkflowCatalog
from production_wan_apps_handoff_candidate.contracts import require, canonical
from .review import PURPOSES

NAME='generation_workflow_review_prepare'


class C5InputCatalog:
    def __init__(self,prior,scope,reviews,access,*,check_sources,enabled=False):
        self.base,self.scope,self.reviews,self.access=prior,scope,reviews,access
        self.guard,self.enabled=check_sources,enabled
        self.rows=deepcopy(prior.rows)
        require(NAME in self.rows,'existing_workflow_review_tool_required')
        self.row=deepcopy(self.rows[NAME]);self.validator=Draft202012Validator(self.row['inputSchema'])
        self.maximum=getattr(prior,'maximum',240000)

    @property
    def instructions(self):return self.base.instructions
    def list(self,p):return self.base.list(p)

    def call_result(self,principal,name,args):
        selected=(name==NAME and type(args) is dict and type(args.get('purpose')) is str and args.get('purpose') in PURPOSES and
            type(args.get('target')) is dict and set(args['target'])=={'native_plan_id'} and
            type(args['target']['native_plan_id']) is str and
            args['target']['native_plan_id'] in self.scope.plan_ids)
        if self.enabled is not True or not selected:return self.base.call_result(principal,name,args)
        try:
            require(len(canonical(args).encode())<=190000 and self.validator.is_valid(args),'invalid_parameters')
            self.guard()
            with self.access.bind(request_authorization.get()) as incoming:
                WorkflowCatalog._identity(principal,incoming)
                p=self.access.resolve(incoming,set(self.row['securitySchemes'][0]['scopes']))
                require(p.allowed_tools and NAME in p.allowed_tools,'tool_not_granted')
                require((p.tenant,p.owner,p.role,p.task_owner_id)==('main','Vincent','owner','ceo'),'fixed_production_owner_required')
                result=self.reviews.prepare(p,**args)
                self.guard();self.access.for_principal(p)
            body={'ok':True,'result':{**result,'review_url':'https://ai.holeacquisition.com/production/review/'+result['review_id'],
                'human_decision_required':True},'server_time':utc()}
            require(len(canonical(body).encode())<=self.maximum,'result_too_large')
            return {'isError':False,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
        except Exception as error:
            code=getattr(error,'code',None)
            if not isinstance(code,str) or not re.fullmatch('[a-z_]{1,96}',code):code='current_c5_input_review_unavailable'
            body={'ok':False,'error':{'code':code},'server_time':utc()}
            result={'isError':True,'structuredContent':body,'content':[{'type':'text','text':canonical(body)}]}
            if code in {'insufficient_scope','workflow_qa_scope_required'}:
                result['_meta']={'mcp/www_authenticate':['Bearer error="insufficient_scope", scope="'+' '.join(self.row['securitySchemes'][0]['scopes'])+'", resource_metadata="https://ai.holeacquisition.com/.well-known/oauth-protected-resource/mcp"']}
            return result

    def call(self,p,name,args):
        result=self.call_result(p,name,args)
        if result.get('isError'):raise Fault(result['structuredContent']['error']['code'],'This workflow operation is unavailable',403)
        return result['structuredContent']
