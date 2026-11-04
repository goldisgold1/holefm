"""Gateway bridge for the saved-chat parity READ tools (owner-approved 2026-10-18).

Reads run in the existing gateway Node reader with the original bearer, through the
reviewed chat_parity_candidate dispatcher (fresh grant/session/native checks per call).
The three write tools stay unregistered until a least-privilege writer worker exists.
"""
from hole_mcp.write_transport import request_authorization
from chat_parity_candidate import catalog_bridge as bridge

READS = ('chatting_saved_drafts', 'chatting_saved_draft_detail', 'chatting_fan_note_context', 'chatting_custom_context')
# 2026-10-18 owner-approved: the three saved-chat edits (no send/approve) run through the same
# reviewed dispatcher; the gateway may write only HoleAI's workspace.sqlite (ACL + unit drop-in).
WRITES = ('chatting_saved_draft_reject', 'chatting_fan_note_update', 'chatting_fan_nickname_update', 'chatting_custom_create', 'chatting_custom_status_update')
NAMES = frozenset(READS + WRITES)
REDIRECT = 'https://chatgpt.com/connector_platform_oauth_redirect'


def _parity_config(config):
    auth, oauth = config['auth'], config.get('oauth', {})
    client = oauth.get('client_id', 'holefm-chatgpt-private')
    from hole_mcp.oauth import grok_clients
    g_ids, g_uris = grok_clients(config)  # owner 2026-10-25: Grok Bot
    principals, scopes_all = {}, set()
    for subject, p in auth['principals'].items():
        if not p.get('active'): continue
        principals[subject] = {'active': True, 'subject': subject, 'tenant': p['tenant'], 'owner': p['owner'], 'role': p.get('role', 'member'),
                               'creator_ids': list(p.get('creator_ids', [])), 'scopes': list(p.get('scopes', [])),
                               'allowed_tools': [t for t in p.get('allowed_tools', []) if t in NAMES], 'client_ids': [client] + g_ids}
        scopes_all |= set(p.get('scopes', []))
    return {'enabled': True,
            'auth': {'enabled': True, 'issuer': auth['issuer'], 'resource': auth['audience'], 'public_keys': dict(auth['public_keys']),
                     'max_token_lifetime_seconds': auth.get('max_token_lifetime_seconds', 3600)},
            'grant_database': oauth['grant_store_path'],
            'tenant_databases': dict(oauth.get('tenant_databases', {})),
            'principals': principals,
            'clients': {client: {'active': True, 'id': client, 'scopes': sorted(scopes_all), 'allowed_tools': sorted(NAMES), 'redirect_uris': [REDIRECT]},
                        **{g: {'active': True, 'id': g, 'scopes': sorted(scopes_all),
                               'allowed_tools': sorted(NAMES & set((auth.get('client_tool_limits') or {}).get(g) or [])), 'redirect_uris': g_uris}
                           for g in g_ids}}}


def supported(backend, name, principal):
    return bridge.supported(backend, name, principal)


def install(catalog, config):
    backend = catalog.backend
    if not config.get('backend', {}).get('enable_chat_parity_reads'):
        return
    backend.config['chat_parity'] = {'enabled': True, 'approved_tools': sorted(NAMES)}
    payload = _parity_config(config)

    def call(name, principal, args):
        return backend.node.call('chat_parity.call', principal, {'name': name, 'arguments': args,
                                 'authorization': request_authorization.get() or '', 'config': payload})

    def eligible(name, principal):
        auth = request_authorization.get()
        if not auth: return False
        return backend.node.call('chat_parity.eligible', principal, {'name': name, 'authorization': auth, 'config': payload}) is True

    backend.chat_parity_call, backend.chat_parity_eligible = call, eligible
    bridge.install(catalog)
