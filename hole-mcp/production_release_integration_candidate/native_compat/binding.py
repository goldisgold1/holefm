"""One explicit source profile shared by Vault, Studio, assets and upload."""
import hashlib
import json
from pathlib import Path

from .vault.port import FixedNativeVaultPort
from .context.context import ContextPins,FixedNativeContextPort
from production_studio_native_context_candidate.factory import StudioContextBundle
from production_studio_native_context_candidate.context import ContextStore,NativeVaultAssets,NativeStudioSources,BoundStudioPlanner,CatalogCapture
from production_studio_recipe_candidate.service import StudioDraftStore,StudioPlanner,NodeStudioCompiler,OriginalStudioAccess
from production_admission_candidate.native_admission import held_for

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PROFILE='shared-writer-native.v3'


def native_pins():return json.loads((HERE/'profile.json').read_text(encoding='utf-8'))['native_source']


def check(root):
    root=Path(root).absolute()
    if root.resolve()!=root or any(p.is_symlink() for p in [root,*root.parents]):raise ValueError('versioned_native_root_unsafe')
    for name,want in native_pins().items():
        path=root/name
        if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=want:raise ValueError('explicit_native_writer_profile_changed')
    document=json.loads((HERE/'profile.json').read_text(encoding='utf-8'))['native_profile_document'];path=root/document['path']
    if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=document['sha256']:raise ValueError('explicit_native_writer_profile_document_changed')


def context_pins():
    result=native_pins()
    manifest=json.loads((HERE.parent/'native-compat-derivatives.json').read_text(encoding='utf-8'))
    for name in ('native_context.mjs','worker.mjs','context.py','child_exec.py'):
        result['context/'+name]=manifest['outputs']['native_compat/context/'+name]
    result.update({'planner/planner.mjs':'638cc0aaafcb480dab27e1b4dbb66cebf2b5bde200e23e1027f37427ab103e1a',
                   'planner/source-manifest.json':'a166bee45b84a4d6e6b20040b6501510308808aef4e99ea7c999d96cc52b6e25'})
    return result


def build_context(*,access,plans,vault,proof,node,native_root,native_data,draft_database,context_database,admission_root,admission,compiler_manifest_sha256,
                  capture_enabled=False,credential_reuse_enabled=False):
    """Construct the real frozen stores/services using one supplied admission."""
    from production_plan_authoring_candidate.service import NativePlanService
    from production_vault_transport_candidate.proof import NativeRequestProof
    from production_workflow_gateway_candidate.access import WorkflowBrowserAccess
    if (not isinstance(access,WorkflowBrowserAccess) or not isinstance(plans,NativePlanService) or plans.access is not access or plans.admission is not admission
            or not isinstance(vault,FixedNativeVaultPort) or not isinstance(proof,NativeRequestProof) or proof.access is not access or vault.current is not proof
            or Path(plans.port.root).resolve()!=Path(admission_root).resolve() or Path(vault.config['nativeDatabase']).resolve()!=(Path(native_data)/'workspace.sqlite').resolve()):
        raise ValueError('same_versioned_native_studio_graph_required')
    check(native_root)
    store=ContextStore(context_database,admission)
    pins=ContextPins(native_root,context_pins());pins()
    port=FixedNativeContextPort(node,pins,access,native_data=native_data,admission=admission,
        held_check=lambda:held_for(admission_root),enabled=True,credential_reuse_enabled=credential_reuse_enabled,timeout=12)
    compiler=NodeStudioCompiler(node,expected_manifest_sha256=compiler_manifest_sha256)
    compiler.source_check()
    originals=NativeVaultAssets(vault,proof);resolve=OriginalStudioAccess(access)
    sources=NativeStudioSources(plans,port,store,originals,resolve,compiler,enabled=True)
    planner=StudioPlanner(StudioDraftStore(draft_database,admission=admission),compiler,sources,originals,resolve,enabled=True)
    return StudioContextBundle(BoundStudioPlanner(planner,sources,store),sources,CatalogCapture(store,port,access,enabled=capture_enabled),originals,port)
