# Native Vault saved-data adapter — inactive

This candidate implements 23 fixed saved-data tools over the current native HoleAI Generate domain. It is separate from paid generation, editing execution, publishing, task completion, Test decisions and stage transitions. No tool is registered or activated.

`NativeVaultAdapter.call(identity, name, args)` executes exact source-pinned native bodies for asset metadata/collection membership, collection and character CRUD, prompt upsert, settings merge and stored-job deletion. Saved asset/detail/settings/prompt/job views use the native helpers. `loadNative` cold-extracts 17 exact route callbacks and their helpers; it rejects a changed source or an added `await`, strips only the non-await callback's `async` modifier, and runs its unchanged body inside the actual native `Store.transaction`. It does not instantiate `createGenerate`, `Store`, the application, WaveSpeed, Sharp, or a tools host. It performs no provider calls or refreshes.

The desktop equality audit compares eight current source files with `_inspect/holeai`. `desktop-parity.json` records exact hashes and observation time. This proves the inspected desktop bytes; it makes no claim about current VPS parity. `coverage.json` inventories 55 native routes/helpers/host channels with file/line references and inactive/separate/excluded status.

## Fixed API

```js
const native = await loadNative(nativeSourceRoot, {dependencyRoot, parserRoot});
const readStore = openReadOnlyStore(existingNativeDatabase, native.Store);
const vault = new NativeVaultAdapter({
  native, readStore, writeStore: existingSourceOwnedStoreOrNull,
  mediaRoot: existingGenerateDirectory,
  binding: {tenant, subject, user_id},
  current: (originalIdentity, exactToolName) => freshPublicOriginalRequestProof,
  withAdmission: fn => runInsideTheReviewedOuterNativeAdmission(fn),
  enabled: false,
});
```

Every path and owner binding is server configuration. The public tool arguments have no path, URL, tenant, owner, key, raw SQL or arbitrary RPC selector. The constructor provisions nothing. The read factory opens an existing database with `readOnly:true`, `query_only=ON` and no native constructor/migrations. Each read uses a read transaction so its result and revision refer to one saved snapshot. A writer requires an actual existing source-owned Store and mandatory injected admission, followed by the native SQLite transaction.

The proof contains only `active, tenant, subject, user_id, client_id, grant_id, session_hash, scopes, allowed_tools, user`. `user` is the current native `publicUser` projection. The six original identity fields must remain identical. Both signed Vincent and Eleanor fixtures can use their own Vault when native `allowed()` permits Generate; neither role can select another account's records. The optional `ExistingVaultAuthority` is an authorizer-only existing-JWT/grant/session reader for offline integration and reuses the frozen native JWT parser and native user/session projection. A writer need not load it or receive a bearer/grant database.

The Python runtime and typed original stream are implemented in sibling `production_vault_transport_candidate`; the original signed request remains in Python's existing WorkflowAccess context.

## Bounds and preservation

Pages default to 20, cap at 50, and have bounded offsets. Inputs are closed schemas, batches cap at 20, records cap at 64 KiB, and each owner/kind source set caps at 2,000 records / 2 MiB before native materialization. Oversized data fails explicitly. Public results cap at 180 KiB. URLs, raw provider diagnostics/requests, secret-named keys and unknown saved input fields are omitted; native mutable/manual fields are retained in storage.

Every mutation requires an exact owner snapshot revision, request ID and reason. Native effects, immutable retry receipt and native audit entry commit together. Concurrent processes recheck the receipt inside `BEGIN IMMEDIATE`; exact repeated requests produce one effect, while changed arguments or original grant/client/session conflict. Receipts include a deterministic integrity digest and are appended as fixed new native record kinds, without schema creation. This is not protection against a privileged database operator rewriting both a record and its digest.

Asset, collection, character and job deletion is **destructive** and requires `confirm_delete:true`, a dedicated delete scope and an explicit named call. Native code supports deletion, not archive. Collection deletion removes memberships and retains files. Character deletion retains native asset tag IDs. Job deletion does not cancel or retry provider work; `with_media` must be explicit. Missing/foreign batch targets fail before native effects instead of silently continuing.

Native `removeMedia` unlinks files before returning. The adapter captures only exact preflighted native unlink intents so auth/CAS rollback cannot lose bytes. It commits native DB effects plus an immutable receipt first, then rechecks current original authority and file identity for exact-path cleanup. A partial cleanup is reported with `data_committed:true` and `retry_same_request:true`; DB+filesystem is not presented as atomic. A late revoke returns only minimal phase state, never a revoked result body. No automatic retry uses a new request ID.

Native seeded prompt overrides share a global `(kind,id)` key. The adapter blocks a foreign existing ID, including the native seed collision case; it does not overwrite another person's override or invent a new key/schema. Changing that native product behavior requires separate work.

## Trusted original bytes

`NativeVaultOriginals(vault,{enabled:false,maxBytes:512*1024*1024,chunkBytes:1024*1024}).open_original(identity,native_asset_id)` returns a trusted server-only `{receipt, chunks(), close()}` handle for native image, video or audio. No caller supplies a file path or URL. It verifies the owner index and row, fixed media root, all non-symlink ancestors, a regular single-link file, native byte count, opened FD/inode/device, and stable size/mtime/ctime. It hashes exact original bytes and rechecks current original-grant authority and file/record identity while hashing and streaming. The hard limit is configurable only by the operator and cannot exceed native upload's 1 GiB; the default is 512 MiB.

Receipt schema `native-vault-original.v1` binds native asset ID, tenant/subject/user, actual SHA-256, byte count, MIME/kind/ext, saved dimensions and metadata revision. MIME is explicitly `native_saved_metadata`; duration remains null/unverified. It asserts neither media-format QA, accepted human QA, immutable durable storage, provider upload nor dispatch permission. Saved metadata tools always report `original_bytes_verified:false`.

## Verification and limits

```powershell
node --disable-warning=ExperimentalWarning --test production_vault_candidate/tests/test_vault.mjs
```

The existing Node 24 runtime, Zod and a TypeScript runtime with its AST API are used without installation. The inspected desktop has TypeScript 7's version-only API; fixtures select the already installed Self TypeScript 5.9 AST runtime. Explicit operator dependency/parser paths are part of deployment review. On Linux fixtures may use existing Self dependencies via `VAULT_FIXTURE_DEPENDENCY_ROOT`; active runtime configuration has no automatic filesystem search.

The suite uses actual native Store constructors only to provision disposable SQLite fixtures, then exercises real handlers, two signed identities, cross-owner denial, native mode/grant/client/session revoke, stale revision, immutable retry tamper, concurrent processes, no-refresh reads and original-byte streaming. Windows cannot create the adversarial hardlinks/symlinks under AppContainer, so those two actual filesystem tests are explicit skips and must run on Linux.

Remaining gates: current VPS source/role/permission verification, the unified catalog installation, exact three new scope/tool consent and a reviewed source-owning worker. A gateway or tos worker must not gain whole native workspace RW merely by importing this adapter. Shared admission must be the real reviewed cross-process native guard; fixture null guards are not production evidence. See `ACCESS-PROPOSAL.md`.
