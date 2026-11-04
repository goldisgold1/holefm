"""Original signed request → existing grant/client → fixed native identity."""
from contextlib import closing
from pathlib import Path
import sqlite3,time

import jwt
from hole_mcp.security import Authenticator,Fault
from hole_mcp.grant_reader import GrantReader
from hole_mcp.write_transport import request_authorization


class TaskAccess:
    def __init__(self,configuration,existing_sso,grant_database,*,approved_clients,
                 approved_redirects=('https://chatgpt.com/connector_platform_oauth_redirect',),enabled=False):
        self.config,self.sso,self.path=configuration,existing_sso,Path(grant_database).absolute()
        self.clients=frozenset(approved_clients);self.redirects=frozenset(approved_redirects);self.enabled=enabled
        if type(enabled) is not bool or not self.clients or not self.redirects:raise ValueError('Explicit approved existing clients and redirects required')
        # Read-only reader and existing native SSO only; no broker constructor,
        # signing key, refresh token, device/session or credential creation.
        self.reader=GrantReader(self.path,existing_sso)
        self.auth=Authenticator(configuration,self._active)
    def _grant(self,claims):
        if any(p.is_symlink() for p in (self.path,*self.path.parents)):raise ValueError('Unsafe grant storage')
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=1.5)) as db:
            db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON')
            row=db.execute('SELECT id,subject,binding,client_id,redirect_uri,resource,scope,expires,revoked FROM grants WHERE id=? LIMIT 1',(claims.get('grant_id',''),)).fetchone()
        if (not row or row['revoked'] or row['expires']<=time.time() or row['client_id'] not in self.clients or
                row['redirect_uri'] not in self.redirects or row['subject']!=claims.get('sub') or
                row['resource']!=self.config.get('audience')):raise ValueError('Inactive original grant')
        return row
    def _active(self,claims):
        if self.enabled is not True:return False
        try:return self.reader.active(claims) and bool(self._grant(claims))
        except Exception:return False
    def current(self,incoming):
        if self.enabled is not True:raise Fault('activation_required','Task bridge request access is disabled',403)
        authorization=request_authorization.get()
        p=self.auth.authenticate(authorization)
        if p!=incoming or p.allowed_tools is None:raise Fault('identity_binding_mismatch','Original request identity changed',403)
        if (p.tenant!='main' or {'Vincent':('owner','ceo'),'Eleanor':('member','coo')}.get(p.owner)!=(p.role,p.task_owner_id)):
            raise Fault('native_owner_binding_required','The approved native owner binding is required',403)
        try:
            header=jwt.get_unverified_header(authorization[7:])
            claims=jwt.decode(authorization[7:],self.config['public_keys'][header['kid']],algorithms=['RS256'],
                audience=self.config['audience'],issuer=self.config['issuer'],leeway=5,
                options={'require':['sub','exp','iat','aud','iss']})
            grant=self._grant(claims)
        except Exception:raise Fault('invalid_token','The original signed request is no longer current',401) from None
        return {'tenant':p.tenant,'subject':p.subject,'user_id':p.subject[5:],'account_id':p.self_account_id,
                'scopes':sorted(p.scopes),'client_id':grant['client_id'],'grant_id':grant['id'],'active':True}

    def principal_for(self,identity):
        """Reauthenticate the retained original HTTP request for a private callback.

        Wire identities never authorize themselves. This resource server keeps
        the bearer; Node receives only this public verified identity projection.
        """
        p=self.auth.authenticate(request_authorization.get())
        if self.current(p)!=identity:raise Fault('identity_binding_mismatch','The original task authority changed',403)
        return p

    def eligible_scopes(self,p):
        """Reviewed current profile/native rights for consent metadata only.

        The returned set never replaces p.scopes and never creates a grant.
        """
        identity=self.current(p)
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=1.5)) as db:
            db.row_factory=sqlite3.Row
            grant=db.execute('SELECT subject,binding,client_id,expires,revoked FROM grants WHERE id=?',(identity['grant_id'],)).fetchone()
        if not grant or grant['revoked'] or grant['expires']<=time.time() or grant['client_id']!=identity['client_id'] or grant['subject']!=p.subject:
            raise Fault('invalid_token','The original grant/client is no longer active',401)
        live=self.sso.current(p.subject,grant['binding'])
        if not live or live.get('subject')!=p.subject:raise Fault('invalid_token','The current native login is unavailable',401)
        return frozenset(live['scopes']) & frozenset(self.config['principals'][p.subject]['scopes'])
