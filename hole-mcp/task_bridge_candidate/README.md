# Native Marketing to Self task bridge

Implemented locally, disabled and unregistered. No live weekly plan was entered.
No network, credentials, grant, service, native source or database schema was
changed. `composition.compose` returns the unchanged catalog unless explicitly
enabled with complete fixed operator paths, original auth dependencies and pins.

The workflow is the existing native one: read an existing canonical Marketing
weekly-work item, reuse/Add its native `plan:<WP id>` relationship into the signed
in person's Self workspace, then change the saved Self task's due date or planned
week. The bridge invokes actual native `PlanningService.saveTask` for Add and
native task/event methods for planning. It does not create another planning store.
The `native_reference/core` copy is source-only fixture material, not a deployable
replacement for the current Marketing checkout.

## Seven fixed tools

| Tool | Required scopes | Action |
|---|---|---|
| `marketing_task_link_context` | marketing.read, self.read | Pure source and own existing-link context |
| `marketing_task_add_to_self` | above + self.tasks.write | Native personal Add; reuse active/archived link |
| `self_linked_task_context` | marketing.read, self.read | Existing linked own task/revision |
| `self_linked_task_plan` | above + self.tasks.write | Due date/planned week in Self |
| `self_company_assignees` | marketing.read, self.read, self.company.read | Verified same-org Marketing/native user membership |
| `self_company_task_context` | same Company read scopes | Existing shared linked task/revision |
| `self_company_task_plan` | above + self.company.tasks.write | Native owner/admin planning or one verified assignee |

Inputs are closed and bounded. No tenant/account/user/workspace/device, SQL,
shell, URL or raw source packet selector is exposed. The model supplies only
task IDs, a small date/assignee patch, current revision, request ID and reason.
All schemas, auth declarations and annotations are in `contracts.py`/`tools.json`.

`TaskAccess` verifies the original signed RS256 request against the existing SSO
session and exact read-only grant, resource, client and redirect. Its callbacks
reauthenticate the original request; an identity object cannot authorize itself.
`HoleUsers` selects public native identity fields only. Team aliases resolve via
actual native login/user IDs, then native Self SSO account, organization,
membership and one existing workspace device. Disabled/removed users, native
role/title drift, ambiguous mappings and another person's private workspace fail.

The fixed Node process accepts one private request over anonymous pipes. Python
retains the bearer and performs fresh source/team/authority callbacks. Node gets
only the verified public identity projection, reads exact pinned class definitions
without booting an app, and has external network calls disabled. The process has
a fixed executable/entrypoint, 20-second deadline, 190 kB frames, 48 callback bound
and exact source checks at every callback. Private process errors expose codes,
not source paths, SQL errors or credentials.

The catalog can describe only the exact server-reviewed profile/flag tool set
under current native eligibility. A missing-scope call produces the standard
OAuth consent challenge for current scopes plus that tool's required scopes.
This metadata never changes actual execution scopes or writes a grant. Company
metadata disappears when its separate flag is off.

## What the implementation preserves

- Existing active or archived `plan:` links are reused before stale creation
  revision checks; same-request changed payloads conflict. Duplicate saved links
  require review. Receipt/task/audit commit together in the actor's native DB.
- Manual fields, original source IDs, archive state, native task history and
  Calendar metadata remain intact. Native SQLite locks provide process safety.
- Existing Company tasks use native events and owner/admin rules. The local task
  commit and native hub publication are separate; pending publication retains the
  exact event for an idempotent retry.
- Reads never import, sync, refresh providers, touch native sessions or construct
  native workspaces. Server time and provider observation are distinct.

New Company link creation and private-to-Company conversion remain disabled:
the current native Company date/assignee backlink to Marketing is not defined.
Company planning explicitly reports the unsupported backlink. Personal native
push/feed behavior is unchanged and is not called here; `native_sync_pending`
describes state and does not promise a scheduled sync. Legacy `task:` links are
not guessed equivalent to current `plan:` links. There is no Calendar time block,
task completion, account/Test/stage decision, provider operation or publishing.

## Verification and deployment boundary

```text
python -B -X utf8 task_bridge_candidate/verify.py
node --test --test-reporter=tap task_bridge_candidate/self/tests/test_bridge.mjs
```

Root fixtures exercise the actual native Marketing projection and complete
Python-to-Node Add/plan pipe with real signed synthetic SSO/grants, including
revocation at commit. The native Self suite separately verifies actual SQLite
transactions, native Company handlers, cross-process races and pending-event
retry. Synthetic source inputs and temporary DBs live only in this workspace.
Windows verification is not Linux/VPS parity or a successful ChatGPT call.

The same-UID pipe is a verified composition component, not permission to give
the public gateway write access to Self. The new separate
`task_bridge_transport_candidate` prepares reuse of the existing `hole-mcp`
authority role and `tos` Self worker, with fresh source/team callbacks across
their existing private authority boundary. No worker allowlist, socket,
service-unit, ACL or config has been changed.

Before activation, compare current native host sources and compose the exact
worker/authorizer additions in a new isolated connector release. Preserve the
running OAuth discovery repair and all concurrent Marketing/Self fixes. The
desktop AppContainer SSH restriction is an environment blocker; it is not
authorization to bypass networking or security.

The personal Add/linked-plan tools materially expand the action surface despite
reusing `self.tasks.write`; action-time review remains required. Company reads
and writes additionally propose `self.company.read` and
`self.company.tasks.write`, separately for each person. No persistent consent,
credential or network setting has been expanded. The existing v8 ceiling must
be composed with these exact descriptors; do not replace it with a blanket
scope or tenant selector. Verify actual discovery and a harmless registered
call before claiming these tools work directly in chat or voice.
