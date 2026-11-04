"""PC-side client for the bridge service. Same interface the Worker uses in the dry run,
so the worker code is identical whether the queue is local (tests) or on the VPS."""
import json
import urllib.error
import urllib.request
from pathlib import Path

from .broker import LeaseLost


class _Http:
    def __init__(self, base_url, token, timeout=30):
        self.base, self.token, self.timeout = base_url.rstrip("/"), token, timeout

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/octet-stream" if raw is not None else "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as error:
            payload = json.loads(error.read() or b"{}")
            if error.code == 409 and payload.get("error") == "lease_lost":
                raise LeaseLost(payload.get("job_id"))
            raise RuntimeError(f"bridge {method} {path}: {error.code} {payload}") from None


class RemoteBroker:
    def __init__(self, base_url, token):
        self.http = _Http(base_url, token)

    def heartbeat(self, pc_id):
        self.http.call("POST", "/bridge/api/pc/heartbeat", {})

    def claim(self, pc_id, worker_id):
        return self.http.call("POST", "/bridge/api/pc/claim", {"worker_id": worker_id})["job"]

    def renew(self, job_id, worker_id, state="running", checkpoint=None):
        return self.http.call("POST", "/bridge/api/pc/renew", {"job_id": job_id, "worker_id": worker_id,
                                                               "state": state, "checkpoint": checkpoint})["cancel"]

    def finish(self, job_id, worker_id, state, result):
        self.http.call("POST", "/bridge/api/pc/finish", {"job_id": job_id, "worker_id": worker_id,
                                                         "state": state, "result": result})

    def event(self, job_id, kind, data):
        self.http.call("POST", "/bridge/api/pc/event", {"job_id": job_id, "kind": kind, "data": data})

    def store_artifact(self, job_id, worker_id, src):
        src = Path(src)
        return self.http.call("PUT", f"/bridge/api/pc/artifact/{job_id}/{src.name}?worker={worker_id}",
                              raw=src.read_bytes())


def _remote_claim_message(self, pc_id, worker_id):
    return self.http.call("POST", "/bridge/api/pc/messages/claim", {"worker_id": worker_id})["claimed"]


def _remote_finish_message(self, message_id, worker_id, state, note=""):
    self.http.call("POST", "/bridge/api/pc/messages/finish", {"message_id": message_id, "worker_id": worker_id,
                                                              "state": state, "note": note})


def _remote_store_any(self, job_id, src):
    src = Path(src)
    return self.http.call("PUT", f"/bridge/api/pc/reply-file/{job_id}/{src.name}", raw=src.read_bytes())


def _remote_pause_info(self, job_id):
    return self.http.call("GET", f"/bridge/api/pc/jobstate/{job_id}")


def _remote_finish_waiting(self, job_id, state, result):
    return self.http.call("POST", "/bridge/api/pc/finish-waiting", {"job_id": job_id, "state": state, "result": result})["ok"]


RemoteBroker.pause_info = _remote_pause_info
RemoteBroker.finish_waiting = _remote_finish_waiting
RemoteBroker.claim_message = _remote_claim_message
RemoteBroker.finish_message = _remote_finish_message
RemoteBroker.store_artifact_any = _remote_store_any


class RemoteHoleOS:
    """The PC never reads HoleOS; the server checks task revision, Test ID and approval."""
    def __init__(self, base_url, token):
        self.http = _Http(base_url, token)

    def check_job(self, job):
        return self.http.call("GET", f"/bridge/api/pc/task-check/{job['job_id']}")["problem"]
