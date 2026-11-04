from personal_release_binding_candidate.binding import check_native_package
check_native_package()

import argparse
import json
import os
from pathlib import Path
import socket
import sys
from .launch import SOCKETS, build_private
from .mux import MergedWorker, adapt_inherited_server
from personal_date_sync_release_candidate.integration import options as date_options


def activation(role, config, environment):
    if (role not in SOCKETS or config.get('activation_approved') is not True
        or environment.get('LISTEN_PID') != str(os.getpid())
        or environment.get('LISTEN_FDS') != '1' or environment.get('LISTEN_FDNAMES') != role):
        raise ValueError('Exact existing approved inherited private role required')


def run(role, config, *, environment=None):
    activation(role, config, os.environ if environment is None else environment)
    if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
        raise ValueError('Existing Linux inherited role required')
    inherited = socket.socket(fileno=3)
    server = backend = None
    try:
        worker, backend = build_private(role, config, inherited=inherited)
        if isinstance(worker, MergedWorker): adapter = adapt_inherited_server
        elif date_options(config, role) is not None:
            from personal_date_sync_release_candidate.dispatch import adapt_inherited_server as adapter
        else:
            from task_bridge_transport_candidate.dispatch import adapt_inherited_server as adapter
        server = adapter(inherited, worker, role=role, descriptor_name=role, expected_path=SOCKETS[role])
        server.serve_forever(poll_interval=.25)
    finally:
        if server is not None: server.server_close()
        else: inherited.close()
        if backend is not None: backend.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--role', choices=sorted(SOCKETS), required=True)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    run(args.role, json.loads(args.config.read_text(encoding='utf-8')))


if __name__ == '__main__': main()
