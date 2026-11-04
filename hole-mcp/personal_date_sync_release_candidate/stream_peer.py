"""Actual Linux worker proof for bounded multi-frame private connections.

The listener creator's credentials are metadata, never worker authentication.
The proven r2 nonroot helper is unchanged. This separate implementation adds
stream framing and an explicit, disabled-by-default existing-root-role case.
"""
import array
import os
from pathlib import Path
import re
import socket
import stat
import struct
import sys
import time

from hole_mcp.security import Fault

HELLO = b'HFM-PEER-1:'
ACK = b'HFM-WORKER-1:'
NONCE = re.compile(rb'^[a-f0-9]{32}$')
UCRED = struct.Struct('3i')
MARKETING_CGROUP = Path('/sys/fs/cgroup/system.slice/hole-mcp-write-marketing.service/cgroup.procs')


def fail(code='private_peer_rejected', status=403):
    raise Fault(code, 'The private worker proof failed; retain the same request ID', status)


def supported():
    if sys.platform != 'linux' or any(not hasattr(socket, name) for name in
        ('SO_PEERCRED', 'SO_PASSCRED', 'SCM_CREDENTIALS', 'CMSG_SPACE')):
        fail('unix_transport_unavailable', 503)


def remaining(connection, deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        fail('task_timeout', 503)
    connection.settimeout(seconds)


def root_marketing_member(pid, *, approved=False):
    """Fixed unit's cgroup only; no caller path, shell, process or UID selector."""
    if approved is not True or type(pid) is not int or pid <= 1:
        fail()
    try:
        path = MARKETING_CGROUP
        if path != path.resolve(strict=True):
            raise ValueError()
        for parent in [path.parent, *path.parent.parents]:
            row = parent.lstat()
            if not stat.S_ISDIR(row.st_mode) or row.st_uid != 0 or row.st_mode & 0o022:
                raise ValueError()
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_uid != 0 or before.st_mode & 0o022:
            raise ValueError()
        # cgroup virtual files report size zero; bound the actual read instead.
        with path.open('rb') as stream:
            raw = stream.read(16385)
        after = path.lstat()
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or len(raw) > 16384:
            raise ValueError()
        rows = raw.decode('ascii').splitlines()
        if not rows or any(not re.fullmatch(r'[1-9][0-9]{0,9}', value) for value in rows):
            raise ValueError()
        if pid not in {int(value) for value in rows}:
            raise ValueError()
    except (OSError, ValueError, UnicodeError):
        fail()


class WorkerPolicy:
    def __init__(self, role, uid, *, root_marketing_approved=False):
        if (role not in {'self', 'authorize', 'marketing'} or type(uid) is not int
            or type(root_marketing_approved) is not bool
            or (role == 'marketing' and uid != 0) or (role != 'marketing' and uid <= 0)):
            raise ValueError('Exact existing role identity required')
        if role == 'marketing' and not root_marketing_approved:
            raise ValueError('The existing root Marketing worker proof requires separate review')
        self.role, self.uid, self.root_approved = role, uid, root_marketing_approved

    def check(self, identity):
        if (not isinstance(identity, tuple) or len(identity) != 3
            or any(type(value) is not int for value in identity)
            or identity[0] <= 1 or identity[1] != self.uid or identity[2] < 0):
            fail()
        if self.role == 'marketing':
            root_marketing_member(identity[0], approved=self.root_approved)
        return identity

    def listener(self, identity):
        # PID1/root only identifies the inspected inherited listener.
        if identity == (1, 0, 0):
            return
        self.check(identity)


def recv_credential_chunk(connection, size, deadline, policy, identity=None):
    remaining(connection, deadline)
    capacity = socket.CMSG_SPACE(UCRED.size) + socket.CMSG_SPACE(4 * 16)
    data, ancillary, flags, _ = connection.recvmsg(size, capacity, getattr(socket, 'MSG_CMSG_CLOEXEC', 0))
    credentials, invalid = [], False
    for level, kind, value in ancillary:
        if level == socket.SOL_SOCKET and kind == getattr(socket, 'SCM_RIGHTS', -1):
            descriptors = array.array('i')
            descriptors.frombytes(value[:len(value) - len(value) % descriptors.itemsize])
            for descriptor in descriptors:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            invalid = True
        elif level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS and len(value) == UCRED.size:
            credentials.append(UCRED.unpack(value))
        else:
            invalid = True
    if flags & (getattr(socket, 'MSG_CTRUNC', 0) | getattr(socket, 'MSG_TRUNC', 0)):
        invalid = True
    if invalid or not data or len(credentials) != 1:
        fail()
    current = policy.check(credentials[0])
    if identity is not None and current != identity:
        fail()
    remaining(connection, deadline)
    return data, current


class AuthenticatedStream:
    """Keep one kernel identity and deadline for every callback/result chunk."""
    def __init__(self, connection, policy, check, deadline, *, limit=190000):
        if not callable(check) or type(limit) is not int or not 1 <= limit <= 260000:
            raise ValueError('Closed source guard and framing bound required')
        self.connection, self.policy, self.check = connection, policy, check
        self.deadline, self.limit, self.identity = deadline, limit, None
        self.buffer = bytearray()
        self.authenticated = False

    def fresh(self):
        remaining(self.connection, self.deadline)
        self.check()
        if self.identity is not None:
            self.policy.check(self.identity)

    def authenticate(self):
        supported()
        self.fresh()
        listener = UCRED.unpack(self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED.size))
        self.policy.listener(listener)
        self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        nonce = os.urandom(16).hex().encode('ascii')
        if not NONCE.fullmatch(nonce):
            fail()
        wanted, reply = ACK + nonce + b'\n', b''
        # No business fields or bearer before the actual sender is proven.
        self.connection.sendall(HELLO + nonce + b'\n')
        while len(reply) < len(wanted):
            chunk, self.identity = recv_credential_chunk(self.connection, len(wanted) - len(reply),
                self.deadline, self.policy, self.identity)
            reply += chunk
            if not wanted.startswith(reply):
                fail()
        if reply != wanted:
            fail()
        self.fresh()
        self.authenticated = True

    def send_bytes(self, raw):
        if not self.authenticated:
            fail('original_request_required', 401)
        if not isinstance(raw, bytes) or not raw.endswith(b'\n') or raw.count(b'\n') != 1 or len(raw) > self.limit:
            fail('private_size_bound', 413)
        self.fresh()
        self.connection.sendall(raw)

    def receive_bytes(self):
        if not self.authenticated:
            fail('original_request_required', 401)
        self.fresh()
        while b'\n' not in self.buffer:
            available = self.limit + 1 - len(self.buffer)
            if available <= 0:
                fail('private_size_bound', 413)
            chunk, self.identity = recv_credential_chunk(self.connection, min(65536, available),
                self.deadline, self.policy, self.identity)
            self.buffer.extend(chunk)
            if len(self.buffer) > self.limit:
                fail('private_size_bound', 413)
        index = self.buffer.index(b'\n') + 1
        raw = bytes(self.buffer[:index])
        del self.buffer[:index]
        # Honest worker protocol is strict request/callback/response; it never
        # sends two frames without waiting for the corresponding request.
        if self.buffer:
            fail('private_protocol_invalid', 400)
        self.fresh()
        return raw


def worker_hello(connection, raw, *, peer_uid, allowed_uids, role, check_sources,
                 root_marketing_approved=False):
    supported()
    if type(peer_uid) is not int or peer_uid not in allowed_uids or not callable(check_sources):
        fail()
    uid, euid = os.getuid(), os.geteuid()
    if uid != euid or (role != 'marketing' and uid <= 0) or (role == 'marketing' and uid != 0):
        fail()
    if role == 'marketing':
        root_marketing_member(os.getpid(), approved=root_marketing_approved)
    if not raw.startswith(HELLO) or not raw.endswith(b'\n') or not NONCE.fullmatch(raw[len(HELLO):-1]):
        fail('private_protocol_invalid', 400)
    check_sources()
    # Kernel attaches the real sender tuple; no asserted ancillary credentials.
    connection.sendall(ACK + raw[len(HELLO):-1] + b'\n')
