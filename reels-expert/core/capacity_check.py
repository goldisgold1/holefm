"""Monthly capacity check (PC Claude 2026-11-06; Vincent approved build b17: "views per Reel x Reels x accounts against $200K,
and one scale choice for you").

Daily it recomputes state/capacity_check.json from the last 30 days (Zernio views per posted Reel, Stacked NET last 30 days):
NET per 1M views -> views needed for each month's target -> Reels needed at the MEAN views per Reel -> accounts needed at the
Production pace (4 Reels a day per account). On the 1st of each month (10:00 ICT) it puts ONE card on the Chief of Staff's
board with the numbers and one scale question for Vincent, with its default (keep the current plan) and a date.
Run: python -m core.capacity_check [--dry]
"""
import json
import os
import statistics
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
OUT = STATE / "capacity_check.json"
ICT = ZoneInfo("Asia/Bangkok")
PACE_PER_ACCOUNT_DAY = 6   # picker-1202: a fallback only, steer.LIMITS is the home (read below). ap1129 L1 (Nov 29, owner pick: the table's newer number wins): R-PACE 4 a day per account, also the
                           # R-POST-CAP posting cap (was 6 from R-CAPACITY Nov 17); + up to 12 trials, not views-bearing.
                           # The rule table's R-PACE check reads the number this file really uses: state/capacity_check.json
                           # pace_per_account_day (written by run()), not this literal.
TRIALS_PER_ACCOUNT_DAY = 12
ACCOUNT_CAP = None         # [cap-1117] no account cap (Vincent 2026-11-17 "We shouldnt just have account cap"); see accounts_supported
try:  # the per-account limits live in core/steer.LIMITS (one home)
    try:
        import steer as _ST
    except ImportError:
        from core import steer as _ST
    PACE_PER_ACCOUNT_DAY = int(_ST.LIMITS.get("prod_reels_per_account_day") or PACE_PER_ACCOUNT_DAY)
    TRIALS_PER_ACCOUNT_DAY = int(_ST.LIMITS.get("trial_reels_per_account_day") or TRIALS_PER_ACCOUNT_DAY)
except Exception:  # noqa: BLE001
    _ST = None


