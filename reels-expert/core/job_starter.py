"""job_starter (ap1129 JS, Nov 29 2026): the server sends a ready Reel batch job ITSELF instead of waiting for the Producer bot.
DORMANT: built OFF; nothing imports it, no timer / service / cron runs it. The owner switches it on by hand.

Why (MEASURED, 14 days to Nov 29): the server already plans the ready batch slots (core/wake_events.det_reel_job_ready) and
drafts the complete bridge job for each (core/job_draft, the exact `bridge_draft_job` arguments, checked with the bridge's own
contract), yet only the Producer (an LLM bot, 2 workers by its playbook) sends them; it skipped 19 ready cards.

What is sent: the job_draft arguments of the slot, unchanged except requested_via (same keys, same values), through the same
function the Producer's connector tool runs (/opt/hole-mcp/current bridge_candidate.tools._dispatch("bridge_draft_job")),
i.e. POST /bridge/api/jobs. The bridge then applies its own stops (paid pause, R4/day spend caps, R11 day limits, model
isolation stamp, excluded clusters, duplicate job id). Frame scoring and prompt writing stay where they are today: inside the
job, by the Grok Producer that claims it (executor grok). The send step itself needs no model.

Switch: state/job_starter.json {"on": false, "daily_credit_limit": null, "max_running": 2}. Missing / unreadable / on not
exactly true / daily_credit_limit not a positive number = run() refuses before reading anything and sends nothing.
launch1202 D07 (PC Claude under Vincent's Dec 2 delegation, AUDIT-vincent.md DELEGATION #9: "150 credits a day, 4,000 a month"):
optional "monthly_credit_limit" (a positive number; anything else = no monthly cap). When set, a start is refused when this UTC
month's spend (max of the measured Higgsfield credits since the 1st and this starter's own estimates this month) + the estimate
would pass it, and nothing starts while the month's spend is unreadable.
making2-1202 C-MK12: the credit caps rule EVERY path that starts paid Reel jobs, not only this starter. credit_room() is the one
home of the arithmetic: production_autorelease.headroom() calls it for the Producer's batch wake (the batch now spreads over days
under 150 a day), and plan() counts what it counts, including Reel jobs another path made today (EST each until measured).

Stops when on (plan(), pure): Autopilot master off, paid pause, bridge jobs unreadable, spend unreadable; per item: held, done,
acked / in progress, already has a job (slot, job id or card), not ready (queued / next day), the Producer's wake item done /
cancelled / held, or woken / acked less than STAGEA_GRACE_H (3 h) ago or the Producer made a job for the Test in that time
(prod-ready-1202; the bridge is read again right before such a send), a starter record for the item (any status: each item at most once; an uncertain one is never
re-sent automatically), incomplete draft, no model / scope not "auto" for production (core/autopilot_scope), model isolation
(core/model_guard.ok), posting paused or stopped for the account (core/post_switch, the status guard pauses there too),
R-POST-CAP (or the R-PACE 4 a day) Reels posted or queued to post per account per New York day (making2-1202 SIM-3; a safety
ceiling of max_jobs_per_account_day Production jobs, default 10), the engine rule (R-ENGINE-WAN live + a covered
model = Wan drafts only), max_running Reel jobs not finished, the daily credit limit.

Credits: no per-job credit estimate exists in the code. EST_CREDITS_PER_JOB = 31 is a GUESS (owner's figure); MEASURED Nov
16-29: 1,788 Higgsfield credits over 46 job-days = ~39 per job-day (spend_caps.credit_history). Day spend = max(today's
measured Higgsfield credits from the bridge stage reports, this starter's own estimates today); a start is refused when that +
the estimate would pass the limit (UTC day, the same day as spend_caps).

At most once: the item's record is written (status "uncertain", fsync) BEFORE the send; after the send it becomes "sent" (or
"refused" on a clear bridge refusal). A crash or a timeout leaves "uncertain"; the run stops at the first doubtful send.

CLI:  python -m core.job_starter plan    read only: what it would start now and why the rest are skipped
      python -m core.job_starter run     sends only when the switch is on (run as root: the bridge queue is root-only)
      python -m core.job_starter stagea  read only: the Stage A test Reels it would start (SIM-10, only with "stage_a": true too)
State (JOB_STARTER_STATE_DIR for tests): job_starter.json (owner's), job_starter_ledger.json (this module's)."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = Path(os.environ.get("JOB_STARTER_STATE_DIR") or ROOT / "state")
UTC = timezone.utc
EST_CREDITS_PER_JOB = 40          # MEASURED: 2,454 credits over 62 job-days Nov 18-Dec 1 = 39.6 (was 31, a GUESS; PC Claude Dec 2)
DEFAULTS = {"on": False, "daily_credit_limit": None, "monthly_credit_limit": None, "max_running": 2,
            # making2-1202 SIM-3 / SIM-4 (stress-test findings 5 and 1, PC Claude under Vincent's Dec 2 delegation)
            "max_jobs_per_account_day": 10, "production_credit_share": 0.3,   # share 0.30: SIM_REPORT 5b, 300 runs (sim, not measured)
            "stage_a": False, "make_while_posting_paused": False}   # stagea-room-1202 SIM-10: Stage A test Reels started by the server (exactly true = on; off by default)
STAGE = "production"              # batch slots are Production jobs (core/autopilot_scope stage)
BLOCKED_RUNNING_H = 24            # = wake_events.DEAD_BLOCK_H: a job blocked longer holds no slot
DONE_STATES = ("completed", "failed", "cancelled")
REEL_WS = ("production", "stage_a", "stage_b", "qualification")
WAKE_SKIP = ("acked", "woken", "done", "cancelled", "held")   # the Producer has it, or it is over
# prod-ready-1202 (PC Claude under Vincent's Dec 2 delegation, "decide the rest yourself all of it base on our goals visions"; his
# vision: the machine runs itself). MEASURED: the wake tick woke the Producer 2.1 min after the Nov 30 batch released, and this
# starter (every 10 min, at :03) skipped every woken item, so it would never start a batch Reel. Now an item the Producer has
# (woken / acked) that is still unmade STAGEA_GRACE_H (the same 3 h as Stage A) after the Producer's last move starts here; a
# Producer job for the same Test inside those 3 h = the server waits again; the bridge is read again right before the send.
PRODUCER_HAS = ("woken", "acked")
REQUESTED_VIA = "hole.fm job_starter (server send of the job_draft, ap1129 JS)"
REFUSED_CODES = ("bridge_rejected", "stories_on_hold", "invalid_arguments")   # the bridge said no: nothing was made


def item_id(key: str) -> str:
    return "wi_" + hashlib.sha1(str(key).encode()).hexdigest()[:14]     # = wake_events.item_id


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _switch_file() -> Path:
    return STATE / "job_starter.json"


def _ledger_file() -> Path:
    return STATE / "job_starter_ledger.json"


def switch(path: Path | None = None) -> dict:
    """The owner's switch, read only. Anything unexpected reads as off / no limit."""
    d = _load(path or _switch_file(), None)
    d = d if isinstance(d, dict) else {}
    lim = d.get("daily_credit_limit")
    lim = float(lim) if isinstance(lim, (int, float)) and not isinstance(lim, bool) and lim > 0 else None
    mlim = d.get("monthly_credit_limit")
    mlim = float(mlim) if isinstance(mlim, (int, float)) and not isinstance(mlim, bool) and mlim > 0 else None
    mr = d.get("max_running", DEFAULTS["max_running"])
    mr = int(mr) if isinstance(mr, int) and not isinstance(mr, bool) and mr >= 0 else 0
    cj = d.get("max_jobs_per_account_day")   # SIM-3: the safety ceiling on Production jobs per account per New York day
    cj = cj if isinstance(cj, int) and not isinstance(cj, bool) and cj >= 0 else DEFAULTS["max_jobs_per_account_day"]
    sh = d.get("production_credit_share")    # SIM-4: Production's floor of the daily credit cap while it has open slots
    sh = float(sh) if isinstance(sh, (int, float)) and not isinstance(sh, bool) and 0 <= sh <= 1 else DEFAULTS["production_credit_share"]
    return {"on": d.get("on") is True, "daily_credit_limit": lim, "monthly_credit_limit": mlim, "max_running": mr,
            "max_jobs_per_account_day": cj, "production_credit_share": sh, "stage_a": d.get("stage_a") is True, "make_while_posting_paused": d.get("make_while_posting_paused") is True}


