"""Create a read-only audit snapshot using an explicit allowlist; never reads live databases."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/opus-audit"
STAMP = datetime.now(timezone.utc).strftime("%H%M%SZ")
BUNDLE = OUT / ("HoleAI-Opus-Audit-2026-10-10-" + STAMP)
PROJECT = BUNDLE / "project"
PROJECT.mkdir(parents=True, exist_ok=False)

PROMPT = """You are the architecture reviewer and technical lead for HoleAI. Codex is the executor. Audit this snapshot first; do not implement changes during the audit.

READ FIRST: AUDIT_CONTEXT.txt, then ALL_CODE_FOR_OPUS.txt, then project/docs/REFERENCE-REVIEW.md and SETTINGS_EVIDENCE.json. ROADMAP_SNAPSHOT.txt is the earlier requirements tracker; its implementation status is stale. CURRENT evidence is in VERIFICATION.json, verification/, and the source manifest.

GOAL
An owned, standalone internal creator chatbot and CRM. One creator and local testing first; Stacked is the first live platform later. Keep the existing retained HTML interface and ALL its settings. Focus on a working chatbot, conversation continuity and correct offer decisions before the wider CRM. The business is in the adult-creator market; keep audit examples non-explicit.

YOUR ROLE
You are the development brain: challenge the architecture, state transitions, prompts, assumptions and tests, and tell Codex precisely what to change. This is separate from the runtime Brain evaluator inside the chatbot. Do not silently swap the backend model to Claude or add API billing. The current writer is Euryale; Qwen is a disabled, unbenchmarked Brain candidate.

NON-NEGOTIABLES
1. The original HTML settings are the reference contract. Trace every setting from control/storage to backend behavior. Do not invent new sales knobs, rename settings or replace the UI. Flag ambiguity where public demo behavior is not documented. Existing local extensions are described in REFERENCE-REVIEW.md; they are not proof of the vendor's private engine.
2. Respect saved script order, AI-written/fixed switches, fan-list and timezone eligibility, delays, permission switches, ladder prices and four pacing values. A fixed step preserves its saved wording and skips the writer call.
3. The previously agreed early-purchase exception and requested-content detour are explicit product choices. Audit their interaction with firstPpvFloor, hotTurns and script progression against the latest instruction to preserve the HTML settings. Flag any contradiction rather than silently resolving it.
4. Brain classification is advisory structured data. Code owns gates, prices, media, confirmations and sending. Friendly engagement is not purchase intent. An exact quote proves provenance, not that a model interpreted it correctly.
5. Only approved, permitted catalog material can be attached. Never infer a purchase from a fan message or call something delivered merely because it was queued/accepted locally.
6. Human replies, takeover, per-thread pause, creator pause and global stop must prevent both in-flight and queued stale sends immediately. Verify races across both model calls, retries, settings edits and restart.
7. Keep fan memory editable, sourced and account scoped; corrections should beat older facts. Minimize private data in logging and prompts. Keep credentials on the server.
8. The user says disclosure is already handled in Stacked profiles. Do not redesign that feature or change its copy/configuration in this audit. Inspect relevant code truthfully without making disclosure work the focus.
9. Do not connect accounts, send real messages, invoke paid inference, deploy publicly or run tools/model_smoke.ts. Offline tests use mocks and fictional inputs. No authentication/security bypass or stealth browser integration.
10. Separate model license, hosting AUP, privacy and platform permission. No assertion that an 'uncensored' weight, a technical capability or an OpenRouter listing establishes permission for intended traffic.

AUDIT IN THIS ORDER
A. Extract the actual settings contract. Make a coverage table: setting -> original evidence -> code location -> observable behavior -> test coverage -> gap/deviation. Cover all ten AI sections, Script Center, default nickname and stop controls.
B. Walk concrete multi-turn scenarios through ingest -> Brain -> controller -> Replier/fixed step -> approval -> queue -> local acceptance -> simulated unlock. Include normal rapport, catalog curiosity, an early purchase request, ambiguous 'ok', decline, a pending offer, confirmed unlock, a returning fan and a custom/call request.
C. Review schemas, evidence checks, cache reuse and exactly-once signal application. Can stale/cross-account data, replay signals, model-selected metadata or prompt injection influence an unauthorized offer? Are intent/engagement/interest actually separated?
D. Review catalog matching and price/script cursors. Check irrelevant matches, unseen/denied media, service fulfillment, detours, multiple offers and greeting resets.
E. Review the state machine, cancellation and durability. Find counterexamples involving duplicate IDs, timestamp ties, concurrent input, human reply between calls, rejection, retry exhaustion, clock advances and restart. Check that tests cover the invariant, not only an easy path.
F. Review persona prompting, examples and memory. Synthetic examples cannot establish creator facts. Assess topic continuity, unanswered questions, repetitions, context limits, current-content claims and safe human handoffs.
G. Review costs: both-call reservations, retries, unknown billing, reported usage overruns, zero limits and unused reservation release. Do not invent current API prices or a latency benchmark.
H. Assess live readiness honestly. No Stacked adapter or live model quality benchmark is present. Separate implementable code fixes from access/provider/receipt-contract and human-quality gates.

