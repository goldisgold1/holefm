"""R5 actual-sender endpoints with a closed Company original-request protocol."""
from copy import deepcopy
from .protocol import NS, AUTH_OPS, bound, envelope, closed, same, result, fail, principal_from_wire

class AuthorizerClient:
    def __init__(self,endpoint):self.endpoint=endpoint
    def call(self,op,args=None):
        if op not in AUTH_OPS:fail('private_protocol_invalid',400)
        e=bound()
        row=self.endpoint.request({'bridge':NS,'kind':'authority','envelope':e,'op':op,'arguments':{} if args is None else args},deadline=e['deadline'])
        value=result(row,e['call_id']);closed(value,{'principal','identity','data'})
        same(e['identity'],value['identity']);principal_from_wire(value['principal'])
        return value

class RemoteAccess:
    def __init__(self,client,resource):self.client,self.config=client,{'audience':resource}
    def admit(self):
        value=self.client.call('admit');same(bound()['identity'],value['identity'])
        return principal_from_wire(value['principal']),value['identity']
    def current(self,p):
        actual,identity=self.admit()
        if actual!=p:fail('identity_binding_mismatch')
        return identity
    def principal_for(self,identity):
        p,actual=self.admit();same(identity,actual);return p
    def eligible_scopes(self,p):
        value=self.client.call('eligible')
        if principal_from_wire(value['principal'])!=p:fail('identity_binding_mismatch')
        return frozenset(value['data'])

class RemoteSources:
    def __init__(self,access):self.access=access
    def _call(self,p,op,args=None):
        # Every fixed operation performs fresh original-token, native actor,
        # scope and grant checks at the authorizer. Its own authority proof
        # binds this response to p; a separate pre-admission is redundant.
        value=self.access.client.call(op,args)
        if principal_from_wire(value['principal'])!=p:fail('identity_binding_mismatch')
        return value['data']
    def current_actor(self,p):return self._call(p,'current_actor')
    def packet(self,p,task_id):
        value=self._call(p,'source',{'task_id':task_id})
        closed(value,{'packet','team','source'});return value['packet'],value['team'],value['source']
    def native_team(self,p):return self._call(p,'native_team')
    def team(self,p):return self._call(p,'team')

class CompanyRelay:
    """Exactly one fixed invoke/result. Any callback frame is rejected."""
    def __init__(self,endpoint,guard):self.endpoint,self.guard=endpoint,guard
    def invoke(self,e):
        envelope(e);self.guard()
        row=self.endpoint.request({'bridge':NS,'kind':'invoke','envelope':deepcopy(e)},deadline=e['deadline'])
        self.guard();return result(row,e['call_id'])
