"""Actual current main/build/HTTP and native personal pipe; no OS socket calls."""
import ast
from contextlib import nullcontext, closing
from contextvars import ContextVar
import copy
import hashlib
from http.client import HTTPMessage
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'oauth_discovery_candidate/payload'))
from hole_mcp.backend import Backend, read_guard
from hole_mcp.catalog import Catalog
from hole_mcp.security import Authenticator, Fault
from hole_mcp.http_server import Handler
from hole_mcp.oauth import ExistingSSO, OAuthStore
from hole_mcp.scope_discovery import CurrentGrantEligibility, DiscoveryCatalog, ReviewedSources as CurrentSources, V8_SCOPES, CEILINGS, OLD_READ_SCOPES
from hole_mcp.write_transport import request_authorization
from personal_runtime_candidate import runtime, worker, policy
from personal_runtime_candidate.sources import SourceReadBackend, SavedNativeMarketingSource
from personal_runtime_candidate.entrypoint_overlay import BASE, compose, prepare
from personal_runtime_candidate.leases import code_request, code_check
from task_bridge_candidate.tests.test_task_bridge import Fixture, WP, S
from task_bridge_transport_candidate.protocol import frame, decode, MAX_REQUEST, callback_request

# Import the actual build function on Windows without instantiating its Unix
# Server class. This stand-in is solely a class-definition fixture; every OS
# socket/descriptor boundary stays mocked or explicitly Linux-skipped.
if sys.platform == 'linux':
    legacy = importlib.import_module('hole_mcp.write_worker')
else:
    with patch.object(socketserver, 'UnixStreamServer', type('UnconstructedUnixServerFixture', (), {}), create=True):
        legacy = importlib.import_module('hole_mcp.write_worker')

UIDS = {'hole_mcp_uid': 1001, 'hole_mcp_gid': 1001, 'tos_uid': 1002, 'tos_gid': 1002}
ROLE = ContextVar('personal_fixture_role', default='gateway')
TEMP = HERE / '_test_tmp'
TEMP.mkdir(exist_ok=True)


def public_options(role):
    result = {'enabled': True, 'approved_tools': sorted(policy.PERSONAL), 'reviewed_uids': UIDS.copy(),
              'runtime_pins': json.loads((HERE / 'reviewed-runtime-pins.json').read_text())}
    if role != 'self':
        result['marketing_pins'] = json.loads((HERE / 'reviewed-marketing-pins.json').read_text())
    if role == 'authorize':
        result.update(client_id='fixture-client', redirect_uris=['https://chatgpt.com/connector_platform_oauth_redirect'])
    if role == 'self':
        node = Path(shutil.which('node')).resolve()
        result.update(node_executable=str(node), node_sha256=hashlib.sha256(node.read_bytes()).hexdigest(),
            native_pins=json.loads((ROOT / 'task_bridge_candidate/self/native-source-pins.json').read_text()),
            code_pins={name: digest for name, digest in result['runtime_pins'].items() if name.endswith('.mjs')})
    return result


def make_fixture(test, account='00000000-0000-4000-8000-000000000001'):
    original = tempfile.TemporaryDirectory
    def own_temp(*args, **kwargs):
        kwargs['dir'] = TEMP
        return original(*args, **kwargs)
    with patch('task_bridge_candidate.tests.test_task_bridge.tempfile.TemporaryDirectory', side_effect=own_temp):
        f = Fixture(test, account)
    assert f.root.resolve().parent == TEMP.resolve()
    f.profile.update(scopes=sorted(V8_SCOPES), allowed_tools=sorted(set(CEILINGS['Vincent']) | policy.PERSONAL))
    f.update('UPDATE grants SET scope=?', (' '.join(sorted(V8_SCOPES)),))
    f.authorization = f.token(scope=' '.join(sorted(V8_SCOPES)))
    marker = request_authorization.set(f.authorization)
    test.addCleanup(lambda: request_authorization.reset(marker))
    f.p = f.access.auth.authenticate(f.authorization)
    def modules(_backend, name):
        if name == 'work_planning':
            return WP
        if name == 'state':
            return S
        if name == 'operating_state':
            return SimpleNamespace(build=lambda **_: {**copy.deepcopy(f.rules), 'errors': {'unrelated_optional': 'Unavailable'}})
        raise AssertionError('Unexpected saved source module')
    h = patch.object(SourceReadBackend, '_m', modules)
    h.start(); test.addCleanup(h.stop)
    h = patch.object(S, 'campaigns_lock', side_effect=nullcontext)
    h.start(); test.addCleanup(h.stop)
    return f


