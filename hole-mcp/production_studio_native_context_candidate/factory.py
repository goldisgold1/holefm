"""One concrete server-only composition; creates no grant/file/table/listener."""
from dataclasses import dataclass
from pathlib import Path

from production_admission_candidate.native_admission import writer_admission,held_for
from production_bootstrap_candidate.browser import BrowserBoundOwnerAccess
from production_plan_authoring_candidate.service import NativePlanService
from production_studio_recipe_candidate.service import StudioPlanner,StudioDraftStore,NodeStudioCompiler,OriginalStudioAccess,StudioError
from .context import ContextStore,ContextPins,FixedNativeContextPort,CatalogCapture,NativeVaultAssets,NativeStudioSources,BoundStudioPlanner


@dataclass(frozen=True)
class StudioContextBundle:
    planner: BoundStudioPlanner
    sources: NativeStudioSources
    capture: CatalogCapture
    originals: NativeVaultAssets
    port: FixedNativeContextPort


def build_studio_context(*,access,native_plans,vault_port,vault_proof,node,native_source_root,native_data,
                         draft_database,context_database,admission_root,context_pins,compiler_manifest_sha256,
                         enabled=False,catalog_capture_enabled=False,credential_reuse_enabled=False,
                         max_original_total_bytes=256*1024*1024):
    from production_vault_transport_candidate.port import FixedNativeVaultPort
    from production_vault_transport_candidate.proof import NativeRequestProof
    if (not isinstance(access,BrowserBoundOwnerAccess) or not isinstance(native_plans,NativePlanService) or native_plans.access is not access or
        not isinstance(vault_port,FixedNativeVaultPort) or not isinstance(vault_proof,NativeRequestProof) or vault_proof.access is not access):raise StudioError("reviewed_original_native_studio_factories_required")
    if any(type(flag)is not bool for flag in (enabled,catalog_capture_enabled,credential_reuse_enabled)):raise StudioError("explicit_native_studio_flags_required")
    data=Path(native_data).absolute()
    native_plan_root=getattr(native_plans.port,"root",None)
    if native_plan_root is None or Path(native_plan_root).resolve()!=Path(admission_root).resolve():raise StudioError("native_studio_shared_admission_root_mismatch")
    if Path(vault_port.config["nativeDatabase"]).resolve()!=(data/"workspace.sqlite").resolve():raise StudioError("native_studio_vault_database_mismatch")
    admission=writer_admission(admission_root)
    store=ContextStore(context_database,admission)
    port=FixedNativeContextPort(node,ContextPins(native_source_root,context_pins),access,native_data=data,admission=admission,
        held_check=lambda:held_for(admission_root),enabled=enabled,credential_reuse_enabled=credential_reuse_enabled)
    compiler=NodeStudioCompiler(node,expected_manifest_sha256=compiler_manifest_sha256)
    originals=NativeVaultAssets(vault_port,vault_proof);resolver=OriginalStudioAccess(access)
    sources=NativeStudioSources(native_plans,port,store,originals,resolver,compiler,enabled=enabled,max_original_total_bytes=max_original_total_bytes)
    planner=StudioPlanner(StudioDraftStore(draft_database,admission=admission),compiler,sources,originals,resolver,enabled=enabled,max_original_total_bytes=max_original_total_bytes)
    return StudioContextBundle(BoundStudioPlanner(planner,sources,store),sources,CatalogCapture(store,port,access,enabled=catalog_capture_enabled),originals,port)
