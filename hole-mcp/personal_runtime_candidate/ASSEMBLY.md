# Optional personal startup source overlay

This is an assembly recipe, not deployment or activation. Include it only when
assembling the four-tool personal release. Preserve both frozen task-bridge
directories and their native/source dependencies at their reviewed relative
paths. Do not alter their contents or package an old MCP entrypoint.

1. Verify `source-overlay.json`, this candidate's `file-manifest.json`, both frozen
   manifests and every exact input hash. Include `required-runtime-files.json`'s
   complete source closure and the unchanged frozen Self/native sources required
   by the existing personal port. `reviewed-runtime-pins.json` is the matching
   public local-source review artifact. It is not a VPS preflight result.
2. Add the new `personal_runtime_candidate` runtime package at the release root.
   Merge the prepared main into the **current** `hole_mcp/__main__.py` location
   and its paired prepared runtime-pin manifest into
   `hole_mcp/oauth_discovery_sources.json`. Their input/output hashes are in
   `source-overlay.json`. Current HTTP, scope_discovery, OAuth and v8 ceiling
   remain unchanged. Run the unchanged ReviewedSources against the final release.
3. Any other entrypoint composition requires a combined source review and new
   main hash/runtime pin. This overlay applies only to the exact inspected
   01:56 OAuth repair. Preserve its baseline old-grant consent challenge.
4. The disabled config templates are public additions only. They do not replace
   existing config, change any profile or grant, supply actual numeric UIDs,
   create credentials, or activate startup. A future reviewed operator resolves
   the existing account IDs/client/redirects and existing public Marketing root,
   then supplies the exact reviewed hashes explicitly. Production startup checks
   fixed existing account names and Node executable hash before composition.
5. The optional existing-service command replacements are:
   `python -m personal_runtime_candidate.worker --role authorize --config <existing-authorize-config>`
   and `python -m personal_runtime_candidate.worker --role self --config <existing-self-config>`.
   Keep each existing service's environment, hardening, permissions, socket and
   inherited descriptor policy. No unit is edited by this package.

The gateway has the existing read backend. The authorize worker requires only its
existing HoleAI/grant read access and the existing saved Marketing source path.
The Self worker requires only its existing public verification configuration,
authorizer socket and approved personal Self data access. Its extension receives
neither grant/HoleAI paths nor signing/provider/bridge secrets.

Actual Linux source/config/UID/socket parity, inherited FD/SO_PEERCRED tests and
the current RO-registry WAL/SHM sandbox must pass before any activated release.
There is no SSH, alternate channel or manual Windows-terminal workaround in this
candidate. The source overlay changes no network, credential or access policy.
