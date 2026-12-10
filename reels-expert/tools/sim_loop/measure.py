"""sim_loop.measure (Dec 2 2026): READ-ONLY measurement of the stress-test inputs from live state.

Reads state/*.json and the bridge queue (sqlite, mode=ro). Writes nothing under state/. Prints one JSON object, or writes it to
the path given with --out (default: tools/sim_loop/out/inputs_measured.json). Chats are never opened; money is counted per fan as
amounts only (no ids, no names). Every number carries its count and date range so the report can label it MEASURED.

Run (low priority, the server is loaded):  nice -n 19 .venv/bin/python -m tools.sim_loop.measure
"""
from __future__ import annotations

import json
import math
import sqlite3
import statistics as stx
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "state"
QUEUE = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
REEL_WS = ("production", "stage_a", "stage_b", "qualification")


def _load(name: str, default=None):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    if not v:
        return None
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(float(v), timezone.utc)
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def dist(xs: list) -> dict:
    """count, median, mean, p10, p90 and the log-normal fit (mu, sigma of ln x for x > 0)."""
    xs = sorted(float(x) for x in xs if x is not None)
    if not xs:
        return {"n": 0}
    q = lambda p: xs[min(len(xs) - 1, max(0, int(round(p * (len(xs) - 1)))))]
    pos = [math.log(x) for x in xs if x > 0]
    return {"n": len(xs), "median": round(stx.median(xs), 2), "mean": round(stx.fmean(xs), 2), "p10": q(0.1), "p90": q(0.9),
            "min": xs[0], "max": xs[-1],
            "ln_mu": round(stx.fmean(pos), 4) if pos else None,
            "ln_sigma": round(stx.pstdev(pos), 4) if len(pos) > 1 else None}


def _range(ts: list) -> list:
    ts = sorted(t for t in ts if t)
    return [ts[0].date().isoformat(), ts[-1].date().isoformat()] if ts else []


def models_map() -> dict:
    m = _load("models.json", {}) or {}
    return {k: (v or {}).get("model") for k, v in (m.get("accounts") or {}).items()}


def accounts() -> dict:
    prof = (_load("accounts.json", {}) or {}).get("profiles") or []
    amap = models_map()
    camps = (_load("campaigns.json", {}) or {}).get("campaigns") or []
    qual = Counter()
    qual_days = []
    for t in camps:
        if t.get("ofm_stage") != "account_qualification":
            continue
        dec = ((t.get("qualification_read") or {}).get("decision") or {}).get("value")
        archived = next((bool(p.get("archived")) for p in prof if p.get("id") == t.get("profile_id")), None)
        if dec in ("QUALIFY", "REPLACE"):
            qual[dec] += 1
            s, e = _ts(t.get("start")), _ts(((t.get("qualification_read") or {}).get("decision") or {}).get("at") or t.get("end"))
            if s and e:
                qual_days.append((e - s).total_seconds() / 86400)
        elif archived:
            qual["archived_undecided"] += 1
        else:
            qual["open"] += 1
    live = [p for p in prof if not p.get("archived")]
    by = Counter((amap.get(p.get("id")), p.get("platform")) for p in live)
    return {"profiles_total": len(prof), "live_by_model_platform": {f"{k[0]}|{k[1]}": v for k, v in by.items()},
            "archived": sum(1 for p in prof if p.get("archived")),
            "qualification_outcomes": dict(qual), "qualification_days_start_to_decision": dist(qual_days),
            "qualified_live_ig": [p.get("id") for p in live if p.get("platform") == "instagram" and not p.get("qualification_failure")]}


