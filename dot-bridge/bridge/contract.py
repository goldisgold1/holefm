"""Job contract: what dot must supply before any PC may execute anything."""
import hashlib
import json
import re

SCHEMA = "dot-claude-job.v1"

AGENCY_OWNER = "Vincent"          # Vincent is the agency owner (HoleOS account labelled "Owner")
HOLEOS_ACCOUNTS = {"620d8cd2-359f-413b-8de2-de7be90f492d": "Vincent", "d17972e0-422d-4bf9-ab6b-c429a5749143": "Elle"}

# Who may own which work (owner decision, 2026-10-18).
OWNER_WORKSTREAMS = {
    "Elle": {"qualification", "stories", "carousels"},
    "Vincent": {"stage_a", "stage_b", "production"},      # Stage B / Production added 2026-10-18 (Vincent's work by default)
}

# Reels Factory sections: Tests (iterative OFM test stages) and Production (Stage B onwards and evergreen content).
TEST_WORKSTREAMS = {"qualification", "stage_a"}


def phase(workstream):
    return "test" if workstream in TEST_WORKSTREAMS else "production"

# Instructions every job must reread on the PC. Skills are added per workstream.
# OWNER_OVERRIDES.md is read first and wins over skills (owner, 2026-10-18).
BASE_INSTRUCTIONS = ["OWNER_OVERRIDES.md", "AGENTS.md", "CLAUDE.md"]
SOURCE_ANALYSIS = ".claude/skills/reel-source-analysis/SKILL.md"   # owner, 2026-10-18: read before any Reel production
WORKSTREAM_SKILLS = {
    "qualification": [".claude/skills/reels-batch-factory/SKILL.md", SOURCE_ANALYSIS],
    "stories": [".claude/skills/reels-batch-factory/SKILL.md"],
    # owner 2026-10-23: the carousel skill (modes direct / full_ref; replaces 2026-10-18's "base rules only")
    "carousels": [".claude/skills/carousel-factory/SKILL.md"],
    "stage_a": [".claude/skills/reels-batch-factory/SKILL.md",
                ".claude/skills/talking-head-production-flows/SKILL.md", SOURCE_ANALYSIS],
    "stage_b": [".claude/skills/reels-batch-factory/SKILL.md",
                ".claude/skills/talking-head-production-flows/SKILL.md", SOURCE_ANALYSIS],
    "production": [".claude/skills/reels-batch-factory/SKILL.md",
                   ".claude/skills/talking-head-production-flows/SKILL.md", SOURCE_ANALYSIS],
}
METHODOLOGY_DOC = "1IGm4kj3z8eemHW3xLtJcmEHdnFenKp35eqhAgaTETCU"
METHODOLOGY_TABS = {"iterative": "t.qcbiomk2fgsz", "20k": "t.1lj4fitn2da6"}

# Things a job may never do. All must be explicitly False.
FORBIDDEN = ("publish", "shared_state_write", "real_task_changes", "credential_access")

# Owner (Vincent, 2026-10-18): "if dot sends it, that's the permission to spend". Paid generation is
# allowed, only through the app MCP (Reel video: the Higgsfield step; Kling MCP retired 2026-11-07), within US$30 per
# task including retries.
MAX_SPEND_USD = 30
DEFAULT_GENERATION_TOOLS = [
    "generation_studio_draft_create", "generation_native_plan_create", "generation_batch_draft_create",
    "generation_batch_validate_quote", "generation_batch_submit", "generation_batch_status",
    "generation_batch_results", "generation_job_reconcile", "generation_job_qa_record",
    "generation_app_upload_claim", "generation_app_upload_observation_record",
    "generation_workflow_original_upload", "generation_inbox_item_create",
    "generation_wan_app_status", "generation_vault_job_detail", "generation_vault_jobs_saved",
    "studio_catalog_results",
    # Connector v46: automatic paid generation (US$30 per budget_key, live WaveSpeed balance, no top-ups).
    "generation_paid_models", "generation_paid_model_schema", "generation_paid_quote", "generation_paid_run",
    "generation_paid_status", "generation_paid_wait",
    # Owner 2026-10-20: read context for the job (skills, test, accounts, schedule); reads only.
    "holefm_skills", "holefm_skill_read", "marketing_test_detail", "marketing_operating_state", "marketing_accounts",
    "marketing_reel_schedule"]
