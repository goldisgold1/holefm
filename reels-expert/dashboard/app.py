"""
Reels Expert — live Command Center (stdlib only, zero external deps).

A beautiful board that SPAWNS LIVE AGENTS for the three pillars of the skill:
  RESEARCH      -> browser_scan (AdsPower) + study_frames  -> tags + landscape/market/niche dashboards
  CREATE REELS  -> pipeline.recreate DRY-RUN (plan + cost; never auto-spends)
  INSIGHTS      -> insights.scan (our accounts via AdsPower) -> our-accounts dashboard

Backend = ThreadingHTTPServer + a pool of worker threads (the "agents"). Each job streams a live
log the UI tails. Frontend = dashboard/index.html.

Run:  python -m dashboard.app     then open http://127.0.0.1:8765
"""
from __future__ import annotations
import json, threading, time, traceback, queue, mimetypes, os, base64, tempfile, secrets, shutil
import cgi
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
sys.path.insert(0, str(ROOT / "clients"))
import config_loader as C
import state as S
try:   # v233: one shared single-flight operating_state build for every caller in this process (core/os_cache.py)
    import os_cache as _OC
    _OC.install()
except Exception as _exc:  # noqa: BLE001
    print("os_cache not installed:", _exc, file=sys.stderr)
    _OC = None

PORT = int(os.environ.get("DASH_PORT") or 8765)  # a creator's Marketing instance runs on its own port
JOBS_FILE = ROOT / "state" / "jobs.json"

_lock = threading.Lock()
_jobs: dict[str, dict] = {}
_q: "queue.Queue[str]" = queue.Queue()
_reel_q: "queue.Queue[str]" = queue.Queue()
_agents: dict[int, dict] = {}
_counter = [0]
KIE_UPLOAD_DIR = ROOT / "uploads" / "kie"
KIE_MAX_UPLOAD = 250 * 1024 * 1024
KIE_ALLOWED_MIME = {
    "image/jpeg", "image/png", "image/webp", "image/gif",
    "video/mp4", "video/quicktime", "video/webm", "video/x-m4v",
    "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4", "audio/aac",
}
WHITEBOARD_IMAGE_DIR = ROOT / "state" / "whiteboard_images"
WHITEBOARD_IMAGE_MAX_UPLOAD = 12 * 1024 * 1024


# 2026-10-21: one shared operating-state build for every caller within 15 s (a build takes ~3 s under the campaigns lock;
# parallel callers used to queue dozens of builds and freeze the dashboard).
import threading as _threading
_OS_LOCK, _OS_CACHE = _threading.Lock(), {"at": 0.0, "state": None}
_NS_LOCK = _threading.Lock()


def _os_state(OS):
    import time as _t
    with _OS_LOCK:
        try:
            import account_stage as _AST
            _fp = _AST._fingerprint()
        except Exception:
            _fp = None
        if _OS_CACHE["state"] is not None and _t.time() - _OS_CACHE["at"] < 15 and _OS_CACHE.get("fp") == _fp:
            return _OS_CACHE["state"]
        _OS_CACHE["fp"] = _fp
        state = OS.build()   # v233: OS.build is core/os_cache.build here (shared with the Test timeline and the business view)
        try:   # v231 (Vincent 2026-10-29 07:11 ICT): levels, Accounts by stage and counts from core/account_stage.py
            import account_stage as _AST
            state = _AST.overlay_operating_state(state)
        except Exception as _exc:
            state = {**state, "account_stage_error": str(_exc)[:200]}
        try:   # v231: the Next steps line comes from the auto-approve policy (core/auto_verdict.policy_line)
            import auto_verdict as _AV
            state = {**state, "autopilot_line": _AV.policy_line()}
        except Exception:
            pass
        _OS_CACHE.update(at=_t.time(), state=state)
        return state


def _work_planning_request(method, query=None, body=None):
    """Human work only. Shared source lock serializes link edits with Test controls."""
    import work_planning as WP
    try:
        if method == "GET":
            query = query or {}
            if set(query) - {"week", "date", "task_id"} or any(len(v) != 1 or not v[0] for v in query.values()):
                return {"error": "Choose one value per planning filter", "code": "invalid"}, 400
            return WP.view(**{key: value[0] for key, value in query.items()}), 200
        with S.campaigns_lock():
            if method != "POST":
                return {"error": "Unsupported method", "code": "invalid"}, 405
            if not isinstance(body, dict) or set(body) - {"action", "task_id", "patch", "expected_revision", "request_id", "reason"}:
                return {"error": "Unsupported planning fields", "code": "invalid"}, 400
            # owner 2026-10-22: a tick in Self is the assignee's word that the work is done; like the dashboard's Done it
            # marks the task's checks, so automatic tasks (which carry a "verify" check) can be closed from Self too
            if (body.get("action") == "status" and isinstance(body.get("patch"), dict) and body["patch"].get("status") == "done"
                    and "done_checks" not in body["patch"] and str(body.get("reason") or "").startswith("Marked done in Self")):
                try:  # read the stored task (no second lock: the planner file itself)
                    _t = next((x for x in (json.loads((ROOT / "state" / "work_planning.json").read_text()).get("tasks") or [])
                               if isinstance(x, dict) and x.get("id") == body.get("task_id")), None) or {}
                    if _t.get("done_checks"):
                        body["patch"] = {**body["patch"], "done_checks": [{"text": c["text"], "done": True} for c in _t["done_checks"]]}
                except Exception:
                    pass
            return WP.apply(body.get("action"), task_id=body.get("task_id"), patch=body.get("patch"),
                            expected_revision=body.get("expected_revision"), request_id=body.get("request_id"),
                            reason=body.get("reason", "")), 200
    except WP.WorkPlanningError as exc:
        return {"error": str(exc), "code": exc.code}, exc.status


def _test_timeline_request(method, query=None, body=None):
    """Test timeline: live Test clocks + pencilled plans. A plan never creates a Test, schedules a Reel or changes a clock."""
    import test_timeline as TL
    try:
        if method == "GET":
            query = query or {}
            if set(query) - {"start", "end"}:
                return {"error": "Filters: start, end", "code": "invalid"}, 400
            return TL.view((query.get("start") or [None])[0], (query.get("end") or [None])[0]), 200
        if not isinstance(body, dict) or set(body) - {"action", "plan_id", "patch", "expected_revision", "request_id", "reason"}:
            return {"error": "Unsupported timeline fields", "code": "invalid"}, 400
        res = TL.apply(body.get("action"), plan_id=body.get("plan_id"), patch=body.get("patch"),
                       expected_revision=body.get("expected_revision"), request_id=body.get("request_id"),
                       by="dashboard", reason=body.get("reason", ""))
        if body.get("action") == "add" and (body.get("patch") or {}).get("kind") == "prepare" and not res.get("replayed"):
            res["dot_task"] = _prep_dot_task(res["plan"])      # owner 2026-10-21: Dot makes the batch in advance
        return res, 200
    except TL.TimelineError as exc:
        return {"error": str(exc), "code": exc.code}, exc.status


def _prep_dot_task(plan: dict) -> str:
    """A Weekly planner task for Dot: send the preparation job for a "Prepare a batch" timeline plan."""
    import work_planning as WP
    import test_timeline as TL
    stage = TL.STAGES.get(plan.get("stage") or "stage_a", plan.get("stage"))
    ecs = ", ".join(plan.get("ec_ids") or [])
    post = f" Post from {plan['start']}." if plan.get("start") else " No posting date yet: they wait as inventory."
    acct = (f" Account: {plan.get('account') or plan.get('profile_id')}." if plan.get("profile_id")
            else " No account yet: the owner or you assign it later (marketing_test_timeline_plan update account_id).")
    if not plan.get("cluster"):          # owner 2026-10-21: Dot picks the cluster and ECs
        details = (f"Prepare in advance (timeline plan {plan['id']}): YOU pick the next {stage} cluster (ranked clusters /"
                   " marketing_card_choice) and 3 of its EC cards with working sources, save them on the plan"
                   " (marketing_test_timeline_plan update: cluster, ec_ids), then send the preparation job (plan.preparation:"
                   " true, no marketing_test, reel_cards = those ECs, master + 2 RVs each)." + acct + post +
                   " When the Test exists, assign and post them (playbook section 16).")
        try:
            with S.campaigns_lock():
                rev = WP.view()["revision"]
                WP.apply("create", patch={"kind": "custom", "title": f"Pick and prepare the next {stage} batch",
                                          "owner": "ai", "details": details, "scheduled_date": plan.get("prepare_on")},
                         expected_revision=rev, request_id="prep-" + plan["id"], reason="Prepare a batch from the Test timeline")
            return "created"
        except Exception as exc:
            return "not created: " + str(exc)[:200]
    details = (f"Prepare in advance, no account and no Test yet (timeline plan {plan['id']}). Send a {stage} job with "
               f"plan.preparation: true, no marketing_test, cluster {plan.get('cluster')} and reel_cards = {ecs} (each EC: its master + "
               f"2 RVs). Saved Reels wait as unposted inventory; the timeline shows ready X/{2 * len(plan.get('ec_ids') or [])}."
               + acct + post + " When the Test exists, assign them and post (playbook section 16).")
    try:
        with S.campaigns_lock():
            rev = WP.view()["revision"]
            WP.apply("create", patch={"kind": "custom", "title": f"Prepare {stage} batch · {plan.get('cluster')} · {len(plan.get('ec_ids') or [])} ECs",
                                      "owner": "ai", "details": details, "scheduled_date": plan.get("prepare_on")},
                     expected_revision=rev, request_id="prep-" + plan["id"], reason="Prepare a batch from the Test timeline")
        return "created"
    except Exception as exc:  # the plan is saved either way; say why Dot's task is missing
        return "not created: " + str(exc)[:200]


def _account_setup_request(method, query=None, body=None):
    """Record setup confirmations only; no login, security or provider operation."""
    import fresh_accounts as FA
    try:
        if method == "GET":
            query = query or {}
            values = query.get("profile_id") or []
            if set(query) != {"profile_id"} or len(values) != 1 or not values[0]:
                return {"error": "Choose one account ID", "code": "INVALID_REQUEST"}, 400
            return FA.view(values[0]), 200
        if method != "POST":
            return {"error": "Unsupported method", "code": "INVALID_REQUEST"}, 405
        if not isinstance(body, dict) or set(body) - {"profile_id", "action", "patch", "expected_revision", "request_id", "reason"}:
            return {"error": "Unsupported account setup fields", "code": "INVALID_REQUEST"}, 400
        return FA.apply(body.get("profile_id"), body.get("action"), patch=body.get("patch"),
                        expected_revision=body.get("expected_revision"), request_id=body.get("request_id"),
                        reason=body.get("reason", "")), 200
    except FA.Error as exc:
        return {"error": str(exc), "code": exc.code}, exc.status


def _test_management_request(method, query=None, body=None):
    """Narrow Test metadata endpoint; never evaluates or finalizes a Test read."""
    import test_management as TM
    try:
        if method == "GET":
            query = query or {}
            test_id = (query.get("test_id") or [None])[0]
            archived = (query.get("archived") or [None])[0]
            if archived == "1" and not test_id:
                return TM.list_archived(), 200
            if test_id and archived is None:
                return TM.view(test_id), 200
            return {"error": "Choose one Test ID or archived=1", "code": "INVALID_REQUEST"}, 400
        if method != "POST":
            return {"error": "Unsupported method", "code": "INVALID_REQUEST"}, 405
        if not isinstance(body, dict):
            return {"error": "Request must be an object", "code": "INVALID_REQUEST"}, 400
        allowed = {"test_id", "action", "patch", "expected_revision", "request_id", "reason"}
        if set(body) - allowed:
            return {"error": "Unsupported Test management fields", "code": "INVALID_REQUEST"}, 400
        result = TM.apply(body.get("test_id"), body.get("action"), patch=body.get("patch"),
                          expected_revision=body.get("expected_revision"), request_id=body.get("request_id"),
                          reason=body.get("reason", ""))
        import sys
        for name in ("business_view", "core.business_view"):
            module = sys.modules.get(name)
            if module is not None:
                module._CACHE.clear()
        return result, 200
    except TM.ManagementError as exc:
        return {"error": str(exc), "code": exc.code}, exc.status


# ---------------- job store ----------------
def new_job(jtype: str, params: dict) -> dict:
    _counter[0] += 1
    jid = f"{jtype}_{_counter[0]:04d}"
    job = {"id": jid, "type": jtype, "params": params, "status": "queued",
           "created": time.time(), "log": [], "result": None, "error": None, "agent": None}
    with _lock:
        _jobs[jid] = job
    # Reel imports have their own single worker. A quick whiteboard action must not sit behind several
    # long competitor-research/browser jobs, while a single lane still avoids hammering Instagram.
    (_reel_q if jtype == "reel_import" else _q).put(jid)
    return job


def _set(jid: str, **kw):
    with _lock:
        _jobs[jid].update(kw)


def _log(jid: str, msg: str):
    with _lock:
        _jobs[jid]["log"].append({"t": time.strftime("%H:%M:%S"), "msg": msg})


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------- the agents (worker threads) ----------------
def _run_job(jid: str, agent_id: int):
    job = _jobs[jid]
    _set(jid, status="running", agent=agent_id, started=time.time())
    _agents[agent_id] = {"id": agent_id, "job": jid, "type": job["type"], "since": time.time()}
    p = job["params"]
    try:
        if job["type"] == "research":
            _research(jid, p.get("handle", "").strip(), p.get("reel_count"))
        elif job["type"] == "insights":
            _insights(jid, p.get("handle", "").strip())
        elif job["type"] == "create":
            _create(jid, p)
        elif job["type"] == "analyze":
            _analyze(jid)
        elif job["type"] == "funnel":
            _funnel_scan(jid, p.get("profile_id", "").strip())
        elif job["type"] == "daily":
            _daily(jid, p.get("profile_id"))
        elif job["type"] == "zernio_sync":
            _zernio_sync(jid, p.get("profile_id"))
        elif job["type"] == "schedule_status_sync":
            import reel_schedule as RS
            _log(jid, "Reading existing scheduled post statuses from Zernio; no scheduling or posting")
            _set(jid, status="done", result=RS.refresh(p.get("batch_id")))
        elif job["type"] == "reel_insights":
            _reel_insights(jid, p.get("profile_id"), p.get("urls") or [])
        elif job["type"] == "instagram_login":
            _instagram_login(jid, p.get("profile_id"))
        elif job["type"] == "generate":
            _generate(jid, p.get("gid"), p.get("all"), p.get("plan_id"))
        elif job["type"] == "hero":
            _hero_review(jid, p.get("handle", "").strip())
        elif job["type"] == "reel_import":
            _reel_import(jid, p.get("url", "").strip())
        elif job["type"] == "rediagnose":
            _rediagnose(jid, p.get("handles"))
        else:
            _set(jid, status="error", error=f"unknown job type {job['type']}")
    except Exception as e:
        _log(jid, f"ERROR: {e}")
        _set(jid, status="error", error=str(e), result={"trace": traceback.format_exc()[-1200:]})
    finally:
        _agents.pop(agent_id, None)


def _generate(jid: str, gid: str | None, run_all: bool, plan_id: str | None):
    """Run only an approved immutable plan. Batch jobs execute in parallel under lane caps."""
    import genqueue
    if not plan_id:
        raise ValueError("approved plan_id is required")
    if run_all:
        _log(jid, f"🎬 running approved plan {plan_id}")
        result = genqueue.run_approved(plan_id, log=lambda m: _log(jid, m))
        for r in result.get("results", []):
            _log(jid, f"  ▸ {r.get('gid')} · {r.get('status', '?')}" +
                 (f" → {r.get('final')}" if r.get("final") else "") +
                 (f" ({r.get('error')})" if r.get("error") else ""))
        _set(jid, status="done", result=result)
        return
    if not gid:
        raise ValueError("queue item id is required")
    r = genqueue.run(gid, plan_id=plan_id, log=lambda m: _log(jid, m))
    _log(jid, f"  ▸ {gid} · {r.get('status', '?')}")
    _set(jid, status="done", result={"generated": [{"gid": gid, **r}]})


def _reel_import(jid: str, url: str):
    """Explicit whiteboard import: scrape one Reel, cache it, then return a board-ready card."""
    import whiteboard as W
    if not url:
        raise ValueError("paste an Instagram Reel URL")
    _log(jid, "Starting the VPS Reel scraper…")
    result = W.scrape_reel(url, log=lambda message: _log(jid, message))
    _log(jid, "✅ playable Reel ready on the whiteboard · zero AI/model calls")
    _set(jid, status="done", result=result)


def _research(jid: str, handle: str, reel_count: int | None = None):
    import browser_scan, study, landscape, niche, home
    import research_retry as RR   # v212 Fix 3: fresh-thread scan, backoff + cap, schedule_mode kept
    prior = {}
    try:
        import research_workspace as RW
        prior = dict(RW._load()["creators"].get(RW.normalize_handle(handle)) or {})
        RW.mark_job(handle, "running", job_id=jid)
    except Exception:
        RW = None
    if not handle:
        raise ValueError("enter a competitor @handle")
    _log(jid, f"🔎 spawning research agent for @{handle.lstrip('@')}")
    _log(jid, "opening AdsPower browser, reading reels-grid…")
    try:
        res = RR.off_loop(browser_scan.scan, handle, max_reels=reel_count)
    except Exception as e:
        message = str(e).lower()
        status = "login_required" if any(x in message for x in ("login", "logged", "checkpoint", "cookie")) else "error"
        err = RR.classify(handle, e, prior)[1] if status == "error" else str(e)
        # Keep the failure attached to the account so the niche card can explain what happened and
        # offer a one-click retry instead of silently leaving a blank card.
        S.set_competitor_error(f"@{handle.lstrip('@')}", err, _now())
        if RW:
            try:
                RW.mark_job(handle, status, job_id=jid, error=err)
                if status == "error":
                    retry = RR.after_failure(handle, err, prior_mode=prior.get("schedule_mode"),
                                             cooldown_days=prior.get("cooldown_days"), update_creator=RW.update_creator)
                    _log(jid, f"retry: next {retry.get('next_retry_at')} (parked={retry.get('parked')}, cap {RR.MAX_TRIES})")
            except Exception:
                pass
        raise
    _log(jid, f"scanned {res['sampled']} reels · baseline {res['baseline']:.0f} views · "
              f"{len(res['outliers'])} outliers · grabbed {len(res['frames'])} model frames")
    items = [r for r in res["outliers"] if r.get("url")]
    _log(jid, f"📥 {res.get('uncategorized_added', 0)} new outlier(s) added to Uncategorized "
              "for manual assignment — zero Gemini calls")
    st = study.ingest_uncategorized(f"@{handle.lstrip('@')}", _now(), items)
    lab = st.get("niche_label") or {}
    _log(jid, f"niche: {lab.get('label','?')}  ·  {len({c['format_id'] for c in st['clustered']})} formats")
    _log(jid, "🖼️ reviewing saved reel/carousel frames with Codex CLI for the card hero…")
    try:
        import board_data
        vp = board_data.ensure_hero(f"@{handle.lstrip('@')}", res.get("frames", []))
        _log(jid, f"hero: {'selected' if vp.get('face_visible') else 'no qualifying frame'} "
                  f"· {vp.get('reason') or vp.get('error') or ''}")
    except Exception as e:
        _log(jid, f"(hero skip: {e})")
    _log(jid, "🗂️ categories remain manual; assign new reels from Uncategorized")
    try:
        import cluster_intelligence as CI, trend_analysis as TA
        trends = TA.snapshot(CI.dataset())
        summary = trends.get("summary") or {}
        _log(jid, "📈 trend index refreshed · "
              f"{summary.get('rising_clusters', 0)} rising/emerging Cluster(s) · "
              f"{summary.get('rising_sounds', 0)} rising/emerging sound(s)")
    except Exception as e:
        _log(jid, f"  (trend refresh skipped: {str(e)[:80]})")
    _log(jid, "🖼️ refreshing dashboards (landscape · market · home)…")
    landscape.build_dashboard(); niche.build_market_dashboard(); home.build_home()
    _log(jid, "✅ research complete")
    if RW:
        try:
            RW.mark_job(handle, "completed", job_id=jid, finished=True)
            RR.after_success(handle, prior_mode=prior.get("schedule_mode"), cooldown_days=prior.get("cooldown_days"),
                             update_creator=RW.update_creator)
        except Exception:
            pass
    _set(jid, status="done", result={
        "handle": f"@{handle.lstrip('@')}", "followers": res.get("followers"),
        "sampled": res["sampled"], "outliers": len(res["outliers"]),
        "niche": lab.get("label"), "us_fit": lab.get("us_fit_avg"),
        "report": browser_scan.format_report(res),
        "links": ["market_intel.html", "landscape.html"]})


def _insights(jid: str, handle: str):
    import insights, home
    if not handle:
        raise ValueError("enter one of OUR @handles")
    _log(jid, f"📊 spawning insights agent for @{handle.lstrip('@')} (this week, humanized)")
    _log(jid, "opening the account's AdsPower profile, reading account + reels…")
    res = insights.scan(handle)
    a = res.get("account", {})
    _log(jid, f"followers {a.get('total_followers')} · weekly views {a.get('views')} · "
              f"peak hour {a.get('peak_hour')} · {len([r for r in res['reels'] if not r.get('error')])} items this week")
    import niche  # noqa
    from insights import build_insights_dashboard
    build_insights_dashboard(); home.build_home()
    _log(jid, "✅ insights complete · dashboard refreshed")
    _set(jid, status="done", result={"handle": res["handle"], "report": insights.format_report(res),
                                     "links": ["insights_dashboard.html"]})


def _funnel_scan(jid: str, profile_id: str):
    """Refresh a profile's funnel: IG insights (views/profile_visits) + oopsie.bio (link/card clicks)
    + Fanvue tracking-links (fanvue clicks/subs/revenue). Best-effort scrapers; whatever it can read
    is merged into the funnel store."""
    import funnels as F
    if not profile_id:
        raise ValueError("no profile_id")
    prof = F.profile(profile_id)
    if not prof:
        raise ValueError(f"unknown profile {profile_id}")
    _log(jid, f"📊 refreshing funnel for {prof.get('label', profile_id)}")
    import funnel_scan
    res = funnel_scan.scan_funnel(profile_id, log=lambda m: _log(jid, m))
    _log(jid, "✅ funnel refreshed")
    _set(jid, status="done", result=res)


def _zernio_sync(jid: str, profile_id: str | None):
    """Manual authorized analytics refresh for My Reels; never opens Instagram in a browser."""
    import funnels as F, zernio_insights as Z
    profs = [F.profile(profile_id)] if profile_id else [p for p in F.profiles()
                                                       if p.get("zernio_account_id")]
    profs = [p for p in profs if p and p.get("zernio_account_id")]
    if not profs:
        raise ValueError("no profile is configured with a Zernio account")
    _log(jid, f"Refreshing {len(profs)} connected Instagram account(s) through Zernio")
    results = [Z.sync_profile(p, log=lambda m: _log(jid, m)) for p in profs]
    _log(jid, "✅ My Reels updated — no browser scrape used")
    _set(jid, status="done", result={"profiles": results})


def _reel_insights(jid: str, profile_id: str | None, urls: list[str]):
    """Manual read-only Reel Insights collection for exact URLs already imported by Zernio."""
    if not profile_id:
        raise ValueError("choose an account")
    if not urls:
        raise ValueError("select at least one Zernio Reel")
    import reel_insights_collector as RIC
    _log(jid, f"Opening {len(urls)} selected Zernio Reel URL(s) in the mapped AdsPower profile")
    result = RIC.collect_profile(profile_id, urls, log=lambda message: _log(jid, message))
    statuses = result.get("statuses") or {}
    summary = " · ".join(f"{key} {value}" for key, value in sorted(statuses.items()))
    _log(jid, f"Reel Insights collection complete · {summary}")
    _set(jid, status="done", result=result)


def _instagram_login(jid: str, profile_id: str | None):
    if not profile_id:
        raise ValueError("choose an account")
    import reel_insights_collector as RIC
    _log(jid, "Opening the mapped AdsPower profile at Instagram login")
    result = RIC.open_login(profile_id)
    _log(jid, "AdsPower is open — finish the Instagram login there, then retry the selected Reels")
    _set(jid, status="done", result=result)


