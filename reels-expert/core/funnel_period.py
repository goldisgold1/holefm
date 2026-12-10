"""Production-gated, read-only account funnels (owner 2026-10-16).
Activity belongs to a date range; KPI verdicts belong to declared version/cohort
tests. Qualification, role labels and optional Stage B tests cannot start counting.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "core") not in sys.path:
    sys.path.insert(0, str(ROOT / "core"))
SCHEMA_VERSION = "funnel-period.v2"
PERIODS = {"7": 7, "30": 30, "all": None}
FUNNEL_STAGES = frozenset({"qualifying", "qualified", "stage_a", "production_setup", "testing", "production"})
CACHE_TTL = 1800
SHARED = ROOT / "state" / "funnel_period_cache.json"
_CACHE: dict = {}
STEPS = [("views", "Production views"), ("reach", "Production reach"),
         ("profile_visits", "Profile visits"), ("link_taps", "Bio link taps"),
         ("bridge_visits", "Bridge visits"), ("bridge_clicks", "Bridge link clicks"),
         ("stacked_visitors", "Tracked platform visitors"), ("subscribers", "Subscriptions"),
         ("first_buyers", "First paid buyers"), ("repeat_buyers", "Repeat PPV buyers")]
SOURCE = {"views": "Recorded Production Reels", "reach": "Recorded Production Reels",
          "profile_visits": "Production Insights readings", "link_taps": "Instagram account insights: website_clicks (bio link taps) via Zernio; never bridge clicks",
          "bridge_visits": "Bridge activity", "bridge_clicks": "Bridge activity",
          "stacked_visitors": "Stacked tracking links", "subscribers": "Stacked tracking links",
          "first_buyers": "Chatting API: all non-subscription purchase types",
          "repeat_buyers": "Chatting API: first buyers who bought again within 14 days"}
# Fixed denominators: missing data never makes a conversion skip to another step.
RATE_FROM = {"reach": "views", "profile_visits": "reach", "bridge_clicks": "bridge_visits",
             "stacked_visitors": "bridge_clicks", "subscribers": "stacked_visitors"}
# Current master: 20K - NEW, Macros 6-10 / Gates 6-8. Activity alone never awards PASS.
KPI_SPECS = [
    ("attention", "Attention floor", 6, None, "×", None, None, None,
     "The approved Production-health policy sets the views/reach baseline floor and same-age review window."),
    ("usr", "Organic US reach", 6, 30, "%", None, None, None,
     "Organic US share in each active vertical's complete Production-health window; use the saved policy target."),
    ("pvr", "Profile curiosity", 6, 2.5, "%", "profile_visits", "reach", None,
     "The approved Production-health policy defines the complete same-age Reel window; period totals do not score it."),
    ("bio_link", "Bio-link conversion", 7, 30, "%", "link_taps", "profile_visits", 200,
     "200 profile visits per version, then 72 h for reporting."),
    ("platform_card", "Bridge-card conversion", 7, 90, "%", "bridge_clicks", "bridge_visits", 100,
     "100 bridge visits per version, then 72 h; count the declared destination card."),
    ("platform_arrival", "Platform arrival", 7, 90, "%", "stacked_visitors", "bridge_clicks", 100,
     "100 destination-card clicks per version, then 72 h."),
    ("subscriber_cvr", "Subscriber conversion", 8, 12, "%", "subscribers", "stacked_visitors", 500,
     "500 attributable platform visits and 250K views in one declared version window."),
    ("subs_per_1m", "Subscribers / 1M views", 8, 400, "/1M", "subscribers", "views", 250000,
     "250K attributable views; confirm in another independent 250K window or 1M cumulative."),
    # Owner 2026-10-19: first PPV buyers come from the Chatting API as a true cohort - fans whose first subscription is
    # in the window and whose 7 days have passed, and how many of THOSE bought a first PPV within their 7 days.
    ("first_buyer_cvr", "First PPV buyer conversion", 9, 12, "%", "first_ppv_matured7d", "subscribers_matured7d", 400,
     "400 attributable new subscribers, each observed 7 days; PPV buyers only."),
    ("buyers_per_1m", "First PPV buyers / 1M views", 9, 48, "/1M", None, "views", 250000,
     "Same subscriber cohort and source views; calendar-period purchases are insufficient."),
    # Owner 2026-10-19: repeat buyers come from the Chatting API. A true cohort: first buyers of the window whose 14 days
    # have passed, and how many of THOSE bought again within their 14 days (FBR stays cohort-only, so it is not wired here).
    ("repeat_buyer_cvr", "Repeat PPV buyer conversion", 9, 30, "%", "repeat_buyers_matured", "first_buyers_matured", 160,
     "First-buyer gate passes, then 160 first PPV buyers observed 14 days each."),
    ("net_per_1m", "Mature NET / 1M views", 10, None, "$", None, "views", None,
     "400 new subscribers, one identical-version cohort aged 30 days, attributable NET and owner cost/margin limits."),
]


def _dt(value, naive_zone=timezone.utc):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (d.replace(tzinfo=naive_zone) if d.tzinfo is None else d).astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def _num(value):
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) and n >= 0 else None
    except (TypeError, ValueError):
        return None


def _label(value):
    if isinstance(value, dict):
        value = value.get("label") or value.get("name") or value.get("id")
    return str(value or "").strip()


def period(key="30", date_from=None, date_to=None, today=None):
    today = today or datetime.now(timezone.utc).date()
    if key == "custom":
        if not all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v or "")) for v in (date_from, date_to)):
            raise ValueError("custom period needs from and to as YYYY-MM-DD")
        try:
            a, b = date.fromisoformat(date_from), date.fromisoformat(date_to)
        except ValueError:
            raise ValueError("choose valid calendar dates") from None
        if a > b:
            raise ValueError("the period starts after it ends")
        if b > today:
            raise ValueError("the period ends in the future")
        if (b - a).days + 1 > 400:
            raise ValueError("custom periods are limited to 400 days")
    elif key in PERIODS:
        b = today
        a = today - timedelta(days=PERIODS[key] - 1) if PERIODS[key] else None
    else:
        raise ValueError("period must be 7, 30, all or custom")
    return {"key": key, "from": a.isoformat() if a else None, "to": b.isoformat(),
            "days": (b - a).days + 1 if a else None,
            "label": {"7": "Last 7 days", "30": "Last 30 days", "all": "Since Production began"}.get(key, "Custom period")}


def _link_taps(account_id, a, b):
    r = subprocess.run(["zernio", "analytics:get-instagram-account-insights", "--accountId", account_id,
                        "--metrics", "website_clicks", "--since", a, "--until", b],
                       capture_output=True, text=True, timeout=90)
    data = json.loads(r.stdout)
    # v162: website_clicks = taps on the bio website link; profile_links_taps counts contact-button taps only
    value = _num(((data.get("metrics") or {}).get("website_clicks") or {}).get("total"))
    if r.returncode or not data.get("success") or value is None:
        raise ValueError("Instagram did not return a bio-link tap count")
    return value


def _chat(a, b):
    import polaris as P
    return P._chatting(_dt(a), min(_dt(b) + timedelta(days=1), datetime.now(timezone.utc)))


def _bridge(pid, a, b):
    import bridge_admin as BA
    return BA.account_stats(pid, a, b)


def _default_sources():
    import funnels as F
    import state as S
    import goals as G
    import production_health as PH
    # Existing campaign creation uses time.strftime (host-local, no offset).
    # Resolve the host zone before comparing it with UTC provider timestamps.
    zone = datetime.now().astimezone().tzinfo
    try:
        zone = ZoneInfo(Path("/etc/timezone").read_text().strip())
    except (OSError, ZoneInfoNotFoundError, ValueError):
        pass
    return {"record_timezone": zone, "profiles": [p for p in F.profiles() if not p.get("discarded") and not p.get("archived")],
            "campaigns": S.get_campaigns(), "evaluate": F.evaluate_campaign,
            "trial_ids": {str(r.get("post_id")) for r in G._load().get("log", []) if r.get("kind") == "trial_reels"},
            "production_health": PH.build(), "link_taps": _link_taps, "chat": _chat, "bridge": _bridge}


def _alive(c):
    return not (c.get("archived") or c.get("failed") or c.get("active") is False)


def _production(c):
    return (c.get("ofm_stage") == "production" and c.get("protected_production") is True
            and (c.get("evidence_domain") or "reel") == "reel"
            and bool(c.get("production_source_test_id")) and bool(_label(c.get("strategy_cluster")))
            and bool(_label(c.get("format"))))


def _decision(c, src):
    return src["evaluate"](c) if src.get("evaluate") else c.get("decision", c)


def _context(p, src, per):
    mine = [c for c in src["campaigns"] if c.get("profile_id") == p["id"]]
    live = [c for c in mine if _alive(c)]
    records = [c for c in mine if _production(c) and not c.get("failed")]
    active = [c for c in records if _alive(c)]
    starts = [_dt(c.get("created"), src.get("record_timezone") or timezone.utc) for c in records]
    start = min(starts) if starts and all(starts) else None
    prod = {"eligible": bool(active), "started_at": start.isoformat() if start else None,
            "state": "not_started", "from": None, "to": per["to"], "activity_from": None,
            "test_ids": [c.get("id") for c in records],
            "clusters": [{"cluster": _label(c.get("strategy_cluster")), "format": _label(c.get("format"))}
                         for c in active]}
    stage = {"key": "setup", "label": "Setup", "next": "Declare the account's qualification test", "test_id": None}
    if active:
        stage.update(key="production", label="Production", next="Recheck Production content")
        prod["state"] = "active" if start else "start_missing"
        if start:
            a = max(start.date().isoformat(), per["from"] or start.date().isoformat())
            # Bridge/Instagram reporting exposes whole UTC days. Exclude the
            # transition day rather than silently include its pre-production hours.
            day_start = start.date() + (timedelta(days=1) if start.time().replace(tzinfo=None) != datetime.min.time() else timedelta())
            prod.update({"from": a, "activity_from": max(a, day_start.isoformat())})
            if a > per["to"]:
                prod["state"] = "outside_period"
    else:
        a_tests = [c for c in live if c.get("ofm_stage") in {"stage_a", "usr_repair", "pvr_repair"}]
        quals = [c for c in live if c.get("ofm_stage") == "account_qualification"]
        other = [c for c in live if c.get("ofm_stage") in {"stage_b", "c1", "c2"}]
        if a_tests:
            c = max(a_tests, key=lambda x: str(x.get("created") or ""))
            try:
                passed = str(_decision(c, src).get("evidence_result") or "").upper() == "A_PASS"
            except Exception:
                passed = False
            stage.update(key="production_setup" if passed else "stage_a", label="Production setup" if passed else "Stage A",
                         next="Create the protected Production record from the Stage A PASS" if passed else "Finish the declared Stage A / repair",
                         test_id=c.get("id"))
        elif quals:
            passed = False
            for c in quals:
                try:
                    passed = passed or str(_decision(c, src).get("gate_status") or "").upper() == "PASS"
                except Exception:
                    pass
            stage.update(key="qualified" if passed else "qualifying", label="Qualified" if passed else "Qualifying",
                         next="Set up Stage A" if passed else "Finish qualification and record the owner's decision",
                         test_id=quals[-1].get("id"))
        elif other:
            stage.update(key="testing", label="Testing", next="A test or Production role alone does not start this funnel",
                         test_id=other[-1].get("id"))
        elif any(c.get("failed") for c in mine):
            stage.update(key="failed", label="Failed", next="Review the recorded failure; downstream KPIs do not apply")
        elif records:
            stage.update(key="paused", label="Production inactive", next="No active protected Production vertical")
    return stage, prod, records


def _content(records, prod, per, trial_ids):
    by_post = {}
    start = _dt(prod["started_at"])
    for c in sorted(records, key=lambda x: str(x.get("updated") or x.get("created") or "")):
        for i, r in enumerate((c.get("qualification_read") or {}).get("rows") or []):
            at = _dt(r.get("published_at"))
            mode = str(r.get("delivery") or r.get("mode") or r.get("reel_mode") or "normal").lower()
            if (not at or at < start or not prod["from"] <= at.date().isoformat() <= per["to"]
                    or r.get("status") == "removed" or r.get("removed") or r.get("boosted") or r.get("is_boosted")
                    or mode == "trial" or str(r.get("post_id")) in trial_ids):
                continue
            by_post[str(r.get("post_id") or f"{c.get('id')}:{r.get('n', i)}")] = r
    rows = list(by_post.values())
    v, coverage = {"posts": len(rows)}, {}
    for key in ("views", "reach", "profile_visits"):
        vals = [_num(r.get(key)) for r in rows]
        known = [x for x in vals if x is not None]
        v[key] = sum(known) if known else None
        coverage[key] = {"known": len(known), "eligible": len(rows), "unit": "Reels"}
    return v, coverage


def _all_content(mine, per, trial_ids):
    """Every Reel the account published in the period (qualification, Stage A, tests and Production), deduplicated by post.
    Context only: never counted, never a verdict. Same exclusions as Production (Trial, boosted, removed)."""
    by_post = {}
    for c in sorted(mine, key=lambda x: str(x.get("updated") or x.get("created") or "")):
        for i, r in enumerate((c.get("qualification_read") or {}).get("rows") or []):
            at = _dt(r.get("published_at"))
            mode = str(r.get("delivery") or r.get("mode") or r.get("reel_mode") or "normal").lower()
            if (not at or (per["from"] and at.date().isoformat() < per["from"]) or at.date().isoformat() > per["to"]
                    or r.get("status") == "removed" or r.get("removed") or r.get("boosted") or r.get("is_boosted")
                    or mode == "trial" or str(r.get("post_id")) in trial_ids):
                continue
            by_post[str(r.get("post_id") or f"{c.get('id')}:{r.get('n', i)}")] = r
    rows = list(by_post.values())
    v, coverage = {"posts": len(rows)}, {}
    for key in ("views", "reach", "profile_visits"):
        known = [x for x in (_num(r.get(key)) for r in rows) if x is not None]
        v[key] = sum(known) if known else None
        coverage[key] = {"known": len(known), "eligible": len(rows), "unit": "Reels"}
    first = min((_dt(r.get("published_at")) for r in rows), default=None)
    return v, coverage, (first.date().isoformat() if first else None)


def _activity(p, a, b, src, v, gaps, chats, owners, errors):
    """Account-level provider readings for whole UTC days a..b: bio-link taps, Bridge, Stacked. Read-only."""
    acct = p.get("zernio_account_id")
    if acct:
        try:
            v["link_taps"] = _num(src["link_taps"](acct, a, b))
        except Exception:
            gaps.append("Instagram bio-link taps could not be read")
    else:
        gaps.append("Instagram account is not connected")
    try:
        bs = src["bridge"](p["id"], a, b)
        if bs is not None:
            v.update(bridge_visits=_num(bs.get("visits")), bridge_clicks=_num(bs.get("clicks")))
        else:
            gaps.append("No connected Bridge statistics for this account")
    except Exception:
        gaps.append("Bridge statistics could not be read")
    if (a, b) not in chats:
        try:
            chats[a, b] = src["chat"](a, b)
        except Exception:
            chats[a, b] = None
            errors[f"stacked:{a}:{b}"] = "Stacked statistics could not be read"
    chat = chats[a, b]
    names = set(p.get("stacked_link_match") or [])
    links = [l for l in (chat or {}).get("links", []) if l.get("name") in names]
    unique = {str(l.get("trackingLinkId") or l.get("code") or l.get("name")): l for l in links}
    if names and all(len(owners[n]) == 1 for n in names) and names <= {l.get("name") for l in links} and chat is not None:
        fields = {"stacked_visitors": "uniqueVisitors", "subscribers": "subscriptions",
                  "first_buyers": "firstBuyers", "repeat_buyers": "repeatBuyers",
                  "first_buyers_matured": "firstBuyersMatured14d",
                  "repeat_buyers_matured": "repeatBuyersMatured14d", "net": "netUnitAmount",
                  "subscribers_tx": "newSubscribersTx", "subscribers_matured7d": "subscribersMatured7d",
                  "first_ppv_matured7d": "firstPpvBuyersMatured7d"}
        for name, field in fields.items():
            vals = [_num(l.get(field)) for l in unique.values()]
            if vals and all(x is not None for x in vals):
                v[name] = sum(vals) / (100 if name == "net" else 1)
        if chat.get("transactionsCapped"):
            v["first_buyers"] = v["repeat_buyers"] = v["first_buyers_matured"] = v["repeat_buyers_matured"] = None
            v["subscribers_matured7d"] = v["first_ppv_matured7d"] = None
            gaps.append("Buyer history is capped; first-buyer count is withheld")
        elif v.get("subscribers") and (v.get("subscribers_tx") or 0) < 0.8 * v["subscribers"]:
            # Free subscriptions may create no transaction: a cohort missing >20% of the link's subscriptions is not scored.
            v["subscribers_matured7d"] = v["first_ppv_matured7d"] = None
            gaps.append("Chatting has no subscription record for part of this link's subscribers; first-PPV conversion is withheld")
        if any(str(l.get("currency") or "usd").lower() != "usd" for l in unique.values()):
            v["net"] = None
            gaps.append("NET includes a non-USD currency")
    else:   # v166: say which case
        if not names:
            gaps.append("No Stacked link is mapped to this account")
        elif chat is None:
            gaps.append("Stacked statistics could not be read for this period")
        elif any(len(owners.get(n) or ()) > 1 for n in names):
            gaps.append("Stacked link shared with another account: " + ", ".join(sorted(n for n in names if len(owners.get(n) or ()) > 1)))
        else:
            gaps.append("Stacked link mapped (" + ", ".join(sorted(names)) + ") but it has no data in this period")


PREVIEW_REASON = "Not applicable: this account is not in Production. Shown greyed for context only; it is never counted or scored."


def _preview(p, mine, per, src, chats, owners, errors):
    """Greyed pre-Production funnel: all of the account's activity in the period, values only, every check not applicable."""
    v, coverage, first = _all_content(mine, per, src.get("trial_ids") or set())
    gaps = []
    a = per["from"] or first
    if not per["from"]:   # v166: all time starts no later than the 30-day window (all time is never emptier than 7 / 30 days)
        d30 = (date.fromisoformat(per["to"]) - timedelta(days=29)).isoformat()
        a = min(x for x in (first, d30) if x)
    if a and a <= per["to"]:
        _activity(p, a, per["to"], src, v, gaps, chats, owners, errors)
    for field in [k for k, _ in STEPS] + ["net", "posts"]:
        coverage.setdefault(field, {"known": int(v.get(field) is not None), "eligible": 1, "unit": "accounts"})
    steps = _steps(v, coverage, True)
    for st in steps:
        st["applicable"] = False  # values and rates for context; nothing here is a counted step
    checks = _checks(v, coverage, True, PREVIEW_REASON)
    for c in checks:
        c.update(status="not_applicable", reason=PREVIEW_REASON)
    return {"label": "Pre-Production activity · not counted", "from": a, "to": per["to"], "posts": v.get("posts"),
            "net": v.get("net"), "steps": steps, "checks": checks, "gaps": gaps}


