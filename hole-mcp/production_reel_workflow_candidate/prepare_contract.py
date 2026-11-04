"""Emit review-time contracts only; never activate/register a tool or source."""
from dataclasses import fields
import hashlib
import json
from pathlib import Path

from .contracts import VideoInput,VideoFacts,PriceReceipt,CompiledVideo
from .tools import contract as rv_contract

HERE=Path(__file__).resolve().parent
CORE_SHA="12cfb31214afc0f1cf9c99543b4034e7c08a11fd85cd5f774be320f902a5f614"

def main():
    core=HERE.parent/'generation_candidate/contract.json'
    assert hashlib.sha256(core.read_bytes()).hexdigest()==CORE_SHA,'frozen core contract changed'
    value={"schema":"reels-native-video-and-local-rv.v1","enabled":False,"deployment_state":"source_only_unregistered_candidate",
        "frozen_core16_sha256":CORE_SHA,"rv_companions":rv_contract(),
        "implemented_scope":{"tenant":"main","owner":"Vincent","native_task_owner":"ceo","kling_saved_character_name":"scarlett_1"},
        "native_source_approval_binding":"gates.route_digest = sha256(canonical_json({native_routes:<exact routes>,native_compiler_source:<reviewed manifest digest>})); source version changes the frozen core plan/approval digest",
        "source_pins":"native-source-manifest.json; selected original AST bytes plus whole original files/policy dependencies",
        "native_video_routes":[
            {"native_engine":"wan3","native_method":"wan_first_frame","core_route":"wan_one_take","provider":"kie","model":"wan/3-0-video","unit":"usd_micros"},
            {"native_engine":"wan3","native_method":"wan_storyboard","core_route":"wan_storyboard","provider":"kie","model":"wan/3-0-video","unit":"usd_micros"},
            {"native_engine":"seedance","native_method":"seedance_storyboard","core_route":"seedance_storyboard","provider":"kie","model":"bytedance/seedance-2","unit":"usd_micros"},
            {"native_engine":"kling_mc","native_method":"kling_motion_control","core_route":"kling_motion_control","provider":"kling","model":"kling-video-v3_0","unit":"credits_milli"}],
        "private_factory_types":{cls.__name__:[f.name for f in fields(cls)] for cls in (VideoInput,VideoFacts,PriceReceipt,CompiledVideo)},
        "private_factories":{
            "projection":"NativeVideoProjection.project_native_plan(p,native_plan_id) -> accepted-reels-video-plan.v1; read-only preparation, no acceptance",
            "creative":"BrowserVideoEvidence.read(p,current_owned_record) -> VerifiedVideoPlan; actual review.require_current(accept_workflow_plan,{native_plan_id})",
            "facts":"BrowserVideoFacts.read(p,native_plan_id,job_key,resolved_inputs) -> VideoFacts; current original request/owned plan/roles/bytes/technical probe/browser creative instruction; Kie current recorded upload, Kling exact upload consent",
            "native_export":"OwnedVideoPlanBridge.snapshot/guard -> existing reels-native-batch-export.v1; task opaque64hex revision, current native digest, Test/EC/RV gates",
            "kie":"NativeKieTransport(existing_authorised_native_client,sources,enabled=False); create_task exact fixed model/input and get_task saved ID only",
            "kling":"NativeKlingCLI(sources,fixed_executables,hashes,enabled=False); private fixed native discovery/submit/query; submit exactly once after durable core intent",
            "element":"NativeElementBindings.capture_for_plan(p,native_plan_id,queue_id) service-only native registry→read-only preflight→immutable observation; current() never refreshes",
            "price":"OperatorCeilingQuotes.current(p,CompiledVideo,prior=None) -> PriceReceipt; immutable exact payload/job/owner/paid-reference upper bound and provenance; no inferred unit conversion",
            "provider":"NativeVideoProvider.prepare/submit_once/observe/download; frozen app ledger sole dispatcher",
            "output_qa":"VideoQABridge.qa_report(p,human_reference); actual VideoReviewAdapter.current from current generic workflow_output_qa receipt + hash/probe/native checklist",
            "rv_edit":"RVPlanSource.for_draft/current -> AcceptedRVPlan; separate accept_local_rv_plan owner browser receipt, masterQA never edit permission",
            "rv_pack":"RVPackExports.current_for_batch(p,batch_id) -> complete,batch_digest,originals sixfields,packs; evidence only, human_pack_review_required true/export_verified false",
            "rv_originals":"RVOriginals.open_original(p,rvoutput_<rv_run_id>_[ABC]) -> native-vault-original.v1 held FD/chunks/close; .asset supports authenticated delivery",
            "original_mux":"RVWorkflowOriginals(frozen_existing_original_mux,rv_originals); no frozen source edits",
            "browser_mux":"RVWorkflowReviewHTTP(generic_workflow_http,local_rv_http,local_rv_preview,enabled=False); exact saved review ID, collision denies",
            "release":"Root WorkflowProjector/WorkflowReports genuine workflow_release browser receipt -> frozen generation_batch_release; export never publishes"},
        "authority_boundaries":{
            "client":"signed original request/client/grant/session, never tool tenant/owner/client selectors",
            "qualification":"nine distinct ECs; no independent experiment design, qualification/failure decision or stage advance",
            "stage_a":"collaborative owner tests; declared3x3 only when saved native plan declares it; no inferred pass/next step",
            "generation":"one master per EC, exact approved ordered subset+stable key, global committed spent+uncertain+reserved <= approved ceiling; no paid retry after ambiguity",
            "collection":"saved provider IDs/URLs and original-byte safe downloader; collection retry cannot submit generation",
            "native_write_fence":"all own SQLite writer transactions join injected shared Linux native admission before database locks; fixed local process initiation is under the same gate",
            "originals":"saved metadata is not bytes/probe/upload/QA proof; no sanitizer stage; actual original hashes/bytes retained",
            "proof":"no model approved boolean and no callable model human-decision tool",
            "publication":"not implemented or authorised by generation, edit, QA or release"},
        "explicit_gaps":{
            "native_route_exports":["wan_reference_video","seedance_first_frame","seedance_driving_video","seedance_direct_prompt","wan_direct_prompt"],
            "route_gap_reason":"native routes exist but frozen core has no honest versioned route export; do not relabel; corresponding explicit owned payload/price/QA extensions still required",
            "seedance_reference_video":"native static validation lacks complete source duration/price-cap semantics; deny rather than invent paid limits",
            "scail":"router/guidance names exist; local repo search found no native SCAIL executor and native dispatch explicitly blocks; no provider API invented",
            "chatcut":"native routing labels post-production only; hosted ChatCut external connector has no native authenticated service adapter here",
            "uncertain_reconcile":"no verified native provider-account reconciliation evidence factory; uncertain intent held, no retry override",
            "expired_paid_approval":"frozen core has no renewal API for already-authorised expired planned jobs; held, no silent approval renewal",
            "segmented_wan":"batch-specific C5 segment scripts are not a general owned-plan backend; no arbitrary segment assembly tool",
            "other_kling_characters":"this reviewed C5 export binds scarlett_1 only; other native saved Character names need a reviewed owned-profile/QA extension, not an arbitrary Element selector",
            "multi_ec":"up to16 local pack masters/48 RVs plus16 masters at final review,64 refs/1GiB plus review package160KiB limits; actual size may require smaller immutable batches",
            "performance":"fixture correctness only; no production latency/large-video streaming or real codec quality proof",
            "linux":"this Windows increment does not prove shared Linux writer inventory/fence cooperation or executable/provider installation",
            "source_drift":"business_view.py/goals.py/operating_state.py/work_planning.py retain older desktop pins; activation blocked until root semantic rebase/reverification"},
        "activation_changes_required":[
            "approved exact owner/client generation+production tool scope mapping and existing original-grant verifier configuration; no grant created here",
            "reviewed current VPS native source semantic rebase including four Marketing drift dependencies; never regenerate live pins blindly",
            "existing Kie/Kling/WaveSpeed account credential reuse for fixed service-only calls, separately reviewed action-time permission",
            "operator verified fixed provider/upload/download hosts, provider pool/currency caps, trusted exact current price-cap provenance",
            "route or disable every other generator using each shared provider account before claiming account-wide budget/concurrency; the app ledger only governs its own enrolled callers, admission lock alone is not a reservation ledger",
            "offline provision connector-owned review/draft/Element/price/localRV SQLite schemas and private output directory; constructors never provision",
            "approved fixed HTTPS browser paths/Origin routing and existing SSO cookie bridge; no Caddy/route change performed",
            "shared canonical Linux admission gate with all relevant Node/Python/grant/media/plan writers; no lock/ACL created here",
            "hash-pinned fixed CLI/ffmpeg/ffprobe workers and reviewed sandbox permissions/background executor wiring",
            "source-only composition tests on rebased Linux files, synthetic provider transport first; no production-ready claim"]}
    (HERE/'contract.json').write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({"contract_sha256":hashlib.sha256((HERE/'contract.json').read_bytes()).hexdigest(),"core16_unchanged":True}))

if __name__=='__main__':main()