def month_credits(history, now: datetime):
    """launch1202 D07: Higgsfield credits measured this UTC month (spend_caps.credit_history rows of now's month). None = unreadable."""
    if not isinstance(history, dict) or history.get("error") or not isinstance(history.get("days"), list) or not history["days"]:
        return None
    ym = now.astimezone(UTC).strftime("%Y-%m")
    try:
        return round(sum(float(d.get("credits") or 0) for d in history["days"] if str(d.get("day") or "").startswith(ym)), 2)
    except (TypeError, ValueError, AttributeError):
        return None


# ------------------------------------------------------------------ the credit cap: ONE home for every path that starts Reel jobs
# making2-1202 C-MK12 (AUDIT-vincent.md DELEGATION #9, PC Claude under Vincent's Dec 2 delegation: "Job starter on with a credit
# cap: 150 credits a day, 4,000 a month"; the brief: the caps "rule every path that starts paid jobs"). The limits live in
# state/job_starter.json (whether the starter's switch is on or not); the arithmetic lives here. plan() uses it for this starter's
# own sends; production_autorelease.headroom() calls credit_room() for the Producer's batch wake. No second copy anywhere.
def reel_jobs_today(jobs, now: datetime, ws=REEL_WS) -> int:
    """Reel jobs made on the bridge this UTC day by ANY path (this starter, the Producer's batch wake, a redo), not cancelled.
    Each counts at the per-job estimate until its Higgsfield stage report lands (max(), never both)."""
    d0 = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return sum(1 for j in jobs or [] if not j.get("image_job") and j.get("workstream") in ws
               and j.get("state") != "cancelled" and float(j.get("created_at") or 0) >= d0)


def posts_today(posts, cap, now: datetime) -> dict:
    """SIM-3: {profile_id: Reels posted or queued to post on this New York day}, from the posting side's own count
    (core/post_cap_count.count: posted = went to Zernio, planned = queued for a slot that day)."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import post_cap_count as PCC
    from zoneinfo import ZoneInfo
    day = now.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    out: dict = {}
    for r in PCC.count(posts, cap, now).get("rows") or []:
        if r.get("day") == day:
            out[r["account"]] = out.get(r["account"], 0) + int(r.get("posted") or 0) + int(r.get("planned") or 0)
    return out


def posts_today_file(cap, now: datetime, path: Path | None = None):
    """posts_today() over state/reel_posts.json. No file = no posts ({}); a file that cannot be read = None (review finding 3:
    a broken file must not read as 'nothing posted')."""
    p = Path(path or ROOT / "state" / "reel_posts.json")
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    posts = d.get("posts") if isinstance(d, dict) else None
    return posts_today(posts, cap, now) if isinstance(posts, list) else None


def _production_open(now: datetime) -> bool:
    """SIM-4: a proven vertical has open posting slots today = a live Production Test whose account has fewer Reels posted or
    queued this New York day than the post cap (no cap live = open). Read only."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import state as S
    prod = [t for t in (S.get_campaigns() or []) if isinstance(t, dict) and t.get("ofm_stage") == "production"
            and not t.get("archived") and t.get("profile_id")]
    if not prod:
        return False
    try:
        import autopost as AP
        cap = AP.post_cap()
    except Exception:  # noqa: BLE001
        cap = None
    if not cap:
        return True
    pt = posts_today_file(cap, now)
    if pt is None:
        return True    # unknown: Production keeps its floor
    return any(pt.get(str(t["profile_id"]), 0) < cap for t in prod)


def own_estimates(items: dict, now: datetime, *, kind: str | None = None) -> tuple[float, float]:
    """This starter's own per-job estimates (ledger rows sent or uncertain) today and this month (UTC).
    safetyfix-1203: optional kind ('production' | 'stage_a') separates Stage A starts from Production spend."""
    today = now.astimezone(UTC).strftime("%Y-%m-%d")
    live = []
    for k, r in (items or {}).items():
        if not isinstance(r, dict) or r.get("status") not in ("uncertain", "sent"):
            continue
        is_sa = r.get("kind") == "stage_a" or str(k).startswith("stagea:")
        if kind == "production" and is_sa:
            continue
        if kind == "stage_a" and not is_sa:
            continue
        live.append(r)
    return (sum(float(r.get("est_credits") or 0) for r in live if r.get("day") == today),
            sum(float(r.get("est_credits") or 0) for r in live if str(r.get("day") or "").startswith(today[:7])))


def credits_used(measured_day, measured_month, est_day: float, est_month: float, jobs_today_n: int, unmeasured_n: int | None = None):
    """-> (used_day, used_month) counted against the caps. used_day = the credits measured today + EST x the Reel jobs made today
    whose credits are not reported yet (unmeasured_n; None = all of them), or this starter's estimates today when larger. used_month = measured this month + today's not-yet-measured part (or this
    starter's month estimates when larger); None when the month is unreadable."""
    md = float(measured_day or 0)
    # making2-1202 doubt pass (review finding 1): measured credits + the estimate for each Reel job today whose credits are not
    # reported yet. The old max(measured, jobs x estimate) undercounted a day of mixed jobs (2 reported at 45 + 1 open = 93, not
    # 121). An unknown reported set counts every job today as open (stricter, never looser).
    open_n = int(jobs_today_n or 0) if unmeasured_n is None else int(unmeasured_n)
    used_d = max(md + open_n * EST_CREDITS_PER_JOB, float(est_day or 0))
    used_m = None if measured_month is None else max(float(measured_month) + (used_d - md), float(est_month or 0))
    return used_d, used_m


