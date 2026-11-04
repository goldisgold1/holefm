"""Two fixed native Vault identities; no grant creation or scope widening.

The production executor remains Vincent/ceo. Eleanor can operate only her own
Vault when her existing configuration, signed grant, native Generate mode and
tool allowlist all authorize that operation. Provider keys are not read here.
"""
from hole_mcp.security import Principal
from production_access_candidate.access import ExistingOwnerAccess, EXTRA, fail
from production_approval_candidate.contracts import ClientGrant
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess

VAULT = frozenset({'generation.vault.read', 'generation.vault.write', 'generation.vault.delete'})
PROFILES = frozenset({('Vincent', 'owner', 'ceo'), ('Eleanor', 'member', 'coo')})


class WorkflowAccess(ExistingOwnerAccess):
    def _profile(self, subject):
        if self.enabled is not True:fail('owner_access_disabled', 503)
        row = self.config.get('principals', {}).get(subject)
        if (not isinstance(subject, str) or not subject.startswith('main.') or
                not isinstance(row, dict) or not row.get('active') or row.get('tenant') != 'main' or
                (row.get('owner'), row.get('role'), row.get('task_owner_id')) not in PROFILES or
                not isinstance(row.get('allowed_tools'), list)):
            fail()
        return row

    @staticmethod
    def _make_principal(subject, profile, scopes):
        return Principal(subject, 'main', profile['owner'], frozenset(scopes), profile.get('self_account_id'),
                         tuple(profile.get('creator_ids', ())), bool(profile.get('marketing')), profile['role'],
                         profile['task_owner_id'], frozenset(profile['allowed_tools']))

    def current(self, subject, binding):
        try:
            profile = self._profile(subject)
            live = self.sso.current(subject, binding)
            if (not live or (live.get('subject'), live.get('tenant'), live.get('owner')) !=
                    (subject, 'main', profile['owner']) or live.get('session_expires_at', 0) <= self.clock()):
                return None
            configured = frozenset(profile.get('scopes', ()))
            # ExistingSSO has no generation.* native-mode projection. An exact
            # Generate identity check is required for every new eligible scope.
            eligible = configured & VAULT
            if profile['role'] == 'owner':eligible |= configured & EXTRA
            scopes = (frozenset(live['scopes']) & configured) - VAULT - EXTRA
            if eligible:
                self.sources.generate_identity(self._make_principal(subject, profile, configured))
                scopes |= eligible
            return {**live, 'scopes': sorted(scopes)}
        except Exception:return None

    def _grant(self, row, *, claims=None, identity=None):
        if (not row or row['client_id'] not in self.clients or row['revoked'] or
                row['expires'] <= self.clock() or row['resource'] != self.config.get('audience')):fail()
        live = self.current(row['subject'], row['binding'])
        if not live or identity is not None and (identity.get('subject'), identity.get('tenant')) != (live['subject'], live['tenant']):fail()
        granted = frozenset(row['scope'].split())
        if not granted <= frozenset(live['scopes']):fail()
        scopes = granted
        if claims is not None:
            if (claims.get('sub'), claims.get('aud'), claims.get('tenant'), claims.get('owner')) != (row['subject'], row['resource'], 'main', live['owner']):fail()
            value = claims.get('scope')
            if not isinstance(value, str) or not frozenset(value.split()) <= granted:fail()
            scopes = frozenset(value.split())
        return ClientGrant('main', row['subject'], row['client_id'], row['binding'],
                           min(int(row['expires']), int(live['session_expires_at'])), scopes, row['id'], actor=row['subject'])

    def resolve(self, incoming, required):
        grant = self.for_principal(incoming)
        profile = self._profile(grant.subject)
        if not frozenset(required) <= incoming.scopes & grant.scopes:fail('insufficient_scope')
        return self._make_principal(grant.subject, profile, incoming.scopes & grant.scopes)


class WorkflowBrowserAccess(WorkflowAccess, BrowserBoundOwnerAccess):
    """Use the frozen exact original-grant browser context with both profiles.

    Existing bound browser reads retain their native cookie only in the parent
    context; neither a bearer nor a native cookie enters a child or tool result.
    Production review still requires the fixed Vincent scope set.
    """
    pass