# Official Kling MCP: RETIRED (Vincent 2026-11-07 "we left Kling along time ago", "Yes, fix all"). No job gets Kling tools;
# Reel video runs on Higgsfield through the Higgsfield step ("Kling 4.0" there is only the model name kling4_0).
DEFAULT_KLING_TOOLS: list = []

JOB_ID = re.compile(r"^job-[0-9]{8}-[a-z0-9-]{4,48}$")


class ContractError(Exception):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def idempotency_key(job):
    """Same task + same approved brief + same PC + same workstream = the same work."""
    parts = [job["task_id"], job["brief"]["sha256"], job["target_pc"], job["workstream"]]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def required_instructions(workstream):
    return BASE_INSTRUCTIONS + WORKSTREAM_SKILLS[workstream]


# Owner decision 2026-10-18: Qualification and Stage A are both 3 distinct source ECs x 2 RVs = 6 Normal Reels.
# Replaces the old 9 x 1 Qualification and 3 x 3 Stage A (and the briefly proposed 3 x 1). Jobs drafted before this
# kept their old plans; this check only runs when a new job is drafted.
# The sizes are settings, not code: the bridge config's "test_design" overrides these defaults
# ({"qualification": {"ecs": 3, "rvs_per_ec": 2}, "stage_a": {...}}); configure_test_design() applies it at start-up.
TEST_DESIGN_DEFAULTS = {"qualification": {"ecs": 3, "rvs_per_ec": 2}, "stage_a": {"ecs": 3, "rvs_per_ec": 2}}
TEST_DESIGN = {k: dict(v) for k, v in TEST_DESIGN_DEFAULTS.items()}
# Owner 2026-10-21: Reels made in advance ("prepare now, assign to a Test later"). A preparation job is a qualification or
# stage_a job with plan.preparation = true: no Marketing Test yet; its ECs stay under their real cluster (with their source
# URL) and each gets its approved master + the configured RVs, attached as unposted inventory. When that cluster's Test
# exists dot assigns the saved Reels to it and posts them; the read clock starts at publication as always.
PREP_MAX_ECS = 12
TRIAL_VARIANTS_MAX = 2         # Production: optional Trial Reels up to 3 total variants per selected EC (1 Normal + 2)


def configure_test_design(config=None):
    """Apply the configured EC x RV sizes (validated); unknown or bad values keep the defaults."""
    for stage, default in TEST_DESIGN_DEFAULTS.items():
        row = (config or {}).get(stage) or {}
        try:
            ecs, rvs = int(row.get("ecs", default["ecs"])), int(row.get("rvs_per_ec", default["rvs_per_ec"]))
        except (TypeError, ValueError):
            ecs, rvs = default["ecs"], default["rvs_per_ec"]
        if not (1 <= ecs <= 12 and 1 <= rvs <= 6):
            ecs, rvs = default["ecs"], default["rvs_per_ec"]
        TEST_DESIGN[stage] = {"ecs": ecs, "rvs_per_ec": rvs}
    return TEST_DESIGN


ROUTE_MODES = ("direct_copy", "reference_led", "remix", "original")
ROUTE_METHODS = set("ABCDEFGHI")
ROUTE_RECIPES = ("source_swap", "from_refs", "ref_pic", "none")
# Owner 2026-10-19: only Seedance, WAN, GPT Image 2.5, Nano Banana 2.1 (hole.fm app) and Kling (official Kling MCP);
# 2026-10-21: + Seedream 5.0 Pro edit for the body-match step.
APPROVED_ENGINES = ("bytedance/seedance-", "alibaba/wan-", "wavespeed-ai/wan-", "openai/gpt-image-2.5", "google/nano-banana-2.1",
                    "gpt-image-2.5", "nano-banana-2.1", "kling-mcp:",
                    "bytedance/seedream-", "seedream-")  # Seedream: body match (owner 2026-10-21)
