"""Default-off real native service/catalog composition; no app invoker."""
from dataclasses import replace
import time
from production_workflow_gateway_candidate.factory import WorkflowBundle
from production_reel_workflow_candidate.contracts import require
from production_kling_mcp_handoff_candidate.integration import build_service as native_build_service
from production_kling_mcp_handoff_candidate.catalog import HandoffCatalog as NativeCatalog
from production_kling_mcp_handoff_candidate.deadline import HandoffDispatch
from production_kling_mcp_handoff_candidate.native import AppNativeProjection
from .baseline import check_baseline
from .service import AssistantKlingHandoff
from .catalog import AssistantKlingCatalog,definitions

NAMES=frozenset(r['name']for r in definitions())
RUNTIME_FILES=('__init__.py','baseline.py','catalog.py','integration.py','service.py')


def build_service(bundle,*,price_database,upload_hosts,source_guard,enabled=False,clock=time.time):
    require(type(enabled)is bool,'explicit_assistant_kling_flag_required')
    if not enabled:return None
    check_baseline()
    require(isinstance(bundle,WorkflowBundle) and bundle.services.uploads is None
        and isinstance(bundle.reel_projection,AppNativeProjection),
        'existing_saved_only_native_kling_bundle_required')
    native=native_build_service(bundle,price_database=price_database,upload_hosts=upload_hosts,
        source_guard=source_guard,enabled=True,clock=clock)
    return AssistantKlingHandoff(native.engine,native.access,native.facts,native.quotes_factory,
        upload_hosts=upload_hosts,source_guard=source_guard,enabled=True,clock=clock)


def attach(bundle,service,*,approved_tools,enabled=False):
    require(type(enabled)is bool,'explicit_assistant_kling_catalog_flag_required')
    if not enabled:return bundle
    require(isinstance(bundle,WorkflowBundle) and isinstance(service,AssistantKlingHandoff)
        and service.engine is bundle.services.engine and service.access is bundle.services.access,
        'same_existing_native_kling_bundle_required')
    approved=frozenset(approved_tools)
    require(NAMES<=approved,'same_explicit_kling_tool_ceiling_required')
    base=bundle.catalog
    if isinstance(base,NativeCatalog):
        require(base.service.engine is service.engine and base.service.access is service.access,
            'same_native_kling_catalog_graph_required')
        base=base.base
    require(not NAMES&set(base.rows),'replace_original_kling_catalog_before_crosslane_composition')
    return replace(bundle,catalog=AssistantKlingCatalog(base,service,approved_tools=approved))


def bind_dispatch(dispatch,*,price_database,upload_hosts,source_guard,enabled=False,clock=time.time):
    require(type(enabled)is bool,'explicit_assistant_kling_dispatch_flag_required')
    if not enabled:return dispatch
    require(isinstance(dispatch,HandoffDispatch) and dispatch.app_worker is None,
        'existing_saved_only_kling_dispatch_required')
    require(NAMES<=dispatch.approved_tools,'existing_kling_dispatch_tool_ceiling_required')
    def guard():
        dispatch.guard()
        if source_guard is not dispatch.guard:source_guard()
    service=build_service(dispatch.bundle,price_database=price_database,upload_hosts=upload_hosts,
        source_guard=guard,enabled=True,clock=clock)
    bundle=attach(dispatch.bundle,service,approved_tools=dispatch.approved_tools,enabled=True)
    return HandoffDispatch(dispatch.base,bundle,guard,enabled=dispatch.enabled,approved_tools=dispatch.approved_tools)
