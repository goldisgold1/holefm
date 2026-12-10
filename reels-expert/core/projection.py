"""projection-1122: the projection engine for the War Map week panel (Vincent 2026-11-22, mockup warmap-week-v3: "Yeah thats good
now implement"). Projections come from REAL data only, never guesses.

The chain, per model:  Reels planned x views per Reel -> x reach per view -> x profile visits per reach -> x link taps per visit
(+ Stories a day x 7 x taps per Story) -> x new fans per tap -> new fans -> x first-PPV rate -> first buyers (x repeat; whale odds);
new fans x $ per fan (first 30 days) -> NET.

Every step carries n (how many things it was read from) and a RANGE = the middle 50% of what happened:
  - samples (views per Reel, reach per view, PVR per cluster): p25 .. p75, middle = median;
  - shares of a count (first PPV 3 of 21, taps per Story 0 of 30): the middle 50% of the share that count allows
    (p +- 0.674 standard errors; 0 of n -> 0 .. the rate at which seeing none is a coin flip);
  - money per fan: the mean +- 0.674 standard errors (most fans pay $0, so p25..p75 of fans would say $0 and hide the buyers).
Below the minimum count (state/projection_settings.json, HUD Settings caps: 20 Reels for per-Reel rates, 20 fans for fan rates)
the step is "rough": blended with the on-record prior (capacity_check.json, the PMF money line, the funnel pass marks) by
n / minimum, and widened to cover the prior's half-to-one-and-a-half band. No data at all = "no data yet", no number.
Ranges multiply low x low, high x high. Tags: measured · rough · no data; the weakest step = no data first, then least data
(n / minimum), then the widest. A step with no data blanks everything after it, unless a measured shortcut over the gap exists
(new fans per Reel view: fans who chatted / views, same 30 days); the answer then says it jumped the gap.

Pure core: spread / rate / step / chain / weakest / funnel / money / pace / rates_from. records() is the only reader (files only).
"""
from __future__ import annotations

import json
import math
import os
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("PROJECTION_STATE_DIR") or ROOT / "state")
SETTINGS = STATE / "projection_settings.json"
DEFAULTS = {"min_reels": 20, "min_fans": 20, "last_reels": 30, "min_weeks": 4}
Z50 = 0.6745          # the middle 50% of a normal
SEVEN_DAYS_H = 168
TAGS = ("measured", "rough", "no data")
NO_DATA = "no data yet"


def settings() -> dict:
    try:
        d = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        v = d.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 1:
            out[k] = int(v)
    return out


# ------------------------------------------------------------------ ranges
def _q(xs: list, q: float) -> float:
    if len(xs) == 1:
        return float(xs[0])
    pos = (len(xs) - 1) * q
    i = int(math.floor(pos))
    f = pos - i
    return float(xs[i]) if i + 1 >= len(xs) else float(xs[i] + (xs[i + 1] - xs[i]) * f)


def spread(samples) -> dict | None:
    xs = sorted(float(x) for x in samples or [] if isinstance(x, (int, float)) and not isinstance(x, bool))
    if not xs:
        return None
    return {"n": len(xs), "lo": _q(xs, 0.25), "mid": float(statistics.median(xs)), "hi": _q(xs, 0.75)}


def rate(k, n) -> dict | None:
    """k of n: the middle 50% of the share this count allows."""
    if not n or n <= 0:
        return None
    k = max(0, min(int(k), int(n)))
    p = k / n
    if k == 0:
        return {"n": int(n), "lo": 0.0, "mid": 0.0, "hi": 1 - 0.5 ** (1 / n)}
    if k == n:
        return {"n": int(n), "lo": 0.5 ** (1 / n), "mid": 1.0, "hi": 1.0}
    se = math.sqrt(p * (1 - p) / n)
    return {"n": int(n), "lo": max(0.0, p - Z50 * se), "mid": p, "hi": min(1.0, p + Z50 * se)}


def per_unit(k, units, n=None) -> dict | None:
    """k events over `units` (fans over views): the middle 50% of k (k +- 0.674 sqrt k), over units. n = k."""
    if not units or units <= 0 or k is None or k <= 0:
        return None
    sd = math.sqrt(k)
    return {"n": int(n if n is not None else k), "lo": max(0.0, k - Z50 * sd) / units, "mid": k / units, "hi": (k + Z50 * sd) / units}


def mean_spread(values) -> dict | None:
    xs = [float(x) for x in values or [] if isinstance(x, (int, float)) and not isinstance(x, bool)]
    if not xs:
        return None
    m = sum(xs) / len(xs)
    se = (statistics.stdev(xs) / math.sqrt(len(xs))) if len(xs) > 1 else m
    return {"n": len(xs), "lo": max(0.0, m - Z50 * se), "mid": m, "hi": m + Z50 * se}