ROUTE_GATES = ("reference_pack", "first_frame", "outfit", "background", "body_fix", "storyboard", "audio", "video_master",
               "rv_edit", "edit_export", "final_qa")


def _check_route(workstream, plan):
    """dot's route plan (skill reel-creation-routes): mode, clips with method/recipe/engine, and the gates this Reel needs."""
    route = plan.get("route")
    if route is None:
        return
    if not isinstance(route, dict):
        raise ContractError("plan.route", "route must be an object (skill reel-creation-routes)")
    mode = route.get("mode")
    if mode not in ROUTE_MODES:
        raise ContractError("plan.route", f"mode must be one of {ROUTE_MODES}")
    if mode != "direct_copy" and workstream != "production":
        raise ContractError("plan.route", "reference-led, remix and original Reels are only for Production on a proven Cluster "
                                          "(the 20% creative share); tests use direct copies")
    clips = route.get("clips")
    if not isinstance(clips, list) or not 1 <= len(clips) <= 12:
        raise ContractError("plan.route", "list 1-12 clips")
    for c in clips:
        if not isinstance(c, dict) or str(c.get("method") or "") not in ROUTE_METHODS:
            raise ContractError("plan.route", "each clip needs a method A-I")
        if c.get("first_frame_recipe") not in (None, *ROUTE_RECIPES):
            raise ContractError("plan.route", f"first_frame_recipe must be one of {ROUTE_RECIPES}")
        for key in ("engine", "image_model"):
            v = c.get(key)
            if key == "engine" and v == "auto":
                continue                  # owner 2026-10-21: the worker's engine router (tools/route_engine.py) picks it
            if v is not None and not (isinstance(v, str) and v.startswith(APPROVED_ENGINES)):
                raise ContractError("plan.route", f"{key} {v!r} is not an approved engine (Seedance, WAN, GPT Image 2.5, "
                                                  "Nano Banana 2.1, or kling-mcp:<tool>)")
        if c.get("engine") is None and c.get("method") != "I":
            raise ContractError("plan.route", "each generated clip names its engine (\"auto\" = the engine router picks)")
    if route.get("talking_head") not in (None, "kling4", "motion_control"):
        raise ContractError("plan.route", "talking_head is kling4 or motion_control (leave it out to let the router pick)")
    if not isinstance(route.get("lines_change", False), bool):
        raise ContractError("plan.route", "lines_change is true or false")
    gates = route.get("gates")
    if not isinstance(gates, list) or not gates:
        raise ContractError("plan.route", "list the gates this Reel needs (skipped ones with applies:false and a reason)")
    for g in gates:
        if not isinstance(g, dict) or g.get("gate") not in ROUTE_GATES or not isinstance(g.get("applies"), bool):
            raise ContractError("plan.route", f"each gate is {{gate: one of {ROUTE_GATES}, applies: true|false}}")
        if g["applies"] is False and not str(g.get("reason") or "").strip():
            raise ContractError("plan.route", f"skipped gate {g['gate']} needs a reason")
    if not any(g["applies"] for g in gates):
        raise ContractError("plan.route", "at least one gate must apply")
    retry = route.get("retry")
    if retry is not None:
        if not isinstance(retry, dict) or not isinstance(retry.get("max_attempts", 3), int) or not 1 <= retry.get("max_attempts", 3) <= 3:
            raise ContractError("plan.route", "retry.max_attempts is 1-3 (each try counts toward the US$30 cap)")
        for fb in retry.get("fallback_engines") or []:
            if not (isinstance(fb, str) and fb.startswith(APPROVED_ENGINES)):
                raise ContractError("plan.route", f"fallback engine {fb!r} is not approved")


