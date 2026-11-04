"""Money for the autopilot (owner 2026-10-25: spend ledger and caps, PPV price band, scale rule). Read only, except the
owner's monthly cost list (state/costs.json, edited on the dashboard).

month(): this month's NET (HoleAI tracking links, core/business_revenue cache), generation spend (the larger of the Reels
factory's stage reports and the WaveSpeed paid ledger, since both can see the same run), the owner's fixed monthly costs
(tools, accounts, people), total direct cost, contribution margin and cost per $1 NET.
prices(): every PPV price actually offered in the last N days (chat offers and Stacked paid links), for the price band."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COSTS = ROOT / "state" / "costs.json"
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
PAID_LEDGER = Path("/var/lib/hole-mcp/production-workflow/paid-ledger.sqlite")
HOLEAI_DB = Path("/opt/holeai/data/workspace.sqlite")
KINDS = ("tools", "accounts", "people", "other")
KLING_LEDGER = Path("/var/lib/hfm-spend/kling.jsonl")   # v176: Kling MCP charges (hook-recorded creditsConsumed)
KLING_USD_PER_CREDIT = 0.01                               # v176: owner-stated, unconfirmed (Vincent 2026-10-26: 100 credits per US$1)


def _ro(path: Path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)


_TERMINAL = {"done", "accepted", "rejected", "failed"}


def _cost(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):     # e.g. "UNVERIFIED (226 Kling credits)": no USD to count
        return 0.0


def factory_spend(since: float, detail: bool = False):
    """Reels factory spend since a unix time: the bridge's stage reports (variables.cost_usd).

    v181 (2026-10-26): one charge is counted once. A step reports the same cost on 'generating' and again on its result
    ('accepted' / 'done' / 'rejected' / 'failed'), and final_qa repeats the job total; summing every row counted most
    charges 2-4 times (Oct: 55.03 summed vs 38.90 deduped). Now: result rows count; a 'generating' row counts only when no
    later result row of the same job + stage reports the same cost (a charge still in flight); final_qa is a summary."""
    if not BRIDGE_DB.is_file():
        return None
    try:
        db = _ro(BRIDGE_DB)
        rows = db.execute("SELECT job_id, data FROM events WHERE kind = 'stage' AND ts >= ? ORDER BY id", (since,)).fetchall()
        db.close()
    except sqlite3.Error:
        return None
    pending, total, kling, credits = {}, 0.0, 0.0, 0.0
    def _add(cu, v):
        nonlocal total, kling, credits
        total += cu
        if v.get("kling_credits") or "kling" in str(v.get("engine") or v.get("model") or "").lower():
            kling += cu
            credits += _cost(v.get("kling_credits"))
    for job, data in rows:
        try:
            d = json.loads(data)
            v = d.get("variables") or {}
        except (TypeError, ValueError):
            continue
        if not isinstance(d, dict) or not isinstance(v, dict) or d.get("stage") == "final_qa":
            continue
        cu, status = _cost(v.get("cost_usd")), d.get("status")
        if not cu:
            continue
        key = (job, d.get("stage"), d.get("ec") or d.get("reel"))
        if status == "generating":
            pending.setdefault(key, []).append((cu, v))
            continue
        if status in _TERMINAL:
            waiting = pending.get(key) or []
            for i, (p, _) in enumerate(waiting):
                if abs(p - cu) < 1e-9:
                    waiting.pop(i)
                    break
            _add(cu, v)
    for waiting in pending.values():
        for cu, v in waiting:
            _add(cu, v)
    if detail:
        return {"usd": round(total, 2), "kling_usd": round(kling, 2), "kling_credits": credits}
    return round(total, 2)


def ledger_spend(month: str) -> float | None:
    """WaveSpeed runs billed through the hole.fm connector in a month ("YYYY-MM") or a day ("YYYY-MM-DD") (paid ledger,
    failed runs excluded)."""
    if not PAID_LEDGER.is_file():
        return None
    try:
        db = _ro(PAID_LEDGER)
        v = db.execute("SELECT COALESCE(SUM(price_micros),0) FROM runs WHERE substr(created_at,1,?)=? "
                       "AND status NOT IN ('failed','error','cancelled')", (len(month), month)).fetchone()[0]
        db.close()
        return round(int(v) / 1e6, 2)
    except sqlite3.Error:
        return None


def kling_spend(prefix: str) -> tuple[float, float]:
    """v176: Kling credits charged in a UTC month ("YYYY-MM") or day ("YYYY-MM-DD") and their estimated USD."""
    credits = 0.0
    try:
        for line in KLING_LEDGER.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "charge" and str(r.get("t") or "").startswith(prefix):
                credits += float(r.get("credits") or 0)
    except OSError:
        pass
    return round(credits * KLING_USD_PER_CREDIT, 2), credits


def costs() -> dict:
    try:
        d = json.loads(COSTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"items": d.get("items") or [], "updated": d.get("updated")}


def save_costs(items: list, by: str = "owner") -> dict:
    if not isinstance(items, list) or len(items) > 60:
        raise ValueError("costs is a list of at most 60 items")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise ValueError("each cost is {name, usd_month, kind}")
        name = str(it.get("name") or "").strip()[:80]
        kind = str(it.get("kind") or "tools")
        try:
            usd = round(float(it.get("usd_month")), 2)
        except (TypeError, ValueError):
            raise ValueError(f"{name or 'a cost'}: usd_month must be a number") from None
        if not name or kind not in KINDS or not 0 <= usd <= 1_000_000:
            raise ValueError(f"{name or 'a cost'}: name, kind ({', '.join(KINDS)}) and 0-1,000,000 USD a month")
        out.append({"name": name, "usd_month": usd, "kind": kind})
    data = {"items": out, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "by": by}
    tmp = COSTS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(COSTS)
    return costs()


STACKED_READ = "http://127.0.0.1:8798/analytics?period=month"
STACKED_TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")


def stacked_month() -> float | None:
    """This month's creator earnings on Stacked (HoleAI's read-only Stacked helper; owner-approved 2026-10-18)."""
    try:
        import urllib.request
        req = urllib.request.Request(STACKED_READ, headers={"x-stacked-read-token": STACKED_TOKEN.read_text().strip()})
        d = json.loads(urllib.request.urlopen(req, timeout=45).read())
        return round(sum(float((c.get("earnings") or {}).get("total") or 0) for c in d.get("perCreator") or []), 2)
    except Exception:
        return None


def net_month(now: datetime) -> tuple[float | None, str]:
    """NET this month: the larger of the tracking-link NET and Stacked's own earnings (owner 2026-10-25: the tracking links
    showed $0 while Stacked had real sales). The larger, not the sum: both can count the same sale."""
    try:
        import business_revenue as BR
        rev = BR.cached() or {}
        days = rev.get("days") or []
        m = now.strftime("%Y-%m")
        links = round(sum(d.get("usd") or 0 for d in days if str(d.get("date", "")).startswith(m)), 2)
    except Exception:
        links, rev = None, {}
    stacked = stacked_month()
    vals = [(v, s) for v, s in ((links, "tracking links"), (stacked, "Stacked earnings")) if v is not None]
    if not vals:
        return None, "not connected"
    v, s = max(vals)
    return v, f"{s} (tracking links {links if links is not None else 'n/a'}, Stacked {stacked if stacked is not None else 'n/a'})"


def month(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    m = now.strftime("%Y-%m")
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    fd, ledger = factory_spend(start, detail=True), ledger_spend(m)
    factory = fd and fd["usd"]
    kling_usd, kling_credits = kling_spend(m)                                     # v176
    # v182 (Vincent 2026-10-26: the Kling $150/month plan covers the credits): Kling is counted once, as the plan on the
    # fixed-cost list ("Kling / content"); a job's Kling credits are no per-job cost in the margin. Generation = the larger of
    # the factory reports without their Kling steps and the WaveSpeed ledger.
    factory_kling = fd["kling_usd"] if fd else 0.0
    factory_paid = round(factory - factory_kling, 2) if factory is not None else None
    generation = max(x for x in (factory_paid, ledger, 0.0) if x is not None)
    c = costs()
    fixed = {k: round(sum(i["usd_month"] for i in c["items"] if i["kind"] == k), 2) for k in KINDS}
    fixed_total = round(sum(fixed.values()), 2)
    net, source = net_month(now)
    direct = round(generation + fixed_total, 2)
    margin = round(100 * (net - direct) / net, 1) if net else None
    per_net = round(direct / net, 3) if net else None
    return {"month": m, "net": net, "net_source": source, "generation": generation,
            "generation_detail": {"factory_reports": factory, "factory_kling_usd_covered": factory_kling,
                                  "factory_without_kling": factory_paid, "wavespeed_ledger": ledger,
                                  "kling_ledger_usd_est": kling_usd, "kling_credits": kling_credits,
                                  "kling_counted_as": "the Kling plan on the fixed-cost list ($150/mo), not per job (v182)"},
            "fixed": fixed, "fixed_total": fixed_total, "fixed_items": len(c["items"]), "direct_cost": direct,
            "margin_pct": margin, "cost_per_net": per_net, "profit": round((net or 0) - direct, 2),
            "note": "Generation = the larger of the factory reports without their Kling steps and the WaveSpeed ledger (they "
                    "can see the same run). Kling is counted once, as the $150/month plan on the fixed-cost list: the plan covers "
                    "the credits, so job Kling credits are shown but not added (v182, Vincent 2026-10-26). "
                    "Fixed costs are the owner's monthly list; anything not on it is not counted."}


def day(now: datetime | None = None) -> dict:
    """Today's generation spend (UTC day), for Autopilot mode's daily cap."""
    now = now or datetime.now(timezone.utc)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    factory, ledger = factory_spend(start), ledger_spend(now.strftime("%Y-%m-%d"))
    kling_usd, _ = kling_spend(now.strftime("%Y-%m-%d"))                          # v176
    return {"day": now.strftime("%Y-%m-%d"), "generation": max(x for x in (factory, (ledger or 0.0) + kling_usd, 0.0) if x is not None)}


def prices(days: int = 7) -> list[dict]:
    """PPV prices actually offered in the last N days: chat offers (her own, mass and the chatbot's) and Stacked paid links."""
    if not HOLEAI_DB.is_file():
        return []
    since = (datetime.now(timezone.utc).timestamp() - days * 86400) * 1000
    out, seen = [], set()
    try:
        db = _ro(HOLEAI_DB)
        for rid, d in db.execute("SELECT id, data FROM records WHERE kind='message' AND updated_at>=? AND data LIKE '%\"offer\"%'", (since,)):
            m = json.loads(d)
            p = (m.get("offer") or {}).get("price")
            if p and ("m", rid) not in seen:
                seen.add(("m", rid))
                out.append({"usd": float(p), "where": "chat", "origin": (m.get("offer") or {}).get("origin") or "chatbot",
                            "conversation": m.get("conversationId")})
        for rid, d in db.execute("SELECT id, data FROM records WHERE kind='tg_paid_link' AND updated_at>=?", (since,)):
            m = json.loads(d)
            if m.get("cents") and ("l", rid) not in seen:
                seen.add(("l", rid))
                out.append({"usd": m["cents"] / 100, "where": "stacked link", "origin": "chatbot", "conversation": m.get("conversationId")})
        db.close()
    except (sqlite3.Error, ValueError):
        pass
    return out
