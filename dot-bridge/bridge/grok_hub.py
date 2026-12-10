"""executor="grok" on the bridge server (owner 2026-10-26, v187).

The worker that holds a grok job offers it here; the Grok Producer (through hole.fm bridge_grok_* tools, dot token)
claims it and works through these endpoints. Board reports (ec / stage / gates / pause) go straight into the job's
event stream exactly like the Claude worker's bridge_upload reports, so Conquer and the live board show a grok job the
same way. Everything that needs the job folder (files, shell recipes, uploads, images, Kling) is queued as an RPC row
that the worker (user reels, inside the job folder) runs and answers; the bot's call waits up to WAIT_S for it.
"""
import contextlib
import os
import json
import secrets
import sqlite3
import threading
import time

WAIT_S = 8          # v190: hole-mcp fails any call over 25 s and serializes non-read calls; keep each call short
OPS = ("list_files", "read_file", "write_output", "fetch", "upload_file", "view_image", "run_step", "kling", "kling_upload")
def _image_job(job):
    """[Coder 2026-11-05] Vincent: Story/carousel image jobs exempt from the neutral-face check (Reel first frames keep the check)."""
    p = (job or {}).get("payload") or {}
    if isinstance(p, str):
        try:
            import json as _j
            p = _j.loads(p)
        except ValueError:
            return False
    return (p.get("workstream") in ("stories", "carousels", "carousel")
            or bool((p.get("plan") or {}).get("image_job")))


FIRST_FRAME_CHECK = ("Refused (owner rule, 2026-10-22): a first frame can only be reported accepted/done after you LOOKED at it "
                     "and recorded variables.expression = \"neutral\" (relaxed face, no smile, no teeth, lips closed or barely "
                     "parted) and variables.face_lighting = \"matches_scene\" (her face has the scene's brightness, color and "
                     "shadows). If either is not true, it FAILS QA: report it rejected and regenerate (one candidate, then three).")


# ---- v213 (task_v213, Vincent 2026-10-28): USR first-frame gate before a Kling video call ----
import json as _json
import time as _time
from datetime import datetime as _dt

USR_GATE = "/var/lib/reel-sources/usr-vault/gate.json"
USR_GATE_STALE_S = 1800


