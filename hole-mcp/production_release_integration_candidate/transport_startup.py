"""Fixed existing-account provider factories; constructors perform no call."""
import hashlib
import importlib.util
import inspect
import sys
from pathlib import Path
import threading

from .reconciliation import ReceiptStudioProviderFactory,ReceiptReelProviderFactory
from .native_wiring import IntegratedReelProviderFactory
from production_workflow_gateway_candidate.worker import StudioProviderFactory
from production_reel_workflow_candidate.kie_transport import NativeKieTransport
from production_reel_workflow_candidate.kling_transport import NativeKlingCLI

WAVE=frozenset({'clients/wavespeed_mcp_client.py','clients/wavespeed_client.py','mcp_server/launch_wavespeed.py'})


def native_module(root,relative,expected,guard):
    guard();path=Path(root)/relative
    if path.is_symlink() or path.resolve()!=path or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('reviewed_provider_module_changed')
    name='_hole_native_provider_'+hashlib.sha256(str(path).encode()).hexdigest()[:24]
    spec=importlib.util.spec_from_file_location(name,path)
    if name in sys.modules:
        module=sys.modules[name]
        if Path(module.__file__).absolute()!=path:raise ValueError('actual_provider_import_changed')
    else:
        module=importlib.util.module_from_spec(spec);sys.modules[name]=module
        try:spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name,None);raise
    if Path(module.__file__).absolute()!=path:raise ValueError('actual_provider_import_changed')
    guard();return module


class NativeWaveSpeedSession:
    """Lazy source-pinned use of the existing official native stdio transport."""
    def __init__(self,root,pins,guard,*,enabled=False):
        if type(enabled)is not bool or set(pins)!=WAVE or not callable(guard):raise ValueError('exact_existing_wavespeed_transport_required')
        self.root,self.pins,self.guard,self.enabled=Path(root).absolute(),dict(pins),guard,enabled
        self.module=None;self.lock=threading.Lock()
    def call(self,name,arguments,timeout=60):
        if not self.enabled:raise ValueError('existing_wavespeed_reuse_disabled')
        if name not in {'get_model_schema','get_price','run_model','get_prediction'}:raise ValueError('unsupported_owned_wavespeed_operation')
        self.guard()
        for relative,want in self.pins.items():
            path=self.root/relative
            if path.is_symlink() or path.resolve()!=path or hashlib.sha256(path.read_bytes()).hexdigest()!=want:raise ValueError('existing_wavespeed_transport_changed')
        with self.lock:
            if self.module is None:self.module=native_module(self.root,'clients/wavespeed_mcp_client.py',self.pins['clients/wavespeed_mcp_client.py'],self.guard)
        # Native session is reused as provided; this wrapper does not retry any
        # paid call or acquire credentials from tool arguments.
        return self.module.session().call(name,arguments,timeout=min(timeout,180))


def factories(value,backend,access,guard,sources):
    if not value['worker_enabled']:return {}
    if value['credential_reuse_enabled'] is not True:raise ValueError('existing_account_reuse_approval_required')
    config=value['transport'];result={}
    hosts=tuple(set(config['upload_hosts'])|set(config['download_hosts']))
    record=value['receipt_reconciliation']
    studio_factory=ReceiptStudioProviderFactory if record else StudioProviderFactory
    reel_factory=ReceiptReelProviderFactory if record else IntegratedReelProviderFactory
    receipt={'receipt_access':access,'receipt_guard':guard} if record else {}
    if config['wavespeed']:
        if not value['studio_enabled']:raise ValueError('native_studio_required_for_wavespeed_worker')
        session=NativeWaveSpeedSession(backend.marketing_root,config['wavespeed_source_pins'],guard,enabled=True)
        result['wavespeed']=studio_factory(session,None,None,operator_hosts=hosts,enabled=True,credential_reuse_enabled=True,**receipt)
    if config['kie']:
        expected=sources.manifest['files']['clients/kie_client.py']['sha256']
        module=native_module(sources.root,'clients/kie_client.py',expected,guard)
        # Fixed native constructor owns existing key lookup. Never serialize it.
        client=module.KieClient()
        transport=NativeKieTransport(client,sources,enabled=True)
        result['kie']=reel_factory(None,sources,transport,Path('/var/lib/hole-mcp/production-workflow/prices.sqlite'),provider='kie',operator_hosts=hosts,enabled=True,**receipt)
    if config['kling']:
        transport=NativeKlingCLI(sources,config['kling_prefix'],config['kling_hashes'],enabled=True)
        result['kling']=reel_factory(None,sources,transport,Path('/var/lib/hole-mcp/production-workflow/prices.sqlite'),provider='kling',operator_hosts=hosts,enabled=True,**receipt)
    if not result:raise ValueError('one_reviewed_provider_worker_required')
    return result
