# Creator profile: prepared enrollment and deployment boundary

This profile is **isolated and disabled**. No creator was enrolled, no new OAuth
client or grant was created, and no private roster/data or provider key was read.
The owner production connector remains unchanged. `tools.json` is the proposed
eight-read catalog, not a statement of registered ChatGPT capability.

The same private MCP backend can serve this profile after a separate reviewed
activation. Each request resolves its original signed native subject, live login,
tenant, native user, membership and enrollment through a trusted server bridge.
No MCP argument selects a tenant, user, workspace, role, account database or key.
The resolver implementation and new OAuth mode mapping are not yet installed.

## Actual native roles, not an Eleanor template

`role-inventory.json` derives the current native definitions. `owner/member` are
native workspace roles. A non-main agency owner controls only that agency's
workspace; the main owner alone has platform agency administration. The legacy
member titles are COO, Manager, Chatter and Personal, with native mode/revenue
presets. Employee Management separately uses admin/manager/chatter presets,
explicit permission keys and assigned creator IDs. Current permissions and native
mode access govern tool availability; display title alone does not grant tools.
The existing Eleanor/`coo` task mapping is never copied into a creator enrollment.

Native empty `accountIds` means all current creators in that authenticated
workspace. The consent preview must say this explicitly. If restricted membership
is intended, change it through the native app's separately authorized workflow
before enrollment; this connector does not silently change native permissions.
Creator media remains scoped to the generating/uploading native `userId` even
where a staff member can see several creators' chats.

## Exact proposed first enrollment

Approval must identify one existing native tenant + user/subject, its current
personal Self mapping, approved OAuth client(s), and selected tools/scopes.
An enrollment record contains those non-secret identifiers, profile `creator-v1`,
active state, exact client IDs, scope subset and tool allowlist. There is no
default enrollment, automatic onboarding of every native account, tenant picker,
credential issuance, invitation or user-data sharing.

Proposed ChatGPT creator client: `holefm-chatgpt-creator-private`, a public client
with **no secret**, PKCE S256, resource `https://ai.holeacquisition.com/mcp` and
the exact existing ChatGPT callback
`https://chatgpt.com/connector_platform_oauth_redirect`. Its initial registered
scope ceiling is only `profile.read chatting.read generation.read self.read`.
Host scope configuration must use this creator list explicitly. This is a
proposal: no client registration, host plugin, enrollment or consent was created.
The owner client and its current grants remain separate. Each approved creator
person consents separately; native eligibility can narrow the four requested
read scopes as described below. Any later writer or paid-generation scope needs
a separately reviewed expansion.

| Scope | Proposed saved-data tools | Additional native boundary |
|---|---|---|
| `profile.read` | `creator_profile_context` | Only this person's safe identity, native role/features, membership rule and capability limits |
| `chatting.read` | `chatting_creators`, `chatting_conversations`, `chatting_conversation_detail`, `chatting_scripts` | Current Chatting mode, native `allowed` route permission and creator membership; no sending, marking read or syncing |
| `generation.read` | `creator_asset_index`, `creator_asset_detail` | Current Generate mode and exact native media `userId`; metadata only, no bytes/signed URLs/provider refresh |
| `self.read` | `creator_personal_tasks` | Current Self mode and exact native personal subject/account; active personal tasks only |

Only role-eligible granted tools appear. Old scopes and a legacy unrestricted
allowlist cannot create an enrollment. Disabled/removed users, tenant shutdown,
role/mode/permission/membership removal and grant revocation must apply on the
next call. Existing active grants are not widened or edited in place.

## Writes and production

The eight-read implementation has no mutator or paid dispatcher. The separate
creator writer candidate must reuse the native atomic Self revision, receipt,
audit, managed-task, Company, Calendar and archived-state rules. A new creator
writer enrollment/flag and exact tool allowlist are required even if the existing
`self.tasks.write` scope was previously granted. Generic Marketing account/Test
administration, ceo/coo mappings and team administration are not exposed.

The stable `generation.*` contract can later be reused with a generic native
creator authority, while keeping the shared app ledger keyed by signed tenant
and native user. Each member uses their own provider connection; an agency owner
uses only that agency's connection. There is no fallback to the main owner's
key, budget, media or private Self data. Dispatch requires finite owner/provider
budgets, current native ownership, exact human plan/subset approval and the same
shared provider admission fence. Persistent worker credential access and each
live paid batch require their own approval. No generation tool is enabled by
this read profile, and no unlimited-budget role preset exists.

## Deployment scope to review at action time

- New connector profile code and source pins, native read-only resolver and exact
  approved tenant store/personal-workspace read permissions. Do not add a broad
  ACL over every tenant or open arbitrary native paths.
- Dynamic native role/membership checks and explicit `profile.read`, Chatting,
  Generate and Self scope-to-mode mapping in the current private authorizer.
- One approved enrollment record plus exact OAuth eligibility/tool list. Reuse
  the existing HTTPS `/mcp` and exact approved client/callback unless separate
  client registration is explicitly approved. No Caddy/public-port change.
- Restart only the reviewed connector/authorizer slice after verifying live
  source hashes and preserving other workers' changes. Do not restart unrelated
  tenant apps or provisioner, alter shared schemas or restore business data.
- Separate consent by each native person/client, then harmless real MCP reads.
  Do not smoke-test with messages, publication, paid generation or business writes.

Remaining engineering: production native-session/enrollment resolver; persistent
approval-reviewed read permissions; generic native Self writer integration;
creator generation authority/credential/budget/dispatch adapters. No action-time
approval is requested for this unfinished expansion in this document.

The prepared server-only `consentPreview(requested,registeredScopes)` derives the
effective read scopes/tools from the current native role and approved enrollment.
It rejects unknown/unregistered scopes, shows any narrower scope set explicitly,
and creates no grant. This helper is not an MCP tool. A future creator-only broker
must show and persist its **granted** scopes in the authorization code, grant and
token response; refresh cannot widen that saved set after a role upgrade. This
new narrowing policy requires review before activation and does not change the
existing Vincent/Eleanor OAuth client's strict scope behavior.
