"""Strict fixed tool declarations for the inactive Marketing expansion.

No caller selects an endpoint, file, module, table, SQL expression, credential,
tenant, actor, publication action, external-account signup, or Test result.
"""
from __future__ import annotations

from dataclasses import dataclass


def obj(properties, required=(), **limits):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False, **limits}


ID = {"type": "string", "pattern": r"^[A-Za-z0-9_.:@-]{1,160}$"}
REV = {"type": "string", "pattern": r"^[a-f0-9]{64}$"}
DATE = {"type": "string", "format": "date", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
EDIT = {"expected_revision": REV,
    "request_id": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{1,120}$"},
    "reason": {"type": "string", "minLength": 1, "maxLength": 500}}
REQUIRED = list(EDIT)
SHORT = {"type": "string", "maxLength": 240}
REQUIRED_SHORT = {**SHORT, "minLength": 1}
STRING_IDS = {"type": "array", "items": ID, "maxItems": 100, "uniqueItems": True}
ACCOUNT_FIELDS = {"label": REQUIRED_SHORT, "platform": {"enum": ["instagram", "facebook", "tiktok", "x", "threads"]},
    "ig_handle": SHORT, "fb_page_id": SHORT, "adspower_profile": SHORT, "analytics_source": SHORT,
    "zernio_account_id": SHORT, "oopsie_pages": STRING_IDS, "stacked_link_match": STRING_IDS,
    "destination_id": SHORT, "destination_label": SHORT}
CHECK_NAMES = ("identity_verified", "email_verified", "authenticator_2fa", "brand_profile", "tracked_destination",
    "account_status", "insights_ready", "tracking_ready", "existing_inputs", "cluster_format",
    "qualification_matrix", "schedule_read_ages")
CHECK = obj({"confirmed": {"type": "boolean"}, "evidence": {"type": "string", "maxLength": 2000}}, ["confirmed", "evidence"])
COOLDOWN = obj({"hours": {"type": "integer", "minimum": 24, "maximum": 48},
    "started_at": {"type": "string", "format": "date-time", "maxLength": 40},
    "confirmed_actual_start": {"const": True}}, ["hours", "started_at", "confirmed_actual_start"])
DONE_CHECKS = {"type": "array", "maxItems": 20,
    "items": obj({"text": {"type": "string", "minLength": 1, "maxLength": 240}, "done": {"type": "boolean"}}, ["text", "done"])}
HTTPS = {"type": "string", "format": "uri", "pattern": r"^https://\S+$", "maxLength": 2048}
IMAGE = {"type": "string", "pattern": r"^/(?!/)[a-zA-Z0-9_./-]+\.(svg|png|jpg|jpeg|webp)$", "maxLength": 300}
NULL_IMAGE = {"anyOf": [IMAGE, {"type": "null"}]}
LINK = obj({"id": {"type": "string", "pattern": r"^[a-z0-9_-]{1,32}$"},
    "title": {"type": "string", "minLength": 1, "maxLength": 80}, "image_path": NULL_IMAGE,
    "destination_url": {"anyOf": [HTTPS, {"type": "null"}]}, "visible": {"type": "boolean"}, "adult": {"type": "boolean"}},
    ["id", "title", "image_path", "destination_url", "visible", "adult"])
SOCIAL = obj({"id": {"type": "string", "pattern": r"^[a-z0-9_-]{1,32}$"},
    "platform": {"enum": ["instagram", "tiktok", "x", "threads", "snapchat", "youtube", "telegram", "reddit", "twitch", "website"]},
    "url": {"anyOf": [HTTPS, {"type": "null"}]}, "followers": {"anyOf": [{"type": "integer", "minimum": 0, "maximum": 10000000000}, {"type": "null"}]},
    "visible": {"type": "boolean"}}, ["id", "platform", "url", "followers", "visible"])
BRIDGE_CONTENT = obj({"name": {"type": "string", "minLength": 1, "maxLength": 80},
    "handle": {"type": "string", "minLength": 1, "maxLength": 80}, "bio": {"type": "string", "maxLength": 300},
    "photo_path": IMAGE, "banner_path": NULL_IMAGE, "links": {"type": "array", "items": LINK, "maxItems": 24},
    "socials": {"type": "array", "items": SOCIAL, "maxItems": 12},
    "style": obj({"theme": {"enum": ["light", "dark"]}, "accent": {"type": "string", "pattern": r"^#[a-fA-F0-9]{6}$"},
        "avatar_overlap": {"type": "boolean"}, "show_followers": {"type": "boolean"}}, ["theme", "accent", "avatar_overlap", "show_followers"]),
    "public_preview": obj({"title": {"type": "string", "minLength": 1, "maxLength": 200},
        "description": {"type": "string", "minLength": 1, "maxLength": 500}, "image_path": NULL_IMAGE}, ["title", "description", "image_path"])}, minProperties=1)


@dataclass(frozen=True)
class Definition:
    name: str
    scope: str
    schema: dict
    description: str
    read_only: bool = False
    destructive: bool = False


DEFINITIONS = (
    Definition("marketing_account_record_context", "marketing.accounts.records.write", obj({}),
        "Read the native account-registry revision and local creation contract. No account, setup or provider is changed.", True),
    Definition("marketing_account_record_create", "marketing.accounts.records.write",
        obj({**EDIT, "account": obj({**ACCOUNT_FIELDS, "id": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9_]{0,47}$"},
            "account_origin": {"enum": ["fresh", "existing"]}}, ["id", "label"])}, REQUIRED + ["account"]),
        "Create one local Marketing account RECORD through native schema validation, with an atomic revision, audit and retry receipt. Does not sign up, log in, connect a provider, mark Fresh checks done or qualify the account."),
    Definition("marketing_account_record_update", "marketing.accounts.records.write",
        obj({**EDIT, "account_id": ID, "patch": obj(ACCOUNT_FIELDS, minProperties=1)}, REQUIRED + ["account_id", "patch"]),
        "Edit named non-secret metadata on an active local account record. Preserve unknown manual fields, identity, archive and qualification. Changed Fresh evidence is invalidated by the native validator.", destructive=True),
    Definition("marketing_account_setup_update", "marketing.accounts.setup.write",
        obj({**EDIT, "account_id": ID, "patch": obj({"checks": obj({name: CHECK for name in CHECK_NAMES}, minProperties=1),
            "cooldown": {"anyOf": [COOLDOWN, {"type": "null"}]}}, minProperties=1)}, REQUIRED + ["account_id", "patch"]),
        "Record explicitly supplied Fresh checklist evidence and/or an actual elapsed cooldown in one native atomic update. Null clears the cooldown. Does not perform login, 2FA setup, account qualification or a provider operation.", destructive=True),
    Definition("marketing_task_checks_update", "marketing.tasks.checks.write",
        obj({**EDIT, "task_id": ID, "done_checks": DONE_CHECKS,
            "status": {"enum": ["planned", "in_progress", "blocked", "waiting", "done", "cancelled"]},
            "done_evidence": {"type": "string", "maxLength": 8000}}, REQUIRED + ["task_id", "done_checks"]),
        "Update defined completion checks on the authenticated person's own Marketing task, optionally recording status/evidence in the same atomic edit. Cannot assign another owner or edit another person's task.", destructive=True),
    Definition("marketing_test_creation_context", "marketing.tests.drafts.write", obj({}),
        "Read the native account/Test/parent-card snapshot revision before creating a local Preparing qualification draft. Does not refresh, launch, score or create work.", True),
    Definition("marketing_test_create_draft", "marketing.tests.drafts.write",
        obj({**EDIT, "test": obj({"profile_id": ID, "name": REQUIRED_SHORT,
            "owner_instruction": {"type": "string", "minLength": 1, "maxLength": 2000},
            "genotype_v1": {"type": "string", "maxLength": 2000}, "planned_start": {"anyOf": [DATE, {"type": "null"}]},
            "test_timezone": {"type": "string", "minLength": 1, "maxLength": 100}}, ["profile_id", "name", "owner_instruction"])}, REQUIRED + ["test"]),
        "Only on the owner's exact instruction, declare their agreed local Preparing qualification Test with an empty evidence bucket. Record the instruction in the native audit. Selection/evidence/next steps remain collaborative. No autonomous experiment selection, launch, scoring, qualification decision, stage advancement, baseline fabrication, generation, publication or provider refresh."),
    Definition("marketing_bridge_draft_context", "marketing.bridge.drafts.read", obj({}),
        "Read the connector's private draft revision and the current native bridge configuration revision. This creates no draft and never publishes.", True),
    Definition("marketing_bridge_draft_detail", "marketing.bridge.drafts.read", obj({"draft_id": ID}, ["draft_id"]),
        "Read one private connector bio-page draft. It is not a published page and still requires native validation before a separately authorized publication.", True),
    Definition("marketing_bridge_draft_create", "marketing.bridge.drafts.write",
        obj({**EDIT, "account_id": ID, "page_id": {"type": "string", "pattern": r"^[a-z0-9_-]{1,64}$"},
            "base_config_revision": {"type": "integer", "minimum": 1}, "content": BRIDGE_CONTENT},
            REQUIRED + ["account_id", "page_id", "base_config_revision", "content"]),
        "Create a private durable bio-page content draft only, tied to an existing main-agency account and current bridge revision. Does not create a public page, modify routing/protection/credentials, upload media or publish."),
    Definition("marketing_bridge_draft_update", "marketing.bridge.drafts.write",
        obj({**EDIT, "draft_id": ID, "base_config_revision": {"type": "integer", "minimum": 1}, "patch": BRIDGE_CONTENT},
            REQUIRED + ["draft_id", "base_config_revision", "patch"]),
        "Edit named content fields of a private durable bio-page draft. Preserve omitted draft fields. No public publication, protection, domain, route, media-upload or provider change.", destructive=True),
)
BY_NAME = {item.name: item for item in DEFINITIONS}


def install(catalog, adapter):
    """Future integration point; the default inactive candidate registers nothing."""
    if not adapter.enabled:
        return 0
    for tool in DEFINITIONS:
        catalog.add(tool.name, tool.description, tool.schema, tool.scope,
            lambda p, a, name=tool.name: adapter.call(name, p, a),
            read_only=tool.read_only, destructive=tool.destructive, open_world=False)
    return len(DEFINITIONS)
