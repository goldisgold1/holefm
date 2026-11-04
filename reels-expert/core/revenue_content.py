"""v241 revenue -> content loop (task_v241 section 2; Vincent 2026-10-29 14:54 ICT "Yes, add the Story runway wake and
revenue-to-content loop to the next build").

Weekly, before the Monday review (run by the Mon 07:45 ICT NET read, core/net_weekly.py), the Strategist gets one table per cluster:
Reels posted, views, fans in, NET, NET per Reel, for the last 2 full ICT weeks (Mon-Sun). Sources: hole.fm's own posts
(state/reel_posts.json, published), each Test's read views (qualification_read rows), and the per-fan Stacked NET
(state/stacked_net.json: fans credited to the account's cluster; only links mapped to ONE account count).
Flags (proposal only; the weekly plan still follows the existing approval rules):
  up                     the cluster earned NET in the 2 weeks -> goes up in the weekly plan proposal
  positioning_icp_review views in both weeks but $0 NET over the 2 weeks -> positioning / ICP review
Writes state/revenue_content.json. The Strategist is woken for it (wake event revenue_content_ready, core/wake_events.py).
Owner-facing text: clusters and accounts only, never Test ids."""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
OUT = STATE / "revenue_content.json"
ICT = ZoneInfo("Asia/Bangkok")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _week(d: datetime) -> str:
    x = d.astimezone(ICT).date()
    return (x - timedelta(days=x.weekday())).isoformat()


def _cl(t: dict) -> str:
    cl = t.get("strategy_cluster")
    if isinstance(cl, dict):
        return (str(cl.get("id") or "") + (" " + str(cl.get("label")) if cl.get("label") else "")).strip() or "no cluster"
    return str(cl or "no cluster")


def build(camps: list[dict], posts: list[dict], sn: dict, handles: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    this = _week(now)
    weeks = [(datetime.fromisoformat(this) - timedelta(days=7 * k)).date().isoformat() for k in (2, 1)]   # last 2 full weeks
    test = {t.get("id"): t for t in camps if isinstance(t, dict)}
    views = {}
    for t in camps:
        for r in (t.get("qualification_read") or {}).get("rows") or []:
            if r.get("post_id") and r.get("status") != "removed" and r.get("views") is not None:
                views[r["post_id"]] = float(r["views"])
    rows = defaultdict(lambda: {w: {"reels": 0, "views": 0.0, "views_read": 0, "fans_in": 0.0, "net": 0.0} for w in weeks})
    accts = defaultdict(set)
    for p in posts:
        if p.get("status") != "published":
            continue
        at = _ts(p.get("published_at"))
        t = test.get(p.get("test_id") or p.get("requested_test_id")) or {}
        if not at or _week(at) not in weeks or not t:
            continue
        cl, w = _cl(t), _week(at)
        rows[cl][w]["reels"] += 1
        accts[cl].add(handles.get(p.get("profile_id")) or p.get("profile_id"))
        v = views.get(p.get("zernio_post_id"))
        if v is not None:
            rows[cl][w]["views"] += v
            rows[cl][w]["views_read"] += 1
    for f in sn.get("fans") or []:
        cls = f.get("clusters") or {}
        if not cls:
            continue
        j = _ts(f.get("joined"))
        for cl, share in cls.items():
            if j and _week(j) in weeks:
                rows[cl][_week(j)]["fans_in"] += share
            for w, net in (f.get("net_by_week") or {}).items():
                if w in weeks:
                    rows[cl][w]["net"] += float(net) * share
    for t in camps:                      # every live Production / Stage A cluster gets a row, even with no posts
        if t.get("ofm_stage") in ("production", "stage_a") and not t.get("archived") and t.get("strategy_cluster"):
            rows[_cl(t)]
            accts[_cl(t)].add(handles.get(t.get("profile_id")) or t.get("profile_id"))
    table = []
    for cl, by in rows.items():
        tot = {k: sum(by[w][k] for w in weeks) for k in ("reels", "views", "fans_in", "net")}
        flag = None
        if tot["net"] > 0:
            flag = "up"
        elif all(by[w]["views"] > 0 for w in weeks):
            flag = "positioning_icp_review"
        table.append({"cluster": cl, "accounts": sorted(a for a in accts[cl] if a),
                      "weeks": [{"week_of": w, "reels": by[w]["reels"], "views": int(by[w]["views"]), "views_read": by[w]["views_read"],
                                 "fans_in": round(by[w]["fans_in"], 2), "net": round(by[w]["net"], 2),
                                 "net_per_reel": round(by[w]["net"] / by[w]["reels"], 2) if by[w]["reels"] else None} for w in weeks],
                      "total": {"reels": tot["reels"], "views": int(tot["views"]), "fans_in": round(tot["fans_in"], 2), "net": round(tot["net"], 2),
                                "net_per_reel": round(tot["net"] / tot["reels"], 2) if tot["reels"] else None},
                      "flag": flag})
    table.sort(key=lambda r: (-(r["total"]["net"]), -(r["total"]["views"])))
    cov = (sn.get("coverage") or {})
    proposal = []
    for r in table:
        if r["flag"] == "up":
            proposal.append(f"Raise {r['cluster']} in next week's plan (NET ${r['total']['net']:,.2f} over 2 weeks, "
                            f"{r['total']['reels']} Reels).")
        elif r["flag"] == "positioning_icp_review":
            proposal.append(f"Positioning / ICP review for {r['cluster']}: {r['total']['views']:,} views in 2 weeks and $0 NET.")
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": now.astimezone(ICT).strftime("%a %d %b %H:%M ICT"),
            "week_of": this, "weeks": weeks, "table": table, "proposal": proposal,
            "traced_account_pct": cov.get("traced_account_pct"), "traced_link_pct": cov.get("traced_link_pct"),
            "caveat": (None if (cov.get("traced_account_pct") or 0) >= 80 else
                       f"Only {cov.get('traced_account_pct')}% of NET is traced to one account (shared / unmapped Stacked links wait on "
                       "Vincent's mapping card), so a $0 cluster may be a tracing gap, not a weak cluster."),
            "rule": "Proposal only: the weekly plan still follows the existing approval rules. up = NET in the last 2 weeks; "
                    "positioning_icp_review = views in both weeks, $0 NET."}


def run(dry: bool = False) -> dict:
    import state as S
    try:
        import ops_view as OV
        H = OV._handles()
    except Exception:  # noqa: BLE001
        H = {}
    camps = [t for t in S.get_campaigns() if isinstance(t, dict)]
    posts = (_load(STATE / "reel_posts.json", {}) or {}).get("posts") or []
    out = build(camps, posts, _load(STATE / "stacked_net.json", {}), H)
    if not dry:
        tmp = OUT.with_name(OUT.name + ".tmp")
        tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return out


def compact() -> dict:
    d = _load(OUT, {})
    return {k: d.get(k) for k in ("built_ict", "week_of", "weeks", "proposal", "caveat")} | {
        "table": [{"cluster": r["cluster"], **r["total"], "flag": r["flag"]} for r in d.get("table") or []]} if d else {}


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1, ensure_ascii=False)[:6000])
