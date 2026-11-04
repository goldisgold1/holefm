# Personal task bridge privilege composition

This is an **inactive source-only candidate**. It starts no listener, socket,
service, timer or automation; it reads/writes no live state or configuration and
creates no grant or permission. SSH was not attempted. Frozen peer/native files
are unchanged.

The gateway's existing `hole-mcp` read role keeps TaskAccess/NativeMarketingSource
reads. A delegating TaskBridgeCatalog forwards the original seven-name task
protocol to the existing `tos` Self worker; only the four personal tools are
eligible in this composition. `tos` uses TaskBridgeService and the real fixed
Node port. Its access/source objects are remote proxies to the existing
same-resource `hole-mcp` authorizer. **No grant journal, HoleAI DB path, signing
key or backend credentials are supplied to the tos factory.** Node receives only
verified identity, task packet, team and source-only configuration.

The original bearer stays in the existing Python request ContextVar and travels
only over the private same-resource verifier IPC. The authorizer revalidates its
signature/resource, original grant/client/session, exact tool allowlist, native
actor and required scopes for every callback. It never authorizes from a Node
identity alone. Metadata eligibility is distinct from actual signed execution
scopes and creates no grant.

## Factories

`composition.py` exports:

```python
compose_authorizer(existing_authorize_worker, task_access, native_marketing_source,
                   check_sources=reviewed_guard, enabled=False)
compose_self_worker(existing_self_worker, authorizer_transport,
                    resource=current_resource, node=fixed_node,
                    self_app=fixed_app, self_data=fixed_data,
                    workspace_root=prepared_code_root,
                    native_pins=reviewed_native_pins, code_pins=reviewed_code_pins,
                    check_sources=reviewed_guard, enabled=False)
compose_gateway(existing_catalog, task_access, native_marketing_source,
                self_transport, enabled=False)
```

False returns the original object without source, DB, process or socket access.
All enabled factories **reject `company_enabled=True`**. The seven names remain
closed protocol contracts, not an activation claim for Company tools.

The production transports are `PinnedUnixClient`, `TaskWorkerClient` and
`AuthorizerClient`. Only two existing fixed Unix paths are accepted. Example
operator-only identities, to be resolved from the already reviewed local users:

```python
to_authorizer = PinnedUnixClient('/run/hole-mcp-write/authorize.sock',
    socket_owner_uid=tos_uid, socket_owner_gid=0,
    server_uid=hole_mcp_uid, socket_mode=0o660,
    check_sources=reviewed_guard)
to_self = PinnedUnixClient('/run/hole-mcp-write/self.sock',
    socket_owner_uid=hole_mcp_uid, socket_owner_gid=hole_mcp_gid,
    server_uid=tos_uid, socket_mode=0o600,
    check_sources=reviewed_guard)
```

Socket file owner and kernel server UID are deliberately separate. Before any
bearer is sent, the client checks canonical parent ownership/no group/world
write, socket owner/group/mode/type/inode and Linux `SO_PEERCRED`. It checks the
inode again after connect and response. There is no Windows/TCP/proxy fallback.
The inbound strict handler obtains peer UID from the kernel and keeps the
existing 12-second read timeout, 82 KB request/260 KB response budgets and worker
slot controls. Only closed callback operations exist: admit/current/current_actor,
source/team/native_team/eligible. There is no generic RPC/SQL/path/shell callback.

`ReviewedSources` requires an exact operator-reviewed relative-file/hash set and
rejects traversal, symlink, replacement, missing and changed files. The production
guard must cover the direct runtime/dependency files in `source-manifest.json`,
plus the actual existing native Marketing source pins maintained by
NativeMarketingSource. Test-only in-process transports and no-op guard functions
are fixtures and are never production factory configuration.

## Read-only registry derivative

The frozen candidate opened the Self registry RW and began IMMEDIATE even for a
personal plan, while the existing writer sandbox permits RW only to the two
approved personal workspace directories. `build_overlay.py` prepares a narrow
derivative without editing the frozen source:

- Native registry `DatabaseSync` always opens `readOnly: true`.
- Its outer transaction is actual `BEGIN` (read), never a pretended writable lock.
- Company task mutation and Company receipt replay reject before native effects.
- Imports select these exact derivative access/bridge classes.

`personal-registry-readonly.patch` records every changed line.
`overlay-source-manifest.json` records exact input/output hashes.
`check_overlay.mjs` parses the files with the existing native TypeScript parser
and asserts the RO registry open, read transaction and both Company guards.
`PersonalRegistryReadOnlyPort` is the original FixedNativeTaskPort subclass with
one fixed, additionally pinned stdio entrypoint; that entrypoint changes only its
imports. Native personal task/audit/receipt methods, workspace IMMEDIATE commit,
source and original-grant callbacks remain unchanged. No broad business logic,
reconciler, provider call or Calendar flow was introduced.

## Existing descriptor/worker overlaps

See `overlap-audit.json` for exact paths and symbols. The current worker CLI does
not load these factories. A future reviewed launcher must explicitly compose the
existing role and pass its already inherited descriptor to
`adapt_inherited_server`; this function never calls bind/listen. It uses the
existing Server/8-slot worker implementation. That Server briefly allocates and
closes its ordinary unbound placeholder socket when accepting an inherited FD.
The original `main` authorize branch reconstructs a plain Worker; a launcher must
not discard the new wrapper at that branch. No launcher/unit/config was edited.

The gateway must use the wrapping catalog before the old prefix-based WriteClient:
`marketing_task_add_to_self` belongs to the Self worker despite its name. The old
WriteClient would route a `marketing_` name to the Marketing worker. This candidate
does not modify that global router or expand its older tool allowlists.

## Verification and remaining deployment gates

Commands (all test state stays under this candidate's `_test_tmp`):

```powershell
node task_bridge_transport_candidate/check_overlay.mjs
node --test --test-reporter=tap task_bridge_transport_candidate/tests/test_overlay.mjs
python -m unittest task_bridge_transport_candidate.tests.test_transport -v
```

The Node suite uses actual native classes/SQLite, a real RO registry connection
and an additional guard that fails any attempted registry write or BEGIN
IMMEDIATE. It proves Add→Self plan, atomic local task/audit/receipt changes,
precommit revocation rollback and Company rejection without mutation.
Python end-to-end tests use real signed fixture JWTs, native SSO/grant rows,
actual Marketing domain projection and the complete Node pipe. Role instrumentation
rejects grant/HoleAI reads from tos and proves Node is launched only in the
simulated Self role. They prove bearer absence from Node messages. Synthetic
UID/path tests cover the Linux boundary logic; three actual Linux socketpair
kernel tests are skipped on Windows and must run on Linux before activation.

No current VPS/source/UID/unit/descriptor parity was checked. Read-only WAL/SHM
operation in the actual Self sandbox and inherited descriptor composition still
need Linux validation. Personal linked-task writes materially expand the old
personal writer surface; the original signed grant must explicitly include
`self.tasks.write` and the exact four new tool names. No eligible-scope metadata
or user absence substitutes for consent. New Company scopes and registry hub RW
remain a separate reviewed action-time permission gate. No live smoke task was
created, linked, scheduled or assigned.
