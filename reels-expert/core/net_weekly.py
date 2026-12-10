"""v240 S4: NET back into the weekly plan (task_v240 section 4, Vincent 2026-10-29 14:30 ICT).

Weekly, before the Monday 08:30 ICT Chief of Staff review (reels-net-weekly.timer, Mon 07:45 ICT), from the hourly NET trace
(ap1128, owner D3: state/stacked_net.json via stacked_net.as_attribution: Stacked signups -> account -> Test) this computes
  - NET per account and per cluster (traced to account and cluster only; never shown per Reel),
  - NET per 1M views per account x cluster (views = the Test's read Reel views),
  - a recommended reallocation INSIDE the rules: every Production cluster keeps 2 Reels per account per week (rule) and an account
    holds at most 3 clusters (portfolio rule); the levers inside the rule are which accounts carry which cluster. Top cluster with
    enough data -> add it to an account with a free cluster slot; bottom cluster -> stop adding it anywhere. Anything beyond the
    rule (more or fewer Reels per cluster, dropping a cluster) is only proposed: one CEO decision card (problems.log), never applied.
  - a data check: what part of NET is real and traced, and exactly what is missing.
Output state/net_weekly.json (the COS reads it through ops_summary.net_weekly). Thresholds live in state/loops_v240.json
("net" block, marked proposed until Vincent confirms them). No LLM, no spend, writes only its own file + at most one card."""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
OUT = STATE / "net_weekly.json"
CFG = STATE / "loops_v240.json"
ICT = ZoneInfo("Asia/Bangkok")
DEFAULTS = {"min_views": 20000, "min_net_usd": 50.0, "min_traced_share": 0.5, "max_clusters_per_account": 3,
            "status": "proposed", "note": "proposed by v240; Vincent confirms on the CEO decision card"}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cfg() -> dict:
    return {**DEFAULTS, **((_load(CFG, {}) or {}).get("net") or {})}


def _camps() -> list[dict]:
    d = _load(STATE / "campaigns.json", {})
    c = d.get("campaigns") if isinstance(d, dict) else d
    c = list(c.values()) if isinstance(c, dict) else (c or [])
    return [x for x in c if isinstance(x, dict)]


def _cluster(c: dict) -> str | None:
    cl = c.get("strategy_cluster")
    return (cl.get("id") if isinstance(cl, dict) else cl) or None


def _handles() -> dict:
    try:
        import ops_view as OV
        return OV._handles()
    except Exception:  # noqa: BLE001
        return {}


