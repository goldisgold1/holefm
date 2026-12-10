"""Job queue shared by dot and the PC workers (SQLite for the dry run).

Rules it enforces:
- a job only ever runs on the PC named in it; nothing is rerouted automatically
- one job id, one execution: duplicates are refused, claims are atomic, leases are fenced
- a crashed worker's job is recovered by the same PC after its lease expires
- cancel works whether the job is queued or running
"""
import json
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from . import contract

TERMINAL = {"completed", "failed", "blocked", "cancelled"}
ARCHIVE_AFTER_S = 24 * 3600          # finished jobs leave the live board after a day
WAITING = "waiting"                  # paused at an approval gate; resumes when a person (or dot) decides
GATES = ["first_frame", "outfit", "background", "body_fix", "storyboard", "video_master", "audio", "rv_edit"]
# Owner 2026-10-19: dot's route plan picks a job's gates from this vocabulary; jobs without a route keep GATES.
ALL_GATES = ["reference_pack", "first_frame", "outfit", "background", "body_fix", "storyboard", "audio", "video_master",
             "rv_edit", "edit_export", "final_qa"]
MODES = ("approval", "autonomous")
# R4-2 (release5-1202): tries for the keeper connection at start (each later _db() call tries once more if none)
KEEPER_TRIES = 40


class DuplicateJob(Exception):
    pass


class LeaseLost(Exception):
    """This worker no longer owns the job (another claim or a cancel won)."""


