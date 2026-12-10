"""Calendar-month Stacked NET (Vincent 2026-11-05, COS Secretary 2 brief "NET must count the calendar month").

Before this, every NET number (money check, margin, cost per $1 NET, R7, the goals banner) was Stacked's analytics
period=month, which is a ROLLING 30 days: on Nov 5 "NET this month" showed $682.07, mostly October money.

Here NET for a period = the sum of netCreatorUnitAmount / 100 over Stacked transactions with status "succeeded" and
occurredAt inside the period, every linked creator, every page (read helper /net_period, official Stacked API).
Month boundaries are Vincent's time, ICT (UTC+7; the server's tz database spells it Asia/Bangkok, same offset as
Asia/Saigon).

state/stacked_month.json keeps one row per month (closed months are final) and the rolling 30 days by transactions,
refreshed hourly by reels-stacked-month.timer (and on demand). Read only: no rule, cap, mode or mapping changes here.

    python core/stacked_month.py          refresh and print the current month
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "state" / "stacked_month.json"
HELPER = "http://127.0.0.1:8798/net_period"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
ICT = ZoneInfo("Asia/Bangkok")
TZ_LABEL = "ICT (UTC+7)"
LABEL = "Stacked, calendar month"
FIRST_MONTH = "2026-08"  # the first month with Stacked sales
RANGE_TTL = 3600  # live reads for periods that are not whole months (weeks, odd custom dates)


def _now() -> datetime:
    return datetime.now(ICT)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ict_text(d: datetime) -> str:
    return d.astimezone(ICT).strftime("%b %-d %H:%M ICT")


def month_bounds(key: str) -> tuple[datetime, datetime]:
    y, m = (int(x) for x in key.split("-"))
    s = datetime(y, m, 1, tzinfo=ICT)
    e = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=ICT)
    return s, e


def _months(first: str, last: str) -> list[str]:
    out, k = [], first
    while k <= last:
        out.append(k)
        y, m = (int(x) for x in k.split("-"))
        k = f"{y + (m == 12)}-{m % 12 + 1:02d}"
    return out


def fetch(start: datetime, end: datetime) -> dict:
    """Succeeded Stacked transactions in [start, end): net, count, by type, the transactions (no fan ids)."""
    q = urllib.parse.urlencode({"start": _iso(start), "end": _iso(end)})
    req = urllib.request.Request(f"{HELPER}?{q}", headers={"x-stacked-read-token": TOKEN.read_text().strip()})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read())
    tx = [t for c in d.get("creators") or [] for t in c.get("transactions") or []]
    by_type: dict = {}
    for t in tx:
        by_type[t["type"]] = round(by_type.get(t["type"], 0) + float(t["net"] or 0), 2)
    return {"net": round(sum(float(t["net"] or 0) for t in tx), 2), "count": len(tx), "by_type": by_type,
            "capped": any(c.get("transactionsCapped") for c in d.get("creators") or []),
            "transactions": sorted(({"at": t["at"], "type": t["type"], "net": t["net"], "id": t.get("id")} for t in tx),
                                   key=lambda t: t["at"]),
            "read_at": d.get("at") or _iso(datetime.now(timezone.utc))}


def load() -> dict:
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o644)
    tmp.replace(OUT)


def refresh() -> dict:
    """Reads the current month, any month not yet closed, and the last 30 days. Closed months are read once more
    after they end and then kept."""
    now = _now()
    d = load()
    months = d.setdefault("months", {})
    for k in _months(FIRST_MONTH, now.strftime("%Y-%m")):
        s, e = month_bounds(k)
        if (months.get(k) or {}).get("complete"):
            continue
        r = fetch(s, min(e, now))
        months[k] = {"net": r["net"], "count": r["count"], "by_type": r["by_type"], "capped": r["capped"],
                     "transactions": r["transactions"][-60:], "from": _iso(s), "through": _iso(min(e, now)),
                     "read_at": r["read_at"], "read_ict": _ict_text(now), "complete": e <= now}
    r30 = fetch(now - timedelta(days=30), now)
    d.update(label=LABEL, tz=TZ_LABEL, read_at=_iso(now), read_ict=_ict_text(now),
             rule="NET = sum of netCreatorUnitAmount/100 over succeeded Stacked transactions with occurredAt in the "
                  "period; months by ICT",
             source="Stacked API (official) via the read helper /net_period",
             rolling_30d={"net": r30["net"], "count": r30["count"], "by_type": r30["by_type"],
                          "label": "last 30 days (Stacked transactions)", "read_ict": _ict_text(now)})
    d.setdefault("ranges", {})
    _save(d)
    return d


def current(d: dict | None = None) -> dict:
    """This month's row plus where it came from, for the banner and the money check."""
    d = d if d is not None else load()
    key = _now().strftime("%Y-%m")
    row = (d.get("months") or {}).get(key) or {}
    return {"month": key, "net": row.get("net"), "count": row.get("count"), "by_type": row.get("by_type"),
            "read_ict": row.get("read_ict") or d.get("read_ict"), "label": LABEL, "tz": TZ_LABEL,
            "rolling_30d": (d.get("rolling_30d") or {}).get("net")}


def net_between(s: datetime, e: datetime, now: datetime | None = None) -> tuple[float | None, str | None]:
    """NET from s to min(e, now). Whole ICT months come from the hourly rows; other spans are read live (kept an hour)."""
    now = now or _now()
    if s > now:
        return None, "not started"
    end = min(e, now)
    d = load()
    months = d.get("months") or {}
    s_i, e_i = s.astimezone(ICT), e.astimezone(ICT)
    aligned = s_i.day == 1 and s_i.hour == 0 and s_i.minute == 0 and (e_i > now or (e_i.day == 1 and e_i.hour == 0))
    if aligned:
        total = 0.0
        for k in _months(s_i.strftime("%Y-%m"), end.astimezone(ICT).strftime("%Y-%m")):
            if k < FIRST_MONTH:
                continue
            ms, _ = month_bounds(k)
            if ms >= e_i:
                break
            row = months.get(k)
            if not row or row.get("net") is None:  # e.g. the first half hour of a new month: read it live below
                total = None
                break
            total += float(row["net"])
        if total is not None:
            return round(total, 2), None
    ranges = d.get("ranges") or {}
    key = f"{_iso(s)}|{_iso(e)}"
    hit = ranges.get(key)
    if hit and time.time() - hit.get("t", 0) < RANGE_TTL:
        return hit["net"], None
    try:
        r = fetch(s, end)
    except Exception as exc:  # noqa: BLE001
        return (hit or {}).get("net"), f"Stacked read failed: {str(exc)[:80]}"
    try:
        d2 = load()
        rg = d2.setdefault("ranges", {})
        rg[key] = {"net": r["net"], "t": time.time()}
        for k in [k for k, v in rg.items() if time.time() - v.get("t", 0) > 86400]:
            rg.pop(k, None)
        _save(d2)
    except OSError:
        pass
    return r["net"], None


if __name__ == "__main__":
    d = refresh()
    c = current(d)
    print(json.dumps({**c, "months": {k: v["net"] for k, v in d["months"].items()}}, indent=1))
    sys.exit(0)
