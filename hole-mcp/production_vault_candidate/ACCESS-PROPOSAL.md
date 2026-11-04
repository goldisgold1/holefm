# Proposed access — no activation or grant changes

Three additional scopes are inactive and distinct from the existing production executor:

| Scope | Exact data/action scope |
| --- | --- |
| `generation.vault.read` | The original signed-in user's own saved native Generate assets, collections, characters, prompt overrides/seed prompts, settings and jobs; a separately default-off trusted original reader can read that same owner's image/video/audio original bytes by native asset ID. No provider refresh, keys, account selector, other private Vault or media URL. |
| `generation.vault.write` | Explicit asset metadata/collection membership, collection or character create/update, own prompt upsert and Generate settings merge, with exact revision/request ID/audit. No provider jobs, uploads, publishing, task/Test/stage decisions or credentials. |
| `generation.vault.delete` | Explicit permanent own native asset/collection/character/stored-job deletion. Exact named tool and `confirm_delete:true` are required; job `with_media` is explicit. It grants no archive, provider cancellation, retry, upload or account deletion. |

All scopes map to native mode **`generate`**, intersect the actual token, current original grant, approved existing client, configured exact tool allowlist, original session and current native user permissions. Root WorkflowAccess restricts profiles to Vincent/owner/ceo and Eleanor/member/coo. This adapter preserves per-user ownership for both; owner role is not blanket access to Eleanor's Generate records. Existing production paid execution remains a separate owner policy.

Original byte reads are server-only and also require the exact `generation_vault_asset_detail` allowance. That does not authorize upload; Studio upload consent and provider-key/paid-run authority remain separate. The original bearer/session binding/grant journal/private signing material never enter the native child. A public source receipt or model-supplied boolean cannot substitute for fresh authority.

Native writer process access, if later approved, must be limited to the server-derived existing tenant `workspace.sqlite` plus its SQLite sidecars and existing `generate/media` / `generate/thumbs`, under the appropriate native source-owning role. Read-only authorizer/gateway rights stay separate. No database directory is created, no constructor/migration runs at runtime, and no other tenant/private workspace is opened. If the present worker lacks these rights, its service binding/role/descriptor and UID gates require an explicit reviewed deployment change. No new socket/listener, file mount, ACL, service, persistent credential or grant was created by this candidate.

The fixed new receipt/audit kinds live in the existing native `records` schema. SQL effects are atomic; exact filesystem cleanup follows with truthful partial outcomes. The native app's unrelated account/user/secret tables and files are outside the adapter's operation allowlist.

Approval should name the concrete tools from `tool-contract.json`, these three scopes, the two fixed subjects and the exact worker file/role scope. Code/fixtures are ready for review; approval is not assumed from earlier personal-task or carousel deployment consent.
