"""Native SSO/grants stay in authorize; owner worker holds only request context."""
from contextlib import contextmanager
from contextvars import ContextVar
import copy

from hole_mcp.write_transport import request_authorization
from production_workflow_gateway_candidate.access import WorkflowBrowserAccess
from production_workflow_gateway_candidate.native_identity import NativeGenerateIdentity
from production_approval_candidate.contracts import ApprovalError,SCOPES
from .protocol import principal,grant,principal_wire,identity_matches,token_context,browser_context,closed,fail


class RemoteWorkflowAccess(WorkflowBrowserAccess):
    """Implements the actual frozen interface without a local grant DB/key path.

    The injected client can reach only the fixed authorize namespace. Nothing
    from a tool body can establish a principal, grant or native user proof.
    """
    def __init__(self,client,*,audience,native_database=None,principals=None,enabled=False):
        if type(enabled)is not bool or not callable(getattr(client,'authority',None)) or not isinstance(audience,str):raise ValueError('fixed_remote_workflow_authority_required')
        self.client,self.config,self.enabled=client,{'audience':audience},enabled
        if principals is not None:
            fields={'tenant','owner','role','task_owner_id','self_account_id','creator_ids','marketing','active','scopes','allowed_tools'}
            projection={}
            for subject,row in principals.items():
                profile=(row.get('owner'),row.get('role'),row.get('task_owner_id'))
                if row.get('tenant')!='main' or profile not in {('Vincent','owner','ceo'),('Eleanor','member','coo')}:continue
                if not isinstance(subject,str) or not subject.startswith('main.'):raise ValueError('fixed_remote_principal_projection_required')
                projection[subject]={k:copy.deepcopy(v) for k,v in row.items() if k in fields}
            if not 1<=len(projection)<=2:raise ValueError('fixed_remote_principal_projection_required')
            self.config['principals']=projection
        self._request=ContextVar('production_original_'+str(id(self)),default=None)
        self._browser_request=ContextVar('production_browser_'+str(id(self)),default=None)
        self.sources=RemoteNativeIdentity(self)
        self.sso=self
        from pathlib import Path
        self.paths={} if native_database is None else {'main':Path(native_database).absolute()}

    def _fresh(self):
        context=self._request.get() or self._browser_request.get()
        if not self.enabled or context is None:raise ApprovalError('original_request_context_required',403)
        try:row=self.client.authority(copy.deepcopy(context))
        except Exception as exc:
            if context['mode']=='browser':
                status=503 if getattr(exc,'status',503)==503 else 403
                raise ApprovalError('current_browser_authority_required',status) from None
            raise
        closed(row,{'principal','grant','identity','user'})
        p,g=principal(row['principal']),grant(row['grant'])
        if (p.tenant,p.subject,p.scopes)!=(g.tenant,g.subject,g.scopes):fail('production_authority_invalid',503)
        if context['mode']=='token' and context['expected'] is not None:
            expected=principal(context['expected']);identity_matches(expected,p,narrow_tools=True)
            if expected.allowed_tools!=p.allowed_tools:
                import dataclasses;p=dataclasses.replace(p,allowed_tools=p.allowed_tools&expected.allowed_tools)   # effective = intersection
        return p,g,row['identity'],row['user']

    @contextmanager
    def original(self,context):
        if self._request.get() is not None or self._browser_request.get() is not None:raise ApprovalError('ambiguous_original_request_context',403)
        marker=self._request.set(copy.deepcopy(context))
        token=request_authorization.set(context['authorization'])
        try:
            p,_,_,_=self._fresh();yield p
            self._fresh()
        finally:
            request_authorization.reset(token);self._request.reset(marker)

    @contextmanager
    def bind(self,authorization):
        context=self._request.get()
        if context is None:raise ApprovalError('private_original_request_binding_required',403)
        if context['authorization']!=authorization:raise ApprovalError('original_request_identity_changed',403)
        p,_,_,_=self._fresh();yield p
        self._fresh()

    def authenticate(self,authorization):
        context=self._request.get()
        if context is None or context['authorization']!=authorization:raise ApprovalError('private_original_request_binding_required',403)
        p,g,_,_=self._fresh();return p,g

    def for_principal(self,incoming):
        p,g,_,_=self._fresh()
        if (incoming.tenant,incoming.subject)!=(p.tenant,p.subject) or not incoming.scopes<=p.scopes:raise ApprovalError('original_request_context_invalid',403)
        for field in ('owner','role','task_owner_id'):
            if hasattr(incoming,field) and getattr(incoming,field)!=getattr(p,field):raise ApprovalError('original_request_identity_changed',403)
        return g

    def resolve(self,incoming,required):
        self.for_principal(incoming);p,_,_,_=self._fresh()
        if not frozenset(required)<=incoming.scopes&p.scopes:raise ApprovalError('insufficient_scope',403)
        return p

    def current(self,subject,binding):
        p,g,identity,_=self._fresh()
        if (subject,binding)!=(p.subject,g.session_binding):return None
        return copy.deepcopy(identity)

    def browser(self,cookie):
        context=self._browser_request.get()
        if context is None or context['cookie']!=cookie:return None
        _,g,identity,_=self._fresh();return copy.deepcopy(identity),g.session_binding

    def client_current(self,identity,binding,client_id,purpose):
        _,g,current,_=self._fresh()
        if (identity.get('subject'),identity.get('tenant'),binding,client_id)!=(current['subject'],current['tenant'],g.session_binding,g.client_id):raise ApprovalError('original_browser_client_mismatch',403)
        if purpose not in SCOPES or not SCOPES[purpose]<=g.scopes:raise ApprovalError('original_review_scope_required',403)
        return g

    @contextmanager
    def bind_browser(self,cookie,fixed_pending_client,fixed_pending_session_hash,verification_purpose='bind_task_plan'):
        if self._request.get() is not None or self._browser_request.get() is not None:raise ApprovalError('ambiguous_browser_request_context',403)
        context=browser_context(cookie,fixed_pending_client,fixed_pending_session_hash,verification_purpose)
        marker=self._browser_request.set(context)
        try:self._fresh();yield;self._fresh()
        finally:self._browser_request.reset(marker)

    def upload_proof(self,native_user_id):
        context=self._request.get()
        if context is None:raise ApprovalError('original_bearer_upload_context_required',403)
        p,g,_,_=self._fresh()
        self.resolve(p,{'production.read','generation.plan','marketing.read'})
        if p.subject!='main.'+native_user_id:raise ApprovalError('native_upload_owner_mismatch',403)
        return self._upload_material(p,g)


class RemoteNativeIdentity(NativeGenerateIdentity):
    def __init__(self,access):self.access,self.sso=access,access
    def generate_identity(self,p):
        self.access.for_principal(p)
        current,_,_,user=self.access._fresh()
        if (p.tenant,p.subject)!=(current.tenant,current.subject):raise ApprovalError('native_generate_unavailable',403)
        return copy.deepcopy(user)
