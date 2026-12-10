"""Day-by-day simulation of one model (ModelSim) and of the business growing to many models (Portfolio).

The policy sees only what the machine sees (views, reach, US share and profile visits when the phone sends readings, link taps,
subs, money). The world's truths stay in world.ModelTruth. Decisions go through policy.py (real functions where pure).
"""
from __future__ import annotations

import math

import numpy as np

import policy as P
import world as W

MONTH = 30


class Cfg:
    """Policy settings the experiments vary. Defaults = the machine's rules as filed."""

    def __init__(self, **kw):
        self.kpi = P.kpi_cfg(**{k: kw.pop(k) for k in ("clear_miss_share", "min_views", "hold_visits") if k in kw})
        self.n_drop = kw.pop("n_drop", P.N_DROP)              # real diagnose(): looks failed before 'drop' (default 3)
        self.max_tries = kw.pop("max_tries", P.MAX_PERSONA_TRIES)   # R-PERSONA-ONE: max 3 tries after the current look
        self.subs_rule = kw.pop("subs_rule", "any")        # "any" = real R-KPI-GUIDE subs_in; "rate" = proposed alternative
        self.cell_need = kw.pop("cell_need", P.CELL_NEED)
        self.decay = kw.pop("decay", 0.5)                   # share of the measured cluster decay applied (ASSUMPTION on top of MEASURED)
        self.goal_month = kw.pop("goal_month", 5000.0)      # her money goal (M2 goal_month_usd 5000) for "at target"
        self.rules = kw.pop("rules", "filed")               # ap1129 TR: which rule words the real code reads (policy.DRAFTS)
        if self.rules.startswith("tr"):
            self.kpi = P.kpi_cfg_tr(**{k: self.kpi.get(k) for k in ("clear_miss_share", "min_views", "hold_visits")
                                       if self.kpi.get(k) != P.kpi_cfg().get(k)})
        assert not kw, kw


