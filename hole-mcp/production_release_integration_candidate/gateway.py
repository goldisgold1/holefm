"""Thin public catalog: forwards originals over a fixed private namespace."""
from copy import deepcopy

from hole_mcp.write_transport import request_authorization
from .protocol import token_context,bounded,fail


class GatewayCatalog:
    def __init__(self,base,client,descriptors,guard,*,enabled=False):
        if type(enabled)is not bool or not callable(guard) or not isinstance(descriptors,list):raise ValueError('closed_production_gateway_required')
        self.base,self.client,self.guard,self.enabled=base,client,guard,enabled
        self.rows={row['name']:deepcopy(row) for row in descriptors}
        if len(self.rows)!=len(descriptors) or set(self.rows)&set(getattr(base,'tools',{})):raise ValueError('production_name_collision')
        self.tools={**getattr(base,'tools',{}),**self.rows}

    def __getattr__(self,name):return getattr(self.base,name)

    def list(self,p):
        current=self.base.list(p)
        if not self.enabled:return current
        if not any(name in (p.allowed_tools or ()) and set(row['securitySchemes'][0]['scopes'])<=p.scopes for name,row in self.rows.items()):return current
        self.guard()
        actual=self.client.call('list',token_context(request_authorization.get(),'__list__',p),'list',{})
        if not isinstance(actual,list) or len(actual)>128:fail('production_catalog_invalid',503)
        for row in actual:
            if not isinstance(row,dict) or row.get('name') not in self.rows or row!=self.rows[row['name']]:fail('production_catalog_changed',503)
        if {r['name'] for r in current}&{r['name'] for r in actual}:fail('production_name_collision',503)
        return current+actual

    def call_result(self,p,name,args):
        if name not in self.rows or not self.enabled:return self.base.call_result(p,name,args)
        self.guard();bounded(args)
        value=self.client.call('tool',token_context(request_authorization.get(),name,p),name,args)
        if not isinstance(value,dict) or type(value.get('isError'))is not bool:fail('production_tool_response_invalid',503)
        self.guard();return value

    def call(self,p,name,args):
        if name not in self.rows or not self.enabled:return self.base.call(p,name,args)
        result=self.call_result(p,name,args)
        if result['isError']:fail(result.get('structuredContent',{}).get('error',{}).get('code','production_operation_unavailable'),403)
        return result['structuredContent']