def step(key: str, label: str, data: dict | None, min_n: int, prior=None, prior_src: str | None = None, basis: str = "",
         unit: str = "") -> dict:
    base = {"key": key, "label": label, "min": int(min_n), "basis": basis, "unit": unit,
            **({"prior": prior, "prior_src": prior_src} if prior is not None else {})}
    if not data or not data.get("n"):
        return {**base, "n": 0, "lo": None, "mid": None, "hi": None, "tag": "no data", "text": NO_DATA}
    n, lo, mid, hi = int(data["n"]), float(data["lo"]), float(data["mid"]), float(data["hi"])
    if n >= min_n:
        return {**base, "n": n, "lo": lo, "mid": mid, "hi": hi, "tag": "measured", "text": f"measured on {n}"}
    w = n / float(min_n)
    if prior is not None:
        p = float(prior)
        mid = w * mid + (1 - w) * p
        lo, hi = min(lo, p * 0.5), max(hi, p * 1.5)
        text = f"rough: {n} of {min_n} needed, blended with {prior_src or 'the prior on record'}"
    else:
        lo, hi = lo * 0.5, (hi * 1.5 if hi > 0 else hi)
        text = f"rough: {n} of {min_n} needed, range widened (no prior on record)"
    lo, hi = min(lo, mid), max(hi, mid)
    return {**base, "n": n, "lo": lo, "mid": mid, "hi": hi, "tag": "rough", "text": text}


def _worst(tags) -> str:
    return max((t for t in tags if t in TAGS), key=TAGS.index, default="measured")


def _blank(tag="no data", **extra) -> dict:
    return {"lo": None, "mid": None, "hi": None, "tag": tag, "text": NO_DATA, **extra}


def chain(start: dict, steps: list) -> dict:
    """start x each step: low x low, middle x middle, high x high. A no-data step blanks the result."""
    if start.get("mid") is None or any(s.get("mid") is None for s in steps):
        return _blank()
    lo, mid, hi = float(start["lo"]), float(start["mid"]), float(start["hi"])
    for s in steps:
        lo, mid, hi = lo * s["lo"], mid * s["mid"], hi * s["hi"]
    return {"lo": lo, "mid": mid, "hi": hi, "tag": _worst([start.get("tag", "measured")] + [s.get("tag") for s in steps])}


def _add(a: dict, b: dict) -> dict:
    if a.get("mid") is None or b.get("mid") is None:
        return _blank()
    return {"lo": a["lo"] + b["lo"], "mid": a["mid"] + b["mid"], "hi": a["hi"] + b["hi"], "tag": _worst([a.get("tag"), b.get("tag")])}


def _const(x: float) -> dict:
    return {"lo": float(x), "mid": float(x), "hi": float(x), "tag": "measured", "n": None}


def weakest(steps: list) -> dict | None:
    def width(s):
        if s.get("mid") is None:
            return 0
        return (s["hi"] - s["lo"]) / s["mid"] if s["mid"] else (s["hi"] - s["lo"])
    steps = [s for s in steps if s]
    if not steps:
        return None
    nod = [s for s in steps if s.get("tag") == "no data"]
    under = [s for s in steps if (s.get("n") or 0) < (s.get("min") or 1)]
    if nod:
        w = nod[0]
    elif under:
        w = min(under, key=lambda s: ((s.get("n") or 0) / max(1, s.get("min") or 1), -width(s)))
    else:
        w = max(steps, key=width)
    return {"key": w.get("key"), "label": w.get("label"), "tag": w.get("tag"), "n": w.get("n"), "min": w.get("min"),
            "why": "no data yet" if w.get("tag") == "no data" else ("least data" if (w.get("n") or 0) < (w.get("min") or 1) else "widest range")}


# ------------------------------------------------------------------ the funnel
CHAIN = ("views_per_reel", "reach_per_view", "pv_per_reach", "taps_per_pv", "taps_per_story", "subs_per_tap", "first_ppv", "repeat",
         "whale", "usd_per_fan")


