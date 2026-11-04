"""Narrow current-r4 composition. Merely importing never activates or grants."""
import json
from pathlib import Path

from personal_release_binding_candidate.binding import ROOT, check_native_package
from personal_release_binding_candidate.policy import reviewed_guard, existing_accounts
from personal_runtime_candidate.leases import code_check
from task_bridge_transport_candidate.clients import ReviewedSources
from task_bridge_transport_candidate.personal_port import PersonalRegistryReadOnlyPort
from personal_date_sync_domain_candidate.contracts import NAMES
from personal_date_sync_domain_candidate.node_port import FixedNativePersonalDatePort, FILES as PERSONAL_FILES
from personal_date_sync_domain_candidate.service import PersonalDateService, PersonalDateCatalog
from personal_date_sync_domain_candidate.source import SourceDateCommit
from .clients import PinnedEndpoint, AuthorizerClient, RemoteAccess, RemoteSources, NativeMarketingSources, SelfSourceCallback, GatewayRelay
from .dispatch import AuthorizerDispatch, SelfDispatch, MarketingDispatch, GatewayService

COMMON = {'enabled', 'approved_tools', 'root_marketing_worker_approved'}
MARKETING = COMMON | {'reviewed_uids', 'runtime_pins', 'marketing_pins'}


def options(config, role):
    if role not in {'gateway', 'authorize', 'self', 'marketing'}:
        raise ValueError('Exact existing private role required')
    value = config.get('personal_date_sync_runtime', {})
    allowed = MARKETING if role == 'marketing' else COMMON
    if not isinstance(value, dict) or set(value) - allowed or type(value.get('enabled', False)) is not bool:
        raise ValueError('Closed personal date integration options required')
    if value.get('enabled') is not True:
        return None
    if (set(value) != allowed or not isinstance(value['approved_tools'], list)
        or len(value['approved_tools']) != 2 or set(value['approved_tools']) != NAMES
        or type(value['root_marketing_worker_approved']) is not bool
        or (role in {'gateway', 'marketing'} and value['root_marketing_worker_approved'] is not True)):
        raise ValueError('Exactly two approved personal date tools and reviewed actual-worker proof required')
    return value


def endpoint(role, identities, guard, options):
    return PinnedEndpoint(role, gateway_uid=identities['hole_mcp_uid'], gateway_gid=identities['hole_mcp_gid'],
        self_uid=identities['tos_uid'], authorize_uid=identities['hole_mcp_uid'], check_sources=guard,
        root_marketing_approved=options['root_marketing_worker_approved'])


def gateway(base, access, sources, identities, guard, config):
    value = options(config, 'gateway')
    if value is None:
        return base
    relay = GatewayRelay(endpoint('self', identities, guard, value),
        endpoint('marketing', identities, guard, value), guard)
    return PersonalDateCatalog(base, GatewayService(access, sources, relay, enabled=True))


def authorizer(base, access, sources, guard, config):
    if options(config, 'authorize') is None:
        return base
    return AuthorizerDispatch(base, access, sources, guard, enabled=True)


def self_worker(base, identities, guard, config, personal_value, node, node_guard):
    value = options(config, 'self')
    if value is None:
        return base
    access = RemoteAccess(AuthorizerClient(endpoint('authorize', identities, guard, value)), config['auth']['audience'])
    sources = RemoteSources(access)
    node_config = config['backend'].get('node', {})
    args = dict(node=node, self_app=node_config.get('self_root', '/opt/transcendence/app'),
        self_data=node_config.get('self_data', '/opt/transcendence/data'), workspace_root=ROOT,
        native_pins=personal_value['native_pins'], code_pins=personal_value['code_pins'],
        check_transport_sources=node_guard, enabled=True)
    pins = personal_value['runtime_pins']
    if not PERSONAL_FILES <= pins.keys():
        raise ValueError('Complete new personal native runtime pins required')
    reader = PersonalRegistryReadOnlyPort(access, sources, **args)
    company = {}
    if (config.get('company_task_runtime') or {}).get('enabled') is True:
        company_native = json.loads((ROOT / 'company_release_integration_candidate/company-native-pins.json').read_text(encoding='utf-8'))
        if any(company_native.get(name) != digest for name, digest in personal_value['native_pins'].items()):
            raise ValueError('Company native pins must match the same reviewed native app as the personal pins')
        files = ['company_activation_candidate/' + n for n in ('port.mjs', 'sharing.mjs', 'hub_guard.mjs', 'required-native-files.json')]
        files += ['task_sharing_candidate/' + n for n in ('sharing.mjs', 'date_sync.mjs', 'write_guard.mjs')]
        files += ['task_bridge_candidate/self/' + n for n in ('access.mjs', 'bridge.mjs', 'domain.mjs', 'common.mjs', 'port.mjs')]
        if not set(files) <= pins.keys():
            raise ValueError('Complete Company date runtime pins required')
        company = dict(company_native_pins=company_native, company_code_pins={name: pins[name] for name in files})
    personal = FixedNativePersonalDatePort(access, sources,
        personal_pins={name: pins[name] for name in PERSONAL_FILES}, sync_enabled=True,
        source_commit=SelfSourceCallback(), **company, **args)
    reader._check()
    personal._check()
    service = PersonalDateService(access, sources, reader, personal, enabled=True)
    return SelfDispatch(base, service, node_guard, enabled=True)


def build_marketing(config):
    value = options(config, 'marketing')
    if value is None:
        raise ValueError('The isolated Marketing extension remains disabled')
    check_native_package()
    guard = reviewed_guard(value)
    identities = existing_accounts(value['reviewed_uids'])
    if config.get('authorize_socket') != '/run/hole-mcp-write/authorize.sock':
        raise ValueError('Exact existing authorizer socket required')
    from hole_mcp.write_worker import build_worker as existing_build
    from hole_mcp.write_guard import guarded_marketing_write
    from personal_release_binding_candidate.runtime import BoundDispatch
    base, backend = existing_build('marketing', config)
    try:
        if (base.delegate_uids != frozenset({identities['hole_mcp_uid']}) or base.authorize_uids
            or backend.write_client is not None or backend.config.get('native_write_worker') is not True
            or backend.config.get('attested_write_worker') is not True):
            raise ValueError('Unchanged existing source-owning native role required')
        required = json.loads((ROOT / 'personal_runtime_candidate/required-marketing-files.json').read_text(encoding='utf-8'))
        native = ReviewedSources(backend.marketing_root, value['marketing_pins'], required=required)
        def source_guard():
            guard()
            code_check(('personal-date-native-marketing', id(native)), native)
            base.check_sources()
        source_guard()
        access = RemoteAccess(AuthorizerClient(endpoint('authorize', identities, guard, value)), config['auth']['audience'])
        sources = NativeMarketingSources(backend, access, source_guard)
        planner, state = backend._m('work_planning'), backend._m('state')
        commit = SourceDateCommit(access, sources, planner, state, enabled=True,
            write_guard=lambda: guarded_marketing_write(backend.marketing_root / 'state'))
        worker = MarketingDispatch(base, access, commit, source_guard, enabled=True, root_marketing_approved=True)
        return BoundDispatch(worker, source_guard), backend
    except Exception:
        backend.close()
        raise
