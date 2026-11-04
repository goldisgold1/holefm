# Saved Chatting parity candidate

Version `chat-parity-v1` is local and disabled. It adds six fixed operations: saved draft list/detail/reject, saved fan-note context/update and conversation nickname update. Nothing is deployed, discovered by the live host, or granted by this directory.

The native HoleAI source snapshot and the current desktop `creator-chatbot` copies of accounts, scopes, app, CRM, Engine, Store and shared types match byte for byte. `source-pins.json` records those seven sources. A changed source fails closed before import or execution. The seven files are not edited here.

`native.mjs` loads actual `accounts.allowed/publicUser`, `Store` prototypes and `crm.setFanNote`. It compiles only two exact, fully pinned inline native handlers (job rejection and nickname update), without starting the app or Engine. Their bodies contain no await; only their async marker is removed so the native Store transaction encloses their synchronous writes. No caller input is compiled. A future native refactor should export these functions directly rather than remove pins.

Read handles use SQLite readOnly, query_only and one read transaction. Fan projections cap at 500 matching saved conversations, 256 KiB per record and 4 MiB total. Draft pages cap at 50, offset 10,000; the inherited MCP envelope also caps response bytes. Native fan-note lookup is supplied exactly the verified matching conversations, avoiding an unbounded native all-conversation materialization. The reader never calls decision/context, mark-read, inference, sync or constructors that initialize data. Provider observation stays unknown; saved-record timestamps and server response time are distinct.

Every write requires current revision, request ID and reason. Its native change, native/custom audits and retry receipt share BEGIN IMMEDIATE on the existing native records table. There is no schema migration. Request identity is keyed by authenticated subject, exact client and request ID; changed payload/op conflicts. Exact retries replay the committed result and repeat neither write nor audit. No task owner is selected by tool arguments. Native creator assignments and permissions are checked fresh. Existing fan fields, history and unknown manual note fields are retained; archived records reject mutation.

`ExistingChatAccess` reuses the frozen creator-authority candidate's reviewed original RS256 token parser. It reads the existing OAuth grant journal in read-only mode and checks issuer/audience/expiry, grant/client/resource/redirect binding, actual scope intersection, exact configured tools and current native session/user/creator assignment. It never creates or refreshes credentials or grants. `dispatcher.mjs` accepts the original authorization only on the private server-to-worker request, never as a public MCP argument. Grant authority is checked again before commit; a revoked grant rolls back the whole native transaction. The native write DB remains unavailable to a public caller.

The Python catalog bridge is explicit opt-in and disabled by default. Its backend adapters must retain the original authenticated request and call this dispatcher through reviewed private IPC. That private-worker wiring, source-only Linux validation, exact scope enrollment and live deployment are still required. No existing Unix worker/socket configuration is patched by this candidate.

No arbitrary SQL, table, path, route, URL, shell, tenant selector, private Self workspace, employee/security write, AI draft creation, draft approval, outbound cancellation, message send or publication is exposed.

Run from the workspace root:

```powershell
python chat_parity_candidate/verify.py
```

This tests synthetic SQLite fixtures and ephemeral in-memory signing keys only. Real process races are included. No network, browser, live business data or provider call is used. Desktop AppContainer SSH access is blocked; it must not be bypassed. Linux and live checks remain pending.

See `TOOL-INTERFACE.md`, `CAPABILITY-MATRIX.md`, `capability-matrix.json` and `ACCESS-PROPOSAL.md` for exact contracts, limitations and remaining work.
