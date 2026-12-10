"""Gate 1 — "Can we trust the numbers?" (20K guide: Instagram -> tracked link -> Platform must reconcile before any
Test is scored). Owner 2026-10-19: there was no explicit Gate 1 check.

check() reads only local state (no provider calls, no cost) and returns, per active account:
  zernio      the account is connected to Zernio and its Reels feed is fresh (< 26 h) without an error
  link        a Stacked tracking link (or oopsie page) is mapped, so profile -> link -> Platform can be attributed
and, per Reel Test with a read:
  posts       every read row is matched to a Zernio post; published rows older than 24 h have reach
Overall gate: FAIL if any FAIL, else WARN if any WARN, else PASS. Scoring a Test while its account FAILs Gate 1 is
UNSCORED, never a pass or a miss.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

FEED_MAX_HOURS = 26
REACH_AFTER_HOURS = 24
# Gate 2 - account health (owner 2026-10-19). Instagram exposes no restriction flag through Zernio, so the signals are:
# the COO's recorded Account Status (profile.account_status), and a reach collapse - the last 3 Reels aged 72 h+ have a
# median view count under COLLAPSE_RATIO of the account's earlier median (needs >= 5 earlier Reels), or one of them has
# 0 views. A signal is a WARN (check Account Status in Instagram); a recorded restriction is a FAIL (Test INVALID).
COLLAPSE_RATIO = 0.2
RESTRICTED = {"restricted", "action_blocked", "shadowbanned", "disabled", "suspended", "checkpoint"}


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def account_health(profile: dict, feed: dict | None, now: datetime) -> dict:
    """Gate 2 for one account: PASS / WARN (signal, check Account Status) / FAIL (recorded restriction)."""
    st = profile.get("account_status")
    st = st if isinstance(st, dict) else {"value": st} if st else {}
    if str(st.get("value") or "").lower() in RESTRICTED:
        return {"status": "FAIL", "signal": "recorded_restriction",
                "detail": f"Account Status recorded as {st.get('value')} ({st.get('at') or 'date not recorded'})"}
    # Account status check (Vincent 2026-10-25 "account status check everyday"): a flag on the Account Status screen of an
    # account that is otherwise ok (e.g. a link flag, removed content) is a WARN: a person checks it; it is not a restriction.
    _fl = [f for f in (st.get("flags") or []) if f not in NOT_HEALTH_FLAGS]
    if _fl:
        return {"status": "WARN", "signal": "status_flag", "flags": _fl,
                "detail": f"Account Status check {st.get('at') or ''} shows " + ", ".join(_fl) + ": check it in Instagram"}
    reels = []
    for r in (feed or {}).get("reels") or []:
        v = (r.get("metrics") or {}).get("views")
        age = _hours(r.get("published_at"), now)
        if isinstance(v, (int, float)) and age is not None and age >= 72:
            reels.append((r.get("published_at"), v))
    reels.sort(reverse=True)
    recent, prior = [v for _, v in reels[:3]], [v for _, v in reels[3:15]]
    if recent and 0 in recent:
        return {"status": "WARN", "signal": "zero_views", "recent_views": recent, "earlier_median": _median(prior),
                "detail": "a recent Reel has 0 views at 72 h+: check Account Status in Instagram"}
    if len(recent) < 3 or len(prior) < 5:
        return {"status": "PASS", "signal": None, "detail": "not enough aged Reels to judge reach (needs 3 recent + 5 earlier)"}
    m_recent, m_prior = _median(recent), _median(prior)
    if 0 in recent:
        return {"status": "WARN", "signal": "zero_views", "recent_views": recent, "earlier_median": m_prior,
                "detail": "a recent Reel has 0 views at 72 h+: check Account Status in Instagram"}
    if m_prior and m_recent < COLLAPSE_RATIO * m_prior:
        return {"status": "WARN", "signal": "reach_collapse", "recent_views": recent, "earlier_median": m_prior,
                "detail": f"last 3 Reels median {m_recent} views vs earlier median {m_prior}: check Account Status in Instagram"}
    return {"status": "PASS", "signal": None, "recent_views": recent, "earlier_median": m_prior, "detail": "reach in normal range"}


def _hours(ts, now) -> float | None:
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (now - t).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _feed_hours(ts, now) -> float | None:
    """my_reels updated_at is written in server-local time without a zone; read it as local (it was read as UTC: -0.6 h)."""
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        t = t.astimezone() if t.tzinfo is None else t
        return max(0.0, (now - t).total_seconds() / 3600)
    except (TypeError, ValueError):
        return None


def _worst(statuses) -> str:
    s = set(statuses)
    return "FAIL" if "FAIL" in s else "WARN" if "WARN" in s else "PASS"


def check(now: datetime | None = None, profiles: list[dict] | None = None, tests: list[dict] | None = None,
          feeds: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if profiles is None:
        import funnels
        profiles = funnels.profiles(include_archived=False)
    if tests is None:
        raw = json.loads((ROOT / "state" / "campaigns.json").read_text(encoding="utf-8"))
        tests = raw if isinstance(raw, list) else raw.get("campaigns", [])
    if feeds is None:
        feeds = {}
        for f in (ROOT / "state" / "my_reels").glob("*.json"):
            try:
                feeds[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                feeds[f.stem] = {"error": "unreadable feed file"}
    def _live(t):
        dec = ((t.get("qualification_read") or {}).get("decision") or {}).get("value")
        return isinstance(t, dict) and not t.get("archived") and not t.get("failed") and dec not in ("FAIL", "REPLACE")
    # Owner 2026-10-19: Gate 1 checks accounts that have a live Test. A prepared profile still in setup (no Test yet) is
    # the fresh-account readiness task's job, and a discarded account is out of the program.
    active_ids = {t.get("profile_id") for t in tests if _live(t)}
    accounts, health = [], []
    for p in profiles:
        pid = p.get("id")
        if pid not in active_ids or p.get("discarded") or p.get("archived"):
            continue
        checks = []
        feed = feeds.get(pid)
        if not p.get("zernio_account_id"):
            checks.append({"check": "zernio", "status": "FAIL", "detail": "account not connected to Zernio"})
        elif not feed:
            checks.append({"check": "zernio", "status": "FAIL", "detail": "no Zernio Reels feed on file"})
        else:
            age = _feed_hours(feed.get("updated_at"), now)   # v167 (bots' dry check 2026-10-25): the feed time is server-local (CET), not UTC
            if feed.get("error"):
                checks.append({"check": "zernio", "status": "FAIL", "detail": f"feed error: {str(feed['error'])[:120]}"})
            elif age is None or age > FEED_MAX_HOURS:
                checks.append({"check": "zernio", "status": "WARN",
                               "detail": f"feed last refreshed {round(age, 1) if age is not None else '?'} h ago"})
            else:
                checks.append({"check": "zernio", "status": "PASS", "detail": f"feed {round(age, 1)} h old, {len(feed.get('reels') or [])} Reels"})
        # Owner rule: the funnel (bridge page, Stacked link) matters from Stage A onward; an account still in
        # Account Qualification is never failed for a missing link.
        stages = {t.get("ofm_stage") for t in tests if isinstance(t, dict) and t.get("profile_id") == pid
                  and not t.get("archived") and not t.get("failed")}
        needs_link = bool(stages - {None, "account_qualification"})
        if p.get("stacked_link_match") or p.get("oopsie_pages"):
            checks.append({"check": "link", "status": "PASS", "detail": "tracked link mapped"})
        elif needs_link:
            checks.append({"check": "link", "status": "FAIL", "detail": "Stage A or later without a Stacked link or oopsie page"})
        else:
            checks.append({"check": "link", "status": "PASS", "detail": "not needed before Stage A"})
        accounts.append({"profile_id": pid, "handle": p.get("ig_handle") or p.get("label"), "status": _worst(c["status"] for c in checks),
                         "checks": checks})
        health.append({"profile_id": pid, "handle": p.get("ig_handle") or p.get("label"), **account_health(p, feed, now)})
    test_rows = []
    for t in tests:
        if not isinstance(t, dict) or t.get("archived"):
            continue
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        if not rows:
            continue
        unmatched = [r.get("n") for r in rows if not r.get("post_id")]
        no_reach = [r.get("n") for r in rows if r.get("post_id") and (_hours(r.get("published_at"), now) or 0) > REACH_AFTER_HOURS
                    and r.get("reach") in (None, "")]
        status = "FAIL" if no_reach else "WARN" if unmatched else "PASS"
        test_rows.append({"test_id": t.get("id"), "profile_id": t.get("profile_id"), "status": status,
                          "unmatched_rows": unmatched, "published_without_reach": no_reach})
    # Attention baselines of Stage A-or-later Tests (core/attention_baseline): missing = FAIL (attention cannot be
    # scored), provisional (<9 Reels) or stale (>30 days) = WARN with a fresh proposal.
    baselines = []
    try:
        import attention_baseline as AB
        _stage_by_tid = {str(t.get("id") or ""): str(t.get("ofm_stage") or "").lower() for t in (tests or []) if isinstance(t, dict)}
        for b in AB.review_all(tests=tests, now=now):
            _st = str(b.get("stage") or _stage_by_tid.get(str(b.get("test_id") or "")) or "").lower()
            if b["current_status"] == "missing" and _st == "stage_a":
                b["status"] = "WARN"
                b["note"] = "Direct Stage A without frozen baseline: scored on 10,000+ batch views & 2+ ECs >= 3,000 views (R-STAGEA Dec 7)"
            else:
                b["status"] = "FAIL" if b["current_status"] == "missing" else "WARN"
            baselines.append(b)
    except Exception as exc:
        baselines.append({"status": "WARN", "error": str(exc)[:160]})
    overall = _worst([a["status"] for a in accounts] + [x["status"] for x in test_rows] + [b["status"] for b in baselines] or ["PASS"])
    try:
        import funnels as _F
        _daily = daily_status(now=now, profiles=_F.profiles(include_archived=False, include_bonus=True))
    except Exception as exc:
        _daily = {"error": str(exc)[:160]}
    return {"gate": "Gate 1 — tracking", "status": overall, "checked_at": now.isoformat(timespec="seconds"),
            "accounts": accounts, "tests": test_rows, "baselines": baselines,
            "gate2": {"gate": "Gate 2 — account health", "status": _worst(h["status"] for h in health) if health else "PASS",
                      "accounts": health, "rule": "Signal = check Account Status in Instagram and record it; a recorded "
                      "restriction makes the account's Tests INVALID (Formal Repair decides keep/replace).",
                      "daily": _daily},
            "rule": "A Test on an account that FAILs Gate 1 is INVALID (unscored): not a pass or a miss; fix and rerun."}



STATUS_VALUES = {"ok"} | RESTRICTED


CHECK_SOURCES = {"person", "pixel_reader", "adspower_reader"}
PROXY_VALUES = {"connected", "off", "wrong_country", "unknown", "not_applicable"}
LINK_ACTIONS = {"none", "removed", "restored", "kept"}
FLAG_VALUES = {"link_flagged", "content_removed", "not_recommendable", "features_limited", "at_risk", "monetization_limited",
               "checkpoint_screen", "logged_out", "screen_unreadable", "proxy_off", "wrong_country", "other"}
NOT_HEALTH_FLAGS = {"", "none", "proxy_off", "wrong_country", "screen_unreadable", "monetization_limited"}  # reader problems, not account health; v179: monetization yellow/orange is ignored (Vincent)
NOT_READ = "not_read"   # the check ran but could not read the screen (proxy off, logged out ...): kept apart, never replaces a read
HISTORY_MAX = 400
DAILY_DUE_HOURS = 26


def _clean_check(check: dict | None) -> dict:
    """Optional fields of an account status check (Vincent 2026-10-25: daily check with the proxy confirmed)."""
    c = dict(check or {})
    out = {}
    if c.get("source") not in (None, ""):
        if c["source"] not in CHECK_SOURCES:
            raise ValueError("source must be one of: " + ", ".join(sorted(CHECK_SOURCES)))
        out["source"] = c["source"]
    if c.get("proxy") not in (None, ""):
        if c["proxy"] not in PROXY_VALUES:
            raise ValueError("proxy must be one of: " + ", ".join(sorted(PROXY_VALUES)))
        out["proxy"] = c["proxy"]
    if c.get("link_action") not in (None, ""):
        if c["link_action"] not in LINK_ACTIONS:
            raise ValueError("link_action must be one of: " + ", ".join(sorted(LINK_ACTIONS)))
        out["link_action"] = c["link_action"]
    flags = c.get("flags")
    if flags not in (None, ""):
        flags = [str(f).strip().lower() for f in (flags if isinstance(flags, list) else [flags]) if str(f).strip()]
        bad = [f for f in flags if f not in FLAG_VALUES]
        if bad:
            raise ValueError("unknown flag(s) " + ", ".join(bad) + "; use: " + ", ".join(sorted(FLAG_VALUES)))
        out["flags"] = sorted(set(flags))
    rec = c.get("recommended_to_non_followers")   # ap1129 D4: the one status the posting guard acts on (core/post_switch)
    if rec not in (None, ""):
        if not isinstance(rec, bool):
            raise ValueError("recommended_to_non_followers must be true or false (leave it out when the screen does not say)")
        out["recommended_to_non_followers"] = rec
    for k, n in (("evidence", 1000), ("link_url", 600), ("device_user", 40)):
        if c.get(k) not in (None, ""):
            out[k] = str(c[k]).strip()[:n]
    return out


def daily_status(now: datetime | None = None, profiles: list[dict] | None = None) -> dict:
    """The daily account status check (Vincent 2026-10-25), per active Instagram and Facebook account (bonus channels
    included): the last recorded check, whether today's check is due (> DAILY_DUE_HOURS) and what needs a person."""
    now = now or datetime.now(timezone.utc)
    if profiles is None:
        import funnels
        profiles = funnels.profiles(include_archived=False, include_bonus=True)
    rows, flagged, due = [], [], []
    for p in profiles:
        if p.get("archived") or p.get("discarded") or (p.get("platform") or "instagram") not in ("instagram", "facebook"):
            continue
        st = p.get("account_status")
        st = st if isinstance(st, dict) else {"value": st} if st else {}
        at = st.get("at")
        try:
            t = datetime.fromisoformat(str(at))
            t = t.astimezone() if t.tzinfo is None else t   # record times are server-local (Berlin), like the feeds
            age = round((now - t).total_seconds() / 3600, 1)
        except (TypeError, ValueError):
            age = None
        value = str(st.get("value") or "").lower() or None
        reasons = []
        last_try = ((p.get("account_status_attempts") or [None])[-1]) or {}
        if last_try and str(last_try.get("at") or "") > str(at or ""):
            reasons.append("last check could not read the screen: " + ", ".join(last_try.get("flags") or ["no reason"]))
        if value in RESTRICTED:
            reasons.append("restriction: " + value)
        reasons += ["flag: " + f for f in (st.get("flags") or []) if f not in ("", "none")]
        if st.get("proxy") in ("off", "wrong_country"):
            reasons.append("proxy " + st["proxy"])
        if st.get("link_action") == "removed":
            reasons.append("bio link removed: re-check, restore when clear")
        row = {"profile_id": p.get("id"), "platform": p.get("platform") or "instagram",
               "handle": p.get("ig_handle") or p.get("handle") or p.get("label"), "bonus_of": p.get("bonus_of"),
               "value": value, "at": at, "hours_ago": age, "source": st.get("source"), "proxy": st.get("proxy"),
               "flags": st.get("flags") or [], "link_action": st.get("link_action"),
               "last_unread_attempt": last_try.get("at") if last_try and str(last_try.get("at") or "") > str(at or "") else None,
               "due": age is None or age > DAILY_DUE_HOURS, "needs_person": reasons}
        rows.append(row)
        if reasons:
            flagged.append(row["profile_id"])
        if row["due"]:
            due.append(row["profile_id"])
    return {"check": "Daily account status (Instagram + Facebook)", "due_after_hours": DAILY_DUE_HOURS,
            "accounts": rows, "flagged": flagged, "due": due,
            "rule": "Owner 2026-10-25: every day each account's Account Status is read with its proxy on and recorded "
                    "(marketing_account_health_record). Approval mode: a flag goes to a person (Chief of Staff raises it). "
                    "Autopilot mode: archive / pause / bio-link removal only under a rule Vincent signs (R3 today: the "
                    "autopilot never archives accounts)."}


