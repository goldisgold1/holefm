"""Additive current-R5 private launcher with root's exact inherited-fd mux."""
from personal_release_binding_candidate.binding import check_native_package
check_native_package()
import argparse
import json
import os
from pathlib import Path
import socket
import sys
from hole_mcp.oauth import ExistingSSO
from personal_release_binding_candidate import runtime as r5
from personal_release_binding_candidate.policy import options as personal_options,reviewed_guard,existing_accounts,pin_node,SOCKETS
from personal_runtime_candidate.runtime import source_access
from personal_runtime_candidate.leases import code_check
from personal_runtime_candidate.worker import activation
from personal_date_sync_release_candidate.integration import options as date_options
from post_r5_integration_candidate.mux import MergedWorker,Route,adapt_inherited_server
from .protocol import NS
from .dispatch import serve_channel
from . import integration

def build_worker(role,config):
    value=integration.options(config,role)
    base,backend=r5.build_worker(role,config)
    if value is None:return base,backend
    try:
        personal=personal_options(config,role)
        if personal is None:raise ValueError('Existing personal runtime must remain enabled')
        guard=reviewed_guard(personal);identities=existing_accounts(personal['reviewed_uids'])
        if role=='authorize':
            sso=r5._ProfileScopedSSO(ExistingSSO(config['auth']['principals'],config['tenant_databases']),config)
            from hole_mcp.oauth import grok_clients
            g_ids,g_uris=grok_clients(config)  # owner 2026-10-25: Grok Bot
            access,source=source_access(config['auth'],sso,config['grant_store_path'],[personal['client_id']]+g_ids,
                list(personal['redirect_uris'])+g_uris,config.get('backend',{}),personal,guard)
            company=integration.authorizer(base,access,source,guard,config)
        elif role=='self':
            node=pin_node(personal['node_executable'],personal['node_sha256'])
            def node_guard():
                guard();code_check(('company-node',str(node),personal['node_sha256']),lambda:pin_node(node,personal['node_sha256']))
            company=integration.self_worker(base,identities,guard,config,personal,node,node_guard)
        else:raise ValueError('Only existing authorize/Self roles support Company')
        return MergedWorker(base,(Route(NS,company,serve_channel),),check_sources=guard,
            date_enabled=date_options(config,role) is not None),backend
    except BaseException:
        if backend is not None:backend.close()
        raise

def run(role,config,*,environment=None):
    activation(role,config,os.environ if environment is None else environment)
    if sys.platform!='linux' or not hasattr(socket,'SO_PEERCRED'):raise ValueError('Existing Linux inherited descriptor required')
    check_native_package();worker,backend=build_worker(role,config);inherited=server=None
    try:
        inherited=socket.socket(fileno=3)
        if integration.options(config,role) is None:
            if date_options(config,role) is not None:
                from personal_date_sync_release_candidate.dispatch import adapt_inherited_server as adapter
            else:
                from task_bridge_transport_candidate.dispatch import adapt_inherited_server as adapter
        else:adapter=adapt_inherited_server
        server=adapter(inherited,worker,role=role,descriptor_name=role,expected_path=SOCKETS[role])
        server.serve_forever(poll_interval=.25)
    finally:
        if server is not None:server.server_close()
        elif inherited is not None:inherited.close()
        if backend is not None:backend.close()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--role',choices=['authorize','self'],required=True);parser.add_argument('--config',type=Path,required=True)
    args=parser.parse_args();run(args.role,json.loads(args.config.read_text(encoding='utf-8')))

if __name__=='__main__':main()