def build(na: dict | None = None, camps: list | None = None, now: datetime | None = None, c: dict | None = None) -> dict:
    if na is None:
        import stacked_net as SN
        na = SN.as_attribution(_load(STATE / "stacked_net.json", {}))
    camps = camps if camps is not None else _camps()
    c = c or cfg()
    now = now or datetime.now(timezone.utc)
    H = _handles()
    test = {t.get("id"): t for t in camps}
    cov = na.get("coverage") or {}
    by_ac = defaultdict(lambda: {"net": 0.0, "views": 0.0, "tests": []})
    for tid, v in (na.get("by_test") or {}).items():
        t = test.get(tid) or {}
        k = (t.get("profile_id") or "?", _cluster(t) or "no cluster")
        r = by_ac[k]
        r["net"] += float(v.get("net") or 0)
        r["views"] += float(v.get("views") or 0)
        r["tests"].append(tid)
    rows = []
    for (pid, cl), r in by_ac.items():
        rows.append({"account": H.get(pid) or pid, "profile_id": pid, "cluster": cl, "net": round(r["net"], 2), "views": int(r["views"]),
                     "net_per_1m_views": round(r["net"] / r["views"] * 1e6, 2) if r["views"] else None,
                     "enough_data": r["views"] >= c["min_views"] and r["net"] >= c["min_net_usd"], "tests": len(r["tests"])})
    rows.sort(key=lambda r: (-(r["net_per_1m_views"] or -1), -r["net"]))
    accounts = defaultdict(float)
    for pid, v in (na.get("by_account") or {}).items():
        accounts[H.get(pid) or pid] += float(v or 0)
    clusters = defaultdict(lambda: {"net": 0.0, "views": 0})
    for r in rows:
        clusters[r["cluster"]]["net"] += r["net"]
        clusters[r["cluster"]]["views"] += r["views"]
    cl_rows = sorted([{"cluster": k, "net": round(v["net"], 2), "views": v["views"],
                       "net_per_1m_views": round(v["net"] / v["views"] * 1e6, 2) if v["views"] else None} for k, v in clusters.items()],
                     key=lambda r: -(r["net_per_1m_views"] or -1))
    total, traced = float(cov.get("net_total") or 0), float(cov.get("net_attributed") or 0)
    meth = cov.get("by_method") or {}
    missing = []
    if not na.get("at"):
        missing.append("no NET trace yet (state/stacked_net.json missing): the hourly Stacked read (reels-stacked-net.timer) did not run")
    if total and traced / total < c["min_traced_share"]:
        missing.append(f"only ${traced:,.2f} of ${total:,.2f} NET ({traced / total:.0%}) is traced to an account; "
                       f"{meth.get('none', 0)} fan(s) have no signal (joined before any tracking link or no bio-page clicks that day)")
    if not meth.get("exact"):
        missing.append("0 sales carry a tracking-link code (exact match): every traced dollar is a click-window model "
                       "(confidence low/medium), not a fact. Needed: the Stacked checkout link code on each transaction")
    prod = [x for x in camps if x.get("ofm_stage") == "production" and not x.get("archived")]
    no_net = [f"{_cluster(x) or '?'} on {H.get(x.get('profile_id')) or x.get('profile_id')}" for x in prod if x.get("id") not in (na.get("by_test") or {})]
    if no_net:
        missing.append("no NET yet for the Production clusters " + ", ".join(no_net) + " (no Production Reels posted, so nothing to trace)")
    zero_rev = _load(STATE / "business_revenue.json", {})
    if (STATE / "revenue_daily.json").exists():
        zero_rev = {}                     # v241: the daily NET now comes from the Stacked ledger (state/revenue_daily.json)
    if zero_rev.get("days") and not any(float(d.get("usd") or 0) for d in zero_rev["days"]) and total:
        missing.append(f"state/business_revenue.json ('{zero_rev.get('source')}') shows $0 every day through {zero_rev.get('through')} "
                       f"while Stacked shows ${total:,.2f} NET: the daily revenue series is not fed by the same Stacked data")
    reco, beyond = recommend(rows, prod, c, H)
    sn = _load(STATE / "stacked_net.json", {})       # v241: per-fan NET through the Stacked API (core/stacked_net.py)
    if sn.get("coverage"):
        sc = sn["coverage"]
        flags = [w for w in sn.get("weeks") or [] if w.get("flag")]
        last = [w for w in sn.get("weeks") or [] if w.get("week_of") == (now.astimezone(ICT).date() - timedelta(days=now.astimezone(ICT).weekday() + 7)).isoformat()]
        sl = sn.get("coverage_since_links") or {}   # L04 2026-11-06: judge since the first account link (Sept sales predate every link)
        if (sl.get("traced_account_pct") if sl else sc.get("traced_account_pct") or 0) < 80:
            missing.insert(0, f"Stacked per-fan read: {sl.get('traced_account_pct') if sl else sc.get('traced_account_pct')}% of "
                              f"${(sl.get('net') if sl else sc.get('net_total')) or 0:,.2f} NET "
                              f"{'since the first account link' if sl else '(all time)'} is traced to ONE account "
                              f"({sc.get('traced_link_pct')}% reaches a Stacked link). Under 80%: "
                              + ("; ".join(f"{m['link']} ({m['owner']})" for m in sn.get("mapping_problems") or []) or "fans with no signal")
                              + (f". CEO card {(sn.get('card') or {}).get('id')}" if (sn.get("card") or {}).get("id") else ""))
        stacked = {"coverage": sc, "by_account": sn.get("by_account"), "by_cluster": sn.get("by_cluster"),
                   "flag_weeks": [w["week_of"] for w in flags], "last_week": last[0] if last else None,
                   "card": (sn.get("card") or {}).get("id"), "built_ict": sn.get("built_ict")}
    else:
        stacked = None
    return {"stacked": stacked,"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %d %b %H:%M ICT"),
            "week_of": (now.astimezone(ICT).date() - timedelta(days=now.astimezone(ICT).weekday())).isoformat(),
            "source": {"net_attribution_at": na.get("at"), "net_total": round(total, 2), "net_traced": round(traced, 2),
                       "fans": cov.get("fans"), "by_method": meth, "real_revenue": bool(total),
                       "what": "Stacked transactions (NET) read by the Stacked read helper; traced per fan by Stacked signups (stacked_net, owner D3)"},
            "by_account": [{"account": k, "net": round(v, 2)} for k, v in sorted(accounts.items(), key=lambda kv: -kv[1])],
            "by_cluster": cl_rows, "by_account_cluster": rows, "recommendation": reco, "beyond_rule": beyond,
            "missing": missing, "config": c,
            "note": "NET is traced to account and cluster only, never to a single Reel. Inside-rule moves are recommendations for the "
                    "COS Monday review; anything beyond the 2-per-cluster-per-account rule is a CEO card."}


