"""Optional exact browser mounting without altering the native HTTP module."""
import json
from urllib.parse import urlsplit
from hole_mcp.http_server import MCPHTTPServer as NativeServer, Handler as NativeHandler
from hole_mcp.security import Fault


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

    def do_POST(self):
        if not self._production(): return super().do_POST()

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
