# Deployment-only handoff

The source implementation is prepared locally. The verified live service remains
`20261017-v8-oauth-discovery-r1` at `https://ai.holeacquisition.com/mcp`.
No new candidate is active. Use the user's independently authorized existing
VPS session. This executor's standard read-only SSH escalation was rejected
before process creation because escalated network execution is prohibited here.
Do not route around that restriction or launch another executor as a workaround.

The 03:06 UTC approval covers tested agreed ordinary MCP/carousel deployment.
It does not create new OAuth grants, provider authority, service identities,
permissions or network settings. Each optional extension stays disabled until
its exact authority is covered or separately approved at action time.

## First release: four personal task tools

The minimal archive adds only this workflow:

`marketing_task_link_context` -> `marketing_task_add_to_self` ->
`self_linked_task_context` -> `self_linked_task_plan`.

It reuses `marketing.read`, `self.read`, `self.tasks.write`, the original signed
request, the fixed existing client, native Vincent/Eleanor identities and
existing authorize/Self roles and sockets. It creates/reuses the actual native
personal task and performs date/week planning with current revisions, stable
request IDs and audit reasons. It preserves source links, manual fields and
archives. It creates no Calendar event. Marketing ownership stays independent
of Self assignment. Company, chat and production remain off.

The final startup is `personal_release_binding_candidate`. The older
`personal_runtime_candidate/current-main-prepared.py` is a frozen input,
not the deployment entrypoint. The final guard verifies 21 actual `hole_mcp`
files and loaded module origins plus its 58-file runtime closure. An unchanged
reference copy cannot authorize altered imported code.

1. Verify the immutable personal ZIP SHA-256 from the final handoff, its CRC,
   `PERSONAL-RELEASE-PLAN.json`, every member hash and paired source mappings.
   Verify the assembler's SHA-256 before running it. The archive contains no
   live configuration, business state, keys or dependency installation.
2. From the independently permitted VPS session, check the active release and
   all source hashes, existing account UIDs, systemd inherited descriptors,
   socket owner/mode/server UID and service restrictions. Match the complete
   baseline source manifest. Preserve every existing edit. Drift is a stop and
   review condition; never overwrite it with a stale reference checkout.
3. Run the frozen fixture suites in an isolated prepared directory using existing
   dependencies. They need no live tasks, keys, provider or production database.
   Windows success does not replace Linux SO_PEERCRED, inherited-FD, sandbox and
   read-only SQLite WAL/SHM checks.
4. Assemble only into a new child of the existing release directory:

       python3 -B assemble_personal_release.py --archive PERSONAL_ZIP --expected-sha256 HANDOFF_SHA256 --baseline /opt/hole-mcp/current --destination /opt/hole-mcp/releases/NEW_REVIEWED_RELEASE --release-root /opt/hole-mcp/releases

   The assembler checks the whole old package, replaces only the two declared
   current-package files and adds the exact source closure. It rejects drift,
   unknown old source, undeclared collisions, private extra entries, traversal
   and existing destinations. It changes no configuration, service, current
   symlink, credential, grant or business record.
5. Merge only the reviewed public `personal_task_runtime` overlay into each
   existing role config; never replace a config with the disabled template.
   Use actual existing UIDs, the final actual-path
   `personal_release_binding_candidate/reviewed-runtime-pins.json`, exact
   reviewed Marketing/native source pins and Node executable hash. Preserve
   issuer/audience/client/callback/scopes/SSO/Origin/PKCE policies. Match the four
   server-owned tool allowlist additions to approved Vincent/Eleanor profiles.
   Do not rewrite existing grant rows.
6. Existing private role commands use
   `python -m personal_release_binding_candidate.worker --role authorize --config EXISTING_CONFIG`
   and the same with `--role self`. Preserve socket activation, identities,
   peer UIDs, hardening and descriptor names. No bind/listen/new socket, writable
   registry, ACL or account is needed. Insufficient existing sandbox access is
   a blocker to report before any permission change.
7. After isolated Linux checks and approval coverage pass, switch only the
   connector and affected existing private workers. Retain exact old code and
   configs for rollback. Do not restart Marketing, Self, HoleAI or Caddy for
   this slice. Rollback restores code/configs, not business records or grants.

Personal verification, from the extracted source root:

    python3 -B -X utf8 -m unittest task_bridge_candidate.tests.test_task_bridge -v
    node --test task_bridge_candidate/self/tests/test_bridge.mjs
    node --test task_bridge_transport_candidate/tests/test_overlay.mjs
    python3 -B -X utf8 -m unittest task_bridge_transport_candidate.tests.test_transport -v
    python3 -B -X utf8 personal_runtime_candidate/verify.py
    python3 -B -X utf8 -m personal_release_binding_candidate.verify
    python3 -B -X utf8 -m unittest test_personal_assembly -v