def recommend(rows: list, prod: list, c: dict, H: dict) -> tuple[list, list]:
    ready = [r for r in rows if r["enough_data"] and r["cluster"] != "no cluster"]
    if len(ready) < 2:
        return ([{"action": "keep", "text": "Keep the plan as it is: fewer than 2 account x cluster rows have enough data "
                  f"(>= {c['min_views']:,} views and >= ${c['min_net_usd']:,.0f} NET) to rank. Every Production cluster keeps 2 Reels "
                  "per account per week."}], [])
    top, bottom = ready[0], ready[-1]
    load = defaultdict(set)
    for x in prod:
        load[x.get("profile_id")].add(_cluster(x))
    free = [pid for pid, cls in load.items() if len(cls) < c["max_clusters_per_account"] and top["cluster"] not in cls]
    reco = []
    if free:
        reco.append({"action": "add_account", "cluster": top["cluster"], "account": H.get(free[0]) or free[0],
                     "text": f"Add {top['cluster']} (best NET per 1M views: ${top['net_per_1m_views']:,.2f}) to {H.get(free[0]) or free[0]} "
                             f"at the rule's 2 Reels/week (free cluster slot)."})
    else:
        reco.append({"action": "keep_top", "cluster": top["cluster"], "text": f"{top['cluster']} is best; no account has a free cluster slot."})
    reco.append({"action": "no_new_accounts", "cluster": bottom["cluster"],
                 "text": f"Do not add {bottom['cluster']} to more accounts (lowest NET per 1M views: ${bottom['net_per_1m_views'] or 0:,.2f})."})
    beyond = []
    if top["net_per_1m_views"] and bottom["net_per_1m_views"] is not None and top["net_per_1m_views"] >= 2 * max(bottom["net_per_1m_views"], 0.01):
        beyond.append({"title": f"NET: {top['cluster']} earns 2x+ per 1M views vs {bottom['cluster']}. Change the Reels per cluster?",
                       "asks_for": [f"More for {top['cluster']}: 3 Reels/week per account, {bottom['cluster']} 1 (beyond the 2-per-cluster rule)",
                                    "Keep 2 per cluster per account (rule as is); only move accounts",
                                    f"Drop {bottom['cluster']} from Production on its weakest account"],
                       "recommendation": "Keep 2 per cluster (option 2) until both rows have 2 weeks of data; then decide."})
    return reco, beyond


def card(out: dict, dry: bool) -> str | None:
    if not out.get("beyond_rule"):
        return None
    b = out["beyond_rule"][0]
    if dry:
        return "dry"
    import problems as PB
    r = PB.log(title=b["title"][:240], owner="ceo", raised_by="NET weekly", kind="decision",
               details=("What happened: the Monday NET read (" + out["built_ict"] + ") ranks clusters by NET per 1M views: "
                        + "; ".join(f"{x['cluster']} ${x['net_per_1m_views'] or 0:,.2f}" for x in out["by_cluster"][:4])
                        + ". Inside the rule the COS only moves accounts.\nWhat changes: your answer sets next week's Reels per cluster.")[:2000],
               asks_for=b["asks_for"], recommendation=b["recommendation"], key=f"net-weekly:{out['week_of']}", actor="net_weekly")
    return (r or {}).get("id") if isinstance(r, dict) else None


def run(dry: bool = False) -> dict:
    try:  # v241: fresh Stacked per-fan read + the revenue -> content table for the Strategist before the review
        import stacked_net as SN
        SN.run(dry=dry)
    except Exception as exc:  # noqa: BLE001
        print("stacked_net failed:", type(exc).__name__, str(exc)[:200], file=sys.stderr)
    out = build()
    try:
        import revenue_content as RC
        RC.run(dry=dry)
        out["revenue_content"] = RC.compact() if not dry else RC.build.__name__
    except Exception as exc:  # noqa: BLE001
        out["revenue_content"] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    out["ceo_card"] = card(out, dry)
    if not dry:
        tmp = OUT.with_name(OUT.name + ".tmp")
        tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return out


def compact() -> dict:
    d = _load(OUT, {})
    if not d:
        return {}
    out = {k: d.get(k) for k in ("built_ict", "week_of", "by_cluster", "recommendation", "missing", "ceo_card")}
    st = d.get("stacked") or {}
    try:  # v241: the hourly Stacked read is fresher than the Monday file
        import stacked_net as SN
        st = {**st, **SN.compact()} if SN.compact() else st
    except Exception:  # noqa: BLE001
        pass
    out["stacked"] = {k: st.get(k) for k in ("built_ict", "coverage", "by_account", "by_cluster", "flag_weeks", "weeks", "card")} if st else None
    try:
        import revenue_content as RC
        out["revenue_content"] = RC.compact()
    except Exception:  # noqa: BLE001
        out["revenue_content"] = {}
    return out


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False)[:6000])
