"""Bounded application worker calls under the current original request.

Not an MCP tool, scheduler or background credential. Each invocation derives
one owned batch/plan from the actual ledger and builds request-local adapters.
No global provider/principal cache, bearer persistence or token renewal exists.
"""
from contextlib import contextmanager
import copy
import json
import time

from generation_candidate.batch_mcp.contracts import Principal
from generation_candidate.batch_mcp.engine import BatchError
from production_reel_workflow_candidate.compiler import NativeVideoCompiler
from production_reel_workflow_candidate.facts import BrowserVideoFacts
from production_reel_workflow_candidate.costs import OperatorCeilingQuotes
from production_reel_workflow_candidate.provider import VideoLedger,NativeVideoProvider
from production_reel_workflow_candidate.kie_transport import NativeKieTransport
from production_reel_workflow_candidate.kling_transport import NativeKlingCLI
from production_media_candidate.media_pipeline.download import MediaDownloader
from .access import WorkflowBrowserAccess
from .engine import WorkflowEngine
from .provider import StudioWaveSpeed
from .provider_source import LedgerStudioSource
from .validation import SCHEMA

REQUIRED={'production.read','production.bind','marketing.read','generation.read','generation.plan','generation.run','generation.vault.read'}


class InstalledPrivateWorker:
    """Enqueue availability only; execution requires the original-request worker.

    The frozen submit path requires an installed adapter before reserving work.
    This marker cannot call a provider and retains no identity or credential.
    The private worker replaces it only in a per-invocation engine clone.
    """
    def prepare(self,*args,**kwargs):raise BatchError('use_original_request_app_worker')
    def submit_once(self,*args,**kwargs):raise BatchError('use_original_request_app_worker')
    def observe(self,*args,**kwargs):raise BatchError('use_original_request_app_worker')
    def download(self,*args,**kwargs):raise BatchError('use_original_request_app_worker')


class StudioProviderFactory:
    def __init__(self,session,studio,uploads,*,operator_hosts,enabled=False,credential_reuse_enabled=False,
                 transport_profile='official_stdio',resolver=None,connector=None):
        if type(enabled)is not bool or type(credential_reuse_enabled)is not bool:raise ValueError('explicit_studio_worker_flags_required')
        self.session,self.studio,self.uploads=session,studio,uploads
        self.hosts,self.enabled,self.reuse=tuple(operator_hosts),enabled,credential_reuse_enabled
        self.profile,self.resolver,self.connector=transport_profile,resolver,connector
    def build(self,engine,p,snapshot,provider):
        if not self.enabled or not self.reuse:raise BatchError('studio_worker_not_activated')
        if provider!='wavespeed' or snapshot['schema']!=SCHEMA or engine.authority.studio is not self.studio:
            raise BatchError('native_studio_worker_source_mismatch')
        source=LedgerStudioSource(engine,self.studio,self.uploads,p,snapshot['native_plan_id'],operator_hosts=self.hosts,
            downloader_enabled=True,resolver=self.resolver,connector=self.connector)
        return StudioWaveSpeed(self.session,source,p,snapshot['native_plan_id'],enabled=True,
            credential_reuse_enabled=True,transport_profile=self.profile)


