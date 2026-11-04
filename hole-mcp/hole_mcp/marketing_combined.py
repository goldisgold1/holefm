"""Exactly nine new Marketing operations; no dynamic tool/module/tenant dispatch.

Copied into the prepared v8 gateway/private-worker package as
hole_mcp.marketing_combined. Frozen native adapters remain unchanged.
"""
from hole_mcp.security import Fault
from marketing_expansion.catalog import DEFINITIONS as WEEKLY_ALL
from marketing_expansion.adapter import MarketingExpansion
from stage_a_candidate.v1.adapter import TOOLS as STAGE_A, Adapter as StageAAdapter, ReviewedSources

WEEKLY_NAMES = frozenset({"marketing_account_record_context", "marketing_account_record_create",
    "marketing_account_record_update", "marketing_account_setup_update", "marketing_task_checks_update",
    "marketing_test_creation_context", "marketing_test_create_draft"})
WEEKLY = tuple(t for t in WEEKLY_ALL if t.name in WEEKLY_NAMES)
TOOLS = WEEKLY + STAGE_A
BY_NAME = {t.name: t for t in TOOLS}
TOOL_SCOPES = {t.name: t.scope for t in TOOLS}
SCOPES = frozenset(TOOL_SCOPES.values())
NATIVE_CORE_FILES = frozenset({"mcp_stage_a.py", "test_reels.py", "mcp_admin_data.py", "funnels.py",
    "state.py", "fresh_accounts.py", "work_planning.py", "owner_workflow.py", "iterative_ofm.py",
    "usr_workflow.py", "carousel_ofm.py", "formal_repair.py", "config_loader.py", "reel_schedule.py",
    "cluster_intelligence.py"})


def role_allowed(p, name):
    if name not in BY_NAME or not p.marketing or p.tenant != "main":
        return False
    binding = (p.owner, p.role, p.task_owner_id)
    return binding == ("Vincent", "owner", "ceo") or (
        name == "marketing_task_checks_update" and binding == ("Eleanor", "member", "coo"))


def require_operation(p, name):
    if name not in BY_NAME:
        raise Fault("unknown_tool", "This operation is outside the nine-tool Marketing slice", 404)
    p.require(TOOL_SCOPES[name])
    if not p.allowed_tools or name not in p.allowed_tools:
        raise Fault("tool_not_granted", "This exact new Marketing tool was not consented", 403)
    if not role_allowed(p, name):
        raise Fault("forbidden", "Current Marketing tenant, mode and task-owner role rejected this operation", 403)


def supported(config, p, name):
    if name not in BY_NAME or config.get("enable_marketing_combined_candidate") is not True:
        return False
    if name not in config.get("approved_marketing_combined_tools", ()) or not p.allowed_tools or name not in p.allowed_tools:
        return False
    if name in WEEKLY_NAMES:
        enabled = config.get("enable_marketing_admin_expansion") is True
        approved = config.get("approved_marketing_admin_tools", ())
    else:
        enabled = config.get("enable_marketing_stage_a_candidate") is True
        approved = config.get("approved_stage_a_tools", ())
    return enabled and name in approved and role_allowed(p, name) and TOOL_SCOPES[name] in p.scopes


def authorize_operation(auth, request):
    if set(request) != {"authorization", "scope", "name"}:
        raise Fault("invalid_arguments", "New Marketing scopes require an exact private operation check", 400)
    name = request["name"]
    if name not in BY_NAME or TOOL_SCOPES[name] != request["scope"]:
        raise Fault("invalid_arguments", "The exact new operation and scope do not match", 400)
    p = auth.authenticate(request["authorization"])
    require_operation(p, name)
    return {"subject": p.subject, "owner": p.owner, "self_account_id": p.self_account_id,
            "tenant": p.tenant, "role": p.role, "task_owner_id": p.task_owner_id,
            "scope": request["scope"], "name": name}


class Adapter:
    def __init__(self, backend):
        self.backend = backend
        # Gateway delegates every one of these tools, including read contexts.
        # A native worker additionally pins all fifteen exact native dependencies.
        check = None
        if not backend.write_client:
            check = ReviewedSources(backend.marketing_root, backend.config.get("combined_native_pins", {}))
        self.weekly = MarketingExpansion(backend, source_check=check)
        self.stage_a = StageAAdapter(backend, source_check=check)

    def call(self, name, p, args):
        require_operation(p, name)
        if not supported(self.backend.config, p, name):
            raise Fault("activation_required", "The exact combined Marketing capability is inactive", 403)
        return (self.weekly if name in WEEKLY_NAMES else self.stage_a).call(name, p, args)


def install(catalog):
    cfg = catalog.backend.config
    if cfg.get("enable_marketing_combined_candidate") is not True:
        return 0
    if (cfg.get("enable_marketing_admin_expansion") is not True or cfg.get("enable_marketing_stage_a_candidate") is not True or
            set(cfg.get("approved_marketing_combined_tools", ())) != set(BY_NAME) or
            set(cfg.get("approved_marketing_admin_tools", ())) != set(WEEKLY_NAMES) or
            set(cfg.get("approved_stage_a_tools", ())) != {t.name for t in STAGE_A}):
        raise ValueError("The combined candidate requires exactly the reviewed nine-tool registration")
    adapter = Adapter(catalog.backend)
    for t in TOOLS:
        if t.name in catalog.tools:
            raise ValueError("A new Marketing tool collides with the current catalog")
        catalog.add(t.name, t.description, t.schema, t.scope,
            lambda p, a, name=t.name: adapter.call(name, p, a),
            read_only=t.read_only, destructive=t.destructive, open_world=False)
    return len(TOOLS)
