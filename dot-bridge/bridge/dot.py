"""dot's side: turn an approved HoleOS task into a job, then review what comes back."""
import datetime
import hashlib
from pathlib import Path

from . import contract
from .holeos import StaleWrite


class NeedsApproval(Exception):
    pass


class Dot:
    def __init__(self, broker, holeos, clock_date=None):
        self.broker, self.holeos = broker, holeos
        self.clock_date = clock_date or (lambda: datetime.date.today().strftime("%Y%m%d"))

    def create_job(self, *, owner, workstream, task_id, target_pc, brief_text, approval_record_id,
                   plan, deliverables, instruction_files, methodology_revision, slug, requested_via=None,
                   app_mcp_tools=(), kling_mcp_tools=()):
        """`target_pc` has no default: the human must name the PC. `requested_via` (the Slack user)
        is recorded for context only and is never treated as approval."""
        task = self.holeos.get_task(task_id)
        if task is None:
            raise contract.ContractError("task", f"{task_id} is not in HoleOS")
        job = {
            "schema": contract.SCHEMA,
            "job_id": f"job-{self.clock_date()}-{slug}",
            "task_id": task_id, "test_id": task.get("test_id"),          # IDs come from HoleOS unchanged
            "target_pc": target_pc, "human_owner": owner, "workstream": workstream,
            "base_task_revision": task["revision"],
            "brief": {"text": brief_text, "sha256": contract.sha256_text(brief_text),
                      "approval": {"system": "holeos", "record_id": approval_record_id}},
            "instructions": {"files": instruction_files,
                             "methodology": {"doc_id": contract.METHODOLOGY_DOC, "tabs": contract.METHODOLOGY_TABS,
                                             "revision_id": methodology_revision}},
            "plan": plan, "deliverables": deliverables,
            "permissions": {k: False for k in contract.FORBIDDEN}
                           | {"paid_media": False, "max_spend_usd": 0, "generation_route": "app_mcp", "app_mcp_tools": list(app_mcp_tools),
                              "kling_mcp_tools": list(kling_mcp_tools)},
            "requested_via": requested_via,
        }
        if not contract.approval_matches(self.holeos.get_approval(approval_record_id), job):
            raise NeedsApproval(f"{owner} (or the agency owner) must approve this exact brief on task "
                                f"{task_id} in HoleOS; a Slack message is not enough")
        self.broker.submit(job)
        return job

    def review(self, job_id):
        """Check the returned work before anyone relies on it. Returns (ok, notes)."""
        row = self.broker.job(job_id)
        notes = []
        if row["state"] != "completed":
            notes.append(f"job is {row['state']}, not completed")
            return self._verdict(job_id, False, notes)
        job, result = row["payload"], row["result"]
        if result.get("task_id") != job["task_id"] or result.get("test_id") != job.get("test_id"):
            notes.append("report changed the task or Test id")
        if result.get("brief_sha256") != job["brief"]["sha256"]:
            notes.append("report is for a different brief")
        if result.get("pc") != job["target_pc"]:
            notes.append("work ran on a different PC than requested")
        versions = result.get("instruction_versions") or {}
        if not versions.get("files") or set(versions.get("methodology", {})) < {"iterative", "20k"}:
            notes.append("instruction versions were not recorded")
        stored = {a["name"]: a for a in self.broker.artifacts(job_id)}
        for name in job["deliverables"]:
            art = stored.get(name)
            if not art:
                notes.append(f"{name} was not returned")
            elif not Path(art["path"]).is_file() or _sha(art["path"]) != art["sha256"]:
                notes.append(f"{name} is missing or changed after it was returned")
        return self._verdict(job_id, not notes, notes)

    def promote(self, job_id):
        """Attach accepted work to the HoleOS task as a proposal, only if HoleOS hasn't moved on."""
        row = self.broker.job(job_id)
        try:
            self.holeos.propose(row["task_id"], row["result"]["base_task_revision"],
                                {"job_id": job_id, "files": [a["path"] for a in self.broker.artifacts(job_id)]})
            return True, "attached to the HoleOS task as a proposal for the owner"
        except StaleWrite as stale:
            self.broker.event(job_id, "review", {"verdict": "not saved",
                                                 "note": f"HoleOS has newer decisions ({stale}); kept the shared version"})
            return False, str(stale)

    def next_step(self, job_id, account_id=None):
        """dot proposes; humans decide. Qualification Tests wait for a complete readiness checklist."""
        row = self.broker.job(job_id)
        job = row["payload"]
        if job["workstream"] == "qualification" and job["plan"].get("creates_test"):
            ready = self.holeos.account_readiness(account_id or job["plan"].get("account_id"))
            if not ready["complete"]:
                return {"action": "wait", "why": "readiness checklist incomplete", "missing": ready["missing"]}
            return {"action": "ask_owner", "why": "ready to create the qualification Test (owner approves in HoleOS)"}
        return {"action": "ask_owner", "why": "review the returned files and approve the next brief"}

    def _verdict(self, job_id, ok, notes):
        self.broker.event(job_id, "review", {"verdict": "accepted" if ok else "rejected",
                                             "note": "; ".join(notes) or "all checks passed"})
        return ok, notes


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
