"""Growth: many models from today's state, the machine's own scale logic, weekly steps.

Scale logic (re-stated): each model's accounts follow the goal path (goals_plan.json accounts_producing 2/4/6/8/9/10, then held at 10:
the path ends in April); accounts are made by R-ACCOUNT-DEMAND (need / measured pass rate); a dropped model (face-and-body verdict)
or a month under the money path gives ONE new-model card (R-CAPACITY scale lever), answered after the owner delay and launched after
the launch days. Sales are fixed at the targets on record.
"""
from __future__ import annotations

import numpy as np

import engine as E
import world as W

MONTH = E.MONTH
ACC_PATH = [2, 4, 6, 8, 9, 10]
NET_PATH = [2000, 7000, 15000, 30000, 55000, 92000]   # R-GOAL path; after April the owner's $200K a month
LEVELS = [5000, 20000, 50000, 100000, 200000]
CAPS_TODAY = {   # capacity today, to name the binding constraint
    "factory_reels_day": 3.4,          # MEASURED: 101 finished Reels in 30 days (/root/ap1128/R/funnel.py)
    "review_hours_week": 10.0,         # ASSUMPTION
    "owner_decisions_week": 10.0,      # ASSUMPTION
    "accounts_made_day": 2.0,          # on record: the R-ACCOUNT-DEMAND pace line "Start 2 today"
    "analyst_source_reads_day": 36.0,  # R-SOURCE-RESULTS (pending)
    "spend_usd_month": 200.0,          # R-SPEND month cap
    "phone_readings_day": 0.0,         # MEASURED: no phone readings on record
}
CAP_NAMES = {"factory": "Reel factory (finished Reels a day)", "review": "Review hours", "owner": "Owner decisions",
             "accounts": "New accounts made a day", "analyst": "Analyst source reads", "spend": "Spend cap ($200 a month)",
             "phone": "Phone readings (profile visits, US share)", "traffic": "Profile visits per view (the unknown)"}
APPROVE_SHARE = 24 / 54                 # MEASURED Review: 24 approved of 54 decided


