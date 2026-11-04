"""Trusted existing-bundle factory. No CLI, server OAuth or direct HTTP path."""
from dataclasses import replace
from pathlib import Path
import time
from production_workflow_gateway_candidate.factory import WorkflowBundle
from production_reel_workflow_candidate.contracts import require
from production_reel_workflow_candidate.provider import VideoLedger
from production_reel_workflow_candidate.costs import OperatorCeilingQuotes
from .facts import ConnectedBrowserFacts
from .service import ConnectedKlingHandoff
from .catalog import HandoffCatalog,definitions
from .native import bind_native
from .probe import HandoffMediaProbe
from .originals import bounded_originals
from .deadline import DeadlineWorkflowRPC
from production_release_integration_candidate.clients import WorkflowRPC


def build_service(bundle,*,price_database,upload_hosts,source_guard,enabled=False,clock=time.time):
    require(type(enabled)is bool,'explicit_connected_kling_handoff_flag_required')
    if not enabled:return None
    require(isinstance(bundle,WorkflowBundle) and bundle.reel_projection is not None
            and bundle.services.plans is bundle.reel_projection.owned and bundle.upload_receipts is not None,
            'actual_owned_connected_kling_bundle_required')
    source_guard()
    access=bundle.services.access
    if isinstance(getattr(access,'client',None),WorkflowRPC) and not isinstance(access.client,DeadlineWorkflowRPC):
        access.client=DeadlineWorkflowRPC(access.client.endpoint,check_sources=access.client.guard,timeout=18)
    old_probe=bundle.services.inspections.probe
    probe=HandoffMediaProbe(bundle.services.engine,ffprobe_binary=old_probe.binary,
        ffprobe_sha256=old_probe.expected,enabled=True)
    facts=ConnectedBrowserFacts(bundle.services.engine,bundle.services.plans,bundle.reel_projection,
        bundle.video_facts_evidence,bounded_originals(bundle),probe,bundle.upload_receipts,enabled=True,clock=clock)
    def quotes(p,snapshot):
        return OperatorCeilingQuotes(VideoLedger(bundle.services.engine,p,snapshot['native_plan_id']),
            Path(price_database),enabled=True,clock=clock)
    return ConnectedKlingHandoff(bundle.services.engine,bundle.services.access,facts,quotes,
        upload_hosts=upload_hosts,source_guard=source_guard,enabled=True,clock=clock)


def attach(bundle,service,*,approved_tools,enabled=False):
    require(type(enabled)is bool,'explicit_connected_kling_catalog_flag_required')
    if not enabled:return bundle
    require(isinstance(bundle,WorkflowBundle) and isinstance(service,ConnectedKlingHandoff)
            and service.engine is bundle.services.engine and service.access is bundle.services.access,
            'same_owned_connected_kling_bundle_required')
    return replace(bundle,catalog=HandoffCatalog(bundle.catalog,service,approved_tools=approved_tools))
