"""Authorized Instagram analytics import for the My Reels dashboard.

This module never opens Instagram or runs a browser scraper.  It reads the operator's connected
professional account through the authenticated Zernio CLI, normalizes Reel metrics, caches them in
``state/my_reels`` and appends the same cumulative values to the existing daily snapshot database.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state as S
import reel_lineage as RL


POST_METRICS = (
    "impressions", "reach", "likes", "comments", "shares", "saves", "clicks", "views",
    "follows", "igReelsAvgWatchTime", "igReelsVideoViewTotalTime", "reelsSkipRate",
    "completionRate", "profileViews", "websiteClicks", "reposts", "videoDurationSeconds",
    "engagementRate", "lastUpdated",
)
ACCOUNT_METRICS = (
    "reach,views,accounts_engaged,total_interactions,comments,likes,saves,shares,replies,"
    "reposts,follows_and_unfollows,profile_links_taps"
)


def _exe() -> str:
    exe = shutil.which("zernio") or shutil.which("zernio.cmd")
    if not exe:
        raise RuntimeError("Zernio CLI is not installed on this machine")
    return exe


def _run_json(args: list[str], timeout: int = 90) -> dict:
    cp = subprocess.run([_exe(), *args], capture_output=True, text=True, timeout=timeout,
                        encoding="utf-8", errors="replace")
    if cp.returncode:
        msg = (cp.stderr or cp.stdout or "Zernio command failed").strip()
        raise RuntimeError(msg[-800:])
    raw = (cp.stdout or "").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        start = raw.find("{")
        if start >= 0:
            try:
                return json.loads(raw[start:])
            except json.JSONDecodeError:
                pass
        raise RuntimeError(f"Zernio returned invalid JSON: {raw[:240]}") from exc


def _normalise_post(post: dict, keep_other: bool = False) -> dict | None:
    url = post.get("platformPostUrl") or ""
    product = str(post.get("mediaProductType") or "").upper()
    other = None
    if product != "REELS" and "/reel/" not in url:
        if not keep_other:
            return None
        # owner 2026-10-22: Stories and carousels count toward the weekly goals (never offered as Reels)
        kind = str(post.get("mediaType") or "").lower()
        other = "story" if product == "STORY" or "story" in kind else "carousel" if "carousel" in kind or "album" in kind else "image"
    platform_row = next((p for p in (post.get("platforms") or [])
                         if p.get("platform") == "instagram"), {})
    metrics = platform_row.get("analytics") or post.get("analytics") or {}
    media = post.get("mediaItems") or []
    video = next((m for m in media if m.get("type") == "video"), {})
    return {
        "id": post.get("_id") or platform_row.get("platformPostId") or url,
        "late_post_id": post.get("latePostId"),   # the scheduled Zernio post id (what Codex gets when it schedules)
        "platform_post_id": platform_row.get("platformPostId"),
        "url": url,
        "published_at": post.get("publishedAt") or post.get("scheduledFor"),
        "caption": post.get("content") or "",
        "thumbnail_url": post.get("thumbnailUrl") or video.get("thumbnail"),
        "media_url": video.get("url"),
        "media_type": other or post.get("mediaType") or "video",
        "is_ai_generated": post.get("isAiGenerated"),
        "metrics": {k: metrics.get(k) for k in POST_METRICS},
        "sync_status": platform_row.get("syncStatus") or post.get("syncStatus"),
        "error": platform_row.get("errorMessage") or post.get("errorMessage"),
    }


def _posts(account_id: str, days: int = 90, keep_other: bool = False) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=max(1, min(int(days), 366)))
    rows: list[dict] = []
    page = 1
    while True:
        data = _run_json([
            "analytics:posts", "--accountId", account_id, "--platform", "instagram",
            "--source", "all", "--from", start.isoformat(), "--to", end.isoformat(),
            "--sortBy", "date", "--order", "desc", "--page", str(page), "--limit", "100",
        ])
        rows.extend(data.get("posts") or [])
        pages = int((data.get("pagination") or {}).get("pages") or 1)
        if page >= pages:
            break
        page += 1
    out = [x for x in (_normalise_post(p, keep_other) for p in rows) if x]
    out.sort(key=lambda r: r.get("published_at") or "", reverse=True)
    return out


def _account(account_id: str, days: int = 30) -> dict:
    until = date.today()
    since = until - timedelta(days=max(1, min(int(days), 90)) - 1)
    data = _run_json([
        "analytics:get-instagram-account-insights", "--accountId", account_id,
        "--metrics", ACCOUNT_METRICS, "--since", since.isoformat(), "--until", until.isoformat(),
        "--metricType", "total_value",
    ])
    return {
        "date_range": data.get("dateRange") or {"since": since.isoformat(), "until": until.isoformat()},
        "metrics": {k: (v or {}).get("total") for k, v in (data.get("metrics") or {}).items()},
        "data_delay": data.get("dataDelay"),
    }


def _daily_record(profile_id: str, reels: list[dict], account: dict) -> dict:
    funnel = S.get_funnel(profile_id) or {}
    reel_metrics = {}
    for reel in reels:
        if not reel.get("url") or reel.get("error"):
            continue
        m = reel.get("metrics") or {}
        reel_metrics[reel["url"]] = {
            "views": m.get("views"), "profile_visits": m.get("profileViews"),
            "reach": m.get("reach"), "likes": m.get("likes"), "comments": m.get("comments"),
            "shares": m.get("shares"), "saves": m.get("saves"), "reposts": m.get("reposts"),
            "engagement_rate": m.get("engagementRate"), "avg_watch_time_ms": m.get("igReelsAvgWatchTime"),
            "total_watch_time_ms": m.get("igReelsVideoViewTotalTime"), "skip_rate": m.get("reelsSkipRate"),
            "website_clicks": m.get("websiteClicks"), "published_at": reel.get("published_at"),
        }
    am = account.get("metrics") or {}
    return {
        "date": date.today().isoformat(), "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "zernio",
        "totals": {k: funnel.get(k) for k in
                   ("link_clicks", "card_clicks", "fanvue_clicks", "subs", "revenue")},
        "reels": reel_metrics,
        "account": {"30": {
            "views": am.get("views"), "accounts_reached": am.get("reach"),
            "accounts_engaged": am.get("accounts_engaged"),
            "interactions": am.get("total_interactions"),
            "profile_links_taps": am.get("profile_links_taps"),
            "follows_and_unfollows": am.get("follows_and_unfollows"),
        }},
    }


def sync_profile(profile: dict, days: int = 90, log=print, enroll: bool = True) -> dict:
    """Refresh one configured profile and return a compact import summary. v166: enroll=False (the scheduled refresh)
    never auto-enrolls new Reels into an open test; only the owner's manual refresh does."""
    profile_id = profile.get("id")
    account_id = profile.get("zernio_account_id")
    if not profile_id or not account_id:
        raise ValueError("profile needs id and zernio_account_id")
    before = S.get_my_reels(profile_id)
    prior_by_url = {RL.canonical_url(row.get("url")): row for row in (before.get("reels") or [])
                    if row.get("url")}
    old_urls = {r.get("url") for r in (before.get("reels") or []) if r.get("url")}
    log(f"Zernio: importing @{profile.get('ig_handle') or profile_id} Reels")
    reels = _posts(account_id, days=days)
    account = _account(account_id, days=30)
    new_reels = [r for r in reels if r.get("url") not in old_urls]
    # Explicit rotation imports are tracking-only. Never enroll them into a
    # pre-existing canonical Qualification Test via the generic new-post feed.
    import reel_schedule as RS
    tracked = [r for b in RS.U.read().get(RS.KEY, []) for r in b["posts"]]
    tracked_ids = {r["post_id"] for r in tracked}
    tracked_urls = {RL.canonical_url(r["post_url"]) for r in tracked if r.get("post_url")}
    enrollment_candidates = [r for r in new_reels if r.get("id") not in tracked_ids and
                             RL.canonical_url(r.get("url")) not in tracked_urls]
    try:
        import funnels
        enrolled = funnels.auto_enroll_new_reels(profile_id, enrollment_candidates) if enroll else []
    except Exception as exc:
        log(f"Zernio: auto-enrollment skipped ({str(exc)[:120]})")
        enrolled = []
    for reel in reels:
        prior = prior_by_url.get(RL.canonical_url(reel.get("url"))) or {}
        if prior.get("instagram_insights"):
            reel["instagram_insights"] = prior["instagram_insights"]
        lineage = RL.get(profile_id, reel.get("url")) if reel.get("url") else None
        reel["lineage"] = lineage
        reel["lineage_status"] = (lineage or {}).get("status") or "unbound"
    payload = S.set_my_reels(profile_id, {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "source": "zernio",
        "account_id": account_id, "handle": profile.get("ig_handle"),
        "account": account, "reels": reels, "error": None,
        "insights_updated_at": before.get("insights_updated_at"),
        "insights_source": before.get("insights_source"),
    })
    S.append_daily(profile_id, _daily_record(profile_id, reels, account))
    log(f"Zernio: {len(reels)} Reels synced · {len(new_reels)} new · {len(enrolled)} test assignments")
    return {"profile_id": profile_id, "reels": len(reels), "new": len(new_reels),
            "enrolled": enrolled, "updated_at": payload.get("updated_at")}


