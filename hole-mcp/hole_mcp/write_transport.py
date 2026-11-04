"""Private IPC inside this OAuth resource. Never forwards a token to a provider."""
from contextvars import ContextVar
import json
import socket
from .security import Fault

request_authorization=ContextVar('hole_mcp_request_authorization',default='')


def unix_request(path,payload,timeout=28):  # 2026-10-25: was 12 s
    wire=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()+b'\n'
    if len(wire)>82000:raise Fault('invalid_arguments','Private request exceeds its size limit',413)
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout);connection.connect(path);connection.sendall(wire)
            with connection.makefile('rb') as stream:raw=stream.readline(260001)
        if len(raw)>260000 or not raw.endswith(b'\n'):raise ValueError('Invalid private response')
        response=json.loads(raw)
    except (OSError,ValueError):
        raise Fault('write_worker_unavailable','The isolated write worker is unavailable; retry the same request ID',503) from None
    if not response.get('ok'):
        raise Fault(response.get('code','write_rejected'),response.get('error','The private operation was rejected'),response.get('status',503))
    return response['data']


import contextvars as _member_cv
# 2026-10-18 owner-approved: the agency owner may open a configured member's Self workspace.
SELF_MEMBER = _member_cv.ContextVar("hole_mcp_self_member", default=None)      # binding dict
SELF_MEMBER_NAME = _member_cv.ContextVar("hole_mcp_self_member_name", default=None)


class WriteClient:
    def __init__(self,paths):
        if set(paths)-{'marketing','self'} or any(not isinstance(p,str) or not p.startswith('/run/hole-mcp-write/') or '..' in p for p in paths.values()):
            raise ValueError('Only approved fixed private write sockets are supported')
        self.paths=paths

    def call(self,name,args):
        domain='self' if name.startswith('self_') else 'marketing'
        authorization=request_authorization.get()
        if not authorization:raise Fault('invalid_token','An authenticated original request is required',401)
        if domain not in self.paths:raise Fault('activation_required','This write domain has not been activated',403)
        member=SELF_MEMBER_NAME.get()
        if member and domain=='self':args={**args,'member':member}
        return unix_request(self.paths[domain],{'name':name,'arguments':args,'authorization':authorization})