def _steps(v, coverage, applicable):
    out = []
    for key, label in STEPS:
        cov = coverage.get(key, {})
        partial = bool(cov.get("known", 0) < cov.get("eligible", 0))
        parent = RATE_FROM.get(key)
        pc = coverage.get(parent, {})
        complete = not partial and pc.get("known", 0) == pc.get("eligible", 0)
        rate = round(v[key] / v[parent] * 100, 2) if (applicable and complete and parent and v.get(key) is not None and v.get(parent)) else None
        out.append({"key": key, "label": label, "value": v.get(key), "partial": partial, "applicable": applicable,
                    "coverage": cov, "source": SOURCE[key], "rate": rate, "rate_from": parent if rate is not None else None})
    return out


def _checks(v, coverage, applicable, reason):
    out = []
    for key, label, macro, target, unit, numerator, denominator, sample, rule in KPI_SPECS:
        a, b = v.get(numerator), v.get(denominator)
        complete = all(coverage.get(k, {}).get("known", 0) == coverage.get(k, {}).get("eligible", 0) for k in (numerator, denominator))
        value = round(a / b * (1000000 if unit == "/1M" else 100), 2) if applicable and complete and a is not None and b else None
        status = "not_applicable" if not applicable else "unscored" if value is None else "waiting" if sample is None or b < sample else "directional"
        why = reason if not applicable else ("Needs a declared, attributable version/cohort; activity is not a verdict. " + rule)
        out.append({"key": key, "label": label, "macro": macro, "target": target, "unit": unit, "value": value,
                    "status": status, "reason": why, "sample": {"value": b, "required": sample}, "source_test_id": None})
    return out


