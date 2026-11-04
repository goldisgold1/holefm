"""Fixed existing authorizer role: signed original/native browser proof only."""
from contextlib import contextmanager

from production_workflow_gateway_candidate.access import WorkflowBrowserAccess
from production_workflow_gateway_candidate.native_identity import NativeGenerateIdentity
from .protocol import NS,envelope,closed,principal,principal_wire,grant_wire,identity_matches,fail


class ScopedWorkflowAccess(WorkflowBrowserAccess):
    """Intersect frozen grant/browser checks with the broker enrollment ceiling.

    Frozen WorkflowAccess.current can independently add configured Generate
    eligibility. Capping it here prevents reintroducing a scope removed from
    the reviewed mapping while an older signed JWT is still alive.
    """
    def _profile(self,subject):
        row=super()._profile(subject)
        from .sso import ScopedGenerateSSO
        if isinstance(self.sso,ScopedGenerateSSO):
            approved=self.sso.profiles.get(subject)
            if approved is None:fail('production_profile_not_enrolled',403)
            row={**row,'allowed_tools':sorted(set(row['allowed_tools'])&set(approved['tools']))}
        return row

    def current(self,subject,binding):
        current=super().current(subject,binding)
        from .sso import ScopedGenerateSSO
        if current is not None and isinstance(self.sso,ScopedGenerateSSO):
            live=self.sso.current(subject,binding)
            if live is None:return None
            current={**current,'scopes':sorted(set(current['scopes'])&set(live['scopes']))}
        return current


class AuthorizerDispatch:
    namespace=NS
    role='authorize'
    def __init__(self,base,access,guard,*,enabled=False):
        if type(enabled)is not bool or not isinstance(access,WorkflowBrowserAccess) or not callable(guard):raise ValueError('existing_workflow_authorizer_required')
        self.base,self.access,self.guard,self.enabled=base,access,guard,enabled
        self.authorize_uids,self.delegate_uids=base.authorize_uids,base.delegate_uids
        self.allowed_uids=self.authorize_uids
        if self.delegate_uids or not self.allowed_uids:raise ValueError('unchanged_authorizer_uid_policy_required')

    def dispatch(self,row,peer):
        if peer not in self.allowed_uids:fail('forbidden',403)
        self.guard();row=envelope(row)
        if not self.enabled:fail('activation_required',503)
        if row['kind']!='authority' or row['operation']!='current' or row['arguments']!={}:fail()
        context=row['context'];a=self.access
        if context['mode']=='token':
            with a.bind(context['authorization']) as p:
                if context['expected'] is not None:
                    # 2026-10-18: an owner-approved extra OAuth client (azp) narrows the gateway principal's tools.
                    expected=principal(context['expected']);identity_matches(expected,p,narrow_tools=True)
                    if expected.allowed_tools!=p.allowed_tools:
                        import dataclasses;p=dataclasses.replace(p,allowed_tools=p.allowed_tools&expected.allowed_tools)
                # Strictly authenticate the full gateway principal first, then
                # project only the reviewed per-profile production tool ceiling.
                p=a.resolve(p,set())
                if context['name']!='__list__' and (not p.allowed_tools or context['name'] not in p.allowed_tools):fail('tool_not_granted',403)
                g=a.for_principal(p)
                identity=a.current(g.subject,g.session_binding)
                user=a.sources.generate_identity(p)
        else:
            with a.bind_browser(context['cookie'],context['client'],context['session_hash'],context['purpose']):
                g=a._browser_current()
                profile=a._profile(g.subject)
                p=a._make_principal(g.subject,profile,g.scopes)
                identity=a.current(g.subject,g.session_binding)
                user=a.sources.generate_identity(p)
        self.guard()
        return {'principal':principal_wire(p),'grant':grant_wire(g),'identity':identity,'user':user}


def build_authorizer(base,configuration,sso,grant_database,*,approved_clients,guard,enabled=False):
    if type(enabled)is not bool:raise ValueError('explicit_production_flag_required')
    if not enabled:return base
    guard()
    identity=NativeGenerateIdentity(sso,check_sources=guard)
    access=ScopedWorkflowAccess(configuration,sso,grant_database,identity,approved_clients=approved_clients,enabled=True)
    return AuthorizerDispatch(base,access,guard,enabled=True)
