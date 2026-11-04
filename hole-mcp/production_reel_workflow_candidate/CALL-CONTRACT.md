# Call and composition contract

All services below are disabled by default. The native source tree, private
SQLite paths, output directory, fixed executables, provider destination hosts
and source pins are operator configuration; none are model/tool parameters.

1. Use the peer's `NativePlanAuthoring.current_owned` record
   `native-owned-production-plan.v1`, preserving native task64hex revision,
   original client/grant, brief, account/Test/EC and native queue/RV identities.
2. `NativeVideoProjection.project_native_plan(p,native_plan_id)` produces exact
   read-only review details: `accepted-reels-video-plan.v1` with workflow/gates,
   ordered jobs, input bindings and native route/source evidence. It invokes
   no native plan compiler that downloads/uploads/refreshes providers.
3. Prepare and accept the peer's genuine `accept_workflow_plan` browser review
   for the exact `{native_plan_id}`. `BrowserVideoEvidence` calls
   `review.require_current` and compares the complete rebuilt details. A caller's
   `approved:true` is never proof. Separately obtain exact upload consent.
4. `OwnedVideoPlanBridge.snapshot/guard` exports the frozen core's
   `reels-native-batch-export.v1`. Register original native input IDs through the
   existing trusted asset bridge. Then core draft/quote/paid approval use the
   unchanged sixteen-tool contract. Exact approval hashes canonical
   `{"plan_digest":"<sha>","job_keys":["<ordered key>"]}`.
5. `BrowserVideoFacts.read(p,plan_id,key,resolved_inputs)` rechecks current
   original rights, owned plan, creative/browser proof, exact role/hash order,
   original stream/hash, already registered app bytes and actual `MediaProbe`.
   Kie consumes `WorkflowUploadReceipts.receipt(p,native_asset_id,sha)`; it does
   not accept a URL/cache metadata as upload proof. Kling needs exact current
   `authorize_workflow_upload` consent for local native CLI transfers.
6. `NativeVideoProvider` supplies the frozen split
   `prepare/submit_once/observe/download` contract. Kie uses
   `NativeKieTransport(existing_native_client,sources)`: exact fixed Kie base,
   source/class/method pins, no key/client construction or callbacks/retries.
   Official Kling uses `NativeKlingCLI` with fixed reviewed executable hashes.
   Its `NativeElementBindings.capture_for_plan` is a service-only explicit
   read/receipt operation over the actual saved native Character registry.
   Neither status nor projection calls it. Existing original-byte downloader,
   shared reservation/pool caps and durable intent remain authoritative.
7. Actual generic `workflow_output_qa` browser evidence goes through the peer's
   `VideoReviewAdapter` and `VideoQABridge`, then frozen `generation_job_qa_record`.
   Native required checks and technical dimensions/duration are enforced.

## Fixed RV companion tools

`contract.json` contains the closed JSON schemas and per-tool scopes. No owner,
tenant, path, URL, command, model, key or client selector exists.

| Name | Required parameters | Result/effect |
|---|---|---|
| `local_rv_draft_create` | `batch_id`, `master_job_id`, `expected_job_revision` integer>=1, `expected_draft_revision` integer>=0, `cues[{start,end,text}]`, `request_id` | Immutable cue draft, revision/digest, accepted:false |
| `local_rv_review_prepare` | `rv_draft_id`, `request_id` | Exact current-source browser review ID/path; decision still required |
| `local_rv_render` | `rv_draft_id` | Current genuine edit receipt lookup, fixed three local renders; no provider/spend |
| `local_rv_status` | `run_id` | Saved run/hash/native RV IDs, original output IDs; current owner/source check, no render |
| `local_rv_pack_inspection_draft` | `batch_id`, `run_id`, `expected_draft_revision`, exact A/B/C `checks`, `request_id` | Immutable hash/timecode-bound draft observations plus actual technical probes; no human QA/release |

The common original browser/binding rights are `production.read`,
`production.bind`, `marketing.read`, `generation.read`, `generation.plan` and
`generation.qa`; render additionally requires `generation.run`. These are
existing grant intersections, not grants created by schema emission. Render
annotations are readOnly:false/destructive:true/openWorld:false because it writes
local outputs and consumes local compute, with no provider/public-world effect.
All other mutation definitions remain readOnly:false; status alone is readOnly.

The synchronous render companion can take up to three180s local process
deadlines. Host integration must use an explicitly reviewed bounded local-worker
executor for that call. This is not an assertion of fast live production latency.
The fixed worker starts the pinned ffmpeg process under shared native admission,
then waits outside it. Original grant/source checks precede each initiation and
the immutable final catalog/variant commit. No arbitrary process API is exposed.

The render plan source is actual `RVPlanSource`, not caller JSON. Its separate
`accept_local_rv_plan` purpose displays the source original and exact timed cues
with the three native C5 A/B/C treatments. The 300s review/challenge TTL limits a
new browser decision; the stored local-edit instruction can remain current
afterward only under that exact live original grant/client/session/source/latest
draft. It never renews paid permission. Revoke or superseding cue revision blocks
render/status/output access to the old instruction.

`RVWorkflowReviewHTTP` dispatches the shared proposed `/production/review/<id>`
path to the fixed generic workflow or RV component using exactly one existing
server-owned pending row; collisions fail closed. RV preview has the separate
proposed `/production/local-rv-original/<review_id>/<master_sha256>` route. No
listener/Caddy route is installed. Every component enforces cookie/current
original grant; all decisions require exact same-Origin POST, nonce, CSRF and
server proposal digest. Preview GET/HEAD is read-only and never creates approval.

## Pack release and originals

`RVOriginals.open_original(p,"rvoutput_<rv_run_id>_[ABC]")` returns a
`native-vault-original.v1` receipt and bounded chunks/close. The six public ref
fields are `native_asset_id,sha256,bytes,mime,kind,metadata_revision`.
It also verifies exact owner, current edit receipt, FD/inode/size/hash before
streaming and per-chunk current proof; duration remains unverified metadata.
`.asset` supplies authenticated delivery; `RVWorkflowOriginals` adds this reader
to the frozen native/core-output mux without editing it.

`RVPackExports.current_for_batch(p,batch_id)` returns:

```json
{"schema":"reels-local-rv-release.v1","batch_id":"...","batch_digest":"<core>",
 "complete":true,"originals":["six-field refs, three per EC"],"packs":["exact technical probes and all native draft checks"],
 "human_pack_review_required":true,"output_qa_accepted":false,"export_verified":false,
 "paid_calls":0,"published":false}
```

The root's `WorkflowProjector._release` includes this entire source and all RV
originals in a real `workflow_release` browser review. `WorkflowReports` returns
export_verified:true only from its exact current browser receipt and accepted
master hashes; frozen `generation_batch_release` then records release. Master
QA, an edit receipt, successful ffmpeg, or `complete:true` alone cannot release.
No output report is a Test PASS or a publication instruction.

MCP responses retain the frozen core wrapper `{isError, structuredContent:
{ok,result|error,server_time},content:[text JSON]}`. `server_time` is response
time. Provider clocks are null unless actually supplied; status does not fake a
fresh provider observation. Errors expose fixed codes, never raw native errors,
private paths, URLs, headers, cookies, grants or credentials.
