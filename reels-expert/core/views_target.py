"""views_target (ap1129 STG, Build 2): the views a Reel she needs, per model, worked back from her money goal, weekly. A GUIDE figure.

Today the guide is a fixed 3,000 views a Reel (the owner's number). This module works it BACK FROM HER GOAL, per model:
  monthly money goal (models.json goal_month_usd, the one home autoloop also reads)
  / money per new sub (R-MONEY-FIT per_fan_usd: the owner's $20 a fan in 30 days)            = subs needed
  / subs per platform visit -> platform visits / card click -> card clicks / link tap -> link taps / profile visit
  -> profile visits / reach -> reach / view                                                     = views needed in the month
  / Reels she can post in the month (her Instagram accounts in Production x R-PACE x days)     = views needed a Reel
Each step uses HER measured rate where a real reading exists (Instagram accounts of that model, last 30 days, and the reading's
denominator at least the R-KPI-GUIDE sample: 3,000 views for a rate on views or reach, 300 for a rate on visits, taps or clicks), else
the R-FUNNEL target rate. Every input says measured or target/assumed, with its source and date; the result shows its working.
Until at least one real reading exists for her the number stays 3,000 and says "assumed" (the working is still shown).

NOT a verdict: nothing judges a Reel or a try with this figure. R-KPI-GUIDE's "no pass or fail on a try before 3,000 views on it" is a
minimum SAMPLE (how much evidence before judging) and stays exactly as it is; this is a TARGET (how many views the goal needs).
Read-only, except snapshot(): ONE writer of state/funnel_views_target.json (store_register "funnel.*" = Money & funnel), once a week,
only while R-VIEWS-TARGET is in force (auto_verdict.run calls weekly()).
CLI: python -m core.views_target [MODEL]        print the working (writes nothing)
     python -m core.views_target --snapshot     write this week's snapshot (only while the rule is in force)
"""
from __future__ import annotations

import json
import os
import re
import sys
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("VIEWS_TARGET_STATE_DIR") or ROOT / "state")
OUT_NAME = "funnel_views_target.json"
RULE = "R-VIEWS-TARGET"
OWNER_NUMBER = 3000          # the owner's fixed number today (R-KPI-GUIDE's 3,000; as a target it stays until a reading exists)
MIN_VIEWS, MIN_EVENTS = 3000, 300   # R-KPI-GUIDE sample numbers ("before 3,000 views", "until 300 profile visits")
WINDOW_D = 30
RULE_HOOK = None             # tests: fn(rule_id) -> rule dict or None
INPUTS_HOOK = None           # tests: fn(model, now) -> inputs dict (see _inputs)
STEPS = (  # key, plain name, R-FUNNEL words, the reading's denominator kind
    ("reach", "reach per view", r"reach (\d+(?:\.\d+)?)%", "views"),
    ("visits", "profile visits per reach", r"profile visits (\d+(?:\.\d+)?)%", "views"),
    ("taps", "bio-link taps per profile visit", r"bio-link taps (\d+(?:\.\d+)?)%", "events"),
    ("cards", "bridge-card clicks per link tap", r"bridge-card clicks (\d+(?:\.\d+)?)%", "events"),
    ("platform", "platform visits per card click", r"platform visits (\d+(?:\.\d+)?)%", "events"),
    ("subs", "subs per platform visit", r"subscribers (\d+(?:\.\d+)?)%", "events"),
)


def _rule(rule_id: str) -> dict | None:
    if RULE_HOOK:
        return RULE_HOOK(rule_id)
    try:
        import rules_of_record as RR
        t = RR.load() or {}
    except Exception:  # noqa: BLE001
        return None
    return next((r for r in t.get("rules") or [] if isinstance(r, dict) and r.get("id") == rule_id), None)


def on() -> bool:
    return _rule(RULE) is not None


def funnel_targets() -> dict:
    """R-FUNNEL's step rates from its own words (fractions). A step whose words cannot be read is missing."""
    text = " ".join(str((_rule("R-FUNNEL") or {}).get("text") or "").split())
    out = {}
    for key, _name, pat, _d in STEPS:
        m = re.search(pat, text, re.I)
        if m:
            out[key] = float(m.group(1)) / 100
    return out


