# Native ContentInbox authoring, source only

This isolated, disabled-by-default package uses the existing Marketing queue domain functions. It does not register tools, open a listener, create a grant, initialize a database, approve a plan, generate media, refresh providers, download source media, or upload originals.

`contracts.definitions()` supplies six closed MCP definitions. `NativePlanService.call(principal, name, args, fresh_original=...)` is the catalog entry point. The catalog must bind the original bearer with `ExistingOwnerAccess.bind`, pass the same principal, enforce the reviewed package source hashes, and supply the already-reviewed shared admission context. The optional freshness callback supplements the mandatory original-request reauthentication; it cannot replace it. Read definitions require `production.read`, `generation.read`, and `marketing.read`; writes additionally require existing `generation.plan`. No new scopes are introduced.

The fixed intersection is tenant main, Vincent owner, native task owner ceo, current native Generate mode and Marketing access. No caller tenant, owner, path, URL, SQL, native module, endpoint or grant selector exists.

## Actual API coverage

| Connector operation | Authoritative current native function | Behavior |
| --- | --- | --- |
| Inbox context | `state.get_gen_queue` saved shape | Bounded saved rows and revisions; legacy rows stay unowned |
| Manual item create | `genqueue.add_manual`, `edit_item` | Native media IDs resolve to indexed own bytes; non-EC native dedup overwrite is refused |
| Linked EC/RV create | `reel_workspace.queue_variant`, `production_packet`, `queue_fields` | Requires the task's saved EC/Test/account links and native reviewed creative packet; no creative rewrite |
| Item edit | `genqueue.edit_item` | Current task/queue/item revisions and origin required; native approval pointers invalidated; unrelated manual fields retained |
| Plan context | saved queue plus `production_router.route_job` | Never calls `_plan_item`, `create_plan`, media resolution, or a provider |
| Native plan save | `genqueue.create_plan`, `_plan_item`, `state.save_gen_plan` | Exact saved native jobs and append-only task/original-grant receipt; refuses native history truncation and plan ID collisions |
| Owned plan context | connector immutable receipt plus current native queue/plan/media | Cannot adopt legacy plans by URL, title, task ID, creator or matching bytes |

The actual current native ContentInbox is `state/gen_queue.json`. Native plans are `state/gen_plans.json`. There is no separate ContentInbox class. Current native content types are Reel and carousel. A standalone general image plan API is absent; this package preserves native image preproduction but does not invent one. Saved unsupported video routes, missing storyboard packages, unresolved durations and missing media/creative acceptance remain explicit downstream blockers.

`assets.references` preserves caller order and explicit roles. Optional `first_frame_asset_id`, `storyboard_asset_id` and `audio_asset_id` resolve only own indexed originals and set native fixed `first_frame`, `storyboard`, `audio_reference` fields. A role label alone does not set those fields. An explicit null clears that binding on edit; omission retains the old binding and its origin facts. These bindings do not imply human acceptance. `options`/`patch.settings_overrides` permits only duration 2–30 seconds, resolution, aspect ratio and audio booleans; contradictory audio booleans are refused. No budget or approval evidence is created.

## Original authority and recoverable saves

Construct `NativeQueuePort` with the already-open protected native backend and exact reviewed `native-source-pins.json`. Actual loaded native module paths must match that root. Source checks run before staging, saves and reads. Staging clones only exact unwrapped native domain function code into a private fixed-state namespace; native saves are captured in memory. Existing mutation wrappers are not executed during staging. Commit calls the actual native `state._save` on one of the two fixed stores, under the supplied shared admission, after fresh original-grant, native owner/task, source and exact media checks. Admission-decorated state writers still run during actual commit.

`OriginJournal` and `SavedNativeAssets` constructors never provision schema or data. The immutable origin journal must already exist with the exact schema/triggers defined in `journal.SCHEMA`; that constant is used by disposable tests only. Its creation for ongoing access is a separate deployment/provisioning gate. Native asset reads are fixed indexed `gen_asset` reads and canonical files under the existing `generate/media`, with bounded hashes and fixed MIME/ext pairs.

The original grant/session/client binding, exact request digest, current task revision/source digest, staged before/after native snapshots and asset facts are persisted before any native save. Same-request recovery checks exact before/after hashes and records completed phases. This is recoverable coordination across JSON and SQLite, not an atomic cross-store transaction. Lost responses cannot create duplicate items/plans. A failure after dispatch returns only a bounded uncertain receipt; it withholds private task/media results. There are no provider retries. Archived rows/history, unrelated manual fields and externally changed items are never overwritten.

## Internal route handoff

`read_owned(principal, native_plan_id)` returns the exact immutable `native-owned-production-plan.v1` record; `current_owned` additionally checks current task semantic lineage, native jobs/digest, native planning inputs and original media bytes. The record contains `owner`, exact native `task` and brief/source digests, exact `native_plan` and whole-snapshot `native_plan_digest`, ordered `queue_items` with original assets and EC creative links, and `origin` containing receipt/client/original-grant binding/request digest. Asset locations and file identities are private internal data. Public context omits them and raw native jobs.

`native_plan.digest` is the native jobs digest; `native_plan_digest` pins the entire immutable snapshot. All assets have `human_accepted:false`, `paid_approval:false`; plan `human_creative_acceptance` and `paid_approval` are null and `ready_for_generation:false`. Separate current browser acceptance/media QA, account/Test/EC gate proof, upload consent and exact paid/budget approval are still required by execution. Legacy EC saved source URLs are evidence, not proof of owned local originals.

## Source overlap and activation gates

No native, frozen dependency, current main, runtime config, unit, database schema, key, ACL or network setting was edited. `native-source-pins.json` records actual inspected current Marketing source; `_inspect/marketing-write-current` matches desktop source at review time. Existing admission-patched `production_marketing_runtime_candidate/native_payload` differs and must be reviewed/composed against the actual host version, then supplied exact matching pins. Do not overwrite it with the inspected snapshot or silently accept changed source hashes. Root owns catalog/current-main wiring.

Windows tests execute disposable copies of the actual current native Python domain functions, real signed RS256 bearer verification/existing OAuth grant and SSO readers, immutable journal and indexed native media fixtures. The Generate/Marketing task source adapter is an explicit fixture; an actual native application or current Linux host is not exercised. Linux shared-admission serialization across all native/grant/media writers, sandbox access, protected source paths and process/UID policy remain deployment integration checks. No live activation is claimed.

Run `python -B -X utf8 -m production_plan_authoring_candidate.verify`. See `verification-result.json`, `test-output.txt` and `file-manifest.json` for the frozen evidence.