class Portfolio:
    def __init__(self, seed, mk, a, cfg, constrained=False, failures=None, max_models=40, horizon_days=364, review_min=3.0):
        self.rng = np.random.default_rng(seed)
        self.mk, self.a, self.cfg = mk, a, cfg
        self.constrained, self.failures = constrained, failures or {}
        self.max_models, self.H, self.review_min = max_models, horizon_days, review_min
        ids = {c["id"]: i for i, c in enumerate(mk["clusters"])}
        start = [ids[c] for c in ("C2", "C5") if c in ids]
        tr = W.draw_model(self.rng, mk, a, appeal=0.0, current_is_today=True)      # Scarlett: today's look is the measured one
        m1 = E.ModelSim(self.rng, mk, a, tr, cfg, n_acc=2, t0=0, name="M1", start_clusters=start)
        m1.launch = 0
        self.models = [m1]
        self.pending_model = None
        self.scale_cards = 0
        self.scale_cards_month = 0
        self.month_res = []
        self.reached = {}

    def _fail(self, t):
        ym, ph = 1.0, None
        for kind, (d0, d1) in self.failures.items():
            if kind == "review_backlog" and d1 <= t < d1 + 7:
                ym = 2.0                       # the backlog clears: the held week posts on top of this week
            if d0 <= t < d1:
                if kind in ("vision_cap", "credits_out", "review_backlog"):
                    ym = 0.0
                elif kind == "phone_off":
                    ph = 0.0
                elif kind == "ban_wave" and t < d0 + 7:
                    for m in self.models:
                        for i, r in enumerate(m.acc_ready):
                            if r is not None and self.rng.random() < 0.4:
                                m.acc_ready[i] = None
        return ym, ph

    def _want_model(self, t):
        if self.pending_model is None and len([m for m in self.models if not m.dead]) < self.max_models:
            self.scale_cards += 1
            self.scale_cards_month += 1
            self.pending_model = t + self.a.owner_delay + self.a.launch_days

    def run(self):
        a, dt = self.a, 7
        acc = {"reels": 0, "cards": 0, "made": 0, "days": 0, "net": 0.0}
        for t in range(0, self.H, dt):
            mon = t // MONTH
            ym, ph = self._fail(t)
            live_models = [m for m in self.models if not m.dead]
            for m in live_models:
                k = min((t - m.launch) // MONTH, len(ACC_PATH) - 1)
                m.acc_target = ACC_PATH[k]
            if self.constrained:
                want = sum(len(m.accounts_live(t)) for m in live_models) * a.pace * a.factory_yield
                ym *= min(1.0, CAPS_TODAY["factory_reels_day"] * APPROVE_SHARE / max(want, 1e-9))
            c0 = sum(m.cards for m in self.models)
            p0 = sum(len(m.pipeline) for m in self.models)
            for m in live_models:
                m.step(t, dt=dt, yield_mult=ym, phone=ph)
                acc["reels"] += m.reels_step
            acc["cards"] += sum(m.cards for m in self.models) - c0
            acc["days"] += dt
            acc["net"] += sum(m.net_by_day.get(t, 0.0) for m in self.models)
            acc["made"] += max(0, sum(len(m.pipeline) for m in self.models) - p0)
            for m in self.models:
                if m.dead and not getattr(m, "_replaced", False):
                    m._replaced = True
                    self._want_model(t)
            if self.pending_model is not None and t >= self.pending_model:
                self.pending_model = None
                tr = W.draw_model(self.rng, self.mk, a)
                nm = E.ModelSim(self.rng, self.mk, a, tr, self.cfg, n_acc=2, t0=t, name=f"M{len(self.models) + 1}")
                nm.launch = t
                self.models.append(nm)
            if (t + dt) // MONTH != mon:
                net = acc["net"] * MONTH / acc["days"]          # NET per 30 days (weekly steps: 4 or 5 a month)
                need = NET_PATH[mon] if mon < len(NET_PATH) else 200000
                if net < need and mon >= 1:
                    self._want_model(t)        # the path needs more than her accounts carry: the scale lever's 'another model'
                live = [m for m in self.models if not m.dead]
                n_acc = sum(len([r for r in m.acc_ready if r is not None]) for m in live)
                rpd = acc["reels"] / acc["days"]
                fin = rpd / APPROVE_SHARE
                res = {"month": mon + 1, "net": net, "models": len(live), "models_fit": len([m for m in live if m.phase == "fit"]),
                       "models_dropped": len([m for m in self.models if m.dead]), "accounts": n_acc, "reels_day": rpd,
                       "finished_day": fin, "sources_week": rpd * 7 / 4, "credits_month": rpd * MONTH * a.credits_per_reel,
                       "usd_month": rpd * MONTH * a.credits_per_reel * a.usd_per_credit,
                       "review_h_week_all": fin * 7 * self.review_min / 60, "review_h_week_1in5": fin * 7 * self.review_min / 60 / 5,
                       "phone_readings_day": rpd + n_acc,
                       "owner_decisions_week": (acc["cards"] + self.scale_cards_month) / (acc["days"] / 7),
                       "accounts_made_day": acc["made"] / acc["days"],
                       "views_month": None,
                       "lost_no_source": sum(m.totals["lost_no_source"] for m in self.models)}
                self.scale_cards_month = 0
                self.month_res.append(res)
                for L in LEVELS:
                    if net >= L and L not in self.reached:
                        self.reached[L] = res
                acc = {"reels": 0, "cards": 0, "made": 0, "days": 0, "net": 0.0}
        return self


def ratios(res, review="all", caps=CAPS_TODAY):
    """Need / capacity today for each resource at one month."""
    return {"factory": res["finished_day"] / caps["factory_reels_day"],
            "review": (res["review_h_week_all"] if review == "all" else res["review_h_week_1in5"]) / caps["review_hours_week"],
            "owner": res["owner_decisions_week"] / caps["owner_decisions_week"],
            "accounts": res["accounts_made_day"] / caps["accounts_made_day"],
            "analyst": (res["sources_week"] / 7) / caps["analyst_source_reads_day"],
            "spend": res["usd_month"] / caps["spend_usd_month"],
            "phone": (99.0 if res["phone_readings_day"] > 0 else 0.0) if caps["phone_readings_day"] == 0 else res["phone_readings_day"] / caps["phone_readings_day"]}
