"""Explicit opt-in registration only. Never mutates grants or active config."""
import json
from pathlib import Path
from hole_mcp.security import Fault

TOOLS = {t['name']: t for t in json.loads(Path(__file__).with_name('tools.json').read_text(encoding='utf-8'))}


def supported(backend, name, principal):
    spec = TOOLS.get(name)
    config = getattr(backend, 'config', {}).get('chat_parity', {})
    if not (spec and config.get('enabled') is True
            and name in config.get('approved_tools', ())
            and principal.allowed_tools is not None and name in principal.allowed_tools
            and callable(getattr(backend, 'chat_parity_call', None))
            and callable(getattr(backend, 'chat_parity_eligible', None))):
        return False
    try:
        return backend.chat_parity_eligible(name, principal) is True
    except Exception:
        return False


def install(catalog):
    """The caller must explicitly integrate the private original-request worker.

    chat_parity_call must retain original JWT, not serialize a caller-provided
    identity. Its native resolver rechecks session/grant/client on every call.
    """
    if catalog.backend.config.get('chat_parity', {}).get('enabled') is not True:
        return
    for name, spec in TOOLS.items():
        if name in catalog.tools:
            raise ValueError('Chat parity tool collides with an existing tool')

        def handler(principal, args, name=name, spec=spec):
            principal.require(spec['scope'])
            if not supported(catalog.backend, name, principal):
                raise Fault('chat_parity_unavailable', 'This fixed saved-chat operation is unavailable', 403)
            try:
                return catalog.backend.chat_parity_call(name, principal, args)
            except Fault:
                raise
            except Exception:
                raise Fault('chat_parity_rejected', 'The current native saved-chat operation was rejected', 503) from None

        annotations = spec['annotations']
        catalog.add(name, spec['description'], spec['inputSchema'], spec['scope'], handler,
                    read_only=annotations['readOnlyHint'], destructive=annotations['destructiveHint'],
                    open_world=False)


def disabled_proposal():
    """New data only; does not open or patch any runtime configuration."""
    return {'chat_parity': {'enabled': False, 'approved_tools': sorted(TOOLS)},
            'proposed_scopes': sorted({t['scope'] for t in TOOLS.values()}),
            'grant_changes_performed': False, 'credentials_created': False}