def _daily(jid: str, profile_id: str | None):
    """The continuous daily cadence: refresh oopsie/Fanvue below-fold, then run the scrape cadence
    (campaign reels daily · everything else weekly · nothing past 90d · account dashboard weekly) and
    log today's cumulative snapshot. One profile or all."""
    import funnels as F, funnel_scan, cadence
    profs = [F.profile(profile_id)] if profile_id else F.profiles()
    profs = [p for p in profs if p]
    _log(jid, f"🗓️ daily cadence for {len(profs)} profile(s)")
    # housekeeping 1: auto-purge saved competitor reels older than the market cap (default 90d)
    try:
        import state as ST
        cap = C.get("scrape.market_max_age_days", 90)
        pg = ST.purge_competitor_reels(max_age_days=cap)
        if pg.get("removed"):
            _log(jid, f"🧹 purged {pg['removed']} reel(s) older than {cap}d from the format landscape")
    except Exception as e:
        _log(jid, f"  (age purge skipped: {str(e)[:60]})")
    # housekeeping 2: competitor freshness — any account not scanned in market.rescan_days (default 3)
    # gets a rescan queued. The scan pipeline keeps only outliers vs that account's baseline and puts
    # newly discovered URLs in Uncategorized without a classifier call.
    try:
        import state as ST
        from datetime import datetime, timedelta
        days = int(C.get("market.rescan_days", 3))
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        stale = [h for h, rec in (ST.get_competitors().get("accounts", {}) or {}).items()
                 if (rec.get("last_scanned") or "") < cutoff]
        for h in stale[:6]:                                   # cap the daily rescan burst
            new_job("research", {"handle": h.lstrip("@")})
        if stale:
            _log(jid, f"🔄 queued rescans for {min(len(stale), 6)}/{len(stale)} competitor(s) not scanned in {days}d")
    except Exception as e:
        _log(jid, f"  (freshness check skipped: {str(e)[:60]})")
    # housekeeping 3: 14-day NICHE re-diagnosis — any account (competitors + ours) whose whole-profile
    # niche diagnosis (Face/Body + Persona + Content Format) is older than market.niche_rediagnose_days
    # gets re-diagnosed from fresh profile screenshots. Capped per day, shuffled, human-paced.
    try:
        ns = []  # automatic niche diagnosis removed; categories are manual
        with _lock:
            running = any(j["type"] == "rediagnose" and j["status"] in ("queued", "running")
                          for j in _jobs.values())
        if ns and not running:
            new_job("rediagnose", {"handles": ns})
            _log(jid, f"🧬 queued niche re-diagnosis for {len(ns)} account(s): {', '.join(ns)}")
    except Exception as e:
        _log(jid, f"  (niche cadence skipped: {str(e)[:60]})")
    done = []
    for p in profs:
        pid = p["id"]
        try:
            funnel_scan.scan_funnel(pid, log=lambda m: _log(jid, m))     # oopsie/Fanvue below-fold (best-effort)
        except Exception as e:
            _log(jid, f"  ({pid} source refresh skipped: {str(e)[:60]})")
        try:
            res = cadence.run_daily(pid, log=lambda m: _log(jid, m))     # account + per-reel cadence + snapshot
            if not res or res.get("error"):                              # cadence bailed (browser busy) -> the
                raise RuntimeError((res or {}).get("error", "no result"))  # day must still get its snapshot
            done.append({"pid": pid, **res})
        except Exception as e:
            _log(jid, f"  ({pid} cadence skipped: {str(e)[:60]}) — logging store snapshot only")
            rec = F.daily_snapshot(pid)
            done.append({"pid": pid, "date": rec.get("date"), "fallback": True})
    _log(jid, "✅ daily cadence complete")
    # push the day's fresh funnel/scan/niche data to the shared VPS immediately, so the partner's PC
    # picks it up on her next poll (<= sync.auto_interval_min) instead of waiting for the next cycle.
    try:
        res = _run_sync("post-daily", frames=True)   # daily push carries the new faces/posters too
        if res and res.get("ok"):
            _log(jid, "⇄ synced today's updates to the VPS — partner's PC will pull them automatically")
    except Exception as e:
        _log(jid, f"  (post-daily sync skipped: {str(e)[:60]})")
    _set(jid, status="done", result={"profiles": done})


def _stale_niches(max_per_run: int = 3) -> list[str]:
    """Accounts (competitors + ours) whose whole-profile niche diagnosis is missing or older than
    market.niche_rediagnose_days (default 14). Shuffled + capped so one day never machine-guns IG."""
    import random as R
    from datetime import datetime
    import state as ST
    days = int(C.get("market.niche_rediagnose_days", 14))
    cands = {h.lstrip("@").lower(): h.lstrip("@") for h in ST.scanned_handles()}
    for o in (C.get("market.our_handles", []) or []):
        cands.setdefault(o.lstrip("@").lower(), o.lstrip("@"))
    stale = []
    for h in cands.values():
        # diagnose_account needs SOMETHING to look at: profile screenshots, cached frames, or (for a
        # never-diagnosed account) its scan will grab fresh grid shots. Skip accounts with no scan
        # footprint at all (e.g. a just-added handle with no reels) — else the daily job retries a
        # guaranteed-failure forever, never stamping diagnosed_at.
        base = ROOT / "competitors" / h
        has_data = (base / "frames").exists() and any((base / "frames").glob("*.jpg"))
        has_shots = (base / "profile").exists() and any((base / "profile").glob("shot_*.jpg"))
        rec = ST.get_competitors().get("accounts", {}).get(f"@{h}", {}) or {}
        scanned = bool(rec.get("last_scanned"))
        if not (has_data or has_shots or scanned):
            continue
        lab = ST.get_account_niche(f"@{h}") or {}
        # a FAILED attempt counts like a success for backoff — otherwise an account that keeps failing
        # diagnosis (bad frames, Gemini won't parse) gets re-queued every single day.
        ts = lab.get("diagnosed_at") or lab.get("diagnose_attempted_at")
        try:
            age = (datetime.now() - datetime.fromisoformat(str(ts))).days if ts else 10 ** 6
        except Exception:
            age = 10 ** 6
        if age >= days:
            stale.append(h)
    R.shuffle(stale)
    return stale[:max_per_run]


def _hero_review(jid: str, handle: str):
    """Review already-saved reel/carousel images with Codex CLI; never scrape or call Gemini."""
    if not handle:
        raise ValueError("handle required")
    import board_data
    h = "@" + handle.lstrip("@")
    _log(jid, f"🖼️ Codex CLI reviewing saved frames for {h} — no Instagram visit, no Gemini")
    result = board_data.ensure_hero(h, force=True)
    if result.get("face_visible"):
        _log(jid, f"✅ {h}: selected a saved face/body frame · {result.get('reason', '')}")
    else:
        _log(jid, f"⚠ {h}: {result.get('reason') or result.get('error') or 'no suitable frame'}")
    _set(jid, status="done", result=result)


def _rediagnose(jid: str, handles: list | None):
    raise RuntimeError("Automatic Gemini niche diagnosis was removed; categorize reels manually.")
    """Whole-profile niche diagnosis: fresh grid screenshots (AdsPower, human-paced) + her clear face +
    reel first-frames + outlier specs → Face/Body (race · femininity · concrete body) + Persona
    (role/costume archetype) + Content Format. The 14-day cadence job; also manually triggerable."""
    import random as R
    import niche as N2
    hs = [h.lstrip("@") for h in (handles or _stale_niches())]
    if not hs:
        _set(jid, status="done", result={"note": "every account's diagnosis is fresh"})
        return
    _log(jid, f"🧬 re-diagnosing {len(hs)} account(s): {', '.join('@' + h for h in hs)}")
    out = {}
    for i, h in enumerate(hs):
        try:
            rec = N2.diagnose_account(h)
            if rec.get("error"):
                _log(jid, f"⚠ @{h}: {str(rec['error'])[:120]}")
            else:
                _log(jid, f"✅ @{h}: {rec.get('label')}")
            out[h] = rec.get("label") or rec.get("error")
        except Exception as e:
            _log(jid, f"⚠ @{h}: {str(e)[:120]}")
            out[h] = str(e)[:120]
        if i < len(hs) - 1:
            time.sleep(R.uniform(25, 80))          # human gap between profile visits
    _set(jid, status="done", result=out)


def _analyze(jid: str):
    """Codex re-clusters all scraped reels into canonical formats."""
    import analyst
    _log(jid, "🧠 spawning Codex master-analyst over all competitor datapoints…")
    n = len(analyst.gather())
    _log(jid, f"feeding {n} outlier reels to Codex…")
    a = analyst.analyze()
    fmts = ", ".join(f["name"] for f in a.get("formats", []))
    _log(jid, f"clustered into {len(a.get('formats', []))} canonical formats: {fmts}")
    try:
        import landscape, niche, home
        landscape.build_dashboard(); niche.build_market_dashboard(); home.build_home()
    except Exception:
        pass
    _log(jid, "✅ analysis complete")
    _set(jid, status="done", result={"report": f"Formats: {fmts}\n\nRecommendation: {a.get('recommendation','')}",
                                     "formats": len(a.get("formats", []))})


def _create(jid: str, p: dict):
    """DRY-RUN only from the dashboard — plans + costs a recreation, never spends. Generation stays
    behind the chat spend gate (config gate: never auto-post/auto-spend)."""
    import pipeline
    _log(jid, "🎬 spawning create agent (PLAN only — no spend from the dashboard)")
    job = p.get("job") or {"id": f"dash_{int(time.time())}", "ref_id": p.get("ref_id", "manual"),
                           "spec": {"format": p.get("format", "talking_head"),
                                    "motion_is_point": p.get("format") == "dancing"},
                           "mode": p.get("mode", "direct_copy")}
    _log(jid, "routing + dry-run cost estimate…")
    plan = pipeline.recreate(dict(job), dry_run=True)
    _log(jid, f"lane {plan.get('lane')} · est ${plan.get('estimate', plan.get('cost', 0))}")
    _log(jid, "⚠️ generation requires explicit approval in chat — this dashboard never spends.")
    _set(jid, status="review", result={"plan": plan, "note": "Approve generation in chat to spend."})


def _chat(messages: list[dict]) -> dict:
    """Embedded read-only Codex creative-director chat."""
    import subprocess
    sys.path.insert(0, str(ROOT / "clients"))
    import codex_client as CC
    # ground it with the current hot formats so it doesn't have to re-derive them
    try:
        import board_data
        m = board_data.market()
        ctx = "; ".join(f"{f['name']} (heat {f['heat']}, US-fit {f['us_fit']}, {f['momentum']})"
                        for f in m["formats"][:5]) or "no scans yet"
    except Exception:
        ctx = "n/a"
    sysp = (
        "You are the reels-expert CREATIVE DIRECTOR + OPERATOR embedded in the Command Center dashboard. Your "
        "working directory is the reels-expert project — use its AGENTS.md, native Codex skill, and core/ "
        "pipeline. You may read files and inspect existing state, but this embedded chat is read-only. "
        "Audience = USA/Western men; content controls geography (primitive/wordless = global; non-primitive "
        "English+US-context = filters for USA; American != patriotic). "
        f"Current hot competitor formats: {ctx}. "
        "HARD RULES: NEVER run paid generation (actual recreate/batch generation) or post to any account without "
        "the operator's explicit 'yes' in THIS chat — always show the cost and ask first (the project's spend gate). "
        "Never edit code. Keep replies concise (2-6 sentences). A full competitor browser-scan takes minutes — for "
        "those, tell the operator to click the Research/Insights buttons (which stream) rather than blocking here.")
    convo = "\n".join(f"{x.get('role','user').upper()}: {x.get('content','')}" for x in messages[-8:])
    try:
        reply = CC.run_text(sysp + "\n\nCONVERSATION:\n" + convo, timeout=240, cwd=ROOT)
        return {"reply": reply or "(no reply)", "engine": "codex"}
    except subprocess.TimeoutExpired:
        return {"reply": "(Codex took too long — ask something more specific.)"}
    except Exception as e:
        return {"reply": f"(Codex unavailable: {e})"}


_CHAT_SYS = (
    "You are the reels-expert CREATIVE DIRECTOR + OPERATOR embedded in the Command Center. Your working "
    "directory is the reels-expert project (its AGENTS.md + native Codex skill + core/ pipeline). Read files "
    "and inspect current state to help. Audience = USA/Western men; content controls geography "
    "(primitive/wordless=global; non-primitive English+US-context=filters for USA; American != patriotic). "
    "HARD RULES: never run paid generation or post without the operator's explicit 'yes' here (show cost + ask); "
    "never edit code. Be concise. Long browser scans take minutes — for those, tell them to use the "
    "Research/Insights buttons that stream, don't block the chat.")


def _stream_codex(messages: list[dict], session_id, wfile):
    """Relay one ephemeral read-only Codex JSONL turn as dashboard SSE events."""
    sys.path.insert(0, str(ROOT / "clients"))
    import codex_client as CC
    def sse(obj):
        try:
            wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8")); wfile.flush()
        except Exception:
            pass
    convo = "\n".join(f"{x.get('role', 'user').upper()}: {x.get('content', '')}" for x in messages[-8:])
    prompt = _CHAT_SYS + "\n\nCONVERSATION:\n" + (convo or "USER: hi")
    sid, sent = session_id, False
    try:
        for ev in CC.iter_events(prompt, cwd=ROOT):
            if ev.get("type") == "thread.started":
                sid = ev.get("thread_id", sid)
                sse({"type": "session", "session_id": sid})
            elif ev.get("type") == "item.completed":
                item = ev.get("item", {})
                if item.get("type") == "agent_message":
                    sent = True
                    sse({"type": "text", "text": item.get("text", "")})
                elif item.get("type") in ("command_execution", "mcp_tool_call"):
                    sse({"type": "tool", "name": item.get("type")})
            elif ev.get("type") in ("turn.failed", "error"):
                sse({"type": "text", "text": f"(Codex error: {str(ev)[:150]})"})
                sent = True
        if not sent:
            sse({"type": "text", "text": "(Codex returned no message.)"})
        sse({"type": "done", "session_id": sid})
    except Exception as e:
        sse({"type": "text", "text": f"(Codex error: {str(e)[:150]})"}); sse({"type": "done"})


def _agent_loop(agent_id: int, work_queue: "queue.Queue[str]" = _q):
    while True:
        jid = work_queue.get()
        try:
            _run_job(jid, agent_id)
        except Exception:
            pass
        work_queue.task_done()


def start_agents(n: int | None = None):
    n = n or C.get("orchestration.api_lane_concurrency", 5)
    for i in range(1, n + 1):
        threading.Thread(target=_agent_loop, args=(i,), daemon=True).start()
    threading.Thread(target=_agent_loop, args=(0, _reel_q), daemon=True,
                     name="whiteboard-reel-import").start()
    return n


def _daily_scheduler():
    """Self-healing daily logger: while the dashboard runs, TODAY's daily scrape (sources + IG cadence +
    cumulative snapshot) is guaranteed — the windowed campaign math depends on one snapshot per day.
    Every 10 min: if it's past funnels.daily_hour (default 9) and any profile has no snapshot dated
    today, spawn ONE 'daily' job for all profiles. Missed mornings catch up on next launch."""
    from datetime import date, datetime
    import funnels as F, state as S
    while True:
        try:
            if not C.get("funnels.scheduler_enabled", True):
                # per-machine kill-switch (local.config.json). The VPS runs with this OFF so two
                # dashboards never fight over the same AdsPower profiles (account-lock contention).
                time.sleep(600)
                continue
            if datetime.now().hour >= int(C.get("funnels.daily_hour", 9)):
                today = date.today().isoformat()
                pending = [p["id"] for p in F.profiles()
                           if not (S.get_daily(p["id"]) or []) or S.get_daily(p["id"])[-1].get("date") != today]
                with _lock:
                    running = any(j["type"] == "daily" and j["status"] in ("queued", "running")
                                  for j in _jobs.values())
                if pending and not running:
                    new_job("daily", {})
        except Exception:
            pass
        time.sleep(600)


def _research_scheduler():
    """Queue only creator scrapes that the operator explicitly scheduled in the workspace."""
    time.sleep(5)
    while True:
        try:
            import research_workspace as RW
            for item in RW.due_scheduled():
                handle = str(item.get("handle") or "").lstrip("@")
                with _lock:
                    duplicate = any(
                        job.get("type") == "research"
                        and job.get("status") in ("queued", "running")
                        and str((job.get("params") or {}).get("handle") or "").lstrip("@").lower() == handle.lower()
                        for job in _jobs.values()
                    )
                if duplicate:
                    continue
                prepared = RW.prepare_scrape(handle)
                job = new_job("research", {"handle": handle, "reel_count": prepared["reel_count"],
                                            "source": "research_schedule"})
                RW.mark_job(handle, "queued", job_id=job["id"])
        except Exception:
            pass
        time.sleep(60)


_sync_lock = threading.Lock()


def _run_sync(tag: str = "auto", frames: bool = False):
    """Run ONE two-way sync with the shared VPS brain (guarded so pushes/pulls never overlap). Honors
    sync.push_scope (the GF machine pulls all, pushes market-only). `frames` carries the heavy competitor
    faces/posters — the hourly poller leaves it False (light), the daily push sets it True so the partner's
    dashboard stays visually complete. Safe no-op if the VPS is unreachable. Returns the result or None."""
    if not C.get("sync.auto_enabled", True):
        return None
    if not _sync_lock.acquire(blocking=False):
        return None                       # a sync is already in flight; skip this tick
    try:
        import sync as SY
        return SY.sync(frames=frames, log=lambda m: None)
    except Exception:
        return None
    finally:
        _sync_lock.release()


def _sync_daemon_thread():
    """Run the autonomous sync daemon (core/syncd) in-process so the shared brain stays live whenever
    the dashboard is up. It's single-instance (lockfile), so if a standalone `python -m core.syncd` is
    also running (e.g. from autostart), this thread simply yields to it. Token-gated: idle is cheap."""
    import time as _t
    _t.sleep(15)                          # let the dashboard finish booting
    try:
        if C.get("sync.daemon_enabled", True):
            import syncd
            syncd.run_forever(log=lambda m: None)
    except Exception:
        pass


def start_scheduler():
    threading.Thread(target=_daily_scheduler, daemon=True).start()
    threading.Thread(target=_research_scheduler, daemon=True).start()
    threading.Thread(target=_sync_daemon_thread, daemon=True).start()


# ---------------- board data ----------------
def overview() -> dict:
    import home
    try:
        import cost as COST
        bal = COST.balance()
    except Exception:
        bal = None
    st = home.stats()
    st.update({"balance": bal, "agents_configured": C.get("orchestration.api_lane_concurrency", 5),
               "budget_cap": C.get("orchestration.run_budget_cap_usd"),
               "scan_profile": C.get("adspower.scan_profile")})
    return st


def board() -> dict:
    with _lock:
        jobs = [dict(j) for j in _jobs.values()]
    jobs.sort(key=lambda j: j.get("created", 0), reverse=True)
    return {"jobs": jobs[:30], "agents": list(_agents.values()),
            "running": sum(1 for j in jobs if j["status"] == "running"),
            "queued": sum(1 for j in jobs if j["status"] == "queued")}


# ---------------- settings (Kling Motion Control element-creation, like the Hole AI dashboard) ----------------
_CONFIG_PATH = ROOT / "config.json"
_REFS_DIR = ROOT / "assets" / "refs"
_cfg_lock = threading.Lock()


def _write_config_patch(patch: dict) -> dict:
    """Deep-merge `patch` into config.json on disk and return the new config. Preserves everything else."""
    with _cfg_lock:
        cur = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
        merged = C._deep_merge(cur, patch)
        _CONFIG_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            C.cfg.cache_clear()   # cfg() is @lru_cache — invalidate so C.get() sees the new values in-process
        except Exception:
            pass
    return merged


def _ref_info(path_str: str | None) -> dict:
    """Existence + size for a ref image path (relative to repo root)."""
    if not path_str:
        return {"path": None, "exists": False}
    p = (ROOT / path_str) if not os.path.isabs(path_str) else Path(path_str)
    return {"path": path_str, "exists": p.exists(), "bytes": (p.stat().st_size if p.exists() else 0)}


def mc_settings() -> dict:
    """Current Kling MC element-creation settings for the dashboard panel."""
    mc = C.get("kling.motion_control", {}) or {}
    ec = mc.get("element_creation", {}) or {}
    return {
        "teeth_reference": _ref_info(mc.get("teeth_reference", "assets/refs/scarlett_teeth.jpg")),
        "character_reference": _ref_info(mc.get("character_reference", "assets/refs/scarlett_ref.jpg")),
        "setting_auto": (str(ec.get("setting", "AUTO")).upper() == "AUTO"),
        "teeth_as_last": bool(ec.get("teeth_reference_as_last_image", True)),
        "delete_back_pic": bool(ec.get("delete_last_generated_pic", True)),
        "fresh_element_per_job": bool(ec.get("fresh_element_per_job", True)),
        "best_row": mc.get("best_row", "best"),
        "resolution": C.get("kling.default_resolution", "1080p"),
        "accept_element_terms": bool(mc.get("accept_element_terms", False)),
        "adspower_profile": C.get("kling.adspower_profile", ""),
    }


def _save_ref_image(data_url: str, filename: str) -> str:
    """Decode a base64 data URL and write it under assets/refs/. Returns the repo-relative path."""
    b64 = data_url.split(",", 1)[1] if "," in data_url else data_url
    _REFS_DIR.mkdir(parents=True, exist_ok=True)
    dest = _REFS_DIR / filename
    dest.write_bytes(base64.b64decode(b64))
    return f"assets/refs/{filename}"


def save_mc_settings(body: dict) -> dict:
    """Validate + persist the Kling MC settings from the dashboard panel to config.json."""
    ec, mc, kling = {}, {}, {}
    if "teeth_image" in body and body["teeth_image"]:
        mc["teeth_reference"] = _save_ref_image(body["teeth_image"], "scarlett_teeth.jpg")
    if "character_image" in body and body["character_image"]:
        mc["character_reference"] = _save_ref_image(body["character_image"], "scarlett_ref.jpg")
    if "setting_auto" in body:
        ec["setting"] = "AUTO" if body["setting_auto"] else "MANUAL"
    if "teeth_as_last" in body:
        ec["teeth_reference_as_last_image"] = bool(body["teeth_as_last"])
    if "delete_back_pic" in body:
        ec["delete_last_generated_pic"] = bool(body["delete_back_pic"])
    if "fresh_element_per_job" in body:
        ec["fresh_element_per_job"] = bool(body["fresh_element_per_job"])
    if "best_row" in body:
        mc["best_row"] = body["best_row"]
    if "accept_element_terms" in body:
        mc["accept_element_terms"] = bool(body["accept_element_terms"])
    if "adspower_profile" in body and body["adspower_profile"]:
        kling["adspower_profile"] = str(body["adspower_profile"]).strip()
    if "resolution" in body and body["resolution"] in ("720p", "1080p"):
        kling["default_resolution"] = body["resolution"]
    if ec:
        mc["element_creation"] = ec
    if mc:
        kling["motion_control"] = mc
    if kling:
        _write_config_patch({"kling": kling})
    return mc_settings()


def kie_settings() -> dict:
    """Return non-secret Kie configuration for the password-protected settings page."""
    configured = bool(os.environ.get("KIE_API_KEY", "").strip() or C.key("KIE_API_KEY"))
    return {"configured": configured, "model": C.get("kie.model", "bytedance/seedance-2"),
            "nsfw_checker_default": bool(C.get("kie.nsfw_checker_default", False))}