def usr_frame_gate(args, path=USR_GATE):
    """None = go on; a string = the refusal the Producer sees."""
    tool = str((args or {}).get("tool") or "")
    if tool.startswith("query") or not (tool.endswith("_video") or "motion" in tool):
        return None
    try:
        with open(path, encoding="utf-8") as h:
            g = _json.load(h)
        age = _time.time() - _dt.fromisoformat(str(g.get("updated_at")).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None
    if not g.get("enabled") or age > USR_GATE_STALE_S:
        return None
    ec = str((args or {}).get("ec_id") or "").strip()
    if not ec:
        return ("Refused (v213 USR first-frame gate, owner 2026-10-28): pass ec_id with bridge_grok_kling for a video call, "
                "so the server can check that EC's USR first-frame audit.")
    st = ((g.get("ecs") or {}).get(ec) or {}).get("status")
    if st in ("pass", "flagged", "skipped"):
        return None
    if not st:
        return (f"Refused (v215 USR first-frame gate): {ec} has no USR first-frame audit. Call marketing_usr_frame_audit(action=start, "
                "ec_id, job_id) (frame_path optional: the server makes ONE edit from the source first frame + her identity photo) and "
                "use its ref pic as image_1; if the image model is unavailable call it with action=skip (flag usr_frame_skipped) and go on.")
    return (f"Refused (v215 USR first-frame gate): {ec}'s audit is {st}. Check marketing_usr_frame_status(ec_id) every ~30 s; it "
            "resolves by itself (source score -> keep/vault/discovery -> ONE edit -> pass, or flagged after 2 redos / the Analyst "
            "wait), then Kling is open.")


# ---- v216b (task_v216b, Vincent 2026-10-28 11:25 ICT "Yes i only need u to use my higgsifield account for genetion" /
# "The server like claude and shit dojt need it"): Reel videos are made by the Grok Producer on Higgsfield through its
# own user-Higgsfield connector. The server prepares the inputs (core/higgsfield_step.py snapshot) and takes the result
# here; it never calls Higgsfield. Ledger: one JSON line per attach / failure (credits are Higgsfield plan credits).
import fcntl as _fcntl
import re as _re

HF_SNAPSHOT = "/var/lib/reel-sources/higgsfield/jobs.json"
HF_LEDGER = "/var/lib/dot-bridge/higgsfield_ledger.jsonl"
HF_MODELS = ("wan3_0", "kling4_0", "motion_control", "hf_mult_motion_control", "kling3_0_motion_control")
HF_STEPS = ("video", "first_frame", "variant", "story_image")   # v220: first frame + variants; v229: Story images (Image Producer)
HF_IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
HF_RES = ("480p", "720p", "1080p")
HF_FAIL = ("auth", "low_credits", "nsfw", "timeout", "other")   # v229: timeout (no finished image in time) -> WaveSpeed fallback
HF_STORY_TRIES = 3
HF_ID = _re.compile(r"^[A-Za-z0-9_.:-]{4,120}$")
HF_EC = _re.compile(r"^[A-Za-z0-9_.:@-]{1,160}$")


def hf_snapshot(path=None):
    try:
        with open(path or HF_SNAPSHOT, encoding="utf-8") as h:
            return _json.load(h)
    except Exception:
        return None


def hf_ledger(path=None):
    out = []
    try:
        with open(path or HF_LEDGER, encoding="utf-8") as h:
            for line in h:
                try:
                    out.append(_json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def hf_totals(rows, now=None):
    """Credits used today / this month (ICT), one count per higgsfield_job_id (its last line)."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Asia/Bangkok")
    t = _dt.fromtimestamp(now or _time.time(), tz)
    last = {}
    for r in rows:
        if r.get("higgsfield_job_id"):
            last[r["higgsfield_job_id"]] = r
    day = month = 0.0
    for r in last.values():
        try:
            at = _dt.fromisoformat(str(r.get("at")).replace("Z", "+00:00")).astimezone(tz)
            c = float(r.get("credits_used") or 0)
        except (ValueError, TypeError):
            continue
        if (at.year, at.month) == (t.year, t.month):
            month += c
            if at.date() == t.date():
                day += c
    return {"today_ict": round(day, 2), "month_ict": round(month, 2), "jobs": len(last)}


def hf_kling_gate(args, path=None):
    """None = go on; a string = refusal. While the Higgsfield step is on, Reel videos are not made through the Kling MCP."""
    tool = str((args or {}).get("tool") or "")
    if tool.startswith("query") or not (tool.endswith("_video") or "motion" in tool):
        return None
    snap = hf_snapshot(path)
    if not snap or not snap.get("enabled"):
        return None
    return ("Refused (v216b, Vincent 2026-10-28 11:25 ICT: \"i only need u to use my higgsifield account for genetion\"): Reel "
            "videos are made on Higgsfield with your own user-Higgsfield connector, not the Kling MCP. bridge_higgsfield_jobs("
            "job_id) gives the signed input links and the generate_video params (Wan 3.0 <= 15 s, Kling 4.0 longer); then "
            "bridge_higgsfield_attach. No fallback to Kling.")


def _prompt_sha_problem(rec, note):
    """workerprompt-1202 (R-PROMPT-SHA): a row whose prompt the Reel Worker wrote (prompt_check.sha_required) is attached only when the
    note names the sha the server checked, prompt_sha=<16 hex>. Rows without the flag: unchanged (None)."""
    pc = (rec or {}).get("prompt_check") or {}
    if not pc.get("sha_required"):
        return None
    if not pc.get("ok") or not pc.get("sha"):
        return "R-PROMPT-SHA: this row's prompt was not checked by the server; nothing is attached"
    m = _re.search(r"\bprompt_sha=([0-9a-f]{16})\b", str(note or ""))
    if not m:
        return (f"R-PROMPT-SHA: put prompt_sha={pc['sha']} (the row's prompt_check.sha) in the note: it says you rendered the prompt the"
                " server checked. Nothing is attached")
    if m.group(1) != pc["sha"]:
        return (f"R-PROMPT-SHA: prompt_sha={m.group(1)} is not the checked prompt ({pc['sha']}). A render of an unchecked prompt is not"
                " attached; render the row's params exactly")
    return None


def _hf_append(row, path=None):
    p = path or HF_LEDGER
    with open(p, "a", encoding="utf-8") as h:
        _fcntl.flock(h.fileno(), _fcntl.LOCK_EX)
        try:
            h.write(_json.dumps(row, ensure_ascii=False) + "\n")
            h.flush()
            os.fsync(h.fileno())
        finally:
            _fcntl.flock(h.fileno(), _fcntl.LOCK_UN)


def _hf_kind(reason, given=None):
    if given in HF_FAIL:
        return given
    s = str(reason or "").lower()
    if any(w in s for w in ("auth", "sign in", "signed out", "login", "unauthor", "401", "403", "token")):
        return "auth"
    if any(w in s for w in ("credit", "balance", "insufficient", "quota", "402", "payment")):
        return "low_credits"
    if any(w in s for w in ("nsfw", "moderation", "safety", "policy", "content filter")):
        return "nsfw"
    if any(w in s for w in ("timeout", "timed out", "time out", "too long")):
        return "timeout"
    return "other"


class GrokHub:
    def __init__(self, svc, db_path):
        self.svc, self.path = svc, str(db_path)
        self._cv = threading.Condition()
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS offers(job_id TEXT PRIMARY KEY, status TEXT, kind TEXT, message TEXT, prompt TEXT,
              info TEXT, offered_at REAL, claimed_at REAL, claim_token TEXT, bot TEXT, last_beat REAL, step TEXT,
              summary TEXT, fail_kind TEXT, fail_reason TEXT, seen_gates REAL DEFAULT 0, updated_at REAL);
            CREATE TABLE IF NOT EXISTS rpc(id INTEGER PRIMARY KEY, job_id TEXT, op TEXT, args TEXT, status TEXT,
              ok INTEGER, result TEXT, created_at REAL, done_at REAL);
            CREATE INDEX IF NOT EXISTS rpc_job ON rpc(job_id, status);
            """)

    @contextlib.contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def _row(self, job_id):
        with self._db() as db:
            r = db.execute("SELECT * FROM offers WHERE job_id=?", (job_id,)).fetchone()
        return dict(r) if r else None

    def _set(self, job_id, **f):
        f["updated_at"] = time.time()
        with self._db() as db:
            db.execute(f"UPDATE offers SET {', '.join(k + '=?' for k in f)} WHERE job_id=?", (*f.values(), job_id))
        with self._cv:
            self._cv.notify_all()

    def _event(self, job_id, kind, data):
        try:
            self.svc.broker.event(job_id, kind, data)
        except Exception:
            pass

    # ---- worker side (pc token; the job must be this PC's) --------------------------------------------
    def pc(self, method, parts, body, job):
        """parts after /bridge/api/pc/grok/. `job` is the broker row (already checked to be this PC's)."""
        job_id = job["job_id"]
        if method == "POST" and parts[:1] == ["offer"]:
            info = {k: body.get(k) for k in ("jobdir", "project", "instructions", "shared_read", "claim_timeout_s", "lease_s")}
            now = time.time()
            with self._db() as db:
                db.execute("INSERT INTO offers(job_id,status,kind,message,prompt,info,offered_at,updated_at) VALUES(?,?,?,?,?,?,?,?) "
                           "ON CONFLICT(job_id) DO UPDATE SET status='offered', kind=excluded.kind, message=excluded.message, "
                           "prompt=excluded.prompt, info=excluded.info, offered_at=excluded.offered_at, claimed_at=NULL, "
                           "claim_token=NULL, summary=NULL, fail_kind=NULL, fail_reason=NULL, updated_at=excluded.updated_at",
                           (job_id, "offered", body.get("kind") or "new", str(body.get("message") or "")[:8000],
                            str(body.get("prompt") or ""), json.dumps(info), now, now))
                db.execute("UPDATE rpc SET status='dropped' WHERE job_id=? AND status IN ('pending','running')", (job_id,))
            what = {"new": "offered to the Grok Producer", "resume": "offered to the Grok Producer (continue from ./output)",
                    "gates": "gate decision sent to the Grok Producer", "message": "message sent to the Grok Producer"}
            self._event(job_id, "progress", {"message": what.get(body.get("kind"), "offered to the Grok Producer")
                                             + "; waiting for bridge_grok_claim"})
            return 200, {"ok": True}
        if method == "GET" and parts[:1] == ["state"]:
            r = self._row(job_id) or {}
            return 200, {k: r.get(k) for k in ("status", "kind", "claimed_at", "last_beat", "step", "bot", "summary",
                                                "fail_kind", "fail_reason", "offered_at")}
        if method == "POST" and parts[:1] == ["status"]:
            st = body.get("status")
            if st not in ("offered", "withdrawn"):
                raise ValueError("status must be offered or withdrawn")
            fields = {"status": st}
            if st == "offered":
                fields.update(offered_at=time.time(), claimed_at=None, claim_token=None)
            self._set(job_id, **fields)
            self._event(job_id, "progress", {"message": f"Grok Producer claim: {st} ({str(body.get('note') or '')[:200]})"})
            return 200, {"ok": True}
        if method == "POST" and len(parts) == 3 and parts[0] == "rpc":
            action = parts[2]
            if action == "next":
                with self._db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    r = db.execute("SELECT * FROM rpc WHERE job_id=? AND status='pending' ORDER BY id LIMIT 1", (job_id,)).fetchone()
                    if not r:
                        db.execute("COMMIT")
                        return 200, None
                    db.execute("UPDATE rpc SET status='running' WHERE id=?", (r["id"],))
                    db.execute("COMMIT")
                return 200, {"id": r["id"], "op": r["op"], "args": json.loads(r["args"] or "{}")}
            if action == "done":
                with self._db() as db:
                    db.execute("UPDATE rpc SET status='done', ok=?, result=?, done_at=? WHERE id=? AND job_id=?",
                               (1 if body.get("ok") else 0, json.dumps(body.get("result"))[:4_000_000], time.time(),
                                int(body.get("id") or 0), job_id))
                    row = db.execute("SELECT op, args FROM rpc WHERE id=? AND job_id=?", (int(body.get("id") or 0), job_id)).fetchone()
                if row and row["op"] == "hf_attach" and body.get("ok"):  # v216b: ledger + board stage once the file is checked
                    try:
                        self._hf_finalize(job_id, int(body.get("id") or 0), json.loads(row["args"] or "{}"), body.get("result") or {})
                    except Exception as err:
                        self._event(job_id, "activity", {"message": f"Higgsfield attach bookkeeping failed: {str(err)[:300]}"})
                with self._cv:
                    self._cv.notify_all()
                return 200, {"ok": True}
        raise ValueError("unknown grok worker call")

    # ---- bot side (dot token, plus the claim_token from bridge_grok_claim) -----------------------------
    def queue(self):
        with self._db() as db:
            rows = [dict(r) for r in db.execute("SELECT job_id, kind, message, offered_at, info FROM offers WHERE status='offered' "
                                                "ORDER BY offered_at")]
        out = []
        for r in rows:
            job = self.svc.broker.job(r["job_id"]) or {}
            p = job.get("payload") or {}
            info = json.loads(r.get("info") or "{}")
            out.append({"job_id": r["job_id"], "kind": r["kind"], "workstream": p.get("workstream"), "cluster": p.get("cluster"),
                        "marketing_test": p.get("marketing_test"), "account": p.get("account"), "mode": p.get("mode"),
                        "message": (r.get("message") or "")[:2000] or None, "offered_at": r["offered_at"],
                        "claim_deadline": r["offered_at"] + float(info.get("claim_timeout_s") or 600)})
        return 200, {"jobs": out, "how": "Claim the oldest with bridge_grok_claim(job_id); follow skill reels-factory-worker."}

    def _live(self, job_id, body, statuses=("claimed",)):
        r = self._row(job_id)
        if not r:
            raise ValueError("this job was never offered to the Grok Producer")
        tok = str(body.get("claim_token") or "")
        if r["status"] not in statuses or not r.get("claim_token") or not secrets.compare_digest(r["claim_token"], tok):
            raise PermissionError(f"no live claim for this token (offer status: {r['status']}); call bridge_grok_queue / bridge_grok_claim")
        job = self.svc.broker.job(job_id)
        if not job or job["state"] not in ("claimed", "running", "waiting"):
            raise PermissionError(f"the job is {job['state'] if job else 'gone'}")
        return r, job

    def bot(self, method, job_id, action, body, query):
        b = self.svc.broker
        if job_id == "higgsfield" and action == "jobs":            # v216b bridge_higgsfield_jobs (read)
            return self.hf_jobs(body)
        if action == "hf_attach":                                    # v216b bridge_higgsfield_attach (claim checked inside)
            return self.hf_attach(job_id, body)
        if action == "claim":
            r = self._row(job_id)
            if not r or r["status"] != "offered":
                raise PermissionError(f"not claimable (status: {r['status'] if r else 'never offered'})")
            job = b.job(job_id)
            if not job or job["state"] not in ("claimed", "running", "waiting"):
                raise PermissionError("the job is not running on the worker")
            tok = "gk_" + secrets.token_urlsafe(24)
            now = time.time()
            with self._db() as db:
                cur = db.execute("UPDATE offers SET status='claimed', claim_token=?, claimed_at=?, last_beat=?, bot=?, "
                                 "seen_gates=?, updated_at=? WHERE job_id=? AND status='offered'",
                                 (tok, now, now, str(body.get("bot") or "grok-producer")[:60], now if r["kind"] == "new" else (r.get("seen_gates") or 0), now, job_id))
                if cur.rowcount != 1:
                    raise PermissionError("someone else claimed it first")
            self._event(job_id, "claimed", {"by": "Grok Producer", "pc": "vps-worker", "executor": "grok",
                                            "message": f"Grok Producer claimed the job ({r['kind']})"})
            p = job["payload"]
            info = json.loads(r.get("info") or "{}")
            # the gateway redacts output fields named *_token, so the claim comes back as "claim" (pass it as claim_token)
            return 200, {"job_id": job_id, "claim": tok, "how": "pass `claim` as claim_token to every bridge_grok_* call",
                         "kind": r["kind"], "message": r.get("message") or None,
                         "prompt": r["prompt"], "plan": p.get("plan"), "deliverables": p.get("deliverables"),
                         "reel_cards": p.get("reel_cards"), "mode": b.mode(job_id), "workstream": p.get("workstream"),
                         "cluster": p.get("cluster"), "marketing_test": p.get("marketing_test"), "account": p.get("account"),
                         "model_id": p.get("model_id"),   # model-iso-1117: whose job this is
                         "max_spend_usd": (p.get("permissions") or {}).get("max_spend_usd"), "budget_key": job_id,
                         "app_mcp_tools": (p.get("permissions") or {}).get("app_mcp_tools"),
                         "kling_mcp_tools": (p.get("permissions") or {}).get("kling_mcp_tools"),
                         "instructions": info.get("instructions"), "project": info.get("project"), "jobdir": info.get("jobdir"),
                         "shared_read": info.get("shared_read"), "lease_s": info.get("lease_s") or 900,
                         "skill": "reels-factory-worker (holefm_skill_read)", "gates": self.svc.gate_view(job_id)}
        if action == "step_status":
            self._live(job_id, body)
            return self._wait_rpc(job_id, int(body.get("step_id") or 0))
        r, job = self._live(job_id, body)
        now = time.time()
        if action == "heartbeat":
            self._set(job_id, last_beat=now, step=str(body.get("step") or "")[:120])
            note = str(body.get("note") or "").strip()
            self._event(job_id, "activity", {"message": f"Grok Producer: {body.get('step') or 'heartbeat'}" + (f" — {note[:300]}" if note else "")})
            cancel = bool(job.get("cancel_requested"))
            gates = b.gates(job_id)
            redo = [g for g in gates if g.get("decision") == "redo" and float(g.get("ts") or 0) > float(r.get("seen_gates") or 0)]
            if gates:
                self._set(job_id, seen_gates=max(float(g.get("ts") or 0) for g in gates))
            return 200, {"ok": True, "cancel": cancel, "redo": redo, "lease_s": 900,
                         "next": "stop and call bridge_grok_fail(kind=error, reason=cancelled)" if cancel else
                                 ("redo these gates next (stop spending on later steps of those Reels)" if redo else "carry on")}
        if action == "ec":
            self._set(job_id, last_beat=now)
            b.event(job_id, "ec", self.svc.clean_ec(body.get("report") or body))
            return 200, {"ok": True}
        if action in ("stage", "stages"):
            items = [body.get("report") or body] if action == "stage" else (body.get("items") or [])
            out = []
            for item in items[:40]:
                try:
                    item = {k: v for k, v in (item or {}).items() if k != "claim_token"}
                    v = item.get("variables") if isinstance(item.get("variables"), dict) else {}
                    if item.get("stage") == "first_frame" and item.get("status") in ("accepted", "done") and not _image_job(job) and (
                            str(v.get("expression", "")).strip().lower() != "neutral"
                            or str(v.get("face_lighting", "")).strip().lower() != "matches_scene"):
                        raise ValueError(FIRST_FRAME_CHECK)
                    b.event(job_id, "stage", self.svc.clean_stage(item))
                    out.append({"ok": True, "stage": item.get("stage"), "ec_id": item.get("ec_id")})
                except Exception as err:
                    if action == "stage":
                        raise
                    out.append({"ok": False, "error": str(err)[:400], "stage": (item or {}).get("stage"), "ec_id": (item or {}).get("ec_id")})
            self._set(job_id, last_beat=now)
            return 200, (out[0] if action == "stage" else {"results": out})
        if action == "gates":
            self._set(job_id, last_beat=now)
            return 200, self.svc.gate_view(job_id)
        if action == "pause":
            if b.mode(job_id) != "approval":
                return 409, {"error": "this job is in autonomous mode; do not pause, keep working"}
            b.pause(job_id, str(body.get("summary") or ""))
            self._set(job_id, status="paused", summary=str(body.get("summary") or "")[:2000])
            return 200, {"ok": True, "next": "stop now; a gate decision offers the job to you again (bridge_grok_queue)"}
        if action == "complete":
            self._set(job_id, status="completed", summary=str(body.get("summary") or "")[:2000], last_beat=now)
            self._event(job_id, "progress", {"message": "Grok Producer: complete — the worker now checks the deliverables"})
            return 200, {"ok": True, "next": "the worker checks every deliverable in ./output and closes the job; watch bridge_job_status"}
        if action == "fail":
            kind = body.get("kind") if body.get("kind") in ("blocked", "unavailable", "error") else "error"
            self._set(job_id, status="failed", fail_kind=kind, fail_reason=str(body.get("reason") or "")[:4000], last_beat=now)
            self._event(job_id, "progress", {"message": f"Grok Producer: fail ({kind}) {str(body.get('reason') or '')[:200]}"})
            return 200, {"ok": True}
        if action in OPS:
            args = {k: v for k, v in body.items() if k != "claim_token"}
            if action == "kling":
                refused = hf_kling_gate(args)                       # v216b: Reel videos go to Higgsfield, no Kling fallback
                if refused:
                    self._event(job_id, "activity", {"message": "Grok Producer: Kling video call refused (v216b: videos on Higgsfield)"})
                    return 409, {"error": refused}
                refused = usr_frame_gate(args)
                if refused:
                    self._event(job_id, "activity", {"message": "Grok Producer: Kling video call held by the USR first-frame gate"
                                                                + (f" ({args.get('ec_id')})" if args.get("ec_id") else "")})
                    return 409, {"error": refused}
            if action == "run_step" and not isinstance(args.get("args"), (dict, type(None))):
                raise ValueError("args must be an object")
            self._set(job_id, last_beat=now)
            with self._db() as db:
                cur = db.execute("INSERT INTO rpc(job_id, op, args, status, created_at) VALUES(?,?,?,?,?)",
                                 (job_id, action, json.dumps(args)[:2_000_000], "pending", now))
                rid = cur.lastrowid
            return self._wait_rpc(job_id, rid)
        raise ValueError(f"unknown grok action {action!r}")


    # ---- v216b Higgsfield video step (bridge_higgsfield_jobs / bridge_higgsfield_attach) ----------------------
    def hf_jobs(self, q):
        snap = hf_snapshot()
        if snap is None:
            return 200, {"enabled": False, "jobs": [], "note": "no Higgsfield prep snapshot yet (core/higgsfield_step.py runner)"}
        led = hf_ledger()
        last = {}
        for e in led:
            last[e.get("key") or f"{e.get('job_id')}|{e.get('ec_id')}"] = e
        now = time.time()
        jid, ec = str((q or {}).get("job_id") or ""), str((q or {}).get("ec_id") or "")
        recent = str((q or {}).get("include_recent") or "1").lower() not in ("0", "false", "no")
        out = []
        for key, r in (snap.get("records") or {}).items():
            if (jid and r.get("job_id") != jid) or (ec and r.get("ec_id") != ec):
                continue
            e = last.get(key)
            st = r.get("status")
            if e and (e.get("at") or "") >= (r.get("prepared_at") or ""):
                st = "attached" if e.get("kind") == "attached" else "higgsfield_failed"
            if not str(st).startswith("awaiting") and not recent and not (jid or ec):
                continue
            try:
                age = round((now - _dt.fromisoformat(str(r.get("created_at") or r.get("prepared_at")).replace("Z", "+00:00")).timestamp()) / 60)
            except ValueError:
                age = None
            row = {"job_id": r.get("job_id"), "ec_id": r.get("ec_id"), "rv_id": r.get("rv_id"), "account": r.get("account"),
                   "test_id": r.get("test_id"), "status": st, "message": r.get("message"), "age_min": age,
                   "model": r.get("model"), "model_rule": r.get("model_rule"), "mode": r.get("mode"),
                   "duration": r.get("duration"), "source_duration_s": (r.get("source") or {}).get("duration_s"),
                   "resolution": r.get("resolution"), "expected_credits": r.get("expected_credits"),
                   "credit_floor": r.get("credit_floor"), "step": r.get("step") or "video", "test_label": r.get("test_label")}
            for k in ("audit_id", "attempt", "pick_no", "variant_id", "outfit_tag", "flags", "backup_model", "model_note",
                      "image_n", "kind", "purpose", "cta_box", "max_tries", "edit", "wavespeed_model", "provider_order", "fallback",
                      "watch", "write", "worker_check"):   # workerprompt-1202: what the Reel Worker watches, writes and why it waits
                if r.get(k) is not None:
                    row[k] = r.get(k)
            if st == "awaiting_higgsfield_generation" or (r.get("step") == "story_image" and st == "attached"):   # v229: QA redo
                row.update(links=r.get("links"), links_expire_at=r.get("links_expire_at"), params=r.get("params"),
                           suggested_prompt=r.get("suggested_prompt"), identity_in_job_input=r.get("identity_in_job_input"),
                           how=r.get("how"))
                for k in ("refs", "prompt", "must_keep", "media", "prompt_check"):   # workerprompt-1202: + the sha the attach must name
                    if r.get(k) is not None:
                        row[k] = r.get(k)
            if e:
                row["last_result"] = {k: e.get(k) for k in ("kind", "at", "higgsfield_job_id", "model", "credits_used",
                                                            "failure_kind", "reason", "by")}
                if e.get("output"):
                    row["last_result"]["output"] = {k: e["output"].get(k) for k in ("path", "url", "duration", "width", "height")}
            out.append(row)
        order = {"awaiting_higgsfield_generation": 0, "awaiting_brief": 1, "awaiting_ref": 1, "awaiting_source": 2}
        out.sort(key=lambda x: (order.get(x["status"], 3), -(x["age_min"] or 0)))
        return 200, {"enabled": bool(snap.get("enabled")), "snapshot_at": snap.get("updated_at"), "config": snap.get("config"),
                     "jobs": out[:60], "credits": hf_totals(led), "owner_words": snap.get("owner_words"),
                     "how": "For each awaiting_higgsfield_generation row: media_import_url on links.ref_pic (image) and"
                            " links.source_clip (video), generate_video(params with those media ids, get_cost=true first),"
                            " job_status until done, then bridge_higgsfield_attach. Analyst stays the only scorer. v220: step=first_frame"
                            " rows (swap first frame, generate_image) and step=variant rows (Genjutsu Lite outfit swap) work the same"
                            " way: import every ready row's links, then one generate_*_batch call, no serial waits; attach with"
                            " step (+ variant_id). v229: step=story_image rows (Image Producer, Story image jobs) the same way; Higgsfield"
                " is first everywhere, WaveSpeed only the recorded fallback (each row's fallback field)."}

    def hf_attach(self, job_id, body):
        a = {k: v for k, v in (body or {}).items() if k != "claim_token"}
        ec, hid = str(a.get("ec_id") or "").strip(), str(a.get("higgsfield_job_id") or "").strip()
        dry = a.get("dry_run") is True or str(a.get("dry_run")).lower() == "true"
        if not HF_EC.match(ec) or not HF_ID.match(hid):
            return 400, {"error": "ec_id and higgsfield_job_id (4-120 letters, digits, _ . : -) are required"}
        step = str(a.get("step") or "video")
        if step not in HF_STEPS:
            return 400, {"error": "step must be video, first_frame, variant or story_image"}
        vid = str(a.get("variant_id") or "").strip()
        if step == "variant" and not _re.match(r"^VAR-[0-9a-f]{6,16}$", vid):
            return 400, {"error": "step=variant needs variant_id (VAR-..., from bridge_higgsfield_jobs)"}
        key = f"{job_id}|{ec}" + {"video": "", "first_frame": "|ff", "variant": f"|var:{vid}", "story_image": "|story"}[step]
        done = [x for x in hf_ledger() if x.get("higgsfield_job_id") == hid]   # v220: a replay works after the row closed
        if done and (done[-1].get("key") or f"{done[-1].get('job_id')}|{done[-1].get('ec_id')}") == key:
            return 200, {"ok": True, "idempotent": True, "ledger": done[-1], "next": "already recorded; nothing changed"}
        snap = hf_snapshot() or {}
        rec = (snap.get("records") or {}).get(key)
        try:   # model-iso-1117: a job only takes rows made for its own model
            from . import model_iso as _MI
            _jm = ((self.svc.broker.job(job_id) or {}).get("payload") or {}).get("model_id")
            _pb = _MI.attach_problem(_jm, (rec or {}).get("for_model"))
            _go = _MI.flag("hf_attach", _pb, job_id=job_id, ec_id=ec)
        except Exception:  # noqa: BLE001
            _go, _pb = True, None
        if not _go:
            return 409, {"error": _pb}
        if not rec:
            return 404, {"error": f"no Higgsfield {step} step for {job_id} / {ec}; bridge_higgsfield_jobs lists the prepared rows"}
        led = hf_ledger()
        prior = [x for x in led if x.get("higgsfield_job_id") == hid]
        if prior:
            p = prior[-1]
            if (p.get("job_id"), p.get("ec_id"), p.get("key") or f"{p.get('job_id')}|{p.get('ec_id')}") != (job_id, ec, key):
                return 409, {"error": f"higgsfield_job_id {hid} is already recorded for {p.get('job_id')} / {p.get('ec_id')}"}
            return 200, {"ok": True, "idempotent": True, "ledger": p, "credits": hf_totals(led),
                         "next": "already recorded; nothing changed"}
        failed = a.get("failed") is True or str(a.get("failed")).lower() == "true"
        try:
            credits = float(a.get("credits_used") or 0)
        except (TypeError, ValueError):
            return 400, {"error": "credits_used must be a number (the credits Higgsfield charged; 0 if none)"}
        if not 0 <= credits <= 10000:
            return 400, {"error": "credits_used must be 0-10000"}
        model = str(a.get("model") or rec.get("model") or "")
        allowed = {"video": HF_MODELS, "first_frame": tuple((snap.get("config") or {}).get("image_models") or ()),
                   "story_image": tuple((snap.get("config") or {}).get("image_models") or ()),
                   "variant": tuple((snap.get("config") or {}).get("variant_models") or ())}[step]
        if model not in allowed:
            return 400, {"error": f"model for step={step} must be one of " + ", ".join(allowed)
                         + ("" if step == "video" else " (the Higgsfield id differs? tell COS: the server config holds the ids)")}
        _lock = rec.get("engine_lock") if step == "video" and not failed else None
        if isinstance(_lock, dict) and _lock.get("model"):   # ap1128 E, R-ENGINE-WAN: the server chose this Reel's engine
            _ok = list(_lock.get("allowed") or [_lock["model"]])
            if not str(a.get("model") or "").strip():
                return 400, {"error": f"R-ENGINE-WAN: say which model you rendered this Reel on (model={_lock['model']}, the row's model)",
                             "rule": "R-ENGINE-WAN", "chosen": _lock["model"]}
            if model not in _ok:
                return 409, {"error": f"R-ENGINE-WAN: this Reel was rendered on {model}, but the server chose {_lock['model']} for it. It is"
                             f" not attached. Render on the row's model. Never switch engine. Render it again on {_lock['model']};"
                             " another engine needs a person's OK for this Reel first (Vincent or Elle).",
                             "rule": "R-ENGINE-WAN", "chosen": _lock["model"], "rendered": model, "allowed": _ok}
        base = {"job_id": job_id, "ec_id": ec, "rv_id": rec.get("rv_id"), "account": rec.get("account"),
                "test_id": rec.get("test_id"), "higgsfield_job_id": hid, "model": model, "credits_used": credits,
                "planned": {k: rec.get(k) for k in ("model", "duration", "resolution", "expected_credits")},
                "note": str(a.get("note") or "")[:400], "step": step, "key": key, "test_label": rec.get("test_label")}
        for k in ("audit_id", "attempt", "pick_no", "variant_id", "outfit_id"):
            if rec.get(k) is not None:
                base[k] = rec.get(k)
        if failed:
            reason = str(a.get("reason") or "").strip()
            if not reason:
                return 400, {"error": "failed=true needs reason (what Higgsfield said)"}
            kind = _hf_kind(reason, a.get("failure_kind"))
            if dry:
                return 200, {"dry_run": True, "would": f"mark {job_id} / {ec} higgsfield_failed ({kind})", "claim": self._hf_claim_ok(job_id, body)}
            r, job = self._live(job_id, body)
            row = {"at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()), "kind": "failed", **base, "failure_kind": kind,
                   "reason": reason[:1000], "by": r.get("bot") or "grok-producer"}
            _hf_append(row)
            if step == "story_image":   # v229: the Image Producer makes this image on WaveSpeed next (recorded, never silent)
                self._event(job_id, "activity", {"message": f"Higgsfield Story image {ec} failed ({kind}): {reason[:200]} -> WaveSpeed"
                            f" -> no WaveSpeed fallback (retired)" if kind != "nsfw" else
                            f"Higgsfield Story image {ec} refused (nsfw): {reason[:200]} -> no fallback, qa fail"})
            elif step != "video":   # v220: an image / variant failure: the server moves the swap on (retry / next pick) or stops the variant
                self._event(job_id, "activity", {"message": f"Higgsfield {step} failed for {ec} ({kind}): {reason[:200]}"
                            + ""})
            else:
              self._event(job_id, "stage", self.svc.clean_stage({
                "ec_id": ec, "rv_id": rec.get("rv_id") or "", "stage": "video_master", "status": "failed",
                "engine": "higgsfield:" + model, "error_kind": "provider_flag" if kind == "nsfw" else "provider_error",
                "error": f"Higgsfield {kind}: {reason[:240]}", "exhausted": True,
                "variables": {"provider": "higgsfield", "higgsfield_job_id": hid, "failure_kind": kind, "higgsfield_credits": credits}}))
            if kind in ("auth", "low_credits"):
                self._event(job_id, "needs_person", {"message": ("Higgsfield sign-in / auth problem on Vincent's account (Grok "
                            "Producer connector): " if kind == "auth" else "Higgsfield credits / usage limit reached on Vincent's "
                            "account: ") + reason[:300] + (f" ({ec}; no retry, no Kling fallback)" if step == "video" else
                            f" ({ec}; WaveSpeed fallback used for this image, v229)")})
            self._set(job_id, last_beat=time.time())
            nxt = {"video": "stop this Reel's video step (no retry, no Kling fallback); COS/Vincent decide. ",
                   "first_frame": "WaveSpeed is retired: no fallback; the server counts a failed try (retry / next pick). ",
                   "story_image": "WaveSpeed is retired: no fallback; record qa fail for this image. ",
                   "variant": "the variant stops; COS/Vincent decide. "}[step]
            return 200, {"ok": True, "status": "higgsfield_failed", "failure_kind": kind, "ledger": row, "credits": hf_totals(led + [row]),
                         "fallback": None,   # [Coder 2026-11-03] WaveSpeed retired
                         "next": nxt + ("The alert went to the system health check." if kind in ("auth", "low_credits") else "")}
        url, fil = str(a.get("output_url") or "").strip(), str(a.get("output_file") or "").strip()
        if step in ("first_frame", "story_image"):   # v220 swap first frame image; v229 Story image (no gate check here)
            if bool(url) == bool(fil):
                return 400, {"error": "give exactly one of output_url (https) or output_file (a file in this job's folder)"}
            if url and not url.startswith("https://"):
                return 400, {"error": "output_url must be https"}
            if step == "story_image":   # v229: a QA redo attaches again (new higgsfield_job_id), max HF_STORY_TRIES
                n_try = sum(1 for x in led if x.get("key") == key and x.get("kind") in ("attached", "failed"))
                if rec.get("status") not in ("awaiting_higgsfield_generation", "attached") or n_try >= int(rec.get("max_tries") or HF_STORY_TRIES):
                    return 409, {"error": f"{ec} Story image is {rec.get('status')}: {rec.get('message')}"}
            elif rec.get("status") != "awaiting_higgsfield_generation":
                return 409, {"error": f"{ec} first frame is {rec.get('status')}: {rec.get('message')}"}
            if step == "first_frame":   # workerprompt-1202: the checked prompt is the rendered prompt
                _bad = _prompt_sha_problem(rec, a.get("note"))
                if _bad:
                    return 409, {"error": _bad, "rule": "R-PROMPT-SHA"}
                if (rec.get("prompt_check") or {}).get("sha"):
                    base["prompt_sha"] = rec["prompt_check"]["sha"]
            ext = next((x for x in HF_IMG_EXT if (url.split("?")[0] or fil).lower().endswith(x)), ".png")
            safe = _re.sub(r"[^A-Za-z0-9_.-]", "_", ec)[:80]
            args = {"url": url or None, "file": fil or None, "media": "image", "aspect": "9:16",
                    "dest": f"output/{safe}-" + ("higgsfield" if step == "story_image" else "firstframe")
                            + f"-a{rec.get('attempt')}-{_re.sub(r'[^A-Za-z0-9]', '', hid)[-10:]}{ext}",
                    "meta": {**base, "resolution": str(a.get("resolution") or rec.get("resolution") or "")[:10], "media": "image"}}
            if dry:
                return 200, {"dry_run": True, "would": f"worker op hf_attach (image, 9:16) -> {args['dest']}; ledger line; the server"
                             f" adds it to audit {rec.get('audit_id')} for the Analyst's score", "args": {k: v for k, v in args.items() if k != "meta"},
                             "ledger_preview": args["meta"], "claim": self._hf_claim_ok(job_id, body)}
            r, job = self._live(job_id, body)
            args["meta"]["by"] = r.get("bot") or "grok-producer"
            now = time.time()
            self._set(job_id, last_beat=now)
            with self._db() as db:
                cur = db.execute("INSERT INTO rpc(job_id, op, args, status, created_at) VALUES(?,?,?,?,?)",
                                 (job_id, "hf_attach", json.dumps(args)[:200_000], "pending", now))
                rid = cur.lastrowid
            self._event(job_id, "activity", {"message": (f"Image Producer: Higgsfield Story image {ec} -> checking + saving (step {rid})"
                                                         if step == "story_image" else
                                                         f"Grok Producer: Higgsfield first frame for {ec} -> checking + saving (step {rid})")})
            return self._wait_rpc(job_id, rid)
        if bool(url) == bool(fil):
            return 400, {"error": "give exactly one of output_url (https) or output_file (a file in this job's folder)"}
        if url and not url.startswith("https://"):
            return 400, {"error": "output_url must be https"}
        res = str(a.get("resolution") or rec.get("resolution") or "")
        if res not in HF_RES:
            return 400, {"error": "resolution must be 480p, 720p or 1080p"}
        try:
            dur = float(a.get("duration") or rec.get("duration") or 0)
        except (TypeError, ValueError):
            return 400, {"error": "duration must be a number of seconds"}
        if rec.get("status") not in ("awaiting_higgsfield_generation",) and not any(
                x.get("kind") == "attached" and x.get("job_id") == job_id and x.get("ec_id") == ec for x in led):
            return 409, {"error": f"{ec} is {rec.get('status')}: {rec.get('message')}"}
        if step == "video":   # R-SOURCE-VIDEO (Vincent 2026-11-07 ~22:55 ICT: "it need to include the source video")
            # H11-fix (making2-1202): the attach body's own source_video field first; the note text is the fallback for one release
            sv_field = str(a.get("source_video") or "").strip()
            m_sv = (_re.fullmatch(r"([A-Za-z0-9_.:-]{6,120})", sv_field) if sv_field
                    else _re.search(r"source_video=([A-Za-z0-9_.:-]{6,120})", str(a.get("note") or "")))
            if not m_sv:
                return 400, {"error": "R-SOURCE-VIDEO (Vincent 2026-11-07: \"it need to include the source video\"): every Reel "
                             "video is generated WITH the source Reel video (links.source_clip -> media_import_url type video) as "
                             "video_references, or as the motion video of a motion-control model. Put its Higgsfield media id in the "
                             "source_video field (or, for one more release, in note as source_video=<media_id>). A render without the source video is never attached: render it "
                             "again with the source video (a look leak is fixed with motion control, a fresh first frame or the "
                             "role sentence 'the reference video gives only motion, timing and camera'), never without it."}
            base["source_video"] = True
            base["source_video_media_id"] = m_sv.group(1)
            base["source_video_from"] = "field" if sv_field else "note"   # H11-fix: drop the note fallback once no row says note
            pc = rec.get("prompt_check") or {}   # R-REF-LEGEND / R-RENDER-CAP (Vincent 2026-11-07 ~23:00-23:15 ICT)
            if not pc.get("ok") or rec.get("gates") != "gates-20261107":
                return 409, {"error": "R-REF-LEGEND: this Reel has not passed the server's pre-payment checks (numbered reference "
                             "legend with SCARLETT IDENTITY in Brand Core words, first frame 75+ with a passed USR audit, paid-render "
                             "cap); bridge_higgsfield_jobs shows what is missing. Nothing is attached"}
            m_im = _re.search(r"\bimages=(\d{1,2})\b", str(a.get("note") or ""))
            if not m_im or int(m_im.group(1)) != int(pc.get("images") or 0):
                return 400, {"error": f"R-REF-LEGEND: note must carry images=<number of image references you uploaded>; the legend "
                             f"has {pc.get('images')} (Image 1..{pc.get('images')}) and the two must match"}
            if int(rec.get("paid_renders") or 0) >= int(rec.get("render_cap") or 2):
                return 409, {"error": "R-RENDER-CAP: this Reel already used its paid renders; Vincent decides on the card "
                             "(remake once more / skip the source / park; default park)"}
            _bad = _prompt_sha_problem(rec, a.get("note"))   # workerprompt-1202: the checked prompt is the rendered prompt
            if _bad:
                return 409, {"error": _bad, "rule": "R-PROMPT-SHA"}
            base["prompt_sha"], base["images"] = pc.get("sha"), int(m_im.group(1))
        elif step == "variant":
            base["source_video"] = True   # a variant edits the winning Reel's own video
        g = None
        try:
            with open(USR_GATE, encoding="utf-8") as h:
                g = _json.load(h)
        except Exception:
            pass
        if g and g.get("enabled") and step == "video":
            ust = ((g.get("ecs") or {}).get(ec) or {}).get("status")
            if ust not in ("pass", "flagged", "skipped"):
                return 409, {"error": f"USR first-frame gate: {ec}'s audit is {ust or 'missing'}; the video waits for pass/flagged"}
        src = (rec.get("source") or {}).get("duration_s") or rec.get("duration")
        cfg = snap.get("config") or {}
        safe = _re.sub(r"[^A-Za-z0-9_.-]", "_", ec)[:80]
        args = {"url": url or None, "file": fil or None,
                "dest": f"output/{safe}-higgsfield-{model}" + (f"-{vid}" if step == "variant" else "") + f"-{_re.sub(r'[^A-Za-z0-9]', '', hid)[-10:]}.mp4",
                "source_duration": src, "tol_s": float(cfg.get("duration_tol_s") or 1.0), "aspect": cfg.get("aspect_ratio") or "9:16",
                "meta": {**base, "resolution": res, "duration": dur}}
        if dry:
            return 200, {"dry_run": True, "would": "worker op hf_attach (download/copy, ffprobe: mp4, duration within "
                         f"{args['tol_s']} s of {src} s, {args['aspect']}) -> {args['dest']}; ledger line; board stage video_master done",
                         "args": {k: v for k, v in args.items() if k != "meta"}, "ledger_preview": args["meta"],
                         "credits_so_far": hf_totals(led), "claim": self._hf_claim_ok(job_id, body)}
        r, job = self._live(job_id, body)
        args["meta"]["by"] = r.get("bot") or "grok-producer"
        now = time.time()
        self._set(job_id, last_beat=now)
        with self._db() as db:
            cur = db.execute("INSERT INTO rpc(job_id, op, args, status, created_at) VALUES(?,?,?,?,?)",
                             (job_id, "hf_attach", json.dumps(args)[:200_000], "pending", now))
            rid = cur.lastrowid
        self._event(job_id, "activity", {"message": f"Grok Producer: Higgsfield {model} video for {ec} -> checking + saving (step {rid})"})
        return self._wait_rpc(job_id, rid)

    def _hf_claim_ok(self, job_id, body):
        try:
            self._live(job_id, body)
            return "live claim: ok"
        except Exception as err:
            return f"no live claim ({str(err)[:160]}): the real call needs it"

    def _hf_finalize(self, job_id, rid, args, result):
        meta = dict(args.get("meta") or {})
        hid = meta.get("higgsfield_job_id")
        if not hid or any(x.get("higgsfield_job_id") == hid and x.get("kind") == "attached" for x in hf_ledger()):
            return
        row = {"at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()), "kind": "attached", **meta, "step_id": rid,
               "output": {k: result.get(k) for k in ("path", "url", "sha256", "bytes", "duration", "width", "height", "codec")}}
        _hf_append(row)
        if meta.get("step") == "story_image":   # v229: the Image Producer QAs it and copies it to output/image_NN.jpg
            self._event(job_id, "activity", {"message": f"Higgsfield Story image {meta.get('ec_id')} saved ({result.get('path')}): QA it,"
                                                        " then jpeg_copy to output/image_NN.jpg (provider higgsfield in manifest.json)"})
            return
        if meta.get("step") in ("first_frame", "variant"):   # v220: no video_master stage; the server takes it from the ledger
            self._event(job_id, "activity", {"message": (f"Higgsfield first frame for {meta.get('ec_id')} saved: the Analyst scores it"
                                                         " (75 + must-keep objects)") if meta.get("step") == "first_frame" else
                                             f"Higgsfield outfit variant {meta.get('variant_id')} for {meta.get('ec_id')} saved: QA it"})
            return
        self._event(job_id, "stage", self.svc.clean_stage({
            "ec_id": meta.get("ec_id"), "rv_id": meta.get("rv_id") or "", "stage": "video_master", "status": "done",
            "url": result.get("url") or "", "engine": "higgsfield:" + str(meta.get("model")), "title": "Higgsfield video",
            "variables": {"provider": "higgsfield", "model": meta.get("model"), "resolution": meta.get("resolution"),
                          "duration_s": result.get("duration"), "higgsfield_job_id": hid,
                          "higgsfield_credits": meta.get("credits_used"), "path": result.get("path")}}))

    def _wait_rpc(self, job_id, rid):
        end = time.time() + WAIT_S
        while True:
            with self._db() as db:
                r = db.execute("SELECT * FROM rpc WHERE id=? AND job_id=?", (rid, job_id)).fetchone()
            if not r:
                raise ValueError("unknown step_id")
            if r["status"] == "done":
                res = json.loads(r["result"] or "null")
                out = {"step_id": rid, "done": True, "ok": bool(r["ok"]), "result": res}
                if r["op"] == "hf_attach":                           # v216b: the ledger line + credits so far
                    led = hf_ledger()
                    out["ledger"] = next((x for x in reversed(led) if x.get("step_id") == rid and x.get("job_id") == job_id), None)
                    out["credits"] = hf_totals(led)
                    st_ = (json.loads(r["args"] or "{}").get("meta") or {}).get("step") or "video"
                    out["next"] = ("saved: the server adds it to the USR audit within ~1 min; the Analyst scores it; poll"
                                   " marketing_usr_frame_status(ec_id)" if st_ == "first_frame" else
                                   "saved: QA the variant (bridge_grok_view_image at a few seconds) and report it as a new RV" if st_ == "variant" else
                                   "attached: QA the video (bridge_grok_view_image at a few seconds), report video_master"
                                   " accepted/rejected, then the gates as after a Kling video") if r["ok"] else \
                                  "the file did not pass the checks (see result.error); fix the URL/file and attach again (same higgsfield_job_id)"
                return 200, out
            if r["status"] == "dropped":
                return 200, {"step_id": rid, "done": True, "ok": False, "result": {"error": "dropped: the job was re-offered"}}
            left = end - time.time()
            if left <= 0:
                return 200, {"step_id": rid, "done": False, "status": r["status"],
                             "next": "still running: call bridge_grok_step_status(step_id) (it waits up to 8 s)"}
            with self._cv:
                self._cv.wait(min(left, 1.0))
