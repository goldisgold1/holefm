"""Factories only; do not read config files, start processes/listeners or grant."""
from task_bridge_candidate.service import TaskBridgeService,TaskBridgeCatalog
from .clients import AuthorizerClient,RemoteTaskAccess,RemoteMarketingSource,TaskWorkerClient
from .dispatch import TaskAuthorizerDispatch,TaskSelfDispatch,DelegatingTaskService
from .personal_port import PersonalRegistryReadOnlyPort

def personal_activation(enabled,company_enabled):
    if type(enabled) is not bool or type(company_enabled) is not bool:raise ValueError('Explicit reviewed activation flags required')
    if enabled and company_enabled:raise ValueError('This personal-only composition cannot activate Company capabilities; a separately reviewed native hub writer and new scopes are required')

def compose_authorizer(base_worker,access,sources,*,check_sources=None,enabled=False,company_enabled=False):
    personal_activation(enabled,company_enabled)
    if not enabled:return base_worker
    # access is root TaskAccess with ExistingSSO/GrantReader. sources is root
    # NativeMarketingSource with fixed actual native backend/HoleUsers reads.
    # Both stay exclusively in the existing hole-mcp verifier privilege role.
    return TaskAuthorizerDispatch(base_worker,access,sources,check_sources=check_sources,enabled=True,company_enabled=company_enabled)

def compose_self_worker(base_worker,authorizer_transport,*,resource,node,self_app,self_data,workspace_root,
                        native_pins,code_pins,check_sources=None,enabled=False,company_enabled=False):
    personal_activation(enabled,company_enabled)
    if not enabled:return base_worker
    access=RemoteTaskAccess(AuthorizerClient(authorizer_transport),resource=resource)
    sources=RemoteMarketingSource(access)
    native=PersonalRegistryReadOnlyPort(access,sources,node=node,self_app=self_app,self_data=self_data,workspace_root=workspace_root,
        native_pins=native_pins,code_pins=code_pins,check_transport_sources=check_sources,enabled=True)
    native._check()
    service=TaskBridgeService(sources,access,native,enabled=True,company_enabled=company_enabled)
    return TaskSelfDispatch(base_worker,service,check_sources=check_sources,enabled=True)

def compose_gateway(base_catalog,access,sources,self_transport,*,enabled=False,company_enabled=False):
    personal_activation(enabled,company_enabled)
    if not enabled:return base_catalog
    # Gateway shares only its existing read-role TaskAccess/native source. All
    # native Self file opening and task effects remain in the tos worker.
    service=DelegatingTaskService(sources,access,TaskWorkerClient(self_transport),enabled=True,company_enabled=company_enabled)
    return TaskBridgeCatalog(base_catalog,service)
