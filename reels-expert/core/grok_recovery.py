"""v249 (task_v249, COS 12:40 ICT Oct 30; Vincent 00:39 CDT: "Make sure this didnt happen again"): never lose a Production day
to unclaimed Grok jobs or a low WaveSpeed balance.

Incident Oct 30: job-20261030-camp0015-b5 / -camp0016-ec04 were claimed, the Producer's run ended without a heartbeat, the lease
expired and the job was re-offered. The re-offer kept offers.bot = "grok-producer" from the lost claim, and det_grok_job_offered only
woke the Producer for bot None / "producer", so nobody was woken; 10 min later the worker withdrew them ("not claimed in time") and,
with fallback [], they ended blocked. b6 was woken once and acked "skipped". The Oct 29 jobs that fell back to Claude stopped at the
WaveSpeed video master (balance under the US$2.10-2.50 wan quote).

What this module does (root timer reels-grok-recovery.timer, every 2 min; no LLM, no spend, read-only on billing):
- funds: reads the WaveSpeed balance (core/cost.balance, pinned, called only) at most every 10 min and writes
  /var/lib/hfm-funds/wavespeed.json (0644). The worker (bridge/grok_executor.py, user reels) reads it before it lets the Claude
  fallback take a grok job: balance under the job's quote -> the job stays offered to grok (Higgsfield path) instead.
- scan: every grok bridge job of the last 36 h with its offer phase from the worker's "Grok Producer claim:" notes (re-offer N/3,
  held for grok: <why>, not claimed after ...) -> state/grok_recovery.json + /var/lib/hfm-funds/attention.json (the bridge
  dot_live needs_attention lines read it).
- wakes: the Producer wake per offer / re-offer is det_grok_job_offered (wake_events, label + key from offer_info here); the Chief of
  Staff gets grok_unclaimed (held after 3 re-offers, or blocked agent_unavailable and not re-queued) and wavespeed_low (a job held for
  funds, or the pre-batch check short) via chief_candidates(), called from wake_dispatch.chief_candidates.
- delivery log: every Producer wake for a grok offer (woken at, HTTP code, run id, ack) is appended once to logs/grok_offer_wakes.jsonl.
- funds check (reels-grok-funds.timer 06:30 ICT daily + Mon/Thu 07:02 ICT batch start): balance vs today's planned jobs x job quote;
  short -> ONE CEO decision Problem per day "Top up WaveSpeed - $X needed" (v230 problems -> the daily decision card) + COS wake.
  Never pays, never changes caps, rule values or signing rules.

    python -m core.grok_recovery tick            # timer
    python -m core.grok_recovery funds-check [--trigger daily|batch] [--dry]
    python -m core.grok_recovery show
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
for _p in (str(HERE), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

QUEUE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
GROK_DB = Path("/var/lib/dot-bridge/grok.sqlite")
FUNDS_DIR = Path("/var/lib/hfm-funds")
FUNDS_FILE = FUNDS_DIR / "wavespeed.json"
ATTENTION_FILE = FUNDS_DIR / "attention.json"
OFFER_CFG = Path("/home/reels/Documents/dot-claude-bridge/config/grok_offer.json")
STORE = STATE / "grok_recovery.json"
WAKE_LOG = ROOT / "logs" / "grok_offer_wakes.jsonl"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
SCHEMA = "grok-recovery.v249"
CLAIM_NOTE = "Grok Producer claim: "
# the worker reads the same file (config only, task_v249 item 3); these are the defaults when the file is missing
DEFAULTS = {"claim_timeout_s": 1800, "reoffers": 3, "reoffer_s": 600, "hold_reoffer_s": 1800, "hold_max_s": 21600,
            "funds_stale_s": 2400, "funds_refresh_s": 540, "upscale_min_balance_usd": 0.25, "max_video_quote_usd": 2.50, "upscale_usd": 0.01, "image_usd": 0.10,
            "rvs_default": 1,
            "reopen_on": 1, "reopen_per_tick": 2,       # reopen-1110: switch + cap per tick (TARGET)
            "reopen_pack_on": 0}                        # ap1129 FAC: re-open a source-pack wait once the pack exists (off: a re-open leads to a paid render)
SCAN_H = 36
BLOCKED_WINDOW_H = 24
WORK_DIR = Path("/home/reels/.dot-bridge/work")     # stuckfix-1110: job folders (read-only here)


# reopen-1110 (Vincent 2026-11-10 "Yes"): a job that was closed as dropped / not claimed while a PAID video or first frame still
# sits in its folder goes back to the queue ONE time under the SAME job id (frame audits + the owner gate are keyed to
# ec_id + job_id, so a new copy cannot use that work). Nothing is skipped: the worker re-checks the task and the pinned
# instructions, the Producer has to claim it, and QA / Review / the remake Approve run as always.
REOPEN_NOTE = "re-opened once by the server"
REOPEN_TEXTS = ("Not claimed by the Grok Producer", "Dropped mid-job")
REOPEN_LOG = ROOT / "logs" / "grok_reopen.jsonl"
# the write runs as the queue file's owner (never root: a root-made -wal file would lock the bridge out), all checks in ONE
# transaction: still blocked, no cancel asked, never re-opened before, no other live or finished job for the same Reel
_REOPEN_TX = r"""
import json, sqlite3, sys, time
path, jid, ecs, note, mark = sys.argv[1], sys.argv[2], set(json.loads(sys.argv[3])), sys.argv[4], sys.argv[5]
cleared = len(sys.argv) > 6 and sys.argv[6] == "cleared"   # loop-1110 Phase 1.3: a job whose wait is over (a remake has an OLDER finished job by nature)
db = sqlite3.connect(path, timeout=30, isolation_level=None)
db.execute("BEGIN IMMEDIATE")
def no(why):
    db.execute("ROLLBACK"); print(json.dumps({"ok": False, "why": why})); sys.exit(0)
