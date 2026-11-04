"""Future private-worker adapter; inactive and explicit-tool-allowlisted by default."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
from pathlib import Path

from hole_mcp.security import Fault
from hole_mcp.task_origin import task_origin

from .bridge_drafts import DraftError, DraftStore
from .catalog import BY_NAME


class ReviewedSources:
    """Fixed operator paths and exact reviewed bytes; no caller-supplied pins."""
    def __init__(self, root, pins):
        self.root = Path(root).resolve()
        self.pins = dict(pins)
        required = {"core/" + name for name in ("mcp_admin_data.py", "funnels.py", "fresh_accounts.py",
            "state.py", "owner_workflow.py", "work_planning.py", "iterative_ofm.py", "usr_workflow.py",
            "carousel_ofm.py", "formal_repair.py", "config_loader.py", "test_reels.py", "reel_schedule.py")}
        if set(self.pins) != required or any(not isinstance(v, str) or len(v) != 64 for v in self.pins.values()):
            raise ValueError("The complete reviewed native expansion source pins are required")

    def __call__(self):
        for relative, expected in self.pins.items():
            path = (self.root / relative).resolve()
            if not path.is_relative_to(self.root):
                raise Fault("source_version_changed", "A reviewed source escaped its fixed application root", 503)
            try:
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                raise Fault("source_version_changed", "A reviewed native source is unavailable; no write was attempted", 503) from None
            if actual != expected:
                raise Fault("source_version_changed", "Native source changed; reverify this inactive expansion before use", 503)


class MarketingExpansion:
    def __init__(self, backend, *, source_check=None, draft_store=None):
        self.backend = backend
        self.source_check = source_check
        self.drafts = draft_store

    @property
    def enabled(self):
        return self.backend.config.get("enable_marketing_admin_expansion") is True

    def _authorized(self, name, principal):
        tool = BY_NAME.get(name)
        if tool is None:
            raise Fault("unknown_tool", "This operation is outside the fixed Marketing expansion", 404)
        principal.require(tool.scope)
        allowed = self.backend.config.get("approved_marketing_admin_tools", [])
        if not self.enabled:
            raise Fault("activation_required", "This Marketing expansion is prepared but has not been activated", 403)
        if name not in allowed or principal.allowed_tools is None or name not in principal.allowed_tools:
            raise Fault("tool_not_granted", "This exact new tool requires its own approved allowlist entry", 403)
        if not principal.marketing or principal.tenant != "main":
            raise Fault("forbidden", "This operation is restricted to the authenticated main Marketing workspace", 403)
        if name == "marketing_task_checks_update":
            if (principal.owner, principal.task_owner_id, principal.role) not in {
                    ("Vincent", "ceo", "owner"), ("Eleanor", "coo", "member")}:
                raise Fault("forbidden", "A verified personal task-owner binding is required", 403)
        elif (principal.owner, principal.task_owner_id, principal.role) != ("Vincent", "ceo", "owner"):
            raise Fault("forbidden", "Only the existing main-agency owner may use this administrative data tool", 403)
        self.backend._market(principal)  # Current SSO/session/mode verification.
        return tool

    def _native(self):
        cfg = self.backend.config
        if not cfg.get("native_write_worker") or not cfg.get("attested_write_worker") or self.source_check is None:
            raise Fault("activation_required", "This expansion needs the reviewed private worker and native source pins", 403)
        self.source_check()
        native = self.backend._m("mcp_admin_data")
        if getattr(native, "CONTRACT_VERSION", None) != "marketing-admin-data.v1":
            raise Fault("native_contract_required", "The reviewed native admin-data contract has not been installed", 503)
        return native

    @staticmethod
    def _actor(native, p):
        return native.Actor(p.tenant, p.subject, p.owner, p.role, p.task_owner_id)

    def _readiness(self, row, campaigns):
        fresh = self.backend._m("fresh_accounts")
        view = fresh._view(row)
        required = [c for c in view["checks"] if c.get("required_for_qualification", True)]
        missing = [{"id": c["id"], "label": c["label"], "group": c["group"]} for c in required if not c["confirmed"]] if view["enrolled"] else []
        cooldown = view.get("cooldown") or {}
        tests = [c for c in campaigns if c.get("profile_id") == row["id"] and c.get("evidence_domain", "reel") == "reel" and not c.get("archived")]
        has_qualification = any(c.get("ofm_stage") == "account_qualification" for c in tests)
        ready = view["status"]["qualification_ready"]
        return {"account_id": row["id"], "handle": row.get("ig_handle"), "label": row.get("label"), "fresh_enrolled": view["enrolled"],
                "qualification_ready": ready, "missing_check_ids": [m["id"] for m in missing], "missing_checks": missing,
                "cooldown_ready": cooldown.get("ready", True) if view["enrolled"] else None, "cooldown_ready_at": cooldown.get("ready_at"),
                "has_qualification_test": has_qualification,
                "can_create_draft": bool(ready and not has_qualification),
                "next_allowed_action": (
                    "marketing_test_create_draft (one Preparing qualification Test, empty evidence)" if ready and not has_qualification else
                    "Use the existing qualification Test's native follow-up" if has_qualification else
                    "Record human-verified evidence for each missing check with marketing_account_setup_update (the connector never marks checks"
                    " done on its own)" + ("; confirm the actual cooldown start" if view["enrolled"] and not cooldown.get("ready", True) else "")
                    + ", then reread marketing_test_creation_context")}

    def _prerequisites(self):
        state, fresh = self.backend._m("state"), self.backend._m("fresh_accounts")
        with state.campaigns_lock():
            rows = [r for r in fresh._registry()["profiles"] if not r.get("archived") and not r.get("discarded")
                    and r.get("active") is not False and r.get("enabled") is not False]
            campaigns = state.read_campaigns_strict()["campaigns"]
            return [self._readiness(r, campaigns) for r in rows]

    def _blocked(self, profile_id):
        import json as _json
        state, fresh = self.backend._m("state"), self.backend._m("fresh_accounts")
        with state.campaigns_lock():
            row = next((r for r in fresh._registry()["profiles"] if r["id"] == profile_id), None)
            detail = self._readiness(row, state.read_campaigns_strict()["campaigns"]) if row else {"account_id": profile_id}
        detail = {"error": "qualification_prerequisites_missing", "test_created": False, **detail}
        return Fault("FRESH_ACCOUNT_NOT_READY", "Qualification Test not created: " + (detail.get("handle") or profile_id) + " has unfinished"
                     " launch-readiness checks (" + ", ".join(detail.get("missing_check_ids") or ["cooldown"]) + "). Next: "
                     + detail.get("next_allowed_action", "") + "\nDETAIL " + _json.dumps(detail, ensure_ascii=False), 409)

    def _bridge_revision(self):
        # The existing connector shim only permits fixed GET /api/config on the
        # existing loopback bridge. This module contains no PUT/POST bridge call.
        code, config = self.backend._m("bridge_admin").get_config()
        if code != 200 or not isinstance(config, dict) or type(config.get("revision")) is not int or config["revision"] < 1:
            raise Fault("bridge_unavailable", "The existing bridge configuration reference is unavailable", 503)
        return config["revision"]

    def call(self, name, p, args):
        tool = self._authorized(name, p)
        if self.backend.write_client:
            # All newly privileged contexts and data mutations stay in the fixed
            # private worker. The gateway cannot fall through to local writes.
            return self.backend.write_client.call(name, args)
        native = self._native()
        actor = self._actor(native, p)
        edit = {key: args[key] for key in ("expected_revision", "request_id", "reason") if key in args}
        try:
            guard = self.backend._read_context() if tool.read_only else nullcontext()
            with guard:
                if name == "marketing_account_record_context":
                    return native.account_context(actor=actor)
                if name == "marketing_account_record_create":
                    result = native.account_apply("create", args["account"], actor=actor, **edit)
                elif name == "marketing_account_record_update":
                    result = native.account_apply("update", args["patch"], account_id=args["account_id"], actor=actor, **edit)
                elif name == "marketing_test_creation_context":
                    context = native.test_create_context(actor=actor)
                    # 2026-10-18: expose each account's qualification prerequisites before any write.
                    return {**context, "accounts": self._prerequisites()}
                elif name == "marketing_test_create_draft":
                    result = native.test_create(args["test"], actor=actor, **edit)
                elif name == "marketing_account_setup_update":
                    state, fresh = self.backend._m("state"), self.backend._m("fresh_accounts")
                    with state.campaigns_lock():
                        row = next((r for r in fresh._registry()["profiles"] if r["id"] == args["account_id"]), None)
                        if row is None or row.get("archived") or row.get("discarded"):
                            raise Fault("account_ineligible", "Choose an active account in this workspace", 409)
                        result = fresh.apply(args["account_id"], "update", patch=args["patch"], **edit)
                elif name == "marketing_task_checks_update":
                    state, planner = self.backend._m("state"), self.backend._m("work_planning")
                    patch = {key: args[key] for key in ("done_checks", "status", "done_evidence") if key in args}
                    with state.campaigns_lock():
                        row = planner.view(task_id=args["task_id"])["task"]
                        # v201 (task_v201 D): the owner identity (ceo = Vincent; every Grok bot's connection) may tick
                        # any card's checks, as X2 lets it edit any card; closing with evidence ticks the checks still
                        # open (the Chief of Staff closes any card with evidence). Other identities: own cards only.
                        owner_id = p.tenant == "main" and p.role == "owner" and p.task_owner_id == "ceo"
                        if row.get("owner") != p.task_owner_id and not owner_id:
                            raise Fault("forbidden", "Only the authenticated person's own task can change", 403)
                        ev = str(patch.get("done_evidence") or row.get("done_evidence") or "")
                        if owner_id and patch.get("status") == "done" and ev.strip():
                            checks = [{"text": c["text"], "done": bool(c.get("done"))} for c in (patch.get("done_checks") or row.get("done_checks") or [])]
                            left = [c["text"] for c in checks if not c["done"]]
                            if left:
                                patch["done_checks"] = [{"text": c["text"], "done": True} for c in checks]
                                patch["done_evidence"] = (ev + "\n[v201: closed with evidence by the owner identity; checks ticked on close: "
                                                          + "; ".join(left) + "]")[-8000:]
                        with task_origin(planner, p, args):
                            result = planner.apply("update", task_id=args["task_id"], patch=patch, **edit)
                elif name.startswith("marketing_bridge_draft_"):
                    if self.drafts is None:
                        raise Fault("activation_required", "The separate private draft store has not been approved and initialized", 403)
                    if name == "marketing_bridge_draft_detail":
                        return self.drafts.detail(actor, args["draft_id"])
                    revision = self._bridge_revision()
                    if name == "marketing_bridge_draft_context":
                        return self.drafts.context(actor, revision)
                    state, fresh = self.backend._m("state"), self.backend._m("fresh_accounts")
                    with state.campaigns_lock():
                        profiles = fresh._registry()["profiles"]
                        def allowed(account_id):
                            row = next((r for r in profiles if r["id"] == account_id), None)
                            return bool(row and not row.get("archived") and not row.get("discarded") and row.get("active") is not False and row.get("enabled") is not False)
                        result = self.drafts.save("create" if name.endswith("_create") else "update", args,
                            actor=actor, native_revision=revision, account_allowed=allowed)
                else:
                    raise Fault("unknown_tool", "The fixed dispatch has no matching operation", 404)
            with self.backend.cache_lock:
                self.backend.cache.clear()
            return result
        except Fault:
            raise
        except (native.AdminError, DraftError, ValueError) as exc:
            if name == "marketing_test_create_draft" and getattr(exc, "code", None) == "FRESH_ACCOUNT_NOT_READY":
                raise self._blocked(args["test"]["profile_id"]) from None
            # 2026-10-18: pass the native (non-secret) reason through, e.g. which launch-readiness
            # checks are still missing; the generic text alone left the owner guessing.
            detail = " ".join(str(exc).split())[:600]
            raise Fault(getattr(exc, "code", "native_edit_rejected"),
                "The native Marketing data operation rejected this request (" + detail + "); no provider operation was performed",
                getattr(exc, "status", 400)) from None
