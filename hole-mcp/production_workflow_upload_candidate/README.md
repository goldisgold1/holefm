# Generic owned workflow original transfer

Source-only, disabled by default. This package adds a fixed private original-upload worker for image, video and audio. It does not register a tool/route, create a credential/client/grant, initialize a database, edit a native file/schema, generate paid media, download anything, or alter a security/network setting.

The owner must separately authorize reuse of the existing owner's workspace WaveSpeed key before deployment sets `credential_reuse_enabled=True`. Both `enabled` and credential reuse default to false. No activation or real provider/key call is part of this deliverable.

## Integration contract

Construct `WorkflowOriginalRuntime(existing_owner_access, actual_workflow_review_service, WorkflowPins(...), originals, native_data=..., upload_journal=..., native_admission_root=..., operator_upload_hosts=..., admission=..., held_check=...)` from protected existing configuration. It extends the frozen `OriginalRequestRuntime` original-bearer and supervision model. The actual workflow review service must use that exact owner-access instance. The existing SSO native workspace database must equal `native_data/workspace.sqlite`. Constructors never initialize a schema, key or store.

Internal entry points:

| Method | Result / authority |
| --- | --- |
| `prepare(original_authorization_header, target, request_id)` | Existing workflow browser review; no upload consent or provider call is manufactured |
| `execute(original_authorization_header, target)` | Current exact browser upload receipt plus the original signed grant; private fixed child transfer |
| `read_upload_receipt(principal, native_asset_id, sha256)` | Private dictionary with verified `url`, reference, provider, same six original facts, effective expiry and browser authorization reference |
| `record_input_provenance(principal, native_asset_id, sha256)` | Same full current checks, then idempotent append-only existing approval-audit entry and immutable provenance facts; no provider call |

The last two methods require the original access binding to remain active in the calling Python thread. They are internal execution helpers, not public generic read tools. A compiler needing a URL string can use `runtime.read_upload_receipt(p,id,sha)['url']`; never expose that URL or the original bearer as a model-supplied field. Root owns catalog/factory/current-main wiring and host authorization; this package installs nothing. The existing browser policy retains its `production.read`, `production.bind`, `generation.read`, `generation.plan` requirements, intersected with the native original proof's `marketing.read`; no scope is added or inferred.

Targets are exactly one of `{studio_plan_id}`, `{native_plan_id}`, or upload-only `{batch_id,job_id}`. The exact browser package is `production-workflow-review.v1` / `authorize_workflow_upload`; every original is exactly `{native_asset_id,sha256,bytes,mime,kind,metadata_revision}`. No supplied owner, tenant, URL, file path, SQL, route, executable, provider, key or approval boolean is accepted. Bounds are 1–32 distinct original IDs, 512 MiB per original, 1 GiB total, 64 KiB byte frames and a bounded supervisor deadline. Native image/video/audio MIME types are a fixed allowlist. The native upload API consumes a Blob; one original is processed at a time, but parts, concatenation, recorder copy and Blob can consume more than three times that file's size. This is bounded private byte transport, not streaming-to-provider or a low-memory upload. Actual host memory/process limits remain an integration check.

## Original ownership and generated outputs

Use `originals.WorkflowOriginals(native_wrapper, accepted_output_reader)`. `native_wrapper` is the actual `VaultWorkflowOriginals` / native-vault facade with `open(p, six_fact_ref)`. It returns a handle with `.receipt`, synchronous `.chunks()` and `.close()`. The runtime checks exact six-fact equality, owner/native user, current original-byte/ownership verification and absence of prior upload authorization. The provider remains responsible for current native roster/Generate rights, stable FD/file identity and owned indexed records; those existing checks are retained.

The output namespace is fixed `output_<job_id>`. The output reader must expose `open_original(p, output_id)` and return `trusted-batch-output-original.v1`, `accepted:true`, `ledger_row_digest` plus the exact same owner/original facts and verified flags. Root's upload-only `AcceptedOutputOriginals` wraps the actual ledger reader, requires current `qa_pass` and saved QA reference, and verifies current PASS/ACCEPT_OUTPUT, resolved request fingerprint and original SHA before/after streaming. A native-vault-shaped preview receipt cannot authorize a generated-output transfer. Ownerless, pending, failed, changed, uncollected or hash-mismatched outputs are refused.

