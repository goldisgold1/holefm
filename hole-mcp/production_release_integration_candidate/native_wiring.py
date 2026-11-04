"""Close versioned native v3 projection, approval, ledger and provider seams."""
from dataclasses import replace
import time

from production_workflow_gateway_candidate.worker import ReelProviderFactory
from production_reel_workflow_candidate.provider import VideoLedger,NativeVideoProvider
from production_reel_workflow_candidate.costs import OperatorCeilingQuotes
from production_media_candidate.media_pipeline.download import MediaDownloader
from .engine import IntegratedWorkflowEngine
from .native_routes.projection import NativeVideoProjectionV3,BrowserVideoEvidenceV3
from .native_routes.bridge import OwnedVideoPlanBridgeV3
from .native_routes.compiler import NativeVideoCompilerV3
from .native_routes.facts import BrowserVideoFactsV3
from .native_routes.validation import SCHEMA


def bind_v3(bundle,*,enabled=False):
    if type(enabled)is not bool:raise ValueError('explicit_native_route_v3_flag_required')
    if not enabled:return bundle
    if not isinstance(bundle.services.engine,IntegratedWorkflowEngine) or bundle.reel_projection is None:raise ValueError('versioned_ledger_and_native_projection_required')
    old=bundle.reel_projection
    projection=NativeVideoProjectionV3(old.owned,old.contexts,old.resolve,old.admission,old.sources,
        pools=old.pools,cost_caps=old.caps,elements=old.elements,enabled=True)
    evidence=BrowserVideoEvidenceV3(bundle.services.reviews,projection)
    prior=bundle.authority.reels
    bridge=OwnedVideoPlanBridgeV3(prior.owned,evidence,prior.resolver,prior.admission,prior.paid,prior.originals,prior.qa,
        pools=prior.pools,enabled=True)
    bundle.projector.reel_projection=projection
    bundle.authority.reels=bridge
    return replace(bundle,reel_projection=projection,video_facts_evidence=evidence)


class IntegratedReelProviderFactory(ReelProviderFactory):
    def build(self,engine,p,snapshot,provider):
        if snapshot.get('schema')!=SCHEMA:return super().build(engine,p,snapshot,provider)
        from generation_candidate.batch_mcp.engine import BatchError
        if not self.enabled:raise BatchError('native_video_worker_not_activated')
        b=self.bundle
        if (provider!=self.provider or not isinstance(engine,IntegratedWorkflowEngine) or not isinstance(b.reel_projection,NativeVideoProjectionV3)
            or b.reel_projection.sources is not self.sources or engine.authority is not b.authority):raise BatchError('native_video_worker_source_mismatch')
        ledger=VideoLedger(engine,p,snapshot['native_plan_id'])
        compiler=NativeVideoCompilerV3(self.sources,upload_hosts=self.hosts,clock=time.time)
        facts=BrowserVideoFactsV3(engine,b.services.plans,b.reel_projection,b.video_facts_evidence,b.originals,
            b.services.inspections.probe,b.upload_receipts,enabled=True,clock=time.time)
        quotes=OperatorCeilingQuotes(ledger,self.prices,enabled=True)
        downloader=MediaDownloader(ledger,operator_hosts=self.hosts,enabled=True,resolver=self.resolver,connector=self.connector)
        return NativeVideoProvider(ledger,compiler,facts,quotes,self.transport,downloader,provider=provider,enabled=True)
