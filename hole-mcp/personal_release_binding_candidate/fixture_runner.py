"""Isolated synthetic release fixture; no sockets, providers or live files."""
from contextlib import closing
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import socketserver
import sqlite3
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

RELEASE, ORIGINAL, MODE = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(RELEASE))
if not hasattr(socketserver, 'UnixStreamServer'):
    socketserver.UnixStreamServer = type('UnconstructedUnixFixture', (), {})
from personal_release_binding_candidate.binding import check_native_package, PackageBindingError


def fail_check(action):
    try: action()
    except PackageBindingError as error:
        assert error.code == 'actual_mcp_package_changed'
        return True
    raise AssertionError('Changed actual package was accepted')


def options(role):
    result = {'enabled': True, 'approved_tools': ['marketing_task_link_context', 'marketing_task_add_to_self',
        'self_linked_task_context', 'self_linked_task_plan'],
        'runtime_pins': json.loads((RELEASE / 'personal_release_binding_candidate/reviewed-runtime-pins.json').read_text()),
        'reviewed_uids': {'hole_mcp_uid': 1001, 'hole_mcp_gid': 1001, 'tos_uid': 1002, 'tos_gid': 1002},
        'marketing_pins': json.loads((ORIGINAL / 'personal_runtime_candidate/reviewed-marketing-pins.json').read_text())}
    if role == 'authorize':
        result.update(client_id='fixture-client', redirect_uris=['https://chatgpt.com/connector_platform_oauth_redirect'])
    return result


def fixture():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from hole_mcp.oauth import ExistingSSO, OAuthStore, OAuthBroker
    from hole_mcp.scope_discovery import V8_SCOPES, CEILINGS, OLD_READ_SCOPES
    native = RELEASE / 'fixture-native.sqlite'
    with sqlite3.connect(native) as db:
        db.execute('CREATE TABLE records(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))')
        for kind, identifier, data in [
            ('user', 'fixture-owner', {'id': 'fixture-owner', 'username': 'fixture.owner', 'role': 'owner', 'disabled': False}),
            ('session', 'fixture-binding', {'userId': 'fixture-owner', 'expires': (time.time() + 3600) * 1000})]:
            db.execute('INSERT INTO records VALUES(?,?,?)', (kind, identifier, json.dumps(data)))
    grants = RELEASE / 'fixture-grants.sqlite'
    OAuthStore(str(grants), initialize=True).db.close()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    keypath = RELEASE / 'ephemeral-fixture-key.pem'
    keypath.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    subject = 'main.fixture-owner'
    profile = {'active': True, 'tenant': 'main', 'owner': 'Vincent', 'role': 'owner', 'task_owner_id': 'ceo',
        'self_account_id': '00000000-0000-4000-8000-000000000001', 'marketing': True,
        'scopes': sorted(V8_SCOPES), 'allowed_tools': sorted(set(CEILINGS['Vincent']) | set(options('gateway')['approved_tools']))}
    auth = {'issuer': 'https://fixture.invalid/mcp-oauth', 'audience': 'https://fixture.invalid/mcp',
        'public_keys': {'fixture-key': public}, 'principals': {subject: profile}}
    oauth = {'enabled': True, 'issuer': auth['issuer'], 'resource': auth['audience'], 'client_id': 'fixture-client',
        'redirect_uris': ['https://chatgpt.com/connector_platform_oauth_redirect'], 'scopes': sorted(V8_SCOPES),
        'tenant_databases': {'main': str(native)}, 'private_key_path': str(keypath), 'grant_store_path': str(grants), 'key_id': 'fixture-key'}
    config = {'auth': auth, 'oauth': oauth, 'public_url': auth['audience'], 'oauth_scope_discovery': {'enabled': True},
        'backend': {'marketing_root': str(ORIGINAL / 'task_bridge_candidate/native_reference'), 'enable_marketing_mutations': True},
        'personal_task_runtime': options('gateway')}
    store = OAuthStore(str(grants)); sso = ExistingSSO(auth['principals'], oauth['tenant_databases'])
    broker = OAuthBroker(oauth, store, sso, key)
    from hole_mcp.oauth import challenge
    def issue(scopes):
        identity = sso.current(subject, 'fixture-binding'); verifier = 'v' * 43
        nonce, _ = broker.consent({'response_type': 'code', 'client_id': oauth['client_id'], 'redirect_uri': oauth['redirect_uris'][0],
            'resource': oauth['resource'], 'scope': ' '.join(sorted(scopes)), 'state': 'fixture-only',
            'code_challenge': challenge(verifier), 'code_challenge_method': 'S256'}, identity, 'fixture-binding')
        from urllib.parse import parse_qs, urlsplit
        code = parse_qs(urlsplit(broker.decide(nonce, identity, 'fixture-binding', True)).query)['code'][0]
        result = broker.token({'grant_type': 'authorization_code', 'client_id': oauth['client_id'], 'redirect_uri': oauth['redirect_uris'][0],
            'resource': oauth['resource'], 'code': code, 'code_verifier': verifier})
        return 'Bearer ' + result['access_token']
    full = issue(V8_SCOPES); old = issue(OLD_READ_SCOPES)
    store.db.close()
    return config, full, old


