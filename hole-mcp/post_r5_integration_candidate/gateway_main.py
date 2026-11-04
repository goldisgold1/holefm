from personal_release_binding_candidate.binding import check_native_package
check_native_package()

import argparse
import json
from pathlib import Path
from .launch import build_gateway
from .gateway_server import MCPHTTPServer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8797)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535: raise ValueError('Valid existing loopback port required')
    config = json.loads(args.config.read_text(encoding='utf-8'))
    gateway = build_gateway(config)
    server = None
    try:
        server = MCPHTTPServer(('127.0.0.1', args.port), gateway.catalog, gateway.authenticator,
            public_url=config.get('public_url'), allowed_origins=config.get('allowed_origins', []),
            oauth=gateway.broker, production_browser=gateway.browser, production_guard=gateway.guard)
        server.serve_forever(poll_interval=.25)
    finally:
        if server is not None: server.server_close()
        gateway.backend.close()


if __name__ == '__main__': main()
