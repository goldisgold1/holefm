"""Concrete optional startup on the existing gateway and inherited private roles.

All component imports are fixed source names. No callable, role, path policy or
authority is selected by an MCP argument. Importing does not construct a native
production graph, broker, socket, journal or service.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys

from personal_release_binding_candidate.binding import check_native_package
from personal_release_binding_candidate import runtime as r5
from personal_release_binding_candidate.policy import options as personal_options, reviewed_guard, existing_accounts
from personal_date_sync_release_candidate.integration import options as date_options
from .mux import MergedWorker, Route, COMPANY_NS, PRODUCTION_NS

SERVICE = 'hole-mcp-write-marketing.service'
SERVICE_CGROUP = '/system.slice/' + SERVICE
SYSTEMCTL = '/usr/bin/systemctl'
POLICY_PROPERTIES = ('User','Group','ProtectSystem','ReadWritePaths','ReadOnlyPaths','InaccessiblePaths',
    'BindPaths','BindReadOnlyPaths','CapabilityBoundingSet','NoNewPrivileges','RestrictAddressFamilies',
    'IPAddressDeny','ProtectControlGroups','PrivateNetwork')
UNIT_PROPERTIES = POLICY_PROPERTIES + ('MainPID','ControlGroup','ActiveState','SubState')
SET_PROPERTIES = ('IPAddressDeny','RestrictAddressFamilies','CapabilityBoundingSet')
SOCKETS = {role: '/run/hole-mcp-write/' + role + '.sock' for role in ('authorize','self','marketing')}


def effective_policy(raw):
    """Stable ordered policy bytes; runtime identity/state is checked separately."""
    if not isinstance(raw, bytes) or not raw or len(raw) > 128000:
        raise ValueError('Bounded observed effective unit required')
    pairs = {}
    for line in raw.decode('utf-8').splitlines():
        if '=' not in line: raise ValueError('Exact observed unit properties required')
        key, value = line.split('=', 1)
        if key not in UNIT_PROPERTIES or key in pairs or '\x00' in value:
            raise ValueError('Exact observed unit properties required')
        pairs[key] = value
    if set(pairs) != set(UNIT_PROPERTIES): raise ValueError('Complete observed unit properties required')
    # 2026-10-19: systemd prints these sets in a varying order across restarts; compare them as sets.
    for key in SET_PROPERTIES:
        pairs[key] = ' '.join(sorted(pairs[key].split()))
    return ''.join(key + '=' + pairs[key] + '\n' for key in POLICY_PROPERTIES).encode(), pairs


def enabled(config, key):
    value = config.get(key, {})
    if not isinstance(value, dict) or type(value.get('enabled', False)) is not bool:
        raise ValueError('Explicit closed runtime activation required')
    return value.get('enabled', False)


def context(config, role):
    if role == 'marketing':
        value = date_options(config, role)
    else:
        value = personal_options(config, role)
    if value is None: raise ValueError('Actual current-R5 role runtime must remain enabled')
    guard = reviewed_guard(value)
    identities = existing_accounts(value['reviewed_uids'])
    return guard, identities


@dataclass
class Gateway:
    catalog: object
    authenticator: object
    broker: object
    backend: object
    browser: object
    guard: object


def build_gateway(config):
    """Construct the real catalog and existing broker without opening a listener."""
    check_native_package()
    production = enabled(config, 'production_workflow_runtime')
    company = enabled(config, 'company_task_runtime')
    guard, identities = context(config, 'gateway') if production or company else (check_native_package, None)
    if company:
        from company_release_integration_candidate.gateway import check_startup
        check_startup(config)
    # Validate the complete production options before reading existing key or
    # grant-store paths. Disabled production imports no privileged graph.
    if production:
        from production_release_integration_candidate.config import options
        if options(config) is None: raise ValueError('Exact production runtime required')
    from hole_mcp.backend import Backend
    from hole_mcp.catalog import Catalog
    from hole_mcp.security import Audit, Authenticator
    backend = Backend(config.get('backend', {}))
    try:
        broker = None
        if config.get('oauth', {}).get('enabled'):
            from hole_mcp.oauth import ExistingSSO, OAuthBroker, OAuthStore
            oauth, auth = config['oauth'], config['auth']
            if any(not p.get('allowed_tools') for p in auth['principals'].values()):
                raise ValueError('Each activated identity requires an explicit approved tool allowlist')
            if (oauth['issuer'] != auth['issuer'] or oauth['resource'] != auth['audience']
                or oauth['resource'] != config['public_url']):
                raise ValueError('Existing OAuth issuer/resource bindings must match exactly')
            sso = ExistingSSO(auth['principals'], oauth['tenant_databases'])
            if production:
                from production_release_integration_candidate.public_startup import prepare_sso
                sso = prepare_sso(sso, config, check_sources=guard)
            # Existing approved key/store only; no registration or creation.
            key = Path(oauth['private_key_path']).read_text(encoding='utf-8')
            broker = OAuthBroker(oauth, OAuthStore(oauth['grant_store_path']), sso, key)
        if (production or company) and broker is None: raise ValueError('Existing exact OAuth broker required')
        authenticator = Authenticator(config.get('auth'), broker.active if broker else None)
        catalog = Catalog(backend, Audit())
        from chat_admin_candidate.catalog_install import install as _install_admin_reads
        _install_admin_reads(catalog)
        from chat_admin_candidate.chat_parity_bridge import install as _install_chat_parity
        _install_chat_parity(catalog, config)
        from chat_admin_candidate.marketing_reads import install as _install_marketing_reads
        _install_marketing_reads(catalog)
        from chat_admin_candidate.self_reads import install as _install_self_reads
        _install_self_reads(catalog)
        from chat_admin_candidate.revenue_reads import install as _install_revenue_reads
        _install_revenue_reads(catalog)
        from chat_admin_candidate.stacked_reads import install as _install_stacked_reads
        _install_stacked_reads(catalog)
        if config.get('oauth_scope_discovery', {}).get('enabled') is True:
            from hole_mcp.scope_discovery import build as discovery
            catalog = discovery(catalog, authenticator, broker, config['oauth_scope_discovery'])
        if company:
            from company_release_integration_candidate.gateway import gateway
            catalog = gateway(catalog, backend, authenticator, broker, config)
        else:
            catalog = r5.gateway(catalog, backend, authenticator, broker, config)
        browser = None
        if production:
            from production_release_integration_candidate.public_startup import attach
            catalog, browser = attach(catalog, config, identities=identities, guard=guard)
            catalog = r5.BoundCatalog(catalog, guard)
        guard()
        return Gateway(catalog, authenticator, broker, backend, browser, guard)
    except BaseException:
        backend.close()
        raise


class ExistingMarketingRole:
    """Independently observe the running fixed unit and its actual fd3/UID."""
    def __init__(self, inherited, expected_unit_hash):
        self.socket, self.expected = inherited, expected_unit_hash
        self.identity = self._identity()

    def _identity(self):
        if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
            raise ValueError('Existing Linux role observation required')
        if os.getuid() != 0 or os.geteuid() != 0:
            raise ValueError('Actual existing Marketing owner required')
        if (self.socket.fileno() != 3 or self.socket.family != socket.AF_UNIX
            or self.socket.type & socket.SOCK_STREAM != socket.SOCK_STREAM
            or self.socket.getsockname() != SOCKETS['marketing']
            or not self.socket.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)):
            raise ValueError('Actual fixed inherited Marketing descriptor required')
        observed = os.fstat(3)
        if not stat.S_ISSOCK(observed.st_mode): raise ValueError('Actual inherited socket required')
        return observed.st_dev, observed.st_ino, observed.st_mode

    def __call__(self):
        if self._identity() != self.identity: raise ValueError('Existing Marketing descriptor changed')
        rows = Path('/proc/self/cgroup').read_text(encoding='ascii').splitlines()
        if '0::' + SERVICE_CGROUP not in rows: raise ValueError('Actual existing Marketing cgroup required')
        members = Path('/sys/fs/cgroup' + SERVICE_CGROUP + '/cgroup.procs').read_text(encoding='ascii').splitlines()
        if str(os.getpid()) not in members: raise ValueError('Existing Marketing service membership changed')
        # Fixed read-only systemd query at startup; never shell or user input.
        result = subprocess.run([SYSTEMCTL, 'show', SERVICE, '--no-pager', '--property=' + ','.join(UNIT_PROPERTIES)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4,
            env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','SYSTEMD_COLORS':'0'}, check=False)
        if result.returncode: raise ValueError('Observed current effective Marketing unit unavailable')
        stable, pairs = effective_policy(result.stdout)
        if hashlib.sha256(stable).hexdigest() != self.expected:
            raise ValueError('Observed current effective Marketing unit changed')
        if (pairs.get('User') != 'root' or pairs.get('ControlGroup') != SERVICE_CGROUP
            or pairs.get('MainPID') != str(os.getpid()) or pairs.get('ActiveState') not in {'activating','active'}):
            raise ValueError('Observed current Marketing role identity changed')
        return {'existing_role_verified': True, 'effective_unit_sha256': self.expected}


def build_private(role, config, *, inherited=None, role_observer=None):
    """Use actual R5 builders, flatten fixed optional routes, retain date base."""
    check_native_package()
    if role not in SOCKETS: raise ValueError('Exact existing private role required')
    production = enabled(config, 'production_workflow_runtime')
    company = enabled(config, 'company_task_runtime')
    if role == 'marketing':
        if date_options(config, role) is not None:
            from personal_date_sync_release_candidate.integration import build_marketing
            base, backend = build_marketing(config)
        else:
            raise ValueError('Previously reviewed R5 source-owning role proof required')
    elif company:
        from company_release_integration_candidate.worker import build_worker
        base, backend = build_worker(role, config)
    else:
        base, backend = r5.build_worker(role, config)
    try:
        if not production or role == 'self': return base, backend
        guard, identities = context(config, role)
        # Company already uses the shared mux. Flatten its reviewed routes so
        # Self date streams and authorizer sessions retain the actual R5 base.
        if isinstance(base, MergedWorker):
            legacy, routes = base.legacy, tuple(base.routes.values())
        else: legacy, routes = base, ()
        if role == 'authorize':
            from hole_mcp.oauth import ExistingSSO
            from production_release_integration_candidate.authorizer_startup import attach
            extension = attach(legacy, config,
                sso=ExistingSSO(config['auth']['principals'], config['tenant_databases']), guard=guard)
        else:
            from production_release_integration_candidate.private_startup import build
            if role_observer is None:
                if inherited is None: raise ValueError('Actual inherited role observation required')
                role_observer = ExistingMarketingRole(inherited, config['production_workflow_runtime']['effective_policy']['sha256'])
            extension = build(legacy, backend, config, identities=identities, guard=guard, check_actual_role=role_observer)
        from production_release_integration_candidate.dispatch import serve_channel
        worker = MergedWorker(legacy, routes + (Route(PRODUCTION_NS, extension, serve_channel),),
            check_sources=guard, date_enabled=date_options(config, role) is not None)
        return worker, backend
    except BaseException:
        if backend is not None: backend.close()
        raise
