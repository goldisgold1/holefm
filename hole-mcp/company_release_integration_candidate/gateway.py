"""Additive Company catalog composition around current R5 gateway startup."""
from personal_release_binding_candidate.binding import check_native_package
from personal_release_binding_candidate import runtime as r5
from personal_release_binding_candidate.policy import options as personal_options,reviewed_guard,existing_accounts
from personal_runtime_candidate.runtime import source_access
from . import integration

def check_startup(config):
    check_native_package()
    value=integration.options(config,'gateway')
    if value is not None:
        personal=personal_options(config,'gateway')
        if personal is None:raise ValueError('Existing personal runtime required before Company')
        reviewed_guard(personal)()

def gateway(base,backend,authenticator,broker,config):
    check_startup(config)
    value=integration.options(config,'gateway')
    catalog=r5.gateway(base,backend,authenticator,broker,config)
    if value is None:return catalog
    personal=personal_options(config,'gateway')
    if personal is None:raise ValueError('Existing personal runtime required before Company')
    guard=reviewed_guard(personal);identities=existing_accounts(personal['reviewed_uids'])
    from hole_mcp.oauth import grok_clients
    g_ids,g_uris=grok_clients(config)  # owner 2026-10-25: Grok Bot
    access,source=source_access(authenticator.config,broker.sso,broker.config['grant_store_path'],
        [broker.config['client_id']]+g_ids,list(broker.config['redirect_uris'])+g_uris,backend,personal,guard)
    return r5.BoundCatalog(integration.gateway(catalog,access,source,identities,guard,config),guard)