def rpc(catalog, auth, authorization, name=None, args=None, method='tools/call'):
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method,
        'params': {} if method == 'tools/list' else {'name': name, 'arguments': args or {}}}).encode()
    headers = HTTPMessage()
    for key, value in {'Host': 'fixture.invalid', 'Content-Type': 'application/json', 'Content-Length': str(len(body)), 'Accept': 'application/json', 'Authorization': authorization}.items():
        headers[key] = value
    handler = object.__new__(Handler)
    handler.headers, handler.path, handler.command, handler.rfile = headers, '/mcp', 'POST', io.BytesIO(body)
    handler.server = SimpleNamespace(public_url='https://fixture.invalid/mcp', allowed_origins=frozenset(),
        server_port=8797, oauth=None, authenticator=auth, catalog=catalog, slots=threading.BoundedSemaphore(12))
    result = []
    handler._send = lambda status, payload=None, headers=None: result.append((status, payload, headers))
    handler.do_POST()
    assert len(result) == 1
    return result[0]


class FixtureSetup(unittest.TestCase):
    def setUp(self):
        self.f = make_fixture(self)
        self.options = public_options('authorize')
        h = patch.object(runtime, 'existing_accounts', side_effect=lambda value: UIDS.copy() if value == UIDS else (_ for _ in ()).throw(ValueError('UID mismatch')))
        h.start(); self.addCleanup(h.stop)
        self.config = {'activation_approved': True, 'auth': self.f.config, 'tenant_databases': {'main': str(self.f.native)},
            'grant_store_path': str(self.f.grants), 'authorize_uids': [1002, 0],
            'backend': {'marketing_root': str(ROOT / 'task_bridge_candidate/native_reference')},
            'personal_task_runtime': self.options}

    def authorizer(self):
        return runtime.build_worker('authorize', self.config)[0]


