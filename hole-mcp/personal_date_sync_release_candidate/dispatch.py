"""Closed additive role dispatch; legacy tools delegate through r4 unchanged."""
from contextlib import contextmanager
from copy import deepcopy
import secrets
import socketserver
import time

from hole_mcp.security import Fault
from hole_mcp.write_transport import request_authorization
from personal_runtime_candidate.leases import code_request
from personal_date_sync_domain_candidate.contracts import TOOLS, NAMES, validate
from personal_date_sync_domain_candidate.service import PersonalDateService
from .protocol import NS, MAX, CALLBACK_LIMIT, AUTH_OPS, BOUND, SELF_STREAM, closed, envelope, same, digest, normalized, principal_wire, wire_ok, wire_fault, source_proof, source_receipt, phase_result, fail, decode, frame


@contextmanager
def original(e):
    marker = BOUND.set(deepcopy(e))
    bearer = request_authorization.set(e['authorization'])
    try:
        yield
    finally:
        request_authorization.reset(bearer)
        BOUND.reset(marker)


def initial(dispatch, peer):
    if type(peer) is not int or peer not in dispatch.allowed_uids:
        fail('forbidden')


class AuthorizerDispatch:
    def __init__(self, base, access, sources, guard, *, enabled=False):
        self.base, self.access, self.sources, self.guard, self.enabled = base, access, sources, guard, enabled
        self.role = 'authorize'
        self.authorize_uids, self.delegate_uids = base.authorize_uids, base.delegate_uids
        self.allowed_uids = self.authorize_uids

    def dispatch(self, row, peer):
        if not isinstance(row, dict) or row.get('bridge') != NS:
            return self.base.dispatch(row, peer)
        initial(self, peer)
        if not self.enabled:
            fail('activation_required')
        closed(row, {'bridge', 'kind', 'envelope', 'op', 'arguments'})
        e = envelope(row['envelope'])
        self.guard()
        if row['kind'] != 'authority' or row['op'] not in AUTH_OPS:
            fail('private_protocol_invalid', 400)
        op, args = row['op'], row['arguments']
        if op == 'source':
            import re
            closed(args, {'task_id'})
            if not isinstance(args['task_id'], str) or not re.fullmatch(r'wp_[a-f0-9]{24}', args['task_id']):
                fail('private_protocol_invalid', 400)
        elif args != {}:
            fail('private_protocol_invalid', 400)
        with original(e):
            p = self.access.auth.authenticate(e['authorization'])
            if not p.allowed_tools or e['name'] not in p.allowed_tools:
                fail('tool_not_granted')
            tool = next(tool for tool in TOOLS if tool['name'] == e['name'])
            for scope in (['marketing.read', 'self.read'] if op == 'eligible' else tool['scopes']):
                p.require(scope)
            self.sources.current_actor(p)
            identity = self.access.current(p)
            same(e['identity'], identity)
            if op in {'admit', 'current'}:
                return {'principal': principal_wire(p), 'identity': identity}
            if op == 'current_actor':
                return self.sources.current_actor(p)
            if op == 'eligible':
                return {'principal': principal_wire(p), 'eligible_scopes': sorted(self.access.eligible_scopes(p))}
            if op == 'source':
                packet, team, source = self.sources.packet(p, args['task_id'])
                return {'packet': packet, 'team': team, 'source': source}
            if op == 'native_team':
                return self.sources.native_team(p)
            fail('private_protocol_invalid', 400)


class SelfDispatch:
    def __init__(self, base, service, guard, *, enabled=False):
        self.base, self.service, self.guard, self.enabled = base, service, guard, enabled
        self.role = 'self'
        self.authorize_uids, self.delegate_uids = base.authorize_uids, base.delegate_uids
        self.allowed_uids = self.delegate_uids

    def dispatch_stream(self, row, peer, channel):
        initial(self, peer)
        if not self.enabled:
            fail('activation_required')
        closed(row, {'bridge', 'kind', 'envelope'})
        e = envelope(row['envelope'])
        self.guard()
        if row['kind'] != 'invoke':
            fail('private_protocol_invalid', 400)
        with original(e):
            marker = SELF_STREAM.set({'channel': channel, 'sequence': 0})
            try:
                p, identity = self.service.access.admit()
                same(e['identity'], identity)
                return self.service.invoke(p, e['name'], e['arguments'])
            finally:
                SELF_STREAM.reset(marker)

    def dispatch(self, row, peer):
        if not isinstance(row, dict) or row.get('bridge') != NS:
            return self.base.dispatch(row, peer)
        fail('source_relay_stream_required', 503)


