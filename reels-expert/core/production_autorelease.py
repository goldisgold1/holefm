"""v239 Production auto-release (task_v239). Owner rule, Vincent (CEO), 2026-10-29 14:08 ICT: "Yes" to
  "each week, every Production cluster gets its planned Reels (weekly plan, 2 per cluster per account) made automatically from the
   newest scraped sources without asking the CEO. Each Reel still goes through the existing audit + US-fit check before posting; a
   Reel that fails does not post and is re-queued for the Producer to redo."

What this module does (no LLM, no job is drafted here: the Producer bot drafts each job through bridge_draft_job as before):
  rule()            the rule record (state/production_autorelease.json; missing / on=false = the pre-v239 behaviour)
  headroom()        how many new jobs fit today under Vincent's caps ($50/day, 50 jobs/day (R-JOBS), R4 month) as the bridge counts them
                    (UTC day, each job's projected cost = its plan cap_usd); the rest of the plan waits for the next day
  newest_sources()  a cluster's usable library sources (core/source_supply: US-fit >= min, uses left), newest post first (the
                    Instagram shortcode carries the post time)
  task_for_test()   the HoleOS (Self) task a Test's jobs file under (the job's task_id): the newest OPEN Self task made for it
                    (job ticket, then old weekly card), else None (stagea-task-1202); ticket_tests() = the Tests with a job ticket
  cards()           CEO cards this rule makes obsolete (a "send these Production jobs?" ask for an active, unheld Production
                    Test) -> solved by rule; PB-C312E3B207 (C2, held by Vincent) re-worded to the hold question
  record()          the rule in the native audit (state/auto_triage_audit.jsonl) with the owner's words and time, once
core/wake_events.py uses rule/headroom/newest_sources/task_for_test in the weekly plan (reel_job_ready, reel_redo); holds are read
there exactly as before and never lifted here.

  python3 core/production_autorelease.py --status      rule, today's headroom, the newest sources per Production cluster
  python3 core/production_autorelease.py --apply       record the rule (once) + close / re-word the CEO cards (idempotent)
  python3 core/production_autorelease.py --apply --dry what --apply would do; writes nothing
  python3 core/production_autorelease.py --archive-blocked [--dry]   mk1127: archive bridge jobs blocked 72 h+ (bridge API, cap 50)"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
RULE = STATE / "production_autorelease.json"
ICT = ZoneInfo("Asia/Bangkok")
UTC = timezone.utc
RULE_ID = "PAR-v239"
OWNER_WORDS = {"who": "Vincent (CEO)", "at_ict": "2026-10-29 14:08 ICT", "text": "Yes",
               "to": "Each week, every Production cluster gets its planned Reels (weekly plan, 2 per cluster per account) made "
                     "automatically from the newest scraped sources without asking the CEO. Each Reel still goes through the "
                     "existing audit + US-fit check before posting; a Reel that fails does not post and is re-queued for the "
                     "Producer to redo."}
DEFAULTS = {"v": 1, "on": False, "rule_id": RULE_ID, "est_job_usd": 20.0, "sources_per_item": 3, "redo_grace_h": 6,
            "redo_max_per_slot": 2,
            # v247 (task_v247): Mon + Thu planned batches (core/production_batches); off = the v239 weekly drip
            "batch_mode": False, "redo_reserve": 1, "fresh_only_clusters": [], "est_mode": "plan_cap", "est_floor_usd": 2.0}
BATCH_WORDS = [
    {"who": "Vincent (CEO)", "at": "CDT 2026-10-29 12:31",
     "text": "We should make reels every half a week in batch for productions the test r plans productioms r plan as well"},
    {"who": "Vincent (CEO)", "at": "CDT 2026-10-29 12:30", "text": "Yes raise the cap to 14 jobs today only",
     "note": "one-off applied by the COS (auto-revert to 8 at 2026-10-30 00:00:30 UTC); v247 changes no cap value"},
    {"who": "Vincent (CEO)", "at": "2026-10-27", "text": "C5 only from fresh sources", "note": "as quoted in task_v247 item 4"}]
HELD_PB = "PB-C312E3B207"
HELD_TEXT = {
    "title": "C2 is held by you. Lift the hold?",
    "asks_for": ["Lift now: C2's weekly Reels are made automatically from the newest C2 sources, like every Production cluster",
                 "Keep held until more C2 sources: nothing is made for C2; ask again when C2 has fresh judged sources",
                 "Drop C2: C2 leaves Production on @scarlett.isz.rose; its held Reels (b1-b6) are never sent"],
    "recommendation": "Lift now (option 1): the Producer picks widget you asked for on Oct 29 09:02 ICT is live (v235) and C2 has "
                      "{usable} usable sources; each Reel still passes the audit + US-fit check before it posts.",
    "details": ("What happened: your rule (Oct 29 14:08 ICT, \"Yes\"): every Production cluster gets its weekly Reels (2 per cluster "
                "per account) made automatically from the newest scraped sources, without asking you. C2 (Test 15, "
                "@scarlett.isz.rose) is held by you (\"paused by Vincent\"), so nothing is made for it: b1-b6 stay unsent and C2's 2 "
                "Reels this week wait. Lifting a hold is yours only. Earlier answer (Oct 29 09:02 ICT): \"Wait until we finish all "
                "the dashboard and theres a widge tto see what the Producer pick\".\n"
                "What changes: lift now = from the next wake C2 gets its 2 Reels a week like C5 (inside $50/day and 50 jobs/day (R-JOBS)); "
                "keep held = nothing changes until you answer again; drop C2 = C2 is taken out of Production."),
}
SEND_RE = re.compile(r"\b(send|release|launch|make|start)\b.{0,60}\bproduction (reel )?jobs?\b|\bproduction (reel )?jobs?\b.{0,40}\b(send|now|go)\b", re.I)
_SC = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
IG_EPOCH_MS = 1314220021721


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def rule() -> dict:
    r = dict(DEFAULTS)
    d = _load(RULE, None)
    if isinstance(d, dict):
        r.update(d)
    return r


def write_rule(on: bool = True, by: str = "v239 deploy") -> dict:
    d = {**rule(), "on": bool(on), "rule_id": RULE_ID, "owner_words": OWNER_WORDS, "set_at": _iso(_now()), "set_by": by,
         "text": OWNER_WORDS["to"], "holds": "kept: a paused / blocked Production Test or cluster stays held; lifting is owner-only",
         "caps": "Vincent's spend caps ($50/day, 50 jobs/day (R-JOBS), R4 month) as the bridge counts them; overflow waits for the next day"}
    tmp = RULE.with_name(RULE.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, RULE)
    return d


# ------------------------------------------------------------------ caps headroom (the bridge's own arithmetic)
_EST: dict = {}


def measured_job_usd(now: datetime | None = None, st: dict | None = None) -> tuple[float, str]:
    """v247: what a Reel job really costs on the spend ledgers (factory reports + WaveSpeed ledger + Kling month), last 30 days /
    jobs in those days, floored at est_floor_usd and never above the plan cap. Fewer than 10 jobs = the plan cap. Cached 10 min."""
    now = now or _now()
    r = rule()
    cap, floor = float(r.get("est_job_usd") or 20.0), float(r.get("est_floor_usd") or 2.0)
    k = int(now.timestamp() // 600)
    if _EST.get("k") == k:
        return _EST["v"]
    v = (cap, "plan cap (not measured)")
    try:
        import money as MO
        import spend_caps as SC
        t30 = (now - timedelta(days=30)).timestamp()
        db = sqlite3.connect(f"file:{SC.QUEUE_DB}?mode=ro", uri=True, timeout=5)
        try:
            n = int(db.execute("select count(*) from jobs where created_at >= ?", (t30,)).fetchone()[0])
        finally:
            db.close()
        months = sorted({now.astimezone(UTC).strftime("%Y-%m"), (now - timedelta(days=30)).astimezone(UTC).strftime("%Y-%m")})
        spend = float(MO.factory_spend(t30) or 0) + sum(float(MO.ledger_spend(m) or 0) for m in months)
        spend += float(((st or {}).get("kling") or {}).get("month_usd_est") or 0)
        if n >= 10:
            v = (round(min(cap, max(floor, spend / n)), 2),
                 f"measured: ${spend:.2f} over {n} jobs in 30 days (floor ${floor:g}, never above the ${cap:g} plan cap)")
    except Exception as exc:  # noqa: BLE001
        v = (cap, f"plan cap (measure failed: {type(exc).__name__})")
    _EST.update(k=k, v=v)
    return v


def headroom(now: datetime | None = None, est_job_usd: float | None = None) -> dict:
    """{n, jobs_left, usd_left, why, resets_ict}: new Reel jobs that still fit today. Unreadable caps = 0 (the bridge then refuses
    every paid job too: "spend check unavailable"). v247: the bridge admits a job when spend so far + THAT job's plan cap fits
    (server.py _spend_caps); with est_mode "measured" the jobs after the first are counted at their measured cost, the first one
    needs the full plan cap free. Cap values are read, never changed."""
    now = now or _now()
    cap_usd = float(est_job_usd if est_job_usd is not None else rule()["est_job_usd"])
    est = cap_usd
    reset = (now.astimezone(UTC) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    out = {"resets_ict": reset.astimezone(ICT).strftime("%a %H:%M ICT"), "est_job_usd": est}
    try:
        import spend_caps as SC
        st = SC.status()
    except Exception as exc:  # noqa: BLE001
        return {**out, "n": 0, "why": f"spend caps unreadable ({type(exc).__name__})"}
    caps = st.get("caps") or {}
    if st.get("blocked") and not caps:
        return {**out, "n": 0, "why": "; ".join(map(str, st.get("blocked")))[:200]}
    if rule().get("est_mode") == "measured":
        est, how = measured_job_usd(now, st)
        out.update(est_job_usd=est, est_how=how, cap_usd=cap_usd)
    out["caps"] = {k: caps.get(k) for k in ("jobs_per_day", "daily_usd", "monthly_usd")}
    jl = int(caps.get("jobs_per_day") or 0) - int(st.get("jobs_today") or 0) if caps.get("jobs_per_day") else 99
    dl = float(caps.get("daily_usd") or 0) - float(st.get("today_usd") or 0) if caps.get("daily_usd") else 1e9
    ml = float(caps.get("monthly_usd") or 0) - float(st.get("month_usd") or 0) if caps.get("monthly_usd") else 1e9
    def _by(usd_left: float) -> int:
        if est <= 0:
            return 99
        if est >= cap_usd:
            return int(usd_left // est)
        return 0 if usd_left < cap_usd else 1 + int((usd_left - cap_usd) // est)
    by_usd = _by(min(dl, ml))
    n = max(0, min(jl, by_usd))
    out["per_day_usd_jobs"] = _by(min(float(caps.get("daily_usd") or 0) or 1e9, ml))   # v247: a fresh server day, for the batch split
    why = None
    if n <= 0:
        why = (f"daily job cap reached ({st.get('jobs_today')}/{caps.get('jobs_per_day')})" if jl <= 0 else
               f"spend cap: ${max(0.0, min(dl, ml)):.2f} left today, a job is planned at up to ${est:g}")
    # making2-1202 C-MK12: the job starter's Higgsfield credit caps (150 a day, 4,000 a month, DELEGATION #9) rule this path too.
    # One owner: core/job_starter.credit_room (state/job_starter.json); read here, never copied.
    cr = credit_room(now)
    out["credits"] = cr
    if cr.get("n") is not None:
        out["per_day_credit_jobs"] = cr.get("per_day")
        if int(cr["n"]) < n:
            n = max(0, int(cr["n"]))
            if n <= 0:
                why = cr.get("why") or "credit cap reached"
    return {**out, "n": n, "jobs_left": jl, "usd_left": round(min(dl, ml), 2), "why": why}


def credit_room(now: datetime) -> dict:
    """The job starter's credit room (read only). It cannot be read = nothing is released (n 0)."""
    try:
        import job_starter as JS
        return JS.credit_room(now)
    except Exception as exc:  # noqa: BLE001
        return {"n": 0, "per_day": 0, "why": f"credit cap unreadable ({type(exc).__name__}): nothing is released"}


