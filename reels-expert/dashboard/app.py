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
# 2026-11-08 QA: core/goals.py is pinned (never edited); its _cache_save / _save write ONE fixed .tmp name, so two dashboard
# threads at once raced (FileNotFoundError -> 500 on /api/goals and the live tab). Serialize them in this process only.
try:
    import goals as _GOALS
    _GOALS_LOCK = threading.Lock()

    def _goals_locked(fn):
        def run(*a, **k):
            with _GOALS_LOCK:
                return fn(*a, **k)
        return run
    _GOALS._cache_save = _goals_locked(_GOALS._cache_save)
    _GOALS._save = _goals_locked(_GOALS._save)
except Exception:  # noqa: BLE001
    pass
try:   # [PC Claude 2026-11-07, read-cache-v1] dashboard speed: campaigns.json and work_planning.json are parsed once per
    # change, not once per lookup (46% of this process's CPU); every caller still gets its own copy (dashboard/read_cache.py)
    from dashboard import read_cache as _RC
    print("read_cache installed:", ",".join(_RC.install()), file=sys.stderr)
except Exception as _exc:  # noqa: BLE001
    print("read_cache not installed:", _exc, file=sys.stderr)
    _RC = None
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


_OS_BG = threading.Lock()   # [PC Claude 2026-11-07, os-state-bg-v1] one background rebuild at a time


def _os_state(OS):
    # [PC Claude 2026-11-07, os-state-bg-v1] an answer older than 15 s but younger than SWR_MAX_STALE, with the same
    # account-stage fingerprint, is returned at once and one background thread rebuilds it (before: every caller after 15 s
    # waited the rebuild, 9-29 s). A changed fingerprint, no answer yet, or a page save (POST clears it) still waits.
    import time as _t
    c = _OS_CACHE
    if c["state"] is not None and _t.time() - c["at"] < SWR_MAX_STALE:
        try:
            import account_stage as _AST
            same = c.get("fp") == _AST._fingerprint()
        except Exception:
            same = c.get("fp") is None
        if same:
            if _t.time() - c["at"] >= 15 and _OS_BG.acquire(blocking=False):
                def _bg():
                    try:
                        _os_state_build(OS)
                    except Exception as exc:  # noqa: BLE001  (the last answer stays; the next caller tries again)
                        print(f"operating-state rebuild failed: {type(exc).__name__}: {str(exc)[:160]}", file=sys.stderr)
                    finally:
                        _OS_BG.release()
                threading.Thread(target=_bg, daemon=True, name="os-state-refresh").start()
            return c["state"]
    return _os_state_build(OS)


def _os_state_build(OS):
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
        try:   # carousels, Vincent Nov 8 "1 post decides": the board and the planner show the flow's numbers and words (core/carousel_flow)
            import carousel_flow as _CFL
            state = _CFL.overlay_state(state)
        except Exception as _exc:
            state = {**state, "carousel_overlay_error": str(_exc)[:200]}
        try:   # v231: the Next steps line comes from the auto-approve policy (core/auto_verdict.policy_line)
            import auto_verdict as _AV
            state = {**state, "autopilot_line": _AV.policy_line()}
        except Exception:
            pass
        _OS_CACHE.update(at=_t.time(), state=state)
        return state


def _push_tests():
    """push-1108: the Morning Report's Tests section (same 60 s cache as GET /api/day/v1/tests) for the overdue-read push."""
    import tests_report as TR
    import operating_state as OS
    return TR.cached(lambda: _os_state(OS))


def _work_planning_request(method, query=None, body=None):
    """Human work only. Shared source lock serializes link edits with Test controls."""
    import work_planning as WP
    try:
        if method == "GET":
            query = query or {}
            if set(query) - {"week", "date", "task_id", "include_all"} or any(len(v) != 1 or not v[0] for v in query.values()):
                return {"error": "Choose one value per planning filter", "code": "invalid"}, 400
            # 2026-11-08 QA: the board's "All tasks" list asks include_all=1 (WP.view supports it); it answered 400 before
            args = {key: value[0] for key, value in query.items() if key != "include_all"}
            if "include_all" in query:
                args["include_all"] = query["include_all"][0] in ("1", "true", "yes")
            return WP.view(**args), 200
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
            if set(query) - {"start", "end", "model"}:
                return {"error": "Filters: start, end", "code": "invalid"}, 400
            return TL.view((query.get("start") or [None])[0], (query.get("end") or [None])[0]), 200
        if not isinstance(body, dict) or set(body) - {"action", "plan_id", "patch", "expected_revision", "request_id", "reason"}:
            return {"error": "Unsupported timeline fields", "code": "invalid"}, 400
        res = TL.apply(body.get("action"), plan_id=body.get("plan_id"), patch=body.get("patch"),
                       expected_revision=body.get("expected_revision"), request_id=body.get("request_id"),
                       by="dashboard", reason=body.get("reason", ""))
        try:   # tl-stale-1111: after a save the next read is built fresh (you see your own change)
            import os_cache as _OC_TL
            _OC_TL.invalidate("tl")
        except Exception:  # noqa: BLE001
            pass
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
                   " marketing_card_choice) and 6 of its distinct EC cards with working sources, save them on the plan"
                   " (marketing_test_timeline_plan update: cluster, ec_ids), then send the preparation job (plan.preparation:"
                   " true, no marketing_test, reel_cards = those 6 distinct ECs, zero RV2)." + acct + post +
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
               f"plan.preparation: true, no marketing_test, cluster {plan.get('cluster')} and reel_cards = {ecs} (6 distinct ECs, "
               f"zero RV2). Saved Reels wait as unposted inventory; the timeline shows ready X/{len(plan.get('ec_ids') or [])}."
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
        m = swr("bd-market:", 120, _market_data, 6 * 3600)   # pos-nav-1112 / market-proc-1112: shared cache (the build takes minutes)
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
                try:   # sourcing-fix-1107 (R-SOURCE-RESULTS): check the allocation + the creator's cluster before each scheduled scrape
                    import source_allocation as _SAL
                    _ok, _why = _SAL.rescrape_gate(handle, item)
                except Exception:
                    _SAL, _ok, _why = None, True, "gate unavailable"
                if not _ok:
                    RW.update_creator(handle, {"schedule_mode": "manual", "scheduled_for": None, "recurring": False})
                    _SAL.gate_log(handle, item, _why, "dashboard scheduler")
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
_SWR = {}
_SWR_LOCKS = {}
_SWR_GEN = {}   # speed1127: key -> generation; a save bumps it, and a build that started before the save is not kept
_VIEW_TTL = {}  # speed1127: view key -> its ttl (a save by someone else ages these instead of dropping them)
SWR_MAX_STALE = 180.0   # [PC Claude 2026-11-07, swr-bg-v1] oldest answer served while a fresh one is built
_STAMPED, _STAMPED_LOCKS = {}, {}


def _stamped(key, stamp, ttl, build, keep=lambda v: True):
    """[PC Claude 2026-11-07, wp-cache-v1] One shared answer per key while `stamp` (file fingerprints) is unchanged and it is
    younger than ttl; otherwise one caller builds it and the others wait for that build (single flight)."""
    lock = _STAMPED_LOCKS.setdefault(key, threading.Lock())
    c = _STAMPED.get(key)
    if c is not None and c[1] == stamp and time.time() - c[0] < ttl:
        return c[2]
    with lock:
        c = _STAMPED.get(key)
        if c is not None and c[1] == stamp and time.time() - c[0] < ttl:
            return c[2]
        v = build()
        if keep(v):
            _STAMPED[key] = (time.time(), stamp, v)
        return v


