"""Personal startup factories over current existing gateway/worker config."""
from pathlib import Path
import json

from hole_mcp.oauth import ExistingSSO
from hole_mcp.security import Fault
from task_bridge_candidate.access import TaskAccess
from task_bridge_candidate.marketing_source import HoleUsers
from task_bridge_transport_candidate.composition import compose_gateway, compose_authorizer, compose_self_worker
from task_bridge_transport_candidate.protocol import NAMES, NAMESPACE
from .policy import ROOT, PERSONAL, options, reviewed_guard, existing_accounts, private_client, pin_node
from .sources import SourceReadBackend, SavedNativeMarketingSource
from .leases import code_request, code_check


def source_access(auth_config, sso, journal, clients, redirects, backend, value, guard):
    if not isinstance(sso, ExistingSSO) or sso.principals != auth_config.get('principals') or set(sso.paths) != {'main'}:
        raise ValueError('The existing exact main-tenant native SSO configuration is required')
    required = json.loads(Path(__file__).with_name('required-marketing-files.json').read_text(encoding='utf-8'))
    if not isinstance(value['marketing_pins'], dict) or set(value['marketing_pins']) != set(required):
        raise ValueError('The complete reviewed native Marketing source closure is required')
    access = TaskAccess(auth_config, sso, journal, approved_clients=clients, approved_redirects=redirects, enabled=True)
    source = None
    def checked_sources():
        guard()
        source.check()
    users = HoleUsers(sso.paths['main'], check_sources=checked_sources)
    # The gateway reuses its already configured saved read backend. The verifier
    # receives only that public root and has no Node/Self data/provider settings.
    actual = SourceReadBackend(backend, access, users) if isinstance(backend, dict) else backend
    source = SavedNativeMarketingSource(actual, users, source_pins=value['marketing_pins'], enabled=True)
    source.check()
    return access, source


class PersonalCatalog:
    """Close the public extension to four names; preserve baseline wrappers."""
    def __init__(self, composed):
        self.composed, self.base = composed, composed.base
    @property
    def instructions(self):
        return self.composed.instructions
    def list(self, principal):
        with code_request():
            return self.composed.list(principal)
    def call(self, principal, name, args):
        if name in NAMES - PERSONAL:
            raise Fault('unknown_tool', 'This personal connection does not expose that tool', 404)
        with code_request():
            return self.composed.call(principal, name, args)
    def call_result(self, principal, name, args):
        if name in NAMES - PERSONAL:
            return {'isError': True, 'content': [{'type': 'text', 'text': 'This personal connection does not expose that tool'}], '_meta': {'error_code': 'unknown_tool'}}
        with code_request():
            return self.composed.call_result(principal, name, args)


class PersonalDispatch:
    def __init__(self, composed):
        self.personal, self.role = composed, composed.role
        self.delegate_uids, self.authorize_uids = composed.delegate_uids, composed.authorize_uids
    def dispatch(self, request, peer_uid):
        if isinstance(request, dict) and ((request.get('bridge') == NAMESPACE and request.get('tool') not in PERSONAL) or request.get('name') in NAMES - PERSONAL):
            raise Fault('unknown_tool', 'This worker exposes only reviewed personal task extensions', 404)
        with code_request():
            return self.personal.dispatch(request, peer_uid)


def gateway(base_catalog, backend, authenticator, broker, config):
    value = options(config, 'gateway')
    if value is None:
        return base_catalog
    guard = reviewed_guard(value)
    identities = existing_accounts(value['reviewed_uids'])
    if (broker is None or broker.config['issuer'] != authenticator.config['issuer'] or
            broker.config['resource'] != authenticator.config['audience'] or broker.config['resource'] != config['public_url']):
        raise ValueError('The existing exact gateway OAuth broker/resource is required')
    access, source = source_access(authenticator.config, broker.sso, broker.config['grant_store_path'],
        [broker.config['client_id']], broker.config['redirect_uris'], backend, value, guard)
    wrapped = compose_gateway(base_catalog, access, source, private_client('self', identities, guard), enabled=True)
    return PersonalCatalog(wrapped)


def build_worker(role, config):
    if role not in {'authorize', 'self'}:
        raise ValueError('Only existing authorize/self roles are supported')
    value = options(config, role)
    # Verify the addition before the existing Self build can start its normal
    # legacy NodeWriter. Disabled leaves the existing build behavior intact.
    guard = reviewed_guard(value) if value is not None else None
    identities = existing_accounts(value['reviewed_uids']) if value is not None else None
    # Linux-only module: imported lazily so Windows source/component fixtures
    # never start a native Unix server or fabricate Linux transport availability.
    from hole_mcp.write_worker import build_worker as existing_build
    base, backend = existing_build(role, config)
    if value is None:
        return base, backend
    try:
        if role == 'authorize':
            if base.authorize_uids != frozenset({identities['tos_uid'], 0}) or base.delegate_uids:
                raise ValueError('Existing authorize peer UID policy changed')
            sso = ExistingSSO(config['auth']['principals'], config['tenant_databases'])
            access, source = source_access(base.auth.config, sso, config['grant_store_path'],
                [value['client_id']], value['redirect_uris'], config.get('backend', {}), value, guard)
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
        return PersonalDispatch(wrapped), backend
    except Exception:
        if backend is not None:
            backend.close()
        raise
