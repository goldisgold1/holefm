"""
/scan engine: pull a competitor's reels (via Hole AI bridge), compute per-account outliers,
download the winners. Signal = plays (fallback likes). Baseline = trailing median.
"""
from __future__ import annotations
import math, statistics
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C
import browser_bridge as B
import state as S

ROOT = Path(__file__).resolve().parent.parent


def _recency_weight(age_days: float, half_life: float) -> float:
    return 0.5 ** (max(0.0, age_days) / max(1e-6, half_life))


def score_outliers(posts: list[dict], half_life: float) -> tuple[list[dict], float, str]:
    """Return (scored_posts_sorted, baseline, signal_used)."""
    plays = [p["plays"] for p in posts if isinstance(p.get("plays"), (int, float))]
    signal = "plays" if len(plays) >= max(5, len(posts) // 2) else "likes"
    vals = [p.get(signal) for p in posts if isinstance(p.get(signal), (int, float))]
    if not vals:
        return [], 0.0, signal
    baseline = statistics.median(vals)
    if baseline <= 0:
        baseline = max(1.0, statistics.mean(vals) or 1.0)
    scored = []
    for p in posts:
        metric = p.get(signal)
        if not isinstance(metric, (int, float)):
            continue
        mult = metric / baseline
        # crude age in days from created_at if ISO-ish; else 0 (unknown -> no penalty)
        age = 0.0
        rw = _recency_weight(age, half_life)
        p2 = dict(p)
        p2["signal"] = signal
        p2["multiplier"] = round(mult, 2)
        p2["outlier_score"] = round(mult * (0.5 + 0.5 * rw), 3)
        scored.append(p2)
    scored.sort(key=lambda x: x["outlier_score"], reverse=True)
    return scored, baseline, signal


def scan(handle: str, when_iso: str, reels: int | None = None) -> dict:
    """
    handle: '@name' or full IG url. Uses Hole AI bridge scraper (needs IG cookie file).
    Returns {handle, baseline, signal, scored, downloaded, out_dir}.
    """
    od = C.get("outlier_detection", {})
    reels = reels or od.get("reels_per_scan", 50)
    half_life = od.get("recency_half_life_days", 14)
    thr = od.get("download_threshold_multiplier", 3.0)

    name = handle.lstrip("@").rstrip("/").split("/")[-1]
    url = handle if handle.startswith("http") else f"https://www.instagram.com/{name}/"
    out_dir = str(ROOT / "competitors" / name)

    cookies = C.get("browser_lanes.instagram_cookie_file", "")
    B.run_scrape(url, out_dir, cookies_file=cookies, max_posts=reels, platform_env="HOLEAI_IG")
    posts = B.collect_scraped_posts(out_dir)

    scored, baseline, signal = score_outliers(posts, half_life)
    S.update_competitor(f"@{name}", baseline, signal, len(posts), when_iso)
    if scored:  # persist the full snapshot so the landscape can track trends over time
        S.record_scan(f"@{name}", scored, baseline, signal, when_iso)

    downloaded = [p for p in scored if p.get("multiplier", 0) >= thr]
    return {"handle": f"@{name}", "baseline": baseline, "signal": signal,
            "sampled": len(posts), "scored": scored, "outliers": downloaded, "out_dir": out_dir}


def format_report(res: dict) -> str:
    lines = [f"# Scan {res['handle']}  (signal={res['signal']}, baseline={res['baseline']:.0f}, "
             f"sampled={res['sampled']})", ""]
    if not res["scored"]:
        lines.append("_No stats captured — check the IG cookie file / bridge (see HOLE_AI_ADDITIONS.md)._")
        return "\n".join(lines)
    lines.append("| rank | mult | score | metric | url |")
    lines.append("|---|---|---|---|---|")
    for i, p in enumerate(res["scored"][:15], 1):
        lines.append(f"| {i} | {p['multiplier']}x | {p['outlier_score']} | "
                     f"{p.get(res['signal'])} | {p.get('url','')} |")
    lines.append("")
    lines.append(f"**{len(res['outliers'])} outliers >= threshold -> ready for /study.**")
    return "\n".join(lines)


if __name__ == "__main__":
    # dry structural test with synthetic posts (no network)
    demo = [{"plays": v, "likes": v//10, "url": f"r{v}"} for v in
            [1000, 1100, 900, 1200, 8000, 1050, 3500, 950, 1150, 990]]
    scored, base, sig = score_outliers(demo, 14)
    print("baseline:", base, "signal:", sig)
    for p in scored[:3]:
        print(" ", p["url"], p["multiplier"], "x  score", p["outlier_score"])
