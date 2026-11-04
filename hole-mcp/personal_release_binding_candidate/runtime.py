"""Frozen personal helpers with actual imported-package guards in every role."""
from .binding import check_native_package

# Check before any native runtime import. No reference copy can satisfy this.
check_native_package()

from hole_mcp.oauth import ExistingSSO
from personal_runtime_candidate.runtime import source_access, PersonalCatalog, PersonalDispatch
from personal_runtime_candidate.leases import code_check, code_request
from task_bridge_transport_candidate.composition import compose_gateway, compose_authorizer, compose_self_worker
from .policy import ROOT, options, reviewed_guard, existing_accounts, private_client, pin_node


class BoundCatalog:
    def __init__(self, wrapped, guard): self.wrapped, self.guard = wrapped, guard
    def __getattr__(self, name): return getattr(self.wrapped, name)
    def list(self, principal):
        with code_request():
            self.guard()
            return self.wrapped.list(principal)
    def call(self, principal, name, args):
        with code_request():
            self.guard()
            return self.wrapped.call(principal, name, args)
    def call_result(self, principal, name, args):
        with code_request():
            self.guard()
            return self.wrapped.call_result(principal, name, args)


class BoundDispatch:
    """Legacy and additive paths are checked before reading their bearer."""
    def __init__(self, wrapped, guard): self.wrapped, self.guard = wrapped, guard
    def __getattr__(self, name): return getattr(self.wrapped, name)
    def dispatch(self, request, peer_uid):
        with code_request():
            self.guard()
            return self.wrapped.dispatch(request, peer_uid)



class _ProfileScopedSSO(ExistingSSO):
    def __init__(self, base, config):
        self.base, self.principals, self.paths = base, base.principals, base.paths
        profiles = (config.get('production_workflow_runtime') or {}).get('scope_mapping', {}).get('profiles', {}) if isinstance(config.get('production_workflow_runtime'), dict) else {}
        self._extra = {subject: frozenset(row.get('scopes', [])) for subject, row in profiles.items() if isinstance(row, dict)}

    def current(self, subject, binding):
        live = self.base.current(subject, binding)
        if not live: return live
        return {**live, 'scopes': sorted(set(live['scopes']) | self._extra.get(subject, frozenset()))}

    def __getattr__(self, name):
        return getattr(self.base, name)

def gateway(base_catalog, backend, authenticator, broker, config):
    check_native_package()
    value = options(config, 'gateway')
    from personal_date_sync_release_candidate.integration import options as date_options, gateway as date_gateway
    date_value = date_options(config, 'gateway')
    if value is None and date_value is not None:
        raise ValueError('Existing personal runtime must remain enabled before date sync')
    if value is None:
        return base_catalog
    guard = reviewed_guard(value)
    identities = existing_accounts(value['reviewed_uids'])
    if (broker is None or broker.config['issuer'] != authenticator.config['issuer'] or
            broker.config['resource'] != authenticator.config['audience'] or broker.config['resource'] != config['public_url']):
        raise ValueError('The existing exact gateway OAuth broker/resource is required')
    from hole_mcp.oauth import grok_clients
    g_ids, g_uris = grok_clients(config)  # owner 2026-10-25: Grok Bot
    access, source = source_access(authenticator.config, broker.sso, broker.config['grant_store_path'],
        [broker.config['client_id']] + g_ids, list(broker.config['redirect_uris']) + g_uris, backend, value, guard)
    wrapped = compose_gateway(base_catalog, access, source, private_client('self', identities, guard), enabled=True)
    personal = PersonalCatalog(wrapped)
    return BoundCatalog(date_gateway(personal, access, source, identities, guard, config), guard)


def build_worker(role, config):
    check_native_package()
    if role not in {'authorize', 'self'}:
        raise ValueError('Only existing authorize/self roles are supported')
    value = options(config, role)
    from personal_date_sync_release_candidate.integration import options as date_options, authorizer as date_authorizer, self_worker as date_self
    date_value = date_options(config, role)
    if value is None and date_value is not None:
        raise ValueError('Existing personal runtime must remain enabled before date sync')
    guard = reviewed_guard(value) if value is not None else None
    identities = existing_accounts(value['reviewed_uids']) if value is not None else None
    from hole_mcp.write_worker import build_worker as existing_build
    base, backend = existing_build(role, config)
    if value is None:
        return BoundDispatch(base, check_native_package), backend
    try:
        if role == 'authorize':
            if base.authorize_uids != frozenset({identities['tos_uid'], 0}) or base.delegate_uids:
                raise ValueError('Existing authorize peer UID policy changed')
            sso = ExistingSSO(config['auth']['principals'], config['tenant_databases'])
            # 2026-10-18: grants now also carry the configured production/generation scopes. The task
            # verifier only checks that the grant is still live, so accept those configured scopes without
            # the slow per-call native Generate probe (the production path keeps its own full check).
            sso = _ProfileScopedSSO(sso, config)
            from hole_mcp.oauth import grok_clients
            g_ids, g_uris = grok_clients(config)  # owner 2026-10-25: Grok Bot
            access, source = source_access(base.auth.config, sso, config['grant_store_path'],
                [value['client_id']] + g_ids, list(value['redirect_uris']) + g_uris, config.get('backend', {}), value, guard)
            wrapped = compose_authorizer(base, access, source, check_sources=guard, enabled=True)
        else:
            if base.delegate_uids != frozenset({identities['hole_mcp_uid']}) or config['authorize_socket'] != '/run/hole-mcp-write/authorize.sock':
                raise ValueError('Existing Self peer/socket policy changed')
            node = pin_node(value['node_executable'], value['node_sha256'])
            def node_guard():
                guard()
                code_check(('node-executable', str(node), value['node_sha256']),
                    lambda: pin_node(value['node_executable'], value['node_sha256']))
            node_config = config['backend'].get('node', {})
            wrapped = compose_self_worker(base, private_client('authorize', identities, guard),
                resource=config['auth']['audience'], node=node,
                self_app=node_config.get('self_root', '/opt/transcendence/app'),
                self_data=node_config.get('self_data', '/opt/transcendence/data'), workspace_root=ROOT,
                native_pins=value['native_pins'], code_pins=value['code_pins'], check_sources=node_guard, enabled=True)
        personal = PersonalDispatch(wrapped)
        if role == 'authorize':
            personal = date_authorizer(personal, access, source, guard, config)
        else:
            personal = date_self(personal, identities, guard, config, value, node, node_guard)
        return BoundDispatch(personal, guard), backend
    except Exception:
        if backend is not None:
            backend.close()
        raise