class Broker:
    def __init__(self, db_path, artifact_root, pcs, clock=time.time, offline_after=90, lease_seconds=60):
        self.db_path = str(db_path)
        self.artifact_root = Path(artifact_root)
        self.pcs = dict(pcs)
        self.clock = clock
        self.offline_after = offline_after
        self.lease_seconds = lease_seconds
        self._keeper = None
        self._keeper_lock = threading.Lock()
        self._ensure_keeper(KEEPER_TRIES)
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS pcs(pc_id TEXT PRIMARY KEY, label TEXT, last_seen REAL);
            CREATE TABLE IF NOT EXISTS jobs(
              job_id TEXT PRIMARY KEY, idem_key TEXT NOT NULL, task_id TEXT, target_pc TEXT, owner TEXT,
              state TEXT, payload TEXT, created_at REAL, updated_at REAL, lease_owner TEXT, lease_until REAL,
              attempts INTEGER DEFAULT 0, cancel_requested INTEGER DEFAULT 0, checkpoint TEXT, result TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS jobs_live_idem ON jobs(idem_key)
              WHERE state NOT IN ('failed','blocked','cancelled');
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, job_id TEXT, ts REAL, kind TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS artifacts(job_id TEXT, name TEXT, path TEXT, sha256 TEXT, size INTEGER,
              PRIMARY KEY(job_id, name));
            CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, job_id TEXT, text TEXT, by TEXT,
              created_at REAL, state TEXT, lease_owner TEXT, lease_until REAL, note TEXT);
            """)
            for pc_id, label in self.pcs.items():
                db.execute("INSERT OR IGNORE INTO pcs(pc_id,label,last_seen) VALUES(?,?,NULL)", (pc_id, label))
            cols = [r[1] for r in db.execute("PRAGMA table_info(jobs)")]
            for col, kind in (("archived_at", "REAL"), ("mode", "TEXT"), ("paused_at", "REAL")):
                if col not in cols:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {col} {kind}")
            db.execute("CREATE TABLE IF NOT EXISTS gates(job_id TEXT, ec_id TEXT, gate TEXT, decision TEXT, by TEXT, "
                       "note TEXT, ts REAL, PRIMARY KEY(job_id, ec_id, gate))")
            db.execute("CREATE TABLE IF NOT EXISTS handoffs(job_id TEXT, reel TEXT, ec_card TEXT, rv_id TEXT, output_url TEXT, "
                       "status TEXT, revision TEXT, post_url TEXT, request_id TEXT, note TEXT, by TEXT, created_at REAL, "
                       "updated_at REAL, PRIMARY KEY(job_id, reel))")

    def _ensure_keeper(self, tries=1):
        """R4-2 (release5-1202): hold one connection open for the process life, checked writable once with
        BEGIN IMMEDIATE / ROLLBACK. While it is open SQLite never deletes queue.sqlite-wal / -shm, so a root reader
        can never be the one that re-creates them (root-created files opened in the chown gap made the next bridge
        write fail with "attempt to write a readonly database"). A keeper that opened them read-only fails the check
        and is reopened. Best effort: if no writable keeper can be had, the bridge works exactly as before."""
        if self._keeper is not None:
            return True
        with self._keeper_lock:
            if self._keeper is not None:
                return True
            for attempt in range(max(1, tries)):
                db = None
                try:
                    db = sqlite3.connect(self.db_path, timeout=30, isolation_level=None, check_same_thread=False)
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("ROLLBACK")
                    self._keeper = db
                    return True
                except sqlite3.Error:
                    if db is not None:
                        try:
                            db.close()
                        except sqlite3.Error:
                            pass
                    if attempt + 1 < tries:
                        time.sleep(0.05)
            return False

    def _db(self):
        self._ensure_keeper()
        db = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        return _Tx(db)

    # ---- PCs -------------------------------------------------------------------------------
    def heartbeat(self, pc_id):
        with self._db() as db:
            db.execute("UPDATE pcs SET last_seen=? WHERE pc_id=?", (self.clock(), pc_id))

    def pc_online(self, pc_id):
        with self._db() as db:
            row = db.execute("SELECT last_seen FROM pcs WHERE pc_id=?", (pc_id,)).fetchone()
        return bool(row and row["last_seen"] and self.clock() - row["last_seen"] <= self.offline_after)

    # ---- submit / cancel -------------------------------------------------------------------
    def submit(self, job):
        contract.validate(job, self.pcs)
        key = contract.idempotency_key(job)
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM jobs WHERE job_id=?", (job["job_id"],)).fetchone():
                raise DuplicateJob(f"job id {job['job_id']} already exists")
            other = db.execute("SELECT job_id, state FROM jobs WHERE idem_key=? AND state NOT IN "
                               "('failed','blocked','cancelled')", (key,)).fetchone()
            if other:
                raise DuplicateJob(f"same task/brief/PC already queued as {other['job_id']} ({other['state']})")
            db.execute("INSERT INTO jobs(job_id,idem_key,task_id,target_pc,owner,state,payload,created_at,updated_at)"
                       " VALUES(?,?,?,?,?,'queued',?,?,?)",
                       (job["job_id"], key, job["task_id"], job["target_pc"], job["human_owner"],
                        contract.dumps(job), now, now))
            self._event(db, job["job_id"], "queued", {"pc": job["target_pc"], "owner": job["human_owner"]})
        if job.get("executor") == "dot":                  # dot does it itself: no PC claims it, it starts now
            with self._db() as db:
                db.execute("UPDATE jobs SET state='running', lease_owner='dot', lease_until=?, updated_at=? WHERE job_id=?",
                           (now + 10 * 365 * 86400, now, job["job_id"]))
                self._event(db, job["job_id"], "progress", {"message": "agent: dot (dot is making this itself, approval mode)"})
        elif not self.pc_online(job["target_pc"]):
            self.event(job["job_id"], "target_offline", {"pc": job["target_pc"]})
        return key

    def cancel(self, job_id, requested_by):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["state"] in TERMINAL:
                return row["state"] if row else None
            if row["state"] == "queued":
                db.execute("UPDATE jobs SET state='cancelled', updated_at=? WHERE job_id=?", (self.clock(), job_id))
                self._event(db, job_id, "cancelled", {"by": requested_by, "while": "queued"})
                return "cancelled"
            db.execute("UPDATE jobs SET cancel_requested=1, updated_at=? WHERE job_id=?", (self.clock(), job_id))
            self._event(db, job_id, "cancel_requested", {"by": requested_by})
            return "cancel_requested"

    def archive(self, job_id, by):
        """Move a finished job off the live board into Weeks. Running jobs must finish or be cancelled first."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state, archived_at FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                return None
            if row["state"] not in TERMINAL:
                raise ValueError(f"job is {row['state']}; it can be archived once it finishes (or cancel it first)")
            if row["archived_at"]:
                return row["archived_at"]
            now = self.clock()
            db.execute("UPDATE jobs SET archived_at=? WHERE job_id=?", (now, job_id))
            self._event(db, job_id, "archived", {"by": by})
            return now

    # ---- approval gates ---------------------------------------------------------------------
    def mode(self, job_id):
        with self._db() as db:
            row = db.execute("SELECT mode, payload FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            return None
        return row["mode"] or (json.loads(row["payload"]).get("mode") if row["payload"] else None) or "autonomous"

    def set_mode(self, job_id, mode, by):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM jobs WHERE job_id=?", (job_id,)).fetchone():
                return None
            db.execute("UPDATE jobs SET mode=?, updated_at=? WHERE job_id=?", (mode, self.clock(), job_id))
            self._event(db, job_id, "mode", {"mode": mode, "by": by})
        return mode

    def decide_gate(self, job_id, ec_id, gate, decision, by, note=""):
        if gate not in ALL_GATES or decision not in ("approved", "redo"):
            raise ValueError("gate must be a known gate and decision approved or redo")
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM jobs WHERE job_id=?", (job_id,)).fetchone():
                return None
            db.execute("INSERT OR REPLACE INTO gates VALUES(?,?,?,?,?,?,?)",
                       (job_id, ec_id, gate, decision, by, note[:2000], now))
            self._event(db, job_id, "gate", {"ec_id": ec_id, "gate": gate, "decision": decision, "by": by, "note": note[:500]})
        return now

    def gates(self, job_id):
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT ec_id, gate, decision, by, note, ts FROM gates WHERE job_id=? "
                                                "ORDER BY ts", (job_id,))]

    def pause(self, job_id, summary):
        with self._db() as db:
            db.execute("UPDATE jobs SET paused_at=? WHERE job_id=?", (self.clock(), job_id))
            self._event(db, job_id, "paused", {"message": "waiting for approval: " + summary[:400]})

    def pause_info(self, job_id):
        with self._db() as db:
            row = db.execute("SELECT state, paused_at FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def finish_waiting(self, job_id, state, result):
        """Close a job that finished during a resumed (message) run, after waiting at a gate."""
        assert state in TERMINAL
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["state"] != WAITING:
                return False
            db.execute("UPDATE jobs SET state=?, result=?, updated_at=? WHERE job_id=?",
                       (state, json.dumps(result), self.clock(), job_id))
            self._event(db, job_id, state, result)
        return True

    def queue_note(self, job_id, line, by):
        """Add a line to the job's undelivered system note (one resume per batch of decisions)."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id, text FROM messages WHERE job_id=? AND state='pending' AND by=? ORDER BY id DESC "
                             "LIMIT 1", (job_id, "gates")).fetchone()
            if row:
                db.execute("UPDATE messages SET text=? WHERE id=?", (row["text"] + "\n" + line, row["id"]))
                return row["id"]
            cur = db.execute("INSERT INTO messages(job_id,text,by,created_at,state) VALUES(?,?,?,?,'pending')",
                             (job_id, "Approval gate updates (from the Reels Factory board):\n" + line, "gates", self.clock()))
            return cur.lastrowid

    # ---- hand-off to the Marketing Reel library (done by dot, never by the bridge) -------------
    HANDOFF_STATES = ("pending", "attached", "published", "failed")

    def add_handoff(self, job_id, reel, ec_card, rv_id, output_url):
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM handoffs WHERE job_id=? AND reel=?", (job_id, reel)).fetchone():
                return False
            db.execute("INSERT INTO handoffs(job_id,reel,ec_card,rv_id,output_url,status,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,'pending',?,?)", (job_id, reel, ec_card, rv_id, output_url, now, now))
            self._event(db, job_id, "handoff", {"reel": reel, "status": "pending",
                                                "message": f"{reel} cleared all 8 gates; ready for the Marketing Reel library"})
        return True

    def handoffs(self, status=None, job_id=None):
        q, args = "SELECT * FROM handoffs WHERE 1=1", []
        if status:
            q, args = q + " AND status=?", args + [status]
        if job_id:
            q, args = q + " AND job_id=?", args + [job_id]
        with self._db() as db:
            return [dict(r) for r in db.execute(q + " ORDER BY created_at", args)]

    def update_handoff(self, job_id, reel, status, by, **fields):
        if status not in self.HANDOFF_STATES:
            raise ValueError(f"status must be one of {self.HANDOFF_STATES}")
        keep = {k: str(v)[:1000] for k, v in fields.items() if k in ("revision", "post_url", "request_id", "note", "output_url") and v}
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT ec_card, rv_id FROM handoffs WHERE job_id=? AND reel=?", (job_id, reel)).fetchone()
            if not row:
                return None
            # Owner 2026-10-19: lineage is permanent. A Reel reaches the Marketing library only with its EC card and RV id.
            if status in ("attached", "published") and not (str(row[0] or "").strip() and str(row[1] or "").strip()):
                raise ValueError(f"{reel} has no EC card / RV id: map it (report_ec with ec_card and rv_id) before {status}; "
                                 "EC/RV bindings are never guessed")
            sets = ", ".join(["status=?", "by=?", "updated_at=?"] + [f"{k}=?" for k in keep])
            db.execute(f"UPDATE handoffs SET {sets} WHERE job_id=? AND reel=?",
                       [status, by, self.clock(), *keep.values(), job_id, reel])
            self._event(db, job_id, "handoff", {"reel": reel, "status": status, "by": by,
                                                "message": f"{reel}: Marketing Reel library {status} ({by})"})
        return status

    # ---- dot's own jobs (executor dot): dot reports, waits and finishes them itself -------------
    def self_run(self, job_id):
        row = self.job(job_id)
        if not row or row["target_pc"] != contract.SELF_RUN_PC:
            raise ValueError("that is not one of dot's own jobs")
        return row

    def self_state(self, job_id, state, result=None):
        """running <-> waiting while dot works; a terminal state closes the job."""
        if state not in TERMINAL | {"running", WAITING}:
            raise ValueError("state must be running, waiting, completed, failed, blocked or cancelled")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state, target_pc FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["target_pc"] != contract.SELF_RUN_PC:
                raise ValueError("that is not one of dot's own jobs")
            if row["state"] in TERMINAL:
                raise ValueError(f"job is already {row['state']}")
            now = self.clock()
            if state == WAITING:
                db.execute("UPDATE jobs SET state=?, paused_at=?, updated_at=? WHERE job_id=?", (state, now, now, job_id))
            else:
                db.execute("UPDATE jobs SET state=?, result=?, updated_at=? WHERE job_id=?",
                           (state, json.dumps(result) if result is not None else None, now, job_id))
            self._event(db, job_id, state if state in TERMINAL else ("paused" if state == WAITING else "resumed"),
                        result if state in TERMINAL else {"message": (result or {}).get("summary", "") if isinstance(result, dict) else ""})
        return state

    def self_inbox(self):
        """Everything waiting for dot on its own jobs: gate decisions, people's messages, cancel requests.
        Messages are marked read; a waiting job with new decisions goes back to running."""
        out = []
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            jobs = db.execute("SELECT job_id, state, cancel_requested FROM jobs WHERE target_pc=? AND state IN "
                              "('running','waiting')", (contract.SELF_RUN_PC,)).fetchall()
            for j in jobs:
                msgs = [dict(m) for m in db.execute("SELECT id, text, by, created_at FROM messages WHERE job_id=? AND "
                                                    "state='pending' ORDER BY id", (j["job_id"],))]
                for m in msgs:
                    db.execute("UPDATE messages SET state='done', note='read by dot' WHERE id=?", (m["id"],))
                resumed = False
                if msgs and j["state"] == WAITING:
                    db.execute("UPDATE jobs SET state='running', updated_at=? WHERE job_id=?", (self.clock(), j["job_id"]))
                    self._event(db, j["job_id"], "resumed", {"message": "dot picked up the gate decisions"})
                    resumed = True
                if msgs or j["cancel_requested"]:
                    out.append({"job_id": j["job_id"], "state": "running" if resumed else j["state"],
                                "cancel_requested": bool(j["cancel_requested"]), "messages": msgs})
        return out

    def is_archived(self, job, now=None):
        """Archived by a person or dot, or finished more than ARCHIVE_AFTER_S ago."""
        now = self.clock() if now is None else now
        return bool(job.get("archived_at")) or (job["state"] in TERMINAL and now - job["updated_at"] > ARCHIVE_AFTER_S)

    def retarget(self, job_id, new_pc, confirmed_by):
        """Only a named human may move a queued job to another PC; never automatic."""
        if new_pc != contract.VPS_ONLY_PC:          # owner 2026-10-26: VPS only
            raise ValueError(f"jobs run only on {contract.VPS_ONLY_PC}")
        if new_pc not in self.pcs or not confirmed_by:
            raise ValueError("retarget needs a known PC and the confirming human")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state, payload FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["state"] != "queued":
                raise ValueError("only queued jobs can be retargeted")
            job = json.loads(row["payload"])
            old, job["target_pc"] = job["target_pc"], new_pc
            db.execute("UPDATE jobs SET target_pc=?, payload=?, idem_key=?, updated_at=? WHERE job_id=?",
                       (new_pc, contract.dumps(job), contract.idempotency_key(job), self.clock(), job_id))
            self._event(db, job_id, "retargeted", {"from": old, "to": new_pc, "confirmed_by": confirmed_by})

    # ---- worker side -----------------------------------------------------------------------
    def claim(self, pc_id, worker_id, workstreams=None):
        """Atomically take the oldest queued job for this PC, or recover one whose worker died (optionally filtered by workstream)."""
        ws = _norm_workstreams(workstreams)
        if ws is not None and not ws:
            return None
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if ws is None:
                row = db.execute(
                    "SELECT * FROM jobs WHERE target_pc=? AND (state='queued' OR "
                    "(state IN ('claimed','running') AND lease_until < ?)) ORDER BY created_at LIMIT 1",
                    (pc_id, now)).fetchone()
            else:
                rows = db.execute(
                    "SELECT * FROM jobs WHERE target_pc=? AND (state='queued' OR "
                    "(state IN ('claimed','running') AND lease_until < ?)) ORDER BY created_at",
                    (pc_id, now)).fetchall()
                row = None
                for cand in rows:
                    try:
                        payload = json.loads(cand["payload"])
                    except Exception:
                        continue
                    if (payload.get("workstream") or "") in ws:
                        row = cand
                        break
            if not row:
                return None
            recovered = row["state"] != "queued"
            db.execute("UPDATE jobs SET state='claimed', lease_owner=?, lease_until=?, attempts=attempts+1, "
                       "updated_at=? WHERE job_id=?", (worker_id, now + self.lease_seconds, now, row["job_id"]))
            self._event(db, row["job_id"], "recovered" if recovered else "claimed",
                        {"pc": pc_id, "worker": worker_id, "attempt": row["attempts"] + 1})
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
        return _job_view(row)

    def renew(self, job_id, worker_id, state="running", checkpoint=None):
        """Heartbeat for a job. Returns True if dot asked to cancel. Raises LeaseLost if fenced out."""
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT lease_owner, state, cancel_requested FROM jobs WHERE job_id=?",
                             (job_id,)).fetchone()
            if not row or row["lease_owner"] != worker_id or row["state"] in TERMINAL:
                raise LeaseLost(job_id)
            sets, args = "state=?, lease_until=?, updated_at=?", [state, now + self.lease_seconds, now]
            if checkpoint is not None:
                sets += ", checkpoint=?"
                args.append(json.dumps(checkpoint))
            db.execute(f"UPDATE jobs SET {sets} WHERE job_id=?", (*args, job_id))
            return bool(row["cancel_requested"])

    def finish(self, job_id, worker_id, state, result):
        assert state in TERMINAL or state == WAITING
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT lease_owner, state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["lease_owner"] != worker_id or row["state"] in TERMINAL:
                raise LeaseLost(job_id)
            db.execute("UPDATE jobs SET state=?, result=?, lease_owner=NULL, lease_until=NULL, updated_at=? "
                       "WHERE job_id=?", (state, json.dumps(result), self.clock(), job_id))
            self._event(db, job_id, state, result)

    def store_artifact_any(self, job_id, src):
        """Store/replace a returned file for a finished job (chat replies happen after the run's lease ended)."""
        src = Path(src)
        dest_dir = self.artifact_root / job_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        shutil.copy2(src, dest)
        digest = _sha_file(dest)
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO artifacts VALUES(?,?,?,?,?)",
                       (job_id, src.name, str(dest), digest, dest.stat().st_size))
        return {"name": src.name, "path": str(dest), "sha256": digest}

    def store_artifact(self, job_id, worker_id, src):
        """Copy a returned file into storage dot and the owner can open; record its hash."""
        src = Path(src)
        dest_dir = self.artifact_root / job_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        shutil.copy2(src, dest)
        digest = _sha_file(dest)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT lease_owner FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row or row["lease_owner"] != worker_id:
                raise LeaseLost(job_id)
            db.execute("INSERT OR REPLACE INTO artifacts VALUES(?,?,?,?,?)",
                       (job_id, src.name, str(dest), digest, dest.stat().st_size))
        return {"name": src.name, "path": str(dest), "sha256": digest}

    # ---- reads -----------------------------------------------------------------------------
    def job(self, job_id):
        with self._db() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return _job_view(row) if row else None

    # ---- chat messages to a job's Claude session ---------------------------------------------
    MESSAGE_READY = ("completed", "failed", "blocked", "cancelled")

    def add_message(self, job_id, text, by):
        text = (text or "").strip()
        if not text or len(text) > 4000:
            raise ValueError("message must be 1-4000 characters")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM jobs WHERE job_id=?", (job_id,)).fetchone():
                raise ValueError("unknown job")
            cur = db.execute("INSERT INTO messages(job_id,text,by,created_at,state) VALUES(?,?,?,?, 'pending')",
                             (job_id, text, by, self.clock()))
            self._event(db, job_id, "user_message", {"message": text, "by": by, "message_id": cur.lastrowid})
            return cur.lastrowid

    def claim_message(self, pc_id, worker_id, workstreams=None):
        """Oldest undelivered message for a job on this PC whose current Claude run has ended."""
        ws = _norm_workstreams(workstreams)
        if ws is not None and not ws:
            return None
        now = self.clock()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if ws is None:
                row = db.execute(
                    "SELECT m.* FROM messages m JOIN jobs j ON j.job_id=m.job_id WHERE j.target_pc=? AND j.state IN "
                    "('completed','failed','blocked','cancelled','waiting') AND (m.state='pending' OR (m.state='delivering' AND "
                    "m.lease_until < ?)) AND NOT EXISTS (SELECT 1 FROM messages x WHERE x.job_id=m.job_id AND "
                    "x.state='delivering' AND x.lease_until >= ?) ORDER BY m.id LIMIT 1", (pc_id, now, now)).fetchone()
                msg = dict(row) if row else None
            else:
                rows = db.execute(
                    "SELECT m.*, j.payload AS _job_payload FROM messages m JOIN jobs j ON j.job_id=m.job_id WHERE j.target_pc=? AND j.state IN "
                    "('completed','failed','blocked','cancelled','waiting') AND (m.state='pending' OR (m.state='delivering' AND "
                    "m.lease_until < ?)) AND NOT EXISTS (SELECT 1 FROM messages x WHERE x.job_id=m.job_id AND "
                    "x.state='delivering' AND x.lease_until >= ?) ORDER BY m.id", (pc_id, now, now)).fetchall()
                row = None
                for cand in rows:
                    try:
                        payload = json.loads(cand["_job_payload"])
                    except Exception:
                        continue
                    if (payload.get("workstream") or "") in ws:
                        row = cand
                        break
                msg = {k: row[k] for k in row.keys() if k != "_job_payload"} if row else None
            if not row:
                return None
            db.execute("UPDATE messages SET state='delivering', lease_owner=?, lease_until=? WHERE id=?",
                       (worker_id, now + self.lease_seconds * 10, row["id"]))
            job = db.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
            self._event(db, row["job_id"], "progress", {"message": f"delivering your message to Claude on {pc_id}"})
        return {"message": msg, "job": _job_view(job)}

    def finish_message(self, message_id, worker_id, state, note=""):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT job_id, lease_owner FROM messages WHERE id=?", (message_id,)).fetchone()
            if not row or row["lease_owner"] != worker_id:
                raise LeaseLost(str(message_id))
            db.execute("UPDATE messages SET state=?, note=?, lease_owner=NULL, lease_until=NULL WHERE id=?",
                       (state, note[:2000], message_id))
            self._event(db, row["job_id"], "reply_done" if state == "done" else "reply_failed", {"message": note[:500]})

    def delivering(self, job_id):
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM messages WHERE job_id=? AND state='delivering' AND lease_until>=?",
                                   (job_id, self.clock())).fetchone())

    def pending_messages(self, job_id):
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM messages WHERE job_id=? AND state IN ('pending','delivering')",
                              (job_id,)).fetchone()[0]

    def list_jobs(self, limit=100):
        with self._db() as db:
            rows = db.execute("SELECT job_id, task_id, target_pc, owner, state, created_at, updated_at, attempts, "
                              "cancel_requested, archived_at, mode, paused_at FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def events_for(self, job_id):
        with self._db() as db:
            rows = db.execute("SELECT * FROM events WHERE job_id=? ORDER BY id", (job_id,)).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def artifacts(self, job_id):
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM artifacts WHERE job_id=? ORDER BY name", (job_id,))]

    def events_since(self, ts):
        with self._db() as db:
            rows = db.execute("SELECT * FROM events WHERE ts>? ORDER BY id", (ts,)).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def events_after(self, last_id):
        with self._db() as db:
            rows = db.execute("SELECT * FROM events WHERE id>? ORDER BY id", (last_id,)).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def event(self, job_id, kind, data):
        with self._db() as db:
            self._event(db, job_id, kind, data)

    def _event(self, db, job_id, kind, data):
        db.execute("INSERT INTO events(job_id,ts,kind,data) VALUES(?,?,?,?)",
                   (job_id, self.clock(), kind, json.dumps(data)))


def _norm_workstreams(workstreams):
    if workstreams is None:
        return None
    if isinstance(workstreams, str):
        items = workstreams.split(",")
    elif isinstance(workstreams, (list, tuple, set, frozenset)):
        items = workstreams
    else:
        raise ValueError("workstreams must be a list/tuple/set or comma-separated string")
    return {str(w).strip() for w in items if str(w).strip()}


def new_worker_id(pc_id):
    return f"{pc_id}:{uuid.uuid4().hex[:8]}"


def _job_view(row):
    view = dict(row)
    view["payload"] = json.loads(view["payload"])
    view["checkpoint"] = json.loads(view["checkpoint"]) if view["checkpoint"] else {}
    view["result"] = json.loads(view["result"]) if view["result"] else None
    return view


def _sha_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class _Tx:
    """Connection context manager that commits an explicit BEGIN or rolls back on error."""
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, exc_type, *_):
        try:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db.close()
