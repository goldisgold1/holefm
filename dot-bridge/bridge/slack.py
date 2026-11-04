"""Turn bridge events into short updates in the main Slack channel (never threads)."""

MESSAGES = {
    "queued": "{job} queued for {pc} (owner {owner}).",
    "target_offline": "{job}: {pc} is offline. The job waits for {pc}; it will not move to another PC "
                      "unless a person retargets it.",
    "claimed": "{job}: {pc} started (attempt {attempt}).",
    "recovered": "{job}: {pc} restarted and is resuming from its last checkpoint (attempt {attempt}).",
    "progress": "{job}: {message}",
    "cancel_requested": "{job}: cancel requested by {by}; stopping at the next checkpoint.",
    "cancelled": "{job}: cancelled.",
    "blocked": "{job} BLOCKED ({reason}): {details}",
    "failed": "{job} failed: {reason}",
    "completed": "{job} finished on {pc}: {files} file(s) returned. dot is reviewing.",
    "review": "{job} review by dot: {verdict}. {note}",
    "retargeted": "{job} moved from {from} to {to}, confirmed by {confirmed_by}.",
}


class MockSlack:
    """Records what would be posted. The real client calls chat.postMessage without thread_ts."""
    def __init__(self, main_channel):
        self.main_channel = main_channel
        self.posted = []

    def post(self, text):
        self.posted.append({"channel": self.main_channel, "text": text, "thread_ts": None})


class SlackRelay:
    def __init__(self, broker, slack):
        self.broker, self.slack, self.last_id = broker, slack, 0

    def drain(self):
        for ev in self.broker.events_after(self.last_id):
            self.last_id = ev["id"]
            template = MESSAGES.get(ev["kind"])
            if not template:
                continue
            job = self.broker.job(ev["job_id"])
            fields = {"job": ev["job_id"], "pc": job and job["target_pc"], "owner": job and job["owner"],
                      "attempt": "", "message": "", "by": "", "reason": "", "details": "", "files": 0,
                      "verdict": "", "note": "", "from": "", "to": "", "confirmed_by": ""}
            data = ev["data"]
            fields.update({k: v for k, v in data.items() if not isinstance(v, (list, dict))})
            if isinstance(data.get("files"), list):
                fields["files"] = len(data["files"])
            if isinstance(data.get("details"), (list, dict)):
                fields["details"] = str(data["details"])[:300]
            self.slack.post(template.format(**fields))
