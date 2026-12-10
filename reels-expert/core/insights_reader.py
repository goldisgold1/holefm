"""Insights reader (owner 2026-10-25): what the Analyst can read without Elle's screenshots.

Per Reel, the hourly read sync already pulls views, reach, shares, saves, skip % and watch time from Zernio. What no API
gives per Reel (Meta returns no country split for any media and no profile visits for Reels) is estimated here, and labelled:
  us_pct_est   the account's engaged audience in the US over the last 7 days (Zernio -> Instagram
               engaged_audience_demographics, country). Account-wide, not per Reel; Instagram needs 100+ engagements in the
               week, below that it is "not measurable" (never 0).
  us_reach_est a Test's summed Reel reach x us_pct_est.
Profile visits per Reel stay manual (screenshot or the logged-in collector, which only Elle runs).
The estimate is advisory: the read and its pass/fail stay on the typed organic US %. State: state/insights_reader.json,
refreshed every 6 hours per account from the autopilot run.

Phone reads (builder H, Nov 28, autopilot wiring Task 1.3): the PC phone reader's per-Reel Insights reads land in
state/phone_metrics.json (core/phone_metrics.py, the only writer). On every run, per account, the newest ICT phone day
(today, else yesterday; older is not used) is added as "phone" {day, us_pct, us_pct_basis, profile_visits, read_at} and
"profile_visits" (that day's growth). Where Zernio gives no US share (not measurable / error), us_pct_est = the phone's
US share, basis "phone_reel_reads", at = the phone read time, and the Zernio answer is kept under "zernio". A Zernio
number is never replaced. Per test: profile_visits_phone = summed latest running totals of the test's own Reels."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "insights_reader.json"
EVERY_H = 6


PHONE_BASIS = "phone_reel_reads"
_ZKEYS = ("us_pct_est", "basis", "why", "engaged_total", "top_countries", "at")
_CODE = re.compile(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{1,64})")


def _ict_today() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")


def _zulu(iso) -> str | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _phone_accounts(d: dict, today: str, store=None) -> None:
    """Per account: the newest phone day (today, else yesterday). Zernio's own answer is restored first, so twice = once."""
    import phone_metrics as PM
    yday = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    days = [(day, PM.for_day(day, store=store)) for day in (today, yday)]
    for a in d["accounts"].values():   # undo the last fill: Zernio's answer back on top, phone fields off
        z = a.pop("zernio", None)
        if a.get("basis") == PHONE_BASIS and isinstance(z, dict):
            for k in _ZKEYS:
                a.pop(k, None)
            a.update(z)
        a.pop("phone", None)
        a.pop("profile_visits", None)
    for acc in sorted({acc for _, m in days for acc in m}):
        day, ph = next((day, m[acc]) for day, m in days if acc in m)
        a = d["accounts"].setdefault(acc, {"us_pct_est": None, "basis": "not_measurable", "why": "no Zernio read for this account"})
        a["phone"] = {"day": day, "us_pct": ph.get("us_pct"), "us_pct_basis": ph.get("us_pct_basis"),
                      "profile_visits": ph.get("profile_visits"), "read_at": ph.get("read_at")}
        a["profile_visits"] = ph.get("profile_visits")
        if a.get("us_pct_est") is None and ph.get("us_pct") is not None:
            a["zernio"] = {k: a.get(k) for k in _ZKEYS if k in a}
            a.update({"us_pct_est": ph["us_pct"], "basis": PHONE_BASIS, "at": _zulu(ph.get("read_at"))})
            a.pop("why", None)


def _phone_tests(d: dict, campaigns, store=None) -> None:
    """Per live test: the summed latest running totals of its own Reels that the phone has read."""
    import phone_metrics as PM
    totals = PM.reel_totals(store=store)
    for t in campaigns or []:
        if not isinstance(t, dict) or t.get("archived") or not t.get("id"):
            continue
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if isinstance(r, dict) and r.get("status") != "removed"]
        codes = {m.group(1) for r in rows for m in [_CODE.search(str(r.get("reel_url") or r.get("url") or ""))] if m}
        got = [totals[c]["total"] for c in sorted(codes) if c in totals and totals[c].get("total") is not None]
        e = d["tests"].get(t["id"])
        if not got and not e:
            continue
        e = d["tests"].setdefault(t["id"], {})
        e["profile_visits_phone"], e["phone_reels_read"] = (sum(got) if got else None), len(got)


