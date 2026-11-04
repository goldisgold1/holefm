# Native Studio recipe planning candidate

Inactive source-only implementation for HoleAI Generate's four native recipes
and cached-schema Playground image/video. No frozen/native file changed. No
listener, grant, key, activation, provider upload, model lookup, submit or refresh.

`planner.mjs` compiles only exact whole-file-pinned native pure sections:
DEFAULT_SETTINGS, BACKBONES, VIDEO_MODELS, fillPrompt, refField, settings, compose,
prompts, and the actual `/api/generate/run` handler body. It never constructs
createGenerate or the native app/Store/Keys. A read-only in-memory native Store,
recording wsUrl and submit functions, and a captured model cache replace effects.
The recording submit creates no native job. The actual native run-handler Zod
chain is a fixture over independently validated inputs; this does not claim
native Zod validation. Models() reads only the injected saved cache.

The resulting closed `native-studio-job-dag.v1` preserves selected model IDs,
prompts, merged native settings, ordered owned references, native source IDs and
hashes, model schema and price provenance, counts, native fallback behavior and
dependencies. Every job has its own digest and exact paid approval requirement.
With an explicit saved frame, Clone Video records the native identity step and
expands its native `next` into a separate motion job. Its image is
`{from_job:key,requires:'qa_pass'}`. Without a frame native behavior stays one
motion job using the first saved identity reference. No missing frame is invented.
Native recipe counts are preserved, not silently converted to three candidates.

Playground accepts only fields in a bounded previously captured model schema.
Raw provider URLs, file paths, owner/tenant/key selectors, caller dependency
objects, unknown parameters and external schema references are denied. Media
uses owned native asset IDs in `assets`, never a raw URL. Complex unsupported
schema constraints or an unverified cached output kind fail closed. No claim is
made that every possible provider schema is supported.

Native `WaveSpeed.cache` is private process memory, not a Store model table.
Composition must supply an actual already-captured cache with timestamp and
digest. This candidate does not create a fictional native cache row or refresh
one. Native `WsModel.basePrice` has no explicit currency or charge basis; the DAG
keeps currency/unit null. A separately verified complete price and ceiling are
required before exact human spending approval. Drafting is not that approval.

`service.py` adds a concrete fixed Node child and immutable preprovisioned draft
journal. `OriginalStudioAccess` reuses actual ExistingOwnerAccess.resolve and
for_principal, retaining the original signed request authority and real actor /
client audit data. Root composes its saved task/plan source guard. Used originals
are streamed and rehashed via the native owned reader before commit. The shared
admission must be outermost before the draft transaction; revision, idempotency,
audit and final current-authority/source checks commit atomically. It never
creates/migrates a DB or native record. Missing adapters/default disabled deny.

Service API: `StudioPlanner.draft(principal,request,expected_revision,request_id)`
and `read_owned(principal,studio_plan_id)`. Exact request and DAG fields are in
`contract.json`. The caller cannot choose credentials, owner, tenant, paths,
provider URLs, approval or budget. The returned draft has `approval:null`.

The frozen batch engine already resolves `from_job` only after QA PASS. A test
executes that exact pinned `_resolved` function unchanged. Root's NEW workflow
gateway owns the Studio V2 route/schema/provider/export extension: the old
WaveSpeed image-only route and triplet policy are never bypassed or relabeled as
Kie/Kling. Native legacy refresh auto-chain and uncertain retry remain explicit
hazards; they are not called or adopted as the executor. Browser upload consent,
creative acceptance, exact paid ceilings, output QA and release remain separate.

Run `python -B -X utf8 -m production_studio_recipe_candidate.verify` for the
offline Node + Python fixtures. Tests use synthetic owned data and no network.
The service fixture's RLock is synthetic; no Linux kernel admission or live
grant/access claim follows from it. Real source freshness, cache capture,
native byte/read admission and V2 execution require root's reviewed composition.
No deployment or native schema/config edit is part of this candidate.
