"""Bridge queue service (runs on the VPS behind Caddy, bound to 127.0.0.1).

Three kinds of caller, each authenticated differently:
- dot:   Bearer token. Drafts jobs, reads status/events/artifacts, cancels. Cannot approve.
- PCs:   Bearer token per PC. Can only claim and update jobs addressed to their own PC.
- people: the approval page lives on the hole.fm dashboard (ai.holeacquisition.com/bridge/approve/...).
          The service asks the dashboard's own /api/auth/status, with the person's dashboard cookie,
          who is signed in; Caddy marks these requests X-Bridge-Via: dashboard. A Slack identity or any
          header a client sends is never trusted.
A job enters the queue only after the job's owner (or Vincent) approves its exact brief there.
"""
import hashlib
import hmac
import html
import json
import secrets
import sqlite3
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import contract
from .grok_hub import GrokHub   # v187 executor="grok"
from .broker import ALL_GATES, ARCHIVE_AFTER_S, GATES, MODES, TERMINAL, WAITING, Broker, DuplicateJob, LeaseLost


# v182 (Vincent, direct chat 2026-10-26 17:36 ICT: "we are not making any C10 jobs"): clusters excluded from job creation.
# hole.fm keeps the list in reels-expert state/job_exclusions.json, mirrored here hourly (this service cannot read /home);
# the bridge refuses a job (draft, approval, a message to an existing job) whose cluster field, brief "Cluster:" line or
# plan names one of them. No file: nothing is excluded.
JOB_EXCLUSIONS_FILE = "/var/lib/dot-bridge/job_exclusions.json"
# v182b: the Autopilot-mode facts (R11 day limits) the hourly autopilot copies here from reels-expert state.
AUTOPILOT_EFFECTIVE_FILE = "/var/lib/dot-bridge/autopilot_effective.json"
_CLUSTER_TOKEN = re.compile(r"^\W*(C\d{1,3})\b", re.I)
_BRIEF_CLUSTER = re.compile(r"(?im)^\W*(?:strategy\s+)?cluster\s*[:=]\s*(C\d{1,3})\b")
_PLAN_CLUSTER = re.compile(r'"(?:strategy_)?cluster(?:_id)?"\s*:\s*(?:\{[^{}]*?"id"\s*:\s*)?"(C\d{1,3})\b', re.I)


_TEST_TOKEN = re.compile(r"\bcamp_\d{3,6}\b", re.I)


