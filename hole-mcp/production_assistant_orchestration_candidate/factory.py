"""Inactive concrete composition on the existing hole.fm Production MCP/RPC.

No host callback, provider client, listener, credentials or schema are created.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import stat
import time
from types import MethodType

from production_access_candidate.access import ExistingClients, GrantBoundSessionAccess
from production_approval_candidate.store import ApprovalStore
from production_release_integration_candidate.access import RemoteWorkflowAccess
from production_workflow_gateway_candidate.factory import WorkflowBundle
from production_connected_evidence_v2_candidate.native import build_native_input_ports
from .contract import POLICY, require
from .wan_inputs import AssistantWanInputs
from .wan_service import WanAppHandoffs
from .wan_catalog import WanCatalog
from .wan_review import WanApprovalStore, WanReviewService, WanReviewSource, WanReviewHTTP, WanHTTPMux


class _AuthorityReadPass:
    """Fresh SQL throughout one callback; only connection/path work is shared."""
    def __init__(self, paths):
        self.allowed=frozenset(Path(p).absolute() for p in paths)
        self.directories={};self.files={};self.connections={}

    @staticmethod
    def _identity(row):
        return row.st_dev,row.st_ino,row.st_mode,getattr(row,'st_uid',None),getattr(row,'st_gid',None)

    def _directory(self,path):
        row=path.lstat()
        require(stat.S_ISDIR(row.st_mode) and not stat.S_ISLNK(row.st_mode),'authority_directory_changed')
        return self._identity(row)

    def _file(self,path):
        row=path.lstat()
        require(stat.S_ISREG(row.st_mode) and not stat.S_ISLNK(row.st_mode) and row.st_nlink==1 and
                0<row.st_size<=512*1024*1024,'authority_file_changed')
        return self._identity(row)

    def query(self,path,sql,params,*,rows=False):
        path=Path(path).absolute()
        require(path in self.allowed,'fixed_authority_database_required')
        if path not in self.connections:
            for parent in path.parents:
                current=self._directory(parent)
                require(parent not in self.directories or self.directories[parent]==current,'authority_directory_changed')
                self.directories[parent]=current
            require(path==path.resolve(strict=True),'authority_file_changed')
            proof=self._file(path)
            connection=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1.5,isolation_level=None)
            try:
                connection.execute('PRAGMA query_only=ON');connection.execute('PRAGMA busy_timeout=1500')
                require(self._file(path)==proof,'authority_file_changed')
            except BaseException:connection.close();raise
            self.connections[path]=connection;self.files[path]=proof
        require(self._file(path)==self.files[path],'authority_file_changed')
        connection=self.connections[path]
        connection.row_factory=sqlite3.Row if rows else None
        # No BEGIN, row cache or saved authentication: every native call still
        # executes its original SELECT against current committed data.
        result=connection.execute(sql,params).fetchall()
        require(not connection.in_transaction and self._file(path)==self.files[path],'authority_file_changed')
        return result

    def close(self):
        try:
            require(all(self._file(p)==proof for p,proof in self.files.items()),'authority_file_changed')
            require(all(self._directory(p)==proof for p,proof in self.directories.items()),'authority_directory_changed')
        finally:
            for connection in self.connections.values():connection.close()
            self.connections.clear()


def bind_authorizer_reads(dispatch, *, enabled=False):
    """Default-off read optimization on the existing exact authorize role.

    All original dispatch/authentication/source/owner/scope queries execute.
    Two read-only SQLite connections and directory proofs live only for that
    one callback. No token, grant, user record or SQL result is cached.
    """
    require(type(enabled) is bool,'explicit_authority_read_flag_required')
    if not enabled:return dispatch
    from hole_mcp.oauth import ExistingSSO
    from hole_mcp.security import Authenticator
    from production_release_integration_candidate.authorize import AuthorizerDispatch,ScopedWorkflowAccess
    from production_release_integration_candidate.sso import ScopedGenerateSSO
    from production_workflow_gateway_candidate.native_identity import NativeGenerateIdentity
    require(type(dispatch) is AuthorizerDispatch and type(dispatch.access) is ScopedWorkflowAccess and
            type(dispatch.access.sources) is NativeGenerateIdentity and
            dispatch.access._request.get() is None and dispatch.access._browser_request.get() is None,
            'existing_unbound_authorize_role_required')
    current=ContextVar('assistant_authority_reads_'+str(id(dispatch)),default=None)
    original_sso=dispatch.access.sso
    require(type(original_sso) in {ExistingSSO,ScopedGenerateSSO},'actual_existing_sso_reader_required')
    allowed=[dispatch.access.database,*original_sso.paths.values()]

    def sso_copy(original):
        selected=copy(original)
        if type(original) is ScopedGenerateSSO:
            selected.base=sso_copy(original.base)
            selected.paths=selected.base.paths
            selected.native=copy(original.native);selected.native.sso=selected.base
        else:
            require(type(original) is ExistingSSO,'actual_existing_sso_reader_required')
            selected.paths=dict(original.paths)
            def read(self,tenant,kind,key):
                held=current.get()
                if held is None:return ExistingSSO._read(self,tenant,kind,key)
                path=self.paths.get(tenant)
                if path is None:return None
                values=held.query(path,'SELECT data FROM records WHERE kind=? AND id=?',(kind,key))
                return json.loads(values[0][0]) if values else None
            selected._read=MethodType(read,selected)
        return selected

    access=copy(dispatch.access)
    access._request=ContextVar('assistant_authorize_original_'+str(id(access)),default=None)
    access._browser_request=ContextVar('assistant_authorize_browser_'+str(id(access)),default=None)
    access.sso=sso_copy(original_sso)
    access.sources=copy(dispatch.access.sources);access.sources.sso=access.sso
    access.auth=Authenticator(access.config,grant_checker=access.active)
    original_rows=type(access)._rows
    def rows(self,sql,params):
        held=current.get()
        return original_rows(self,sql,params) if held is None else held.query(self.database,sql,params,rows=True)
    access._rows=MethodType(rows,access)
    selected=copy(dispatch);selected.access=access
    def dispatch_call(self,row,peer):
        require(current.get() is None,'nested_authority_read_pass_denied')
        held=_AuthorityReadPass(allowed);marker=current.set(held)
        try:
            result=AuthorizerDispatch.dispatch(self,row,peer)
            held.close()
            return result
        finally:
            # close also runs on auth/query/source failure, before any reply.
            try:
                if held.connections:held.close()
            finally:current.reset(marker)
    selected.dispatch=MethodType(dispatch_call,selected)
    return selected


def bind_wan(bundle, *, c5_sources=None, bindings=None, pool=None, ffprobe_config=None,
             check_execution_policy=None, check_sources=None, evidence_policy=None,
             enabled=False, clock=time.time):
    require(type(enabled) is bool, 'explicit_assistant_wan_flag_required')
    if not enabled: return bundle, None
    require(evidence_policy == POLICY, 'explicit_assistant_observation_policy_selection_required')
    require(isinstance(bundle, WorkflowBundle) and isinstance(bundle.services.access, RemoteWorkflowAccess) and
            isinstance(bundle.review_store, ApprovalStore) and callable(check_sources),
            'actual_existing_native_assistant_workflow_bundle_required')
    check_sources()
    native = build_native_input_ports(bundle, c5_sources, bindings, ffprobe_config=ffprobe_config,
        check_execution_policy=check_execution_policy, check_sources=check_sources, enabled=True, clock=clock)
    selected = native.compose(bundle)
    inputs = AssistantWanInputs(bundle, native, enabled=True, clock=clock)
    service = WanAppHandoffs(bundle.services.engine, inputs, None, pool=pool,
        request_access=bundle.services.access, enabled=True, clock=clock)
    store = WanApprovalStore(bundle.review_store.database, admission=bundle.review_store.admission)
    access = bundle.services.access
    reviews = WanReviewService(store, GrantBoundSessionAccess(access, ExistingClients(access), access),
        WanReviewSource(service, access), native_access=access, enabled=True, clock=clock)
    service.reviews = reviews
    catalog = WanCatalog(selected.catalog, service, reviews, access, inputs=inputs, check_sources=check_sources, enabled=True)
    http = WanHTTPMux(selected.http, WanReviewHTTP(reviews, public_origin='https://ai.holeacquisition.com', enabled=True),
        check_sources=check_sources, enabled=True)
    return replace(selected, catalog=catalog, http=http), service
