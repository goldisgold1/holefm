"""Reviewed native Generate eligibility, never grant creation or expansion."""
from hole_mcp.oauth import ExistingSSO
from hole_mcp.security import Principal
from production_workflow_gateway_candidate.native_identity import NativeGenerateIdentity

OWNER=frozenset({'production.read','production.bind','generation.read','generation.plan','generation.approve','generation.run','generation.qa','generation.vault.read','generation.vault.write','generation.vault.delete'})
MEMBER=frozenset({'generation.vault.read','generation.vault.write','generation.vault.delete'})


class ScopedGenerateSSO(ExistingSSO):
    def __init__(self,base,profiles,guard):
        if not isinstance(base,ExistingSSO) or isinstance(base,ScopedGenerateSSO) or not callable(guard):raise ValueError('original_existing_sso_required')
        self.base,self.profiles,self.guard=base,profiles,guard
        self.principals,self.paths=base.principals,base.paths
        self.native=NativeGenerateIdentity(base,check_sources=guard)

    def _read(self,tenant,kind,key):return self.base._read(tenant,kind,key)

    def current(self,subject,binding):
        self.guard();current=self.base.current(subject,binding)
        approved=self.profiles.get(subject)
        if current is None or approved is None:return current
        row=self.principals.get(subject,{})
        if (current.get('tenant')!='main' or row.get('tenant')!='main'
            or (row.get('owner'),row.get('role'),row.get('task_owner_id'))!=tuple(approved['profile'])
            or not isinstance(row.get('allowed_tools'),list) or not set(approved['tools'])<=set(row['allowed_tools'])):return current
        extras=set(approved['scopes'])&set(row.get('scopes',[]))
        if not extras:return current
        p=Principal(subject,'main',row['owner'],frozenset(extras),row.get('self_account_id'),tuple(row.get('creator_ids',())),bool(row.get('marketing')),row['role'],row['task_owner_id'],frozenset(approved['tools']))
        try:self.native.generate_identity(p)
        except Exception:return current
        self.guard()
        return {**current,'scopes':sorted(set(current['scopes'])|extras)}


def prepare_auth(existing_sso,configuration,*,check_sources,descriptor_names,enabled=False):
    """Wrap existing broker SSO in place only after exact configured consent.

    This function does not modify config, client metadata, grants or credentials.
    The same returned wrapper must be used by gateway broker and authorize
    verifier. Its base remains the original SSO, avoiding eligibility recursion.
    """
    if type(enabled)is not bool:raise ValueError('explicit_generate_eligibility_flag_required')
    if not enabled:return existing_sso
    if not isinstance(configuration,dict) or set(configuration)!={'profiles'} or not isinstance(configuration['profiles'],dict) or not 1<=len(configuration['profiles'])<=2:raise ValueError('closed_generate_profile_mapping_required')
    names=frozenset(descriptor_names)
    if not names or any(not isinstance(name,str) or not name.startswith(('generation_','local_rv_')) for name in names):raise ValueError('exact_reviewed_production_names_required')
    profiles={}
    seen=set()
    for subject,proposal in configuration['profiles'].items():
        row=existing_sso.principals.get(subject,{})
        if not isinstance(proposal,dict) or set(proposal)!={'profile','scopes','tools'}:raise ValueError('closed_generate_profile_mapping_required')
        # Owner 2026-10-18: WAN tools are described only while a C5 plan exists; ignore listed tools that are
        # not currently described instead of refusing startup.
        if isinstance(proposal.get('tools'),list):proposal={**proposal,'tools':[t for t in proposal['tools'] if t in names]}
        profile=tuple(proposal['profile']) if isinstance(proposal['profile'],list) else ()
        ceiling=OWNER if profile==('Vincent','owner','ceo') else MEMBER if profile==('Eleanor','member','coo') else None
        if (ceiling is None or profile in seen or not subject.startswith('main.') or row.get('tenant')!='main'
            or (row.get('owner'),row.get('role'),row.get('task_owner_id'))!=profile):raise ValueError('fixed_native_generate_profile_required')
        if (not isinstance(proposal['scopes'],list) or not proposal['scopes'] or len(set(proposal['scopes']))!=len(proposal['scopes']) or not set(proposal['scopes'])<=ceiling
            or not set(proposal['scopes'])<=set(row.get('scopes',[])) or not isinstance(proposal['tools'],list) or not proposal['tools']
            or len(set(proposal['tools']))!=len(proposal['tools']) or not set(proposal['tools'])<=names or not set(proposal['tools'])<=set(row.get('allowed_tools',[]))
            or ceiling==MEMBER and any(not name.startswith('generation_vault_') for name in proposal['tools'])):raise ValueError('exact_existing_generate_scope_and_tool_ceilings_required')
        seen.add(profile);profiles[subject]={'profile':list(profile),'scopes':list(proposal['scopes']),'tools':list(proposal['tools'])}
    check_sources()
    return ScopedGenerateSSO(existing_sso,profiles,check_sources)
