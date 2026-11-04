"""Closed operator configuration. No paths/identity/scopes come from a tool."""
import hashlib
import json
from pathlib import Path
import re
import sys

from task_bridge_transport_candidate.clients import ReviewedSources, PinnedUnixClient
from .leases import code_check

ROOT = Path(__file__).resolve().parent.parent
PERSONAL = frozenset({'marketing_task_link_context', 'marketing_task_add_to_self',
                      'self_linked_task_context', 'self_linked_task_plan'})
SOCKETS = {'self': '/run/hole-mcp-write/self.sock', 'authorize': '/run/hole-mcp-write/authorize.sock'}
COMMON = {'enabled', 'approved_tools', 'reviewed_uids', 'runtime_pins'}
OPTIONS = {'gateway': COMMON | {'marketing_pins'},
           'authorize': COMMON | {'marketing_pins', 'client_id', 'redirect_uris'},
           'self': COMMON | {'node_executable', 'node_sha256', 'native_pins', 'code_pins'}}


def options(config, role):
    value = config.get('personal_task_runtime', {})
    if not isinstance(value, dict) or set(value) - OPTIONS[role] or type(value.get('enabled', False)) is not bool:
        raise ValueError('Only exact personal runtime options are supported')
    if value.get('enabled') is not True:
        return None
    if set(value) != OPTIONS[role] or not isinstance(value['approved_tools'], list) or set(value['approved_tools']) != PERSONAL or len(value['approved_tools']) != 4:
        raise ValueError('Exactly four reviewed personal tools are required')
    return value


def reviewed_guard(value):
    required = json.loads((Path(__file__).with_name('required-runtime-files.json')).read_text(encoding='utf-8'))
    reviewed = ReviewedSources(ROOT, value['runtime_pins'], required=required)
    def guard():
        code_check(('runtime-source', id(reviewed)), reviewed)
    guard()
    return guard


def existing_accounts(reviewed):
    fields = {'hole_mcp_uid', 'hole_mcp_gid', 'tos_uid', 'tos_gid'}
    if not isinstance(reviewed, dict) or set(reviewed) != fields or any(type(n) is not int or n <= 0 for n in reviewed.values()):
        raise ValueError('Exact reviewed existing hole-mcp/tos identities are required')
    if sys.platform != 'linux':
        raise ValueError('Existing runtime account validation requires Linux')
    import pwd
    for name, prefix in [('hole-mcp', 'hole_mcp'), ('tos', 'tos')]:
        row = pwd.getpwnam(name)
        if (row.pw_uid, row.pw_gid) != (reviewed[prefix + '_uid'], reviewed[prefix + '_gid']):
            raise ValueError('An existing private worker account changed')
    return dict(reviewed)


def private_client(role, identities, guard):
    # Socket owner differs from the kernel server UID in the existing units.
    return PinnedUnixClient(SOCKETS[role],
        socket_owner_uid=identities['hole_mcp_uid'] if role == 'self' else identities['tos_uid'],
        socket_owner_gid=identities['hole_mcp_gid'] if role == 'self' else 0,
        server_uid=identities['tos_uid'] if role == 'self' else identities['hole_mcp_uid'],
        parent_owner_uid=0, socket_mode=0o600 if role == 'self' else 0o660,
        check_sources=guard)


def pin_node(path, expected):
    node = Path(path)
    if (not node.is_absolute() or not node.is_file() or any(p.is_symlink() for p in [node, *node.parents]) or
            not isinstance(expected, str) or not re.fullmatch('[a-f0-9]{64}', expected) or
            hashlib.sha256(node.read_bytes()).hexdigest() != expected):
        raise ValueError('The existing fixed Node executable must match its reviewed hash')
    return node
