# Chatting capability audit

This is backend/source parity, not a percentage of UI forms. `capability-matrix.json` and CSV contain every inspected non-Generate HoleAI route with its source reference/hash, native feature, baseline/prepared/new tool names, test evidence, deployment state and gaps. The seven critical native desktop sources match the inspected snapshot. No live request was made.

| Capability | Native source/function | MCP read / write | Verification / deployment gap |
|---|---|---|---|
| Assigned creator roster, saved conversation list/messages | app.ts; Engine.conversation / Store | Existing 8 chatting.read tools include roster, conversations, scripts, catalog, customs, feedback, notifications. No chat writes in approved v8. | Baseline eligibility ceiling is saved evidence; it is not fresh consent/host discovery proof. |
| Saved CRM/fan dossier/settings/team/analytics | crm.listFans/fanDossier; native team; saved creator fields | 5 extended reads plus 23 fixed admin reads already implemented inactive. | Reuse existing readers; do not duplicate them. Existing admin receipt: 47 Node + 5 Python tests. Current-source Linux/activation still required. |
| Saved ready/rejected reply draft queue and detail | Store job/conversation records | 2 new reads | Candidate fixture tests only; no inference or decision recomputation. |
| Reject completed review draft | app.ts native /api/jobs/:id/reject handler | 1 new narrow write | Actual pinned handler; atomic revision/idempotency/audit; real independent-process races tested. Pending/queued/auto jobs remain excluded. |
| Team fan notes and per-conversation nickname | crm.setFanNote; app.ts nickname handler | 1 new context read + 2 narrow writes | Native functions preserve fan fields/history; candidate adds manual-field retention, archive guard and original-grant recheck. Unknown provider-only fan remains unavailable. |
| Saved conversation facts, memory and summary | facts.factsFor; saved memory/chat_summary | Admin read candidate exists. Native writes exist for facts/memory; no new writer here. | Separate validated schema/permissions needed; accepting an AI suggestion is a deliberate operator action. |
| Custom request creation/status | crm.createCustom/updateCustomStatus | Existing saved customs read; native writers not yet wrapped. | Future bounded wrapper must preserve request/evidence and avoid inventing paid/delivered status. |
| Scripts/catalog editing | app.ts scriptSchema and creator scripts/catalog routes | Existing reads; full native writers not wrapped here. | Writes may invalidate active jobs/change bot content. Explicit content workflow and native schema integration needed. |
| AI draft creation, reply suggestions and summaries | Engine.queue; suggestReplies/summarizeChat | No new wrapper | Uses model/provider budget; excluded from this unpaid saved-data slice. |
| AI mass-message drafts | outreach.draftMass | No saved draft library exists natively | Returns transient string[] and usage; paid generation stays separate. A new persistent library would be a product feature. |
| Edit a reply without approving it | Engine.approve(id,content) | No independent native draft-save operation | Approval sets queued status and can lead to delivery. Do not label it safe draft editing. |
| Recoverable draft archive/restore | app.ts has reject only | No native operation | Do not invent archive/deletion states. |
| Saved outbox/mass actions/platform switches | Store outbox/telegram_outbox/audit/meta | Existing fixed admin readers | Saved queue is partial provider evidence; does not refresh or send. |
| Provider inbox, followers, memberships, vault, posts and mass recipients | StackedDashboard / provider client | Not complete in saved readers | Provider-only read adapter remains a separate bounded feature; never label a local empty cache a complete provider list. Native accounts/vault/status GETs can write/sync. |
| Learning/team analytics/audit/prompt overrides | native learningReport, employeeOf/teamMetrics/shifts; safe projections | Existing fixed admin readers | Native permission and creator restrictions apply. Prompt adoption/learning decisions remain separate. |
| Masked connection/provider metadata | Keys.status prototype; allowlisted saved fields | Existing fixed admin readers | No constructor/decryption/environment/key read. Broad settings writes excluded. |
| Team/users/invites/credentials/security/live switches/send/publish | native admin and platform routes | Intentionally not added | Separate specific authorization and design required; a parity request is not permission to perform these actions. |

Remaining checklist:

- Integrate the six fixed tools through reviewed private IPC and original-request authority; no caller-supplied identity.
- Run source-only Linux tests and live source/config preflight when the approved executor has network access.
- Parent to obtain exact activation/data/scope/OS-permission approvals and per-person consent; preserve v8 behavior.
- Verify harmless registered reads and an explicitly authorized native mutation; distinguish deployed from discovered and called.
- Stage native custom-request, facts/memory, scripts/catalog and provider-only reads with dedicated contracts; report product decisions for non-existent independent draft editing/archive.

No desktop native repo, active connector, configuration, business record, grant, credential, network policy or live service was changed.
