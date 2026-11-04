"""v239 Production auto-release (task_v239). Owner rule, Vincent (CEO), 2026-10-29 14:08 ICT: "Yes" to
  "each week, every Production cluster gets its planned Reels (weekly plan, 2 per cluster per account) made automatically from the
   newest scraped sources without asking the CEO. Each Reel still goes through the existing audit + US-fit check before posting; a
   Reel that fails does not post and is re-queued for the Producer to redo."

What this module does (no LLM, no job is drafted here: the Producer bot drafts each job through bridge_draft_job as before):
  rule()            the rule record (state/production_autorelease.json; missing / on=false = the pre-v239 behaviour)
  headroom()        how many new jobs fit today under Vincent's caps ($50/day, 8 jobs/day, R4 month) as the bridge counts them
                    (UTC day, each job's projected cost = its plan cap_usd); the rest of the plan waits for the next day
  newest_sources()  a cluster's usable library sources (core/source_supply: US-fit >= min, uses left), newest post first (the
                    Instagram shortcode carries the post time)
  task_for_test()   the HoleOS (Self) task of a Production Test's weekly card (source_key test:<id>), the job's task_id
  cards()           CEO cards this rule makes obsolete (a "send these Production jobs?" ask for an active, unheld Production
                    Test) -> solved by rule; PB-C312E3B207 (C2, held by Vincent) re-worded to the hold question
  record()          the rule in the native audit (state/auto_triage_audit.jsonl) with the owner's words and time, once
core/wake_events.py uses rule/headroom/newest_sources/task_for_test in the weekly plan (reel_job_ready, reel_redo); holds are read
there exactly as before and never lifted here.

  python3 core/production_autorelease.py --status      rule, today's headroom, the newest sources per Production cluster
  python3 core/production_autorelease.py --apply       record the rule (once) + close / re-word the CEO cards (idempotent)
  python3 core/production_autorelease.py --apply --dry what --apply would do; writes nothing"""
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
                "What changes: lift now = from the next wake C2 gets its 2 Reels a week like C5 (inside $50/day and 8 jobs/day); "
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
         "caps": "Vincent's spend caps ($50/day, 8 jobs/day, R4 month) as the bridge counts them; overflow waits for the next day"}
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
    return {**out, "n": n, "jobs_left": jl, "usd_left": round(min(dl, ml), 2), "why": why}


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


def newest_sources(cluster_id: str, exclude=(), k: int | None = None, supply: dict | None = None, fresh_only: bool = False) -> list[str]:
    """The cluster's usable sources (source_supply usable_ids: US-fit >= min, uses left; flagged / unavailable ones are never in
    it), newest post first; exclude = sources already handed to another open item this week. v247 fresh_only: never-used ones only
    (use_count 0; Vincent 2026-10-27: C5 only from fresh sources)."""
    k = int(k or rule()["sources_per_item"])
    c = (supply if supply is not None else _supply()).get(str(cluster_id or "").upper()) or {}
    uses = c.get("uses") or {}
    ids = [s for s in c.get("usable_ids") or [] if s not in set(exclude) and (uses.get(s) or {}).get("uses_remaining", 1) > 0
           and (not fresh_only or int((uses.get(s) or {}).get("use_count") or 0) == 0)]
    ids.sort(key=lambda s: shortcode_time(s) or datetime(2000, 1, 1, tzinfo=UTC), reverse=True)
    return ids[:k]


# ------------------------------------------------------------------ the job's HoleOS task
def task_for_test(test_id: str, cache: dict | None = None) -> str | None:
    """The Self task of the Production Test's weekly card (source_key test:<id>): the task_id the earlier Production jobs used."""
    cache = cache if cache is not None else {}
    if test_id in cache:
        return cache[test_id]
    tid = None
    try:
        wp = _load(STATE / "work_planning.json", {}) or {}
        ts = wp.get("tasks") or []
        ts = list(ts.values()) if isinstance(ts, dict) else ts
        card = next((t for t in ts if isinstance(t, dict) and t.get("source_key") == f"test:{test_id}"
                     and t.get("status") not in ("cancelled",)), None)
        if card:
            import problem_links as PL
            own = "ceo" if card.get("owner") in ("ceo", "you") else card.get("owner") or "ceo"
            sc = PL.self_copy(own, card["id"]) or {}
            tid = sc.get("id")
    except (Exception, sqlite3.Error):  # noqa: BLE001
        tid = None
    cache[test_id] = tid
    return tid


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
                    note="Holds kept (owner-only lift); caps $50/day + 8 jobs/day, overflow next day; failed Reels re-queued (reel_redo).")


def status(now: datetime | None = None) -> dict:
    now = now or _now()
    prod, _ = _production_tests()
    sup = _supply()
    return {"rule": {k: v for k, v in rule().items() if k != "owner_words"}, "headroom": headroom(now),
            "production": [{"test_id": t, "cluster": r["cluster_id"], "account": r["account"], "held": bool(r["hold"] or r["excluded"]),
                            "task_id": task_for_test(t), "newest_sources": [(s, (shortcode_time(s) or now).date().isoformat())
                                                                             for s in newest_sources(r["cluster_id"], supply=sup)]}
                           for t, r in prod.items()]}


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
    if "--apply" in a:
        r = {"audit": record(dry), "cards": cards(dry)}
    else:
        r = status()
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