OUTPUT CONTRACT
1. A short verdict: what works, what is broken, what is unproven, and the next milestone.
2. Prioritized findings with IDs (OPUS-001...), severity P0/P1/P2, exact file:line, reproduction/counterexample, violated setting/invariant, smallest correct change, and acceptance test. Separate observed defects from suspected risks.
3. The setting-coverage table and a scenario/transition table. Explicitly call out settings that are stored but do not affect behavior.
4. A proposed implementation sequence mapped to roadmap task IDs M0-M7. Limit the first assignment to a coherent reviewable patch. State allowed files, preserved behavior, tests and definition of done. Codex must report evidence before receiving the next assignment.
5. A missing-test list and any questions that genuinely block a decision. Resolve facts from files/public official docs first. No revenue guarantees or claims to know the vendors' undisclosed models.

If you have execution tools, work only in an isolated extracted snapshot. You may run npm ci, npm test and npm run build; record exact results. Do not treat the earlier test log as proof of conversational quality. Do not edit the user's live checkout. Provide AUDIT_REPORT.md and optionally FINDINGS.json; if you cannot create files, return the same structure in chat.
"""

CONTEXT = """HoleAI — architecture audit handoff
Date: 10 October 2026 (user timezone Asia/Bangkok)

The user wants Opus to be the architectural reviewer and decision-maker, with Codex executing reviewed changes. No Claude session/API was invoked by this handoff. Implementation work was interrupted to prepare this audit; the existing local app has been left running.

User priorities, in order
- Own the backend and CRM; Substy/WhaleChat are references, not a subscription or a reskin backend.
- Preserve all captured HTMLs and the original settings interface. Rebrand HoleAI; keep the dedicated Playground coherent with that design.
- Implement locally first. Stacked later, through supported documented operations. No live accounts/messages/public deployment without approval.
- Separate evaluator and writer: fast structured Brain -> deterministic controller -> persona Replier. Brain should identify intent/signals and craft a grounded writing brief.
- Make rapport, previews, offers, pending unlocks and handoff consistent with saved settings. Avoid the earlier empty-JSON parser failure, repetitive introductions and apparent disappearing history.
- Keep model costs low, track real usage and cap spending. Do not guess a vendor's model from prose or client-side JSON.
- Adult-creator business. Research/test examples stay non-explicit. Model/provider/platform permissions must be checked independently. Disclosure is handled in profiles; preserve that scope.

Current implementation
- React/Vite/TypeScript extension renders inside the retained demo app iframe. The original compiled app renders the settings; public/holeai-bridge.js redirects its configuration/script methods to the authenticated local backend.
- Fastify on loopback only, cookie operator authentication plus CSRF, SQLite records/events store, creator and conversation revisions, control epochs, jobs and audit.
- Engine supports the previous combined call for compatibility and the new two_layer pipeline. Playground defaults to two-layer replay; replay is a limited English fixture evaluator with synthetic responses, not a real model or quality benchmark.
- Real two-layer path is implemented but the Brain is disabled by default and requires an explicitly selected provider route. It uses the existing server-side OpenRouter key. Writer: sao10k/l3.3-euryale-70b. Initial Brain candidate: qwen/qwen3-30b-a3b-instruct-2507. Neither a candidate listing nor prior Euryale connectivity proves permission for intended traffic.
- Brain strict JSON: intent, engagement, offerInterest, certainty, requested content terms/type, review flag, exact message evidence, writing brief and memory suggestions. No action/price/file authority. Evidence must reference included fan messages and clear signals must cite the latest one.
- Controller separates interest turns from legacy heat. Clear first purchase requests can bypass initial warm-up. Vault auto-select can match approved metadata, creating a requested-content offer without advancing the script/ladder cursor. Subsequent gates and pending unlocks still apply.
- Fixed templates keep saved wording and skip the writer. AI steps receive the interpreted brief, permitted action, persona, bounded history, accepted notes and a few synthetic style examples.
- 40 non-explicit prompt examples and 50 distinct evaluation inputs exist. These are initial fixtures, not a trained model or an operator-approved final voice library.
- Both calls reserve the shared budget; tokens/costs are stored per role. Parsing failures retain charged usage. Canceled work releases unused reservations; unknown usage stays conservative. Reported Brain overrun blocks the writer.
- Latest additions cover same-millisecond message order, rejected-job state preservation and restart interruption of queued/scheduled work. An authenticated local-development shutdown endpoint was added for controlled restarts.
- A bridge bug was found where getAiConfig reads switched creator selection. It was changed to a read-only method; selection notifications now come from setAccount. This latest bridge change still needs a fresh rendered end-to-end check.