def _saved_checks(checks, pid, prod, campaigns, src, errors):
    """Project existing gate decisions. Never award PASS from period activity."""
    by_key = {k["key"]: k for k in checks}
    groups = [g for g in (src.get("production_health") or {}).get("groups", []) if g.get("profile_id") == pid and g.get("protected")]
    if groups:
        for key in ("attention", "usr", "pvr"):
            readings = [((g.get("windows") or [{}])[-1].get("kpis") or {}).get(key) or {} for g in groups]
            statuses = [{"within": "pass", "below": "below_target", "not_configured": "unscored", "n/a": "not_applicable"}
                        .get(r.get("verdict"), r.get("verdict") or "waiting") for r in readings]
            status = next((s for s in ("unscored", "waiting", "below_target") if s in statuses),
                          "pass" if any(s == "pass" for s in statuses) and all(s in ("pass", "not_applicable") for s in statuses) else "not_applicable")
            values, targets = [], []
            for reading in readings:
                if key == "attention":
                    ratios = [_num(reading.get(k + "_ratio")) for k in
                              (("views", "reach") if reading.get("kpi") == "either" else (reading.get("kpi"),)) if k in ("views", "reach")]
                    ratios = [r for r in ratios if r is not None]
                    values.append(max(ratios) if ratios else None)
                    targets.append(_num(reading.get("min_ratio")))
                else:
                    values.append(_num(reading.get("value")))
                    targets.append(_num(reading.get("target")))
            # A strong cluster must not mask a weaker cluster. Raw activity stays
            # in the stats column; these are the weakest complete window's values.
            check = by_key[key]
            weakest = min(range(len(values)), key=lambda i: values[i] / (targets[i] or check["target"] or 1)) if values and all(v is not None for v in values) else None
            value = values[weakest] if weakest is not None else None
            if status in ("pass", "below_target") and value is None:
                status = "unscored"
            target = targets[weakest] if weakest is not None and targets[weakest] is not None else check["target"]
            check.update(value=value, target=target, status=status, source_test_id=", ".join(prod["test_ids"]),
                         reason="Latest completed Production-health window per active vertical, under the approved monitoring policy. The weakest vertical is shown; every vertical must meet its own target. Period totals remain descriptive.")
    mapping = {"link_clicks": "bio_link", "card_clicks": "platform_card", "fanvue_clicks": "platform_arrival"}
    for c in sorted(campaigns, key=lambda c: str(c.get("created") or "")):
        pids = set(c.get("profile_ids") or []) | {c.get("profile_id")}
        if (pid not in pids or not _alive(c) or c.get("evidence_domain") != "funnel"
                or not _dt(c.get("created"), src.get("record_timezone") or timezone.utc)
                or _dt(c["created"], src.get("record_timezone") or timezone.utc) < _dt(prod["started_at"])):
            continue
        try:
            d = _decision(c, src)
        except Exception:
            errors[f"test:{c.get('id')}"] = "A declared funnel test could not be evaluated"
            continue
        row = next((r for r in d.get("accounts", []) if r.get("profile_id") == pid), None)
        if not row:
            continue
        # A newly created test can contain older evidence. Its declared sample,
        # not merely the Test creation date, must start after Production too.
        evidence = (c.get("funnel_evidence_by_account") or {}).get(pid) or {}
        selected = evidence.get("primary_window_id") if d.get("gate") == 7 else evidence.get("buyer_cohort_id")
        windows = evidence.get("acquisition_windows") if d.get("gate") == 7 else evidence.get("buyer_cohorts")
        cohort = next((w for w in windows or [] if w.get("id") == selected), {})
        sample_start = cohort.get("start_at") or c.get("start")
        sample_at = _dt(sample_start)
        if not sample_at or sample_at < _dt(prod["started_at"]):
            continue

        def put(key, value, status, cohort=None):
            check = by_key[key]
            status = str(status or "UNSCORED").lower()
            if status in {"pass", "below_target"} and value is not None:
                status = "pass" if value >= check["target"] else "below_target"
            check.update(value=value, status=status, source_test_id=c.get("id"), cohort_id=cohort,
                         reason=f"Saved {c.get('id')} · {cohort or 'declared sample'}; this check uses its own sample dates, not the activity filter.")

        if d.get("gate") == 6:
            for st in row.get("steps", []):
                if st.get("step") in mapping:
                    put(mapping[st["step"]], st.get("actual"), st.get("status"))
        elif d.get("gate") == 7:
            for key, value in (("subscriber_cvr", row.get("cvr")), ("subs_per_1m", row.get("subscribers_per_million"))):
                put(key, value, row.get("status"), row.get("primary_window_id"))
            by_key["subs_per_1m"]["validation"] = row.get("yield_validation")
        elif d.get("gate") == 8:
            for key, field in (("first_buyer_cvr", "fbr"), ("buyers_per_1m", "first_buyers_per_million")):
                put(key, row.get(field), row.get("first_buyer_status") or row.get("status"), row.get("buyer_cohort_id"))
            put("repeat_buyer_cvr", row.get("rbr"), row.get("status") if row.get("first_buyer_status") == "PASS" else "locked", row.get("buyer_cohort_id"))