class MarketingDispatch:
    def __init__(self, base, access, source_commit, guard, *, enabled=False, root_marketing_approved=False):
        self.base, self.access, self.source_commit, self.guard, self.enabled = base, access, source_commit, guard, enabled
        self.role = 'marketing'
        self.authorize_uids, self.delegate_uids = base.authorize_uids, base.delegate_uids
        self.allowed_uids = self.delegate_uids
        self.root_marketing_approved = root_marketing_approved

    def dispatch(self, row, peer):
        if not isinstance(row, dict) or row.get('bridge') != NS:
            return self.base.dispatch(row, peer)
        initial(self, peer)
        if not self.enabled:
            fail('activation_required')
        closed(row, {'bridge', 'kind', 'envelope', 'proof'})
        e = envelope(row['envelope'])
        self.guard()
        if row['kind'] != 'source_commit':
            fail('private_protocol_invalid', 400)
        proof = source_proof(e, row['proof'])
        with original(e):
            # Prove the fixed authorizer and establish its one bounded session
            # BEFORE the unchanged native writer guard rejects new connects.
            with self.access.client.session():
                p, identity = self.access.admit()
                same(e['identity'], identity)
                receipt = source_receipt(e, proof, self.source_commit.commit(identity, **proof))
                try:
                    self.access.current(p)
                except Fault as error:
                    return {'phase_only': True, 'source_committed': True,
                        'request_id': e['arguments']['request_id'], 'code': error.code}
                return receipt


class GatewayService(PersonalDateService):
    def __init__(self, access, sources, relay, *, enabled=False):
        super().__init__(access, sources, object(), relay, enabled=enabled)
    def invoke(self, p, name, args):
        tool = validate(name, args)
        if not self.available(name):
            fail('activation_required')
        if not p.allowed_tools or name not in p.allowed_tools:
            fail('tool_not_granted')
        for scope in tool['scopes']:
            p.require(scope)
        self.sources.current_actor(p)
        identity = self.access.current(p)
        args = normalized(name, args)
        e = {'call_id': secrets.token_hex(16), 'authorization': request_authorization.get(),
            'name': name, 'arguments': args, 'arguments_digest': digest(args),
            'identity': identity, 'deadline': time.monotonic() + 28}
        envelope(e)
        phase = {'started': False, 'source_committed': None}
        try:
            value = self.personal.invoke(e, phase)
            self.access.current(p)
            if isinstance(value, dict) and value.get('retry_same_request') and phase['source_committed'] is True:
                value = {**value, 'source_committed': True}
            return value
        except Fault as error:
            if name == 'self_linked_task_sync_date' and phase['started']:
                return phase_result(e, phase, error.code)
            raise


def serve_channel(dispatch, channel, peer, row=None):
    """The outer Linux handler supplies a kernel-authenticated caller UID."""
    with code_request():
        initial(dispatch, peer)
        dispatch.guard()
        row = channel.receive() if row is None else row
        raw_envelope = row.get('envelope') if isinstance(row, dict) else None
        call_id = raw_envelope.get('call_id', '') if isinstance(raw_envelope, dict) else ''
        try:
            if not isinstance(row, dict) or row.get('bridge') != NS:
                try:
                    channel.send({'ok': True, 'data': dispatch.base.dispatch(row, peer)})
                except Fault as error:
                    channel.send({'ok': False, 'code': error.code, 'status': error.status, 'error': str(error)})
                return
            e = envelope(row.get('envelope'))
            if hasattr(channel, 'deadline'):
                channel.deadline = min(channel.deadline, e['deadline'])
            if dispatch.role == 'authorize' and row.get('kind') == 'authority_session':
                serve_authority_session(dispatch, channel, peer, row, e)
                return
            data = dispatch.dispatch_stream(row, peer, channel) if dispatch.role == 'self' else dispatch.dispatch(row, peer)
            dispatch.guard()
            channel.send(wire_ok(call_id, data))
        except Fault as error:
            channel.send(wire_fault(call_id, error))
        except Exception:
            channel.send({'bridge': NS, 'kind': 'result', 'call_id': call_id,
                'ok': False, 'code': 'task_rejected', 'status': 503})


