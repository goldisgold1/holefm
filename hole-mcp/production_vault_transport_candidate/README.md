# Fixed native Vault child transport — inactive

This sibling provides actual Python original-request → native Node execution and typed original bytes. It creates no listener, grant, service or native schema. All three flags (`enabled`, `write_enabled`, `originals_enabled`) default false. It must run inside a reviewed source-owning worker; its existence does not give the gateway or tos permission to open native HoleAI data RW.

## Root composition

`proof.NativeRequestProof(access, principal=lambda: current_original_principal, native_public_user=current_native_public_projection, tools=closed_tool_schemas, check_sources=reviewed_guard)` uses Root WorkflowAccess `resolve` / `for_principal`. `identity(exact_tool_name)` returns only tenant, subject, native user, current grant/client and a hash domain-bound to that original grant/session. Its callable rechecks those values and native Generate rights for each exact operation. It never creates/expands a grant, reads a provider key, or substitutes scope eligibility for actual token scope.

`port.FixedNativeVaultPort(...)` accepts only server-owned fixed Node/source/dependency/parser/native-DB/media paths, one fixed owner binding, exact runtime pins, current-proof callback and source guard. Use `current=proof`, and pass the real reviewed Python `with_admission` contextmanager. The entire mutating child request runs inside that Python guard. Parent callbacks execute on the same Python request thread; a reader thread only reads bounded stdout frames, so original ContextVars remain authoritative.

```python
proof = NativeRequestProof(access, principal=lambda: p,
    native_public_user=sources.generate_identity,
    tools=tool_schemas, check_sources=source_guard)
identity = proof.identity(name)
result = fixed_port.call(identity, name, args)
```

The child cold-loads pinned native definitions, opens an **existing** database read-only for reads, and attaches actual `Store.prototype` to the existing RW handle only for an approved mutation. `Store` / `createGenerate` / application constructors, native account/session creation, migrations and provider clients never run. SQLite `query_only` read snapshots are mandatory. Mutations invoke the actual native handler bodies and transaction. Fixed SQL in the library only validates native owner/index/size and stores immutable native retry/audit records; no SQL/path operation is a tool.

Linux launch goes through the pinned fixed `child_exec.py`, a narrow derivative of the frozen runtime helper. It sets `PR_SET_PDEATHSIG=SIGKILL`, rechecks the original parent PID before `execv`, and admits only the exact canonical Node binary and this candidate's `node_stdio.mjs`. Parent-side cleanup kills/waits the child before leaving the admission context. Production writes reject every non-Linux platform. Windows tests explicitly opt into a no-op kernel guard only for paths below this candidate's disposable `_test_tmp`; that fixture option cannot admit a production path or be supplied in tool arguments. The actual Linux parent-death test remains an explicit Windows skip.

`call(identity, name, args)` supports exactly the 23 entries in `tool-schemas.json`. JSON schemas validate before the child and inside it. Original bearer, raw session binding, grant database, signing keys and provider keys never cross the pipe. A second role may supply the same fixed proof callback through a reviewed private broker; the writer must not mount those authorizer files. Current native source drift and transport code drift are separate guards.

The protocol is one request per fixed child: 190,000 bytes per JSON frame, at most 4,096 named current-proof callbacks, 20-second normal deadline and at most 120-second original stream. No generic RPC, shell, URL, caller module, tenant selector or arbitrary process argument exists. Parent deadline is checked again after authority work and before returning a positive proof, so a delayed proof cannot authorize a native commit past the request deadline.

An exact minimal `phase` frame follows a real native SQLite commit. A late revoke/EOF/timeout returns only `data_committed:true` or unknown plus request ID, code and `retry_same_request:true`. A verified native pre-commit rejection remains a typed fault. No result body is returned after final original authorization fails. Retry the same request ID; do not infer rollback from a lost reply.

## Typed original reader

```python
with fixed_port.open_original(identity, native_asset_id) as original:
    receipt = original.receipt
    for chunk in original.chunks():   # each bytes value <= 65,536
        consume_without_changing_original_bytes(chunk)
    assert original.complete         # aggregate byte count and SHA verified
```

The native FD stays in the child. The receipt is the exact closed `native-vault-original.v1` contract from the library. Pull frames are capped at 64 KiB decoded; Python recomputes the complete SHA and exact byte count, rechecks original authority before/after chunks and at EOF, and closes/kills the child on revoke, timeout, early close or protocol failure. Aggregate original bytes default to 512 MiB and cannot exceed native 1 GiB. Memory remains bounded; the transport does not collect the whole original. This performs no upload, decoding/transcoding, provider request, format QA, duration inference or acceptance decision.

Original access requires both `originals_enabled` and the actual new `generation.vault.read` scope plus exact `generation_vault_asset_detail` allowance. The Studio/review caller must separately obtain its upload/paid/human-decision authority. Native MIME is saved metadata and duration remains unverified.

## Evidence and deployment boundary

Run `python -m unittest discover -s production_vault_transport_candidate/tests -p 'test*.py' -v` from the source root with existing Python/Node dependencies. Tests use actual Root WorkflowAccess signed JWT/grant/session validation, actual native Store fixture schema, real Node pipes, fresh callback checks and source-owned native effects. Both Vincent and Eleanor identities and cross-owner denial are exercised. Original byte transport is checked end-to-end, including hash, revoke and early process closure. Tests provision only disposable fixture databases below this candidate's `_test_tmp`.

No remote preflight was attempted. Actual Linux source-owner UID permissions and native writer/admission composition still need verification before installation. The library's two actual hardlink/symlink adversarial tests require Linux because Windows AppContainer disallows fixture link creation. Existing unrelated frozen packages and desktop/VPS code were not edited.
