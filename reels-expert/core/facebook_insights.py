"""Read-only Facebook Professional Dashboard insights through an AdsPower session.

Facebook exposes account/page aggregates rather than the per-reel Instagram Insights
panel.  This module keeps the same small account shape used by the funnel engine and
stores results by funnel profile id, so two profiles sharing a handle never overwrite
one another.  It never posts, reacts, follows, or changes account settings.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import adspower as A

ROOT = Path(__file__).resolve().parent.parent


def _num(value: str | None):
    if not value:
        return None
    s = str(value).strip().replace("\u202f", "").replace(" ", "")
    m = re.match(r"^([\d,.]+)([KkMm]?)$", s)
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
        n *= {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1)
        return int(n) if n.is_integer() else n
    except ValueError:
        return None


def _after(text: str, label: str, window: int = 100):
    """First number after a label, tolerant of the label being split by whitespace."""
    m = re.search(re.escape(label) + r"\s*([\d,.]+\s*[KkMm]?)", text, re.I)
    return _num(m.group(1)) if m else None


def _pct_after(text: str, label: str):
    m = re.search(re.escape(label) + r"\s*([\d.]+)\s*%", text, re.I)
    return float(m.group(1)) if m else None


def _before(text: str, label: str):
    """Number rendered immediately before a metric caption (the FB dashboard layout)."""
    m = re.search(r"([\d,.]+[ \t]*[KkMm]?)[ \t]+" + re.escape(label) + r"\b", text, re.I)
    return _num(m.group(1)) if m else None


def _line_metric(text: str, label: str):
    """Metric where the caption and number are separate innerText lines."""
    lines = [x.strip().replace("\ufeff", "") for x in text.splitlines()]
    for i, line in enumerate(lines):
        if line.lower() == label.lower():
            for j in (i + 1, i - 1, i + 2, i - 2):
                if 0 <= j < len(lines):
                    n = _num(lines[j])
                    if n is not None:
                        return n
    return None


def _pct_pair(text: str, label: str):
    """Return follower/non-follower percentage pairs from a dashboard body."""
    i = text.lower().find(label.lower())
    if i < 0:
        return None
    tail = text[i:i + 1_000]
    vals = [float(x) for x in re.findall(r"([\d.]+)\s*%", tail)]
    return vals[:2] if len(vals) >= 2 else None


def _rows(text: str, heading: str, stop: tuple[str, ...] = ()) -> list[dict]:
    """Parse simple `label 12.3%` audience rows below a heading."""
    lines = [x.strip() for x in text.splitlines()]
    try:
        start = next(i for i, x in enumerate(lines) if x.lower() == heading.lower())
    except StopIteration:
        return []
    out = []
    for line in lines[start + 1:start + 40]:
        if not line:
            continue
        if any(line.lower().startswith(s.lower()) for s in stop):
            break
        m = re.match(r"^(.+?)\s+([\d.]+)\s*%$", line)
        if m:
            out.append({"name": m.group(1).strip(), "pct": float(m.group(2))})
    return out


def parse_overview(text: str, window_days: int = 28) -> dict:
    """Parse the Home/Overview tab; kept pure for offline tests."""
    views = _before(text, "Views") or _line_metric(text, "Views") or _after(text, "Views")
    interactions = _before(text, "Interactions") or _line_metric(text, "Interactions") or _after(text, "Interactions")
    follows = _before(text, "Net follows") or _line_metric(text, "Net follows") or _after(text, "Net follows")
    pairs = _pct_pair(text, "By audience") or _pct_pair(text, "Followers")
    # The dashboard's first pair is normally non-followers then followers.
    nonfollowers = pairs[0] if pairs else None
    followers = pairs[1] if pairs else None
    return {
        "views": views,
        "interactions": interactions,
        "net_follows": follows,
        "views_from_non_followers_pct": nonfollowers,
        "views_from_followers_pct": followers,
        "timeframe_days": window_days,
    }


def parse_views(text: str, overview: dict | None = None) -> dict:
    """Parse the Views tab, including the reel mix and viewer counts."""
    overview = overview or {}
    out = {
        # The Views tab sometimes omits the aggregate and starts at 3-second views;
        # prefer the overview total so that value is never mistaken for a sub-metric.
        "views": _before(text, "Views") or overview.get("views") or _line_metric(text, "Views"),
        "viewers": _before(text, "Viewers") or _line_metric(text, "Viewers") or _after(text, "Viewers"),
        "three_second_views": _before(text, "3-second views") or _line_metric(text, "3-second views") or _after(text, "3-second views") or _line_metric(text, "3 sec views"),
        "one_minute_views": _before(text, "1-minute views") or _line_metric(text, "1-minute views") or _after(text, "1-minute views") or _line_metric(text, "1 min views"),
        "views_from_non_followers_pct": _pct_after(text, "Non-followers") or overview.get("views_from_non_followers_pct"),
        "views_from_followers_pct": _pct_after(text, "Followers") or overview.get("views_from_followers_pct"),
    }
    reel = re.search(r"Reels\s*([\d.]+)\s*%", text, re.I)
    if reel:
        out["reel_mix_pct"] = float(reel.group(1))
    return out


def parse_interactions(text: str, overview: dict | None = None) -> dict:
    overview = overview or {}
    reactions = _before(text, "Reactions") or _line_metric(text, "Reactions") or _after(text, "Reactions")
    comments = _before(text, "Comments") or _line_metric(text, "Comments") or _after(text, "Comments")
    shares = _before(text, "Shares") or _line_metric(text, "Shares") or _after(text, "Shares")
    return {
        "interactions": _before(text, "Interactions") or _line_metric(text, "Interactions") or _after(text, "Interactions") or overview.get("interactions"),
        "reactions": reactions,
        "comments": comments,
        "shares": shares,
    }


def parse_audience(text: str) -> dict:
    countries = _rows(text, "Countries", ("Age", "Cities", "Gender", "Top locations"))
    ages = _rows(text, "Age", ("Countries", "Cities", "Gender", "Top locations"))
    # On some professional profiles Facebook places a 28-day "Visits" card in
    # Audience overview. It is the closest equivalent to IG profile visits. Other
    # profiles omit the card entirely, so keep the value nullable.
    visits = _before(text, "Visits") or _line_metric(text, "Visits")
    return {
        "total_followers": _after(text, "Total followers"),
        "net_follows": _after(text, "Net follows"),
        "unfollows": _after(text, "Unfollows"),
        "profile_visits": visits,
        "profile_visits_note": ("Facebook Audience overview Visits (28-day window)." if visits is not None
                                 else "Facebook did not expose a Visits card for this profile/window."),
        "countries": countries[:7],
        "age": ages[:7],
        "top_country": countries[0]["name"] if countries else None,
        "top_age": max(ages, key=lambda x: x["pct"])["name"] if ages else None,
    }


def _open(profile_id: str):
    info = A.start(profile_id)
    pw = A.pw_start()
    browser = pw.chromium.connect_over_cdp(info["cdp"])
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return pw, browser, page


def _goto(page, url: str):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45_000)
    except Exception:
        # FB occasionally leaves the dashboard shell visible while the insights
        # route finishes.  Give that same read-only page a chance to settle.
        page.wait_for_timeout(8_000)
    page.wait_for_timeout(3_000)
    body = page.inner_text("body")
    if len(body) < 180 or "Professional dashboard" not in body:
        page.wait_for_timeout(8_000)
        body = page.inner_text("body")
    return body


def scan(profile_id: str, profile_cfg: dict, window_days: int = 28, when_iso: str = "") -> dict:
    """Capture one Facebook profile's Professional Dashboard aggregates."""
    urls = {
        "overview": "https://www.facebook.com/professional_dashboard/overview/",
        "views": "https://www.facebook.com/professional_dashboard/profile_insights/views/?date_range=LAST_28D",
        "interactions": "https://www.facebook.com/professional_dashboard/profile_insights/interactions/?date_range=LAST_28D",
        "audience": "https://www.facebook.com/professional_dashboard/profile_insights/audience/?date_range=LAST_28D",
    }
    pw = browser = None
    bodies = {}
    try:
        pw, browser, page = _open(profile_cfg.get("adspower_profile") or profile_id)
        for key, url in urls.items():
            try:
                bodies[key] = _goto(page, url)
            except Exception as exc:
                bodies[key] = ""
                bodies[key + "_error"] = str(exc)[:160]
            time.sleep(2.0)
    finally:
        try:
            if browser:
                browser.close()
            if pw:
                pw.stop()
        except Exception:
            pass
    overview = parse_overview(bodies.get("overview", ""), window_days)
    views = parse_views(bodies.get("views", ""), overview)
    interactions = parse_interactions(bodies.get("interactions", ""), overview)
    audience = parse_audience(bodies.get("audience", ""))
    total_views = views.get("views") or overview.get("views")
    total_interactions = interactions.get("interactions") or overview.get("interactions")
    result = {
        "profile_id": profile_id,
        "platform": "facebook",
        "page_id": profile_cfg.get("fb_page_id"),
        "label": profile_cfg.get("label"),
        "when": when_iso or time.strftime("%Y-%m-%dT%H:%M:%S"),
        "window_days": window_days,
        "account": {
            **overview, **views, **interactions, **audience,
            "views": total_views, "interactions": total_interactions,
            # Audience tab repeats a different (often lifetime) net-follows figure;
            # the funnel uses the selected-window overview value.
            "net_follows": overview.get("net_follows") or audience.get("net_follows"),
            "profile_visits": audience.get("profile_visits"),
            "profile_visits_note": audience.get("profile_visits_note") or "Facebook did not expose a Visits card for this profile/window.",
            "engagement_rate": round(100 * total_interactions / total_views, 2) if total_views and total_interactions is not None else None,
        },
        "reels": [],
        "errors": {k[:-6]: v for k, v in bodies.items() if k.endswith("_error")},
    }
    _store(profile_id, result)
    return result