row = db.execute("select state, cancel_requested, created_at from jobs where job_id=?", (jid,)).fetchone()
if not row:
    no("no such job")
if row[0] != "blocked":
    no("job is " + str(row[0]) + ", not blocked")
if row[1]:
    no("a cancel was asked for")
if db.execute("select 1 from events where job_id=? and kind='progress' and instr(data, ?) limit 1", (jid, mark)).fetchone():
    no("already re-opened once")
if not ecs:
    no("no Reel card on the job")
for oj, st, payload, ocr in db.execute("select job_id, state, payload, created_at from jobs where job_id<>? and state in "
                                       "('queued','claimed','running','waiting','completed')", (jid,)).fetchall():
    if cleared and st == "completed" and float(ocr or 0) <= float(row[2] or 0):
        continue
    try:
        cards = (json.loads(payload or "{}").get("reel_cards") or [])
    except ValueError:
        continue
    if ecs & {str(c.get("ec_id")) for c in cards if isinstance(c, dict) and c.get("ec_id")}:
        no("another job for the same Reel is " + st + ": " + oj)
now = time.time()
db.execute("update jobs set state='queued', result=NULL, lease_owner=NULL, lease_until=NULL, updated_at=? "
           "where job_id=? and state='blocked'", (now, jid))
db.execute("insert into events(job_id,ts,kind,data) values(?,?,?,?)", (jid, now, "progress", json.dumps({"message": note})))
db.execute("COMMIT")
print(json.dumps({"ok": True}))
"""


# ap1129 FAC (Nov 29): the commonest wait of Nov 15-29 (8 of 30 dead Reel jobs): the video row sat at awaiting_source because the
# server source pack was not built yet, the Producer gave up after ~40 min and blocked the job; the row "becomes ready by itself once
# the pack exists" but nothing ever re-opened the job. Matched on the job's own block text (the Producer's words, Nov 18-29).
import re as _re
_PACK_WAIT = _re.compile(r"source pack[^.]{0,80}(not built|never built|empty|was never)|awaiting.source[^.]{0,60}pack|pack has only timeline|pack folder is empty|"
                         r"waiting for the server source pack|stayed awaiting_source", _re.I)


def _wait_cleared(jid: str, payload: dict, details: str) -> str | None:
    """loop-1110 Phase 1.3 (Vincent 2026-11-10, approved plan: "waiting is a state, not a death"). A job that was blocked only
    because it waited on a person or on the Analyst, when that wait is over NOW:
      R-REMAKE-OK / R-RENDER-CAP  -> core/job_preflight says the paid step would be allowed now (approved, a new version, cap raised)
      frame unscored              -> this job's first-frame audit has passed since
    Returns what cleared, or None (not a waiting block, still waiting, or cannot tell: stay closed)."""
    t = str(details or "").lower()
    try:
        ecs = sorted(_ecs(payload))
        if not ecs:
            return None
        if "r-remake-ok" in t or "r-render-cap" in t:
            import job_preflight as JP
            import remake_ok as RO
            ok, why, _who = JP.check(ecs[0], RO._rv_of_job(ecs[0], jid))
            return "the remake / render-limit block no longer applies" if ok and why == "can start" else None
        if "unscored" in t:
            audits = (_load(ROOT / "state" / "usr_frame.json", {}) or {}).get("audits") or {}
            mine = [a for a in audits.values() if isinstance(a, dict) and a.get("job_id") == jid]
            return "its first frame has been scored and passed" if mine and all(a.get("status") == "pass" for a in mine) else None
        if _PACK_WAIT.search(t) and int(cfg().get("reopen_pack_on") or 0):   # ap1129 FAC: the source pack it waited for
            if "kling" in t and "caption" in t:
                return None   # a Kling row also waits for a caption-clean clip; the pack alone does not give it one
            import source_pack as SP
            import usr_frame as UF
            code = UF._code(str((UF._card(ecs[0]) or {}).get("source_url") or ""))
            if not code or not SP.prompt_for(code):
                return None
            db = _ro(QUEUE_DB)   # a newer job for the same Reel in ANY state = a person or bot already redid it (it may hold a paid render)
            try:
                made = (db.execute("select created_at from jobs where job_id=?", (jid,)).fetchone() or [0])[0] or 0
                for oj, op in db.execute("select job_id, payload from jobs where job_id<>? and created_at>?", (jid, float(made))).fetchall():
                    try:
                        if _ecs(json.loads(op or "{}")) & set(ecs):
                            return None
                    except ValueError:
                        continue
            finally:
                db.close()
            audits = (_load(ROOT / "state" / "usr_frame.json", {}) or {}).get("audits") or {}
            mine = [a for a in audits.values() if isinstance(a, dict) and a.get("job_id") == jid]
            return "the source pack it waited for is built now" if mine and all(a.get("status") == "pass" for a in mine) else None
    except Exception:  # noqa: BLE001
        return None
    return None


def reopen_candidates(now: datetime | None = None) -> list[dict]:
    """Blocked grok jobs that were dropped / never claimed AND still hold paid work (read-only; the final say is _REOPEN_TX)."""
    now = now or _now()
    out = []
    if not QUEUE_DB.exists():
        return out
    db = _ro(QUEUE_DB)
    try:
        blocked = db.execute("select job_id, payload, result, created_at from jobs where state='blocked' and cancel_requested=0 and updated_at > ? "
                             "order by updated_at", (now.timestamp() - BLOCKED_WINDOW_H * 3600,)).fetchall()
        others = db.execute("select job_id, state, payload, created_at from jobs where state in "
                            "('queued','claimed','running','waiting','completed')").fetchall()
        for jid, payload, result, made in blocked:
            try:
                p, res = json.loads(payload or "{}"), json.loads(result or "null") or {}
            except ValueError:
                continue
            if p.get("executor") != "grok" or res.get("reason") not in ("claude_blocked", "agent_unavailable"):
                continue
            det = str(res.get("details") or "")
            cleared = None if det.startswith(REOPEN_TEXTS) else _wait_cleared(jid, p, det)   # loop-1110 Phase 1.3
            if not det.startswith(REOPEN_TEXTS) and not cleared:
                continue
            kept = _kept_work(jid)
            if not kept and not cleared:
                continue
            cand = {"job_id": jid, "kept": kept, "ecs": sorted(_ecs(p)), "skip": None, **({"cleared": cleared} if cleared else {})}
            if db.execute("select 1 from events where job_id=? and kind='progress' and instr(data, ?) limit 1",
                          (jid, REOPEN_NOTE)).fetchone():
                cand["skip"] = "already re-opened once"
            elif not cand["ecs"]:
                cand["skip"] = "no Reel card on the job"
            else:
                for oj, st, op, ocr in others:
                    if cleared and st == "completed" and float(ocr or 0) <= float(made or 0):
                        continue   # an older finished job of the same Reel is what a remake has by nature
                    try:
                        oe = _ecs(json.loads(op or "{}"))
                    except ValueError:
                        continue
                    if oj != jid and oe & set(cand["ecs"]):
                        cand["skip"] = f"another job for the same Reel is {st}: {oj}"
                        break
            out.append(cand)
    finally:
        db.close()
    return out


def reopen(now: datetime | None = None, c: dict | None = None, dry: bool = False) -> list[dict]:
    """Put each candidate back to 'queued' under its own id, at most reopen_per_tick per run. Returns what happened per job."""
    import subprocess
    c = c or cfg()
    out, done = [], 0
    for cand in reopen_candidates(now):
        if cand.get("skip"):
            out.append({**cand, "ok": False, "why": cand["skip"]})
            continue
        if done >= int(c.get("reopen_per_tick") or 0):
            out.append({**cand, "ok": False, "why": "per-run cap, next run"})
            continue
        if dry:
            out.append({**cand, "ok": None, "why": "dry run"})
            done += 1
            continue
        note = (f"{CLAIM_NOTE}{REOPEN_NOTE}: a finished {cand['kept']} (paid, not used yet) is still in ./output. "
                "Claim it and carry on from the job folder files; do not start over or re-buy what exists")
        if cand.get("cleared"):   # loop-1110 Phase 1.3
            note = (f"{CLAIM_NOTE}{REOPEN_NOTE}: what this job waited on is over ({cand['cleared']}). "
                    "Claim it and carry on from the job folder files; do not start a new copy")
        kw = {}
        try:
            st = QUEUE_DB.stat()
            if os.geteuid() == 0 and st.st_uid != 0:
                kw = {"user": st.st_uid, "group": st.st_gid, "extra_groups": []}
            p = subprocess.run(["/usr/bin/python3", "-I", "-c", _REOPEN_TX, str(QUEUE_DB), cand["job_id"], json.dumps(cand["ecs"]),
                                note, REOPEN_NOTE] + (["cleared"] if cand.get("cleared") else []), capture_output=True, text=True, timeout=90, cwd="/", **kw)
            lines = (p.stdout or "").strip().splitlines()
            res = json.loads(lines[-1]) if p.returncode == 0 and lines else {"ok": False, "why": "write failed: " + (p.stderr or "")[-200:]}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            res = {"ok": False, "why": f"write failed: {e}"[:200]}
        row = {**cand, **res, "at": (now or _now()).isoformat(timespec="seconds")}
        out.append(row)
        if res.get("ok"):
            done += 1
        try:
            REOPEN_LOG.parent.mkdir(parents=True, exist_ok=True)
            with REOPEN_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass
    return out


def _kept_work(job_id: str) -> str:
    """What finished work a job folder still holds: 'video', 'first frame' or '' (read-only; no folder / no access -> '')."""
    try:
        names = [p.name.lower() for p in (WORK_DIR / job_id / "output").iterdir() if p.is_file() and p.stat().st_size > 20000]
    except OSError:
        return ""
    if any(n.endswith(".mp4") for n in names):
        return "video"
    if any("firstframe" in n or "first_frame" in n for n in names):
        return "first frame"
    return ""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _hm(ts: float | None) -> str:
    return datetime.fromtimestamp(float(ts), ICT).strftime("%H:%M") if ts else "?"


def cfg() -> dict:
    out = dict(DEFAULTS)
    try:
        out.update({k: v for k, v in json.loads(OFFER_CFG.read_text(encoding="utf-8")).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return out


def _write_json(path: Path, data, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True, default=str)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ro(path: Path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def _upscale_enabled() -> bool:
    try:
        import rv_upscale as RU
        return bool(RU.is_enabled())
    except Exception:  # noqa: BLE001
        d = _load(STATE / "rv_upscale.json", None)
        if isinstance(d, dict) and isinstance(d.get("config"), dict) and "enabled" in d["config"]:
            return bool(d["config"]["enabled"])
        return True


# ------------------------------------------------------------------ funds
def job_quote(payload: dict | None, c: dict | None = None) -> float:
    """What the Claude/WaveSpeed fallback would need for this job: per Reel the max wan video quote + 1080p upscale + first frame."""
    c = c or cfg()
    p = payload or {}
    rvs = len(p.get("reel_cards") or []) or sum(1 for d in p.get("deliverables") or [] if str(d).endswith("-RV1.mp4")) \
        or int(c["rvs_default"])
    return round(rvs * float(c["upscale_usd"]), 2)   # [Coder 2026-11-03] WaveSpeed now only runs the 1080p upscale (generation is Higgsfield)


def funds_read() -> dict:
    return _load(FUNDS_FILE, {}) or {}


def funds_refresh(force: bool = False, c: dict | None = None) -> dict:
    """Read the WaveSpeed balance (GET /api/v3/balance via core/cost.balance; read-only) at most every funds_refresh_s."""
    c = c or cfg()
    cur = funds_read()
    if not force and time.time() - float(cur.get("checked_at") or 0) < float(c["funds_refresh_s"]):
        return cur
    try:
        import cost as COST                       # pinned: called only
        bal = COST.balance()
    except Exception as exc:  # noqa: BLE001
        bal, err = None, f"{type(exc).__name__}"
    else:
        err = None if bal is not None else "no balance in the answer (key missing or API error)"
    now = time.time()
    if bal is not None:
        out = {"balance_usd": round(float(bal), 4), "at": now, "checked_at": now, "ok": True, "source": "wavespeed /api/v3/balance",
               "schema": SCHEMA}
    else:   # keep the last good number with its own time; the worker treats it as unknown once it is older than funds_stale_s
        out = {**{k: cur.get(k) for k in ("balance_usd", "at")}, "checked_at": now, "ok": False, "error": err, "schema": SCHEMA}
    _write_json(FUNDS_FILE, out)
    return out


def funds_ok(payload: dict | None, funds: dict | None = None, c: dict | None = None, now: float | None = None) -> tuple[bool | None, str]:
    """(True / False / None = unknown, plain reason). Same rule as the worker's copy in bridge/grok_executor.py."""
    c = c or cfg()
    f = funds if funds is not None else funds_read()
    need = job_quote(payload, c)
    bal, at = f.get("balance_usd"), float(f.get("at") or 0)
    if bal is None or (now or time.time()) - at > float(c["funds_stale_s"]):
        return None, f"WaveSpeed balance unknown (last read {_hm(at) if at else 'never'} ICT); job quote ${need:.2f}"
    if float(bal) < need:
        return False, f"WaveSpeed low: ${float(bal):.2f} < ${need:.2f} quote"
    return True, f"WaveSpeed ${float(bal):.2f} covers the ${need:.2f} quote"


