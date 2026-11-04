"""Roadmap (owner 2026-10-20 "turn the flow chart into a live roadmap ... where we are heading ... current revenue and profits
... like a video game"). Read only. One record for the dashboard's Roadmap card:
- levels: the 12 Macros of the 20K plan (operating_state journey: done / current / next), each with its exit ("boss") and the
  OKR key results that serve it (goals.METRIC_MACRO);
- money: NET this month and the last 14 days (HoleAI tracking links, core/business_revenue cache), factory spend (dot-bridge
  stage reports, variables.cost_usd), profit = NET - known spend, against the $20K monthly target;
- party: every account and where it is in the portfolio loop (core/portfolio_engine);
- quest: the one bottleneck right now.
Cached 60 s; nothing here writes."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
TARGET_NET = 20000.0
_CACHE: dict = {}


def _spend(since: float) -> float | None:
    """Factory spend from the bridge's stage reports since a unix time; None when the bridge store is not readable."""
    if not BRIDGE_DB.is_file():
        return None
    try:
        db = sqlite3.connect(f"file:{BRIDGE_DB}?mode=ro", uri=True, timeout=2)
        rows = db.execute("SELECT data FROM events WHERE kind = 'stage' AND ts >= ?", (since,)).fetchall()
        db.close()
    except sqlite3.Error:
        return None
    total = 0.0
    for (data,) in rows:
        try:
            total += float((json.loads(data).get("variables") or {}).get("cost_usd") or 0)
        except (TypeError, ValueError, AttributeError):
            pass
    return round(total, 2)


def _money(now: datetime) -> dict:
    try:
        import business_revenue as BR
        rev = BR.cached() or {}
    except Exception:
        rev = {}
    try:  # v241: the Stacked ledger series (core/stacked_net.py); the per-link series shows $0 (chat PPV never carries a link)
        import stacked_net as SN
        rev = SN.daily_cached() or rev
    except Exception:
        pass
    days = rev.get("days") or []
    month = now.strftime("%Y-%m")
    net_month = round(sum(d.get("usd") or 0 for d in days if str(d.get("date", "")).startswith(month)), 2)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    spend_month = _spend(month_start)
    spend_90 = _spend(now.timestamp() - 90 * 86400)
    return {"net_month": net_month, "net_days": days[-14:], "through": rev.get("through"),
            "revenue_source": rev.get("source") or "not connected",
            "spend_month": spend_month, "spend_90d": spend_90, "spend_source": "factory stage reports (generation cost)",
            "profit_month": round(net_month - (spend_month or 0), 2),
            "profit_note": "NET after platform fees minus factory spend; chatter pay, accounts and tools are not tracked yet",
            "target_monthly_net": TARGET_NET, "target_pct": round(100 * net_month / TARGET_NET, 1) if TARGET_NET else None}


def build(fresh: bool = False) -> dict:
    import account_stage as AST
    if not fresh and _CACHE.get("at", 0) > time.time() - 60 and _CACHE.get("fp") == AST._fingerprint():
        return _CACHE["data"]
    _fp = AST._fingerprint()
    now = datetime.now(timezone.utc)
    import operating_state as OS
    st = OS.build(include_work_plan=False)
    import account_stage as AST   # v231: levels 3-5, party and the qualified counts come from the one stage source
    st = AST.overlay_operating_state(st)
    try:
        import goals as G
        gv = G.cached_view() or G.view()
        metric_macro = getattr(G, "METRIC_MACRO", {})
    except Exception:
        gv, metric_macro = {}, {}
    krs = gv.get("key_results") or []
    exits = {m["n"]: m.get("exit") for m in getattr(OS, "MACROS", [])}
    needed = st.get("qualified_needed")
    levels = []
    for j in st.get("journey") or []:
        ex = exits.get(j["n"]) or ""
        if j["n"] == "3" and needed:
            ex = ex.replace("At least 3 qualified accounts (owner rule)", f"At least {needed} qualified accounts (this month's OKR)")
        levels.append({**j, "exit": ex,
                       "krs": [{k: kr.get(k) for k in ("metric", "label", "month_actual", "month_target", "status")}
                               for kr in krs if metric_macro.get(kr.get("metric")) == j["n"]]})
    cur = next((i for i, l in enumerate(levels) if l["state"] == "current"), 0)
    try:
        import portfolio_engine as PE
        eng = PE.build()
        party = [{k: a.get(k) for k in ("profile_id", "handle", "state", "qualified", "qualified_ever", "via", "override_cluster_ids",
                                        "replaced", "production_clusters", "stable", "stable_days",
                                        "qualifying_test", "stage_a_test", "qual_test", "last_test")} for a in eng["accounts"]]
        mode = eng.get("mode")
    except Exception as exc:
        party, mode = [], f"error: {str(exc)[:80]}"
    b = st.get("bottleneck") or {}
    _as = st.get("account_stage") or {}
    data = {"generated_at": now.isoformat(timespec="seconds"), "phases": st.get("phases") or [],
            "as_of_ict": now.astimezone(AST.ICT).strftime("%H:%M ICT"), "account_stage": _as,
            "level": {"index": cur + 1, "total": len(levels), **({k: levels[cur].get(k) for k in ("n", "short", "name")} if levels else {})},
            "levels": levels, "money": _money(now), "mode": mode, "party": party,
            "okr": {"month": (gv.get("month") or {}).get("label"), "elapsed_pct": (gv.get("month") or {}).get("elapsed_pct"),
                    "objectives": [o.get("title") for o in gv.get("objectives") or []], "key_results": krs},
            "quest": {"title": b.get("title"), "why": b.get("why"), "gate": b.get("gate"), "status": b.get("status")}}
    _CACHE.update(at=time.time(), data=data, fp=_fp)
    return data


if __name__ == "__main__":
    print(json.dumps(build(fresh=True), indent=1, default=str)[:4000])