class RuntimeTests(FixtureSetup):
    def test_code_verification_is_only_request_local_and_nested_callbacks_start_fresh(self):
        seen = []
        def verify(): seen.append('verified')
        with code_request():
            code_check('code', verify); code_check('code', verify)
            with code_request():
                code_check('code', verify); code_check('code', verify)
            code_check('code', verify)
        code_check('code', verify); code_check('code', verify)
        self.assertEqual(len(seen), 4)
    def test_real_existing_authorize_build_is_wrapped_without_node_or_self_data(self):
        with patch('subprocess.Popen', side_effect=AssertionError('Verifier must not launch Node')):
            result, backend = runtime.build_worker('authorize', self.config)
            out = result.dispatch(callback_request(self.f.authorization, 'marketing_task_link_context', 'source', {'task_id': self.f.task_id}), 1002)
        self.assertIsNone(backend)
        self.assertEqual(result.role, 'authorize')
        self.assertIsInstance(result.personal.base, legacy.Worker)
        self.assertEqual(out['packet']['holefmRef'], 'plan:' + self.f.task_id)
        self.assertIsNone(result.personal.sources.backend.node)
        self.assertNotIn('self_data', result.personal.sources.backend.config)
        self.assertNotIn('PRIVATE', json.dumps(out))

    def test_saved_detail_reuses_current_noncritical_error_policy_and_fresh_native_user(self):
        result = self.authorizer()
        source = result.personal.sources
        before = self.f.before()
        with patch.object(WP, 'rule_snapshot', side_effect=AssertionError('Direct strict rules path must not run')):
            packet, _, _ = source.packet(self.f.p, self.f.task_id)
        self.assertEqual(packet['canonical_source_key'], 'rule:review:acct1')
        self.assertEqual(before, self.f.before())
        self.f.user['disabled'] = True
        self.f.update("UPDATE records SET data=? WHERE kind='user' AND id=?", (json.dumps(self.f.user), self.f.user['id']), native=True)
        with self.assertRaises(Fault):
            source.packet(self.f.p, self.f.task_id)

    def test_no_stale_rule_cache_survives_next_source_callback(self):
        source = self.authorizer().personal.sources
        a = source.packet(self.f.p, self.f.task_id)[0]
        self.f.rules['tasks'][0]['title'] = 'Changed saved rule'
        b = source.packet(self.f.p, self.f.task_id)[0]
        self.assertNotEqual(a['source_revision'], b['source_revision'])
        self.assertEqual(b['title'], 'Changed saved rule')

    def test_existing_legacy_authorize_request_still_revalidates_its_original_scope(self):
        result = self.authorizer()
        row = result.dispatch({'authorization': self.f.authorization, 'scope': 'self.tasks.write'}, 1002)
        self.assertEqual(row['subject'], self.f.p.subject)
        self.f.update('UPDATE grants SET revoked=1')
        with self.assertRaises(Fault):
            result.dispatch({'authorization': self.f.authorization, 'scope': 'self.tasks.write'}, 1002)

    def test_company_names_and_unknown_runtime_security_fields_are_rejected(self):
        result = self.authorizer()
        with self.assertRaises(Fault) as error:
            result.dispatch(callback_request(self.f.authorization, 'self_company_assignees', 'admit', {}), 1002)
        self.assertEqual(error.exception.code, 'unknown_tool')
        for extra in [{'company_enabled': True}, {'tenant': 'other'}, {'socket_path': '/tmp/another'}, {'private_key': 'NO'}]:
            config = copy.deepcopy(self.config)
            config['personal_task_runtime'].update(extra)
            with self.assertRaises(ValueError):
                runtime.build_worker('authorize', config)

    def test_disabled_gateway_and_legacy_worker_keep_identity_without_new_sources(self):
        base = object()
        with patch.object(runtime, 'reviewed_guard', side_effect=AssertionError('Must not check/open new sources')):
            self.assertIs(runtime.gateway(base, None, None, None, {}), base)
            config = copy.deepcopy(self.config); config['personal_task_runtime'] = {'enabled': False}
            result, backend = runtime.build_worker('authorize', config)
        self.assertIsInstance(result, legacy.Worker)
        self.assertIsNone(backend)

    def test_runtime_pin_uid_and_existing_peer_drift_rejects_composition(self):
        config = copy.deepcopy(self.config)
        config['personal_task_runtime']['runtime_pins']['personal_runtime_candidate/runtime.py'] = '0' * 64
        with self.assertRaises(Fault):
            runtime.build_worker('authorize', config)
        for change in [{'authorize_uids': [1002, 0, 9999]}, {'personal_task_runtime': {**self.options, 'reviewed_uids': {**UIDS, 'tos_uid': 9999}}}]:
            with self.assertRaises(ValueError):
                runtime.build_worker('authorize', {**self.config, **change})

    def test_factory_rejects_extra_tenant_and_verifier_bridge_credentials(self):
        config = copy.deepcopy(self.config); config['tenant_databases']['other'] = str(self.f.native)
        with self.assertRaises(ValueError):
            runtime.build_worker('authorize', config)
        with patch.dict(os.environ, {'BRIDGE_ADMIN_TOKEN': 'SYNTHETIC_MUST_NOT_BE_USED'}), self.assertRaises(ValueError):
            runtime.build_worker('authorize', self.config)

    def test_existing_fixed_socket_owner_and_server_policies_are_preserved(self):
        a = policy.private_client('authorize', UIDS, lambda: None)
        s = policy.private_client('self', UIDS, lambda: None)
        self.assertEqual((str(a.path), a.socket_owner_uid, a.socket_owner_gid, a.server_uid, a.mode),
            ('/run/hole-mcp-write/authorize.sock', 1002, 0, 1001, 0o660))
        self.assertEqual((str(s.path), s.socket_owner_uid, s.socket_owner_gid, s.server_uid, s.mode),
            ('/run/hole-mcp-write/self.sock', 1001, 1001, 1002, 0o600))

    def test_launcher_retains_composed_authorizer_for_inherited_descriptor(self):
        result = self.authorizer()
        environment = {'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1', 'LISTEN_FDNAMES': 'authorize'}
        inherited = SimpleNamespace(close=lambda: None)
        calls = []
        server = SimpleNamespace(serve_forever=lambda **kw: calls.append('serve'), server_close=lambda: calls.append('close'))
        with patch.object(worker.sys, 'platform', 'linux'), patch.object(worker.socket, 'SO_PEERCRED', 17, create=True), \
                patch.object(worker.socket, 'socket', return_value=inherited) as opened, \
                patch.object(worker, 'build_worker', return_value=(result, None)), \
                patch.object(worker, 'adapt_inherited_server', return_value=server) as adapted:
            worker.run('authorize', self.config, environment=environment)
        opened.assert_called_once_with(fileno=3)
        self.assertIs(adapted.call_args.args[1], result)
        self.assertEqual(adapted.call_args.kwargs['expected_path'], '/run/hole-mcp-write/authorize.sock')
        self.assertEqual(calls, ['serve', 'close'])

    def test_launcher_bad_activation_fails_before_build_or_socket(self):
        environment = {'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1', 'LISTEN_FDNAMES': 'authorize'}
        for env in [{**environment, 'LISTEN_FDS': '2'}, {**environment, 'LISTEN_FDNAMES': 'self'}, {**environment, 'LISTEN_PID': '0'}]:
            with patch.object(worker, 'build_worker', side_effect=AssertionError('Must not build')), patch.object(worker.socket, 'socket', side_effect=AssertionError('Must not open')), self.assertRaises(ValueError):
                worker.run('authorize', self.config, environment=env)


