"""Optional exact browser mounting without altering the native HTTP module."""
import json
from urllib.parse import urlsplit
from hole_mcp.http_server import MCPHTTPServer as NativeServer, Handler as NativeHandler
from hole_mcp.security import Fault
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

# F07 release v269 (release2-1202; audit part G: "a stray pinned-file edit stops every bot write with no trace; logs keep 30 h"):
# one JSON line per POST /mcp call in /opt/hole-mcp/private/call-log/calls-<UTC day>.jsonl (the gateway's own writable directory;
# UMask 0077 keeps it owner-only). Fields: at, method, tool, owner, client (the token's OAuth client id; "default" = the main
# connector), request_id, http, error (the code the caller got, a pin or binding refusal included), ms. Never the token, the
# arguments or the result. A log that cannot be written never fails the call (one stderr warning per UTC day).
CALL_LOG_DIR = Path('/opt/hole-mcp/private/call-log')
_CALL = threading.local()
_CALL_LOCK = threading.Lock()
_CALL_WARNED = set()


def _cut(value, n=120):
    return value[:n] if isinstance(value, str) and value else None


def _client_of(authorization):
    """The OAuth client id (azp) of a token authenticate() already verified; no azp = the main connector ("default")."""
    try:
        import jwt
        claims = jwt.decode(authorization[7:], options={'verify_signature': False})
        return _cut(claims.get('azp'), 80) or 'default'
    except Exception:  # noqa: BLE001  a log label only: an unreadable token logs no client
        return None


def _error_code(payload):
    if not isinstance(payload, dict): return None
    result, error = payload.get('result'), payload.get('error')
    if isinstance(result, dict) and result.get('isError'):
        meta = result.get('_meta') if isinstance(result.get('_meta'), dict) else {}
        return _cut(meta.get('error_code')) or 'tool_error'
    if isinstance(error, dict):
        data = error.get('data') if isinstance(error.get('data'), dict) else {}
        return _cut(data.get('code')) or _cut(str(error.get('code')))
    return _cut(error)


def _write_call(row):
    day = row['at'][:10]
    try:
        line = json.dumps(row, ensure_ascii=False, separators=(',', ':'), default=str) + '\n'
        with _CALL_LOCK:
            CALL_LOG_DIR.mkdir(mode=0o700, exist_ok=True)
            with open(CALL_LOG_DIR / ('calls-' + day + '.jsonl'), 'a', encoding='utf-8') as stream:
                stream.write(line)
    except (OSError, ValueError, TypeError) as error:
        if day not in _CALL_WARNED:
            _CALL_WARNED.add(day)
            print(json.dumps({'event': 'call_log_unwritable', 'error': type(error).__name__, 'day': day}), file=sys.stderr, flush=True)


class _RecordingCatalog:
    """The gateway's catalog, unchanged; notes the tool and request_id of the current call for its log line."""
    def __init__(self, wrapped): self.wrapped = wrapped

    def __getattr__(self, name):
        value = getattr(self.wrapped, name)
        if name not in ('list', 'call', 'call_result') or not callable(value): return value
        def run(principal, *rest):
            row = getattr(_CALL, 'row', None)
            if row is not None:
                row['method'] = 'tools/list' if name == 'list' else 'tools/call'
                if name != 'list' and rest:
                    row['tool'] = _cut(rest[0])
                    if len(rest) > 1 and isinstance(rest[1], dict): row['request_id'] = _cut(rest[1].get('request_id'))
            return value(principal, *rest)
        return run


class _RecordingAuthenticator:
    """The gateway's authenticator, unchanged; notes who signed in (owner, OAuth client) for the call's log line."""
    def __init__(self, wrapped): self.wrapped = wrapped

    def __getattr__(self, name): return getattr(self.wrapped, name)

    def authenticate(self, authorization):
        principal = self.wrapped.authenticate(authorization)
        row = getattr(_CALL, 'row', None)
        if row is not None:
            row['owner'] = _cut(getattr(principal, 'owner', None), 80)
            row['client'] = _client_of(authorization)
        return principal


class IntegratedHandler(NativeHandler):
    def send_response(self, *args, **kwargs):
        if getattr(self, '_inside_production', False): self._production_response_started = True
        return super().send_response(*args, **kwargs)

    def _production_error(self, status, code):
        if self.command != 'HEAD': return self._send(status, {'error': code})
        body = json.dumps({'error': code}, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        for key, value in {'Content-Type': 'application/json; charset=utf-8',
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'Content-Length': str(len(body))}.items(): self.send_header(key, value)
        self.end_headers()

    def _production(self):
        browser = self.server.production_browser
        if browser is None: return False
        try:
            path = urlsplit(self.path).path
            if not path.startswith('/production/'): return False
            self._production_response_started, self._inside_production = False, False
            self._validate_origin()
            self.server.production_guard()
            self._inside_production = True
            try:
                handled = browser.try_handle(self)
                if type(handled) is not bool: raise Fault('browser_adapter_invalid', 'Production view unavailable', 503)
                if self._production_response_started and not handled:
                    raise Fault('browser_adapter_invalid', 'Production view unavailable', 503)
                return handled
            finally: self._inside_production = False
        except Fault as error:
            if getattr(self, '_production_response_started', False): self.close_connection = True
            else: self._production_error(error.status, error.code)
            return True
        except Exception:
            if getattr(self, '_production_response_started', False): self.close_connection = True
            else: self._production_error(503, 'production_view_unavailable')
            return True

    def do_GET(self):
        if not self._production(): return super().do_GET()

    def _send(self, status, payload=None, headers=None):
        row = getattr(_CALL, 'row', None)
        if row is not None:
            row['http'], row['error'] = status, _error_code(payload)
            if row['method'] is None:
                result = payload.get('result') if isinstance(payload, dict) else None
                row['method'] = ('notification' if status == 202 else 'initialize' if isinstance(result, dict) and 'protocolVersion' in result
                                 else 'ping' if result == {} else None)
        return super()._send(status, payload, headers)

    def do_POST(self):
        if self._production(): return
        if self.path != '/mcp': return super().do_POST()
        row = {'at': datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z'), 'method': None,
               'tool': None, 'owner': None, 'client': None, 'request_id': None, 'http': None, 'error': None}
        _CALL.row, started = row, time.monotonic()
        try:
            return super().do_POST()
        finally:
            _CALL.row = None
            row['ms'] = int((time.monotonic() - started) * 1000)
            _write_call(row)

    def do_HEAD(self):
        if not self._production(): self.send_error(501, "Unsupported method ('HEAD')")


class MCPHTTPServer(NativeServer):
    def __init__(self, *args, production_browser=None, production_guard=None, **kwargs):
        if production_browser is not None and (not callable(getattr(production_browser, 'try_handle', None))
            or not callable(production_guard)):
            raise ValueError('Actual fixed browser adapter and reviewed source guard required')
        self.production_browser, self.production_guard = production_browser, production_guard
        super().__init__(*args, **kwargs)
        self.RequestHandlerClass = IntegratedHandler
        # F07 v269: the same catalog and authenticator, wrapped only to name the call on its log line
        self.catalog, self.authenticator = _RecordingCatalog(self.catalog), _RecordingAuthenticator(self.authenticator)