def _check_methodology(workstream, plan):
    """Owner rules that must survive into every brief, so Claude cannot drift from them."""
    if plan.get("evaluation_clock") != "actual_publication":
        raise ContractError("methodology", "evaluation clock must be the actual publication time")
    if plan.get("missing_geography") != "UNSCORED":
        raise ContractError("methodology", "missing geography must stay UNSCORED")
    if not plan.get("evaluation_rules_ref"):
        raise ContractError("methodology", "owner-approved evaluation rules reference is required")
    if workstream in TEST_WORKSTREAMS:
        want = TEST_DESIGN[workstream]
        n_ecs, n_rvs = want["ecs"], want["rvs_per_ec"]
        if plan.get("ec_rotation"):
            raise ContractError("methodology", f"the 9-EC rotation is retired: tests use the configured design "
                                               f"({n_ecs} distinct source ECs x {n_rvs} RVs); pass ecs and rvs")
        ecs, rvs = plan.get("ecs") or [], plan.get("rvs") or []
        if not isinstance(ecs, list) or not isinstance(rvs, list):   # coder 1203: a count here crashed the bridge (500 = "did not answer")
            raise ContractError("methodology", "plan.ecs and plan.rvs are LISTS of ids (ecs: the source EC ids, rvs: the RV ids,"
                                               " e.g. [\"RV1\", \"RV2\"]), not counts")
        if plan.get("preparation") is True and 1 <= len(ecs) <= PREP_MAX_ECS and len(set(ecs)) == len(ecs) \
                and len(rvs) == n_rvs and len(set(rvs)) == n_rvs:
            pass                  # preparation: any number of ECs (1-12), each with the configured RVs
        elif plan.get("preparation") is True:
            raise ContractError("methodology", f"a preparation job lists 1-{PREP_MAX_ECS} distinct source ECs x {n_rvs} distinct RVs "
                                               "(each EC: its approved master + the configured RV edits)")
        elif len(ecs) != n_ecs or len(set(ecs)) != n_ecs or len(rvs) != n_rvs or len(set(rvs)) != n_rvs:
            raise ContractError("methodology", f"{workstream} needs {n_ecs} distinct source ECs x {n_rvs} distinct RVs "
                                               "(the configured test design: one approved master per EC, controlled RV edits)")
        if not str(plan.get("rv_edit_axis") or "").strip():
            raise ContractError("methodology", "declare the one RV edit axis used across the whole test (e.g. caption style)")
        declared = plan.get("test_design")
        if declared is not None and not plan.get("preparation") and declared != {"ecs": n_ecs, "rvs_per_ec": n_rvs}:
            raise ContractError("methodology", f"test_design must match the configured design {{ecs: {n_ecs}, rvs_per_ec: {n_rvs}}}")
    if plan.get("preparation") not in (None, True, False):
        raise ContractError("methodology", "preparation is true or false")
    if plan.get("preparation") and workstream not in TEST_WORKSTREAMS:
        raise ContractError("methodology", "preparation (make Reels now, assign the Test later) is for qualification and stage_a "
                                           "jobs; Production Reels are made for their account anyway")
    if plan.get("image_model") not in (None, "gpt-image-2.5", "gpt-image-2.5-flare", "nano-banana-2.1"):
        raise ContractError("methodology", "image_model must be gpt-image-2.5, gpt-image-2.5-flare or nano-banana-2.1")
    if plan.get("background") not in (None, "source_setting", "own_setting"):
        raise ContractError("methodology", "background must be source_setting or own_setting")
    if plan.get("first_frame_mode") not in (None, "composite", "swap"):
        raise ContractError("methodology", "first_frame_mode must be composite or swap")
    if plan.get("swap_outfit") not in (None, "source", "usr"):
        raise ContractError("methodology", "swap_outfit must be source (keep the source outfit) or usr (the EC's USR outfit)")
    if plan.get("swap_outfit") == "usr" and plan.get("first_frame_mode") != "swap":
        raise ContractError("methodology", "swap_outfit applies only with first_frame_mode swap")
    _check_usr_audit(plan)
    if workstream == "carousels":
        _check_carousel(plan)
    trials = plan.get("trial_variants")
    if trials is not None:
        if workstream in TEST_WORKSTREAMS:
            raise ContractError("methodology", "Trial Reels are a Production option, not part of a test")
        if not isinstance(trials, dict) or any(not isinstance(v, list) or len(v) > TRIAL_VARIANTS_MAX or len(set(v)) != len(v)
                                               for v in trials.values()):
            raise ContractError("methodology", f"trial_variants maps a selected EC to at most {TRIAL_VARIANTS_MAX} distinct "
                                               "Trial RVs (3 total variants with its one Normal Reel); it is optional")


