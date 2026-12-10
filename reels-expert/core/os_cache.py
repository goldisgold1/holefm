"""v233 (Vincent 2026-10-29 08:19 ICT "the timeline isnt loading"): one shared, single-flight operating_state.build() per process.

Why: operating_state.build() (pinned, untouched) takes ~5 s alone (908 state-file re-parses, 218 campaigns_lock account reads).
Only /api/operating-state used app.py's 15 s cache (2026-10-21); /api/test-timeline, /api/business-view, /api/business-sync,
/api/work-planning and /api/roadmap each built it again with no single-flight. Parallel callers interleaved on the campaigns
lock, none finished, and reels-dash piled up 31 request threads (08:39 ICT): the Test timeline stayed on "Loading" forever.

Here: build(**kw) returns one result per kwargs for TTL seconds; a caller that arrives while a build runs waits for it and
shares it (single-flight) instead of starting another. A write to a watched file (mtime) starts a fresh build. install()
points operating_state.build at this in the dashboard process only, so the pinned callers (work_planning, business_view)
share it too; the pinned file and the MCP/write workers are unchanged. business_view() serializes the business view the
same way (its own 60/120 s cache then answers the waiting callers)."""
from __future__ import annotations

import copy
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
TTL = 60.0       # [PC Claude 2026-11-07, os-ttl-v1] was 15 s: the build (~5-10 s CPU) re-ran every 15 s while any tab polled; a watched-file
                 # change or a page save still starts a fresh build at once
STALE = 180.0    # [PC Claude 2026-11-07, os-ttl-v1] was 60 s; a build at most this old is served at once while one thread rebuilds it (writes from the page invalidate)
# the records a person's dashboard action changes; a write here is seen on the next read (account_stage.WATCH + timeline/planner/posts)
WATCH = ("campaigns.json", "accounts.json", "production_owner_overrides.json", "goals.json", "test_timeline.json",
         "work_planning.json", "reel_posts.json", "production_factory.json")

_GUARD = threading.Lock()
_LOCKS: dict = {}
_CACHE: dict = {}
_BV_LOCK = threading.RLock()
_ORIG = {}
STATS = {"builds": 0, "hits": 0, "waited": 0, "last_build_s": None}


def fingerprint() -> tuple:
    out = []
    for n in WATCH:
        try:
            st = (STATE / n).stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _lock(key):
    with _GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _refresh(key, fn, lk):
    """Background rebuild for a stale key; at most one per key (single-flight)."""
    if not lk.acquire(blocking=False):
        return
    try:
        t0 = time.time()
        fp = fingerprint()
        value = fn()
        STATS["builds"] += 1
        STATS["last_build_s"] = round(time.time() - t0, 2)
        _CACHE[key] = (time.time(), fp, value)
    except Exception as exc:  # noqa: BLE001  (the next caller builds it in the foreground and sees the error)
        STATS["refresh_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    finally:
        lk.release()


def cached(key, fn, ttl: float = TTL, copy_out: bool = True, stale: float = 0.0):
    """fn() once per key for ttl seconds (or until a watched file changes); concurrent callers share one run.
    stale > 0: a result younger than `stale` seconds is returned at once while one background thread rebuilds it
    (stale-while-revalidate), so a page never waits behind a rebuild the server is already doing."""
    lk = _lock(key)
    fp = fingerprint()
    hit = _CACHE.get(key)
    out = (lambda v: copy.deepcopy(v) if copy_out else v)
    if hit and hit[1] == fp and time.time() - hit[0] < ttl:
        STATS["hits"] += 1
        return out(hit[2])
    if hit and stale and time.time() - hit[0] < stale:
        STATS["stale_hits"] = STATS.get("stale_hits", 0) + 1
        threading.Thread(target=_refresh, args=(key, fn, lk), daemon=True, name="os-cache-refresh").start()
        return out(hit[2])
    t_wait = time.time()
    with lk:
        hit = _CACHE.get(key)
        fp = fingerprint()
        if hit and hit[1] == fp and time.time() - hit[0] < ttl:
            if time.time() - t_wait > 0.05:
                STATS["waited"] += 1
            STATS["hits"] += 1
            return copy.deepcopy(hit[2]) if copy_out else hit[2]
        t0 = time.time()
        value = fn()
        STATS["builds"] += 1
        STATS["last_build_s"] = round(time.time() - t0, 2)
        _CACHE[key] = (time.time(), fp, value)
        return copy.deepcopy(value) if copy_out else value


def invalidate(prefix=None):
    for k in list(_CACHE):
        if prefix is None or (isinstance(k, tuple) and k and k[0] == prefix):
            _CACHE.pop(k, None)


def _os_module():
    import operating_state as O
    return O


def build(*, include_work_plan=True) -> dict:
    """operating_state.build(), shared (see the module text)."""
    O = _os_module()
    raw = _ORIG.get("build") or O.build
    # stale-while-revalidate only in the dashboard process (install()); elsewhere (MCP reads) plain single-flight
    return cached(("os", bool(include_work_plan)), lambda: raw(include_work_plan=include_work_plan),
                  stale=STALE if _ORIG.get("build") else 0.0)


def install() -> None:
    """Dashboard process only: every operating_state.build() caller goes through build() above."""
    O = _os_module()
    if getattr(O.build, "_v233_shared", False):
        return
    _ORIG["build"] = O.build

    def shared_build(*, include_work_plan=True):
        return build(include_work_plan=include_work_plan)
    shared_build._v233_shared = True
    shared_build.__doc__ = _ORIG["build"].__doc__
    O.build = shared_build

    def warm():   # the first Overview after a restart does not wait for the first build
        time.sleep(2)
        for kw in (False, True):
            try:
                build(include_work_plan=kw)
            except Exception:  # noqa: BLE001
                pass
    threading.Thread(target=warm, daemon=True, name="os-cache-warm").start()


def business_view(max_age: float = 60) -> dict:
    """business_view.view(max_age), one build at a time; the callers that waited get its fresh cache. An expired view
    younger than 5 min is returned at once while one thread rebuilds it (max_age=0 = the caller wants it fresh: wait)."""
    import business_view as BV
    hit = BV._CACHE.get("v")
    age = time.time() - hit[0] if hit else None
    if hit and max_age > 0 and age < max_age:
        return hit[1]
    if hit and max_age > 0 and age < 300:
        def bg():
            if _BV_LOCK.acquire(blocking=False):
                try:
                    BV.view(max_age=max_age)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    _BV_LOCK.release()
        threading.Thread(target=bg, daemon=True, name="bv-refresh").start()
        return hit[1]
    with _BV_LOCK:
        return BV.view(max_age=max_age)