def record_account_status(profile_id: str, value: str, note: str = "", check: dict | None = None) -> dict:
    """COO/owner records what Instagram Settings > Account Status shows (Gate 2). History is kept; nothing is deleted.
    check (optional, the daily check): source, proxy, flags, link_action, link_url, evidence, device_user."""
    import time
    import fresh_accounts as FA
    import funnels as F
    v = str(value or "").strip().lower().replace(" ", "_")
    if v not in STATUS_VALUES | {NOT_READ}:
        raise ValueError("Account Status must be one of: " + ", ".join(sorted(STATUS_VALUES)))
    extra = _clean_check(check)

    @FA.serialized
    def _write():
        rows = F.profiles(include_archived=True, include_bonus=True)   # bonus Facebook channels too (daily check)
        target = next((r for r in rows if str(r.get("id")) == str(profile_id)), None)
        if target is None:
            raise ValueError(f"unknown account {profile_id}")
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        if v == NOT_READ:
            attempt = {"value": v, "note": str(note or "").strip()[:300], "at": now, **extra}
            tries = target.setdefault("account_status_attempts", [])
            tries.append(attempt)
            del tries[:-HISTORY_MAX]
            target["updated"] = now
            F._write_profiles(rows)
            return target
        prev = target.get("account_status")
        if prev:
            hist = target.setdefault("account_status_history", [])
            hist.append(prev)
            del hist[:-HISTORY_MAX]
        target["account_status"] = {"value": v, "note": str(note or "").strip()[:300], "at": now, **extra}
        target["updated"] = now
        F._write_profiles(rows)
        return target
    out = _write()
    trip_feed(profile_id, v, extra)   # launch1202 TRIP (C-PO03)
    return out


TRIP_FLAGS = {"checkpoint_screen", "logged_out"}


def trip_feed(profile_id: str, value: str, check: dict | None = None) -> bool:
    """launch1202 TRIP (C-PO03): a status read that shows a checkpoint or a login screen feeds the posting switch's trip
    (core/post_switch.note_checkpoint: 2 accounts within 60 min -> Stop all). A restriction is the status guard's (per account),
    and reader problems (proxy off, unreadable screen) are not account screens. Never raises."""
    try:
        flags = set((check or {}).get("flags") or []) & TRIP_FLAGS
        if value != "checkpoint" and not flags:
            return False
        import post_switch as PS
        return PS.note_checkpoint(str(profile_id), "account status read: " + (", ".join(sorted(flags)) or "checkpoint"))
    except Exception:  # noqa: BLE001  a status read is saved whatever the switch file does
        return False

if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=1))
