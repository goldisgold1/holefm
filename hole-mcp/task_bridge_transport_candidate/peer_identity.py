"""Linux kernel proof of the actual sender behind an inherited Unix listener.

SO_PEERCRED identifies the listener creator on a client connection. A systemd
listener therefore has PID1 credentials. It is never worker authentication.
SO_PASSCRED + recvmsg require the exact non-root sender before bearer release.
No credentials are invented in JSON or supplied in ancillary data by this code.
"""
import array
import os
import re
import socket
import struct
import sys
import time

from hole_mcp.security import Fault

HELLO=b'HFM-PEER-1:'
ACK=b'HFM-WORKER-1:'
NONCE=re.compile(rb'^[a-f0-9]{32}$')
UCRED=struct.Struct('3i')


def fail(code='private_peer_rejected'):
    raise Fault(code,'The private worker credential proof failed',403)


def supported():
    if sys.platform!='linux' or any(not hasattr(socket,name) for name in ('SO_PEERCRED','SO_PASSCRED','SCM_CREDENTIALS','CMSG_SPACE')):
        fail('unix_transport_unavailable')


def remaining(connection,deadline):
    seconds=deadline-time.monotonic()
    if seconds<=0:raise TimeoutError('Private transport deadline')
    connection.settimeout(seconds)


def received(connection,size,deadline,expected_uid,identity=None):
    """Read only bytes whose kernel sender credentials match the worker.

    Unexpected passed FDs are closed before rejection, including truncated
    ancillary messages. CLOEXEC prevents an FD from leaking across a concurrent
    exec in the tiny interval before validation. Only credentials are accepted.
    """
    remaining(connection,deadline)
    capacity=socket.CMSG_SPACE(UCRED.size)+socket.CMSG_SPACE(4*16)
    data,ancillary,flags,_address=connection.recvmsg(size,capacity,getattr(socket,'MSG_CMSG_CLOEXEC',0))
    credentials=[];invalid=False
    for level,kind,value in ancillary:
        if level==socket.SOL_SOCKET and kind==getattr(socket,'SCM_RIGHTS',-1):
            descriptors=array.array('i');descriptors.frombytes(value[:len(value)-len(value)%descriptors.itemsize])
            for fd in descriptors:
                try:os.close(fd)
                except OSError:pass
            invalid=True
        elif level==socket.SOL_SOCKET and kind==socket.SCM_CREDENTIALS and len(value)==UCRED.size:
            credentials.append(UCRED.unpack(value))
        else:invalid=True
    if flags&(getattr(socket,'MSG_CTRUNC',0)|getattr(socket,'MSG_TRUNC',0)):invalid=True
    if invalid or not data or len(credentials)!=1:fail()
    current=credentials[0]
    if current[0]<=0 or current[1]!=expected_uid or expected_uid<=0 or current[2]<0:fail()
    if identity is not None and current!=identity:fail()
    if time.monotonic()>=deadline:raise TimeoutError('Private transport deadline')
    return data,current


def authenticated_exchange(connection,wire,*,server_uid,deadline,proof,check_socket,check_sources,response_limit):
    """One private request; no retry, root-worker fallback or credential reader."""
    supported()
    if type(server_uid)is not int or server_uid<=0:fail()
    # A direct user listener is allowed; the fixed inspected systemd listener
    # tuple is also allowed only as creator metadata. Neither releases a bearer.
    listener=UCRED.unpack(connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,UCRED.size))
    if listener[1]!=server_uid and listener!=(1,0,0):fail()
    if check_socket()!=proof:fail()
    connection.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
    nonce=os.urandom(16).hex().encode('ascii')
    if not NONCE.fullmatch(nonce):fail()
    wanted=ACK+nonce+b'\n'
    try:
        remaining(connection,deadline)
        # Nonsecret negotiation only. No token or business argument is included.
        connection.sendall(HELLO+nonce+b'\n')
        hello=b'';identity=None
        while len(hello)<len(wanted):
            block,identity=received(connection,len(wanted)-len(hello),deadline,server_uid,identity)
            hello+=block
            if not wanted.startswith(hello):fail()
        if hello!=wanted or check_socket()!=proof:fail()
        check_sources()
        if check_socket()!=proof:fail()
        remaining(connection,deadline)
    except (OSError,TimeoutError):fail('private_peer_authentication_failed')
    # This is the first point where a bearer may leave the client. The fresh
    # nonce, unchanged inode/source and kernel-authenticated sender all passed.
    connection.sendall(wire)
    result=bytearray()
    while True:
        block,current=received(connection,min(65536,response_limit+1-len(result)),deadline,server_uid,identity)
        result.extend(block)
        if len(result)>response_limit:fail('private_size_bound')
        if b'\n' in block:
            if result.count(b'\n')!=1 or not result.endswith(b'\n'):fail('private_protocol_invalid')
            break
    if check_socket()!=proof:fail()
    return bytes(result)


def is_prelude(raw):return isinstance(raw,bytes) and raw.startswith(HELLO[:-1])


def worker_hello(connection,raw,*,peer_uid,allowed_uids,check_sources):
    """Authenticate the existing caller then echo a nonce with kernel credentials.

    sendall supplies no SCM_CREDENTIALS assertion: Linux stamps the real sender
    when the receiving socket has SO_PASSCRED. Legacy JSON clients never enter.
    """
    supported()
    if (type(peer_uid)is not int or peer_uid not in allowed_uids or not callable(check_sources) or
            os.getuid()<=0 or os.geteuid()!=os.getuid()):fail()
    if not raw.startswith(HELLO) or not raw.endswith(b'\n'):fail('private_protocol_invalid')
    nonce=raw[len(HELLO):-1]
    if not NONCE.fullmatch(nonce):fail('private_protocol_invalid')
    check_sources()
    connection.sendall(ACK+nonce+b'\n')

