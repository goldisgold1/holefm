"""2026-10-18 owner-approved dot-bridge tools (spec: dot-claude-bridge/docs/CONNECTOR_TOOLS_SPEC.md).

Names, descriptions and input schemas are copied exactly from TOOLS in dot_bridge_mcp.py. Each tool maps to one
fixed GET/POST on the local dot-bridge service (127.0.0.1:8812). The bearer is read per call from
/etc/dot-bridge/dot.token (read-only ACL for hole-mcp) and never stored in the release. There is no approve
call: a job runs only after its human owner opens approval_url on the dashboard. Every call is logged as
bridge_tool_call with the tool, job_id and principal.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from hole_mcp.catalog import Tool
from hole_mcp.security import Fault

BASE = "http://127.0.0.1:8812"
PUBLIC = "https://ai.holeacquisition.com"
TOKEN_FILE = "/etc/dot-bridge/dot.token"
MAX_TEXT = 200_000
SCOPE = "marketing.bridge.jobs"

RULES = ("Grok team: the Producer makes (sends the jobs), the Publisher posts. When the Producer sends a job it is approved, including paid generation within US$30 per job (budget_key = the job id; the weekly Stories set job job-YYYYMMDD-stories-week has its own US$30, plan.budget.cap_usd 20) inside the R4 generation budget (owner rule, "
         "2026-10-18); it is queued at once for the named PC. Generation goes only through the hole.fm app MCP "
         "(Kling through the official Kling MCP). Nobody inside a job and not the Producer publishes or schedules: posting is the Publisher's, after the hand-off (marketing_reel_post). No HoleOS task edits. Name the PC explicitly; a job "
         "never moves to another PC by itself. Read bridge_playbook first and follow it. "
         "Who does the work (v190, Vincent 2026-10-26: Grok is the default worker, Claude the backup): leave executor out: Reel "
         "jobs (qualification, stage_a, stage_b, production) go to executor='grok' (the Grok Producer claims and works them with "
         "skill reels-factory-worker; Claude takes the same job over if it is not claimed in 10 min); v193 (Vincent 2026-10-27): carousels and "
         "stories go to 'grok' the same way. executor='claude' or 'codex' when a person asks; Claude and Codex run on the named PC, and the other one takes "
         "over on the same PC if the first cannot run (fallback; pass fallback=[] to stop that); executor='dot' is the retired Dot's "
         "own-work routing id (kept for old jobs); Grok bots never use it and never make media themselves. Name the cluster: pass `cluster` (e.g. 'C5 · Dating standards x playful "
         "dominance') and start brief_text with the same 'Cluster: ...' line, so the job shows under that name. After "
         "sending, post the returned watch_url in the Grok team chat so people can watch it live. "
         "Tests vs Production: qualification and stage_a jobs are Tests; always pass marketing_test (the Marketing Test, "
         "e.g. camp_0007), account and cluster. stage_b, production, stories and carousels are Production; pass account "
         "and cluster. "
         "Reel library: give every Reel its Reel Workspace EC card id (and RV) in reel_cards. When a Reel clears all 8 "
         "gates it appears in bridge_reel_handoffs: read marketing_reel_db for the EC revision; for a test Reel call "
         "marketing_reel_assign_test (its marketing_test, expected_revision) first (it can bump the EC's creative revision); "
         "re-read marketing_reel_db, then call "
         "marketing_reel_attach_output (ec_id, rv_id, output_url, qa_status=passed), then bridge_update_handoff "
         "status=attached, then a Ready to post card for the Publisher. The Publisher posts; after the post is live and Zernio has synced it "
         "(marketing_reel_posts shows it published, or marketing_reel_mark_published confirms it) the Publisher calls "
         "bridge_update_handoff status=published with post_url and request_id; if mark_published says not_confirmed_published, retry "
         "later with the same request_id. The Producer never publishes or schedules posts.")

TOOLS = [
    {"name": "bridge_playbook",
     "description": "The Grok team's Reels Factory playbook (formerly Dot's): how the Producer plans, sends, watches, reviews gates and hands finished Reels to the "
                    "Marketing Reel library, and how the Publisher posts them and marks the hand-off published. Read it at the start of any Reels or bridge conversation, before "
                    "deciding a gate, and whenever unsure. Returns {version, playbook (markdown)}.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "bridge_list_pcs", "description": "List the PCs that can run Claude Code jobs and whether each is online now.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "bridge_draft_job",
     "description": "Send a Reels Factory job for an existing HoleOS task: to a named PC for Claude Code or Codex, or "
                    "to the retired Dot's own-work id (executor='dot', kept for old jobs; Grok bots never use it). It is queued immediately. "
                    "Elle owns qualification, stories and carousels; Vincent owns stage_a. If app_mcp_tools is omitted the "
                    "job gets the standard generation tools. " + RULES,
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "required": ["job_id", "task_id", "human_owner", "workstream", "brief_text", "plan", "deliverables"],
                     "properties": {
                         "job_id": {"type": "string", "description": "job-YYYYMMDD-short-slug, unique"},
                         "task_id": {"type": "string", "description": "Existing HoleOS task id (unchanged)"},
                         "target_pc": {"type": "string", "description": "PC id from bridge_list_pcs (required for claude and codex; ignored for dot)"},
                         "executor": {"type": "string", "enum": ["claude", "codex", "dot", "grok"], "default": "grok",
                                      "description": "Who does the work. v190 (Vincent 2026-10-26): leave it out: Reel jobs (qualification, stage_a, "
                                                     "stage_b, production) go to 'grok', and since v193 carousels/stories too. Claude Code on the PC, Codex on the PC "
                                                     "(when a person asks for Codex). 'grok' (v187): the Grok Producer bot does the "
                                                     "work on the VPS through the bridge_grok_* tools (skill reels-factory-worker); "
                                                     "Claude takes over if it is not claimed in 10 min (fallback default [\"claude\"]). "
                                                     "'dot' is the retired Dot's own-work id: Grok bots never use it"},
                         "fallback": {"type": "array", "items": {"type": "string", "enum": ["claude", "codex"]},
                                      "description": "PC agents that may take over on the same PC if the chosen one cannot "
                                                     "run (signed out, usage limit). Default: the other PC agent. [] = none, "
                                                     "the job stops as blocked instead. Not used for dot."},
                         "human_owner": {"type": "string", "enum": ["Vincent", "Elle"]},
                         "workstream": {"type": "string", "enum": ["qualification", "stories", "carousels", "stage_a", "stage_b", "production"],
                                        "description": "qualification and stage_a are Tests (Reels Factory Tests view); stage_b, production, stories and carousels are Production"},
                         "marketing_test": {"type": "string", "description": "Tests only (qualification, stage_a): the Marketing Test this job's Reels belong to, e.g. 'camp_0007'. Always set it for test work."},
                         "account": {"type": "string", "description": "Account the Reels are for, e.g. 'ig_8' (the board groups jobs by account, then cluster). "
                                                    "Stories (workstream stories): 'stories-shared' (one set for every account; the real "
                                                    "account list goes in plan.accounts)"},
                         "brief_text": {"type": "string", "description": "The exact brief the owner will approve"},
                         "plan": {"type": "object", "description": "evaluation_clock='actual_publication', missing_geography='UNSCORED', "
                                  "evaluation_rules_ref; for qualification and stage_a also ecs (3 distinct source ECs), rvs (2 distinct RVs: "
                                  "6 Normal Reels) and rv_edit_axis (the one declared edit axis); production may add optional "
                                  "trial_variants {EC: [up to 2 Trial RVs]}. ROUTE (owner 2026-10-19, skill reel-creation-routes): you decide "
                                  "each Reel's plan.route = {mode direct_copy|reference_led|remix|original (creative modes only in production, "
                                  "proven Cluster, 20% share), clips:[{clip, beat, method A-I, first_frame_recipe source_swap|from_refs|ref_pic|none, "
                                  "engine (approved: bytedance/seedance-*, alibaba/wan-*, openai/gpt-image-2.5*, google/nano-banana-2.1*, kling-mcp:<tool>), "
                                  "image_model, inputs, duration_s, aspect, prompt_brief}], gates:[{gate, applies, sub_steps, skipped, reason}], "
                                  "retry:{max_attempts 1-3, fallback_engines:[approved]}, budget}. The factory runs only the gates you list."},
                         "deliverables": {"type": "array", "items": {"type": "string"}, "description": "File names Claude must return"},
                         "app_mcp_tools": {"type": "array", "items": {"type": "string"}, "description": "hole.fm app MCP tools the job may use (bare names); omit for the standard generation set, [] for none"},
                         "kling_mcp_tools": {"type": "array", "items": {"type": "string"}, "description": "Official Kling MCP tools the job may use (bare names)"},
                         "requested_via": {"type": "string", "description": "Where the request came from, e.g. 'slack: Elle in #main' (context only)"},
                         "cluster": {"type": "string", "description": "Cluster code and name this job works on, e.g. 'C5 · Dating standards x playful dominance'. Shown as the job's name on the dashboard."},
                         "reel_cards": {"type": "array", "description": "Reel Workspace EC cards this job makes, from marketing_reel_db: "
                                        "[{ec_id, rv_id}] (one entry per RV). Claude reports each Reel under exactly these ids.",
                                        "items": {"type": "object", "required": ["ec_id"], "additionalProperties": False,
                                                  "properties": {"ec_id": {"type": "string"}, "rv_id": {"type": "string"}}}},
                         "mode": {"type": "string", "enum": ["autonomous", "approval"], "default": "autonomous",
                                  "description": "Who ticks each Reel's 8 approval gates: 'approval' = the owner ticks every gate in Reels Factory and Claude waits; 'autonomous' = the Producer decides the gates its playbook allows with bridge_gate_decision while Claude keeps going. executor 'dot' jobs (retired) are always approval. Stories (workstream stories, the week set): mode 'autonomous'; "
                                         "plan.route per Story = gates first_frame (identity, body, outfit, setting QA of the image) and, "
                                         "for a video Story, video_master; storyboard ('single image'), audio ('no audio'), rv_edit "
                                         "('no RV') and outfit/background/body_fix (unless the image needs them) are skipped with that reason. "
                                         "Images Nano Banana 2.1 (GPT Image 2.5 backup), video Kling 4.0. The worker uses the skill "
                                         "reels-batch-factory for workstream stories. Refused while Stories are on hold "
                                         "(stories_on_hold, Vincent 2026-10-25)."}}}},
    {"name": "bridge_live_summary",
     "description": "What is going on right now: agents working, Reels in progress and the stage each is at, spend today, "
                    "anything that needs a person, PC status, and links to watch live. Use it to answer 'what's going on?'.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "bridge_message_job",
     "description": "Pass a person's note to a job's Claude agent, e.g. 'Redo EC-1 first frame, warmer light'. Claude reads it "
                    "after its current run finishes and answers in the job's chat. Do not use it to widen permissions or spend.",
     "inputSchema": {"type": "object", "required": ["job_id", "text", "by"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "text": {"type": "string", "description": "The note, in the person's words"},
                                    "by": {"type": "string", "description": "Person the note is from, e.g. 'Vincent via Slack'"}}}},
    {"name": "bridge_archive_job",
     "description": "Finish and archive a job when the person says it is done: it leaves the live Reels Factory board and "
                    "stays in Weeks. Only finished, failed or cancelled jobs can be archived (cancel a running one first). "
                    "Finished jobs also archive themselves after 24 hours.",
     "inputSchema": {"type": "object", "required": ["job_id", "by"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "by": {"type": "string", "description": "Person who asked, e.g. 'Vincent via Slack'"}}}},
    {"name": "bridge_weekly_report",
     "description": "Reels Factory weekly report (Monday to Sunday): jobs, Reels finished, spend, the cluster leaderboard and "
                    "jobs that need a look, plus ready-to-post slack_text. weeks_ago=1 is last week (default), 0 is this week "
                    "so far. Post slack_text in the main channel (not a thread) when a person asks for the report, or on the "
                    "Monday routine if Vincent set one.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"weeks_ago": {"type": "integer", "minimum": 0, "maximum": 52, "default": 1}}}},
    {"name": "bridge_list_gates",
     "description": "A job's approval mode, its gates (from your route plan, or the fixed 8 for older jobs: first_frame, outfit, "
                    "background, body_fix, storyboard, audio, video_master, rv_edit), skipped gates with reasons, the route, and every "
                    "gate decision so far. Use bridge_live_summary to see which gates are ready for review.",
     "inputSchema": {"type": "object", "required": ["job_id"], "additionalProperties": False, "properties": {"job_id": {"type": "string"}}}},
    {"name": "bridge_gate_decision",
     "description": "Approve one gate of one Reel, or send it back with a note (redo). Works only for jobs in autonomous mode; "
                    "jobs in approval mode are ticked by a person in Reels Factory. Approve only inside the standing rules "
                    "(US$30 per job (budget_key = job id), generation only through the hole.fm app MCP or the official Kling MCP, no publishing); "
                    "the bridge refuses an approval over the cap and flags it for a person. A redo needs a note saying what "
                    "to change; Claude redoes that gate.",
     "inputSchema": {"type": "object", "required": ["job_id", "ec_id", "gate", "decision"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "ec_id": {"type": "string", "description": "Reel id, e.g. EC-3"},
                                    "gate": {"type": "string", "enum": ["reference_pack", "first_frame", "outfit", "background", "body_fix", "storyboard", "audio", "video_master", "rv_edit", "edit_export", "final_qa"]},
                                    "decision": {"type": "string", "enum": ["approved", "redo"]},
                                    "note": {"type": "string", "description": "Required for redo: what Claude should change"}}}},
    {"name": "bridge_gate_switch",
     "description": "Turn one gate OFF (with the reason it is not needed, e.g. body_fix when the proportions are already right) or "
                    "back ON for every Reel of a job. You decide a Reel's gates in plan.route when you draft; use this to change "
                    "them later. Claude is told, the board updates, and a Reel whose remaining gates are all approved goes to the "
                    "Reel library hand-off. A Reel keeps at least one gate.",
     "inputSchema": {"type": "object", "required": ["job_id", "gate", "applies"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "gate": {"type": "string", "enum": ["reference_pack", "first_frame", "outfit", "background", "body_fix", "storyboard", "audio", "video_master", "rv_edit", "edit_export", "final_qa"]},
                                    "applies": {"type": "boolean", "description": "false = turn the gate off, true = back on"},
                                    "reason": {"type": "string", "description": "Required when turning a gate off"}}}},
    {"name": "bridge_loops_status",
     "description": "The Engine dashboard: every feedback loop's status (learning, needs data, needs decision), number and trend over "
                    "weekly iterations, the setup checklist (what is not in place yet), and whether this week's digest is due. "
                    "Read only; run holefm_weekly_digest to add an iteration.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "bridge_creative_scorecard",
     "description": "The creative outcome loop: which routes, methods, engines and USR outfits/backgrounds produced Reels that "
                    "performed, per account. Joins each Reel that went to the Reel library (its route and accepted engines from "
                    "the factory, its EC's USR outfit + background) with its published results from Marketing (views, reach, "
                    "organic US %, profile visits, watch time). Use it when choosing a Reel's route, engines and USR assets; "
                    "small samples are labelled.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"account": {"type": "string"}, "days": {"type": "integer", "minimum": 1, "maximum": 365}}}},
    {"name": "bridge_engine_scorecard",
     "description": "How each approved engine performs on each gate, from every Reel step reported: runs, success rate, false-flag "
                    "rate, QA accept rate, tries to output, errors and cost, plus the best engine per gate (3+ runs) and the learned "
                    "defaults (team fixes that worked twice). Read it when choosing a Reel's route and engines. Filters: gate, "
                    "account, days (default 30).",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"gate": {"type": "string"}, "account": {"type": "string"}, "days": {"type": "integer", "minimum": 1, "maximum": 365}}}},
    {"name": "bridge_failure_lessons",
     "description": "How the team solved stuck Reel steps before (saved each time someone gives a direction on the board): gate, "
                    "failed engine, error kind, problem, the fix tried, and the team's solution. Filter by gate, engine and "
                    "error_kind. Use it when a step keeps failing, before asking a person, and when planning a route.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"gate": {"type": "string"}, "engine": {"type": "string"}, "account": {"type": "string"},
                                    "error_kind": {"type": "string", "enum": ["provider_flag", "provider_error", "timeout", "qa_fail", "input_missing", "budget"]}}}},
    {"name": "bridge_reel_handoffs",
     "description": "Reels that cleared all their gates and are ready for (or already in) the Marketing Reel library: job_id (always set), job_name, "
                    "reel, ec_card (the EC id), rv_id, output_url, status (pending, attached, published, failed), revision, "
                    "post_url and request_id. status=pending (default), attached, published, failed or all. Handoff order (the code "
                    "needs it): marketing_reel_db for the EC revision; for a test Reel marketing_reel_assign_test first (it can "
                    "bump the EC's creative revision); re-read marketing_reel_db; marketing_reel_attach_output "
                    "(qa_status=passed); bridge_update_handoff status=attached; then a card for the Publisher, who posts and "
                    "later calls marketing_reel_mark_published and bridge_update_handoff status=published.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"status": {"type": "string", "enum": ["pending", "attached", "published", "failed", "all"],
                                               "default": "pending"}}}},
    {"name": "bridge_update_handoff",
     "description": "Record a Reel's Marketing Reel library state on its bridge hand-off: attached (the Producer, after "
                    "marketing_reel_attach_output, with revision), published (the Publisher, once the post is live: after "
                    "marketing_reel_mark_published confirmed it or marketing_reel_posts shows it published, with post_url and request_id), "
                    "or failed (with a note). job_id is optional: without it the reel value from bridge_reel_handoffs finds its hand-off "
                    "(refused if it matches none or more than one). The bridge itself never writes to Marketing.",
     "inputSchema": {"type": "object", "required": ["reel", "status"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "reel": {"type": "string", "description": "The reel value from bridge_reel_handoffs"},
                                    "status": {"type": "string", "enum": ["attached", "published", "failed"]},
                                    "revision": {"type": "string"}, "post_url": {"type": "string"},
                                    "request_id": {"type": "string"}, "note": {"type": "string"}}}},
    {"name": "bridge_report_ec",
     "description": "Retired Dot only (executor='dot' jobs; Grok bots never use this): dot's own jobs only (executor='dot'): put a Reel (EC) on the Reels Factory board with its source and "
                    "the variables you worked out, exactly like a PC agent's report_ec. Call it after analysing each "
                    "source and again when a variable changes; same ec_id (and rv_id) each time.",
     "inputSchema": {"type": "object", "required": ["job_id", "ec_id"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"},
                                    "ec_id": {"type": "string", "description": "Reel Workspace EC card id from reel_cards"},
                                    "rv_id": {"type": "string"}, "title": {"type": "string"},
                                    "source": {"type": "object", "description": "url, poster, video, handle, views, likes"},
                                    "strategy_cluster": {"type": "string"}, "format": {"type": "object"},
                                    "strategic_role": {"type": "string"}, "mechanism": {"type": "string"},
                                    "reel_dna": {"type": "object"}, "variables": {"type": "object"},
                                    "stage_tag": {"type": "string", "enum": ["qualification", "stage_a", "stage_b", "production",
                                                                            "c1_hook", "c2_format", "usr_repair"]},
                                    "origin": {"type": "string", "enum": ["direct_copy", "reference_led", "remix", "original"]}}}},
    {"name": "bridge_report_stage",
     "description": "Retired Dot only (executor='dot' jobs; Grok bots never use this): dot's own jobs only: report one production step of one Reel (status generating when it starts, done "
                    "with the hosted https output url when it exists, accepted/rejected after your QA). A gate output "
                    "reported done is what the person ticks. Put cost_usd, model, provider_task_id and qa_verdict in variables.",
     "inputSchema": {"type": "object", "required": ["job_id", "ec_id", "stage", "status"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "ec_id": {"type": "string"}, "rv_id": {"type": "string"},
                                    "stage": {"type": "string", "enum": ["source", "first_frame", "outfit", "background", "body_fix",
                                                                         "storyboard", "audio", "video_master", "rv_edit", "export",
                                                                         "reference_pack", "edit_export", "final_qa"]},
                                    "status": {"type": "string", "enum": ["planned", "generating", "done", "accepted", "rejected", "failed"]},
                                    "candidate": {"type": "string"}, "url": {"type": "string"}, "title": {"type": "string"},
                                    "attempt": {"type": "integer", "minimum": 1, "maximum": 9, "description": "Which try of this step (retry up to 3)"},
                                    "engine": {"type": "string", "description": "Model id or kling-mcp:<tool> that ran this try"},
                                    "error_kind": {"type": "string", "enum": ["provider_flag", "provider_error", "timeout", "qa_fail", "input_missing", "budget"]},
                                    "error": {"type": "string", "description": "Short failure reason"},
                                    "phase": {"type": "string", "enum": ["retry", "revise", "fallback"], "description": "Failure ladder: retry = same prompt/refs (x3); revise = fixed prompt/refs or switched engine, Seedance<->WAN or GPT Image 2.5<->Nano Banana 2.1 (x3); fallback = the team's direction"},
                                    "fix": {"type": "string", "description": "What changed for this try (phase revise)"},
                                    "exhausted": {"type": "boolean", "description": "true after the retry and revise rungs fail: Reels Factory pings the team for direction"},
                                    "variables": {"type": "object"}}}},
    {"name": "bridge_wait_for_approval",
     "description": "Retired Dot only (executor='dot' jobs; Grok bots never use this): dot's own jobs only: say the job is waiting because every Reel's next gate needs a person's tick. "
                    "The board shows it as waiting; post the watch link in the main channel; check bridge_inbox later.",
     "inputSchema": {"type": "object", "required": ["job_id", "summary"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"},
                                    "summary": {"type": "string", "description": "Which gates wait, e.g. 'EC-1 outfit, EC-2 first frame'"}}}},
    {"name": "bridge_inbox",
     "description": "Retired Dot only (executor='dot' jobs; Grok bots never use this): dot's own jobs only: everything waiting for you: gate ticks and redo notes from people, messages left "
                    "on the job page, and cancel requests. Each item is returned once. Check it at the start of a "
                    "conversation and after you post a waiting watch link.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "bridge_finish_own_job",
     "description": "Retired Dot only (executor='dot' jobs; Grok bots never use this): dot's own jobs only: close the job. completed needs every deliverable (send text files as "
                    "{name, text} and hosted media as {name, url}) and every gate of every Reel ticked by a person; the "
                    "bridge refuses otherwise and says what is missing. Use blocked/failed/cancelled with a summary when "
                    "you stop early.",
     "inputSchema": {"type": "object", "required": ["job_id", "state", "summary"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"},
                                    "state": {"type": "string", "enum": ["completed", "blocked", "failed", "cancelled"]},
                                    "summary": {"type": "string"},
                                    "files": {"type": "array", "items": {"type": "object", "required": ["name"],
                                              "additionalProperties": False,
                                              "properties": {"name": {"type": "string"}, "text": {"type": "string"},
                                                             "url": {"type": "string"}}}}}}},
    {"name": "bridge_job_status", "description": "Current state, PC, attempts, blockers, report summary and watch link for a job.",
     "inputSchema": {"type": "object", "required": ["job_id"], "properties": {"job_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "bridge_events", "description": "Progress events for all jobs after an event id (use 0 first, then the last id you saw).",
     "inputSchema": {"type": "object", "properties": {"after": {"type": "integer", "default": 0}}, "additionalProperties": False}},
    {"name": "bridge_list_files", "description": "Files a job returned, with SHA-256 and size.",
     "inputSchema": {"type": "object", "required": ["job_id"], "properties": {"job_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "bridge_read_file", "description": "Read one returned text file (JSON, Markdown, text) so the Producer can review it.",
     "inputSchema": {"type": "object", "required": ["job_id", "name"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "name": {"type": "string"}}}},
    {"name": "bridge_cancel_job", "description": "Cancel a queued or running job (stops at its next checkpoint).",
     "inputSchema": {"type": "object", "required": ["job_id", "by"], "additionalProperties": False,
                     "properties": {"job_id": {"type": "string"}, "by": {"type": "string", "description": "Person who asked to cancel"}}}},
]


# ---- v187 (owner 2026-10-26): executor="grok", the Grok Producer works a Reels Factory job on the VPS ----------------
GROK_SKILL = ("Follow hole.fm skill reels-factory-worker (holefm_skill_read) exactly; it is the Claude worker's own prompt, "
              "rules and QA checks exported as one text.")
_CT = {"type": "string", "pattern": r"^gk_[A-Za-z0-9_-]{20,64}$", "description": "claim_token from bridge_grok_claim"}
_JOB = {"type": "string", "pattern": r"^job-[0-9]{8}-[a-z0-9-]{1,80}$"}
_PATH = {"type": "string", "minLength": 1, "maxLength": 500, "description": "Absolute, or relative to the job folder (input/, work/, output/)"}


def _grok(name, desc, props, req=(), read_only=False):
    p = {"job_id": _JOB, "claim_token": _CT, **props}
    return {"name": name, "description": desc, "read_only": read_only,
            "inputSchema": {"type": "object", "additionalProperties": False, "properties": p,
                            "required": ["job_id", "claim_token", *req]}}


def _grok_tools():
    import copy
    by = {t["name"]: t for t in TOOLS}
    ec = copy.deepcopy(by["bridge_report_ec"]["inputSchema"]["properties"])
    st = copy.deepcopy(by["bridge_report_stage"]["inputSchema"]["properties"])
    ec.pop("job_id", None)
    st.pop("job_id", None)
    ec_req = [k for k in by["bridge_report_ec"]["inputSchema"].get("required", []) if k != "job_id"]
    st_req = [k for k in by["bridge_report_stage"]["inputSchema"].get("required", []) if k != "job_id"]
    item = {"type": "object", "additionalProperties": False, "properties": st, "required": st_req}
    return [
        {"name": "bridge_grok_queue", "read_only": True,
         "description": "Grok Producer: Reels Factory jobs offered to you (executor='grok'): job_id, kind (new, resume, gates = a "
                        "gate decision to act on, message = a person's message), workstream, cluster, mode, claim_deadline. "
                        "Claim the oldest with bridge_grok_claim; not claimed within 10 minutes, Claude takes the job over. " + GROK_SKILL,
         "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
        {"name": "bridge_grok_claim", "read_only": False,
         "description": "Grok Producer: claim one offered job. Returns claim_token (pass it to every bridge_grok_* call), the "
                        "full prompt (the same one the Claude worker gets, plus the GROK PRODUCER TOOLS map), plan, deliverables, "
                        "reel_cards, mode, budget_key (= job_id), max_spend_usd, the job's hole.fm and Kling tools, the instruction "
                        "files with sha256, and the gates. Lease 15 min: heartbeat at least every 5 min. " + GROK_SKILL,
         "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id", "bot"],
                         "properties": {"job_id": _JOB, "bot": {"type": "string", "pattern": r"^grok-[a-z0-9-]{2,40}$",
                                                                "description": "Your bot id, e.g. grok-producer"}}}},
        _grok("bridge_grok_heartbeat", "Grok Producer: say what step you are on (after every step, at least every 5 min). Renews "
              "the lease and shows on the live board. Returns cancel (stop, then bridge_grok_fail kind=error reason=cancelled) "
              "and redo (gate decisions to redo next).",
              {"step": {"type": "string", "maxLength": 120}, "note": {"type": "string", "maxLength": 400}}, ["step"]),
        _grok("bridge_grok_report_ec", "Grok Producer: report_ec for the live board and Conquer, same fields as the Claude "
              "worker's report_ec (reel_dna, strategy_cluster, format, strategic_role, mechanism, variables, stage_tag, origin). "
              "EC/RV ids only from reel_cards.", ec, ec_req),
        _grok("bridge_grok_report_stage", "Grok Producer: report one production step (source, first_frame, outfit, background, "
              "body_fix, storyboard, audio, video_master, rv_edit, export, ...): planned / generating -> done + https url -> "
              "accepted / rejected / failed, same fields as the Claude worker's report_stage. A first frame is refused as "
              "accepted/done unless variables.expression is neutral and variables.face_lighting is matches_scene.", st, st_req),
        _grok("bridge_grok_report_stages", "Grok Producer: several report_stage items at once (each answered ok or with its error).",
              {"items": {"type": "array", "minItems": 1, "maxItems": 40, "items": item}}, ["items"]),
        _grok("bridge_grok_gate_status", "Grok Producer: this job's mode (autonomous / approval), gate order and gate decisions. "
              "Call it before each gate.", {}, (), True),
        _grok("bridge_grok_pause", "Grok Producer, approval mode only: every Reel is waiting at a gate. The job waits for a "
              "person; the decision is offered to you again (bridge_grok_queue, kind gates).",
              {"summary": {"type": "string", "minLength": 1, "maxLength": 2000}}, ["summary"]),
        _grok("bridge_grok_list_files", "Grok Producer: list files in the project (instructions, skills, tools), the shared "
              "guides or this job's folder (secrets are never listed).",
              {"folder": _PATH, "pattern": {"type": "string", "maxLength": 80}}, (), True),
        _grok("bridge_grok_read_file", "Grok Producer: read a text file (instructions, skills, methodology, job files); 60,000 "
              "characters per call, follow next_offset. Images: bridge_grok_view_image.",
              {"path": _PATH, "offset": {"type": "integer", "minimum": 0}}, ["path"], True),
        _grok("bridge_grok_write_output", "Grok Producer: write a text file into this job's ./output (deliverables, "
              "claude-notes.md). The only way to write a deliverable.",
              {"name": {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$"},
               "text": {"type": "string", "maxLength": 900000}}, ["name", "text"]),
        _grok("bridge_grok_fetch", "Grok Producer: download an https file (identity refs, generated images/videos from the "
              "hole.fm CDN, Kling or WaveSpeed outputs, bridge files) into input/ or work/. 500 MB max; other hosts are refused.",
              {"url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 2000}, "dest": _PATH}, ["url"]),
        _grok("bridge_grok_upload_file", "Grok Producer: host a local media file of this job (48 h https URL) so generation "
              "models can read it.", {"path": _PATH}, ["path"]),
        _grok("bridge_grok_view_image", "Grok Producer: look at a local image or a video frame (at = seconds): returns a JPEG "
              "(<= 1600 px) as a hosted url and, when small, a data_url. Use it for every QA look.",
              {"path": _PATH, "max_px": {"type": "integer", "minimum": 256, "maximum": 1600},
               "at": {"type": "number", "minimum": 0}}, ["path"]),
        _grok("bridge_grok_run_step", "Grok Producer: run one allowlisted step on the VPS as the worker user, inside the job "
              "folder (no shell). recipe: ffprobe {path} | ffmpeg {args:[argv], timeout_s} (file paths only, no URLs) | "
              "route_engine {source, out, props, revealing, pose, people, force, new_shot, lines_change} | transcribe {path, "
              "model small.en|medium.en|large-v3-turbo, word_timestamps} | contact_sheet {path, fps, crop, scale, tile, start, "
              "duration, out} | jpeg_copy {path, width, at, out} | encode_mp4 {in, out, extra_vf} | ass_render {ass_text, base, "
              "out} | sha256 {paths} | write_json {name, data} | repurpose {path, account, strength aggressive|standard|maximum, "
              "out_dir} (one distinct, metadata-clean copy per account: HoleA.I Repurposer + Meta Sanitizer) | meta_clean "
              "{path, out} (metadata pass only) | slide_export {path, out, size 1080x1350|1080x1440|1080x1920|1080x1080, text, "
              "position top|center|bottom|0-1, fit crop|pad, font_size} (v193: carousel slide / Story image at the delivery "
              "size with an optional centred text overlay). Waits up to 25 s; longer steps return done=false and a step_id "
              "for bridge_grok_step_status.",
              {"recipe": {"enum": ["ffprobe", "ffmpeg", "route_engine", "transcribe", "contact_sheet", "jpeg_copy",
                                   "encode_mp4", "ass_render", "sha256", "write_json", "repurpose", "meta_clean", "slide_export"]},
               "args": {"type": "object", "maxProperties": 20}}, ["recipe"]),
        _grok("bridge_grok_step_status", "Grok Producer: the result of a run_step / fetch / view_image / Kling call that "
              "returned done=false (waits up to 25 s).", {"step_id": {"type": "integer", "minimum": 1}}, ["step_id"], True),
        _grok("bridge_grok_kling", "Grok Producer: call one of this job's Kling MCP tools through the worker's Kling login "
              "(owner decision D2 b): e.g. who_am_i, query_membership_and_credits, element_get, omni_ref_video, query_tasks. "
              "Only the job's kling_mcp_tools; never logout. Masters always 1080p. v213: for a video call (omni_ref_video, "
              "image_to_video, ...) pass ec_id; while the USR first-frame audit is on, the server refuses it until that EC's "
              "audit is pass/flagged/skipped (marketing_usr_frame_status).",
              {"tool": {"type": "string", "pattern": r"^[a-z_]{2,60}$"}, "args": {"type": "object", "maxProperties": 40},
               "ec_id": {"type": "string", "minLength": 1, "maxLength": 160, "pattern": r"^[A-Za-z0-9_.:@-]+$"}}, ["tool"]),
        _grok("bridge_grok_kling_upload", "Grok Producer: upload a local file of this job to Kling (file_upload ticket + the "
              "multipart POST, done on the VPS); returns the Kling url to pass to a Kling tool.", {"path": _PATH}, ["path"]),
        _grok("bridge_grok_complete", "Grok Producer: every deliverable is in ./output. The worker checks them, stores them and "
              "closes the job as it does for Claude (report.json executor grok).",
              {"summary": {"type": "string", "minLength": 1, "maxLength": 2000}}, ["summary"]),
        _grok("bridge_grok_fail", "Grok Producer: stop the job. kind blocked = a missing instruction, a true conflict or a "
              "missing input (written to BLOCKED.md); unavailable = you cannot run it now (Claude takes over the same job, from "
              "./output); error = anything else (reason 'cancelled' after a cancel).",
              {"kind": {"enum": ["blocked", "unavailable", "error"]}, "reason": {"type": "string", "minLength": 1, "maxLength": 4000}},
              ["kind", "reason"]),
    ]


GROK_NAMES = []
for _t in _grok_tools():
    GROK_NAMES.append(_t["name"])
    TOOLS.append({k: v for k, v in _t.items() if k != "read_only"})
    if _t["read_only"]:
        globals().setdefault("_GROK_RO", set()).add(_t["name"])
_GROK_ACTIONS = {"bridge_grok_claim": "claim", "bridge_grok_heartbeat": "heartbeat", "bridge_grok_report_ec": "ec",
                 "bridge_grok_report_stage": "stage", "bridge_grok_report_stages": "stages", "bridge_grok_gate_status": "gates",
                 "bridge_grok_pause": "pause", "bridge_grok_list_files": "list_files", "bridge_grok_read_file": "read_file",
                 "bridge_grok_write_output": "write_output", "bridge_grok_fetch": "fetch", "bridge_grok_upload_file": "upload_file",
                 "bridge_grok_view_image": "view_image", "bridge_grok_run_step": "run_step", "bridge_grok_step_status": "step_status",
                 "bridge_grok_kling": "kling", "bridge_grok_kling_upload": "kling_upload", "bridge_grok_complete": "complete",
                 "bridge_grok_fail": "fail"}


# ---- v216b (task_v216b, Vincent 2026-10-28 11:25 ICT: "Yes i only need u to use my higgsifield account for genetion"):
# Reel videos are made by the Grok Producer on Higgsfield through its own user-Higgsfield connector; the server prepares
# the inputs (core/higgsfield_step.py) and takes the result (hub hf_attach + worker op). The server never calls Higgsfield.
_HF_EC = {"type": "string", "minLength": 1, "maxLength": 160, "pattern": r"^[A-Za-z0-9_.:@-]+$"}
HF_TOOL_DEFS = [
    {"name": "bridge_higgsfield_jobs", "read_only": True,
     "description": "Grok Producer (v216b, Vincent 2026-10-28: Reel videos on his Higgsfield account through your user-Higgsfield "
                    "connector; the server never calls Higgsfield): Reels whose video step is ready (awaiting_higgsfield_generation) "
                    "with ~6 h signed links (ref_pic, source_clip, identity refs), model (wan3_0 for <= 15 s, kling4_0 "
                    "reference-to-video longer, 720p; a job/EC video_model overrides), duration, expected credits, credit floor and "
                    "the generate_video params to paste; awaiting_ref / awaiting_source rows say what is missing; recent attached / "
                    "failed rows and credits used today / this month. v229: also step=first_frame rows for every USR first-"
                    "frame edit (swap and keep / vault / discovery) and step=story_image rows (IMG-NN) for live Story image "
                    "jobs: Higgsfield first, each row's fallback field says how WaveSpeed takes over. Read only.",
     "inputSchema": {"type": "object", "additionalProperties": False,
                     "properties": {"job_id": _JOB, "ec_id": _HF_EC, "include_recent": {"type": "boolean"}}}},
    _grok("bridge_higgsfield_attach",
          "Grok Producer (v216b): after generate_video + job_status on Higgsfield, hand the finished video to the server: "
          "output_url (https; the server downloads it now, Higgsfield links expire) or output_file (in this job's folder), with "
          "model, resolution, duration and credits_used (what Higgsfield charged). The server checks mp4, duration within 1 s of "
          "the source and 9:16, saves it in output/, writes the credits ledger and reports video_master done (then QA and the "
          "gates as after a Kling video; the Analyst stays the only scorer). Idempotent per higgsfield_job_id. failed=true + "
          "reason (auth / low credits / nsfw / other) stops this Reel cleanly and alerts; never retry by yourself. dry_run=true "
          "checks without writing. Waits up to 8 s; then bridge_grok_step_status(step_id). v220: step=first_frame = the swap "
          "first frame image (generate_image; png/jpg/webp, 9:16; the server adds it to the USR audit for the Analyst's score), "
          "step=variant + variant_id = a Genjutsu Lite outfit variant (mp4, duration of the winning Reel). Video models: wan3_0, "
          "kling4_0, motion options; image / variant model ids come from bridge_higgsfield_jobs (the row's model). v229 ("
          "Vincent 2026-10-29 06:52 ICT: Higgsfield first, WaveSpeed fallback): step=story_image = one Story image of an "
          "image job (Image Producer; ec_id IMG-NN; a QA redo attaches again with a new higgsfield_job_id, max 3). An image "
          "failure (auth / low_credits / timeout / other) is the WaveSpeed fallback signal: step=first_frame -> the server "
          "makes the same edit once on WaveSpeed; step=story_image -> you make that image with generation_paid_run and "
          "record the fallback in manifest.json. nsfw never falls back. No Higgsfield job id: higgsfield_job_id = "
          "nojob-<ec>-<try>. step=video: source_video = the Higgsfield media id of the source Reel video given as the video "
          "reference (R-SOURCE-VIDEO); note source_video=<id> still works for one release.",
          {"ec_id": _HF_EC,
           "higgsfield_job_id": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{4,120}$"},
           "output_url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 2000},
           "output_file": _PATH,
           "model": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9_.-]{1,59}$"},
           "step": {"enum": ["video", "first_frame", "variant", "story_image"]},
           "variant_id": {"type": "string", "pattern": r"^VAR-[0-9a-f]{6,16}$"},
           "resolution": {"enum": ["480p", "720p", "1080p"]},
           "duration": {"type": "number", "minimum": 1, "maximum": 60},
           "credits_used": {"type": "number", "minimum": 0, "maximum": 10000},
           "failed": {"type": "boolean"},
           "failure_kind": {"enum": ["auth", "low_credits", "nsfw", "timeout", "other"]},
           "reason": {"type": "string", "maxLength": 1000},
           "note": {"type": "string", "maxLength": 400},
           "source_video": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{6,120}$"},
           "dry_run": {"type": "boolean"}},
          ["ec_id", "higgsfield_job_id"]),
]
for _t in HF_TOOL_DEFS:
    TOOLS.append({k: v for k, v in _t.items() if k != "read_only"})
    if _t["read_only"]:
        _GROK_RO.add(_t["name"])
_GROK_ACTIONS["bridge_higgsfield_attach"] = "hf_attach"


# ---- v194 (Vincent 2026-10-27 00:26 ICT): Image Producer bridge image jobs ------------------------------------------
# direct_swap = Scarlett replaces the person in the source picture, everything else kept; custom_pic = the source pose and
# framing kept, a new outfit and background, her face consistent. Grok first (claimed with bridge_grok_claim), Claude takes
# the same job over after 10 minutes. v229 (Vincent 2026-10-29 06:52 ICT): images are made on Higgsfield FIRST through the
# Image Producer's user-Higgsfield connector (bridge_higgsfield_jobs step=story_image rows; the server never calls
# Higgsfield); WaveSpeed (hole.fm app MCP generation_paid_*, the server key) is the recorded fallback. Finished, QA-passed
# images become Story masters on the server.
IMG_COST_USD = 0.20            # planned cost per image (2K edit incl. a retry); the job cap = images x cost + one spare
IMG_MAX = 10
IMG_TASK = "calendar_2637d22ecf08328229191a4f44629370"   # HoleOS "Scheduled Stories Generated x 21 (for 3 accounts)"
IMG_REFS = "/var/lib/story-images/refs"
IMG_MODELS = {"nano-banana-2.1": "google/nano-banana-2.1/edit", "gpt-image-2.5": "openai/gpt-image-2.5/edit"}   # WaveSpeed (fallback)
IMG_HF = {"nano-banana-2.1": "nano_banana_2_1", "gpt-image-2.5": "gpt_image_2_5"}   # v229 Higgsfield ids (first)
IMG_APP_TOOLS = ["generation_paid_models", "generation_paid_model_schema", "generation_paid_quote", "generation_paid_run",
                 "generation_paid_status", "generation_paid_wait", "holefm_skills", "holefm_skill_read"]
_SRC = {"type": "object", "additionalProperties": False, "properties": {
    "inspo_id": {"type": "string", "pattern": r"^[a-z0-9._]{1,30}:[0-9]{1,30}$",
                 "description": "Story inspiration library item id (story_inspo_list), e.g. 'handle:3700000000000000000'"},
    "url": {"type": "string", "pattern": r"^https://\S+$", "maxLength": 2000, "description": "or an https picture URL"},
    "purpose": {"enum": ["cta", "highlight", "regular"], "description": "cta = a CTA Story (keep the link-sticker space empty)"},
    "cta_box": {"type": "object", "additionalProperties": False, "required": ["x", "y", "w", "h"],
                "properties": {k: {"type": "number", "minimum": 0, "maximum": 1} for k in ("x", "y", "w", "h")},
                "description": "the empty area for the link sticker, 0-1 fractions from the top-left (from the CTA label)"},
    "note": {"type": "string", "maxLength": 400}}}
_REF = {"type": "object", "additionalProperties": False, "properties": {
    "inspo_id": _SRC["properties"]["inspo_id"], "url": _SRC["properties"]["url"]}}


def _img_ref(r):
    return ("library item " + r["inspo_id"]) if r.get("inspo_id") else r.get("url")


def _img_brief(job_id, kind, model, srcs, a, cap):
    n = len(srcs)
    lines = [f"Cluster: Story images · {kind}",
             f"Image job (v194, Image Producer): make {n} Instagram/Facebook Story image(s), one per source, kind {kind}. "
             "Nothing is posted or scheduled by this job: when it completes, the server adds every QA-passed image to the "
             "Story masters (per-account copies and the 3-a-day schedule are the Stories pipeline's, held while Vincent's "
             "Stories hold is on).",
             "",
             "INPUTS",
             f"- Scarlett's reference face set (Brand Core BC-01, read-only): {IMG_REFS}/ (refs.json lists each file and its "
             "Brand Core asset id). image 1 = identity.jpg (canonical identity photo), image 2 = face_close.jpg (face detail). "
             "Add body_sheet.png only when the source shows her body from the side or back. The refs give identity only: "
             "never carry their clothes, the cross necklace or their room into the result.",
             "- Sources: a library item's file is items[id].path in /var/lib/story-inspo/index.json (for a video item use its "
             "cover .jpg, or a jpeg_copy frame at the best moment). URLs: download into ./input first.",
             "- Claude: copy every input into ./input, then upload_file it and pass the hosted URL. Grok: bridge_grok_upload_file "
             "takes these paths directly (bridge_grok_fetch for URLs).",
             "",
             "GENERATION (v229, Vincent 2026-10-29 06:52 ICT: Higgsfield first, WaveSpeed fallback; never a direct provider)",
             f"- 1) HIGGSFIELD FIRST (Grok): bridge_higgsfield_jobs(job_id) has one step=story_image row per image (ec_id IMG-NN): "
             f"signed links of the refs in order, the prompt below, Higgsfield model {IMG_HF[model]} and the params. On your "
             "user-Higgsfield connector: media_import_url each link, generate_image (get_cost first; several images: "
             "generate_image_batch), job_status, then bridge_higgsfield_attach(step=story_image, ec_id IMG-NN, "
             "higgsfield_job_id, output_url, model, credits_used); the server saves it in output/.",
             f"- 2) WAVESPEED FALLBACK (hole.fm app MCP) only when Higgsfield fails (auth, low credits, an error, or no finished "
             "image within 10 min = timeout): first bridge_higgsfield_attach(..., failed=true, failure_kind, reason) - that "
             f"records it - then {model} = {IMG_MODELS[model]}: generation_paid_quote first (free), then generation_paid_run "
             "with budget_key = this job id, a unique request_id per request (reuse it on a retry), 2K, aspect_ratio 9:16 "
             "sent explicitly. Claude (takeover) has no Higgsfield connector: it uses WaveSpeed and records "
             "higgsfield_failure {kind: unavailable, reason: claude executor}. nsfw = no fallback (qa fail).",
             "- Never silent: every image in manifest.json carries provider (higgsfield | wavespeed), higgsfield_job_id, and "
             "for a fallback fallback_from higgsfield + higgsfield_failure {kind, reason, higgsfield_job_id}.",
             f"- One candidate per image; three only after a QA fail; at most 3 tries per image. Planned cost US${IMG_COST_USD:.2f} "
             f"per image; this job's cap is US${cap:.2f} (retries included): stop paid work at the cap.",
             ]
    if kind == "direct_swap":
        # [Coder 2026-11-05] Elle: Stories/carousels copy the source expression (default source; neutral only when asked)
        expr = ("Copy the facial expression of the person in the last image." if (a.get("expression") or "source") == "source" else
                "She has a neutral facial expression: relaxed face, no smile, lips closed.")
        lines += ["- direct_swap prompt (inputs: image 1 identity.jpg, image 2 face_close.jpg, last image = the source):",
                  "  Replace the person in the last image entirely with the person from image 1 (also shown in image 2). The "
                  "person from image 1 must appear exactly as they look - same face, same hair, same skin tone, same body. "
                  "Keep everything else from the last image: the scene, background, pose, outfit, props, light and camera. "
                  f"No blending or mixing of features between the people. {expr} Clean photo with no text, captions, stickers, "
                  "logos or watermarks. Output one photorealistic photo at 2K resolution, 9:16, with exactly the framing, crop "
                  "and camera of the last image."]
    else:
        lines += ["- custom_pic prompt (inputs: image 1 identity.jpg, image 2 face_close.jpg, image 3 = the source (pose and "
                  "framing only), image 4 = outfit reference and image 5 = background reference when given; 5 images max):",
                  "  A real candid iPhone photo for an Instagram Story. Image 1 (and image 2) is Scarlett: use her exact face, "
                  "hair, skin tone and body proportions; do not change her identity. Image 3 is the pose and framing reference "
                  "only: copy its body pose, head angle, hand placement, framing, crop and camera height and distance - not "
                  f"the person's face, hair or clothes, and not its place. Dress Scarlett in: {a.get('outfit')}. Place her in: "
                  f"{a.get('background')}, with its light. " + ("She has a neutral facial expression: relaxed face, no smile, lips "
                  "closed." if a.get("expression") == "neutral" else "Copy the facial expression of the person in image 3.")
                  + " Scarlett is the only person in the photo. Clean photo with no text, captions, stickers, logos or "
                  "watermarks. Output one photorealistic photo at 2K resolution, 9:16, with exactly the framing and crop of "
                  "image 3.",
                  "  If it fuses badly, split it: a direct_swap on the source, then 'change only her outfit to ...', then "
                  "'replace only the background with ...', QA after each."]
        if a.get("outfit_ref"):
            lines.append(f"- Outfit reference (image 4): {_img_ref(a['outfit_ref'])}")
        if a.get("background_ref"):
            lines.append(f"- Background reference (image 5): {_img_ref(a['background_ref'])}")
    lines += ["", "SOURCES"]
    for i, s in enumerate(srcs, 1):
        box = s.get("cta_box")
        lines.append(f"- image_{i:02d}: {_img_ref(s)}; purpose {s.get('purpose') or 'regular'}"
                     + (f"; CTA box x={box['x']} y={box['y']} w={box['w']} h={box['h']} (keep this area empty: no face, body, "
                        "outfit, objects or text in it, so the link sticker fits)" if box else "")
                     + (f"; note: {s['note']}" if s.get("note") else ""))
    if a.get("note"):
        lines += ["", "NOTE FROM THE SENDER: " + str(a["note"])[:600]]
    if a.get("_repeat_note"):   # [Coder 2026-11-10 storyrepeat]
        lines += ["", "REPEAT CHECK: " + str(a["_repeat_note"])[:900]]
    lines += ["",
              "QA (look at every result before accepting it; view_image / bridge_grok_view_image)",
              "- Identity matches image 1 and image 2 (face, hair, skin tone, body); natural proportions; the source person is "
              "completely gone (no blended features, no second face); hands and fingers correct; no text, stickers or "
              "watermarks; expression copied from the source (neutral relaxed face only when the job asks expression 'neutral'); her face has the scene's light.",
              "- direct_swap: scene, background, pose, outfit and crop kept. custom_pic: pose and framing kept, the declared "
              "outfit and background used.",
              "- CTA images: the CTA box area is clear.",
              "- A failed check = redo from the same inputs (not from the failed image), at most 3 tries, then record qa fail.",
              "- Report each image on the live board: report_stage (Grok: bridge_grok_report_stage) stage first_frame, ec_id "
              "IMG-NN, status generating -> done (url) -> accepted / rejected, variables {model, prompt (short), cost_usd, "
              "expression (neutral, or source when the source expression is copied), face_lighting: matches_scene, purpose}.",
              "",
              "DELIVER into ./output",
              "- image_01.jpg ... image_NN.jpg: 1080x1920 JPEG (Grok: bridge_grok_fetch the result into work/, then "
              "bridge_grok_run_step jpeg_copy {path, width 1080, out output/image_NN.jpg}; crop/pad to 9:16 with ffmpeg if "
              "the model returned another ratio).",
              "- manifest.json: {job_id, kind, model, total_cost_usd, images: [{file, source, purpose, cta_box, qa: pass|fail, "
              "qa_notes, model, prompt, cost_usd, provider_task_ids, provider (higgsfield | wavespeed), higgsfield_job_id, "
              "fallback_from, higgsfield_failure}]} in source order.",
              "- claude-notes.md (what you did, provider task ids, costs).",
              "Never publish, schedule or post anything; never edit tasks, accounts or Brand Core."]
    return "\n".join(lines)


# ---- [Coder 2026-11-10 storyrepeat] "used before" check on Story image sources (Elle asked why Stories repeat) ----
# Rule (COS 179ae505, Nov 10): an inspo_id used in a Story image job created in the last STORY_REPEAT_DAYS (TARGET 14) is dropped
# from a new job, with the earlier job named. Exempt + flagged: a Review Fix remake of that very picture: the sender declares it (job_id has "-fix", or requested_via / note says "Review Fix")
# AND state/content_ok.json holds an open Fix record whose fix.source is that inspo_id, not yet used up by an earlier exempt job. Fewer than
# requested pictures: send what passes, say so; none pass: refuse. Never pads. Earlier jobs come from state/story_source_ledger.json
# (rebuilt every 2 min from the bridge queue by core/story_image_feed.py refresh_ledger; this tool cannot read the queue itself: its
# sandbox has no capabilities) plus a line this tool adds when it sends. Ledger unreadable = send, flagged "repeat check unavailable".
STORY_REPEAT_DAYS = 14
_SRG_DIRS = ("/opt/hole-mcp/marketing-native/state", "/home/admin/reels-expert/state")


def _srg_dir():
    import os
    d = os.environ.get("HOLE_STORY_STATE_DIR")
    if d:
        return d
    for d in _SRG_DIRS:
        if os.path.isdir(d):
            return d
    return _SRG_DIRS[-1]


def _srg_json(name):
    try:
        with open(_srg_dir() + "/" + name, encoding="utf-8") as fh:
            return json.loads(fh.read())
    except (OSError, ValueError):
        return None


def _srg_days():
    cfg = _srg_json("story_repeat.json")
    try:
        return max(1, min(60, int((cfg or {}).get("days") or STORY_REPEAT_DAYS)))
    except (TypeError, ValueError):
        return STORY_REPEAT_DAYS


def _srg_ts(iso):
    import datetime as _dt
    try:
        return _dt.datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return 0.0


def story_repeat_check(sources, now_ts, ledger_jobs, fix_recs, days, declared_fix=False):
    """Pure. -> (kept, dropped, exempt). declared_fix = the sender says this is a Review Fix remake job. kept = [(request_position, source)], dropped = [{...}], exempt = [{...}]."""
    horizon = now_ts - days * 86400
    uses = {}      # inspo_id -> earlier counted uses inside the window
    fix_uses = {}  # inspo_id -> [ts of earlier counted jobs that were Fix remakes of it]
    for j in ledger_jobs or []:
        for s in j.get("sources") or []:
            if not s.get("counts", True) or not s.get("inspo_id"):
                continue
            if float(j.get("ts") or 0) >= horizon:
                uses.setdefault(s["inspo_id"], []).append({"job_id": j.get("job_id"), "ts": float(j.get("ts") or 0),
                                                           "at": j.get("at"), "state": j.get("state"), "purpose": s.get("purpose")})
            if s.get("fix_exempt"):
                fix_uses.setdefault(s["inspo_id"], []).append(float(j.get("ts") or 0))
    fixes = {}
    for r in fix_recs or []:
        src = (r.get("fix") or {}).get("source")
        if r.get("state") == "fix" and src:
            fixes.setdefault(src, []).append(_srg_ts((r.get("fix") or {}).get("asked_at") or r.get("at")))
    kept, dropped, exempt = [], [], []
    for pos, s in enumerate(sources, 1):
        iid = s.get("inspo_id")
        earlier = sorted(uses.get(iid) or [], key=lambda u: u["ts"]) if iid else []
        if not earlier:
            kept.append((pos, s))
            continue
        asked = sorted(fixes.get(iid) or [])
        open_fix = len(asked) - len([t for t in fix_uses.get(iid) or [] if asked and t >= asked[0]])
        if declared_fix and open_fix > 0:
            exempt.append({"image": f"image_{pos:02d}", "inspo_id": iid, "earlier": [u["job_id"] for u in earlier]})
            kept.append((pos, s))
            continue
        dropped.append({"image": f"image_{pos:02d}", "inspo_id": iid, "handle": iid.split(":")[0],
                        "earlier": [{"job_id": u["job_id"], "at": u["at"], "state": u["state"]} for u in earlier]})
    return kept, dropped, exempt


def _srg_apply(a):
    """-> (args with only the sources that pass, report dict). Raises Fault when every source is a repeat."""
    import time as _t
    srcs = list(a.get("sources") or [])
    days = _srg_days()
    led = _srg_json("story_source_ledger.json")
    rep = {"rule": f"no Story source repeats inside {days} days (COS/Elle 2026-11-10); a Review Fix remake of that picture is exempt",
           "days": days, "requested": len(srcs), "sent": len(srcs), "dropped": [], "fix_exempt": []}
    if not isinstance(led, dict) or not isinstance(led.get("jobs"), list):
        rep["checked"] = False
        rep["warning"] = ("repeat check unavailable (state/story_source_ledger.json unreadable): sent unchecked; "
                          "run core/story_image_feed.py refresh_ledger")
        return a, rep
    ci = _srg_json("content_ok.json") or {}
    declared = ("-fix" in str(a.get("job_id") or "") or "review fix" in (str(a.get("requested_via") or "") + " " + str(a.get("note") or "")).lower())
    kept, dropped, exempt = story_repeat_check(srcs, _t.time(), led["jobs"], list((ci.get("items") or {}).values()), days, declared)
    rep["declared_fix_remake"] = declared
    rep["checked"] = True
    rep["ledger_updated"] = led.get("updated")
    rep["dropped"], rep["fix_exempt"], rep["sent"] = dropped, exempt, len(kept)

    def _d(x):
        return (f"{x['image']} {x['inspo_id']}: already used in "
                + "; ".join(f"{e['job_id']} ({e['at']}, {e['state']})" for e in x["earlier"]))
    if srcs and not kept:
        raise Fault("story_source_repeat", f"Refused: all {len(srcs)} sources were used in a Story image job in the last {days} "
                    "days. " + " | ".join(_d(x) for x in dropped) + ". Pick other inspo items (story_inspo_list); a Review Fix "
                    "remake of the same picture is the only exemption. Nothing was sent.", 409)
    msg = []
    if dropped:
        msg.append(f"Dropped {len(dropped)} of {len(srcs)} sources (used in the last {days} days): "
                   + " | ".join(_d(x) for x in dropped) + f". This job has {len(kept)} picture(s), fewer than the {len(srcs)} requested"
                   + (" and fewer than 10" if len(kept) < 10 else "") + "; not padded with repeats.")
    if exempt:
        msg.append("Fix remake exempt from the repeat check (flagged on the job): " + ", ".join(
            f"{x['image']} {x['inspo_id']} (earlier {', '.join(x['earlier'])})" for x in exempt))
    rep["message"] = " ".join(msg)
    if not dropped and not exempt:
        return a, rep
    a2 = dict(a)
    a2["sources"] = [s for _, s in kept]
    # new numbering: image_NN follows the kept order; record which new image numbers are Fix remakes
    fixpos = {x["image"] for x in exempt}
    a2["_fix_exempt"] = [f"image_{i:02d}" for i, (pos, _) in enumerate(kept, 1) if f"image_{pos:02d}" in fixpos]
    a2["_repeat_note"] = rep["message"]
    return a2, rep


def _srg_record(body, rep):
    """After a send: add the job to the ledger and to story_jobs_feed.md (the 2-minute refresh rebuilds both from the queue)."""
    import fcntl
    import os
    import tempfile
    import time as _t
    import datetime as _dt
    try:
        d = _srg_dir()
        now = _t.time()
        ij = body["plan"]["image_job"]
        fx = set(ij.get("fix_remake_images") or [])
        srcs = [{"n": i, "image": f"image_{i:02d}", "inspo_id": s.get("inspo_id"), "handle": (s.get("inspo_id") or "").split(":")[0],
                 "purpose": s.get("purpose") or "regular", "counts": True, "fix_exempt": f"image_{i:02d}" in fx}
                for i, s in enumerate(ij["sources"], 1)]
        at = _dt.datetime.fromtimestamp(now, _dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        job = {"job_id": body["job_id"], "state": "queued", "ts": now, "at": at, "requested_via": body.get("requested_via"),
               "fix_job": bool(fx), "sources": srcs}
        with open(d + "/.story_source_ledger.lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            led = _srg_json("story_source_ledger.json")
            if not isinstance(led, dict) or not isinstance(led.get("jobs"), list):
                return
            led["jobs"] = [j for j in led["jobs"] if j.get("job_id") != job["job_id"]] + [job]
            fd, tmp = tempfile.mkstemp(dir=d, prefix=".story_source_ledger.", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(led, fh, indent=1)
            os.chmod(tmp, 0o644)
            os.replace(tmp, d + "/story_source_ledger.json")
            with open(d + "/story_jobs_feed.md", "a", encoding="utf-8") as fh:
                fh.write(f"\n## {job['job_id']} (queued, {at})\n" + "".join(
                    f"- {s['image']}: {s['handle']} {s['inspo_id']} ({s['purpose']})" + (" [FIX remake, exempt]" if s["fix_exempt"] else "") + "\n"
                    for s in srcs))
    except Exception:  # never fail a send because the record could not be written; the 2-minute refresh rebuilds it
        pass


def _img_job_body(a):
    import datetime as _dt
    import hashlib as _hl
    kind = a["kind"]
    srcs = a["sources"]
    for s in srcs + [x for x in (a.get("outfit_ref"), a.get("background_ref")) if x]:
        if bool(s.get("inspo_id")) == bool(s.get("url")):
            raise Fault("invalid_arguments", "each source / reference needs exactly one of inspo_id or url", 400)
    for s in srcs:
        if s.get("cta_box") and (s["cta_box"]["x"] + s["cta_box"]["w"] > 1.0001 or s["cta_box"]["y"] + s["cta_box"]["h"] > 1.0001):
            raise Fault("invalid_arguments", "cta_box must lie inside the frame (x + w <= 1, y + h <= 1)", 400)
    if kind == "custom_pic" and not (str(a.get("outfit") or "").strip() and str(a.get("background") or "").strip()):
        raise Fault("invalid_arguments", "custom_pic needs outfit and background (what she wears, where she is)", 400)
    model = a.get("model") or "nano-banana-2.1"
    cap = round(len(srcs) * IMG_COST_USD + IMG_COST_USD, 2)
    day = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d")
    tag = _hl.sha256(json.dumps([kind, srcs, a.get("outfit"), a.get("background"), a.get("note"), time.time()],
                                sort_keys=True, default=str).encode()).hexdigest()[:6]
    job_id = a.get("job_id") or f"job-{day}-img-{'swap' if kind == 'direct_swap' else 'custom'}-{tag}"
    n = len(srcs)
    plan = {"evaluation_clock": "actual_publication", "missing_geography": "UNSCORED",
            "evaluation_rules_ref": "v194 Story image job (Story masters; no Test, no scoring)",
            "image_model": model, "budget": {"cap_usd": cap, "per_image_usd": IMG_COST_USD},
            "image_job": {"kind": kind, "model": model, "sources": srcs, "outfit": a.get("outfit"),
                          "background": a.get("background"), "outfit_ref": a.get("outfit_ref"),
                          "background_ref": a.get("background_ref"), "expression": a.get("expression") or "source",
                          "refs": IMG_REFS, "aspect": "9:16", "size": "1080x1920", "version": "v229",
                          **({"fix_remake_images": list(a["_fix_exempt"])} if a.get("_fix_exempt") else {}),
                          "providers": {"order": ["higgsfield", "wavespeed"], "higgsfield_model": IMG_HF[model],
                                        "wavespeed_model": IMG_MODELS[model]}}}
    return {"job_id": job_id, "task_id": a.get("task_id") or IMG_TASK, "human_owner": "Elle", "workstream": "stories",
            "executor": "grok", "fallback": ["claude"], "mode": "autonomous", "account": "stories-shared",
            "cluster": f"Story images · {kind}", "brief_text": _img_brief(job_id, kind, model, srcs, a, cap), "plan": plan,
            "deliverables": [f"image_{i:02d}.jpg" for i in range(1, n + 1)] + ["manifest.json"],
            "app_mcp_tools": list(IMG_APP_TOOLS), "kling_mcp_tools": [],
            "requested_via": str(a.get("requested_via") or "image_job_send")[:200]}


def _img_payload(job_id):
    job = _api("GET", f"/bridge/api/jobs/{_seg(job_id)}")
    ij = ((job.get("payload") or {}).get("plan") or {}).get("image_job")
    if not ij:
        raise Fault("invalid_arguments", "not an image job (no plan.image_job); use bridge_job_status", 400)
    return job, ij


# v280 (storycar-1203, Vincent Dec 3 2026: the Image Producer writes its own prompt, like the Reel Worker). Same two steps as
# reels-expert core/story_image_feed.producer_writes_prompt: drop the brief's '- <kind> prompt (inputs ...' block (its line and the
# indented lines under it), put these lines there, mark plan.image_job.prompt_by = producer. Idempotent.
_PRODUCER_LINES = [
    "- PROMPT: you write it (storycar-1203, Vincent Dec 3 2026: the Image Producer writes its own prompt, like the Reel Worker).",
    "  Per picture, look at the source and her pictures, then save image_prompt.IMG-NN.txt with bridge_grok_write_output",
    "  (skill 'story-image-prompt'). bridge_higgsfield_jobs gives each row's legend lines to start with; the server checks only",
    "  her identity legend, the face/body lock and the no-text line, and renders exactly the text it checked.",
]


def _producer_writes_prompt(body):
    if ((body.get("plan") or {}).get("image_job") or {}).get("prompt_by") == "producer":
        return body
    lines = str(body.get("brief_text") or "").splitlines()
    out, i, put = [], 0, False
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("- ") and " prompt (inputs" in ln:
            i += 1
            while i < len(lines) and lines[i].startswith("  "):
                i += 1
            if not put:
                out += _PRODUCER_LINES
                put = True
            continue
        out.append(ln)
        i += 1
    if not put:
        out += _PRODUCER_LINES
    body = dict(body, brief_text="\n".join(out))
    plan = dict(body.get("plan") or {})
    plan["image_job"] = dict(plan.get("image_job") or {}, prompt_by="producer")
    body["plan"] = plan
    return body


def _img_dispatch(name, a):
    if name == "image_job_send":
        a, _rep = _srg_apply(a)   # [Coder 2026-11-10 storyrepeat] drops sources used in the last 14 days; raises if none pass
        body = _producer_writes_prompt(_img_job_body(a))   # v280: no server prompt
        if a.get("dry_run"):
            return {"dry_run": True, "repeat_check": _rep, "job": body, "next": "nothing was sent; call again without dry_run to send it"}
        out = _api("POST", "/bridge/api/jobs", body)
        _srg_record(body, _rep)
        return {**(out if isinstance(out, dict) else {"result": out}), "job_id": body["job_id"], "executor": "grok",
                "fallback": ["claude"], "cap_usd": body["plan"]["budget"]["cap_usd"], "images": len(a["sources"]),
                "repeat_check": _rep,
                "next": "the Image Producer claims it (card 'Image job ready' / bridge_grok_queue) within 10 min, else Claude "
                        "takes it over; follow it with image_job_status"}
    if name == "image_job_status":
        job, ij = _img_payload(a["job_id"])
        st = _status(a["job_id"])
        return {**st, "kind": ij.get("kind"), "model": ij.get("model"), "images": len(ij.get("sources") or []),
                "cap_usd": ((job.get("payload") or {}).get("plan") or {}).get("budget", {}).get("cap_usd"),
                "updated_at": job.get("updated_at")}
    if name == "image_job_result":
        job, ij = _img_payload(a["job_id"])
        arts = _api("GET", f"/bridge/api/jobs/{_seg(a['job_id'])}/artifacts") or []
        manifest = None
        if any(x.get("name") == "manifest.json" for x in arts):
            try:
                manifest = json.loads(_api("GET", f"/bridge/api/jobs/{_seg(a['job_id'])}/artifacts/manifest.json", raw=True))
            except (ValueError, Fault):
                manifest = None
        base = f"{PUBLIC}/bridge/jobs/{a['job_id']}/files/"
        imgs = [{"file": x["name"], "size": x["size"], "url": base + x["name"]} for x in arts
                if x["name"].lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
        prov = {}
        for x in (manifest or {}).get("images") or []:   # v229: which provider made each image (fallbacks named)
            if isinstance(x, dict):
                k = str(x.get("provider") or "unrecorded") + (" (fallback)" if x.get("fallback_from") else "")
                prov[k] = prov.get(k, 0) + 1
        return {"job_id": a["job_id"], "state": job["state"], "kind": ij.get("kind"), "images": imgs, "manifest": manifest,
                "providers": prov,
                "files": [x["name"] for x in arts], "watch_url": f"{PUBLIC}/bridge/jobs/{a['job_id']}",
                "story_masters": ("completed: the server adds every QA-passed image to the Story masters within 2 minutes "
                                  "(story_runway_status masters.from_image_jobs); per-account copies and the schedule follow "
                                  "the Stories pipeline (held while the Stories hold is on)") if job["state"] == "completed"
                                 else "not completed yet"}
    raise Fault("unknown_tool", "Unsupported image job operation", 404)


IMAGE_TOOL_DEFS = [
    {"name": "image_job_send", "read_only": False,
     "description": "Image Producer (v194): send one bridge image job that makes Story images of Scarlett. kind direct_swap = "
                    "Scarlett replaces the person in each source picture and everything else is kept (scene, pose, outfit); "
                    "custom_pic = each source's pose and framing kept, with a new outfit and background (pass outfit and "
                    "background, optional outfit_ref / background_ref), her face consistent. Sources (1-10) are Story "
                    "inspiration items (inspo_id from story_inspo_list) or https URLs, each with purpose cta / highlight / "
                    "regular and, for CTA, the empty cta_box from its label. Model nano-banana-2.1 (default) or gpt-image-2.5. "
                    "v229 (Vincent 2026-10-29 06:52 ICT): made on Higgsfield FIRST (the Image Producer's user-Higgsfield "
                    "connector, bridge_higgsfield_jobs step=story_image rows; Higgsfield ids nano_banana_2_1 / gpt_image_2_5), "
                    "WaveSpeed through the hole.fm app MCP (generation_paid_*, the server's key) only as the recorded fallback "
                    "when Higgsfield fails (credits, auth, an error or a timeout); Scarlett's reference face set comes from Brand "
                    "Core. Cost US$0.20 planned per image (WaveSpeed fallback; Higgsfield uses plan credits); the job cap is images x 0.20 + 0.20 (max US$2.20), inside the shared "
                    "8 jobs / US$50 a day caps (a refused job says which cap). Executor Grok (claim it with bridge_grok_claim, "
                    "skill grok-image-producer); Claude takes the same job over if it is not claimed in 10 minutes. Nothing is "
                    "posted: finished QA-passed images become Story masters on the server. dry_run true = build and return the "
                    "job without sending it. While Vincent's Stories hold is on, send image jobs only when Vincent or the Chief "
                    "asks for them.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["kind", "sources"], "properties": {
         "kind": {"enum": ["direct_swap", "custom_pic"]},
         "sources": {"type": "array", "minItems": 1, "maxItems": IMG_MAX, "items": _SRC},
         "model": {"enum": ["nano-banana-2.1", "gpt-image-2.5"], "default": "nano-banana-2.1"},
         "outfit": {"type": "string", "maxLength": 400, "description": "custom_pic: what she wears (garment, colour, fabric)"},
         "background": {"type": "string", "maxLength": 400, "description": "custom_pic: where she is (place, light)"},
         "outfit_ref": _REF, "background_ref": _REF,
         "expression": {"enum": ["neutral", "source"], "default": "source",
                        "description": "copy the source's facial expression (default, Elle 2026-11-05) or force a neutral face"},
         "note": {"type": "string", "maxLength": 600},
         "job_id": {"type": "string", "pattern": r"^job-[0-9]{8}-img-[a-z0-9-]{3,40}$"},
         "task_id": {"type": "string", "maxLength": 120, "description": "HoleOS task (default: the Stories task)"},
         "requested_via": {"type": "string", "maxLength": 200},
         "dry_run": {"type": "boolean"}}}},
    {"name": "image_job_status", "read_only": True,
     "description": "Image Producer (v194): state of one image job (queued, claimed, running, completed, failed, blocked, "
                    "cancelled), who works it (grok, or claude after the 10-minute takeover), kind, images, cap, summary or "
                    "reason, and the watch_url.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id"], "properties": {"job_id": _JOB}}},
    {"name": "image_job_result", "read_only": True,
     "description": "Image Producer (v194): the files of one image job: images with dashboard links, the parsed manifest.json "
                    "(per image: source, purpose, cta_box, qa pass/fail, model, cost, provider higgsfield / wavespeed and any "
                    "Higgsfield failure behind a fallback), providers (count per provider) and whether the images went to the "
                    "Story masters (automatic within 2 minutes of completion; see story_runway_status).",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["job_id"], "properties": {"job_id": _JOB}}},
]
for _t in IMAGE_TOOL_DEFS:
    TOOLS.append({k: v for k, v in _t.items() if k != "read_only"})
    if _t["read_only"]:
        _GROK_RO.add(_t["name"])
IMAGE_NAMES = frozenset(t["name"] for t in IMAGE_TOOL_DEFS)

NAMES = frozenset(t["name"] for t in TOOLS)
READ_ONLY = frozenset(_GROK_RO) | frozenset({"bridge_list_pcs", "bridge_playbook", "bridge_live_summary", "bridge_weekly_report", "bridge_list_gates", "bridge_reel_handoffs", "bridge_job_status", "bridge_events", "bridge_list_files", "bridge_read_file"})
ALLOWED = {("Vincent", "owner"), ("Eleanor", "member")}


def _seg(value):
    if not isinstance(value, str) or not value or len(value) > 200:
        raise Fault("invalid_arguments", "Identifiers must be non-empty strings", 400)
    return urllib.parse.quote(value, safe="")      # one path segment; no traversal


def _api(method, path, body=None, raw=False, timeout=8):
    try:
        with open(TOKEN_FILE, encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError:
        raise Fault("bridge_unavailable", "The dot-bridge credential is not readable by the connector", 503) from None
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(MAX_TEXT + 1 if raw else 4_000_000)
            return data if raw else json.loads(data or b"null")
    except urllib.error.HTTPError as error:
        raise Fault("bridge_rejected", f"{error.code}: {error.read(600).decode(errors='replace')[:500]}", 409 if error.code < 500 else 503) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise Fault("bridge_unavailable", "The dot-bridge service did not answer", 503) from None


def _status(job_id):
    job = _api("GET", f"/bridge/api/jobs/{_seg(job_id)}")
    result = job.get("result") or {}
    out = {"job_id": job_id, "state": job["state"], "target_pc": job["target_pc"], "owner": job["owner"],
           "attempts": job["attempts"], "cancel_requested": bool(job["cancel_requested"]),
           "executor": (job.get("payload") or {}).get("executor") or "claude",
           "watch_url": f"{PUBLIC}/bridge/jobs/{job_id}"}
    if job["state"] == "completed":
        out.update(summary=result.get("summary"), task_id=result.get("task_id"), test_id=result.get("test_id"),
                   files=[f["name"] for f in result.get("files", [])],
                   instruction_versions={"files": len(result.get("instruction_versions", {}).get("files", [])),
                                         "methodology": result.get("instruction_versions", {}).get("methodology", {}).get("iterative", {}).get("revision_id")})
    elif result:
        out.update(reason=result.get("reason"), details=result.get("details"))
    return out


def _dispatch(name, a):
    if name in IMAGE_NAMES:                          # v194 image jobs
        return _img_dispatch(name, a)
    if name == "bridge_grok_queue":
        return _api("GET", "/bridge/api/grok/queue")
    if name == "bridge_higgsfield_jobs":             # v216b
        q = "&".join(f"{k}={_seg(str(a[k]).lower() if isinstance(a[k], bool) else str(a[k]))}"
                     for k in ("job_id", "ec_id", "include_recent") if a.get(k) not in (None, ""))
        return _api("GET", "/bridge/api/grok/higgsfield/jobs" + ("?" + q if q else ""), timeout=20)
    if name in _GROK_ACTIONS:
        body = {k: v for k, v in a.items() if k != "job_id"}
        return _api("POST", f"/bridge/api/grok/{_seg(a['job_id'])}/{_GROK_ACTIONS[name]}", body, timeout=40)
    if name == "bridge_list_pcs":
        return _api("GET", "/bridge/api/pcs")
    if name == "bridge_playbook":
        return _api("GET", "/bridge/api/playbook")
    if name == "bridge_draft_job":
        if str(a.get("workstream") or "") == "stories":   # v166: Vincent 2026-10-25 "Don't make the Stories for now."
            _hold = {}
            for _hp in ("/home/admin/reels-expert/state/stories_hold.json", "/opt/hole-mcp/marketing-native/state/stories_hold.json"):
                try:
                    _hold = json.loads(open(_hp, encoding="utf-8").read())
                    break
                except (OSError, ValueError):
                    continue
            if isinstance(_hold, dict) and _hold.get("on"):
                raise Fault("stories_on_hold", "Stories are on hold (" + str(_hold.get("by") or "Vincent") + " "
                            + str(_hold.get("since") or "") + ": \"" + str(_hold.get("words") or "") + "\"). No Stories job "
                            "is drafted or sent until Vincent lifts the hold.", 409)
        return _api("POST", "/bridge/api/jobs", a)
    if name == "bridge_job_status":
        return _status(a["job_id"])
    if name == "bridge_live_summary":
        return _api("GET", "/bridge/api/live")
    if name == "bridge_message_job":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/message", {"text": a["text"], "by": a["by"]})
    if name == "bridge_weekly_report":
        weeks = a.get("weeks_ago", 1)
        if not isinstance(weeks, int) or isinstance(weeks, bool) or not 0 <= weeks <= 52:
            raise Fault("invalid_arguments", "weeks_ago is a whole number from 0 to 52", 400)
        return _api("GET", f"/bridge/api/report?weeks_ago={weeks}")
    if name == "bridge_list_gates":
        return _api("GET", f"/bridge/api/jobs/{_seg(a['job_id'])}/gates")
    if name == "bridge_loops_status":  # v226: the bridge reads Marketing /api/loop-status (~9 s); 8 s gave "did not answer"
        return _api("GET", "/bridge/api/loops", timeout=22)
    if name == "bridge_creative_scorecard":
        q = "&".join(f"{k}={_seg(str(a[k]))}" for k in ("account", "days") if a.get(k))
        return _api("GET", "/bridge/api/creative" + ("?" + q if q else ""))
    if name == "bridge_engine_scorecard":
        q = "&".join(f"{k}={_seg(str(a[k]))}" for k in ("gate", "account", "days") if a.get(k))
        return _api("GET", "/bridge/api/scorecard" + ("?" + q if q else ""))
    if name == "bridge_failure_lessons":
        q = "&".join(f"{k}={_seg(a[k])}" for k in ("gate", "engine", "account", "error_kind") if a.get(k))
        return _api("GET", "/bridge/api/lessons" + ("?" + q if q else ""))
    if name == "bridge_gate_switch":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/gate_switch",
                    {"gate": a["gate"], "applies": a["applies"], "reason": a.get("reason", ""), "by": "dot"})
    if name == "bridge_gate_decision":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/gate", {k: a.get(k, "") for k in ("ec_id", "gate", "decision", "note")})
    if name == "bridge_reel_handoffs":
        return _api("GET", f"/bridge/api/handoffs?status={_seg(a.get('status', 'pending'))}")
    if name == "bridge_update_handoff":
        if not a.get("job_id"):
            # v162: find the hand-off by its reel value (unique) when job_id is not given
            rows = (_api("GET", "/bridge/api/handoffs?status=all") or {}).get("handoffs") or []
            jobs = sorted({r.get("job_id") for r in rows if r.get("reel") == a["reel"] and r.get("job_id")})
            if len(jobs) != 1:
                raise Fault("invalid_arguments", "No single hand-off has this reel value; pass job_id from bridge_reel_handoffs"
                            if jobs else "No hand-off has this reel value (see bridge_reel_handoffs status=all)", 400)
            a = {**a, "job_id": jobs[0]}
        return _api("POST", f"/bridge/api/handoffs/{_seg(a['job_id'])}/{_seg(a['reel'])}",
                    {"status": a["status"], "by": "dot", **{k: a[k] for k in ("revision", "post_url", "request_id", "note") if a.get(k)}})
    if name in ("bridge_report_ec", "bridge_report_stage"):
        body = {k: v for k, v in a.items() if k != "job_id"}
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/{'ec' if name == 'bridge_report_ec' else 'stage'}", body)
    if name == "bridge_wait_for_approval":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/wait", {"summary": a["summary"]})
    if name == "bridge_inbox":
        # Not read-only: the bridge hands each inbox item out once.
        return _api("GET", "/bridge/api/inbox")
    if name == "bridge_finish_own_job":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/finish",
                    {"state": a["state"], "summary": a["summary"], "files": a.get("files") or []})
    if name == "bridge_events":
        return _api("GET", f"/bridge/api/events?after={int(a.get('after', 0))}")
    if name == "bridge_list_files":
        return _api("GET", f"/bridge/api/jobs/{_seg(a['job_id'])}/artifacts")
    if name == "bridge_read_file":
        data = _api("GET", f"/bridge/api/jobs/{_seg(a['job_id'])}/artifacts/{_seg(a['name'])}", raw=True)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return {"error": "binary file; open it from the job's files instead"}
        return {"name": a["name"], "truncated": len(text) > MAX_TEXT, "text": text[:MAX_TEXT]}
    if name == "bridge_archive_job":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/archive", {"by": a["by"]})
    if name == "bridge_cancel_job":
        return _api("POST", f"/bridge/api/jobs/{_seg(a['job_id'])}/cancel", {"by": a["by"]})
    raise Fault("unknown_tool", "Unsupported bridge operation", 404)


def _wrap(data):
    # The catalog's output contract is an object; lists are wrapped, objects pass through unchanged.
    return data if isinstance(data, dict) else {"items": data}


def handler(name):
    def run(p, a):
        if p.tenant != "main" or (p.owner, p.role) not in ALLOWED:
            raise Fault("forbidden", "Only the agency owner and Eleanor may use the dot-bridge tools", 403)
        outcome = "ok"
        try:
            return _wrap(_dispatch(name, a))
        except Fault as exc:
            outcome = exc.code
            raise
        finally:
            print(json.dumps({"bridge_tool_call": {"tool": name, "job_id": a.get("job_id"), "principal": p.subject, "owner": p.owner,
                  "outcome": outcome, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}), file=sys.stderr, flush=True)
    return run


def supported(backend, name, p):
    return (backend.config.get("enable_bridge_tools") is True and name in NAMES and p.tenant == "main"
            and (p.owner, p.role) in ALLOWED and SCOPE in p.scopes)


def install(catalog):
    if catalog.backend.config.get("enable_bridge_tools") is not True:
        return 0
    for t in TOOLS:
        if t["name"] in catalog.tools:
            raise ValueError("A bridge tool collides with the current catalog")
        # Registered directly so the description stays exactly as in dot_bridge_mcp.py.
        catalog.tools[t["name"]] = Tool(t["name"], t["description"], t["inputSchema"], SCOPE, handler(t["name"]),
                                        t["name"] in READ_ONLY, t["name"] in ("bridge_cancel_job", "bridge_archive_job"), False)
    return len(TOOLS)
