# Inactive creator native authority

`CreatorNativeResolver` supplies the frozen eight-read `CreatorProfile.current()` contract using actual native saved schemas and pure native policy functions. It starts disabled. Constructor arguments are trusted server configuration and public key objects; the constructor reads no enrollment, credential, DB or environment.

For an explicitly approved creator connection, the server can use `resolver.forBearer(authorization)` as `current`, or `await resolver.profile(authorization)` to build that existing profile. No HTTP listener, onboarding, token issuer, grant writer, key reader, native app constructor, migration, provider client or business mutator is installed.

Each call verifies RS256 against the configured public key, exact issuer/resource/subject/tenant, expiry, issue time, token lifetime, key ID and revocation. It reads the actual OAuth `grants` row and original native HoleAI session through SQLite `readOnly:true` plus `query_only`. The grant's `client_id` is authoritative: current native access JWTs do not contain that claim. An optional conflicting JWT client or authorized-party claim is rejected. Subject, grant ID, session-binding digest, registered client/callback, granted scopes and exact per-grant tool snapshot must all match the approved server enrollment. No tool argument selects a tenant, user, path, database, client, grant, role or key.

The native user projection reads only identity/mode/permission/membership/disable fields, never password hashes, salts, invite or device secrets. Current tenant presence/disabled state, current role, native session, modes, permissions and assigned creator IDs govern every request. Main platform owner is excluded; a non-main native owner has authority only inside their agency tenant. Empty native `accountIds` retains the native meaning of all currently permitted creators inside that one tenant.

The Store facade exposes only `all` for `creator`, `conversation`, `message`, `script` and `gen_asset`. It holds no public SQLite handle and has no mutation method. Content uses the native creator index; media requires the exact generating native user index. It rechecks current grant/native permissions even if a caller retained an older facade. Row count, row byte and aggregate byte admission happen inside the same read transaction before private JSON materialization. Root profile projections omit signed media URLs, keys and unknown fields.

Self uses the same identity contract as `creator_writes_candidate`: exact active `accounts(id,email,status)` with email `${subject.toLowerCase()}@holeai.sso`, the approved UUID account, and existing canonical `workspaces/<uuid>/transcendence-os.sqlite` path/inode. It never creates an account, touches a session, adopts an organization or creates a device. Fixed saved `workspace_records` queries return active personal tasks and the exact native wrapper SHA. Company tasks, shared/unknown parent projects and archived records are omitted. Missing or unverifiable Self mapping/schema hides only Self; the other safe reads remain usable.

`resolver.consentPreview` wires the existing role-aware narrowing helper to a verified existing native session-bound grant. It creates no grant and does not upgrade that token. Initial browser SSO/first-enrollment broker wiring and persistent approval storage remain a separately reviewed integration step. The future broker must persist the **granted** narrowed scopes and per-grant tool snapshot; role upgrades cannot silently widen an old grant. The current owner OAuth client's policy is untouched.

An optional separate writer context can be represented only with the new `creator.self.tasks.write` scope, explicit server enable flag, exact grant/client/enrollment tool bounds and `personal_self_writer` account binding. This resolver adds no writer to the eight-read catalog. Initial four-read clients remain unchanged. The writer independently rechecks native account/path/inode and before-commit authority.

Run with Node 24 from the workspace root:

```text
node --test creator_native_authority_candidate/test_resolver.mjs
node creator_native_authority_candidate/freeze.mjs
```

The freeze command records an already completed passing `test-output.txt` and actual code hashes. It never runs a live probe. Linux fixture dependencies are only this directory's `.mjs` files, frozen `creator_profile_candidate/policy.mjs`, `_inspect/holeai/server/accounts.ts`, `_inspect/holeai/server/scopes.ts`, and `full_shared_patch/self/src/shared/company.ts`. Node removes the native modules' type-only imports, so app/Store constructors are not imported. No state, config, DB, key, credential, media or session file is needed; tests create and delete synthetic fixtures.

See `ACCESS-PROPOSAL.md`, `server-contract.json`, `source-manifest.json` and `verification-results.json`. This is local fixture verification, not a VPS parity or registered-tool claim.