def planned_today(now: datetime | None = None) -> dict:
    """Jobs planned for today's server day from the v247 batch plan (current batch split), else the jobs/day room."""
    now = now or _now()
    try:
        import production_batches as PBT
        snap = PBT._snap(now)
        pl = PBT.plan(snap)
        today = now.astimezone(UTC).date().isoformat()
        n, ids = 0, []
        for b in pl.get("batches") or []:
            for s in b.get("split") or []:
                if s.get("day") == today:
                    n += int(s.get("n") or 0)
                    ids.append(b.get("id"))
        return {"jobs": n, "batches": ids, "per_day": pl.get("per_day"), "source": "production_batches split (today)"}
    except Exception as exc:  # noqa: BLE001
        return {"jobs": 0, "batches": [], "error": f"{type(exc).__name__}: {str(exc)[:160]}", "source": "unavailable"}


def funds_check(trigger: str = "daily", dry: bool = False, now: datetime | None = None, funds: dict | None = None,
                planned: dict | None = None) -> dict:
    """Pre-batch / 06:30 ICT check: balance vs planned jobs x job quote. Short -> one CEO decision item per day + COS wake."""
    now = now or _now()
    c = cfg()
    f = funds if funds is not None else (funds_read() if dry else funds_refresh(force=True, c=c))
    pl = planned if planned is not None else planned_today(now)
    per_job = job_quote(None, c)
    need = round(int(pl.get("jobs") or 0) * per_job, 2)
    bal = f.get("balance_usd")
    today = now.astimezone(ICT).date().isoformat()
    res = {"at": _iso(now), "trigger": trigger, "balance_usd": bal, "planned_jobs": pl.get("jobs"), "per_job_usd": per_job,
           "need_usd": need, "planned": pl, "short": None, "problem": None}
    if not _upscale_enabled():
        res["short"] = False
        res["upscale_disabled"] = True
        res["note"] = "1080p upscale disabled (state/rv_upscale.json config.enabled=false); WaveSpeed top-up not required for Reels"
    elif bal is None:
        res["short"] = None
        res["note"] = "balance unknown: " + str(f.get("error") or "no reading")
    else:
        short = float(bal) < max(need, float(c["upscale_min_balance_usd"]))   # [Coder 2026-11-03] upscale-only floor
        res["short"] = short
        if short:
            topup = max(1, math.ceil(max(need, float(c["upscale_min_balance_usd"])) - float(bal)))
            res["topup_usd"] = topup
            title = f"Top up WaveSpeed (1080p upscale) — ${topup} needed"
            try:                     # ap1129: Reels whose 1080p copy waits only for credits (they post by themselves after)
                import rv_upscale as RU
                nwait = int(RU.waiting_for_credit())
            except Exception:  # noqa: BLE001
                nwait = None
            waiting = ("" if not nwait else f"; {nwait} Reel{'s are' if nwait != 1 else ' is'} waiting for it now")
            details = (f"WaveSpeed balance ${float(bal):.2f} at {_hm(f.get('at'))} ICT is under the floor for the automatic 1080p upscale "
                       f"(today's plan: {pl.get('jobs')} job(s), upscale ~${c['upscale_usd']:.2f} per Reel, floor ${c['upscale_min_balance_usd']:.2f}). "
                       "WaveSpeed is used only for the 1080p upscale now (generation is Higgsfield only). Every Reel needs its 1080p "
                       f"copy before it can post, so until credits are back new Reels cannot post{waiting}. They get their copy and "
                       f"move on by themselves once credits are back. Checked by the {trigger} funds check; read-only, nothing was paid.")
            asks = [f"Top up WaveSpeed by ${topup} (or check why the auto top-up did not run)",
                    "Leave it: new Reels cannot post until the upscale can run"]
            res["details"], res["asks_for"] = details, asks
            if not dry:
                try:
                    import problems as PB
                    r = PB.log(title=title, owner="ceo", raised_by="Production funds check", kind="decision", details=details,
                               asks_for=asks,
                               recommendation=f"Top up ${topup}: without funds there is no 1080p copy, and no Reel can post without it.",
                               severity="normal", due=today, key=f"wslow:{today}", actor="v249 funds check",
                               request_id=f"v249-wslow-{today}")
                    res["problem"] = (r.get("problem") or {}).get("id")
                except Exception as exc:  # noqa: BLE001
                    res["problem_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    if not dry:
        s = _load(STORE, {}) or {}
        s.setdefault("funds_checks", []).append(res)
        s["funds_checks"] = s["funds_checks"][-40:]
        if res.get("short"):
            s["funds_alert"] = {**res, "day": today}
        elif res.get("short") is False:
            s["funds_alert"] = None
        s["schema"] = SCHEMA
        _write_json(STORE, s)
    return res


# ------------------------------------------------------------------ offers
def _notes(db, job_ids: list[str]) -> dict:
    out: dict = {}
    if not job_ids:
        return out
    q = ",".join("?" * len(job_ids))
    for jid, ts, data in db.execute(f"select job_id, ts, data from events where kind='progress' and job_id in ({q}) order by id",
                                    job_ids):
        try:
            msg = str(json.loads(data or "{}").get("message") or "")
        except ValueError:
            continue
        if not msg.startswith(CLAIM_NOTE):
            continue
        o = out.setdefault(jid, {"reoffers": 0, "held_why": None, "held_since": None, "last": None, "last_at": None,
                                 "lease_reoffers": 0, "reopened": False})
        o["last"], o["last_at"] = msg[len(CLAIM_NOTE):], float(ts)
        if REOPEN_NOTE in msg:                # reopen-1110: a fresh start, counted apart from the first run
            o["reopened"] = True
            o["reoffers"], o["held_why"], o["held_since"], o["lease_reoffers"] = 0, None, None, 0
            continue
        if "lease expired" in msg:            # it was claimed in between: a fresh unclaimed count starts
            o["lease_reoffers"] += 1
            o["reoffers"], o["held_why"], o["held_since"] = 0, None, None
        if "re-offer " in msg:
            o["reoffers"] += 1
        if "held for grok" in msg:
            o["held_why"] = msg.split("held for grok", 1)[1].strip(" :;()")[:200]
            o["held_since"] = o["held_since"] or float(ts)
    return out


def offer_info(job_ids: list[str]) -> dict:
    """job_id -> {reoffers, held_why, held_since, last, last_at} from the worker's claim notes (read-only)."""
    if not QUEUE_DB.exists():
        return {}
    try:
        db = _ro(QUEUE_DB)
        try:
            return _notes(db, list(job_ids))
        finally:
            db.close()
    except sqlite3.Error:
        return {}


def scan(now: datetime | None = None) -> list[dict]:
    """Every grok bridge job of the last SCAN_H h: offer phase, plain reason, superseded by a re-queue."""
    now = now or _now()
    since = now.timestamp() - SCAN_H * 3600
    if not QUEUE_DB.exists():
        return []
    db = _ro(QUEUE_DB)
    try:
        jobs = db.execute("select job_id, state, payload, created_at, updated_at, result from jobs where created_at > ? "
                          "order by created_at", (since,)).fetchall()
        rows = []
        for jid, state, payload, created, updated, result in jobs:
            try:
                p = json.loads(payload or "{}")
            except ValueError:
                p = {}
            if p.get("executor") != "grok":
                continue
            try:
                r = json.loads(result or "null") or {}
            except ValueError:
                r = {}
            rows.append({"job_id": jid, "state": state, "created_at": created, "updated_at": updated, "payload": p, "result": r})
        notes = _notes(db, [r["job_id"] for r in rows])
    finally:
        db.close()
    offers = {}
    if GROK_DB.exists():
        try:
            g = _ro(GROK_DB)
            try:
                for jid, st, off, cl in g.execute("select job_id, status, offered_at, claimed_at from offers where offered_at > ?", (since,)):
                    offers[jid] = {"status": st, "offered_at": off, "claimed_at": cl}
            finally:
                g.close()
        except sqlite3.Error:
            pass
    ecs = {r["job_id"]: _ecs(r["payload"]) for r in rows}
    out = []
    for r in rows:
        jid, p, res = r["job_id"], r["payload"], r["result"]
        n = notes.get(jid) or {}
        o = offers.get(jid) or {}
        later = [x["job_id"] for x in rows if x["job_id"] != jid and x["created_at"] > r["created_at"]
                 and (x["job_id"].startswith(jid + "-r") or (ecs[jid] and ecs[x["job_id"]] == ecs[jid]))]
        row = {"job_id": jid, "state": r["state"], "offer": o.get("status"), "offered_at": o.get("offered_at"),
               "reoffers": n.get("reoffers", 0), "held_why": n.get("held_why"), "held_since": n.get("held_since"),
               "last_note": n.get("last"), "fallback": p.get("fallback") or [], "quote_usd": job_quote(p),
               "superseded_by": later[-1] if later else None, "ec": ",".join(c.get("ec_id", "") for c in p.get("reel_cards") or [])[:120],
               "account": p.get("account"), "phase": None, "reason": None}
        if r["state"] in ("claimed", "running", "waiting") and o.get("status") == "offered":
            if n.get("held_why"):
                row["phase"] = "held"
                row["reason"] = (f"{jid}: held for the Producer (HoleBot) since {_hm(n.get('held_since'))} ICT "
                                 f"({n.get('held_why')}); not claimed after {n.get('reoffers', 0)} re-offer(s)")
            elif n.get("reoffers"):
                row["phase"] = "reoffered"
                row["reason"] = f"{jid}: re-offered {n['reoffers']}x, waiting for the Producer (HoleBot) to claim"
            else:
                row["phase"] = "offered"
        elif r["state"] == "blocked" and res.get("reason") == "agent_unavailable" and not row["superseded_by"] \
                and now.timestamp() - float(r["updated_at"] or 0) < BLOCKED_WINDOW_H * 3600:
            row["phase"] = "blocked_unclaimed"
            row["reason"] = (f"{jid}: blocked {_hm(r['updated_at'])} ICT, not claimed by the Producer (HoleBot) "
                             f"({str(res.get('details') or '')[:120]}); needs a re-queue")
            if _kept_work(jid):      # stuckfix-1110: say when paid work is still inside
                row["reason"] = (f"{jid}: blocked {_hm(r['updated_at'])} ICT with a finished {_kept_work(jid)} still in its folder "
                                 f"(paid, not used yet): {str(res.get('details') or '')[:90]}")
        elif r["state"] == "blocked" and res.get("reason") == "claude_blocked" and not row["superseded_by"] \
                and now.timestamp() - float(r["updated_at"] or 0) < BLOCKED_WINDOW_H * 3600 and _kept_work(jid):
            # stuckfix-1110: a blocked job that still holds paid work is shown (attention list only; no COS wake until the
            # same job can be opened again: there is nothing the COS can do with it yet)
            row["phase"] = "blocked_with_work"
            row["reason"] = (f"{jid}: blocked {_hm(r['updated_at'])} ICT with a finished {_kept_work(jid)} still in its folder "
                             f"(paid, not used yet): {str(res.get('details') or '')[:90]}")
        elif False and r["state"] == "blocked" and res.get("reason") == "claude_blocked" and "WaveSpeed" in str(res.get("details") or "")[:4000] \
                and not row["superseded_by"] and now.timestamp() - float(r["updated_at"] or 0) < BLOCKED_WINDOW_H * 3600:
            row["phase"] = "blocked_funds"
            row["reason"] = f"{jid}: blocked {_hm(r['updated_at'])} ICT at the video master: WaveSpeed balance below the quote"
        out.append(row)
    return out


def _ecs(payload: dict) -> frozenset:
    """The EC cards a job makes: a later grok job for the same ECs (a re-queue / redo) supersedes a blocked one."""
    return frozenset(str(c.get("ec_id")) for c in (payload or {}).get("reel_cards") or [] if isinstance(c, dict) and c.get("ec_id"))


# ------------------------------------------------------------------ COS wake candidates + attention
def chief_candidates(now: datetime | None = None, rows: list[dict] | None = None, store: dict | None = None) -> list[dict]:
    """grok_unclaimed / wavespeed_low items for the Chief of Staff (wake_dispatch.chief_candidates adds them; urgent)."""
    now = now or _now()
    rows = rows if rows is not None else scan(now)
    s = store if store is not None else (_load(STORE, {}) or {})
    today = now.astimezone(ICT).date().isoformat()
    out = []
    for r in rows:
        if r["phase"] in ("held", "blocked_unclaimed"):
            out.append({"key": f"chief:grok:{r['job_id']}:{r['phase']}", "bot": "chief", "event": "grok_unclaimed", "kind": "grok_unclaimed",
                        "ref": r["job_id"], "account": str(r.get("account") or "")[:80], "cluster": "", "due": today,
                        "label": str(r["reason"])[:200], "gone_means": "done", "urgent": True})
    low = []   # [Coder 2026-11-03] no generation fallback any more; only the upscale funds alert below
    fa = s.get("funds_alert") or {}
    if _upscale_enabled() and (low or (fa.get("day") == today and fa.get("short"))):
        bits = []
        if fa.get("day") == today and fa.get("short"):
            bits.append(f"balance ${float(fa.get('balance_usd') or 0):.2f} < ${float(fa.get('need_usd') or 0):.2f} for "
                        f"{fa.get('planned_jobs')} planned job(s); CEO card {fa.get('problem') or '(not filed)'}")
        if low:
            bits.append("held/blocked: " + ", ".join(r["job_id"] for r in low[:4]))
        out.append({"key": f"chief:wslow:{today}", "bot": "chief", "event": "wavespeed_low", "kind": "wavespeed_low", "ref": f"wslow:{today}",
                    "account": "", "cluster": "", "due": today, "label": ("WaveSpeed low (1080p upscale): " + "; ".join(bits))[:200],
                    "gone_means": "done", "urgent": True})
    return out


def attention(rows: list[dict], funds: dict, c: dict | None = None) -> list[str]:
    c = c or cfg()
    lines = [r["reason"] for r in rows if r.get("reason")]
    bal = funds.get("balance_usd")
    per_job = job_quote(None, c)
    if _upscale_enabled() and bal is not None and float(bal) < float(c["upscale_min_balance_usd"]):
        lines.append(f"WaveSpeed balance ${float(bal):.2f} is under the ${float(c['upscale_min_balance_usd']):.2f} floor: the 1080p upscale may not run")
    return lines[:12]


# ------------------------------------------------------------------ Producer wake delivery log
def _log_deliveries(s: dict) -> int:
    d = _load(STATE / "wake_items.json", {}) or {}
    items = d.get("items") or {}
    items = items if isinstance(items, dict) else {i.get("id"): i for i in items}
    wakes = d.get("wakes") or {}
    wakes = wakes if isinstance(wakes, dict) else {w.get("wake_id"): w for w in wakes}
    seen = s.setdefault("logged_wakes", {})
    lines = []
    for it in items.values():
        if it.get("event") != "grok_job_offered" or not it.get("wake_id"):
            continue
        k = f"{it.get('key')}|{it.get('wake_id')}"
        ack = (it.get("last_ack") or {}).get("state")
        if seen.get(k) == (ack or "sent"):
            continue
        w = wakes.get(it["wake_id"]) or {}
        lines.append({"at": _iso(_now()), "job_id": it.get("ref"), "key": it.get("key"), "label": it.get("label"),
                      "woken_at": it.get("woken_at"), "wake_id": it.get("wake_id"), "http": w.get("code"), "ok": w.get("ok"),
                      "run_uuid": w.get("run_uuid"), "error": w.get("error"), "ack": ack, "acked_at": (it.get("last_ack") or {}).get("at"),
                      "state": it.get("state")})
        seen[k] = ack or "sent"
    if lines:
        WAKE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(WAKE_LOG, "a", encoding="utf-8") as fh:
            for ln in lines:
                fh.write(json.dumps(ln, sort_keys=True) + "\n")
    if len(seen) > 400:
        s["logged_wakes"] = dict(list(seen.items())[-300:])
    return len(lines)


def tick(now: datetime | None = None) -> dict:
    now = now or _now()
    c = cfg()
    funds = funds_refresh(c=c)
    reopened = []
    if c.get("reopen_on"):                # reopen-1110
        try:
            reopened = [r for r in reopen(now, c) if r.get("ok")]
        except Exception as e:  # noqa: BLE001  a failed re-open must never stop the recovery tick
            print(f"reopen failed: {e}", file=sys.stderr)
    rows = scan(now)
    s = _load(STORE, {}) or {}
    logged = _log_deliveries(s)
    att = attention(rows, funds, c)
    s.update({"schema": SCHEMA, "updated_at": _iso(now), "config": c, "funds": funds,
              "jobs": [{k: v for k, v in r.items() if k != "payload"} for r in rows if r.get("phase")],
              "attention": att})
    if reopened:
        s["reopened"] = ((s.get("reopened") or []) + reopened)[-30:]
    _write_json(STORE, s)
    _write_json(ATTENTION_FILE, {"at": time.time(), "lines": att, "schema": SCHEMA})
    return {"funds": funds.get("balance_usd"), "open": len(s["jobs"]), "attention": len(att), "wake_log_lines": logged,
            "reopened": [r["job_id"] for r in reopened]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="core.grok_recovery")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tick")
    fc = sub.add_parser("funds-check")
    fc.add_argument("--trigger", default="daily", choices=("daily", "batch", "manual"))
    fc.add_argument("--dry", action="store_true")
    sub.add_parser("show")
    sub.add_parser("reopen-dry")
    a = ap.parse_args(argv)
    if a.cmd == "reopen-dry":
        print(json.dumps(reopen(dry=True), indent=1))
        return 0
    if a.cmd == "tick":
        print(json.dumps(tick()))
    elif a.cmd == "funds-check":
        print(json.dumps(funds_check(a.trigger, dry=a.dry), default=str)[:3000])
    else:
        s = _load(STORE, {}) or {}
        print(json.dumps({k: s.get(k) for k in ("updated_at", "funds", "jobs", "attention", "funds_alert")}, indent=1, default=str)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