def apply_phone(d: dict, today: str | None = None, store=None, campaigns=None) -> dict:
    """Both phone fills on a loaded insights_reader state (pure apart from reading the phone store)."""
    d.setdefault("accounts", {})
    d.setdefault("tests", {})
    _phone_accounts(d, today or _ict_today(), store)
    _phone_tests(d, campaigns, store)
    return d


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


_META = {"success", "accountid", "platform", "metric", "timeframe", "note", "breakdown", "total", "error"}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _country_rows(data) -> list[tuple[str, float]]:
    """Zernio's demographics answer: a {country: n} map or a list of {dimension/key, value} rows (top 45).
    ctrlfix-1107: Zernio answers {"success": true, ..., "demographics": {"country": [{"dimension": "US", "value": 15}, ...]}};
    the old reader skipped "demographics" and counted the boolean "success" as a country (US 0.0% on scarlett.isz.rose)."""
    d = data
    for _ in range(3):
        if isinstance(d, dict) and isinstance(d.get("data"), (dict, list)):
            d = d["data"]
        elif isinstance(d, dict) and isinstance(d.get("demographics"), (dict, list)):
            d = d["demographics"]
        else:
            break
    if isinstance(d, dict):
        d = d.get("country") or d.get("results") or d.get("breakdown") or d.get("values") or d
    if isinstance(d, dict):
        return [(k, float(v)) for k, v in d.items() if _num(v) and str(k).lower() not in _META]
    out = []
    for r in d or []:
        if isinstance(r, dict):
            k = r.get("dimension_value") or r.get("dimension") or r.get("key") or r.get("country") or r.get("name")
            v = r.get("value") if r.get("value") is not None else r.get("count")
            if k is not None and _num(v):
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
    d.pop("phone_error", None)
    try:   # builder H Nov 28: phone reads where Zernio has none (a broken phone store never stops the Zernio read)
        _phone_accounts(d, _ict_today())
    except Exception as exc:  # noqa: BLE001
        d["phone_error"] = str(exc)[:200]
    camps = S.get_campaigns()
    for t in camps:
        if not isinstance(t, dict) or t.get("archived") or t.get("profile_id") not in d["accounts"]:
            continue
        rows = [r for r in ((t.get("qualification_read") or {}).get("rows") or []) if r.get("status") != "removed"]
        a = d["accounts"][t["profile_id"]]
        reach = sum(float(r.get("reach") or 0) for r in rows) or None
        typed = [r.get("us_pct") for r in rows if r.get("us_pct") is not None]
        d["tests"][t["id"]] = {"us_pct_est": a.get("us_pct_est"), "basis": a.get("basis"), "reach": reach,
                               "us_reach_est": round(reach * a["us_pct_est"] / 100) if reach and a.get("us_pct_est") is not None else None,
                               "typed_us_rows": len(typed), "at": a.get("at")}
    try:
        _phone_tests(d, camps)
    except Exception as exc:  # noqa: BLE001
        d["phone_error"] = str(exc)[:200]
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    return d


def summary() -> dict:
    d = _load()
    return {"accounts": {k: {kk: v.get(kk) for kk in ("us_pct_est", "basis", "why", "top_countries", "at", "profile_visits", "phone")}
                         for k, v in d["accounts"].items()},
            "tests": d["tests"], "note": "us_pct_est is account-wide (engaged audience, 7 days) and advisory; where Zernio has none "
                                         "it is the phone reader's Reel reads (basis phone_reel_reads). Profile visits come from "
                                         "the phone reader (profile_visits = that day's growth)."}


if __name__ == "__main__":
    print(json.dumps(run(force=True), indent=1)[:3000])