def _f(v):
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ pure: the working
def compute(model: str, inp: dict) -> dict:
    """Pure. inp = {name, goal_usd, goal_src, per_sub_usd, per_sub_src, accounts_prod, pace, pace_src, days, month, targets,
    readings: {step: {num, den, src, date}}}. Returns the figure, every input labelled, and the working in plain words."""
    name = inp.get("name") or model
    tg = inp.get("targets") or {}
    lines, labels = [], []
    rates = {}
    measured = 0
    for key, plain, _pat, dkind in STEPS:
        r = (inp.get("readings") or {}).get(key) or {}
        num, den = _f(r.get("num")), _f(r.get("den"))
        need = MIN_VIEWS if dkind == "views" else MIN_EVENTS
        if den is not None and den >= need and num is not None and 0 <= num <= den:   # a rate over 100% = sources that do not line up
            rate, kind = num / den, "measured"
            src = f"{r.get('src')} ({num:,.0f} of {den:,.0f}, {r.get('date')})"
            measured += 1
        elif key in tg:
            rate, kind = tg[key], "target"
            src = "R-FUNNEL" + ((f" (her reading {num:,.0f} of {den:,.0f} is over 100%: the two sources do not line up, not a reading)"
                                 if num is not None and num > den else f" (her reading {num:,.0f} of {den:,.0f} is under the {need:,} sample)")
                                if den else " (no reading for her)")
        else:
            rate, kind, src = None, "missing", "R-FUNNEL words cannot be read"
        rates[key] = rate
        labels.append({"input": plain, "value": rate, "kind": kind, "source": src})
    base = {"model": model, "name": name, "month": inp.get("month"), "inputs": labels, "measured_steps": measured,
            "owner_number": OWNER_NUMBER, "guide_only": True}
    goal, per_sub = _f(inp.get("goal_usd")), _f(inp.get("per_sub_usd"))
    labels[:0] = [{"input": "monthly money goal", "value": goal, "kind": "target", "source": inp.get("goal_src")},
                  {"input": "money per new sub", "value": per_sub, "kind": "target", "source": inp.get("per_sub_src")},
                  {"input": "Reels a day per account", "value": inp.get("pace"), "kind": "target", "source": inp.get("pace_src")},
                  {"input": "her Instagram accounts in Production", "value": inp.get("accounts_prod"), "kind": "measured",
                   "source": inp.get("accounts_src")}]

    def assumed(why: str, calc=None):
        return {**base, "views_per_reel": OWNER_NUMBER, "kind": "assumed", "calculated": calc, "why": why,
                "working": lines + [f"So the guide stays {OWNER_NUMBER:,} views a Reel (assumed, the owner's number): {why}"]}

    if not goal:
        return assumed(f"no monthly money goal on record for {name} (models.json goal_month_usd)")
    if not per_sub:
        return assumed("no money per sub on record (R-MONEY-FIT per_fan_usd)")
    if any(rates[k] is None for k, *_ in STEPS):
        return assumed("a step of R-FUNNEL cannot be read")
    subs = goal / per_sub
    lines.append(f"Goal ${goal:,.0f} a month / ${per_sub:,.0f} a new sub = {subs:,.0f} new subs.")
    need, cur = subs, "new subs"
    needed = {"new subs": round(subs)}   # stagea2-1202 C-VD07: every step's monthly need (link taps = the goal loop's link visits)
    for key, plain, *_ in reversed(STEPS):
        r = rates[key]
        if r <= 0:
            return {**base, "views_per_reel": None, "kind": "not reachable", "calculated": None,
                    "why": f"her measured {plain} is 0: no number of views reaches the goal at that rate",
                    "working": lines + [f"Her measured {plain} is 0, so the goal cannot be reached at today's rate (fix that step first)."]}
        nxt = need / r
        lab = next(x for x in labels if x["input"] == plain)
        word = {"reach": "views", "visits": "reach", "taps": "profile visits", "cards": "link taps", "platform": "card clicks",
                "subs": "platform visits"}[key]
        lines.append(f"{need:,.0f} {cur} / {r:.2%} {plain} ({lab['kind']}) = {nxt:,.0f} {word}.")
        need, cur = nxt, word
        needed[word] = round(nxt)
    base["needed"] = needed
    views_month = need
    acc, pace, days = int(inp.get("accounts_prod") or 0), _f(inp.get("pace")), int(inp.get("days") or 30)
    if not acc or not pace:
        return assumed(f"{name} has no Instagram account in Production yet, so the views cannot be divided over her Reels",
                       calc={"views_month": round(views_month)})
    reels = acc * pace * days
    per = views_month / reels
    lines.append(f"{views_month:,.0f} views / ({acc} account{'s' if acc != 1 else ''} x {pace:g} Reels a day x {days} days = {reels:,.0f} "
                 f"Reels) = {per:,.0f} views a Reel.")
    if not measured:
        return assumed("no real reading for her yet: every step above is the R-FUNNEL target, nothing is measured",
                       calc={"views_month": round(views_month), "reels_month": reels, "views_per_reel": round(per)})
    return {**base, "views_per_reel": round(per), "kind": "calculated", "views_month": round(views_month), "reels_month": reels,
            "why": f"{measured} of {len(STEPS)} funnel steps measured for her; the rest are the R-FUNNEL targets",
            "working": lines + [f"Guide: {round(per):,} views a Reel this month (calculated, {measured} step"
                                f"{'s' if measured != 1 else ''} measured). A guide only: no verdict reads it."]}


