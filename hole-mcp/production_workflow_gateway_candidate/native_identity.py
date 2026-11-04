"""Existing native Generate identity for own Vault scopes, without production scope.

The old production context identity reader itself requires production.read.
That cannot be used to decide whether Eleanor is eligible for own Vault-only
scopes. Reuse the actual existing read-only SSO user record and native mode
predicate here; every actual Vault child independently enforces native policy.
"""
from copy import deepcopy
import re

from hole_mcp.oauth import ExistingSSO
from hole_mcp.security import Fault
from .storage import existing_file

PUBLIC=frozenset({'id','username','name','role','modes','title','teamRole','permissions','accountIds'})
PROFILES={('Vincent','owner','ceo'),('Eleanor','member','coo')}
ELIGIBLE={'production.read','generation.vault.read','generation.vault.write','generation.vault.delete'}


class NativeGenerateIdentity:
    def __init__(self,sso,*,check_sources):
        if not isinstance(sso,ExistingSSO) or not callable(check_sources):raise ValueError('actual_existing_native_sso_required')
        self.sso,self.check=sso,check_sources

    def generate_identity(self,p):
        def deny():raise Fault('native_generate_unavailable','Current native Generate access is required',403)
        self.check()
        if (p.tenant!='main' or not isinstance(p.subject,str) or not re.fullmatch(r'main\.[A-Za-z0-9_.:-]{1,96}',p.subject) or
                (p.owner,p.role,p.task_owner_id) not in PROFILES or not ELIGIBLE.intersection(p.scopes)):deny()
        database=self.sso.paths.get('main')
        if database is None:deny()
        existing_file(database)
        user=self.sso._read('main','user',p.subject[5:])
        if (not isinstance(user,dict) or user.get('id')!=p.subject[5:] or user.get('role')!=p.role or
                user.get('disabled') or user.get('removed')):deny()
        modes=user.get('modes',[])
        if p.role!='owner' and (not isinstance(modes,list) or 'generate' not in modes):deny()
        self.check()
        return {key:deepcopy(value) for key,value in user.items() if key in PUBLIC}