# Owner 2026-10-23: carousel jobs name how slides are made (skill carousel-factory) and which lane they belong to.
#   direct   = direct replacement: Scarlett replaces the person on each source slide; scene, pose, outfit kept
#   full_ref = full reference: each slide keeps the source pose and framing; she wears plan.look in plan.world
CAROUSEL_MODES = ("direct", "full_ref")
CAROUSEL_STAGES = ("qualification", "pilot", "production")   # guide 3A, section 5 pilot, Production


def _check_carousel(plan):
    mode, stage = plan.get("carousel_mode"), plan.get("carousel_stage")
    if mode not in CAROUSEL_MODES:
        raise ContractError("plan.carousel_mode", "carousel_mode is direct (replace the person, keep the source slide) or "
                                                   "full_ref (keep the source poses, new outfit and setting)")
    if stage not in CAROUSEL_STAGES:
        raise ContractError("plan.carousel_stage", f"carousel_stage is one of {CAROUSEL_STAGES}")
    if not plan.get("source"):
        raise ContractError("plan.source", "name the source carousel (URL or files, with its slide order)")
    if mode == "full_ref" and not (plan.get("look") and plan.get("world")):
        raise ContractError("plan.look", "full_ref needs plan.look (outfit) and plan.world (locations) from the look / "
                                         "world lock; Claude never picks them")
    if stage == "pilot" and not (plan.get("marketing_test") or plan.get("test_id")) :
        raise ContractError("plan.test_id", "a carousel pilot post belongs to its carousel Test: pass test_id and ec_id")


EXECUTORS = ("claude", "codex", "dot", "grok")   # v187: grok = the Grok Producer bot, through the VPS worker       # who does the work: Claude Code or Codex on the PC, or dot itself
PC_EXECUTORS = ("claude", "codex")
GROK_FALLBACK_DEFAULT = ["claude"]          # v187 owner 2026-10-26: not claimed in 10 min -> Claude, same job
VPS_ONLY_PC = "vps-worker"                   # owner 2026-10-26: Claude/Codex jobs never go to owner-pc or elle-pc
SELF_RUN_PC = "dot"                            # dot's own jobs run on no PC


# R-SOURCE-VIDEO (Vincent 2026-11-07 ~22:55 ICT: "it need to include the source video" / "Why doesnt some video it send to
# higgsfield doesnt include the source video"; PC Claude): a job never asks for a Reel render without the source video.
_NO_SRC_VIDEO = re.compile(r"(without (?:the |a |any )?(?:source[- ]?(?:video|clip|reel)|(?:source )?video ref)"
                           r"|\bno source[- ]?video ref|\bimage refs? only\b|reference videos? empty"
                           r"|(?:drop|remove|omit|skip)(?:s|ped|ping)? (?:the )?source[- ]?(?:video|clip))", re.I)
_NO_SRC_NEG = re.compile(r"\b(never|not|no|don'?t|do not|must not|cannot)\b[^.;\n]{0,40}$", re.I)


def source_video_refusal(text):
    """The R-SOURCE-VIDEO refusal text when a brief / plan asks to render a Reel without the source video, else None."""
    text = text or ""
    for m in _NO_SRC_VIDEO.finditer(text):
        if _NO_SRC_NEG.search(text[max(0, m.start() - 60):m.start()]):
            continue   # "never render without the source video" states the rule
        return ("R-SOURCE-VIDEO: this job asks for a Reel render without the source video (\"" + m.group(0) + "\"). Vincent "
                "2026-11-07: \"it need to include the source video\". Every Reel video sends the source Reel as the motion / "
                "reference video; fix a look leak with motion control, a fresh first frame or the role sentence (the video gives "
                "only motion, timing and camera), never by dropping the video.")
    return None


