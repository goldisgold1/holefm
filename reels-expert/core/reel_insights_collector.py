"""On-demand per-Reel Instagram Insights collection through AdsPower.

The source Reel list comes from the authorized Zernio cache.  This collector opens only those exact
URLs in the account's mapped AdsPower profile, reads the owner-only Insights panel, and stores an
evidence record beside the Zernio row.  It never posts, likes, follows, comments, or runs on a timer.

Instagram may expose only a rounded country percentage.  In that case ``us_reach_estimate`` is a
derived value (percentage x same-Reel reach), and that derivation remains explicit in the record.
Missing country data is never treated as zero.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import funnels as F
import reel_lineage as RL
import state as S


ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_ROOT = ROOT / "state" / "reel_insights_evidence"
_COLLECT_LOCK = threading.Lock()

_COUNTRY_HEADINGS = {"countries", "top countries", "top locations", "locations"}
_STOP_HEADINGS = {
    "cities", "top cities", "age range", "gender", "most active times", "followers",
    "non-followers", "profile activity", "interactions", "accounts engaged", "views",
}
_US_NAMES = {"united states", "united states of america", "usa", "u.s.a", "u.s", "us"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _code(url: str) -> str:
    parts = [p for p in str(url or "").split("?")[0].split("/") if p]
    return parts[-1] if parts else "unknown"


def _lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", row).strip() for row in str(text or "").splitlines()
            if re.sub(r"\s+", " ", row).strip()]


def _pct(value: str):
    match = re.fullmatch(r"([0-9]+(?:[.,][0-9]+)?)\s*%", str(value or "").strip())
    if not match:
        return None
    try:
        number = float(match.group(1).replace(",", "."))
    except ValueError:
        return None
    return number if 0 <= number <= 100 else None


def _number(value: str):
    match = re.search(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*([KkMm]?)", str(value or ""))
    if not match:
        return None
    number = float(match.group(1).replace(",", ""))
    number *= {"k": 1_000, "m": 1_000_000}.get(match.group(2).lower(), 1)
    return int(number) if number.is_integer() else number


def _metric_after(text: str, labels: tuple[str, ...]):
    lines = _lines(text)
    for index, row in enumerate(lines):
        lower = row.lower()
        for label in labels:
            label_lower = label.lower()
            if lower == label_lower:
                for candidate in lines[index + 1:index + 4]:
                    value = _number(candidate)
                    if value is not None and "%" not in candidate:
                        return value
            if lower.startswith(label_lower + " "):
                value = _number(row[len(label):])
                if value is not None and "%" not in row[len(label):]:
                    return value
    return None


def country_rows(text: str) -> list[dict]:
    """Parse visible country rows from a Reel Insights panel.

    Instagram has rendered these both as ``United States 42.3%`` and as separate name/percentage
    lines.  Only the country section is considered; an isolated percentage elsewhere is ignored.
    """
    rows = _lines(text)
    start = None
    for index, row in enumerate(rows):
        lower = row.lower().rstrip(":")
        if lower in _COUNTRY_HEADINGS:
            start = index + 1
            break
    if start is None:
        return []

    out: list[dict] = []
    pending_name = None
    for row in rows[start:start + 45]:
        lower = row.lower().rstrip(":")
        if lower in _STOP_HEADINGS:
            break
        same = re.fullmatch(r"(.+?)\s+([0-9]+(?:[.,][0-9]+)?)\s*%", row)
        if same:
            out.append({"name": same.group(1).strip(), "pct": float(same.group(2).replace(",", "."))})
            pending_name = None
        else:
            value = _pct(row)
            if value is not None and pending_name:
                out.append({"name": pending_name, "pct": value})
                pending_name = None
            elif value is None and len(row) <= 80 and not re.search(r"\d", row):
                pending_name = row
        if len(out) >= 12:
            break
    return out


def _us_percentage(rows: list[dict]):
    for row in rows:
        name = re.sub(r"[^a-z ]", "", str(row.get("name") or "").lower()).strip()
        if name in {re.sub(r"[^a-z ]", "", value).strip() for value in _US_NAMES}:
            return row.get("pct")
    return None


def parse_insights_text(text: str) -> dict:
    countries = country_rows(text)
    return {
        "accounts_reached": _metric_after(text, ("Accounts reached", "Reach")),
        "profile_visits": _metric_after(text, ("Profile visits",)),
        "countries": countries,
        "us_pct": _us_percentage(countries),
    }


def _screenshot(page, profile_id: str, url: str) -> tuple[str | None, str | None]:
    folder = EVIDENCE_ROOT / re.sub(r"[^a-zA-Z0-9_.-]+", "_", profile_id) / _code(url)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.strftime('%Y%m%dT%H%M%S')}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return str(path.relative_to(ROOT)).replace("\\", "/"), digest
    except Exception:
        return None, None


def _visible_text(page) -> str:
    try:
        return page.locator("body").inner_text(timeout=10_000)
    except Exception:
        return ""


def _click_view_insights(page) -> bool:
    selectors = [
        'text=/^view insights$/i',
        'a:has-text("View insights")',
        'button:has-text("View insights")',
        '[role="button"]:has-text("View insights")',
    ]
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if locator.count() and locator.last.is_visible():
                locator.last.click(timeout=8_000)
                page.wait_for_timeout(3_000)
                return True
        except Exception:
            continue
    return False


def collect_one(page, profile_id: str, url: str, cached_reel: dict | None = None) -> dict:
    captured_at = _now()
    canonical = RL.canonical_url(url)
    base = {
        "version": 1, "scope": "per_reel", "source": "instagram_insights_adspower",
        "reel_url": canonical, "captured_at": captured_at, "status": "UNSCORED",
        "audience_basis": "accounts_reached", "percentage_is_rounded": True,
    }
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(3_000)
        before = _visible_text(page)
        title = page.title()
        if ("log in" in before.lower() and "view insights" not in before.lower()) or "/accounts/login" in page.url:
            shot, digest = _screenshot(page, profile_id, url)
            return {**base, "status": "LOGIN_REQUIRED", "reason": "Log into Instagram in the mapped AdsPower profile.",
                    "evidence_path": shot, "evidence_sha256": digest}
        if "content is unavailable" in title.lower() or "page isn't available" in before.lower():
            shot, digest = _screenshot(page, profile_id, url)
            return {**base, "status": "REEL_UNAVAILABLE", "reason": "Instagram did not expose this Reel to the current session.",
                    "evidence_path": shot, "evidence_sha256": digest}
        if not _click_view_insights(page):
            shot, digest = _screenshot(page, profile_id, url)
            return {**base, "status": "INSIGHTS_UNAVAILABLE", "reason": "The owner-only View insights control was not visible.",
                    "evidence_path": shot, "evidence_sha256": digest}

        text = _visible_text(page)
        parsed = parse_insights_text(text)
        shot, digest = _screenshot(page, profile_id, url)
        reached = parsed.get("accounts_reached")
        us_pct = parsed.get("us_pct")
        record = {
            **base, **parsed, "captured_at": _now(), "accounts_reached": reached, "organic_us_pct": us_pct,
            "evidence_path": shot, "evidence_sha256": digest,
        }
        if not parsed.get("countries"):
            return {**record, "status": "COUNTRY_NOT_AVAILABLE",
                    "reason": "This Reel Insights panel did not expose a country breakdown."}
        if us_pct is None:
            return {**record, "status": "US_NOT_LISTED",
                    "reason": "United States was not in the visible country rows; it is not treated as zero."}
        if reached in (None, 0):
            return {**record, "status": "REACH_MISSING",
                    "reason": "US percentage was visible, but same-Reel reach was unavailable."}
        estimate = round(float(reached) * float(us_pct) / 100, 4)
        return {
            **record, "status": "COMPLETE", "us_reach_estimate": estimate,
            "derivation": "accounts_reached * rounded_us_percentage / 100",
            "reason": "Per-Reel country evidence captured from Instagram Insights.",
        }
    except Exception as exc:
        shot, digest = _screenshot(page, profile_id, url)
        return {**base, "status": "ERROR", "reason": str(exc)[:300],
                "evidence_path": shot, "evidence_sha256": digest}


def collect_profile(profile_id: str, urls: list[str] | None = None,
                    log: Callable[[str], None] = print) -> dict:
    """Collect selected Zernio Reel URLs with the account's mapped AdsPower session."""
    import adspower as A
    profile = F.profile(profile_id)
    if not profile:
        raise ValueError(f"unknown account {profile_id}")
    mapped = profile.get("adspower_profile")
    if not mapped:
        raise ValueError("account has no AdsPower profile mapping")
    user_id = A.resolve(str(mapped))
    if not user_id:
        raise ValueError(f"AdsPower profile {mapped} was not found")
    cache = S.get_my_reels(profile_id)
    reels = cache.get("reels") or []
    by_url = {RL.canonical_url(row.get("url")): row for row in reels if row.get("url")}
    selected = []
    for value in (urls or list(by_url)):
        canonical = RL.canonical_url(value)
        if canonical and canonical in by_url and canonical not in selected:
            selected.append(canonical)
    if not selected:
        raise ValueError("select at least one Reel imported by Zernio")
    if len(selected) > 25:
        raise ValueError("collect at most 25 Reels in one run")

    results = []
    with _COLLECT_LOCK:
        info = A.start(user_id, headless=False)
        if not info.get("cdp"):
            raise RuntimeError("AdsPower opened without a CDP endpoint")
        pw = A.pw_start()
        browser = pw.chromium.connect_over_cdp(info["cdp"])
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        try:
            for index, url in enumerate(selected, 1):
                log(f"Instagram Insights {index}/{len(selected)} · {_code(url)}")
                result = collect_one(page, profile_id, url, by_url[url])
                by_url[url]["instagram_insights"] = result
                results.append(result)
                log(f"{_code(url)} · {result.get('status')}")
                if index < len(selected):
                    page.wait_for_timeout(3_000)
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass

    S.set_my_reels(profile_id, {
        **cache, "reels": reels, "insights_updated_at": _now(),
        "insights_source": "instagram_insights_adspower",
    })
    counts: dict[str, int] = {}
    for result in results:
        key = str(result.get("status") or "UNKNOWN")
        counts[key] = counts.get(key, 0) + 1
    return {"profile_id": profile_id, "requested": len(selected), "statuses": counts,
            "results": results, "updated_at": _now()}