# ------------------------------------------------------------------ live inputs (read-only)
def link_target(model: str | None) -> dict | None:
    """stagea2-1202 C-VD07: link visits (bio-link taps) needed a month for her money goal, read from the latest weekly snapshot
    (worked back through R-FUNNEL; measured steps where she has readings). None = no goal on record or no snapshot yet."""
    d = _read(STATE / OUT_NAME, {}) or {}
    rows = (((d.get("weeks") or {}).get(d.get("latest")) or {}).get("models") or {})
    if model in (None, "all"):
        model = next((k for k, v in rows.items() if (v.get("needed") or {}).get("link taps")), None)
    m = rows.get(model) or {}
    n = (m.get("needed") or {}).get("link taps")
    goal = next((i.get("value") for i in m.get("inputs") or [] if i.get("input") == "monthly money goal"), None)
    if not n or not goal:
        return None
    return {"need": int(n), "goal": float(goal), "kind": m.get("kind"), "week": d.get("latest")}


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s):
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def pace_per_account_day() -> int | None:
    """picker-1202: normal (Production) Reels per account a day from their one home, core/steer.LIMITS. None when unreadable."""
    try:
        import steer as _ST
        return int(_ST.LIMITS["prod_reels_per_account_day"])
    except Exception:  # noqa: BLE001  missing is missing, never a made-up number
        return None


def _inputs(model: str, now: datetime) -> dict:
    if INPUTS_HOOK:
        return INPUTS_HOOK(model, now)
    import models as M
    md = M.load()
    m = (md.get("models") or {}).get(model) or {}
    accs = [a for a in M.accounts(md) if a.get("model") == model]
    ig = {str(a.get("profile_id")) for a in accs if str(a.get("profile_id") or "").startswith("ig_")}
    import state as S
    prod = {t.get("profile_id") for t in S.get_campaigns() if isinstance(t, dict) and t.get("ofm_stage") == "production"
            and not t.get("failed") and not t.get("archived") and t.get("profile_id") in ig}
    since = now - timedelta(days=WINDOW_D)
    rd: dict = {}
    # reach per view: her Reels' Zernio reads, last 30 days
    z = _read(STATE / "zernio_reel_reads.json", {})
    v = r_ = 0.0
    for acc in ig:
        for row in (z.get(acc) or {}).values():
            pub = _ts(row.get("published_at"))
            lt = row.get("latest") or {}
            if pub and pub >= since and _f(lt.get("views")) and _f(lt.get("reach")) is not None:
                v += float(lt["views"])
                r_ += float(lt["reach"])
    rd["reach"] = {"num": r_, "den": v, "src": "Zernio reads of her Instagram Reels, last 30 days", "date": now.date().isoformat()}
    # profile visits per reach: phone readings only (the API gives 0 on every Reel, so it is not a reading)
    pm = (_read(STATE / "phone_metrics.json", {}) or {}).get("days") or {}
    pv = pr = 0.0
    for day, rows in pm.items():
        if not isinstance(rows, dict) or (_ts(day + "T00:00:00Z") or now) < since:
            continue
        for acc, x in rows.items():
            if acc in ig and isinstance(x, dict) and _f(x.get("profile_visits")) is not None and _f(x.get("reach")):
                pv += float(x["profile_visits"])
                pr += float(x["reach"])
    rd["visits"] = {"num": pv, "den": pr, "src": "phone readings (phone_metrics.json), last 30 days", "date": now.date().isoformat()}
    # link taps (bridge visits) and card clicks: link_daily, last 30 days
    ld = (_read(STATE / "link_daily.json", {}) or {}).get("days") or {}
    bv = bc = 0.0
    for day, rows in ld.items():
        if (_ts(day + "T00:00:00Z") or now) < since:
            continue
        for acc, x in (rows or {}).items():
            if acc in ig and isinstance(x, dict):
                bv += _f(x.get("visits")) or 0
                bc += _f(x.get("clicks")) or 0
    rd["taps"] = {"num": bv, "den": pv, "src": "bridge visits (link_daily.json) / phone profile visits", "date": now.date().isoformat()}
    rd["cards"] = {"num": bc, "den": bv, "src": "bridge card clicks / bridge visits (link_daily.json), last 30 days",
                   "date": now.date().isoformat()}
    # platform visits and subs: the Stacked links of her Instagram accounts (stacked_net.json, since the links began)
    sn = _read(STATE / "stacked_net.json", {}) or {}
    sc = ss = 0.0
    for b in sn.get("by_link") or []:
        if set(b.get("account_ids") or []) & ig:
            sc += _f((b.get("stacked") or {}).get("clicks")) or 0
            ss += _f((b.get("stacked") or {}).get("signups")) or 0
    built = str(sn.get("built_ict") or "date not on file")
    rd["platform"] = {"num": sc, "den": bc, "src": "Stacked clicks of her Instagram links (stacked_net.json) / bridge card clicks",
                      "date": built}
    rd["subs"] = {"num": ss, "den": sc, "src": "Stacked signups / Stacked clicks of her Instagram links (stacked_net.json)", "date": built}
    mf = (_rule("R-MONEY-FIT") or {}).get("value") or {}
    pace = pace_per_account_day()   # picker-1202: from the one home (steer.LIMITS), not the R-PACE rule's copy
    days = monthrange(now.year, now.month)[1]
    return {"name": m.get("name") or model, "goal_usd": m.get("goal_month_usd"),
            "goal_src": "models.json goal_month_usd (her monthly NET goal; the same field autoloop reads)",
            "per_sub_usd": mf.get("per_fan_usd") if isinstance(mf, dict) else None,
            "per_sub_src": "R-MONEY-FIT per_fan_usd (Vincent Nov 22: $20 a fan in 30 days)",
            "accounts_prod": len(prod), "accounts_src": "her Instagram accounts with a running Production Test (campaigns)",
            "pace": pace, "pace_src": "core/steer.LIMITS prod_reels_per_account_day: normal Reels per account a day (Vincent Dec 2: 6 normal + 12 trials)",
            "days": days, "month": now.strftime("%Y-%m"), "targets": funnel_targets(), "readings": rd}