Verification boundaries
- The builder reruns automated tests, typecheck/build and reference-fidelity verification; see VERIFICATION.json for current exit codes/counts. Tests use fictional data/mocked transports.
- Browser checks opened all ten retained settings panels and their controls. That pass preceded the latest bridge fix and final process restart. Full reply/approval/history UI validation after the last reload was interrupted and is incomplete.
- Fidelity verification compares 431 original captures and their prepared copies plus 89 runtime source files. Documented pre-existing branding/local extensions and Windows blank-line normalization are accounted for. This is not proof of the vendor's production algorithm or permission to redistribute its UI.
- No real Qwen Brain inference or semantic/latency benchmark has been run. A prior non-explicit Euryale connectivity test exists, but no quality or adult-traffic permission claim follows.
- No Stacked adapter, webhook receiver, external asset IDs, delivery/read confirmations or live account connection exists. Only local_accepted and explicitly simulated purchases are used.
- Native reference inbox/dashboard/analytics/team/campaign screens still use sample data. The backend Playground has real local persistence, but a complete CRM is unfinished.
- Provider/legal/data-retention review, real quality acceptance, repeated conversation evaluation and live adapter gates remain open.
- README.md and CHATBOT-BEHAVIOR.md were written before the latest pipeline and can be stale. Source and fresh tests are authoritative; the earlier Google Docs roadmap is a requirements baseline, not a current completion claim.

