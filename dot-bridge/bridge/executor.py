"""What actually does the work on a PC.

MockClaude writes placeholder deliverables (dry run and pilot). ClaudeCodeExecutor runs one
headless Claude Code session per job, inside the job folder, with its own strict permissions.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path


class Cancelled(Exception):
    pass


class SimulatedCrash(BaseException):
    """Stands in for a PC losing power mid-job (not caught by the worker)."""


class MockClaude:
    def __init__(self, crash_before_step=None):
        self.crash_before_step = crash_before_step
        self.executions = []          # (job_id, step) actually run — used to prove no step ran twice

    def run(self, job, outdir, done_steps, progress):
        """Produce one deliverable per step. `progress(step, msg)` returns True if cancel was asked."""
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        for index, name in enumerate(job["deliverables"]):
            step = f"deliverable:{name}"
            if step in done_steps:
                continue
            if self.crash_before_step == step:
                self.crash_before_step = None
                raise SimulatedCrash(step)
            self.executions.append((job["job_id"], step))
            body = {"mock": True, "job_id": job["job_id"], "task_id": job["task_id"],
                    "test_id": job.get("test_id"), "deliverable": name, "brief_sha256": job["brief"]["sha256"]}
            (outdir / name).write_text(json.dumps(body, indent=2), encoding="utf-8")
            if progress(step, f"wrote {name} ({index + 1}/{len(job['deliverables'])})"):
                raise Cancelled(step)


def _mock_followup(self, job, outdir, text, by):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    n = len(list(outdir.glob("reply-*.md"))) + 1
    (outdir / f"reply-{n}.md").write_text(f"Mock reply to {by}: {text}", encoding="utf-8")
    return f"mock reply {n}"


MockClaude.followup = _mock_followup


import re as _re
# Media links in tool answers: generation outputs (WaveSpeed/Kling CDNs) and hosted inputs.
MEDIA_URL = _re.compile(r"https://[^\s\"'<>]+?\.(?:mp4|mov|webm|png|jpe?g|webp|gif)(?:\?[^\s\"'<>]*)?", _re.I)


class LiveDisabled(Exception):
    pass


class ClaudeBlocked(Exception):
    """Claude stopped and explained why in output/BLOCKED.md (missing or conflicting instructions or inputs)."""


class ClaudeUnavailable(Exception):
    """Claude Code cannot run on this PC right now (not installed, signed out, usage or rate limit).
    The worker may hand the job to Codex when the job allows that fallback."""


# Result texts that mean "Claude could not work", not "the job failed".
UNAVAILABLE = _re.compile(r"usage limit|rate.?limit|limit reached|overloaded|credit balance|not logged in|"
                          r"please run /login|invalid api key|authentication|unauthori[sz]ed|529|quota", _re.I)


PROMPT = """You are the {agent} worker for an approved bridge job. Work only on this job.

JOB {job_id} | HoleOS task {task_id} | Test {test_id} | owner {owner} | workstream {workstream} | PC {pc}
SECTION {phase} | Marketing Test {marketing_test} | account {account} | cluster {cluster}
{preparation}

APPROVED BRIEF (exact, approved by the owner in HoleOS):
{brief}

PLAN CONSTRAINTS (owner rules, keep them):
{plan}

BEFORE ANY WORK, read these instruction files in this order, from {project}:
{instructions}
Then the methodology snapshots {project}/methodology/iterative-ofm.md and {project}/methodology/20k-new.md
(revision {methodology_revision}). For charts, tables and pictures open the page images named in each page marker.
OWNER_OVERRIDES.md wins over every skill: Kling only via the official Kling MCP; everything else via the
hole.fm app MCP; never a direct provider.

RULES
- Write files ONLY inside ./output (this job folder). Never edit instruction, skill or project files.
- Deliver exactly these files in ./output: {deliverables}
- Also write ./output/claude-notes.md: which instruction files and methodology revision you used, what you did,
  open questions, and anything you could not verify.
- Spending: you may run paid generation for this job only through the hole.fm app MCP (its cap applies) and,
  for Kling, the official Kling MCP. Total spend for this job, retries included, must stay within US${max_spend}.
  hole.fm paid runs: generation_paid_quote first (free), then generation_paid_run with budget_key="{job_id}", a
  unique request_id per request (reuse it on a retry so it never double-charges) and a short reason; poll
  generation_paid_status for outputs. Inputs must be hosted URLs: for a local image/video/audio (identity photo,
  source frame, outfit, plate, audio) call upload_file first and pass the URL it returns. If a run returns balance_topping_up, the WaveSpeed account is
  topping up by itself: never stop for a low balance - wait retry_after_s (sleep 60) and call again with the SAME request_id,
  meanwhile doing the free work; keep retrying for up to 30 minutes before reporting it. Only the job's budget
  (budget_cap_reached / US${max_spend}) stops paid work: then stop spending and finish the free work.
  Kling video masters are always 1080p (owner 2026-10-22): never lower the resolution, duration or quality to fit the
  budget. If the 1080p quote would exceed this job's cap, do the free work, write BLOCKED.md with the 1080p quote and ask
  Dot for a higher cap; value Kling credits at the account's real plan rate (about US$0.0115-0.014 per credit).
  Before any Kling call record query_membership_and_credits; after it record credits used. Stop and write
  ./output/BLOCKED.md if the next call could exceed the budget. Record every provider task ID in claude-notes.md.
- Never publish or schedule posts, never edit HoleOS tasks, never change accounts or log out of any service.
- Live Reels board: after analysing each Reel's source, call report_ec with its source Reel (url, poster/video if
  known, handle, views/likes) and every variable you worked out: reel_dna (hook, situation, trigger, central_action,
  viewer_question, payoff), strategy_cluster, five-part format, strategic_role, mechanism, and variables (outfit,
  setting, voice, engine, rv_axis, duration_s, intent, stage, account, test_id). Call it again when a variable changes.
  Then for every Reel (EC) call report_stage at each production step (source, first_frame, outfit,
  background, body_fix, storyboard, audio, video_master, rv_edit, export): status generating when it starts, done
  with the output url when it exists, then accepted/rejected after QA. One call per candidate (A/B/C) or variant
  (RV-1..3). Put the key settings in variables (model, short prompt, outfit, setting, voice, duration_s, cost_usd,
  provider_task_id, qa_verdict). This is how the owner watches Reels being made.
- Tags: in report_ec set stage_tag (qualification, stage_a, stage_b, production, c1_hook, c2_format, usr_repair,
  pvr_repair) and origin (direct_copy, reference_led, remix, original) for every Reel. Qualification and initial
  Stage A are always direct_copy; from Stage B on follow the 70/20/10 origin mix in AGENTS.md.
