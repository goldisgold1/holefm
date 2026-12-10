"""account_funnel (loop-1110 Phase 4): the steps after a view, PER ACCOUNT.

Vincent 2026-11-10 ("implement all"; and on positioning: "do we test each positioning in an account?"). Money and links trace to
the account only (his rule of 2026-11-09), so the account is the unit. Until now the back-plan had one total for all accounts
(back_plan.link_week), so two accounts could not be compared.

Per account, last DAYS days:
  views            sum of the newest read of each Reel published in the window (state/zernio_reel_reads.json); None = not read
  link_visits      bridge link page visits            (linkpage/state/analytics.sqlite, read-only)
  link_taps        taps from the bridge page to the paid page
  visit_rate_pct   link_visits / views; None under MIN_VIEWS views (too few to tell is not 0%)
  us_share_pct     US visits / link visits; None under MIN_VISITS visits
  profile_visits_pct  Instagram profile visits / views; None while every read says 0 (Zernio gives 0; the Pixel read is the
                      real number and Vincent has not launched it). Never shown as 0%.
  net, fans        Stacked NET traced to the account, all time (state/stacked_net.json)
A number that cannot be read is None with a reason in "why", never 0. Read-only; back_plan stores the result in its own record
(no second home). Run: python -m core.account_funnel"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("AF_STATE_DIR") or ROOT / "state")
LINK_DB = os.environ.get("AF_LINK_DB") or ("file:" + str(ROOT / "linkpage" / "state" / "analytics.sqlite") + "?mode=ro")
ICT = timezone(timedelta(hours=7))
DAYS = 30          # TARGET: one month, the same window as the 30-day niche check
MIN_VIEWS = 1000   # TARGET: under this a rate is noise
MIN_VISITS = 20    # TARGET: under this a US share is noise


def _load(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _links(now: datetime, days: int):
    """{account_id: (visits, taps, us_visits)} or None when the file cannot be read."""
    try:
        db = sqlite3.connect(LINK_DB, uri=True, timeout=5)
        try:
            since = (now.astimezone(ICT).date() - timedelta(days=days)).isoformat()
            rows = db.execute("select account_id, coalesce(sum(visits),0), coalesce(sum(clicks),0),"
                              " coalesce(sum(case when upper(country)='US' then visits else 0 end),0)"
                              " from daily_counts where day >= ? group by 1", (since,)).fetchall()
        finally:
            db.close()
        return {a: (int(v), int(c), int(u)) for a, v, c, u in rows}
    except Exception:  # noqa: BLE001
        return None


def _views(now: datetime, days: int) -> dict:
    """{account_id: {"reels": n, "views": sum, "profile": sum of non-zero profile visits or None}}"""
    out = {}
    for acct, rows in (_load("zernio_reel_reads.json", {}) or {}).items():
        n = views = prof = 0
        for r in (rows or {}).values():
            pub = _ts((r or {}).get("published_at"))
            lat = (r or {}).get("latest") or {}
            if not pub or now - pub > timedelta(days=days) or lat.get("views") is None:
                continue
            n += 1
            views += int(lat.get("views") or 0)
            prof += int(lat.get("profileViews") or 0)
        if n:
            out[acct] = {"reels": n, "views": views, "profile": prof or None}
    return out


def _pct(a, b, digits=2):
    return round(100.0 * a / b, digits) if b else None


def build(now: datetime | None = None, days: int = DAYS) -> dict:
    now = now or datetime.now(timezone.utc)
    links = _links(now, days)
    views = _views(now, days)
    checks = (_load("account_checks.json", {}) or {}).get("accounts") or {}
    net = {a.get("account_id"): a for a in (_load("stacked_net.json", {}) or {}).get("by_account") or [] if a.get("account_id")}
    ids = sorted(set(views) | set(links or {}) | set(net) | {p for p, a in checks.items() if a.get("zernio_connected")})
    accounts = []
    for a in ids:
        v = views.get(a)
        l = (links or {}).get(a) if links is not None else None
        why = []
        vw = v["views"] if v else None
        visits, taps, us = (l if l else ((0, 0, 0) if links is not None else (None, None, None)))
        if v is None:
            why.append("views not read for this account")
        if links is None:
            why.append("link file not readable")
        rate = None
        if vw is not None and visits is not None:
            if vw >= MIN_VIEWS:
                rate = _pct(visits, vw)
            else:
                why.append(f"too few views to tell ({vw} of {MIN_VIEWS})")
        us_share = None
        if visits is not None:
            if visits >= MIN_VISITS:
                us_share = _pct(us, visits, 0)
            elif visits:
                why.append(f"too few link visits for a US share ({visits} of {MIN_VISITS})")
        prof = _pct(v["profile"], vw) if v and v.get("profile") and vw and vw >= MIN_VIEWS else None
        if v and not v.get("profile"):
            why.append("profile visits not measured (every read says 0; the Pixel read is the real number)")
        n = net.get(a) or {}
        accounts.append({"account_id": a, "handle": (checks.get(a) or {}).get("handle") or n.get("account") or a,
                         "reels": v["reels"] if v else None, "views": vw, "link_visits": visits, "link_taps": taps,
                         "visit_rate_pct": rate, "us_share_pct": us_share, "profile_visits_pct": prof,
                         "net_all_time": n.get("net"), "fans_all_time": n.get("fans"), "why": why})
    read = sorted([x for x in accounts if x["visit_rate_pct"] is not None], key=lambda x: -x["visit_rate_pct"])
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": days, "accounts": accounts,
            "comparable": [x["account_id"] for x in read],
            "note": ("Link visits per view is the stand-in for profile visits per view until the Pixel read runs."
                     f" A rate needs {MIN_VIEWS}+ views; a US share needs {MIN_VISITS}+ link visits."),
            "ok": links is not None}


if __name__ == "__main__":
    d = build()
    print(d["note"])
    for x in d["accounts"]:
        print(f"{x['handle']:<28} reels {x['reels']} views {x['views']} visits {x['link_visits']} taps {x['link_taps']}"
              f" rate {x['visit_rate_pct']} US {x['us_share_pct']} profile {x['profile_visits_pct']} net {x['net_all_time']}"
              + ("  | " + "; ".join(x["why"]) if x["why"] else ""))
