"""Authorize-only entrypoint seam: no private native factory/key import."""
from .config import options
from .public_startup import prepare_sso
from .authorize import build_authorizer


def attach(base,config,*,sso,guard):
    value=options(config)
    if value is None:return base
    sso=prepare_sso(sso,config,check_sources=guard)
    from production_operator_binding_candidate import orchestration
    return orchestration.bind_authorizer(build_authorizer(base,config['auth'],sso,config['grant_store_path'],
        approved_clients=(config['personal_task_runtime']['client_id'],*sorted((config.get('auth',{}).get('client_tool_limits') or {}))),guard=guard,enabled=True),config)