def funnel(r: dict, reels: float, stories_per_day: float, days: int = 7) -> dict:
    """What `reels` Reels and `stories_per_day` Stories bring, step by step (each a range + tag)."""
    reels_r = _const(max(0.0, float(reels or 0)))
    views = chain(reels_r, [r["views_per_reel"]])
    reach = chain(views, [r["reach_per_view"]])
    pv = chain(reach, [r["pv_per_reach"]])
    reel_taps = chain(pv, [r["taps_per_pv"]])
    story_taps = chain(_const(max(0.0, float(stories_per_day or 0)) * days), [r["taps_per_story"]])
    taps = _add(reel_taps, story_taps)
    fans = chain(taps, [r["subs_per_tap"]])
    used = ["views_per_reel", "reach_per_view", "pv_per_reach", "taps_per_pv", "taps_per_story", "subs_per_tap"]
    if fans["mid"] is None and (r.get("fans_per_view") or {}).get("mid") is not None and views["mid"] is not None:
        fans = {**chain(views, [r["fans_per_view"]]), "via": "fans per view",
                "text": "jumped the gap with new fans per Reel view (same 30 days)"}
        used = ["views_per_reel", "fans_per_view"]
    buyers = chain(fans, [r["first_ppv"]])
    out = {"reels": reels_r, "views": views, "reach": reach, "profile_visits": pv, "reel_taps": reel_taps, "story_taps": story_taps,
           "taps": taps, "fans": fans, "first_buyers": buyers, "repeat_buyers": chain(buyers, [r["repeat"]]),
           "whales": chain(fans, [r["whale"]]), "net": chain(fans, [r["usd_per_fan"]])}
    for k in ("first_buyers", "repeat_buyers", "whales", "net"):
        if fans.get("via"):
            out[k]["via"] = fans["via"]
    out["weakest"] = weakest([{**r[k], "key": r[k].get("key") or k} for k in CHAIN if k in r])
    out["used"] = used
    return out


def money(month_so_far: float, week_so_far: float, week_goal, rest_goals: list, week_days_left: float,
          month_days_after_week: float, weekly: dict) -> dict:
    """End of week and end of month NET, two ways, never counting a dollar twice:
    goal-based = month so far + what this week's goal still needs + the month's later weeks' goals (already prorated to days in
    the month); data-based = month so far + the weekly NET range x days left / 7."""
    goal = {"end_of_week": None, "month_end": None}
    if week_goal is not None:
        eow = float(month_so_far) + max(0.0, float(week_goal) - float(week_so_far))
        goal = {"end_of_week": eow, "month_end": eow + sum(float(g) for g in rest_goals or [])}
    if weekly.get("mid") is None:
        data = {"end_of_week": _blank(), "month_end": _blank()}
    else:
        def plus(days):
            f = max(0.0, float(days)) / 7.0
            return {"lo": month_so_far + weekly["lo"] * f, "mid": month_so_far + weekly["mid"] * f, "hi": month_so_far + weekly["hi"] * f,
                    "tag": weekly.get("tag", "measured")}
        data = {"end_of_week": plus(week_days_left), "month_end": plus(week_days_left + month_days_after_week)}
    return {"goal": goal, "data": data, "weekly": weekly}


def pace(so_far, days_gone) -> float | None:
    """This week so far / days gone x 7: a plain count."""
    if so_far is None or not days_gone or days_gone <= 0:
        return None
    return float(so_far) / float(days_gone) * 7


# ------------------------------------------------------------------ records -> rates (pure)
def rates_from(rec: dict, cfg: dict) -> dict:
    pr = rec.get("priors") or {}
    mr, mf = cfg["min_reels"], cfg["min_fans"]
    reads = sorted([x for x in rec.get("reads") or [] if (x.get("age_h") or 0) >= SEVEN_DAYS_H and x.get("views") is not None],
                   key=lambda x: str(x.get("published_at")), reverse=True)[:cfg["last_reels"]]
    vpr = step("views_per_reel", "Views per Reel", spread([x["views"] for x in reads]), mr, pr.get("views_per_reel"),
               "the 30-day median on record (capacity check)", f"last {len(reads)} Reels read 7+ days after posting", "views")
    rpv = step("reach_per_view", "Reach per view", spread([x["reach"] / x["views"] for x in reads if x.get("views") and x.get("reach") is not None]),
               mr, None, None, "the same Reels", "")
    cl = [c for c in rec.get("clusters") or [] if c.get("pvr") is not None and (c.get("reach") or 0) > 0]
    pvr = step("pv_per_reach", "Profile visits per reach", spread([c["pvr"] / 100 for c in cl]), mr, pr.get("pv_per_reach"),
               "the 2.5% pass mark (rule of record)", f"{len(cl)} clusters read by Pixel", "")
    tpv = step("taps_per_pv", "Link taps per profile visit", None, mr, pr.get("taps_per_pv"), "the 30% pass mark",
               "no read ties link taps to profile visits yet", "")
    st = rec.get("stories") or {}
    tps = step("taps_per_story", "Link taps per Story", rate(st.get("taps") or 0, st.get("posted") or 0), mr, None, None,
               f"{st.get('posted') or 0} Stories with a link-tap read", "")
    spt = step("subs_per_tap", "New fans per link tap", None, mf, None, None, "Stacked shows no click counts per link yet", "")
    fans = [f for f in rec.get("fans") or [] if isinstance(f, dict)]
    fpv = step("fans_per_view", "New fans per Reel view", per_unit(len(fans), rec.get("views_30d") or 0), mf, None, None,
               f"{len(fans)} fans who chatted / {int(rec.get('views_30d') or 0):,} Reel views, last 30 days", "")
    buyers = [f for f in fans if float(f.get("u30") or 0) > 0]
    fp = step("first_ppv", "First-PPV rate", rate(len(buyers), len(fans)), mf, pr.get("first_ppv"), "the PMF money line (12%)",
              f"{len(buyers)} of {len(fans)} fans bought", "")
    rp = step("repeat", "Repeat rate", rate(sum(1 for f in buyers if f.get("repeat14")), len(buyers)), mf, pr.get("repeat"),
              "the PMF money line (30%)", f"{len(buyers)} buyers", "")
    wh = step("whale", "Whale odds per fan", rate(sum(1 for f in fans if f.get("whale")), len(fans)), mf, None, None,
              f"{len(fans)} fans", "")
    usd = step("usd_per_fan", "$ per fan (first 30 days)", mean_spread([float(f.get("u30") or 0) for f in fans]), mf,
               pr.get("usd_per_fan"), "the PMF money line ($20 per fan)", f"{len(fans)} fans", "$")
    wk = step("weekly_net", "NET per week", spread(rec.get("weekly_net") or []), cfg.get("min_weeks", 4), pr.get("weekly_net"),
              "the 30-day NET on record (capacity check) / 30 x 7", f"{len(rec.get('weekly_net') or [])} full weeks", "$")
    return {"views_per_reel": vpr, "reach_per_view": rpv, "pv_per_reach": pvr, "taps_per_pv": tpv, "taps_per_story": tps,
            "subs_per_tap": spt, "fans_per_view": fpv, "first_ppv": fp, "repeat": rp, "whale": wh, "usd_per_fan": usd, "weekly_net": wk}