class CurrentMainTests(FixtureSetup):
    def test_current_main_overlay_is_outer_and_only_updates_main_runtime_pin(self):
        main, pins = prepare()
        self.assertEqual((HERE / 'current-main-prepared.py').read_bytes(), main)
        self.assertEqual((HERE / 'current-runtime-pins-prepared.json').read_bytes(), pins)
        baseline = json.loads((BASE / 'oauth_discovery_sources.json').read_text())
        final = json.loads(pins)
        self.assertEqual({name for name in baseline['files'] if baseline['files'][name] != final['files'][name]}, {'__main__.py'})
        text = main.decode()
        self.assertLess(text.index('catalog = build_discovery'), text.index('catalog = compose_personal_gateway'))
        self.assertLess(text.index('catalog = compose_personal_gateway'), text.index('server = MCPHTTPServer'))
        with self.assertRaises(ValueError):
            compose(main, (BASE / 'oauth_discovery_sources.json').read_bytes())

    def test_actual_prepared_main_builds_current_discovery_then_four_personal_gateway(self):
        from cryptography.hazmat.primitives import serialization
        f = self.f
        store = OAuthStore(str(f.grants), initialize=True); store.db.close()
        key = f.root / 'ephemeral-fixture-key.pem'
        key.write_bytes(f.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        config = {'auth': f.config, 'public_url': f.config['audience'], 'backend': {'marketing_root': self.config['backend']['marketing_root'], 'enable_marketing_mutations': True},
            'oauth': {'enabled': True, 'issuer': f.config['issuer'], 'resource': f.config['audience'], 'client_id': 'fixture-client',
                'redirect_uris': self.options['redirect_uris'], 'scopes': sorted(V8_SCOPES), 'tenant_databases': {'main': str(f.native)},
                'private_key_path': str(key), 'grant_store_path': str(f.grants)}, 'oauth_scope_discovery': {'enabled': True},
            'personal_task_runtime': public_options('gateway')}
        target = f.root / 'synthetic-existing-config.json'; target.write_text(json.dumps(config))
        captured = []
        class UnopenedServer:
            def __init__(self, address, catalog, authenticator, **kw):
                captured.append((address, catalog, authenticator, kw))
            def serve_forever(self, **kw): pass
            def server_close(self): pass
        namespace = {'__name__': 'hole_mcp._personal_prepared_main_fixture', '__package__': 'hole_mcp'}
        exec(compile(prepare()[0], str(HERE / 'current-main-prepared.py'), 'exec'), namespace)
        namespace['MCPHTTPServer'] = UnopenedServer
        with patch.object(sys, 'argv', ['personal-main', '--config', str(target)]), patch('socket.socket', side_effect=AssertionError('No OS sockets')):
            namespace['main']()
        address, catalog, auth, _ = captured[0]
        self.addCleanup(captured[0][3]['oauth'].store.db.close)
        self.assertEqual(address, ('127.0.0.1', 8797))
        self.assertIsInstance(catalog, runtime.PersonalCatalog)
        self.assertIsInstance(catalog.base, DiscoveryCatalog)
        status, payload, _ = rpc(catalog, auth, f.authorization, method='tools/list')
        names = {tool['name'] for tool in payload['result']['tools']}
        self.assertTrue(policy.PERSONAL <= names)
        self.assertFalse(any(name.startswith('self_company_') for name in names))
        with closing(sqlite3.connect(f.grants)) as database:
            before = [tuple(row) for row in database.execute('SELECT * FROM grants')]
        old = f.token(scope=' '.join(sorted(OLD_READ_SCOPES)))
        status, payload, _ = rpc(catalog, auth, old, 'marketing_task_update', {})
        self.assertEqual(status, 200)
        self.assertIn('mcp/www_authenticate', payload['result']['_meta'])
        self.assertIn('marketing.tasks.write', payload['result']['_meta']['mcp/www_authenticate'][0])
        with closing(sqlite3.connect(f.grants)) as database:
            self.assertEqual([tuple(row) for row in database.execute('SELECT * FROM grants')], before)


class FullPersonalPipeTests(unittest.TestCase):
    def setUp(self):
        node = shutil.which('node')
        env = {k: v for k, v in os.environ.items() if k.upper() in {'PATH', 'SYSTEMROOT', 'TEMP', 'TMP', 'LANG'}}
        self.helper = subprocess.Popen([node, '--disable-warning=ExperimentalWarning', str(HERE / 'native_fixture.mjs')], cwd=ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        def cleanup():
            try: self.helper.communicate(b'x', timeout=10)
            except (OSError, subprocess.TimeoutExpired): self.helper.kill(); self.helper.wait(timeout=2)
        self.addCleanup(cleanup)
        raw = self.helper.stdout.readline(100000)
        self.assertTrue(raw, 'Synthetic native fixture initialization failed')
        native = json.loads(raw)
        self.f = make_fixture(self, native['account_id'])
        f = self.f
        h = patch.object(runtime, 'existing_accounts', return_value=UIDS.copy()); h.start(); self.addCleanup(h.stop)
        authorizer_config = {'auth': f.config, 'tenant_databases': {'main': str(f.native)}, 'grant_store_path': str(f.grants), 'authorize_uids': [1002, 0],
            'backend': {'marketing_root': str(ROOT / 'task_bridge_candidate/native_reference')}, 'personal_task_runtime': public_options('authorize')}
        self.authorizer, _ = runtime.build_worker('authorize', authorizer_config)
        self_config = {'auth': f.config, 'authorize_socket': '/run/hole-mcp-write/authorize.sock', 'delegate_uids': [1001], 'source_pins': {},
            'backend': {'node': {'self_root': str(ROOT / 'full_shared_patch/self'), 'self_data': native['config']['selfData']}}, 'personal_task_runtime': public_options('self')}
        # Existing source_guard binds /opt paths on Linux. Fixture substitutes
        # only that OS path binding with the same reviewed synthetic-code guard.
        with patch.object(legacy, 'source_guard', side_effect=lambda role, pins: runtime.reviewed_guard(self_config['personal_task_runtime'])):
            self.writer, self.backend = runtime.build_worker('self', self_config)
        self.addCleanup(self.backend.close)
        self.frames = []
        def port(client, row):
            parsed = decode(frame(row, MAX_REQUEST), MAX_REQUEST)
            self.frames.append((ROLE.get(), str(client.path), parsed))
            name = 'authorize' if str(client.path).endswith('authorize.sock') else 'self'
            marker = ROLE.set(name)
            try: return (self.authorizer if name == 'authorize' else self.writer).dispatch(parsed, 1002 if name == 'authorize' else 1001)
            finally: ROLE.reset(marker)
        h = patch('task_bridge_transport_candidate.clients.PinnedUnixClient.request', port); h.start(); self.addCleanup(h.stop)
        base_backend = SourceReadBackend(authorizer_config['backend'], self.authorizer.personal.access, self.authorizer.personal.sources.users)
        self.addCleanup(base_backend.close)
        base = Catalog(base_backend)
        broker = SimpleNamespace(sso=f.sso, config={'issuer': f.config['issuer'], 'resource': f.config['audience'], 'client_id': 'fixture-client',
            'redirect_uris': authorizer_config['personal_task_runtime']['redirect_uris'], 'grant_store_path': str(f.grants)})
        self.catalog = runtime.gateway(base, base_backend, f.access.auth, broker, {'public_url': f.config['audience'], 'personal_task_runtime': public_options('gateway')})
        self.node_rows = []
        actual_send = self.writer.personal.service.self._send
        def send(stream, row): self.node_rows.append(row); return actual_send(stream, row)
        self.writer.personal.service.self._send = send

    def invoke(self, name, args):
        status, payload, _ = rpc(self.catalog, self.f.access.auth, self.f.authorization, name, args)
        self.assertEqual(status, 200)
        self.assertFalse(payload['result']['isError'], payload['result'])
        return payload['result']['structuredContent']

    def add(self):
        context = self.invoke('marketing_task_link_context', {'task_id': self.f.task_id})
        return self.invoke('marketing_task_add_to_self', {'task_id': self.f.task_id, 'expected_source_revision': context['source']['source_revision'],
            'expected_revision': context['self']['revision'], 'request_id': 'runtime-add', 'reason': 'Explicit synthetic personal Add'})

    def test_actual_build_factories_current_http_authorizer_self_native_add_and_plan(self):
        before = self.f.before()
        linked = self.add()
        self.assertTrue(linked['created'])
        task = linked['task']['self_task_id']
        context = self.invoke('self_linked_task_context', {'self_task_id': task})
        args = {'self_task_id': task, 'patch': {'deadline': '2026-10-21', 'plannedWeekStart': '2026-10-19'},
            'expected_revision': context['self']['revision'], 'request_id': 'runtime-plan', 'reason': 'Explicit synthetic personal schedule'}
        planned = self.invoke('self_linked_task_plan', args)
        self.assertEqual(planned['task']['deadline'], '2026-10-21')
        self.assertFalse(planned['marketing_changed']); self.assertFalse(planned['calendar_action_performed'])
        self.assertEqual(before, self.f.before())
        self.assertNotIn(self.f.authorization, json.dumps(self.node_rows))
        self.assertNotIn('PRIVATE', json.dumps(self.node_rows))
        self.assertTrue(any(path.endswith('self.sock') and row.get('name') == 'marketing_task_add_to_self' for _, path, row in self.frames))
        self.assertFalse(any('marketing.sock' in path for _, path, _ in self.frames))
        self.assertFalse(hasattr(self.writer.personal.service.access, 'reader'))

    def test_original_grant_revocation_after_context_is_denied_without_native_add(self):
        context = self.invoke('marketing_task_link_context', {'task_id': self.f.task_id})
        self.f.update('UPDATE grants SET revoked=1')
        status, payload, _ = rpc(self.catalog, self.f.access.auth, self.f.authorization, 'marketing_task_add_to_self',
            {'task_id': self.f.task_id, 'expected_source_revision': context['source']['source_revision'], 'expected_revision': context['self']['revision'],
             'request_id': 'revoked-runtime-add', 'reason': 'Synthetic revocation'})
        self.assertEqual(status, 401)
        self.f.update('UPDATE grants SET revoked=0')
        self.assertFalse(self.invoke('marketing_task_link_context', {'task_id': self.f.task_id})['self']['existing'])


@unittest.skipUnless(sys.platform == 'linux', 'Actual inherited Linux descriptors/sandbox are unavailable on Windows')
class LinuxStartupTests(unittest.TestCase):
    def test_existing_uid_names_match_reviewed_local_accounts(self):
        import pwd
        reviewed = {prefix + suffix: value for account, prefix in [('hole-mcp', 'hole_mcp'), ('tos', 'tos')]
            for suffix, value in [('_uid', pwd.getpwnam(account).pw_uid), ('_gid', pwd.getpwnam(account).pw_gid)]}
        self.assertEqual(policy.existing_accounts(reviewed), reviewed)


if __name__ == '__main__': unittest.main()