# ------------------------------------------------------------------ newest sources
def shortcode_time(code: str) -> datetime | None:
    """Instagram shortcode -> media id -> post time (id >> 23 = ms since IG's epoch). None for a code that is not one."""
    c = str(code or "")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{9,12}", c):
        return None
    n = 0
    for ch in c:
        n = n * 64 + _SC.index(ch)
    ms = (n >> 23) + IG_EPOCH_MS
    try:
        d = datetime.fromtimestamp(ms / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None
    return d if datetime(2012, 1, 1, tzinfo=UTC) < d < datetime(2100, 1, 1, tzinfo=UTC) else None


def _supply() -> dict:
    return (_load(STATE / "source_supply.json", {}) or {}).get("clusters") or {}


def newest_sources(cluster_id: str, exclude=(), k: int | None = None, supply: dict | None = None, fresh_only: bool = False,
                   model: str | None = None, account: str | None = None) -> list[str]:
    """The cluster's usable sources (source_supply usable_ids: US-fit >= min, uses left; flagged / unavailable ones are never in
    it), newest post first; exclude = sources already handed to another open item this week. v247 fresh_only: never-used ones only
    (use_count 0; Vincent 2026-10-27: C5 only from fresh sources). peerpos-1210: when model is passed, soft-prioritize proven
    sources from high-performing peer-positioned creators after unused R-PERSON-PICKs (never excludes any source)."""
    k = int(k or rule()["sources_per_item"])
    _LEGACY_MERGE_V7V8 = {"V-7": "C2", "V-8": "C5", "C2": "V-7", "C5": "V-8"}
    _sup_all = supply if supply is not None else _supply()
    _cid_u = str(cluster_id or "").upper()
    c = _sup_all.get(_cid_u) or {}
    _alt_k = _LEGACY_MERGE_V7V8.get(_cid_u)
    _alt_c = _sup_all.get(_alt_k) if _alt_k else None
    uses = dict((_alt_c or {}).get("uses") or {})
    uses.update(c.get("uses") or {})
    _raw_ids = list(c.get("usable_ids") or [])
    if isinstance(_alt_c, dict):
        _seen_u = set(_raw_ids)
        _raw_ids.extend([x for x in (_alt_c.get("usable_ids") or []) if x not in _seen_u])
    ids = [s for s in _raw_ids if s not in set(exclude) and (uses.get(s) or {}).get("uses_remaining", 1) > 0
           and (not fresh_only or int((uses.get(s) or {}).get("use_count") or 0) == 0)]
    ids.sort(key=lambda s: shortcode_time(s) or datetime(2000, 1, 1, tzinfo=UTC), reverse=True)
    picks = set(c.get("picks") or [])   # R-PERSON-PICK: a pick nobody made yet comes first
    if model:
        try:
            import peer_positioning as _PP
            # acctpersona-1210: pass optional account override for per-account Persona split-testing
            ids = _PP.sort_sources_for_model(ids, model, picks=picks, uses=uses, account=account)
            return ids[:k]
        except Exception:  # noqa: BLE001
            pass
    ids.sort(key=lambda s: not (s in picks and not int((uses.get(s) or {}).get("use_count") or 0)))
    return ids[:k]


# ------------------------------------------------------------------ the job's HoleOS task
CLOSED_TASK = ("done", "cancelled", "canceled", "archived")   # what the bridge refuses at claim time (server.py / worker.py), any case
TICKET_STAGES = ("stage_a", "usr_repair", "pvr_repair", "production")   # job_starter.STAGE_A_FAMILY + Production


def ticket_tests(camps=None) -> dict:
    """stagea-task-1202 ST-3: {Test id: name} of the Tests whose Reels the machine still makes (Stage A, a repair or Production; a
    Reel Test with no end, not failed or archived, no verdict). Each gets its own open HoleOS task: dashboard/task_sync.self_gate
    sends a job ticket row for it. camps None = state/campaigns.json."""
    if camps is None:
        d = _load(STATE / "campaigns.json", {}) or {}
        camps = d.get("campaigns") if isinstance(d, dict) else d
        camps = list(camps.values()) if isinstance(camps, dict) else (camps or [])
    return {str(c["id"]): str(c.get("name") or c.get("label") or c["id"]) for c in camps
            if isinstance(c, dict) and c.get("id") and c.get("ofm_stage") in TICKET_STAGES
            and c.get("mode") != "carousels" and c.get("evidence_domain", "reel") in (None, "reel")
            and not (c.get("end") or c.get("failed") or c.get("archived"))
            and not (((c.get("qualification_read") or {}).get("decision") or {}).get("value"))}


def ticket_row_id(test_id: str) -> str:
    """The feed id of a Test's job ticket: its own key, never the Test's weekly card (whose Self copy, if any, is closed since
    R-ONE-SCHEDULER), so Self's import makes a NEW task (ref plan:<this id>)."""
    return "jt_" + str(test_id)


def _copy(row_id: str, cache: dict) -> dict:
    key = "self:" + row_id
    if key not in cache:
        sc: dict = {}
        try:
            import problem_links as PL
            for own in ("ceo", "coo"):                  # Vincent's Self, then Elle's
                sc = PL.self_copy(own, row_id) or {}
                if sc.get("id"):
                    break
        except (Exception, sqlite3.Error):  # noqa: BLE001
            sc = {}
        cache[key] = {"id": sc.get("id"), "status": sc.get("status")}
    return cache[key]


def _copies(test_id: str, cache: dict | None) -> list[dict]:
    """The Self tasks made for a Test, newest kind first: its job ticket, then its old weekly card (id = work_planning._source_id,
    the same for a stored card and a planner seed). Any status."""
    cache = cache if cache is not None else {}
    try:
        import work_planning as WP
        card = WP._source_id("test:" + str(test_id))
    except Exception:  # noqa: BLE001
        card = None
    return [_copy(ticket_row_id(test_id), cache)] + ([_copy(card, cache)] if card else [])


def own_tasks_for_test(test_id: str, cache: dict | None = None) -> list[str]:
    """Every Self task made for the Test (job ticket, old weekly card), whatever the status. Which Test a job's task names
    (handoff_rescue.job_tests) uses this: a closed copy still names its Test."""
    return [c["id"] for c in _copies(test_id, cache) if c.get("id")]


def task_for_test(test_id: str, cache: dict | None = None) -> str | None:
    """The HoleOS task a job of this Test files under (bridge_draft_job task_id): the newest OPEN Self task made for it (its job
    ticket first, then its old weekly card), else None and nothing is drafted (never a done / cancelled / archived task, any case:
    the bridge refuses those when a job is claimed, server.py task_check / worker.py _check_task; it copies the task's test_id onto
    the job at draft, so the Test's own task always matches). stagea-task-1202 ST-3: since R-ONE-SCHEDULER (Vincent 2026-11-07
    "Yes please remove any legacy shit") every weekly-card copy is closed; task_sync.self_gate sends each ticket_tests() Test a job
    ticket row of its own (open, no date: Self files a new Backlog task, no calendar event, no row on his day)."""
    for c in _copies(test_id, cache):
        if c.get("id") and str(c.get("status") or "").strip().lower() not in CLOSED_TASK:
            return c["id"]
    return None

# ------------------------------------------------------------------ CEO cards + audit
def _production_tests() -> dict:
    import wake_events as WE
    sn = WE.snapshot({}, {}, None, rvs=False, coo=False, ceo=False)
    return {r["test_id"]: r for r in sn["production"]}, sn


def cards(dry: bool = False, now: datetime | None = None) -> dict:
    """Close the CEO asks this rule makes obsolete; re-word the held C2 ask. Idempotent."""
    import problems as PB
    now = now or _now()
    prod, sn = _production_tests()
    d = PB._read()
    out = {"closed": [], "reworded": [], "kept_held": [], "dry": dry}
    for p in d.get("problems") or []:
        if p.get("owner") != "ceo" or p.get("status") not in ("open", "parked"):
            continue
        if p["id"] == HELD_PB:
            continue
        tid = (p.get("links") or {}).get("test_id")
        if not (SEND_RE.search(str(p.get("title") or "")) and tid in prod):
            continue
        r = prod[tid]
        if r.get("hold") or r.get("excluded") or sn.get("paid_pause"):
            out["kept_held"].append(p["id"])
            continue
        out["closed"].append(p["id"])
        if not dry:
            note = (f"Closed by Vincent's rule {RULE_ID} (Oct 29 14:08 ICT, \"Yes\"): Production clusters get their weekly Reels made "
                    f"automatically, no CEO ask. {r.get('cluster_id')} on {r.get('account')} is active and not held.")
            PB.update(p["id"], action="solve", by="production_autorelease", note=note)
            PB.audit("rule_close", p["id"], RULE_ID, note, "production_autorelease", before="open", after="solved")
    p = PB._find(d, HELD_PB)
    if p and p.get("status") in ("open", "parked") and p.get("title") != HELD_TEXT["title"]:
        out["reworded"].append(HELD_PB)
        if not dry:
            _reword(PB, p, now)
    return out


def _reword(PB, p0: dict, now: datetime) -> None:
    usable = (_supply().get("C2") or {}).get("usable") or "its"
    before = p0.get("title")
    with PB._Locked():
        d = PB._read()
        p = PB._find(d, HELD_PB)
        p["title_before_v239"] = p.get("title_before_v239") or p.get("title")
        p.update(title=HELD_TEXT["title"], asks_for=list(HELD_TEXT["asks_for"]), details=HELD_TEXT["details"],
                 recommendation=HELD_TEXT["recommendation"].format(usable=usable), kind="decision", updated_at=PB._now())
        p.setdefault("history", []).append({"at": PB._now(), "action": "reword", "by": "production_autorelease",
                                            "note": f"{RULE_ID}: C2 is held; the ask is now the hold question"})
        PB._write(d)
    PB.audit("rule_reword", HELD_PB, RULE_ID, f"C2 held by Vincent: '{before}' -> '{HELD_TEXT['title']}'", "production_autorelease")
    card = (p0.get("links") or {}).get("weekly_task_id")
    if card:                                    # the problem's board card (v230 link) carries the same question
        try:
            import problem_links as PL
            import work_planning as WP
            PL._apply(WP, "update", task_id=card, patch={"title": "Needs Vincent: " + HELD_TEXT["title"],
                                                         "details": (HELD_TEXT["details"] + "\nOptions: " + " / ".join(HELD_TEXT["asks_for"])
                                                                     + f"\nProblem {HELD_PB} (Problems list, Vincent (CEO)).")[:7000]},
                      request_id=f"v239-reword-{HELD_PB}", reason=f"v239 {RULE_ID}: C2 held -> hold question")
        except Exception as exc:  # noqa: BLE001
            PB.audit("rule_reword_card_failed", str(card), RULE_ID, f"{type(exc).__name__}: {str(exc)[:200]}", "production_autorelease")


def record(dry: bool = False) -> dict | None:
    """The rule in the native audit, once (state/auto_triage_audit.jsonl)."""
    import problems as PB
    for row in PB.audit_rows(since_h=24 * 365):
        if row.get("action") == "owner_rule" and row.get("item") == RULE_ID:
            return None
    if dry:
        return {"would": "owner_rule " + RULE_ID}
    return PB.audit("owner_rule", RULE_ID, "owner rule (Vincent)",
                    f"{OWNER_WORDS['who']}, {OWNER_WORDS['at_ict']}: \"{OWNER_WORDS['text']}\" to: {OWNER_WORDS['to']}",
                    "v239", after={"on": True, "file": "state/production_autorelease.json"},
                    note="Holds kept (owner-only lift); caps $50/day + 50 jobs/day (R-JOBS), overflow next day; failed Reels re-queued (reel_redo).")


def status(now: datetime | None = None) -> dict:
    now = now or _now()
    prod, _ = _production_tests()
    sup = _supply()
    return {"rule": {k: v for k, v in rule().items() if k != "owner_words"}, "headroom": headroom(now),
            "production": [{"test_id": t, "cluster": r["cluster_id"], "account": r["account"], "held": bool(r["hold"] or r["excluded"]),
                            "task_id": task_for_test(t), "newest_sources": [(s, (shortcode_time(s) or now).date().isoformat())
                                                                             for s in newest_sources(r["cluster_id"], supply=sup)]}
                           for t, r in prod.items()]}


# ------------------------------------------------------------------ mk1127: blocked bridge jobs off the board
# Vincent 2026-11-27 "Yes, fix all": 37 bridge jobs sat blocked with no way out (oldest Nov 7) and the Producer kept reading them.
# The bridge's own archive call (POST /bridge/api/jobs/<id>/archive, the connector's bridge_archive_job; "blocked" is a finished
# state there) moves a job off the live board into Weeks. Never a direct DB write. Idempotent, capped, dry-run first.
BLOCKED_AGE_H = 72
ARCHIVE_CAP = 50
ARCHIVE_LOG = STATE / "bridge_archive_log.jsonl"
BRIDGE_BASE = "http://127.0.0.1:8812"
BRIDGE_TOKEN = Path("/etc/dot-bridge/dot.token")


def _blocked_jobs() -> list[dict]:
    """Blocked bridge jobs not archived yet (read-only on the bridge queue)."""
    import wake_events as WE
    if not WE.QUEUE_DB.exists():
        return []
    db = WE._ro(WE.QUEUE_DB)
    try:
        rows = db.execute("select job_id, state, created_at, updated_at, archived_at, result from jobs "
                          "where state = 'blocked' and archived_at is null").fetchall()
    finally:
        db.close()
    return [{"job_id": r[0], "state": r[1], "created_at": r[2], "updated_at": r[3], "archived_at": r[4], "result": r[5]} for r in rows]


def _block_reason(result) -> str:
    """The reason the job gave when it blocked: its reason code + the first lines of its report."""
    try:
        r = json.loads(result) if isinstance(result, (str, bytes)) else (result or {})
    except ValueError:
        r = {"details": str(result)}
    r = r if isinstance(r, dict) else {"details": str(r)}
    lines = [x.strip(" #*-\t") for x in str(r.get("details") or r.get("summary") or "").splitlines()]
    lines = [x for x in lines if x and not x.lower().startswith(("job:", "date:"))]
    why = " ".join(x for x in [str(r.get("reason") or "").strip()] + lines[:2] if x)
    return re.sub(r"\s+", " ", why)[:200] or "no reason given"


def _bridge_archive(job_id: str, by: str) -> tuple[int, dict]:
    """POST /bridge/api/jobs/<id>/archive with the bridge's dot token (as core/story_image_feed sends jobs). Token never printed."""
    import urllib.error
    import urllib.parse
    import urllib.request
    tok = BRIDGE_TOKEN.read_text(encoding="utf-8").strip()
    req = urllib.request.Request(f"{BRIDGE_BASE}/bridge/api/jobs/{urllib.parse.quote(job_id, safe='')}/archive", method="POST",
                                 data=json.dumps({"by": by}).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def archive_blocked(dry: bool = True, now: datetime | None = None, cap: int = ARCHIVE_CAP, min_age_h: float = BLOCKED_AGE_H,
                    jobs=None, post=None, log=None) -> dict:
    """Archive bridge jobs blocked min_age_h+ (by the time they blocked), oldest first, at most cap (<= 50) per run. Each one is
    logged (state/bridge_archive_log.jsonl) with the reason the job gave. Dry = the list only."""
    now = now or _now()
    log = Path(log) if log else ARCHIVE_LOG
    post = post or _bridge_archive
    cap = max(0, min(int(cap), ARCHIVE_CAP))
    cut = now.timestamp() - float(min_age_h) * 3600
    rows = [j for j in (jobs or _blocked_jobs)() if j.get("state") == "blocked" and not j.get("archived_at")
            and float(j.get("updated_at") or j.get("created_at") or 0) <= cut]
    rows.sort(key=lambda j: (float(j.get("updated_at") or j.get("created_at") or 0), str(j["job_id"])))
    picks = [{"job_id": j["job_id"], "reason": _block_reason(j.get("result")),
              "blocked_at": _iso(datetime.fromtimestamp(float(j.get("updated_at") or j.get("created_at") or 0), UTC))}
             for j in rows[:cap]]
    out = {"dry": dry, "eligible": len(rows), "cap": cap, "min_age_h": min_age_h}
    if dry:
        return {**out, "would_archive": picks}
    done, other = [], []
    for p in picks:
        by = f"hole.fm cleanup mk1127: blocked {int(min_age_h)} h+ (since {p['blocked_at']}): {p['reason']}"[:300]
        try:
            code, body = post(p["job_id"], by)
        except Exception as exc:  # noqa: BLE001  one failed call never stops the run
            code, body = 0, {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
        res = "archived" if code == 200 else "refused" if code in (404, 409) else "error"
        row = {"at": _iso(now), **p, "result": res, "code": code,
               **({"archived_at": (body or {}).get("archived_at")} if res == "archived" else {"error": str((body or {}).get("error"))[:200]})}
        with log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        (done if res == "archived" else other).append(row)
    return {**out, "archived": done, "not_archived": other}


def write_batch_rule(on: bool = True, by: str = "v247 deploy") -> dict:
    """v247: switch the Mon + Thu planned batches on (or off = the v239 weekly drip). Caps are not touched."""
    d = {**rule()}
    d.update(batch_mode=bool(on), redo_reserve=1, fresh_only_clusters=["C5"] if on else [], est_mode="measured" if on else "plan_cap",
             est_floor_usd=2.0, batch_owner_words=BATCH_WORDS, batch_set_at=_iso(_now()), batch_set_by=by,
             batch_text=("Production Reels are made in two planned batches a week: Monday and Thursday at the server-day start (00:00 UTC = "
                         "07:00 ICT); each covers half a week of the factory plan (Mon 3 days, Thu 4 days) minus Reels already made / "
                         "queued for that window. Caps unchanged; a spilling batch keeps 1 job a day free for a redo and goes on the next "
                         "server day."))
    tmp = RULE.with_name(RULE.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, RULE)
    return d


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry" in a
    if "--batch-on" in a or "--batch-off" in a:
        r = write_batch_rule("--batch-on" in a, by="v247 deploy (F.M-2)")
        print(json.dumps({k: r.get(k) for k in ("batch_mode", "redo_reserve", "fresh_only_clusters", "est_mode", "batch_set_at")}))
        return 0
    if "--archive-blocked" in a:   # mk1127: bridge jobs blocked 72 h+ -> archived through the bridge API (--dry = list only)
        r = archive_blocked(dry=dry)
    elif "--apply" in a:
        r = {"audit": record(dry), "cards": cards(dry)}
    else:
        r = status()
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
