"""Workflow display only: never scores a KPI, changes a clock, or publishes."""

WORKFLOW_STATUSES = ("auto", "preparing", "ready_for_launch", "in_progress")
WORKFLOW_LABELS = {"planned": "Preparing", "ready": "Ready for launch", "in_progress": "In progress", "failed": "Failed"}


def workflow(camp: dict, first_published=None, row_states=()) -> dict:
    setting = camp.get("workflow_status") or "auto"
    if setting not in WORKFLOW_STATUSES:
        setting = "auto"
    read = camp.get("qualification_read") or {}
    published = bool(first_published or camp.get("first_published_at") or
                     (camp.get("qualification_schedule") or {}).get("first_published_at") or
                     any(r.get("published_at") for r in read.get("rows") or []) or
                     any(state and state != "planned" for state in row_states))
    if camp.get("failed"):
        failed = camp["failed"]
        return {"phase": "failed", "reason": failed.get("reason"), "at": failed.get("at"),
                "workflow_status": setting, "source": "manual"}
    if setting == "ready_for_launch" and published:
        phase, source = "in_progress", "automatic"
    elif setting != "auto":
        phase, source = {"preparing": "planned", "ready_for_launch": "ready", "in_progress": "in_progress"}[setting], "manual"
    else:
        phase, source = ("in_progress" if published else "planned"), "automatic"
    return {"phase": phase, "reason": None, "at": None, "workflow_status": setting, "source": source}
