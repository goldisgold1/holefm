"""sim_loop.lights: does a light or card fire for each injected fault? Asked of the REAL pure light functions, on built inputs.

  core/phone_alerts.paid_outages / phone_outage / posting_outages   the phone push (live_from 2026-12-02T00:00Z in stop_alarms.json)
  core/stuck_watch.classify_asks / doctor                            the stuck-watch doctor line (Board / COS), no phone push
Nothing is sent: only the pure functions are called; push_step / run_step are never called.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import policy  # noqa: F401  (puts core on sys.path)

import phone_alerts as PA     # noqa: E402
import stuck_watch as SW      # noqa: E402

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _paid(service: str, status: str = "down", payment: bool = True, prov: dict | None = None) -> dict:
    sw = {"services": {"state": {service: {"status": status, "payment": payment, "detail": "simulated",
                                           "down_since": _iso(NOW - timedelta(hours=8))}}}}
    out, unknown, quiet = PA.paid_outages(sw, prov or {})
    return {"fires": sorted(out), "not_read": unknown, "quiet": quiet}


def _doctor(**s) -> dict:
    return SW.doctor({"server_alerts": [], "checks_failed": [], "asks": [], "jobs": {}, "stages": {}, "posts_failed_24h": 0, **s})


def _queue(has_next_24h: bool) -> dict:
    acct = {"profile_id": "ig_a", "label": "IG A"}
    posts = []
    if has_next_24h:
        posts.append({"profile_id": "ig_a", "status": "queued", "kind": "reel", "scheduled_for": _iso(NOW + timedelta(hours=5))})
    posts.append({"profile_id": "ig_a", "status": "published", "kind": "reel", "published_at": _iso(NOW - timedelta(hours=20))})
    out, _, _ = PA.posting_outages({"switch": {}, "posting": [acct], "posts": posts, "accounts": [acct]}, NOW)
    return {"fires": sorted(out)}


def check() -> dict:
    """-> {fault: {"verdict": loud | loud late | board only | silent, "evidence": ...}}"""
    res = {}
    z = _paid("zernio")
    res["zernio"] = {"verdict": "loud" if z["fires"] else "silent", "how": "phone push 'Zernio paused for money'",
                     "evidence": z}
    try:
        o, off = PA.phone_outage({"phone": {"offline": True, "seen_at": _iso(NOW - timedelta(hours=7))}}, NOW)
        o2, _ = PA.phone_outage({"phone": {"offline": True, "seen_at": _iso(NOW - timedelta(hours=3))}}, NOW)
        res["phone"] = {"verdict": "loud" if o else "silent", "how": f"phone push after {PA.OFFLINE_H} h offline",
                        "evidence": {"7h": sorted(o), "3h": sorted(o2)}}
    except ValueError as exc:
        res["phone"] = {"verdict": "not read", "evidence": str(exc)}
    g503 = _paid("gemini", payment=False)
    gpay = _paid("gemini", payment=True)
    res["gemini"] = {"verdict": "loud" if g503["fires"] else "silent",
                     "how": "a 503 storm or our own $5 cap is not a payment stop; only a payment stop pushes",
                     "evidence": {"503 (payment False)": g503, "payment stop": gpay}}
    hf = _paid("higgsfield", status="ok", payment=False,
               prov={"higgsfield": {"state": "not_usable", "why": "credits / balance failure after the last paid render"}})
    res["hf_out"] = {"verdict": "loud" if hf["fires"] else "silent",
                     "how": "phone push once a paid render fails for credits; the job starter's own cap refusal never pushes",
                     "evidence": hf}
    woken = [{"key": "make:prod:1", "bot": "producer", "state": "woken", "woken_at": _iso(NOW - timedelta(hours=24))}]
    asks = SW.classify_asks(woken, NOW)
    doc = _doctor(asks=asks)
    q_full, q_empty = _queue(True), _queue(False)
    res["producer"] = {"verdict": "silent" if doc["step"] == "none" and not q_full["fires"] else "loud",
                       "how": (f"doctor needs {SW.LINES['asks_parked']}+ parked asks; one stalled bot = {len(asks)} ask. "
                               "The phone push fires only once an account has nothing queued for 24 h (late, cause not named)."),
                       "evidence": {"asks": asks, "doctor": doc, "posting push, queue still full": q_full,
                                    "posting push, queue empty": q_empty}}
    doc_r = _doctor(stages={"production": {"waiting_person": 8}})
    doc_r3 = _doctor(stages={"production": {"waiting_person": 3}})
    res["review_lag"] = {"verdict": "board only" if doc_r["step"] == "people" else "silent",
                         "how": f"stuck-watch doctor line at {SW.LINES['reels_waiting_person']}+ Reels waiting on a person; no phone push",
                         "evidence": {"8 waiting": doc_r, "3 waiting": doc_r3}}
    doc_j = _doctor(jobs={"completed": 10, "failed": 0, "blocked": 0, "cancelled": 0})
    res["job_time_x2"] = {"verdict": "silent" if doc_j["step"] == "none" else "loud",
                          "how": "the doctor reads job yield (finished / ended), not job time; no job-time line exists (H14)",
                          "evidence": {"doctor, 10 of 10 finished but twice as slow": doc_j}}
    res["decay"] = {"verdict": "silent",
                    "how": ("reads as: trigger D (views under baseline in 2 Production windows of 9 in a row) asks for fresh sources; "
                            "no light or card watches views or money falling"),
                    "evidence": "read in core/scrape_triggers.py (trigger D) and core/stuck_watch.doctor (no views line); not run"}
    return res
