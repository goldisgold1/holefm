"""
Scrape cadence — decides WHAT to scrape WHEN for our own profiles, so the daily database stays
continuous (no gaps) without hammering Instagram.

Rules (all for OUR OWN profiles; market intelligence has its own 90-day cap elsewhere):
  • A reel assigned to a campaign that has NOT ended  -> scraped EVERY day (still being pushed + measured).
  • Any other reel < max_age_days                     -> scraped WEEKLY (the wide scrape).
  • Once a week a WIDE scrape covers the recent-7-day reels + refreshes previously-scraped reels + the
    account professional dashboard (at the configured timeframes).
  • Anything past max_age_days (default 90)            -> FROZEN, never scraped again (done being pushed).

`plan()` is pure (no I/O) so it is unit-testable. `run_daily()` wires it to the live insights scraper.
"""
from __future__ import annotations
from datetime import date
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import state as S
import funnels as F


def _d(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _diff(a, b):
    """days between two ISO date strings a-b (None if either missing)."""
    da, db = _d(a), _d(b)
    return (da - db).days if da and db else None


def _days_since(today, past, big=10 ** 6):
    """Whole days from `past` to `today`; `big` when past is missing/unparseable (= 'never', so due).
    NOTE: returns 0 correctly for same-day (unlike `x or default`, since 0 is falsy)."""
    d = _diff(today, past)
    return big if d is None else d


# ---------------- which reels are "campaign-active" ----------------
def active_campaign_reels(today: str | None = None) -> set:
    """URLs assigned to any campaign that is NOT archived and NOT past its end date."""
    today = today or date.today().isoformat()
    urls = set()
    for c in S.get_campaigns():
        if c.get("archived"):
            continue
        end = c.get("end")
        ended = bool(end) and _d(end) is not None and _d(end) < _d(today)
        if ended:
            continue
        for v in c.get("variants", []):
            for u in (v.get("reels", []) or []):
                urls.add(u)
    return urls


# ---------------- pure planner ----------------
def plan(today: str, reels_meta: list[dict], campaign_reels: set, scrape_log: dict, cfg: dict | None = None) -> dict:
    """Decide today's scrape set.
    reels_meta: [{url, age_days}]  · campaign_reels: set of urls in an active campaign
    scrape_log: {last_wide, last_account, reels:{url:{last}}}
    -> {account: bool, reels:[{url,reason}], skipped:[{url,reason}]}"""
    cfg = cfg or {}
    max_age = cfg.get("own_max_age_days", C.get("scrape.own_max_age_days", 90))
    wide_every = cfg.get("wide_every_days", C.get("scrape.wide_every_days", 7))
    logreels = (scrape_log or {}).get("reels", {})

    wide_due = _days_since(today, scrape_log.get("last_wide")) >= wide_every
    account_due = _days_since(today, scrape_log.get("last_account")) >= wide_every

    reels, skipped = [], []
    for m in reels_meta:
        url, age = m.get("url"), m.get("age_days")
        last = (logreels.get(url, {}) or {}).get("last")
        if age is not None and age > max_age:
            skipped.append({"url": url, "reason": f"aged out (>{max_age}d) — frozen"})
        elif url in campaign_reels:
            if _days_since(today, last) >= 1:
                reels.append({"url": url, "reason": "campaign-daily"})
            else:
                skipped.append({"url": url, "reason": "campaign — already scraped today"})
        else:
            # non-campaign: only on the weekly wide day, and only if due for a refresh
            due = _days_since(today, last) >= wide_every
            if wide_due and due:
                reels.append({"url": url, "reason": "weekly-wide" if last is None else "weekly-refresh"})
            else:
                skipped.append({"url": url, "reason": "not due (weekly cadence)"})
    return {"account": account_due, "account_timeframes": cfg.get("account_timeframes",
            C.get("scrape.account_timeframes", [7, 14, 30])), "wide": wide_due,
            "reels": reels, "skipped": skipped}


# ---------------- live runner (drives insights + logs) ----------------
def run_daily(profile_id: str, log=print) -> dict:
    """Enumerate the profile's recent reels, plan today's scrape, scrape the due ones + (weekly) the
    account dashboard, and record everything into the daily database + scrape log. Best-effort —
    whatever the browser can read is logged; the rest of the cadence is unaffected."""
    prof = F.profile(profile_id)
    if not prof:
        raise ValueError(f"unknown profile {profile_id}")
    today = date.today().isoformat()

    # Facebook Professional Dashboard is aggregate-only (no Instagram-style grid/reel
    # permalink insights).  Capture its read-only 28-day account snapshot and let the
    # funnel fall back to that latest scan for every selected window.
    if prof.get("platform") == "facebook":
        try:
            import facebook_insights
            res = facebook_insights.scan(profile_id, prof, window_days=28)
            account = res.get("account", {}) or {}
            fn = S.get_funnel(profile_id) or {}
            rec = {"date": today, "when": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
                   "totals": {m: fn.get(m) for m in F.BELOW_FOLD},
                   "reels": {}, "account": {"28": account}}
            S.append_daily(profile_id, rec)
            slog = S.get_scrape_log(profile_id)
            slog["last_account"] = today
            S.set_scrape_log(profile_id, slog)
            log(f"facebook account captured: {account.get('views')} views · {account.get('interactions')} interactions")
            return {"date": today, "scraped": 0, "skipped": 0, "account": True, "platform": "facebook"}
        except Exception as e:
            log(f"facebook cadence: browser unavailable ({str(e)[:120]})")
            return {"error": str(e)[:120], "platform": "facebook"}

    handle = prof.get("ig_handle", "")
    import insights
    slog = S.get_scrape_log(profile_id)
    camp_urls = active_campaign_reels(today)

    # enumerate recent reels + ages (open the browser once)
    reels_meta, page_ctx = [], None
    account_by_tf = {}
    try:
        user_id = __import__("adspower").resolve(prof.get("adspower_profile") or handle)
        pw, browser, page = insights._open(user_id)
        page_ctx = (pw, browser)
        insights._warmup(page)
        # account dashboard at each timeframe (all <= 90)
        tfs = C.get("scrape.account_timeframes", [7, 14, 30])
        pl = plan(today, [], camp_urls, slog)
        if pl["account"]:
            for tf in tfs:
                if tf <= C.get("scrape.own_max_age_days", 90):
                    account_by_tf[str(tf)] = insights.parse_account(page, timeframe_days=tf)
                    insights._pause(page, "between_content_s", (4, 9))
            log(f"account dashboard captured at {list(account_by_tf)} day timeframes")
        # reel enumeration
        links = insights.recent_content(page, handle.lstrip("@"), C.get("insights.max_content_cap", 25))
        for url in links:
            r = insights.parse_content(page, url)
            reels_meta.append({"url": url, "age_days": r.get("age_days"), "_r": r})
    except Exception as e:
        log(f"cadence: browser unavailable ({str(e)[:80]}) — nothing scraped this run")
        return {"error": str(e)[:120]}
    finally:
        if page_ctx:
            try:
                page_ctx[1].close(); page_ctx[0].stop()
            except Exception:
                pass

    pl = plan(today, reels_meta, camp_urls, slog)
    due = {d["url"]: d["reason"] for d in pl["reels"]}
    reel_stats = {}
    for m in reels_meta:
        if m["url"] in due:
            r = m["_r"]
            reel_stats[m["url"]] = {"views": r.get("views"), "profile_visits": r.get("profile_visits")}
            S.mark_scraped(profile_id, m["url"], today)
            log(f"  scraped {m['url'][-14:]} ({due[m['url']]}): views {r.get('views')} · visits {r.get('profile_visits')}")
    for sk in pl["skipped"]:
        log(f"  skip {sk['url'][-14:]}: {sk['reason']}")

    # persist: daily cumulative snapshot (below-fold from funnel store) + per-reel + account timeframes
    fn = S.get_funnel(profile_id) or {}
    rec = {"date": today, "when": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
           "totals": {m: fn.get(m) for m in F.BELOW_FOLD},
           "reels": reel_stats, "account": account_by_tf}
    S.append_daily(profile_id, rec)
    slog["last_wide"] = today if pl["wide"] else slog.get("last_wide")
    slog["last_account"] = today if pl["account"] and account_by_tf else slog.get("last_account")
    S.set_scrape_log(profile_id, slog)
    log(f"logged {today}: {len(reel_stats)} reels, account tf {list(account_by_tf)}")
    return {"date": today, "scraped": len(reel_stats), "skipped": len(pl["skipped"]), "account": bool(account_by_tf)}


if __name__ == "__main__":
    for p in F.profiles():
        print(run_daily(p["id"], log=print))
