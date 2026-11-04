"""HoleOS (shared source of truth) as the bridge sees it.

The dry run uses MockHoleOS. A live adapter would read through the hole.fm connector
(self_* / company task reads, Marketing readiness) and is deliberately not included:
the bridge never writes real tasks in this prototype.
"""
import copy


class StaleWrite(Exception):
    """A result based on an old task revision may not overwrite a newer shared decision."""


class MockHoleOS:
    def __init__(self):
        self.tasks = {}
        self.approvals = {}
        self.readiness = {}
        self.proposals = []

    # ---- fixtures ----
    def add_task(self, task_id, owner, revision, test_id=None, status="open", title=""):
        self.tasks[task_id] = {"task_id": task_id, "owner": owner, "revision": revision,
                               "test_id": test_id, "status": status, "title": title}

    def approve(self, record_id, task_id, brief_sha, approved_by, revision):
        """An approval recorded in HoleOS by the named person (not a Slack message)."""
        self.approvals[record_id] = {"record_id": record_id, "task_id": task_id, "brief_sha256": brief_sha,
                                     "approved_by": approved_by, "task_revision": revision}

    def change_task(self, task_id, **fields):
        task = self.tasks[task_id]
        task.update(fields)
        task["revision"] = fields.get("revision", _bump(task["revision"]))

    # ---- reads used by dot and workers ----
    def get_task(self, task_id):
        return copy.deepcopy(self.tasks.get(task_id))

    def get_approval(self, record_id):
        return copy.deepcopy(self.approvals.get(record_id))

    def account_readiness(self, account_id):
        return copy.deepcopy(self.readiness.get(account_id, {"complete": False, "missing": ["unknown account"]}))

    # ---- the only write: a proposal attached to a task, guarded by revision ----
    def propose(self, task_id, base_revision, proposal):
        task = self.tasks[task_id]
        if task["revision"] != base_revision:
            raise StaleWrite(f"{task_id} is at {task['revision']}, result was based on {base_revision}")
        self.proposals.append({"task_id": task_id, "base_revision": base_revision, **proposal})


def _bump(revision):
    head, _, n = revision.rpartition("-")
    return f"{head}-{int(n) + 1}" if n.isdigit() else revision + "-1"
