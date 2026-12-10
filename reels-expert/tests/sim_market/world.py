"""The synthetic market (hidden truths the policy cannot see), drawn from the real scraped market wherever the data has it.

REAL DATA (state/sourcing.json + market_space.json, collected by collect.py into market_data.json):
  - candidate clusters = the market's fine Reel groups with 5+ scraped Reels from 3+ creators, plus our C2 / C5 production sources;
    every simulated Reel's pull is a bootstrap draw of a REAL scraped Reel's outperformance x (its views / its creator's median);
  - the policy-visible cluster score (median x, trend, crowding, weekly supply) is the market map's own;
  - trend / decay per cluster = the real slope of log x over posting date, after correcting each Reel for its age (real age curve);
  - source supply per cluster = its real scraped Reels (bank) + its real weekly new Reels, each source used at most 4 times (R-PROD);
  - look groups and their ranking signal = the real look groups and the log median views of the creators who wear them;
  - our views per Reel = account base views (MEASURED: our 30-day median) x x_source x residual noise (MEASURED: our spread minus the
    market's spread) x a hidden cluster-model fit; the copy gap vs the source creator is MEASURED from 18 pairs and reported.
ASSUMPTIONS (inputs.json "assumptions", low / base / high): profile visits per reach, link taps per visit, model appeal spread, look
effect spread and how well the market ranking predicts it, profile part effects, cluster-model fit spread, US share, bans.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

DATA_DEFAULT = "/root/ap1129/MKT/market_data.json"
LOG_REF_DAY = date(2026, 11, 27)   # the scrape's metrics day


def load_market(path=DATA_DEFAULT) -> dict:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    age = {int(k): v[0] for k, v in d["age_curve"].items()}
    ages = sorted(age)

    def share(days):
        k = max([a for a in ages if a <= days] or [0])
        return max(age.get(k, 1.0), 0.3)

    clusters = []
    for c in d["clusters"]:
        xs, pts = [], []
        for r in c["reels"]:
            if not r.get("x") or r["x"] <= 0:
                continue
            ad = (LOG_REF_DAY - date.fromisoformat(r["posted"])).days
            xc = r["x"] / share(max(ad, 0))          # age-corrected outperformance
            xs.append(math.log(xc))
            pts.append((ad, math.log(xc)))
        if len(xs) < 5:
            continue
        slope = None
        if len(pts) >= 8:
            a = np.array(pts, float)
            if a[:, 0].std() > 3:
                slope = float(-np.polyfit(a[:, 0] / 30.0, a[:, 1], 1)[0])   # per 30 days of newer posting date
        s = c.get("score") or {}
        trend = s.get("trend") or "steady"
        mx = s.get("median_x") or math.exp(float(np.median(xs)))
        clusters.append({"id": c["id"], "logx": np.array(xs), "slope": slope, "n_bank": len(xs),
                         "weekly_supply": float(s.get("weekly_supply") or 0.0), "crowding": float(s.get("crowding") or 0.0),
                         "trend": trend,
                         # policy-visible rank (re-stated "code's top-ranked" pick, R-NEXT-CLUSTER): market median x, trend, crowding
                         "rank": math.log(max(mx, 0.05)) + {"rising": 0.3, "fading": -0.3}.get(trend, 0.0) - 0.5 * float(s.get("crowding") or 0)})
    slopes = np.array([c["slope"] for c in clusters if c["slope"] is not None])
    looks = [{"id": l["id"], "signal": l["log_creator_median_views"]} for l in d["looks"]]
    sig = np.array([l["signal"] for l in looks])
    for l in looks:
        l["z"] = float((l["signal"] - sig.mean()) / (sig.std() or 1))
    own = d["own_reels"]
    pairs = d["pairs"]
    bank = np.concatenate([c["logx"] for c in clusters])
    nb = np.array([c["n_bank"] for c in clusters], dtype=np.int64)
    off = np.concatenate([[0], np.cumsum(nb)[:-1]]).astype(np.int64)
    # equal weight per production cluster (production splits Reels evenly between C2 and C5)
    calib = np.concatenate([np.resize(c["logx"], 600) for c in clusters if c["id"] in ("C2", "C5")] or [np.zeros(1)])
    return {"_calib": calib, "_bank": bank, "_n": nb, "_off": off, "clusters": clusters, "slopes": np.clip(slopes, -1.0, 0.5), "looks": looks, "lsd_own": d["lsd_own"], "lsd_x": d["lsd_x"],
            "resid_sd": math.sqrt(max(d["lsd_own"] ** 2 - d["lsd_x"] ** 2, 0.05)),
            "own_views": np.array([r["views"] for r in own], float), "pair_ratios": np.array([p["ratio"] for p in pairs], float),
            "n_pairs": len(pairs), "age_share": share}


@dataclass
class Assume:
    """One assumption set. Every field marked in inputs.json as ASSUMPTION; the sales numbers are FIXED at the targets on record."""
    base_views: float = 146.5           # MEASURED 30-day median views per Reel (or the target 3,194 in 'target traffic' runs)
    copy_beta: float = 0.5               # ASSUMPTION: share (in log) of a source Reel's outperformance our copy keeps (18 pairs cannot fix it)
    reach_per_view: float = 0.65        # MEASURED
    pvr_today: float = 0.006            # ASSUMPTION base (profile visits / reach of today's look)
    tap_today: float = 0.30             # ASSUMPTION base (link taps / profile visit, today's profile)
    appeal_sd: float = 0.6
    look_sd: float = 0.45
    look_corr: float = 0.4
    part_sd: float = 0.3
    fit_sd: float = 0.5
    us_mean: float = 0.28
    us_fix_gain: float = 0.05
    ban_month: float = 0.05
    factory_yield: float = 0.31          # MEASURED 30-day published / planned
    pace: float = 4.0                    # R-PACE (table) Reels / account / day
    qual_pass: float = 2 / 13            # MEASURED
    owner_delay: float = 3.0
    launch_days: float = 21.0
    acc_lead_days: float = 9.0           # on record (a guess)
    views_growth_month: float = 0.0
    grid_days: float = 7.0
    phone_on: float = 1.0                # share of days with phone readings (MEASURED today: 0)
    looks_per_model: int = 6
    # sales fixed at the targets on record (main mode)
    subs_per_tap: float = 0.9 * 0.9 * 0.12
    usd_per_sub_month: float = 20.0
    retention: float = 0.4
    credits_per_reel: float = 86.0       # MEASURED 30 d (805 in the last 14 d)
    usd_per_credit: float = 0.01         # owner-stated for Kling; Higgsfield price not on record


SETS = {
    "low": dict(copy_beta=0.25, pvr_today=0.003, tap_today=0.15, appeal_sd=0.35, look_sd=0.25, look_corr=0.0, part_sd=0.15, fit_sd=0.3, us_mean=0.20,
                us_fix_gain=0.02, ban_month=0.15, factory_yield=0.036, owner_delay=7, launch_days=35, views_growth_month=0.0,
                qual_pass=2 / 13, credits_per_reel=805.0),
    "base": dict(),
    "high": dict(copy_beta=1.0, pvr_today=0.012, tap_today=0.45, appeal_sd=0.9, look_sd=0.7, look_corr=0.7, part_sd=0.5, fit_sd=0.8, us_mean=0.38,
                 us_fix_gain=0.10, ban_month=0.02, factory_yield=1.0, owner_delay=1, launch_days=14, views_growth_month=0.25,
                 qual_pass=0.5, credits_per_reel=86.0),
}


def assume(name="base", **kw) -> Assume:
    a = Assume(**SETS[name])
    for k, v in kw.items():
        setattr(a, k, v)
    return a


@dataclass
class ModelTruth:
    appeal: float                      # log multiplier on profile visits (face and body)
    looks: list                        # [{id, z, g}] g = true log effect; index 0 = her current look
    fit: np.ndarray                    # per cluster log fit of her copies
    parts: np.ndarray                  # [6, versions] true log effect of each profile part version (version 0 = current)
    viable: bool = False
    best_pvr: float = 0.0
    best_tap: float = 0.0
    meta: dict = field(default_factory=dict)


def draw_model(rng, mk, a: Assume, appeal=None, current_is_today=False, line_pv=0.025, line_tap=0.30) -> ModelTruth:
    nl = a.looks_per_model
    idx = rng.choice(len(mk["looks"]), size=min(nl, len(mk["looks"])), replace=False)
    looks = []
    for j, i in enumerate(idx):
        z = mk["looks"][i]["z"]
        g = a.look_sd * (a.look_corr * z + math.sqrt(max(1 - a.look_corr ** 2, 0)) * rng.normal())
        looks.append({"id": mk["looks"][i]["id"], "z": z, "g": g})
    if current_is_today:
        looks[0]["g"] = 0.0             # today's look is the measured one by definition
    ap = rng.normal(0, a.appeal_sd) if appeal is None else appeal
    fit = rng.normal(0, a.fit_sd, size=len(mk["clusters"]))
    parts = rng.normal(0, a.part_sd, size=(6, 3))
    parts[:, 0] = 0.0
    pvrs = [a.pvr_today * math.exp(ap + l["g"]) for l in looks]
    tap_best = min(0.95, a.tap_today * math.exp(np.clip(parts, 0, None).max(axis=1).sum()))
    t = ModelTruth(appeal=ap, looks=looks, fit=fit, parts=parts)
    t.best_pvr, t.best_tap = max(pvrs), tap_best
    t.viable = t.best_pvr >= line_pv and t.best_tap >= line_tap
    return t


def draw_model_conditioned(rng, mk, a: Assume, viable: bool, tries=4000, line_pv=0.025, **kw) -> ModelTruth:
    """A world where a winning combination exists (viable=True: her best look pulls 1x-3x the 2.5% line and a profile reaching 30%
    exists) or where none can work (viable=False: her best look pulls 0.25x-1x the line). The appeal is set from that draw, so both
    kinds of world are tested near the line, where the decision is hard. Returns the first draw that matches."""
    for _ in range(tries):
        want = line_pv * math.exp(rng.uniform(0.0, math.log(3.0))) if viable else line_pv * math.exp(rng.uniform(math.log(0.25), -1e-3))
        t = draw_model(rng, mk, a, appeal=0.0, line_pv=line_pv, **kw)
        gbest = max(l["g"] for l in t.looks)
        ap = math.log(want / a.pvr_today) - gbest
        t = draw_model(rng, mk, a, appeal=ap, line_pv=line_pv, **kw) if False else t
        t.appeal = ap
        t.best_pvr = a.pvr_today * math.exp(ap + gbest)
        t.viable = t.best_pvr >= line_pv and t.best_tap >= 0.30
        if t.viable == viable or (not viable and t.best_pvr < line_pv):
            t.viable = t.best_pvr >= line_pv and t.best_tap >= 0.30
            if t.viable == viable:
                return t
    t.meta["unmatched"] = True
    return t