# ------------------------------------------------------------------ the one reader (files only, nothing slow)
def _json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def records(model_id: str, model_name: str, now: datetime | None = None, fan_rows: list | None = None, clusters: list | None = None,
            weekly_net: list | None = None) -> dict:
    """Raw records for one model. fan_rows (chat app summary), clusters (Pixel PVR reads) and weekly_net (past full weeks) are
    passed in by the caller, which already holds them; the rest is read here."""
    now = now or datetime.now(timezone.utc)
    reg = _json(STATE / "models.json", {})
    dflt = reg.get("default") or "M1"
    accs = {k for k, v in (reg.get("accounts") or {}).items() if ((v or {}).get("model") or dflt) == model_id}
    reads, views_30d = [], 0
    cut = now - timedelta(days=30)
    for pid, reels in (_json(STATE / "zernio_reel_reads.json", {}) or {}).items():
        if pid not in accs or not isinstance(reels, dict):
            continue
        for r in reels.values():
            if not isinstance(r, dict):
                continue
            lt = r.get("latest") or {}
            pub, at = _ts(r.get("published_at")), _ts(lt.get("lastUpdated"))
            if not pub or lt.get("views") is None:
                continue
            reads.append({"published_at": r.get("published_at"), "age_h": ((at - pub).total_seconds() / 3600) if at else 0,
                          "views": lt.get("views"), "reach": lt.get("reach")})
            if pub >= cut:
                views_30d += int(lt.get("views") or 0)
    posted = taps = 0
    for pid, days in (_json(STATE / "story_reads.json", {}) or {}).items():
        if pid not in accs or not isinstance(days, dict):
            continue
        for r in days.values():
            if isinstance(r, dict) and "link_taps" in r:
                posted += int(r.get("posted") or 0)
                taps += int(r.get("link_taps") or 0)
    cap = _json(STATE / "capacity_check.json", {}) or {}
    line = _json(STATE / "pmf_money_gate.json", {}) or {}
    marks = {}
    try:
        import funnel_period as FP
        marks = {k[0]: k[3] for k in FP.KPI_SPECS}
    except Exception:  # noqa: BLE001  the marks are priors only
        marks = {}
    fans = [f for f in fan_rows or [] if isinstance(f, dict) and str(f.get("arrived") or "") >= cut.strftime("%Y-%m-%d")]
    priors = {"views_per_reel": cap.get("median_views_per_reel"),
              "pv_per_reach": (float(marks["pvr"]) / 100) if isinstance(marks.get("pvr"), (int, float)) else 0.025,
              "taps_per_pv": (float(marks["bio_link"]) / 100) if isinstance(marks.get("bio_link"), (int, float)) else None,
              "first_ppv": line.get("first_ppv"), "repeat": line.get("repeat"), "usd_per_fan": line.get("per_fan_usd"),
              "weekly_net": (float(cap["net_30d"]) / 30 * 7) if isinstance(cap.get("net_30d"), (int, float)) else None}
    return {"model": model_id, "name": model_name, "reads": reads, "views_30d": views_30d, "clusters": clusters or [],
            "stories": {"posted": posted, "taps": taps}, "fans": fans, "weekly_net": weekly_net or [], "priors": priors}