def validate(job, known_pcs):
    if job.get("schema") != SCHEMA:
        raise ContractError("schema", "unknown job schema")
    if not JOB_ID.match(job.get("job_id", "")):
        raise ContractError("job_id", "job_id must look like job-YYYYMMDD-slug")
    for field in ("task_id", "target_pc", "human_owner", "workstream", "base_task_revision"):
        if not job.get(field):
            raise ContractError(field, f"{field} is required")
    executor = job.get("executor") or "claude"
    if executor not in EXECUTORS:
        raise ContractError("executor", f"executor must be one of {EXECUTORS}")
    fallback = job.get("fallback") or []
    if not isinstance(fallback, list) or any(a not in PC_EXECUTORS for a in fallback):
        raise ContractError("fallback", f"fallback lists PC agents only {PC_EXECUTORS}; dot never takes over silently")
    if executor == "dot":
        if job["target_pc"] != SELF_RUN_PC or fallback:
            raise ContractError("target_pc", "dot's own jobs use target_pc 'dot' and no fallback")
        if job.get("mode") != "approval":
            raise ContractError("mode", "dot's own jobs always run in approval mode: a person ticks every gate")
    elif job["target_pc"] not in known_pcs:
        raise ContractError("target_pc", f"unknown PC {job['target_pc']!r}; pick one explicitly")
    owner, stream = job["human_owner"], job["workstream"]
    if stream not in OWNER_WORKSTREAMS.get(owner, set()):
        raise ContractError("owner_scope", f"{owner} does not own {stream} work")

    brief = job.get("brief") or {}
    if not brief.get("text") or brief.get("sha256") != sha256_text(brief.get("text", "")):
        raise ContractError("brief", "approved brief text and matching sha256 are required")
    _sv = source_video_refusal(str(brief.get("text") or "") + "\n" + json.dumps(job.get("plan") or {}))
    if _sv:
        raise ContractError("R-SOURCE-VIDEO", _sv)
    approval = brief.get("approval") or {}
    if approval.get("system") != "holeos" or not approval.get("record_id"):
        # A Slack message or shared Slack login is not proof of who approved.
        raise ContractError("approval", "approval must reference a HoleOS approval record")

    perms = job.get("permissions") or {}
    for key in FORBIDDEN:
        if perms.get(key) is not False:
            raise ContractError("permissions", f"{key} must be explicitly false")
    spend = perms.get("max_spend_usd")
    if type(spend) not in (int, float) or not 0 <= spend <= MAX_SPEND_USD:
        raise ContractError("permissions", f"max_spend_usd must be between 0 and {MAX_SPEND_USD}")
    if perms.get("paid_media") not in (True, False) or (perms["paid_media"] and spend == 0):
        raise ContractError("permissions", "paid_media must be true/false and needs a spend limit")
    if perms.get("generation_route") != "app_mcp":
        raise ContractError("permissions", "generation must go through the owner's app MCP, not direct providers")
    tools = perms.get("app_mcp_tools", [])
    if not isinstance(tools, list) or any(not isinstance(t, str) or t.startswith("mcp__") for t in tools):
        raise ContractError("permissions", "app_mcp_tools lists bare tool names on the app MCP only")
    kling = perms.get("kling_mcp_tools", [])
    if not isinstance(kling, list) or any(not isinstance(t, str) or t.startswith("mcp__") for t in kling):
        raise ContractError("permissions", "kling_mcp_tools lists bare tool names on the official Kling MCP only")

    instr = job.get("instructions") or {}
    files = {i["path"] for i in instr.get("files", [])}
    missing = [p for p in required_instructions(stream) if p not in files]
    if missing:
        raise ContractError("instructions", f"job does not list required instructions {missing}")
    meth = instr.get("methodology") or {}
    if meth.get("doc_id") != METHODOLOGY_DOC or meth.get("tabs") != METHODOLOGY_TABS or not meth.get("revision_id"):
        raise ContractError("instructions", "methodology doc/tabs/revision must be pinned")

    _check_methodology(stream, job.get("plan") or {})
    _check_route(stream, job.get("plan") or {})
    _check_preparation(job)
    if not job.get("deliverables"):
        raise ContractError("deliverables", "list the files Claude must return")
    # coder-1113deliv: a deliverable is a file NAME the worker checks in ./output, never a description
    # (Nov 12: "C2-PROD-...-RV1 1080p mp4" failed 5 finished, paid Reels at the end check).
    import re as _re
    bad = [d for d in job["deliverables"] if not _re.match(r"^[^\s/\\]+\.[A-Za-z0-9]{1,5}$", str(d))]
    if bad:
        raise ContractError("deliverables", f"each deliverable must be a file name with an extension and no spaces "
                                            f"(e.g. C2-PROD-20261027-EC24-RV1-final.mp4), not a description: {bad}")
    return True