def _wp_stamp():
    out = [time.strftime("%Y-%m-%d")]
    for n in ("work_planning.json", "campaigns.json"):
        try:
            st = (ROOT / "state" / n).stat()
            out.append((st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError:
            out.append(None)
    return tuple(out)


def _market_data():   # market-proc-1112: built in its own process (core/market_cache.py, reels-market-cache.timer); read here in ms
    import market_cache as _MC
    d = _MC.read()
    if d is not None:
        return d
    import board_data as _BD   # no file yet (first run): the old in-process build, once
    return _BD.market()


def swr(key: str, ttl: float, build, max_stale: float | None = None):   # pos-nav-1112: max_stale for builds that take minutes
    """[PC Claude 2026-11-07, dashboard speed] One shared answer per key for ttl seconds. Expired: the last answer is served at
    once while one caller rebuilds; nobody waits behind a second build. The first build of a cold process is waited for."""
    # [PC Claude 2026-11-07, swr-bg-v1] an expired answer younger than SWR_MAX_STALE is returned at once and ONE background
    # thread rebuilds it (before, the caller that found it expired waited the whole rebuild: Control 7-11 s, summary 7-13 s).
    # No answer yet, or one older than SWR_MAX_STALE: wait for a fresh build (shared with a build already running).
    lock = _SWR_LOCKS.setdefault(key, threading.Lock())
    c = _SWR.get(key)
    if c is not None and time.time() - c[0] < ttl:
        return c[1]
    if c is not None and time.time() - c[0] < (max_stale or SWR_MAX_STALE):
        if lock.acquire(blocking=False):
            def _bg():
                try:
                    g = _SWR_GEN.get(key, 0)
                    v = build()
                    if _SWR_GEN.get(key, 0) == g:   # speed1127: never keep an answer built before a save
                        _SWR[key] = (time.time(), v)
                except Exception as exc:  # noqa: BLE001  (the stale answer stays; the next caller tries again)
                    print(f"swr {key} rebuild failed: {type(exc).__name__}: {str(exc)[:160]}", file=__import__("sys").stderr)
                finally:
                    lock.release()
            threading.Thread(target=_bg, daemon=True, name=f"swr-{key}").start()
        return c[1]
    with lock:
        c = _SWR.get(key)
        if c is None or time.time() - c[0] >= ttl:
            g = _SWR_GEN.get(key, 0)
            c = (time.time(), build())
            if _SWR_GEN.get(key, 0) == g:   # speed1127: a save landed during the build: hand it to this caller, keep nothing
                _SWR[key] = c
        return c[1]


def _swr_forget_all():
    """speed1127: every shared answer is dropped and no build running now is kept (what a page save did before, minus the race)."""
    for k in set(_SWR) | set(_SWR_LOCKS):
        _SWR_GEN[k] = _SWR_GEN.get(k, 0) + 1
    _SWR.clear()


def _view_swr(name: str, person, q, ttl: float, build, max_stale: float | None = None):
    """speed1127 (Vincent Nov 27: "every hud take a while to load for me and elle"; measured: /api/bank/v1 49-90 s, decide/today 18-19 s
    on a Board open, the same read built 2-3 times at once). One shared answer per (read, signed-in person, query) for ttl s; older
    than that it is served at once while one background build refreshes it (stale-while-revalidate, up to max_stale). Keyed by the
    person: never one person's answer to another. Only a 200 is kept. The answer says how old it is (data_age_s). A save (any
    POST) drops the saver's own answers (their next read is fresh) and ages everyone else's (served once more, rebuilt behind)."""
    key = "view:" + name + ":" + str(person) + ":" + json.dumps(q or {}, sort_keys=True, default=str)
    _VIEW_TTL[key] = ttl
    data, code = swr(key, ttl, build, max_stale=max_stale)
    if code != 200:
        _SWR_GEN[key] = _SWR_GEN.get(key, 0) + 1
        _SWR.pop(key, None)
        return data, code
    if isinstance(data, dict):
        c = _SWR.get(key)
        data = {**data, "data_age_s": round(time.time() - c[0], 1) if c else 0.0}
    return data, code


def _swr_after_post(person):
    """speed1127: after a save. Non-view answers: dropped as before. View answers: the saver's own are dropped (fresh next read, so
    they see their change); everyone else's are aged so the next read is served once and rebuilt behind it. Builds running now are not kept."""
    _vc_mark_save(person)   # vb1128: a builder file made before this save is never served to this person
    keep = {}
    mine = (":" + str(person) + ":") if person else None
    for k in set(_SWR) | set(_SWR_LOCKS):
        _SWR_GEN[k] = _SWR_GEN.get(k, 0) + 1
        c = _SWR.get(k)
        if c is not None and k.startswith("view:") and not (mine and mine in k):
            keep[k] = (min(c[0], time.time() - _VIEW_TTL.get(k, 60) - 0.001), c[1])
    _SWR.clear()
    _SWR.update(keep)


# ---------------- vb1128: the slow reads, built ahead by core/view_builder.py in its own process (reels-viewbuild.timer) ----------------
# Vincent Nov 28 "ok do it". Measured: after a restart /api/today/v1 > 45 s, /api/calendar/v1 16-46 s, /api/bank/v1 up to 90 s (warm
# 0.1-0.3 s). The builder writes state/viewcache/<view>.<person>.json; a route serves a fresh file (< 5 min, same person + query,
# built after that person's last save) at once, else its live path as before. The save times live in _saves.json (restart-proof).
VC_DIR = ROOT / "state" / "viewcache"
_VC_SAVES_FILE = VC_DIR / "_saves.json"
_VC_SAVED = {}
_VC_SAVED_LOCK = threading.Lock()


def _vc_load_saves():
    try:
        d = json.loads(_VC_SAVES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for p, t in (d.items() if isinstance(d, dict) else ()):
        try:
            _VC_SAVED[str(p)] = max(float(t), _VC_SAVED.get(str(p), 0.0))
        except (TypeError, ValueError):
            pass


def _vc_mark_save(person, now=None):
    if not person:
        return
    with _VC_SAVED_LOCK:
        _VC_SAVED[str(person)] = max(time.time() if now is None else now, _VC_SAVED.get(str(person), 0.0))
        try:
            VC_DIR.mkdir(parents=True, exist_ok=True)
            tmp = _VC_SAVES_FILE.with_name(f".tmp-saves-{os.getpid()}-{threading.get_ident()}")
            tmp.write_text(json.dumps(_VC_SAVED), encoding="utf-8")
            os.replace(tmp, _VC_SAVES_FILE)
        except OSError as exc:   # the in-memory time still holds until a restart
            print(f"vb1128 save time not written: {exc}", file=sys.stderr)


def _vc_read(name, person, q):
    """vb1128: the builder's answer for this signed-in person, or None (then the live path answers)."""
    if not person:
        return None
    try:
        import view_builder as _VB
        return _VB.read_fresh(name, person, q, _VC_SAVED.get(str(person), 0.0), out_dir=VC_DIR)
    except Exception as exc:  # noqa: BLE001  a bad file never breaks the page: the live path answers
        print(f"vb1128 read {name}: {type(exc).__name__}: {str(exc)[:160]}", file=sys.stderr)
        return None


# ap1129BEL (Vincent approved mockup BE, Nov 29): the Bird's-eye guides. GET /api/reel-signals/v1 (core/post_signals.py: why each
# post got its views) and GET /api/winner-milk/v1 (core/winner_milk.py: winner milking, three unlock chips per account) are read
# only; POST /api/winner-milk/v1 records ONE thing: the "Trial Reel option shows" tick (winner_milk.set_tick). All three answer 404
# while state/birdseye_signals.json is absent or not {"on": true}. Vincent and Elle only; a LIVE model only (drafts stay hidden).
# Elle's answer is stripped HERE, server-side (not only hidden in the page): no profile-visit or follow numbers (positioning).
# Nothing here starts a milking variant or posts anything (R-REEL-SIGNALS / R-WINNER-RECYCLE are guides until they bind).
_BE_PATHS = ("/api/reel-signals/v1", "/api/winner-milk/v1")
_BE_ELLE_DROP = ("visits", "follows")


def _be_live_model(q):
    """The ?model= id when it names a LIVE model, else None (a draft or unknown model is never shown here)."""
    mid = (q or {}).get("model")
    mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
    try:
        import models as _MD
        m = (_MD.load().get("models") or {}).get(mid) or {}
    except Exception:  # noqa: BLE001  an unreadable store = nothing shown
        return None
    return mid if mid and m.get("status") == "live" else None


def _be_strip_elle(path, data):
    """Elle's copy: positioning numbers out. Signals: profile visits + follows (readings and guides). Milking: the visit step's value."""
    import copy
    d = copy.deepcopy(data)
    if path == "/api/reel-signals/v1":
        for p in d.get("posts") or []:
            for k in _BE_ELLE_DROP:
                (p.get("readings") or {}).pop(k, None)
            p["guides"] = [g for g in p.get("guides") or [] if g.get("key") not in _BE_ELLE_DROP]
    else:
        if isinstance(d.get("visits"), dict):
            d["visits"] = {"state": d["visits"].get("state")}
    return d


def _be_get(path, q, person):
    """(data, code) for the two GET routes. Switch first (OFF = 404 whoever asks), then the person, then a live model."""
    import post_signals as _PSIG
    import winner_milk as _WMILK
    mod = _PSIG if path == "/api/reel-signals/v1" else _WMILK
    if not mod._switch_on():
        return {"ok": False, "off": True, "error": "switched off"}, 404
    if person not in ("Vincent", "Elle"):
        return {"ok": False, "error": "Sign in as Vincent or Elle."}, 403
    mid = _be_live_model(q)
    if not mid:
        return {"ok": False, "error": "not a live model"}, 404
    data, code = mod.api_get({"model": mid}, person)
    if code != 200:
        return data, code
    if person != "Vincent":
        data = _be_strip_elle(path, data)
    import plain_names as _PN
    return _PN.plain_tree(data, _PN.names()), 200


def _be_tick(person, body):
    """POST /api/winner-milk/v1 {account, on}: Vincent or Elle confirms the Trial Reel option shows on one Instagram account of a
    live model. The only write behind the Bird's-eye guides; a repeat is a no-op (set_tick)."""
    import winner_milk as _WMILK
    if not _WMILK._switch_on():
        return {"ok": False, "off": True, "error": "switched off"}, 404
    if person not in _WMILK.TICKERS:
        return {"ok": False, "error": "Only Vincent or Elle can tick the Trial Reel option."}, 403
    pid = str((body or {}).get("account") or "")
    try:
        import models as _MD
        md = _MD.load()
        acc = next((a for a in _MD.accounts(md) if a.get("profile_id") == pid and a.get("platform") == "instagram"), None)
        live = bool(acc) and ((md.get("models") or {}).get(acc.get("model")) or {}).get("status") == "live"
    except Exception:  # noqa: BLE001
        acc, live = None, False
    if not acc or not live:
        return {"ok": False, "error": "That is not an Instagram account of a live model."}, 400
    cur = _WMILK.set_tick(person, pid, bool((body or {}).get("on")))
    return {"ok": True, "account": pid, "tick": {k: cur.get(k) for k in ("on", "by", "at")}}, 200


def _view_build(name, person, q):
    """vb1128: THE build of each slow read. Its route calls it, and so does core/view_builder.py (own process), so a built file is
    the route's own answer. Returns (data, code)."""
    if name == "today":
        import today_view as TODV
        return TODV.api_get(person)
    if name == "decide":
        import decide_view as DECV
        data, code = DECV.api_get(person)
        return (__import__('plain_names').plain_tree(data, __import__('plain_names').names()) if code == 200 else data), code   # tomorrow-1124
    if name == "bank":
        import cluster_bank as CBANK
        return CBANK.api_get("/api/bank/v1", q, person)
    if name == "sheet":
        import model_sheet as MSHEET
        return MSHEET.api_get(q, person)
    if name == "calendar":
        import calendar_board as CB
        _k, _v, _c = CB.http("GET", "/api/calendar/v1", q, None, person)
        return _v, _c
    if name == "chain":
        import chain_view as CHV

        def _chain_src():
            try:
                import tests_report as TR
                import operating_state as OS
                tests = TR.cached(lambda: _os_state(OS))
            except Exception:  # noqa: BLE001  the page still answers, the tests panel says so
                tests = None
            return CHV.sources(tests=tests)
        data, code = CHV.api_get(q, person, _chain_src)
        if code == 200:   # plain-1125b: no codes on Bird's-eye (keys stay; supply rows get a plain name)
            import plain_names as _PN
            _nm = _PN.names()
            for _k in ("production", "stage_a"):
                for _r in ((data.get("supply") or {}).get(_k) or []):
                    if isinstance(_r, dict) and _r.get("cluster"):
                        _r["name"] = _nm.get(str(_r["cluster"]).upper()) or "a new Reel type"
            data = _PN.plain_tree(data, _nm)
        return data, code
    raise KeyError(name)


_vc_load_saves()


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


# face-lock-1130 (audit L4, owner rule: face and body NEVER change on a live model). A Brand Core that belongs to a
# non-draft model (models.json brand_core id or character_id) refuses an identity change (identity words, face/body/teeth
# assets and defaults, character_id, identity_version) unless the signed-in person is Vincent (_ops_person, the same check
# the Vincent-only routes use). The body's owner_approved flag is never his approval for such a core. Drafts and
# non-identity fields save exactly as before. tests/test_face_lock_1130.py
def _bc_identity(core: dict | None) -> str:
    """The identity part of one normalized Brand Core, as one comparable string ('' = no core): core/identity_lock owns it."""
    import identity_lock as IL
    return IL.identity_key(core)


def _bc_owner_model(core: dict | None) -> dict | None:
    """The non-draft model this core belongs to (her brand_core id or her character_id), else None."""
    if not core:
        return None
    import models as MD
    for m in MD.all_models():
        if m.get("status") == "draft" and m.get("offer_source") != "business_state":
            continue
        if (m.get("brand_core") and m.get("brand_core") == core.get("id")) or \
                (m.get("character_id") and m.get("character_id") == core.get("character_id")):
            return m
    return None


def _bc_guard(BA, raw: dict, person, flag: bool) -> tuple:
    """(refusal or None, owner_approved to pass to save_core) for one Brand Core save."""
    new = BA.normalize_core(raw)
    old = next((c for c in BA.registry()["cores"] if c["id"] == new["id"]), None)
    live = _bc_owner_model(new) or _bc_owner_model(old)
    if not live:
        return None, flag
    if person == "Vincent":
        return None, True
    if _bc_identity(old) == _bc_identity(new):
        return None, False
    return (f"{live.get('name') or live.get('id')} is {live.get('status') or 'live'}: her face and body never change. "
            "Only Vincent, signed in, can change her identity record."), False


def _ref_image_refusal(body: dict, person) -> str | None:
    """face-lock-1130: her face and teeth reference pictures are her identity. Only Vincent, signed in, replaces them."""
    if not ((body or {}).get("character_image") or (body or {}).get("teeth_image")):
        return None
    if person == "Vincent":
        return None
    return "Her reference pictures are her face: only Vincent, signed in, can replace them."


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
        try:   # models-1111 part 6: ?model=<id> = this model's rows only on per-model pages (core/model_scope); one model = untouched
            if "model=" in str(getattr(self, "path", "") or "") and code == 200 and not str(getattr(self, "path", "") or "").startswith("/api/birdseye/v2/"):
                import model_scope as _MSC
                obj = _MSC.scope_request(self.path, obj)
        except Exception:  # noqa: BLE001
            pass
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
    def _decisions_sync(self, method, u, body):
        """HoleBot's Decisions page (Vincent 2026-11-07: "the Decision inbox suppose to live on hole.bot server and is sync with
        hole.fm"). The HoleBot server checks the person's own HoleBot login (Vincent / Elle), then reads or answers here with its
        own token (state/.decisions_token.sha256 holds its SHA-256; no file = off). Reads = the same Inbox build as the dashboard,
        split by inbox.level(); answers run through the dashboard's own _inbox_answer path, as that person."""
        import hashlib, hmac
        h = self.headers.get("Authorization", "")
        try:
            want = (ROOT / "state" / ".decisions_token.sha256").read_text().strip()
        except OSError:
            want = ""
        if not (want and h.startswith("Bearer ") and len(h) < 300
                and hmac.compare_digest(hashlib.sha256(h[7:].strip().encode()).hexdigest(), want)):
            return self._json({"error": "unauthorized"}, 401)
        import inbox as IB
        person = (parse_qs(u.query).get("person", [""])[0] if method == "GET" else str((body or {}).get("person") or ""))
        role = IB.PERSON.get(person)
        if not role:
            return self._json({"error": "unknown person"}, 400)
        if method == "GET" and u.path == "/api/decisions/v1/list":
            r = IB.get(role, wait_s=8)
            p = r.get("payload")
            if not p:
                return self._json({"error": r.get("error") or "Your decisions are being gathered. Try again in a few seconds."}, 503)
            def first(t, n=240):
                t = " ".join(str(t or "").split())
                return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "..."
            def box(i):
                return {"key": i.get("key"), "title": i.get("title"), "bot": i.get("bot"), "why": first(i.get("what_happened")),
                        "changes": first(i.get("what_changes"), 200), "recommendation": first(i.get("recommendation"), 200),
                        "options": [{"i": n, "label": o.get("label"), "changes": first(o.get("changes"), 160), "recommended": bool(o.get("recommended"))}
                                    for n, o in enumerate(i.get("options") or []) if isinstance(o, dict)],
                        "deadline": i.get("deadline"), "age_h": i.get("age_h"), "severity": i.get("severity"), "state": i.get("state"),
                        "asked": i.get("asked_ict"), "level_why": i.get("level_why"), "answer_via": i.get("answer_via"),
                        "checked": (i.get("checked") or {}).get("text"), "decision_type": i.get("decision_type"),   # v250 R-DECISION-TYPE
                        "bottleneck": BN.for_item(i),   # Vincent 2026-11-07: every question cites the flowchart stage it holds up
                        **DC.fields(i, role)}   # owner {name, kind, ...} + context {working_on, led_here, answers, if_no_answer, ...}
            import bottleneck as BN
            import decision_context as DC   # R-DECISION-CONTEXT (Vincent 2026-11-08): who asked + the whole context, server-side
            items = p.get("items") or []
            return self._json({"person": person, "role": role, "built_ict": p.get("built_ict"),
                               "big": [box(i) for i in items if i.get("level") == "high"],
                               "small": [{"key": i.get("key"), "title": i.get("title"), "bot": i.get("bot"), "why": i.get("level_why"),
                                          **DC.fields(i, role)}   # R-DECISION-CONTEXT: who asked + context on small items too
                                         for i in items if i.get("level") != "high"],
                               "todos_on_planner": p.get("todos_on_planner") or 0,   # decisions-only-1111
                               "answered_today": len(p.get("answered_today") or []), "empty_text": p.get("empty_text")})
        if method == "GET" and u.path == "/api/decisions/v1/report":   # morning-report-v1
            # Vincent 2026-11-07: "add a Morning Reports card ... both for the CEO and COO" (top of HoleBot Decisions). Read-only.
            import morning_report as MR
            try:
                return self._json(MR.cached(person))
            except Exception as exc:  # noqa: BLE001  the page shows the error and keeps the decisions
                return self._json({"error": f"The morning report could not be built ({type(exc).__name__})."}, 500)
        if method == "POST" and u.path == "/api/decisions/v1/answer":
            ans = {k: body.get(k) for k in ("key", "text", "option") if body.get(k) not in (None, "")}
            self._decisions_person = person
            try:
                return self._inbox_answer(ans)
            finally:
                self._decisions_person = None
        return self._json({"error": "not found"}, 404)

    def _elle_guard(self, path):
        """lights3-1202 C-HB15 (decision A60): a request signed in as Elle (HoleAI's X-Holeai-Mkt-User, set by Caddy) never opens a
        money or positioning route; her work pages stay (core/elle_guard has the lists). Other callers are not checked here."""
        if not (self.headers.get("X-Holeai-Mkt-User") or "").strip():
            return None
        try:
            import elle_guard as _EG
            return _EG.blocked(self._ops_person(), path)
        except Exception:  # noqa: BLE001  a broken guard must not take the whole dashboard down; it is tested on every route
            return None

    def _ops_person(self):
        """Who is signed in (main workspace): ask HoleAI with the browser's own session cookie, like the bridge does."""
        if getattr(self, "_decisions_person", None):   # set only by _decisions_sync, after HoleBot checked the person's own login
            return self._decisions_person
        # Nov 7 (Vincent: "Why cant i tick task off in the Daily planner?"): the dashboard domain never carries the
        # holeai_session cookie. HoleAI's sign-in check names the person in X-Holeai-Mkt-User ("<tenant>.<userId>");
        # Caddy copies it from that check and strips any copy a browser sends, and this server only listens on 127.0.0.1.
        mkt_user = (self.headers.get("X-Holeai-Mkt-User") or "").strip()
        if mkt_user:
            try:
                people = json.loads(Path("/etc/dot-bridge/config.json").read_text(encoding="utf-8")).get("people") or {}
            except (OSError, ValueError):
                people = {}
            if people.get(mkt_user):
                return people[mkt_user]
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
        # Decisions page (Vincent 2026-11-07): a CEO / COO switch. Vincent and Elle may VIEW each other's decisions; answering stays
        # the signed-in person's own (_inbox_answer is unchanged), so the other person's view is marked read_only.
        want = str((q.get("role") or ["me"])[0] or "me").lower()
        view = want if want in ("ceo", "coo") else role
        r = IB.get(view)
        if r["payload"] is None:
            if r.get("error"):
                return self._json({"error": "Inbox could not be built: " + r["error"]}, 500)
            return self._json({"building": True, "role": view}, 202)
        if view != role:
            return self._v235_send(dict(r["payload"], read_only=True, viewer=who), r["etag"][:-1] + '-ro"')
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

    # ap1128 Task 0.2 (autopilot wiring plan 2026-11-28): the decision routes check who is asking with the same signed-in person
    # check as _inbox_answer (_ops_person). Their callers (listed Nov 28): the pages in the signed-in person's own browser
    # (hf-autopilot.js, hf-port-autopilot.js, hf-views.js, hf-next-steps.js, hf-test-popup.js, index.html). Bots never call them:
    # the connector runs the same core functions in-process (planning_candidate/tools.py); a Marketing API token or the
    # dashboard password alone names no person here, so it gets 403 on a decision. Elle = qualifying Tests only (war_decide).
    _AL_VINCENT = {"sign", "save_rules", "unsign", "answer", "costs", "mode", "slack", "slack_test"}
    _AL_EITHER = {"run", "lessons_reviewed"}
    _CAMP_DECIDE = {"create", "new_version", "start_production", "fail", "unfail", "activate"}
    _CAMP_VINCENT = {"start_production", "activate"}

    def _decider(self, elle_ok: bool):
        """(person, False) when the signed-in person may make this decision; else (person, True) after sending the 403."""
        who = self._ops_person()
        if who == "Vincent" or (who == "Elle" and elle_ok):
            return who, False
        if not who:
            self._json({"error": "Sign in as Vincent or Elle: this is a decision, and only a person's own click counts "
                                 "(a token or a bot cannot make it).", "code": "PERSON_REQUIRED"}, 403)
        else:
            self._json({"error": "This decision is Vincent's" + ("" if elle_ok else " (Elle decides Stage A Tests only)") + ".",
                        "code": "NOT_YOURS"}, 403)
        return who, True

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
            if it["answer_via"] == "stage_a":   # studio-1112-sa: Approve / Swap = the Tests board pick (pick:<profile_id>)
                import tests_board as TB
                if not (opt or {}).get("cluster"):
                    return self._json({"error": "Tap Approve or one of the swaps."}, 400)
                try:
                    res = TB.pick(it["model"], it["profile_id"], opt["cluster"], who)
                except (PermissionError, ValueError) as exc:
                    return self._json({"error": str(exc)}, 400)
                except Exception as exc:  # noqa: BLE001   (job_exclusions refusal and the like)
                    return self._json({"error": f"Not picked: {exc}"}, 400)
                self._v235_event("strategist", f"{who} picked {opt['cluster']} for the next Stage A: {it['title'][:80]}", key)
                return self._json({"ok": True, "key": key, "author": who, "to": "Autopilot", "pick": res.get("pick"),
                                   "switched_test": res.get("switched_test")})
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
                wake = self._answer_wake(who, "problem", key, "tomorrow", text, it)   # R-ANSWER-WAKES
                return self._json({"ok": True, "key": key, "author": who, "by": "owner (dashboard)", "at_ict": PB.ict_text(now), "at_utc": now,
                                   "to": it["bot"], "action": "tomorrow", "wake": wake})
            if it["answer_via"] == "problem":
                self._answer_item = it   # R-ANSWER-WAKES: the Inbox item (its re-check state) for the asking bot's wake
                try:
                    return self._ops_answer({"problem_id": key, "text": words})
                finally:
                    self._answer_item = None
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

    def _calls_forget(self):
        """calls-1125: an answer on the Board or on Bird's-eye clears the Today + Decide memos, so the next read of either
        shows it gone in both places (one decision = one record)."""
        for _m in ("today_view", "decide_view"):
            try:
                __import__(_m).forget()
            except Exception:  # noqa: BLE001  a memo that can't be cleared runs out in 60 s
                pass

    def _decide_post(self, body):
        """decide-1124 (Vincent Nov 24: a custom answer is not resolved at once; the bot answers on the same card; resolved only when
        he approves). op=discuss: the person's words go to the asking bot over the HUD relay (core/decide_thread), nothing is solved.
        op=approve: the bot's latest proposal becomes the person's own Inbox answer through the existing _inbox_answer path."""
        import inbox as IB
        import decide_thread as DT
        import decide_view as DECV
        who = self._ops_person()
        role = IB.PERSON.get(who)
        if not role:
            return self._json({"error": "Sign in as Vincent or Elle."}, 403)
        key, op = str(body.get("key") or ""), str(body.get("op") or "")
        if op == "cap":   # actions-1124: the cap card the render guard reads (higgsfield_step.render_cap counts "Remake" answers)
            if who != "Vincent":
                return self._json({"error": "The render limit is Vincent's call."}, 403)
            ec, choice = str(body.get("ec") or ""), str(body.get("choice") or "")
            if choice not in ("Remake once more", "Skip this source", "Park"):
                return self._json({"error": "Pick Remake once more, Skip this source or Park."}, 400)
            h = next((r for r in DECV.held_reels() if r["ec"] == ec), None)
            if not h:
                return self._json({"error": "That Reel is not held at the limit any more."}, 404)
            import problems as PB
            r = PB.log(title=f"Bottleneck: S5 Reel factory. {ec} has {h['paid']} paid renders (cap {h['cap']}): remake once more, skip the source, or park?",
                       owner="ceo", raised_by="Reel factory guard (R-RENDER-CAP)", kind="decision",
                       details=f"{ec} is at its paid-render limit ({h['paid']} of {h['cap']}). Answered on the Board's Decide card.",
                       asks_for=["Remake once more (one extra paid render)", "Skip this source (no more renders)", "Park (default)"],
                       recommendation="Park (default)", severity="normal", links={"ec_id": ec}, key=f"hfcap-{ec}-{h['paid']}",
                       actor="decide-1124 Board card")
            pid = (r.get("problem") or {}).get("id")
            out = self._ops_answer({"problem_id": pid, "text": choice})
            DECV.forget(who)
            return out
        if op == "problem":   # actions-1124: answer an open card of his (e.g. the goal loop's) in his own click or words
            pid, text = str(body.get("problem_id") or ""), str(body.get("text") or "").strip()
            if not any(x.get("id") == pid for x in DECV.loop_cards(who)):
                return self._json({"error": "That card is not open for you any more."}, 404)
            out = self._ops_answer({"problem_id": pid, "text": text})
            DECV.forget(who)
            return out
        it = next((x for x in IB.build(role)["items"] if x["key"] == key), None)
        if not it:
            return self._json({"error": "This is not in your Decide list any more (answered, moved, or not yours)."}, 404)
        if op == "discuss":
            import hud_relay as HR
            try:
                t = DT.discuss(who, key, str(it.get("title") or ""), str(it.get("bot") or ""),
                               [o.get("label") for o in it.get("options") or [] if isinstance(o, dict)], str(body.get("text") or ""),
                               lambda text, to: HR.send(text, to=to))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001  transport failure: nothing recorded as sent
                return self._json({"error": f"Could not reach the bot ({type(exc).__name__}); nothing was sent."}, 502)
            DECV.forget(who)
            return self._json({"ok": True, "key": key, "to": t.get("bot"), "waiting_on": "bot"})
        if op == "approve":
            v = DT.view(key)
            if not v or not v.get("proposal"):
                return self._json({"error": "There is no proposal from the bot to approve yet."}, 409)
            cap = {}
            real = self._json

            def _grab(obj, code=200):
                cap["d"], cap["c"] = obj, code
            self._json = _grab
            try:
                self._inbox_answer({"key": key, "text": "Approved your proposal: " + v["proposal"][:1800]})
            finally:
                self._json = real
            if cap.get("c", 200) < 300:
                DT.close(key)
                DECV.forget(who)
            return self._json(cap.get("d") or {"error": "no answer"}, cap.get("c", 500))
        return self._json({"error": "op is discuss or approve"}, 400)

    def _hud_answer(self, ans):
        """empire-hud-1117 Task 5b: run the /api/decisions/v1/answer path (_inbox_answer, person Vincent) in-process and hand
        back its (body, code) instead of writing it, so core/game_reply.py can record the result once."""
        cap = {}

        def _grab(obj, code=200):
            cap["d"], cap["c"] = obj, code
        self._json = _grab
        self._decisions_person = "Vincent"
        try:
            self._inbox_answer(ans)
        finally:
            del self._json
            self._decisions_person = None
        return cap.get("d") or {"error": "the decisions answer gave no reply"}, cap.get("c", 500)

    def _v235_event(self, bot, title, key):
        try:   # the asking / owning bot's live log line at once (same events file as the v230 answer path)
            import dash_v2 as D2
            import problems as PB
            with open(D2.EVENTS, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": PB._now(), "kind": "answer", "bot": str(bot or "").lower().split(" ")[0], "title": title, "item": key}) + "\n")
        except OSError:
            pass

    def _answer_wake(self, who, via, key, how, words, item=None):
        """R-ANSWER-WAKES (Vincent 2026-11-08: "Should we make the answer wake it?" -> yes; "if a bot have multiple questions ,
        make it wait until i decide all questions of it before sedning otherwise it waste tokens"): the asking bot gets ONE
        wake with the person's exact words once its last open question to that person is decided (core/answer_wake.py ->
        state/wake_oneoff.json, normal wake caps). Runs after the answer was saved; it never fails the answer."""
        try:
            import answer_wake as AW
            return AW.on_answer(person=who, via=via, key=key, how=how, words=words or "", item=item)
        except Exception as exc:  # noqa: BLE001
            return {"state": "error", "text": f"Answer saved; the bot wake was not queued ({type(exc).__name__})"}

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
        wake = self._answer_wake(who, "card", key, action, text, it)   # R-ANSWER-WAKES
        return self._json({"ok": True, "key": key, "author": who, "by": "owner (dashboard)", "at_ict": at_ict, "at_utc": at_utc, "to": it["bot"],
                           "action": action, "wake": wake})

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
        wake = self._answer_wake(who, "problem", pid, "answer", text, getattr(self, "_answer_item", None))   # R-ANSWER-WAKES
        return self._json({"ok": True, "problem_id": pid, "author": who, "by": by, "at_ict": a.get("at_ict"), "at_utc": a.get("at_utc"),
                           "to": p.get("raised_by"), "exception": n, "wake": wake})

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
        _eg = self._elle_guard(u.path)   # lights3-1202 C-HB15 (A60): Elle never opens money or positioning
        if _eg:
            return self._json({"error": _eg}, 403)
        if u.path == "/api/business-sync/wait":
            # instant HUD texts (Vincent 2026-11-17): long poll, Self's own HUD token only, 10 waiters max (core/game_wait.py)
            import game_reply as GR
            _ok = self._authed()
            _who = (self._ops_person() if (self.headers.get("X-Holeai-Mkt-User") or "").strip() else "Vincent") if _ok else None
            _d, _c = GR.http(u.path, None, authed=_ok, person=_who, answer_fn=None, hud_token=self.headers.get("X-Hud-Token", ""),
                             query=parse_qs(u.query))
            return self._json(_d, _c)
        if u.path.startswith("/api/decisions/v1/"):
            # 2026-11-07 Vincent: "the Decision inbox suppose to live on hole.bot server and is sync with hole.fm"
            return self._decisions_sync("GET", u, None)
        if u.path.startswith("/api/warmap/v2/bot/"):
            # 2026-11-07 Vincent (War Map idea bank + bets): bots drop ideas / read bets with the War Map bot token only
            import war_map_v2 as WM2
            _d, _c = WM2.bot_http("GET", u.path, None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
        if u.path.startswith("/api/backup/v1/"):
            # 2026-11-10 Vincent: Backup page on HoleBot /backup/ (status + Google Drive sign-in), Review token, owner only
            import backup_page as BKP
            _d, _c = BKP.http("GET", u.path, parse_qs(u.query), None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
        if u.path.startswith("/api/review/v1/"):
            # 2026-11-07 Vincent: COO Reels Review queue (TikTok style) lives on HoleBot /review/, synced here by its own token
            import review_queue as RQ
            _d, _c = RQ.http("GET", u.path, parse_qs(u.query), None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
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
        if u.path.startswith("/api/birdseye/v2/"):
            # ab-campaigns-1208: Custom A/B Campaigns (Vincent ONLY; 403 for Elle/anon)
            if u.path == "/api/birdseye/v2/ab-campaigns":
                if self._ops_person() != "Vincent":
                    return self._json({"ok": False, "error": "forbidden"}, 403)
                import ab_campaigns as ABC
                _inc_arch = str((q.get("include_archived") or ["1"])[0]).lower() not in ("0", "false", "no")
                return self._json(ABC.list_campaigns(include_archived=_inc_arch), 200)
            # telegram-funnel-1208: Telegram Funnel Tracker (Vincent ONLY; 403 for Elle/anon)
            if u.path == "/api/birdseye/v2/telegram-funnel":
                if self._ops_person() != "Vincent":
                    return self._json({"ok": False, "error": "forbidden"}, 403)
                import telegram_funnel as TGF
                try:
                    _days = int((q.get("days") or ["7"])[0])
                except (TypeError, ValueError):
                    _days = 7
                _refresh = str((q.get("refresh") or ["0"])[0]).lower() in ("1", "true", "yes")
                return self._json(TGF.get_funnel_summary(days=_days, refresh_health=_refresh), 200)
            # birdseye-cockpit-v2-1207: Bird's-Eye Cockpit v2 API (core/birdseye_cockpit.py; strict CEO vs COO auth)
            import birdseye_cockpit as BEC2
            if u.path == "/api/birdseye/v2/media":
                _mf, _mc, _me = BEC2.media_file(q, self._ops_person())
                return self._file(_mf) if _mf else self._json({"ok": False, "error": _me or "not found"}, _mc)
            _d, _c = BEC2.api_get(u.path, q, self._ops_person())
            return self._json(_d, _c)
        if u.path.startswith("/api/sourcing/v1/"):
            # Sourcing (PC Claude 2026-11-07; Vincent: "we put the handles in and it scrapes and embed every reels in a Sourcing
            # dashboard for us to watch ... and outlier score"): list / handles, logic in core/sourcing.py
            import sourcing as SO
            data, code = SO.api_get(u.path, q, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/bank/v1"):
            # upbank-1125 Phase 3: the cluster bank, its done notices (automatic moves, Owner answer 2), the battlefield and the upstream
            # numbers, read by the Board cards (Phase 6). Logic + person checks in core/cluster_bank.api_get (Elle: names + states only).
            import cluster_bank as CBANK
            if u.path.rstrip("/") == "/api/bank/v1":   # speed1127: 11 s CPU alone, 49-90 s in here; bank moves are weekly/hourly + a save drops it
                _vp = self._ops_person()
                _vf = _vc_read("bank", _vp, q)   # vb1128: the builder's fresh file first
                if _vf is not None:
                    return self._json(_vf)
                data, code = _view_swr("bank", _vp, q, 300, lambda: _view_build("bank", _vp, q), max_stale=1800)
                return self._json(data, code)
            data, code = CBANK.api_get(u.path, q, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/model-sheet/v1"):
            # upbank-1125 (Vincent Nov 25): the model sheet's data (Board, picture-first; page = Phase 6). core/model_sheet.py checks the
            # person (Elle: assets, clusters, profile snapshot; no positioning numbers); pictures only from state/own_profiles/
            import model_sheet as MSHEET
            if u.path == "/api/model-sheet/v1/img":
                if self._ops_person() not in ("Vincent", "Elle"):
                    return self._json({"error": "sign in"}, 403)
                f = MSHEET.img_file(q)
                return self._file(f) if f else self._json({"error": "not found"}, 404)
            if u.path.rstrip("/") == "/api/model-sheet/v1":   # speed1127: 12 s cold (Bird's-eye)
                _vp = self._ops_person()
                _vf = _vc_read("sheet", _vp, q)   # vb1128
                if _vf is not None:
                    return self._json(_vf)
                data, code = _view_swr("sheet", _vp, q, 60, lambda: _view_build("sheet", _vp, q), max_stale=600)
                return self._json(data, code)
            data, code = MSHEET.api_get(q, self._ops_person())
            return self._json(data, code)
        if u.path.rstrip("/") in _BE_PATHS:   # ap1129BEL: the Bird's-eye guides, read only; switch OFF = 404; Elle stripped server-side
            return self._json(*_be_get(u.path.rstrip("/"), q, self._ops_person()))
        if u.path.startswith("/api/model-after/v1"):
            # upbank-1125 Task 5.3: candidates to test for one half of a persona version (Vincent only; core/model_after.py)
            import model_after as MAFTER
            data, code = MAFTER.api_get(q, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/models/v1/"):
            # models-1111 (PC Claude 2026-11-10; Vincent: "support multiple Models and Positoning ... each model get accounts"): core/models_page.py
            import models_page as MODELSP
            if u.path == "/api/models/v1/pic":   # models-1111 part 10: her picture (phone-sized copy)
                f = MODELSP.pic_file(q)
                return self._file(f) if f else self._json({"error": "not found"}, 404)
            data, code = MODELSP.api_get(u.path, q, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/brand-store/v1"):
            # brand-store-v1 (PC Claude 2026-11-08; Vincent: "a proper brandcore/usr page that store our Oufits , Background / Locations and shit , US items"): core/brand_store.py
            import brand_store as BRANDST
            if u.path == "/api/brand-store/v1/image":
                f = BRANDST.image_file(q)
                return self._file(f) if f else self._json({"error": "not found"}, 404)
            data, code = BRANDST.api_get(u.path, q, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/money/v1/"):
            # money-views-v1 (PC Claude 2026-11-07; Nov 7 gap review: no screen for spend vs the R-SPEND caps or for fans):
            # read-only Spend + Fans views for #money (core/money_views.py), behind the dashboard login
            import money_views as MV
            data, code = MV.api_get(u.path, q)
            return self._json(data, code)
        if u.path == "/api/inbox":
            # v235 (Vincent 2026-10-29 09:06 + 09:07 ICT): the signed-in person's own Inbox (core/inbox.py), ETag 304
            return self._inbox_get(q)
        if u.path == "/api/producer-picks":
            # v235 (Vincent 2026-10-29 09:02 ICT): what the Producer picked, read-only (core/producer_picks.py), ETag 304
            return self._picks_get()
        if u.path == "/api/health/v1":   # health-1108
            # Vincent 2026-11-08: "move me and elles workout and deficits tracker ( health tracker) and sleep and shit to the daily
            # planner but hide it behind a Health Tracker button". The Daily Planner's Health Tracker (core/health_tracker.py): Self's
            # health readings + the planner's day record; ?person= follows the drawer's Vincent | Elle switch, default = the signed-in
            # person; can_edit only for their own log.
            import health_tracker as HT
            _who = self._ops_person()
            _hq = parse_qs(u.query)
            _p = (_hq.get("person") or [""])[0]
            try:
                _days = int((_hq.get("days") or ["30"])[0])
            except ValueError:
                _days = 30
            try:
                return self._json(HT.cached(_p if _p in HT.PEOPLE else _who, _who, _days))
            except Exception as exc:  # noqa: BLE001  the drawer says why
                return self._json({"error": f"The health log could not be built ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/report":   # morning-report-planner-v1
            # Vincent 2026-11-07: "oh the daily report suppose to go in daily planner not decision sorry". The Morning Report for the
            # Daily Planner (core/morning_report.py), straight from hole.fm behind the dashboard sign-in; ?person= follows the
            # Planner's Vincent | Elle switch, default = the signed-in person. Read-only.
            import morning_report as MR
            _who = self._ops_person()
            _p = (parse_qs(u.query).get("person") or [""])[0]
            _p = _p if _p in MR.PEOPLE else (_who if _who in MR.PEOPLE else "Vincent")
            try:
                return self._json({**MR.cached(_p), "viewer": _who, "viewing": _p, "can_answer": _who == _p})
            except Exception as exc:  # noqa: BLE001  the Planner still shows; the card says why
                return self._json({"error": f"The morning report could not be built ({type(exc).__name__})."}, 500)
        if u.path == "/api/qualflow/v1/status":   # Retired Dec 7 2026: Qualification merged into Stage A
            return self._json({"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"})
        if u.path == "/api/day/v1/tests":   # tests-report-v1
            # Vincent 2026-11-08 ~12:00 ICT: "in daily planner reports i need to see ongoing test , planned and results of the test if it
            # working". The Morning Report's Tests section (core/tests_report.py, 60 s cache): Ongoing / Planned / Results from the
            # Tests tab's own rows (this process's shared operating state, _os_state), the Test + Production timelines and the
            # auto-verdict log. Read-only; same for both people.
            import tests_report as TR
            import operating_state as OS
            try:
                return self._json(TR.cached(lambda: _os_state(OS)))
            except Exception as exc:  # noqa: BLE001  the card says why and offers Try again
                return self._json({"error": f"The Tests could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/warroom/propose":   # war-room v6 (Nov 15): the proposed declaration for a test (read only)
            import test_variables as TV
            try:
                return self._json(TV.propose((parse_qs(u.query).get("test_id") or [""])[0]))
            except ValueError as exc:
                return self._json({"error": str(exc)[:300]}, 400)
            except Exception as exc:  # noqa: BLE001  review fix: a broken episode_cards.json answers JSON, never a bare 500
                return self._json({"error": f"The proposal could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/empire-map":   # game-map-1117: the HUD's Empire map for the War Room, read-only
            try:
                import game_events as _GE
                from datetime import datetime as _dt, timezone as _tz, timedelta as _td
                _m = _GE._stored_map() or {"districts": [], "properties": []}
                try:
                    _mt = _dt.fromtimestamp(_GE.MAP.stat().st_mtime, _tz(_td(hours=7))).strftime("%b %-d %H:%M ICT")
                except OSError:
                    _mt = ""
                return self._json({"map": _m, "objective": _GE._objective_cached(), "read_ict": _mt})
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"The map could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/steer":   # steer-1116: the cockpit (wheel, changeover progress, throttle, gauge), read-only
            import steer as STR
            try:
                return self._json({**STR.view(model=(parse_qs(u.query).get("model") or [None])[0]), "you": self._ops_person() or ""})   # steer-models-1117
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"The cockpit could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/warroom":   # war-room-1113: the Daily Planner's RTS War Room (core/war_room.py, read-only, 60 s)
            import push as PU
            import war_room as WR
            _who = self._ops_person()
            _p = (parse_qs(u.query).get("person") or [""])[0]
            _p = _p if _p in PU.PEOPLE else (_who if _who in PU.PEOPLE else "Vincent")
            try:
                return self._json(WR.cached(_p, _who, lambda p, v: WR.push_peek(PU, p, v)))   # reuse the Push bar's list, never rebuild it here
            except Exception as exc:  # noqa: BLE001  the Planner still shows; the War Room says why
                return self._json({"error": f"The War Room could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1/push":   # push-1108 (R-PUSH)
            # Vincent 2026-11-08 ~15:35 ICT: "lets add a push button to the morning report that wakes agent up to solves anything that
            # is behind". What is behind on this report, its owner, the push kind, each push's live status and yesterday's pushes
            # (core/push.py, 20 s cache). ?person= follows the Planner's switch; who may push = the signed-in person (Elle: her
            # agents' items only, the rest is not even listed for her).
            import push as PU
            _who = self._ops_person()
            _p = (parse_qs(u.query).get("person") or [""])[0]
            _p = _p if _p in PU.PEOPLE else (_who if _who in PU.PEOPLE else "Vincent")
            try:
                return self._json(PU.cached_view(_p, _who, tests_fn=_push_tests))
            except Exception as exc:  # noqa: BLE001  the report still shows; the Push bar stays away
                return self._json({"error": f"Push could not be read ({type(exc).__name__})."}, 500)
        if u.path == "/api/day/v1":
            # Day planner (Vincent 2026-11-06: "we need a loop where it plan on my calendar"): today's blocks for Vincent / Elle,
            # their check-in, and the Add sources box (core/day_planner.py, core/source_add.py); read-only
            import day_planner as DP
            import source_add as SA
            who = self._ops_person()
            try:   # 2026-11-07 COO Reels Review queue: waiting count for Elle's am-qc step (core/review_queue.py)
                import review_queue as RQ
                _rq = {"waiting": RQ.count(), "page": RQ.PAGE}
            except Exception:  # noqa: BLE001
                _rq = None
            return self._json({**DP.for_person(who), "sources": SA.view(who), "review": _rq})
        if u.path == "/api/warmap/v2/today":
            # The Daily Planner's "Today's MITs": the person's own Self priorities for today (one list with Self and the War Map)
            import war_map_v2 as WM2
            _p = (parse_qs(u.query).get("person") or [""])[0]
            return self._json(WM2.today_list(_p, self._ops_person()))
        if u.path == "/api/bots/v1/day":   # bot-day-v1
            # Vincent 2026-11-07: "We need to add the feature where i can see the bot works and task on the calendar as part of the
            # report". One day of people + bot lanes: the Calendar read model + bridge jobs + posts (core/bot_day.py). Read-only.
            import bot_day as BD
            from datetime import date as _date
            try:
                _d = (parse_qs(u.query).get("date") or [""])[0]
                return self._json(BD.cached(_date.fromisoformat(_d) if _d else None, self._ops_person()))
            except ValueError:
                return self._json({"error": "date must be YYYY-MM-DD"}, 400)
        if u.path.startswith("/api/calendar/v1"):
            # Calendar (PC Claude 2026-11-07; Vincent 2026-11-07: "use the Weekday source code to build our own", "We can see which bots are schedules when and they have their own block"): people + bot lanes + War Map markers,
            # own events + Google (core/calendar_board.py). The person comes from the sign-in only (_ops_person).
            import calendar_board as CB
            _cp = self._ops_person()
            if u.path.rstrip("/") == "/api/calendar/v1":   # vb1128: the HUD's day view (start=end=today ICT) from the builder's file first
                _vf = _vc_read("calendar", _cp, parse_qs(u.query))
                if _vf is not None:
                    return self._json(_vf)
            _k, _v, _c = CB.http("GET", u.path, parse_qs(u.query), None, _cp)
            if _k == "redirect":
                self.send_response(302)
                self.send_header("Location", _v)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self._json(_v, _c)
        if u.path in ("/api/warmap/v1/bets", "/api/warmap/v2/bets"):
            # War Map monthly bets for the Morning Report / Daily Planner: name, week x of N, on track / at risk / kill check
            import war_map_v2 as WM2
            return self._json({"bets": WM2.active_bets(), "review": WM2.review_info(WM2._today()), "max_per_month": WM2.MAX_BETS})
        if u.path == "/api/warmap/v2":
            # War Map v2 (PC Claude 2026-11-07; Vincent: "did u look at self os war map and the war map excel at all"): the port of
            # his Self OS War Map + paper War Map (core/war_map_v2.py, state/war_map_v2.json); can_edit only for the signed-in Vincent
            import war_map_v2 as WM2
            return self._json(WM2.view(self._ops_person()))
        if u.path == "/api/warmap/v1/weekboard":   # weekboard-1114: this week's targets, live KPIs, tasks (core/week_targets.py)
            import week_targets as WT
            return self._json(WT.view(self._ops_person()))
        if u.path == "/api/warmap/v1":
            # War Map (PC Claude 2026-11-07; Vincent: "I srill want a dedicated war map", "weekly we plan the war maps with COS"):
            # quarter goals (NET path + body), this week's top 3 + one fix, the month of won days (core/war_map.py)
            import war_map as WM
            return self._json(WM.view(self._ops_person()))
        if u.path == "/api/myweek/v1":
            # Week board (Vincent 2026-11-07: "we need a week board for both ceo and coo as well, showing meetings and any due
            # meeting"): each seat's week, meetings, job and today's study (core/week_board.py, read-only, cached 60 s)
            import week_board as WB
            return self._json(WB.view())
        if u.path == "/api/week/v1":
            # Week dashboard (Vincent 2026-11-06 "Build it"): input scorecard with owners, outputs, service levels, issues,
            # one fix, meeting modes, capacity (core/week_scorecard.py, read-only here)
            import week_scorecard as WS
            return self._json(WS.view(self._ops_person()))
        if u.path == "/api/how/v1":
            # How we work (Vincent 2026-11-06: "a place for me and elle to study"): systems, flowcharts, rules, playbooks, weekly digest
            import how_we_work as HW
            return self._json(HW.for_person(self._ops_person()))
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
                try:
                    import carousel_flow as CF   # Vincent 2026-11-08 "1 post decides": the flow judges a one-post Test, the pinned scorer wants 9
                    if CF.kind_of(c) in ("stage_a", "usr_repair"):
                        _d = CF.decide(c)
                        v = {**v, "gate_status": _d["code"], "next_action": _d["next"], "reason": _d["why"], "next_package": None, "missing": _d.get("missing") or []}
                except Exception:  # noqa: BLE001  the tab still shows the scorer's word
                    pass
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
        if u.path == "/api/carousel-qualification":   # Retired Dec 7 2026
            return self._json({"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)", "posts": [], "accounts": []})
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
            for group in swr("bd-market:", 120, _market_data, 6 * 3600).get("formats", []):   # pos-nav-1112 / market-proc-1112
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
                return self._json(TS.self_gate({**bv, "tasks": TS.filter_tasks(bv.get("tasks"))}))   # R-ONE-SCHEDULER (Vincent 2026-11-07)
            except Exception as exc:
                return self._json({"error": "The business view could not be built: " + str(exc)[:200]}, 502)
        if u.path == "/api/business-sync":
            # One task list (owner 2026-10-21): Self polls this cheap stamp + Weekly work + people's automatic tasks.
            from dashboard import task_sync as TS
            try:
                body = TS.view()
            except Exception as exc:
                return self._json({"error": "The task sync could not be built: " + str(exc)[:200]}, 502)
            try:   # empire-hud-1117: + `game` (last 48 h of HUD events, the objective, read_at) for Self; core/game_events.py
                import game_events as _GE
                body = _GE.with_game(body)
            except Exception:  # noqa: BLE001  the HUD game never breaks the task sync
                pass
            return self._json(body)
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
        if u.path == "/api/goals-banner":
            # Goals banner (2026-11-04): read-only view from core/goals_banner.py; ?fresh=1 rebuilds now.
            import goals_banner as GB
            try:
                return self._json(GB.cached(fresh=q.get("fresh", ["0"])[0] == "1"))
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                return self._json({"error": str(exc)[:300]}, 500)
        if u.path == "/api/goals-board":
            # OKR + KPI board (brief 2026-11-05): 13 weeks x OUTPUT/FUNNEL/PIPELINE/MONEY from core/goals_board.py; writes go
            # through POST /api/goals-banner (the same guarded goal tools).
            import goals_board as GK
            try:
                return self._json(GK.cached(fresh=q.get("fresh", ["0"])[0] == "1"))
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                return self._json({"error": str(exc)[:300]}, 500)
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
                              else swr("control", 20, control_center.build))   # [PC Claude 2026-11-07] shared 20 s
        if u.path == "/api/production-factory":
            import control_center
            profile_id = q.get("profile_id", [""])[0]
            account = next((row for row in swr("control", 20, control_center.build).get("accounts", [])
                            if str(row.get("id")) == str(profile_id)), None)
            return self._json({"factory": (account or {}).get("factory")}, 200 if account else 404)
        if u.path == "/api/board":
            return self._json(board())
        if u.path == "/api/pipeline/v1":   # pipe-1121: the pipeline card (core/pipeline_view.py, read-only); own causes marked per person
            import pipeline_view as PV
            _vp = self._ops_person()   # speed1127: the Pipeline card + the move part read it at once
            data, code = _view_swr("pipeline", _vp, q, 30, lambda: PV.api_get(_vp, model=(q.get("model") or [None])[0]), max_stale=300)   # pipe-1121c
            return self._json(data, code)
        if u.path == "/api/plain/v1":   # hud-plain-1125: names + plain-word rules for the HUD's own task titles (read-only)
            import plain_names as PNM
            data, code = PNM.api_get(self._ops_person())
            return self._json(data, code)
        if u.path == "/api/coo/v1":   # coohud-1122 Task 5: Elle's COO HUD (core/coo_hud.py, records only, 60 s memo); Vincent may open it
            import coo_hud as COOH
            data, code = COOH.api_get(self._ops_person())
            return self._json(__import__('plain_names').plain_tree(data, __import__('plain_names').names()) if code == 200 else data, code)   # tomorrow-1124: no codes in what people read
        if u.path == "/api/coo/v1/review":   # coohud-1122 Task 13: Review tab items from the warm snapshots (core/review_cache.py)
            import review_cache as RCACHE
            data, code = RCACHE.api_get(self._ops_person(), q)
            return self._json(__import__('plain_names').plain_tree(data, __import__('plain_names').names()) if code == 200 else data, code)   # tomorrow-1124
        if u.path == "/api/coo/v1/board":   # coo-board-1122 (mockup coo-board-v4): Elle's COO Board (core/coo_hud.board_get, records only)
            import coo_hud as COOH
            data, code = COOH.board_get(self._ops_person())
            return self._json(__import__('plain_names').plain_tree(data, __import__('plain_names').names()) if code == 200 else data, code)   # tomorrow-1124
        if u.path == "/api/coo/v1/music":   # coohud-1122 Task 18: the music list (core/music_list.py)
            import music_list as MUSL
            _c, _d = MUSL.api_get(self._ops_person())
            return self._json(_d, _c)
        if u.path == "/api/account-demand/v1":   # coohud-1122 Task 3: account demand snapshot (core/account_demand.py)
            import account_demand as ADM
            return self._json(*ADM.api_get(self._ops_person()))
        if u.path in ("/api/model-maker/v1", "/api/model-maker/v1/img"):   # ap1129MM: model maker (core/model_maker.py); switch state/model_maker.on, OFF = 404; Vincent only
            import model_maker as MMK
            if u.path == "/api/model-maker/v1/img":
                _mf = MMK.img_file(q, self._ops_person())
                return self._file(_mf) if _mf else self._json({"error": "not found"}, 404)
            _d, _c = MMK.api_get(self._ops_person(), q)
            return self._json(_d, _c)
        if u.path == "/api/model-start/v1":   # start-model-1122: Start a model, step 2 rows + can_start (Vincent only) (core/model_start.py)
            import model_start as MST
            _d, _c = MST.api_get(self._ops_person(), start_from=(q.get("from") or [None])[0])
            return self._json(_d, _c)
        if u.path == "/api/dayshape/v1":   # daycaps-1122: capped day plan per person (core/day_shape.py)
            import day_shape as DSH
            _d, _c = DSH.api("GET", q, self._ops_person())
            return self._json(_d, _c)
        if u.path == "/api/chain/v1":   # chain-1121: the bird's-eye (core/chain_view.py, read-only); each person gets their own
            _vp = self._ops_person()   # speed1127: 3 Board parts read it at once
            _vf = _vc_read("chain", _vp, q)   # vb1128; the build itself is _view_build("chain") (moved there unchanged)
            if _vf is not None:
                return self._json(_vf)
            data, code = _view_swr("chain", _vp, q, 30, lambda: _view_build("chain", _vp, q), max_stale=300)
            return self._json(data, code)
        if u.path == "/api/settings/v1/caps":   # caps-1122: HUD Settings · caps (core/caps_settings.py), Vincent only
            import caps_settings as CAPS
            data, code = CAPS.api_get(self._ops_person())
            return self._json(data, code)
        if u.path in ("/api/stagea/v1", "/api/stagea/v1/sources"):   # stagea-1120: the Stage A decide page (core/stagea_page.py, read-only)
            import stagea_page as SP
            data, code = SP.api_get(u.path, q, self._ops_person())
            return self._json(data, code)
        if u.path == "/api/weekclock/v1":   # clock-1121: the week on the clock (War Map -> Clock), the signed-in person's own
            import week_clock as WKC
            data, code = WKC.api("GET", u.path, parse_qs(u.query), None, self._ops_person())
            return self._json(data, code)
        if u.path == "/api/chatloop/v1":   # chatloop-1122: the chat loop card (core/chat_loop_view.py, read-only, 300 s memo)
            import chat_loop_view as CLV
            data, code = CLV.api_get(self._ops_person())
            return self._json(data, code)
        if u.path in ("/warmap", "/warmap/"):
            self.send_response(302)
            self.send_header("Location", "/assets/hole/warmap.html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if u.path == "/api/daily-top5":
            import daily_top5 as DT5
            _who = self._ops_person()
            if not _who:
                return self._json({"error": "Sign in to hole.fm required."}, 401)
            try:
                _days_q = (parse_qs(u.query).get("days") or [""])[0].strip()
                if _days_q:
                    _dlist = [x.strip() for x in _days_q.split(",") if x.strip()][:7]
                    _out = {DT5.parse_day(x): DT5.get_day(_who, x) for x in _dlist}
                    return self._json({"person": _who, "days": _out, "today": DT5.today_str(), "tomorrow": DT5.tomorrow_str()})
                _day_q = (parse_qs(u.query).get("day") or ["today"])[0]
                return self._json(DT5.get_day(_who, _day_q))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/month-warmap":
            import daily_top5 as DT5
            _who = self._ops_person()
            if not _who:
                return self._json({"error": "Sign in to hole.fm required."}, 401)
            try:
                _m = (parse_qs(u.query).get("month") or [""])[0]
                return self._json(DT5.get_month(_who, _m or None))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/warmap-week/v1":   # warmap-week-1122: War Map week panel (core/warmap_week.py, files only)
            import warmap_week as WWK
            _vp = self._ops_person()   # speed1127: 3 Board parts read it at once; a week save (POST) drops the saver's copy
            data, code = _view_swr("warmap", _vp, None, 30, lambda: WWK.view(_vp), max_stale=300)
            return self._json(data, code)
        if u.path == "/api/pmf/v1":   # pmf-1121: the PMF ladder per model (core/pmf_ladder.py, read-only, files only)
            import pmf_ladder as PMF
            _vp = self._ops_person()   # speed1127
            data, code = _view_swr("pmf", _vp, None, 30, lambda: PMF.api_get(_vp), max_stale=300)
            return self._json(data, code)
        if u.path == "/api/tests-flight/v1":   # tests-flight-1121: Z-Z Tests tab (core/tests_flight.py, read-only, two state files)
            import tests_flight as TFL
            data, code = TFL.api_get(self._ops_person())
            return self._json(data, code)
        if u.path == "/api/market":
            import board_data
            w = q.get("window", [None])[0]
            wd = int(w) if w and str(w).isdigit() else None   # pos-nav-1112: shared cache per window
            return self._json(swr(f"bd-market:{wd or ''}", 900, lambda: board_data.market(window_days=wd), 6 * 3600))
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
            def _wp_build():
                _wp = _work_planning_request("GET", query=q)
                try:
                    from dashboard import task_todo as _TT
                    _wp = (_TT.annotate(_wp[0]),) + tuple(_wp[1:]) if isinstance(_wp, tuple) else _TT.annotate(_wp)
                except Exception:
                    pass
                return _wp
            # [PC Claude 2026-11-07, wp-cache-v1] the unfiltered list (every page load, 7-18 s to build) is shared for 60 s and
            # rebuilt at once when the planner or campaigns file changes, the day changes, or the page saves (POST)
            _wp = (_stamped("work-planning", _wp_stamp(), 60, _wp_build,
                            keep=lambda v: not isinstance(v, tuple) or (len(v) > 1 and v[1] == 200)) if not q else _wp_build())
            return self._json(*_wp) if isinstance(_wp, tuple) else self._json(_wp)
        if u.path == "/api/production-runway":
            # owner 2026-10-21: days of finished Reels ready vs what the accounts and open tests need
            from dashboard import prod_runway as PR
            return self._json(PR.view())
        if u.path == "/api/system-tracker":
            # System Tracker (brief 2026-11-05, COS for Vincent; built by PC Claude): live output checks, read only,
            # snapshot of reels-system-tracker.timer (core/system_tracker.py, every 5 min, zero model calls)
            import system_tracker as ST
            try:
                return self._json(ST.snapshot())
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/system-map":
            # v227 (task_v227, Vincent 2026-10-28 23:04 ICT): the System map, read only (snapshot of reels-system-map.timer)
            import system_map as SM
            try:
                return self._json(SM.snapshot())
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        if u.path == "/api/qual-bank":   # Retired Dec 7 2026: Qualification merged into Stage A
            return self._json({"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"})
        if u.path == "/api/market/v1/plans":   # plans-1112: saved battle-map dots (read)
            import market_supply as MSU
            return self._json(MSU.plans_load())
        if u.path == "/api/market/v1/cockpit":   # cockpit-1112: the 5 panels (file from reels-market-cache) + panel 4 from the cached Tests report
            import json as _json
            import market_supply as MSU
            try:
                ck = _json.loads((ROOT / "state" / "market_cockpit.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return self._json({"error": "The cockpit is still being built (every 15 minutes). Open it again in a minute."}, 503)
            try:
                import operating_state as OS
                import tests_report as TR
                rep = TR.cached(lambda: _os_state(OS))
                rows = (rep.get("ongoing") or []) + (rep.get("results") or [])
                ck["said_vs_got"] = MSU.said_vs_got(rows, ck)
            except Exception as exc:  # noqa: BLE001
                ck["said_vs_got_error"] = f"The Tests could not be read ({type(exc).__name__})."
            return self._json(ck)
        if u.path == "/api/market/v1/supply":   # supply-1112: supply and demand by desire, persona, face and body (read only)
            import market_supply as MSU
            try:
                return self._json(MSU.view())
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"supply view failed ({type(exc).__name__})"}, 500)
        if u.path in ("/api/market/v1/poscards", "/api/market/v1/poscard", "/api/market/v1/drill", "/api/market/v1/codebook"):
            # poscards-1122 Task 7/11: the map from checked cards, one card, the drill-down, the codebook (read only, built file)
            import market_poscards as MPC
            try:
                return self._json(*MPC.api_get(u.path, q))
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"positioning map failed ({type(exc).__name__})"}, 500)
        if u.path == "/api/market/v1/digest":   # poscards-1122 Task 8/11: this week's codebook changes (Undo is Vincent's only)
            import positioning_values as PV
            try:
                d = PV.api_digest()
                d["can_undo"] = self._ops_person() == "Vincent"
                return self._json(d)
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"digest failed ({type(exc).__name__})"}, 500)
        if u.path == "/api/story-inputs/v1":   # R-STORY-SOURCING (Task 17): Story inputs queue, signed-in Vincent or Elle only
            import story_inspo as SI
            _b = {k: (v[0] if isinstance(v, list) and v else v) for k, v in q.items()}
            _c, _d = SI.api("GET", self._ops_person(), _b)
            return self._json(_d, _c)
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
        if u.path == "/api/food/v1":   # food-1123: the Food calendar (core/food_plan.py): stock + the week planned from it
            import food_plan as FPL
            return self._json(*FPL.api_get(self._ops_person(), q))
        if u.path == "/api/pop/v1":   # popup-1124: one read-only view per object for the Board's popups (core/pop_views.py)
            import pop_views as POPV
            return self._json(*POPV.api_get(self._ops_person(), q))
        if u.path == "/api/day/v1/plan":   # plan-1124: the Next box's pick list (core/test_plan.py, read-only)
            import test_plan as TPL
            return self._json(*TPL.api_get(q, self._ops_person()))
        if u.path == "/api/today/v1":   # today-1124: the Board's "Today, in order" steps (core/today_view.py)
            _vp = self._ops_person()   # speed1127: served at once from the last build while one rebuild runs behind it
            _vf = _vc_read("today", _vp, None)   # vb1128
            if _vf is not None:
                return self._json(_vf)
            return self._json(*_view_swr("today", _vp, None, 60, lambda: _view_build("today", _vp, None), max_stale=600))
        if u.path == "/api/decide/v1":   # decide-1124: the Board's picture-first Decide now (core/decide_view.py, read-only)
            _vp = self._ops_person()   # speed1127; an answer (POST) drops the person's copy, so it is gone at once
            _vf = _vc_read("decide", _vp, None)   # vb1128; the build is _view_build("decide") (moved there unchanged)
            if _vf is not None:
                return self._json(_vf)
            return self._json(*_view_swr("decide", _vp, None, 60, lambda: _view_build("decide", _vp, None), max_stale=600))
        if u.path == "/api/profile-setup/v1":   # profsetup-1123: Elle's "Set up her profile" card (core/profile_setup.py)
            import profile_setup as PSET
            return self._json(*PSET.api_get(self._ops_person(), q))
        if u.path == "/api/content/v1":   # content-1123: the Content calendar week (core/content_calendar.py, read-only)
            import content_calendar as CCAL
            return self._json(*CCAL.api_get(self._ops_person(), q))
        if u.path == "/api/content/v1/thumb":   # content-1123: a post's picture (160 px, made once, kept)
            import content_calendar as CCAL
            if self._ops_person() not in CCAL.PEOPLE:
                return self._json({"error": "sign in"}, 401)
            f = CCAL.thumb_path((q.get("id") or [""])[0])
            if not f:
                return self._json({"error": "no picture"}, 404)
            return self._file(f)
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
        _eg = self._elle_guard(u.path)   # lights3-1202 C-HB15 (A60): Elle never opens money or positioning
        if _eg:
            return self._json({"error": _eg}, 403)
        if u.path == "/api/stacked/webhook":
            # empire-hud-1117 Task 6: Stacked's signed (Svix) webhook, no login: the signature is the check (core/stacked_webhook.py);
            # Caddy @stackedWebhook lets only this path + POST skip the HoleAI sign-in. Answers fast; the sale is written after.
            import stacked_webhook as SW
            try:
                n = int(self.headers.get("Content-Length", 0) or 0)
            except ValueError:
                n = -1
            if n < 0 or n > SW.MAX_BODY:
                return self._json({"ok": False, "error": "bad or too large body"}, 413)
            _d, _c = SW.handle(self.rfile.read(n) if n else b"", self.headers)
            return self._json(_d, _c)
        if u.path.startswith("/api/decisions/v1/"):
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _b = json.loads(self.rfile.read(min(n, 64 * 1024)) or b"{}") if n else {}
            except ValueError:
                _b = None
            return self._decisions_sync("POST", u, _b if isinstance(_b, dict) else None)
        if u.path.startswith("/api/warmap/v2/bot/"):
            # 2026-11-07 Vincent (War Map idea bank + bets): a bot drops an idea / checks in on a bet, War Map bot token only
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _b = json.loads(self.rfile.read(min(n, 32 * 1024)) or b"{}") if n else {}
            except ValueError:
                _b = None
            import war_map_v2 as WM2
            _d, _c = WM2.bot_http("POST", u.path, _b if isinstance(_b, dict) else None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
        if u.path.startswith("/api/backup/v1/"):
            # 2026-11-10 Vincent: Backup page actions (connect Google Drive, upload now), Review token, owner only (core/backup_page.py)
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _b = json.loads(self.rfile.read(min(n, 16 * 1024)) or b"{}") if n else {}
            except ValueError:
                _b = None
            import backup_page as BKP
            _d, _c = BKP.http("POST", u.path, None, _b if isinstance(_b, dict) else None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
        if u.path.startswith("/api/review/v1/"):
            # 2026-11-07 Vincent: COO Reels Review queue (approve / send back), HoleBot's token only (core/review_queue.py)
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _b = json.loads(self.rfile.read(min(n, 64 * 1024)) or b"{}") if n else {}
            except ValueError:
                _b = None
            import review_queue as RQ
            _d, _c = RQ.http("POST", u.path, {}, _b if isinstance(_b, dict) else None, self.headers.get("Authorization", ""))
            return self._json(_d, _c)
        if u.path == "/api/dash/v1/ingest/pixel-reader":
            # owner 2026-10-26: the PC's redacted Pixel reader summary; its own token, nothing else accepted here
            import dash_live as DL
            n = int(self.headers.get("Content-Length", 0) or 0)
            data, code = DL.ingest(self.headers.get("X-Ingest-Token", ""), self.rfile.read(min(n, 300 * 1024)) if n else b"")
            return self._json(data, code)
        if u.path == "/api/dash/v1/ingest/phone-metrics":
            # ap1128 Task 1.3: the PC phone reader per-Reel profile visits, bio taps, US share (core/phone_metrics.py);
            # same X-Ingest-Token check as /ingest/pixel-reader above
            import phone_metrics as PMX
            n = int(self.headers.get("Content-Length", 0) or 0)
            data, code = PMX.ingest(self.headers.get("X-Ingest-Token", ""), self.rfile.read(min(n, 300 * 1024)) if n else b"")
            return self._json(data, code)
        if u.path in ("/api/business-sync/reply", "/api/business-sync/seen"):
            # empire-hud-1117 Task 5b (Vincent 2026-11-17: "if a bot texts me I can reply to it from the notification"): Self's HUD
            # answers a bot text / marks texts seen with the SAME login as GET /api/business-sync (self._authed(), behind HoleAI's
            # Marketing-token check). Decisions go through _inbox_answer as Vincent, once per mutationId (core/game_reply.py).
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _b = json.loads(self.rfile.read(min(n, 16 * 1024)) or b"{}") if n else {}
            except ValueError:
                _b = None
            import game_reply as GR
            _ok = self._authed()
            _who = (self._ops_person() if (self.headers.get("X-Holeai-Mkt-User") or "").strip() else "Vincent") if _ok else None
            # gap A (2026-11-17): plus X-Hud-Token = Self's own HUD token (any other Marketing token holder gets 403)
            _d, _c = GR.http(u.path, _b if isinstance(_b, dict) else None, authed=_ok, person=_who, answer_fn=self._hud_answer,
                             hud_token=self.headers.get("X-Hud-Token", ""))
            return self._json(_d, _c)
        if u.path == "/api/business-sync/notify":
            # gap B (Vincent 2026-11-17 "the notifications need to be instant"): the HoleBot wake-bridge pokes this right after the
            # COS writes to the hud inbox (Caddy @hudNotify skips the HoleAI sign-in); Bearer = the hud relay key. Empty body.
            import hud_relay as HR
            if not HR.key_ok(self.headers.get("Authorization", "")):
                return self._json({"error": "unauthorized"}, 401)
            import game_wait as GW
            _d, _c = GW.notify()
            return self._json(_d, _c)
        if u.path == "/api/telegram-funnel/webhook":
            # telegram-funnel-1208: Telegram Bot API webhook (secret-token verified; 403 when unset or mismatched)
            import telegram_funnel as TGF
            if not TGF.verify_webhook_secret(self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")):
                return self._json({"ok": False, "error": "forbidden"}, 403)
            _wn = int(self.headers.get("Content-Length", 0) or 0)
            try:
                _wb = json.loads(self.rfile.read(min(_wn, 256 * 1024)) or b"{}") if _wn else {}
            except ValueError:
                return self._json({"ok": False, "error": "invalid json"}, 400)
            return self._json(TGF.ingest_telegram_update(_wb if isinstance(_wb, dict) else {}), 200)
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
        if u.path.startswith("/api/birdseye/v2/") and length > 15 * 1024 * 1024:
            return self._json({"ok": False, "error": "request exceeds 15 MB"}, 413)
        if u.path == "/api/whiteboard/board":
            print(f"WHITEBOARD_SAVE begin request_bytes={length}", flush=True)
        if u.path.startswith("/api/whiteboard/") and length > 17 * 1024 * 1024:
            return self._json({"error": "request exceeds the whiteboard save limit"}, 413)
        try:
            body = json.loads(self.rfile.read(length) or "{}")
        except Exception:
            body = {}
        if u.path.startswith("/api/birdseye/v2/"):
            # ab-campaigns-1208: Custom A/B Campaigns mutations (Vincent ONLY; 403 for Elle/anon)
            if u.path == "/api/birdseye/v2/ab-campaigns/save":
                if self._ops_person() != "Vincent":
                    return self._json({"ok": False, "error": "forbidden"}, 403)
                import ab_campaigns as ABC
                try:
                    return self._json(ABC.mutate_campaign(body if isinstance(body, dict) else {}), 200)
                except ValueError as _exc:
                    return self._json({"ok": False, "error": str(_exc)}, 400)
            # telegram-funnel-1208: Telegram Funnel sync & event endpoints (Vincent ONLY; 403 for Elle/anon)
            if u.path == "/api/birdseye/v2/telegram-funnel/sync":
                if self._ops_person() != "Vincent":
                    return self._json({"ok": False, "error": "forbidden"}, 403)
                import telegram_funnel as TGF
                _rh = True if not isinstance(body, dict) else bool(body.get("refresh_health", True))
                return self._json(TGF.sync_telegram_updates(refresh_health=_rh), 200)
            if u.path == "/api/birdseye/v2/telegram-funnel/event":
                if self._ops_person() != "Vincent":
                    return self._json({"ok": False, "error": "forbidden"}, 403)
                import telegram_funnel as TGF
                try:
                    return self._json(TGF.record_event(body if isinstance(body, dict) else {}), 200)
                except ValueError as _exc:
                    return self._json({"ok": False, "error": str(_exc)}, 400)
            # birdseye-cockpit-v2-1207: Bird's-Eye Cockpit v2 writes (core/birdseye_cockpit.py; strict CEO vs COO auth)
            import birdseye_cockpit as BEC2
            _d, _c = BEC2.api_post(u.path, body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(_d, _c)
        if u.path.startswith("/api/calendar/v1/"):
            # Calendar writes (PC Claude 2026-11-07): own events (owner only), the Google key (Vincent only, the secret is never
            # sent back or logged), Google disconnect. core/calendar_board.py checks the signed-in person.
            import calendar_board as CB
            _k, _v, _c = CB.http("POST", u.path, None, body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(_v, _c)
        if u.path.startswith("/api/sourcing/v1/"):
            # Sourcing: add / remove creators (Vincent only), Refresh now (1 per creator per hour), Send to Analyst / cluster
            # (cluster_intelligence.add_reel = marketing_cluster_reel_add without scores); signed-in person via _ops_person()
            import sourcing as SO
            data, code = SO.api_post(u.path, body if isinstance(body, dict) else {}, self._ops_person())
            try:   # models-1111 part 6: a creator added while a model is selected belongs to that model
                import model_scope as _MSC
                if code == 200:
                    _MSC.after_post(self.path, body if isinstance(body, dict) else {}, data, self._ops_person())
            except Exception:  # noqa: BLE001
                pass
            return self._json(data, code)
        if u.path.startswith("/api/bank/v1/"):
            # upbank-1125 Phase 3: Undo / Override / release / revive / unmerge (Vincent only) and Add all passed (Elle or Vincent,
            # Owner answer 10); core/cluster_bank.api_post checks the signed-in person
            import cluster_bank as CBANK
            data, code = CBANK.api_post(u.path, body if isinstance(body, dict) else {}, self._ops_person())
            if code < 300:
                self._calls_forget()   # calls-1125
            return self._json(data, code)
        if u.path == "/api/model-after/v1/ask":
            # upbank-1125 Task 5.3: Vincent asks the Market bot for 2-3 options of one half, modeled after 1-3 creators
            import model_after as MAFTER
            data, code = MAFTER.api_post(body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/models/v1/"):
            # models-1111: an account model + role, Vincent or Elle only, recorded with who (core/models.set_account)
            import models_page as MODELSP
            data, code = MODELSP.api_post(u.path, body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(data, code)
        if u.path.startswith("/api/brand-store/v1/"):
            # brand-store-v1: add / edit / retire / bring back a look, Vincent or Elle only, recorded with who (core/brand_store.py)
            import brand_store as BRANDST
            data, code = BRANDST.api_post(u.path, body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(data, code)
        if u.path == "/api/health/v1/save":   # health-1108
            # Health Tracker writes: the signed-in person's own day only (today / yesterday): Self first (metric:log, sleep:save as
            # that person), then the planner record (workout / deficit / weight + the Workout step); core/health_tracker.py checks
            import health_tracker as HT
            try:
                return self._json(HT.save(self._ops_person(), body if isinstance(body, dict) else {}))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/warmap/v2/save":
            # War Map v2 writes (notes, goals, inputs, projects, tasks, MITs, quarter start): Vincent only, checked in war_map_v2.save
            import war_map_v2 as WM2
            try:
                return self._json(WM2.save(self._ops_person(), body if isinstance(body, dict) else {}))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/warmap/v1/weekboard":   # weekboard-1114: targets / tasks / push, signed-in Vincent or Elle only
            import week_targets as WT
            try:
                return self._json(WT.save(self._ops_person(), body if isinstance(body, dict) else {}))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/warmap/v1/week":
            # War Map: this week's top 3 + one fix, set by the signed-in Vincent / Elle only (core/war_map.py)
            import war_map as WM
            try:
                return self._json(WM.set_week(self._ops_person(), body.get("top3") or [], str(body.get("fix") or "")))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/qualflow/v1/hold":   # Retired Dec 7 2026: Qualification merged into Stage A
            return self._json({"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)"})
        if u.path == "/api/coo/v1":   # coohud-1122 Task 5: Start new account / override / set target (Vincent only) -> account_demand
            import coo_hud as COOH
            return self._json(*COOH.api_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/food/v1":   # food-1123: add cooked food, Ate it (logs in Self), swap, portions, targets
            import food_plan as FPL
            return self._json(*FPL.act(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/today/v1":   # today-1124: Elle / Vincent tick a Facebook "Reel published?" row in Rounds
            import today_view as TODV
            return self._json(*TODV.api_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/today/v1/scope":   # ap1128 3.3: the Board switch, Vincent only: who runs one model's step (You / Shadow /
            import today_view as TODV        # Autopilot) -> autopilot_scope.set_mode as the signed-in person (today_view.scope_post)
            return self._json(*TODV.scope_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/decide/v1":   # decide-1124: your own words to the asking bot (card stays open) / approve its proposal
            _r = self._decide_post(body if isinstance(body, dict) else {})
            self._calls_forget()   # calls-1125
            return _r
        if u.path == "/api/profile-setup/v1":   # profsetup-1123: tick / untick one profile item on one account (Elle or Vincent)
            import profile_setup as PSET
            return self._json(*PSET.api_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/winner-milk/v1":   # ap1129BEL: Vincent / Elle tick "Trial Reel option shows" on one account; the only write; switch OFF = 404
            return self._json(*_be_tick(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/content/v1":   # content-1123: move / cancel one post on the Content calendar (Elle or Vincent)
            import content_calendar as CCAL
            return self._json(*CCAL.act(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/coo/v1/posting":   # postswitch-1123: pause / resume one account, Stop all / Resume all, Vincent's AdsPower switch-on
            import coo_hud as COOH
            return self._json(*COOH.posting_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/coo/v1/taps":   # gaps-1122: Elle / Vincent enter a phone Story's link-sticker taps (R-STORY-TAPS) -> stories.record
            import coo_hud as COOH
            return self._json(*COOH.taps_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/coo/v1/review":   # coohud-1122 Task 13: approve / fix / reject from the COO HUD Review tabs
            import review_cache as RCACHE
            return self._json(*RCACHE.api_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/coo/v1/music":   # coohud-1122 Task 18: add / remove a track
            import music_list as MUSL
            _c, _d = MUSL.api_post(self._ops_person(), body if isinstance(body, dict) else {})
            return self._json(_d, _c)
        if u.path == "/api/account-demand/v1":   # coohud-1122 Task 4: account demand actions (core/account_demand.py)
            import account_demand as ADM
            return self._json(*ADM.api_post(self._ops_person(), body if isinstance(body, dict) else {}))
        if u.path == "/api/model-maker/v1":   # ap1129MM: model maker writes (core/model_maker.py); switch OFF = 404; Vincent only; paid work runs in its own process
            import model_maker as MMK
            _d, _c = MMK.api_post(self._ops_person(), body if isinstance(body, dict) else {})
            return self._json(_d, _c)
        if u.path == "/api/model-start/v1":   # start-model-1122: preview / start / undo, Vincent only (core/model_start.py)
            import model_start as MST
            _d, _c = MST.api_post(body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(_d, _c)
        if u.path == "/api/day/v1/steer":   # steer-1116: cockpit writes as the signed-in person (wheel + throttle: Vincent; visits: Elle too)
            import steer as STR
            try:
                return self._json({"ok": True, **STR.act(self._ops_person() or "", body if isinstance(body, dict) else {})})
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except (ValueError, TypeError) as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/day/v1/warroom/declare":   # war-room v6 (Nov 15): declare what a running test changes (test_variables.declare)
            import war_decide as WD
            import war_room as WR
            try:
                _b = body if isinstance(body, dict) else {}
                _r = WD.declare(self._ops_person(), str(_b.get("test_id") or ""), _b.get("changed") if isinstance(_b.get("changed"), list) else [],
                                str(_b.get("hypothesis") or ""))
                WR._MEMO.clear()
                return self._json({"ok": True, "declared": _r})
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except (ValueError, TypeError) as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/day/v1/plan":   # plan-1124: plan an account's next first test (the Tests board pick) / Undo
            import test_plan as TPL
            return self._json(*TPL.api_post(body if isinstance(body, dict) else {}, self._ops_person()))
        if u.path == "/api/day/v1/warroom/decide":   # war-room v5 (Nov 15, R-Q1/Q3): decide a test that is ready to judge
            # body {test_id, outcome: pass|fail|iterate, size, reason, numbers}; the person is the signed-in one (never the body):
            # Elle decides qualifying tests only (403 otherwise). One existing write per outcome (core/war_decide.py).
            import war_decide as WD
            import war_room as WR
            try:
                _b = body if isinstance(body, dict) else {}
                _r = WD.decide(self._ops_person(), str(_b.get("test_id") or ""), str(_b.get("outcome") or ""), size=str(_b.get("size") or ""),
                               reason=str(_b.get("reason") or ""), numbers=_b.get("numbers") if isinstance(_b.get("numbers"), dict) else {})
                WR._MEMO.clear()
                self._calls_forget()   # calls-1125
                return self._json({"ok": True, "decision": _r})
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except (ValueError, TypeError) as exc:
                return self._json({"error": str(exc)[:300]}, 400)
        if u.path == "/api/day/v1/push":   # push-1108 (R-PUSH): wake the owner of what is behind, as the signed-in person
            # body {person: the report viewed, keys: [item keys], dry?}; Elle may push only her agents' items (403 otherwise)
            import push as PU
            try:
                _b = body if isinstance(body, dict) else {}
                _r = PU.push(self._ops_person(), str(_b.get("person") or ""), _b.get("keys") or [], dry=bool(_b.get("dry")),
                             tests_fn=_push_tests)
                PU.forget()
                return self._json(_r)
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/settings/v1/caps":   # caps-1122: change one whitelisted cap (Vincent only; logged with why)
            import caps_settings as CAPS
            data, code = CAPS.api_post(self._ops_person(), body if isinstance(body, dict) else None)
            return self._json(data, code)
        if u.path == "/api/weekclock/v1":   # clock-1121: move / resize / wake time / habit, as the signed-in person, own clock only
            import week_clock as WKC
            data, code = WKC.api("POST", u.path, {}, body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(data, code)
        if u.path in ("/api/day/v1/tick", "/api/day/v1/checkin", "/api/day/v1/donemeans", "/api/sources/v1/add"):
            # Day planner tick / evening check-in, and Add sources (Vincent 2026-11-06 "where do i send the sources to?"):
            # only the signed-in Vincent / Elle; a tick closes the board card, which closes the Self copy
            import day_planner as DP
            import source_add as SA
            who = self._ops_person()
            try:
                if u.path.endswith("/tick") and body.get("card"):   # a card from the person's Self list (one list)
                    return self._json(DP.tick_card(who, str(body.get("card")), bool(body.get("done"))))
                if u.path.endswith("/tick"):
                    return self._json(DP.tick(who, str(body.get("block") or ""), bool(body.get("done"))))
                if u.path.endswith("/donemeans"):   # done-means prompt for a task made in Self
                    return self._json(DP.set_done_means(who, str(body.get("card") or ""), str(body.get("text") or "")))
                if u.path.endswith("/checkin"):
                    # My day (PC Claude 2026-11-07): the evening day review rides along (core/day_sop.py; absent = unchanged)
                    return self._json(DP.checkin(who, body.get("blocks") or {}, str(body.get("blocked") or ""), str(body.get("drift") or ""),
                                                 review=body.get("review")))
                # merge-1107 (Vincent 2026-11-07 "Ok merge"): the Add-sources box is gone and nothing else posted here;
                # creators are added on the Sourcing page only (Creators drawer, same logged core/source_add path)
                return self._json({"error": "Add creators on the Sourcing page (#sourcing, Creators -> Add). The Add-sources box was removed "
                                            "on 2026-11-07 (one place to add creators)."}, 410)
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/market/v1/plans":   # plans-1112: add / delete a battle-map plan (Vincent or Elle)
            import market_supply as MSU
            try:
                return self._json(MSU.plan_save(self._ops_person(), body))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/story-inputs/v1":   # R-STORY-SOURCING (Task 17): send / skip / unskip a Story input, Vincent or Elle only
            import story_inspo as SI
            _c, _d = SI.api("POST", self._ops_person(), body if isinstance(body, dict) else {})
            return self._json(_d, _c)
        if u.path == "/api/market/v1/digest/undo":   # poscards-1122 Task 8/11: Undo one codebook change (Vincent only)
            import positioning_values as PV
            try:
                return self._json(PV.api_undo(self._ops_person(), body if isinstance(body, dict) else {}))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path in ("/api/week/v1/resolve", "/api/week/v1/assign", "/api/week/v1/review", "/api/week/v1/fix"):
            # Week dashboard: only the signed-in Vincent / Elle; the weekly fix needs Vincent's words and goes into the Monday window
            import week_scorecard as WS
            who = self._ops_person()
            dry = bool(body.get("dry"))
            try:
                if u.path.endswith("/resolve"):
                    return self._json(WS.resolve(who, str(body.get("id") or ""), str(body.get("decision") or ""), dry=dry,
                                                 owner=str(body.get("owner") or "")))   # ownerdrop-1112
                if u.path.endswith("/assign"):
                    return self._json(WS.assign(who, str(body.get("id") or ""), str(body.get("owner") or ""), dry=dry))
                if u.path.endswith("/review"):
                    return self._json(WS.review_done(who, str(body.get("kind") or ""), str(body.get("note") or ""), dry=dry))
                return self._json(WS.one_fix(who, str(body.get("id") or ""), str(body.get("rule") or ""), str(body.get("text") or ""),
                                             str(body.get("words") or ""), str(body.get("reason") or ""), str(body.get("area") or ""), dry=dry))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/how/v1/study-tick":
            # Vincent 2026-11-07: "make this tickable instead of auto like this": the signed-in person ticks a study card
            import how_we_work as HW
            try:
                return self._json(HW.study_tick(self._ops_person(), body.get("card"), bool(body.get("done", True))))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 403)
        if u.path in ("/api/how/v1/read", "/api/how/v1/quiz"):
            # How we work: the signed-in Vincent / Elle tick the weekly digest read and take the 5-question check
            import how_we_work as HW
            who = self._ops_person()
            try:
                if u.path.endswith("/read"):
                    return self._json(HW.mark_read(who))
                return self._json(HW.submit_quiz(who, body.get("answers") or []))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 403)
        if u.path == "/api/conquer/v1/confirm":
            # v234: Elle's one tap on a person-only launch checklist item, through the existing account-setup update path
            return self._conquer_confirm(body)
        if u.path == "/api/daily-top5":
            import daily_top5 as DT5
            _who = self._ops_person()
            if not _who:
                return self._json({"error": "Sign in to hole.fm required."}, 401)
            _b = body if isinstance(body, dict) else {}
            try:
                _kw = {}
                for _k in ("items", "op", "slot", "title", "done", "time", "project", "note", "self_task_id", "target_day"):
                    if _k in _b:
                        _kw[_k] = _b[_k]
                return self._json(DT5.set_day(_who, _b.get("day", "today"), **_kw))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/month-warmap":
            import daily_top5 as DT5
            _who = self._ops_person()
            if not _who:
                return self._json({"error": "Sign in to hole.fm required."}, 401)
            _b = body if isinstance(body, dict) else {}
            try:
                _kw = {k: v for k, v in _b.items() if k not in ("month", "op")}
                return self._json(DT5.update_month(_who, _b.get("month"), op=str(_b.get("op") or ""), **_kw))
            except PermissionError as exc:
                return self._json({"error": str(exc)}, 403)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        if u.path == "/api/warmap-week/v1":   # warmap-week-1122: Accept / Edit / + Goal, Accept heist / + Heist (Vincent only)
            import warmap_week as WWK
            data, code = WWK.post(self._ops_person(), body if isinstance(body, dict) else {})
            return self._json(data, code)
        if u.path == "/api/pmf/v1/qual-pick":   # pmf-1121: Vincent / Elle pick a model's qualification cluster -> one Producer one-off
            import pmf_ladder as PMF
            data, code = PMF.api_pick(body if isinstance(body, dict) else {}, self._ops_person())
            return self._json(data, code)
        if u.path == "/api/inbox/answer":
            # v235: answer in place, only the signed-in Vincent / Elle, through the existing v230 answer path / board path
            _r = self._inbox_answer(body)
            self._calls_forget()   # calls-1125
            return _r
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
                if action in self._AL_VINCENT or action in self._AL_EITHER:   # ap1128 Task 0.2: who is asking
                    _who, _refused = self._decider(elle_ok=action in self._AL_EITHER)
                    if _refused:
                        return None
                    _by = f"owner (dashboard: {_who})"   # autoloop reads answered_by.startswith("owner"); the person is named
                if action == "sign":
                    if str(body.get("words") or "").strip().lower() != "i sign":
                        raise ValueError('type "I sign" to sign the rules')
                    return self._json({"ok": True, "policy": AL.sign(body.get("rules") or {}, by=_by, words="I sign")})
                if action == "save_rules":
                    # owner 2026-10-25: save values without signing (signed rules that change go back to preview)
                    return self._json({"ok": True, "policy": AL.save_rules(body.get("rules") or {}, by=_by)})
                if action == "unsign":
                    return self._json({"ok": True, "policy": AL.unsign(by=_by)})
                if action == "answer":
                    return self._json({"ok": True, "question": AL.answer(int(body.get("n")), body.get("text") or "", by=_by)})
                if action == "costs":
                    import money as MO
                    return self._json({"ok": True, "costs": MO.save_costs(body.get("items") or [], by=_by)})
                if action == "mode":
                    # owner 2026-10-25: Autopilot mode (Slack for edge cases only) and its day guards
                    on = body.get("on")
                    sets = {k: int(body[k]) for k in ("daily_spend_usd", "jobs_per_day") if body.get(k) is not None}
                    return self._json({"ok": True, "mode": AL.set_mode(None if on is None else bool(on), by=_by, **sets)})
                if action == "lessons_reviewed":
                    return self._json({"ok": True, "lessons": AL.lessons_reviewed(by=_by)})
                if action == "slack":
                    return self._json({"ok": True, "slack": AL.set_slack(body.get("webhook") or "", by=_by)})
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
        if u.path == "/api/carousel-qualification":   # Retired Dec 7 2026
            return self._json({"retired": True, "reason": "Qualification merged into Stage A (Dec 7 2026)", "posts": [], "accounts": []})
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
                # ap1128 builder O: a Reel output must be the video file. A bridge job PAGE (/bridge/jobs/<id>) or any link that is
                # not a video was attached as output on 5 Reels (Nov 28) and they waited for ever. Refused before anything changes.
                # ap1128 B1: the one rule lives in core/video_link (the hand-off rescue asks it too); no inline copy here.
                import video_link as _VL
                _bad = _VL.problem(out)
                if _bad:
                    raise ValueError(_bad)
                # fa2-1129 P1: the job's Reel id -> this card's own version id ("RV1" -> "{EC}-RV1"; "NEW-RV1" -> what core/rv_rename
                # renamed it to), BEFORE the model / engine check, so that check sees the real version. Never another card or version:
                # an id of another card, an ambiguous id or a stale rename is refused with the reason (core/rv_resolve, pure).
                import rv_resolve as _RVR
                _c0 = next((c for c in RW._read()["cards"] if c.get("id") == ec), None)
                rv, _bad = _RVR.resolve(ec, rv, _c0, _RVR.load_log(ROOT / "state" / "rv_rename.json")
                                        if _c0 and rv.strip().startswith("NEW-") else None)
                if _bad:
                    raise ValueError(_bad)
                rv = str(rv or "")
                import engine_rule as _ER   # ap1128 E, R-ENGINE-WAN: a render on another engine than the server chose is refused
                _bad = _ER.factory_problem(ec, rv, output=out, test_id=test or None)   # ap1129 FX2: the model check needs the file and Test
                if _bad:
                    raise ValueError(_bad)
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
                _v1 = next((v for v in card.get("variants") or [] if isinstance(v, dict) and v.get("id") == rv), None)
                if _RVR.already_on(_v1, out):   # fa2-1129: a re-tried hand-off of a file already on this version changes nothing
                    return self._json({"ok": True, "ec_id": ec, "rv_id": rv, "revision": rev, "already": (
                        f"this video is already on {rv} (QA {_v1.get('qa_status') or 'not recorded'}): left as it is, so a"
                        " person's Review or decision on it stands")})
                card = RW.attach_output(ec, rv, output=out, qa_status="passed", expected_revision=rev, actor="dot-bridge auto (job QA)")
                _res = {"ok": True, "ec_id": ec, "rv_id": rv, "revision": int((card.get("workspace") or {}).get("revision") or 0)}
                if not test:   # fa2-1129 P2: no test_id sent: a card with no Test gets the ONE Test this hand-off's job names (never
                    import handoff_rescue as _HR   # over a Test, never across models; a refusal never undoes the attach)
                    _res.update(_HR.carry_test(ec, _HR.job_for_output(ec, out)))
                return self._json(_res)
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
                # sourcing-fix-1107 (Vincent 2026-11-07 "Yes, fix all"; R-ADD-SOURCES): staging / tagging / scheduling creators and
                # assigning Reels need the signed-in Vincent or Elle; each change is logged with who made it (core/source_add.log_event)
                _sp = body.get("patch") if isinstance(body.get("patch"), dict) else {}
                _src_who = None
                if action in ("stage_creators", "assign_reel") or (
                        action == "update_creator" and set(_sp) & {"notes", "schedule_mode", "scheduled_for", "recurring"}):
                    import source_add as _SADD
                    _src_who = self._ops_person()
                    if _src_who not in _SADD.PEOPLE:
                        return self._json({"error": "sign in as Vincent or Elle: only they add creators or assign source Reels"
                                                    " (R-ADD-SOURCES)"}, 403)
                if action == "stage_creators":
                    _res = RW.stage_creators(
                        body.get("handles"), reel_count=body.get("reel_count", 15),
                        cooldown_days=body.get("cooldown_days", 14),
                        schedule_mode=body.get("schedule_mode", "manual"),
                        scheduled_for=body.get("scheduled_for"),
                    )
                    _SADD.log_event(_src_who, "stage_creators", list(_res.get("added") or []) + list(_res.get("updated") or []),
                                    "watchlist", {"added": _res.get("added"), "updated": _res.get("updated"),
                                                  "schedule_mode": body.get("schedule_mode", "manual")}, via="dashboard Research page")
                    return self._json(_res, 201)
                if action == "update_creator":
                    _res = RW.update_creator(body.get("handle"), _sp)
                    if _src_who:
                        _SADD.log_event(_src_who, "update_creator", [body.get("handle")], "watchlist",
                                        {"patch": {k: (str(v)[:300] if k == "notes" else v) for k, v in _sp.items()}},
                                        via="dashboard Research page")
                    return self._json(_res)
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
                    _rl = body.get("reel") if isinstance(body.get("reel"), dict) else {}
                    if content_id and content_id in known:
                        _res, _code = CI.update_reel(content_id, {"normalized_cluster_id": cluster_id}), 200
                    else:
                        _res, _code = CI.add_reel(cluster_id, body.get("reel") or {}), 201
                    _SADD.log_event(_src_who, "assign_reel", [content_id or str(_rl.get("content_id") or _rl.get("url") or "")],
                                    cluster_id, {"existing": _code == 200, "creator": str(_rl.get("creator") or "")[:60]},
                                    via="dashboard Research page")   # sourcing-fix-1107
                    return self._json(_res, _code)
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
                _cp = body.get("patch") if isinstance(body.get("patch"), dict) else {}
                _src_who = None
                if action == "add_reel" or (action == "update_reel" and "normalized_cluster_id" in _cp):
                    import source_add as _SADD   # sourcing-fix-1107 (R-ADD-SOURCES): Vincent / Elle only, logged with who
                    _src_who = self._ops_person()
                    if _src_who not in _SADD.PEOPLE:
                        return self._json({"error": "sign in as Vincent or Elle: only they put Reels into a cluster (R-ADD-SOURCES)"}, 403)
                if action == "update_reel":
                    _res = CI.update_reel(body.get("content_id"), body.get("patch") or {})
                    if _src_who:
                        _SADD.log_event(_src_who, "update_reel", [str(body.get("content_id") or "")], str(_cp.get("normalized_cluster_id") or ""),
                                        {"patch_keys": sorted(_cp)}, via="dashboard /api/clusters")
                    return self._json(_res)
                if action == "add_reel":
                    _rl = body.get("reel") if isinstance(body.get("reel"), dict) else {}
                    _res = CI.add_reel(body.get("cluster_id"), body.get("reel") or {})
                    _SADD.log_event(_src_who, "add_reel", [str(_rl.get("content_id") or _rl.get("url") or "")], str(body.get("cluster_id") or ""),
                                    {"creator": str(_rl.get("creator") or "")[:60]}, via="dashboard /api/clusters")
                    return self._json(_res, 201)
                if action in ("create_carousel_cluster", "update_carousel_cluster"):
                    # [cclist-1108] carousel clusters live only in Elle's registry (state/carousel_clusters.json, core/carousel_plan.py);
                    # the list this used to write is a derived copy (confirmed clusters only), rewritten every tick
                    return self._json({"error": "Carousel clusters live in Elle's carousel cluster registry: the Strategist "
                                                "proposes one (CLUSTER_PROPOSE), Elle confirms / edits / retires it through "
                                                "Rosie. Pick a confirmed carousel cluster.",
                                       "code": "CAROUSEL_CLUSTER_REGISTRY"}, 409)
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
                if action == "save":   # face-lock-1130: a live model's identity = Vincent's session only
                    _why, _ok = _bc_guard(BA, body.get("core") or {}, self._ops_person(), body.get("owner_approved") is True)
                    if _why:
                        return self._json({"ok": False, "error": _why}, 403)
                    core = BA.save_core(body.get("core") or {}, owner_approved=_ok)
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
                    if body.get("save") is True:   # face-lock-1130: same guard as "save"
                        _why, _ok = _bc_guard(BA, result["core"], self._ops_person(), body.get("owner_approved") is True)
                        if _why:
                            return self._json({"ok": False, "error": _why}, 403)
                        result["core"] = BA.save_core(result["core"], owner_approved=_ok)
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
            import state as _ST
            _tid = str(body.get("test_id") or "")   # ap1128 Task 0.2: Vincent, or Elle on a qualifying Test (war_decide parity)
            _who, _refused = self._decider(elle_ok=str((_ST.get_campaign(_tid) or {}).get("ofm_stage") or "") == "account_qualification")
            if _refused:
                return None
            try:   # the pinned writer keeps by="owner"; the person is named at the start of the basis
                return self._json({"ok": True, "decision": RS.set_decision(_tid, body.get("value"), f"{_who}: " + str(body.get("basis") or "owner decision on the Tests page"))})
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
        if u.path == "/api/goals-banner":
            # Goals banner v2 (2026-11-04): edit in place. The same guarded writes COS uses through the goals MCP
            # (owner words, reason, new request_id, current revision; archive only; never rules, caps, Autopilot, mappings).
            import goals_banner as GB
            GB.IN_DASH = True
            fn = GB.TOOLS.get(str(body.get("tool") or ""))
            if not fn:
                return self._json({"ok": False, "error": "unknown tool"}, 400)
            try:
                return self._json(fn(body.get("args") or {}))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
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
                    # ap1129 L1: Instagram's "can be recommended to non-followers" answer (true / false) goes through to the record,
                    # where the posting status guard (core/post_switch) reads it; sent at the top level or inside "check". Not sent
                    # (or null) = absent, as before; anything but true / false is refused by tracking_check.
                    _chk = body.get("check") if isinstance(body.get("check"), dict) else {}
                    _rec = body["recommended_to_non_followers"] if "recommended_to_non_followers" in body else _chk.get("recommended_to_non_followers")
                    account = TCK.record_account_status(body.get("profile_id"), body.get("value"), body.get("note") or "",
                                                        **({"check": {"recommended_to_non_followers": _rec}} if _rec is not None else {}))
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
            _who = None
            if act in self._CAMP_DECIDE or body.get("owner_approved") is True:   # ap1128 Task 0.2: who is asking
                _stage = str((body if act == "create" else (existing or {})).get("ofm_stage") or "")
                _who, _refused = self._decider(elle_ok=act not in self._CAMP_VINCENT and body.get("owner_approved") is not True
                                               and _stage == "account_qualification")
                if _refused:
                    return None
            if act == "create":
                try:
                    if str(body.get("evidence_domain") or "") == "carousel":
                        # [cclist-1108] a carousel Test only on a carousel cluster Elle confirmed (state/carousel_clusters.json)
                        import carousel_plan as CPL
                        _sc = body.get("strategy_cluster") if isinstance(body.get("strategy_cluster"), dict) else {}
                        _cl = next((c for c in CPL.confirmed_clusters(CPL.load_registry())
                                    if c.get("cluster_id") == str(_sc.get("id") or "")), None)
                        if _cl is None:
                            raise ValueError("select a carousel cluster Elle confirmed (carousel cluster registry); "
                                             f"{_sc.get('id') or 'no cluster'} is not one")
                        body = dict(body)
                        body["strategy_cluster"] = {"id": _cl["cluster_id"], "label": _cl.get("name") or _cl["cluster_id"]}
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
                    _reason = str(body.get("reason") or "")   # ap1128: the pinned writer keeps by="owner"; the person leads the reason
                    c = F.fail_campaign(body.get("id"), f"{_who}: {_reason}" if _who and act == "fail" and _reason.strip() else _reason,
                                        act == "fail")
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
                _why = _ref_image_refusal(body, self._ops_person())
                if _why:
                    return self._json({"error": _why}, 403)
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
        # [PC Claude 2026-11-07, etag-file-v1] dashboard speed: an ETag on every file (304 when unchanged); a file asked
        # for with a version (?v=) may be kept 1 h by the browser; HTML stays no-store so a new version shows at once.
        st = path.stat()
        etag = f'"f-{st.st_mtime_ns:x}-{st.st_size:x}"'
        html = path.suffix.lower() == ".html"
        versioned = "v=" in (self.path.split("?", 1)[1] if "?" in self.path else "")
        cache = ("no-store, max-age=0" if html else "private, max-age=3600" if versioned
                 else "no-cache" if path.suffix.lower() in (".js", ".css") else None)
        if not html and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            if cache:
                self.send_header("Cache-Control", cache)
            self.end_headers()
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if cache:
            self.send_header("Cache-Control", cache)
        if not html:
            self.send_header("ETag", etag)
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
        try:   # vb1128: marked before the save runs as well (the finally below runs after the answer is sent)
            _vc_mark_save(self._ops_person())
        except Exception:  # noqa: BLE001
            pass
        try:
            return _post(self)
        finally:
            _OC.invalidate()
            _keep = {k: (time.time() - 901, v[1]) for k, v in list(_SWR.items()) if k.startswith("bd-market:")}   # keep-market-1112: the Market data
            try:   # speed1127: who saved (their own view answers are dropped; others' are aged)
                _who = self._ops_person()
            except Exception:  # noqa: BLE001
                _who = None
            _swr_after_post(_who)   # [PC Claude 2026-11-07, swr-bg-v1] the next read after a page action is built fresh
            _SWR.update(_keep)   # keep-market-1112: served at once as stale and rebuilt in the background (a cold build takes 2-3 min)
            _OS_CACHE["state"] = None   # [PC Claude 2026-11-07, os-state-bg-v1] same for /api/operating-state
            _STAMPED.clear()   # [PC Claude 2026-11-07, wp-cache-v1] and for the shared planner list
    Handler.do_POST = _post_then_fresh



def _warm_caches():
    """[PC Claude 2026-11-07, warm-v1] Right after a restart, build the shared answers the first page asks for (Conquer views,
    the Control page, the Live summary, the business view) one after another, before the first visitor. A page that arrives
    meanwhile waits for the build already running (single flight) instead of starting its own; before this, the first ALL
    load after a restart started all of them at once and took 185-214 s."""
    time.sleep(3)
    steps = (("review lists", lambda: [__import__("review_queue").list_payload(p) for p in ("Vincent", "Elle")]),   # listcache-1122: HoleBot /review/ answers at once
             ("coo view", lambda: [__import__("coo_hud").view_payload(p) for p in ("Vincent", "Elle")]),
             ("board today", lambda: [__import__("today_view").api_get(p) for p in ("Vincent", "Elle")]),   # tomorrow-1124: first Board open answers at once   # gaps-1122: the COO HUD's first open answers at once
             ("conquer", lambda: __import__("conquer_view").get("all", wait_s=0)),
             ("control", lambda: swr("control", 20, __import__("control_center").build)),
             ("live summary", lambda: __import__("dash_v2").summary()),
             ("business view", lambda: _OC.business_view(max_age=60) if _OC else None),
             )   # market-proc-1112: the Market data is built by its own process now, never at dashboard startup
    for name, fn in steps:
        t0 = time.time()
        try:
            fn()
            print(f"warm {name}: {time.time() - t0:.1f} s", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"warm {name} failed: {exc}", file=sys.stderr)


# heavy-gate-1108 (PC Claude 2026-11-08; Vincent's Sourcing "it took more than 30 s", measured 35-44 s with a page load's ~85 calls together, 0.1 s alone).
# These reads run on every page load whatever tab is open. They take turns so they stop starving the page being looked at. Same total work, less thread thrashing.
# Never a hard block: after 45 s a request runs anyway. Only these exact paths are held; everything else, every POST and every stream is untouched.
_HEAVY_PATHS = ("/api/next-steps", "/api/test-timeline", "/api/test-labels", "/api/dash/v2/systems", "/api/dash/v2/timeline", "/api/ec-board", "/api/control", "/api/work-planning",
                "/api/production-runway", "/api/production-timeline", "/api/board", "/api/daily-ops", "/api/roadmap", "/api/producer-picks", "/api/bonus-channels", "/api/fb-feed",
                "/api/carousels/week", "/api/goals-banner", "/api/myweek/v1", "/api/operating-state")   # chat-memo-1111: Conquer answers from its own cache in ms; in this line it waited behind slow reads and timed out
_HEAVY_GATE = _threading.BoundedSemaphore(2)
_HEAVY_WAIT_S = 45.0
_do_GET_open = Handler.do_GET


# gate-gone-1110 (PC Claude 2026-11-10; Vincent: "seems like the dashboard keep timing out", measured 78 requests waiting at this gate).
# The page gives up after 15 s and asks again. The old request stayed in line up to 45 s and was then built in full for nobody,
# so the line only grew. A request whose caller has hung up is dropped the moment its turn comes: no work, no answer.
_GATE_STATS = {"dropped": 0, "served": 0}


def _client_gone(conn) -> bool:
    """True only when the caller closed the connection (a readable socket that gives no bytes). Any doubt = still there."""
    try:
        import select as _sel
        import socket as _sock
        ready, _, _ = _sel.select([conn], [], [], 0)
        if not ready:
            return False
        return conn.recv(1, _sock.MSG_PEEK | _sock.MSG_DONTWAIT) == b""
    except (ConnectionResetError, BrokenPipeError):
        return True
    except Exception:  # noqa: BLE001
        return False


def _do_GET_gated(self):
    if self.path.split("?", 1)[0] not in _HEAVY_PATHS:
        return _do_GET_open(self)
    got = _HEAVY_GATE.acquire(timeout=_HEAVY_WAIT_S)
    try:
        if _client_gone(self.connection):
            _GATE_STATS["dropped"] += 1
            self.close_connection = True
            return None
        _GATE_STATS["served"] += 1
        return _do_GET_open(self)
    finally:
        if got:
            _HEAVY_GATE.release()


Handler.do_GET = _do_GET_gated

# chat-memo-1111 (PC Claude 2026-11-11; Vincent: Conquer "timed out after 15 s" again). Measured: core/polaris._chatting asks HoleAI's
# stats server and takes 8-23 s per call; the goals banner, next steps and the funnel each call it several times inside one page
# read, and those reads hold the two heavy slots. polaris.py is pinned, so the memory is put around it here, at start:
# the same question (same start, end rounded to 10 minutes) is asked ONCE per 10 minutes, callers that arrive together wait for
# that one answer, and when the stats server fails the last answer (up to 6 hours old) is used instead of nothing.
_CHAT_TTL, _CHAT_STALE = 600.0, 6 * 3600.0
_CHAT_MEMO, _CHAT_LOCKS, _CHAT_GUARD = {}, {}, _threading.Lock()
_CHAT_STATS = {"asked": 0, "memo": 0, "stale": 0}


def _chat_memo_wrap(raw, now=time.time):
    import copy as _copy

    def _key(start, end):
        e = end.timestamp()
        return (start.strftime("%Y-%m-%dT%H:%M"), int(e // _CHAT_TTL))

    def chatting(start, end):
        k = _key(start, end)
        hit = _CHAT_MEMO.get(k)
        if hit and now() - hit[0] < _CHAT_TTL:
            _CHAT_STATS["memo"] += 1
            return _copy.deepcopy(hit[1])
        with _CHAT_GUARD:
            lk = _CHAT_LOCKS.setdefault(k, _threading.Lock())
        with lk:
            hit = _CHAT_MEMO.get(k)
            if hit and now() - hit[0] < _CHAT_TTL:
                _CHAT_STATS["memo"] += 1
                return _copy.deepcopy(hit[1])
            try:
                _CHAT_STATS["asked"] += 1
                val = raw(start, end)
            except Exception:
                old = [v for kk, v in _CHAT_MEMO.items() if kk[0] == k[0] and now() - v[0] < _CHAT_STALE]
                if old:
                    _CHAT_STATS["stale"] += 1
                    return _copy.deepcopy(max(old, key=lambda v: v[0])[1])
                raise
            _CHAT_MEMO[k] = (now(), val)
            for kk in [x for x, v in _CHAT_MEMO.items() if now() - v[0] > _CHAT_STALE]:
                _CHAT_MEMO.pop(kk, None); _CHAT_LOCKS.pop(kk, None)
            return val
    return chatting


try:
    import polaris as _PL_MEMO
    if not getattr(_PL_MEMO._chatting, "_memo", False):
        _PL_MEMO._chatting = _chat_memo_wrap(_PL_MEMO._chatting)
        _PL_MEMO._chatting._memo = True
except Exception as _exc:  # noqa: BLE001  the dashboard starts without the memory rather than not at all
    print(f"chat memo not installed: {_exc}", file=sys.stderr)


# BIRTHGATE round 2 (Vincent Nov 30: Elle sees no positioning): the signed-in person is the viewer for core/plain_names, so a vertical's
# name carries its desire word on Vincent's views only. Cleared at the start of every request; set when the request asks who is signed in.
try:
    import plain_names as _PN_VIEW
    if not getattr(Handler._ops_person, "__wrapped__", None):
        Handler._ops_person = _PN_VIEW.viewer_wrap(Handler._ops_person)
        Handler.do_GET = _PN_VIEW.viewer_wrap(Handler.do_GET, reset=True)
        Handler.do_POST = _PN_VIEW.viewer_wrap(Handler.do_POST, reset=True)
except Exception as _exc:  # noqa: BLE001  without it every view reads the safe names (no desire word)
    print(f"viewer wrap not installed: {_exc}", file=sys.stderr)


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
    threading.Thread(target=_warm_caches, daemon=True, name="dash-warm").start()   # [PC Claude 2026-11-07, warm-v1]
    class _Server(ThreadingHTTPServer):
        request_queue_size = 512
        daemon_threads = True
    _Server((_BIND, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
