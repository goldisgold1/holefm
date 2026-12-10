"""Read-only collector for the market and growth simulator (builder MKT, Nov 29 2026).

Reads hole.fm state files (never writes them) and writes two files in the result folder:
  inputs.json       every number the simulator uses, each labelled MEASURED (with source file and date) or ASSUMPTION
                    (with a low / base / high range and the reasoning).
  market_data.json  the real scraped market the simulated world is resampled from: views and outperformance per Reel per
                    candidate cluster, posting dates (trend / decay), creator sizes, look groups, our own Reels, and the
                    our-copy-vs-source pairs.
Run:  PYTHONDONTWRITEBYTECODE=1 nice -n 15 .venv/bin/python tests/sim_market/collect.py [--out /root/ap1129/MKT]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics as S
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ST = ROOT / "state"


def J(name, default=None):
    try:
        return json.loads((ST / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def P(s):
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def mtime(name):
    try:
        return datetime.fromtimestamp((ST / name).stat().st_mtime, timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    except OSError:
        return None


def M(value, source, note="", n=None):
    return {"kind": "MEASURED", "value": value, "source": source, "file_date": mtime(source.split()[0].replace("state/", "")) if source.startswith("state/") else None,
            "n": n, "note": note}


def A(low, base, high, why):
    return {"kind": "ASSUMPTION", "low": low, "base": base, "high": high, "why": why}


def T(value, source, note=""):
    """A target / benchmark the business set (a number on record, but a goal, not a measurement)."""
    return {"kind": "TARGET_ON_RECORD", "value": value, "source": source, "note": note}


def code_of(u):
    m = re.search(r"/reel/([^/?]+)", u or "")
    return m.group(1) if m else None


def own_reels(now):
    z = J("zernio_reel_reads.json", {}) or {}
    rows = []
    for acc, rr in z.items():
        for _k, r in rr.items():
            lt = r.get("latest") or {}
            if lt.get("views") is None:
                continue
            r48 = (r.get("reads") or {}).get("48") or {}
            rows.append({"code": code_of(r.get("url")), "acc": acc, "pub": r.get("published_at"), "views": lt.get("views"),
                         "reach": lt.get("reach"), "pv": lt.get("profileViews"), "wc": lt.get("websiteClicks"),
                         "v48": r48.get("views") if r48.get("equal_age") else None})
    return rows


def pairs():
    z = J("zernio_reel_reads.json", {}) or {}
    lin = (J("reel_lineage.json", {}) or {}).get("records") or []
    lin = lin if isinstance(lin, list) else list(lin.values())
    l2 = {code_of(r.get("reel_url")): r for r in lin if code_of(r.get("reel_url"))}
    cards = {c["id"]: c for c in (J("episode_cards.json", {}) or {}).get("cards") or []}
    src = (J("sourcing.json", {}) or {})
    R, H = src.get("reels") or {}, src.get("handles") or {}
    out, miss = [], Counter()
    for acc, rows in z.items():
        for _k, r in rows.items():
            v, c = (r.get("latest") or {}).get("views"), code_of(r.get("url"))
            L = l2.get(c)
            if v is None:
                continue
            if not L:
                miss["no_lineage"] += 1
                continue
            ec = cards.get(L.get("execution_concept_id"))
            refs = (ec or {}).get("source_references") or []
            sids = [str(x.get("source_reel_id") or "").replace("ig:", "") for x in refs]
            if not refs:
                miss["no_source_on_card"] += 1
                continue
            if sids and sids[0] in l2:
                miss["source_is_our_own_reel (bank recycle)"] += 1
                continue
            sv, basis, cr = None, None, None
            for s in sids:
                if s in R and R[s].get("views"):
                    sv, basis, cr = R[s]["views"], "exact_source_reel", R[s].get("creator")
                    break
            if sv is None:
                crs = [m.group(1) for m in (re.search(r"instagram.com/([^/]+)/reel", x.get("url") or "") for x in refs) if m]
                crs = [x for x in crs if x != "reel"]
                if crs and crs[0] in H and H[crs[0]].get("median_views"):
                    sv, basis, cr = H[crs[0]]["median_views"], "source_creator_median", crs[0]
            if sv is None:
                miss["source_views_not_on_record"] += 1
                continue
            out.append({"ours": c, "acc": acc, "views": v, "src_views": sv, "basis": basis, "creator": cr,
                        "cluster": L.get("strategy_cluster_id"), "pub": r.get("published_at"), "ratio": v / sv})
    return out, dict(miss)


def market():
    src = J("sourcing.json", {}) or {}
    R, H = src.get("reels") or {}, src.get("handles") or {}
    ms = (J("market_space.json", {}) or {}).get("reel", {}).get("groups") or {}
    sc = (J("market_scores.json", {}) or {}).get("reel") or {}
    sends = src.get("sends") or {}

    def reel_row(code):
        r = R.get(code) or {}
        if not r.get("views") or not r.get("posted_at"):
            return None
        h = H.get(r.get("creator")) or {}
        return {"code": code, "creator": r.get("creator"), "views": r["views"], "x": r.get("x"),
                "posted": r["posted_at"][:10], "followers": h.get("followers"), "cmed": h.get("median_views")}

    clusters = []
    for g, v in ms.items():
        if v.get("level") != "fine":
            continue
        rows = [x for x in (reel_row(m) for m in v.get("members") or []) if x]
        crs = {x["creator"] for x in rows}
        if len(rows) >= 5 and len(crs) >= 3:   # R-CLUSTER-BIRTH (pending): 5+ Reels of 3+ creators
            s = sc.get(g) or {}
            clusters.append({"id": g, "name": v.get("name"), "status": v.get("status"), "reels": rows,
                             "score": {k: s.get(k) for k in ("median_x", "outlier_rate", "weekly_supply", "trend", "crowding", "creators", "views")}})
    # our production clusters: the Reels the sourcing machine sent to C2 / C5
    prod = defaultdict(list)
    for code, lst in sends.items():
        for s in lst:
            rr = reel_row(code)
            if rr and s.get("cluster") in ("C2", "C5"):
                prod[s["cluster"]].append(rr)
    for c, rows in prod.items():
        uniq = {x["code"]: x for x in rows}
        clusters.append({"id": c, "name": f"production cluster {c}", "status": "production", "reels": list(uniq.values()),
                         "score": {"median_x": S.median([x["x"] for x in uniq.values() if x.get("x")] or [1]), "trend": "steady",
                                   "weekly_supply": None, "outlier_rate": None}})
    # trend / decay per cluster: slope of log(x) per 30 days of posting date
    for c in clusters:
        pts = [((P(x["posted"] + "T00:00:00Z") - P("2026-01-01T00:00:00Z")).days / 30.0, math.log(max(x["x"], 1e-3)))
               for x in c["reels"] if x.get("x")]
        if len(pts) >= 8:
            mx, my = S.mean(p[0] for p in pts), S.mean(p[1] for p in pts)
            vx = sum((p[0] - mx) ** 2 for p in pts)
            c["slope_log_x_per_30d"] = (sum((p[0] - mx) * (p[1] - my) for p in pts) / vx) if vx > 0 else 0.0
        else:
            c["slope_log_x_per_30d"] = None
        c["n_reels"], c["n_creators"] = len(c["reels"]), len({x["creator"] for x in c["reels"]})
    # looks: fine look groups and the size of the creators who wear them
    lk = (J("market_space.json", {}) or {}).get("look", {}).get("groups") or {}
    looks = []
    for g, v in lk.items():
        if str(g).startswith("MLF"):
            continue
        mem = [m for m in v.get("members") or [] if m in H and H[m].get("median_views")]
        if not mem:
            continue
        looks.append({"id": g, "name": v.get("name"), "creators": len(mem),
                      "log_creator_median_views": S.mean(math.log(float(H[m]["median_views"])) for m in mem),
                      "followers_median": S.median(float(H[m].get("followers") or 0) for m in mem)})
    # age curve: share of the latest views a scraped Reel had at each read, by age in days
    age = defaultdict(list)
    for r in R.values():
        pa = P(r.get("posted_at"))
        hist = r.get("history") or []
        if not pa or not hist or not r.get("views"):
            continue
        last = hist[-1]
        for h in hist:
            d = (P(h["at"]) - pa).days
            if 0 <= d <= 60 and last.get("views") and h.get("views") is not None:
                age[min(d // 3 * 3, 60)].append(h["views"] / max(last["views"], 1))
    grids = sum(1 for h in H.values() if (h.get("profile_side") or {}).get("highlights") is not None)
    bios = sum(1 for h in H.values() if h.get("bio"))
    return clusters, looks, {str(k): (round(S.median(v), 3), len(v)) for k, v in sorted(age.items())}, \
        {"creators": len(H), "reels_scraped": len(R), "with_views": sum(1 for r in R.values() if r.get("views")),
         "bios_scraped": bios, "profile_sides_scraped": grids,
         "creator_followers_median": S.median(float(h.get("followers") or 0) for h in H.values()),
         "creator_median_views_median": S.median(float(h.get("median_views") or 0) for h in H.values() if h.get("median_views"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/root/ap1129/MKT")
    a = ap.parse_args()
    out = Path(a.out)
    now = datetime.now(timezone.utc)
    own = own_reels(now)
    pr, pmiss = pairs()
    clusters, looks, agecurve, mstat = market()
    cap = J("capacity_check.json", {}) or {}
    fc = J("funnel_chain.json", {}) or {}
    sn = J("stacked_net.json", {}) or {}
    rr = J("rules_of_record.json", {}) or {}
    rules = {x["id"]: x for x in rr.get("rules") or []}
    pend = {}
    for p in rr.get("pending") or []:
        pend[p["rule"]] = p   # the last filed version of each rule wins (R-KPI-GUIDE has four)
    goals = (J("goals_plan.json", {}) or {}).get("goals") or []
    netpath = {g["id"][4:]: g["target"] for g in goals if str(g.get("id", "")).startswith("net-20")}
    acc_path = {(g.get("period") or {}).get("month"): g.get("target") for g in goals
                if g.get("metric") == "accounts_producing" and (g.get("period") or {}).get("kind") == "month" and g.get("model") == "M2"}
    ld = (J("link_daily.json", {}) or {}).get("days") or {}
    link = defaultdict(Counter)
    for _d, accs in ld.items():
        for k, v in accs.items():
            for kk, vv in v.items():
                link[k][kk] += vv or 0
    ig_visits = sum(c["visits"] for k, c in link.items() if k.startswith("ig_"))
    ig_clicks = sum(c["clicks"] for k, c in link.items() if k.startswith("ig_"))
    ig_us = sum(c["us_clicks"] for k, c in link.items() if k.startswith("ig_"))
    views_all = [r["views"] for r in own]
    reach_all = [r["reach"] for r in own if r.get("reach") is not None]
    v30 = [r["views"] for r in own if P(r["pub"]) and (now - P(r["pub"])).days <= 30]
    v14 = [r["views"] for r in own if P(r["pub"]) and (now - P(r["pub"])).days <= 14]
    nov = [r["views"] for r in own if str(r["pub"]).startswith("2026-11")]
    r48 = [r["v48"] / r["views"] for r in own if r.get("v48") and r["views"]]
    sl = [math.log(max(v, 1)) for v in views_all]
    xs = [math.log(max(x["x"], 1e-3)) for c in clusters for x in c["reels"] if x.get("x")]
    lsd_own, lsd_x = S.pstdev(sl), S.pstdev(xs)
    by_link = sn.get("by_link") or []
    plat_clicks = sum((l.get("stacked") or {}).get("clicks") or 0 for l in by_link)
    plat_signups = sum((l.get("stacked") or {}).get("signups") or 0 for l in by_link)
    rq = (J("review_queue.json", {}) or {}).get("items") or {}
    rqc = Counter(v.get("state") for v in rq.values())
    rq_days = sorted({str(v.get("at"))[:10] for v in rq.values() if v.get("at")})
    sm = (J("stacked_month.json", {}) or {}).get("months") or {}
    fans = sn.get("fans") or []
    costs = J("costs.json", {}) or {}
    pr_ratios = [p["ratio"] for p in pr]
    pmf_gate = rules.get("R-MONEY-FIT", {}).get("value") or {}
    inputs = {
        "about": "Inputs to the hole.fm market and growth simulator (builder MKT, 2026-11-29). MEASURED = read from a state file "
                 "(source + file date). TARGET_ON_RECORD = a goal or benchmark the business set. ASSUMPTION = no number on record; "
                 "low / base / high with the reason. Read-only collection; nothing was written to state.",
        "collected_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "traffic": {
            "own_reels_with_views": M(len(own), "state/zernio_reel_reads.json", "all our Instagram Reels with a Zernio read", len(own)),
            "views_per_reel_median_all": M(S.median(views_all), "state/zernio_reel_reads.json", "Oct 6 - Nov 28", len(views_all)),
            "views_per_reel_median_30d": M(S.median(v30) if v30 else None, "state/zernio_reel_reads.json", "published in the last 30 days", len(v30)),
            "views_per_reel_median_14d": M(S.median(v14) if v14 else None, "state/zernio_reel_reads.json", "published in the last 14 days", len(v14)),
            "views_per_reel_mean_nov": M(round(S.mean(nov)) if nov else None, "state/zernio_reel_reads.json", "November mean (skewed by two 9k-11k Reels)", len(nov)),
            "views_per_reel_median_capacity_check": M(cap.get("median_views_per_reel"), "state/capacity_check.json", f"30-day median at {cap.get('at')}", cap.get("reels_30d")),
            "views_per_reel_log_sd": M(round(lsd_own, 3), "state/zernio_reel_reads.json", "spread of our views per Reel (sd of log views)", len(sl)),
            "views_per_reel_per_account": M({a: {"n": len(v), "median": S.median(v)} for a, v in _by(own, "acc").items()}, "state/zernio_reel_reads.json"),
            "views_at_48h_share": M(round(S.median(r48), 3) if r48 else None, "state/zernio_reel_reads.json", "views at the 48 h read / latest views (equal-age reads)", len(r48)),
            "reach_per_view": M(round(sum(reach_all) / sum(r["views"] for r in own if r.get("reach") is not None), 3), "state/zernio_reel_reads.json", "accounts reached / views, all our Reels", len(reach_all)),
            "profile_visits_api": M(sum(r["pv"] or 0 for r in own), "state/zernio_reel_reads.json", "Zernio returns profileViews 0 on every Reel: profile visits are NOT measured by the API"),
            "profile_visits_daily_log": M(0, "state/daily_log/*.jsonl", "profile_visits is null on every account-day Oct 15 - Nov 27 (no phone readings)"),
            "phone_readings_days": M(len((J("phone_metrics.json", {}) or {}).get("days") or {}), "state/phone_metrics.json", "days with phone readings on record"),
            "ig_bridge_visits": M(ig_visits, "state/link_daily.json", f"Instagram accounts' bridge (link-in-bio) visits {min(ld) if ld else ''} - {max(ld) if ld else ''}"),
            "ig_bridge_card_clicks": M(ig_clicks, "state/link_daily.json"),
            "ig_bridge_us_clicks": M(ig_us, "state/link_daily.json", "US share of Instagram card clicks (the only US-share reading on record)"),
            "ig_bridge_visits_per_1m_views": M(round(ig_visits / max(sum(views_all), 1) * 1e6), "state/link_daily.json + state/zernio_reel_reads.json",
                                               "measured link taps per 1M views; the funnel of record expects 4,125 (55% x 2.5% x 30%)"),
            "us_share_per_reel": M(None, "state/daily_log/*.jsonl", "us_pct is null on every account-day: no per-Reel US share on record"),
            "views_target_per_reel": T({k: m.get("views_per_reel_goal") for k, m in ((m["month"], m) for m in cap.get("months") or [])},
                                       "state/capacity_check.json months[].views_per_reel_goal", "views per Reel the machine's path needs each month"),
            "kpi_min_views_per_try": T(3000, "core/autoloop.py KPI_GUIDE_DEFAULTS + pending R-KPI-GUIDE text"),
        },
        "funnel_of_record": {k: T(v, "state/funnel_chain.json marks / R-FUNNEL") for k, v in (fc.get("marks") or {}).items() if v is not None},
        "funnel_reach_plan": T(fc.get("plan_reach_pct"), "state/funnel_chain.json"),
        "sales_fixed_main_mode": {
            "bridge_card_click_per_link_tap": T(0.90, "R-FUNNEL"), "platform_visit_per_card_click": T(0.90, "R-FUNNEL"),
            "sub_per_platform_visit": T(0.12, "R-FUNNEL"),
            "subs_per_link_tap": T(round(0.9 * 0.9 * 0.12, 4), "R-FUNNEL (product of the three marks)"),
            "money_per_new_sub_first_30d_usd": T(pmf_gate.get("per_fan_usd"), "R-MONEY-FIT / state/pmf_money_gate.json", "owner line: $20 PPV per fan in 30 days (whale-capped)"),
            "monthly_retention_of_subs": A(0.2, 0.4, 0.6, "No renewal rate on record (R-RENEWAL: under 30 due fans, counts only). Base 40% a month = each sub pays $20 in month 1 and keeps paying $20 a month while retained: lifetime $33. Used as a fixed sales number in the main mode."),
        },
        "sales_measured_appendix": {
            "platform_clicks_all_links": M(plat_clicks, "state/stacked_net.json by_link[].stacked.clicks"),
            "platform_signups_all_links": M(plat_signups, "state/stacked_net.json by_link[].stacked.signups", "signups / clicks = measured sub rate vs 12% target"),
            "fans_real": M((sn.get("coverage") or {}).get("fans_real"), "state/stacked_net.json"),
            "net_all_time": M((sn.get("coverage") or {}).get("net_total"), "state/stacked_net.json"),
            "net_per_fan_mean": M(round((sn.get("coverage") or {}).get("net_fans", 0) / max(len(fans), 1), 1), "state/stacked_net.json", "whale-dominated: one fan = $985"),
            "net_month": M({k: v.get("net") for k, v in sm.items()}, "state/stacked_month.json", "Stacked NET by ICT calendar month"),
            "net_nov_by_account": M(((sn.get("coverage_month") or {}).get("by_account")), "state/stacked_net.json coverage_month", "Nov: $910 of $1,215 from one Facebook account (FB1, one whale)"),
            "ig_traced_net_30d": M(cap.get("ig_traced_net"), "state/capacity_check.json", "NET traced to Instagram accounts, 30 days"),
            "net_per_1m_views_traced": M(cap.get("net_per_1m_views_traced"), "state/capacity_check.json", "the market map's money-per-views figure ($4,057 on Nov 26-27, $4,318 on Nov 28) = IG-traced NET 30d / IG views 30d"),
        },
        "goals": {
            "net_path": T(netpath, "state/goals_plan.json (R-GOAL: $200K NET Nov 2026 - Apr 2027, path 2/7/15/30/55/92K)"),
            "net_month_every": T(20000, "state/goals_plan.json net-month"),
            "models_goal": T("4 models x $5K a month by Nov 26, then $200K a month", "owner memory goal-4-models-20k-1126 / models.json M2 goal_month_usd 5000"),
            "accounts_producing_per_model_path": T(acc_path, "state/goals_plan.json (model M2 path)"),
            "nov_net_vs_goal": M({"net": (sn.get("coverage_month") or {}).get("net"), "goal": netpath.get("2026-11")}, "state/stacked_net.json + goals_plan.json"),
        },
        "supply": {
            "pace_rule_table": M(rules.get("R-PACE", {}).get("value"), "state/rules_of_record.json R-PACE", "4 Reels / account / day (C2 2 + C5 2)"),
            "pace_in_code": M(cap.get("pace_per_account_day"), "state/capacity_check.json pace_per_account_day", "code says 6: DRIFT vs the table's 4 (R-POST-CAP, pending, makes the code follow 4)"),
            "trial_reels_per_account_day": M(cap.get("trials_per_account_day"), "state/capacity_check.json"),
            "factory_14d": M({"jobs": 63, "rvs_finished": 45, "published": 2, "plan": 56, "renders": 43, "credits_video_ff": 1610.0},
                             "/root/ap1128/R/funnel.py run 2026-11-29 (state/wake_items, bridge queue, higgsfield_ledger_mirror)", "62-63 started, 45 finished, 2 published in 14 days"),
            "factory_30d": M({"jobs": 197, "rvs_finished": 101, "published": 37, "plan": 120, "renders": 88, "credits_video_ff": 3174.8},
                             "/root/ap1128/R/funnel.py run 2026-11-29"),
            "credits_per_published_reel_14d": M(round(1610.0 / 2), "/root/ap1128/R/funnel.py", "805 credits per published Reel (14 d)"),
            "credits_per_published_reel_30d": M(round(3174.8 / 37), "/root/ap1128/R/funnel.py", "86 credits per published Reel (30 d)"),
            "credits_per_render": M(round(3174.8 / 88, 1), "/root/ap1128/R/funnel.py", "video + first frame credits per render"),
            "usd_per_credit": M(0.01, "core/money.py KLING_USD_PER_CREDIT", "owner-stated for Kling (100 credits per $1), UNCONFIRMED for Higgsfield: Higgsfield plan price not on record (state/costs.json unknown_items)"),
            "tools_usd_month": M(round(sum(i.get("usd_month") or 0 for i in costs.get("items") or []), 2), "state/costs.json"),
            "render_cap_per_reel": M(rules.get("R-RENDER-CAP", {}).get("value"), "R-RENDER-CAP"),
            "spend_caps": M({"day": 50, "month": 200, "job": 30}, "R-SPEND", "credits are not inside the $ caps today (core/spend_caps.py: no $ per credit on record)"),
            "review_states": M(dict(rqc), "state/review_queue.json", f"decision days {rq_days[0] if rq_days else ''} - {rq_days[-1] if rq_days else ''}"),
            "review_median_wait_h": M(188, "coordinator brief (builder R, Nov 28)", "median hours a finished Reel waited in Review; not re-derived here"),
            "review_14d": M({"rejected": 22, "approved": 17}, "/root/ap1128/R/funnel.py"),
            "publish_median_h_output_to_post_14d": M(376.8, "/root/ap1128/R/funnel.py"),
            "qualification_pass_rate": M(((cap.get("supported_by_model") or [{}])[0].get("demand") or {}).get("rate"), "state/capacity_check.json demand.rate", "2 of 13 accounts passed Qualification"),
            "account_lead_days": M(9, "state/capacity_check.json demand.pace.lead_days", "9 days of warm-up, labelled a guess on record"),
            "accounts_on_record": M(Counter(p.get("platform") for p in (J("accounts.json", {}) or {}).get("profiles") or []), "state/accounts.json"),
            "accounts_retired": M(len((J("account_retirements.json", {}) or {}).get("retired") or []), "state/account_retirements.json"),
            "accounts_in_work": M(cap.get("accounts_in_work"), "state/capacity_check.json"),
            "sources_need_rule": T({"production_cluster_per_week": 14, "uses_per_source": 4, "test_cluster": 6}, "R-SUPPLY / R-PROD"),
            "creators_scraped": M(mstat["creators"], "state/sourcing.json handles"),
            "reels_scraped": M(mstat["reels_scraped"], "state/sourcing.json reels"),
            "analyst_auto_reads_per_day": T(36, "R-SOURCE-RESULTS (pending)"),
            "add_sources_week_target": T(20, "R-ADD-SOURCES (pending)"),
        },
        "market": {
            "candidate_clusters": M(len(clusters), "state/market_space.json reel groups (fine) + state/sourcing.json views", "fine groups with 5+ scraped Reels from 3+ creators, plus C2/C5"),
            "look_groups": M(len(looks), "state/market_space.json look groups (fine)"),
            "creator_median_views_median": M(mstat["creator_median_views_median"], "state/sourcing.json handles"),
            "creator_followers_median": M(mstat["creator_followers_median"], "state/sourcing.json handles"),
            "bios_scraped": M(mstat["bios_scraped"], "state/sourcing.json handles"),
            "profile_sides_scraped": M(mstat["profile_sides_scraped"], "state/sourcing.json handles profile_side"),
            "x_log_sd": M(round(lsd_x, 3), "state/sourcing.json reels x", "spread of a Reel's views over its creator's median"),
            "age_curve_share_of_latest": M(agecurve, "state/sourcing.json reels history", "views at age d / latest views"),
            "copy_vs_source_pairs": M({"n": len(pr), "by_basis": dict(Counter(p["basis"] for p in pr)),
                                       "median_ratio": round(S.median(pr_ratios), 4) if pr_ratios else None,
                                       "geo_mean_ratio": round(math.exp(S.mean(math.log(r) for r in pr_ratios)), 4) if pr_ratios else None,
                                       "left_out": pmiss}, "state/zernio_reel_reads.json + reel_lineage.json + episode_cards.json + sourcing.json",
                                      "our direct copy's views / the source Reel's views (or the source creator's median when the exact Reel was not scraped)"),
        },
        "rules_used": {k: {"live": k in rules, "pending": k in pend, "text": (rules.get(k) or pend.get(k) or {}).get("text"),
                           "value": (rules.get(k) or pend.get(k) or {}).get("value")}
                       for k in ("R-US-GATE", "R-KPI-GUIDE", "R-PERSONA-ONE", "R-PROFILE-ONE", "R-GRID-TRY", "R-SUBS-LEVERS", "R-STAGEA",
                                 "R-STAGEA-ATTENTION", "R-STAGEA-SWAP", "R-QUAL", "R-PACE", "R-POST-CAP", "R-REPLACE-PROPOSAL", "R-FIT-LADDER",
                                 "R-NEXT-CLUSTER", "R-CAPACITY", "R-ACCOUNT-DEMAND", "R-SUPPLY", "R-PROD", "R-MONEY-FIT", "R-FUNNEL",
                                 "R-CLUSTER-BIRTH", "R-MODEL-AFTER", "R-RENDER-CAP", "R-SPEND", "R-REEL-REVIEW")},
        "assumptions": {
            "profile_visits_per_reach_today": A(0.003, 0.006, 0.012, "Not measured (API gives 0, no phone readings). Base: the measured IG link taps per view (0.115%) "
                                                "divided by reach/view (0.65) and by the 30% tap target gives 0.59% per reach. Target on record 2.5%."),
            "link_taps_per_profile_visit_today": A(0.15, 0.30, 0.45, "Not measured. Base = the 30% target; the measured taps-per-view product is split evenly around it."),
            "model_appeal_sd": A(0.35, 0.6, 0.9, "Spread (log sd) of a model's face-and-body pull on profile visits between models; no data."),
            "look_effect_sd": A(0.25, 0.45, 0.7, "Spread (log sd) of a persona look's effect on profile visits; the policy ranks looks by the real look groups' creator views, which tell the truth only partly."),
            "look_signal_corr": A(0.0, 0.4, 0.7, "How well the real market look ranking predicts a look's true effect for her."),
            "profile_part_effect_sd": A(0.15, 0.3, 0.5, "Log sd of a profile part's effect on link taps per visit; scraped grids/bios exist, their effect on taps is not in the data."),
            "cluster_model_fit_sd": A(0.3, 0.5, 0.8, "Log sd of how a cluster's real view pull transfers to her (on top of the real per-Reel spread)."),
            "us_share_mean": A(0.2, 0.28, 0.38, "Mean reach-weighted US share of an account's audience. Only reading: 26% of IG card clicks were US (state/link_daily.json)."),
            "us_cue_fix_gain": A(0.02, 0.05, 0.1, "Points of US share one US-cue fix adds."),
            "account_ban_rate_month": A(0.02, 0.05, 0.15, "Share of live accounts lost a month; 3 retirement records (several accounts, warm-up failures), no clean ban rate."),
            "factory_yield": A(0.036, 0.31, 1.0, "Published Reels / planned Reels: low = 14-day measured (2/56), base = 30-day measured (37/120), high = plan pace."),
            "review_minutes_per_reel": A(1.5, 3.0, 5.0, "No timing on record."),
            "owner_decision_delay_days": A(1, 3, 7, "Days Vincent takes to answer a new-model / new-hair / replace / budget card."),
            "new_model_launch_days": A(14, 21, 35, "Days from approved card to a new model's first qualified accounts (faces, accounts, warm-up 9 d guess, qualification)."),
            "account_views_growth_month": A(0.0, 0.0, 0.25, "Monthly growth of an account's views per Reel as it matures; measured views fell Oct->Nov, so base 0."),
            "grid_try_days": A(5, 7, 14, "Days to make and post a 6-carousel grid try."),
            "owner_decisions_capacity_week": A(5, 10, 20, "Cards Vincent can answer a week."),
            "review_hours_capacity_week": A(5, 10, 20, "Human Review hours a week (Elle, COO)."),
            "factory_reels_capacity_day": A(3, 8, 30, "Finished Reels the render factory can make a day today: measured 45 finished in 14 days (3.2/day); 30-day 101 (3.4/day)."),
        },
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "inputs.json").write_text(json.dumps(inputs, indent=1, default=str), encoding="utf-8")
    md = {"clusters": clusters, "looks": looks, "own_reels": own, "pairs": pr, "age_curve": agecurve,
          "lsd_own": lsd_own, "lsd_x": lsd_x, "collected_at": inputs["collected_at"]}
    (out / "market_data.json").write_text(json.dumps(md, default=str), encoding="utf-8")
    print(json.dumps({"own_reels": len(own), "pairs": len(pr), "clusters": len(clusters), "looks": len(looks),
                      "median_30d": S.median(v30) if v30 else None, "lsd_own": round(lsd_own, 3), "lsd_x": round(lsd_x, 3),
                      "ig_visits_per_1m": inputs["traffic"]["ig_bridge_visits_per_1m_views"]["value"]}))


def _by(rows, key):
    d = defaultdict(list)
    for r in rows:
        d[r[key]].append(r["views"])
    return d


if __name__ == "__main__":
    main()