def open_login(profile_id: str) -> dict:
    """Open the mapped AdsPower profile at Instagram's login page for operator takeover."""
    import adspower as A
    profile = F.profile(profile_id)
    if not profile:
        raise ValueError(f"unknown account {profile_id}")
    mapped = profile.get("adspower_profile")
    if not mapped:
        raise ValueError("account has no AdsPower profile mapping")
    user_id = A.resolve(str(mapped))
    if not user_id:
        raise ValueError(f"AdsPower profile {mapped} was not found")
    info = A.start(user_id, headless=False)
    if not info.get("cdp"):
        raise RuntimeError("AdsPower opened without a CDP endpoint")
    pw = A.pw_start()
    browser = pw.chromium.connect_over_cdp(info["cdp"])
    context = browser.contexts[0] if browser.contexts else browser.new_context()
    page = context.pages[0] if context.pages else context.new_page()
    page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded", timeout=45_000)
    try:
        page.bring_to_front()
    except Exception:
        pass
    pw.stop()
    return {"profile_id": profile_id, "opened": True, "reused": bool(info.get("reused"))}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Collect owner-only per-Reel Instagram Insights")
    parser.add_argument("profile_id")
    parser.add_argument("urls", nargs="*")
    args = parser.parse_args()
    print(json.dumps(collect_profile(args.profile_id, args.urls or None), indent=2, ensure_ascii=False))