class ModelSim:
    def __init__(self, rng, mk, a: W.Assume, truth: W.ModelTruth, cfg: Cfg, n_acc=2, t0=0, name="M", start_clusters=None,
                 horizon=None):
        self.rng, self.mk, self.a, self.tr, self.cfg, self.name = rng, mk, a, truth, cfg, name
        self.t0 = t0
        self.acc_u = list(np.clip(rng.beta(a.us_mean * 30, (1 - a.us_mean) * 30, size=n_acc), 0.01, 0.95))
        self.acc_ready = [t0] * n_acc
        self.acc_usmiss = [0] * n_acc
        self.acc_target = n_acc
        self.pipeline = []                                   # [(ready_day, passes)] accounts being made
        nC = len(mk["clusters"])
        self.uses = np.array([c["n_bank"] * 4.0 for c in mk["clusters"]])
        self.weekly_uses = np.array([c["weekly_supply"] * 4.0 for c in mk["clusters"]])
        sl = []
        for c in mk["clusters"]:
            s = c["slope"] if c["slope"] is not None else float(rng.choice(mk["slopes"])) if len(mk["slopes"]) else 0.0
            sl.append(np.clip(s, -1.0, 0.0))                    # a format can only age (fade); a rising trend is not extrapolated
        self.slope = np.array(sl) * cfg.decay
        self.rank = sorted(range(nC), key=lambda i: -mk["clusters"][i]["rank"])
        self.prod = list(start_clusters or [])               # confirmed production clusters
        self.cl_tried = set(self.prod)
        self.stage_a = None
        # looks: ranked from winning creators (the real look signal), current look first
        self.look_order = [0] + sorted(range(1, len(truth.looks)), key=lambda i: -truth.looks[i]["z"])
        self.look = 0
        self.looks_tried = [0]
        self.version = 1
        self.vreels = {}                                     # (cluster, version) -> list of reel dicts for diag_grid
        self.try_acc = self._zero()
        self.part = 0
        self.part_ver = [0] * 6
        self.prof_live = t0
        self.phase = "clusters" if len(self.prod) < 2 else "persona"
        self.events = []
        self.cards = 0
        self.hair_cards = 0
        self.dead = False
        self.fit_day = None
        self.drop_day = None
        self.verdict_day = None
        self.owner_wait = None
        self.baseline = None
        self.base_hist = []
        self.pay_log = {}
        self.reels_step = 0
        self._phone = a.phone_on
        self.daily = {"reels": 0, "views": 0.0, "pv": 0.0, "taps": 0.0, "subs": 0.0, "credits": 0.0, "lost_no_source": 0}
        self.totals = dict(self.daily)
        self.net_by_day = {}
        self.no_rule_hold = False
        self.horizon = horizon
        # copy calibration: our median views over the measured cluster mix (C2 + C5 sources) = the base views (MEASURED median);
        # our total spread = the MEASURED spread of our Reels (copy share of the source's pull + cluster fit + residual)
        cal = mk.get("_calib")
        med_lx = float(np.median(cal)) if cal is not None and len(cal) else 0.0
        self.log_base = math.log(a.base_views) - a.copy_beta * med_lx
        self.resid = math.sqrt(max(mk["lsd_own"] ** 2 - (a.copy_beta * mk["lsd_x"]) ** 2 - a.fit_sd ** 2, 0.05))

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _zero():
        return {"views": 0.0, "reach": 0.0, "pv_known": 0.0, "reach_known": 0.0, "taps": 0.0, "taps_known": 0.0, "pv_all": 0.0,
                "subs": 0.0, "us_num": 0.0, "us_den": 0.0, "reels": 0, "start": None}

    def pvr_true(self):
        return self.a.pvr_today * math.exp(self.tr.appeal + self.tr.looks[self.look]["g"])

    def tap_true(self):
        return min(0.95, self.a.tap_today * math.exp(sum(self.tr.parts[p, v] for p, v in enumerate(self.part_ver))))

    def accounts_live(self, t):
        return [i for i, r in enumerate(self.acc_ready) if r is not None and r <= t]

    def money_month(self, t):
        m0 = (t // MONTH) * MONTH
        return sum(self.net_by_day.get(d, 0.0) for d in range(m0, t + 1))

    def at_target(self, t):
        m0 = (t // MONTH) * MONTH
        return self.money_month(t) >= self.cfg.goal_month * (t - m0 + 1) / MONTH

    def card(self, t, kind):
        self.cards += 1
        self.events.append((t, "card", kind))
        return t + max(0.0, self.a.owner_delay)

    def make_accounts(self, t, n):
        """R-ACCOUNT-DEMAND (re-stated): make = need / pass rate, ready after the lead + Qualification; each passes at the measured rate."""
        q = self.a.qual_pass
        make = int(math.ceil(n / max(q, 1e-3)))
        for _ in range(make):
            self.pipeline.append((t + self.a.acc_lead_days + 5, self.rng.random() < q))
        return make

    # ---------------------------------------------------------------- one day
    def step(self, t, dt=1, yield_mult=1.0, phone=None):
        """Advance dt days (1 = PMF experiments; 7 = the growth experiments, a week of Reels drawn at once)."""
        if self.dead:
            return
        a, rng = self.a, self.rng
        self._phone = a.phone_on if phone is None else phone
        if dt >= 7 or t % 7 == 0:
            self.uses += self.weekly_uses * (dt / 7.0 if dt >= 7 else 1.0)
        # accounts: bans, the account pipeline
        for i in self.accounts_live(t):
            if rng.random() < a.ban_month * dt / MONTH:
                self.acc_ready[i] = None
                self.events.append((t, "ban", i))
        done = [p for p in self.pipeline if p[0] <= t]
        self.pipeline = [p for p in self.pipeline if p[0] > t]
        for _r, ok in done:
            if ok and len([r for r in self.acc_ready if r is not None]) < self.acc_target:
                self.acc_ready.append(t)
                self.acc_u.append(float(np.clip(rng.beta(a.us_mean * 30, (1 - a.us_mean) * 30), 0.01, 0.95)))
                self.acc_usmiss.append(0)
        alive = len([r for r in self.acc_ready if r is not None])
        if alive < self.acc_target and not self.pipeline:
            self.make_accounts(t, self.acc_target - alive)
        live = self.accounts_live(t)
        if self.owner_wait is not None:
            if t >= self.owner_wait[0]:
                kind = self.owner_wait[1]
                self.owner_wait = None
                if kind == "face_body":
                    self.dead, self.drop_day = True, t
                    return
            # posting goes on while a card waits
        if not live:
            self._money(t, 0.0, dt)
            return
        # ---------------- Reels today
        rate = a.pace * a.factory_yield * yield_mult
        n_acc = len(live)
        n = int(rng.poisson(rate * n_acc * dt))
        n_sa = 0
        if self.stage_a is not None and self.stage_a["posted"] < P.STAGEA_REELS:
            n_sa = min(n, P.STAGEA_REELS - self.stage_a["posted"])
        n_prod = n - n_sa if self.prod else 0
        cls = []
        if n_sa:
            cls += [self.stage_a["cluster"]] * n_sa
        if n_prod:
            cls += list(np.asarray(self.prod)[self.rng.integers(0, len(self.prod), size=n_prod)])
        subs_today = self._post_day(t, cls, n_sa, live) if cls else 0.0
        self._money(t, subs_today, dt)
        self.reels_step = len(cls)
        # ---------------- reads
        self._stage_a_tick(t, live)
        if (dt >= 7 or t % 7 == 0) and t > self.t0:
            if self.phase == "persona":
                self._persona_read(t)
            elif self.phase == "profile":
                self._profile_read(t)

    def _money(self, t, subs, dt=1):
        """Sales fixed at the targets on record: each new sub pays $20 now; a retained share pays again every 30 days."""
        a = self.a
        due = sum(self.pay_log.get(d, 0.0) for d in range(t - MONTH - dt + 1, t - MONTH + 1))
        payers = subs + a.retention * due
        self.pay_log[t] = payers
        self.net_by_day[t] = a.usd_per_sub_month * payers

    def _post_day(self, t, cls, n_sa, live):
        """All of today's Reels in one draw. cls = cluster per Reel (the first n_sa are the open Stage A's)."""
        a, rng, mk = self.a, self.rng, self.mk
        cls = np.asarray(cls, dtype=np.int64)
        ok = np.ones(len(cls), bool)
        for c in np.unique(cls):                              # source supply: each source used at most 4 times (R-PROD)
            idx = np.nonzero(cls == c)[0]
            have = int(self.uses[c])
            if have < len(idx):
                ok[idx[have:]] = False
                if c in self.prod:
                    self.prod.remove(int(c))
                    self.events.append((t, "cluster_dry", int(c)))
                    if len(self.prod) < 2 and self.phase == "persona":
                        self.phase = "clusters"
            self.uses[c] -= min(have, len(idx))
        self.totals["lost_no_source"] += int((~ok).sum())
        stage = np.zeros(len(cls), bool)
        stage[:n_sa] = True
        cls, stage = cls[ok], stage[ok]
        k = len(cls)
        if k == 0:
            return 0.0
        off, nb = mk["_off"], mk["_n"]
        lx = mk["_bank"][off[cls] + (rng.random(k) * nb[cls]).astype(np.int64)]
        age_m = t / MONTH
        grow = math.log1p(a.views_growth_month) * min(age_m, 12)
        lv = self.log_base + a.copy_beta * lx + self.tr.fit[cls] + rng.normal(0, self.resid, size=k) + np.maximum(self.slope[cls] * age_m, -1.0) + grow   # fade floored at 37%: the machine opens fresh clusters (R-NEXT-CLUSTER, re-stated)
        views = np.exp(lv)
        reach = np.maximum(1, np.round(views * a.reach_per_view)).astype(np.int64)
        accs = np.asarray(live)[rng.integers(0, len(live), size=k)]
        u = np.asarray(self.acc_u)[accs]
        us_n = rng.binomial(reach, u)
        pv = rng.binomial(reach, min(self.pvr_true(), 0.5))
        taps = rng.binomial(pv, self.tap_true())
        subs = rng.binomial(taps, a.subs_per_tap)
        known = rng.random(k) < self._phone
        T = self.totals
        T["reels"] += k
        T["views"] += float(views.sum())
        T["pv"] += float(pv.sum())
        T["taps"] += float(taps.sum())
        T["subs"] += float(subs.sum())
        T["credits"] += k * a.credits_per_reel
        self.base_hist = (self.base_hist + views[:10].tolist())[-30:]
        if stage.any():
            sa = self.stage_a
            sa["views"].extend(views[stage].tolist())
            sa["us_n"] += float((us_n * known)[stage].sum())
            sa["us_d"] += float((reach * known)[stage].sum())
            sa["accs"].update(int(x) for x in accs[stage])
            sa["posted"] += int(stage.sum())
            sa["last"] = t
        pr = ~stage
        if not pr.any():
            return float(subs.sum())
        if self.phase == "persona":
            for j in np.nonzero(pr)[0]:
                lst = self.vreels.setdefault((int(cls[j]), self.version), [])
                if len(lst) < 200:
                    kn = bool(known[j])
                    lst.append({"cluster": f"K{int(cls[j])}", "version": self.version,
                                "us_pct": (100.0 * us_n[j] / reach[j]) if kn else None, "reach": int(reach[j]) if kn else None,
                                "profile_visits": int(pv[j]) if kn else None, "_day": t})
        ta = self.try_acc
        live_from = self.prof_live if self.phase == "profile" else self.t0
        if t >= live_from:
            kn = known & pr
            ta["views"] += float(views[pr].sum())
            ta["reach"] += float(reach[pr].sum())
            ta["pv_all"] += float(pv[pr].sum())
            ta["pv_known"] += float(pv[kn].sum())
            ta["reach_known"] += float(reach[kn].sum())
            ta["taps"] += float(taps[pr].sum())
            ta["taps_known"] += float(taps[kn].sum())
            ta["subs"] += float(subs[pr].sum())
            ta["us_num"] += float(us_n[kn].sum())
            ta["us_den"] += float(reach[kn].sum())
            ta["reels"] += int(pr.sum())
        return float(subs.sum())

    # ---------------------------------------------------------------- gate 1: clusters (Stage A)
    def _stage_a_tick(self, t, live):
        if self.phase not in ("clusters",) and self.stage_a is None:
            return
        if self.stage_a is None:
            if len(self.prod) >= 2:
                if self.phase == "clusters":
                    self.phase = "persona"
                    self._new_try(t)
                return
            nxt = next((c for c in self.rank if c not in self.cl_tried and self.uses[c] >= P.STAGEA_REELS), None)
            if nxt is None:
                self.no_rule_hold = True
                return
            self.cl_tried.add(nxt)
            self.stage_a = {"cluster": nxt, "posted": 0, "views": [], "us_n": 0.0, "us_d": 0.0, "accs": set(), "last": None,
                            "open": t, "retry": 0}
            return
        sa = self.stage_a
        if sa["posted"] < P.STAGEA_REELS or t < (sa["last"] or t) + P.STAGEA_READ_DAYS:
            return
        us = (100.0 * sa["us_n"] / sa["us_d"]) if sa["us_d"] > 0 else None
        if self.baseline is None:
            self.baseline = float(np.median(self.base_hist)) if self.base_hist else self.a.base_views
        base = float(np.median(self.base_hist)) if len(self.base_hist) >= 6 else self.baseline
        verdict, st = P.stage_a_verdict(sa["views"], base, us)
        c = sa["cluster"]
        if verdict == "pass":
            self.prod.append(c)
            self.events.append((t, "stageA_pass", c))
            self.stage_a = None
        elif verdict == "fail":
            self.events.append((t, "stageA_fail", c))
            self.stage_a = None                               # R-STAGEA-SWAP: swap the cluster, no repair
        elif st == "unknown":
            self.events.append((t, "stageA_noresult", c))     # R-NORESULT: no numbers -> NO RESULT, next cluster
            self.stage_a = None
        else:                                                 # US too low: fix the cues (or the account) and run it again
            for i in sa["accs"]:
                self.acc_u[i] = min(0.95, self.acc_u[i] + self.a.us_fix_gain)
                self.acc_usmiss[i] += 1
                if self.acc_usmiss[i] >= 2:                   # R3 two US misses -> replace proposal (R-REPLACE-PROPOSAL)
                    self.card(t, "replace_account")
                    self.acc_ready[i] = None
                    self.acc_usmiss[i] = 0
                    self.make_accounts(t + self.a.owner_delay, 1)
            self.stage_a = dict(sa, posted=0, views=[], us_n=0.0, us_d=0.0, accs=set(), last=None, retry=sa["retry"] + 1)

    # ---------------------------------------------------------------- gate 2: persona (look) tries
    def _new_try(self, t):
        self.try_acc = self._zero()
        self.try_acc["start"] = t

    def _subs_in(self, ta, line_pv):
        if ta["subs"] <= 0:
            return False
        if self.cfg.subs_rule == "any":
            return True
        exp_at_target = ta["reach"] * line_pv * P.PROFILE_LINE * self.a.subs_per_tap
        return ta["subs"] >= 0.5 * exp_at_target

    def _kpi_look(self, raw, rate, visits, ta, t):
        """ap1129 TR: the Look step's R-KPI-GUIDE call. filed = exactly the MKT call; tr* = the real kpi_guide with the subs count,
        her reach (phone-read) and the step, so the draft words judge subs as a rate and apply the money floor themselves."""
        if not self.cfg.rules.startswith("tr"):
            return P.kpi(raw, rate, P.PV_LINE, visits, self._subs_in(ta, P.PV_LINE), self.at_target(t), ta["views"], self.cfg.kpi)
        step = "profile" if self.cfg.rules == "tr12_visits" else "look"   # tr12_visits: the funnel's subs for her profile visits
        return P.kpi_tr(raw, rate, P.PV_LINE, visits, ta["subs"], self.at_target(t), ta["views"], self.cfg.kpi,
                        reach=ta["reach_known"] or None, step=step)

    def _persona_read(self, t):
        reels = []
        cut = t - 3
        for (c, v), lst in self.vreels.items():
            if c in self.prod:
                for r in lst:
                    if r["_day"] <= cut:
                        reels.append({k: r[k] for k in ("cluster", "version", "us_pct", "reach", "profile_visits")} | {"read_72h": True})
        # cells only on her main clusters for the current version (diag_live keeps main clusters)
        main = {f"K{c}" for c in self.prod}
        reels = [r for r in reels if r["cluster"] in main]
        versions = sorted({r["version"] for r in reels})
        if not versions or self.version not in versions:
            return
        old_need = P.PR.CELL_NEED
        P.PR.CELL_NEED = self.cfg.cell_need
        try:
            if self.cfg.rules == "filed":
                grid, dg = P.diag(reels, versions, self.cfg.n_drop)
            else:   # ap1129 TR: PR's own rule read pinned to the filed text, or the draft R-PERSONA-ONE (tr123)
                grid, dg = P.diag_tr(reels, versions, self.cfg.n_drop, persona_draft=self.cfg.rules == "tr123")
        finally:
            P.PR.CELL_NEED = old_need
        verdict = dg["verdict"]
        ta = self.try_acc
        rate = (ta["pv_known"] / ta["reach_known"]) if ta["reach_known"] > 0 else None
        if verdict == "fits":
            r = self._kpi_look("pass", rate, ta["pv_known"] or None, ta, t)
            if r["verdict"] == "pass":
                self.events.append((t, "persona_pass", self.look))
                self.persona_by = "money" if self.at_target(t) and (rate or 0) < P.PV_LINE else "pv"
                self.phase = "profile"
                self.pass_look_pvr = self.pvr_true()
                self._new_try(t)
                self.prof_live = t
            return
        if verdict == "cluster":
            for k in dg.get("swap") or []:
                c = int(k[1:])
                if c in self.prod:
                    self.prod.remove(c)
            self.events.append((t, "cluster_swap", dg.get("swap")))
            self.phase = "clusters"
            return
        if verdict in ("look", "drop"):
            us = (100 * ta["us_num"] / ta["us_den"]) if ta["us_den"] else None
            g = P.us_gate(us)
            if not g["judged"]:
                for i in self.accounts_live(t):
                    self.acc_u[i] = min(0.95, self.acc_u[i] + self.a.us_fix_gain)
                return
            visits = ta["pv_known"] if ta["reach_known"] > 0 else None
            r = self._kpi_look("fail", rate, visits, ta, t)
            if r["verdict"] == "pass":
                self.events.append((t, "persona_pass_money", self.look))
                self.persona_by = "money"
                self.phase, self.pass_look_pvr = "profile", self.pvr_true()
                self._new_try(t)
                self.prof_live = t
                return
            if r["verdict"] != "fail":
                return
            if verdict == "drop" or self.version >= 1 + self.cfg.max_tries:
                self.events.append((t, "face_body_verdict", self.version))
                self.verdict_day = t
                self.owner_wait = (self.card(t, "face_body"), "face_body")
                self.phase = "verdict"
                return
            nxt = P.next_look(self.look_order, self.looks_tried, r["miss"])
            if nxt is None:
                self.verdict_day = t
                self.owner_wait = (self.card(t, "face_body"), "face_body")
                self.phase = "verdict"
                return
            if self.rng.random() < 1 / 3:                      # a hair change needs a new reference and Vincent's approval
                self.hair_cards += 1
                self.card(t, "hair")
            self.look = nxt
            self.looks_tried.append(nxt)
            self.version += 1
            self.events.append((t, "persona_try", nxt, r["miss"]))
            self._new_try(t)

    # ---------------------------------------------------------------- gate 3: profile (link taps per visit)
    def _profile_read(self, t):
        ta = self.try_acc
        if t < self.prof_live:
            return
        visits = ta["pv_known"] if ta["reach_known"] > 0 else None
        if visits is None or visits < P.PROFILE_NEED:
            if self.at_target(t) and self.cfg.rules == "filed":   # ap1129 TR: the real code gives no verdict under the sample
                self._fit(t, "money")
            return
        rate = ta["taps_known"] / visits
        raw = "pass" if rate >= P.PROFILE_LINE else "fail"
        us = (100 * ta["us_num"] / ta["us_den"]) if ta["us_den"] else None
        g = P.us_gate(us)
        if not g["judged"]:
            for i in self.accounts_live(t):
                self.acc_u[i] = min(0.95, self.acc_u[i] + self.a.us_fix_gain)
            return
        if self.cfg.rules.startswith("tr"):   # ap1129 TR: the real kpi_guide with the subs count on her profile visits
            r = P.kpi_tr(raw, rate, P.PROFILE_LINE, visits, ta["subs"], self.at_target(t), ta["views"], self.cfg.kpi, step="profile")
        else:
            r = P.kpi(raw, rate, P.PROFILE_LINE, visits, ta["subs"] > 0 if self.cfg.subs_rule == "any" else
                      ta["subs"] >= 0.5 * visits * P.PROFILE_LINE * self.a.subs_per_tap, self.at_target(t), ta["views"], self.cfg.kpi)
        if r["verdict"] == "pass":
            self._fit(t, "money" if raw == "fail" else "taps")
            return
        if r["verdict"] != "fail":
            return
        if self.part >= 6:
            self.no_rule_hold = True                           # every part tried: no rule says what comes next
            return
        p = self.part
        self.part_ver[p] = 1                                     # the replacement from winning profiles (its true effect is hidden)
        self.part += 1
        self.events.append((t, "profile_try", P.PROFILE_ORDER[p] if p < len(P.PROFILE_ORDER) else p))
        self._new_try(t)
        self.prof_live = t + (self.a.grid_days if p == 0 else 1)

    def _fit(self, t, why):
        self.fit_by = why
        self.fit_day = t
        self.phase = "fit"
        self.events.append((t, "fit", why))
        self.fit_pvr, self.fit_tap = self.pvr_true(), self.tap_true()

    def outcome(self):
        return {"persona_by": getattr(self, "persona_by", None), "fit_by": getattr(self, "fit_by", None), "fit_day": self.fit_day, "drop_day": self.drop_day, "verdict_day": self.verdict_day, "cards": self.cards,
                "phase": self.phase, "looks": self.version, "totals": dict(self.totals), "no_rule_hold": self.no_rule_hold}


def run_pmf(seed, mk, a, cfg, viable=True, horizon_days=182, n_acc=2):
    """Experiment a / b: one fresh model, 2 qualified accounts, from no cluster to a fit or a face-and-body verdict."""
    rng = np.random.default_rng(seed)
    tr = W.draw_model_conditioned(rng, mk, a, viable=viable)
    m = ModelSim(rng, mk, a, tr, cfg, n_acc=n_acc)
    for t in range(horizon_days):
        m.step(t)
        if m.dead or m.phase == "fit":
            break
    o = m.outcome()
    o.update(viable=tr.viable, best_pvr=tr.best_pvr, best_tap=tr.best_tap,
             fit_true_ok=(m.phase == "fit" and getattr(m, "fit_pvr", 0) >= P.PV_LINE and getattr(m, "fit_tap", 0) >= P.PROFILE_LINE))
    return o