def view(profile_id: str | None = None) -> dict:
    """Dashboard payload, including test membership for every Reel."""
    import funnels
    profs = [funnels.profile(profile_id)] if profile_id else [p for p in funnels.profiles()
                                                               if p.get("zernio_account_id")]
    out = []
    campaigns = S.get_campaigns()
    for prof in [p for p in profs if p]:
        data = S.get_my_reels(prof["id"])
        reels = []
        for reel in data.get("reels") or []:
            lineage = RL.get(prof["id"], reel.get("url")) if reel.get("url") else None
            tests = []
            for camp in campaigns:
                if camp.get("profile_id") != prof["id"]:
                    continue
                for variant in camp.get("variants") or []:
                    if reel.get("url") in (variant.get("reels") or []):
                        tests.append({"id": camp.get("id"), "name": camp.get("name"),
                                      "version": variant.get("version"),
                                      "lineage_bound": bool(lineage and
                                                            lineage.get("test_id") == camp.get("id"))})
            reels.append({**reel, "lineage": lineage,
                          "lineage_status": (lineage or {}).get("status") or "unbound",
                          "tests": tests})
        out.append({"profile": {"id": prof["id"], "label": prof.get("label"),
                                  "handle": prof.get("ig_handle")},
                    **{k: data.get(k) for k in ("updated_at", "source", "account", "error")},
                    "lineage_coverage": RL.coverage(profile_id=prof["id"]), "reels": reels})
    return {"profiles": out, "campaigns": [
        {"id": c.get("id"), "name": c.get("name"), "profile_id": c.get("profile_id"),
         "lineage_coverage": RL.coverage(profile_id=c.get("profile_id"), test_id=c.get("id")),
         "variants": [{"version": v.get("version"), "name": v.get("genotype") or v.get("label")}
                      for v in (c.get("variants") or [])]}
        for c in campaigns if not c.get("archived")
    ]}


