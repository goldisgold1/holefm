from personal_release_binding_candidate.binding import check_native_package
check_native_package(__file__)

import argparse
import json
from pathlib import Path

from .backend import Backend
from .catalog import Catalog
from personal_release_binding_candidate.runtime import gateway as compose_personal_gateway
from .http_server import MCPHTTPServer
from .security import Audit, Authenticator


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path)
    p.add_argument("--port", type=int, default=8797)
    args = p.parse_args()
    cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    backend = Backend(cfg.get("backend", {}))
    broker=None
    if cfg.get('oauth',{}).get('enabled'):
        from .oauth import ExistingSSO,OAuthBroker,OAuthStore
        oauth=cfg['oauth'];auth=cfg['auth']
        if any(not p.get('allowed_tools') for p in auth['principals'].values()):
            raise ValueError('Each activated identity requires an explicit approved tool allowlist')
        if oauth['issuer']!=auth['issuer'] or oauth['resource']!=auth['audience'] or oauth['resource']!=cfg['public_url']:
            raise ValueError('OAuth issuer/resource bindings must match exactly')
        sso=ExistingSSO(auth['principals'],oauth['tenant_databases'])
        # Keys and storage must already exist after a separately approved setup.
        key=Path(oauth['private_key_path']).read_text(encoding='utf-8')
        broker=OAuthBroker(oauth,OAuthStore(oauth['grant_store_path']),sso,key)
    authenticator = Authenticator(cfg.get("auth"),broker.active if broker else None)
    catalog = Catalog(backend, Audit())
    if cfg.get("oauth_scope_discovery", {}).get("enabled") is True:
        from .scope_discovery import build as build_discovery
        catalog = build_discovery(catalog, authenticator, broker, cfg["oauth_scope_discovery"])
    catalog = compose_personal_gateway(catalog, backend, authenticator, broker, cfg)
    server = MCPHTTPServer(("127.0.0.1", args.port), catalog,
                           authenticator, public_url=cfg.get("public_url"),
                           allowed_origins=cfg.get("allowed_origins", []),oauth=broker)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
        backend.close()


if __name__ == "__main__":
    main()