if MODE == 'clean':
    check_native_package()
    worker = importlib.import_module('hole_mcp.write_worker')
    check_native_package()
    assert Path(worker.__file__).resolve() == RELEASE / 'hole_mcp/write_worker.py'
elif MODE == 'reference_drift':
    (RELEASE / 'oauth_discovery_candidate/payload/hole_mcp/write_worker.py').write_text('# untouched by actual import path requirements\n')
    check_native_package()
elif MODE in {'tamper_startup', 'tamper_manifest', 'tamper_main'}:
    name = {'tamper_startup': 'write_worker.py', 'tamper_manifest': 'oauth_discovery_sources.json', 'tamper_main': '__main__.py'}[MODE]
    path = RELEASE / 'hole_mcp' / name
    path.write_bytes(path.read_bytes() + b'\n# synthetic changed actual package\n')
    fail_check(check_native_package)
    assert 'hole_mcp.write_worker' not in sys.modules
elif MODE == 'wrong_loaded_module':
    import hole_mcp
    reference = RELEASE / 'oauth_discovery_candidate/payload/hole_mcp/write_worker.py'
    sys.modules['hole_mcp.write_worker'] = SimpleNamespace(__file__=str(reference), __spec__=SimpleNamespace(origin=str(reference)))
    fail_check(check_native_package)
elif MODE == 'tamper_before_build':
    from personal_release_binding_candidate import runtime
    actual = RELEASE / 'hole_mcp/write_guard.py'; actual.write_bytes(actual.read_bytes() + b'\n# synthetic helper drift\n')
    fail_check(lambda: runtime.build_worker('authorize', {}))
elif MODE in {'tamper_legacy_dispatch', 'tamper_bridge_dispatch', 'tamper_addition_dispatch'}:
    from personal_release_binding_candidate import runtime
    from task_bridge_transport_candidate.protocol import callback_request
    config, authorization, _ = fixture()
    worker_config = {'auth': config['auth'], 'tenant_databases': config['oauth']['tenant_databases'],
        'grant_store_path': config['oauth']['grant_store_path'], 'authorize_uids': [1002, 0],
        'backend': config['backend'], 'personal_task_runtime': options('authorize')}
    with patch.object(runtime, 'existing_accounts', return_value=options('authorize')['reviewed_uids']):
        worker, backend = runtime.build_worker('authorize', worker_config)
    assert backend is None
    target = (RELEASE / 'personal_release_binding_candidate/runtime.py' if MODE == 'tamper_addition_dispatch'
              else RELEASE / 'hole_mcp/write_worker.py')
    target.write_bytes(target.read_bytes() + b'\n# changed after worker build\n')
    request = ({'authorization': authorization, 'scope': 'self.tasks.write'} if MODE == 'tamper_legacy_dispatch'
               else callback_request(authorization, 'marketing_task_link_context', 'admit', {}))
    auth = worker.wrapped.personal.base.auth
    with patch.object(auth, 'authenticate', side_effect=AssertionError('Bearer must not be consumed after drift')) as authenticate:
        try:
            worker.dispatch(request, 1002)
        except (PackageBindingError, Exception) as error:
            assert getattr(error, 'code', None) in {'actual_mcp_package_changed', 'task_transport_source_changed'}, type(error).__name__
        else: raise AssertionError('Changed worker accepted request')
        assert authenticate.call_count == 0
