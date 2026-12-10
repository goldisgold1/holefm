"""Closed Company factories around unchanged R5 roles; disabled by default."""
import json
from pathlib import Path
from personal_release_binding_candidate.binding import ROOT
from personal_date_sync_release_candidate.clients import PinnedEndpoint
from company_activation_candidate.node_port import FILES
from .ports import CompanyReadPort,CompanyWritePort
from company_activation_candidate.service import CompanyService, CompanyCatalog
from company_activation_candidate.contracts import NAMES
from .clients import CompanyRelay,AuthorizerClient,RemoteAccess,RemoteSources
from .dispatch import AuthorizerDispatch,SelfDispatch,GatewayService

FIELDS={'enabled','approved_tools','native_hub_rw_approved','task_only_safety_rebuild_approved','profile'}
TASK_ONLY_PROFILE='task_share_assign_only_v1'
TASK_ONLY_SOURCE_SHA256='35e3bfa5bb7fd22cfc0c29b734a6021aa64ce3df3880dc554ac5703294db4192'
TASK_ONLY_BUNDLE_SHA256='f7b52b8eae45cf375e97b41415727a769b1d14aeb9735ce93f6cea167ce6270a'
def options(config,role):
    if role not in {'gateway','authorize','self'}:raise ValueError('Only existing Company gateway/authorize/Self roles')
    value=config.get('company_task_runtime',{})
    if not isinstance(value,dict) or set(value)-FIELDS or type(value.get('enabled',False)) is not bool:
        raise ValueError('Closed Company activation options required')
    if value.get('enabled') is not True:return None
    if (set(value)!=FIELDS or not isinstance(value['approved_tools'],list) or len(value['approved_tools'])!=len(NAMES)
        or set(value['approved_tools'])!=NAMES or value['native_hub_rw_approved'] is not True
        or value['task_only_safety_rebuild_approved'] is not True or value['profile'] != TASK_ONLY_PROFILE):
        raise ValueError('Exact tools and separately approved native Company prerequisites required')
    return value

def endpoint(role,identities,guard):
    return PinnedEndpoint(role,gateway_uid=identities['hole_mcp_uid'],gateway_gid=identities['hole_mcp_gid'],
        self_uid=identities['tos_uid'],authorize_uid=identities['hole_mcp_uid'],check_sources=guard)

def gateway(base,access,sources,identities,guard,config):
    if options(config,'gateway') is None:return base
    relay=CompanyRelay(endpoint('self',identities,guard),guard)
    return CompanyCatalog(base,GatewayService(access,sources,relay,guard,enabled=True))

def authorizer(base,access,sources,guard,config):
    if options(config,'authorize') is None:return base
    return AuthorizerDispatch(base,access,sources,guard,enabled=True)

def self_worker(base,identities,guard,config,personal_value,node,node_guard):
    if options(config,'self') is None:return base
    access=RemoteAccess(AuthorizerClient(endpoint('authorize',identities,guard)),config['auth']['audience']);sources=RemoteSources(access)
    source=ROOT/'company_release_integration_candidate/company-native-pins.json'
    native_pins=json.loads(source.read_text(encoding='utf-8'))
    if (native_pins.get('full_shared_patch/self/src/server/holefm.ts') != TASK_ONLY_SOURCE_SHA256
            or native_pins.get('full_shared_patch/self/out/server/index.js') != TASK_ONLY_BUNDLE_SHA256):
        raise ValueError('Exact task-only safety profile native source and bundle required')
    # Existing personal and date tools use the same actual task-only native app.
    # Do not activate with a Company-only guessed bundle or stale personal pins.
    if any(native_pins.get(name)!=digest for name,digest in personal_value['native_pins'].items()):
        raise ValueError('Existing personal native pins must match the same reviewed task-only Company app')
    node_config=config['backend'].get('node',{})
    common=dict(node=node,self_app=node_config.get('self_root','/opt/transcendence/app'),
        self_data=node_config.get('self_data','/opt/transcendence/data'),workspace_root=ROOT,
        native_pins=native_pins,code_pins=personal_value['code_pins'],enabled=True)
    reader=CompanyReadPort(access,sources,**common,check_transport_sources=node_guard)
    pins=personal_value['runtime_pins']
    if not FILES<=pins.keys():raise ValueError('Complete Company child/runtime closure required')
    writer=CompanyWritePort(access,sources,**{**common,'code_pins':{**common['code_pins'],**{name:pins[name] for name in FILES}}},
        company_enabled=True,check_transport_sources=node_guard)
    reader._check();writer._check()
    return SelfDispatch(base,CompanyService(access,sources,reader,writer,enabled=True,check_sources=node_guard),node_guard,enabled=True)
