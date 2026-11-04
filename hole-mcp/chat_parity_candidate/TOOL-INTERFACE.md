# Fixed tool interface — local only

Every input is an object with additionalProperties=false. IDs are 1–160 letters/numbers or `_.:@-`. No identity, tenant, URL, filesystem, SQL or generic route field exists.

| Tool | Scope | Required inputs | Result |
|---|---|---|---|
| chatting_saved_drafts | chatting.history.read | creator_id | Saved ready/rejected jobs with revisions; optional status, limit 1–50 and offset 0–10,000. No content in list; total unknown; bounded next_offset. |
| chatting_saved_draft_detail | chatting.history.read | creator_id, job_id | Saved draft content, state and current revision. edit_save_available/approve_send_available=false. |
| chatting_fan_note_context | chatting.crm.read | creator_id, fan_id | Existing saved notes and matching conversations; aggregate revision plus per-conversation nickname_revision. Unknown provider-only fan returns not_found. |
| chatting_saved_draft_reject | chatting.drafts.reject.write | creator_id, job_id, expected_revision, request_id, reason | Native ready→rejected only in review-mode conversation. Rejects pending/generating/queued/sent/archived/automatic-mode jobs. |
| chatting_fan_note_update | chatting.fans.notes.write | creator_id, fan_id, note, expected_revision, request_id, reason | Native trimmed note update across only that saved fan's matching local conversations. Empty note clears. |
| chatting_fan_nickname_update | chatting.fans.notes.write | creator_id, conversation_id, nickname, expected_revision, request_id, reason | Native trimmed nickname and conversation revision increment; no change to another conversation. |

expected_revision is 64 lowercase hex. request_id is 1–120 letters/numbers or `_.:-`; reason is 1–500 characters. Note maximum is 2,000 characters; nickname maximum is 60. Read the matching context, use its revision, then retry with the identical request ID and complete original payload after an uncertain response. A fresh request ID is a new operation, not a retry. Changed payload with a used ID returns idempotency_conflict. A stale revision returns revision_conflict.

The three reads have readOnlyHint=true, destructiveHint=false. The three mutations have readOnlyHint=false, destructiveHint=true. All six have idempotentHint=true and openWorldHint=false; exact per-tool OAuth securitySchemes are emitted at both supported metadata locations.

Native permission remains independent of OAuth scope: draft reads require messages.view via native routes, rejection requires messages.send, notes/nickname require fans.manage, and note context requires fans.view. Current native role, modes, assigned creators, signed creator allowlist, exact client and tool allowlists all apply. A broad native owner role does not extend the connector's explicit creator/tool scope.

No read-only token can mutate. No missing-scope call silently acquires consent or broadens a stored grant. The caller must separately approve any future scope activation. Added descriptors are not included in the already approved v8 discovery ceiling.

Under the existing Catalog, successful MCP calls return server_time, data and freshness; the native data supplies provider_observed_at=null and provider_refresh_performed=false. Mutation data includes sent=false and provider_action_performed=false. Dispatcher failures return only safe code/status and a fixed message; native paths, token material and raw SQL diagnostics are excluded.