class ReelProviderFactory:
    def __init__(self,bundle,sources,transport,price_database,*,provider,operator_hosts,enabled=False,
                 resolver=None,connector=None):
        if type(enabled)is not bool or provider not in {'kie','kling'}:raise ValueError('closed_native_video_worker_required')
        expected=NativeKieTransport if provider=='kie' else NativeKlingCLI
        if not isinstance(transport,expected):raise ValueError('actual_native_video_transport_required')
        if sources.fixture_only:raise ValueError('fixture_source_cannot_be_a_runtime_factory')
        self.bundle,self.sources,self.transport,self.prices=bundle,sources,transport,price_database
        self.provider,self.hosts,self.enabled=provider,tuple(operator_hosts),enabled
        self.resolver,self.connector=resolver,connector
    def build(self,engine,p,snapshot,provider):
        if not self.enabled:raise BatchError('native_video_worker_not_activated')
        b=self.bundle
        if (provider!=self.provider or snapshot['schema']!= 'reels-native-batch-export.v1' or
                b.reel_projection is None or b.video_facts_evidence is None or
                b.reel_projection.sources is not self.sources or engine.authority is not b.authority):
            raise BatchError('native_video_worker_source_mismatch')
        ledger=VideoLedger(engine,p,snapshot['native_plan_id'])
        compiler=NativeVideoCompiler(self.sources,upload_hosts=self.hosts,clock=time.time)
        facts=BrowserVideoFacts(engine,b.services.plans,b.reel_projection,b.video_facts_evidence,b.originals,
            b.services.inspections.probe,b.upload_receipts,enabled=True,clock=time.time)
        quotes=OperatorCeilingQuotes(ledger,self.prices,enabled=True)
        downloader=MediaDownloader(ledger,operator_hosts=self.hosts,enabled=True,resolver=self.resolver,connector=self.connector)
        return NativeVideoProvider(ledger,compiler,facts,quotes,self.transport,downloader,provider=provider,enabled=True)


class OriginalRequestWorker:
    def __init__(self,access,engine,factories,*,check_sources,enabled=False):
        if type(enabled)is not bool or not callable(check_sources):raise ValueError('explicit_private_worker_configuration_required')
        if (not isinstance(access,WorkflowBrowserAccess) or not isinstance(engine,WorkflowEngine) or
                not isinstance(factories,dict) or not set(factories)<={'wavespeed','kie','kling'}):
            raise ValueError('actual_private_owner_worker_required')
        for name,factory in factories.items():
            if not isinstance(factory,StudioProviderFactory if name=='wavespeed' else ReelProviderFactory):
                raise ValueError('reviewed_provider_factory_required')
        self.access,self.engine,self.factories,self.check,self.enabled=access,engine,dict(factories),check_sources,enabled
        if enabled:
            if engine.providers:raise ValueError('separate_dispatcher_already_configured')
            if any(not f.enabled for f in factories.values()):raise ValueError('provider_worker_factory_not_activated')
            engine.providers={name:InstalledPrivateWorker() for name in factories}

    @contextmanager
    def _bound(self,authorization,*,batch_id=None,job_id=None):
        if not self.enabled:raise BatchError('private_workflow_worker_disabled')
        self.check()
        with self.access.bind(authorization) as incoming:
            p=self.access.resolve(incoming,REQUIRED)
            if (p.tenant,p.owner,p.role,p.task_owner_id)!=('main','Vincent','owner','ceo'):
                raise BatchError('fixed_production_owner_required')
            if not p.allowed_tools or 'generation_batch_submit' not in p.allowed_tools:raise BatchError('tool_not_granted')
            grant=self.access.for_principal(p)
            bp=Principal(p.tenant,p.subject,p.scopes,True,grant.actor or grant.subject,grant.client_id)
            # Adapter state is request-local. Concurrent owners/plans cannot
            # replace a shared engine.providers map or inherit an older token.
            engine=copy.copy(self.engine);engine.providers={}
            with engine._read() as db:
                if job_id is not None:batch_id=engine._job(db,bp,job_id)['batch_id']
                batch=engine._batch(db,bp,batch_id);snapshot=json.loads(batch['snapshot'])
            for provider in {j['provider'] for j in snapshot['jobs']}:
                factory=self.factories.get(provider)
                if factory is None:raise BatchError('reviewed_provider_worker_missing')
                engine.providers[provider]=factory.build(engine,bp,snapshot,provider)
            yield engine,bp
            self.check();self.access.for_principal(p)

    def dispatch_one(self,authorization,batch_id):
        with self._bound(authorization,batch_id=batch_id) as (engine,p):return engine.dispatch_one(p,batch_id)
    def observe_one(self,authorization,job_id):
        with self._bound(authorization,job_id=job_id) as (engine,p):return engine.observe_one(p,job_id)
    def collect_one(self,authorization,job_id):
        with self._bound(authorization,job_id=job_id) as (engine,p):return engine.collect_one(p,job_id)
