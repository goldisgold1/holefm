# Inactive creator MCP profile

`policy.mjs` implements eight bounded saved-data readers with native role,
mode/permission, tenant, creator-membership and personal-media boundaries. It uses
the actual native `accounts.allowed/publicUser` and shared Company predicate
provided by a reviewed source loader. No app/database constructor or refresh path
is called. The live native resolver is intentionally absent, and enabled defaults
to false.

Run `node creator_profile_candidate/verify.mjs` from the workspace. The synthetic
tests import the current native policy source, exercise unrelated creators and
tenants, and never read live account data or call a provider. `tools.json`,
`role-inventory.json`, test receipt and source pins are generated here.

The exact enrollment/data boundary and remaining writer/production engineering
are in `ACCESS-PROPOSAL.md`. There is no onboarding, credential/grant, live MCP
registration, production mutation or paid batch in this candidate.