Accepted QA or an earlier creative/paid approval is not upload consent. A separate exact upload browser decision is required for generated outputs. The output ID/hash comes from the current saved ledger projection, never a caller path or a guessed asset. A new intermediate can change the original list; prepare a new exact upload review/request. Existing committed originals can be reused without a new POST only while the original grant, code, bytes, receipt and the new exact browser authorization all pass current checks.

## Fixed transfer, audit and uncertainty

Python retains the original bearer and exact grant context. The child receives only fixed server configuration, six original facts, bounded original bytes and non-secret fresh proof. No bearer/grant ID/key or raw original/generated-output path enters the child protocol. Every frame is closed, sequential and bounded. Original hashes are checked during streaming and again in the child. A fresh current review/source/ownership/original-grant check runs under the existing shared admission immediately before the fixed POST.

The child imports source-pinned actual native `Store`, `Keys` and `WaveSpeed` modules. It uses Store/Keys prototypes over the already-existing read-only workspace SQLite and existing owner-only master file. No constructor, migration, key setter, credential fallback, native URL-cache write or application startup is used. The only outbound effect is the actual native `WaveSpeed.upload` binary endpoint with redirects disabled and a fixed timeout. Returned URLs must be HTTPS destinations on the exact operator-reviewed upload host allowlist.

The frozen `NativeUploadRecorder.url` / `UploadJournal` durable intent, current proof, admission, commit and uncertainty rules are reused unchanged. A narrow subclass extends only the image snapshot check to the fixed generic MIME/byte contract. The same existing immutable upload schema is used; no schema is added. Existing approval-audit entries link every original intent to exact browser reference/proposal and original grant/session/client. `record_input_provenance` appends a separate hash-bound provenance audit entry without duplicating it on retry. The review store and runtime must use the exact same shared admission callable; startup refuses a different callable. On Linux startup and active child leases also verify the actual frozen `held_for(native_admission_root)` registry, not just an injected callback. Actual grant/native/media writers must already join that same physical gate; this package cannot silently install or widen their coordination.

Intent precedes POST. A lost response, process failure, timeout, rejected destination or uncertain transfer never starts another POST for the same original grant/asset/hash. Completion after grant/source/consent revocation withholds the URL. Receipt reads check immutable intent/result/audit digests, exact current original grant, full original bytes/metadata, source hashes, HTTPS host and current TTL-bound browser consent; effective expiry is no later than either the recorded receipt or current browser authorization. URL caches are not proof.

The supervisor starts one fixed Linux child through `child_exec.py` with PR_SET_PDEATHSIG, a parent-ID race check, a sanitized environment and no shell/listener. On any failure it kills the child before releasing a held native admission. The production class fails closed on Windows. Windows test subclasses run only the disposable fixture worker with an in-process lock; they do not establish Linux kernel/sandbox/writer integration.

## Evidence and remaining checks

The tests use real signed RS256 original access, the existing native SSO/grant reader and existing immutable browser review/decision service, current native Store/Keys/WaveSpeed prototype code, bounded private byte RPC, existing upload/approval schemas and ephemeral encrypted synthetic keys. They inject a local FormData transport and synthetic native-vault handles. Output tests execute Root's actual `LedgerOriginals` and `AcceptedOutputOriginals` over a disposable saved ledger and real hash-addressed file; its authority/QA source is an explicit fixture. No real human decision, provider, live key, paid generation, listener or network is exercised.

Run `python -B -X utf8 -m production_workflow_upload_candidate.verify`. Linux parent-death and actual flock tests are authored and honestly skipped on Windows. Host source/version reconciliation, all-writer admission participation, actual runtime UID/sandbox/file access, existing-key reuse approval and public catalog/registration remain deployment gates. No pin refresh, native/server edit, grant expansion or activation was performed.

`runtime-pins.json` is the reviewed source-only prototype baseline, not a claim about the current host. Supply exact reviewed current imported native source pins when Root composes this code after its native source merge; differing bytes require review. Frozen authoring and other packages remain untouched.