def save_kie_key(body: dict) -> dict:
    """Store KIE_API_KEY in the VPS .env without ever persisting it in config or returning it."""
    key = str(body.get("api_key") or "").strip()
    if not key:
        return kie_settings()
    if len(key) > 512 or any(ch.isspace() for ch in key):
        raise ValueError("API key must be a single non-empty token.")
    env_path = ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    replaced = False
    out = []
    for line in lines:
        if line.strip().startswith("KIE_API_KEY="):
            out.append("KIE_API_KEY=" + key)
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append("KIE_API_KEY=" + key)
    # Atomic replacement prevents a partial credential write if the service is interrupted.
    env_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".env.kie.", dir=str(env_path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out).rstrip("\n") + "\n")
        try:
            os.chmod(tmp_name, 0o600)
        except Exception:
            pass
        os.replace(tmp_name, env_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    os.environ["KIE_API_KEY"] = key
    return kie_settings()


def _kie_input(body: dict, model: str | None = None) -> dict:
    """Build the selected Kie Seedance 2 or WAN 3.0 input schema.

    The UI accepts one or more comma/newline-separated URLs for each reference
    array; uploaded assets arrive as the same URL fields.  NSFW checking follows
    the request body and defaults to the documented false value.
    """
    def urls(*keys):
        vals = []
        for key in keys:
            value = body.get(key, [])
            if isinstance(value, str):
                value = value.replace("\r", "\n").replace(",", "\n").split("\n")
            elif not isinstance(value, list):
                value = [] if value in (None, "") else [value]
            for item in value:
                item = str(item or "").strip()
                if item and item not in vals:
                    vals.append(item)
        return vals

    def flag(name: str, default: bool = False) -> bool:
        value = body.get(name, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            v = value.strip().lower()
            if v in ("1", "true", "yes", "on"):
                return True
            if v in ("0", "false", "no", "off", ""):
                return False
        return bool(default)

    selected_model = str(model or body.get("model") or C.get("kie.model", "bytedance/seedance-2"))
    if selected_model in {"gpt-image-2-5-sunburst-image-to-image",
                          "gpt-image-2-5-sunburst-text-to-image"}:
        inp = {
            "prompt": str(body.get("prompt") or ""),
            "aspect_ratio": str(body.get("aspect_ratio") or "9:16"),
            "resolution": str(body.get("resolution") or "2K"),
            "background": str(body.get("background") or "opaque"),
        }
        if selected_model.endswith("image-to-image"):
            inp["input_urls"] = urls("input_urls", "input_url") or urls(
                "reference_image_urls", "reference_image_url")
        return inp
    inp = {
        "prompt": str(body.get("prompt") or ""),
        "aspect_ratio": str(body.get("aspect_ratio") or "9:16"),
        "resolution": str(body.get("resolution") or ("720P" if selected_model == "wan/3-0-video" else "720p")),
        "duration": int(body.get("duration") or 5),
        "nsfw_checker": flag("nsfw_checker", bool(C.get("kie.nsfw_checker_default", False))),
        "reference_image_urls": urls("reference_image_urls", "reference_image_url"),
        "reference_video_urls": urls("reference_video_urls", "reference_video_url"),
        "reference_audio_urls": urls("reference_audio_urls", "reference_audio_url"),
    }
    if selected_model == "wan/3-0-video":
        inp.update({
            "audio": flag("audio", flag("generate_audio", True)),
            "reference_file_urls": urls("reference_file_urls", "reference_file_url"),
            "reference_link_urls": urls("reference_link_urls", "reference_link_url"),
        })
        if body.get("seed") not in (None, ""):
            inp["seed"] = int(body["seed"])
    else:
        inp.update({"generate_audio": flag("generate_audio", True),
                    "web_search": flag("web_search", False)})
    for key in ("first_frame_url", "last_frame_url"):
        if str(body.get(key) or "").strip():
            inp[key] = str(body[key]).strip()
    return inp


def kie_dry_run(body: dict) -> dict:
    from clients.kie_client import KieClient
    model = str(body.get("model") or C.get("kie.model", "bytedance/seedance-2"))
    inp = KieClient.validate_input(_kie_input(body, model), model=model)
    out = {"dry_run": True, "model": model, "input": inp}
    if "nsfw_checker" in inp:
        out["nsfw_checker"] = inp["nsfw_checker"]
    return out


def kie_create(body: dict) -> dict:
    from clients.kie_client import KieClient
    model = str(body.get("model") or C.get("kie.model", "bytedance/seedance-2"))
    return KieClient().create_task(_kie_input(body, model), callback_url=body.get("callback_url"),
                                   model=model)


def kie_status(task_id: str) -> dict:
    from clients.kie_client import KieClient
    return KieClient().get_task(task_id)


def kie_public_origin() -> str:
    return (os.environ.get("DASH_PUBLIC_ORIGIN", "").strip()
            or str(C.get("dashboard.public_origin", "")).strip()
            or "http://127.0.0.1:8765").rstrip("/")


def _kie_asset_url(name: str) -> str:
    return f"{kie_public_origin()}/api/kie/assets/{name}"


def autopilot_settings() -> dict:
    """Current KPI-driven autopilot settings for the dashboard panel."""
    ap = C.get("autopilot", {}) or {}
    kpi = ap.get("kpi", {}) or {}
    return {
        "mode": ap.get("mode", "approval"),
        "daily_reel_cap": int(ap.get("daily_reel_cap", 3)),
        "daily_usd_cap": float(ap.get("daily_usd_cap", 3.0)),
        "run_hour": int(ap.get("run_hour", 9)),
        "kpi_enabled": bool(kpi.get("enabled", False)),
        "kpi_metric": kpi.get("metric", "reels_per_week"),
        "kpi_target": kpi.get("target", 21),
        "kpi_prioritize": kpi.get("prioritize", "outliers"),
    }


def save_autopilot_settings(body: dict) -> dict:
    """Persist the KPI-driven autopilot settings from the dashboard to config.json autopilot.*."""
    ap, kpi = {}, {}
    if body.get("mode") in ("approval", "auto"):
        ap["mode"] = body["mode"]
    for k, cast in (("daily_reel_cap", int), ("run_hour", int), ("daily_usd_cap", float)):
        if k in body and body[k] not in (None, ""):
            try:
                ap[k] = cast(body[k])
            except Exception:
                pass
    if "kpi_enabled" in body:
        kpi["enabled"] = bool(body["kpi_enabled"])
    if body.get("kpi_metric") in ("reels_per_week", "subs_per_week", "revenue_per_week", "clicks_per_week"):
        kpi["metric"] = body["kpi_metric"]
    if "kpi_target" in body and body["kpi_target"] not in (None, ""):
        try:
            kpi["target"] = float(body["kpi_target"])
        except Exception:
            pass
    if body.get("kpi_prioritize") in ("converting", "outliers"):
        kpi["prioritize"] = body["kpi_prioritize"]
    if kpi:
        ap["kpi"] = kpi
    if ap:
        _write_config_patch({"autopilot": ap})
    return autopilot_settings()


# ---------------- HTTP ----------------
def _gen_queue_payload() -> dict:
    """Build the Reel Inbox payload outside Handler scope so module aliases stay unambiguous."""
    import genqueue
    import funnels as funnels_module
    import cluster_intelligence as cluster_module
    import carousel_intelligence as carousel_module

    clusters = [{"id": row.get("id"), "label": row.get("label")}
                for row in cluster_module.dataset().get("clusters", [])]
    carousel_clusters = [{"id": row.get("id"), "label": row.get("label")}
                         for row in carousel_module.clusters()]

    def value_id(value):
        if isinstance(value, dict):
            value = value.get("id") or value.get("label") or value.get("name")
        return str(value or "").strip() or None

    tests = []
    for campaign in S.get_campaigns():
        if (not funnels_module.is_deterministic_campaign(campaign) or campaign.get("archived") or
                campaign.get("evidence_domain") == "funnel"):
            continue
        decision = funnels_module.evaluate_campaign(campaign)
        tests.append({
            "id": campaign.get("id"), "name": campaign.get("name"),
            "profile_id": campaign.get("profile_id"), "stage": campaign.get("ofm_stage"),
            "strategy_cluster": campaign.get("strategy_cluster") or {},
            "format": campaign.get("format") or {},
            "position_id": value_id(campaign.get("position")),
            "brand_core_id": value_id(campaign.get("brand_core")),
            "gate_status": decision.get("gate_status"),
            "next_action": decision.get("next_action"),
            "evidence_domain": campaign.get("evidence_domain") or "reel",
            "variants": [{"version": row.get("version")} for row in campaign.get("variants") or []],
        })
    return {
        "items": S.get_gen_queue(), "lanes": genqueue.LANES,
        "intents": genqueue.INTENTS, "methods": genqueue.METHODS,
        "content_types": genqueue.CONTENT_TYPES,
        "video_inputs": genqueue.VIDEO_INPUT_MODES,
        "characters": genqueue.character_profiles(), "clusters": clusters,
        "carousel_clusters": carousel_clusters,
        "tests": tests, "plan": genqueue.latest_plan(),
    }


# Password gate for public access (set DASH_PASSWORD in .env on the VPS). Empty = open (local dev).
_DASH_USER = os.environ.get("DASH_USER", "reels")
_DASH_PASS = os.environ.get("DASH_PASSWORD", "") or C.get("dashboard.password", "")
_BIND = os.environ.get("DASH_BIND", C.get("dashboard.bind", "127.0.0.1"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _authed(self) -> bool:
        if not _DASH_PASS:                      # no password configured -> open (local)
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                u, p = base64.b64decode(h[6:]).decode("utf-8").split(":", 1)
                return u == _DASH_USER and p == _DASH_PASS
            except Exception:
                return False
        return False

    def _usr_reader(self, path) -> bool:
        """Owner 2026-10-19: dot-bridge may read GET /api/usr-library only, from this machine, with its own token.
        Only the token's SHA-256 is kept here (state/.usr_read_token.sha256); no file means the route is off."""
        # 2026-10-19: also the Reel database, for the Reels Factory creative outcome loop (read only), and the loop status
        # summary (clusters, Gate 1, Reel variables, USR) for the bridge loops dashboard and Monday digest.
        if path not in ("/api/usr-library", "/api/reel-db", "/api/loop-status", "/api/next-steps") or self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer ") or len(h) > 300:
            return False
        try:
            want = (ROOT / "state" / ".usr_read_token.sha256").read_text().strip()
        except OSError:
            return False
        import hashlib, hmac
        return bool(want) and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want)

    # Agency connector access (2026-10-19): reads of this instance's own Marketing, plus its funnel targets and mappings.
    _ORG_GET = {"/api/setup-checklist", "/api/accounts", "/api/campaigns", "/api/campaign", "/api/funnel", "/api/funnel/kpis",
                "/api/funnel/mappings", "/api/my-reels", "/api/reel-db", "/api/usr-library", "/api/usr-packages", "/api/test-design",
                "/api/goals", "/api/clusters", "/api/overview", "/api/bonus-channels"}
    _ORG_POST = {"/api/funnel/kpis", "/api/funnel/mappings"}

    def _org_token(self, method, path) -> bool:
        if path not in (self._ORG_GET if method == "GET" else self._ORG_POST if method == "POST" else ()):
            return False
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer ") or len(h) > 300:
            return False
        try:
            want = (ROOT / "state" / ".mcp_org_token.sha256").read_text().strip()
        except OSError:
            return False
        import hashlib, hmac
        return bool(want) and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want)

    _FUNNEL_ROUTES = {("GET", "/api/funnel/kpis"), ("GET", "/api/funnel/mappings"), ("POST", "/api/funnel/kpis"), ("POST", "/api/funnel/mappings")}

    def _factory_token(self, method, path) -> bool:
        """Owner 2026-10-22: the dot bridge attaches approved Reels to the Reel library itself: POST /api/factory/attach only,
        from this machine, with its own token (state/.factory_attach_token.sha256 holds its SHA-256; no file = off)."""
        if method != "POST" or path != "/api/factory/attach" or self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer ") or len(h) > 300:
            return False
        try:
            want = (ROOT / "state" / ".factory_attach_token.sha256").read_text().strip()
        except OSError:
            return False
        import hashlib, hmac
        return bool(want) and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want)

    def _funnel_token(self, method, path) -> bool:
        """Owner 2026-10-19: the hole.fm connector may read/save funnel KPI targets and account source mappings only,
        from this machine, with its own token (state/.mcp_funnel_token.sha256 holds its SHA-256; no file = off)."""
        if (method, path) not in self._FUNNEL_ROUTES or self.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer ") or len(h) > 300:
            return False
        try:
            want = (ROOT / "state" / ".mcp_funnel_token.sha256").read_text().strip()
        except OSError:
            return False
        import hashlib, hmac
        return bool(want) and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want)

    def _unauth(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Reels Command Center"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Content-Length", str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):   # v3 2026-10-26: the client left; no second traceback from a 502 write
            self.close_connection = True

    # ---- v230 ops: Inbox answers + cached summary --------------------------------------------------------------------
    def _ops_person(self):
        """Who is signed in (main workspace): ask HoleAI with the browser's own session cookie, like the bridge does."""
        import urllib.request
        cookies = {}
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k:
                cookies[k] = v
        if not cookies.get("holeai_session") or cookies.get("holeai_t", "main") != "main":
            return None
        try:
            req = urllib.request.Request("http://127.0.0.1:8787/api/auth/status", headers={"Cookie": f"holeai_session={cookies['holeai_session']}"})
            with urllib.request.urlopen(req, timeout=5) as r:
                st = json.loads(r.read())
            people = json.loads(Path("/etc/dot-bridge/config.json").read_text(encoding="utf-8")).get("people") or {}
        except (OSError, ValueError):
            return None
        u = st.get("user") or {}
        if not st.get("authenticated") or not u.get("id"):
            return None
        return people.get(f"main.{u['id']}")

    def _wake_get(self, path):
        import wake_dispatch as WD
        try:
            if path == "/api/wake/plan":
                return self._json(WD.cached("plan", WD.plan_view, 30, None))
            try:
                m = WD.STORE.stat().st_mtime_ns
            except OSError:
                m = 0
            tag = f'W/"wake-{m}-{int(time.time() // 30)}"'
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return
            body = json.dumps(WD.cached("status", WD.status, 30, tag), ensure_ascii=False, default=str).encode("utf-8")
        except Exception as e:  # noqa: BLE001
            return self._json({"error": str(e)[:300]}, 500)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _carousels_get(self):
        import carousel_plan as CP
        import wake_dispatch as WD
        try:
            m = []
            for p in (CP.STORE, WD.STORE):
                try:
                    m.append(p.stat().st_mtime_ns)
                except OSError:
                    m.append(0)
            tag = f'W/"crs-{m[0]}-{m[1] // 60_000_000_000}-{int(time.time() // 30)}"'
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self.send_header("ETag", tag)
                self.end_headers()
                return

            def build():
                d = CP.summary()
                st = WD.status()
                d["maker"] = next(({k: b.get(k) for k in ("status", "last_wake_ict", "today", "cap", "open", "waiting_why")}
                                   for b in st["bots"] if b["bot"] == "carousel_maker"), {})
                d["as_of"] = st.get("as_of") or CP._iso(CP._now())
                d["as_of_ict"] = st.get("as_of_ict")
                return d
            body = json.dumps(WD.cached("carousels", build, 30, tag), ensure_ascii=False, default=str).encode("utf-8")
        except Exception as e:  # noqa: BLE001
            return self._json({"error": str(e)[:300]}, 500)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ops_get(self, path, q):
        import ops_view as OV
        if path == "/api/ops/audit":
            import problems as PB
            return self._json({"rows": PB.audit_rows(24 * 7)[::-1][:500], "policy": PB.policy().get("version")})
        p = OV.OUT
        try:
            m = p.stat().st_mtime_ns
        except OSError:
            m = 0
        view = (q.get("view") or ["all"])[0]
        tag = f'W/"ops-{m}-{view}"'
        if self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.end_headers()
            return
        body = json.dumps(OV.view(view if view in ("all", "ceo", "coo") else "all"), ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- v234 Conquer views (task_v234) ------------------------------------------------------------------------------
    def _conquer_get(self, path, q):
        import conquer_view as CV
        v = path[len("/api/conquer/v1/"):].strip("/")
        if v == "checklists":
            return self._json(CV.checklists())
        if v == "me":
            # v237 (Vincent 2026-10-29 08:42 ICT): Conquer opens on the signed-in person's view (Elle COO, Vincent CEO, else ALL)
            import inbox as IB
            who = self._ops_person()
            role = IB.PERSON.get(who) if who else None
            return self._json({"person": who if role else None, "role": role})
        if v not in ("ceo", "coo", "all"):
            return self._json({"error": "view must be ceo, coo or all"}, 404)
        r = CV.get(v)
        if r["payload"] is None:
            return self._json({"building": True, "view": v}, 202)
        tag = r["etag"]
        if tag and self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.end_headers()
            return
        body = json.dumps(dict(r["payload"], building=r["building"]), ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _conquer_confirm(self, body):
        """v234: a person-only checklist item (email, Authenticator 2FA, profile look) confirmed with one tap by the signed-in
        Elle or Vincent; recorded through the same fresh_accounts update as the Accounts checklist, with name + ICT time."""
        import checklist_auto as CA
        from zoneinfo import ZoneInfo
        who = self._ops_person()
        if who not in ("Vincent", "Elle"):
            return self._json({"error": "Sign in on the dashboard as Elle or Vincent to confirm (only your own tap counts)."}, 403)
        pid, key = str(body.get("profile_id") or ""), str(body.get("key") or "")
        if key not in CA.HUMAN_ONLY:
            return self._json({"error": "Only person-only items are confirmed here; the rest tick themselves from data."}, 400)
        v, code = _account_setup_request("GET", {"profile_id": [pid]})
        if code != 200 or not isinstance(v, dict) or v.get("error"):
            return self._json(v if isinstance(v, dict) else {"error": "account not found"}, code if code != 200 else 400)
        at = datetime.now(ZoneInfo("Asia/Bangkok"))
        ev = f"Confirmed by {who} with one tap in the Conquer {'COO' if who == 'Elle' else 'CEO'} inbox, {at:%a %b %-d %H:%M} ICT"
        r, code = _account_setup_request("POST", body={"profile_id": pid, "action": "update",
                                                       "patch": {"checks": {key: {"confirmed": True, "evidence": ev}}},
                                                       "expected_revision": v.get("revision"), "request_id": f"v234-confirm-{pid}-{key}-{int(time.time())}",
                                                       "reason": f"{who} confirmed: {CA.HUMAN_ONLY[key]} (one tap, Conquer inbox)"})
        if code != 200 or (isinstance(r, dict) and r.get("error")):
            return self._json(r, code if code != 200 else 400)
        return self._json({"ok": True, "by": who, "at_ict": f"{at:%H:%M} ICT", "profile_id": pid, "key": key})

    # ---- v235 personal Inbox + Producer picks (task_v235; Vincent 2026-10-29 09:06 / 09:07 / 09:02 ICT) ---------------------------
    def _v235_send(self, payload, tag):
        if tag and self.headers.get("If-None-Match") == tag:
            self.send_response(304)
            self.send_header("ETag", tag)
            self.end_headers()
            return
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache, private")
        self.send_header("Vary", "Cookie")
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _inbox_get(self, q):
        import inbox as IB
        who = self._ops_person()
        role = IB.PERSON.get(who)
        if not role:   # anyone else: read-only empty state, no items
            return self._json({"schema": "inbox.v1", "role": None, "person": None, "items": [], "read_only": True,
                               "counts": {"unanswered": 0, "new": 0, "blockers": 0, "decisions": 0, "tasks": 0},
                               "empty_text": "The Inbox is personal: sign in as Vincent or Elle."})
        r = IB.get(role)
        if r["payload"] is None:
            if r.get("error"):
                return self._json({"error": "Inbox could not be built: " + r["error"]}, 500)
            return self._json({"building": True, "role": role}, 202)
        return self._v235_send(r["payload"], r["etag"])

    def _picks_get(self):
        import producer_picks as PP
        r = PP.get()
        if r["payload"] is None:
            if r.get("error"):
                return self._json({"error": "Producer picks could not be read: " + r["error"]}, 500)
            return self._json({"building": True}, 202)
        return self._v235_send(r["payload"], r["etag"])

    def _inbox_seen(self, body):
        import inbox as IB
        who = self._ops_person()
        if who not in IB.PERSON:
            return self._json({"error": "only Vincent or Elle have an Inbox"}, 403)
        return self._json(IB.mark_seen(who, body.get("keys") or []))

    def _inbox_answer(self, body):
        """The owner's own click or words only (the signed-in HoleAI session; an agent token never resolves to a person here).
        Problems -> the existing v230 path (_ops_answer: problems.update answer + autoloop.answer + the asking bot's live line);
        a bot question not yet on the Problems list -> autoloop.answer (Vincent only, as v230); a board card -> work_planning
        (the same request path as the board and Self: done / move / owner's reply on the card) + the owning bot's live line."""
        import inbox as IB
        who = self._ops_person()
        role = IB.PERSON.get(who)
        if not role:
            return self._json({"error": "Sign in as Vincent or Elle: only your own click or words count as your answer."}, 403)
        if not isinstance(body, dict) or set(body) - {"key", "text", "option", "action"}:
            return self._json({"error": "An Inbox answer is the signed-in person's own; agents cannot answer on the owner's behalf."}, 400)
        key = str(body.get("key") or "")
        IB.invalidate(role)
        it = next((x for x in IB.build(role)["items"] if x["key"] == key), None)
        if not it:
            return self._json({"error": "This is not in your Inbox any more (answered, moved, or not yours)."}, 404)
        text = str(body.get("text") or "").strip()[:2000]
        opt = None
        if body.get("option") is not None:
            try:
                opt = it["options"][int(body["option"])]
            except (ValueError, TypeError, IndexError):
                return self._json({"error": "unknown option"}, 400)
        try:
            if it["answer_via"] == "card":
                return self._inbox_card(it, who, (opt or {}).get("action") or ("reply" if text else None), text)
            words = " — ".join(x for x in ((opt or {}).get("label") or "", text) if x)
            if not words:
                return self._json({"error": "Pick an option or write a reply first."}, 400)
            if it["answer_via"] == "problem" and (opt or {}).get("action") == "tomorrow":
                import problems as PB   # existing problems_update snooze (back on the list tomorrow), the owner's own click
                from datetime import datetime as _dt, timedelta as _td
                day = (_dt.now(PB.ICT) + _td(days=1)).strftime("%Y-%m-%d")
                PB.update(key, action="snooze", by="owner (dashboard)", until=day, note=f"{who}: move to tomorrow" + (f" - {text}" if text else ""))
                now = PB._now()
                self._v235_event(it["bot"], f"{who} moved to tomorrow: {it['title'][:90]}", key)
                return self._json({"ok": True, "key": key, "author": who, "by": "owner (dashboard)", "at_ict": PB.ict_text(now), "at_utc": now,
                                   "to": it["bot"], "action": "tomorrow"})
            if it["answer_via"] == "problem":
                return self._ops_answer({"problem_id": key, "text": words})
            if it["answer_via"] == "exception":
                if who != "Vincent":
                    return self._json({"error": "This one is Vincent's decision: only his own answer counts."}, 403)
                import autoloop as AL
                import problems as PB
                n = int(key.split("-", 1)[1])
                AL.answer(n, words, by="owner (dashboard)")
                now = PB._now()
                self._v235_event(it["bot"], f"{who} answered: {it['title'][:90]}", key)
                return self._json({"ok": True, "key": key, "author": who, "by": "owner (dashboard)", "at_ict": PB.ict_text(now), "at_utc": now,
                                   "to": it["bot"], "exception": n})
        finally:
            IB.invalidate(role)
        return self._json({"error": "unknown item type"}, 400)

    def _v235_event(self, bot, title, key):
        try:   # the asking / owning bot's live log line at once (same events file as the v230 answer path)
            import dash_v2 as D2
            import problems as PB
            with open(D2.EVENTS, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": PB._now(), "kind": "answer", "bot": str(bot or "").lower().split(" ")[0], "title": title, "item": key}) + "\n")
        except OSError:
            pass

    def _inbox_card(self, it, who, action, text):
        from datetime import datetime, timedelta, timezone as _tz
        import inbox as IB
        now = datetime.now(_tz.utc)
        ict = now.astimezone(IB.ICT)
        at_ict, at_utc = ict.strftime("%a %b %-d %H:%M ICT"), now.strftime("%Y-%m-%dT%H:%M:%SZ")
        stamp = f"{who}, {at_ict} / {now.strftime('%Y-%m-%d %H:%M')} UTC, dashboard Inbox, owner (dashboard)"
        key = it["key"]
        cur = next((t for t in IB._board_tasks() if t.get("id") == key), None) or {}
        reply = f"\n\nOwner reply ({stamp}): {text}" if text else ""
        if action == "done":
            patch = {"status": "done", "done_evidence": (f"Done ({stamp})" + (f": {text}" if text else ""))[:1000]}
            if cur.get("done_checks"):
                patch["done_checks"] = [{"text": c.get("text"), "done": True} for c in cur["done_checks"] if isinstance(c, dict)]
            req = {"action": "status", "task_id": key, "patch": patch}
        elif action == "tomorrow":
            day = (ict + timedelta(days=1)).strftime("%Y-%m-%d")
            patch = {"scheduled_date": day}
            if reply:
                patch["details"] = (str(cur.get("details") or "")[:7800 - len(reply)] + reply)
            req = {"action": "update", "task_id": key, "patch": patch}
        elif action == "reply" and text:
            req = {"action": "update", "task_id": key, "patch": {"details": str(cur.get("details") or "")[:7800 - len(reply)] + reply}}
        else:
            return self._json({"error": "Pick an option or write a reply first."}, 400)
        req.update(request_id=f"{IB.RID}{key}-{int(now.timestamp())}",
                   reason=f"{ {'done': 'Marked done', 'tomorrow': 'Moved to tomorrow', 'reply': 'Owner reply'}[action]} in the Inbox by {who} (owner (dashboard)) {at_ict} / {at_utc}"
                          + (f": {text[:300]}" if text else ""))
        import work_planning as WP
        for _try in range(4):   # same as auto_triage._apply: current revision, retry on a revision conflict
            req["expected_revision"] = WP.view(include_all=True)["revision"]
            res, code = _work_planning_request("POST", body=req)
            if not (code != 200 and res.get("code") == "revision_conflict"):
                break
        if code != 200:
            return self._json({"error": f"The board refused this change ({res.get('code')}): {res.get('error')}", "card_refused": True}, code)
        self._v235_event(it["bot"], f"{who}: {req['reason'][:120]}", key)
        return self._json({"ok": True, "key": key, "author": who, "by": "owner (dashboard)", "at_ict": at_ict, "at_utc": at_utc, "to": it["bot"],
                           "action": action})

    def _ops_answer(self, body):
        import problems as PB
        who = self._ops_person()
        if who not in ("Vincent", "Elle"):
            return self._json({"error": "Sign in on the dashboard as Vincent or Elle to answer (only your own answer counts)."}, 403)
        pid, text = str(body.get("problem_id") or ""), str(body.get("text") or "").strip()
        if not text:
            return self._json({"error": "write the answer"}, 400)
        p = next((x for x in PB._read()["problems"] if x["id"] == pid), None)
        if not p:
            return self._json({"error": "problem not found"}, 404)
        if p["status"] == "solved":
            return self._json({"error": "already solved: " + str(p.get("resolution_note") or "")[:200]}, 409)
        if who == "Elle" and p["owner"] != "coo":
            return self._json({"error": "This one is Vincent's decision: only his own answer counts."}, 403)
        by = "owner (dashboard)" if who == "Vincent" else "coo (dashboard, Elle)"
        n = (p.get("links") or {}).get("exception_n")
        if n and who == "Vincent":
            import autoloop as AL
            try:
                AL.answer(int(n), text, by="owner (dashboard)")
            except (ValueError, TypeError) as exc:
                return self._json({"error": f"question Q{n}: {exc}"}, 400)
        r = PB.update(pid, action="answer", by=by, answer_text=text, author=who)
        try:   # the asking agent's live log line (Conquer) at once
            import dash_v2 as D2
            with open(D2.EVENTS, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": PB._now(), "kind": "answer", "bot": str(p.get("raised_by") or "").lower().split(" ")[0],
                                     "title": f"{who} answered: {p['title'][:90]}", "problem_id": pid}) + "\n")
        except OSError:
            pass
        a = r["problem"].get("answer") or {}
        return self._json({"ok": True, "problem_id": pid, "author": who, "by": by, "at_ict": a.get("at_ict"), "at_utc": a.get("at_utc"),
                           "to": p.get("raised_by"), "exception": n})

    def _dash_stream(self, D2):
        """Live tab v2 event stream: one summary event per change, a comment every 15 s, closed after 10 min (max 5 at once)."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def write(b):
            self.wfile.write(b)
            self.wfile.flush()
        D2.stream(write)

    def _kie_asset(self, name: str):
        """Serve a random-token Kie reference asset without dashboard auth so Kie can fetch it."""
        if not name or Path(name).name != name or ".." in name or "/" in name or "\\" in name:
            return self._json({"error": "not found"}, 404)
        f = (KIE_UPLOAD_DIR / name).resolve()
        if not str(f).startswith(str(KIE_UPLOAD_DIR.resolve())) or not f.is_file():
            return self._json({"error": "not found"}, 404)
        mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if mime.startswith(("video/", "audio/")):
            return self._media_file(f)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(f.stat().st_size))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        with f.open("rb") as src:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _kie_upload(self):
        """Hole-AI-style local file upload: multipart file -> VPS asset URL for Kie."""
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0 or length > KIE_MAX_UPLOAD:
            return self._json({"error": "file is empty or exceeds the 250 MB limit"}, 413)
        ctype = self.headers.get("Content-Type", "")
        if not ctype.lower().startswith("multipart/form-data"):
            return self._json({"error": "multipart upload required"}, 415)
        try:
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers,
                                    environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": ctype})
            item = form["file"] if "file" in form else None
            if item is None or not getattr(item, "filename", None):
                return self._json({"error": "file field required"}, 400)
            mime = (item.type or mimetypes.guess_type(item.filename)[0] or "").lower()
            if mime not in KIE_ALLOWED_MIME:
                return self._json({"error": f"unsupported media type: {mime or 'unknown'}"}, 415)
            ext = Path(item.filename).suffix.lower()
            if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".webm", ".m4v", ".mp3", ".wav", ".m4a", ".aac"}:
                return self._json({"error": "unsupported file extension"}, 415)
            data = item.file.read(KIE_MAX_UPLOAD + 1)
            if not data or len(data) > KIE_MAX_UPLOAD:
                return self._json({"error": "file is empty or exceeds the 250 MB limit"}, 413)
            KIE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            name = secrets.token_urlsafe(18).replace("-", "_").replace(".", "_") + ext
            dest = KIE_UPLOAD_DIR / name
            dest.write_bytes(data)
            try:
                os.chmod(dest, 0o640)
            except Exception:
                pass
            return self._json({"asset_id": name.rsplit(".", 1)[0], "filename": Path(item.filename).name,
                               "mime": mime, "size": len(data), "url": _kie_asset_url(name)})
        except Exception as e:
            return self._json({"error": f"upload failed: {str(e)[:160]}"}, 400)

    def _whiteboard_image(self, name: str):
        if not name or Path(name).name != name or ".." in name or "/" in name or "\\" in name:
            return self._json({"error": "not found"}, 404)
        image_path = (WHITEBOARD_IMAGE_DIR / name).resolve()
        if not str(image_path).startswith(str(WHITEBOARD_IMAGE_DIR.resolve())) or not image_path.is_file():
            return self._json({"error": "not found"}, 404)
        mime = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(image_path.stat().st_size))
        self.send_header("Cache-Control", "private, max-age=31536000, immutable")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        with image_path.open("rb") as source:
            shutil.copyfileobj(source, self.wfile, length=1024 * 1024)

    def _whiteboard_image_upload(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0 or length > WHITEBOARD_IMAGE_MAX_UPLOAD:
            return self._json({"error": "image is empty or exceeds the 12 MB limit"}, 413)
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data"):
            return self._json({"error": "multipart image upload required"}, 415)
        try:
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers,
                                    environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": content_type})
            item = form["file"] if "file" in form else None
            if item is None or not getattr(item, "filename", None):
                return self._json({"error": "image file required"}, 400)
            data = item.file.read(WHITEBOARD_IMAGE_MAX_UPLOAD + 1)
            if not data or len(data) > WHITEBOARD_IMAGE_MAX_UPLOAD:
                return self._json({"error": "image is empty or exceeds the 12 MB limit"}, 413)
            if data.startswith(b"\xff\xd8\xff"):
                extension, mime = ".jpg", "image/jpeg"
            elif data.startswith(b"\x89PNG\r\n\x1a\n"):
                extension, mime = ".png", "image/png"
            elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                extension, mime = ".webp", "image/webp"
            elif data.startswith((b"GIF87a", b"GIF89a")):
                extension, mime = ".gif", "image/gif"
            else:
                return self._json({"error": "use a valid JPG, PNG, WebP, or GIF image"}, 415)
            WHITEBOARD_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
            name = secrets.token_urlsafe(18).replace("-", "_").replace(".", "_") + extension
            destination = WHITEBOARD_IMAGE_DIR / name
            destination.write_bytes(data)
            try:
                os.chmod(destination, 0o640)
            except Exception:
                pass
            return self._json({"ok": True, "filename": Path(item.filename).name, "mime": mime,
                               "size": len(data), "url": f"/api/whiteboard/images/{name}"})
        except Exception as e:
            return self._json({"error": f"image upload failed: {str(e)[:160]}"}, 400)

    def do_HEAD(self):
        # v216b: HEAD for the /media/h/ Higgsfield input links only (import tools often probe size/type first)
        u = urlparse(self.path)
        f = None
        if u.path.startswith("/media/h/"):
            import higgsfield_step as HF
            f = HF.media_verify(u.path[len("/media/h/"):])
        if not f:
            self.send_response(404 if not u.path.startswith("/media/h/") else 403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(f))[0] or "application/octet-stream")
        self.send_header("Content-Length", str(f.stat().st_size))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path.startswith("/api/kie/assets/"):
            return self._kie_asset(u.path.split("/api/kie/assets/", 1)[1])
        if u.path.startswith("/media/s/"):
            # v192 (2026-10-27): a 15-minute signed link to a Story inspiration file for the Story Maker bot
            # (core/story_inspo.media_link); no login, the HMAC signature and expiry are the check, /var/lib/story-inspo only.
            import story_inspo as SI
            f = SI.media_verify(u.path[len("/media/s/"):])
            if not f:
                return self._json({"error": "link invalid or expired"}, 403)
            return self._media_file(f)
        if u.path.startswith("/media/h/"):
            # v216b (2026-10-28): ~6 h signed links to a Reel's Higgsfield inputs (ref pic, identity refs, source clip) for the
            # Grok Producer's own Higgsfield connector (media_import_url); no login, HMAC + expiry, media roots only.
            import higgsfield_step as HF
            f = HF.media_verify(u.path[len("/media/h/"):])
            if not f:
                return self._json({"error": "link invalid or expired"}, 403)
            return self._media_file(f)
        if u.path.startswith("/media/u/"):
            # v213 (2026-10-28): a 15-minute signed link to a USR first-frame vault image for the Grok Analyst's US-fit score
            # (core/usr_frame.media_link); no login, HMAC + expiry, /var/lib/reel-sources/usr-vault images only.
            import usr_frame as UF
            f = UF.media_verify(u.path[len("/media/u/"):])
            if not f:
                return self._json({"error": "link invalid or expired"}, 403)
            return self._media_file(f)
        if u.path.startswith("/media/r/"):
            # v186 (2026-10-26): a 15-minute signed link to a Reel video for the Grok Analyst (core/reel_observation.media_link);
            # no login, the HMAC signature and expiry are the access check, and only the media folders can be served.
            import reel_observation as RO
            f = RO.media_verify(u.path[len("/media/r/"):])
            if not f:
                return self._json({"error": "link invalid or expired"}, 403)
            return self._media_file(f)
        if not self._authed() and not self._usr_reader(u.path) and not self._funnel_token("GET", u.path) and not self._org_token("GET", u.path):
            return self._unauth()
        q = parse_qs(u.query)
        if u.path == "/api/inbox":
            # v235 (Vincent 2026-10-29 09:06 + 09:07 ICT): the signed-in person's own Inbox (core/inbox.py), ETag 304
            return self._inbox_get(q)
        if u.path == "/api/producer-picks":
            # v235 (Vincent 2026-10-29 09:02 ICT): what the Producer picked, read-only (core/producer_picks.py), ETag 304
            return self._picks_get()
        if u.path.startswith("/api/conquer/v1/"):
            # v234 (Vincent 2026-10-29 08:28 + 08:35 ICT): Conquer CEO / COO / ALL views, read-only, ETag 304 (core/conquer_view.py)
            return self._conquer_get(u.path, q)
        if u.path.startswith("/api/dash/v1/"):
            # owner 2026-10-26: live Autopilot dashboard, observe-only (core/dash_live.py; read-only sources, writes blocked)
            import dash_live as DL
            data, code = DL.http_get(u.path[len("/api/dash/v1/"):], q)
            return self._json(data, code)
        if u.path in ("/api/wake/status", "/api/wake/plan"):
            # v236 (task_v236, Vincent 2026-10-29 09:28 ICT): bot wakes panel + this week's Reel job plan, read only, no secrets
            return self._wake_get(u.path)
        if u.path == "/api/carousels/week":
            # v245 (task_v245, Vincent 2026-10-29 21:04-21:07 ICT): Carousels this week (core/carousel_plan.py), read only
            return self._carousels_get()
        if u.path in ("/api/ops/summary", "/api/ops/audit"):
            # v230 (Vincent 2026-10-29 07:05 ICT "make ir real time ... optimixe for efficiency"): one cached JSON, ETag
            return self._ops_get(u.path, q)
        if u.path.startswith("/api/dash/v2/"):
            # owner 2026-10-26: Live tab v2 (core/dash_v2.py): GET only, read-only sources; /stream is Server-Sent Events
            import dash_v2 as D2
            if u.path == "/api/dash/v2/stream":
                return self._dash_stream(D2)
            data, code = D2.http_get(u.path[len("/api/dash/v2/"):], q)
            return self._json(data, code)
        if u.path.startswith("/api/bridge/"):
            return self._bridge_get(u.path, q)
        if u.path == "/api/autoloop":
            import autoloop as AL
            return self._json(AL.status())
        if u.path == "/api/autoloop/costs":
            import money as MO
            return self._json(MO.costs())
        if u.path == "/api/carousel-tests":
            # owner 2026-10-25 (v152): carousel Tests (guide section 5) with their post rows and the evaluator's verdict
            import carousel_ofm as CO
            import funnels as F
            import state as S
            labels = {p["id"]: p.get("label") or p["id"] for p in F.profiles()}
            rows = []
            for c in S.get_campaigns():
                if c.get("evidence_domain") != "carousel" or (c.get("archived") and not q.get("archived")):
                    continue
                try:
                    v = F.evaluate_campaign(c)
                except Exception as exc:
                    v = {"gate_status": "INVALID", "reason": str(exc)[:200]}
                m = c.get("ofm_metrics") or {}
                rows.append({"id": c["id"], "name": c.get("name"), "profile_id": c.get("profile_id"),
                             "account": labels.get(c.get("profile_id"), c.get("profile_id")),
                             "cluster": c.get("strategy_cluster"), "format": c.get("carousel_format") or c.get("format"),
                             "stage": c.get("ofm_stage"), "version": c.get("carousel_version") or "V1",
                             "lane": c.get("carousel_lane"), "archived": bool(c.get("archived")),
                             "posts": m.get("posts") or [], "baseline_posts": m.get("baseline_posts") or [],
                             "primary_kpi": m.get("primary_kpi") or "reach", "package_kpi": m.get("package_kpi"),
                             "validation": c.get("ofm_validation") or {}, "verdict": v})
            return self._json({"tests": rows, "rules": CO.RULES, "kpi_targets": CO.KPI_TARGETS,
                               "packages": CO.NEXT_PACKAGE, "slide_map": CO.SLIDE_MAP})
        if u.path == "/api/carousel-qualification":
            import carousel_qualification as CQ
            import funnels as F
            import carousel_intelligence as CARI
            try:
                data = CQ.dataset(q.get("profile_id", [None])[0])
                data["accounts"] = [{"id": p["id"], "label": p.get("label") or p["id"]}
                                    for p in F.profiles() if not p.get("archived")]
                data["clusters"] = [{"id": c["id"], "label": c.get("label") or c["id"]}
                                    for c in CARI.clusters()]
                return self._json(data)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path in {"/api/usr-packages", "/api/usr-read"}:
            import usr_workflow as U
            import state as S
            try:
                if u.path == "/api/usr-packages":
                    if q.get("compare_id"):
                        pid = q["compare_id"][0]
                        return self._json(U.comparison(
                            {"id": pid, "version": int(q["before"][0])},
                            {"id": pid, "version": int(q["after"][0])}))
                    data = U.read()
                    return self._json({"packages": data["packages"], "bindings": data["bindings"],
                                       "produced": data["produced"], "observations": data["observations"]})
                import funnels as F
                camp = S.get_campaign(q.get("test_id", [""])[0])
                if not camp:
                    return self._json({"error": "Test not found"}, 404)
                return self._json({**U.review_packet(camp), "decision": F.evaluate_campaign(camp)})
            except (KeyError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/reel-workspace":
            import reel_workspace as RW
            ec_id = q.get("ec_id", [""])[0]
            test_id = q.get("test_id", [""])[0]
            try:
                if ec_id and q.get("creative_revision"):
                    version = RW.get_creative_version(ec_id, int(q["creative_revision"][0]))
                    return self._json({"version": version}, 200 if version else 404)
                if ec_id:
                    card = RW.get_card(ec_id)
                    return self._json({"card": card, "publications": RW.publication_links(ec_id),
                                       "can_purge": RW.can_purge(ec_id)},
                                      200 if card else 404)
                if test_id:
                    return self._json(RW.test_workspace(test_id))
                return self._json(RW.query_cards(view=q.get("view", ["active"])[0],
                                                  test_id=q.get("assigned_test", [""])[0],
                                                  search=q.get("search", [""])[0],
                                                  page=int(q.get("page", [1])[0]),
                                                  limit=int(q.get("limit", [18])[0])))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/reel-db":
            # Read-only Reel database: ECs x RVs with stage, origin, Test, output link, publication and stats (core/reel_db.py).
            import reel_db as RDB
            return self._json(RDB.build(test_id=q.get("test_id", [""])[0], profile_id=q.get("profile_id", [""])[0]))
        if u.path.startswith("/api/reel-workspace/media/"):
            import reel_workspace as RW
            media = RW.media_path(u.path.split("/api/reel-workspace/media/", 1)[1])
            return self._media_file(media) if media else self._json({"error": "not found"}, 404)
        if u.path.startswith("/api/reel-inbox") or u.path == "/api/gen/queue":
            try:
                return self._json(_gen_queue_payload())
            except Exception as exc:
                return self._json({"error": f"generation queue unavailable: {str(exc)[:180]}"}, 500)
        if u.path.startswith("/api/whiteboard/images/"):
            return self._whiteboard_image(u.path.split("/api/whiteboard/images/", 1)[1])
        if u.path == "/api/clusters":
            import cluster_intelligence as CI
            import carousel_intelligence as CARI
            payload = CI.dataset()
            carousel_data = CARI.cluster_dataset()
            payload["carousel_clusters"] = carousel_data.get("clusters", [])
            payload["carousels"] = carousel_data.get("carousels", [])
            payload["unassigned_carousels"] = carousel_data.get("unassigned_carousels", [])
            payload.setdefault("coverage", {})["carousel_cluster_count"] = len(payload["carousel_clusters"])
            payload["coverage"]["carousel_count"] = len(payload["carousels"])
            payload["media_domains"] = ["reel", "carousel"]
            return self._json(payload)
        if u.path == "/api/research/workspace":
            import research_workspace as RW
            return self._json(RW.snapshot())
        if u.path == "/api/research/market":
            import board_data
            import cluster_intelligence as CI
            import carousel_intelligence as CARI
            dataset = CI.dataset()
            carousel_data = CARI.cluster_dataset()
            carousels = carousel_data.get("carousels", [])
            known_urls = {str(row.get("url") or "") for row in dataset.get("reels", [])}
            pending = []
            for group in board_data.market().get("formats", []):
                if str(group.get("name") or "").lower() != "uncategorized":
                    continue
                for reel in group.get("embeds", []):
                    if str(reel.get("url") or "") not in known_urls:
                        pending.append(reel)
            return self._json({**dataset,
                "carousel_clusters": carousel_data.get("clusters", []),
                "carousels": carousels, "uncategorized": [
                row for row in dataset.get("reels", []) if not row.get("normalized_cluster_id")
            ] + [row for row in carousels if not row.get("normalized_cluster_id")] + pending})
        if u.path == "/api/research/trends":
            import board_data
            import cluster_intelligence as CI
            import trend_analysis as TA
            dataset = CI.dataset()
            known_urls = {str(row.get("url") or "") for row in dataset.get("reels", [])}
            pending = [row for row in dataset.get("reels", [])
                       if not row.get("normalized_cluster_id")]
            pending.extend(row for row in board_data.market_uncategorized()
                           if str(row.get("url") or "") not in known_urls)
            return self._json(TA.snapshot(dataset, uncategorized=pending))
        if u.path == "/api/research/dossier":
            import research_workspace as RW
            try:
                return self._json(RW.creator_dossier(q.get("handle", [""])[0]))
            except Exception as exc:
                return self._json({"error": str(exc)[:240]}, 404)
        if u.path == "/api/reel-intelligence":
            import reel_intelligence as RI
            content_id = q.get("content_id", [""])[0]
            record = RI.get(content_id)
            return self._json({"content_id": content_id, "record": record},
                              200 if record is not None else 404)
        if u.path == "/api/carousel-intelligence":
            import carousel_intelligence as CI
            content_id = q.get("content_id", [""])[0]
            if content_id:
                record = CI.get(content_id)
                return self._json({"content_id": content_id, "record": record},
                                  200 if record is not None else 404)
            return self._json({"schema_version": CI.SCHEMA_VERSION,
                               "records": CI.records(),
                               "measurement_boundary": CI.measurement_boundary()})
        if u.path == "/api/carousel-ingredient-bank":
            import carousel_intelligence as CI
            return self._json(CI.ingredient_bank(q.get("cluster_id", [""])[0]))
        if u.path == "/api/carousel-ofm":
            import carousel_ofm as CO
            return self._json({"schema_version": CO.SCHEMA_VERSION, "rules": CO.RULES,
                               "stages": sorted(CO.STAGES),
                               "reel_cluster_pass_eligible": False})
        if u.path == "/api/ingredient-bank":
            import episode_cards as EC
            try:
                return self._json(EC.ingredient_bank(q.get("cluster_id", [""])[0]))
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/execution-concepts":
            import state as state_module
            return self._json({"cards": state_module.get_episode_cards()})
        if u.path == "/api/brand-cores":
            import brand_assets as BA
            return self._json(BA.registry())
        if u.path == "/api/storyboards":
            import storyboard_pipeline as SB
            package_id = q.get("id", [""])[0]
            if package_id:
                package = SB.get_package(package_id)
                return self._json({"package": package}, 200 if package else 404)
            return self._json({"packages": SB.list_packages()})
        if u.path == "/api/business-state":
            import business_state as BS
            return self._json(BS.route())
        if u.path == "/api/reel-lineage":
            import reel_lineage as RL
            profile_id = q.get("profile_id", [None])[0] or None
            test_id = q.get("test_id", [None])[0] or None
            return self._json({"schema_version": RL.SCHEMA_VERSION,
                               "records": RL.records(profile_id=profile_id, test_id=test_id),
                               "coverage": RL.coverage(profile_id=profile_id, test_id=test_id)})
        if u.path.startswith("/clusters/evidence/"):
            rel = u.path.split("/clusters/evidence/", 1)[1]
            base = (ROOT / "clusters" / "evidence").resolve()
            evidence = (base / rel).resolve()
            if str(evidence).startswith(str(base)) and evidence.exists() and evidence.is_file():
                return self._file(evidence)
            return self._json({"error": "not found"}, 404)
        if u.path in ("/clusters", "/clusters/") or (
                u.path.startswith("/clusters/") and "." not in u.path.rsplit("/", 1)[-1]):
            return self._file(ROOT / "clusters" / "index.html")
        if u.path in ("/whiteboard", "/whiteboard/"):
            return self._file(ROOT / "whiteboard" / "dist" / "index.html")
        if u.path.startswith("/whiteboard/"):
            rel = u.path.split("/whiteboard/", 1)[1]
            dist = (ROOT / "whiteboard" / "dist").resolve()
            f = (dist / rel).resolve()
            if str(f).startswith(str(dist)) and f.exists() and f.is_file():
                return self._file(f)
            return self._json({"error": "not found"}, 404)
        if u.path in ("/", "/index.html"):
            return self._file(ROOT / "dashboard" / "index.html")
        if u.path.startswith("/assets/hole/"):
            # hole.fm UI layer (sidebar, page headers, Today / Tests / Reels views): plain files Codex can edit.
            base = (ROOT / "dashboard" / "assets" / "hole").resolve()
            f = (base / u.path.split("/assets/hole/", 1)[1]).resolve()
            if str(f).startswith(str(base)) and f.is_file():
                return self._file(f)
            return self._json({"error": "not found"}, 404)
        if u.path == "/api/funnel-period":
            # Funnel widgets (core/funnel_period.py): period=7|30|all (cached hourly) or custom with from/to (computed now, ~20 s).
            import funnel_period as FP
            try:
                return self._json(FP.build(q.get("period", ["30"])[0], q.get("from", [None])[0], q.get("to", [None])[0]))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception:
                return self._json({"error": "The Production funnel could not be read. Try again."}, 502)
        if u.path == "/api/polaris":
            # Subscribers, first buyers and NET per 1M views for 14 / 30 days / all time (core/polaris.py); Maturing until mature.
            import polaris as PL
            try:
                return self._json(PL.compute(q.get("window", ["30"])[0]))
            except Exception as exc:
                return self._json({"error": "Polaris could not be read: " + str(exc)[:200]}, 502)
        if u.path == "/api/codex-skill":
            # The SKILL.md for a creator's own Codex (core/codex_skill.py): API-only, token-based, no code changes.
            import codex_skill as CS
            body = CS.skill_md().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="SKILL.md"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/team-hours":
            import team_hours as TH
            return self._json(TH.view(q.get("week", [""])[0] or None))
        if u.path == "/api/business-view":
            # The business for other hole.fm apps (Self Transcendence): Macro, the one thing, KPIs, objectives, people's tasks.
            import business_view as BV
            try:
                from dashboard import task_sync as TS
                bv = (_OC.business_view if _OC else BV.view)(max_age=0 if q.get("fresh", ["0"])[0] == "1" else 60)   # v233: one build at a time
                return self._json({**bv, "tasks": TS.filter_tasks(bv.get("tasks"))})
            except Exception as exc:
                return self._json({"error": "The business view could not be built: " + str(exc)[:200]}, 502)
        if u.path == "/api/business-sync":
            # One task list (owner 2026-10-21): Self polls this cheap stamp + Weekly work + people's automatic tasks.
            from dashboard import task_sync as TS
            try:
                return self._json(TS.view())
            except Exception as exc:
                return self._json({"error": "The task sync could not be built: " + str(exc)[:200]}, 502)
        if u.path == "/api/codex-cli":
            # holefm.py: the CLI + MCP server a Codex uses with a Marketing API token (stdlib Python, one file).
            body = (ROOT / "dashboard" / "assets" / "hole" / "holefm.py").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/x-python; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="holefm.py"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/state-files":
            # Data files for a creator's Codex (core/state_files.py): ?name=<file> reads one; no name lists them.
            import state_files as SF
            name = q.get("name", [""])[0]
            try:
                return self._json({"name": name, "data": SF.read(name)} if name else SF.listing())
            except (ValueError, OSError) as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/setup-checklist":
            # What this organization has set up and what is left (owner 2026-10-19). Read only; never returns secrets.
            import instance_settings as IS, funnels as F, state as S
            items = []
            def add(i, label, ok, detail, fix, warn=False, link=""):
                items.append({"id": i, "label": label, "status": "ok" if ok else ("warn" if warn else "todo"), "detail": detail, "fix": "" if ok else fix, "link": link})
            st = IS.status()
            zern = next((k for k in st.get("keys") or [] if k.get("name") == "ZERNIO_API_KEY"), {})
            add("zernio", "Zernio connected (tracks your Instagram Reels and stats)", bool(zern.get("set")), "set" if zern.get("set") else "not set",
                "Settings > Connections: paste your Zernio API key.")
            profs = F.profiles()
            add("accounts", "Your Instagram accounts are added", bool(profs), f"{len(profs)} accounts", "Accounts > Add account.")
            try:
                # Bridge and Stacked links exist only from Stage A onward: earlier accounts need no mapping yet.
                staged = {str(c.get("profile_id")) for c in S.get_campaigns() if (c.get("ofm_stage") or "account_qualification") != "account_qualification"}
                maps = [m for m in F.account_source_mappings().get("profiles") or [] if str(m.get("profile_id")) in staged]
                okc = sum(1 for m in maps if (m.get("integrity") or {}).get("ok"))
                add("funnel", "Every account at Stage A or later has its funnel mapped (bridge page / Stacked links)", okc == len(maps),
                    f"{okc} of {len(maps)} Stage A+ accounts" if maps else "no account at Stage A yet",
                    "Funnel page: add the bridge page and Stacked link IDs for each Stage A+ account.")
            except Exception:
                add("funnel", "Every account's funnel is mapped (bio page / Stacked links)", False, "not readable", "Funnel page.", warn=True)
            try:
                import usr_library as UL
                n = len(UL.summary())
            except Exception:
                n = 0
            add("usr", "A USR thesis exists (outfits, backgrounds, presentation)", n > 0, f"{n} theses", "USR page > New thesis, then add approved outfits and backgrounds.")
            try:
                import test_design as TD
                td = TD.get()
            except Exception:
                td = None
            add("test_design", "Test design is set (ECs x RVs per stage)", bool(td), "set" if td else "not set", "Settings > Test design.")
            camps = S.get_campaigns()
            add("first_test", "Your first Test is created", bool(camps), f"{len(camps)} Tests", "Tests > New Test (needs an account and a Cluster).")
            tenant = bool(st.get("tenant"))
            add("dot", "dot (ChatGPT) is connected with the weekly digest scheduled", False,
                "not available for agency accounts yet" if tenant else "status on the Engine dashboard (Reels Factory > Engine)",
                "Ask hole.fm to switch dot on for this account." if tenant else "Settings card 'dot (ChatGPT)', then a ChatGPT scheduled task every Monday.",
                warn=True, link="" if tenant else "https://ai.holeacquisition.com/bridge/jobs/loops")
            add("chatting", "Chatting launch checklist is green (Stacked, AI key, fans, polling, alerts, live sending)", False,
                "see HoleAI Settings > AI connection", "Open HoleAI Settings > AI connection and finish every step.", warn=True, link="https://ai.holeacquisition.com/")
            add("generation", "Generation key set in HoleAI (WaveSpeed: Seedance, WAN, GPT Image, Nano Banana and ElevenLabs voices)", False,
                "see HoleAI Settings > Connections", "HoleAI Settings > Connections: paste the WaveSpeed key.", warn=True, link="https://ai.holeacquisition.com/")
            done = sum(1 for x in items if x["status"] == "ok")
            return self._json({"items": items, "done": done, "total": len(items), "tenant": tenant})
        if u.path == "/api/settings/connections":
            # This instance's own connections (core/instance_settings.py): which keys are set, never their values.
            import instance_settings as IS
            return self._json(IS.status())
        if u.path == "/api/team":
            # Team & roles (core/team.py): members, task owners, working agreement; ?format=md for Codex.
            import team as TM
            if q.get("format", [""])[0] == "md":
                body = TM.markdown().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return self._json(TM.view())
        if u.path == "/api/goals":
            # Weekly KPIs / monthly OKRs (core/goals.py): this week's targets vs actuals; ?week=YYYY-MM-DD&fresh=1.
            import goals as G
            try:
                return self._json(G.view(q.get("week", [""])[0] or None, max_age=0 if q.get("fresh", ["0"])[0] == "1" else 300))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/zernio/test-reels":
            # The Assign Reels picker: live Zernio Reels for one account (?profile=&days=&fresh=1) and the accounts to filter by.
            import zernio_insights as Z, funnels as FN
            accounts = [{"id": p["id"], "handle": p.get("ig_handle"), "label": p.get("label")}
                        for p in FN.profiles() if p.get("zernio_account_id")]
            try:
                data = Z.test_candidates(q.get("profile", [""])[0], int(q.get("days", ["90"])[0] or 90),
                                         fresh=q.get("fresh", ["0"])[0] == "1")
            except ValueError as exc:
                return self._json({"error": str(exc), "accounts": accounts}, 400)
            except Exception as exc:
                return self._json({"error": "Zernio read failed: " + str(exc)[:200], "accounts": accounts}, 502)
            return self._json({**data, "accounts": accounts})
        if u.path == "/api/qualification-read":
            # A Test's structured qualification read (Zernio reach/views + hand-entered organic US) and its gate.
            import reel_schedule as RS, state as ST
            camp = ST.get_campaign(q.get("test_id", [""])[0])
            if not camp:
                return self._json({"error": "test not found"}, 404)
            return self._json({"test_id": camp.get("id"), "read": camp.get("qualification_read"),
                               "history": len(camp.get("qualification_read_history") or []),
                               "stage": camp.get("ofm_stage"), "summary": RS.read_summary(camp), "decision": __import__("funnels").evaluate_campaign(camp)})
        if u.path == "/api/operating-state":
            # Read-only: where the business is, the one bottleneck, tests by stage. Same record for Codex.
            import operating_state as OS
            state = _os_state(OS)
            try:
                from dashboard import task_sync as TS
                if TS.closed_today():
                    state = {**state, "tasks": TS.filter_tasks(state.get("tasks"))}
            except Exception:
                pass
            if q.get("format", [""])[0] == "md":
                body = OS.brief(state, test_id=q.get("test", [""])[0], ec_id=q.get("ec", [""])[0], review=q.get("review", [""])[0] == "1").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            return self._json(state)
        if u.path == "/assets/carousel-qualification.js":
            return self._file(ROOT / "dashboard" / "assets" / "carousel-qualification.js")
        if u.path == "/assets/reel-schedule.js":
            return self._file(ROOT / "dashboard" / "assets" / "reel-schedule.js")
        if u.path == "/api/reel-schedule":
            import reel_schedule as RS
            return self._json(RS.view(q.get("profile", [None])[0] or None))
        if u.path == "/api/overview":
            return self._json(overview())
        if u.path == "/api/control":
            import control_center
            return self._json(control_center.build_demo() if q.get("demo", [""])[0] == "stages"
                              else control_center.build())
        if u.path == "/api/production-factory":
            import control_center
            profile_id = q.get("profile_id", [""])[0]
            account = next((row for row in control_center.build().get("accounts", [])
                            if str(row.get("id")) == str(profile_id)), None)
            return self._json({"factory": (account or {}).get("factory")}, 200 if account else 404)
        if u.path == "/api/board":
            return self._json(board())
        if u.path == "/api/market":
            import board_data
            w = q.get("window", [None])[0]
            return self._json(board_data.market(window_days=int(w) if w and str(w).isdigit() else None))
        if u.path == "/api/competitors":
            import board_data
            return self._json(board_data.competitors())
        if u.path == "/api/funnel":
            import board_data
            sel = (q.get("sel", [None])[0] or q.get("handle", [None])[0])
            return self._json(board_data.funnel(sel, window=q.get("window", [None])[0]))
        if u.path == "/api/funnel/mappings":
            import funnels as F
            return self._json(F.account_source_mappings())
        if u.path == "/api/accounts":
            import funnels as F
            return self._json(F.accounts_view())
        if u.path == "/api/daily-ops":
            # Owner 2026-10-21: Stories daily ops (3 a day per account, one shared set of 21 a week, bank, runway).
            import stories as STO
            return self._json(STO.daily_ops())
        if u.path == "/api/fb-feed":
            # v197 (Vincent 2026-10-27): FB Reels feed queue: Mode 1 recycled IG Reels + Mode 2 Elle's weekly folder (read only)
            import fb_feed as FBF
            return self._json(FBF.queue_view(q.get("week", [None])[0]))
        if u.path == "/api/bonus-channels":
            # Owner 2026-10-21: Facebook / Snapchat bonus channels (repost IG Reels; never tested), read-only stats.
            from dashboard import bonus_channels as BC
            if q.get("fresh", [None])[0]:
                BC.clear()
            return self._json(BC.view(q.get("window", ["month"])[0] or "month"))
        if u.path == "/api/work-planning":
            # owner 2026-10-22: goal tasks name the exact gap and action (dashboard/task_todo.py; read only)
            _wp = _work_planning_request("GET", query=q)
            try:
                from dashboard import task_todo as _TT
                _wp = (_TT.annotate(_wp[0]),) + tuple(_wp[1:]) if isinstance(_wp, tuple) else _TT.annotate(_wp)
            except Exception:
                pass
            return self._json(*_wp) if isinstance(_wp, tuple) else self._json(_wp)
        if u.path == "/api/production-runway":
            # owner 2026-10-21: days of finished Reels ready vs what the accounts and open tests need
            from dashboard import prod_runway as PR
            return self._json(PR.view())
        if u.path == "/api/system-map":
            # v227 (task_v227, Vincent 2026-10-28 23:04 ICT): the System map, read only (snapshot of reels-system-map.timer)
            import system_map as SM
            try:
                return self._json(SM.snapshot())
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/qual-bank":
            # v228 (task_v228, Vincent 2026-10-28 23:06 / 23:12 ICT): Qualification bank count + newest, read only
            import qual_bank as QB
            try:
                return self._json(QB.summary())
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/desire-pos":
            # v225 (task_v225, Vincent 2026-10-28 22:36 ICT): the Desire / POS / Model view, read only
            import market_desire as MD
            try:
                return self._json(MD.overview())
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/test-labels":
            # v220 (task_v220): plain test labels "camp_0010 · V2 · BG: Miami balcony night" (Test IDs unchanged)
            import reel_factory as RF
            return self._json(RF.labels())
        if u.path == "/api/test-timeline/prep-options":
            import test_timeline as TL
            return self._json(TL.prep_options())
        if u.path == "/api/test-timeline":
            return self._json(*_test_timeline_request("GET", query=q))
        if u.path == "/api/production-timeline":
            # v233 (Vincent 2026-10-29 08:17 ICT): one row per Production run, same component as the Test timeline.
            # Read only; the rows are ops_summary's production list (core/production_timeline.py).
            import production_timeline as PT
            try:
                tag = 'W/"pt-%s"' % "-".join(str(p.stat().st_mtime_ns) if p.exists() else "0" for p in (PT.SUMMARY, PT.OPS))
                if self.headers.get("If-None-Match") == tag:
                    self.send_response(304)
                    self.send_header("ETag", tag)
                    self.end_headers()
                    return
                body = json.dumps(PT.view(), ensure_ascii=False, default=str).encode("utf-8")
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": "The Production timeline could not be built: " + str(exc)[:200]}, 502)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("ETag", tag)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/ec-board":
            import ec_board as EB
            try:
                return self._json(EB.board((q.get("test_id") or [""])[0]))
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/ec-board/ec":
            import ec_board as EB
            import reel_observation as ROB
            try:
                out = EB.ec((q.get("ec_id") or [""])[0], (q.get("test_id") or [None])[0])
                try:
                    out["analyzer"]["estimate"] = ROB.estimate_ec(out["ec_id"], out["test_id"]) if out.get("test_id") else None
                    reqs = ROB._requests().get("requests") or []
                    out["analyzer"]["request"] = next((r for r in reversed(reqs) if r.get("ec_id") == out["ec_id"]), None)
                except Exception as e:
                    out["analyzer"]["estimate_error"] = str(e)[:200]
                return self._json(out)
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/board-media":
            import ec_board as EB
            f = EB.media_path((q.get("p") or [""])[0])
            if not f:
                return self._json({"error": "not found"}, 404)
            return self._media_file(f) if f.suffix.lower() == ".mp4" else self._file(f)
        if u.path == "/api/cluster-choice":
            import cluster_choice as CCH
            import state as S
            test = S.get_campaign((q.get("test_id") or [""])[0])
            if not test:
                return self._json({"error": "Test not found"}, 404)
            posted = any(r.get("published_at") for r in ((test.get("qualification_read") or {}).get("rows") or []))
            nxt = {"needed": False, "choice": CCH._read().get("next:" + test["id"])}
            try:
                import next_test as NT
                gg = (NT.guide(test["id"]).get("tests") or [{}])[0]
                st = next((x for x in gg.get("steps") or [] if x.get("code") in CCH.NEXT_CLUSTER_CODES), None)
                if st:
                    nxt.update(needed=True, failed_cluster=gg.get("cluster"), title=st.get("title"),
                               suggested=(st.get("proposal") or {}).get("next_clusters") or [])
            except Exception as e:
                nxt["error"] = str(e)[:200]
            return self._json({"test_id": test["id"], "stage": test.get("ofm_stage"), "posted": posted,
                               "cluster": CCH.check(test), "usr": CCH.usr_check(test), "next": nxt})
        if u.path == "/api/looks":
            import look_loop as LL
            try:
                return self._json(LL.build((q.get("profile_id") or [None])[0], (q.get("cluster") or [None])[0]))
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/account-setup":
            return self._json(*_account_setup_request("GET", query=q))
        if u.path == "/api/test-management":
            return self._json(*_test_management_request("GET", query=q))
        if u.path == "/api/campaigns":
            import board_data
            import cluster_intelligence as CI
            import carousel_intelligence as CARI
            payload = board_data.campaigns()
            payload["clusters"] = [
                {"id": row.get("id"), "label": row.get("label")}
                for row in CI.dataset().get("clusters", [])
                if row.get("id") and row.get("label")
            ]
            payload["carousel_clusters"] = [
                {"id": row.get("id"), "label": row.get("label")}
                for row in CARI.clusters()
                if row.get("id") and row.get("label")
            ]
            return self._json(payload)
        if u.path == "/api/my-reels":
            import zernio_insights as Z
            payload = Z.view(q.get("profile", [None])[0] or None)
            import reel_schedule as RS
            payload["scheduled_tracking"] = RS.view(q.get("profile", [None])[0] or None)
            # The public dashboard runs on Linux with a headless AdsPower browser. It can collect
            # Insights and surface LOGIN_REQUIRED, but a human must finish login from the Windows PC.
            # Tell the UI which action is possible so it never promises to open an invisible VPS tab.
            payload["runtime"] = {
                "kind": "desktop" if os.name == "nt" else "server",
                "can_open_visible_adspower": os.name == "nt",
            }
            return self._json(payload)
        if u.path == "/api/whiteboard/reels":
            import whiteboard as W
            return self._json(W.reel_library())
        if u.path == "/api/whiteboard/boards":
            import whiteboard as W
            return self._json(W.list_boards())
        if u.path == "/api/whiteboard/board":
            import whiteboard as W
            try:
                return self._json(W.load_board(q.get("id", ["main"])[0]))
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/whiteboard/reel/import":
            job_id = q.get("id", [""])[0]
            with _lock:
                job = dict(_jobs.get(job_id) or {})
            if not job or job.get("type") != "reel_import":
                return self._json({"error": "import job not found"}, 404)
            return self._json(job)
        if u.path == "/api/settings":
            return self._json(mc_settings())
        if u.path == "/api/settings/kie":
            return self._json(kie_settings())
        if u.path == "/api/kie/status":
            try:
                return self._json(kie_status(q.get("task_id", [""])[0]))
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/autopilot":
            return self._json(autopilot_settings())
        if u.path == "/api/test-design":
            import test_design as TD
            return self._json(TD.get())
        if u.path == "/api/imported-posts":
            # Owner 2026-10-19: published posts exactly matched to Zernio but without EC/RV lineage (core/imported_posts.py).
            import imported_posts as IPS
            return self._json({"posts": IPS.records(q.get("profile_id", [""])[0] or None)})
        if u.path == "/api/account-stage":
            # v231: the one source of account stage (core/account_stage.py), read only; ETag = the stores' fingerprint
            import account_stage as _AST
            _d = _AST.build(fresh=q.get("fresh", [""])[0] == "1")
            return self._json({"summary": _d["summary"], "tiles": _d["tiles"], "as_of": _d["as_of"], "as_of_ict": _d["as_of_ict"],
                               "accounts": [{k: v for k, v in a.items() if k != "production_groups"} for a in _d["accounts"]
                                            if a["stage"] != "archived" or q.get("all", [""])[0] == "1"]})
        if u.path == "/api/roadmap":
            # Read only (owner 2026-10-20): the 20K plan as a game map - levels, money, party, quest.
            import roadmap as RM
            data = RM.build(fresh=q.get("fresh", [""])[0] == "1")
            try:  # Dot reads the last map from this snapshot (the connector cannot rebuild it)
                import json as _j, time as _t
                _snap = ROOT / "state" / "roadmap_snapshot.json"
                _tmp = _snap.with_name(".roadmap_snapshot.tmp")
                _tmp.write_text(_j.dumps({"saved_at": _t.strftime("%Y-%m-%dT%H:%M:%S"), "data": data}, default=str), encoding="utf-8")
                _tmp.replace(_snap)
            except Exception:
                pass
            return self._json(data)
        if u.path == "/api/next-steps":
            # Owner 2026-10-19: Today shows the same next steps Dot reads (core/next_test.guide), cached 5 minutes.
            import time as _t, next_test as NT
            cache = getattr(Handler, "_next_steps_cache", None)
            try:   # v231: a stage-relevant write (decision, archive, override, role) rebuilds the list at once
                import account_stage as _AST
                _nfp = _AST._fingerprint()
            except Exception:
                _nfp = None
            if cache and getattr(Handler, "_next_steps_fp", None) != _nfp:
                cache = None
            Handler._next_steps_fp = _nfp
            if not cache or _t.time() - cache[0] > 300 or "fresh" in u.query:
                # 2026-10-21: one build at a time (~12 s); callers that arrive meanwhile wait and share it
                with _NS_LOCK:
                    cache = getattr(Handler, "_next_steps_cache", None)
                    if not cache or _t.time() - cache[0] > (300 if "fresh" not in u.query else 20):
                        try:  # owner 2026-10-20: the system creates the test cards each account's stage needs (core/auto_tests.py)
                            import auto_tests as AT
                            AT.ensure()
                        except Exception:
                            pass
                        try:
                            cache = (_t.time(), NT.guide())
                        except Exception as e:
                            return self._json({"error": str(e)[:300]}, 500)
                        Handler._next_steps_cache = cache
            try:  # owner 2026-10-20: who owns each test's move (CEO / COO / Dot), read fresh so a takeover shows at once
                import assignments as _AS
                _asg = _AS.view()
            except Exception as e:
                _asg = {"error": str(e)[:200]}
            return self._json({"cached_at": cache[0], **cache[1], "assignments": _asg})
        if u.path == "/api/assignments":
            import assignments as _AS
            return self._json(_AS.view())
        if u.path == "/api/media-cleanup":
            # Owner 2026-10-20: videos are kept only while analysis needs them; then the Instagram embed is shown.
            import media_cleanup as _MC
            r = _MC.last_report() or _MC.preview()
            return self._json({**{k: v for k, v in r.items() if k != "files"}, "files": (r.get("files") or [])[:60],
                               "keep_list": sorted(_MC.keep_list())})
        if u.path == "/api/loop-status":
            # Owner 2026-10-19 "close every loop": one read-only summary for the bridge loops dashboard and Monday digest.
            import cluster_evidence as CE, reel_observation as RO, tracking_check as TC, usr_evidence as UE
            out = {}
            try:
                props = CE.proposals()
                out["clusters"] = {"pending_changes": [{k: p[k] for k in ("cluster_id", "current_level", "proposed", "why")} for p in props if p["change"]],
                                   "missing_role": sum(1 for p in props if not p.get("primary_role")),
                                   "missing_assessment": sum(1 for p in props if not p.get("assessment")), "total": len(props)}
            except Exception as e:
                out["clusters"] = {"error": str(e)[:200]}
            try:
                g = TC.check()
                out["gate1"] = {"status": g["status"], "failing": [a.get("handle") or a["profile_id"] for a in g["accounts"] if a["status"] == "FAIL"]
                                + [t["test_id"] for t in g["tests"] if t["status"] == "FAIL"],
                                "baseline_warnings": [{"test_id": x.get("test_id"), "status": x.get("current_status")}
                                                      for x in g.get("baselines") or [] if x.get("test_id")]}
                g2 = g.get("gate2") or {}
                out["gate2"] = {"status": g2.get("status"), "flagged": [{"handle": x.get("handle"), "status": x.get("status"), "detail": x.get("detail")}
                                                                       for x in g2.get("accounts") or [] if x.get("status") != "PASS"]}
            except Exception as e:
                out["gate1"] = {"error": str(e)[:200]}
            try:
                recs = RO.list_records()
                reqs = RO._requests()["requests"]
                out["variables"] = {"records": len(recs), "flagged": sum(1 for r in recs if r.get("flags")),
                                    "unconfirmed": sum(1 for r in recs if (r.get("review") or {}).get("status") == "ai_draft"),
                                    "queued": sum(1 for r in reqs if r.get("status") in ("queued", "running")),
                                    "spent_usd": round(sum(r.get("cost_usd") or 0 for r in recs), 3)}
            except Exception as e:
                out["variables"] = {"error": str(e)[:200]}
            try:
                import time as _t, next_test as NT
                cache = getattr(Handler, "_next_steps_cache", None)
                if not cache or _t.time() - cache[0] > 300:
                    cache = (_t.time(), NT.guide())
                    Handler._next_steps_cache = cache
                gd = cache[1]
                allst = [st for t in gd.get("tests") or [] for st in t.get("steps") or []] + list(gd.get("portfolio") or []) \
                    + list(gd.get("production") or []) + list(gd.get("lanes") or [])
                allst.sort(key=lambda st: st.get("priority", 9))
                out["next_steps"] = {"total": len(allst), "needs_owner": sum(1 for st in allst if st.get("needs_owner")),
                                     "priority_1": sum(1 for st in allst if st.get("priority") == 1),
                                     "top": [st.get("title") for st in allst[:5]],
                                     "economics": (gd.get("economics") or {}).get("status")}
            except Exception as e:
                out["next_steps"] = {"error": str(e)[:200]}
            try:
                import funnels as _F, state as _S
                outs = {}
                for t in _S.get_campaigns():
                    if not isinstance(t, dict) or t.get("archived") or not t.get("ofm_stage") or t.get("evidence_domain") not in (None, "reel"):
                        continue
                    try:
                        v = _F.evaluate_campaign(t)
                    except Exception:
                        v = {}
                    att = (v.get("measurements") or {}).get("attention") or {}
                    rows = [r for r in (t.get("qualification_read") or {}).get("rows") or [] if r.get("status") != "removed"]
                    sc = t.get("strategy_cluster")
                    outs[t["id"]] = {"stage": t.get("ofm_stage"), "profile_id": t.get("profile_id"),
                                     "cluster": (sc.get("id") if isinstance(sc, dict) else sc),
                                     "gate": v.get("gate_status"), "result": v.get("evidence_result"),
                                     "decision": ((t.get("qualification_read") or {}).get("decision") or {}).get("value"),
                                     "reels_read": len(rows), "strong_ecs": att.get("strong_ecs"), "qualified_ecs": att.get("qualified_ecs")}
                out["test_outcomes"] = outs
            except Exception as e:
                out["test_outcomes"] = {"error": str(e)[:200]}
            try:
                hs = json.loads(Path("/var/lib/holefm-health/status.json").read_text(encoding="utf-8"))
                out["system_health"] = {"checked_at": hs.get("checked_at"), "alerts": hs.get("alerts") or [],
                                        "spend_24h_usd": (hs.get("checks") or {}).get("spend_24h_usd"),
                                        "disk_used_pct": (hs.get("checks") or {}).get("disk_used_pct")}
            except (OSError, ValueError) as e:
                out["system_health"] = {"error": str(e)[:200]}
            for key, mod, fn in (("posting_time", "posting_time", "all_accounts"), ("source_yield", "source_yield", "build"),
                                 ("retention", "retention", "build"), ("stories", "stories", "summary")):
                try:
                    import importlib
                    out[key] = getattr(importlib.import_module(mod), fn)()
                except Exception as e:
                    out[key] = {"error": str(e)[:200]}
            try:
                import look_loop as LL
                lk = LL.build()
                out["looks"] = {"mode_advice": lk["mode_advice"], "recommendations": lk["recommendations"][:12],
                                "scored": {f: sum(1 for r in lk["looks"][f] if r["verdict"] != "unscored") for f in ("outfit", "background")},
                                "winners": {f: [r["label"] for r in lk["looks"][f] if r["verdict"] == "winner"] for f in ("outfit", "background")},
                                "describe_total": sum(1 for _ in lk["describe"])}
            except Exception as e:
                out["looks"] = {"error": str(e)[:200]}
            try:
                lib = UE.positive_library()
                hist = UE.history(limit=1)
                out["usr"] = {"positive_combinations": len(lib.get("combinations") or []), "history_total": hist.get("total"),
                              "threshold": hist.get("threshold")}
            except Exception as e:
                out["usr"] = {"error": str(e)[:200]}
            try:
                # v226 (task_v226 items 9 + 13): Engine self / company rows + one record per week (core/weekly_loop.py).
                import weekly_loop as WL
                wl = WL.latest()
                for k in ("self", "company"):
                    if k in wl["rows"]:
                        out[k] = {**wl["rows"][k], "recorded_at": wl["at"], "history": wl["history"].get(k) or []}
            except Exception as e:
                out["self"] = out["company"] = {"error": str(e)[:200]}
            return self._json(out)
        if u.path == "/api/usr-evidence":
            # Owner 2026-10-19 USR feedback loop (core/usr_evidence.py). Read-only here: the dashboard cannot tell the owner
            # from a teammate, so recording, reviewing and forking go through the hole.fm tools (identity-aware).
            import usr_evidence as UE
            try:
                g = lambda k: (q.get(k, [""])[0] or None)
                if g("view") == "history":
                    pos = g("positive")
                    return self._json(UE.history(cluster=g("cluster"), format=g("format"), stage=g("stage"), test_id=g("test_id"),
                                                 positive=None if pos is None else pos == "1",
                                                 limit=max(1, min(int(g("limit") or 200), 500)), offset=max(0, int(g("offset") or 0))))
                return self._json(UE.positive_library(cluster=g("cluster"), format=g("format"), include_other_clusters=g("cross") == "1"))
            except ValueError as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/usr-library":
            # USR theses (shared USR packages) with their control families, per-EC version mappings and V2 diffs (core/usr_library.py).
            import usr_library as UL
            import usr_workflow as U
            try:
                packages = U.read().get("packages") or []
                pid = q.get("package_id", [""])[0]
                if pid and q.get("from", [""])[0] and q.get("to", [""])[0]:
                    return self._json(UL.diff(pid, int(q["from"][0]), int(q["to"][0])))
                if pid:
                    return self._json({"library": UL.get(pid), "versions": sorted((p for p in packages if p["id"] == pid), key=lambda p: p["version"])})
                latest = {}
                for row in packages:
                    if row["id"] not in latest or row["version"] > latest[row["id"]]["version"]:
                        latest[row["id"]] = row
                libs = {row["package_id"]: row for row in UL.summary()}
                return self._json({"theses": [{"id": p["id"], "version": p["version"], "revision": p["revision"], "thesis": (p.get("spec") or {}).get("thesis"),
                                               "status": (p.get("spec") or {}).get("status") or "draft", "stage": (p.get("spec") or {}).get("stage"),
                                               "frozen": bool(p.get("frozen_at")), "updated_at": p.get("updated_at"),
                                               "library": libs.get(p["id"]) or {"revision": 0, "ready": {}, "mapped_ecs": {}}}
                                              for p in sorted(latest.values(), key=lambda p: str(p.get("updated_at") or ""), reverse=True)]})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/settings/img":
            which = q.get("which", ["teeth"])[0]
            s = mc_settings()
            info = s.get("character_reference") if which == "char" else s.get("teeth_reference")
            if info and info.get("exists"):
                return self._file((ROOT / info["path"]).resolve())
            return self._json({"error": "no image"}, 404)
        if u.path == "/api/funnel/reels":
            import funnels as F
            return self._json({"reels": F.recent_reels(q.get("profile", [None])[0])})
        if u.path == "/api/funnel/kpis":
            import funnels as F
            return self._json(F.stage_kpi_layers(q.get("profile", [None])[0] or None))
        if u.path == "/api/competitors/holeai":
            # Hole AI's IG watch list, read from its Electron partitions (one per watched account:
            # 'holeai-ig-public-watch-ig_public_<handle>_...'). Our own profiles are excluded.
            import re as _re, funnels as F
            part = Path(os.environ.get("APPDATA", "")) / "hole-ai-desktop" / "Partitions"
            ours = {(p.get("ig_handle") or "").lstrip("@").lower() for p in F.profiles()}
            hs = []
            if part.exists():
                for d in part.iterdir():
                    m = _re.match(r"holeai-ig-public-watch-ig_public_(.+?)_https", d.name)
                    if m and m.group(1).lower() not in ours:
                        hs.append(m.group(1))
            scanned = {c.lower() for c in os.listdir(ROOT / "competitors")} if (ROOT / "competitors").exists() else set()
            return self._json({"handles": [{"handle": h, "scanned": h.lower() in scanned} for h in sorted(set(hs))],
                               "source": str(part)})
        if u.path == "/api/production/routes":
            import production_router as PR
            return self._json({"schema_version": "production-route.v1", "matrix": PR.explain_matrix(),
                               "audit": PR.audit_registry()})
        if u.path == "/api/formats/buckets":
            import niche as N, state as S
            return self._json({"buckets": N.all_buckets(), "custom": S.get_custom_formats(),
                               "overrides": len(S.get_format_overrides())})
        if u.path == "/api/data/debug":
            # compact backend-dataset inspector (per profile): daily-DB coverage, last-14 cumulative rows,
            # source freshness, scrape log — enough to debug the dataset, not a raw dump
            import funnels as F, state as S
            out = {}
            sel = q.get("profile", [None])[0]
            for p in ([F.profile(sel)] if sel else F.profiles()):
                if not p:
                    continue
                d = S.get_daily(p["id"])
                fn = S.get_funnel(p["id"]) or {}
                rows = [{"date": r.get("date"),
                         **{k: (r.get("totals") or {}).get(k) for k in F.BELOW_FOLD},
                         "reels_tracked": len(r.get("reels") or {}),
                         "account_tfs": sorted((r.get("account") or {}).keys())} for r in d[-14:]]
                out[p["id"]] = {
                    "daily_records": len(d),
                    "first": d[0].get("date") if d else None, "last": d[-1].get("date") if d else None,
                    "rows": rows,
                    "sources": {k: (v or {}).get("when") for k, v in (fn.get("by_source") or {}).items()},
                    "scrape_log": S.get_scrape_log(p["id"]),
                    "funnel_store": {k: fn.get(k) for k in F.BELOW_FOLD},
                }
            return self._json({"profiles": out, "daily_hour": C.get("funnels.daily_hour", 9)})
        if u.path == "/api/campaign/defaults":
            import funnels as F
            return self._json(F.campaign_defaults())
        if u.path == "/api/campaign":
            import board_data
            c = board_data.campaign(q.get("id", [None])[0])
            return self._json(c if c is not None else {"error": "not found"}, 200 if c else 404)
        if u.path == "/genfile":
            # serve a generated reel/carousel file for the Create queue's "view" link (path-scoped to outputs/)
            raw = (q.get("p", [""])[0] or "").replace("\\", "/")
            f = (ROOT / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
            if str(f).startswith(str((ROOT / "outputs").resolve())) and f.exists():
                return self._file(f)
            return self._json({"error": "not found"}, 404)
        if u.path.startswith("/reports/"):
            f = (ROOT / "reports" / u.path.split("/reports/", 1)[1]).resolve()
            if str(f).startswith(str(ROOT / "reports")) and f.exists():
                return self._file(f)
            return self._json({"error": "not found"}, 404)
        if u.path.startswith("/frames/"):
            f = (ROOT / "competitors" / u.path.split("/frames/", 1)[1].replace("/", "/", 1)).resolve()
            # /frames/<handle>/<file> -> competitors/<handle>/frames/<file>
            parts = u.path.split("/frames/", 1)[1].split("/")
            if len(parts) == 2:
                f = (ROOT / "competitors" / parts[0] / "frames" / parts[1]).resolve()
                if str(f).startswith(str(ROOT / "competitors")) and f.exists():
                    return self._file(f)
        if u.path.startswith("/profile/"):
            parts = u.path.split("/profile/", 1)[1].split("/")
            if len(parts) == 2:
                handle, filename = parts
                if (handle and filename == Path(filename).name and ".." not in handle
                        and all(ch.isalnum() or ch in "._" for ch in handle)):
                    base = (ROOT / "competitors" / handle / "profile").resolve()
                    f = (base / filename).resolve()
                    if str(f).startswith(str(base)) and f.exists() and f.is_file():
                        return self._file(f)
            return self._json({"error": "not found"}, 404)
        if u.path.startswith("/videos/"):
            # Source reels are local cached media, never a proxy to Instagram. Keep this route
            # path-scoped and allow HTTP byte ranges so a hover preview can start quickly without
            # downloading the whole MP4 before the first frame is shown.
            parts = u.path.split("/videos/", 1)[1].split("/")
            if len(parts) == 2 and parts[0] and parts[1]:
                rel = Path(parts[0]) / "videos" / parts[1]
                f = (ROOT / "competitors" / rel).resolve()
                base = (ROOT / "competitors").resolve()
                if (str(f).startswith(str(base)) and f.exists() and f.is_file()
                        and f.suffix.lower() in (".mp4", ".webm", ".m4v", ".mov")):
                    return self._media_file(f)
            return self._json({"error": "not found"}, 404)
        return self._json({"error": "unknown"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/dash/v1/ingest/pixel-reader":
            # owner 2026-10-26: the PC's redacted Pixel reader summary; its own token, nothing else accepted here
            import dash_live as DL
            n = int(self.headers.get("Content-Length", 0) or 0)
            data, code = DL.ingest(self.headers.get("X-Ingest-Token", ""), self.rfile.read(min(n, 300 * 1024)) if n else b"")
            return self._json(data, code)
        if not self._authed() and not self._funnel_token("POST", u.path) and not self._org_token("POST", u.path) and not self._factory_token("POST", u.path):
            return self._unauth()
        # Owner 2026-10-20: any saved change (cluster / USR confirm, task, read...) must show in Next steps at once.
        Handler._next_steps_cache = None
        if u.path == "/api/kie/upload":
            return self._kie_upload()
        if u.path == "/api/whiteboard/image/upload":
            return self._whiteboard_image_upload()
        if u.path == "/api/bridge/media":
            return self._bridge_upload()
        length = int(self.headers.get("Content-Length", 0))
        if u.path.startswith("/api/bridge/") and length > 1024 * 1024:
            return self._json({"error": "request exceeds 1 MB"}, 413)
        if u.path == "/api/whiteboard/board":
            print(f"WHITEBOARD_SAVE begin request_bytes={length}", flush=True)
        if u.path.startswith("/api/whiteboard/") and length > 17 * 1024 * 1024:
            return self._json({"error": "request exceeds the whiteboard save limit"}, 413)
        try:
            body = json.loads(self.rfile.read(length) or "{}")
        except Exception:
            body = {}
        if u.path == "/api/conquer/v1/confirm":
            # v234: Elle's one tap on a person-only launch checklist item, through the existing account-setup update path
            return self._conquer_confirm(body)
        if u.path == "/api/inbox/answer":
            # v235: answer in place, only the signed-in Vincent / Elle, through the existing v230 answer path / board path
            return self._inbox_answer(body)
        if u.path == "/api/inbox/seen":
            # v235: per-person read state (dashboard-only file state/inbox_reads.json)
            return self._inbox_seen(body)
        if u.path == "/api/ops/answer":
            # v230 (Vincent 2026-10-29 07:05 ICT "a box of answer to send back to the agent"): the signed-in person's own answer
            return self._ops_answer(body)
        if u.path == "/api/autoloop":
            # owner 2026-10-25: sign / unsign the autopilot rules, answer a numbered question, run it now
            import autoloop as AL
            try:
                action = body.get("action")
                if action == "sign":
                    if str(body.get("words") or "").strip().lower() != "i sign":
                        raise ValueError('type "I sign" to sign the rules')
                    return self._json({"ok": True, "policy": AL.sign(body.get("rules") or {}, by="owner (dashboard)", words="I sign")})
                if action == "save_rules":
                    # owner 2026-10-25: save values without signing (signed rules that change go back to preview)
                    return self._json({"ok": True, "policy": AL.save_rules(body.get("rules") or {}, by="owner (dashboard)")})
                if action == "unsign":
                    return self._json({"ok": True, "policy": AL.unsign(by="owner (dashboard)")})
                if action == "answer":
                    return self._json({"ok": True, "question": AL.answer(int(body.get("n")), body.get("text") or "", by="owner (dashboard)")})
                if action == "costs":
                    import money as MO
                    return self._json({"ok": True, "costs": MO.save_costs(body.get("items") or [], by="owner (dashboard)")})
                if action == "mode":
                    # owner 2026-10-25: Autopilot mode (Slack for edge cases only) and its day guards
                    on = body.get("on")
                    sets = {k: int(body[k]) for k in ("daily_spend_usd", "jobs_per_day") if body.get(k) is not None}
                    return self._json({"ok": True, "mode": AL.set_mode(None if on is None else bool(on), by="owner (dashboard)", **sets)})
                if action == "lessons_reviewed":
                    return self._json({"ok": True, "lessons": AL.lessons_reviewed(by="owner (dashboard)")})
                if action == "slack":
                    return self._json({"ok": True, "slack": AL.set_slack(body.get("webhook") or "", by="owner (dashboard)")})
                if action == "slack_test":
                    err = AL._slack_send("hole.fm autopilot: Slack is connected. You will only hear from me here for edge cases.")
                    if err:
                        raise ValueError("Slack refused the test message: " + err)
                    return self._json({"ok": True})
                if action == "run":
                    r = AL.run()
                    return self._json({"ok": True, "mode": r.get("mode"), "did": len(r.get("did") or []), "would": len(r.get("would") or [])})
                raise ValueError("unknown autopilot action")
            except (KeyError, TypeError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/carousel-tests":
            # owner 2026-10-25 (v152): save one post row / the baseline / the checks of a carousel Test
            import carousel_ofm as CO
            import funnels as F
            import state as S
            try:
                with S.campaigns_lock():
                    camp = S.get_campaign(str(body.get("test_id") or ""))
                    if not camp or camp.get("evidence_domain") != "carousel":
                        raise ValueError("carousel Test not found")
                    if camp.get("archived"):
                        raise ValueError("restore the archived Test first")
                    metrics = CO.apply_post(camp.get("ofm_metrics"), body.get("post"), remove_id=body.get("remove_id"),
                                            baseline_posts=body.get("baseline_posts"), primary_kpi=body.get("primary_kpi"),
                                            package_kpi=body.get("package_kpi"))
                    upd = {"id": camp["id"], "ofm_metrics": metrics, "updated": time.strftime("%Y-%m-%dT%H:%M:%S")}
                    if isinstance(body.get("validation"), dict):
                        val = dict(camp.get("ofm_validation") or {})
                        for k in ("tracking_valid", "account_healthy", "fixed_conditions_valid"):
                            if k in body["validation"]:
                                if body["validation"][k] not in (True, False, None):
                                    raise ValueError(k + " must be true, false or unknown")
                                val[k] = body["validation"][k]
                        upd["ofm_validation"] = val
                    S.upsert_campaign(upd)
                    camp = S.get_campaign(camp["id"])
                return self._json({"ok": True, "test_id": camp["id"], "posts": len(metrics.get("posts") or []),
                                   "verdict": F.evaluate_campaign(camp)})
            except (KeyError, TypeError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/carousel-qualification":
            import carousel_qualification as CQ
            import carousel_intelligence as CARI
            import funnels as F
            try:
                action = body.get("action")
                if action == "save":
                    post = body.get("post") or {}
                    if not F.profile(post.get("profile_id")):
                        raise ValueError("select an existing account")
                    cluster = next((c for c in CARI.clusters() if c["id"] == (post.get("cluster") or {}).get("id")), None)
                    if cluster is None:
                        raise ValueError("select an existing Carousel Cluster; create an equivalent explicitly in Market if needed")
                    post["cluster"] = {"id": cluster["id"], "label": cluster.get("label") or cluster["id"]}
                    return self._json({"post": CQ.save_post(post, record_id=body.get("id"), expected_revision=body.get("expected_revision"))})
                if action == "read":
                    return self._json({"read": CQ.add_read(body.get("id"), body.get("measurement"), body.get("expected_revision"))})
                if action == "review":
                    return self._json({"review": CQ.review(body.get("id"), body.get("next_action"), body.get("note"), body.get("expected_revision"))})
                if action == "archive":
                    return self._json({"post": CQ.archive(body.get("id"), body.get("archived"), body.get("expected_revision"))})
                raise ValueError("unknown Carousel Qualification action")
            except CQ.U.Conflict as exc:
                return self._json({"error": str(exc), "conflict": True}, 409)
            except (KeyError, TypeError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path in {"/api/usr-packages", "/api/usr-read"}:
            import usr_workflow as U
            import state as S
            try:
                action = body.get("action")
                if u.path == "/api/usr-packages" and action == "save":
                    return self._json({"package": U.save_package(
                        body.get("spec"), package_id=body.get("package_id"),
                        expected_revision=body.get("expected_revision"), new_version=body.get("new_version") is True)})
                camp = S.get_campaign(str(body.get("test_id") or ""))
                if not camp:
                    raise ValueError("select an existing Test")
                import funnels as F
                if u.path == "/api/usr-packages" and action == "bind":
                    if not F.profile(camp.get("profile_id")):
                        raise ValueError("Test has no configured account")
                    return self._json({"binding": U.bind_test(camp, body.get("package") or {})})
                if u.path == "/api/usr-read" and action == "prepare":
                    import reel_lineage as RL
                    return self._json({"jobs": U.prepare_jobs(camp, RL.records(test_id=camp["id"]))})
                if u.path == "/api/usr-read" and action == "resume":
                    U.resume(camp["profile_id"])
                    return self._json({"ok": True})
                raise ValueError("unknown USR action; live collection is only in the opt-in worker")
            except U.Conflict as exc:
                return self._json({"error": str(exc), "conflict": True}, 409)
            except (KeyError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/factory/attach":
            # Approved Reels Factory output -> the Reel library (owner 2026-10-22). Assign its Test first when given.
            import reel_workspace as RW
            try:
                ec, rv, out, test = (str(body.get(k) or "") for k in ("ec_id", "rv_id", "output", "test_id"))
                def _rev():
                    card = next((c for c in RW._read()["cards"] if c.get("id") == ec), None)
                    if not card:
                        raise ValueError("EC not found")
                    return card, int((card.get("workspace") or {}).get("revision") or 0)
                card, rev = _rev()
                tests = [a.get("test_id") for a in (card.get("workspace") or {}).get("test_assignments") or [] if isinstance(a, dict)]
                if test and test not in tests:
                    RW.assign_test(ec, test, expected_revision=rev)
                    card, rev = _rev()
                card = RW.attach_output(ec, rv, output=out, qa_status="passed", expected_revision=rev, actor="dot-bridge auto (job QA)")
                return self._json({"ok": True, "ec_id": ec, "rv_id": rv, "revision": int((card.get("workspace") or {}).get("revision") or 0)})
            except Exception as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/reel-workspace":
            import reel_workspace as RW
            try:
                action = str(body.get("action") or "save")
                if action == "save":
                    card = RW.save_card(body.get("card") or {},
                                        expected_revision=body.get("expected_revision"),
                                        actor="operator")
                elif action == "assign":
                    card = RW.assign_test(str(body.get("ec_id") or ""), str(body.get("test_id") or ""),
                                          expected_revision=body["expected_revision"])
                elif action == "attach":
                    card = RW.attach_output(str(body.get("ec_id") or ""), str(body.get("rv_id") or ""),
                                            output=str(body.get("output") or ""),
                                            qa_status=str(body.get("qa_status") or "needs_review"),
                                            expected_revision=body["expected_revision"],
                                            queue_item_id=str(body.get("queue_item_id") or ""), actor="operator",
                                            creative_revision=body.get("creative_revision"),
                                            creative_digest_value=str(body.get("creative_digest_value") or ""))
                elif action == "queue":
                    item = RW.queue_variant(str(body.get("ec_id") or ""), str(body.get("test_id") or ""),
                                            str(body.get("rv_id") or ""))
                    return self._json({"ok": True, "item": item})
                elif action == "new_treatment":
                    card = RW.new_treatment(str(body.get("ec_id") or ""),
                                            body.get("variant") or {},
                                            expected_revision=body["expected_revision"], actor="operator")
                elif action in {"archive", "restore", "trash", "untrash"}:
                    card = RW.set_visibility(str(body.get("ec_id") or ""), action,
                                             expected_revision=body["expected_revision"])
                elif action == "publish":
                    card = RW.mark_published(str(body.get("ec_id") or ""), str(body.get("rv_id") or ""),
                                             url=str(body.get("url") or ""),
                                             expected_revision=body["expected_revision"],
                                             test_id=str(body.get("test_id") or ""),
                                             campaign_version=str(body.get("campaign_version") or ""),
                                             published_at=str(body.get("published_at") or ""))
                elif action == "retry_publications":
                    return self._json({"ok": True, **RW.retry_publications()})
                elif action == "finalize_read":
                    return self._json({"ok": True, "read": RW.finalize_test_read(
                        str(body.get("test_id") or ""))})
                elif action == "purge":
                    deleted = RW.purge_card(str(body.get("ec_id") or ""),
                                            expected_revision=body["expected_revision"])
                    return self._json({"ok": True, **deleted})
                else:
                    return self._json({"error": "unknown workspace action"}, 400)
                return self._json({"ok": True, "card": card})
            except RW.RevisionConflict as exc:
                return self._json({"error": str(exc), "conflict": True}, 409)
            except (KeyError, ValueError) as exc:
                return self._json({"error": str(exc)[:800]}, 400)
        if u.path == "/api/spawn":
            job = new_job(body.get("type", ""), body.get("params", {}))
            return self._json(job)
        if u.path == "/api/research/workspace":
            import research_workspace as RW
            try:
                action = str(body.get("action") or "")
                if action == "stage_creators":
                    return self._json(RW.stage_creators(
                        body.get("handles"), reel_count=body.get("reel_count", 15),
                        cooldown_days=body.get("cooldown_days", 14),
                        schedule_mode=body.get("schedule_mode", "manual"),
                        scheduled_for=body.get("scheduled_for"),
                    ), 201)
                if action == "update_creator":
                    return self._json(RW.update_creator(body.get("handle"), body.get("patch") or {}))
                if action == "remove_creator":
                    return self._json(RW.remove_creator(body.get("handle")))
                if action == "queue_scrape":
                    prepared = RW.prepare_scrape(body.get("handle"), force=bool(body.get("force")))
                    handle = prepared["handle"]
                    with _lock:
                        duplicate = next((dict(job) for job in _jobs.values()
                                          if job.get("type") == "research"
                                          and job.get("status") in ("queued", "running")
                                          and str((job.get("params") or {}).get("handle") or "").lstrip("@").lower() == handle), None)
                    job = duplicate or new_job("research", {
                        "handle": handle, "reel_count": prepared["reel_count"],
                        "source": "research_workspace",
                    })
                    RW.mark_job(handle, "queued", job_id=job["id"])
                    return self._json({"ok": True, "job": job["id"], "handle": f"@{handle}"},
                                      200 if duplicate else 202)
                if action == "request_assignment":
                    return self._json(RW.request_assignment(body.get("content_ids"), body.get("mode", "codex")), 201)
                if action == "request_reevaluation":
                    return self._json(RW.request_reevaluation(body.get("handle")), 201)
                if action == "assign_reel":
                    import cluster_intelligence as CI
                    cluster_id = str(body.get("cluster_id") or "").strip()
                    content_id = str(body.get("content_id") or "").strip()
                    known = {str(row.get("content_id")) for row in CI.dataset().get("reels", [])}
                    if content_id and content_id in known:
                        return self._json(CI.update_reel(content_id, {"normalized_cluster_id": cluster_id}))
                    return self._json(CI.add_reel(cluster_id, body.get("reel") or {}), 201)
                if action == "assign_carousel":
                    import carousel_intelligence as CARI
                    return self._json(CARI.assign_carousel(
                        body.get("content_id"), body.get("cluster_id")
                    ))
                return self._json({"error": "unknown research workspace action"}, 400)
            except Exception as exc:
                return self._json({"error": str(exc)[:240]}, 409)
        if u.path == "/api/production-factory":
            import production_factory as PF
            import control_center
            profile_id = str(body.get("profile_id") or "").strip()
            account = next((row for row in control_center.build().get("accounts", [])
                            if str(row.get("id")) == profile_id), None)
            if not account:
                return self._json({"error": "unknown account"}, 404)
            factory = account.get("factory") or {}
            eligible = bool(factory.get("available"))
            if not eligible:
                return self._json({
                    "error": "EC Factory planning unlocks after a Stage B pass or protected Production"
                }, 409)
            confirmed = {str(row.get("id")) for row in (factory.get("clusters") or [])}
            try:
                saved = PF.update_plan(profile_id, body.get("patch") or {},
                                       allowed_cluster_ids=confirmed)
                refreshed = next((row for row in control_center.build().get("accounts", [])
                                  if str(row.get("id")) == profile_id), None)
                return self._json({"ok": True, "plan": saved,
                                   "factory": (refreshed or {}).get("factory")})
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/whiteboard/reel/resolve":
            import whiteboard as W
            try:
                result = W.resolve_reel(body.get("url", ""))
                return self._json(result, 200 if result.get("ok") else 404)
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/whiteboard/reel/import":
            import whiteboard as W
            try:
                valid = W.validate_reel_url(body.get("url", ""))
                cached = W.resolve_reel(valid["url"])
                if cached.get("ok") and cached.get("reel", {}).get("video"):
                    return self._json({"ok": True, "cached": True, "reel": cached["reel"],
                                       "model_calls": 0})
                with _lock:
                    active = next((dict(j) for j in _jobs.values()
                                   if j.get("type") == "reel_import"
                                   and j.get("status") in ("queued", "running")
                                   and (j.get("params") or {}).get("url") == valid["url"]), None)
                job = active or new_job("reel_import", {"url": valid["url"]})
                return self._json({"ok": True, "cached": False, "job": job["id"]}, 202)
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/clusters":
            import cluster_intelligence as CI
            import carousel_intelligence as CARI
            try:
                action = str(body.get("action") or "")
                if action == "create_cluster":
                    return self._json(CI.create_cluster(body.get("cluster") or {}), 201)
                if action == "update_cluster":
                    return self._json(CI.update_cluster(body.get("cluster_id"), body.get("patch") or {}))
                if action == "update_reel":
                    return self._json(CI.update_reel(body.get("content_id"), body.get("patch") or {}))
                if action == "add_reel":
                    return self._json(CI.add_reel(body.get("cluster_id"), body.get("reel") or {}), 201)
                if action == "create_carousel_cluster":
                    return self._json(CARI.create_cluster(body.get("cluster") or {}), 201)
                if action == "update_carousel_cluster":
                    return self._json(CARI.update_cluster(
                        body.get("cluster_id"), body.get("patch") or {}
                    ))
                if action == "assign_carousel":
                    return self._json(CARI.assign_carousel(
                        body.get("content_id"), body.get("cluster_id")
                    ))
                return self._json({"error": "unknown cluster action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/reel-intelligence":
            import reel_intelligence as RI
            try:
                action = str(body.get("action") or "validate")
                payload = body.get("record") or {}
                require_complete = body.get("require_complete") is not False
                if action == "validate":
                    return self._json(RI.validate(payload, require_complete=require_complete))
                if action == "save":
                    return self._json(RI.save(payload, require_complete=require_complete))
                if action == "draft_from_inspection":
                    return self._json(RI.draft_from_inspection(body.get("inspection") or {}))
                return self._json({"error": "unknown Reel Intelligence action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/carousel-intelligence":
            import carousel_intelligence as CI
            try:
                action = str(body.get("action") or "validate")
                if action == "validate":
                    return self._json(CI.validate(body.get("record") or {},
                                                  require_complete=body.get("require_complete") is not False))
                if action == "save":
                    record = CI.save(body.get("record") or {},
                                     require_complete=body.get("require_complete") is not False)
                    return self._json({"ok": True, "record": record})
                if action == "storyboard":
                    storyboard = CI.build_slide_storyboard(body.get("card") or {},
                                                            slide_count=body.get("slide_count") or None)  # v152: 5, or 6 with a CTA
                    return self._json({"ok": True, "storyboard": storyboard})
                if action == "image_pack":
                    pack = CI.build_image_pack(body.get("storyboard") or {},
                                               body.get("asset_plan") or {},
                                               settings=body.get("settings") or {})
                    return self._json({"ok": True, "pack": pack})
                if action == "measurement_boundary":
                    return self._json(CI.measurement_boundary())
                return self._json({"error": "unknown Carousel Intelligence action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/carousel-ofm":
            import carousel_ofm as CO
            try:
                action = str(body.get("action") or "evaluate")
                if action == "evaluate":
                    return self._json(CO.evaluate(body.get("test") or body))
                if action == "blueprint":
                    return self._json(CO.generation_blueprint(body.get("stage") or "stage_a"))
                return self._json({"error": "unknown Carousel OFM action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/production-qa":
            import production_qa as QA
            try:
                action = str(body.get("action") or "evaluate")
                record = body.get("record") or body
                if action == "evaluate":
                    return self._json(QA.evaluate(record))
                if action == "accept":
                    return self._json(QA.acceptance_record(record))
                return self._json({"error": "unknown Production QA action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/iterative-factory":
            import iterative_factory as IF
            try:
                action = str(body.get("action") or "blueprint")
                if action == "blueprint":
                    return self._json(IF.generation_blueprint(body.get("spec") or body))
                if action == "validate_batch":
                    return self._json(IF.validate_batch(body.get("spec") or {}))
                return self._json({"error": "unknown Iterative Factory action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/execution-concepts":
            import episode_cards as EC
            try:
                action = str(body.get("action") or "validate")
                card = body.get("card") or {}
                if action == "validate":
                    return self._json(EC.validate_card(card))
                if action == "save":
                    return self._json({"ok": True, "card": EC.save_card(card)})
                if action == "queue":
                    return self._json({"ok": True, "item": EC.queue_card(card, body.get("route") or {})})
                return self._json({"error": "unknown Execution Concept action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/brand-cores":
            import brand_assets as BA
            try:
                action = str(body.get("action") or "save")
                if action == "save":
                    core = BA.save_core(body.get("core") or {},
                                        owner_approved=body.get("owner_approved") is True)
                    return self._json({"ok": True, "core": core})
                if action == "resolve":
                    return self._json(BA.resolve_assets(body.get("job") or {},
                                                        body.get("route") or {}))
                if action == "index_library":
                    result = BA.index_library(
                        body.get("root"), core_id=body.get("core_id"),
                        character_id=body.get("character_id"),
                        identity_version=body.get("identity_version"),
                        core_status=body.get("core_status") or "draft",
                        asset_status=body.get("asset_status") or "experiment",
                        merge_existing=body.get("merge_existing") is not False,
                    )
                    if body.get("save") is True:
                        result["core"] = BA.save_core(
                            result["core"], owner_approved=body.get("owner_approved") is True)
                        result["saved"] = True
                    return self._json({"ok": True, **result})
                return self._json({"error": "unknown Brand Core action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/storyboards":
            import storyboard_pipeline as SB
            try:
                action = str(body.get("action") or "validate")
                if action == "build_source":
                    package = SB.build_source_package(
                        body.get("content_id"), body.get("execution_card") or {},
                        body.get("identity_references") or [],
                        panel_overrides=body.get("panel_overrides") or [],
                        engine=body.get("engine") or "unassigned",
                        duration_seconds=body.get("duration_seconds"),
                    )
                    return self._json({"ok": True, "package": package,
                                       "validation": SB.validate_package(package)}, 201)
                if action == "build_creative":
                    package = SB.build_creative_package(
                        body.get("execution_card") or {}, body.get("identity_references") or [],
                        body.get("panels") or [], engine=body.get("engine") or "unassigned",
                        duration_seconds=body.get("duration_seconds"),
                    )
                    return self._json({"ok": True, "package": package,
                                       "validation": SB.validate_package(package)}, 201)
                package = body.get("package") or {}
                if action == "validate":
                    return self._json(SB.validate_package(
                        package, for_handoff=body.get("for_handoff") is True))
                if action == "save":
                    return self._json({"ok": True, **SB.save_package(package)})
                if action == "handoff":
                    return self._json({"ok": True, "handoff": SB.compile_handoff(package)})
                return self._json({"error": "unknown storyboard action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/business-state":
            import business_state as BS
            try:
                action = str(body.get("action") or "update")
                if action == "update":
                    state = BS.update(body.get("patch") or {},
                                      owner_approved=body.get("owner_approved") is True)
                    return self._json({"ok": True, "business_state": state, "route": BS.route()})
                # ICP × Position iteration (Today → "When to change ICP or Position"): drafts, freeze, cancel, refinement log.
                # ICP & Position cards (core/parent_cards.py): edit within the Step 16 framework, the pair chain, the lock.
                if action in ("card_save", "pair_save", "pair_lock", "bc_checks", "bc_lock"):
                    import parent_cards as PC
                    if action == "card_save":
                        return self._json({"ok": True, "card": PC.save_card(str(body.get("id") or ""), body.get("fields") or {}, body.get("note") or "", body.get("name"))})
                    if action == "pair_save":
                        return self._json({"ok": True, "pair": PC.save_pair(str(body.get("icp") or ""), str(body.get("pos") or ""), body.get("fields") or {})})
                    if action == "bc_checks":
                        return self._json({"ok": True, "card": PC.save_checks(str(body.get("id") or ""), body.get("checks") or {})})
                    if action == "bc_lock":
                        return self._json({"ok": True, "card": PC.lock_brand_core(str(body.get("id") or ""), body.get("checks") or {})})
                    PC.lock_pair(str(body.get("icp") or ""), str(body.get("pos") or ""))
                    return self._json({"ok": True, "business_state": BS.update({"active_icp": {**(BS.snapshot().get("active_icp") or {}), "locked": True}, "active_position": {**(BS.snapshot().get("active_position") or {}), "locked": True}}, owner_approved=True)})
                if action == "parent_start":
                    return self._json({"ok": True, "draft": BS.start_parent_version(body.get("kind"), body.get("reason") or "", evidence=body.get("evidence") or "", override=body.get("override") is True)})
                if action == "parent_freeze":
                    return self._json({"ok": True, "business_state": BS.freeze_parent_version(str(body.get("id") or ""), brand_core=str(body.get("brand_core") or ""))})
                if action == "parent_cancel":
                    return self._json({"ok": True, "business_state": BS.cancel_parent_version(str(body.get("id") or ""))})
                if action == "parent_refine":
                    return self._json({"ok": True, "business_state": BS.log_parent_refinement(body.get("note") or "")})
                if action == "route":
                    return self._json(BS.route())
                return self._json({"error": "unknown Business State action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:700]}, 400)
        if u.path == "/api/reel-lineage":
            import reel_lineage as RL
            try:
                action = str(body.get("action") or "bind")
                if action == "validate":
                    return self._json(RL.validate(body.get("record") or {}))
                if action == "bind":
                    record = RL.bind(body.get("record") or {},
                                     owner_approved=body.get("owner_approved") is True)
                    return self._json({"ok": True, "record": record})
                return self._json({"error": "unknown Reel lineage action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/whiteboard/boards":
            import whiteboard as W
            try:
                action = body.get("action")
                if action == "rename":
                    return self._json(W.rename_board(body.get("id"), body.get("name")))
                if action == "reorder":
                    return self._json(W.reorder_boards(body.get("order")))
                return self._json({"error": "unknown board action"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/whiteboard/board":
            import whiteboard as W
            started = time.monotonic()
            board_id = str(body.get("id") or "main")[:64]
            element_count = len((body.get("scene") or {}).get("elements") or []) if isinstance(body.get("scene"), dict) else -1
            try:
                saved = W.save_board(body)
                print(
                    f"WHITEBOARD_SAVE ok id={board_id} request_bytes={length} "
                    f"elements={element_count} seconds={time.monotonic() - started:.3f}",
                    flush=True,
                )
                return self._json(saved)
            except Exception as e:
                print(
                    f"WHITEBOARD_SAVE error id={board_id} request_bytes={length} "
                    f"elements={element_count} seconds={time.monotonic() - started:.3f} "
                    f"error={type(e).__name__}:{str(e)[:160]}",
                    flush=True,
                )
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/funnel/manual":
            # operator (or embedded Codex) types real funnel numbers for a profile
            import state as ST, time as _t
            pid = body.get("profile_id")
            metrics = {k: body.get(k) for k in ("link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue", "cost")}
            metrics = {k: v for k, v in metrics.items() if isinstance(v, (int, float))}
            metrics["by_source"] = {"manual": {"when": _t.strftime("%Y-%m-%dT%H:%M:%S")}}
            ST.set_funnel(pid, metrics)
            import board_data
            return self._json(board_data.funnel(pid))
        if u.path == "/api/my-reels/refresh":
            job = new_job("zernio_sync", {"profile_id": body.get("profile_id")})
            return self._json({"ok": True, "job": job["id"]})
        if u.path == "/api/qualification-read/decision":
            # The owner's call on a qualification test: {test_id, value: QUALIFY|V2|REPLACE|null, basis}. Overrides the KPI score.
            import reel_schedule as RS
            try:
                return self._json({"ok": True, "decision": RS.set_decision(str(body.get("test_id") or ""), body.get("value"), body.get("basis") or "")})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualification-read/override":
            # Owner-edited headline numbers for exceptions: {test_id, override: {usr, combined_reach, pvr, basis} | null}.
            import reel_schedule as RS
            try:
                return self._json({"ok": True, "decision": RS.set_override(str(body.get("test_id") or ""), body.get("override"))})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualification-read/assign":
            # Assign Zernio Reels to a test: {test_id, profile_id, post_ids}. Fills what Zernio reports; the rest stays manual.
            import reel_schedule as RS
            try:
                ids = [str(x) for x in (body.get("post_ids") or []) if x][:60]
                return self._json({"ok": True, **RS.assign_posts(str(body.get("test_id") or ""), str(body.get("profile_id") or ""), ids)})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualification-read/sync":
            # Refresh the Zernio numbers of a test's Zernio Reels: {test_id}. Typed-in fields stay.
            import reel_schedule as RS
            try:
                return self._json({"ok": True, **RS.sync_from_zernio(str(body.get("test_id") or ""))})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualification-read/row":
            # The Tests page form: add or edit one Reel ({test_id, row}) or remove one ({test_id, delete: n}). Re-scores the test.
            import reel_schedule as RS
            try:
                tid = str(body.get("test_id") or "")
                if body.get("delete") is not None:
                    return self._json({"ok": True, "decision": RS.delete_row(tid, body.get("delete"))})
                return self._json({"ok": True, "decision": RS.save_row(tid, body.get("row") or {})})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualification-read":
            # Save one structured read on a qualification Test: {test_id, read: {rows, policy, decision, source,
            # unmapped_readings}}. Replaces the current read (the old one goes to history) and returns the new gate.
            import reel_schedule as RS
            try:
                return self._json({"ok": True, "decision": RS.save_read(str(body.get("test_id") or ""), body.get("read") or {})})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/test-reels":
            # The test-Reels commands for a creator's Codex (find, status, assign, set, sync, declare, stage-a).
            import test_reels as TR
            try:
                return self._json({"ok": True, "result": TR.api(body or {})})
            except ValueError as exc:
                return self._json({"error": str(exc)[:500]}, 400)
        if u.path == "/api/state-files":
            # Replace one data file (whole file; a backup is kept): {name, data}.
            import state_files as SF
            try:
                return self._json(SF.write(str(body.get("name") or ""), body.get("data")))
            except (ValueError, OSError, TypeError) as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/settings/connections":
            # Save one of this instance's keys (write-only): {name: "ZERNIO_API_KEY", value}.
            import instance_settings as IS
            try:
                return self._json(IS.set_key(str(body.get("name") or ""), str(body.get("value") or "")))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/team":
            # Settings → Team & roles: members (none = no owner labels), task owners, workflow, decisions.
            import team as TM
            try:
                return self._json({"ok": True, "team": TM.save(body or {})})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/team-hours":
            # Hours worked per person, sent from Self Transcendence (core/team_hours.py).
            import team_hours as TH
            try:
                return self._json({"ok": True, "result": TH.record(body or {})})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/goals":
            # Goals page / Today "This week": account cadence, monthly OKRs, and logging posts made outside Zernio.
            import goals as G
            act = str(body.get("action") or "")
            try:
                if act == "account_os":
                    out = G.set_account_os(str(body.get("profile_id") or ""), body.get("values") or {}, body.get("enabled"))
                elif act == "okrs":
                    out = G.set_okrs(str(body.get("month") or ""), body.get("objectives") or [])
                elif act == "log":
                    out = G.log_post(str(body.get("profile_id") or ""), str(body.get("kind") or ""), body.get("n") or 1,
                                     body.get("post_id"), body.get("at"))
                elif act == "unlog":
                    G.unlog(str(body.get("id") or ""))
                    out = {}
                else:
                    return self._json({"error": "unknown action"}, 400)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True, "result": out})
        if u.path == "/api/business-sync/close":
            # A person ticked an automatic task in Self (owner 2026-10-21): closed for today as "closed by <who>".
            from dashboard import task_sync as TS
            try:
                return self._json({"ok": True, **TS.close(str(body.get("task_id") or ""), str(body.get("by") or ""))})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/operating-state/task":
            # Today's Done button: closes one stored task (derived tasks clear when their data is fixed).
            import operating_state as OS
            try:
                return self._json({"ok": True, "task": OS.set_task_done(str(body.get("id") or ""))})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/reel-schedule/refresh":
            import reel_schedule as RS
            batch_id = str(body.get("batch_id") or "")
            if not any(b["batch_id"] == batch_id for b in RS.U.read().get(RS.KEY, [])):
                return self._json({"error": "scheduled batch not found"}, 400)
            job = new_job("schedule_status_sync", {"batch_id": batch_id})
            return self._json({"ok": True, "job": job["id"]})
        if u.path == "/api/my-reels/collect-insights":
            urls = [str(value) for value in (body.get("urls") or []) if value]
            if not urls:
                return self._json({"error": "select at least one Zernio Reel"}, 400)
            job = new_job("reel_insights", {"profile_id": body.get("profile_id"), "urls": urls})
            return self._json({"ok": True, "job": job["id"]})
        if u.path == "/api/my-reels/open-login":
            if os.name != "nt":
                return self._json({
                    "error": "Instagram login needs a visible AdsPower window. Open the local "
                             "Reels Expert dashboard on the Windows PC that runs AdsPower, then use "
                             "this login action there."
                }, 409)
            job = new_job("instagram_login", {"profile_id": body.get("profile_id")})
            return self._json({"ok": True, "job": job["id"]})
        if u.path == "/api/my-reels/assign":
            import funnels as F, board_data
            try:
                c = F.add_reels_to_variant(
                    body.get("campaign_id"), body.get("version"), body.get("reels") or [],
                    lineage_by_url=body.get("lineage_by_url") or {},
                    owner_approved=body.get("owner_approved") is True,
                )
                return self._json(board_data.campaign(c["id"]) if c else {"error": "test or variant not found"},
                                  200 if c else 404)
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path in {"/api/bridge/cloudflare", "/api/bridge/domains/connect", "/api/bridge/turnstile"}:
            import bridge_domains as BD
            from bridge_admin import BridgeError
            origin = self.headers.get("Origin", "")
            if not origin or urlparse(origin).netloc.lower() != self.headers.get("Host", "").lower():
                return self._json({"error": "Use the domain controls from this dashboard."}, 403)
            try:
                if u.path == "/api/bridge/cloudflare":
                    return self._json(BD.save_connection(body.get("token"), body.get("account_id", "")))
                if u.path == "/api/bridge/turnstile":
                    return self._json(BD.save_turnstile(body.get("site_key"), body.get("secret_key")))
                return self._json(BD.connect_domain(body))
            except BridgeError as error:
                return self._json({"error": str(error)}, error.status)
            except Exception:
                return self._json({"error": "The domain operation did not complete. Check the server setup and try again."}, 502)
        if u.path == "/api/bridge/network":
            import bridge_admin as BA
            origin = self.headers.get("Origin", "")
            if not origin or urlparse(origin).netloc.lower() != self.headers.get("Host", "").lower():
                return self._json({"error": "Use network settings from this dashboard."}, 403)
            try:
                code, payload = BA.network_settings(None if body.get("action") == "test" else body.get("settings", body), test=body.get("action") == "test")
                return self._json(payload, code)
            except BA.BridgeError as error:
                return self._json({"error": str(error)}, error.status)
        if u.path == "/api/bridge/config":
            import bridge_admin as BA
            try:
                code, payload = BA.save_config(body.get("config"))
                return self._json(payload, code)
            except BA.BridgeError as e:
                return self._json({"error": str(e)}, e.status)
        if u.path == "/api/daily-ops":
            import stories as STO
            try:
                act = str(body.get("action") or "")
                if act == "posted":
                    STO.posted_step(str(body.get("profile_id") or ""), int(body.get("delta") or 0), by="dashboard", day=body.get("day"))
                elif act == "bank_add":
                    STO.bank_add(int(body.get("count") or 0), by="dashboard", made_on=body.get("made_on"), note=str(body.get("note") or ""))
                elif act == "set":
                    STO.set_count(str(body.get("profile_id") or ""), str(body.get("kind") or "stories"), str(body.get("day") or ""),
                                  int(body.get("value") or 0), by="dashboard")
                elif act == "bonus_post":
                    STO.bonus_post_step(str(body.get("profile_id") or ""), str(body.get("kind") or ""), int(body.get("delta") or 0),
                                        by="dashboard", day=body.get("day"))
                elif act == "targets":
                    STO.set_targets(body.get("per_day"), body.get("per_week"))
                else:
                    return self._json({"error": "action is posted, bonus_post, bank_add or targets"}, 400)
                return self._json(STO.daily_ops())
            except (TypeError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/fb-feed":
            # v197: set / clear Elle's weekly folder, Mode 1 / Mode 2 on-off. fb_go (Vincent's FB go-ahead) is CLI-only.
            import fb_feed as FBF
            try:
                act = str(body.get("action") or "")
                if act == "folder_set":
                    FBF.folder_set(str(body.get("week") or ""), str(body.get("folder") or ""), by="dashboard")
                elif act == "folder_clear":
                    FBF.folder_clear(str(body.get("week") or ""), by="dashboard")
                elif act == "mode" and body.get("mode") in ("mode1", "mode2"):
                    FBF.mode_set(body["mode"], bool(body.get("on")), by="dashboard")
                else:
                    return self._json({"error": "action is folder_set, folder_clear or mode (mode1|mode2)"}, 400)
                return self._json(FBF.queue_view())
            except (TypeError, ValueError) as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/bonus-channels":
            from dashboard import bonus_channels as BC
            try:
                return self._json(BC.save(body))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/accounts":
            import funnels as F
            try:
                action = str(body.get("action") or "create")
                if action == "create":
                    account = F.create_profile(body)
                elif action == "update":
                    account = F.update_profile(body.get("profile_id"), body.get("patch") or {})
                elif action == "fail_qualification":
                    account = F.fail_qualification(body.get("profile_id"), body.get("reason"), body.get("expected_revision"))
                elif action == "restore_qualification":
                    account = F.restore_qualification(body.get("profile_id"), body.get("reason"), body.get("expected_revision"))
                elif action == "account_status":
                    # Gate 2: what Instagram Settings > Account Status shows (ok / restricted / action_blocked / ...).
                    import tracking_check as TCK
                    account = TCK.record_account_status(body.get("profile_id"), body.get("value"), body.get("note") or "")
                elif action == "discard":
                    # A failed account: archived with a reason, so it and its tests leave the dashboard (Restore brings it back).
                    account = F.discard_profile(body.get("profile_id"), body.get("reason") or "")
                elif action == "archive":
                    account = F.archive_profile(body.get("profile_id"), bool(body.get("archived", True)))
                else:
                    return self._json({"error": "unknown account action"}, 400)
                return self._json({"ok": True, "account": account, "view": F.accounts_view()})
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/work-planning":
            return self._json(*_work_planning_request("POST", body=body))
        if u.path == "/api/test-timeline":
            return self._json(*_test_timeline_request("POST", body=body))
        if u.path == "/api/usr-library/upload":
            # Owner uploads a picture for a USR library item (outfit / background): saved under state/usr_media, shown as the
            # item's preview. Content fields stay as they are; frozen items can still get a picture.
            import base64, hashlib as _h, re as _re
            import usr_library as UL
            try:
                m = _re.match(r"^data:image/(png|jpe?g|webp);base64,(.+)$", str(body.get("data_url") or ""), _re.S)
                if not m:
                    return self._json({"error": "send a PNG, JPG or WebP picture"}, 400)
                raw = base64.b64decode(m.group(2))
                if len(raw) > 8 * 1024 * 1024:
                    return self._json({"error": "picture is over 8 MB"}, 400)
                ext = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp"}[m.group(1)]
                d = ROOT / "state" / "usr_media"
                d.mkdir(parents=True, exist_ok=True)
                name = _h.sha256(raw).hexdigest()[:32] + "." + ext
                (d / name).write_bytes(raw)
                url = "/api/board-media?p=state/usr_media/" + name
                pid, fam, iid = str(body.get("package_id") or ""), str(body.get("family") or ""), str(body.get("item_id") or "")
                with UL._locked():
                    data = UL._read()
                    lib = data["libraries"].get(pid) or {}
                    it = next((i for i in ((lib.get("families") or {}).get(fam) or {}).get("items") or [] if i["id"] == iid), None)
                    if it is None:
                        return self._json({"error": "item not found (save it first, then add the picture)"}, 404)
                    it["preview_frame"], it["preview_source"] = url, "uploaded by the owner on the USR page"
                    lib["revision"] = int(lib["revision"]) + 1
                    lib["updated_at"] = UL._now()
                    lib.setdefault("history", []).append({"revision": lib["revision"], "at": lib["updated_at"], "actor": "dashboard (owner)",
                                                          "event": "picture_uploaded", "family": fam, "item_id": iid})
                    UL._write(data)
                return self._json({"ok": True, "url": url, "revision": lib["revision"]})
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/media-cleanup":
            # preview (deletes nothing) | apply (the owner's button, for the report they saw) | keep (never delete a file)
            import media_cleanup as _MC
            try:
                a = body.get("action")
                if a == "preview":
                    r = _MC.preview()
                    return self._json({**{k: v for k, v in r.items() if k != "files"}, "files": r["files"][:60]})
                if a == "apply":
                    return self._json(_MC.apply(str(body.get("report_id") or "")))
                if a == "keep":
                    return self._json(_MC.set_keep(body.get("path"), bool(body.get("keep", True))))
                return self._json({"error": "action must be preview, apply or keep"}, 400)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/assignments":
            # Owner 2026-10-20: reassign a test's next move (take over as CEO / COO, hand it to Dot, or back to default).
            import assignments as _AS
            try:
                return self._json(_AS.set_owner(body.get("key") or body.get("test_id"), body.get("role"), by=body.get("by") or "dashboard",
                                                reason=body.get("reason") or "", expected_revision=body.get("expected_revision")))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/portfolio-modes":
            # Owner 2026-10-20: the standing mode targets (ramp-up pool target, scale monthly NET), edited on the dashboard.
            try:
                import goals as _G
                g = _G._load()
                m = g.setdefault("modes", {"ramp_up": {}, "steady": {}, "scale": {}})
                if body.get("pool_target") not in (None, ""):
                    v = int(body["pool_target"])
                    if not 1 <= v <= 50:
                        raise ValueError("pool target is 1-50 accounts")
                    m.setdefault("ramp_up", {})["pool_target"] = v
                if body.get("mode") and (isinstance(body.get("goals"), list) or body.get("reset")):
                    # Owner 2026-10-20: one mode's whole goal list (template goals kept/removed/retargeted + own goals).
                    import mode_goals as _MG
                    saved = (_MG.reset(str(body["mode"]), by="dashboard (owner)") if body.get("reset")
                             else _MG.save_layout(str(body["mode"]), body["goals"], by="dashboard (owner)"))
                    import portfolio_engine as _PE
                    return self._json({"ok": True, "saved": saved, "settings": _PE.mode_settings()})
                if body.get("mode") and isinstance(body.get("kpis"), list):
                    # Owner 2026-10-20: one mode's own KPIs (core/mode_goals.py); an empty list = the default tiles.
                    import mode_goals as _MG
                    saved = _MG.save(str(body["mode"]), body["kpis"], by="dashboard (owner)")
                    import portfolio_engine as _PE
                    return self._json({"ok": True, "saved": saved, "settings": _PE.mode_settings()})
                if body.get("monthly_net") not in (None, ""):
                    v = float(body["monthly_net"])
                    if not 100 <= v <= 10_000_000:
                        raise ValueError("monthly NET target is 100-10,000,000")
                    m.setdefault("scale", {})["monthly_net"] = v
                m["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                _G._save(g)
                import portfolio_engine as _PE
                return self._json({"ok": True, "settings": _PE.mode_settings()})
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)[:200]}, 400)
        if u.path == "/api/cluster-choice":
            import cluster_choice as CCH
            try:
                if body.get("kind") == "next":
                    out = CCH.confirm_next(str(body.get("test_id") or ""), str(body.get("cluster") or ""), by="dashboard (owner)",
                                           basis=str(body.get("basis") or ""))
                elif body.get("kind") == "usr":
                    out = CCH.confirm_usr(str(body.get("test_id") or ""), str(body.get("approach") or ""), by="dashboard (owner)",
                                          basis=str(body.get("basis") or ""))
                else:
                    out = CCH.confirm(str(body.get("test_id") or ""), str(body.get("cluster") or ""), by="dashboard (owner)",
                                      basis=str(body.get("basis") or ""))
                return self._json({"ok": True, "choice": out})
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/ec-board/analyze":
            # Owner clicked "Read with the analyzer" on the EC board: free for Qualification / Stage A; a paid stage needs
            # the quoted amount sent back as approved_usd (the button shows the quote first).
            import reel_observation as ROB
            try:
                req = ROB.request_ec(str(body.get("ec_id") or ""), str(body.get("test_id") or ""), owner="dashboard (owner)",
                                     approved_usd=float(body.get("approved_usd") or 0), note="EC board")
                return self._json({"ok": True, "request": req})
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e)[:300]}, 400)
        if u.path == "/api/account-setup":
            return self._json(*_account_setup_request("POST", body=body))
        if u.path == "/api/test-management":
            return self._json(*_test_management_request("POST", body=body))
        if u.path == "/api/campaign":
            import funnels as F, state as ST, board_data
            act = body.get("action")
            existing = ST.get_campaign(body.get("id")) if act != "create" else None
            if existing and existing.get("archived"):
                return self._json({"error": "Restore this archived Test in Test management before editing it.", "code": "TEST_ARCHIVED"}, 409)
            if act == "create":
                try:
                    if body.get("stage_source") == "account_master":
                        import control_center as CC
                        profile_id = str(body.get("profile_id") or "")
                        account = next((row for row in (CC.build().get("accounts") or [])
                                        if str(row.get("id") or "") == profile_id), None)
                        if not account:
                            raise ValueError(f"unknown account {profile_id}")
                        expected_stage = str(account.get("master_stage") or
                                             account.get("stage") or
                                             "account_qualification")
                        body = dict(body)
                        body["ofm_stage"] = expected_stage
                    c = F.create_campaign(body)
                except (ValueError, TypeError) as e:
                    return self._json({"error": str(e)[:500]}, 400)
            elif act == "new_version":
                try:
                    c = F.create_campaign_version(
                        body.get("id"), body.get("patch") or {},
                        owner_approved=body.get("owner_approved") is True)
                except PermissionError as e:
                    return self._json({"error": str(e), "code": "OWNER_REVIEW_REQUIRED"}, 409)
                except (ValueError, TypeError) as e:
                    return self._json({"error": str(e)[:500]}, 400)
            elif act == "start_production":
                try:
                    if str(ST.get_business_state().get("test_id") or "") != str(body.get("id") or ""):
                        raise ValueError("Activate this Stage A Test ID before starting Production")
                    c = F.start_production_from_a(body.get("id"))
                    if c:
                        import business_state as BS
                        BS.bind_campaign(c)
                except PermissionError as e:
                    return self._json({"error": str(e), "code": "OWNER_REVIEW_REQUIRED"}, 409)
                except (ValueError, TypeError) as e:
                    return self._json({"error": str(e)[:500]}, 400)
            elif act == "update":
                try:
                    c = F.update_campaign(body.get("id"), body.get("patch", {}),
                                          owner_approved=body.get("owner_approved") is True)
                except PermissionError as e:
                    return self._json({"error": str(e), "code": "OWNER_REVIEW_REQUIRED"}, 409)
                except (ValueError, TypeError) as e:
                    return self._json({"error": str(e)[:500]}, 400)
            elif act in ("fail", "unfail"):
                # The owner marks a test failed with a reason (or undoes it); it leaves Today and shows under the Failed filter.
                try:
                    c = F.fail_campaign(body.get("id"), body.get("reason") or "", act == "fail")
                    for name in ("business_view", "core.business_view"):
                        module = sys.modules.get(name)
                        if module is not None:
                            module._CACHE.clear()
                except ValueError as e:
                    return self._json({"error": str(e)[:300]}, 400)
            elif act == "metrics":
                c = F.set_variant_metrics(body.get("id"), body.get("version"), body.get("metrics", {}))
            elif act == "scope":
                c = F.set_variant_scope(body.get("id"), body.get("version"), reels=body.get("reels"),
                                        start=body.get("start"), end=body.get("end"))
            elif act == "assign_reels":
                c = F.add_reels_to_variant(body.get("id"), body.get("version"), body.get("reels") or [])
            elif act == "add_variant":
                c = F.add_variant(body.get("id"), body.get("mod_level"), body.get("genotype", ""), body.get("note", ""))
            elif act == "rename_variant":
                c = F.rename_variant(body.get("id"), body.get("version"), body.get("name", ""))
            elif act == "variant_note":
                c = F.set_variant_note(body.get("id"), body.get("version"), body.get("note", ""))
            elif act == "delete_variant":
                c = F.delete_variant(body.get("id"), body.get("version"))
            elif act == "archive":
                return self._json({"error": "Use Test management to archive or restore with a current revision.", "code": "USE_TEST_MANAGEMENT"}, 409)
            elif act == "activate":
                import business_state as BS
                raw = ST.get_campaign(body.get("id"))
                if not raw:
                    return self._json({"error": "test not found"}, 404)
                try:
                    BS.bind_campaign(raw, owner_approved=body.get("owner_approved") is True)
                except PermissionError as e:
                    return self._json({"error": str(e), "code": "OWNER_REVIEW_REQUIRED"}, 409)
                c = raw
            elif act == "delete":
                return self._json({"error": "Permanent Test deletion is disabled. Use Archive test; Restore test keeps the same ID and evidence.", "code": "USE_TEST_MANAGEMENT"}, 400)
            else:
                return self._json({"error": "unknown action"}, 400)
            if c and act in {"update", "metrics", "scope", "assign_reels"}:
                try:
                    import reel_workspace as RW
                    RW.finalize_test_read(c["id"])
                except ValueError:
                    pass  # The declared equal-age final read is still incomplete.
                except Exception as exc:
                    print(f"Final EC learning pending for {c['id']}: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
            return self._json(board_data.campaign(c["id"]) if c else {"error": "not found"}, 200 if c else 404)
        if u.path == "/api/funnel/kpis":
            # per-STAGE KPI targets: {profile_id?: pid, kpis: {views, profile_visits, ...}}
            # no profile_id -> universal rule; blank value -> clear that override (inherit)
            import funnels as F
            r = F.set_stage_kpis(body.get("kpis") or {}, body.get("profile_id") or None)
            return self._json(r, 200 if r.get("ok") else 400)
        if u.path == "/api/funnel/mappings":
            import funnels as F
            try:
                row = F.set_account_source_mapping(body.get("profile_id"), body)
                return self._json({"ok": True, "mapping": row})
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/funnel/services":
            import funnels as F
            try:
                return self._json({"ok": True, "services": F.set_source_services(body)})
            except Exception as e:
                return self._json({"error": str(e)[:500]}, 400)
        if u.path == "/api/data/clear":
            # operator-confirmed backend-data wipes (from the Data debug card). Scopes:
            #   daily <profile_id>   -> the daily snapshot DB (windowed math source)
            #   funnel <profile_id>  -> the funnel store entry (below-fold cumulative)
            #   scrape_log <profile_id> -> cadence bookkeeping (forces a full rescrape)
            #   competitor <handle>  -> competitors/<handle> scraped reels/frames + its scan state
            import state as S, shutil
            scope, pid = body.get("scope"), body.get("profile_id") or ""
            try:
                if scope == "daily" and pid:
                    f = ROOT / "state" / "daily" / f"{pid}.jsonl"
                    n = f.exists() and f.unlink() is None
                    return self._json({"ok": True, "cleared": f"daily DB ({pid})", "existed": bool(n)})
                if scope == "funnel" and pid:
                    S.clear_funnel(pid)
                    return self._json({"ok": True, "cleared": f"funnel store ({pid})"})
                if scope == "scrape_log" and pid:
                    S.set_scrape_log(pid, {})
                    return self._json({"ok": True, "cleared": f"scrape log ({pid})"})
                if scope == "competitor" and body.get("handle"):
                    h = str(body["handle"]).strip().lstrip("@")
                    if not h or "/" in h or "\\" in h or ".." in h:
                        return self._json({"error": "bad handle"}, 400)
                    d = ROOT / "competitors" / h
                    existed = d.exists()
                    if existed:
                        shutil.rmtree(d, ignore_errors=True)
                    try:
                        S.forget_competitor(h)
                    except Exception:
                        pass
                    return self._json({"ok": True, "cleared": f"competitor @{h}", "existed": existed})
                return self._json({"error": "unknown scope"}, 400)
            except Exception as e:
                return self._json({"error": str(e)[:200]}, 500)
        if u.path == "/api/reel/delete":
            import state as S
            r = S.remove_competitor_reel(body.get("url"))
            return self._json(r, 200 if not r.get("error") else 400)
        if u.path == "/api/competitors/retry":
            h = str(body.get("handle") or "").strip().lstrip("@")
            if not h or "/" in h or "\\" in h or ".." in h:
                return self._json({"error": "bad handle"}, 400)
            job = new_job("research", {"handle": h})
            return self._json({"ok": True, "job": job["id"], "handle": f"@{h}"})
        if u.path == "/api/gen/add":
            import genqueue, state as ST, funnels as F
            try:
                test_id = str(body.get("test_id") or "").strip()
                if test_id:
                    campaign = ST.get_campaign(test_id)
                    if (not campaign or not F.is_deterministic_campaign(campaign) or
                            campaign.get("archived") or campaign.get("evidence_domain") == "funnel"):
                        return self._json({"error": "select a current deterministic content Test ID"}, 400)
                    def _id(value):
                        if isinstance(value, dict):
                            value = value.get("id") or value.get("label") or value.get("name")
                        return str(value or "").strip() or None
                    body["strategy_cluster"] = campaign.get("strategy_cluster") or {}
                    body.update({
                        "test_id": test_id, "ofm_stage": campaign.get("ofm_stage"),
                        "profile_id": campaign.get("profile_id"),
                        "position_id": _id(campaign.get("position")),
                        "brand_core_id": _id(campaign.get("brand_core")),
                        "format_id": _id(campaign.get("format")),
                        "evidence_domain": campaign.get("evidence_domain") or "reel",
                    })
                if not body.get("strategy_cluster"):
                    return self._json({"error": "select a Strategy Cluster or propose a new one"}, 400)
                lane = body.get("lane", "auto"); tweak = body.get("instructions", body.get("tweak", ""))
                if body.get("scanned_url"):
                    it = genqueue.add_from_scanned(body["scanned_url"], lane, tweak)
                elif body.get("url"):
                    it = genqueue.add_from_url(body["url"], lane, tweak)
                elif body.get("source_video") or body.get("reference_assets"):
                    it = genqueue.add_manual(body.get("source_video"), body.get("reference_assets"),
                                             lane, tweak, body.get("format"))
                else:
                    return self._json({"error": "URL, driving Reel upload, or reference asset required"}, 400)
                staging = {k: body.get(k) for k in (
                    "reference_assets", "source_asset", "intent", "method", "video_input_mode", "engine_preference",
                     "engine_policy", "character_profile", "batch_name", "strategy_cluster",
                     "strategy_cluster_note", "dna_mode", "reel_dna", "test_id", "ofm_stage",
                     "profile_id", "position_id", "brand_core_id", "format_id", "format",
                     "content_type", "evidence_domain") if k in body}
                staging["lane"] = lane
                if staging:
                    it = genqueue.edit_item(it["id"], staging)
                return self._json({"ok": True, "item": it})
            except Exception as e:
                return self._json({"error": str(e)[:160]}, 400)
        if u.path == "/api/gen/lane":
            import genqueue
            it = genqueue.edit_item(body.get("id"), {"lane": body.get("lane", "auto")})
            return self._json({"ok": bool(it), "item": it})
        if u.path == "/api/gen/edit":
            import genqueue
            patch = {k: v for k, v in body.items() if k != "id"}
            it = genqueue.edit_item(body.get("id"), patch)
            return self._json({"ok": bool(it), "item": it})
        if u.path == "/api/gen/remove":
            import state as S
            S.remove_gen_item(body.get("id"))
            return self._json({"ok": True})
        if u.path == "/api/gen/plan":
            import genqueue
            try:
                ids = [body.get("id")] if body.get("id") else body.get("ids")
                plan = genqueue.create_plan(ids)
                return self._json({"ok": True, "plan": plan})
            except Exception as e:
                return self._json({"error": str(e)[:200]}, 400)
        if u.path == "/api/gen/approve":
            import genqueue
            try:
                plan = genqueue.approve_plan(body.get("plan_id"), body.get("digest"), actor="dashboard")
                return self._json({"ok": True, "plan": plan})
            except Exception as e:
                return self._json({"error": str(e)[:200]}, 400)
        if u.path == "/api/gen/run":
            if not body.get("plan_id"):
                return self._json({"error": "approved plan_id required"}, 400)
            job = new_job("generate", {"gid": body.get("id"), "all": bool(body.get("all", True)),
                                       "plan_id": body.get("plan_id")})
            return self._json({"ok": True, "job": job["id"]})
        if u.path == "/api/niche/rediagnose":
            return self._json({
                "error": "Automatic Gemini diagnosis was removed. Assign reel categories manually."
            }, 410)
        if u.path == "/api/hero/review":
            h = (body.get("handle") or "").strip().lstrip("@")
            if not h:
                return self._json({"error": "handle required"}, 400)
            job = new_job("hero", {"handle": h})
            return self._json({"ok": True, "job": job["id"], "handle": f"@{h}"})
        if u.path == "/api/format/reassign":
            # pin ONE reel to a bucket (operator fix for a misclassification). Survives re-scans.
            import state as S
            url = (body.get("url") or "").strip()
            bucket = body.get("bucket")            # "" / null => clear override (back to auto)
            if not url:
                return self._json({"error": "url required"}, 400)
            if bucket:                             # a brand-new bucket auto-registers as a custom category
                import niche as N
                if bucket not in N.all_buckets():
                    S.add_custom_format(bucket)
            S.set_format_override(url, bucket)
            return self._json({"ok": True, "url": url, "bucket": bucket or "(auto)"})
        if u.path == "/api/format/category":
            # create or delete a custom format category
            import state as S
            name = (body.get("name") or "").strip()
            if not name:
                return self._json({"error": "name required"}, 400)
            cust = S.remove_custom_format(name) if body.get("delete") else S.add_custom_format(name)
            return self._json({"ok": True, "custom": cust})
        if u.path == "/api/competitors/bulk":
            # bulk-add competitors: handles/URLs separated by spaces, commas or newlines -> one scan job each
            raw = body.get("handles") or ""
            hs = []
            for tok in str(raw).replace(",", "\n").split():
                tok = tok.strip().rstrip("/")
                if "instagram.com" in tok:
                    tok = tok.split("instagram.com/", 1)[-1].split("/")[0].split("?")[0]
                tok = tok.lstrip("@").strip()
                if tok and tok not in hs and not tok.startswith("http"):
                    hs.append(tok)
            jobs = [new_job("research", {"handle": h}) for h in hs]
            return self._json({"ok": True, "queued": [{"handle": h, "job": j["id"]} for h, j in zip(hs, jobs)]})
        if u.path == "/api/campaign/defaults":
            import funnels as F
            d = {}
            for k in ("primary_kpi", "secondary_kpi"):
                if body.get(k) not in (None, ""):
                    try:
                        d[k] = float(body[k])
                    except Exception:
                        pass
            if body.get("sample_min") not in (None, ""):
                try:
                    d["sample_min"] = int(body["sample_min"])
                except Exception:
                    pass
            if d:
                _write_config_patch({"funnels": {"campaigns": {"defaults": d}}})
            return self._json(F.campaign_defaults())
        if u.path == "/api/settings":
            try:
                return self._json(save_mc_settings(body))
            except Exception as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/settings/kie":
            try:
                return self._json(save_kie_key(body))
            except Exception as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/kie/dry-run":
            try:
                return self._json(kie_dry_run(body))
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/kie/create":
            try:
                return self._json(kie_create(body))
            except Exception as e:
                return self._json({"error": str(e)[:240]}, 400)
        if u.path == "/api/autopilot":
            try:
                return self._json(save_autopilot_settings(body))
            except Exception as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/imported-posts":
            # Record reported metrics for an exactly matched Zernio post; never binds EC/RV/Test or re-scores a Test.
            # A reported USR also enters the USR feedback loop's result history (basis unknown unless stated).
            import imported_posts as IPS
            import usr_evidence as UE
            try:
                actor = str(body.get("by") or "dashboard")[:80]
                out = IPS.upsert(body.get("record") or {}, actor=actor)
                rd = IPS.usr_reading(out["record"], geo_basis=str(body.get("geo_basis") or "unknown"),
                                     read_age_hours=body.get("read_age_hours"))
                out["usr_evidence"] = UE.ingest(rd, actor=actor)["eligibility"] if rd else None
                return self._json(out)
            except ValueError as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/usr-library":
            import usr_library as UL
            try:
                action, pid, rev = body.get("action"), str(body.get("package_id") or ""), body.get("expected_revision")
                actor = str(body.get("by") or "dashboard")[:80]
                if action == "save_item":
                    return self._json({"library": UL.save_item(pid, str(body.get("family") or ""), body.get("item") or {}, expected_revision=rev, actor=actor)})
                if action == "archive_item":
                    return self._json({"library": UL.archive_item(pid, str(body.get("family") or ""), str(body.get("item_id") or ""), body.get("archived", True) is not False, expected_revision=rev, actor=actor)})
                if action == "add_family":
                    return self._json({"library": UL.add_family(pid, str(body.get("key") or ""), str(body.get("label") or ""), expected_revision=rev, actor=actor)})
                if action == "map_ec":
                    return self._json({"library": UL.map_ec(pid, body.get("version"), str(body.get("ec_id") or ""), body.get("selections") or {}, expected_revision=rev, actor=actor, note=str(body.get("note") or ""), links=body.get("links"))})
                return self._json({"error": "unknown USR library action"}, 400)
            except UL.Conflict as exc:
                return self._json({"error": str(exc), "conflict": True}, 409)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/test-design":
            # Only tests created after a change use the new numbers; launched tests keep the design they copied.
            import test_design as TD
            try:
                return self._json(TD.save(body, by=str(body.get("by") or "dashboard")))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if u.path == "/api/chat":
            return self._json(_chat(body.get("messages", [])))
        if u.path == "/api/chat/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            _stream_codex(body.get("messages", []), body.get("session_id"), self.wfile)
            return
        return self._json({"error": "unknown"}, 404)

    # Bridge links (hole.fm Marketing): the editor talks only to these routes; core/bridge_admin.py holds the
    # bridge service's private tokens and forwards to its admin API.
    def _bridge_get(self, path: str, q: dict):
        import bridge_admin as BA
        try:
            if path == "/api/bridge/domains":
                import bridge_domains as BD
                return self._json(BD.settings())
            if path == "/api/bridge/domains/check":
                import bridge_domains as BD
                return self._json(BD.check_domain(q.get("hostname", [""])[0]))
            if path == "/api/bridge/status":
                return self._json(BA.status())
            if path == "/api/bridge/config":
                code, payload = BA.get_config()
                return self._json(payload, code)
            if path == "/api/bridge/network":
                code, payload = BA.network_settings()
                return self._json(payload, code)
            if path == "/api/bridge/stats":
                code, payload = BA.stats(q.get("from", [None])[0], q.get("to", [None])[0], q.get("account_id", [None])[0])
                return self._json(payload, code)
            if path == "/api/bridge/file":
                code, ctype, data = BA.file(q.get("path", [""])[0])
                if code != 200 or not ctype.startswith("image/"):
                    return self._json({"error": "image not found"}, 404)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=300")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return None
        except BA.BridgeError as e:
            return self._json({"error": str(e)}, e.status)
        return self._json({"error": "unknown"}, 404)

    def _bridge_upload(self):
        import bridge_admin as BA
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0 or length > BA.MEDIA_MAX:
            return self._json({"error": "Upload an image of 8 MB or less."}, 413)
        data = self.rfile.read(length)
        try:
            code, payload = BA.upload(data, self.headers.get("Content-Type", ""))
            return self._json(payload, code)
        except BA.BridgeError as e:
            return self._json({"error": str(e)}, e.status)

    def _file(self, path: Path):
        if not path.exists():
            return self._json({"error": "not found"}, 404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if path.suffix.lower() == ".html":
            self.send_header("Cache-Control", "no-store, max-age=0")
        elif "hole" in path.parts and path.suffix.lower() in (".js", ".css"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _media_file(self, path: Path):
        """Serve a cached video with byte-range support for native HTML5 hover playback."""
        size = path.stat().st_size
        start, end = 0, max(0, size - 1)
        header = self.headers.get("Range", "")
        if header.startswith("bytes="):
            try:
                spec = header[6:].split(",", 1)[0].strip()
                a, b = (spec.split("-", 1) + [""])[:2]
                if a:
                    start = int(a)
                    end = int(b) if b else end
                else:
                    count = int(b)
                    start = max(0, size - count)
                if start < 0 or start >= size or end < start:
                    raise ValueError("invalid range")
                end = min(end, size - 1)
            except (TypeError, ValueError):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            length = size
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        with path.open("rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining:
                chunk = fh.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


if _OC is not None:
    # v233: a change made from the page is seen on its next read (the shared build is dropped after every POST)
    _post = Handler.do_POST

    def _post_then_fresh(self):
        try:
            return _post(self)
        finally:
            _OC.invalidate()
    Handler.do_POST = _post_then_fresh


def main():
    n = start_agents()
    start_scheduler()
    lock = "[password]" if _DASH_PASS else "[OPEN - no password]"
    msg = f"Reels Command Center: http://{_BIND}:{PORT}  ({n} agents - {lock})"
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"))
    # Pages load many thumbnails and videos at once: the default listen queue (5) overflowed and Caddy dropped requests
    # (502s, a lost Goals save, 2026-10-14). A deep queue and daemon threads keep every request served.
    class _Server(ThreadingHTTPServer):
        request_queue_size = 512
        daemon_threads = True
    _Server((_BIND, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
