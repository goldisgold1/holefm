"""Read-only adapter around existing native SSO and approved-client interfaces."""
import time

from .contracts import Access, ApprovalError, ClientGrant, SCOPES, identifier, sha, token_hash


class ExistingSessionAccess:
    def __init__(self, existing_sso=None, clients=None, request_context=None, *, clock=time.time):
        self.sso, self.clients, self.request_context, self.clock = existing_sso, clients, request_context, clock

    def _verified(self, identity, binding, grant, purpose):
        now = self.clock()
        if (purpose not in SCOPES or not isinstance(identity, dict) or not isinstance(grant, ClientGrant) or grant.active is not True or
                grant.subject != identity.get("subject") or grant.tenant != identity.get("tenant") or grant.session_binding != binding or
                identity.get("owner") not in {"Vincent", "Eleanor"} or grant.tenant != "main"):
            raise ApprovalError("current_access_required", 403)
        sha(binding); identifier(grant.client_id); identifier(grant.grant_reference)
        if type(grant.expires_at) is not int or grant.expires_at <= now: raise ApprovalError("current_access_required", 403)
        expiry = identity.get("session_expires_at")
        if type(expiry) not in (int, float) or not now < expiry: raise ApprovalError("current_access_required", 403)
        try: scopes = frozenset(identity["scopes"]) & grant.scopes
        except (TypeError, KeyError): raise ApprovalError("current_access_required", 403) from None
        if not SCOPES[purpose] <= scopes: raise ApprovalError("current_scope_mapping_required", 403)
        return Access(grant.tenant, grant.subject, identity["owner"], grant.client_id,
                      token_hash("native-session-binding.v1", binding), min(int(expiry), grant.expires_at), scopes, grant.actor)

    def for_principal(self, principal, purpose):
        if self.sso is None or self.clients is None or self.request_context is None:
            raise ApprovalError("current_session_client_adapter_missing", 503)
        try:
            if purpose not in SCOPES or not SCOPES[purpose] <= principal.scopes:
                raise ApprovalError("current_scope_mapping_required", 403)
            original = self.request_context.for_principal(principal)
            if (not isinstance(original, ClientGrant) or original.tenant != principal.tenant or original.subject != principal.subject):
                raise ApprovalError("request_client_context_mismatch", 403)
            identity = self.sso.current(original.subject, original.session_binding)
            grant = self.clients.current(identity, original.session_binding, original.client_id, purpose)
            if not isinstance(grant, ClientGrant) or grant.client_id != original.client_id or grant.grant_reference != original.grant_reference:
                raise ApprovalError("request_client_context_mismatch", 403)
            access = self._verified(identity, original.session_binding, grant, purpose)
            if not SCOPES[purpose] <= original.scopes:
                raise ApprovalError("current_scope_mapping_required", 403)
            if access.tenant != principal.tenant or access.subject != principal.subject: raise ApprovalError("request_client_context_mismatch", 403)
            return access
        except ApprovalError: raise
        except Exception: raise ApprovalError("current_access_unavailable", 503) from None

    def for_browser(self, cookie_header, client_id, purpose):
        if self.sso is None or self.clients is None: raise ApprovalError("current_session_client_adapter_missing", 503)
        if not isinstance(cookie_header, str) or not 0 < len(cookie_header) <= 8192: raise ApprovalError("existing_login_required", 401)
        try:
            browser = self.sso.browser(cookie_header)
            if not browser: raise ApprovalError("existing_login_required", 401)
            identity, binding = browser
            grant = self.clients.current(identity, binding, client_id, purpose)
            if not isinstance(grant, ClientGrant) or grant.client_id != client_id: raise ApprovalError("current_access_required", 403)
            return self._verified(identity, binding, grant, purpose)
        except ApprovalError: raise
        except Exception: raise ApprovalError("current_access_unavailable", 503) from None