def reads() -> dict:
    """Views, reach, profile visits, skip per posted Reel (Zernio reads, latest), grouped by account and by the test stage/vertical."""
    z = _load("zernio_reel_reads.json", {}) or {}
    posts = (_load("reel_posts.json", {}) or {}).get("posts") or []
    camps = {t.get("id"): t for t in (_load("campaigns.json", {}) or {}).get("campaigns") or []}
    amap = models_map()
    by_post = {str(p.get("zernio_post_id")): p for p in posts if p.get("zernio_post_id")}
    rows = []
    for acct, reels in z.items():
        for pid, r in (reels or {}).items():
            lat = r.get("latest") or {}
            if (r.get("age_hours") or 0) < 48 or lat.get("views") is None:
                continue
            p = by_post.get(str(pid)) or {}
            t = camps.get(p.get("test_id") or p.get("requested_test_id")) or {}
            sc = t.get("strategy_cluster") or {}
            rows.append({"account": acct, "model": amap.get(acct), "published": _ts(r.get("published_at")),
                         "views": float(lat.get("views") or 0), "reach": float(lat.get("reach") or 0),
                         "profile_views": lat.get("profileViews"), "website_clicks": lat.get("websiteClicks"),
                         "skip": lat.get("reelsSkipRate"), "stage": t.get("ofm_stage") or ("unknown" if not t else None),
                         "vertical": sc.get("id") if isinstance(sc, dict) else sc})
    out = {"source": "state/zernio_reel_reads.json latest read per Reel, Reels 48 h+ old",
           "all": {**dist([r["views"] for r in rows]), "range": _range([r["published"] for r in rows])}}
    for key in ("account", "stage", "vertical"):
        g = defaultdict(list)
        for r in rows:
            g[str(r[key])].append(r["views"])
        out[f"views_by_{key}"] = {k: dist(v) for k, v in g.items()}
    qual = set(accounts()["qualified_live_ig"])
    q = [r for r in rows if r["account"] in qual]
    qn = [r for r in q if r["stage"] in ("stage_a", "production", "usr_repair", "stage_b")]
    out["qualified_accounts"] = sorted(qual)
    out["views_qualified_accounts_tests"] = {**dist([r["views"] for r in qn]), "range": _range([r["published"] for r in qn])}
    out["views_qualified_accounts_all"] = {**dist([r["views"] for r in q]), "range": _range([r["published"] for r in q])}
    rv, vv = sum(r["reach"] for r in q), sum(r["views"] for r in q)
    out["reach_per_view_qualified"] = {"value": round(rv / vv, 4) if vv else None, "n": len(q), "reach": rv, "views": vv}
    pv = [r for r in q if isinstance(r["profile_views"], (int, float))]
    pvs = sum(r["profile_views"] for r in pv)
    out["profile_visits_per_reach_zernio"] = {"value": round(pvs / sum(r["reach"] for r in pv), 5) if pv and sum(r["reach"] for r in pv) else None,
                                              "n_reels": len(pv), "reels_with_any": sum(1 for r in pv if r["profile_views"]),
                                              "profile_views": pvs, "note": "Zernio per-Reel profileViews (Instagram media insight)"}
    wc = sum(float(r["website_clicks"] or 0) for r in q if isinstance(r["website_clicks"], (int, float)))
    out["website_clicks_qualified"] = wc
    out["skip"] = dist([r["skip"] for r in q if r["skip"] is not None])
    return out


def us_share() -> dict:
    camps = (_load("campaigns.json", {}) or {}).get("campaigns") or []
    qual = set(accounts()["qualified_live_ig"])
    rows, rows_q, dates = [], [], []
    for t in camps:
        for r in ((t.get("qualification_read") or {}).get("rows") or []):
            if r.get("us_pct") is None:
                continue
            rows.append(float(r["us_pct"]))
            dates.append(_ts(t.get("start")))
            if t.get("profile_id") in qual:
                rows_q.append(float(r["us_pct"]))
    n_all = sum(len(((t.get("qualification_read") or {}).get("rows") or [])) for t in camps)
    return {"source": "campaigns.json qualification_read rows us_pct (Insights phone reads)", "all": dist(rows),
            "qualified_accounts": dist(rows_q), "rows_total": n_all, "rows_with_us": len(rows), "range": _range(dates),
            "share_over_30": round(sum(1 for x in rows if x >= 30) / len(rows), 3) if rows else None}


def links() -> dict:
    ld = (_load("link_daily.json", {}) or {}).get("days") or {}
    amap = models_map()
    tot = defaultdict(lambda: Counter())
    days = sorted(ld)
    for d, accts in ld.items():
        for a, c in (accts or {}).items():
            kind = "ig" if a.startswith(("ig_", "instagram")) else "fb" if ("facebook" in a or a.startswith(("fb_", "bonus"))) else "other"
            for k in ("visits", "clicks", "us_clicks"):
                tot[kind][k] += int((c or {}).get(k) or 0)
    return {"source": "state/link_daily.json (bridge page visits = link taps, clicks = card clicks to Stacked)",
            "range": [days[0], days[-1]] if days else [], "days": len(days), "by_kind": {k: dict(v) for k, v in tot.items()}}


