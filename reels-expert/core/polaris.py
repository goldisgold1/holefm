"""Polaris: subscribers, first buyers and NET per 1M views (owner 2026-10-14: "wire subs per 1M, first buyers per 1M and
NET per 1M from the chatting stats; it's a projection, we don't need to reach 1M, but show Maturing instead of final";
"add 14 days / 30 days / all time").

Views    = Zernio: lifetime views of the Reels each account published in the window (analytics:daily groups by publish day).
Chatting = HoleAI (Stacked) per account tracking link, same window: subscriptions, NET, and first buyers (buyers whose first
           non-subscription purchase ever falls in the window through that link). HoleAI's /api/internal/marketing-stats.
Rate     = count ÷ views × 1,000,000: a projection from the sample, never a claim that 1M views happened.
Status   = MATURING until the playbook's read is mature: per-1M reads need ≥250K attributable views; first buyers need ≥400
           subscribers aged 7 days; NET needs a full 30-day cohort. Then PASS / BELOW against the target."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

WINDOWS = {"14": 14, "30": 30, "all": None}
ALL_START = "2026-09-01"          # first owned test month
MIN_VIEWS = 250_000               # "Unscored until a Reel line reaches 250K attributable views"
TARGETS = {"subs_per_1m": 400, "first_buyers_per_1m": 48, "net_per_1m": None}
_CACHE: dict = {}
SHARED = Path(__file__).resolve().parent.parent / "state" / "polaris_cache.json"   # written hourly by core/read_sync.py


def _zernio_views(account_id: str, start: str, end: str) -> int:
    out = subprocess.run(["zernio", "analytics:daily", "--accountId", account_id, "--platform", "instagram", "--source", "all",
                          "--from", start, "--to", end], capture_output=True, text=True, timeout=90).stdout
    try:
        rows = json.loads(out).get("dailyData") or []
    except ValueError:
        return 0
    return sum(int(((r.get("metrics") or {}).get("views")) or 0) for r in rows)


def _chatting(start: datetime, end: datetime) -> dict:
    url, token, creator = C.key("HOLEAI_STATS_URL"), C.key("HOLEAI_PUSH_TOKEN"), C.key("HOLEAI_CREATOR_ID")
    if not (url and token and creator):
        raise ValueError("chatting stats are not connected (HOLEAI_STATS_URL / HOLEAI_CREATOR_ID)")
    q = f"?creator={creator}&start={start.strftime('%Y-%m-%dT%H:%M:%SZ')}&end={end.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    # A creator's Marketing instance names its own HoleAI workspace (server/front.ts routes it there).
    req = urllib.request.Request(url + q, headers={"X-Internal-Token": token,
                                                   **({"X-Holeai-Tenant": C.key("HOLEAI_TENANT")} if C.key("HOLEAI_TENANT") else {})})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def compute(window: str = "30", max_age: float = 600) -> dict:
    window = window if window in WINDOWS else "30"
    hit = _CACHE.get(window)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    try:  # the hourly job's result, shared across processes
        shared = json.loads(SHARED.read_text(encoding="utf-8")).get(window)
        if shared and time.time() - shared[0] < max(max_age, 3900):
            _CACHE[window] = (shared[0], shared[1])
            return shared[1]
    except (OSError, ValueError):
        pass
    import funnels as F
    now = datetime.now(timezone.utc)
    days = WINDOWS[window]
    start = now - timedelta(days=days) if days else datetime.fromisoformat(ALL_START).replace(tzinfo=timezone.utc)
    chat = _chatting(start, now)
    by_name = {l["name"]: l for l in chat.get("links") or []}
    accounts, totals = [], {"views": 0, "subs": 0, "subs_aged7": 0, "first_buyers": 0, "net": 0.0}
    cutoff7 = (now - timedelta(days=7)).date().isoformat()
    for p in F.profiles():
        if not p.get("zernio_account_id"):
            continue
        links = [by_name[n] for n in p.get("stacked_link_match") or [] if n in by_name]
        views = _zernio_views(p["zernio_account_id"], start.date().isoformat(), now.date().isoformat())
        subs = sum(int(l.get("subscriptions") or 0) for l in links)
        aged = sum(int(x.get("subscriptions") or 0) for l in links for x in l.get("series") or [] if x.get("day", "") <= cutoff7)
        buyers = sum(int(l.get("firstBuyers") or 0) for l in links)
        net = sum(int(l.get("netUnitAmount") or 0) for l in links) / 100
        row = {"id": p["id"], "handle": "@" + (p.get("ig_handle") or p["id"]), "links": [l["name"] for l in links],
               "views": views, "subs": subs, "subs_aged7": aged, "first_buyers": buyers, "net": round(net, 2)}
        accounts.append(row)
        for k in totals:
            totals[k] += row[k]
    per = lambda n: round(n / totals["views"] * 1_000_000, 1) if totals["views"] else None
    mature_views = totals["views"] >= MIN_VIEWS
    rows = [
        {"key": "subs_per_1m", "label": "Subscribers per 1M views", "macro": "8", "target": 400, "value": per(totals["subs"]),
         "basis": f"{totals['subs']:,} subscribers on {totals['views']:,} views",
         "status": "MATURING" if not mature_views else ("PASS" if (per(totals["subs"]) or 0) >= 400 else "BELOW_TARGET"),
         "maturity": None if mature_views else f"{totals['views']:,} of {MIN_VIEWS:,} attributable views"},
        {"key": "first_buyers_per_1m", "label": "First buyers per 1M views", "macro": "9", "target": 48, "value": per(totals["first_buyers"]),
         "basis": f"{totals['first_buyers']:,} first buyers on {totals['views']:,} views",
         "status": "MATURING" if not (mature_views and totals["subs_aged7"] >= 400) else
                   ("PASS" if (per(totals["first_buyers"]) or 0) >= 48 else "BELOW_TARGET"),
         "maturity": None if (mature_views and totals["subs_aged7"] >= 400) else f"{totals['subs_aged7']:,} of 400 subscribers aged 7 days"},
        {"key": "net_per_1m", "label": "NET per 1M views", "macro": "10", "target": None, "value": per(totals["net"]),
         "basis": f"${totals['net']:,.2f} NET on {totals['views']:,} views", "unit": "$",
         "status": "MATURING" if not (mature_views and (days is None or days >= 30) and (now - start).days >= 30) else "SCORED",
         "maturity": None if (mature_views and (now - start).days >= 30) else "needs a full 30-day cohort and 250K views"},
    ]
    out = {"window": {"key": window, "from": start.date().isoformat(), "to": now.date().isoformat(),
                      "label": {"14": "Last 14 days", "30": "Last 30 days", "all": "All time"}[window]},
           "rows": rows, "accounts": accounts, "totals": totals,
           "note": "Projection from the current sample (count ÷ views × 1M). Views = Reels published in the window.",
           "transactions_capped": chat.get("transactionsCapped"), "computed_at": now.isoformat(timespec="seconds")}
    _CACHE[window] = (time.time(), out)
    try:
        data = json.loads(SHARED.read_text(encoding="utf-8")) if SHARED.exists() else {}
    except (OSError, ValueError):
        data = {}
    data[window] = [time.time(), out]
    SHARED.write_text(json.dumps(data), encoding="utf-8")
    return out


def refresh_all() -> None:
    """The hourly job (core/read_sync.py): fresh reads for every window, so the dashboard rarely computes one cold."""
    for w in WINDOWS:
        _CACHE.pop(w, None)
        try:
            SHARED.exists() and SHARED.write_text(json.dumps({k: v for k, v in json.loads(SHARED.read_text(encoding="utf-8")).items() if k != w}), encoding="utf-8")
        except (OSError, ValueError):
            pass
        compute(w, max_age=0)


def cached(window: str = "30") -> dict | None:
    hit = _CACHE.get(window)
    if hit:
        return hit[1]
    try:
        shared = json.loads(SHARED.read_text(encoding="utf-8")).get(window)
        return shared[1] if shared else None
    except (OSError, ValueError):
        return None
