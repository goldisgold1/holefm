"""PC worker: runs only jobs addressed to its own PC, with checks before every run.

Order per job: check HoleOS task + approval -> reread and pin instructions -> execute
(with progress, cancel checks and checkpoints) -> return files -> report.
A restart resumes from the checkpoint; finished steps are never executed twice.
"""
import json
from pathlib import Path

from . import contract, instructions
from .broker import LeaseLost, new_worker_id
from .executor import AgentUnavailable, Cancelled, ClaudeBlocked


class Worker:
    def __init__(self, pc_id, broker, holeos, executor, project_root, work_root):
        self.pc_id = pc_id
        self.worker_id = new_worker_id(pc_id)
        self.broker, self.holeos = broker, holeos
        # One agent, or {"claude": ..., "codex": ...}: the job's executor field picks; job.fallback lists the
        # agents that may take over (in order) when the chosen one cannot run on this PC.
        self.executors = executor if isinstance(executor, dict) else {"claude": executor}
        self.executor = self.executors.get("claude") or next(iter(self.executors.values()))
        self.project_root, self.work_root = Path(project_root), Path(work_root)

    def run_once(self):
        self.broker.heartbeat(self.pc_id)
        job = self.broker.claim(self.pc_id, self.worker_id)
        if job is None:
            return self.deliver_message()
        try:
            return self._process(job)
        except LeaseLost:
            return "lease_lost"

    # ---------------------------------------------------------------------------------------
    def _process(self, row):
        job, ckpt = row["payload"], dict(row["checkpoint"])
        job_id = job["job_id"]
        if job["target_pc"] != self.pc_id:                       # belt and braces: never run others' jobs
            raise LeaseLost(job_id)
        ckpt.setdefault("done", [])

        problem = self._check_task(job)
        if problem:
            return self._finish(job_id, "blocked", {"reason": "stale_task_state", "details": problem})

        try:
            versions = instructions.pin(self.project_root, job)
        except instructions.InstructionStop as stop:
            return self._finish(job_id, "blocked", {"reason": stop.code, "details": stop.details})
        if ckpt.get("instruction_versions") and ckpt["instruction_versions"] != versions:
            # Instructions changed while the job was interrupted: stop instead of mixing versions.
            return self._finish(job_id, "blocked", {"reason": "instructions_changed_during_job",
                                                    "details": "rerun with a new job"})
        ckpt["instruction_versions"] = versions
        self.broker.renew(job_id, self.worker_id, "running", ckpt)
        self.broker.event(job_id, "progress", {"message": f"instructions pinned ({len(versions['files'])} files, "
                                                          f"methodology {job['instructions']['methodology']['revision_id']})"})

        outdir = self.work_root / job_id / "output"

        def progress(step, message):
            ckpt["done"].append(step)
            cancel = self.broker.renew(job_id, self.worker_id, "running", ckpt)
            self.broker.event(job_id, "progress", {"message": message})
            return cancel

        if self.broker.renew(job_id, self.worker_id, "running", ckpt):
            return self._finish(job_id, "cancelled", {"reason": "cancel requested before execution"})
        paused_before = self._paused_at(job_id)
        try:
            self._run_with_fallback(job, ckpt, outdir, progress)
        except AgentUnavailable as stop:
            return self._finish(job_id, "blocked", {"reason": "agent_unavailable", "details": str(stop),
                                                    "executor": ckpt.get("executor")})
        except ClaudeBlocked as stop:
            return self._finish(job_id, "blocked", {"reason": "claude_blocked", "details": str(stop)})
        except Cancelled as stop:
            return self._finish(job_id, "cancelled", {"reason": "cancel requested", "stopped_after": str(stop),
                                                      "partial_files": sorted(p.name for p in outdir.glob("*"))})
        except Exception as error:                                # executor failure, not a crash
            return self._finish(job_id, "failed", {"reason": type(error).__name__, "details": str(error)})

        # The run must not have changed any instruction it was given (skills, rules, methodology).
        try:
            after = instructions.pin(self.project_root, job)
        except instructions.InstructionStop as stop:
            after = {"error": stop.code}
        if after != versions:
            return self._finish(job_id, "failed", {"reason": "instructions_modified_during_job",
                                                   "details": "instruction files changed while the job ran"})

        # A last chance to honour a cancel that arrived during the final step.
        if self.broker.renew(job_id, self.worker_id, "running", ckpt):
            return self._finish(job_id, "cancelled", {"reason": "cancel requested", "partial_files": []})
        problem = self._check_task(job)
        if problem:
            return self._finish(job_id, "blocked", {"reason": "stale_task_state", "details": problem})

        if self._paused_at(job_id) != paused_before:             # Claude stopped at an approval gate
            ckpt["done"] = [d for d in ckpt["done"] if d != "claude-run"]
            self.broker.renew(job_id, self.worker_id, "running", ckpt)
            return self._finish(job_id, "waiting", {"reason": "waiting_for_approval",
                                                    "details": "Claude paused at an approval gate; a decision resumes it"})
        state, report = self._complete(job, outdir, versions,
                                       lambda path: self.broker.store_artifact(job_id, self.worker_id, path), ckpt)
        return self._finish(job_id, state, report)

    def agent_for(self, job, ckpt=None):
        """The agent running this job on this PC: the one that took over after a fallback, else the job's choice."""
        name = (ckpt or {}).get("executor") or job.get("executor") or "claude"
        return name, self.executors.get(name)

    def _run_with_fallback(self, job, ckpt, outdir, progress):
        job_id = job["job_id"]
        chain = [job.get("executor") or "claude"] + [a for a in job.get("fallback") or [] if a != job.get("executor")]
        start = chain.index(ckpt["executor"]) if ckpt.get("executor") in chain else 0
        reasons = []
        for name in chain[start:]:
            agent = self.executors.get(name)
            if agent is None:
                reasons.append(f"{name}: not set up on this PC")
                continue
            if name != ckpt.get("executor"):
                if ckpt.get("executor") or reasons:            # a fallback: say so on the board and the job page
                    why = "; ".join(reasons)[-300:]
                    self.broker.event(job_id, "fallback", {"from": ckpt.get("executor") or chain[0], "to": name,
                                                           "reason": why, "message": f"{name} takes over: {why}"})
                ckpt["executor"] = name
                self.broker.renew(job_id, self.worker_id, "running", ckpt)
                self.broker.event(job_id, "progress", {"message": f"agent: {name}"})
            if hasattr(agent, "stream_to"):                    # live activity for the jobs pages
                agent.stream_to = lambda message: self.broker.event(job_id, "activity", {"message": message})
            try:
                return agent.run(job, outdir, set(ckpt["done"]), progress)
            except AgentUnavailable as error:
                reasons.append(f"{name} unavailable ({str(error)[:160]})")
        raise AgentUnavailable("; ".join(reasons) or "no agent available")

    def _paused_at(self, job_id):
        info = self.broker.pause_info(job_id) if hasattr(self.broker, "pause_info") else None
        return (info or {}).get("paused_at")

    def _complete(self, job, outdir, versions, store, ckpt=None):
        """Check deliverables, store them and build the report. Returns (state, result)."""
        job_id = job["job_id"]
        agent_name, agent = self.agent_for(job, ckpt)
        missing = [d for d in job["deliverables"] if not (outdir / d).is_file()]
        if missing:
            return "failed", {"reason": "deliverables_missing", "details": missing}
        files = [store(outdir / d) for d in job["deliverables"]]
        # owner 2026-10-22: finished masters and RVs always reach the bridge (the Finished Reels page), even when the job
        # listed only its notes and reports as deliverables
        import re as _re
        listed = set(job["deliverables"])
        for v in sorted(outdir.glob("*.mp4")):
            if v.name not in listed and _re.search(r"[-_](master|RV\d+)([-_]final)?\.mp4$", v.name):
                files.append(store(v))
        notes = outdir / "claude-notes.md"                 # live runs: versions used, open questions
        if notes.is_file() and "claude-notes.md" not in job["deliverables"]:
            files.append(store(notes))
        report = {
            "schema": "reels-worker-report.v1", "job_id": job_id, "outcome": "complete",
            "pc": self.pc_id, "task_id": job["task_id"], "test_id": job.get("test_id"),
            "base_task_revision": job["base_task_revision"], "brief_sha256": job["brief"]["sha256"],
            "instruction_versions": versions, "files": files, "missing_inputs": [],
            "executor": agent_name,
            "claude_session": ({"session_id": agent.session_id(job), "folder": str(outdir.parent),
                                "resume": (f'cd "{outdir.parent}" && claude --resume {agent.session_id(job)}'
                                           if agent_name == "claude" else f'cd "{outdir.parent}" && codex resume')}
                               if hasattr(agent, "session_id") else None),
            "summary": f"{len(files)} deliverable(s) prepared; nothing published, paid or written to HoleOS.",
        }
        report_path = outdir.parent / "report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report"] = store(report_path)
        return "completed", report

    def deliver_message(self):
        """Hand a chat message from the jobs page to that job's Claude session; return the new files."""
        if not hasattr(self.broker, "claim_message"):
            return None
        claimed = self.broker.claim_message(self.pc_id, self.worker_id)
        if not claimed:
            return None
        msg, row = claimed["message"], claimed["job"]
        job = row["payload"]
        waiting = row["state"] == "waiting"
        paused_before = self._paused_at(job["job_id"]) if waiting else None
        outdir = self.work_root / job["job_id"] / "output"
        before = {p.name: p.stat().st_mtime for p in outdir.glob("*")} if outdir.is_dir() else {}
        ckpt = row.get("checkpoint") or {}
        name, agent = self.agent_for(job, ckpt)
        if agent is None or not hasattr(agent, "followup"):
            self.broker.finish_message(msg["id"], self.worker_id, "failed", f"{name} is not set up on this PC")
            return "reply failed"
        if hasattr(agent, "stream_to"):
            agent.stream_to = lambda m: self.broker.event(job["job_id"], "activity", {"message": m})
        try:
            answer = agent.followup(job, outdir, msg["text"], msg["by"])
        except Exception as error:
            self.broker.finish_message(msg["id"], self.worker_id, "failed", f"{type(error).__name__}: {error}")
            return "reply failed"
        changed = [p for p in outdir.glob("*") if p.is_file() and before.get(p.name) != p.stat().st_mtime]
        stored = []
        for path in changed:
            try:
                stored.append(self.broker.store_artifact_any(job["job_id"], path)["name"])
            except Exception:
                pass
        self.broker.finish_message(msg["id"], self.worker_id, "done",
                                   (f"files updated: {', '.join(stored)}. " if stored else "") + answer[:400])
        if waiting and msg.get("by") == "gates" and self._paused_at(job["job_id"]) == paused_before:
            # Resumed after a gate decision and did not pause again: the job is done, so close it like a normal run.
            # A person's chat message only gets an answer; the job stays at its gate (2026-10-20: IG10 v2 closed early).
            versions = ckpt.get("instruction_versions") or {}
            state, report = self._complete(job, outdir, versions,
                                           lambda path: self.broker.store_artifact_any(job["job_id"], path), ckpt)
            self.broker.finish_waiting(job["job_id"], state, report)
            return "replied+" + state
        return "replied"

    def _check_task(self, job):
        if hasattr(self.holeos, "check_job"):          # live: the server checks HoleOS for us
            return self.holeos.check_job(job)
        task = self.holeos.get_task(job["task_id"])
        if task is None:
            return f"task {job['task_id']} no longer exists in HoleOS"
        if task["status"] in ("cancelled", "done", "archived"):
            return f"task is {task['status']} in HoleOS"
        if task["revision"] != job["base_task_revision"]:
            return f"task changed in HoleOS ({job['base_task_revision']} -> {task['revision']}); dot must re-approve"
        if (task.get("test_id") or None) != (job.get("test_id") or None):
            return f"Test id differs: job {job.get('test_id')} vs HoleOS {task.get('test_id')}"
        approval = self.holeos.get_approval(job["brief"]["approval"]["record_id"])
        if not contract.approval_matches(approval, job):
            return "no matching HoleOS approval for this exact brief, task revision and approver"
        return None

    def _finish(self, job_id, state, result):
        self.broker.finish(job_id, self.worker_id, state, result)
        return state
