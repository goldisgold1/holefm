"""Native public proof from Root WorkflowAccess; original bearer stays there."""
import hashlib
from .port import fail

class NativeRequestProof:
    def __init__(self,access,*,principal,native_public_user,tools,check_sources):
        if not all(callable(x)for x in (principal,native_public_user,check_sources)):raise ValueError('Request-bound native proof callbacks required')
        self.access,self.principal,self.user,self.tools,self.check=access,principal,native_public_user,tools,check_sources
    def proof(self,name):
        try:return self._proof(name)
        except Exception as e:
            code=getattr(e,'code','current_request_rejected');status=getattr(e,'status',403)
            fail(code if isinstance(code,str)else'current_request_rejected',status if type(status)is int and 400<=status<=599 else 403)
    def _proof(self,name):
        self.check()
        if name not in self.tools:fail('unknown_tool',404)
        original=self.principal()
        if not original.allowed_tools or name not in original.allowed_tools:fail('tool_not_granted')
        p=self.access.resolve(original,{self.tools[name]['scope']});grant=self.access.for_principal(p)
        user=self.user(p)
        if not isinstance(user,dict)or user.get('id')!=p.subject[len(p.tenant)+1:]:fail('native_owner_binding_required')
        allowed={'id','username','name','role','modes','title','teamRole','permissions','accountIds'}
        if set(user)-allowed:fail('native_public_user_required',503)
        return {'active':True,'tenant':p.tenant,'subject':p.subject,'user_id':user['id'],'client_id':grant.client_id,'grant_id':grant.grant_reference,
                'session_hash':hashlib.sha256(('vault-original-grant-session.v1\0'+grant.grant_reference+'\0'+grant.session_binding).encode()).hexdigest(),
                'scopes':sorted(p.scopes),'allowed_tools':sorted(p.allowed_tools),'user':user}
    def identity(self,name):return {k:v for k,v in self.proof(name).items()if k in {'tenant','subject','user_id','client_id','grant_id','session_hash'}}
    def __call__(self,identity,name):
        proof=self.proof(name)
        for key in ('tenant','subject','user_id','client_id','grant_id','session_hash'):
            if proof[key]!=identity.get(key):fail('identity_binding_mismatch')
        return proof