_CANDIDATES: dict = {}
_OUTPUT: dict = {}


def output_posts(profile_id: str, days: int = 45) -> dict:
    """Owner 2026-10-22: every Instagram post Zernio has for one account (Reels, Stories, carousels, images) for the weekly
    goals. Read-only, two minutes in memory; the Reels picker keeps using test_candidates (Reels only)."""
    import funnels
    prof = funnels.profile(profile_id) if profile_id else None
    if not prof or not prof.get("zernio_account_id"):
        raise ValueError("this account is not connected to Zernio")
    key = (prof["zernio_account_id"], int(days))
    hit = _OUTPUT.get(key)
    if hit and time.time() - hit[0] < 120:
        return {"profile_id": prof["id"], "posts": hit[1]}
    posts = _posts(prof["zernio_account_id"], days=int(days), keep_other=True)
    _OUTPUT[key] = (time.time(), posts)
    return {"profile_id": prof["id"], "posts": posts}


def test_candidates(profile_id: str, days: int = 90, fresh: bool = False) -> dict:
    """Live Zernio Reels for one account (the Tests page "Assign Reels" picker). Read-only: nothing is written to
    state/my_reels and nothing is enrolled into a test; the list is kept in memory for two minutes."""
    import funnels
    prof = funnels.profile(profile_id) if profile_id else None
    if not prof or not prof.get("zernio_account_id"):
        raise ValueError("this account is not connected to Zernio")
    days = max(7, min(int(days or 90), 366))
    key = (prof["zernio_account_id"], days)
    hit = _CANDIDATES.get(key)
    if hit and not fresh and time.time() - hit[0] < 120:
        stamp, posts = hit
    else:
        posts = _posts(prof["zernio_account_id"], days=days)
        stamp = time.time()
        _CANDIDATES[key] = (stamp, posts)
    return {"profile_id": prof["id"], "account_id": prof["zernio_account_id"], "handle": prof.get("ig_handle"),
            "days": days, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(stamp)), "posts": posts}
