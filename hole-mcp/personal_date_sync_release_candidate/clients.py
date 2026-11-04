"""Fixed-role clients. Gateway relays exactly one saved-date callback type."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import PurePosixPath
import socket
import sys
import time

from hole_mcp.security import Fault
from task_bridge_transport_candidate.clients import PinnedUnixClient
from .stream_peer import AuthenticatedStream, WorkerPolicy
from .protocol import NS, MAX, CALLBACK_LIMIT, AUTH_OPS, SELF_STREAM, closed, decode, frame, envelope, bound, same, source_proof, source_receipt, result, fail, principal_from_wire


class ClientChannel:
    def __init__(self, stream):
        self.stream = stream
    def send(self, row):
        self.stream.send_bytes(frame(row, MAX))
    def receive(self):
        return decode(self.stream.receive_bytes(), MAX)


class PinnedEndpoint:
    """Unconnected existing socket; no binds, listener/permission creation."""
    def __init__(self, role, *, gateway_uid, gateway_gid, self_uid, authorize_uid,
                 check_sources, timeout=28, root_marketing_approved=False):
        if (role not in {'self', 'marketing', 'authorize'} or
            any(type(value) is not int or value <= 0 for value in (gateway_uid, gateway_gid, self_uid, authorize_uid))
            or not callable(check_sources) or not 1 <= timeout <= 30):
            raise ValueError('Exact existing role/source policy required')
        self.path = PurePosixPath('/run/hole-mcp-write/' + role + '.sock')
        self.socket_owner_uid = self_uid if role == 'authorize' else gateway_uid
        self.socket_owner_gid = 0 if role == 'authorize' else gateway_gid
        self.mode = 0o660 if role == 'authorize' else 0o600
        self.parent_owner_uid = 0
        uid = {'authorize': authorize_uid, 'self': self_uid, 'marketing': 0}[role]
        self.worker = WorkerPolicy(role, uid, root_marketing_approved=root_marketing_approved)
        self.check_sources, self.timeout = check_sources, timeout
    _socket_proof = PinnedUnixClient._socket_proof

    @contextmanager
    def open(self, *, deadline=None):
        if sys.platform != 'linux':
            fail('unix_transport_unavailable', 503)
        limit = time.monotonic() + self.timeout
        if deadline is not None:
            limit = min(limit, deadline)
        self.check_sources()
        proof = self._socket_proof()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(max(.001, limit - time.monotonic()))
                connection.connect(str(self.path))
                def check():
                    if self._socket_proof() != proof:
                        fail('private_peer_rejected')
                    self.check_sources()
                stream = AuthenticatedStream(connection, self.worker, check, limit, limit=MAX)
                stream.authenticate()
                yield ClientChannel(stream)
                check()
        except (OSError, ValueError):
            fail('task_worker_unavailable', 503)

    def request(self, row, *, deadline=None):
        with self.open(deadline=deadline) as channel:
            channel.send(row)
            return channel.receive()


class AuthorizerClient:
    def __init__(self, endpoint):
        self.endpoint = endpoint
        self._session = ContextVar('personal_date_authorizer_session', default=None)
    @contextmanager
    def session(self):
        """Prove/connect before the native writer guard; reuse only this fd.

        The existing write guard forbids any new Unix connection. No exception
        is added to it. The session cannot request a Marketing read/lock.
        """
        if self._session.get() is not None:
            fail('nested_authority_session', 503)
        e = bound()
        if e['name'] != 'self_linked_task_sync_date':
            fail('source_callback_forbidden')
        with self.endpoint.open(deadline=e['deadline']) as channel:
            channel.send({'bridge': NS, 'kind': 'authority_session', 'envelope': e})
            if result(channel.receive(), e['call_id']) != {'session_open': True}:
                fail('private_protocol_invalid', 503)
            state = {'channel': channel, 'envelope': e, 'requests': 0}
            marker = self._session.set(state)
            try:
                yield
            finally:
                self._session.reset(marker)
                # Closing a session cannot hide a committed effect or replace
                # an original failure. The socket is closed on context exit.
                try:
                    channel.send({'bridge': NS, 'kind': 'authority_close', 'envelope': e})
                    result(channel.receive(), e['call_id'])
                except (Fault, OSError):
                    pass
    def call(self, op, args=None):
        if op not in AUTH_OPS:
            fail('private_protocol_invalid', 400)
        e = bound()
        request = {'bridge': NS, 'kind': 'authority', 'envelope': e, 'op': op, 'arguments': args or {}}
        session = self._session.get()
        if session is None:
            row = self.endpoint.request(request, deadline=e['deadline'])
        else:
            if op not in {'admit', 'current', 'current_actor'} or e != session['envelope']:
                fail('private_request_binding')
            session['requests'] += 1
            if session['requests'] > CALLBACK_LIMIT:
                fail('private_callback_bound', 503)
            session['channel'].send(request)
            row = session['channel'].receive()
        return result(row, e['call_id'])


class RemoteAccess:
    """No local signing keys, SSO paths, grant store or bearer parser."""
    def __init__(self, client, resource):
        self.client, self.config = client, {'audience': resource}
    def admit(self):
        row = self.client.call('admit')
        closed(row, {'principal', 'identity'})
        same(bound()['identity'], row['identity'])
        return principal_from_wire(row['principal']), row['identity']
    def current(self, p):
        actual, identity = self.admit()
        if actual != p:
            fail('identity_binding_mismatch')
        return identity
    def principal_for(self, identity):
        p, current = self.admit()
        same(identity, current)
        return p
    def eligible_scopes(self, p):
        row = self.client.call('eligible')
        closed(row, {'principal', 'eligible_scopes'})
        if principal_from_wire(row['principal']) != p:
            fail('identity_binding_mismatch')
        return frozenset(row['eligible_scopes'])


class RemoteSources:
    def __init__(self, access):
        self.access = access
    def current_actor(self, p):
        self.access.current(p)
        return self.access.client.call('current_actor')
    def packet(self, p, task_id):
        self.access.current(p)
        row = self.access.client.call('source', {'task_id': task_id})
        closed(row, {'packet', 'team', 'source'})
        return row['packet'], row['team'], row['source']
    def native_team(self, p):
        self.access.current(p)
        return self.access.client.call('native_team')
    def team(self, p):
        fail('personal_scope_required')


class NativeMarketingSources:
    def __init__(self, backend, access, check_sources):
        self.backend, self.access, self.guard = backend, access, check_sources
    def check(self):
        self.guard()
    def current_actor(self, p):
        return self.access.client.call('current_actor')


class SelfSourceCallback:
    """Same-stream callback; the Self role cannot connect to Marketing."""
    def __call__(self, identity, **proof):
        e = bound()
        same(e['identity'], identity)
        source_proof(e, proof)
        state = SELF_STREAM.get()
        if state is None:
            fail('source_relay_unavailable', 503)
        state['sequence'] += 1
        sequence = state['sequence']
        if sequence > CALLBACK_LIMIT:
            fail('private_callback_bound', 503)
        channel = state['channel']
        channel.send({'bridge': NS, 'kind': 'source_date_commit', 'call_id': e['call_id'],
            'sequence': sequence, 'proof': proof})
        row = channel.receive()
        if (not isinstance(row, dict) or row.get('bridge') != NS or row.get('kind') != 'callback_result'
            or row.get('call_id') != e['call_id'] or row.get('sequence') != sequence or type(row.get('ok')) is not bool):
            fail('private_protocol_invalid', 503)
        closed(row, {'bridge', 'kind', 'call_id', 'sequence', 'ok', 'data'} if row['ok'] else
            {'bridge', 'kind', 'call_id', 'sequence', 'ok', 'code', 'status'})
        if not row['ok']:
            if not isinstance(row['code'], str) or type(row['status']) is not int:
                fail('private_protocol_invalid', 503)
            fail(row['code'], row['status'])
        return source_receipt(e, proof, row['data'])


class GatewayRelay:
    def __init__(self, self_endpoint, marketing_endpoint, check_sources):
        self.self_endpoint, self.marketing_endpoint, self.guard = self_endpoint, marketing_endpoint, check_sources
    def invoke(self, e, phase):
        envelope(e)
        self.guard()
        with self.self_endpoint.open(deadline=e['deadline']) as channel:
            channel.send({'bridge': NS, 'kind': 'invoke', 'envelope': e})
            for sequence in range(1, CALLBACK_LIMIT + 2):
                row = channel.receive()
                self.guard()
                if isinstance(row, dict) and row.get('kind') == 'result':
                    return result(row, e['call_id'])
                closed(row, {'bridge', 'kind', 'call_id', 'sequence', 'proof'})
                if (row['bridge'] != NS or row['kind'] != 'source_date_commit' or row['call_id'] != e['call_id']
                    or type(row['sequence']) is not int or row['sequence'] != sequence or sequence > CALLBACK_LIMIT):
                    fail('private_protocol_invalid', 503)
                proof = source_proof(e, row['proof'])
                phase['started'] = True
                try:
                    response = self.marketing_endpoint.request({'bridge': NS, 'kind': 'source_commit',
                        'envelope': e, 'proof': proof}, deadline=e['deadline'])
                    data = result(response, e['call_id'])
                    if isinstance(data, dict) and data.get('phase_only') is True and data.get('source_committed') is True:
                        phase['source_committed'] = True
                        fail(data.get('code', 'authority_changed'), 403)
                    data = source_receipt(e, proof, data)
                    phase['source_committed'] = True
                    answer = {'bridge': NS, 'kind': 'callback_result', 'call_id': e['call_id'],
                        'sequence': sequence, 'ok': True, 'data': data}
                except Fault as error:
                    answer = {'bridge': NS, 'kind': 'callback_result', 'call_id': e['call_id'],
                        'sequence': sequence, 'ok': False, 'code': error.code, 'status': error.status}
                channel.send(answer)
            fail('private_callback_bound', 503)