def money() -> dict:
    sn = _load("stacked_net.json", {}) or {}
    sm = _load("stacked_month.json", {}) or {}
    sf = _load("stacked_fans.json", {}) or {}
    fans = sn.get("fans")
    per_fan = []
    if isinstance(fans, list):
        for f in fans:
            v = f.get("net") if isinstance(f, dict) else None
            if isinstance(v, (int, float)):
                per_fan.append(float(v))
    elif isinstance(fans, dict):
        for f in fans.values():
            v = (f or {}).get("net") if isinstance(f, dict) else None
            if isinstance(v, (int, float)):
                per_fan.append(float(v))
    per_fan.sort(reverse=True)
    months = {m: {"net": x.get("net"), "count": x.get("count"), "by_type": x.get("by_type")} for m, x in (sm.get("months") or {}).items()}
    days = sf.get("days") or {}
    signups = sum(int((d or {}).get("signups_utc") or 0) for d in days.values())
    members = sum(int((d or {}).get("new_members") or 0) for d in days.values())
    buyers = sum(int((d or {}).get("first_buyers") or 0) for d in days.values())
    by_acct = ((sn.get("coverage_since_links") or {}).get("by_account") or {})
    kind = Counter()
    for a, v in by_acct.items():
        k = "instagram" if a.startswith(("ig_", "instagram")) else "facebook" if ("facebook" in a or a.startswith(("fb_", "bonus"))) else "telegram/other"
        kind[k] += float(v or 0)
    return {"source": "state/stacked_net.json, stacked_month.json, stacked_fans.json (Stacked API, hourly)",
            "net_all_time": (sn.get("coverage") or {}).get("net_total"), "fans": (sn.get("coverage") or {}).get("fans"),
            "fans_real": (sn.get("coverage") or {}).get("fans_real"),
            "per_fan_net_sorted": [round(x, 2) for x in per_fan], "whales_over_200": sum(1 for x in per_fan if x > 200),
            "months": months, "rolling_30d": sm.get("rolling_30d"),
            "fan_days_range": [min(days), max(days)] if days else [], "signups_utc": signups, "new_members": members,
            "first_buyers": buyers, "since_links_by_kind": {k: round(v, 2) for k, v in kind.items()},
            "since_links_from": (sn.get("coverage_since_links") or {}).get("from_ict")}


def making() -> dict:
    try:
        db = sqlite3.connect(QUEUE, uri=True, timeout=10)
    except sqlite3.Error as exc:
        return {"error": str(exc)[:120]}
    jobs = {}
    for jid, st, payload, ca in db.execute("select job_id, state, payload, created_at from jobs"):
        try:
            d = json.loads(payload or "{}")
        except ValueError:
            d = {}
        if d.get("image_job") or d.get("workstream") not in REEL_WS:
            continue
        jobs[jid] = {"state": st, "ws": d.get("workstream"), "created": ca, "cards": len(d.get("reel_cards") or [])}
    ev = defaultdict(dict)
    credits = defaultdict(dict)
    for jid, ts, kind, data in db.execute("select job_id, ts, kind, data from events where kind in ('claimed','completed','stage')"):
        if jid not in jobs:
            continue
        if kind == "claimed":
            ev[jid].setdefault("claimed", ts)
        elif kind == "completed":
            ev[jid]["completed"] = ts
        else:
            try:
                v = (json.loads(data) or {}).get("variables") or {}
                c = float(v.get("higgsfield_credits"))
            except (TypeError, ValueError, AttributeError):
                continue
            credits[jid][v.get("higgsfield_job_id") or (ts, c)] = c
    db.close()
    outcome_all = Counter(j["state"] for j in jobs.values())
    nov20 = datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp()
    recent = {k: j for k, j in jobs.items() if (j["created"] or 0) >= nov20}
    mins = [(ev[k]["completed"] - ev[k]["claimed"]) / 60 for k, j in recent.items()
            if j["state"] == "completed" and "claimed" in ev[k] and "completed" in ev[k] and j["cards"] <= 1]
    cpj = [sum(credits[k].values()) for k, j in jobs.items() if j["state"] == "completed" and credits.get(k)]
    renders = [len(credits[k]) for k, j in jobs.items() if j["state"] == "completed" and credits.get(k)]
    spent_failed = [sum(credits[k].values()) for k, j in jobs.items() if j["state"] in ("failed", "cancelled") and credits.get(k)]
    cr = [datetime.fromtimestamp(j["created"], timezone.utc) for j in jobs.values() if j["created"]]
    return {"source": "/var/lib/dot-bridge/queue.sqlite (read-only): Reel jobs (production, stage_a, stage_b, qualification)",
            "range": _range(cr), "outcomes_all": dict(outcome_all),
            "outcomes_since_nov20": dict(Counter(j["state"] for j in recent.values())),
            "minutes_claim_to_done_one_reel_since_nov20": dist(mins),
            "credits_per_completed_job": dist(cpj), "paid_renders_per_completed_job": dist(renders),
            "credits_spent_on_failed_or_cancelled": dist(spent_failed)}


