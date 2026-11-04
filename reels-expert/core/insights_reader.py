"""Insights reader (owner 2026-10-25): what the Analyst can read without Elle's screenshots.

Per Reel, the hourly read sync already pulls views, reach, shares, saves, skip % and watch time from Zernio. What no API
gives per Reel (Meta returns no country split for any media and no profile visits for Reels) is estimated here, and labelled:
  us_pct_est   the account's engaged audience in the US over the last 7 days (Zernio -> Instagram
               engaged_audience_demographics, country). Account-wide, not per Reel; Instagram needs 100+ engagements in the
               week, below that it is "not measurable" (never 0).
  us_reach_est a Test's summed Reel reach x us_pct_est.
Profile visits per Reel stay manual (screenshot or the logged-in collector, which only Elle runs).
The estimate is advisory: the read and its pass/fail stay on the typed organic US %. State: state/insights_reader.json,
refreshed every 6 hours per account from the autopilot run."""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "insights_reader.json"
EVERY_H = 6


def _load() -> dict:
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"accounts": {}, "tests": {}}


def us_share(zernio_account_id: str, run=None) -> dict:
    """US share of the engaged audience this week, or why it is not measurable."""
    import zernio_insights as Z
    run = run or Z._run_json
    try:
        data = run(["analytics:get-instagram-demographics", "--accountId", zernio_account_id, "--metric",
                    "engaged_audience_demographics", "--breakdown", "country", "--timeframe", "this_week"])
    except Exception as exc:
        msg = str(exc)
        if "Not enough users" in msg or "not enough" in msg.lower():
            return {"us_pct_est": None, "basis": "not_measurable", "why": "Instagram needs 100+ engagements this week"}
        return {"us_pct_est": None, "basis": "error", "why": msg[:200]}
    rows = _country_rows(data)
    total = sum(v for _, v in rows)
    if not total:
        return {"us_pct_est": None, "basis": "not_measurable", "why": "no country data returned"}
    us = sum(v for k, v in rows if str(k).upper() in ("US", "UNITED STATES"))
    return {"us_pct_est": round(us / total * 100, 1), "basis": "account_engaged_audience_7d", "engaged_total": total,
            "top_countries": [{"country": k, "share_pct": round(v / total * 100, 1)} for k, v in sorted(rows, key=lambda x: -x[1])[:5]]}


def _country_rows(data) -> list[tuple[str, float]]:
    """Zernio's demographics answer: a {country: n} map or a list of {dimension/key, value} rows (top 45)."""
    d = data.get("data") if isinstance(data, dict) and isinstance(data.get("data"), (dict, list)) else data
    if isinstance(d, dict):
        d = d.get("country") or d.get("results") or d.get("breakdown") or d.get("values") or d
    if isinstance(d, dict):
        return [(k, float(v)) for k, v in d.items() if isinstance(v, (int, float))]
    out = []
    for r in d or []:
        if isinstance(r, dict):
            k = r.get("dimension_value") or r.get("key") or r.get("country") or r.get("name")
            v = r.get("value") or r.get("count")
            if k is not None and isinstance(v, (int, float)):
                out.append((k, float(v)))
    return out


def run(force: bool = False, run_cli=None) -> dict:
    import state as S
    d = _load()
    posts = json.loads((ROOT / "state" / "reel_posts.json").read_text(encoding="utf-8")).get("posts") or []
    accts = {}
    for p in posts:
        if p.get("profile_id") and p.get("zernio_account_id") and p.get("status") == "published":
            accts[p["profile_id"]] = p["zernio_account_id"]
    now = time.time()
    for pid, zid in accts.items():
        prev = d["accounts"].get(pid) or {}
        if not force and now - float(prev.get("ts") or 0) < EVERY_H * 3600:
            continue
        d["accounts"][pid] = {**us_share(zid, run_cli), "ts": now, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    for t in S.get_campaigns():
        if not isinstance(t, dict) or t.get("archived") or t.get("profile_id") not in d["accounts"]:
            continue
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        a = d["accounts"][t["profile_id"]]
        reach = sum(float(r.get("reach") or 0) for r in rows) or None
        typed = [r.get("us_pct") for r in rows if r.get("us_pct") is not None]
        d["tests"][t["id"]] = {"us_pct_est": a.get("us_pct_est"), "basis": a.get("basis"), "reach": reach,
                               "us_reach_est": round(reach * a["us_pct_est"] / 100) if reach and a.get("us_pct_est") is not None else None,
                               "typed_us_rows": len(typed), "at": a.get("at")}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    return d


def summary() -> dict:
    d = _load()
    return {"accounts": {k: {kk: v.get(kk) for kk in ("us_pct_est", "basis", "why", "top_countries", "at")} for k, v in d["accounts"].items()},
            "tests": d["tests"], "note": "us_pct_est is account-wide (engaged audience, 7 days) and advisory; profile visits per "
                                         "Reel have no API (manual)."}


if __name__ == "__main__":
    print(json.dumps(run(force=True), indent=1)[:3000])
