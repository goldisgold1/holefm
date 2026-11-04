"""Direct pinned TLS HTTP/1.1; deliberately does not use proxy-aware URL clients."""
from __future__ import annotations

import http.client
import io
import queue
import re
import socket
import ssl
import threading
import time

from .policy import Endpoint, MediaError, public_ip


def remaining(deadline, clock=time.monotonic):
    value = deadline - clock()
    if value <= 0:
        raise MediaError("download_deadline_exceeded")
    return value


class SystemResolver:
    """Bounded daemon DNS workers. Late OS lookup results never permit a connect."""
    def __init__(self, workers=2, waiting=4, clock=time.monotonic):
        self.clock = clock
        self.tasks = queue.Queue(maxsize=waiting)
        self.workers, self.started, self.lock = workers, False, threading.Lock()

    def _start(self):
        with self.lock:
            if not self.started:
                for _ in range(self.workers):
                    threading.Thread(target=self._worker, daemon=True, name="media-dns").start()
                self.started = True

    def _worker(self):
        while True:
            host, deadline, done, holder = self.tasks.get()
            try:
                if self.clock() >= deadline:
                    continue
                records = socket.getaddrinfo(host, 443, family=socket.AF_UNSPEC,
                                             type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
                answers = []
                for family, kind, protocol, _, address in records:
                    if family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM:
                        raise MediaError("invalid_dns_answer")
                    if family == socket.AF_INET6 and (address[2] != 0 or address[3] != 0):
                        raise MediaError("scoped_dns_address_rejected")
                    answers.append(Endpoint(family, address[0]))
                holder["answers"] = answers
            except Exception:
                holder["error"] = True
            finally:
                done.set()
                self.tasks.task_done()

    def resolve(self, host, deadline):
        self._start()
        remaining(deadline, self.clock)
        done, holder = threading.Event(), {}
        try:
            self.tasks.put_nowait((host, deadline, done, holder))
        except queue.Full:
            raise MediaError("dns_capacity_unavailable") from None
        if not done.wait(remaining(deadline, self.clock)):
            raise MediaError("dns_deadline_exceeded")
        remaining(deadline, self.clock)
        if holder.get("error") or "answers" not in holder:
            raise MediaError("dns_lookup_failed")
        return holder["answers"]


def new_tls_context():
    # Unlike create_default_context(), this does not automatically enable
    # SSLKEYLOGFILE. No caller-provided context or insecure TLS option exists.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.hostname_checks_common_name = False
    context.set_alpn_protocols(["http/1.1"])
    return context


def _shutdown(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except (OSError, AttributeError):
        pass
    try:
        sock.close()
    except OSError:
        pass


class _DeadlineReader(io.RawIOBase):
    def __init__(self, sock, deadline, limits, clock, on_close=None):
        self.sock, self.deadline, self.limits, self.clock = sock, deadline, limits, clock
        self.on_close = on_close
        self.header_probe = bytearray()
        self.header_done = False
        self.wire_bytes = 0

    def readable(self):
        return True

    def close(self):
        if self.closed:
            return
        try:
            super().close()
        finally:
            if self.on_close is not None:
                self.on_close()

    def readinto(self, buffer):
        self.sock.settimeout(min(self.limits.idle_seconds, remaining(self.deadline, self.clock)))
        count = self.sock.recv_into(buffer)
        remaining(self.deadline, self.clock)
        self.wire_bytes += count
        # Entity size alone does not bound hostile chunk extensions/framing.
        # This second cap bounds total decoded-TLS HTTP bytes including all
        # headers/framing/trailers without changing any entity bytes.
        if self.wire_bytes > 2 * self.limits.max_bytes + 3 * self.limits.header_bytes:
            raise MediaError("http_wire_size_limit")
        if count and not self.header_done:
            self.header_probe.extend(memoryview(buffer)[:count])
            ends = [(self.header_probe.find(marker), len(marker)) for marker in (b"\r\n\r\n", b"\n\n")]
            ends = [(index, length) for index, length in ends if index >= 0]
            if ends:
                index, length = min(ends)
                if index + length > self.limits.header_bytes:
                    raise MediaError("response_headers_too_large")
                status_line = self.header_probe.split(b"\n", 1)[0].split()
                if len(status_line) > 1 and status_line[1] == b"100":
                    raise MediaError("interim_response_not_supported")
                self.header_done = True
                self.header_probe.clear()
            elif len(self.header_probe) > self.limits.header_bytes:
                raise MediaError("response_headers_too_large")
        return count


class _SocketFacade:
    def __init__(self, sock, deadline, limits, clock):
        self.sock, self.deadline, self.limits, self.clock = sock, deadline, limits, clock
        self.readers, self.closed = 0, False

    def sendall(self, data):
        self.sock.settimeout(min(self.limits.idle_seconds, remaining(self.deadline, self.clock)))
        self.sock.sendall(data)
        remaining(self.deadline, self.clock)

    def makefile(self, mode, *args, **kwargs):
        if mode != "rb" or self.closed:
            raise MediaError("unsupported_transport_file_mode")
        # HTTPConnection releases its socket on a Connection: close response,
        # while HTTPResponse still owns the readable file. Mirror socket
        # makefile's lifetime instead of closing TLS before body collection.
        self.readers += 1
        return io.BufferedReader(_DeadlineReader(self.sock, self.deadline, self.limits, self.clock,
                                                self._release_reader), buffer_size=8192)

    def _release_reader(self):
        self.readers -= 1
        if self.closed and not self.readers:
            _shutdown(self.sock)

    def close(self):
        self.closed = True
        if not self.readers:
            _shutdown(self.sock)


class _PinnedConnection(http.client.HTTPConnection):
    def connect(self):
        # A closed socket must never fall back to HTTPConnection's DNS/cleartext
        # auto-connect path. There is no CONNECT proxy/tunnel implementation.
        raise MediaError("unpinned_connection_forbidden")


class _BoundedHTTPResponse(http.client.HTTPResponse):
    """Bound chunk trailers as well as the initial response header block."""
    def __init__(self, *args, trailer_bytes, entity_bytes, **kwargs):
        self.trailer_bytes, self.entity_bytes = trailer_bytes, entity_bytes
        super().__init__(*args, **kwargs)

    def _read_next_chunk_size(self):
        line = self.fp.readline(self.trailer_bytes + 1)
        if len(line) > self.trailer_bytes:
            raise MediaError("chunk_header_too_large")
        value = line.split(b";", 1)[0].strip()
        if not re.fullmatch(rb"[0-9a-fA-F]{1,16}", value):
            raise MediaError("invalid_chunk_header")
        size = int(value, 16)
        if size > self.entity_bytes:
            raise MediaError("media_size_limit")
        return size

    def _read_and_discard_trailer(self):
        used = 0
        while True:
            # HTTPResponse's default limits each line but not the total number
            # of trailers. This response has a single bounded trailer budget.
            line = self.fp.readline(min(8192, self.trailer_bytes - used) + 1)
            used += len(line)
            if used > self.trailer_bytes:
                raise MediaError("response_trailers_too_large")
            if not line or line in (b"\r\n", b"\n"):
                return


class PinnedResponse:
    def __init__(self, response, connection, sockets, timer, deadline, clock):
        self.response, self.connection = response, connection
        self.sockets, self.timer, self.deadline, self.clock = sockets, timer, deadline, clock
        self.status = response.status
        self.headers = tuple(response.getheaders())
        self.closed = False

    def read(self, size):
        remaining(self.deadline, self.clock)
        result = self.response.read(size)
        remaining(self.deadline, self.clock)
        return result

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.timer.cancel()
        try:
            self.response.close()
        finally:
            try:
                self.connection.close()
            finally:
                for sock in self.sockets:
                    _shutdown(sock)


class DirectHTTPSConnector:
    def __init__(self, clock=time.monotonic):
        self.clock = clock

    def open(self, destination, endpoint, deadline, limits):
        expected = public_ip(endpoint.address)
        expected_family = socket.AF_INET if expected.version == 4 else socket.AF_INET6
        if endpoint.family != expected_family:
            raise MediaError("dns_address_family_mismatch")
        sockets = []
        connection, transferred = None, False
        timer = threading.Timer(remaining(deadline, self.clock), lambda: [_shutdown(sock) for sock in tuple(sockets)])
        timer.daemon = True
        timer.start()
        try:
            raw = socket.socket(endpoint.family, socket.SOCK_STREAM, socket.IPPROTO_TCP)
            sockets.append(raw)
            raw.settimeout(min(limits.connect_seconds, remaining(deadline, self.clock)))
            address = (str(expected), 443) if expected.version == 4 else (str(expected), 443, 0, 0)
            raw.connect(address)  # numeric pinned address: NO second DNS lookup
            if public_ip(raw.getpeername()[0]) != expected:
                raise MediaError("connected_peer_does_not_match_pin")
            context = new_tls_context()
            if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
                raise MediaError("secure_tls_context_required")
            tls = context.wrap_socket(raw, server_hostname=destination.host, do_handshake_on_connect=False)
            sockets.append(tls)  # watchdog can interrupt even a stalled handshake
            tls.settimeout(min(limits.connect_seconds, remaining(deadline, self.clock)))
            tls.do_handshake()
            remaining(deadline, self.clock)
            if public_ip(tls.getpeername()[0]) != expected:
                raise MediaError("tls_peer_does_not_match_pin")
            if tls.selected_alpn_protocol() not in (None, "http/1.1"):
                raise MediaError("unexpected_tls_application_protocol")
            connection = _PinnedConnection(destination.host, 443)
            connection.response_class = lambda *args, **kwargs: _BoundedHTTPResponse(
                *args, trailer_bytes=limits.header_bytes, entity_bytes=limits.max_bytes, **kwargs)
            connection.auto_open = 0
            connection.sock = _SocketFacade(tls, deadline, limits, self.clock)
            connection.putrequest("GET", destination.target, skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", destination.host_header)
            connection.putheader("Accept-Encoding", "identity")
            connection.putheader("Accept", "*/*")
            connection.putheader("Connection", "close")
            connection.putheader("User-Agent", "hole-production-media/1")
            connection.endheaders()
            response = connection.getresponse()
            remaining(deadline, self.clock)
            result = PinnedResponse(response, connection, sockets, timer, deadline, self.clock)
            transferred = True
            return result
        except MediaError:
            raise
        except ssl.SSLCertVerificationError:
            raise MediaError("tls_certificate_verification_failed") from None
        except (TimeoutError, socket.timeout):
            raise MediaError("media_transport_timeout") from None
        except Exception:
            raise MediaError("media_transport_failed") from None
        finally:
            # Ownership transfers only on successful PinnedResponse creation.
            if not transferred:
                timer.cancel()
                try:
                    if connection:
                        connection.close()
                finally:
                    for sock in sockets:
                        _shutdown(sock)
