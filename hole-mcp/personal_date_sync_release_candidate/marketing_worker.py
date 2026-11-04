"""Optional launcher for the existing Marketing fd3 and native root role only."""
import argparse
import json
import os
from pathlib import Path
import socket
import sys

from .integration import build_marketing
from .dispatch import adapt_inherited_server


def activation(config, environment):
    if (config.get('activation_approved') is not True or environment.get('LISTEN_PID') != str(os.getpid())
        or environment.get('LISTEN_FDS') != '1' or environment.get('LISTEN_FDNAMES') != 'marketing'):
        raise ValueError('Exact existing approved Marketing descriptor required')


def run(config, *, environment=None):
    activation(config, os.environ if environment is None else environment)
    if sys.platform != 'linux' or not hasattr(socket, 'SO_PEERCRED'):
        raise ValueError('Linux private inherited Marketing startup required')
    worker, backend = build_marketing(config)
    inherited = server = None
    try:
        inherited = socket.socket(fileno=3)
        server = adapt_inherited_server(inherited, worker, role='marketing', descriptor_name='marketing',
            expected_path='/run/hole-mcp-write/marketing.sock')
        server.serve_forever(poll_interval=.25)
    finally:
        if server is not None:
            server.server_close()
        elif inherited is not None:
            inherited.close()
        backend.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    run(json.loads(args.config.read_text(encoding='utf-8')))


if __name__ == '__main__':
    main()