def fits(limit, used) -> int | None:
    """How many more Reel jobs at EST_CREDITS_PER_JOB fit under one credit limit (None = no such limit)."""
    if limit is None:
        return None
    return max(0, int((float(limit) - float(used)) // EST_CREDITS_PER_JOB))


def _read_jobs(now: datetime):
    """Bridge jobs of the last 2 days, read only (None = could not look)."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import job_draft as JD
    return JD.bridge_jobs(since_days=2, strict=True)


def _read_measured(now: datetime):
    """Job ids with a Higgsfield credit report (bridge stage variables.higgsfield_credits) since 00:00 UTC today; None = could not look."""
    import sqlite3
    d0 = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    try:
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
        try:
            rows = db.execute("select job_id, data from events where kind = 'stage' and ts >= ?", (d0,)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    out = set()
    for job, data in rows:
        try:
            v = (json.loads(data or "{}").get("variables") or {})
            float(v.get("higgsfield_credits"))
        except (TypeError, ValueError, AttributeError):
            continue
        out.add(job)
    return out


def _unmeasured(jobs, measured, now: datetime, ws=REEL_WS):
    """Reel jobs today (any path) with no credit report yet; None = the reported set is unknown."""
    if measured is None:
        return None
    d0 = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return sum(1 for j in jobs or [] if not j.get("image_job") and j.get("workstream") in ws and j.get("state") != "cancelled"
               and float(j.get("created_at") or 0) >= d0 and j.get("job_id") not in measured)


def _read_history(now: datetime):
    """Higgsfield credits per UTC day from the 1st of this month to today (spend_caps.credit_history, read only)."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import spend_caps as SC
    return SC.credit_history(now.astimezone(UTC).day, now=now)


def credit_room(now: datetime | None = None, *, kind: str = "production", production_open: bool | None = None,
                production_open_reader=None, jobs=None, history=None, led: dict | None = None,
                measured_jobs=False, measured_reader=None) -> dict:
    """How many more Reel jobs fit today under the owner's credit caps, for every path that starts them (read only).
    -> {n, per_day, why, est, used_day, used_month, daily_limit, monthly_limit, owner}. n None = no credit limit in
    state/job_starter.json (a missing file): callers keep their own caps only. A switch file that exists but cannot be read,
    an unreadable ledger, spend or job list with a limit set = n 0 (nothing is released). per_day = what an empty future day
    takes (the batch split).
    making2-1202 SIM-4: kind "test" (qualification, Stage A: their starters call this) keeps Production's floor free while a
    proven vertical has open posting slots: production_credit_share x the daily cap, minus what Production already used today,
    is not theirs. production_open None = read it (_production_open); a read that fails counts as open (the floor holds).
    kind "production" (this starter, the batch wake) may use the whole cap. Never more than the daily cap in total."""
    now = now or datetime.now(UTC)
    base = {"n": None, "per_day": None, "why": None, "est": EST_CREDITS_PER_JOB, "est_label": "GUESS",
            "owner": "state/job_starter.json (core/job_starter.credit_room)"}
    f = _switch_file()
    if f.exists() and not isinstance(_load(f, None), dict):
        return {**base, "n": 0, "per_day": 0, "why": "credit caps file state/job_starter.json unreadable: nothing is released"}
    raw = _load(f, None) or {}
    bad = [k for k in ("daily_credit_limit", "monthly_credit_limit") if raw.get(k) is not None
           and not (isinstance(raw[k], (int, float)) and not isinstance(raw[k], bool) and raw[k] > 0)]
    if bad:   # review finding 5: a limit that is written but not a positive number is a broken cap, not "no cap"
        return {**base, "n": 0, "per_day": 0, "why": f"credit cap {bad[0]} is not a positive number: nothing is released"}
    sw = switch()
    dl, ml = sw.get("daily_credit_limit"), sw.get("monthly_credit_limit")
    base.update(daily_limit=dl, monthly_limit=ml)
    if dl is None and ml is None:
        return base
    try:
        led = led if led is not None else ledger()
        jobs = jobs if jobs is not None else _read_jobs(now)
        history = history if history is not None else _read_history(now)
        if measured_jobs is False:
            measured_jobs = (measured_reader or _read_measured)(now)
    except Exception as exc:  # noqa: BLE001  fail closed: a cap that cannot be read releases nothing
        return {**base, "n": 0, "per_day": 0, "why": f"credit cap: spend unreadable ({type(exc).__name__}): nothing is released"}
    today = now.astimezone(UTC).strftime("%Y-%m-%d")
    days = history.get("days") if isinstance(history, dict) and not history.get("error") else None
    row = next((d for d in days or [] if isinstance(d, dict) and d.get("day") == today), None)
    measured_m = month_credits(history, now)
    if jobs is None or row is None or measured_m is None:
        what = "bridge jobs" if jobs is None else "Higgsfield credits"
        return {**base, "n": 0, "per_day": 0, "why": f"credit cap: {what} unreadable: nothing is released"}
    est_d, est_m = own_estimates((led or {}).get("items") or {}, now)
    used_d, used_m = credits_used(row.get("credits"), measured_m, est_d, est_m, reel_jobs_today(jobs, now),
                                  _unmeasured(jobs, measured_jobs, now))
    floor_left, share = 0.0, float(sw.get("production_credit_share") or 0)
    if kind == "test" and dl is not None and share > 0:
        if production_open is None:
            try:
                production_open = bool((production_open_reader or _production_open)(now))
            except Exception:  # noqa: BLE001  unknown demand: Production keeps its floor
                production_open = True
        if production_open:
            est_prod_d, _ = own_estimates((led or {}).get("items") or {}, now, kind="production")
            used_prod = max(float(est_prod_d or 0), reel_jobs_today(jobs, now, ("production",)) * EST_CREDITS_PER_JOB)
            floor_left = max(0.0, share * dl - used_prod)
    base.update(kind=kind, production_floor_left=round(floor_left, 2))
    dl_eff = None if dl is None else dl - floor_left
    nd, nm = fits(dl_eff, used_d), fits(ml, used_m)
    n = min(x for x in (nd, nm) if x is not None)
    held = share * dl if (kind == "test" and production_open and dl is not None) else 0.0   # an empty future day: the floor again
    future = [x for x in (fits(None if dl is None else dl - held, 0.0), fits(ml, used_m + n * EST_CREDITS_PER_JOB)) if x is not None]
    why = None
    if n <= 0:
        why = (f"credit cap: {used_d:.0f} of {dl:.0f} Higgsfield credits used today (UTC)"
               + (f", {floor_left:.0f} kept for Production's open slots (production_credit_share {share:g})" if floor_left else "")
               + f", a Reel job is planned at {EST_CREDITS_PER_JOB} (GUESS)" if nd is not None and nd <= 0 else
               f"credit cap: {used_m:.0f} of {ml:.0f} Higgsfield credits used this month, a Reel job is planned at "
               f"{EST_CREDITS_PER_JOB} (GUESS)")
    return {**base, "n": n, "per_day": min(future), "why": why, "used_day": round(used_d, 2),
            "used_month": round(used_m, 2)}


def ledger() -> dict:
    d = _load(_ledger_file(), None)
    if d is None and _ledger_file().exists():
        raise RuntimeError("job_starter ledger unreadable: nothing is sent until a person looks")
    d = d if isinstance(d, dict) else {}
    d.setdefault("v", 1)
    d.setdefault("items", {})
    return d


def _save_ledger(d: dict) -> None:
    p = _ledger_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ny_day(ts: float) -> str:
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(float(ts), UTC).astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def _pid(it: dict) -> str:
    parts = str(it.get("key") or "").split(":")
    return str(it.get("profile_id") or (parts[2] if len(parts) > 2 else ""))


def _engine(args: dict) -> str:
    clips = (((args or {}).get("plan") or {}).get("route") or {}).get("clips") or [{}]
    return str((clips[0] or {}).get("engine") or "")


def _running(jobs: list, now: datetime) -> int:
    n = 0
    for j in jobs:
        if j.get("image_job") or (j.get("workstream") not in REEL_WS) or j.get("state") in DONE_STATES:
            continue
        if j.get("state") == "blocked":
            at = float(j.get("updated_at") or j.get("created_at") or 0)
            if now.timestamp() - at > BLOCKED_RUNNING_H * 3600:
                continue
        n += 1
    return n


# ------------------------------------------------------------------ the planner (pure)
def producer_took(w: dict) -> datetime | None:
    """The Producer's last move on its wake item: the latest of woken_at, acked_at and its last ack (as Stage A's producer_at; a
    dispatcher re-wake is not the Producer's move). None = no time on the item."""
    seen = [x for x in (_ts((w or {}).get("woken_at")), _ts((w or {}).get("acked_at")), _ts(((w or {}).get("last_ack") or {}).get("at"))) if x]
    return max(seen) if seen else None


def producer_jobs_recent(jobs: list, own: set, now: datetime) -> dict:
    """{test_id: newest created_at} of Reel jobs another path (the Producer) made in the last STAGEA_GRACE_H; own = this starter's
    job ids (ledger)."""
    out: dict = {}
    for j in jobs or []:
        at = float(j.get("created_at") or 0)
        if (j.get("test_id") and j.get("job_id") not in own and not j.get("image_job") and j.get("state") != "cancelled"
                and 0 <= now.timestamp() - at < STAGEA_GRACE_H * 3600):
            out[j["test_id"]] = max(out.get(j["test_id"], 0.0), at)
    return out


def plan(snap: dict, state: dict, now: datetime) -> list[dict]:
    """-> one decision per item: {key, item_id, account, ec_id, job_id, action start|skip, why[], args}. Reads only its
    arguments. state = {"switch": switch(), "ledger": ledger()}. A missing daily_credit_limit skips the credit check here
    (the plan shows what else would pass); run() refuses without a limit before it ever plans."""
    sw = state.get("switch") or dict(DEFAULTS)
    led = (state.get("ledger") or {}).get("items") or {}
    jobs = snap.get("jobs")
    glob = []
    if jobs is None:
        glob.append("bridge jobs unreadable: nothing is started")
    if not snap.get("autoloop_on"):
        glob.append("Autopilot mode is off (the master switch)")
    if snap.get("paid_pause"):
        glob.append(f"paid jobs paused: {snap['paid_pause']}")
    measured = snap.get("measured_credits_today")
    if measured is None:
        glob.append("today's Higgsfield spend is unreadable")
    mlim = sw.get("monthly_credit_limit")
    measured_m = snap.get("measured_credits_month")
    if mlim is not None and measured_m is None:
        glob.append("this month's Higgsfield spend is unreadable (monthly credit limit set)")
    jobs = jobs or []
    est_today, est_month = own_estimates(led, now)
    # C-MK12: the same credit arithmetic as credit_room(); a Reel job the Producer made today counts before its report lands
    mj = snap.get("measured_jobs_today")
    used_day, used_month = credits_used(measured, measured_m, est_today, est_month, reel_jobs_today(jobs, now),
                                        _unmeasured(jobs, set(mj) if isinstance(mj, (list, set, tuple)) else None, now))
    known = {j.get("job_id") for j in jobs}
    running = _running(jobs, now) + sum(1 for r in led.values() if r.get("status") == "uncertain" and r.get("job_id") not in known)
    has_ec = {ec for j in jobs for ec in (j.get("ec_ids") or [])}
    ny_today = _ny_day(now.timestamp())
    acc_keys = snap.get("account_keys") or {}
    started_acc: dict = {}
    started, out = 0, []
    wake = snap.get("wake_items") or {}
    drafts = snap.get("drafts") or {}
    p_recent = producer_jobs_recent(jobs, {r.get("job_id") for r in led.values() if isinstance(r, dict)}, now)   # prod-ready-1202
    for it in snap.get("items") or []:
        key, iid, pid = it.get("key"), item_id(it.get("key")), _pid(it)
        d = drafts.get(iid) or {}
        args = d.get("args") if d.get("complete") else None
        why = list(glob)
        hint = it.get("state_hint")
        if it.get("error"):
            why.append(f"planner error: {it['error']}")
        if it.get("done") or hint == "done":
            why.append("done")
        if it.get("held"):
            why.append(f"held: {it['held']}")
        if it.get("in_progress") or hint == "acked":
            why.append("acked / in progress")
        if it.get("job_id"):
            why.append(f"already has job {it['job_id']}")
        if hint == "queued" or it.get("next_day"):
            why.append("not ready yet" + (" (waits for the next day under the caps)" if it.get("next_day") else ""))
        w = wake.get(iid) or {}
        grace_after = None
        if w.get("state") in PRODUCER_HAS:   # prod-ready-1202: the Producer's grace, then the server starts what is still unmade
            took = producer_took(w)
            if took is None or now - took < timedelta(hours=STAGEA_GRACE_H):
                why.append(f"the Producer's wake item is {w['state']}" + (
                    f" (its last move {_iso(took)}): the server waits {STAGEA_GRACE_H} h, then starts it if it is still unmade" if took
                    else " (no time on the item)"))
            else:
                grace_after = took
                pj = p_recent.get(it.get("test_id"))
                if pj:
                    why.append(f"the Producer started a job for this Test at {_iso(datetime.fromtimestamp(pj, UTC))}: the server "
                               f"waits {STAGEA_GRACE_H} h")
        elif w.get("state") in WAKE_SKIP:
            why.append(f"the Producer's wake item is {w['state']}")
        rec = led.get(key)
        if rec:
            why.append(f"already {rec.get('status')} by the starter at {rec.get('at')}"
                       + (" (uncertain: never re-sent automatically; a person checks the bridge)" if rec.get("status") == "uncertain" else ""))
        if not args:
            why.append("no complete server draft" + (f": {d.get('skip') or ', '.join(d.get('missing') or [])}" if d else ""))
        else:
            if args.get("job_id") in known:
                why.append(f"bridge job {args['job_id']} already exists")
            ecs = [c.get("ec_id") for c in args.get("reel_cards") or [] if isinstance(c, dict)]
            if any(ec in has_ec for ec in ecs):
                why.append(f"card {ecs[0]} already has a bridge job")
        mid = (snap.get("models") or {}).get(pid)
        if not mid:
            why.append("the account belongs to no model")
        else:
            mode = (snap.get("scope") or {}).get(mid, "manual")
            if mode != "auto":
                why.append(f"{STAGE} is {mode} for {mid} (autopilot scope: only auto starts jobs)")
        mo = (snap.get("model_ok") or {}).get(key)
        if mo is not None and not mo[0]:
            why.append(f"model isolation: {mo[1]}")
        pa = (snap.get("post_allowed") or {}).get(pid)
        if pa is not None and not pa[0] and not sw.get("make_while_posting_paused"):
            why.append(f"posting guard: {pa[1]}")
        eng = snap.get("engine") or {}
        if args and eng.get("live") and (eng.get("covers") or {}).get(mid) and "wan" not in _engine(args).lower():
            why.append(f"engine rule R-ENGINE-WAN: draft engine {_engine(args)} needs a person's OK (Wan only)")
        cap = snap.get("post_cap")
        if not isinstance(cap, int) or isinstance(cap, bool) or cap <= 0:
            why.append("posting cap unreadable")
        else:
            keys = set(acc_keys.get(pid) or [pid])
            made = sum(1 for j in jobs if not j.get("image_job") and j.get("workstream") == STAGE and j.get("state") != "cancelled"
                       and str(j.get("account") or "") in keys and _ny_day(j.get("created_at") or 0) == ny_today)
            # making2-1202 SIM-3: the cap counts Reels posted or queued to post this New York day (not job starts: at the
            # measured 0.30 posted per job, 4 jobs a day filled about 1.2 of 4 slots); jobs keep a safety ceiling
            pt = snap.get("posts_today")
            if not isinstance(pt, dict):
                why.append("Reels queued to post today unreadable (post_cap_count)")
            elif sum(int(pt.get(k) or 0) for k in set(acc_keys.get(pid) or [pid]) | {pid}) >= cap:
                why.append(f"R-POST-CAP: {sum(int(pt.get(k) or 0) for k in set(acc_keys.get(pid) or [pid]) | {pid})} Reels posted or "
                           f"queued to post today for this account (cap {cap} a day)")
            ceiling = sw.get("max_jobs_per_account_day")
            ceiling = DEFAULTS["max_jobs_per_account_day"] if ceiling is None else int(ceiling)   # 0 = no jobs (an explicit stop)
            if made + started_acc.get(pid, 0) >= ceiling:
                why.append(f"job ceiling: {made + started_acc.get(pid, 0)} Production Reel jobs today for this account "
                           f"(safety ceiling {ceiling} a day)")
        if running + started >= sw.get("max_running", 0):
            why.append(f"max running: {running + started} Reel jobs not finished (max {sw.get('max_running', 0)})")
        lim = sw.get("daily_credit_limit")
        spend = used_day + started * EST_CREDITS_PER_JOB
        if lim is not None and started >= fits(lim, used_day):
            why.append(f"daily credit limit: {spend:.0f} + {EST_CREDITS_PER_JOB} (GUESS per job) would pass {lim:.0f}")
        if mlim is not None and used_month is not None:
            spend_m = used_month + started * EST_CREDITS_PER_JOB
            if started >= fits(mlim, used_month):
                why.append(f"monthly credit limit: {spend_m:.0f} + {EST_CREDITS_PER_JOB} (GUESS per job) would pass {mlim:.0f} this month")
        action = "skip" if why else "start"
        if action == "start":
            started += 1
            started_acc[pid] = started_acc.get(pid, 0) + 1
        out.append({"key": key, "item_id": iid, "account": it.get("account"), "profile_id": pid,
                    "ec_id": d.get("ec_id"), "job_id": (args or {}).get("job_id"), "action": action, "why": why,
                    "args": ({**args, "requested_via": REQUESTED_VIA} if args else None),
                    **({"grace_after": _iso(grace_after)} if grace_after else {})})
    return out


def late_job(d: dict, jobs, own: set, now: datetime) -> str | None:
    """prod-ready-1202: right before a send after the Producer's grace, the bridge read again (jobs = _read_jobs; None = unreadable):
    the reason not to send (the job id, a job holding the card, or a Producer job for the Test in the grace), else None."""
    if jobs is None:
        return "bridge jobs unreadable right before the send"
    a = d.get("args") or {}
    ecs = {str(c.get("ec_id")) for c in a.get("reel_cards") or [] if isinstance(c, dict) and c.get("ec_id")}
    for j in jobs:
        if j.get("job_id") == a.get("job_id"):
            return f"bridge job {j['job_id']} exists now"
        if ecs & set(j.get("ec_ids") or []) and j.get("state") != "cancelled":
            return f"card {sorted(ecs & set(j.get('ec_ids') or []))[0]} got bridge job {j['job_id']} meanwhile"
    pj = producer_jobs_recent(jobs, own, now).get(a.get("marketing_test"))
    if pj:
        return f"the Producer started a job for this Test at {_iso(datetime.fromtimestamp(pj, UTC))}"
    return None


# ------------------------------------------------------------------ live reads (read only) and the real sender
def gather(now: datetime) -> dict:
    """Every input of plan() from the live server, read only (the same reads as wake_events / job_draft --dry)."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import wake_events as WE
    import job_draft as JD
    snap = WE.snapshot(now=now, rvs=False, coo=False, ceo=False)
    items = WE.det_reel_job_ready(snap)
    jobs = JD.bridge_jobs(since_days=3650, strict=True)
    rep = JD.run(items, now=now, jobs=jobs if jobs is not None else None, write=False) if jobs is not None else {"drafts": {}}
    wi = (_load(ROOT / "state" / "wake_items.json", {}) or {}).get("items") or {}
    wake = {k: v for k, v in wi.items() if isinstance(v, dict) and v.get("bot") == "producer" and v.get("kind") == "reel_job"}
    try:
        import autoloop as AL
        auto_on = bool(AL.mode().get("on"))
    except Exception:  # noqa: BLE001
        auto_on = False
    models, scope, model_ok, post_allowed, acc_keys = {}, {}, {}, {}, {}
    import autopilot_scope as AS
    import model_guard as MG
    import post_switch as PS
    try:
        psw = PS.load()     # read only (allowed() would tell a person on a broken file; the same reading here, no message)
    except Exception as exc:  # noqa: BLE001
        psw = {"broken": f"{type(exc).__name__}"}
    for it in items:
        pid = _pid(it)
        h = str(it.get("account") or "").strip().lstrip("@").lower()
        acc_keys[pid] = sorted({pid, h, "@" + h} - {"", "@"})
        if pid not in models:
            try:
                models[pid] = MG.model_of(pid)
            except Exception:  # noqa: BLE001
                models[pid] = None
            if models[pid]:
                scope[models[pid]] = AS.mode_for(models[pid], STAGE)
        try:
            model_ok[it["key"]] = list(MG.ok(pid, test_id=it.get("test_id")))
        except Exception as exc:  # noqa: BLE001
            model_ok[it["key"]] = [False, f"model check failed ({type(exc).__name__})"]
        if psw.get("broken"):
            post_allowed[pid] = [False, f"post switch file {psw['broken']}"]
        elif psw.get("stopped"):
            post_allowed[pid] = [False, "all posting stopped"]
        else:
            p = next(((k, v) for k, v in (psw.get("paused") or {}).items() if k in acc_keys[pid]), None)
            post_allowed[pid] = [False, f"posting paused for {p[0]} by {p[1].get('by')}"] if p else [True, ""]
    try:
        import autopost as AP
        cap = AP.post_cap()
    except Exception:  # noqa: BLE001
        cap = None
    if cap is None:   # R-POST-CAP not live yet: the R-PACE number the capacity check really uses (4 a day per account)
        cc = _load(ROOT / "state" / "capacity_check.json", {}) or {}
        cap = cc.get("pace_per_account_day")
        if not isinstance(cap, int):
            try:
                import capacity_check as CC
                cap = int(CC.PACE_PER_ACCOUNT_DAY)
            except Exception:  # noqa: BLE001
                cap = None
    try:
        import engine_rule as ER
        eng = {"live": bool(ER.rule_live()), "covers": {m: bool(ER.covers(m)) for m in set(models.values()) if m}}
    except Exception:  # noqa: BLE001
        eng = {"live": True, "covers": {m: True for m in set(models.values()) if m}}   # unreadable = strictest reading
    try:
        import spend_caps as SC
        h = SC.credit_history(1, now=now)
        measured = float(h["days"][-1]["credits"]) if h.get("days") and not h.get("error") else None
    except Exception:  # noqa: BLE001
        measured = None
    try:
        measured_m = month_credits(SC.credit_history(now.astimezone(UTC).day, now=now), now)
    except Exception:  # noqa: BLE001
        measured_m = None
    try:   # SIM-3: Reels posted or queued per account this New York day (the posting side's own count)
        pt = posts_today_file(cap, now)
    except Exception:  # noqa: BLE001  unreadable = nothing starts on the per-account check
        pt = None
    try:   # review finding 1: which of today's jobs already have their credits reported
        mj = _read_measured(now)
    except Exception:  # noqa: BLE001
        mj = None
    return {"items": items, "drafts": rep.get("drafts") or {}, "wake_items": wake, "jobs": jobs, "autoloop_on": auto_on,
            "posts_today": pt, "measured_jobs_today": sorted(mj) if mj is not None else None,
            "paid_pause": snap.get("paid_pause"), "models": models, "scope": scope, "model_ok": model_ok,
            "post_allowed": post_allowed, "post_cap": cap, "engine": eng, "measured_credits_today": measured,
            "measured_credits_month": measured_m, "account_keys": acc_keys}


def bridge_send(args: dict):
    """The Producer's own send path: the connector tool bridge_draft_job (POST /bridge/api/jobs). Only run() calls it, only
    with the switch on. Never called by plan or by the tests."""
    if "/opt/hole-mcp/current" not in sys.path:
        sys.path.insert(0, "/opt/hole-mcp/current")
    import bridge_candidate.tools as T
    return T._dispatch("bridge_draft_job", args)


# ------------------------------------------------------------------ SIM-10 (stagea-room-1202): Stage A test Reels started by the server
# Finish item SIM-10: the server starts Stage A test Reel jobs itself inside the test credit room, so a 6-Reel batch does not wait on
# the Producer's daily pickup. MEASURED (read only, Producer MAKE_REELS wake items + bridge jobs, Nov 6 - Dec 1, 2 Reel tests):
# a test job started within 24 h on 5 of 23 hand-out days (0.22), 3.0 jobs a pickup; 12 of the 18 misses were blocks this starter
# meets too (no cards, credits under the floor, caption / Coder steps, a cost OK), 5 were the Producer's own (no answer, acked and
# nothing, worker cap, free slots unused): 5 of 10 makeable days (0.5).
# One owner per fact:
#   which Test needs Reels now  the hourly autopilot's MAKE_REELS hand-out (state/autoloop.json bot_tasks, at most HANDOUT_FRESH_H old)
#   how many may start today    credit_room(kind="test"), read in this run AFTER this run's Production sends; it counts every Reel
#                               job on the bridge today, the Producer's by hand included (the room is shared by every Test)
#   which Reels                 the Test's cards (reel workspace): one job per RV without a video that is a render (an RV that only
#                               changes the captions is an edit of its master), each through job_draft + job_preflight + the
#                               bridge contract (the 3 EC x 2 RV Stage A design)
#   never twice                 ledger key stagea:<test>:<ec>:<rv> (any status; written "uncertain" BEFORE the send) + any bridge
#                               job ever holding that RV + the job id; the Producer keeps STAGEA_GRACE_H after it is woken or takes
#                               the hand-out, or after it starts a job for the Test
# Held: run() refuses before reading anything while state/job_starter.json "on" is not true, and this part also needs "stage_a":
# true (absent = off: Production is proven first at launch). A read that fails here starts nothing (hold), with the reason.
STAGE_A_FAMILY = ("stage_a", "usr_repair", "pvr_repair")   # = autoloop.STAGE_A (R2)
STAGEA_GRACE_H = 3        # = make_reels_rewake.STALL_H (TARGET, Vincent Nov 10 lever: the server acts after ~3 h with no job)
HANDOUT_FRESH_H = 2       # the autopilot writes its hand-outs every hour; older = stale = nothing starts (TARGET)
NO_RENDER_FIELDS = {"caption_presentation"}   # an RV changing only these is its master re-captioned (the Producer: "not a second render")
STAGEA_VIA = "hole.fm job_starter (server start of a Stage A test Reel inside the test credit room, SIM-10)"


def stagea_key(test_id, ec_id, rv_id) -> str:
    return f"stagea:{test_id}:{ec_id}:{rv_id}"


def _ts(v) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def stagea_args(args: dict, ec_ids: list, n_rvs: int, changed: list) -> dict:
    """job_draft's Production draft of one card version, as the Stage A test job the bridge contract asks for: workstream stage_a,
    the Test's EC ids and RV labels (its 3 x 2 design), the version's edit axis, this one reel card. The input is not changed."""
    a = json.loads(json.dumps(args))
    plan_ = a.setdefault("plan", {})
    plan_["ecs"] = list(ec_ids)
    plan_["rvs"] = [f"RV{i}" for i in range(1, max(1, int(n_rvs)) + 1)]
    plan_["rv_edit_axis"] = "+".join(str(x) for x in changed) if changed else "straight_copy"
    a["workstream"] = "stage_a"
    a["requested_via"] = STAGEA_VIA
    return a


def plan_stagea(snap: dict, state: dict, now: datetime, started: int = 0) -> list[dict]:
    """-> one decision per Stage A card version: {key, test_id, ec_id, rv_id, account, job_id, action start|skip, why[], args}.
    Pure: reads only its arguments (gather_stagea's snapshot). started = Reel jobs this run already started elsewhere."""
    sw = state.get("switch") or dict(DEFAULTS)
    led = (state.get("ledger") or {}).get("items") or {}
    jobs = snap.get("jobs")
    glob = []
    if jobs is None:
        glob.append("bridge jobs unreadable: nothing is started")
    if not snap.get("autoloop_on"):
        glob.append("Autopilot mode is off (the master switch)")
    if snap.get("paid_pause"):
        glob.append(f"paid jobs paused: {snap['paid_pause']}")
    if snap.get("launch_hold"):
        glob.append(str(snap["launch_hold"]))
    hand = snap.get("handouts")
    if hand is None:
        glob.append(f"the autopilot's MAKE_REELS hand-outs are unreadable or older than {HANDOUT_FRESH_H} h: nothing is started")
    room = snap.get("room") if isinstance(snap.get("room"), dict) else {}
    n = room.get("n")
    if not isinstance(n, int) or isinstance(n, bool):
        glob.append(f"no test credit room number ({room.get('why') or 'no credit cap file'}): nothing is started")
        n = 0
    jobs = jobs or []
    today = now.astimezone(UTC).strftime("%Y-%m-%d")
    known = {j.get("job_id") for j in jobs}
    own = {r.get("job_id") for k, r in led.items() if str(k).startswith("stagea:") and isinstance(r, dict)}
    rv_held = {rv for j in jobs for rv in j.get("rv_ids") or []}
    ec_whole = {ec for j in jobs if not j.get("rv_ids") for ec in j.get("ec_ids") or []}
    running = _running(jobs, now) + sum(1 for r in led.values() if isinstance(r, dict) and r.get("status") in ("uncertain", "sent")
                                        and r.get("job_id") not in known and r.get("day") == today) + int(started or 0)
    recent: dict = {}
    for j in jobs:
        at = float(j.get("created_at") or 0)
        if j.get("test_id") and j.get("job_id") not in own and 0 <= now.timestamp() - at < STAGEA_GRACE_H * 3600:
            recent[j["test_id"]] = max(recent.get(j["test_id"], 0.0), at)
    tests, cards = snap.get("tests") or {}, snap.get("cards") or {}
    count, out = 0, []
    for tid in sorted(hand or {}):
        t = tests.get(tid)
        tw = list(glob)
        if not isinstance(t, dict):
            tw.append("the Test could not be read")
            t = {}
        if t.get("error"):
            tw.append(f"read error: {t['error']}")
        if t.get("stage") not in STAGE_A_FAMILY:
            tw.append(f"not a Stage A / repair Test (stage {t.get('stage')})")
        if t.get("mode") != "reels":
            tw.append(f"not a Reel Test (mode {t.get('mode')})")
        if not t.get("vertical_ok"):
            tw.append(f"vertical {t.get('vertical')} is not an approved vertical (core/verticals)")
        if t.get("closed"):
            tw.append(f"closed: {t['closed']}")
        if t.get("held"):
            tw.append(f"held: {t['held']}")
        if not t.get("model"):
            tw.append("the account belongs to no model")
        elif t.get("scope") != "auto":
            tw.append(f"stage_a is {t.get('scope')} for {t.get('model')} (autopilot scope: only auto starts jobs)")
        mo, pa = t.get("model_ok") or [False, "not checked"], t.get("post_allowed") or [False, "not checked"]
        if not mo[0]:
            tw.append(f"model isolation: {mo[1]}")
        if not pa[0]:
            tw.append(f"posting guard: {pa[1]}")
        took = _ts(t.get("producer_at"))
        if took and timedelta(0) <= now - took < timedelta(hours=STAGEA_GRACE_H):
            tw.append(f"the Producer was handed this Test at {_iso(took)}: the server waits {STAGEA_GRACE_H} h, then starts what is "
                      "still not made")
        if tid in recent:
            tw.append(f"the Producer started a job for this Test at {_iso(datetime.fromtimestamp(recent[tid], UTC))}: the server "
                      f"waits {STAGEA_GRACE_H} h")
        rows = cards.get(tid) or []
        if not rows:
            out.append({"key": f"stagea:{tid}", "test_id": tid, "ec_id": None, "rv_id": None, "account": t.get("account"),
                        "job_id": None, "action": "skip", "why": tw + ["no card version without a video"], "args": None})
            continue
        for c in rows:
            ec, rv = c.get("ec_id"), c.get("rv_id")
            key, why = stagea_key(tid, ec, rv), list(tw)
            rec = led.get(key)
            if rec:
                why.append(f"already {rec.get('status')} by the starter at {rec.get('at')}"
                           + (" (uncertain: never re-sent automatically; a person checks the bridge)" if rec.get("status") == "uncertain" else ""))
            ch = [x for x in c.get("changed") or []]
            if ch and set(ch) <= NO_RENDER_FIELDS:
                why.append(f"an edit of its master ({', '.join(ch)}): made from the master's video, never a paid render")
            if rv in rv_held or ec in ec_whole:
                why.append("a bridge job already holds this card version (never started twice; a redo belongs to the redo path)")
            d = c.get("draft") or {}
            args = d.get("args") if d.get("complete") else None
            if not args:
                why.append("no complete server draft" + (f": {'; '.join(str(v) for v in (d.get('why') or {}).values()) or ', '.join(d.get('missing') or [])}"
                                                         if d else ""))
            elif args.get("job_id") in known:
                why.append(f"bridge job {args['job_id']} already exists")
            if count >= n:
                why.append(f"test credit room: {n} test Reel job(s) fit now (credit_room kind test"
                           + (f": {room['why']}" if room.get("why") else "") + "); the rest wait for the next room")
            if running + count >= sw.get("max_running", 0):
                why.append(f"max running: {running + count} Reel jobs not finished (max {sw.get('max_running', 0)})")
            action = "skip" if why else "start"
            if action == "start":
                count += 1
            out.append({"key": key, "test_id": tid, "ec_id": ec, "rv_id": rv, "account": t.get("account"),
                        "job_id": (args or {}).get("job_id"), "action": action, "why": why, "args": args})
    return out


def _stagea_draft(JD, camp: dict, card: dict, v: dict, ec_ids: list, *, account: str, task_id, manifest: dict, cap_usd: float,
                  model_name: str, now: datetime) -> dict:
    """One card version -> its complete Stage A draft (job_draft's checks, then the Stage A shape and the bridge contract again)."""
    sc = camp.get("strategy_cluster") if isinstance(camp.get("strategy_cluster"), dict) else {}
    slot = {"test_id": camp.get("id"), "cluster_id": sc.get("id"), "cluster": f"{sc.get('id') or ''} {sc.get('label') or ''}".strip(),
            "account": account, "due": now.astimezone(UTC).strftime("%Y-%m-%d")}
    d = JD.draft_slot(slot, {**card, "variants": [v]}, task_id=task_id, manifest=manifest, cap_usd=cap_usd, model_name=model_name)
    if not d.get("args"):
        return d
    n_rvs = (camp.get("test_design") or {}).get("rvs_per_ec") if isinstance(camp.get("test_design"), dict) else None
    a = stagea_args(d["args"], ec_ids, int(n_rvs or 2), v.get("changed_fields") or [])
    missing = [m for m in d.get("missing") or [] if m != "contract"]
    why = {k: w for k, w in (d.get("why") or {}).items() if k != "contract"}
    if not missing:
        bad = JD.check_contract(a)
        if bad:
            missing.append("contract")
            why["contract"] = bad
    return {**d, "complete": not missing, "missing": missing, "why": why, "args": a}


def _launch_hold(path: Path | None = None) -> str | None:
    """safetyfix-1203: R-LAUNCH-HOLD (state/production_autorelease.json on is false). Returns reason if held, else None."""
    p = path or (ROOT / "state" / "production_autorelease.json")
    if not p.exists():
        return None
    d = _load(p, None)
    if not isinstance(d, dict):
        return "production_autorelease.json unreadable (R-LAUNCH-HOLD): Stage A held"
    if not d.get("on"):
        return "production held until launch (R-LAUNCH-HOLD: state/production_autorelease.json on is false)"
    return None


def gather_stagea(now: datetime, base: dict | None = None) -> dict:
    """Every input of plan_stagea() from the live server, read only. base = this run's gather() (Autopilot master switch, paid
    pause): the same reading, not a second one. Called after this run's Production sends, so the room counts them."""
    for p in (str(HERE), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import job_draft as JD
    base = base or {}
    snap = {"autoloop_on": bool(base.get("autoloop_on")), "paid_pause": base.get("paid_pause"),
            "launch_hold": _launch_hold(), "tests": {}, "cards": {},
            "jobs": JD.bridge_jobs(since_days=3650, strict=True), "handouts": None}
    al = _load(ROOT / "state" / "autoloop.json", None)
    lr = _ts(al.get("last_run")) if isinstance(al, dict) else None
    if lr is not None and timedelta(0) <= now - lr <= timedelta(hours=HANDOUT_FRESH_H):
        snap["handouts"] = {str(t["test_id"]): {"at": al.get("last_run"), "max_reels": t.get("max_reels")}
                            for t in al.get("bot_tasks") or [] if isinstance(t, dict) and t.get("code") == "MAKE_REELS" and t.get("test_id")}
    snap["room"] = credit_room(now, kind="test")
    if snap["launch_hold"] or not snap["handouts"] or snap["jobs"] is None:
        return snap
    import autopilot_scope as AS
    import funnels as F
    import job_exclusions as JX
    import model_guard as MG
    import post_switch as PS
    import production_autorelease as AR
    import reel_workspace as RW
    import state as S
    import slot_ready as SR   # stagea-ready-1202 ST-1: "the Test's ECs" has one owner (slot_ready.design_cards)
    import verticals as V
    rejected = SR.rejected_ecs()
    cards_all = [c for c in RW._read().get("cards") or [] if isinstance(c, dict) and c.get("id")
                 and not (c.get("workspace") or {}).get("deleted_at") and not (c.get("workspace") or {}).get("archived_at")]
    manifest = (_load(JD.MANIFEST, {}) or {}).get("items") or {}
    cap_usd = JD._cap()
    handles = {p.get("id"): p.get("ig_handle") for p in F.profiles(include_archived=True) if isinstance(p, dict)}
    try:
        psw = PS.load()
    except Exception as exc:  # noqa: BLE001
        psw = {"broken": type(exc).__name__}
    wake = list(((_load(ROOT / "state" / "wake_items.json", {}) or {}).get("items") or {}).values())
    for tid in sorted(snap["handouts"]):
        row: dict = {"error": None}
        snap["tests"][tid] = row
        try:
            camp = S.get_campaign(tid) or {}
            sc = camp.get("strategy_cluster") if isinstance(camp.get("strategy_cluster"), dict) else {}
            pid = str(camp.get("profile_id") or "")
            model = MG.model_of(pid) if pid else None
            h = str(handles.get(pid) or "").strip().lstrip("@")
            row.update(stage=camp.get("ofm_stage"), mode=camp.get("mode"), vertical=sc.get("id"),
                       vertical_ok=bool(sc.get("id")) and bool(V.is_vertical(sc.get("id"))),
                       closed=("failed" if camp.get("failed") else "archived" if camp.get("archived") else None),
                       held=JX.test_held(tid), profile_id=pid, account=("@" + h) if h else None, model=model,
                       scope=AS.mode_for(model, "stage_a") if model else None, model_ok=list(MG.ok(pid, test_id=tid)))
            keys = {pid, h, "@" + h} - {"", "@"}
            if psw.get("broken"):
                row["post_allowed"] = [False, f"post switch file {psw['broken']}"]
            elif psw.get("stopped"):
                row["post_allowed"] = [False, "all posting stopped"]
            else:
                p = next(((k, v) for k, v in (psw.get("paused") or {}).items() if k in keys), None)
                row["post_allowed"] = [False, f"posting paused for {p[0]} by {(p[1] or {}).get('by')}"] if p else [True, ""]
            mine = [i for i in wake if isinstance(i, dict) and i.get("bot") == "producer"
                    and (str(i.get("key") or "").startswith(f"todo:{tid}:MAKE_REELS:") or str(i.get("key") or "").startswith(f"oneoff:makereels-{tid}-"))]
            seen = [x for i in mine for x in (_ts(i.get("woken_at")), _ts(i.get("acked_at")), _ts((i.get("last_ack") or {}).get("at"))) if x]
            row["producer_at"] = _iso(max(seen)) if seen else None
            # ST-1 (camp_0017: EC02 rejected in Review, EC04 took its place, all 4 went into plan.ecs and the bridge's 3 x 2 contract
            # refused every version): a card a person rejected in Review with nothing posted is not one of the Test's ECs
            mycards = SR.design_cards(cards_all, tid, rejected)
            ec_ids = [str(c["id"]) for c in mycards]
            task_id = AR.task_for_test(tid)
            name = (MG.name_of(model) if model else None) or "the account's model"
            rows = []
            for c in mycards:
                for v in c.get("variants") or []:
                    if not isinstance(v, dict) or not v.get("id") or v.get("output") or v.get("published_url"):
                        continue
                    try:
                        d = _stagea_draft(JD, camp, c, v, ec_ids, account=row["account"], task_id=task_id, manifest=manifest,
                                          cap_usd=cap_usd, model_name=name, now=now)
                    except Exception as exc:  # noqa: BLE001  this version holds, with the reason
                        d = {"complete": False, "missing": ["error"], "why": {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}}
                    rows.append({"ec_id": str(c["id"]), "rv_id": str(v["id"]), "changed": list(v.get("changed_fields") or []),
                                 "draft": d})
            snap["cards"][tid] = rows
        except Exception as exc:  # noqa: BLE001  this Test holds, with the reason
            row["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return snap


def _run_stagea(sw: dict, led: dict, base: dict, rep: dict, now: datetime, dry: bool, sender, gather_stagea) -> dict:
    """The Stage A part of one run (inside run()'s lock, after the Production sends). Every failure here = nothing starts."""
    if rep.get("stopped"):
        return {"skipped": f"the run stopped before Stage A: {rep['stopped']}"}
    if not sw.get("stage_a"):
        return {"skipped": "stage_a not true in state/job_starter.json"}
    lh = _launch_hold()
    if lh:
        return {"skipped": lh}
    try:
        sa = gather_stagea(now, base)
        decisions = plan_stagea(sa, {"switch": sw, "ledger": led}, now)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Stage A read failed ({type(exc).__name__}: {str(exc)[:200]}): nothing started"}
    out = {"room": {k: (sa.get("room") or {}).get(k) for k in ("n", "why", "used_day", "daily_limit")}, "decisions": decisions,
           "sent": [], "stopped": None}
    if dry:
        return out
    for d in [x for x in decisions if x["action"] == "start"]:
        led["items"][d["key"]] = {"status": "uncertain", "kind": "stage_a", "job_id": d["job_id"], "test_id": d["test_id"],
                                  "ec_id": d["ec_id"], "rv_id": d["rv_id"], "account": d["account"], "at": _iso(now),
                                  "day": now.astimezone(UTC).strftime("%Y-%m-%d"), "est_credits": EST_CREDITS_PER_JOB}
        _save_ledger(led)                                       # recorded BEFORE the send
        try:
            res = sender(d["args"])
        except Exception as exc:  # noqa: BLE001
            rec = led["items"][d["key"]]
            rec["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            if getattr(exc, "code", None) in REFUSED_CODES:
                rec.update(status="refused", est_credits=0)
                _save_ledger(led)
                continue
            _save_ledger(led)                                   # stays uncertain: a person checks the bridge
            out["stopped"] = f"send of {d['job_id']} uncertain ({rec['error'][:120]}): run stopped"
            break
        led["items"][d["key"]].update(status="sent", result=({k: res.get(k) for k in ("job_id", "state")} if isinstance(res, dict)
                                                             else str(res)[:200]))
        _save_ledger(led)
        out["sent"].append(d["job_id"])
    return out


# ------------------------------------------------------------------ the sender
def _refusal(sw: dict) -> str | None:
    if not sw["on"]:
        return "switch off (state/job_starter.json on is not true): nothing sent"
    if sw["daily_credit_limit"] is None:
        return "no daily_credit_limit set (state/job_starter.json): nothing sent"
    return None


def run(dry: bool = True, *, sender=None, gather=None, gather_stagea=None, now: datetime | None = None, jobs_reader=None) -> dict:
    """dry=True: the plan only, nothing written or sent. dry=False: sends the planned starts one by one, each recorded
    uncertain BEFORE its send. Refuses before reading anything when the switch is off or has no credit limit.
    stagea-room-1202 SIM-10: then the Stage A test Reels inside the test credit room (rep["stagea"]; only with "stage_a": true)."""
    now = now or datetime.now(UTC)
    sw = switch()
    why = _refusal(sw)
    if why:
        return {"at": _iso(now), "refused": why, "switch": sw, "decisions": [], "sent": []}
    gather = gather or globals()["gather"]
    sender = sender or bridge_send
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / ".job_starter.lock", "a") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {"at": _iso(now), "refused": "another job_starter run holds the lock", "switch": sw, "decisions": [], "sent": []}
        led = ledger()
        snap = gather(now)
        decisions = plan(snap, {"switch": sw, "ledger": led}, now)
        rep = {"at": _iso(now), "dry": dry, "switch": sw, "decisions": decisions, "sent": [], "stopped": None}
        if dry:
            rep["stagea"] = _run_stagea(sw, led, snap, rep, now, True, sender, gather_stagea or globals()["gather_stagea"])
            return rep
        for d in [x for x in decisions if x["action"] == "start"]:
            if d.get("grace_after"):   # prod-ready-1202: the Producer had it; read the bridge again right before the send
                try:
                    late = late_job(d, (jobs_reader or _read_jobs)(now), {r.get("job_id") for r in led["items"].values()
                                                                         if isinstance(r, dict)}, now)
                except Exception as exc:  # noqa: BLE001  cannot look = not sent
                    late = f"bridge re-read failed ({type(exc).__name__})"
                if late:
                    rep.setdefault("not_sent", []).append({"key": d["key"], "why": late})
                    continue
            led["items"][d["key"]] = {"status": "uncertain", "job_id": d["job_id"], "ec_id": d["ec_id"], "account": d["account"],
                                      "at": _iso(now), "day": now.astimezone(UTC).strftime("%Y-%m-%d"),
                                      "est_credits": EST_CREDITS_PER_JOB,
                                      **({"after_producer": d["grace_after"]} if d.get("grace_after") else {})}
            _save_ledger(led)                                   # recorded BEFORE the send
            try:
                res = sender(d["args"])
            except Exception as exc:  # noqa: BLE001
                code = getattr(exc, "code", None)
                rec = led["items"][d["key"]]
                rec["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                if code in REFUSED_CODES:
                    rec["status"] = "refused"
                    rec["est_credits"] = 0
                    _save_ledger(led)
                    continue
                _save_ledger(led)                               # stays uncertain: a person checks the bridge
                rep["stopped"] = f"send of {d['job_id']} uncertain ({rec['error'][:120]}): run stopped"
                break
            result = {k: res.get(k) for k in ("job_id", "state")} if isinstance(res, dict) else str(res)[:200]
            led["items"][d["key"]].update(status="sent", result=result)
            _save_ledger(led)
            rep["sent"].append(d["job_id"])
        rep["stagea"] = _run_stagea(sw, led, snap, rep, now, False, sender, gather_stagea or globals()["gather_stagea"])
        return rep


def _summary(decisions: list) -> dict:
    import collections
    import re
    reasons = collections.Counter()
    for d in decisions:
        for w in d["why"]:
            reasons[re.sub(r"\b(job|card) \S+", r"\1 ...", w.split(" (")[0].split(":")[0])[:80]] += 1
    return {"items": len(decisions), "would_start": sum(1 for d in decisions if d["action"] == "start"),
            "skip_reasons": dict(reasons.most_common())}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "plan"
    now = datetime.now(UTC)
    if cmd == "plan":
        sw = switch()
        snap = gather(now)
        try:
            led = ledger()
        except RuntimeError as exc:
            led = {"items": {}, "error": str(exc)}
        ds = plan(snap, {"switch": sw, "ledger": led}, now)
        print(json.dumps({"at": _iso(now), "switch": sw, "run_would": _refusal(sw) or "send the 'start' items below",
                          "est_credits_per_job": f"{EST_CREDITS_PER_JOB} (GUESS)", "measured_credits_today": snap.get("measured_credits_today"),
                          "measured_credits_month": snap.get("measured_credits_month"),
                          "summary": _summary(ds),
                          "decisions": [{k: v for k, v in d.items() if k != "args"} for d in ds]}, indent=1, ensure_ascii=False, default=str))
        return 0
    if cmd == "run":
        rep = run(dry="--dry" in argv)
        rep["decisions"] = [{k: v for k, v in d.items() if k != "args"} for d in rep.get("decisions") or []]
        if isinstance(rep.get("stagea"), dict) and rep["stagea"].get("decisions"):
            rep["stagea"]["decisions"] = [{k: v for k, v in d.items() if k != "args"} for d in rep["stagea"]["decisions"]]
        print(json.dumps(rep, indent=1, ensure_ascii=False, default=str))
        return 0
    if cmd == "stagea":   # stagea-room-1202 SIM-10: read only, what the Stage A part would start now and why the rest wait
        sw = switch()
        sa = gather_stagea(now, gather(now))
        try:
            led = ledger()
        except RuntimeError as exc:
            led = {"items": {}, "error": str(exc)}
        ds = plan_stagea(sa, {"switch": sw, "ledger": led}, now)
        print(json.dumps({"at": _iso(now), "switch": sw, "stage_a_would": "start the 'start' items below" if sw["on"] and sw["stage_a"]
                          else "nothing (state/job_starter.json on and stage_a must both be true)",
                          "room": {k: (sa.get("room") or {}).get(k) for k in ("n", "why", "used_day", "daily_limit")},
                          "handouts": sa.get("handouts"), "summary": _summary(ds),
                          "decisions": [{k: v for k, v in d.items() if k != "args"} for d in ds]}, indent=1, ensure_ascii=False, default=str))
        return 0
    print("usage: python -m core.job_starter plan | run [--dry] | stagea")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