def _check_preparation(job):
    """A preparation job (plan.preparation) has no Marketing Test yet, and names its real cluster and EC cards."""
    if not (job.get("plan") or {}).get("preparation"):
        return
    if job.get("marketing_test"):
        raise ContractError("preparation", "a preparation job has no Marketing Test yet: leave marketing_test out and "
                                           "assign the Test to the saved Reels when that cluster's Test exists")
    if not job.get("cluster") or not job.get("reel_cards"):
        raise ContractError("preparation", "a preparation job names its real cluster and lists its EC cards (reel_cards), "
                                           "so the saved Reels stay under that cluster")


def approval_matches(approval, job):
    """The HoleOS record must approve this exact brief, at this task revision, by the job's
    owner or the agency owner. Who typed in Slack is never consulted."""
    return bool(approval) \
        and approval["task_id"] == job["task_id"] \
        and approval["brief_sha256"] == job["brief"]["sha256"] \
        and approval["task_revision"] == job["base_task_revision"] \
        and approval["approved_by"] in (job["human_owner"], AGENCY_OWNER)


def dumps(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False)


USR_AUDIT_VERDICTS = ("high", "uncertain", "low")


def _check_usr_audit(plan):
    """Owner 2026-10-20: keeping the source's outfit or background (swap mode, or Background: source setting) needs dot's
    USR audit first - is the kept look similar to the account's USR package / positive library, with a high US chance?
    plan.usr_audit = {"outfit": {...}, "background": {...}}, each {"verdict": high|uncertain|low, "match": "closest USR or
    positive-library item (or none)", "evidence": "the USR readings behind it"}. A low verdict needs owner_override (the
    owner's own words)."""
    kept = []
    if plan.get("first_frame_mode") == "swap":
        kept = ["background"] if plan.get("swap_outfit") == "usr" else ["outfit", "background"]
    elif plan.get("background") == "source_setting":
        kept = ["background"]
    if not kept:
        return
    audit = plan.get("usr_audit")
    if not isinstance(audit, dict):
        raise ContractError("methodology", "keeping the source's " + " and ".join(kept) + " needs plan.usr_audit (playbook step 11b):"
                            " for each, verdict high/uncertain/low, the closest USR item (match) and the evidence")
    for part in kept:
        a = audit.get(part)
        if not isinstance(a, dict) or a.get("verdict") not in USR_AUDIT_VERDICTS or not str(a.get("match") or "").strip()                 or not str(a.get("evidence") or "").strip():
            raise ContractError("methodology", f"usr_audit.{part} needs verdict (high, uncertain or low), match and evidence")
        if a["verdict"] == "low" and not str(audit.get("owner_override") or "").strip():
            raise ContractError("methodology", f"usr_audit.{part} is low: use the USR item instead (composite / own setting),"
                                " or pass usr_audit.owner_override with the owner's own words")

