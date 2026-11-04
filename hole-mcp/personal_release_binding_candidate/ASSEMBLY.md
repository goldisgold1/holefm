# Actual imported-package source overlay

This replaces only the optional personal startup overlay in a future assembled
release. It does not edit, supersede in place, or activate the frozen personal,
task bridge, transport, OAuth-discovery or native source directories.

1. Verify this candidate's source overlay, file manifest and verification receipt,
   then verify every frozen dependency and input hash. The exact input is the
   frozen personal prepared main SHA-256
   `17c0cb750a022eaa4d34c41316c20fee3ce6e9288046d2e5e3035dffc83e4dee`.
2. Assemble the current native package at **release-root/hole_mcp/**. Copy the
   current OAuth-discovery package's Python sources and v8 ceiling there; map
   `current-main-prepared.py` to `hole_mcp/__main__.py` and the paired
   `current-runtime-pins-prepared.json` to
   `hole_mcp/oauth_discovery_sources.json`. Do not combine a main from one overlay
   with a source-pin manifest from another.
3. Add this candidate's runtime package, including `native-package-pins.json` and
   `required-runtime-files.json`, at its normal root relative location. Copy all
   remaining files in `reviewed-runtime-pins.json` unchanged to those exact
   release relative paths. These are frozen source dependencies, not activated
   configuration. The former snapshot paths under
   `oauth_discovery_candidate/payload/hole_mcp/` are not runtime dependencies.
4. The optional public `personal_task_runtime.runtime_pins` dictionary must use
   this candidate's **actual release-path** `reviewed-runtime-pins.json` for the
   gateway and both private workers. All other existing reviewed role options,
   account identities, approved four-tool allowlist, native/Marketing/Node pins,
   sockets, public verification configuration and service restrictions remain
   exactly as reviewed in the frozen personal overlay. Config templates remain
   disabled. No runtime config or unit is edited by this recipe.
5. The paired private-role command templates are now
   `python -m personal_release_binding_candidate.worker --role authorize --config EXISTING_AUTHORIZE_CONFIG`
   and
   `python -m personal_release_binding_candidate.worker --role self --config EXISTING_SELF_CONFIG`.
   They retain the existing descriptor and composed dispatcher, and cannot
   create, bind or listen on another socket. A future operator must apply any
   approved existing-service command change; this package performs none.

The guard verifies all 21 actual native package files, including all private
worker helper modules and the paired discovery manifest. It also verifies each
loaded `hole_mcp` module's actual `__file__`/module origin. Checking an untouched
reference tree cannot authorize a changed imported file. Checks run before the
prepared main imports native backend/auth code, before worker construction, and
before every gateway/private dispatch. Existing source and native precommit
callbacks receive that same actual-package guard. Every private callback starts
a fresh request-local code check; authentication and task data are never cached.

Any further main overlay (including optional grant admission) needs a newly
reviewed main, discovery manifest, `native-package-pins.json`, and actual runtime
pin dictionary. Do not weaken the existing discovery source guard or use the old
personal main as an alternative. No new tools, scopes, credentials, grant,
tenant selector, ACL, network route or native write permission is introduced.

Local tests use assembled disposable release packages and synthetic keys/SQLite.
Linux UID/socket/inherited-descriptor sandbox, RO-registry WAL/SHM and current
host-source verification remain deployment gates. No SSH or network was used.