Use each package's documented verifier if its entrypoint differs. Never rerun a
prepare/freeze command to manufacture a new verification claim. The actual ZIP
has also passed source assembly and imported gateway/worker guard checks in
disposable directories. No Linux or current-host claim follows from that check.

## Finished optional packages, held from this activation

| Package | Implemented behavior | Activation boundary |
| --- | --- | --- |
| `task_sharing_candidate`, `task_sync_candidate`, `task_sync_transport_candidate` | Native same-ID share, one verified-member assignment, date commit and baseline recovery through existing separated roles | Company scopes/hub write authority and exact current Self build review |
| `chat_parity_candidate`, `chat_transport_candidate` | Saved draft/fan reads, native draft rejection and fan notes with original authority | Exact new chat scopes, native writer access and current host composition |
| `marketing_parity_candidate`, `native_parity_fence_candidate` | Native evidence/decisions/posting forms and manual-field retention fence | Four new scopes, shared Python overlap, carousel fixes and agency propagation |
| `production_runtime_candidate` | Pre-draft original preview, separate exact browser upload authorization, original bearer retained in Python, native upload child/receipts/compiler/core quote/subset approval | Existing owner-key reuse, original transmission, private journals, generation scopes, browser routes and budgets |
| `production_node_runtime_candidate` | Actual native session/device/permission/key/source recheck at upload/submit POST under shared admission | Fixed main native source/build and approved gate access; agencies keep native behavior |
| `production_grant_admission_candidate` | Already-open OAuth grant writer joins the same gate before catalog/HTTP; two prepared startup variants | Existing canonical gate access; keep all four bound-personal artifacts paired |
| `production_marketing_runtime_candidate` | Main-only Python writer gate including fixed connector alias; agencies remain unaffected | Shared Python patch and current provisioner review |
| `production_combined_runtime_candidate` | Combined source union, original upload lane, native HTTP resolver and disabled fixed startup loader | Current source/Linux build and explicit data/security approval |

These are scoped source implementations with individual receipts, not full
feature parity or an activated public production service. The production lane
is one agreed existing EC and three first-frame images. Full video, ChatCut,
general new native plan authoring, autonomous Stage B and publication remain
outside this lane. No paid/live provider smoke is authorized by this handoff.

Company sharing supports native single-member override. Ambiguous inherit,
everyone or completed-task assignment is refused. Sync edits only the native
Marketing scheduled date; Self baseline advances only after confirmation.
Marketing ownership is never inferred from Self assignees. Durable receipts
recover lost replies; post-commit revocation returns a redacted partial/uncertain
phase, not a false cross-app atomic rollback.

The prepared Self derivative changes exactly two date predicates in
`src/server/holefm.ts` for canonical Company War Map tasks. Actual source is
untouched. Coordinate that exact overlap with the separate Self archive fix,
rebuild and review source/bundle pins before enabling. Sharing/source writes
are absent from the minimal personal archive.

New production scopes proposed: `production.read`, `production.bind`,
`generation.read`, `generation.plan`, `generation.approve`, `generation.run`,
`generation.qa`, for fixed main Vincent/native Generate and exact client/tools.
Eleanor/agencies receive none. Owner WaveSpeed key reuse, exact original hashes
and destination, private stores, gates and permission/browser route changes need
concrete action-time approval. The disabled loader neither creates nor installs
its fixed operator config. Actual Linux cross-process/kernel checks remain.
Native UI retains its existing authority/controls; it does not inherit MCP batch
spending approval or its batch ledger merely by sharing admission.

## Verify the actual connection

Check missing/invalid-token 401, null/foreign Origin rejection, scope denial,
Vincent/Eleanor ownership, stale revisions and repeated requests. Refresh the
existing connection at <https://chatgpt.com/plugins>, open a fresh conversation,
inspect discovery and call one harmless new registered read. Report its actual
result before claiming direct chat or voice availability. Each person signs in
and consents separately. Keep `holefm-chatgpt-private`, PKCE S256 and exact
`https://chatgpt.com/connector_platform_oauth_redirect`.

Then enter the authorized weekly plan through native context -> Add/reuse ->
context -> plan, using current revisions and stable request IDs. The parent
must have the actual task details. Fixtures do not create the live weekly plan.
