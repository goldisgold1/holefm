"""Actual-package-bound existing-role launcher; never bind or listen."""
from .binding import check_native_package
check_native_package()

import argparse
import json
import os
from pathlib import Path
import socket
import sys

from personal_runtime_candidate.worker import activation
from task_bridge_transport_candidate.dispatch import adapt_inherited_server
from .policy import SOCKETS
from .runtime import build_worker


def run(role, config, *, environment=None):
    activation(role, config, os.environ if environment is None else environment)
    if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
        raise ValueError('Private inherited worker startup requires Linux')
    check_native_package()
    from personal_date_sync_release_candidate.integration import options as date_options
    adapter = adapt_inherited_server
    if date_options(config, role) is not None:
        from personal_date_sync_release_candidate.dispatch import adapt_inherited_server as adapter
    worker, backend = build_worker(role, config)
    inherited = server = None
    try:
        inherited = socket.socket(fileno=3)
        server = adapter(inherited, worker, role=role,
            descriptor_name=role, expected_path=SOCKETS[role])
        server.serve_forever(poll_interval=0.25)
    finally:
        if server is not None:
            server.server_close()
        elif inherited is not None:
            inherited.close()
        if backend is not None:
            backend.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--role', choices=['authorize', 'self'], required=True)
    args = parser.parse_args()
    run(args.role, json.loads(args.config.read_text(encoding='utf-8')))


if __name__ == '__main__':
    main()