def review() -> dict:
    rows = []
    try:
        for line in (STATE / "review_log.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    reel = Counter(x.get("action") for x in rows if x.get("label") in ("ok", "reject", "fix"))
    remake = Counter(x.get("action") for x in rows if x.get("label") == "remake")
    md = (_load("machine_review_daily.json", {}) or {}).get("rows") or {}
    both = sum(int(r.get("both") or 0) for r in md.values() if r.get("kind") == "reel")
    misses = sum(int(r.get("misses") or 0) for r in md.values() if r.get("kind") == "reel")
    return {"source": "state/review_log.jsonl (people's Reel decisions), state/machine_review_daily.json",
            "range": _range([_ts(x.get("at")) for x in rows]), "reel_decisions": dict(reel), "remake_decisions": dict(remake),
            "approve_rate": round(reel.get("approve", 0) / max(1, sum(reel.values())), 3), "reel_n": sum(reel.values()),
            "machine_pass_then_people_reject": {"both_judged": both, "misses": misses}}


def posting() -> dict:
    posts = (_load("reel_posts.json", {}) or {}).get("posts") or []
    st = Counter(p.get("status") for p in posts)
    sent = st.get("published", 0) + st.get("failed", 0)
    return {"source": "state/reel_posts.json", "range": _range([_ts(p.get("at")) for p in posts]), "status": dict(st),
            "publish_rate_of_sent": round(st.get("published", 0) / sent, 3) if sent else None}


def supply() -> dict:
    ss = (_load("source_supply.json", {}) or {}).get("clusters") or {}
    use = {}
    for k, v in ss.items():
        u = v.get("usable")
        use[k] = {"usable": len(u) if isinstance(u, list) else u, "production": v.get("production")}
    sys.path.insert(0, str(ROOT / "core"))
    sys.path.insert(0, str(ROOT))
    weeks = {}
    try:
        import cluster_bank as CB
        st = CB.load()
        for cid in ("V-1", "C2", "C5", "C1", "C3"):
            b = CB.bank_of(st, cid) or {}
            weeks[cid] = {"state": b.get("state"), "have": b.get("have"), "weeks": b.get("weeks")}
    except Exception as exc:  # noqa: BLE001 - measurement only
        weeks = {"error": str(exc)[:120]}
    v = _load("verticals.json", {}) or {}
    watching = v.get("watching") or {}
    return {"source": "state/source_supply.json, cluster_bank, state/verticals.json", "clusters": use, "bank": weeks,
            "verticals_approved": sorted((v.get("approved") or {}).keys()), "watching_piles": len(watching),
            "watching_usable_18_plus": sum(1 for x in watching.values() if int((x or {}).get("usable") or 0) >= 18),
            "watching_usable_6_plus": sum(1 for x in watching.values() if int((x or {}).get("usable") or 0) >= 6)}


def tests() -> dict:
    camps = (_load("campaigns.json", {}) or {}).get("campaigns") or []
    out = []
    for t in camps:
        if t.get("ofm_stage") not in ("stage_a", "usr_repair", "production"):
            continue
        qr = t.get("qualification_read") or {}
        sc = t.get("strategy_cluster") or {}
        out.append({"id": t.get("id"), "stage": t.get("ofm_stage"), "vertical": sc.get("id") if isinstance(sc, dict) else sc,
                    "start": t.get("start"), "decision": (qr.get("decision") or {}).get("value"), "reels_read": len(qr.get("rows") or [])})
    return {"source": "state/campaigns.json", "tests": out,
            "stage_a_outcomes": dict(Counter(x["decision"] for x in out if x["stage"] == "stage_a"))}


def caps() -> dict:
    js = _load("job_starter.json", {}) or {}
    rules = {r.get("id"): r for r in (_load("rules_of_record.json", {}) or {}).get("rules") or []}
    out = {"job_starter": {k: js.get(k) for k in ("on", "daily_credit_limit", "monthly_credit_limit", "max_running")},
           "post_cap_per_account_ny_day": (rules.get("R-POST-CAP") or {}).get("value"),
           "jobs_per_day_rule": (rules.get("R-JOBS") or {}).get("value")}
    try:
        sys.path.insert(0, str(ROOT / "core"))
        import autoloop as AL
        m = AL.mode()
        out["autoloop_mode"] = {"jobs_per_day": m.get("jobs_per_day"), "daily_spend_usd": m.get("daily_spend_usd")}
    except Exception as exc:  # noqa: BLE001
        out["autoloop_mode"] = {"error": str(exc)[:100]}
    pa = _load("production_autorelease.json", {}) or {}
    out["production_autorelease"] = {k: pa.get(k) for k in ("on", "batch_mode")}
    return out


def build() -> dict:
    parts = {}
    for name, fn in (("accounts", accounts), ("reads", reads), ("us_share", us_share), ("links", links), ("money", money),
                     ("making", making), ("review", review), ("posting", posting), ("supply", supply), ("tests", tests),
                     ("caps", caps)):
        try:
            parts[name] = fn()
        except Exception as exc:  # noqa: BLE001 - one part failing is reported, never zero
            parts[name] = {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    parts["measured_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return parts


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(__file__).resolve().parent / "out" / "inputs_measured.json"
    if str(out.resolve()).startswith(str(STATE.resolve())):
        raise SystemExit("refusing to write under state/")
    data = build()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    print(json.dumps(data, default=str)[:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