def _fingerprint(src):
    data = {k: src.get(k) for k in ("profiles", "campaigns")}
    data["kpi_path_version"] = 4  # 4: only Qualification / Stage A+ accounts appear in funnels
    data["trial_ids"] = sorted(src.get("trial_ids") or [])
    data["record_timezone"] = str(src.get("record_timezone") or "UTC")
    data["production_policy"] = (src.get("production_health") or {}).get("policy")
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def build(key="30", date_from=None, date_to=None, *, sources=None, now=None, max_age=CACHE_TTL):
    now = now or datetime.now(timezone.utc)
    per = period(key, date_from, date_to, today=now.date())
    src = sources if sources is not None else _default_sources()
    fingerprint = _fingerprint(src)
    ck = f"{SCHEMA_VERSION}|{key}|{per['from']}|{per['to']}|{fingerprint}"
    if sources is None and max_age > 0:
        hit = _CACHE.get(ck) or _shared().get(ck)
        if _valid_hit(hit, fingerprint, now, max_age):
            return hit[1]
    errors, accounts, chats = {}, [], {}
    owners = {}
    for p in src["profiles"]:
        for name in set(p.get("stacked_link_match") or []):
            owners.setdefault(name, set()).add(p["id"])
    for p in src["profiles"]:
        if p.get("discarded") or p.get("archived"):
            continue
        stage, prod, records = _context(p, src, per)
        if stage["key"] not in FUNNEL_STAGES:
            continue
        applicable = prod["state"] == "active"
        reason = {"not_started": "Not applicable until this account has a protected Production vertical.",
                  "start_missing": "Production exists, but its start timestamp is missing; counting is withheld.",
                  "outside_period": "This period is before the account entered Production."}.get(prod["state"], "")
        v, coverage, gaps = {}, {}, []
        if applicable:
            v, coverage = _content(records, prod, per, src.get("trial_ids") or set())
            a, b = prod["activity_from"], per["to"]
            if a <= b:
                _activity(p, a, b, src, v, gaps, chats, owners, errors)
            else:
                gaps.append("Day-based activity starts on the first complete UTC day after Production begins")
            gaps.append("Repeat PPV and mature economics require declared cohort evidence")
        else:
            gaps.append(reason)
        for field in [k for k, _ in STEPS] + ["net", "posts"]:
            coverage.setdefault(field, {"known": int(v.get(field) is not None), "eligible": 1 if applicable else 0, "unit": "accounts"})
        checks = _checks(v, coverage, applicable, reason)
        if applicable:
            _saved_checks(checks, p["id"], prod, src["campaigns"], src, errors)
        first = next((c for c in checks if c["status"] not in ("pass", "not_applicable")), None)
        raw_handle = str(p.get("ig_handle") or p.get("handle") or "").strip()
        mention = re.search(r"@[A-Za-z0-9._]+", str(p.get("label") or ""))
        handle = (raw_handle if raw_handle.startswith("@") else "@" + raw_handle) if raw_handle else mention.group() if mention else str(p.get("label") or p["id"])
        pv = coverage["profile_visits"]
        preview = None if applicable else _preview(p, [c for c in src["campaigns"] if c.get("profile_id") == p["id"]], per, src, chats, owners, errors)
        accounts.append({"profile_id": p["id"], "handle": handle, "stage": stage, "production": prod, "preview": preview,
                         "applicable": applicable, "current_step": first["label"] if applicable and first else stage["label"],
                         "values": v, "coverage": coverage, "reach": v.get("reach"), "posts": v.get("posts"), "net": v.get("net"),
                         "profile_visits_coverage": {"reels_read": pv["known"], "reels_published": pv["eligible"] if pv["unit"] == "Reels" else 0},
                         "gaps": gaps, "steps": _steps(v, coverage, applicable), "checks": checks})
    eligible = [a for a in accounts if a["applicable"]]
    values, cov = {}, {}
    for field in [k for k, _ in STEPS] + ["net", "posts"]:
        vals = [a["values"].get(field) for a in eligible]
        known = [v for v in vals if v is not None]
        values[field] = sum(known) if known else None
        cov[field] = {"known": sum(v is not None and a["coverage"][field]["known"] == a["coverage"][field]["eligible"] for a, v in zip(eligible, vals)),
                      "eligible": len(eligible), "unit": "accounts"}
    checks = _checks(values, cov, bool(eligible), "No account has entered Production in this period.")
    for check in checks:
        statuses = [next(c for c in a["checks"] if c["key"] == check["key"])["status"] for a in eligible]
        check.update(status="by_account" if eligible else "not_applicable",
                     account_statuses={s: statuses.count(s) for s in set(statuses)},
                     reason="KPI verdicts stay per account and declared version. Select an account to inspect its evidence.")
    total = {"applicable": bool(eligible), "values": values, "coverage": cov,
             "steps": _steps(values, cov, bool(eligible)), "checks": checks,
             **{k: values.get(k) for k in ("net", "reach", "posts")}}
    stages = {s: sum(a["stage"]["key"] == s for a in accounts) for s in {a["stage"]["key"] for a in accounts}}
    out = {"schema_version": SCHEMA_VERSION, "fingerprint": fingerprint, "generated_at": now.isoformat(timespec="seconds"),
           "period": per, "accounts": accounts, "total": total, "errors": errors,
           "summary": {"accounts": len(accounts), "production": sum(a["production"]["eligible"] for a in accounts),
                       "counting": len(eligible), "pre_production": sum(not a["production"]["eligible"] for a in accounts), "stages": stages},
           "notes": ["Only protected Production records count; qualification, formal tests, Trials, boosted and removed Reels are excluded.",
                     "Reel totals are saved per-Reel readings. Day-based activity starts with the first complete UTC day after Production begins; transition-day traffic is excluded.",
                     "Period ratios are directional: activity events are not the same subscriber cohort. KPI checks use their own declared sample dates.",
                     "Stacked first paid buyers include all non-subscription purchase types; they do not prove first PPV buyers. NET here is period activity, not mature cohort NET.",
                     "Instagram bio taps can arrive 48 h late. Missing data stays unknown; partial totals show account coverage."]}
    if sources is None:
        _CACHE[ck] = (time.time(), out)
        if key in PERIODS:
            data = {k: v for k, v in _shared().items() if isinstance(v, list) and len(v) == 2 and _valid_hit(v, fingerprint, now, 3900)}
            data[ck] = [time.time(), out]
            _write_cache(data)
    return out


