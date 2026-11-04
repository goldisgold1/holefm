"""Retain and recheck original signed access without creating an ongoing grant.

Configuration, native readers and public verification keys are operator inputs.
No caller supplies an identity, client, scope mapping, path or tenant selector.
"""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import copy
from dataclasses import replace
from pathlib import Path
import re
import sqlite3
import time

import jwt

from hole_mcp.security import Authenticator, Fault, Principal
from production_approval_candidate.contracts import ClientGrant, SCOPES, ApprovalError
from production_approval_candidate.access import ExistingSessionAccess
from production_approval_candidate.contracts import token_hash
from production_gateway_candidate.gateway import VerifiedIdentity

EXTRA = frozenset({'production.read', 'production.bind', 'generation.read', 'generation.plan',
                   'generation.approve', 'generation.run', 'generation.qa'})


def fail(code='current_access_required', status=403):
    raise Fault(code, 'Current approved owner access is required', status)


class ExistingOwnerAccess:
    """One fixed main-owner profile over existing SSO, JWT and grant journal.

    Implements the approval component's SSO/client/request-context interfaces,
    native authority resolver and gateway verifier. The existing grant is never
    expanded. Eligibility from native Generate is intersected with explicit
    configured scopes, actual token scopes and that same grant's scopes.
    """
    def __init__(self, configuration, existing_sso, grant_database, native_sources, *,
                 approved_clients=(), enabled=False, clock=time.time):
        self.config = copy.deepcopy(configuration)
        self.sso, self.sources = existing_sso, native_sources
        self.database = Path(grant_database).absolute()
        self.clients = frozenset(approved_clients)
        self.enabled, self.clock = enabled, clock
        self._request = ContextVar('owner_original_request_' + str(id(self)), default=None)
        if type(enabled) is not bool or not self.clients or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}', x) for x in self.clients):
            fail('invalid_owner_access_configuration', 503)
        self.auth = Authenticator(self.config, grant_checker=self.active)

    @staticmethod
    def _safe(path):
        if any(p.is_symlink() for p in (path, *path.parents)):
            fail('grant_storage_unavailable', 503)
        try: actual = path.resolve(strict=True)
        except OSError: fail('grant_storage_unavailable', 503)
        if not actual.is_file(): fail('grant_storage_unavailable', 503)
        return actual

    def _profile(self, subject):
        if self.enabled is not True: fail('owner_access_disabled', 503)
        row = self.config.get('principals', {}).get(subject)
        if (not isinstance(row, dict) or not row.get('active') or row.get('tenant') != 'main' or
                row.get('owner') != 'Vincent' or row.get('role') != 'owner' or row.get('task_owner_id') != 'ceo' or
                row.get('allowed_tools') is None or not subject.startswith('main.')):
            fail()
        return row

    def current(self, subject, binding):
        """SSO-compatible eligibility, not a token or grant scope projection."""
        try:
            profile = self._profile(subject)
            live = self.sso.current(subject, binding)
            if (not live or live.get('subject') != subject or live.get('tenant') != 'main' or
                    live.get('owner') != 'Vincent' or live.get('session_expires_at', 0) <= self.clock()):
                return None
            configured = frozenset(profile.get('scopes', ()))
            scopes = frozenset(live['scopes']) & configured
            extra = configured & EXTRA
            if extra:
                p = Principal(subject, 'main', 'Vincent', configured, profile.get('self_account_id'),
                              tuple(profile.get('creator_ids', ())), bool(profile.get('marketing')), 'owner', 'ceo',
                              frozenset(profile['allowed_tools']))
                # Real NativeSources calls the fixed authenticated Node Generate
                # identity read. Missing/unavailable integration denies access.
                self.sources.generate_identity(p)
                scopes |= extra
            return {**live, 'scopes': sorted(scopes)}
        except Exception:
            return None

    def browser(self, cookie):
        if self.enabled is not True: return None
        result = self.sso.browser(cookie)
        if not result: return None
        identity, binding = result
        current = self.current(identity.get('subject'), binding)
        return (current, binding) if current else None

    def _rows(self, query, params):
        database = self._safe(self.database)
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True, timeout=1.5)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            return db.execute(query, params).fetchall()

    def _grant(self, row, *, claims=None, identity=None):
        if (not row or row['client_id'] not in self.clients or row['revoked'] or
                row['expires'] <= self.clock() or row['resource'] != self.config.get('audience')):
            fail()
        live = self.current(row['subject'], row['binding'])
        if not live or identity is not None and (identity.get('subject'), identity.get('tenant')) != (live['subject'], live['tenant']):
            fail()
        granted = frozenset(row['scope'].split())
        if not granted <= frozenset(live['scopes']): fail()
        scopes = granted
        if claims is not None:
            if (claims.get('sub'), claims.get('aud'), claims.get('tenant'), claims.get('owner')) != (row['subject'], row['resource'], 'main', 'Vincent'):
                fail()
            value = claims.get('scope')
            if not isinstance(value, str) or not frozenset(value.split()) <= granted: fail()
            scopes = frozenset(value.split())
        return ClientGrant('main', row['subject'], row['client_id'], row['binding'],
                           min(int(row['expires']), int(live['session_expires_at'])), scopes, row['id'],
                           actor=row['subject'])

    def active(self, claims):
        try:
            self._profile(claims.get('sub'))
            rows = self._rows('SELECT id,subject,binding,client_id,resource,scope,expires,revoked FROM grants WHERE id=? LIMIT 1',
                              (claims.get('grant_id', ''),))
            self._grant(rows[0] if rows else None, claims=claims)
            return True
        except Exception: return False

    def authenticate(self, authorization):
        """Validate original JWT and return an internal principal + exact grant."""
        if self.enabled is not True: fail('owner_access_disabled', 503)
        principal = self.auth.authenticate(authorization)
        self._profile(principal.subject)
        # Authenticate first. Decode again with signature/audience/issuer checks
        # solely to retain its exact signed grant ID, never unverified claims.
        try:
            token = authorization[7:]
            header = jwt.get_unverified_header(token)
            claims = jwt.decode(token, self.config['public_keys'][header['kid']], algorithms=['RS256'],
                                audience=self.config['audience'], issuer=self.config['issuer'], leeway=5,
                                options={'require': ['exp','iat','sub','iss','aud']})
            rows = self._rows('SELECT id,subject,binding,client_id,resource,scope,expires,revoked FROM grants WHERE id=? LIMIT 1',
                              (claims.get('grant_id', ''),))
            grant = self._grant(rows[0] if rows else None, claims=claims)
            if principal.scopes != grant.scopes: fail('original_scope_projection_mismatch')
            return principal, grant
        except Fault: raise
        except Exception: fail('invalid_token', 401)

    @contextmanager
    def bind(self, authorization):
        """HTTP middleware must keep this context around complete RPC dispatch."""
        principal, grant = self.authenticate(authorization)
        token = self._request.set((authorization, principal, grant))
        try: yield principal
        finally: self._request.reset(token)

    def for_principal(self, principal):
        current = self._request.get()
        if current is None: raise ApprovalError('original_request_context_required', 403)
        try:
            fresh, grant = self.authenticate(current[0])
            if ((principal.subject, principal.tenant) != (fresh.subject, fresh.tenant) or
                    not principal.scopes <= fresh.scopes or grant != current[2]):
                raise ValueError()
            return grant
        except Exception: raise ApprovalError('original_request_context_invalid', 403) from None

    def client_current(self, identity, binding, client_id, purpose):
        """ExistingSessionAccess clients.current; no browser owner/client selector."""
        try:
            if client_id not in self.clients or purpose not in SCOPES: raise ValueError()
            current = self._request.get()
            if current is not None:
                _, grant = self.authenticate(current[0])
                if (grant.subject, grant.session_binding, grant.client_id) != (identity['subject'], binding, client_id): raise ValueError()
                if not SCOPES[purpose] <= grant.scopes: raise ValueError()
                return grant
            rows = self._rows('SELECT id,subject,binding,client_id,resource,scope,expires,revoked FROM grants '
                              'WHERE subject=? AND binding=? AND client_id=? AND resource=? AND revoked=0 AND expires>? '
                              'ORDER BY expires DESC,id LIMIT 16',
                              (identity['subject'], binding, client_id, self.config['audience'], self.clock()))
            for row in rows:
                grant = self._grant(row, identity=identity)
                if SCOPES[purpose] <= grant.scopes: return grant
        except Exception: pass
        raise ApprovalError('current_approved_client_grant_required', 403)

    def resolve(self, incoming, required):
        grant = self.for_principal(incoming)
        profile = self._profile(grant.subject)
        if not frozenset(required) <= incoming.scopes & grant.scopes: fail('insufficient_scope')
        return Principal(grant.subject, 'main', 'Vincent', incoming.scopes & grant.scopes,
                         profile.get('self_account_id'), tuple(profile.get('creator_ids', ())),
                         bool(profile.get('marketing')), 'owner', 'ceo', frozenset(profile['allowed_tools']))

    def verify(self, incoming, tool_name):
        p = self.resolve(incoming, ())
        grant = self.for_principal(incoming)
        if tool_name not in p.allowed_tools: fail('tool_not_granted')
        return VerifiedIdentity(p.subject, p.tenant, p.owner, p.role, p.self_account_id, p.task_owner_id,
                                p.scopes, p.allowed_tools, frozenset({'generate'}), grant.client_id,
                                grant.actor or grant.subject, True)


class ExistingClients:
    def __init__(self, access): self.access = access
    def current(self, identity, binding, client_id, purpose):
        return self.access.client_current(identity, binding, client_id, purpose)


class GrantBoundSessionAccess(ExistingSessionAccess):
    """Bind browser receipts to the exact original grant as well as its session.

    The frozen generic Access stores a session_hash, not a grant reference.
    Domain-separating that hash with the verified immutable grant ID prevents
    another parallel grant from making a revoked original receipt current.
    No grant ID or raw native session is emitted to the browser/model.
    Multiple active grants may safely require preparing a new review with the
    browser's current newest eligible grant rather than matching an older one.
    """
    def _verified(self, identity, binding, grant, purpose):
        result = super()._verified(identity, binding, grant, purpose)
        return replace(result, session_hash=token_hash('original-grant-session.v1', binding+'\0'+grant.grant_reference))
