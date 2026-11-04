"""Existing private-role launcher; retains wrapped authorize inherited FD."""
import argparse
import json
import os
from pathlib import Path
import socket
import sys

from task_bridge_transport_candidate.dispatch import adapt_inherited_server
from .policy import SOCKETS
from .runtime import build_worker


def activation(role, config, environment):
    if (role not in SOCKETS or config.get('activation_approved') is not True or
            environment.get('LISTEN_PID') != str(os.getpid()) or environment.get('LISTEN_FDS') != '1' or
            environment.get('LISTEN_FDNAMES') != role):
        raise ValueError('The exact existing approved inherited role descriptor is required')


def run(role, config, *, environment=None):
    activation(role, config, os.environ if environment is None else environment)
    if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
        raise ValueError('Private inherited worker startup requires Linux')
    worker, backend = build_worker(role, config)
    inherited = server = None
    try:
        inherited = socket.socket(fileno=3)
        # Pass exactly the composed object; never rebuild a plain authorize
        # Worker here. The unchanged adapter verifies role/path/SO_ACCEPTCONN.
        server = adapt_inherited_server(inherited, worker, role=role,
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
    config = json.loads(args.config.read_text(encoding='utf-8'))
    run(args.role, config)


if __name__ == '__main__':
    main()