elif MODE in {'main', 'main_tamper'}:
    from personal_release_binding_candidate import runtime
    from hole_mcp.scope_discovery import DiscoveryCatalog
    from hole_mcp.write_transport import request_authorization
    config, authorization, old = fixture()
    target = RELEASE / 'synthetic-existing-config.json'; target.write_text(json.dumps(config))
    captured = []
    class UnopenedServer:
        def __init__(self, address, catalog, authenticator, **kw): captured.append((catalog, authenticator, kw))
        def serve_forever(self, **kw): pass
        def server_close(self): pass
    namespace = {'__name__': 'hole_mcp._unregistered_fixture_main', '__package__': 'hole_mcp', '__file__': str(RELEASE / 'hole_mcp/__main__.py')}
    exec(compile((RELEASE / 'hole_mcp/__main__.py').read_bytes(), namespace['__file__'], 'exec'), namespace)
    namespace['MCPHTTPServer'] = UnopenedServer
    with patch.object(runtime, 'existing_accounts', return_value=options('gateway')['reviewed_uids']), \
         patch('socket.socket', side_effect=AssertionError('No OS socket')), patch.object(sys, 'argv', ['fixture-main', '--config', str(target)]):
        namespace['main']()
    catalog, authenticator, kw = captured[0]
    assert isinstance(catalog, runtime.BoundCatalog) and isinstance(catalog.base, DiscoveryCatalog)
    marker = request_authorization.set(authorization)
    try:
        principal = authenticator.authenticate(authorization)
        names = {row['name'] for row in catalog.list(principal)}
        assert set(options('gateway')['approved_tools']) <= names
    finally: request_authorization.reset(marker)
    marker = request_authorization.set(old)
    try:
        principal = authenticator.authenticate(old)
        before = kw['oauth'].store.db.total_changes
        result = catalog.call_result(principal, 'marketing_task_update', {})
        assert result['isError'] and 'mcp/www_authenticate' in result['_meta'], result
        assert 'marketing.tasks.write' in result['_meta']['mcp/www_authenticate'][0]
        assert before == kw['oauth'].store.db.total_changes
    finally: request_authorization.reset(marker)
    if MODE == 'main_tamper':
        actual = RELEASE / 'hole_mcp/task_origin.py'
        actual.write_bytes(actual.read_bytes() + b'\n# changed after gateway build\n')
        with patch('task_bridge_transport_candidate.clients.PinnedUnixClient.request', side_effect=AssertionError('Bearer must not be forwarded')) as forward:
            fail_check(lambda: catalog.call(principal, 'self_linked_task_context', {}))
            assert forward.call_count == 0
    kw['oauth'].store.db.close()
elif MODE == 'launcher_component':
    from personal_release_binding_candidate import runtime, worker as launcher
    config, _, _ = fixture()
    worker_config = {'activation_approved': True, 'auth': config['auth'], 'tenant_databases': config['oauth']['tenant_databases'],
        'grant_store_path': config['oauth']['grant_store_path'], 'authorize_uids': [1002, 0],
        'backend': config['backend'], 'personal_task_runtime': options('authorize')}
    with patch.object(runtime, 'existing_accounts', return_value=options('authorize')['reviewed_uids']):
        built, backend = runtime.build_worker('authorize', worker_config)
    assert backend is None
    environment = {'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1', 'LISTEN_FDNAMES': 'authorize'}
    inherited, events = object(), []
    class ExistingUnopenedFixture:
        def serve_forever(self, **kw): events.append('serve-existing')
        def server_close(self): events.append('close-existing')
    def adapter(sock, dispatch, **kw):
        assert sock is inherited and dispatch is built
        assert kw == {'role': 'authorize', 'descriptor_name': 'authorize', 'expected_path': '/run/hole-mcp-write/authorize.sock'}
        return ExistingUnopenedFixture()
    with patch.object(launcher, 'build_worker', return_value=(built, None)), \
         patch.object(launcher.sys, 'platform', 'linux'), patch.object(launcher.socket, 'SO_PEERCRED', 17, create=True), \
         patch.object(launcher.socket, 'socket', return_value=inherited) as socket_call, \
         patch.object(launcher, 'adapt_inherited_server', side_effect=adapter):
        launcher.run('authorize', worker_config, environment=environment)
    assert socket_call.call_args.kwargs == {'fileno': 3}
    assert events == ['serve-existing', 'close-existing']
else:
    raise AssertionError('Unknown closed fixture mode')
print(json.dumps({'mode': MODE, 'success': True, 'network': False, 'listener': False, 'provider_calls': 0}))