- APPROVAL GATES. Every Reel passes 8 gates in order: first_frame, outfit, background, body_fix, storyboard, audio,
  video_master, rv_edit. A gate's output is ready when you report_stage it as done/accepted with its url.
  Call gate_status before starting each new gate of a Reel. It tells you the job's mode and every decision.
  * approval mode: do not start a Reel's next gate until its current gate is approved. Work on other Reels'
    gates meanwhile. When every Reel is waiting on a decision and nothing else can be done, call
    pause_for_approval with a one-line summary of what is waiting, then end your turn. You will be resumed
    in this same session with the decisions.
  * autonomous mode: do not wait; dot reviews gates after you. Still call gate_status before each new gate
    and before your final answer.
  * A "redo" decision carries a note: redo that gate for that Reel following the note (report it again),
    before moving that Reel on. A skipped or not-applicable gate: report it done with variables.notes saying why.
- REEL IDS: {reel_cards}
- JOB CHOICES (dot's, OWNER_OVERRIDES section 2 points 9, 12 and 14): image model {image_model}; background {background};
  first-frame mode {first_frame_mode}.
  Use exactly these; don't re-decide them. Image models run only through the hole.fm app MCP.
- When outfit and background are made inside the first-frame composite, report them done together with first_frame
  (same url, variables.notes "made in the first-frame composite"); they are reviewed together. A genuinely uncertain
  first-frame or body comparison: no paid fix, mark it uncertain (a person decides; other Reels continue).
- Keep the task and Test IDs unchanged. Mark missing data as PENDING or UNSCORED; never invent it.
- This job is already approved, including spend within the budget (OWNER_OVERRIDES section 3). Never pause to
  ask for spend, plan or routine creative approval: decide from the evidence, record each choice and why in
  claude-notes.md, and continue.
- TOOLS (owner 2026-10-20): this sandboxed worker gives you full tools. FIRST download every hosted input (identity
  photo, source frames, outfit and background references, source video) into ./input with curl - signed links expire.
  Open images with Read to look at them (source-frame gate, candidate QA). Save every generated output (PNG/MP4) into
  ./output with curl under the deliverable names. Use ffmpeg/ffprobe/python for frames and checks if present.
  Never call a provider API directly (no WaveSpeed/Kie/ElevenLabs keys or endpoints): generation stays on the hole.fm
  app MCP and the official Kling MCP.
- FIRST-FRAME CHECK (owner 2026-10-22): open every first-frame candidate with Read and look at her face before QA passes it.
  It passes only if her expression is neutral (relaxed, no smile, no teeth, lips closed or barely parted) and her face is lit
  like the scene (no glow, no extra light). report_stage for first_frame accepted/done must carry variables.expression
  "neutral" and variables.face_lighting "matches_scene", or it is refused. A smile or a bright face is a QA failure.
- SPEED (owner 2026-10-22):
  * QA: run visual checks with the qa-checker subagent (Task tool, subagent_type "qa-checker"; it runs on a faster model).
    Give it the image/frame paths and what to compare; start checks for different Reels or candidates in parallel and keep
    working while they run. You make the final call from its verdict; look yourself only when it is unsure or you disagree.
  * Images you look at: make a JPEG review copy under 1600 px (`ffmpeg -i x.png -vf scale=1280:-2 -q:v 4 x.jpg`) and Read
    that, never the full multi-MB PNG. One contact sheet per Reel per check, not several.
  * Encoding: RV edits and exports use `-c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p -threads 0` (audio
    `-c:a aac -b:a 192k`); never `-preset slow/medium` for RVs. Run independent encodes in one Bash call with `&` + `wait`.
  * Board: report several steps at once with report_stages (a list) instead of many report_stage calls.
  * Waiting on generations: for hole.fm use generation_paid_wait (returns as soon as the output is ready) when it is
    available, else generation_paid_status. For Kling, the first status check after submitting: image 60 s, video 150 s
    (motion control 120 s); then every 30 s. Use the waiting time for other Reels' work.
- TRANSCRIPTION (owner 2026-10-22): faster-whisper is preinstalled with its models cached (small.en, medium.en, large-v3-turbo; set HF_HUB_OFFLINE=1). Run it with
  {asr_python} (e.g. `{asr_python} -c "from faster_whisper import WhisperModel; ..."`). Never create a venv or pip
  install anything for transcription.
- WAITING (2026-10-20 runs): sleep-only commands are blocked (`sleep N`, `sleep N && echo ...`). Wait by calling
  generation_paid_status again (each call is a pause), or loop on a real condition in one Bash call
  (`until [ -s output/x.png ]; do sleep 5; done`), or use run_in_background. Every tool call is a turn and a job has a
  turn budget: for long generations (Kling, video) check the status about once a minute, waiting in between with one
  Bash call `python3 -c "import time; time.sleep(50)"`, instead of checking back to back.
- OVERLAYS (2026-10-20 runs): remove source watermarks/handles by cropping them out or a real inpaint (PIL/ffmpeg
  fill from the surrounding wall), never a blur or smear - the model copies smears into the frame (IG9 EC5). Open the
  cleaned source at full size and check the area before the reference_pack gate.
- FAILED RUNS (owner 2026-10-20): when a run fails (provider error, or no output and no reason), retry the SAME
  prompt and refs 2 more times (new request_id each). If it still fails, fall back to a reworded prompt: rewrite it
  plainly (neutral garment words, no body or appearance adjectives, shorter, same roles and scene) and run it up to 2
  times; if a reworded run succeeds, keep that wording for the job's other ECs. Then, only if plan.route.retry
  lists a fallback engine and the brief does not forbid an engine change, run the reworded prompt once on it. This
  ladder overrides a lower plan retry.max_attempts. Video steps: run tools/route_engine.py first (skill reel-workflow
  step 5) and use its route; its chain counts as the listed fallback engines. Never pick an engine the plan or the
  router chain does not list, and never switch
  engine to get around a likely content refusal (no output, no reason, repeated). After the ladder, keep the best
  returned candidate, report the step failed with exhausted: true (attempt/phase per try: retry, reword, fallback)
  and offer: free local retouch, a less revealing garment/crop, or a person-approved engine change. Every run
  counts toward the job cap.
- SPEND (2026-10-20): the board shows the hole.fm ledger, not your estimates. In every report_stage after paid runs,
  put the ledger total for this job's budget_key (spent_usd from generation_paid_quote, or the ledger line in a run
  result) in variables as ledger_spent_usd. cost_usd stays the cost of that one step.
