# Personal task runtime — prepared, disabled

This addition closes startup composition for exactly four personal tools:
`marketing_task_link_context`, `marketing_task_add_to_self`,
`self_linked_task_context`, `self_linked_task_plan`.

`runtime.gateway` runs after the actual current OAuth discovery repair. Existing
descriptors and `call_result` consent challenges still pass through that repair.
The four exact task names reach the existing Self socket before the old
`marketing_*` prefix router. Company, production and chat extensions are absent.
No scopes are added: these tools use the existing `marketing.read`, `self.read`
and, for a mutation, `self.tasks.write`. Each original signed grant and exact
tool allowlist must authorize the requested action.

`runtime.build_worker` calls the actual existing authorize/self builder and then
adds the frozen transport composition. `worker.run` passes that composed object
directly to the existing inherited-descriptor adapter. It never reconstructs a
plain authorize worker, calls bind/listen, or selects another socket. Startup
requires the existing activation flag and exactly one inherited descriptor named
for the existing role. Windows cannot start the production Unix transport.

The verifier derives its ExistingSSO, public JWT verification configuration and
read-only grant journal from its existing configuration. Its new SourceReadBackend
has only the existing public Marketing root and fresh TaskAccess/HoleUsers checks.
It starts no NodeBridge and receives no Self data, bridge token or provider key.
The actual saved `Backend.marketing_task_detail` supplies rules to WP.view, keeps
the current critical-source error policy and avoids the stricter direct
WP.rule_snapshot path. Its private snapshot cache is cleared between final source
callbacks. The native packet/revision/team projections preserve the frozen
contract and read-only behavior.

The Self role keeps the existing pinned Unix authorizer client and frozen
PersonalRegistryReadOnlyPort. It receives no HoleAI/grant paths or original token
in Node. Registry reads stay read-only; task/audit/retry receipt effects stay in
the approved personal workspace transaction. Calendar and Marketing source edits
are not part of this flow.

Configuration is closed and defaults off. `disabled-config-template.json` contains
overlay templates only, with unresolved account/client/runtime values. It must
not replace any existing configuration. Existing numeric UIDs are reviewed and
matched to the fixed existing `hole-mcp`/`tos` accounts on Linux. Node must match
its separately supplied exact executable hash; source guards require the exact
reviewed code and native source sets. The supplied reviewed-pin artifacts describe
this local source snapshot, not live VPS parity. They never become trusted by
automatically scanning a deployed checkout.

Code-byte verification is deduplicated only inside one bounded catalog/IPC
request. Every authorizer dispatch, including each original-grant/precommit
callback, starts a fresh verification context. No token, session, native user,
source task, ownership, revision or result is cached by this mechanism. The
already running Node process does not require rehashing its executable for every
callback; the next operation verifies it again.

`current-main-prepared.py` and `current-runtime-pins-prepared.json` are source-only
artifacts based on `20261017-v8-oauth-discovery-r1`. Only the main runtime pin is
changed. Current HTTP, OAuth logic, v8 scope guard and 43/37 ceiling are unchanged.
Concurrent entrypoint changes require a new combined review; do not overwrite
another candidate or ship an old main.

Run local verification from the workspace root:

```powershell
python personal_runtime_candidate/verify.py
```

Tests execute actual prepared main/build/HTTP components with synthetic existing
configuration, ephemeral signing keys and SQLite data. Full personal Add/plan
tests use actual native Node code and read-only registry handles. Unix delivery,
UID lookup, descriptor ownership and systemd serving are fixture boundaries on
Windows; Linux-only tests are explicitly skipped. No socket/listener/network,
VPS, live business record, configuration, unit, credential or grant is changed.

## Environment verification and approval

Code integration is prepared. Activation still needs actual VPS source/config
parity, the existing numeric UIDs/socket owner-mode-server UID proof, inherited
FD/kernel tests, current Sandbox/RO SQLite WAL/SHM verification and registered
tool smoke calls. The exact existing profiles must include the four reviewed
names and the original signed token must include the required existing scopes.
No absence of user response or metadata eligibility expands a grant.

The current authorize unit remains AF_UNIX-only and keeps Self data,
bridge-read.env, signer/provider secrets inaccessible. The Self unit retains
its two already approved workspace write paths and read-only registry. A failing
sandbox/source check is a blocker to report, not permission to relax it.

Future ordinary release composition would replace only current main/source-pin
artifacts and use `python -m personal_runtime_candidate.worker --role authorize`
or `--role self` with each existing configuration path. These are reviewable
command templates, not edited or activated units. No new credential, service
account, ACL, network rule or registry write permission is proposed here.