def table_pace(table=None):
    """ap1128 M (D4: the rule table wins over hard-coded numbers): the R-PACE value from state/rules_of_record.json, but only once
    the rule R-POST-CAP (filed Nov 28, "code follows the table") is LIVE there. None = keep today's number (6, or steer.LIMITS)."""
    if table is None:
        try:
            table = json.loads((STATE / "rules_of_record.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    rules = {r.get("id"): r for r in (table or {}).get("rules") or [] if isinstance(r, dict)}
    if "R-POST-CAP" not in rules:
        return None
    v = (rules.get("R-PACE") or {}).get("value")
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


# picker-1202 (Dec 2): the R-PACE value in the rule table no longer overrides steer.LIMITS (one home for the number; the table
# describes it, and its R-PACE check reads state/capacity_check.json, which run() writes from this number). table_pace() stays a read.


def accounts_supported(plan=None) -> dict:
    """[cap-1117] Accounts the clusters can fill: the sum over models of steer.accounts_plan accounts_needed. This replaces the
    old fixed cap as the ceiling the $200K path is read against (more accounts than clusters would post nothing)."""
    try:
        p = plan if plan is not None else _ST.accounts_plan()
        rows = p.get("models") or []
        if p.get("error") or not rows:
            return {"n": None, "why": p.get("error") or "no models"}
        return {"n": sum(int(r.get("accounts_needed") or 0) for r in rows), "in_work": sum(int(r.get("accounts_in_work") or 0) for r in rows),
                "clusters": sum(int(r.get("clusters_in_work") or 0) for r in rows), "by_model": rows}
    except Exception as exc:  # noqa: BLE001
        return {"n": None, "why": f"{type(exc).__name__}"}
WORDS = 'Vincent 2026-11-06 (PC Claude chat): "let handle 2345", "fix all"'


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def goal_accounts(goals=None, metric: str = "accounts_producing") -> dict:
    """[cap-1117b] The business path's accounts_producing per month (goals_plan.json; the path's own goals win over OKR copies)."""
    import re as _re
    if goals is None:
        goals = (_load(STATE / "goals_plan.json", {}) or {}).get("goals") or []
    out = {}
    for g in sorted(goals, key=lambda g: bool(_re.match(r"^[a-z_]+-\d{4}-\d{2}$", str(g.get("id") or "")))):
        p = g.get("period") or {}
        if g.get("metric") == metric and p.get("kind") == "month" and not g.get("model") and not g.get("account"):
            try:
                out[str(p.get("month"))] = float(g.get("target"))
            except (TypeError, ValueError):
                pass
    return out


def compute(now: datetime, plan=None, goals=None) -> dict:
    z = _load(STATE / "zernio_reel_reads.json", {})
    views = []
    for rows in z.values():
        for r in rows.values():
            try:
                pub = datetime.fromisoformat(str(r.get("published_at")).replace("Z", "+00:00"))
            except ValueError:
                continue
            v = (r.get("latest") or {}).get("views")
            if v is not None and now - pub <= timedelta(days=30):
                views.append(float(v))
    banner = (_load(STATE / "goals_banner_cache.json", {}) or {}).get("data") or {}
    net30 = next((m.get("value") for m in banner.get("money") or [] if m.get("id") == "net30"), None)
    total = sum(views)
    per_1m = (float(net30) / (total / 1e6)) if net30 is not None and total else None
    med = statistics.median(views) if views else None
    # speed-1203 (Dec 3 stress test): Reels needed = views needed / MEAN views per Reel, because total views = Reels x mean.
    # Views are skewed (30-d median 149 vs mean ~540), so dividing by the median asked for ~3.6x too many Reels. R-CAPACITY
    # names no statistic; the median stays in the output for the cards that quote it.
    mean = (total / len(views)) if views else None
    months = []
    for g in (_load(STATE / "goals_plan.json", {}) or {}).get("goals") or []:
        mid = str(g.get("id") or "")
        if mid.startswith("net-20") and (g.get("period") or {}).get("kind") == "month":
            t = float(g.get("target") or 0)
            v_need = (t / per_1m * 1e6) if per_1m else None
            r_need = (v_need / mean) if v_need and mean else None
            a_need = (r_need / (PACE_PER_ACCOUNT_DAY * 30)) if r_need else None
            months.append({"month": mid[4:], "target": t, "views_needed": round(v_need) if v_need else None,
                           "reels_needed": round(r_need) if r_need else None,
                           "accounts_needed": round(a_need, 1) if a_need else None})
    months.sort(key=lambda m: m["month"])
    # L37: NET per 1M Instagram views must use the NET traced to Instagram accounts; most NET arrives through the Facebook links
    # stacked-net-v1 (PC Claude 2026-11-07, leak audit "Yes, fix all"): NET traced to Instagram accounts comes from the per-fan
    # Stacked read (core/stacked_net.py, hourly), not the old bio-page click model in net_attribution.json
    sn = _load(STATE / "stacked_net.json", {}) or {}
    ig_net = sum(float(a.get("net") or 0) for a in sn.get("by_account") or [] if str(a.get("account_id") or "").startswith("ig_"))
    traced_1m = (ig_net / (total / 1e6)) if total else None
    sup = accounts_supported(plan)
    seats = max(1, int(sup.get("n") or 1))   # this month's accounts (goal path), at least one so the math reads
    gacc = goal_accounts(goals)
    gviews, greels = goal_accounts(goals, "views"), goal_accounts(goals, "reels_per_day")
    for m in months:
        t = m["target"]
        m["accounts_goal"] = gacc.get(m["month"])
        seats_m = max(1, int(m["accounts_goal"] or seats))
        vt = (t / traced_1m * 1e6) if traced_1m else None
        m["views_needed_traced"] = round(vt) if vt else None
        m["accounts_needed_traced"] = round(vt / mean / (PACE_PER_ACCOUNT_DAY * 30), 1) if vt and mean else None
        cap_reels = seats_m * PACE_PER_ACCOUNT_DAY * 30   # views per Reel the goal's own accounts need
        m["views_per_reel_at_cap"] = round(vt / cap_reels) if vt else (round(m["views_needed"] / cap_reels) if m.get("views_needed") else None)
        m["views_per_reel_at_cap_all_net"] = round(m["views_needed"] / cap_reels) if m.get("views_needed") else None
        gv, gr = gviews.get(m["month"]), greels.get(m["month"])   # [cap-1117c] Vincent: "decide from our goals view ... dont assume from our views"
        m["views_per_reel_goal"] = round(gv / (gr * 30)) if gv and gr else None
        m["views_per_reel_at_cap_stats"] = m["views_per_reel_at_cap"]
        if m["views_per_reel_goal"]:
            m["views_per_reel_at_cap"] = m["views_per_reel_goal"]
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "reels_30d": len(views), "views_30d": round(total),
            "median_views_per_reel": round(med) if med else None, "mean_views_per_reel": round(mean) if mean else None, "net_30d": net30,
            "net_per_1m_views": round(per_1m, 2) if per_1m else None, "pace_per_account_day": PACE_PER_ACCOUNT_DAY,
            "ig_traced_net": round(ig_net, 2), "ig_traced_source": f"state/stacked_net.json (per-fan Stacked read, {sn.get('built_ict') or 'not read'})", "net_per_1m_views_traced": round(traced_1m, 2) if traced_1m else None,
            "account_cap": None, "accounts_supported": sup.get("n"), "accounts_in_work": sup.get("in_work"),
            "clusters_in_work": sup.get("clusters"), "supported_by_model": sup.get("by_model"), "seats_used_for_math": seats,
            "trials_per_account_day": TRIALS_PER_ACCOUNT_DAY, "months": months,
            "note": ("NET per 1M views is noisy while volume is small; read the trend, not one month. 'all NET' divides every dollar "
                     "(Facebook links included) by Instagram views, so it is the optimistic bound; 'traced' uses only NET traced to "
                     "Instagram accounts, the honest planning number.")}


def run(dry: bool = False) -> dict:
    now = datetime.now(timezone.utc)
    c = compute(now)
    prev = _load(OUT, {})
    c["cards"] = prev.get("cards") or {}
    loc = now.astimezone(ICT)
    key = loc.strftime("%Y-%m")
    if loc.day == 1 and loc.hour >= 10 and key not in c["cards"] and c["months"]:
        cur = next((m for m in c["months"] if m["month"] == key), c["months"][0])
        nxt = next((m for m in c["months"] if m["month"] > key), None)
        by = (loc.date() + timedelta(days=7)).isoformat()
        body = (f"Vincent approved build b17 (2026-11-06). Last 30 days: {c['reels_30d']} Reels, {c['views_30d']:,} views, median "
                f"{c['median_views_per_reel']} per Reel, NET ${c['net_30d']} = ${c['net_per_1m_views']} per 1M views. This month's "
                f"target ${cur['target']:,.0f} needs ~{cur['views_needed']} views = ~{cur['reels_needed']} Reels = ~{cur['accounts_needed']} "
                f"accounts at {PACE_PER_ACCOUNT_DAY} Reels a day" + (f"; next month ${nxt['target']:,.0f} needs ~{nxt['accounts_needed']} accounts" if nxt else "")
                + ". Scale question for Vincent: add accounts (Elle) / raise views per Reel (Strategist) / adjust the target. "
                f"Default: keep the current plan by {by}.")
        if not dry:
            import auto_verdict as AV
            r = AV._card("custom", "chief", f"Monthly capacity check {key}: one scale choice for Vincent", body, "", f"capacity-{key}", True,
                         links_ok=False)
            c["cards"][key] = (r or {}).get("id")
    lever(c, now, loc, dry)
    gate9(c, now, loc, dry)
    if not dry:
        fd, tmp = tempfile.mkstemp(prefix=".capacity.", dir=str(STATE))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(c, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT)
    return c


def _holds_note() -> str:
    """R-RETURNS: clusters whose extra Reels stopped paying hold their scaling (state/scale_holds.json, core/sensors_watch.py)."""
    holds = _load(STATE / "scale_holds.json", {}) or {}
    rows = holds.get("holds") if isinstance(holds, dict) and "holds" in holds else holds
    rows = list(rows.values()) if isinstance(rows, dict) else (rows or [])
    names = [str(r.get("cluster") or r.get("id") or r) if isinstance(r, dict) else str(r) for r in rows]
    return (" Scaling on hold (extra Reels stopped paying, R-RETURNS): " + ", ".join(names) + ".") if names else ""


def lever(c: dict, now: datetime, loc: datetime, dry: bool) -> None:
    """L37/L19: one scale-lever card a month, as soon as the path needs more than the account cap (not only on the 1st)."""
    key = "lever-" + loc.strftime("%Y-%m")
    seats = c.get("seats_used_for_math") or 1
    over = [m for m in c["months"] if (m.get("accounts_needed_traced") or m.get("accounts_needed") or 0) > (m.get("accounts_goal") or seats)]
    if not over or key in c["cards"]:
        return
    first = over[0]
    apr = c["months"][-1]
    by = (loc.date() + timedelta(days=7)).isoformat()
    rows = "; ".join(f"{m['month']} ${m['target']:,.0f}: {m.get('views_per_reel_at_cap_all_net') or 0:,}-"
                     f"{m.get('views_per_reel_at_cap') or 0:,} views per Reel at {seats} account(s)" for m in c["months"] if m.get("views_per_reel_at_cap"))
    body = (f"{WORDS}. [cap-1117: no account cap; accounts follow clusters at {PACE_PER_ACCOUNT_DAY} Production Reels a day each] The signed $200K path needs more accounts than the clusters can fill ({seats}) in {first['month']}. Last 30 days: {c['reels_30d']} Reels, "
            f"{c['views_30d']:,} views, median {c['median_views_per_reel']} per Reel; NET traced to Instagram ${c['ig_traced_net']} = "
            f"${c['net_per_1m_views_traced']} per 1M views (all NET would be ${c['net_per_1m_views']} per 1M, but most of it came through "
            f"the Facebook links). Needed, all-NET rate to traced rate: {rows}. The real gap is proof that Instagram views turn into money "
            f"(L04 tracing); until then the low number is the hope and the high one the evidence. The path needs ONE lever on top of the cap: (A) views per Reel - the Strategist "
            f"pushes the median from {c['median_views_per_reel']} toward ~{apr.get('views_per_reel_at_cap_all_net'):,}+ by April and Growth lifts money per view; (B) more clusters "
            f"(Vincent or Elle source creators; each 3 clusters fill one more account); (C) a second model on her own accounts once Scarlett's "
            f"position is validated. Also open: R7's margin and cost limits are unset (it reads rolling 30 days; calendar month is your call). "
            f"Default: lever A (views per Reel, Strategist owns it), R7 stays as is; this card re-checks on the 1st "
            f"by {by}." + _holds_note())
    if dry:
        c["cards"][key] = "(dry)"
        return
    import auto_verdict as AV
    r = AV._card("custom", "chief", f"$200K path needs one scale lever ({loc:%b}): views per Reel, more clusters, or a 2nd model",
                 body, "", f"capacity-{key}", True, links_ok=False)
    c["cards"][key] = (r or {}).get("id")


def gate9(c: dict, now: datetime, loc: datetime, dry: bool) -> None:
    """L20: the Gate 9 money floor is set from the first paying cohort once it is 30 days old (Analyst card, once)."""
    if "gate9-floor" in c["cards"]:
        return
    fans = (_load(STATE / "stacked_net.json", {}) or {}).get("fans") or []
    joins = [f.get("joined") for f in fans if isinstance(f, dict) and float(f.get("net") or 0) > 0 and f.get("joined")]
    if not joins:
        return
    first = min(datetime.fromisoformat(str(j).replace("Z", "+00:00")) for j in joins)
    due = first + timedelta(days=30)
    c["gate9_due"] = due.strftime("%Y-%m-%dT%H:%M:%SZ")
    if now < due or dry:
        return
    import auto_verdict as AV
    body = (f"{WORDS}. The first paying cohort (fans who joined from {first:%b %-d}) is now 30 days old. Set the Gate 9 money floor from "
            "its real numbers: revenue per fan in 30 days, renewal share, and NET per 1M views of the Tests that brought them. Write the "
            "floor into the rules of record (python -m core.rules_of_record propose R-GATE9 --value <floor> --words <Vincent's words> ...). "
            "Default: the floor = the cohort's own 30-day revenue per fan, applied from the next release window.")
    r = AV._card("custom", "analyst", "Set the Gate 9 money floor: first cohort is 30 days old", body, "", "capacity-gate9-floor", True,
                 links_ok=False)
    c["cards"]["gate9-floor"] = (r or {}).get("id")


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
