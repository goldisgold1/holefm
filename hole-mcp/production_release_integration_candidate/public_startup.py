"""Public startup hook imports no privileged production factory or native DB."""
from .config import options,runtime_closure
from .clients import WorkflowRPC
from .gateway import GatewayCatalog
from .browser import BrowserProxy
from .sso import prepare_auth
from .descriptors import templates
from production_operator_binding_candidate import orchestration


def prepare_sso(existing_sso,config,*,check_sources):
    value=options(config)
    if value is None:return existing_sso
    runtime_closure(config,value,'personal_task_runtime')
    return prepare_auth(existing_sso,value['scope_mapping'],check_sources=check_sources,
                        descriptor_names=[row['name'] for row in templates(value)]+[row['name'] for row in orchestration.descriptors(config)],enabled=True)


def attach(base,config,*,identities,guard):
    value=options(config)
    if value is None:return base,None
    runtime_closure(config,value,'personal_task_runtime')
    # Root's R5 endpoint retains exact path/ownership/nonce/SCM worker checks.
    from personal_date_sync_release_candidate.clients import PinnedEndpoint
    endpoint=PinnedEndpoint('marketing',gateway_uid=identities['hole_mcp_uid'],gateway_gid=identities['hole_mcp_gid'],
        self_uid=identities['tos_uid'],authorize_uid=identities['hole_mcp_uid'],check_sources=guard,
        root_marketing_approved=config.get('personal_date_sync_runtime',{}).get('root_marketing_worker_approved') is True)
    rpc=orchestration.gateway_client(WorkflowRPC,config)
    client=rpc(endpoint,check_sources=guard) if rpc is WorkflowRPC else rpc(endpoint,check_sources=guard,timeout=18)
    return GatewayCatalog(base,client,templates(value)+orchestration.descriptors(config),guard,enabled=True),BrowserProxy(client,enabled=value['browser_enabled'])