def _held_test(job):
    """v184 (Vincent, direct chat 2026-10-26 19:00 ICT: "No pause that"): the refusal text when this job is for a Test
    on hold (no_job_tests in the same file: its marketing_test field, or the Test id in its brief or plan), else None."""
    try:
        with open(JOB_EXCLUSIONS_FILE, encoding="utf-8") as fh:
            held = {str(k).lower(): v for k, v in (json.load(fh).get("no_job_tests") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return None
    if not held or not isinstance(job, dict):
        return None
    found = {str(job.get("marketing_test") or "").strip().lower()}
    found |= {x.lower() for x in _TEST_TOKEN.findall(str((job.get("brief") or {}).get("text") or ""))}
    found |= {x.lower() for x in _TEST_TOKEN.findall(json.dumps(job.get("plan") or {}))}
    hit = sorted(found & set(held))
    if not hit:
        return None
    row = held[hit[0]] or {}
    return (f"Test {hit[0]} is on hold ({row.get('by') or 'owner'}: \"{row.get('words') or ''}\"; {row.get('reason') or ''}); "
            "no Reel job is made for it until the hold is lifted")


# SIM-9 (stagea-room-1202, Dec 2): the test credit room. hole.fm's hourly autopilot mirrors next_test.test_room_block() into
# AUTOPILOT_EFFECTIVE_FILE "test_room": {day, read_at, fresh_h, n, why, daily_limit, tests, ec_ids}. Before this only the Producer's
# wake line said "Today at most N"; the caps here (dollars, jobs a day) cannot tell a test job from a Production job. A Reel job of
# one of those Tests (its Test id, one of their EC cards, or workstream stage_a: the Producer labels some Stage A Reels
# "production", so the Test and the cards decide, not the label) is refused on draft and on approval once the test Reel jobs
# created since read_at reach n. A block of another UTC day, older than fresh_h hours, missing or unreadable = test Reel jobs are
# refused (fail closed; they wait for the next hourly copy). n None with no daily_limit = no credit cap on hole.fm: not refused.
TEST_ROOM_REEL_WS = ("stage_a", "stage_b", "production", "qualification")   # Reel workstreams (carousels / stories are not Reels)
TEST_ROOM_FRESH_H = 2
TEST_ROOM_QUEUE_URI = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"


def _read_effective():
    try:
        with open(AUTOPILOT_EFFECTIVE_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def is_test_reel_job(job, room):
    """SIM-9: a Reel job of one of the room's Tests (Test id, one of their EC cards) or any stage_a Reel job."""
    if not isinstance(job, dict) or job.get("workstream") not in TEST_ROOM_REEL_WS or (job.get("plan") or {}).get("image_job"):
        return False
    if job.get("workstream") == "stage_a":
        return True
    room = room if isinstance(room, dict) else {}
    test = str(job.get("marketing_test") or job.get("test_id") or "").strip()
    if test and test in set(room.get("tests") or []):
        return True
    ecs = set(room.get("ec_ids") or [])
    return any(isinstance(c, dict) and str(c.get("ec_id") or "") in ecs for c in job.get("reel_cards") or [])


def _test_jobs_since(ts, room):
    """SIM-9: test Reel jobs created at or after ts (not cancelled), read only."""
    db = sqlite3.connect(TEST_ROOM_QUEUE_URI, uri=True, timeout=5)
    try:
        rows = db.execute("select payload, state from jobs where created_at >= ?", (ts,)).fetchall()
    finally:
        db.close()
    n = 0
    for payload, state in rows:
        if state == "cancelled":
            continue
        try:
            j = json.loads(payload or "{}")
        except ValueError:
            continue
        if is_test_reel_job(j, room):
            n += 1
    return n


def test_room_refusal(job, eff=None, now=None, count_since=None):
    """SIM-9: the refusal text when this job is a test Reel job past today's test credit room (or that room is unknown), else
    None. eff / now / count_since are for tests; the service reads its own copy and its own queue."""
    import calendar
    eff = _read_effective() if eff is None else eff
    room = eff.get("test_room") if isinstance(eff, dict) else None
    room = room if isinstance(room, dict) else None
    if not is_test_reel_job(job, room or {}):
        return None
    now = time.time() if now is None else float(now)
    wait = " The test Reel waits; nothing was created (R-CREDIT-FLOOR)."
    if room is None:
        return "Test credit room (SIM-9): hole.fm's test room is missing from the autopilot copy, so this cannot be checked." + wait
    if room.get("n") is None and room.get("daily_limit") is None:
        return None                                          # no credit cap file on hole.fm: the caps above still hold
    try:
        read_ts = calendar.timegm(time.strptime(str(room.get("read_at")), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        read_ts = None
    try:
        fresh_h = float(room.get("fresh_h") or TEST_ROOM_FRESH_H)
    except (TypeError, ValueError):
        fresh_h = TEST_ROOM_FRESH_H
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if read_ts is None or room.get("day") != day or now - read_ts > fresh_h * 3600 or read_ts - now > 300:
        return (f"Test credit room (SIM-9): hole.fm's test room is stale (read {room.get('read_at')}, day {room.get('day')}); "
                "the hourly autopilot refreshes it." + wait)
    n = room.get("n")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return f"Test credit room (SIM-9): the room number is unreadable ({n!r})." + wait
    try:
        used = int((count_since or _test_jobs_since)(read_ts, room))
    except Exception as error:  # noqa: BLE001  fail closed
        return f"Test credit room (SIM-9): the job queue could not be counted ({type(error).__name__})." + wait
    if used >= n:
        return (f"Test credit room (SIM-9): {used} test Reel job(s) started since {room.get('read_at')} reached today's room of "
                f"{n}" + (f" ({room['why']})" if room.get("why") else "") + "; Production keeps its floor of the daily credit cap."
                + wait)
    return None


def excluded_cluster(job):
    """The refusal text when this job is for a cluster excluded from job creation, else None."""
    try:
        with open(JOB_EXCLUSIONS_FILE, encoding="utf-8") as fh:
            ex = {str(k).upper(): v for k, v in (json.load(fh).get("no_job_clusters") or {}).items()}
    except (OSError, ValueError, AttributeError):
        return None
    held = _held_test(job)                                   # v184: a Test on hold (no_job_tests)
    if held:
        return held
    if not ex or not isinstance(job, dict):
        return None
    found = set()
    m = _CLUSTER_TOKEN.match(str(job.get("cluster") or ""))
    if m:
        found.add(m.group(1).upper())
    found |= {x.upper() for x in _BRIEF_CLUSTER.findall(str((job.get("brief") or {}).get("text") or ""))}
    found |= {x.upper() for x in _PLAN_CLUSTER.findall(json.dumps(job.get("plan") or {}))}
    hit = sorted(found & set(ex))
    if not hit:
        return None
    row = ex[hit[0]] or {}
    return (f"cluster {hit[0]} is excluded from job creation ({row.get('by') or 'owner'}: \"{row.get('words') or ''}\"); "
            "no Reel job is made for it")


MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif", ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
               ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
UPLOAD_TTL_S = 48 * 3600
UPLOAD_MAX_BYTES = 200 << 20


_HERE = Path(__file__).resolve().parent
CHAT_VIEW = (_HERE / "job_view.html").read_text(encoding="utf-8")
LIVE_VIEW = (_HERE / "live_view.html").read_text(encoding="utf-8")
RESULTS_VIEW = (_HERE / "results_view.html").read_text(encoding="utf-8")   # owner 2026-10-22: finished ECs + variants
PROMPTS_VIEW = (_HERE / "prompts_view.html").read_text(encoding="utf-8")   # owner 2026-10-22: worker prompts editor
PROMPTS_DIR = Path("/var/lib/dot-bridge/prompts")
USR_VIEW = (_HERE / "usr_view.html").read_text(encoding="utf-8")
ENGINES_VIEW = (_HERE / "engines_view.html").read_text(encoding="utf-8")
LOOPS_VIEW = (_HERE / "loops_view.html").read_text(encoding="utf-8")
LOOPS_VIEW = (_HERE / "loops_view.html").read_text(encoding="utf-8")
USR_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$")


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class HoleOSReader:
    """Read-only view of HoleOS tasks across the configured workspace databases."""
    def __init__(self, workspace_dbs):
        self.workspace_dbs = workspace_dbs        # {person: path}

    def get_task(self, task_id):
        for person, path in self.workspace_dbs.items():
            try:
                row = self._read(path, task_id)
            except sqlite3.Error:
                continue
            if row:
                data = json.loads(row[0] or "{}")
                status = data.get("status") or ("archived" if data.get("archived") else "open")
                return {"task_id": task_id, "workspace_owner": person, "title": data.get("title", ""),
                        "status": status, "test_id": data.get("test_id"),
                        "revision": f"{row[1]}:{_sha(row[0] or '')[:12]}"}
        return None

    @staticmethod
    def _read(path, task_id):
        query = "SELECT data_json, updated_at FROM tasks WHERE id=?"
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
            try:
                return db.execute(query, (task_id,)).fetchone()
            finally:
                db.close()
        except sqlite3.OperationalError:
            # An idle WAL-mode database has no -wal/-shm and can't be opened read-only without
            # creating them. With no -wal file there are no pending writes, so immutable is exact.
            if Path(f"{path}-wal").exists():
                raise
            db = sqlite3.connect(f"file:{path}?immutable=1", uri=True, timeout=10)
            try:
                return db.execute(query, (task_id,)).fetchone()
            finally:
                db.close()


class Approvals:
    def __init__(self, db_path):
        self.db_path = db_path
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS approvals(
                id TEXT PRIMARY KEY, job TEXT, form_token TEXT, status TEXT, created_at REAL,
                decided_by TEXT, decided_at REAL, task_revision TEXT, brief_sha256 TEXT, task_id TEXT)""")

    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def create(self, job):
        record_id = "appr-" + uuid.uuid4().hex[:16]
        with self._db() as db:
            db.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (record_id, json.dumps(job), secrets.token_urlsafe(24), "pending", time.time(),
                        None, None, job["base_task_revision"], job["brief"]["sha256"], job["task_id"]))
        return record_id

    def get(self, record_id):
        with self._db() as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (record_id,)).fetchone()
        return dict(row) if row else None

    def decide(self, record_id, person, status, auto=False):
        with self._db() as db:
            cur = db.execute("UPDATE approvals SET status=?, decided_by=?, decided_at=?, form_token=CASE WHEN ? THEN 'auto' "
                             "ELSE form_token END WHERE id=? AND status='pending'",
                             (status, person, time.time(), auto, record_id))
            return cur.rowcount == 1

    def as_record(self, record_id):
        """Shape used by contract.approval_matches; only approved records count."""
        row = self.get(record_id)
        if not row or row["status"] != "approved":
            return None
        return {"record_id": row["id"], "task_id": row["task_id"], "brief_sha256": row["brief_sha256"],
                "approved_by": row["decided_by"], "task_revision": row["task_revision"]}


class BridgeService:
    def __init__(self, config, clock=time.time):
        self.cfg = config
        state = Path(config["state_dir"])
        state.mkdir(parents=True, exist_ok=True)
        self.broker = Broker(state / "queue.sqlite", state / "artifacts", config["pcs"], clock=clock,
                             offline_after=config.get("offline_after", 90), lease_seconds=config.get("lease_seconds", 120))
        self.approvals = Approvals(str(state / "queue.sqlite"))
        self.holeos = HoleOSReader(config["holeos_workspaces"])
        self.tokens = config["tokens"]               # {sha256(token): "dot" | "pc:<id>"}
        self.people = config["people"]               # {"<tenant>.<user id>" from X-Holeai-User: person}
        contract.configure_test_design(config.get("test_design"))   # EC x RV sizes: a setting, not code
        self.grok = GrokHub(self, state / "grok.sqlite")   # v187: executor="grok" offers, claims and job-folder RPC

    # ---- auth ----
    def principal(self, headers):
        auth = headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        digest = _sha(auth[7:].strip())
        for known, who in self.tokens.items():
            if hmac.compare_digest(known, digest):
                return who
        return None

    @staticmethod
    def _plan_cap(plan):
        """The job's spend cap: the plan's budget.cap_usd (or route.budget.cap_usd), never above the contract maximum."""
        plan = plan if isinstance(plan, dict) else {}
        for b in (plan.get("budget"), (plan.get("route") or {}).get("budget") if isinstance(plan.get("route"), dict) else None):
            try:
                v = float((b or {}).get("cap_usd"))
            except (TypeError, ValueError):
                continue
            if v > 0:
                return min(v, contract.MAX_SPEND_USD)
        return contract.MAX_SPEND_USD

    def person(self, headers):
        """Ask the hole.fm dashboard who owns this browser's session (main workspace only)."""
        if headers.get("X-Bridge-Via") != "dashboard":
            return None
        cookies = {}
        for part in (headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name:
                cookies[name] = value
        if not cookies.get("holeai_session") or cookies.get("holeai_t", "main") != "main":
            return None
        req = urllib.request.Request(self.cfg["holeai_status_url"],
                                     headers={"Cookie": f"holeai_session={cookies['holeai_session']}"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                status = json.loads(resp.read())
        except (OSError, ValueError):
            return None
        user = status.get("user") or {}
        if not status.get("authenticated") or not user.get("id"):
            return None
        return self.people.get(f"main.{user['id']}")

    # ---- dot ----
    def draft(self, body):
        # owner 2026-10-25 (autopilot rule R4): the monthly generation cap pauses new paid jobs
        try:
            with open("/var/lib/dot-bridge/paid_pause.json", encoding="utf-8") as fh:
                pause = json.load(fh)
        except (OSError, ValueError):
            pause = None
        if pause:
            raise contract.ContractError("budget", "new paid jobs are paused: " + str(pause.get("reason") or "spend cap reached")
                                         + ". Raise the R4 cap on the Autopilot card or wait for next month.")
        self._spend_caps(self._plan_cap(body.get("plan")))   # v176 caps, always; v179: against this job's projected cost (its cap)
        self._autopilot_day_limits(self._plan_cap(body.get("plan")))   # v182b: R11 day limits against this job's projected cost
        task = self.holeos.get_task(body.get("task_id", ""))
        if not task:
            raise contract.ContractError("task", "task not found in HoleOS")
        brief = body.get("brief_text", "")
        # v190 (Vincent 2026-10-26 22:46 ICT: Grok is the default worker, Claude the backup): the default per workstream is
        # the config setting "default_executor" (Reel workstreams -> grok); anything not listed stays claude
        executor = body.get("executor") or (self.cfg.get("default_executor") or {}).get(body.get("workstream")) or "claude"
        if executor not in contract.EXECUTORS:
            raise contract.ContractError("executor", f"executor must be one of {contract.EXECUTORS}")
        if executor == "dot":
            body = {**body, "target_pc": contract.SELF_RUN_PC}
            fallback = []
        else:                                      # owner 2026-10-26: Reels Factory/Claude jobs run only on the VPS
            if body.get("target_pc") not in (None, "", contract.VPS_ONLY_PC):
                raise contract.ContractError("target_pc", f"jobs run only on {contract.VPS_ONLY_PC} (owner rule "
                                             f"2026-10-26); {body.get('target_pc')!r} is not allowed")
            body = {**body, "target_pc": contract.VPS_ONLY_PC}
        if executor == "dot":
            pass
        elif body.get("fallback") is not None:
            fallback = [a for a in body["fallback"] if a != executor] if isinstance(body["fallback"], list) else body["fallback"]
        elif executor == "grok":                   # v187 owner 2026-10-26: Claude takes over a grok job not claimed in 10 min
            fallback = list(contract.GROK_FALLBACK_DEFAULT)
        else:                                      # default: the other PC agent takes over if this one cannot run
            fallback = [a for a in contract.PC_EXECUTORS if a != executor]
        job = {
            "schema": contract.SCHEMA, "job_id": body.get("job_id"), "task_id": task["task_id"],
            "test_id": task.get("test_id"), "target_pc": body.get("target_pc"),
            "human_owner": body.get("human_owner"), "workstream": body.get("workstream"),
            "base_task_revision": task["revision"],
            "brief": {"text": brief, "sha256": contract.sha256_text(brief),
                      "approval": {"system": "holeos", "record_id": "pending"}},
            "instructions": body.get("instructions") or self.pinned_instructions(body.get("workstream")),
            "plan": body.get("plan") or {},
            "deliverables": body.get("deliverables") or [],
            "permissions": {k: False for k in contract.FORBIDDEN} | {
                "paid_media": True, "max_spend_usd": self._plan_cap(body.get("plan")), "generation_route": "app_mcp",
                "app_mcp_tools": body["app_mcp_tools"] if body.get("app_mcp_tools") is not None
                                 else list(contract.DEFAULT_GENERATION_TOOLS),
                "kling_mcp_tools": []},   # Kling MCP retired (Vincent 2026-11-07 "Yes, fix all"): Reel video = Higgsfield step
            "requested_via": body.get("requested_via"),
            "executor": executor,
            "fallback": fallback,
            "cluster": str(body.get("cluster") or "").strip()[:120] or None,
            "mode": "approval" if executor == "dot" else (body.get("mode") if body.get("mode") in MODES else "autonomous"),
            "marketing_test": str(body.get("marketing_test") or "").strip()[:80] or None,
            "account": str(body.get("account") or (body.get("plan") or {}).get("account_id") or "").strip()[:80] or None,
            "reel_cards": [{"ec_id": str(c.get("ec_id"))[:80], "rv_id": str(c.get("rv_id") or "")[:40]}
                           for c in (body.get("reel_cards") or []) if isinstance(c, dict) and c.get("ec_id")][:60],
        }
        if excluded_cluster(job):                            # v182: excluded cluster (state/job_exclusions.json)
            raise contract.ContractError("cluster", excluded_cluster(job))
        _room = test_room_refusal(job)                       # SIM-9: a test Reel job past today's test credit room
        if _room:
            raise contract.ContractError("budget", _room)
        try:   # model-iso-1117: stamp the job's model once (bridge/model_iso.py; mode from model_map.json)
            from . import model_iso as _MI
            _mid, _prob = _MI.stamp(job)
            if _mid:
                job["model_id"] = _mid
            _go = _MI.flag("draft", _prob, job_id=job.get("job_id"), account=job.get("account"), test=job.get("marketing_test"))
        except Exception:  # noqa: BLE001  a broken check never blocks a job
            _go, _prob = True, None
        if not _go:
            raise contract.ContractError("model", _prob)
        contract.validate(job, self.broker.pcs)              # fail fast before asking a human
        if self.broker.job(job["job_id"]):
            raise DuplicateJob(f"job id {job['job_id']} already exists")
        record_id = self.approvals.create(job)
        if self.auto_approvable(job):
            # Owner (Vincent, 2026-10-18): a job dot sends is approved, including spend within the
            # per-task cap. Only the daily job cap can send a job to the manual approval page.
            self.approvals.decide(record_id, contract.AGENCY_OWNER, "approved", auto=True)
            job["brief"]["approval"]["record_id"] = record_id
            self.broker.submit(job)
            self.broker.event(job["job_id"], "approved", {"by": f"{contract.AGENCY_OWNER} (standing auto-approval)",
                                                          "record_id": record_id})
            if contract.phase(job["workstream"]) == "test" and not all(c.get("rv_id") for c in job["reel_cards"] or [{}]):
                self.broker.event(job["job_id"], "needs_person", {"message": "Test job without EC/RV reel_cards: every Reel must "
                                  "report its ec_card and rv_id, or it cannot be handed to the Marketing library"})
            return {"job_id": job["job_id"], "approval_id": record_id, "task_revision": task["revision"],
                    "executor": executor, "fallback": fallback,
                    **({"status": "running", "next": "you are the agent: read bridge_playbook section 9, then report each "
                        "Reel with bridge_report_ec / bridge_report_stage and wait for gate ticks with bridge_inbox"}
                       if executor == "dot" else {"status": "queued"}),
                    "approved_by": f"{contract.AGENCY_OWNER} (standing auto-approval, 2026-10-18)",
                    **self.watch_links(job["job_id"])}
        return {"job_id": job["job_id"], "approval_id": record_id, "task_revision": task["revision"],
                "approval_url": f"{self.cfg['approval_base_url']}/bridge/approve/{record_id}",
                "status": "waiting_for_approval",
                "why_approval": "daily automatic-job limit reached; a person can approve this one on the dashboard"}

    def _spend_caps(self, projected_usd=0.0):
        """v176 (Vincent 2026-10-25, "Yes"): his signed generation caps hold for every new paid job, Autopilot on or off.
        Caps and spend: /usr/local/lib/hfm-spend/capcheck.py (root snapshot of hole.fm's signed policy + spend ledgers,
        Kling ledger live). Past a cap the job is not created and the Producer gets the reason."""
        import sqlite3
        import sys as _sys
        if "/usr/local/lib/hfm-spend" not in _sys.path:
            _sys.path.insert(0, "/usr/local/lib/hfm-spend")
        import capcheck as CC
        v = CC.view()
        jobs = None
        if v is not None:
            midnight = time.time() - time.time() % 86400
            db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
            try:
                jobs = db.execute("select count(*) from jobs where created_at >= ?", (midnight,)).fetchone()[0]
            finally:
                db.close()
        # v179 (stress test 2026-10-26): check the caps against spend so far PLUS this job's projected cost (its cap), so a
        # job that would pass $50/day or $200/month is not created and then stopped mid-job by the Kling hook.
        rs = CC.reasons(v, extra_usd=float(projected_usd or 0), jobs_today=jobs, new_job=True)
        if rs:
            raise contract.ContractError("budget", CC.message(rs, "new paid Reel job") + " The job was not created.")

    def _autopilot_day_limits(self, projected_usd=0.0):
        """Owner 2026-10-25, autopilot rule R11: while Autopilot mode is on, new jobs (new cluster sources, an account's first
        job) are sent without asking, but never past the day limits; the hourly autopilot's pause can lag, this cannot.
        v182b (2026-10-26): this service cannot read /home (systemd InaccessiblePaths), so it reads the copy the hourly
        autopilot run writes into /var/lib/dot-bridge (same values); checked on drafts and approvals, and a job whose
        projected cost would take today's spend past the limit is refused too."""
        try:
            with open(AUTOPILOT_EFFECTIVE_FILE, encoding="utf-8") as fh:
                eff = json.load(fh)
        except (OSError, ValueError):
            return
        if not (eff.get("autopilot_mode") and (eff.get("rules") or {}).get("R11")):
            return
        midnight = time.time() - time.time() % 86400
        import sqlite3
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
        try:
            jobs = db.execute("select count(*) from jobs where created_at >= ?", (midnight,)).fetchone()[0]
            spent = 0.0
            for (data,) in db.execute("select data from events where kind = 'stage' and ts >= ?", (midnight,)):
                try:
                    spent += float((json.loads(data).get("variables") or {}).get("cost_usd") or 0)
                except (TypeError, ValueError, AttributeError):
                    pass
        finally:
            db.close()
        lim_j, lim_usd = int(eff.get("jobs_per_day") or 0), float(eff.get("daily_spend_usd") or 0)
        if lim_j and jobs >= lim_j:
            raise contract.ContractError("budget", f"Autopilot mode day limit: {jobs} Reel jobs today reached the {lim_j} a day "
                                         "limit; new jobs wait for 00:00 UTC (Vincent changes the limit on the Autopilot card).")
        if lim_usd and spent >= lim_usd:
            raise contract.ContractError("budget", f"Autopilot mode day limit: ${spent:.2f} spent today reached the ${lim_usd:g} "
                                         "daily limit; new jobs wait for 00:00 UTC.")
        projected = float(projected_usd or 0)
        if lim_usd and spent + projected > lim_usd:
            raise contract.ContractError("budget", f"Autopilot mode day limit: this job's projected ${projected:.2f} on top of "
                                         f"${spent:.2f} spent today would pass the ${lim_usd:g} daily limit; new jobs wait for "
                                         "00:00 UTC (Vincent changes the limit on the Autopilot card).")

    def auto_approvable(self, job):
        policy = self.cfg.get("auto_approve") or {}
        if not policy.get("enabled"):
            return False
        since = time.time() - 86400
        with self.approvals._db() as db:
            today = db.execute("SELECT COUNT(*) FROM approvals WHERE form_token='auto' AND decided_at > ?",
                               (since,)).fetchone()[0]
        return today < int(policy.get("max_per_day", 50))

    def pinned_instructions(self, workstream):
        """Instruction versions the owner installed on the PCs (from the install record), so dot
        never has to know file hashes. Unknown workstream -> contract validation rejects it."""
        pins = self.cfg.get("instruction_pins") or {}
        try:
            paths = contract.required_instructions(workstream)
        except KeyError:
            paths = []
        return {"files": [{"path": p, "sha256": pins.get(p)} for p in paths],
                "methodology": {"doc_id": contract.METHODOLOGY_DOC, "tabs": contract.METHODOLOGY_TABS,
                                "revision_id": self.cfg.get("methodology_revision")}}

    def pcs(self):
        return [{"pc": pc, "label": label, "online": self.broker.pc_online(pc), "accepts_jobs": pc == contract.VPS_ONLY_PC}
                for pc, label in self.broker.pcs.items()]

    # ---- people ----
    def approve(self, record_id, person, decision, form_token):
        row = self.approvals.get(record_id)
        if not row or row["status"] != "pending":
            return 409, "This request was already decided or does not exist."
        if not hmac.compare_digest(row["form_token"], form_token or ""):
            return 403, "Form expired; reload the page."
        job = json.loads(row["job"])
        if person not in (job["human_owner"], contract.AGENCY_OWNER):
            return 403, f"Only {job['human_owner']} or {contract.AGENCY_OWNER} can approve this job."
        task = self.holeos.get_task(job["task_id"])
        if not task or task["revision"] != job["base_task_revision"]:
            self.approvals.decide(record_id, person, "stale")
            return 409, "The HoleOS task changed after this job was drafted. Ask dot to draft it again."
        if decision != "approve":
            self.approvals.decide(record_id, person, "rejected")
            return 200, "Rejected. Nothing was queued."
        if not self.approvals.decide(record_id, person, "approved"):
            return 409, "Already decided."
        job["brief"]["approval"]["record_id"] = record_id
        try:
            if excluded_cluster(job):                        # v182: excluded cluster
                raise contract.ContractError("cluster", excluded_cluster(job))
            _room = test_room_refusal(job)                   # SIM-9: the test credit room on approvals too
            if _room:
                raise contract.ContractError("budget", _room)
            if (job.get("permissions") or {}).get("paid_media"):
                self._spend_caps(float((job.get("permissions") or {}).get("max_spend_usd") or contract.MAX_SPEND_USD))  # v176/v179: projected cost
            self._autopilot_day_limits(float((job.get("permissions") or {}).get("max_spend_usd") or 0))  # v182b: R11 on approvals too
            self.broker.submit(job)
        except (contract.ContractError, DuplicateJob) as error:
            return 409, f"Approved, but the job could not be queued: {error}"
        self.broker.event(job["job_id"], "approved", {"by": person, "record_id": record_id})
        return 200, f"Approved by {person}. Job {job['job_id']} is queued for {job['target_pc']}."

    def approval_page(self, record_id, person):
        row = self.approvals.get(record_id)
        if not row:
            return 404, "<p>Unknown request.</p>"
        job = json.loads(row["job"])
        esc = html.escape
        meta = (f"<p><b>Job</b> {esc(job['job_id'])} &middot; <b>Task</b> {esc(job['task_id'])} &middot; "
                f"<b>PC</b> {esc(job['target_pc'])} &middot; <b>Owner</b> {esc(job['human_owner'])} &middot; "
                f"<b>Work</b> {esc(job['workstream'])}</p>")
        body = f"<h1>Approve Claude job</h1>{meta}<p><b>Signed in as</b> {esc(person or 'unknown')}</p>"
        body += f"<h2>Brief</h2><pre>{esc(job['brief']['text'])}</pre>"
        body += f"<p><b>Returns</b> {esc(', '.join(job['deliverables']))}. No publishing, no paid generation, no task changes.</p>"
        if row["status"] != "pending":
            body += f"<p><b>Status:</b> {esc(row['status'])} by {esc(row['decided_by'] or '')}</p>"
        else:
            body += (f"<form method=post><input type=hidden name=t value='{esc(row['form_token'])}'>"
                     f"<button name=decision value=approve>Approve</button> "
                     f"<button name=decision value=reject>Reject</button></form>")
        return 200, f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Approve job</title><body style='font:16px system-ui;max-width:720px;margin:24px auto;padding:0 16px'>{body}"

    # ---- hosted inputs for generation providers ----
    def host_upload(self, job_id, name, data):
        """Store a job's input file and return an unguessable, expiring public URL for providers."""
        ext = Path(name).suffix.lower()
        if ext not in MEDIA_TYPES:
            raise ValueError(f"only media files can be hosted ({', '.join(sorted(MEDIA_TYPES))})")
        if not data or len(data) > UPLOAD_MAX_BYTES:
            raise ValueError("file is empty or larger than 200 MB")
        key = secrets.token_urlsafe(24)
        folder = Path(self.cfg["state_dir"]) / "hosted" / key
        folder.mkdir(parents=True)
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in Path(name).name)[:120]
        (folder / safe).write_bytes(data)
        meta = {"job_id": job_id, "expires": time.time() + UPLOAD_TTL_S, "sha256": hashlib.sha256(data).hexdigest()}
        (folder / ".meta.json").write_text(json.dumps(meta))
        self.broker.event(job_id, "progress", {"message": f"hosted input {safe} for generation (expires in 48 h)"})
        return {"url": f"{self.cfg['public_base_url']}/bridge/files/{key}/{safe}", "sha256": meta["sha256"],
                "expires_in_hours": UPLOAD_TTL_S // 3600}

    def hosted_file(self, key, name):
        folder = Path(self.cfg["state_dir"]) / "hosted" / key
        meta_file, target = folder / ".meta.json", folder / name
        if not (key.replace("-", "").replace("_", "").isalnum() and meta_file.is_file() and target.is_file()
                and target.parent == folder and not name.startswith(".")):
            return None
        meta = json.loads(meta_file.read_text())
        if time.time() > meta["expires"]:
            return None
        return target, MEDIA_TYPES.get(target.suffix.lower(), "application/octet-stream")

    # ---- agency onboarding kits: one private folder per agency, reached only by its unguessable link ----
    AGENCY_TYPES = {".html": "text/html", ".zip": "application/zip", ".png": "image/png", ".md": "text/markdown",
                    ".csv": "text/csv", ".json": "application/json"}

    def agency_file(self, token, rest):
        """GET /bridge/agency/<token>/<path>: a file from that agency's kit folder (index.html for the folder)."""
        if len(token) < 20 or not token.replace("-", "").replace("_", "").isalnum():
            return None
        root = (Path(self.cfg["state_dir"]) / "agency" / token).resolve()
        if not root.is_dir() or any(part.startswith(".") for part in rest):
            return None
        target = (root.joinpath(*rest) if rest else root / "index.html").resolve()
        if target.is_dir():
            target = target / "index.html"
        if root not in target.parents or not target.is_file() or target.suffix.lower() not in self.AGENCY_TYPES:
            return None
        return target, self.AGENCY_TYPES[target.suffix.lower()]

    # ---- USR theses: read-only from the Marketing dashboard (Vincent 2026-10-19; GET only, own token) ----
    def _marketing_get(self, path):
        """GET a read-only Marketing route with the bridge's own read token (USR library, Reel database)."""
        token = Path(self.cfg.get("usr_read_token_file", "/etc/hole-marketing/usr-read.token")).read_text().strip()
        base = self.cfg.get("usr_library_url", "http://127.0.0.1:8765/api/usr-library").rsplit("/api/", 1)[0]
        request = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read() or b"{}")

    DIGEST_JOB = "_weekly_digest"

    def digest_status(self):
        """Weekly digest schedule: due from Monday 09:00 (bridge local time) until dot marks this week's digest done."""
        now = self.broker.clock()
        lt = time.localtime(now)
        monday = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)) - lt.tm_wday * 86400
        due_from = monday + 9 * 3600
        done = [e for e in self.broker.events_for(self.DIGEST_JOB) if e["kind"] == "digest_done"]
        last = done[-1] if done else None
        return {"week_of": time.strftime("%Y-%m-%d", time.localtime(monday)), "due": now >= due_from and not (last and last["ts"] >= monday),
                "last_done_at": last["ts"] if last else None, "last_summary": (last or {}).get("data", {}).get("summary", ""),
                "ask": "Ask dot: \"run the weekly digest\" (skill hole-fm-loops)."}

    LOOP_AREAS = ("system_health", "reels_production", "creative_outcome", "cost_outcome", "tests", "next_steps", "usr", "clusters", "gate1", "gate2",
                  "variables", "looks", "source_yield", "posting_time", "stories", "retention", "chatting", "self", "company", "skills")

    def digest_done(self, summary, by, loops=None, setup=None):
        steps = []
        for row in (setup or [])[:40]:
            if isinstance(row, dict) and row.get("id") and row.get("status") in ("ok", "todo", "warn"):
                steps.append({k: str(row.get(k) or "")[:300] for k in ("id", "label", "status", "detail", "fix")})
        clean = {}
        for area, row in (loops or {}).items():
            if area in self.LOOP_AREAS and isinstance(row, dict):
                clean[area] = {k: row.get(k) for k in ("status", "metric_label", "metric", "previous", "sample", "pending_decisions", "note")
                               if isinstance(row.get(k), (str, int, float, type(None)))}
        self.broker.event(self.DIGEST_JOB, "digest_done", {"summary": str(summary or "")[:2000], "by": by, "loops": clean, "setup": steps})
        return 200, self.digest_status()

    def _loop_status_cached(self, fresh_s=120, wait_s=6.0):
        """v226 loop-status cache: Marketing /api/loop-status takes 5-22 s; never make a caller wait for it twice."""
        import threading
        c = self.__dict__.setdefault("_ls_cache", {"at": 0.0, "data": None, "busy": None, "lock": threading.Lock()})

        def fetch():
            try:
                data = self._marketing_get("/api/loop-status") or {}
                c["data"], c["at"] = data, time.time()
            except Exception:
                pass
            finally:
                c["busy"] = None
        with c["lock"]:
            age = time.time() - c["at"]
            if c["data"] is not None and age < fresh_s:
                return c["data"]
            t = c["busy"]
            if t is None:
                t = c["busy"] = threading.Thread(target=fetch, daemon=True, name="loop-status")
                t.start()
        if c["data"] is not None:
            return c["data"]                       # stale copy now, fresh one next call
        t.join(wait_s)
        return c["data"] or {}

    def loops_status(self):
        """Engine dashboard data: live loop numbers from the factory plus every weekly digest iteration."""
        iterations = [{"at": e["ts"], "week_of": time.strftime("%Y-%m-%d", time.localtime(e["ts"] - time.localtime(e["ts"]).tm_wday * 86400)),
                       "by": e["data"].get("by"), "summary": e["data"].get("summary", ""), "loops": e["data"].get("loops") or {},
                       "setup": e["data"].get("setup") or []}
                      for e in self.broker.events_for(self.DIGEST_JOB) if e["kind"] == "digest_done"]
        # One iteration per week: a rerun in the same week replaces that week's row (latest numbers win).
        iterations = list({it["week_of"]: it for it in iterations}.values())[-12:]
        _c, sc = self.scorecard({})
        runs = sum(r["runs"] for r in sc["engines"])
        ok = sum(r["outputs"] for r in sc["engines"])
        flags = sum((r["errors"] or {}).get("provider_flag", 0) for r in sc["engines"])
        try:
            lessons = json.loads(self._lessons_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            lessons = []
        waiting = sum(len(a.get("needs_direction") or []) for a in self.live_summary(window_s=7 * 86400).get("agents") or [])
        cc, cr = self.creative({})
        live = {"reels_production": {"metric_label": "step success (30 days)", "metric": round(100 * ok / runs) if runs else None, "sample": runs,
                                     "false_flag_pct": round(100 * flags / runs) if runs else None, "learned_defaults": len(sc["learned_defaults"]),
                                     "lessons": len(lessons), "needs_direction": waiting,
                                     "status": "needs decision" if waiting else ("learning" if runs else "needs data")},
                "creative_outcome": {"metric_label": "published factory Reels with results", "metric": cr.get("published_with_results") if cc == 200 else None,
                                     "sent_to_library": cr.get("reels_sent_to_library") if cc == 200 else None,
                                     "best_mode": ((cr.get("by") or {}).get("mode") or [{}])[0].get("key") if cc == 200 and (cr.get("by") or {}).get("mode") else None,
                                     "status": "learning" if cc == 200 and cr.get("published_with_results") else "needs data"}}
        # 2026-10-19 "close every loop": USR library, cluster evidence, Gate 1 and Reel variables, read from Marketing.
        ls = self._loop_status_cached()
        u, c, g1, v = ls.get("usr") or {}, ls.get("clusters") or {}, ls.get("gate1") or {}, ls.get("variables") or {}
        ns, g2 = ls.get("next_steps") or {}, ls.get("gate2") or {}
        try:
            co = self.cost_outcome(ls.get("test_outcomes") if isinstance(ls.get("test_outcomes"), dict) else None)
            live["cost_outcome"] = {"metric_label": "factory spend (90 days) / cost per qualified EC", "metric": co["total_spend_usd"],
                                    "sample": co["qualified_ecs"], "cost_per_qualified_ec": co["cost_per_qualified_ec"],
                                    "tests": co["tests"][:8], "engines": co["engines"][:6],
                                    "status": "learning" if co["qualified_ecs"] else ("needs data" if not co["total_spend_usd"] else "needs results")}
        except Exception:
            pass
        sy, pt, st, rt = ls.get("source_yield") or {}, ls.get("posting_time") or {}, ls.get("stories") or {}, ls.get("retention") or {}
        sh = ls.get("system_health") or {}
        lk = ls.get("looks") or {}
        if lk and "error" not in lk:
            win = lk.get("winners") or {}
            live["looks"] = {"metric_label": "winning looks (outfits + backgrounds, US % on 100+ reach)",
                             "metric": len(win.get("outfit") or []) + len(win.get("background") or []),
                             "winners": win, "scored": lk.get("scored"), "mode_advice": lk.get("mode_advice"),
                             "recommendations": [{"kind": r.get("kind"), "title": r.get("title")} for r in (lk.get("recommendations") or [])][:8],
                             "status": "needs decision" if any(r.get("kind") in ("promote", "brand_core") for r in lk.get("recommendations") or [])
                                       else ("needs data" if not any((lk.get("scored") or {}).values()) else "learning")}
        if sh and "error" not in sh:
            al = sh.get("alerts") or []
            live["system_health"] = {"metric_label": "open system alerts (services, sign-ins, spend, backups, disk)", "metric": len(al),
                                     "alerts": [{"level": x.get("level"), "title": x.get("title")} for x in al][:10],
                                     "spend_24h_usd": sh.get("spend_24h_usd"), "disk_used_pct": sh.get("disk_used_pct"),
                                     "status": "needs fix" if any(x.get("level") == "critical" for x in al) else ("needs decision" if al else "ok")}
        if sy and "error" not in sy:
            live["source_yield"] = {"metric_label": "source creators with tested ECs", "metric": len(sy.get("creators") or []),
                                    "top": (sy.get("creators") or [])[:5], "unmapped_reels": sy.get("unmapped_reels"),
                                    "status": "learning" if sy.get("creators") else "needs data"}
        if pt and "error" not in pt:
            ok = {k: v for k, v in pt.items() if isinstance(v, dict) and v.get("status") == "ok"}
            live["posting_time"] = {"metric_label": "accounts with a posting-time read", "metric": len(ok),
                                    "advice": {(v.get("handle") or k): v.get("advice") for k, v in ok.items()},
                                    "status": "learning" if ok else "needs data"}
        if st and "error" not in st:
            flagged = [a for a in st.get("accounts") or [] if a.get("flags") or a.get("missing_days")]
            live["stories"] = {"metric_label": "accounts with story readings", "metric": len(st.get("accounts") or []),
                               "flagged": [{"handle": a.get("handle"), "flags": a.get("flags"), "missing_days": a.get("missing_days")} for a in flagged],
                               "status": "needs decision" if any(a.get("flags") for a in flagged) else ("learning" if st.get("accounts") else "needs data")}
        if rt and "error" not in rt:
            readable = [a for a in rt.get("accounts") or [] if a.get("status") == "ok"]
            live["retention"] = {"metric_label": "month-1 renewal % (accounts with 30+ due)", "metric": len(readable),
                                 "accounts": rt.get("accounts"), "status": "learning" if readable else "needs data"}
        if ns and "error" not in ns:
            live["next_steps"] = {"metric_label": "open next steps (marketing_test_next_steps)", "metric": ns.get("total"),
                                  "pending_decisions": ns.get("needs_owner"), "top": ns.get("top"), "economics": ns.get("economics"),
                                  "status": "needs fix" if ns.get("priority_1") else ("needs decision" if ns.get("needs_owner") else "ok")}
        if g2 and "error" not in g2:
            live["gate2"] = {"metric_label": "Gate 2 account health", "metric": g2.get("status"), "flagged": g2.get("flagged"),
                             "status": "needs fix" if g2.get("status") == "FAIL" else ("needs decision" if g2.get("status") == "WARN" else "ok")}
        if u and "error" not in u:
            live["usr"] = {"metric_label": "positive USR combinations (>30%)", "metric": u.get("positive_combinations"),
                           "sample": u.get("history_total"),
                           "status": "learning" if u.get("positive_combinations") else ("needs data" if not u.get("history_total") else "needs readings")}
        if c and "error" not in c:
            pend = c.get("pending_changes") or []
            live["clusters"] = {"metric_label": "clusters whose evidence level should change", "metric": len(pend), "sample": c.get("total"),
                                "pending_decisions": len(pend), "proposals": pend[:12],
                                "missing_role": c.get("missing_role"), "missing_assessment": c.get("missing_assessment"),
                                "status": "needs decision" if pend else "ok"}
        if g1 and "error" not in g1:
            live["gate1"] = {"metric_label": "Gate 1 tracking", "metric": g1.get("status"), "failing": g1.get("failing"),
                             "baseline_warnings": g1.get("baseline_warnings"),
                             "status": "needs fix" if g1.get("status") == "FAIL" else "ok"}
        for _area in ("self", "company"):          # v226: Self weekly performance / Company weekly loop (core/weekly_loop.py)
            _r = ls.get(_area) or {}
            if _r and "error" not in _r:
                live[_area] = {k: _r.get(k) for k in ("metric_label", "metric", "sample", "pending_decisions", "status", "note", "chain",
                                                      "recorded_at") if k in _r}
        if v and "error" not in v:
            live["variables"] = {"metric_label": "Reel variable records (one per EC)", "metric": v.get("records"),
                                 "flagged": v.get("flagged"), "unconfirmed": v.get("unconfirmed"), "queued": v.get("queued"),
                                 "spent_usd": v.get("spent_usd"),
                                 "status": "needs decision" if v.get("flagged") else ("learning" if v.get("records") else "needs data")}
        last = iterations[-1]["loops"] if iterations else {}
        areas = []
        for area in self.LOOP_AREAS:
            snap = last.get(area) or {}
            row = {"area": area, **snap, **({"live": live[area]} if area in live else {})}
            if area in live and not snap:
                row.update({k: live[area][k] for k in ("status", "metric_label", "metric") if k in live[area]})
            row["history"] = [{"week_of": it["week_of"], "metric": (it["loops"].get(area) or {}).get("metric"),
                               "status": (it["loops"].get(area) or {}).get("status")} for it in iterations]
            if area in ("self", "company"):        # v226: one iteration a week from Marketing's weekly record when the digest has none
                _wk = {h["week_of"]: h for h in ((ls.get(area) or {}).get("history") or []) if isinstance(h, dict) and h.get("week_of")}
                _hist = {h["week_of"]: h for h in row["history"]}
                for _w, _h in _wk.items():
                    if _w not in _hist or (_hist[_w]["status"] is None and _hist[_w]["metric"] is None):
                        _hist[_w] = {"week_of": _w, "metric": _h.get("metric"), "status": _h.get("status"), "source": "weekly record"}
                row["history"] = [_hist[k] for k in sorted(_hist)][-12:]
            last4 = row["history"][-4:]
            if len(last4) == 4 and all(h["status"] in (None, "needs data") and h["metric"] in (None, 0) for h in last4):
                row["prune_hint"] = "No data for 4 iterations: feed it (the inputs it needs) or drop this loop."
            row.setdefault("status", "no iteration yet")
            areas.append(row)
        g = self.digest_status()
        pcs = self.pcs()
        try:
            theses = len((self._marketing_get("/api/usr-library") or {}).get("theses") or [])
        except Exception:
            theses = None
        week = 8 * 86400
        setup = [
            {"id": "dot_digest", "label": "Weekly digest runs (server schedule, Mondays 09:05; dot turns it into decisions)",
             "status": "ok" if g["last_done_at"] and self.broker.clock() - g["last_done_at"] < week else "todo",
             "detail": ("last digest " + time.strftime("%Y-%m-%d", time.localtime(g["last_done_at"]))) if g["last_done_at"] else "no digest yet",
             "fix": "Check hole-mcp-weekly-digest.timer on the VPS; or ask dot: 'run the weekly digest'."},
            {"id": "pc_worker", "label": "A PC worker is online for Reels Factory jobs",
             "status": "ok" if any(p["online"] for p in pcs) else "todo", "detail": ", ".join(f"{p['label']}: {'online' if p['online'] else 'offline'}" for p in pcs),
             "fix": "Start run_worker.py on the owner PC (dot-claude-bridge)."},
            {"id": "usr_thesis", "label": "At least one USR thesis exists (outfits, backgrounds, presentation)",
             "status": "ok" if theses else ("warn" if theses is None else "todo"), "detail": f"{theses} theses" if theses is not None else "USR library not reachable",
             "fix": "Marketing dashboard > USR > New thesis, then add approved outfits and backgrounds."},
            {"id": "factory_loop", "label": "Reel steps report engines (feeds the engine scorecard)",
             "status": "ok" if live["reels_production"]["sample"] else "todo", "detail": f"{live['reels_production']['sample']} runs in 30 days",
             "fix": "Run a Reels Factory job with a route plan; Claude reports each step with its engine."},
            {"id": "creative_loop", "label": "Factory Reels reach the Reel library and get published (feeds what wins)",
             "status": "ok" if live["creative_outcome"].get("metric") else "todo",
             "detail": f"{live['creative_outcome'].get('sent_to_library') or 0} sent, {live['creative_outcome'].get('metric') or 0} published with results",
             "fix": "Hand off cleared Reels (bridge_reel_handoffs) and link the published posts."},
            {"id": "directions", "label": "No Reel step waiting for your direction",
             "status": "ok" if not waiting else "warn", "detail": f"{waiting} waiting", "fix": "Open Reels Factory and answer the stuck steps."},
        ]
        reported = (iterations[-1].get("setup") if iterations else None) or []
        return {"digest": g, "areas": areas, "iterations": list(reversed(iterations)), "setup": setup + reported,
                "setup_reported_at": iterations[-1]["at"] if iterations else None,
                "how_to_use": "One iteration = one weekly digest (dot: holefm_weekly_digest). Act on areas that need a decision; "
                              "an area that needs data needs inputs (published Reels, Test notes), not more tools."}

    def creative(self, query):
        """Which routes, engines and USR outfits/backgrounds made Reels that performed (Reels sent to the Reel library)."""
        q = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        cache = self.__dict__.setdefault("_creative_cache", {})
        key = (q.get("account") or "", q.get("days") or "")
        if key in cache and time.time() - cache[key][0] < 60:
            return 200, cache[key][1]
        try:
            reels = {(r.get("ec_id"), r.get("rv_id")): r for r in (self._marketing_get("/api/reel-db") or {}).get("reels") or []}
        except Exception as error:
            return 503, {"error": f"Marketing Reel database not reachable: {str(error)[:120]}"}
        usr = {}
        try:
            for t in (self._marketing_get("/api/usr-library") or {}).get("theses") or []:
                pid = t.get("package_id")
                if not pid or not USR_ID.fullmatch(pid):
                    continue
                lib = (self._marketing_get("/api/usr-library?package_id=" + urllib.parse.quote(pid)) or {}).get("library") or {}
                for ver in sorted((lib.get("mappings") or {}), key=lambda v: int(v) if str(v).isdigit() else 0):
                    for ec, m in (lib["mappings"][ver] or {}).items():
                        sel = m.get("selections") or {}
                        usr[ec] = {"outfit": (sel.get("outfit") or {}).get("label"), "background": (sel.get("background") or {}).get("label"),
                                   "thesis": pid, "version": int(ver) if str(ver).isdigit() else ver}
        except Exception:
            pass
        since = self.broker.clock() - max(1, min(int(q.get("days") or 90), 365)) * 86400 if str(q.get("days") or "").isdigit() or not q.get("days") else 0
        rows = []
        for h in self.broker.handoffs():
            if h.get("created_at", 0) < since:
                continue
            job = self.broker.job(h["job_id"]) or {}
            payload = job.get("payload") or {}
            account = payload.get("account") or ""
            if q.get("account") and account != q["account"]:
                continue
            perf = reels.get((h.get("ec_card"), h.get("rv_id") or None)) or reels.get((h.get("ec_card"), h.get("rv_id")))
            engines = {}
            for e in self.broker.events_for(h["job_id"]):
                d = e["data"]
                if e["kind"] == "stage" and d.get("ec_id") == h["reel"] and d.get("status") in ("done", "accepted") and d.get("engine"):
                    engines[d.get("stage")] = d["engine"]
            route = self.route_summary(payload) or {}
            stats = (perf or {}).get("stats") or {}
            rows.append({"reel": h["reel"], "ec_card": h.get("ec_card"), "rv_id": h.get("rv_id"), "account": account, "job_id": h["job_id"],
                         "state": (perf or {}).get("state"), "url": (perf or {}).get("url"), "mode": route.get("mode_label") or "Direct copy (no route)",
                         "methods": " + ".join(route.get("methods") or []) or "not recorded",
                         "first_frame_engine": engines.get("first_frame") or "", "video_engine": engines.get("video_master") or "",
                         "first_frame_mode": ((payload.get("plan") or {}).get("first_frame_mode") or "composite")
                                             + ("+usr_outfit" if (payload.get("plan") or {}).get("swap_outfit") == "usr" else ""),
                         "kept_look_audit": "/".join(f"{k}:{(v or {}).get('verdict')}" for k, v in ((payload.get("plan") or {}).get("usr_audit") or {}).items()
                                                     if k in ("outfit", "background") and isinstance(v, dict)) or "",
                         "outfit": (usr.get(h.get("ec_card")) or {}).get("outfit") or "", "background": (usr.get(h.get("ec_card")) or {}).get("background") or "",
                         "views": stats.get("views"), "reach": stats.get("reach"), "us_pct": stats.get("us_pct"),
                         "profile_visits": stats.get("profile_visits"), "avg_watch_seconds": stats.get("avg_watch_seconds")})
        published = [r for r in rows if r["state"] == "published" and (r["views"] is not None or r["reach"] is not None)]

        def agg(field):
            groups = {}
            for r in published:
                k = r.get(field) or ""
                if not k:
                    continue
                g = groups.setdefault(k, {"reels": 0, "views": 0.0, "reach": 0.0, "us_w": 0.0, "us_reach": 0.0, "visits": 0.0, "watch": []})
                g["reels"] += 1
                g["views"] += float(r["views"] or 0)
                g["reach"] += float(r["reach"] or 0)
                if r["us_pct"] is not None and r["reach"]:
                    g["us_w"] += float(r["us_pct"]) * float(r["reach"]); g["us_reach"] += float(r["reach"])
                g["visits"] += float(r["profile_visits"] or 0)
                if r["avg_watch_seconds"] is not None:
                    g["watch"].append(float(r["avg_watch_seconds"]))
            out = [{"key": k, "reels": g["reels"], "avg_views": round(g["views"] / g["reels"]), "avg_reach": round(g["reach"] / g["reels"]),
                    "usr_pct": round(g["us_w"] / g["us_reach"], 1) if g["us_reach"] else None,
                    "profile_visit_rate_pct": round(100 * g["visits"] / g["reach"], 2) if g["reach"] and g["visits"] else None,
                    "avg_watch_s": round(sum(g["watch"]) / len(g["watch"]), 1) if g["watch"] else None,
                    "sample": "small" if g["reels"] < 5 else "ok"} for k, g in groups.items()]
            return sorted(out, key=lambda r: (-(r["usr_pct"] or 0), -r["avg_views"]))
        data = {"reels_sent_to_library": len(rows), "published_with_results": len(published),
                "by": {f: agg(f) for f in ("mode", "methods", "first_frame_mode", "kept_look_audit", "first_frame_engine", "video_engine", "outfit", "background", "account")},
                "reels": rows[-60:],
                "how_to_use": "Choose routes, engines and USR outfits/backgrounds that won views and organic US % for this account; "
                              "small samples are hints, not proof; ask the operator before changing a default."}
        cache[key] = (time.time(), data)
        return 200, data

    def usr_library(self, query):
        """GET the Marketing USR library for the Reels Factory USR page and HUD widget. Only package_id/from/to
        pass through; the token never leaves this process. Cached briefly so the HUD poll stays light."""
        q = {}
        pid = (query.get("package_id") or [""])[0]
        if pid:
            if not USR_ID.fullmatch(pid):
                return 400, {"error": "package_id is not valid"}
            q["package_id"] = pid
            a, b = (query.get("from") or [""])[0], (query.get("to") or [""])[0]
            if a or b:
                if not (a.isdigit() and b.isdigit()):
                    return 400, {"error": "from and to are version numbers"}
                q.update({"from": a, "to": b})
        key = tuple(sorted(q.items()))
        cache = self.__dict__.setdefault("_usr_cache", {})
        hit = cache.get(key)
        if hit and time.time() - hit[0] < 15:
            return hit[1], hit[2]
        try:
            token = Path(self.cfg.get("usr_read_token_file", "/etc/hole-marketing/usr-read.token")).read_text().strip()
        except OSError:
            return 503, {"error": "USR library not connected on this server"}
        url = self.cfg.get("usr_library_url", "http://127.0.0.1:8765/api/usr-library")
        if q:
            url += "?" + "&".join(f"{k}={urllib.parse.quote(v)}" for k, v in q.items())
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                code, data = 200, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            code = error.code
            try:
                data = json.loads(error.read() or b"{}")
            except ValueError:
                data = {}
            data = {"error": str(data.get("error") or f"Marketing answered {code}")[:300]}
        except (OSError, ValueError):
            return 502, {"error": "Marketing dashboard did not answer"}
        if len(cache) > 64:
            cache.clear()
        cache[key] = (time.time(), code, data)
        return code, data

    # ---- jobs page for people (dashboard sign-in) ----
    STATE_COLOURS = {"queued": "#9aa0a6", "claimed": "#f9ab00", "running": "#1a73e8", "completed": "#188038",
                     "failed": "#d93025", "blocked": "#e37400", "cancelled": "#80868b"}

    def results_json(self):
        """Owner 2026-10-22: every EC a job delivered (master + RVs), newest first, for the Finished Reels page."""
        import re as _re
        out = []
        with self.broker._db() as db:
            rows = [dict(r) for r in db.execute("SELECT job_id, payload, created_at, updated_at, state FROM jobs ORDER BY created_at DESC")]
        for row in rows:
            arts = {a["name"]: a for a in self.broker.artifacts(row["job_id"])}
            vids = sorted(n for n in arts if n.lower().endswith((".mp4", ".mov", ".webm")))
            if not vids:
                continue
            try:
                p = json.loads(row["payload"] or "{}")
            except ValueError:
                p = {}
            def _load(name):
                try:
                    return json.loads(Path(arts[name]["path"]).read_text(encoding="utf-8")) if name in arts else {}
                except (OSError, ValueError):
                    return {}
            cards = _load("episode-cards.json")
            cards = cards if isinstance(cards, dict) else {}
            by_ec = {e.get("ec_id"): e for e in (cards.get("ecs") or []) if isinstance(e, dict)}
            rv_notes = cards.get("rv_jobs") if isinstance(cards.get("rv_jobs"), dict) else {}
            _qm = _load("qa-manifest.json")
            qa = _qm.get("gates") if isinstance(_qm, dict) else None
            if isinstance(qa, list):   # older jobs list their gates per EC
                qa = {g.get("ec_id"): g for g in qa if isinstance(g, dict) and g.get("ec_id")}
            qa = qa if isinstance(qa, dict) else {}
            groups = {}
            for n in vids:
                m = _re.match(r"^(.+?)[-_](master|RV\d+)(?:[-_]final)?\.(?:mp4|mov|webm)$", n, _re.I)
                ec, kind = (m.group(1), m.group(2)) if m else (_re.sub(r"\.(mp4|mov|webm)$", "", n, flags=_re.I), "other")
                groups.setdefault(ec, []).append((kind, n))
            for ec, files in groups.items():
                files.sort(key=lambda kn: (kn[0] != "master", kn[0]))
                card = by_ec.get(ec) or {}
                fq = (qa.get(ec) or {}).get("final_qa") if isinstance(qa.get(ec), dict) else None
                verdict = fq.get("verdict") if isinstance(fq, dict) else fq
                dna = card.get("reel_dna") or {}
                out.append({"job_id": row["job_id"], "job_state": row["state"], "created_at": row["created_at"], "updated_at": row["updated_at"],
                            "cluster": p.get("cluster") or card.get("strategy_cluster") or "", "account": p.get("account") or card.get("account") or "",
                            "ec_id": ec, "origin": card.get("origin") or "", "stage": card.get("stage_tag") or p.get("workstream") or "",
                            "synopsis": card.get("synopsis") or "", "hook": dna.get("hook") or "", "source": card.get("source") or "",
                            "qa": verdict or "", "rv_axis": cards.get("rv_edit_axis") or "",
                            "videos": [{"kind": k, "label": "Master" if k == "master" else k.upper() if k != "other" else n,
                                        "note": rv_notes.get(k.upper(), "") if k != "master" else "",
                                        "url": f"/bridge/jobs/{row['job_id']}/files/{n}", "poster": f"/bridge/jobs/{row['job_id']}/poster/{n}.jpg"}
                                       for k, n in files]})
        return {"ecs": out, "now": time.time()}

    def prompts_index(self):
        """The editable worker prompts and skills (exported by /root/prompt_editor.py) plus recent save results."""
        try:
            idx = json.loads((PROMPTS_DIR / "current" / "index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            idx = {"files": [], "error": "The prompt list is not ready yet (the root helper exports it every minute)."}
        res = []
        for p in sorted((PROMPTS_DIR / "results").glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:30]:
            try:
                res.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        queued = [p.stem for p in (PROMPTS_DIR / "inbox").glob("*.json")]
        return {**idx, "results": res, "queued": queued}

    def prompt_file(self, key):
        row = next((r for r in self.prompts_index().get("files") or [] if r.get("key") == key), None)
        if not row:
            return None
        try:
            return {**row, "content": (PROMPTS_DIR / "current" / "files" / row["file"]).read_text(encoding="utf-8")}
        except OSError:
            return None

    def prompt_save(self, person, body):
        import secrets as _secrets
        if person != "Vincent":
            return 403, {"error": "Only Vincent can change the worker prompts."}
        key, content = str(body.get("key") or ""), body.get("content")
        if not self.prompt_file(key) or not isinstance(content, str) or not content.strip() or len(content) > 400_000:
            return 400, {"error": "Unknown file, or empty / too large content."}
        rid = time.strftime("%Y%m%d-%H%M%S") + "-" + _secrets.token_hex(3)
        (PROMPTS_DIR / "inbox").mkdir(parents=True, exist_ok=True)
        tmp = PROMPTS_DIR / "inbox" / (rid + ".tmp")
        tmp.write_text(json.dumps({"id": rid, "key": key, "content": content, "base_sha": str(body.get("base_sha") or ""),
                                   "by": person, "reason": str(body.get("reason") or "")[:300], "at": time.time()}, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(tmp.with_suffix(".json"))
        return 200, {"id": rid, "status": "queued", "note": "Saving: the change applies in a few seconds."}

    def poster(self, job_id, name):
        """A small JPEG frame for a job video (cached under /var/lib/dot-bridge/posters)."""
        import subprocess
        src = next((Path(a["path"]) for a in self.broker.artifacts(job_id) if a["name"] == name), None)
        if not src or not src.is_file():
            return None
        dst = Path("/var/lib/dot-bridge/posters") / job_id / (name + ".jpg")
        if not dst.is_file() or dst.stat().st_mtime < src.stat().st_mtime:
            dst.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "0.8", "-t", "3", "-i", str(src), "-frames:v", "1", "-vf", "thumbnail=60,scale=360:-2",
                            "-q:v", "5", str(dst)], timeout=30, capture_output=True)
        return dst.read_bytes() if dst.is_file() else None

    def _page(self, title, body, refresh=True, wide=False):
        meta = "<meta http-equiv=refresh content=10>" if refresh else ""
        frame = "padding:14px 16px 24px" if wide else "max-width:1320px;margin:0 auto;padding:18px 18px 40px"
        return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                + meta + f"<title>{html.escape(title)}</title><link rel=preconnect href=https://fonts.googleapis.com>"
                "<body style='margin:0;background:#0e0e10;color:#ececef;font:14.5px/1.5 \"TikTok Sans\",-apple-system,"
                f"\"Segoe UI\",Roboto,sans-serif'><div style='{frame}'>"
                "<style>:root{--bg:#141414;--bg2:#1a1a1a;--card:#1a1a1a;--card2:#212428;--line:#40454a;--txt:#e1e4e8;"
                "--mut:#8b8b93;--acc:#c7b8ff;--green:#8fbf9a}table{border-collapse:collapse;width:100%}"
                "td,th{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}"
                "th{font-weight:600;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.04em}"
                ".pill{color:#fff;border-radius:10px;padding:1px 8px;font-size:12px}a{color:#a78bfa}"
                "h1{font-size:22px;margin:4px 0 10px}h2{font-size:16px;margin:18px 0 8px}"
                "</style>" + body + "</div>")

    def jobs_page(self, person):
        def when(ts):
            return time.strftime("%d %b %H:%M", time.localtime(ts)) if ts else ""
        pcs = " &middot; ".join(f"<b>{html.escape(p['pc'])}</b> {'online' if p['online'] else 'offline'}"
                                for p in self.pcs())
        rows = []
        for j in self.broker.list_jobs():
            colour = self.STATE_COLOURS.get(j["state"], "#5f6368")
            last = self.broker.events_for(j["job_id"])[-1:]
            note = ""
            if last:
                d = last[0]["data"]
                note = html.escape(str(d.get("message") or d.get("reason") or d.get("summary") or last[0]["kind"])[:140])
            rows.append(f"<tr><td><a href='/bridge/jobs/{html.escape(j['job_id'])}'>{html.escape(self.job_name(j['job_id']))}</a>"
                        f"<br><small style='color:#8b949e;font-family:monospace'>{html.escape(j['job_id'])}</small></td>"
                        f"<td><span class=pill style='background:{colour}'>{j['state']}</span></td>"
                        f"<td>{html.escape(j['target_pc'])}</td><td>{html.escape(j['owner'] or '')}</td>"
                        f"<td>{when(j['created_at'])}</td><td>{when(j['updated_at'])}</td><td>{note}</td></tr>")
        running = [j for j in self.broker.list_jobs() if j["state"] in ("claimed", "running")]
        agents = "".join(
            f"<div style='border:1px solid #1a73e855;border-radius:12px;padding:10px 14px;margin:6px 0'>"
            f"<span class=pill style='background:#1a73e8'>running</span> "
            f"<a href='/bridge/jobs/{html.escape(j['job_id'])}'><b>{html.escape(j['job_id'])}</b></a> on "
            f"<b>{html.escape(j['target_pc'])}</b> &middot; {int((time.time() - j['updated_at']) // 60)} min since last "
            f"update &middot; {html.escape(self._latest(j['job_id']))}</div>" for j in running)
        agents = (f"<h2>Agents running now ({len(running)})</h2>" + agents) if running else \
            "<h2>Agents running now</h2><p>None right now.</p>"
        table = ("<table><tr><th>Job</th><th>State</th><th>PC</th><th>Owner</th><th>Sent</th><th>Updated</th>"
                 "<th>Latest</th></tr>" + "".join(rows) + "</table>") if rows else "<p>No jobs yet.</p>"
        return self._page("Claude jobs", f"<h1>Claude jobs</h1><p><a href='/bridge/jobs/live' style='font-weight:600'>"
                                         f"Open the live dashboard &rarr;</a></p><p>Signed in as {html.escape(person)} &middot; {pcs} "
                                         f"&middot; refreshes every 10 s</p>{agents}<h2>All jobs</h2>{table}")

    def _latest(self, job_id):
        for e in reversed(self.broker.events_for(job_id)):
            d = e["data"]
            msg = d.get("message") or d.get("reason") or d.get("summary")
            if msg and not str(msg).startswith("Owner rules re-pinned"):
                return str(msg)[:120]
        return ""

    def _event_text(self, e):
        d, k = e["data"], e["kind"]
        if k == "gate":
            label = f"{d.get('ec_id')} {self.GATE_LABEL.get(d.get('gate'), d.get('gate'))}"
            return (f"{label} approved by {d.get('by')}" if d.get("decision") == "approved"
                    else f"{label} sent back by {d.get('by')}: {d.get('note', '')}")
        if k == "mode":
            return f"Mode changed to {d.get('mode')} by {d.get('by')}"
        return str(d.get("message") or d.get("reason") or d.get("summary") or d.get("by") or "")

    def job_events_json(self, job_id, after):
        row = self.broker.job(job_id)
        if not row:
            return None
        events = [{"id": e["id"], "ts": e["ts"], "kind": e["kind"], "by": e["data"].get("by"),
                   "stage": e["data"] if e["kind"] in ("stage", "ec") else None,
                   "text": self._event_text(e)[:2000]}
                  for e in self.broker.events_for(job_id) if e["id"] > after]
        media = [{"name": a["name"], "url": f"/bridge/jobs/{job_id}/files/{a['name']}"}
                 for a in self.broker.artifacts(job_id) if Path(a["name"]).suffix.lower() in MEDIA_TYPES]
        return {"state": row["state"], "events": events, "pending": self.broker.pending_messages(job_id),
                "files": media}

    STAGES = ["source", "first_frame", "outfit", "background", "body_fix", "storyboard", "audio", "video_master",
              "rv_edit", "export", "reference_pack", "edit_export", "final_qa"]
    ERROR_KINDS = ("provider_flag", "provider_error", "timeout", "qa_fail", "input_missing", "budget")
    # Default fallback order (owner 2026-10-21): images Nano Banana 2.1 -> GPT Image 2.5 Sunburst; body match Seedream ->
    # Nano Banana (H-cup, run twice); video Kling 4.0 -> Kling 3.0 on the same tool, Motion Control 3.0 -> 2.6;
    # WAN / Seedance -> Kling 4.0. Approved engines only.
    FALLBACK = (("google/nano-banana-2.1", "GPT Image 2.5 Sunburst", "openai/gpt-image-2.5-sunburst/edit"),
                ("nano-banana-2.1", "GPT Image 2.5 Sunburst", "openai/gpt-image-2.5-sunburst/edit"),
                ("openai/gpt-image-2.5", "Nano Banana 2.1", "google/nano-banana-2.1/edit"),
                ("gpt-image-2.5", "Nano Banana 2.1", "google/nano-banana-2.1/edit"),
                ("bytedance/seedream-", "Nano Banana 2.1 (H-cup, run twice)", "google/nano-banana-2.1/edit"),
                ("kling-mcp:motion_control", "Kling Motion Control 2.6 (kling-video-v2_6)", "kling-mcp:motion_control"),
                ("kling-mcp:image_to_video", "Kling 3.0 (kling-video-v3_0)", "kling-mcp:image_to_video"),
                ("kling-mcp:omni_ref_video", "Kling 3.0 Omni (kling-video-v3_0_omni)", "kling-mcp:omni_ref_video"),
                ("kling-mcp:text_to_video", "Kling 3.0 (kling-video-v3_0)", "kling-mcp:text_to_video"),
                ("kling-mcp:", "Kling 3.0 (kling-video-v3_0)", "kling-mcp:image_to_video"),
                ("alibaba/wan-", "Kling 4.0", "kling-mcp:image_to_video"),
                ("wavespeed-ai/wan-", "Kling Motion Control", "kling-mcp:motion_control"),
                ("bytedance/seedance-", "Kling 4.0", "kling-mcp:image_to_video"))

    @classmethod
    def recommend(cls, engine):
        engine = str(engine or "")
        for prefix, label, model in cls.FALLBACK:
            if engine.startswith(prefix):
                kinds = {"alibaba/wan-3.0": ("reference-to-video", "text-to-video", "video-edit", "video-extend"),
                         "bytedance/seedance-2.5": ("text-to-video", "video-edit", "video-extend")}  # Seedance takes refs via image-to-video
                for fam, ok in kinds.items():
                    if model.startswith(fam):
                        kind = next((k for k in ok if k in engine), None)
                        if kind:
                            model = fam + "/" + kind
                return {"label": label, "engine": model}
        return {"label": "another approved engine", "engine": ""}

    def _lessons_path(self):
        return Path(self.cfg["state_dir"]) / "failure_lessons.json"

    def save_lesson(self, job_id, ec_id, gate, choice, engine, note, by):
        """Remember how a person solved a stuck step, so dot and Claude try that first next time."""
        last = {}
        for e in self.broker.events_for(job_id):
            d = e["data"]
            if e["kind"] == "stage" and d.get("ec_id") == ec_id and d.get("stage") == gate and d.get("status") == "failed":
                last = d
        payload = (self.broker.job(job_id) or {}).get("payload") or {}
        row = {"at": self.broker.clock(), "job_id": job_id, "ec_id": ec_id, "gate": gate, "account": payload.get("account") or "",
               "workstream": payload.get("workstream") or "", "failed_engine": last.get("engine", ""), "error_kind": last.get("error_kind", ""),
               "problem": last.get("error", ""), "tried_fix": last.get("fix", ""),
               "solution": {"choice": choice, "engine": engine or "", "note": note}, "by": by}
        path = self._lessons_path()
        try:
            rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        except (OSError, ValueError):
            rows = []
        rows = (rows + [row])[-500:]
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    @staticmethod
    def _family(engine):
        e = str(engine or "")
        if e.startswith("kling-mcp:"):
            return "kling"
        parts = e.split("/")
        return parts[0] + "/" + parts[1].split("-")[0] if len(parts) > 1 else e

    def _lesson_rows(self):
        try:
            rows = json.loads(self._lessons_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        # Did the team's solution work? The same Reel step succeeded after the direction.
        for r in rows:
            if "worked" in r:
                continue
            ok = any(e["kind"] == "stage" and e["ts"] > r.get("at", 0) and e["data"].get("ec_id") == r.get("ec_id")
                     and e["data"].get("stage") == r.get("gate") and e["data"].get("status") in ("done", "accepted")
                     for e in self.broker.events_for(r.get("job_id", "")))
            r["worked"] = ok if ok else None
        return rows

    def promoted(self):
        """Learned defaults: a solution that worked at least twice for the same gate + engine family + error kind."""
        groups = {}
        for r in self._lesson_rows():
            sol = r.get("solution") or {}
            if not r.get("worked") or sol.get("choice") not in ("provider", "note"):
                continue
            key = (r.get("gate"), self._family(r.get("failed_engine")), r.get("error_kind") or "", sol.get("choice"),
                   sol.get("engine") or "", sol.get("note") if sol.get("choice") == "note" else "")
            groups[key] = groups.get(key, 0) + 1
        return [{"gate": k[0], "failed_engine_family": k[1], "error_kind": k[2], "solution": {"choice": k[3], "engine": k[4], "note": k[5]},
                 "worked_times": n} for k, n in groups.items() if n >= 2]

    def recommend_for(self, engine, gate="", error_kind=""):
        """The board's recommendation: a learned default first, else the standard fallback pair."""
        fam = self._family(engine)
        for rule in self.promoted():
            if rule["gate"] == gate and rule["failed_engine_family"] == fam and rule["error_kind"] in ("", error_kind or "") \
                    and rule["solution"]["engine"]:
                eng = rule["solution"]["engine"]
                return {"label": f"{eng.split('/')[1] if '/' in eng else eng} (learned, worked {rule['worked_times']}x)", "engine": eng}
        return self.recommend(engine)

    def cost_outcome(self, outcomes=None, days=90):
        """Cost vs result (owner 2026-10-20): factory spend per Marketing Test / cluster / engine, joined with the Test's
        outcome from Marketing (strong / qualified ECs). Spend comes from the stage reports' variables.cost_usd."""
        since = self.broker.clock() - days * 86400
        with self.broker._db() as db:
            rows = db.execute("SELECT e.data, j.payload, j.job_id FROM events e JOIN jobs j ON j.job_id = e.job_id "
                              "WHERE e.kind = 'stage' AND e.ts >= ? ORDER BY e.id", (since,)).fetchall()
        by_test, by_cluster, by_engine, total = {}, {}, {}, 0.0
        for row in rows:
            d = json.loads(row["data"])
            try:
                cost = float((d.get("variables") or {}).get("cost_usd") or 0)
            except (TypeError, ValueError):
                cost = 0.0
            payload = json.loads(row["payload"] or "{}") or {}
            test = payload.get("marketing_test") or ("(prepared, no Test yet)" if (payload.get("plan") or {}).get("preparation") else "(no Test)")
            cluster = payload.get("cluster") or "(no cluster)"
            engine = d.get("engine") or (d.get("variables") or {}).get("model") or "(unknown)"
            total += cost
            t = by_test.setdefault(test, {"test_id": test, "spend_usd": 0.0, "jobs": set(), "reels_done": 0})
            t["spend_usd"] += cost
            t["jobs"].add(row["job_id"])
            if d.get("stage") in ("rv_edit", "video_master") and d.get("status") == "done":
                t["reels_done"] += 1
            by_cluster[cluster] = by_cluster.get(cluster, 0.0) + cost
            e = by_engine.setdefault(engine, {"engine": engine, "spend_usd": 0.0, "accepted": 0, "outputs": 0})
            e["spend_usd"] += cost
            e["outputs"] += int(d.get("status") == "done")
            e["accepted"] += int(d.get("status") == "accepted")
        tests = []
        for t in by_test.values():
            o = (outcomes or {}).get(t["test_id"]) or {}
            strong, qual = o.get("strong_ecs"), o.get("qualified_ecs")
            tests.append({"test_id": t["test_id"], "spend_usd": round(t["spend_usd"], 2), "jobs": len(t["jobs"]),
                          "reels_done": t["reels_done"], "stage": o.get("stage"), "cluster": o.get("cluster"),
                          "result": o.get("result") or o.get("decision") or o.get("gate"), "strong_ecs": strong, "qualified_ecs": qual,
                          "cost_per_strong_ec": round(t["spend_usd"] / strong, 2) if strong else None,
                          "cost_per_qualified_ec": round(t["spend_usd"] / qual, 2) if qual else None,
                          "cost_per_reel": round(t["spend_usd"] / t["reels_done"], 2) if t["reels_done"] else None})
        tests.sort(key=lambda x: -x["spend_usd"])
        engines = [{**e, "spend_usd": round(e["spend_usd"], 2),
                    "cost_per_accepted": round(e["spend_usd"] / e["accepted"], 2) if e["accepted"] else None} for e in by_engine.values()]
        engines.sort(key=lambda x: -x["spend_usd"])
        qualified = sum(x["qualified_ecs"] or 0 for x in tests)
        return {"days": days, "total_spend_usd": round(total, 2), "tests": tests,
                "clusters": [{"cluster": k, "spend_usd": round(v, 2)} for k, v in sorted(by_cluster.items(), key=lambda kv: -kv[1])],
                "engines": engines, "qualified_ecs": qualified,
                "cost_per_qualified_ec": round(total / qualified, 2) if qualified else None,
                "rule": "Spend from the factory's stage reports; outcomes from Marketing. Read only - never changes a budget."}

    def scorecard(self, query=None):
        """Engine scorecard from every stage report: per gate x engine, optional account/gate filter and day window."""
        q = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        try:
            days = max(1, min(int(q.get("days") or 30), 365))
        except ValueError:
            days = 30
        since = self.broker.clock() - days * 86400
        with self.broker._db() as db:
            rows = db.execute("SELECT e.data, j.payload FROM events e JOIN jobs j ON j.job_id = e.job_id "
                              "WHERE e.kind = 'stage' AND e.ts >= ? ORDER BY e.id", (since,)).fetchall()
        cells = {}
        for row in rows:
            d = json.loads(row["data"])
            engine = d.get("engine") or (d.get("variables") or {}).get("model") or ""
            status = d.get("status")
            if not engine or status not in ("done", "accepted", "rejected", "failed"):
                continue
            account = (json.loads(row["payload"] or "{}") or {}).get("account") or ""
            if (q.get("account") and account != q["account"]) or (q.get("gate") and d.get("stage") != q["gate"]):
                continue
            c = cells.setdefault((d.get("stage"), engine), {"gate": d.get("stage"), "engine": engine, "family": self._family(engine),
                                                            "outputs": 0, "failed": 0, "accepted": 0, "rejected": 0, "errors": {},
                                                            "tries_to_output": [], "cost_usd": 0.0, "accounts": set()})
            c["accounts"].add(account)
            if status == "done":
                c["outputs"] += 1
                if d.get("attempt"):
                    c["tries_to_output"].append(int(d["attempt"]) + (3 if d.get("phase") == "revise" else 6 if d.get("phase") == "fallback" else 0))
            elif status == "failed":
                c["failed"] += 1
                kind = d.get("error_kind") or "other"
                c["errors"][kind] = c["errors"].get(kind, 0) + 1
            elif status == "accepted":
                c["accepted"] += 1
            elif status == "rejected":
                c["rejected"] += 1
            try:
                c["cost_usd"] += float((d.get("variables") or {}).get("cost_usd") or 0)
            except (TypeError, ValueError):
                pass
        out = []
        for c in cells.values():
            runs = c["outputs"] + c["failed"]
            reviewed = c["accepted"] + c["rejected"]
            out.append({**{k: c[k] for k in ("gate", "engine", "family", "outputs", "failed", "accepted", "rejected", "errors")},
                        "runs": runs, "success_rate": round(c["outputs"] / runs, 3) if runs else None,
                        "false_flag_rate": round(c["errors"].get("provider_flag", 0) / runs, 3) if runs else None,
                        "qa_accept_rate": round(c["accepted"] / reviewed, 3) if reviewed else None,
                        "avg_tries_to_output": round(sum(c["tries_to_output"]) / len(c["tries_to_output"]), 2) if c["tries_to_output"] else None,
                        "cost_usd": round(c["cost_usd"], 2), "accounts": sorted(a for a in c["accounts"] if a)})
        out.sort(key=lambda r: (str(r["gate"]), -(r["qa_accept_rate"] or 0), -(r["success_rate"] or 0), -r["runs"]))
        best = {}
        for r in out:
            if r["runs"] >= 3 and r["gate"] not in best:
                best[r["gate"]] = {"engine": r["engine"], "success_rate": r["success_rate"], "qa_accept_rate": r["qa_accept_rate"], "runs": r["runs"]}
        return 200, {"days": days, "account": q.get("account") or None, "engines": out, "best_by_gate": best, "learned_defaults": self.promoted(),
                     "how_to_use": "Prefer the gate's best engine (3+ runs, highest QA accept then success) unless the route needs another; "
                                   "avoid engines with a high false-flag rate for that gate; try learned defaults first when a step fails."}

    def lessons(self, query):
        """Saved solutions, newest first, filtered by gate / engine family / error kind / account."""
        rows = self._lesson_rows()
        q = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
        fam = lambda e: str(e or "").split("/")[0] + "/" + (str(e or "").split("/")[1].split("-")[0] if "/" in str(e or "") else "")
        out = [r for r in rows
               if (not q.get("gate") or r.get("gate") == q["gate"])
               and (not q.get("error_kind") or r.get("error_kind") == q["error_kind"])
               and (not q.get("account") or r.get("account") == q["account"])
               and (not q.get("engine") or fam(r.get("failed_engine")) == fam(q["engine"]))]
        return 200, {"lessons": list(reversed(out))[:20], "total": len(out), "learned_defaults": self.promoted(),
                     "how_to_use": "Before asking a person, try the newest matching solution (same gate, engine family and error)."}

    def direction(self, job_id, ec_id, gate, choice, engine, note, by):
        """A person's direction for a Reel step that failed after its own retries and fallbacks."""
        row = self.broker.job(job_id)
        if not row:
            return 404, {"error": "no such job"}
        if choice not in ("retry", "provider", "gate_off", "note") or not str(ec_id or "").strip() or gate not in ALL_GATES:
            return 400, {"error": "ec_id, gate and choice (retry | provider | gate_off | note) are required"}
        note = str(note or "").strip()[:1000]
        label = f"{ec_id} {self.GATE_LABEL.get(gate, gate)}"
        if choice == "gate_off":
            code, out = self.gate_switch(job_id, gate, False, note or f"turned off by {by} after repeated failures", by)
            if code != 200:
                return code, out
            text = f"- {label}: {by} turned this gate off ({note or 'not needed'}); continue with the next gate."
        elif choice == "provider":
            eng = str(engine or "").strip()
            if not eng.startswith(contract.APPROVED_ENGINES):
                return 400, {"error": "pick an approved engine (Seedance, WAN, GPT Image 2.5, Nano Banana 2.1, or Kling)"}
            text = f"- {label}: {by} says retry this step on {eng} (fresh 3 tries)." + (f" Note: {note}" if note else "")
        elif choice == "retry":
            text = f"- {label}: {by} says retry this step on the same engine (fresh 3 tries)." + (f" Note: {note}" if note else "")
        else:
            if not note:
                return 400, {"error": "write the direction for Claude"}
            text = f"- {label}: direction from {by}: {note}"
        self.broker.event(job_id, "direction", {"ec_id": ec_id, "gate": gate, "choice": choice, "engine": engine or "", "note": note, "by": by})
        self.save_lesson(job_id, ec_id, gate, choice, engine, note, by)
        self.broker.queue_note(job_id, text, "gates")
        return 200, {"job_id": job_id, "ec_id": ec_id, "gate": gate, "choice": choice, "sent_to_claude": text}

    GATE_LABEL = {"first_frame": "First frame", "outfit": "Outfit", "background": "Background", "body_fix": "Body match",
                  "storyboard": "Storyboard", "audio": "Audio", "video_master": "Video master", "rv_edit": "RV edits",
                  "reference_pack": "Reference pack", "edit_export": "Edit & export", "final_qa": "Final QA"}
    ROUTE_MODE = {"direct_copy": "Direct copy", "reference_led": "Reference-led", "remix": "Remix", "original": "Original"}
    ROUTE_METHOD = {"A": "first frame→video", "B": "storyboard→video", "C": "refs→video", "D": "text→video", "E": "motion transfer",
                    "F": "video edit", "G": "extend", "H": "talking avatar", "I": "edit & assembly"}

    @staticmethod
    def route_of(payload):
        r = ((payload or {}).get("plan") or {}).get("route")
        return r if isinstance(r, dict) else None

    def gate_overrides(self, job_id):
        """dot's gate switches for a job (latest per gate): {gate: (applies, reason)}."""
        out = {}
        for e in self.broker.events_for(job_id):
            if e["kind"] == "gate_route" and e["data"].get("gate") in ALL_GATES:
                out[e["data"]["gate"]] = (bool(e["data"].get("applies")), str(e["data"].get("reason") or ""))
        return out

    def gate_switch(self, job_id, gate, applies, reason, by):
        """Turn one gate off (with a reason) or back on for every Reel of a job."""
        row = self.broker.job(job_id)
        if not row:
            return 404, {"error": "no such job"}
        if gate not in ALL_GATES or not isinstance(applies, bool):
            return 400, {"error": f"gate (one of {', '.join(ALL_GATES)}) and applies (true/false) are required"}
        reason = str(reason or "").strip()[:300]
        if not applies and not reason:
            return 400, {"error": "say why this gate is not needed"}
        before, _ = self.job_gates(row["payload"], self.gate_overrides(job_id))
        if not applies and before == [gate]:
            return 409, {"error": "a Reel needs at least one gate"}
        self.broker.event(job_id, "gate_route", {"gate": gate, "applies": applies, "reason": reason, "by": by})
        order, display = self.job_gates(row["payload"], self.gate_overrides(job_id))
        if row["state"] in ("queued", "claimed", "running", "waiting"):
            self.broker.queue_note(job_id, f"- Gate {self.GATE_LABEL.get(gate, gate)} turned {'on' if applies else 'off'} by {by}"
                                   + (f": {reason}" if reason else "") + f". This job's gates now: {', '.join(order)}.", "gates")
        for reel in {g["ec_id"] for g in self.broker.gates(job_id)}:
            self._maybe_handoff(job_id, reel)
        return 200, {"job_id": job_id, "gate": gate, "applies": applies, "gates": order,
                     "skipped": {g: why for g, why in display if why}, **self.watch_links(job_id)}

    @classmethod
    def job_gates(cls, payload, overrides=None):
        """The gates a job's Reels pass (owner 2026-10-19): dot's route plan, else the fixed 8 for older jobs.
        Returns (order, display): order = gates to approve; display = [(gate, skip_reason or None)] in route order."""
        route = cls.route_of(payload)
        if not route or not isinstance(route.get("gates"), list):
            return cls._apply_overrides([(g, None) for g in GATES], overrides)
        display = []
        for g in route["gates"]:
            if not isinstance(g, dict) or g.get("gate") not in ALL_GATES:
                continue
            name = g["gate"]
            if g.get("applies") is False:
                display.append((name, str(g.get("reason") or "not needed on this route")[:200]))
                continue
            display.append((name, None))
            if name == "first_frame":
                subs, skipped = g.get("sub_steps") or [], g.get("skipped") or {}
                for sub in ("outfit", "background", "body_fix"):
                    if sub in subs:
                        display.append((sub, None))
                    elif sub in skipped:
                        display.append((sub, str(skipped[sub])[:200]))
        seen, out = set(), []
        for gate, why in display:
            if gate not in seen:
                seen.add(gate)
                out.append((gate, why))
        return cls._apply_overrides(out, overrides)

    @staticmethod
    def _apply_overrides(display, overrides):
        display = list(display)
        for gate, (applies, reason) in (overrides or {}).items():
            names = [g for g, _ in display]
            if gate in names:
                display[names.index(gate)] = (gate, None if applies else (reason or "turned off by dot"))
            elif applies:
                at = next((i for i, (g, _) in enumerate(display) if ALL_GATES.index(g) > ALL_GATES.index(gate)), len(display))
                display.insert(at, (gate, None))
        order = [g for g, why in display if why is None]
        return (order, display) if order else (list(GATES), [(g, None) for g in GATES])

    @classmethod
    def route_summary(cls, payload):
        route = cls.route_of(payload)
        if not route:
            return None
        clips = [c for c in route.get("clips") or [] if isinstance(c, dict)][:12]
        methods = []
        for c in clips:
            m = cls.ROUTE_METHOD.get(str(c.get("method")), str(c.get("method") or ""))
            if m and m not in methods:
                methods.append(m)
        mode = route.get("mode")
        return {"mode": mode, "mode_label": cls.ROUTE_MODE.get(mode, mode), "methods": methods,
                "creative": mode in ("reference_led", "remix", "original"),
                "clips": [{"clip": c.get("clip"), "beat": c.get("beat"), "method": cls.ROUTE_METHOD.get(str(c.get("method")), c.get("method")),
                           "recipe": c.get("first_frame_recipe"), "engine": c.get("engine"), "image_model": c.get("image_model"),
                           "duration_s": c.get("duration_s")} for c in clips]}
    DEFAULT_TAGS = {"qualification": ("qualification", "direct_copy"), "stage_a": ("stage_a", "direct_copy")}

    @staticmethod
    def grouping(payload, name):
        """Section (test/production), account and cluster for the board's Account -> Cluster grouping."""
        ws = payload.get("workstream") or ""
        account = payload.get("account") or (payload.get("plan") or {}).get("account_id") or ""
        return {"phase": contract.phase(ws), "workstream": ws, "account": account,
                "marketing_test": payload.get("marketing_test") or "", "cluster": payload.get("cluster") or name,
                # Owner 2026-10-21: made in advance, no Test yet (unposted inventory until dot assigns the Test)
                "prepared": bool((payload.get("plan") or {}).get("preparation"))}

    @staticmethod
    def reel_key(body):
        """One board tile per Reel: the Reel Workspace EC card id, plus the RV when the job makes RVs."""
        body = dict(body or {})
        ec, rv = str(body.get("ec_id") or "").strip(), str(body.get("rv_id") or "").strip()
        if ec and "·" not in ec:
            body["ec_card"] = ec
            body["ec_id"] = f"{ec}·{rv}" if rv else ec
        return body

    def _maybe_handoff(self, job_id, reel):
        """When all of a Reel's gates (its route's, or the fixed 8) are approved, list it for dot to send to the Reel library."""
        decided = {g["gate"]: g for g in self.broker.gates(job_id) if g["ec_id"] == reel}
        order, _ = self.job_gates((self.broker.job(job_id) or {}).get("payload"), self.gate_overrides(job_id))
        if not all(decided.get(g, {}).get("decision") == "approved" for g in order):
            return False
        card, rv = reel.split("·")[0], ""
        events = self.broker.events_for(job_id)
        for e in events:
            d = e["data"]
            if e["kind"] in ("ec", "stage") and d.get("ec_id") == reel:
                card, rv = d.get("ec_card") or card, d.get("rv_id") or rv
        url = final_video(events, reel)
        if not url:   # ap1128 B1: no finished video FILE yet -> no hand-off (never the job page); auto-approve / the rescue retry
            return False
        return self.broker.add_handoff(job_id, reel, card, rv, url)

    def handoff_context(self, job_id):
        payload = (self.broker.job(job_id) or {}).get("payload") or {}
        g = self.grouping(payload, "")
        return {"phase": g["phase"], "marketing_test": g["marketing_test"], "account": g["account"], "prepared": g["prepared"]}

    def gate_decision(self, job_id, ec_id, gate, decision, by, note="", via_dot=False):
        """Tick or send back one gate of one Reel. dot may only decide in autonomous mode and within the rules."""
        row = self.broker.job(job_id)
        if not row:
            return 404, {"error": "no such job"}
        order, display = self.job_gates(row["payload"], self.gate_overrides(job_id))
        skipped = {g: why for g, why in display if why}
        if gate in skipped:
            return 409, {"error": f"{gate} is not needed on this Reel's route ({skipped[gate]})"}
        if gate not in order or decision not in ("approved", "redo") or not str(ec_id or "").strip():
            return 400, {"error": f"ec_id, gate (one of this job's gates: {', '.join(order)}) and decision (approved or redo) are required"}
        if decision == "redo" and not str(note or "").strip():
            return 400, {"error": "a redo needs a note saying what to change"}
        if row["state"] == "cancelled":
            return 409, {"error": "this job was cancelled; its gates can't be ticked"}
        mode = self.broker.mode(job_id)
        if via_dot:
            if mode != "autonomous":
                return 409, {"error": "this job is in approval mode; a person ticks its gates"}
            cap = float((row["payload"].get("permissions") or {}).get("max_spend_usd") or 30)
            spent = self.job_stats(job_id)["cost"]
            if decision == "approved" and spent > cap:
                self.broker.event(job_id, "needs_person", {"message": f"dot could not approve {ec_id} {gate}: spend "
                                                                      f"${spent:.2f} is over the ${cap:.0f} cap"})
                return 409, {"error": f"spend ${spent:.2f} is over the ${cap:.0f} cap; a person has to decide"}
        self.broker.decide_gate(job_id, ec_id, gate, decision, by, str(note or ""))
        handoff = None
        if decision == "approved":
            self._maybe_handoff(job_id, ec_id)
            handoff = next((h for h in self.broker.handoffs(job_id=job_id) if h["reel"] == ec_id), None)
        label = f"{ec_id} {self.GATE_LABEL[gate]}"
        line = (f"- {label}: approved by {by}." if decision == "approved"
                else f"- {label}: REDO requested by {by}. Note: {str(note).strip()}")
        live = row["state"] in ("queued", "claimed", "running", "waiting")
        if decision == "redo" or (mode == "approval" and live):
            self.broker.queue_note(job_id, line, "gates")
        reply = {"job_id": job_id, "ec_id": ec_id, "gate": gate, "decision": decision, "by": by, "mode": mode}
        if handoff:
            reply["handoff"] = {**{k: handoff[k] for k in ("reel", "ec_card", "rv_id", "output_url", "status")},
                                **self.handoff_context(job_id)}
        return 200, reply

    def change_mode(self, job_id, mode, by):
        row = self.broker.job(job_id)
        if not row:
            return 404, {"error": "no such job"}
        if mode not in MODES:
            return 400, {"error": "mode must be approval or autonomous"}
        if mode == "autonomous" and row["target_pc"] == contract.SELF_RUN_PC:
            return 409, {"error": "dot is doing this job itself, so a person ticks every gate; it stays in approval mode"}
        if self.broker.mode(job_id) == mode:
            return 200, {"job_id": job_id, "mode": mode, "changed": False}
        self.broker.set_mode(job_id, mode, by)
        if row["state"] in ("queued", "claimed", "running", "waiting"):
            self.broker.queue_note(job_id, f"- Mode changed to {mode} by {by}: "
                                   + ("continue without waiting for approval; dot reviews the gates." if mode == "autonomous"
                                      else "from the next gate on, wait for approval before moving a Reel on."), "gates")
        return 200, {"job_id": job_id, "mode": mode, "changed": True}

    def gate_view(self, job_id):
        payload = (self.broker.job(job_id) or {}).get("payload")
        order, display = self.job_gates(payload, self.gate_overrides(job_id))
        return {"mode": self.broker.mode(job_id), "gates": self.broker.gates(job_id), "order": order,
                "skipped": {g: why for g, why in display if why}, "route": self.route_summary(payload), "labels": self.GATE_LABEL}

    def watch_links(self, job_id):
        base = self.cfg.get("public_base_url") or self.cfg.get("approval_base_url", "")
        return {"watch_url": f"{base}/bridge/jobs/{job_id}", "mission_control_url": f"{base}/bridge/jobs/live"}

    @staticmethod
    def _agent_name(payload, clusters):
        """A human name for an agent: the cluster dot named, else the clusters Claude reported, else a
        'Cluster:' line or C-code in the brief, else the brief's first sentence, else the job id."""
        if payload.get("cluster"):
            return str(payload["cluster"])
        if clusters:
            names = list(dict.fromkeys(clusters))
            return names[0] if len(names) == 1 else names[0] + f" +{len(names) - 1}"
        text = ((payload.get("brief") or {}).get("text") or "").strip()
        named = re.search(r"(?im)^\s*cluster\s*:\s*(.+?)\s*$", text)
        if named:
            return named.group(1)[:120]
        m = re.search(r"\b(C\d{1,2}\b[^.\n]{0,60})", text)
        if m:
            return m.group(1).strip(" :-")
        first = re.split(r"(?<=[.!?:])\s|\n", text, maxsplit=1)[0].strip()
        if first:
            return first[:64] + ("…" if len(first) > 64 else "")
        return payload.get("workstream") or payload.get("job_id") or "Agent"

    def job_name(self, job_id, payload=None):
        if payload is None:
            payload = (self.broker.job(job_id) or {}).get("payload") or {}
        clusters = [str(e["data"]["strategy_cluster"]) for e in self.broker.events_for(job_id)
                    if e["kind"] == "ec" and e["data"].get("strategy_cluster")]
        return self._agent_name({**payload, "job_id": job_id}, clusters)

    def executor_of(self, job_id, payload=None):
        """Who is doing the work now: the job's choice, or the agent that took over after a fallback."""
        if payload is None:
            payload = (self.broker.job(job_id) or {}).get("payload") or {}
        name = payload.get("executor") or "claude"
        for e in self.broker.events_for(job_id):
            if e["kind"] == "fallback" and e["data"].get("to"):
                name = e["data"]["to"]
        return name

    @staticmethod
    def clean_ec(body):
        body = BridgeService.reel_key(body)
        if not body.get("ec_id"):
            raise ValueError("ec_id is required")

        def tidy(v, depth=0):
            if isinstance(v, dict) and depth < 2:
                return {str(k)[:40]: tidy(x, depth + 1) for k, x in list(v.items())[:40]}
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return v
            return str(v)[:600]
        data = {k: tidy(body.get(k)) for k in ("ec_id", "ec_card", "rv_id", "title", "source", "strategy_cluster", "format",
                                               "strategic_role", "mechanism", "reel_dna", "variables")
                if body.get(k) not in (None, "", {})}
        if body.get("stage_tag") in ("qualification", "stage_a", "stage_b", "production", "c1_hook", "c2_format",
                                     "usr_repair", "pvr_repair"):
            data["stage_tag"] = body["stage_tag"]
        if body.get("origin") in ("direct_copy", "reference_led", "remix", "original"):
            data["origin"] = body["origin"]
        for key in ("url", "poster", "video"):
            url = str((data.get("source") or {}).get(key) or "") if isinstance(data.get("source"), dict) else ""
            if url and not url.startswith("https://"):
                data["source"].pop(key, None)
        return data

    @staticmethod
    def clean_stage(body):
        body = BridgeService.reel_key(body)
        if body.get("stage") not in BridgeService.STAGES or not body.get("ec_id"):
            raise ValueError("stage (one of the production steps) and ec_id are required")
        url = str(body.get("url") or "")
        if url and not url.startswith("https://"):
            raise ValueError("url must be https")
        return {"ec_id": str(body["ec_id"])[:120], "ec_card": str(body.get("ec_card") or "")[:80],
                "rv_id": str(body.get("rv_id") or "")[:40], "stage": body["stage"],
                "status": str(body.get("status") or "")[:20], "candidate": str(body.get("candidate") or "")[:20],
                "url": url[:1000], "title": str(body.get("title") or "")[:200],
                "variables": {str(k)[:40]: str(v)[:400] for k, v in (body.get("variables") or {}).items()},
                # Retry / fallback trail (owner 2026-10-19): which try this is, which engine ran it, why it failed.
                "attempt": max(0, min(int(body.get("attempt") or 0), 9)) if str(body.get("attempt") or "0").isdigit() else 0,
                "engine": str(body.get("engine") or "")[:120],
                "error_kind": body.get("error_kind") if body.get("error_kind") in BridgeService.ERROR_KINDS else "",
                "error": str(body.get("error") or "")[:300],
                # true when Claude used up its own retries and fallbacks: the board then asks a person for direction.
                "exhausted": body.get("exhausted") is True,
                "phase": body.get("phase") if body.get("phase") in ("retry", "revise", "fallback") else "",
                "fix": str(body.get("fix") or "")[:300]}

    def self_finish(self, job_id, state, summary, files):
        """dot closes its own job. completed needs every deliverable stored (text or a hosted https link)."""
        row = self.broker.self_run(job_id)
        payload = row["payload"]
        stored = {a["name"] for a in self.broker.artifacts(job_id)}
        links = {}
        tmp = Path(self.cfg["state_dir"]) / "incoming" / uuid.uuid4().hex
        for f in files or []:
            name = Path(str(f.get("name") or "")).name
            if not name:
                continue
            if f.get("url"):
                if not str(f["url"]).startswith("https://"):
                    raise ValueError(f"{name}: url must be https")
                links[name] = str(f["url"])[:1000]
                tmp.mkdir(parents=True, exist_ok=True)
                (tmp / name).write_text(f"Hosted output: {links[name]}\n", encoding="utf-8")
            elif f.get("text") is not None:
                tmp.mkdir(parents=True, exist_ok=True)
                (tmp / name).write_text(str(f["text"])[:2_000_000], encoding="utf-8")
            else:
                continue
            self.broker.store_artifact_any(job_id, tmp / name)
            stored.add(name)
        if state == "completed":
            missing = [d for d in payload.get("deliverables") or [] if d not in stored]
            if missing:
                return 409, {"error": "deliverables missing; send them in files (text, or url for hosted media)",
                             "missing": missing}
            agent = next((a for a in self.live_summary()["agents"] if a["job_id"] == job_id), None) or {}
            unticked = [f"{r['ec_id']} {self.GATE_LABEL[g['gate']]}" for r in agent.get("reels", [])
                        for g in r["gates"] if g["state"] not in ("ok", "dot")][:20]
            if unticked:
                return 409, {"error": "every gate of every Reel needs a person's tick before dot's own job is complete",
                             "unticked": unticked}
        result = {"schema": "reels-worker-report.v1", "job_id": job_id, "outcome": state, "executor": "dot",
                  "task_id": payload["task_id"], "test_id": payload.get("test_id"),
                  "files": sorted(stored), "links": links, "summary": str(summary or "")[:2000]}
        self.broker.self_state(job_id, state, result)
        return 200, {"job_id": job_id, "state": state, "files": sorted(stored), **self.watch_links(job_id)}

    def live_summary(self, window_s=3 * 3600):
        """Agents (jobs) active or recently finished, each with per-Reel stage maps, budget and a step ticker."""
        stages = self.STAGES
        now, out, ticker = time.time(), [], []
        day0 = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
        today, today_points = 0.0, []
        for j in self.broker.list_jobs(200):
            pending = self.broker.pending_messages(j["job_id"])
            active = j["state"] in ("queued", "claimed", "running", "waiting") or pending
            if not active and self.broker.is_archived(j, now):
                continue
            mode = self.broker.mode(j["job_id"])
            decisions = {(g["ec_id"], g["gate"]): g for g in self.broker.gates(j["job_id"])}
            library = {h["reel"]: h["status"] for h in self.broker.handoffs(job_id=j["job_id"])}
            full = self.broker.job(j["job_id"]) or {}
            payload = full.get("payload") or {}
            cap = float((payload.get("permissions") or {}).get("max_spend_usd") or payload.get("max_spend_usd") or 30)
            reels, latest, cost, clusters, steps, series = {}, "", 0.0, [], 0, []
            for e in self.broker.events_for(j["job_id"]):
                d, k = e["data"], e["kind"]
                if k in ("ec", "stage"):
                    ec = d.get("ec_id", "Reel")
                    r = reels.setdefault(ec, {"ec_id": ec, "done": [], "stages": {}, "candidates": [], "title": "",
                                              "updated": e["ts"]})
                    r["updated"] = e["ts"]
                if k in ("ec", "stage") and d.get("ec_card"):
                    r["ec_card"], r["rv_id"] = d["ec_card"], d.get("rv_id") or r.get("rv_id", "")
                if k == "ec":
                    r["title"] = d.get("title") or r["title"]
                    r["stage_tag"] = d.get("stage_tag") or r.get("stage_tag")
                    r["origin"] = d.get("origin") or r.get("origin")
                    if d.get("strategy_cluster"):
                        r["cluster"] = d["strategy_cluster"]
                        clusters.append(str(d["strategy_cluster"]))
                    src = d.get("source") if isinstance(d.get("source"), dict) else {}
                    if src.get("poster"):
                        r["source"] = src["poster"]
                        r.setdefault("thumb", src["poster"])
                    v = d.get("variables") if isinstance(d.get("variables"), dict) else {}
                    r["engine"] = v.get("engine", r.get("engine", ""))
                elif k == "stage":
                    st, status, cand = d.get("stage"), d.get("status"), d.get("candidate", "")
                    r["stage"], r["status"], r["candidate"] = st, status, cand
                    slot = r["stages"].setdefault(st, {})
                    slot["status"] = status
                    slot["ts"] = e["ts"]
                    if d.get("attempt"):
                        slot["attempt"] = d["attempt"]
                    if d.get("engine"):
                        slot["engine"] = d["engine"]
                    slot["exhausted"] = bool(d.get("exhausted")) and status == "failed"
                    slot["phase"], slot["fix"], slot["error_kind"] = d.get("phase", ""), d.get("fix", ""), d.get("error_kind", "")
                    slot["error"] = (d.get("error_kind") + (": " if d.get("error") else "") if d.get("error_kind") else "") + d.get("error", "") if status == "failed" else ""
                    if d.get("url"):
                        slot["url"] = d["url"]
                        r["thumb"] = d["url"]
                    if cand and st in ("first_frame", "outfit", "rv_edit"):
                        cl = [c for c in r["candidates"] if not (c["stage"] == st and c["id"] == cand)]
                        cl.append({"stage": st, "id": cand, "status": status, "url": d.get("url", "")})
                        r["candidates"] = cl
                    if status in ("done", "accepted") and st not in r["done"]:
                        r["done"].append(st)
                    try:
                        c = float((d.get("variables") or {}).get("cost_usd") or 0)
                        cost += c
                        if c:
                            series.append([round(e["ts"]), round(cost, 2)])
                            if e["ts"] >= day0:
                                today_points.append((e["ts"], c))
                        if e["ts"] >= day0:
                            today += c
                    except (TypeError, ValueError):
                        pass
                if k == "gate":
                    ticker.append({"ts": e["ts"], "job_id": j["job_id"],
                                   "text": f"{d.get('ec_id')} {self.GATE_LABEL.get(d.get('gate'), d.get('gate'))} "
                                           + ("✓ " + str(d.get("by")) if d.get("decision") == "approved"
                                              else "sent back by " + str(d.get("by")))})
                if k in ("activity", "progress", "fallback") and (d.get("message") or "").strip():
                    msg = d["message"]
                    if not msg.startswith(("media: ", "Claude: ", "Owner rules re-pinned")):  # bridge notices are not job steps
                        latest = msg
                        steps += 1
                        ticker.append({"ts": e["ts"], "job_id": j["job_id"], "text": msg[:160]})
                elif k == "gate_route":
                    ticker.append({"ts": e["ts"], "job_id": j["job_id"], "text": f"Gate {self.GATE_LABEL.get(d.get('gate'), d.get('gate'))} "
                                   f"turned {'on' if d.get('applies') else 'off'} by {d.get('by')}" + (f": {d.get('reason')}" if d.get("reason") else "")})
                elif k == "stage":
                    ticker.append({"ts": e["ts"], "job_id": j["job_id"],
                                   "text": f"{d.get('ec_id', 'Reel')} {d.get('stage', '')} {d.get('status', '')}"
                                           + (f" {d.get('candidate')}" if d.get("candidate") else "")})
            dstage, dorigin = self.DEFAULT_TAGS.get(payload.get("workstream"), (None, None))
            waiting_gates, needs_direction = [], []
            _order, gate_display = self.job_gates(payload, self.gate_overrides(j["job_id"]))
            for r in reels.values():
                r["stage_tag"] = r.get("stage_tag") or dstage
                r["origin"] = r.get("origin") or dorigin
                gates = []
                for g, skip_why in gate_display:
                    if skip_why:
                        gates.append({"gate": g, "state": "na", "by": "", "note": skip_why})
                        continue
                    slot, dec = r["stages"].get(g) or {}, decisions.get((r["ec_id"], g))
                    status = slot.get("status")
                    if dec and dec["ts"] >= slot.get("ts", 0):
                        state = ("dot" if dec["by"] == "dot" else "ok") if dec["decision"] == "approved" else "redo"
                    elif status in ("done", "accepted"):
                        state = "ready"
                    elif status == "generating":
                        state = "working"
                    elif status == "failed":
                        state = "failed"
                    elif status == "rejected":
                        state = "working"
                    else:
                        state = ""
                    by = dec["by"] if dec and dec["ts"] >= slot.get("ts", 0) else ""
                    rung = {"retry": "same-prompt retry", "revise": "fixed prompt/engine", "fallback": "your direction"}.get(slot.get("phase", ""), "")
                    tries = " ".join(x for x in (rung, f"try {slot['attempt']}/3" if slot.get("attempt") else "") if x)
                    if slot.get("fix") and state in ("failed", "working"):
                        tries += f" · fix: {slot['fix']}"
                    note = (dec["note"] if dec and state == "redo" else
                            " · ".join(x for x in (tries, slot.get("engine", ""), slot.get("error", "")) if x) if state in ("failed", "working") else "")
                    ask = state == "failed" and bool(slot.get("exhausted"))
                    rec = self.recommend_for(slot.get("engine"), g, slot.get("error_kind", "")) if ask else None
                    if ask:
                        note = "retries and fallbacks used up, needs your direction · " + note
                        needs_direction.append({"ec_id": r["ec_id"], "gate": g, "recommend": rec, "note": note})
                    elif state == "failed" and slot.get("attempt", 0) >= 3:
                        nxt = {"retry": "next: fix the prompt/refs or switch engine", "revise": "next: ask you"}.get(slot.get("phase", ""), "retrying on its own")
                        note = nxt + " · " + note
                    gates.append({"gate": g, "state": state, "by": by, "note": note, **({"recommend": rec} if rec else {})})
                    if state == "ready" and mode == "approval" and j["state"] not in TERMINAL:
                        waiting_gates.append({"ec_id": r["ec_id"], "gate": g})
                r["gates"] = gates
                r["cleared"] = all(x["state"] in ("ok", "dot", "na") for x in gates)
                r["library"] = library.get(r["ec_id"], "")
            aname = self._agent_name({**payload, "job_id": j["job_id"]}, clusters)
            out.append({"job_id": j["job_id"], "name": aname, **self.grouping(payload, aname), "route": self.route_summary(payload),
                        "mode": mode, "waiting_gates": waiting_gates, "needs_direction": needs_direction, "executor": self.executor_of(j["job_id"], payload),
                        "fallback": payload.get("fallback") or [],
                        "workstream": payload.get("workstream", ""), "state": j["state"], "pc": j["target_pc"],
                        "owner": j["owner"], "updated_at": j["updated_at"], "created_at": j["created_at"],
                        "latest": latest[:200], "steps": steps, "cost": round(cost, 2), "cap": cap,
                        "pending": pending, "spend_series": series[-60:], "archives_at": (j["updated_at"] + ARCHIVE_AFTER_S) if j["state"] in TERMINAL else None,
                        "reels": [{**r, "progress": len(r["done"]), "total": len(stages)} for r in reels.values()]})
        names = {a["job_id"]: a["name"] for a in out}
        ticker = [{**t, "name": names.get(t["job_id"], t["job_id"])} for t in sorted(ticker, key=lambda t: t["ts"])[-40:]]
        history = []
        for j in self.broker.list_jobs(100):
            res = (self.broker.job(j["job_id"]) or {}).get("result") or {}
            history.append({"job_id": j["job_id"], "name": names.get(j["job_id"]) or self.job_name(j["job_id"]),
                            "state": j["state"], "pc": j["target_pc"], "owner": j["owner"], "created_at": j["created_at"],
                            "updated_at": j["updated_at"],
                            "latest": str(res.get("summary") or res.get("reason") or self._latest(j["job_id"]))[:160]})
        run, today_series = 0.0, []
        for ts, c in sorted(today_points):
            run += c
            today_series.append([round(ts), round(run, 2)])
        return {"agents": out, "pcs": self.pcs(), "now": now, "stages": stages, "ticker": ticker, "digest": self.digest_status(),
                "today": round(today, 2), "today_series": today_series[-120:], "history": history}

    def job_stats(self, job_id):
        """Reels reported, Reels finished, spend and clusters for one job, from its events."""
        reels, cost, clusters, ledger = {}, 0.0, [], None
        for e in self.broker.events_for(job_id):
            d, k = e["data"], e["kind"]
            if k == "ec":
                reels.setdefault(d.get("ec_id", "Reel"), set())
                if d.get("strategy_cluster"):
                    clusters.append(str(d["strategy_cluster"]))
            elif k == "stage":
                done = reels.setdefault(d.get("ec_id", "Reel"), set())
                if d.get("status") in ("done", "accepted"):
                    done.add(d.get("stage"))
                try:
                    cost += float((d.get("variables") or {}).get("cost_usd") or 0)
                except (TypeError, ValueError):
                    pass
                try:   # the hole.fm ledger total for this job, when the worker reports it, beats the sum of estimates
                    if (d.get("variables") or {}).get("ledger_spent_usd") not in (None, ""):
                        ledger = float(d["variables"]["ledger_spent_usd"])
                except (TypeError, ValueError):
                    pass
        if ledger is not None:
            cost = ledger
        finished = sum(1 for done in reels.values() if len(done) >= len(self.STAGES) or "export" in done)
        return {"reels": len(reels), "reels_finished": finished, "cost": round(cost, 2), "clusters": clusters}

    def range_summary(self, t0, t1):
        """Every job sent between t0 and t1 (epoch seconds), with its stats; for the Weeks view."""
        jobs, earliest = [], None
        for j in self.broker.list_jobs(5000):
            earliest = j["created_at"] if earliest is None else min(earliest, j["created_at"])
            if not t0 <= j["created_at"] < t1:
                continue
            full = self.broker.job(j["job_id"]) or {}
            payload, res = full.get("payload") or {}, full.get("result") or {}
            st = self.job_stats(j["job_id"])
            done = j["state"] in ("completed", "failed", "blocked", "cancelled")
            jname = self._agent_name({**payload, "job_id": j["job_id"]}, st["clusters"])
            jobs.append({"job_id": j["job_id"], "name": jname, **self.grouping(payload, jname),
                         "state": j["state"], "pc": j["target_pc"], "owner": j["owner"],
                         "archived": self.broker.is_archived(j),
                         "created_at": j["created_at"], "updated_at": j["updated_at"],
                         "duration_s": round((j["updated_at"] if done else time.time()) - j["created_at"]),
                         "reels": st["reels"], "reels_finished": st["reels_finished"], "cost": st["cost"],
                         "cap": float((payload.get("permissions") or {}).get("max_spend_usd") or 30),
                         "summary": str(res.get("summary") or res.get("reason") or self._latest(j["job_id"]))[:180]})
        return {"from": t0, "to": t1, "jobs": jobs, "earliest": earliest, "now": time.time(), "clusters": self.leaderboard(jobs)}

    def since_summary(self, t):
        """What happened since t: for the 'while you were away' card."""
        names, finished, failed, media, cost = {}, [], 0, [], 0.0
        for e in self.broker.events_since(t):
            d, k = e["data"], e["kind"]
            if k != "stage":
                continue
            if e["job_id"] not in names:
                names[e["job_id"]] = self.job_name(e["job_id"])
            try:
                cost += float((d.get("variables") or {}).get("cost_usd") or 0)
            except (TypeError, ValueError):
                pass
            if d.get("status") == "failed":
                failed += 1
            if d.get("stage") == "export" and d.get("status") in ("done", "accepted"):
                finished.append({"job_id": e["job_id"], "ec_id": d.get("ec_id"), "name": names[e["job_id"]]})
            if d.get("url"):
                media.append({"job_id": e["job_id"], "ec_id": d.get("ec_id"), "stage": d.get("stage"), "url": d["url"],
                              "name": names[e["job_id"]]})
        jobs = [j for j in self.broker.list_jobs(500) if j["updated_at"] > t]
        return {"since": t, "now": time.time(), "reels_finished": finished, "stage_failures": failed, "spent": round(cost, 2),
                "jobs_finished": sum(1 for j in jobs if j["state"] == "completed"),
                "jobs_failed": sum(1 for j in jobs if j["state"] in ("failed", "blocked")),
                "jobs_started": sum(1 for j in jobs if j["created_at"] > t), "media": media[-8:]}

    @staticmethod
    def leaderboard(jobs):
        """Per-cluster totals for a list of range_summary jobs, best first."""
        board = {}
        for j in jobs:
            b = board.setdefault(j["name"], {"name": j["name"], "jobs": 0, "reels_finished": 0, "cost": 0.0, "failed": 0})
            b["jobs"] += 1
            b["reels_finished"] += j["reels_finished"]
            b["cost"] += j["cost"]
            b["failed"] += j["state"] in ("failed", "blocked")
        rows = []
        for b in board.values():
            b["cost"] = round(b["cost"], 2)
            b["cost_per_reel"] = round(b["cost"] / b["reels_finished"], 2) if b["reels_finished"] else None
            b["fail_rate"] = round(b["failed"] / b["jobs"], 2)
            rows.append(b)
        return sorted(rows, key=lambda b: (-b["reels_finished"], b["cost_per_reel"] or 1e9))

    def weekly_report(self, weeks_ago=1):
        """Monday-to-Sunday report (server local time) for dot to post in Slack."""
        lt = time.localtime()
        today0 = time.mktime(lt[:3] + (0, 0, 0, 0, 0, -1))
        t0 = today0 - lt.tm_wday * 86400 - 7 * 86400 * max(0, int(weeks_ago))
        t1 = t0 + 7 * 86400
        r = self.range_summary(t0, t1)
        jobs = r["jobs"]
        board = self.leaderboard(jobs)
        reels = sum(j["reels_finished"] for j in jobs)
        spend = round(sum(j["cost"] for j in jobs), 2)
        done = [j for j in jobs if j["state"] in ("completed", "failed", "blocked", "cancelled")]
        ok = sum(1 for j in done if j["state"] == "completed")
        label = f"{time.strftime('%b %d', time.localtime(t0))} – {time.strftime('%b %d', time.localtime(t1 - 1))}"
        lines = [f"*Reels Factory · week of {label}*",
                 f"{len(jobs)} jobs · {reels} Reels finished · ${spend:.2f} spent"
                 + (f" · {round(100 * ok / len(done))}% of finished jobs completed" if done else "")]
        if board:
            lines.append("")
            lines.append("*Clusters*")
            for b in board[:5]:
                per = f"${b['cost_per_reel']:.2f}/Reel" if b["cost_per_reel"] is not None else "no Reels yet"
                lines.append(f"• {b['name']}: {b['reels_finished']} Reels, {per}" + (f", {b['failed']} failed" if b["failed"] else ""))
        fails = [j for j in jobs if j["state"] in ("failed", "blocked")]
        if fails:
            lines.append("")
            lines.append("*Needs a look*")
            lines.extend(f"• {j['name']} ({j['job_id']}): {j['summary'][:100]}" for j in fails[:5])
        base = self.watch_links("")["mission_control_url"]
        lines.append("")
        lines.append(f"Open Reels Factory: {base}#weeks")
        if not jobs:
            lines = [f"*Reels Factory · week of {label}*", "No jobs were sent to Claude that week."]
        return {"week": label, "from": t0, "to": t1, "jobs": len(jobs), "reels_finished": reels, "spent_usd": spend,
                "completed_rate": round(ok / len(done), 2) if done else None, "clusters": board,
                "failed_jobs": [{"job_id": j["job_id"], "name": j["name"], "summary": j["summary"]} for j in fails],
                "slack_text": "\n".join(lines)}

    def dot_live(self):
        """Compact 'what is going on' for dot: the same picture mission control shows, in plain fields."""
        d = self.live_summary()
        now, agents, attention = d["now"], [], []
        for a in d["agents"]:
            quiet = a["state"] == "running" and not a["pending"] and now - a["updated_at"] > 300
            if a["state"] in ("failed", "blocked") and now - a["updated_at"] < 3600:
                attention.append(f"{a['name']} stopped ({a['state']})")
            elif quiet:
                attention.append(f"{a['name']} quiet for {int((now - a['updated_at']) // 60)} min")
            if a["cap"] and a["cost"] / a["cap"] >= 0.85:
                attention.append(f"{a['name']} at {round(100 * a['cost'] / a['cap'])}% of its ${a['cap']:.0f} budget")
            reels = []
            for r in a["reels"]:
                finished = r["progress"] >= r["total"]
                if r.get("status") == "failed":
                    attention.append(f"{r['ec_id']} in {a['name']} failed at {r.get('stage')}")
                reels.append({"ec_id": r["ec_id"], "title": r.get("title", ""), "stage": "finished" if finished else r.get("stage"),
                              "status": r.get("status"), "steps_done": r["progress"], "of": r["total"]})
            for w in a.get("waiting_gates") or []:
                attention.append(f"{a['name']}: {w['ec_id']} {self.GATE_LABEL[w['gate']]} is waiting for a person's tick")
            agents.append({"job_id": a["job_id"], "name": a["name"], "state": "replying" if a["pending"] else a["state"],
                           "mode": a.get("mode"), "gates_waiting": a.get("waiting_gates") or [],
                           "executor": a.get("executor"), "self_run": a["pc"] == contract.SELF_RUN_PC,
                           "phase": a.get("phase"), "marketing_test": a.get("marketing_test"), "account": a.get("account"),
                           "pc": a["pc"], "owner": a["owner"], "minutes_running": int((now - a["created_at"]) // 60),
                           "doing_now": a["latest"], "spent_usd": a["cost"], "budget_usd": a["cap"], "reels": reels,
                           "watch_url": self.watch_links(a["job_id"])["watch_url"]})
        working = [a for a in agents if a["state"] in ("queued", "claimed", "running", "replying", "waiting")]
        try:   # v249: unclaimed grok jobs + WaveSpeed funds (reels-expert core/grok_recovery, every 2 min; stale after 15 min)
            with open("/var/lib/hfm-funds/attention.json", encoding="utf-8") as fh:
                extra = json.load(fh)
            if now - float(extra.get("at") or 0) < 900:
                attention.extend(str(x)[:300] for x in (extra.get("lines") or [])[:12] if str(x) not in attention)
        except (OSError, ValueError, TypeError):
            pass
        return {"agents_working": len(working), "reels_in_progress": sum(1 for a in working for r in a["reels"] if r["stage"] != "finished"),
                "spent_today_usd": d["today"], "needs_attention": attention, "pcs": d["pcs"], "agents": agents,
                "mission_control_url": self.watch_links("")["mission_control_url"]}

    def job_page(self, job_id):
        row = self.broker.job(job_id)
        if not row:
            return 404, self._page("Not found", "<p>No such job.</p>", refresh=False)
        job, res = row["payload"], row["result"] or {}
        colour = self.STATE_COLOURS.get(row["state"], "#5f6368")
        events = "".join(
            f"<tr><td>{time.strftime('%H:%M:%S', time.localtime(e['ts']))}</td><td>{html.escape(e['kind'])}</td>"
            f"<td>{html.escape(str(e['data'].get('message') or e['data'].get('reason') or e['data'].get('summary') or '')[:300])}</td></tr>"
            for e in self.broker.events_for(job_id))
        files = "".join(f"<li><a href='/bridge/jobs/{html.escape(job_id)}/files/{html.escape(a['name'])}'>"
                        f"{html.escape(a['name'])}</a> ({a['size']} bytes)</li>" for a in self.broker.artifacts(job_id))
        session = res.get("claude_session") or {}
        detail = (" &mdash; " + html.escape(str(res.get("details"))[:600])) if res.get("details") else ""
        name = self.job_name(job_id, job)
        ex = self.executor_of(job_id, job)
        who = "dot itself (approval mode)" if ex == "dot" else f"{ {'claude': 'Claude', 'codex': 'Codex'}.get(ex, ex)} on {row['target_pc']}"
        meta = {"name": name, "job_id": job_id, "state": row["state"], "pc": who, "owner": row["owner"] or "",
                "attempts": row["attempts"], "created_at": row["created_at"],
                "result": (str(res.get("summary") or res.get("reason") or "") + (" — " + str(res.get("details"))[:600]
                           if res.get("details") else "")) if res else "",
                "resume": session.get("resume", ""), "cap": (job.get("permissions") or {}).get("max_spend_usd") or 0}
        body = (CHAT_VIEW.replace("__STAGES__", json.dumps(self.STAGES)).replace("__JOB__", json.dumps(job_id))
                .replace("__BRIEF__", json.dumps(job["brief"]["text"])).replace("__META__", json.dumps(meta).replace("</", "<\\/")))
        return 200, self._page(name, body, refresh=False, wide=True)

    # ---- PCs: server-side HoleOS + approval check ----
    def task_check(self, job_id):
        row = self.broker.job(job_id)
        job = row["payload"]
        task = self.holeos.get_task(job["task_id"])
        if task is None:
            return f"task {job['task_id']} no longer exists in HoleOS"
        if task["status"] in ("cancelled", "done", "archived"):
            return f"task is {task['status']} in HoleOS"
        if task["revision"] != job["base_task_revision"]:
            return f"task changed in HoleOS ({job['base_task_revision']} -> {task['revision']}); re-approve"
        if (task.get("test_id") or None) != (job.get("test_id") or None):
            return "Test id differs from HoleOS"
        if not contract.approval_matches(self.approvals.as_record(job["brief"]["approval"]["record_id"]), job):
            return "no matching approval for this exact brief, task revision and approver"
        return None


def make_handler(svc):
    class Handler(BaseHTTPRequestHandler):
        server_version = "dot-bridge/1"

        def log_message(self, *args):
            pass

        def _send(self, code, payload, ctype="application/json"):
            data = payload if isinstance(payload, bytes) else (
                json.dumps(payload).encode() if ctype == "application/json" else payload.encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            if ctype == "text/html":   # pages may be embedded only by the hole.fm apps (Marketing "Claude jobs" tab,
                                       # Self's phone HUD "Reels" tab)
                self.send_header("Content-Security-Policy", "frame-ancestors https://dashboard.holeacquisition.com "
                                                            "https://ai.holeacquisition.com https://self.holeacquisition.com")
            self.end_headers()
            self.wfile.write(data)

        def _send_range(self, path, ctype, rng):
            size = path.stat().st_size
            try:
                a, b = rng[6:].split(",")[0].split("-")
                start = int(a) if a else max(0, size - int(b))
                end = min(size - 1, int(b) if a and b else size - 1)
            except ValueError:
                start, end = 0, size - 1
            if start >= size or start > end:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
            end = min(end, start + (4 << 20) - 1)
            with open(path, "rb") as fh:
                fh.seek(start); data = fh.read(end - start + 1)
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Range", f"bytes {start}-{start + len(data) - 1}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            self.wfile.write(data)

        def _body(self, limit=64 << 20):
            n = int(self.headers.get("Content-Length") or 0)
            if n > limit:
                raise ValueError("body too large")
            return self.rfile.read(n)

        def _json(self):
            return json.loads(self._body(1 << 20) or b"{}")

        def do_GET(self):
            self._route("GET")

        def _archive(self, job_id, by):
            try:
                when = svc.broker.archive(job_id, by)
            except ValueError as error:
                return self._send(409, {"error": str(error)})
            if when is None:
                return self._send(404, {"error": "no such job"})
            return self._send(200, {"job_id": job_id, "archived_at": when, "by": by,
                                    "note": "Moved off the live board; it stays in Weeks."})

        def _post_message(self, job_id, by):
            if self.headers.get("Origin") not in ("https://ai.holeacquisition.com", "https://dashboard.holeacquisition.com",
                                                  svc.cfg.get("approval_base_url")):
                return self._send(403, {"error": "wrong origin"})
            body = json.loads(self._body(1 << 16) or b"{}")
            if excluded_cluster(svc.broker.job(job_id)):    # v182: no more work on an excluded cluster's job
                return self._send(409, {"error": excluded_cluster(svc.broker.job(job_id))})
            message_id = svc.broker.add_message(job_id, body.get("text", ""), by)
            return self._send(200, {"message_id": message_id, "status": "queued for Claude"})

        def do_POST(self):
            self._route("POST")

        def do_PUT(self):
            self._route("PUT")

        def _route(self, method):
            url = urlparse(self.path)
            parts = [p for p in url.path.split("/") if p]
            try:
                if parts[:2] == ["bridge", "approve"] and len(parts) == 3:
                    return self._approval(method, parts[2])
                if parts[:2] == ["bridge", "jobs"] and method == "GET":
                    return self._jobs(parts[2:])
                if parts[:2] == ["bridge", "jobs"] and method == "POST" and len(parts) == 4 and parts[3] in ("gate", "mode", "direction"):
                    person = svc.person(self.headers)
                    if not person:
                        return self._send(403, {"error": "sign in to the hole.fm dashboard"})
                    if self.headers.get("Origin") not in ("https://ai.holeacquisition.com", "https://dashboard.holeacquisition.com",
                                                          svc.cfg.get("approval_base_url")):
                        return self._send(403, {"error": "wrong origin"})
                    body = self._json()
                    if parts[3] == "mode":
                        return self._send(*svc.change_mode(parts[2], body.get("mode"), person))
                    if parts[3] == "direction":
                        return self._send(*svc.direction(parts[2], body.get("ec_id"), body.get("gate"), body.get("choice"),
                                                         body.get("engine"), body.get("note", ""), person))
                    return self._send(*svc.gate_decision(parts[2], body.get("ec_id"), body.get("gate"), body.get("decision"),
                                                         person, body.get("note", "")))
                if parts[:2] == ["bridge", "jobs"] and method == "POST" and len(parts) == 4 and parts[3] == "archive":
                    person = svc.person(self.headers)
                    if not person:
                        return self._send(403, {"error": "sign in to the hole.fm dashboard"})
                    if self.headers.get("Origin") not in ("https://ai.holeacquisition.com", "https://dashboard.holeacquisition.com",
                                                          svc.cfg.get("approval_base_url")):
                        return self._send(403, {"error": "wrong origin"})
                    return self._archive(parts[2], person)
                if parts == ["bridge", "jobs", "prompts"] and method == "POST":   # owner 2026-10-22: worker prompts editor
                    person = svc.person(self.headers)
                    if not person:
                        return self._send(403, {"error": "sign in to the hole.fm dashboard"})
                    if self.headers.get("Origin") not in ("https://ai.holeacquisition.com", "https://dashboard.holeacquisition.com",
                                                          svc.cfg.get("approval_base_url")):
                        return self._send(403, {"error": "wrong origin"})
                    return self._send(*svc.prompt_save(person, json.loads(self._body(1 << 20) or b"{}")))
                if parts[:2] == ["bridge", "jobs"] and method == "POST" and len(parts) == 4 and parts[3] == "message":
                    person = svc.person(self.headers)
                    if not person:
                        return self._send(403, {"error": "sign in to the hole.fm dashboard"})
                    return self._post_message(parts[2], person)
                if parts[:2] == ["bridge", "files"] and len(parts) == 4 and method == "GET":
                    found = svc.hosted_file(parts[2], parts[3])
                    if not found:
                        return self._send(404, {"error": "not found or expired"})
                    return self._send(200, found[0].read_bytes(), found[1])
                if parts[:2] == ["bridge", "agency"] and len(parts) >= 3 and method == "GET":
                    if len(parts) == 3 and not url.path.endswith("/"):      # relative links need the trailing slash
                        self.send_response(301)
                        self.send_header("Location", url.path + "/")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return None
                    found = svc.agency_file(parts[2], parts[3:])
                    if not found:
                        return self._send(404, {"error": "not found"})
                    return self._send(200, found[0].read_bytes(), found[1])
                if parts[:2] != ["bridge", "api"]:
                    return self._send(404, {"error": "not found"})
                who = svc.principal(self.headers)
                if not who:
                    return self._send(401, {"error": "missing or invalid token"})
                if who == "dot" and parts[2:3] == ["grok"]:          # v187: the Grok Producer's bridge_grok_* tools
                    return self._grok_bot(method, parts[3:], url)
                if who.startswith("pc:") and parts[2:4] == ["pc", "grok"]:  # v187: the worker that holds a grok job
                    return self._grok_pc(method, parts[4:], who[3:])
                if who == "dot":
                    return self._dot(method, parts[2:], url)
                if who.startswith("pc:") and parts[2:3] == ["pc"]:
                    return self._pc(method, parts[3:], who[3:], url)
                if who.startswith("pc:"):
                    return self._send(404, {"error": "not found"})
                return self._send(403, {"error": "forbidden"})
            except (contract.ContractError, DuplicateJob, ValueError) as error:
                return self._send(400, {"error": str(error)})
            except LeaseLost as error:
                return self._send(409, {"error": "lease_lost", "job_id": str(error)})
            except PermissionError as error:                       # v187 grok claim checks
                return self._send(403, {"error": str(error)})

        def _jobs(self, rest):
            person = svc.person(self.headers)
            if not person:
                if "r=1" not in (urlparse(self.path).query or ""):
                    return self._send(200, "<!doctype html><meta charset=utf-8><script>"
                                           "location.replace(location.pathname+'?r=1')</script>", "text/html")
                return self._send(403, "<!doctype html><meta charset=utf-8><p style='font:16px system-ui'>Sign in to the "
                                       "hole.fm dashboard (ai.holeacquisition.com) as Vincent or Elle, then open this page "
                                       "again.</p>", "text/html")
            if not rest:
                return self._send(200, svc._page("Reels Factory", LIVE_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["list"]:
                return self._send(200, svc.jobs_page(person), "text/html")
            if rest == ["live"]:
                return self._send(200, svc._page("Reels Factory", LIVE_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["hud"]:
                # The HUD is the full board (same views + grouping) in its own always-on-top window (Ctrl+Alt+R).
                return self._send(200, svc._page("Reels Factory HUD", LIVE_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["live.json"]:
                return self._send(200, svc.live_summary())
            if rest == ["prompts"]:
                return self._send(200, svc._page("Worker prompts", PROMPTS_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["prompts.json"]:
                return self._send(200, svc.prompts_index())
            if rest == ["prompts", "file"]:
                row = svc.prompt_file((parse_qs(urlparse(self.path).query).get("key") or [""])[0])
                return self._send(200 if row else 404, row or {"error": "not found"})
            if rest == ["results"]:
                return self._send(200, svc._page("Finished Reels", RESULTS_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["results.json"]:
                return self._send(200, svc.results_json())
            if len(rest) == 3 and rest[1] == "poster" and rest[2].endswith(".jpg"):
                img = svc.poster(rest[0], rest[2][:-4])
                return self._send(200, img, "image/jpeg") if img else self._send(404, "<p>Not found</p>", "text/html")
            if rest == ["usr"]:
                return self._send(200, svc._page("USR theses", USR_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["engines"]:
                return self._send(200, svc._page("Engines", ENGINES_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["loops"]:
                return self._send(200, svc._page("Engine", LOOPS_VIEW, refresh=False, wide=True), "text/html")
            if rest == ["loops.json"]:
                return self._send(200, svc.loops_status())
            if rest == ["creative.json"]:
                return self._send(*svc.creative(parse_qs(urlparse(self.path).query)))
            if rest == ["engines.json"]:
                return self._send(*svc.scorecard(parse_qs(urlparse(self.path).query)))
            if rest == ["usr.json"]:
                return self._send(*svc.usr_library(parse_qs(urlparse(self.path).query)))
            if rest == ["since.json"]:
                try:
                    t = float((parse_qs(urlparse(self.path).query).get("t") or ["0"])[0])
                except ValueError:
                    return self._send(400, {"error": "t must be epoch seconds"})
                return self._send(200, svc.since_summary(max(t, time.time() - 14 * 86400)))
            if rest == ["range.json"]:
                q = parse_qs(urlparse(self.path).query)
                try:
                    t0, t1 = float((q.get("from") or ["0"])[0]), float((q.get("to") or ["0"])[0])
                except ValueError:
                    return self._send(400, {"error": "from and to must be epoch seconds"})
                if not 0 < t1 - t0 <= 40 * 86400:
                    return self._send(400, {"error": "range must be 1 to 40 days"})
                return self._send(200, svc.range_summary(t0, t1))
            if len(rest) == 1:
                code, page = svc.job_page(rest[0])
                return self._send(code, page, "text/html")
            if len(rest) == 2 and rest[1] == "events.json":
                after = int((parse_qs(urlparse(self.path).query).get("after") or ["0"])[0])
                data = svc.job_events_json(rest[0], after)
                return self._send(200 if data else 404, data or {"error": "not found"})
            if len(rest) == 3 and rest[1] == "files":
                for a in svc.broker.artifacts(rest[0]):
                    if a["name"] == rest[2]:
                        text = a["name"].endswith((".md", ".txt", ".json"))
                        media = MEDIA_TYPES.get(Path(a["name"]).suffix.lower())
                        rng = self.headers.get("Range") or ""
                        if media and rng.startswith("bytes="):   # owner 2026-10-22: stream videos (Finished Reels page)
                            return self._send_range(Path(a["path"]), media, rng)
                        return self._send(200, Path(a["path"]).read_bytes(),
                                          "text/plain" if text else (media or "application/octet-stream"))
            return self._send(404, "<p>Not found</p>", "text/html")

        def _approval(self, method, record_id):
            person = svc.person(self.headers)
            if not person:
                if method == "GET" and "r=1" not in (urlparse(self.path).query or ""):
                    # Arriving from Slack (cross-site) the strict dashboard cookie isn't sent; one
                    # same-site reload sends it.
                    return self._send(200, "<!doctype html><meta charset=utf-8><script>location.replace(location.pathname+'?r=1')</script>"
                                           "<noscript>Reload this page.</noscript>", "text/html")
                return self._send(403, "<!doctype html><meta charset=utf-8><p style='font:16px system-ui'>Sign in to the hole.fm dashboard "
                                       "(ai.holeacquisition.com) as Vincent or Elle, then open this link again.</p>", "text/html")
            if method == "GET":
                code, page = svc.approval_page(record_id, person)
                return self._send(code, page, "text/html")
            if method == "POST":
                if self.headers.get("Origin") not in (None, svc.cfg["approval_base_url"]):
                    return self._send(403, "<p>Wrong origin.</p>", "text/html")
                form = parse_qs(self._body(1 << 16).decode())
                code, msg = svc.approve(record_id, person, (form.get("decision") or [""])[0], (form.get("t") or [""])[0])
                return self._send(code, f"<!doctype html><meta charset=utf-8><p style='font:16px system-ui'>{html.escape(msg)}</p>", "text/html")
            return self._send(405, "", "text/html")

        def _grok_bot(self, method, parts, url):
            if method == "GET" and parts == ["queue"]:
                return self._send(*svc.grok.queue())
            if len(parts) == 2:
                body = self._json() if method == "POST" else {k: v[0] for k, v in parse_qs(url.query).items()}
                return self._send(*svc.grok.bot(method, parts[0], parts[1], body, url.query))
            return self._send(404, {"error": "not found"})

        def _grok_pc(self, method, parts, pc_id):
            if len(parts) < 2:
                return self._send(404, {"error": "not found"})
            row = svc.broker.job(parts[1])
            if not row or row["target_pc"] != pc_id:
                raise LeaseLost(parts[1])
            body = self._json() if method == "POST" else {}
            parts = [parts[0], *parts[2:]] if parts[0] != "rpc" else ["rpc", parts[1], *parts[2:]]
            return self._send(*svc.grok.pc(method, parts, body, row))

        def _dot(self, method, parts, url):
            b = svc.broker
            if method == "POST" and parts == ["jobs"]:
                return self._send(200, svc.draft(self._json()))
            if method == "GET" and parts == ["pcs"]:
                return self._send(200, svc.pcs())
            if method == "GET" and parts == ["live"]:
                return self._send(200, svc.dot_live())
            if method == "GET" and parts == ["playbook"]:
                text = (_HERE / "dot_playbook.md").read_text(encoding="utf-8")
                version = next((l.split(":", 1)[1].strip() for l in text.splitlines() if l.startswith("version:")), "")
                return self._send(200, {"version": version, "playbook": text})
            if method == "GET" and parts == ["handoffs"]:
                st = (parse_qs(url.query).get("status") or ["pending"])[0]
                rows = b.handoffs(None if st == "all" else st)
                names = {}
                for h in rows:
                    names.setdefault(h["job_id"], svc.job_name(h["job_id"]))
                    h["job_name"] = names[h["job_id"]]
                    h.update(svc.handoff_context(h["job_id"]))
                return self._send(200, {"handoffs": rows, "how": "For each pending Reel: read marketing_reel_db for the EC's "
                                        "revision; if phase is test, call marketing_reel_assign_test with marketing_test first; "
                                        "then call marketing_reel_attach_output (ec_id=ec_card, rv_id, output_url, "
                                        "qa_status=passed), then POST status=attached here with the revision. After the "
                                        "post is live and Zernio has synced it, call marketing_reel_mark_published and POST "
                                        "status=published with post_url and request_id. Prepared Reels (prepared: true, "
                                        "made in advance): attach the output only (no assign_test) and POST status=attached; "
                                        "they wait as unposted inventory under their cluster (GET handoffs?status=attached). When "
                                        "that cluster's Test exists, call marketing_reel_assign_test, then post; the read clock "
                                        "starts at posting."})
            if method == "POST" and len(parts) == 3 and parts[0] == "handoffs":
                body = self._json()
                try:
                    parts[2] = unquote(parts[2])
                    st = b.update_handoff(parts[1], parts[2], body.get("status"), body.get("by") or "dot",
                                          **{k: body.get(k) for k in ("revision", "post_url", "request_id", "note")})
                except ValueError as error:
                    return self._send(400, {"error": str(error)})
                return self._send(200 if st else 404, {"job_id": parts[1], "reel": parts[2], "status": st} if st
                                  else {"error": "no such hand-off"})
            if method == "GET" and parts == ["report"]:
                try:
                    weeks_ago = int((parse_qs(url.query).get("weeks_ago") or ["1"])[0])
                except ValueError:
                    return self._send(400, {"error": "weeks_ago must be a whole number"})
                return self._send(200, svc.weekly_report(min(max(weeks_ago, 0), 52)))
            if method == "GET" and parts == ["inbox"]:
                return self._send(200, {"jobs": b.self_inbox(),
                                        "how": "For each job: act on every gate line (approved: move that Reel on; REDO: redo "
                                               "that gate following the note and report it again), answer people's messages "
                                               "in the main channel, and stop if cancel_requested (finish it as cancelled)."})
            if len(parts) == 3 and parts[0] == "jobs" and parts[2] in ("ec", "stage", "wait", "finish") and method == "POST":
                try:
                    row = b.self_run(parts[1])
                except ValueError as error:
                    return self._send(409, {"error": str(error) + "; a PC agent reports its own Reels"})
                if row["state"] not in ("running", "waiting"):
                    return self._send(409, {"error": f"job is {row['state']}"})
                body = self._json()
                if parts[2] == "ec":
                    b.event(parts[1], "ec", svc.clean_ec(body))
                    return self._send(200, {"ok": True})
                if parts[2] == "stage":
                    b.event(parts[1], "stage", svc.clean_stage(body))
                    return self._send(200, {"ok": True})
                if parts[2] == "wait":
                    b.self_state(parts[1], WAITING, {"summary": "waiting for approval: " + str(body.get("summary") or "")[:400]})
                    return self._send(200, {"ok": True, "state": "waiting",
                                            "next": "check bridge_inbox for the gate ticks; work on other jobs meanwhile",
                                            **svc.watch_links(parts[1])})
                state = body.get("state") or "completed"
                if state not in ("completed", "failed", "blocked", "cancelled"):
                    return self._send(400, {"error": "state must be completed, failed, blocked or cancelled"})
                return self._send(*svc.self_finish(parts[1], state, body.get("summary"), body.get("files")))
            if method == "GET" and parts == ["lessons"]:
                return self._send(*svc.lessons(parse_qs(url.query)))
            if method == "GET" and parts == ["scorecard"]:
                return self._send(*svc.scorecard(parse_qs(url.query)))
            if method == "GET" and parts == ["creative"]:
                return self._send(*svc.creative(parse_qs(url.query)))
            if method == "GET" and parts == ["digest"]:
                return self._send(200, svc.digest_status())
            if method == "POST" and parts == ["digest_done"]:
                body = self._json()
                return self._send(*svc.digest_done(body.get("summary"), body.get("by") or "dot", body.get("loops"), body.get("setup")))
            if method == "GET" and parts == ["cost-outcome"]:
                try:
                    ls = svc._marketing_get("/api/loop-status") or {}
                except Exception:
                    ls = {}
                return self._send(200, svc.cost_outcome(ls.get("test_outcomes") if isinstance(ls.get("test_outcomes"), dict) else None))
            if method == "GET" and parts == ["loops"]:
                return self._send(200, svc.loops_status())
            if method == "GET" and parts[:1] == ["events"]:
                after = int((parse_qs(url.query).get("after") or ["0"])[0])
                return self._send(200, b.events_after(after))
            if len(parts) >= 2 and parts[0] == "jobs":
                job = b.job(parts[1])
                if method == "GET" and len(parts) == 2:
                    return self._send(200 if job else 404, job or {"error": "not found"})
                if method == "POST" and parts[2:] == ["message"]:
                    if not job:
                        return self._send(404, {"error": "no such job"})
                    body = self._json()
                    text = str(body.get("text") or "").strip()
                    if not text:
                        return self._send(400, {"error": "text is required"})
                    if excluded_cluster(job):               # v182: no more work on an excluded cluster's job
                        return self._send(409, {"error": excluded_cluster(job)})
                    return self._send(200, {"message_id": b.add_message(parts[1], text[:8000], body.get("by") or "dot"),
                                            "status": "queued for Claude",
                                            "note": "Claude reads it after its current run finishes.",
                                            **svc.watch_links(parts[1])})
                if method == "GET" and parts[2:] == ["gates"]:
                    return self._send(200 if job else 404, svc.gate_view(parts[1]) if job else {"error": "no such job"})
                if method == "POST" and parts[2:] == ["gate_switch"]:
                    body = self._json()
                    return self._send(*svc.gate_switch(parts[1], body.get("gate"), body.get("applies"), body.get("reason"),
                                                       body.get("by") or "dot"))
                if method == "POST" and parts[2:] == ["gate"]:
                    body = self._json()
                    return self._send(*svc.gate_decision(parts[1], body.get("ec_id"), body.get("gate"), body.get("decision"),
                                                         "dot", body.get("note", ""), via_dot=True))
                if method == "POST" and parts[2:] == ["archive"]:
                    return self._archive(parts[1], self._json().get("by") or "dot")
                if method == "POST" and parts[2:] == ["cancel"]:
                    return self._send(200, {"state": b.cancel(parts[1], self._json().get("by", "dot"))})
                if method == "GET" and parts[2:] == ["artifacts"]:
                    return self._send(200, [{k: a[k] for k in ("name", "sha256", "size")} for a in b.artifacts(parts[1])])
                if method == "GET" and len(parts) == 4 and parts[2] == "artifacts":
                    for a in b.artifacts(parts[1]):
                        if a["name"] == parts[3]:
                            return self._send(200, Path(a["path"]).read_bytes(), "application/octet-stream")
                    return self._send(404, {"error": "no such artifact"})
            return self._send(404, {"error": "not found"})

        def _pc(self, method, parts, pc_id, url):
            b = svc.broker

            def own(job_id):
                row = b.job(job_id)
                if not row or row["target_pc"] != pc_id:
                    raise LeaseLost(job_id)
                return row
            if method == "POST" and parts == ["heartbeat"]:
                b.heartbeat(pc_id)
                return self._send(200, {"ok": True})
            if method == "POST" and parts == ["claim"]:
                body = self._json()
                return self._send(200, {"job": b.claim(pc_id, body["worker_id"], workstreams=body.get("workstreams"))})
            if method == "POST" and parts == ["renew"]:
                body = self._json()
                own(body["job_id"])
                return self._send(200, {"cancel": b.renew(body["job_id"], body["worker_id"], body.get("state", "running"),
                                                          body.get("checkpoint"))})
            if method == "POST" and parts == ["finish"]:
                body = self._json()
                own(body["job_id"])
                b.finish(body["job_id"], body["worker_id"], body["state"], body["result"])
                return self._send(200, {"ok": True})
            if method == "POST" and parts == ["event"]:
                body = self._json()
                own(body["job_id"])
                b.event(body["job_id"], body["kind"], body["data"])
                return self._send(200, {"ok": True})
            if method == "POST" and len(parts) == 2 and parts[0] == "ec":
                own(parts[1])
                b.event(parts[1], "ec", svc.clean_ec(self._json()))
                return self._send(200, {"ok": True})
            if method == "GET" and parts == ["lessons"]:
                return self._send(*svc.lessons(parse_qs(url.query)))
            if method == "GET" and parts == ["scorecard"]:
                return self._send(*svc.scorecard(parse_qs(url.query)))
            if method == "POST" and len(parts) == 2 and parts[0] == "stage":
                own(parts[1])
                b.event(parts[1], "stage", svc.clean_stage(self._json()))
                return self._send(200, {"ok": True})
            if method == "GET" and len(parts) == 2 and parts[0] == "gates":
                own(parts[1])
                return self._send(200, svc.gate_view(parts[1]))
            if method == "POST" and len(parts) == 2 and parts[0] == "pause":
                own(parts[1])
                if b.mode(parts[1]) != "approval":
                    return self._send(409, {"error": "this job is in autonomous mode; do not pause, keep working"})
                b.pause(parts[1], str(self._json().get("summary") or ""))
                return self._send(200, {"ok": True, "next": "end your turn now; a gate decision resumes this session"})
            if method == "GET" and len(parts) == 2 and parts[0] == "jobstate":
                own(parts[1])
                return self._send(200, b.pause_info(parts[1]))
            if method == "POST" and parts == ["finish-waiting"]:
                body = self._json()
                own(body["job_id"])
                return self._send(200, {"ok": b.finish_waiting(body["job_id"], body["state"], body["result"])})
            if method == "POST" and parts == ["messages", "claim"]:
                body = self._json()
                return self._send(200, {"claimed": b.claim_message(pc_id, body["worker_id"], workstreams=body.get("workstreams"))})
            if method == "POST" and parts == ["messages", "finish"]:
                body = self._json()
                b.finish_message(body["message_id"], body["worker_id"], body["state"], body.get("note", ""))
                return self._send(200, {"ok": True})
            if method == "PUT" and len(parts) == 3 and parts[0] == "reply-file":
                own(parts[1])
                name = Path(parts[2]).name
                tmp = Path(svc.cfg["state_dir"]) / "incoming" / uuid.uuid4().hex
                tmp.mkdir(parents=True)
                (tmp / name).write_bytes(self._body())
                return self._send(200, b.store_artifact_any(parts[1], tmp / name))
            if method == "GET" and len(parts) == 2 and parts[0] == "task-check":
                own(parts[1])
                return self._send(200, {"problem": svc.task_check(parts[1])})
            if method == "PUT" and len(parts) == 3 and parts[0] == "upload":
                row = own(parts[1])
                if row["state"] not in ("claimed", "running", "waiting") and not b.delivering(parts[1]):
                    raise ValueError("uploads are only allowed while the job is running")
                return self._send(200, svc.host_upload(parts[1], parts[2], self._body(UPLOAD_MAX_BYTES)))
            if method == "PUT" and len(parts) == 3 and parts[0] == "artifact":
                own(parts[1])
                name = Path(parts[2]).name
                worker = (parse_qs(url.query).get("worker") or [""])[0]
                tmp = Path(svc.cfg["state_dir"]) / "incoming" / f"{uuid.uuid4().hex}"
                tmp.mkdir(parents=True)
                (tmp / name).write_bytes(self._body())
                return self._send(200, b.store_artifact(parts[1], worker, tmp / name))
            return self._send(404, {"error": "not found"})
    return Handler


AUTO_WINDOW_S = 600   # owner 2026-10-22: 10 minutes for Vincent or dot to send a finished Reel back
FINAL_STAGES = ("rv_edit", "export", "video_master")
_VIDEO_FILE = re.compile(r"^https?://[^/\s]+/\S*[^/\s]\.(mp4|mov|webm|m4v)$", re.I)


def is_video_file(url):
    """ap1128 B1: True for a link to a video file (same rule as hole.fm core/video_link): never a job page or other link."""
    return bool(_VIDEO_FILE.match(re.split(r"[?#]", str(url or ""), 1)[0]))


def _final_videos(events):
    """{reel: (url, ts)}: each Reel's last finished video FILE (rv_edit / export / video_master stage, not rejected)."""
    out = {}
    for e in events:
        d = e["data"] if isinstance(e["data"], dict) else {}
        if (e["kind"] == "stage" and d.get("stage") in FINAL_STAGES and d.get("status") != "rejected" and d.get("ec_id")
                and is_video_file(d.get("url"))):
            out[d["ec_id"]] = (d["url"], e["ts"])
    return out


def final_video(events, reel):
    """ap1128 B1: the Reel's finished video file link for its hand-off, or None while there is none."""
    return (_final_videos(events).get(reel) or (None,))[0]


def video_master_finishes(svc):
    """ap1128 B1 switch (OFF unless <state_dir>/auto_approve.json says {"video_master_finishes": true}; read every pass, so
    switching needs no restart): a COMPLETED job whose last video_master stage is "accepted" with a video file is a finished Reel
    for auto-approve, like an accepted rv_edit / export. Routes that end at video_master / final_qa never post those."""
    try:
        return json.loads((Path(svc.cfg["state_dir"]) / "auto_approve.json").read_text()).get("video_master_finishes") is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def auto_approve_pass(svc, now=None):
    """Approve finished Reels the job itself accepted, unless someone sent a step back that was not redone since."""
    now = now or time.time()
    done = 0
    for job in svc.broker.list_jobs(limit=60):
        job_id = job.get("job_id")
        if not job_id or job.get("archived_at") or job.get("state") == "cancelled" or svc.broker.mode(job_id) != "autonomous":
            continue
        events = svc.broker.events_for(job_id)
        decisions = svc.broker.gates(job_id)
        handed = {h["reel"] for h in svc.broker.handoffs(job_id=job_id)}
        accepted = {}                      # (ec_key, stage) -> last accepted time
        vm_last = {}                       # ap1128 B1: ec_key -> (last video_master status, its url)
        for e in events:
            d = e["data"] if isinstance(e["data"], dict) else {}
            if e["kind"] == "stage" and d.get("status") in ("accepted", "done") and d.get("stage"):
                accepted[(d.get("ec_id"), d["stage"])] = e["ts"]
            if e["kind"] == "stage" and d.get("stage") == "video_master" and d.get("ec_id"):
                vm_last[d["ec_id"]] = (d.get("status"), d.get("url"))
        trig = {}                          # ec_key -> when the job called the Reel finished
        for (k, st), t in accepted.items():
            if st in ("rv_edit", "export"):
                trig[k] = max(trig.get(k, 0), t)
        if job.get("state") == "completed" and video_master_finishes(svc):
            for k, (st, url) in vm_last.items():
                if st == "accepted" and is_video_file(url):
                    trig[k] = max(trig.get(k, 0), accepted.get((k, "video_master"), 0))
        # ap1128 B1: only a Reel that has its finished video FILE; the 10 min count from the later of "finished" and the video
        videos = _final_videos(events)
        reels = {k for k, t in trig.items() if "\u00b7" in str(k) and k in videos and now - max(t, videos[k][1]) >= AUTO_WINDOW_S}
        for reel in sorted(reels - handed):
            ec = reel.split("\u00b7")[0]
            # a send-back blocks the Reel until the job re-delivers that step after the decision
            blocked = False
            for g in decisions:
                if g["decision"] != "redo" or g["ec_id"] not in (ec, reel):
                    continue
                later = max((t for (k, st), t in accepted.items() if st == g["gate"] and k in (ec, reel)), default=0)
                if later <= g["ts"]:
                    blocked = True; break
            if blocked:
                continue
            order, _ = svc.job_gates(job.get("payload") or (svc.broker.job(job_id) or {}).get("payload"), svc.gate_overrides(job_id))
            ok, newly = True, 0
            for gate in order:
                if any(g["ec_id"] == reel and g["gate"] == gate and g["decision"] == "approved" for g in decisions):
                    continue
                code, _ = svc.gate_decision(job_id, reel, gate, "approved", "auto (job QA, not sent back in 10 min)", "")
                if code != 200:
                    ok = False; break
                newly += 1
            if ok and newly:
                svc.broker.event(job_id, "progress", {"message": f"{reel}: approved automatically (job QA passed, nobody sent it back in 10 min)"})
                done += 1
            elif ok:   # ap1128 B1: gates ticked before the video existed (old early approval): hand it off now, no repeat line
                svc._maybe_handoff(job_id, reel)
    return done


_ATTACH_FAILED = set()   # report a failing attach once per Reel, not every minute


def auto_attach_pass(svc):
    """Send every pending hand-off to the Reel library (owner 2026-10-22: the dashboard updates without dot)."""
    conf = svc.cfg.get("factory_attach") or {}
    if not conf.get("url") or not conf.get("token"):
        return 0
    import urllib.request, urllib.error
    n = 0
    for h in svc.broker.handoffs("pending"):
        ctx = svc.handoff_context(h["job_id"])
        test = ctx.get("marketing_test") if ctx.get("phase") == "test" and not ctx.get("prepared") else ""
        body = json.dumps({"ec_id": h["ec_card"], "rv_id": h["rv_id"], "output": h["output_url"], "test_id": test or ""}).encode()
        req = urllib.request.Request(conf["url"], data=body, method="POST",
                                     headers={"Authorization": "Bearer " + conf["token"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                out = json.loads(resp.read())
        except urllib.error.HTTPError as error:
            if h["reel"] in _ATTACH_FAILED:
                continue
            _ATTACH_FAILED.add(h["reel"])
            svc.broker.event(h["job_id"], "needs_person", {"message": f"{h['reel']}: could not attach to the Reel library: "
                                                                     f"{error.read().decode(errors='replace')[:200]}"})
            continue
        except Exception:
            continue
        if out.get("ok"):
            svc.broker.update_handoff(h["job_id"], h["reel"], "attached", "auto (Reel library)", revision=out.get("revision"))
            svc.broker.event(h["job_id"], "progress", {"message": f"{h['reel']}: in the Reel library" + (f" on {test}" if test else " (prepared)")})
            n += 1
    return n


def _auto_approve_loop(svc):
    while True:
        try:
            auto_approve_pass(svc)
            auto_attach_pass(svc)
        except Exception as error:       # never take the bridge down
            print("auto-approve:", type(error).__name__, error, flush=True)
        time.sleep(60)


def serve(config_path):
    cfg = json.loads(Path(config_path).read_text())
    svc = BridgeService(cfg)
    import threading
    threading.Thread(target=_auto_approve_loop, args=(svc,), daemon=True).start()   # owner 2026-10-22
    ThreadingHTTPServer(("127.0.0.1", cfg.get("port", 8812)), make_handler(svc)).serve_forever()


if __name__ == "__main__":
    import sys
    serve(sys.argv[1])