def _store(profile_id: str, result: dict):
    d = ROOT / "state" / "facebook_insights" / profile_id
    d.mkdir(parents=True, exist_ok=True)
    ts = result["when"].replace(":", "").replace("-", "")
    # A transient FB shell/timeout must not erase the last good dashboard read.
    # Merge missing account fields from the previous latest snapshot.
    latest = d / "latest.json"
    if latest.exists():
        try:
            old = json.loads(latest.read_text(encoding="utf-8"))
            old_a, new_a = old.get("account", {}) or {}, result.get("account", {}) or {}
            for key, value in old_a.items():
                if new_a.get(key) is None and value is not None:
                    new_a[key] = value
            result["account"] = new_a
        except Exception:
            pass
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    (d / f"{ts}.json").write_text(payload, encoding="utf-8")
    (d / "latest.json").write_text(payload, encoding="utf-8")


def latest_scan(profile_id: str) -> dict | None:
    p = ROOT / "state" / "facebook_insights" / profile_id / "latest.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


if __name__ == "__main__":
    import config_loader as _cfg
    profiles = {p.get("id"): p for p in (_cfg.get("funnels.profiles", []) or [])}
    wanted = os.environ.get("FACEBOOK_PROFILE")
    for _pid in ((wanted,) if wanted else ("fb_2", "fb_3")):
        _res = scan(_pid, profiles[_pid], window_days=28)
        _a = _res.get("account", {})
        print(_pid, _a.get("views"), _a.get("interactions"), _a.get("engagement_rate"), _a.get("total_followers"), _res.get("errors"))