def view(model: str | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if model:
        mids = [model]
    else:
        import models as M
        mids = sorted((M.load().get("models") or {}).keys()) if not INPUTS_HOOK else []
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "week": week_key(now), "rule_in_force": on(),
            "models": {mid: compute(mid, _inputs(mid, now)) for mid in mids}}


def week_key(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def snapshot(now: datetime | None = None, models: list | None = None, force: bool = False) -> dict:
    """The one writer: this week's figures into state/funnel_views_target.json (last 12 weeks kept). Only while R-VIEWS-TARGET is in
    force; a week already written is not rewritten unless force."""
    if not on():
        return {"written": False, "why": f"{RULE} is not in force"}
    now = now or datetime.now(timezone.utc)
    p = STATE / OUT_NAME
    d = _read(p, {}) or {}
    wk = week_key(now)
    weeks = d.get("weeks") or {}
    if wk in weeks and not force:
        return {"written": False, "why": f"week {wk} already written"}
    if models is None:
        v = view(now=now)
    else:
        v = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "week": wk, "models": {m: compute(m, _inputs(m, now)) for m in models}}
    weeks[wk] = v
    d["weeks"] = {k: weeks[k] for k in sorted(weeks)[-12:]}
    d["latest"] = wk
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)
    return {"written": True, "week": wk}


def weekly(live: bool = True) -> dict:
    """Hourly hook (auto_verdict.run): writes once a week, only while the rule is in force. Never raises."""
    try:
        return snapshot() if live else {"written": False, "why": "preview"}
    except Exception as exc:  # noqa: BLE001
        return {"written": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


if __name__ == "__main__":
    if "--snapshot" in sys.argv:
        print(json.dumps(snapshot(force="--force" in sys.argv), indent=1))
    else:
        args = [a for a in sys.argv[1:] if not a.startswith("-")]
        v = view(args[0] if args else None)
        for mid, r in v["models"].items():
            print(f"== {r['name']} ({mid}), {r['month']}: {r['views_per_reel'] if r['views_per_reel'] is not None else '-'} "
                  f"views a Reel ({r['kind']})")
            for x in r["inputs"]:
                val = x["value"]
                val = f"{val:.2%}" if isinstance(val, float) and val < 1 else val
                print(f"   {x['input']}: {val}  [{x['kind']}; {x['source']}]")
            for ln in r["working"]:
                print("   " + ln)
        print(f"rule {RULE} in force: {v['rule_in_force']}")