def serve_authority_session(dispatch, channel, peer, row, e):
    """Fixed original request, root source role, no source reads in this loop."""
    closed(row, {'bridge', 'kind', 'envelope'})
    if peer != 0 or e['name'] != 'self_linked_task_sync_date':
        fail('forbidden')
    dispatch.dispatch({'bridge': NS, 'kind': 'authority', 'envelope': e, 'op': 'admit', 'arguments': {}}, peer)
    channel.send(wire_ok(e['call_id'], {'session_open': True}))
    for count in range(CALLBACK_LIMIT + 1):
        request = channel.receive()
        if not isinstance(request, dict) or request.get('bridge') != NS or request.get('envelope') != e:
            fail('private_request_binding')
        envelope(request['envelope'])
        dispatch.guard()
        if request.get('kind') == 'authority_close':
            closed(request, {'bridge', 'kind', 'envelope'})
            channel.send(wire_ok(e['call_id'], {'session_closed': True}))
            return
        if count == CALLBACK_LIMIT or request.get('kind') != 'authority' or request.get('op') not in {'admit', 'current', 'current_actor'}:
            fail('private_callback_bound', 503)
        data = dispatch.dispatch(request, peer)
        channel.send(wire_ok(e['call_id'], data))
    fail('private_callback_bound', 503)


class ServerChannel:
    def __init__(self, connection, guard, deadline, limit=260000):
        self.connection, self.guard, self.deadline, self.limit = connection, guard, deadline, limit
    def fresh(self):
        from .stream_peer import remaining
        remaining(self.connection, self.deadline)
        self.guard()
    def send(self, row):
        self.fresh()
        self.connection.sendall(frame(row, self.limit))
    def raw_line(self, limit=None):
        self.fresh()
        limit = self.limit if limit is None else limit
        raw = bytearray()
        # recv(MSG_PEEK) avoids makefile read-ahead across the proof boundary.
        import socket
        while True:
            self.fresh()
            peek = self.connection.recv(min(65536, limit + 1 - len(raw)), socket.MSG_PEEK)
            if not peek:
                fail('private_protocol_invalid', 400)
            take = peek.index(b'\n') + 1 if b'\n' in peek else len(peek)
            block = self.connection.recv(take)
            if not block:
                fail('private_protocol_invalid', 400)
            raw.extend(block)
            if len(raw) > limit:
                fail('private_size_bound', 413)
            if raw.endswith(b'\n'):
                return bytes(raw)
    def receive(self):
        return decode(self.raw_line(), self.limit)


class RelayHandler(socketserver.BaseRequestHandler):
    def handle(self):
        import socket
        import struct
        import sys
        from .stream_peer import HELLO, worker_hello
        if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
            return
        peer_tuple = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        peer = peer_tuple[1]
        worker = self.server.worker
        try:
            initial(worker, peer)
            def guard():
                now = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if now != peer_tuple:
                    fail('private_peer_rejected')
                initial(worker, peer)
                worker.guard()
            channel = ServerChannel(self.request, guard, time.monotonic() + 20)
            with code_request():
                # Read at most the bounded first frame. Legacy JSON remains the
                # existing protocol; opt-in prelude contains no private data.
                raw = channel.raw_line(MAX)
                if raw.startswith(HELLO[:-1]):
                    worker_hello(self.request, raw, peer_uid=peer, allowed_uids=worker.allowed_uids,
                        role=worker.role, check_sources=guard,
                        root_marketing_approved=getattr(worker, 'root_marketing_approved', False))
                    raw = channel.raw_line(MAX)
                serve_channel(worker, channel, peer, decode(raw, MAX))
        except (Fault, OSError, ValueError):
            return


def adapt_inherited_server(existing_socket, dispatch, *, role, descriptor_name, expected_path):
    import socket
    import sys
    if (sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED')
        or role not in {'authorize', 'self', 'marketing'} or dispatch.role != role
        or descriptor_name != role or expected_path != f'/run/hole-mcp-write/{role}.sock'
        or existing_socket.family != socket.AF_UNIX or existing_socket.type & socket.SOCK_STREAM != socket.SOCK_STREAM
        or existing_socket.getsockname() != expected_path or not existing_socket.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)):
        raise ValueError('Exact existing approved inherited role descriptor required')
    from hole_mcp.write_worker import Server
    server = Server(expected_path, dispatch, inherited=existing_socket)
    server.RequestHandlerClass = RelayHandler
    return server