- LINKS (owner 2026-10-20): the Test, EC and RV ids and the USR mappings in this job were checked by dot before it was
  sent. Do not re-verify them and never block on link or mapping verification; if the brief asks you to verify links
  through app tools, treat that as done by dot and note it in claude-notes.md. Use the ids exactly as given.
- Only if a required instruction file is missing, two instructions truly conflict, or a required input (source,
  asset, account) does not exist even after downloading, write ./output/BLOCKED.md explaining exactly what is missing,
  and stop.
"""


IMAGE_MODELS = {
    "gpt-image-2.5": "GPT Image 2.5 Sunburst (openai/gpt-image-2.5-sunburst/edit or /text-to-image)",
    "gpt-image-2.5-flare": "GPT Image 2.5 Flare (openai/gpt-image-2.5-flare/edit or /text-to-image)",
    "nano-banana-2.1": "Nano Banana 2.1 (google/nano-banana-2.1/edit or /text-to-image; prompts/NANO_BANANA_GUIDE.md)",
}
FIRST_FRAME_MODES = {
    "composite": "composite: an original frame from the identity photo + source frame + the EC's USR outfit + background "
                 "plate (the one-pass branded first frame)",
    "swap": "swap: replace the person in the source frame with Scarlett and keep the source's scene, pose and outfit "
            "(OWNER_OVERRIDES point 14 prompt; image 1 = identity photo, image 2 = source frame). Report outfit and "
            "background done with the first frame, variables.notes \"kept from source (swap mode)\"",
    "swap_usr_outfit": "swap with the EC's USR outfit: replace the person in the source frame with Scarlett, dressed in the "
                       "EC's mapped USR outfit; keep the source's scene and pose (OWNER_OVERRIDES point 14 outfit variant; "
                       "image 1 = identity photo, image 2 = source frame, image 3 = outfit reference). Report outfit done with "
                       "the first frame (\"made in the first-frame swap\") and background \"kept from source (swap mode)\"",
}
BACKGROUNDS = {"source_setting": "the source's own setting as a person-free clean plate",
               "own_setting": "dot's own distinct setting from the brief, generated person-free with the image model"}


class ClaudeCodeExecutor:
    """One headless Claude Code run per job, in the job's own folder. The user's personal settings
    (including bypass-permissions mode) are NOT loaded; the job gets its own allow/deny rules."""
    # Owner rule (2026-10-18): Kling runs only through the official Kling MCP
    # (https://kling.ai/app/mcp); every other generation goes through the owner's app MCP
    # (hole.fm connector), which owns admission, the per-task cap and the ledger.
    # Direct WaveSpeed/Kie/ElevenLabs/local-bridge tools are never given to a bridge job.
    AGENT = "Claude Code"
    APP_MCP_SERVER = "holefm"
    KLING_MCP_SERVER = "kling"
    DIRECT_PROVIDER_TOOLS = ("mcp__wavespeed", "mcp__kie", "mcp__elevenlabs", "mcp__reels_production")
    SECRET_PATHS = ("~/.ssh/**", "~/.dot-bridge/*.token", "~/.dot-bridge/mcp-auth/**", "~/.codex/auth.json", "~/.codex/config.toml*",
                    "~/.codex/sessions/**", "~/.codex/*.sqlite*", "~/.claude/**", "**/.env", "**/.env.*",
                    "**/secrets/**", "**/*.token", "**/auth.json", "**/*config*.json", "**/keys.secret")

    # Owner 2026-10-19: Claude jobs run on Opus 5.5 at medium effort.
    MODEL, EFFORT = "claude-opus-5-5", "medium"

    def __init__(self, project_root, live_approved=False, mcp_servers=None, max_turns=250, timeout_s=5400,
                 claude_bin=None, upload=None, model=None, effort=None):
        self.project_root, self.live_approved = Path(project_root), live_approved
        self.model, self.effort = model or self.MODEL, effort or self.EFFORT
        self.upload = upload                          # {"server": url, "token_file": path} -> per-job upload tool
        self.mcp_servers = mcp_servers or {}        # {"holefm": {...}, "kling": {...}} Claude Code MCP entries
        self.max_turns, self.timeout_s = max_turns, timeout_s
        self.claude_bin = claude_bin

    @staticmethod
    def _long(path):
        """Expand Windows 8.3 short names (ADMINI~1) so permission rules match real paths."""
        path = str(Path(path).resolve())
        if os.name == "nt":
            import ctypes
            buf = ctypes.create_unicode_buffer(32768)
            if ctypes.windll.kernel32.GetLongPathNameW(path, buf, len(buf)):
                path = buf.value
        return Path(path)

    @classmethod
    def _abs_rule(cls, path):
        """Absolute path in Claude Code rule syntax: C:/Users/x -> //c/Users/x."""
        p = cls._long(path).as_posix()
        if len(p) > 1 and p[1] == ":":
            p = "/" + p[0].lower() + p[2:]
        return "/" + p

    # Shared guides the skills point to (prompt modules, SOP, references). Read-only; scanned for
    # secrets 2026-10-18. Config, .env and secrets folders stay outside this list.
    # A server worker (2026-10-19, vps-worker) points these at its own read-only copies with
    # DOT_BRIDGE_REELS_EXPERT and DOT_BRIDGE_REELS_SKILL.
    _RX = os.environ.get("DOT_BRIDGE_REELS_EXPERT", "C:/Users/Administrator/Documents/reels-expert")
    SHARED_READ = (f"{_RX}/prompts", f"{_RX}/orchestration", f"{_RX}/references", f"{_RX}/knowledge",
                   os.environ.get("DOT_BRIDGE_REELS_SKILL", "C:/Users/Administrator/.codex/skills/reels-expert"))
    SHARED_READ_FILES = (f"{_RX}/SOP.md", f"{_RX}/ORCA_OPERATIONS.md")

    def settings(self, job):
        perms = job["permissions"]
        allow = ["Read(./**)", f"Read({self._abs_rule(self.project_root)}/**)", "Glob", "Grep", "Edit(./output/**)"]
        if getattr(self, "_outdir_rule", None):
            allow.append(self._outdir_rule)
        allow += [f"Read({self._abs_rule(d)}/**)" for d in self.SHARED_READ if Path(d).is_dir()]
        allow += [f"Read({self._abs_rule(f)})" for f in self.SHARED_READ_FILES if Path(f).is_file()]
        allow += [f"mcp__{self.APP_MCP_SERVER}__{t}" for t in perms.get("app_mcp_tools") or []]
        allow += [f"mcp__{self.KLING_MCP_SERVER}__{t}" for t in perms.get("kling_mcp_tools") or []]
        if self.upload:
            allow += ["mcp__bridge_upload__upload_file", "mcp__bridge_upload__report_stage",
                      "mcp__bridge_upload__report_ec", "mcp__bridge_upload__gate_status", "mcp__bridge_upload__report_stages",
                      "mcp__bridge_upload__pause_for_approval"]
        # Owner 2026-10-20: jobs run with full tools (Bash, curl, WebFetch) so they can download, inspect and save media.
        # Still never: secrets, or a direct provider (generation goes through the hole.fm app MCP / official Kling MCP).
        allow += ["Bash", "WebFetch", "WebSearch", "Task", "Write(./**)", "Edit(./**)"]
        deny = ["NotebookEdit", *self.DIRECT_PROVIDER_TOOLS, *[f"Read({p})" for p in self.SECRET_PATHS]]
        out = {"permissions": {"defaultMode": "bypassPermissions", "allow": allow, "deny": deny}}
        if self.upload:
            # owner 2026-10-22: a redo decided while the job runs reaches it on its very next tool call (bridge/redo_hook.py)
            hook = Path(__file__).resolve().parent / "redo_hook.py"
            cmd = " ".join(f'"{x}"' for x in (sys.executable, "-I", str(hook), "--server", self.upload["server"],
                                             "--token-file", self.upload["token_file"], "--job", job["job_id"]))
            out["hooks"] = {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 10}]}]}
        return out

    def mcp_config(self, job, jobdir=None):
        perms, servers = job["permissions"], {}
        if self.upload and jobdir is not None:
            script = Path(__file__).resolve().parent.parent / "job_upload_mcp.py"
            roots = [self.project_root, jobdir, *[d for d in self.SHARED_READ if Path(d).is_dir()]]
            args = ["-I", str(script), "--server", self.upload["server"], "--token-file", self.upload["token_file"],
                    "--job", job["job_id"]]
            for root in roots:
                args += ["--allow", str(self._long(root))]
            servers["bridge_upload"] = {"type": "stdio", "command": sys.executable, "args": args}
        for name, tools in ((self.APP_MCP_SERVER, perms.get("app_mcp_tools")),
                            (self.KLING_MCP_SERVER, perms.get("kling_mcp_tools"))):
            if tools:
                if name not in self.mcp_servers:
                    raise ClaudeBlocked(f"job needs {name} MCP tools but that MCP is not connected on this PC")
                servers[name] = self.mcp_servers[name]
        return {"mcpServers": servers}

    def prompt(self, job):
        files = [f["path"] for f in job["instructions"]["files"]]
        return PROMPT.format(
            agent=self.AGENT, job_id=job["job_id"], task_id=job["task_id"], test_id=job.get("test_id") or "none",
            owner=job["human_owner"], workstream=job["workstream"], pc=job["target_pc"],
            phase=("Tests" if job["workstream"] in ("qualification", "stage_a") else "Production"),
            marketing_test=job.get("marketing_test") or "none", account=job.get("account") or "not given",
            cluster=job.get("cluster") or "see brief",
            preparation=("PREPARATION JOB (owner 2026-10-21): these Reels are made in advance and have no Marketing Test yet. Make each "
                         "EC's approved master and its RVs exactly as for a test, under its real cluster and source; leave test_id "
                         "empty in report_ec (stage_tag = the test stage). They become unposted inventory; dot assigns the Test "
                         "and posts them later." if (job.get("plan") or {}).get("preparation") else ""),
            brief=job["brief"]["text"], plan=json.dumps(job.get("plan") or {}, indent=1),
            project=self.project_root.as_posix(),
            instructions="\n".join(f"  {i + 1}. {f}" for i, f in enumerate(files)),
            methodology_revision=job["instructions"]["methodology"]["revision_id"], asr_python=self.ASR_PYTHON,
            deliverables=", ".join(job["deliverables"]),
            max_spend=job["permissions"].get("max_spend_usd", 0),
            image_model=IMAGE_MODELS.get((job.get("plan") or {}).get("image_model"), "not named: the skills' normal route"),
            first_frame_mode=FIRST_FRAME_MODES.get(
                "swap_usr_outfit" if (job.get("plan") or {}).get("first_frame_mode") == "swap" and (job.get("plan") or {}).get("swap_outfit") == "usr"
                else (job.get("plan") or {}).get("first_frame_mode"), "not named: composite (the normal route)"),
            background=BACKGROUNDS.get((job.get("plan") or {}).get("background"), "not named: follow the brief's Background line, else the source setting"),
            reel_cards=("use exactly these Reel Workspace ids as ec_id (and rv_id) in report_ec/report_stage: "
                        + "; ".join(f"{c['ec_id']}" + (f" {c['rv_id']}" if c.get("rv_id") else "") for c in job["reel_cards"])
                        if job.get("reel_cards") else "none given; use EC-1, EC-2 ... and RV-1.. when you make RVs"))

    @staticmethod
    def session_id(job):
        """Stable Claude session id per job, so a restart resumes the same conversation."""
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"dot-bridge:{job['job_id']}"))

    AGENTS = {"qa-checker": {"description": "Fast visual QA for Reels Factory: compares a candidate image or video frames against the reference (identity, body, outfit, background, expression, lighting, artifacts) and returns PASS/FAIL with reasons.", "prompt": "You are the QA checker for one Reels Factory step. Look at every image path you are given with Read (make a JPEG under 1600 px first with ffmpeg if a file is larger than 3 MB). Check: same person as the identity reference (face, hair, skin), body and proportions as the brief says, outfit and background as asked, no extra people, no source person left in any frame (e.g. a different hair color at the start of a video), no text artifacts, hands and limbs correct. For FIRST FRAMES also: expression must be neutral (relaxed face, no smile, no teeth, lips closed or barely parted) and her face must be lit like the scene (no glow or extra light). Smiling while talking in a VIDEO is fine. Answer with one line 'VERDICT: PASS' or 'VERDICT: FAIL', then one short line per check, then for video the exact time ranges to trim if any. Never edit or write files outside ./work/qa, never call paid tools.", "model": "sonnet", "tools": ["Read", "Bash", "Glob", "Grep"]}}   # owner 2026-10-22: fast visual QA on Sonnet

    # ---- warm sessions (owner 2026-10-22: stop re-reading every instruction file at each job start) ----
    WARM = True
    WARM_VERSION = "1"
    WARM_ROOT = Path(os.environ.get("DOT_BRIDGE_WARM", str(Path.home() / ".dot-bridge" / "warm")))
    ASR_PYTHON = os.environ.get("DOT_BRIDGE_ASR_PYTHON", str(Path.home() / ".dot-bridge" / "venvs" / "asr" / "bin" / "python"))
    EXTRA_READ = ("prompts/NANO_BANANA_GUIDE.md", "prompts/faceswap-refpic.md", "tools/route_engine.py")

    def _warm_key(self, job):
        files = [f["path"] for f in job["instructions"]["files"]]
        parts = [self.WARM_VERSION, self.model, self.effort, job["instructions"]["methodology"]["revision_id"]]
        for rel in list(files) + ["methodology/iterative-ofm.md", "methodology/20k-new.md"] + list(self.EXTRA_READ):
            p = self.project_root / rel
            parts.append(rel + ":" + (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "missing"))
        return hashlib.sha256("|".join(parts).encode()).hexdigest()[:24], files

    @staticmethod
    def _project_dir(path):
        return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(path))

    def _warm(self, job, progress):
        """The warm session id for this job's pinned instructions, building it once if needed; None to start normally."""
        try:
            key, files = self._warm_key(job)
            wdir = self.WARM_ROOT / key
            sid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"dot-bridge-warm:{key}"))
            wdir.mkdir(parents=True, exist_ok=True)
            import fcntl
            with open(self.WARM_ROOT / f"{key}.lock", "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)          # one build per key; other jobs wait, then reuse it
                ready = wdir / "ready.json"
                if ready.is_file() and (self._project_dir(wdir) / f"{sid}.jsonl").is_file():
                    return sid
                progress("claude:warm", "Building the warm session (reads the instructions once for every job after this)")
                (wdir / "settings.json").write_text("{}", encoding="utf-8")
                (wdir / "mcp.json").write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
                prompt = (f"You are preparing the shared briefing for Reels Factory bridge jobs. Every job will continue from this "
                          f"conversation, so read carefully and completely. Do not write or change any file.\n\n"
                          f"Read these instruction files in this order, in full, from {self.project_root}:\n"
                          + "\n".join(f"  {i + 1}. {f}" for i, f in enumerate(files))
                          + f"\nThen the methodology snapshots {self.project_root}/methodology/iterative-ofm.md and "
                          f"{self.project_root}/methodology/20k-new.md (revision {job['instructions']['methodology']['revision_id']}), "
                          f"and these shared guides: " + ", ".join(f"{self.project_root}/{p}" for p in self.EXTRA_READ) + ".\n"
                          "Then write, in your reply, a compact working summary of the methodology for Qualification, Stage A, "
                          "Stage B and Production jobs (what to make, the order, the checks, the numbers), and end with the line "
                          "READY and the list of files you read.")
                env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
                cmd = [self.claude_bin or shutil.which("claude"), "-p", "--output-format", "json", "--setting-sources", "",
                       "--settings", str(wdir / "settings.json"), "--permission-mode", "bypassPermissions",
                       "--strict-mcp-config", "--mcp-config", str(wdir / "mcp.json"), "--max-turns", "80",
                       "--model", self.model, "--effort", self.effort, "--session-id", sid, "--name", f"bridge warm {key[:8]}"]
                for stale in self._project_dir(wdir).glob(f"{sid}.jsonl"):
                    stale.unlink()
                done = subprocess.run(cmd, cwd=wdir, env=env, input=prompt, capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=900)
                out = json.loads(done.stdout or "{}") if done.stdout.strip().startswith("{") else {}
                if done.returncode or out.get("is_error") or "READY" not in str(out.get("result", "")):
                    progress("claude:warm", "Warm session could not be built; this job starts the normal way")
                    return None
                ready.write_text(json.dumps({"key": key, "session": sid, "files": files, "built": time.time(),
                                             "turns": out.get("num_turns")}), encoding="utf-8")
                return sid
        except Exception as error:                     # never block a job on the speed-up
            try:
                progress("claude:warm", f"Warm session skipped ({type(error).__name__}); this job starts the normal way")
            except Exception:
                pass
            return None

    def _adopt(self, sid, jobdir):
        """Make the warm session resumable from this job's folder (Claude keeps sessions per folder)."""
        try:
            src = next(self._project_dir(p).joinpath(f"{sid}.jsonl") for p in self.WARM_ROOT.iterdir()
                       if p.is_dir() and self._project_dir(p).joinpath(f"{sid}.jsonl").is_file())
            dst = self._project_dir(jobdir); dst.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst / f"{sid}.jsonl")
            return True
        except Exception:
            return False

    @staticmethod
    def _warm_prompt(prompt):
        """A forked job already read the pinned instructions in this conversation: say so instead of asking to re-read."""
        return re.sub(r"BEFORE ANY WORK, read these instruction files.*?named in each page marker\.",
                      "INSTRUCTIONS: you already read every pinned instruction file, the methodology snapshots and the shared "
                      "guides earlier in THIS conversation (same versions, checked by hash). Do not read them again; open a "
                      "specific file only to check a detail you need.", prompt, count=1, flags=re.S)

    def command(self, settings_file, mcp_file, job=None, resume=False, fork_from=None):
        exe = self.claude_bin or shutil.which("claude")
        if not exe:
            raise ClaudeUnavailable("Claude Code is not installed on this PC")
        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
               "--setting-sources", "", "--settings", str(settings_file),
               "--permission-mode", "bypassPermissions", "--strict-mcp-config", "--mcp-config", str(mcp_file),
               "--max-turns", str(self.max_turns), "--model", self.model, "--effort", self.effort,
               "--agents", json.dumps(self.AGENTS)]
        if job is not None:
            sid = self.session_id(job)
            # Saved, named sessions: listed in Claude Code's session picker and resumable from a chat.
            cmd += (["--resume", sid] if resume
                    else ["--resume", fork_from, "--fork-session", "--session-id", sid, "--name", f"bridge {job['job_id']}"] if fork_from
                    else ["--session-id", sid, "--name", f"bridge {job['job_id']}"])
        return cmd

    stream_to = staticmethod(lambda message: None)       # the worker points this at the bridge server

    @staticmethod
    def _activity(event):
        """Readable lines for the live stream: what Claude reads, decides, calls, and any refusals."""
        names = {"mcp__holefm__": "hole.fm:", "mcp__kling__": "kling:", "mcp__bridge_upload__": "upload:"}
        kind, out = event.get("type"), []
        if kind == "assistant":
            for part in (event.get("message") or {}).get("content") or []:
                if part.get("type") == "text" and part.get("text", "").strip():
                    out.append("says: " + " ".join(part["text"].split())[:300])
                elif part.get("type") == "tool_use":
                    name, args = part.get("name", ""), part.get("input") or {}
                    for prefix, label in names.items():
                        name = name.replace(prefix, label)
                    target = args.get("file_path") or args.get("pattern") or json.dumps(args, ensure_ascii=False)
                    out.append(f"-> {name} {' '.join(str(target).split())[:200]}")
        elif kind == "user":
            for part in (event.get("message") or {}).get("content") or []:
                if isinstance(part, dict) and part.get("type") == "tool_result" and part.get("is_error"):
                    out.append("refused/error: " + " ".join(str(part.get("content")).split())[:300])
                elif isinstance(part, dict) and part.get("type") == "tool_result":
                    seen = set()
                    for url in MEDIA_URL.findall(str(part.get("content"))):
                        url = url.rstrip("\\").rstrip(".,)")
                        if url not in seen:
                            seen.add(url)
                            label = "input" if "/bridge/files/" in url else "generated"
                            out.append(f"media: {url} | {label}")
        elif kind == "result":
            out.append(("finished: " if not event.get("is_error") else "FAILED: ")
                       + " ".join(str(event.get("result", "")).split())[:500])
        return out

    def followup(self, job, outdir, text, by):
        """Deliver a chat message to the job's existing Claude session and stream the answer."""
        if not self.live_approved:
            raise LiveDisabled("live Claude Code execution is off")
        if by == "gates":
            prompt = (f"{text}\n\nCall gate_status, then carry on with the job under the gate rules above (approval mode: "
                      "pause_for_approval again when everything is waiting; when every Reel has cleared its gates and all "
                      "deliverables are in ./output, finish with a short summary).")
            return self._reply(job, outdir, prompt)
        prompt = (f"Message from {by} about this job (via the hole.fm jobs page):\n\n{text}\n\n"
                  "Answer them directly. All the job's rules still apply (OWNER_OVERRIDES first; files only in ./output; "
                  "spend only within the job budget; never publish). If you change or add files, put them in ./output "
                  "and say which.")
        return self._reply(job, outdir, prompt)

    def _reply(self, job, outdir, prompt):
        Path(outdir).mkdir(parents=True, exist_ok=True)
        outdir = self._long(outdir)
        jobdir = outdir.parent
        self._outdir_rule = f"Edit({self._abs_rule(outdir)}/**)"
        settings_file, mcp_file = jobdir / "claude-settings.json", jobdir / "claude-mcp.json"
        settings_file.write_text(json.dumps(self.settings(job), indent=1), encoding="utf-8")
        mcp_file.write_text(json.dumps(self.mcp_config(job, jobdir), indent=1), encoding="utf-8")
        stream_file = jobdir / "claude-stream.jsonl"
        resume = stream_file.is_file() and stream_file.stat().st_size > 0
        if not resume:
            prompt = self.prompt(job) + "\n\n" + prompt
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        proc = subprocess.Popen(self.command(settings_file, mcp_file, job, resume), cwd=jobdir, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        proc.stdin.write(prompt)
        proc.stdin.close()
        started, result = time.time(), None
        with stream_file.open("a", encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                for message in self._activity(event):
                    try:
                        self.stream_to(message)
                    except Exception:
                        pass
                if event.get("type") == "result":
                    result = event
                if time.time() - started > self.timeout_s:
                    proc.kill()
                    raise RuntimeError(f"reply exceeded {self.timeout_s}s")
            proc.wait(timeout=60)
        if not result or result.get("is_error") or proc.returncode:
            raise RuntimeError(f"Claude reply failed (exit {proc.returncode}): {str((result or {}).get('result', ''))[:300]}")
        return str(result.get("result", ""))

    def run(self, job, outdir, done_steps, progress):
        if not self.live_approved:
            raise LiveDisabled("live Claude Code execution is off until the pilot is approved")
        if "claude-run" in done_steps:
            return
        Path(outdir).mkdir(parents=True, exist_ok=True)
        outdir = self._long(outdir)
        jobdir = outdir.parent
        self._outdir_rule = f"Edit({self._abs_rule(outdir)}/**)"
        settings_file, mcp_file = jobdir / "claude-settings.json", jobdir / "claude-mcp.json"
        settings_file.write_text(json.dumps(self.settings(job), indent=1), encoding="utf-8")
        mcp_file.write_text(json.dumps(self.mcp_config(job, jobdir), indent=1), encoding="utf-8")
        stream_file = jobdir / "claude-stream.jsonl"
        resume = stream_file.is_file() and stream_file.stat().st_size > 0      # interrupted earlier: same session
        prompt = self.prompt(job)
        fork_from = None
        if not resume and self.WARM:
            fork_from = self._warm(job, progress)
            if fork_from and self._adopt(fork_from, jobdir):
                prompt = self._warm_prompt(prompt)
            else:
                fork_from = None
        (jobdir / "prompt.md").write_text(prompt, encoding="utf-8")
        if resume:
            prompt = ("The bridge worker restarted. Continue this same job from where you left off, following all "
                      "the rules above; do not redo finished files.")
        progress("claude:session", f"Claude session {self.session_id(job)} ({'resumed' if resume else 'forked from the warm session' if fork_from else 'new'}); "
                                   f"resume from a chat: cd \"{jobdir}\" && claude --resume {self.session_id(job)}")
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}   # use the PC's Claude login
        proc = subprocess.Popen(self.command(settings_file, mcp_file, job, resume, fork_from), cwd=jobdir, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        proc.stdin.write(prompt)
        proc.stdin.close()
        started, last, tools, result = time.time(), 0.0, 0, None
        with stream_file.open("a", encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                for message in self._activity(event):              # live stream for the jobs pages
                    try:
                        self.stream_to(message)
                    except Exception:                               # a stream hiccup never stops the job
                        pass
                if event.get("type") == "assistant":
                    for part in (event.get("message") or {}).get("content") or []:
                        if part.get("type") == "tool_use":
                            tools += 1
                            if time.time() - last > 20:
                                target = json.dumps(part.get("input") or {})[:80]
                                if progress(f"claude:tool:{tools}", f"Claude: {part.get('name')} {target}"):
                                    proc.kill()
                                    raise Cancelled("claude-run")
                                last = time.time()
                elif event.get("type") == "result":
                    result = event
                if time.time() - started > self.timeout_s:
                    proc.kill()
                    raise RuntimeError(f"Claude run exceeded {self.timeout_s}s")
            proc.wait(timeout=60)
        blocked = outdir / "BLOCKED.md"
        if blocked.is_file():
            raise ClaudeBlocked(blocked.read_text(encoding="utf-8", errors="replace")[:2000])
        if (not result or result.get("is_error") or proc.returncode) and                 UNAVAILABLE.search(str((result or {}).get("result", "")) + " " + str((result or {}).get("subtype", ""))):
            raise ClaudeUnavailable(str((result or {}).get("result", ""))[:300])
        if not result or result.get("is_error") or proc.returncode:
            raise RuntimeError(f"Claude run failed (exit {proc.returncode}): {str((result or {}).get('result', ''))[:500]}")
        if progress("claude-run", f"Claude finished: {result.get('num_turns')} turns, {tools} tool calls"):
            raise Cancelled("claude-run")


AgentUnavailable = ClaudeUnavailable          # same signal for any agent that cannot run right now

CODEX_RULES = """
CODEX TOOLS (this run has no shell and no web; these are your only ways to touch files)
- bridge_upload.list_files / read_file: read the instruction files, skills, methodology and shared guides above.
  Read every file the list names, in order, before any work (long files come in parts: follow next_offset).
- bridge_upload.write_output: the ONLY way to write. Every deliverable, claude-notes.md and BLOCKED.md go through it.
- view_image: look at local pictures (source frames, outputs you downloaded) for QA.
- holefm.* and kling.*: generation, exactly as the rules above say. bridge_upload.upload_file hosts local inputs.
- report_ec, report_stage, gate_status, pause_for_approval: the live Reels board and approval gates, same as above.
The notes file is still called claude-notes.md (the board reads that name); say in it that Codex did the work.
"""


class CodexExecutor(ClaudeCodeExecutor):
    """One headless Codex run per job, same job folder, same rules and the same board tools as Claude.
    Locked down: the user's Codex config, plugins, apps and MCP servers are NOT loaded; no shell, no web,
    read-only sandbox. Files are read and written only through the per-job bridge_upload tools."""
    WARM = False  # Codex has no Claude session to fork
    AGENT = "Codex"
    from .contract import DEFAULT_GENERATION_TOOLS as _GEN, DEFAULT_KLING_TOOLS as _KLING
    KNOWN_TOOLS = {"holefm": tuple(_GEN), "kling": tuple(_KLING)}
    # code_mode_host stays on: Codex reaches MCP tools only through code mode, which runs no shell.
    OFF = ("shell_tool", "unified_exec", "apps", "plugins", "browser_use", "computer_use",
           "image_generation", "multi_agent", "memories", "hooks", "goals", "sleep_tool", "collaboration_modes")

    def __init__(self, project_root, live_approved=False, mcp_servers=None, timeout_s=2700, codex_bin=None,
                 upload=None, model=None):
        super().__init__(project_root, live_approved=live_approved, mcp_servers=mcp_servers, timeout_s=timeout_s,
                         upload=upload)
        self.codex_bin, self.model = codex_bin, model

    def _exe(self):
        exe = self.codex_bin or shutil.which("codex")
        if not exe:
            raise AgentUnavailable("Codex is not installed on this PC")
        return exe

    @staticmethod
    def _toml(value):
        return json.dumps(value)               # JSON strings and string arrays are valid TOML values

    def config_args(self, job, jobdir):
        """-c overrides: only the job's MCP servers (with their allowed tools), never the user's config."""
        perms, out = job["permissions"], []
        if self.upload:
            script = Path(__file__).resolve().parent.parent / "job_upload_mcp.py"
            roots = [self.project_root, jobdir, *[d for d in self.SHARED_READ if Path(d).is_dir()]]
            args = ["-I", str(script), "--server", self.upload["server"], "--token-file", self.upload["token_file"],
                    "--job", job["job_id"], "--output", str(Path(jobdir) / "output")]
            for root in roots:
                args += ["--allow", str(self._long(root))]
            out += [f"mcp_servers.bridge_upload.command={self._toml(sys.executable)}",
                    f"mcp_servers.bridge_upload.args={self._toml(args)}",
                    'mcp_servers.bridge_upload.default_tools_approval_mode="approve"']
        for name, tools in ((self.APP_MCP_SERVER, perms.get("app_mcp_tools")),
                            (self.KLING_MCP_SERVER, perms.get("kling_mcp_tools"))):
            if tools:
                if name not in self.mcp_servers:
                    raise ClaudeBlocked(f"job needs {name} MCP tools but that MCP is not set up on this PC")
                # Codex's enabled_tools hides every holefm tool (checked 2026-10-18), so block the rest instead.
                # hole.fm also limits this client to its generation tools server-side.
                blocked = sorted(set(self.KNOWN_TOOLS.get(name, ())) - set(tools)) + (["logout"] if name == self.KLING_MCP_SERVER else [])
                out += [f"mcp_servers.{name}.url={self._toml(self.mcp_servers[name]['url'])}", *self._oauth(name),
                        *([f"mcp_servers.{name}.disabled_tools={self._toml(blocked)}"] if blocked else []),
                        f'mcp_servers.{name}.default_tools_approval_mode="approve"']   # only the job's own tools
        return out

    def _oauth(self, name):
        """hole.fm has no dynamic client registration: use its pre-registered bridge client (same as Claude's),
        which hole.fm limits to the bridge job and generation tools."""
        oauth = self.mcp_servers[name].get("oauth") or {}
        out = []
        if oauth.get("clientId"):
            out.append(f"mcp_servers.{name}.oauth.client_id={self._toml(oauth['clientId'])}")
        if oauth.get("callbackPort"):
            callback = "http://localhost:%s/callback" % oauth["callbackPort"]       # the URI hole.fm registered
            out.append(f"mcp_servers.{name}.oauth.callback_url={self._toml(callback)}")
        return out

    def login_hint(self, name):
        port = (self.mcp_servers[name].get("oauth") or {}).get("callbackPort")
        return f"codex mcp login {name} " + " ".join(f"-c {c}" for c in
                                                     [*([f"mcp_oauth_callback_port={port}"] if port else []),
                                                      f"mcp_servers.{name}.url={self._toml(self.mcp_servers[name]['url'])}",
                                                      *self._oauth(name)])

    def check_signed_in(self, job, config):
        """Codex keeps its own MCP sign-ins. Stop with a clear message instead of failing mid-job."""
        need = [n for n, t in ((self.APP_MCP_SERVER, job["permissions"].get("app_mcp_tools")),
                               (self.KLING_MCP_SERVER, job["permissions"].get("kling_mcp_tools"))) if t]
        if not need:
            return
        cmd = [self._exe(), "mcp", "list", "--json"]
        for c in config:
            if not c.startswith("mcp_servers.bridge_upload"):
                cmd += ["-c", c]
        try:
            listed = json.loads(subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                               timeout=60).stdout or "[]")
        except (ValueError, subprocess.SubprocessError) as error:
            raise AgentUnavailable(f"could not check Codex MCP sign-ins: {error}")
        status = {s.get("name"): s.get("auth_status") for s in listed}
        missing = [n for n in need if status.get(n) in (None, "not_logged_in")]
        if missing:
            raise ClaudeBlocked("Codex is not signed in to " + ", ".join(missing) + " on this PC. One-time step for "
                                "the owner: " + "; ".join(self.login_hint(n) for n in missing))

    def command(self, job, jobdir, resume_id=None):
        flags = ["--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                 "-c", 'approval_policy="never"', "-c", 'sandbox_mode="read-only"', "-c", 'web_search="disabled"']
        for feature in self.OFF:
            flags += ["--disable", feature]
        for c in self.config_args(job, jobdir):
            flags += ["-c", c]
        if self.model:
            flags += ["-m", self.model]
        if resume_id:
            return [self._exe(), "exec", "resume", resume_id, *flags, "-"]
        return [self._exe(), "exec", *flags, "-C", str(jobdir), "-"]

    @staticmethod
    def session_id(job):
        return f"codex:{job['job_id']}"

    @staticmethod
    def _thread(jobdir):
        f = Path(jobdir) / "codex-thread.txt"
        return f.read_text(encoding="utf-8").strip() if f.is_file() else None

    @staticmethod
    def _activity(event):
        kind, item, out = event.get("type"), event.get("item") or {}, []
        if kind == "item.completed":
            t = item.get("type")
            if t == "agent_message" and str(item.get("text", "")).strip():
                out.append("says: " + " ".join(item["text"].split())[:300])
            elif t == "mcp_tool_call":
                name = (f"{item.get('server')}:{item.get('tool')}".replace("holefm:", "hole.fm:")
                        .replace("bridge_upload:", "upload:"))
                args = item.get("arguments") or {}
                target = args.get("path") or args.get("name") or json.dumps(args, ensure_ascii=False)
                out.append(f"-> {name} {' '.join(str(target).split())[:200]}")
                result = json.dumps(item.get("result") or item.get("error") or "", ensure_ascii=False)
                if item.get("status") == "failed" or item.get("error"):
                    out.append("refused/error: " + " ".join(result.split())[:300])
                seen = set()
                for url in MEDIA_URL.findall(result):
                    url = url.rstrip("\\").rstrip(".,)")
                    if url not in seen:
                        seen.add(url)
                        out.append(f"media: {url} | {'input' if '/bridge/files/' in url else 'generated'}")
            elif t == "error":
                out.append("refused/error: " + " ".join(str(item.get("message", "")).split())[:300])
        elif kind == "turn.failed":
            out.append("FAILED: " + " ".join(str((event.get("error") or {}).get("message", "")).split())[:500])
        elif kind == "turn.completed":
            out.append("finished: Codex turn complete")
        return out

    def _jobdir(self, outdir):
        Path(outdir).mkdir(parents=True, exist_ok=True)
        return self._long(outdir).parent

    def _codex(self, job, outdir, prompt, progress=None):
        """Run (or resume) the job's Codex thread with this prompt. Returns (last agent message, tool calls)."""
        if not self.live_approved:
            raise LiveDisabled("live execution is off")
        jobdir = self._jobdir(outdir)
        config = self.config_args(job, jobdir)
        self.check_signed_in(job, config)
        resume_id = self._thread(jobdir)
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
        proc = subprocess.Popen(self.command(job, jobdir, resume_id), cwd=jobdir, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        proc.stdin.write(prompt)
        proc.stdin.close()
        started, last, tools, final, failed = time.time(), 0.0, 0, "", None
        with (jobdir / "codex-stream.jsonl").open("a", encoding="utf-8") as log:
            for line in proc.stdout:
                log.write(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                for message in self._activity(event):
                    try:
                        self.stream_to(message)
                    except Exception:
                        pass
                kind, item = event.get("type"), event.get("item") or {}
                if kind == "thread.started" and event.get("thread_id"):
                    (jobdir / "codex-thread.txt").write_text(event["thread_id"], encoding="utf-8")
                elif kind == "item.completed" and item.get("type") == "agent_message":
                    final = str(item.get("text") or "")
                elif kind == "item.completed" and item.get("type") == "mcp_tool_call" and progress:
                    tools += 1
                    if time.time() - last > 20:
                        if progress(f"codex:tool:{tools}", f"Codex: {item.get('server')}.{item.get('tool')}"):
                            proc.kill()
                            raise Cancelled("codex-run")
                        last = time.time()
                elif kind == "turn.failed":
                    failed = str((event.get("error") or {}).get("message", ""))
                if time.time() - started > self.timeout_s:
                    proc.kill()
                    raise RuntimeError(f"Codex run exceeded {self.timeout_s}s")
            proc.wait(timeout=60)
        if failed is not None or proc.returncode:
            text = failed or f"exit {proc.returncode}"
            if UNAVAILABLE.search(text):
                raise AgentUnavailable(text[:300])
            raise RuntimeError(f"Codex run failed: {text[:500]}")
        return final, tools

    def run(self, job, outdir, done_steps, progress):
        if not self.live_approved:
            raise LiveDisabled("live execution is off")
        if "claude-run" in done_steps:
            return
        jobdir = self._jobdir(outdir)
        prompt = self.prompt(job) + CODEX_RULES
        (jobdir / "prompt.md").write_text(prompt, encoding="utf-8")
        resumed = bool(self._thread(jobdir))
        if resumed:
            prompt = "The bridge worker restarted. Continue this same job from where you left off; do not redo finished files."
        elif any(p.name != "prompt.md" for p in Path(outdir).glob("*")):
            prompt += ("\nEARLIER WORK: another agent started this job and stopped (it became unavailable). Read what is "
                       "already in ./output (list_files, read_file) and call gate_status, then continue from there; do not "
                       "redo or pay again for steps that are done.")
        progress("codex:session", f"Codex session ({'resumed' if resumed else 'new'}) in {jobdir}")
        _, tools = self._codex(job, outdir, prompt, progress)
        blocked = Path(outdir) / "BLOCKED.md"
        if blocked.is_file():
            raise ClaudeBlocked(blocked.read_text(encoding="utf-8", errors="replace")[:2000])
        if progress("claude-run", f"Codex finished: {tools} tool calls"):
            raise Cancelled("claude-run")

    def followup(self, job, outdir, text, by):
        if by == "gates":
            prompt = (f"{text}\n\nCall gate_status, then carry on with the job under the gate rules (approval mode: "
                      "pause_for_approval again when everything is waiting; when every Reel has cleared its gates and all "
                      "deliverables are in ./output, finish with a short summary).")
        else:
            prompt = (f"Message from {by} about this job (via the jobs page):\n\n{text}\n\nAnswer them directly. All the "
                      "job's rules still apply. If you change or add files, write them with write_output and say which.")
        if not self._thread(self._jobdir(outdir)):
            prompt = self.prompt(job) + CODEX_RULES + "\n\n" + prompt
        return self._codex(job, outdir, prompt)[0]