Where to look first
shared/types.ts — persisted types/config/state/job/call contracts.
server/brain.ts — strict schema, evidence validation, fixture evaluator, prompts.
server/pipeline.ts — bounded evaluator context, calls/reservations, signal application, writer/cancellation.
server/rules.ts — saved-setting controller, eligibility, pacing, matching, reply validation.
server/engine.ts — legacy path, queue, approval, local acceptance, follow-ups, recovery/shutdown.
server/app.ts — authentication, APIs, imports, revisions, messages, controls, simulated purchases.
server/store.ts — SQLite records/events/transactions.
server/playbooks.ts — playbooks and 40 examples.
src/main.tsx / playground.tsx / brain-inspector.tsx / catalog.tsx — local tools UI.
public/holeai-bridge.js — integration with original settings and selected creator.
tests/* — baseline/parser/pipeline checks, including fifty fixture cases.
docs/REFERENCE-REVIEW.md and SETTINGS_EVIDENCE.json — original setting evidence and documented choices.
project/public/reference/* and output/playwright/whalechat-demo-2026-10-10/* — complete public UI evidence in the full bundle.

Known review targets (not all proven bugs)
- Does the early purchase exception contradict a hard firstPpvFloor expectation from the settings?
- Is interestTurns the right interpretation of the native hotTurns setting, and can legacy/manual labels drift from the Brain?
- Is cached evaluation still valid after settings, notes, provider, purchase or mode changes? Does once-only application preserve correct counters?
- Matching currently ranks text-token overlap, not semantic relevance. Does a generic term/negative preference produce a wrong attachment?
- Can a catalog detour leave an unsent greeting script at index zero and restart introductions later? What happens to free attachments while a paid offer is pending?
- Is approval invalidated by every relevant change, and are per-call cost/status fields preserved under late response/rejection/shutdown?
- Are model-suggested facts sufficiently bounded and sourced? Quote provenance does not prove semantic truth; suggestions are not automatically accepted.
- Does each setting merely enter a prompt or actually enforce a constraint? Are defaults, null inheritance, clocks, nudge inheritance and unknown timezone handling faithful?

External references and limits
WhaleChat public demo: https://www.trywhalechat.com/demo
Substy: https://substy.ai/
Substy MCP: https://docs.substy.ai/docs/mcp — prior official docs excluded direct fan conversational replies. Recheck before recommending it as a backend. External Claude/Codex/Gemini integrations do not identify its private chat engine.
Stacked API docs: https://www.stacked.com/developer/api-docs?lang=en — prior review found bearer/scoped access, chat/history/send/media/PPV, signed at-least-once events, idempotent sends and payment/ledger reconciliation. Delivery/read receipt contract remained unresolved; verify current official documentation before implementing.
PulseChatAI: https://github.com/yaziradevteam/PulseChatAI — classifier/writer separation and message grouping lessons; do not trust text claims as purchase confirmation. No license was found in the reviewed snapshot.
Fanvue AI Bot: https://github.com/LehaDeev/fanvue_ai_bot — context/RAG lessons; it saved assistant text before verified sending. No license was found in the reviewed snapshot.
JOSIE: https://github.com/KiwiSingh/JOSIE-Bot — local-model/adapter separation; reviewed code was MIT, which does not license model weights or grant hosting/platform permissions.
Qwen candidate listing: https://openrouter.ai/qwen/qwen3-30b-a3b-instruct-2507
Structured output: https://openrouter.ai/docs/guides/features/structured-outputs

No keys, .env, private fan screenshots/messages, live DBs/backups, cookies/sessions, browser profiles or downloaded third-party repository trees are included. Public-demo evidence and our source are separated and labeled. All code is a snapshot; audit it instead of assuming that '109 passing tests' means a finished human-like chatbot.
"""

START = """HoleAI — Opus audit bundle

Start with OPUS_AUDIT_PROMPT.txt. Give the reviewer AUDIT_CONTEXT.txt, ALL_CODE_FOR_OPUS.txt, SETTINGS_EVIDENCE.json and ROADMAP_SNAPSHOT.txt. The source files under project/ are the canonical line-number references.

Use the CORE ZIP for a compact code review. The FULL ZIP/folder adds the complete retained HTML interface, runtime assets, public capture evidence and the interactive infrastructure map. If using both, extract them to the same parent; their root folder name matches. No third-party session, login or live data is included.

Offline verification on Windows with Node 24+:
  cd project
  npm ci
  npm test
  npm run build

For visual inspection, use the FULL bundle. Run npm start only in this extracted snapshot, with no real API key and a fresh local data directory. .env.example uses port 8790 so it will not touch the existing app ports. Configure no live account or model traffic during audit. The original reference audit tools use the sibling output/playwright/whalechat-demo-2026-10-10 folder included in FULL.

The reviewer should return AUDIT_REPORT.md and preferably prioritized FINDINGS.json. The report should map exact settings, code locations, counterexamples and acceptance tests to the next Codex patch. Codex implements reviewed assignments in the live workspace; the reviewer does not change that workspace during the audit.

VERIFICATION.json contains fresh checks. SOURCE_MANIFEST.json pins the staged files and records where metadata paths were rewritten for portability. ARCHIVE_VERIFICATION.json records exclusion checks and archive readback. The older Google Docs roadmap and prose docs may have stale status; use source and current context as authority.
"""

for name,text in {"OPUS_AUDIT_PROMPT.txt":PROMPT,"AUDIT_CONTEXT.txt":CONTEXT,"START_HERE.txt":START}.items():
    (BUNDLE/name).write_text(text,encoding="utf-8")

tracked=[]
def copy_file(source,destination,category):
    destination.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source,destination)
    tracked.append({"path":destination.relative_to(BUNDLE).as_posix(),"category":category,"source_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),"sha256":hashlib.sha256(destination.read_bytes()).hexdigest(),"bytes":destination.stat().st_size})

for folder in ["server","shared","src","tests","tools","docs","public"]:
    for source in sorted((ROOT/folder).rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts or source.suffix in [".pyc",".sqlite",".db"]:
            continue
        copy_file(source,PROJECT/source.relative_to(ROOT),"source" if folder not in ["public","docs"] else folder)
for name in ["package.json","package-lock.json","tsconfig.json","vite.config.ts","index.html","README.md"]:
    copy_file(ROOT/name,PROJECT/name,"source" if name!="README.md" else "docs")

# Remap only evidence metadata paths. Executable source remains identical.
for name,key in [("frontend-provenance.json","originalEvidence"),("reference-inventory.json","source")]:
    path=PROJECT/"docs"/name
    value=json.loads(path.read_text(encoding="utf-8"))
    value[key]="../output/playwright/whalechat-demo-2026-10-10"
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    entry=next(e for e in tracked if e["path"]==path.relative_to(BUNDLE).as_posix())
    entry["sha256"]=hashlib.sha256(path.read_bytes()).hexdigest();entry["bytes"]=path.stat().st_size;entry["transformation"]="Evidence root rewritten to the bundled relative location; source hash retained."

inventory=json.loads((ROOT/"docs/reference-inventory.json").read_text(encoding="utf-8"))
settings={"purpose":"Public captured settings evidence, not private production behavior", "settingsStates":inventory["settings"],"contract":"project/docs/REFERENCE-REVIEW.md"}
(BUNDLE/"SETTINGS_EVIDENCE.json").write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding="utf-8")
for name in ["roadmap-snapshot.txt","roadmap-metadata.json","runtime-snapshot.json"]:
    source=OUT/name
    if source.exists():
        copy_file(source,BUNDLE/({"roadmap-snapshot.txt":"ROADMAP_SNAPSHOT.txt","roadmap-metadata.json":"ROADMAP_METADATA.json","runtime-snapshot.json":"RUNTIME_SNAPSHOT.json"}[name]),"context")

# Keep the original public reference outside project/ so existing audit tools resolve it.
reference=ROOT.parent/"output/playwright/whalechat-demo-2026-10-10"
allowed_extensions={".html",".js",".css",".svg",".png",".jpg",".jpeg",".webp",".avif",".woff",".woff2",".ico",".json",".txt",".md"}
for folder in ["offline","snapshots","html","data","source"]:
    for source in sorted((reference/folder).rglob("*")):
        if source.is_file() and source.suffix.lower() in allowed_extensions:
            copy_file(source,BUNDLE/"output/playwright/whalechat-demo-2026-10-10"/source.relative_to(reference),"public_reference")

map_path=Path("C:/Users/Administrator/.codex/visualizations/2026/10/10/01a123af-8d87-7101-af70-bd78b60d4743/holeai-chatbot-infrastructure.html")
if map_path.exists():
    copy_file(map_path,BUNDLE/"INFRASTRUCTURE_MAP.html","design_reference")

(PROJECT/".env.example").write_text("OPENROUTER_API_KEY=\nCHATBOT_PORT=8790\nCHATBOT_DATA_DIR=./data\n",encoding="utf-8")
(PROJECT/".gitignore").write_text("node_modules/\ndist/\ndata/\n.env\n.env.local\nsecrets/\n",encoding="utf-8")

verification={"date":"2026-10-10","snapshot_utc":datetime.now(timezone.utc).isoformat(),"real_model_calls":False,"live_platform_calls":False,"checks":[]}
for command,label in [(["npm.cmd","test"],"automated_tests"),(["npm.cmd","run","build"],"typecheck_and_build"),(["python","tools/verify_reference_fidelity.py"],"retained_reference_fidelity")]:
    result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=180)
    log=BUNDLE/"verification"/(label+".txt");log.parent.mkdir(exist_ok=True);log.write_text(result.stdout+result.stderr,encoding="utf-8")
    item={"check":label,"command":" ".join(command),"exit_code":result.returncode,"log":log.relative_to(BUNDLE).as_posix()}
    if label=="automated_tests":
        for field in ["tests","pass","fail"]:
            match=re.search(r"(?:ℹ\s*)?"+field+r"\s+(\d+)\s*$",result.stdout,re.M)
            if match:item[field]=int(match.group(1))
    verification["checks"].append(item)
    if result.returncode:
        (BUNDLE/"VERIFICATION.json").write_text(json.dumps(verification,indent=2),encoding="utf-8")
        raise RuntimeError("A fresh verification check failed; preserve the audit snapshot and inspect its log")
(BUNDLE/"VERIFICATION.json").write_text(json.dumps(verification,indent=2),encoding="utf-8")

combined=["HoleAI executable source snapshot — canonical paths are under project/.\nLine labels below refer to the corresponding original file, not this combined text.\n"]
code_extensions={".ts",".tsx",".py",".js",".css",".svg",".html"}
for entry in tracked:
    rel=Path(entry["path"])
    if not entry["path"].startswith("project/"):continue
    local=rel.relative_to("project")
    wanted=local.parts[0] in ["server","shared","src","tests","tools"] or local.as_posix() in ["public/holeai-bridge.js","public/holeai-workspace.css","vite.config.ts","tsconfig.json","package.json","index.html"]
    if not wanted or (local.suffix not in code_extensions and local.name not in ["tsconfig.json","package.json"]):continue
    text=(BUNDLE/rel).read_text(encoding="utf-8")
    combined.append("\n"+"="*76+"\nFILE: "+entry["path"]+"\nSHA256: "+entry["sha256"]+"\n"+"="*76+"\n")
    combined.extend(f"{number:04d}: {line}\n" for number,line in enumerate(text.splitlines(),1))
(BUNDLE/"ALL_CODE_FOR_OPUS.txt").write_text("".join(combined),encoding="utf-8")

# Explicit path and token checks. Never scan/read the excluded live data directories.
forbidden_parts={"node_modules","secrets","sessions","profiles","browser-profiles","backups",".git",".playwright-cli"}
credential_patterns=[re.compile(r"sk-or-v1-[A-Za-z0-9]{20,}"),re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),re.compile(r"(?m)^OPENROUTER_API_KEY\s*=\s*\S+")]
failures=[]
for path in BUNDLE.rglob("*"):
    if not path.is_file():continue
    rel=path.relative_to(BUNDLE)
    if any(part in forbidden_parts for part in rel.parts) or path.suffix.lower() in [".sqlite",".db",".pem",".key"] or path.name in [".env",".env.local","cookies.json","storage-state.json"] or (rel.parts[:2]==("project","data")):
        failures.append({"path":rel.as_posix(),"reason":"excluded path"});continue
    if path.suffix.lower() in [".txt",".json",".md",".ts",".tsx",".js",".py",".css",".html"]:
        body=path.read_text(encoding="utf-8",errors="replace")
        if any(pattern.search(body) for pattern in credential_patterns):failures.append({"path":rel.as_posix(),"reason":"credential pattern; value withheld"})
if failures:
    raise RuntimeError("Audit exclusion scan failed: "+json.dumps(failures))

# Pin every copied file and generated context artifact.
manifest={"snapshot_date":"2026-10-10","source": "creator-chatbot working checkout", "files":tracked,"generated":[]}
already={e["path"] for e in tracked}
for path in sorted(BUNDLE.rglob("*")):
    if path.is_file() and path.relative_to(BUNDLE).as_posix() not in already:
        manifest["generated"].append({"path":path.relative_to(BUNDLE).as_posix(),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"bytes":path.stat().st_size})
(BUNDLE/"SOURCE_MANIFEST.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")

def core_member(rel):
    parts=rel.parts
    if parts[0]=="output" or (parts[:2]==("project","public") and len(parts)>2 and parts[2] not in ["holeai-bridge.js","holeai-workspace.css","holeai-mark.svg"]):return False
    return True

archives=[]
for kind in ["CORE","FULL"]:
    archive=OUT/(BUNDLE.name+"-"+kind+".zip")
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as output:
        for path in sorted(BUNDLE.rglob("*")):
            if path.is_file() and (kind=="FULL" or core_member(path.relative_to(BUNDLE))):
                output.write(path,BUNDLE.name+"/"+path.relative_to(BUNDLE).as_posix())
    with zipfile.ZipFile(archive) as check:
        bad=check.testzip()
        if bad:raise RuntimeError("Archive failed CRC readback")
        count=len(check.namelist())
    sha=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256.txt").write_text(sha+"  "+archive.name+"\n",encoding="utf-8")
    archives.append({"kind":kind,"path":str(archive),"entries":count,"bytes":archive.stat().st_size,"sha256":sha,"crc_readback":"passed"})
report={"bundle":str(BUNDLE),"credentials_scan":"passed","forbidden_paths":"passed","private_live_data_included":False,"checks":verification["checks"],"archives":archives,"code_text_bytes":(BUNDLE/"ALL_CODE_FOR_OPUS.txt").stat().st_size}
(OUT/"latest-audit-bundle.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
(BUNDLE/"ARCHIVE_VERIFICATION.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report))
