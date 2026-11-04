# Source overlay assembly only

1. Retain the existing frozen packages. Copy this new package beside them using the same relative names recorded in `sources.FROZEN`; do not replace their files or copy a stale whole native checkout. The actual imported native `store.ts`, `keys.ts`, `wavespeed.ts`, and `production-native-writers.mjs` come from the already-reviewed current native code root. Review differing current host bytes and compose them separately; `runtime-pins.json` is the tested prototype baseline, not permission to refresh host pins.
2. Keep the current repaired main, OAuth broker, original owner access and its actual-package startup guard. This overlay does not edit a main, discovery ceiling, tool catalog, broker/store constructor, service unit, grant, profile, ACL or route. Root owns any additive catalog/entrypoint composition.
3. Use the actual existing `WorkflowReviewService` with the exact same `BrowserBoundOwnerAccess` instance as the runtime. Pass `admission=review_service.store.admission`, which must be the already-existing shared native/grant/media writer fence. No second review mutex is accepted. Linux checks the actual frozen admission registry at startup/leases; Windows production startup is blocked at the fixed worker launch.
4. Compose originals with `WorkflowOriginals(VaultWorkflowOriginals(existing_native_vault_facade), AcceptedOutputOriginals(existing_ledger_originals))`. The second adapter is upload-only; a pending/failed QA preview reader cannot stand in for it. Root's actual accepted reader supplies current QA and exact saved output hash proof. Every original must match the current six-fact browser proposal, not a caller path or a guessed output ID.
5. Derive `native_data` from the parent of the existing SSO main workspace SQLite, and reuse the already-existing upload journal path, canonical native admission root, reviewed native source root and explicit upload host allowlist. Keep both flags in `operator-defaults.json` false. Do not initialize a database, master key, provider client credential, scope grant, directory or network listener in startup.

The following shows dependency composition, not an activation command:

```python
pins = WorkflowPins(reviewed_native_code_root, reviewed_exact_source_union)
originals = WorkflowOriginals(native_vault_wrapper, accepted_output_reader)
runtime = WorkflowOriginalRuntime(
    existing_owner_access, existing_workflow_review, pins, originals,
    native_data=existing_native_data,
    upload_journal=existing_upload_journal,
    native_admission_root=existing_admission_root,
    operator_upload_hosts=reviewed_upload_hosts,
    admission=existing_workflow_review.store.admission,
    held_check=lambda: held_for(existing_admission_root),
    enabled=False,
    credential_reuse_enabled=False,
)
```

The HTTP/catalog layer retains the signed original Authorization header in Python, verifies its actual tool allowlist, and keeps that same original access binding while using internal receipt/provenance helpers. It passes the real framework header to `execute(header, closed_target)`; Authorization is never a tool argument, subprocess environment variable or child configuration field. The child launch is fixed, private and supervised; there is no socket/URL/command selector.

After actual host source, Linux writer/sandbox and resource checks, activation still needs the user's action-time authorization for the precise ongoing capability: reuse only the existing main Vincent owner's workspace WaveSpeed key to POST exact separately browser-approved own image/video/audio originals to `https://api.wavespeed.ai/api/v3/media/upload/binary`, using the reviewed returned-upload host allowlist. This does not authorize a new key, OAuth client/grant/scope, public route, blanket tenant, paid generation, refresh, publication or automatic retry. Per-original upload consent, paid/budget approval and creative/QA acceptance remain separate existing decisions.

For Root's internal WaveSpeed compiler, `runtime.read_upload_receipt(p,native_asset_id,sha)['url']` is the only verified URL source. `runtime.record_input_provenance(p,native_asset_id,sha)` records the corresponding immutable existing-audit linkage. Both reject missing original request context, changed grant/client, source drift, stale browser consent, changed bytes, failed output acceptance and uncertain/uncommitted transfers.

Run the new package's `verify` module before a new freeze; it uses only disposable fixtures. Do not run frozen upstream verifiers that replace their receipts. Actual Linux tests and real provider acceptance remain unverified until the separately authorized deployment environment is exercised. No direct chat/voice capability is claimed by source assembly.