def _shared():
    try:
        d = json.loads(SHARED.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _valid_hit(hit, fingerprint, now, max_age):
    if not isinstance(hit, (list, tuple)) or len(hit) != 2 or not isinstance(hit[1], dict):
        return False
    payload = hit[1]
    at = _num(hit[0])
    return bool(at is not None and 0 <= time.time() - at < max_age and payload.get("schema_version") == SCHEMA_VERSION
                and payload.get("fingerprint") == fingerprint and (payload.get("period") or {}).get("to") == now.date().isoformat())


def _write_cache(data):
    path = None
    try:
        SHARED.parent.mkdir(parents=True, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix=".funnel-", suffix=".tmp", dir=SHARED.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h)
        os.chmod(path, 0o644)  # readable by the read-only MCP connector (2026-10-18); funnel metrics, no secrets
        os.replace(path, SHARED)
    except OSError:
        pass
    finally:
        if path and os.path.exists(path):
            os.unlink(path)


def cached(key):
    """No provider calls; never return old-schema, stale or changed-stage data."""
    now = datetime.now(timezone.utc)
    try:
        per = period(key, today=now.date())
        src = _default_sources()
        fp = _fingerprint(src)
        ck = f"{SCHEMA_VERSION}|{key}|{per['from']}|{per['to']}|{fp}"
        hit = _CACHE.get(ck) or _shared().get(ck)
        if _valid_hit(hit, fp, now, 3900):
            return hit[1]
        if not any(_production(c) and _alive(c) for c in src["campaigns"]):
            return build(key, sources=src, now=now)
    except Exception:
        # A missing/malformed source must not blank the business/HUD projection.
        pass
    return None


def refresh_all():
    for key in PERIODS:
        build(key, max_age=0)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--period", default="30", choices=("7", "30", "all", "custom"))
    ap.add_argument("--from", dest="date_from")
    ap.add_argument("--to", dest="date_to")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps(build(a.period, a.date_from, a.date_to), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
