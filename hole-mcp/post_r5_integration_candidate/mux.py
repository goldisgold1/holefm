"""Exact namespace routing over existing fd3 roles and unchanged r5 proof.

No namespace, handler, module, socket, role or peer policy comes from a tool.
The constructor receives fixed internal route instances only at startup.
"""
from dataclasses import dataclass
import socketserver
import time

from hole_mcp.security import Fault
from personal_runtime_candidate.leases import code_request
from personal_date_sync_release_candidate.protocol import NS as DATE_NS, MAX, decode, frame
from personal_date_sync_release_candidate.dispatch import ServerChannel, serve_channel as serve_date
from personal_date_sync_release_candidate.stream_peer import HELLO, worker_hello

COMPANY_NS = 'hole-mcp-company-tasks.v1'
PRODUCTION_NS = 'hole-mcp-production-workflow.v1'
OPTIONAL = frozenset({COMPANY_NS, PRODUCTION_NS})


def fail(code, status=403):
    raise Fault(code, 'The reviewed private integration request was rejected', status)


def select_namespace(row):
    """Accept each reviewed protocol's exact discriminator, without aliases."""
    if not isinstance(row, dict): fail('private_protocol_invalid', 400)
    if 'bridge' in row and 'namespace' in row: fail('private_protocol_invalid', 400)
    if 'namespace' in row:
        if row['namespace'] != PRODUCTION_NS: fail('private_protocol_invalid', 400)
        return PRODUCTION_NS
    namespace = row.get('bridge')
    if namespace is not None and not isinstance(namespace, str): fail('private_protocol_invalid', 400)
    if namespace == PRODUCTION_NS: fail('private_protocol_invalid', 400)
    return namespace


def peer_policy(worker):
    if worker.role not in {'authorize', 'self', 'marketing'}:
        raise ValueError('Existing exact private role required')
    authorize = frozenset(worker.authorize_uids)
    delegate = frozenset(worker.delegate_uids)
    allowed = authorize if worker.role == 'authorize' else delegate
    if (not allowed or any(type(uid) is not int or uid < 0 for uid in allowed)
        or getattr(worker, 'allowed_uids', allowed) != allowed):
        raise ValueError('Exact existing role peer policy required')
    return authorize, delegate, allowed


@dataclass(frozen=True)
class Route:
    namespace: str
    worker: object
    serve: object


class MergedWorker:
    def __init__(self, base, routes=(), *, check_sources, date_enabled=False):
        if not isinstance(routes, tuple) or len(routes) > 2 or not callable(check_sources) or type(date_enabled) is not bool:
            raise ValueError('Fixed internal namespace tuple and source guard required')
        self.legacy, self.role = base, base.role
        self.authorize_uids, self.delegate_uids, self.allowed_uids = peer_policy(base)
        self.routes, self._guard = {}, check_sources
        self.date_enabled = date_enabled
        if date_enabled and (not hasattr(base, 'allowed_uids') or self.role == 'self' and not callable(getattr(base, 'dispatch_stream', None))):
            raise ValueError('Actual enabled r5 date dispatcher required')
        self.root_marketing_approved = getattr(base, 'root_marketing_approved', False)
        for route in routes:
            if (type(route) is not Route or route.namespace not in OPTIONAL or route.namespace in self.routes
                or not callable(route.serve) or route.worker.role != self.role
                or peer_policy(route.worker) != (self.authorize_uids, self.delegate_uids, self.allowed_uids)
                or not callable(getattr(route.worker, 'guard', None))
                or self.role == 'marketing' and route.namespace == COMPANY_NS):
                raise ValueError('Exact reviewed same-role namespace handler required')
            self.routes[route.namespace] = route
        self.guard()

    def guard(self):
        self._guard()
        guard = getattr(self.legacy, 'guard', getattr(self.legacy, 'check_sources', None))
        if callable(guard): guard()
        for route in self.routes.values(): route.worker.guard()

    def dispatch(self, row, peer):
        """One-frame internal path; date Self streams use serve_mux instead."""
        initial(self, peer); self.guard()
        namespace = select_namespace(row)
        if namespace in self.routes:
            return self.routes[namespace].worker.dispatch(row, peer)
        if namespace in OPTIONAL or namespace == DATE_NS and not self.date_enabled: fail('activation_required')
        return self.legacy.dispatch(row, peer)


def initial(worker, peer):
    if type(peer) is not int or peer not in worker.allowed_uids: fail('forbidden')


def serve_mux(worker, channel, peer, row=None):
    """Route before wrapper delegation, preserving date sessions and legacy RPC."""
    with code_request():
        initial(worker, peer); worker.guard()
        row = channel.receive() if row is None else row
        namespace = select_namespace(row)
        if namespace == DATE_NS and worker.date_enabled:
            return serve_date(worker.legacy, channel, peer, row)
        route = worker.routes.get(namespace) if isinstance(namespace, str) else None
        if route is not None:
            result = route.serve(route.worker, channel, peer, row)
            worker.guard()
            return result
        # Unknown/disabled namespaces are never executed through a privileged
        # outer wrapper. Legacy uses the exact current r5 dispatch object.
        try:
            if namespace in OPTIONAL or namespace == DATE_NS: fail('activation_required')
            data = worker.legacy.dispatch(row, peer)
            worker.guard()
            response = {'ok': True, 'data': data}
        except Fault as error:
            response = {'ok': False, 'code': error.code, 'status': error.status, 'error': str(error)}
        except Exception:
            response = {'ok': False, 'code': 'private_operation_rejected', 'status': 503,
                'error': 'The private operation was rejected; retain its request ID'}
        channel.send(response)


class MuxHandler(socketserver.BaseRequestHandler):
    def handle(self):
        import socket
        import struct
        import sys
        if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'): return
        worker = self.server.worker
        identity = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        peer = identity[1]
        try:
            initial(worker, peer)
            def guard():
                current = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if current != identity: fail('private_peer_rejected')
                initial(worker, peer); worker.guard()
            channel = ServerChannel(self.request, guard, time.monotonic() + 20)
            with code_request():
                raw = channel.raw_line(MAX)
                if raw.startswith(HELLO[:-1]):
                    worker_hello(self.request, raw, peer_uid=peer, allowed_uids=worker.allowed_uids,
                        role=worker.role, check_sources=guard,
                        root_marketing_approved=worker.root_marketing_approved)
                    raw = channel.raw_line(MAX)
                serve_mux(worker, channel, peer, decode(raw, MAX))
        except (Fault, OSError, ValueError): return


def adapt_inherited_server(existing_socket, dispatch, *, role, descriptor_name, expected_path):
    """Use r5's fixed inherited descriptor check; replace only its handler."""
    if type(dispatch) is not MergedWorker: raise ValueError('Reviewed merged worker required')
    from personal_date_sync_release_candidate.dispatch import adapt_inherited_server as existing_adapter
    server = existing_adapter(existing_socket, dispatch, role=role,
        descriptor_name=descriptor_name, expected_path=expected_path)
    server.RequestHandlerClass = MuxHandler
    return server
