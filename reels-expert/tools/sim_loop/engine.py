"""sim_loop.engine: one Monte Carlo run of the whole loop, daily steps (Dec 2 2026 = day 0).

Chain per day, in this order (each step names the rule or code it follows):
  1 accounts      new IG accounts (R-ACCOUNT-DEMAND: need / pass rate, Elle's weekly capacity), setup, qualification (R-QUAL,
                  measured pass rate), loss of live accounts. simfix2-1202 SIM-8: a model with a bank (Scarlett) qualifies each
                  account with BOTH copies of bank Reels (R-QUAL-BANK / R-QUAL-FLOW: zero credits, no Higgsfield job, no Review;
                  the post gate and posting apply; the Producer attaches them); a model with an empty bank renders 6 masters ONCE
                  (R-QUAL-EMPTY-BANK, paid, through Review), then copies. Switch qual_renders_all = the modelling before (every
                  account's 6 Reels rendered), kept only to compare with SIM_REPORT section 8
  2 Stage A open  one Stage A per account at a time (slot plan off), next vertical from the REAL R-STAGEA-ORDER (usable_order),
                  only while the model has under 3 proven verticals (R-NEXT-CLUSTER)
  3 making        Producer-sent jobs first (Stage A, repairs, qualification, remakes: GUESS pickup a day), then the job starter's
                  production jobs under its REAL caps (fast path, tested equal to job_starter.plan): 150 credits a day, 4,000 a
                  month, 2 running, R-POST-CAP 4 Reels posted or queued per account per NY day + a ceiling of 10 Production jobs
                  (SIM-3); the Higgsfield credit balance. simupdate-1202: a Stage A / repair hand-out to the Producer is asked
                  once against the REAL test credit room (job_starter.credit_room kind "test", next_test.test_credit_room, SIM-4b:
                  Production keeps production_credit_share of the day cap while a proven vertical has open slots). simfix2-1202
                  SIM-7: the hand-out carries the room: the Producer makes at most that many of the test's missing Reels, the rest
                  wait for the next day's room (autoloop MAKE_REELS max_reels, job_preflight.label); switch handout_unsized = the
                  code before (the whole batch). Empty-bank masters and remakes ask no credit room (reads as: autoloop gates the
                  Stage A family only)
  4 review        Elle (approve / reject / send back -> one remake, R-RENDER-CAP), then the post gate (US fit 70+, BLOCK)
  5 posting       R-POST-CAP 4 per account per NY day; a Stage A posts 2 a day (R-AUTOPOST); Zernio down = nothing posts, nothing
                  is lost from the queue (R-ZERNIO-PAY), but the day's slots are lost
  6 reads         views (account x vertical x noise), reach/view and skip from the measured regressions, US share (phone)
  7 verdicts      REAL iterative_ofm.evaluate at 48 h after the last Reel; attention fail = swap (stub of R-STAGEA-SWAP text);
                  US miss = REAL fix_size.decide; pop retry = REAL stagea_retry.winners; short of Reels = REAL test_close clock
  8 money         taps per view -> subscribers per tap -> money per subscriber (bootstrap of the 9 real fans' shape), spread
                  over `spend_days`
Faults are flags on days (see FAULTS). Nothing here reads or writes live state.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import params as PR
from . import policy as POL

DAYS = 182
FANS = np.array(PR.FANS_NET, dtype=float)
FAN_SHAPE = FANS / FANS.mean()          # the 9 real fans' spend shape (4 of 9 over $200), scaled to the run's money per sub

FAULTS = ("zernio", "phone", "gemini", "hf_out", "producer", "review_lag", "job_time_x2", "decay")


@dataclass
class Acct:
    id: str
    model: str
    state: str                 # setup | qualifying | live | dead
    t_next: float              # day of its next state change
    mu: float = 0.0            # ln views baseline
    us_mu: float = 0.0
    base_views: float = 0.0    # frozen baseline medians (its qualification Reels)
    base_reach: float = 0.0
    qual_need: int = 0
    qual_read: float | None = None
    test: object = None        # running Stage A test
    born: float = 0.0


@dataclass
class Vert:
    id: str
    attn: float                # ln views effect
    us: float                  # ln US-share effect
    usable: float
    growth: float              # new usable a week
    used: float = 0.0          # source uses spent (4 per source, R-PROD)
    born: float = 0.0


@dataclass
class Test:
    id: int
    model: str
    acct: Acct
    vert: str
    kind: str                  # stage_a | usr_repair
    start: float
    need: int = 6
    made: int = 0              # Reels approved for it (in the posting queue or posted)
    rows: list = field(default_factory=list)
    last_post: float | None = None
    repairs_used: int = 0
    fix_mult: float = 1.0
    status: str = "open"       # open | reading | done
    outcome: str | None = None
    due_short: float = 0.0
    wait_since: float | None = None


@dataclass
class Model:
    name: str
    start: float
    target: int
    passed: set = field(default_factory=set)
    production: list = field(default_factory=list)
    failed: set = field(default_factory=set)
    pop_retry: set = field(default_factory=set)
    pop_used: set = field(default_factory=set)
    no_result: dict = field(default_factory=dict)
    bank: bool = False         # simfix2-1202 SIM-8: a qualification bank (R-QUAL-BANK); False = empty bank (R-QUAL-EMPTY-BANK)
    masters: int = 0           # approved qualification masters of an empty-bank model


def _clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class Run:
    def __init__(self, scen: dict, seed: int, real_starter: bool = False):
        self.s = scen
        self.rng = np.random.default_rng(seed)
        self.p = PR.with_overrides(scen.get("over"))
        gone = [k for k in ("prod_floor", "posts_cap") if k in scen]
        if gone:   # simupdate-1202: stubs of designs the real code now has (SIM-3, SIM-4); a silent no-op would mislead a scenario
            raise KeyError(f"scenario switch {gone[0]} was a stub: the real job_starter rules replace it (caps prod_share / job_ceiling)")
        self.caps = {**PR.CAPS, "prod_share": POL.prod_share({}), "job_ceiling": POL.job_ceiling({}), **(scen.get("caps") or {})}
        self.real_starter = real_starter
        self.days = int(scen.get("days", DAYS))
        self.faults = {}
        for f in scen.get("faults") or []:
            for d in range(int(f["start"]), int(f["start"] + f["days"])):
                self.faults.setdefault(d, {})[f["kind"]] = f.get("x", True)
        self.decay_from = next((f["start"] for f in scen.get("faults") or [] if f["kind"] == "decay"), None)
        r = self.rng
        p = self.p
        self.acct_n = 0
        self.test_n = 0
        self.models = {}
        self.accts: list[Acct] = []
        self.verts: dict[str, Vert] = {}
        for vid, v in PR.START["verticals"].items():
            self.verts[vid] = Vert(vid, r.normal(0, p["vert_attn_sd"]), r.normal(0, p["us_vert_sd"]), v["usable"], v["growth"])
        for i, m in enumerate(scen["models"]):
            mo = Model(m["name"], m.get("start", 0), m.get("target", p["account_target"]), bank=bool(m.get("bank", m.get("scarlett"))))
            if m.get("scarlett"):
                mo.passed = set(PR.START["scarlett_passed"])
                mo.production = list(PR.START["scarlett_production"])
                mo.failed = set(PR.START["scarlett_failed"])
                for _ in range(PR.START["scarlett_live_ig"]):
                    self._new_acct(mo.name, "live", 0, born=-60)
            self.models[mo.name] = mo
        self.queue_review: list = []      # (day_ready, acct, purpose, test, remake)
        self.copies: list = []            # simfix2-1202 SIM-8: (day_ready, acct) BOTH copies of bank Reels on their way to a Test
        self.inv: dict = {}               # acct.id -> {"qual": n, "prod": n, test.id: n}
        self.running_until: list = []     # end days of running production jobs (for max_running)
        self.balance = float(self.caps["credit_stock"])
        self.month_credits = 0.0
        self.month_est = 0.0
        self.month_tests = 0.0
        self.rev = {name: np.zeros(self.days + 400) for name in self.models}
        n = self.days
        z = lambda: np.zeros(n)
        self.k = {k: z() for k in ("slots", "demand_jobs", "jobs_started", "jobs_done", "approved", "posted", "views", "taps",
                                    "subs", "credits", "starter_refused_credit", "starter_refused_month", "starter_refused_running",
                                    "no_balance", "live_accts", "stage_a_open", "stage_a_waiting_reach", "bank_empty",
                                    "producer_skipped", "review_backlog", "qual_started", "voided_reels",
                                    "reach_close_fail", "reach_close_attn_ok",
                                    "starter_refused_post_cap", "test_room_held", "test_jobs_over_room",
                                    "test_reels_wait_room", "qual_copies",
                                    "jobs_prod", "jobs_stage_a", "jobs_qual", "jobs_remake",
                                    "credits_prod", "credits_stage_a", "credits_qual", "credits_remake")}
        self.events = []
        self.first_5k = {}
        self._order_sig, self._order = None, []
        self._carry: dict = {}
        self._carry_rows: dict = {}   # simfix-1202 carry_posted: (account, vertical) -> posted rows of a short-of-Reels close

    # ------------------------------------------------------------------ helpers
    def _new_acct(self, model: str, state: str, day: float, born: float | None = None) -> Acct:
        p, r = self.p, self.rng
        self.acct_n += 1
        mu = r.normal(p["acct_ln_mu"], p["acct_ln_sd"])
        a = Acct(f"{model}-ig{self.acct_n}", model, state, day, mu=mu, us_mu=r.normal(p["us_ln_mu"], 0.15),
                 born=day if born is None else born)
        a.base_views = math.exp(mu)
        a.base_reach = a.base_views * _clip(0.9147 - 0.0326 * mu, 0.4, 0.95)
        if state == "setup":
            a.t_next = day + max(3.0, r.normal(p["setup_days"], p["setup_days"] * 0.25))
        self.accts.append(a)
        return a

    def fault(self, d: int, kind: str):
        return (self.faults.get(d) or {}).get(kind)

    def _views(self, a: Acct, vert: str | None, d: int, test: Test | None) -> dict:
        p, r = self.p, self.rng
        v = self.verts.get(vert)
        eff = v.attn if v else 0.0
        if self.decay_from is not None and v is not None and d >= self.decay_from and vert in self.models[a.model].production:
            eff += math.log(0.7) * (d - self.decay_from) / 30.0
        lv = r.normal(a.mu + eff, p["reel_ln_sd"])
        views = math.exp(lv)
        rpv = _clip(0.9147 - 0.0326 * lv + r.normal(0, 0.071), 0.3, 1.0)   # MEASURED regression, n=41 (corr -0.48)
        skip = _clip(103.18 - 9.514 * lv + r.normal(0, 11.9), 3, 97)
        us = math.exp(r.normal(a.us_mu + (v.us if v else 0.0), p["us_reel_sd"])) * (test.fix_mult if test else 1.0)
        return {"views": views, "reach": views * rpv, "skip": skip, "us": _clip(us, 0.5, 95.0), "day": d}

    def _money(self, model: str, d: int, views: float):
        p, r = self.p, self.rng
        taps = r.poisson(views * p["taps_per_view"])
        if taps <= 0:
            return 0, 0
        subs = r.binomial(taps, _clip(p["subs_per_tap"], 0, 1))
        if subs:
            vals = r.choice(FAN_SHAPE, size=subs) * p["usd_per_sub"]
            span = int(max(1, p["spend_days"]))
            arr = self.rev[model]
            for v in vals:
                arr[d + 1:d + 1 + span] += v / span
        return taps, subs

    # ------------------------------------------------------------------ 1 accounts
    def step_accounts(self, d: int):
        p, r = self.p, self.rng
        for a in self.accts:
            if a.state == "setup" and d >= a.t_next:
                a.state, a.qual_need = "qualifying", 6
                self.k["qual_started"][d] += 1
            elif a.state == "qualifying" and a.qual_need <= 0 and d >= a.t_next:
                if self.fault(d, "phone"):
                    continue                                     # US share unread: the verdict waits for the phone
                if r.random() < p["p_qualify"]:
                    a.state = "live"
                    self.events.append((d, a.model, "qualified", a.id))
                else:
                    a.state = "dead"
                    self.events.append((d, a.model, "replaced", a.id))
            elif a.state == "live" and r.random() < p["acct_death_month"] / 30.0:
                a.state = "dead"
                if a.test:
                    a.test.status, a.test.outcome = "done", "ACCOUNT_LOST"
                    a.test = None
        if d % 7 == 0:                                            # R-ACCOUNT-DEMAND, Elle's capacity a week
            cap = int(r.poisson(p["accounts_per_week"]))
            make = {}
            for mo in self.models.values():
                if d < mo.start:
                    continue
                mine = [a for a in self.accts if a.model == mo.name]
                live = sum(1 for a in mine if a.state == "live")
                way = sum(1 for a in mine if a.state in ("setup", "qualifying"))
                need = max(0, int(mo.target) - live)
                make[mo.name] = max(0, math.ceil(need / max(p["p_qualify"], 0.05)) - way)
            while cap > 0 and any(v > 0 for v in make.values()):   # stub: Elle's hours shared in turn (no rule splits them)
                for name in list(make):
                    if cap > 0 and make[name] > 0:
                        self._new_acct(name, "setup", d)
                        make[name] -= 1
                        cap -= 1

    # ------------------------------------------------------------------ 2 Stage A open
    def step_stage_a_open(self, d: int):
        for mo in self.models.values():
            if d < mo.start:
                continue
            fortresses = len(mo.passed)
            live = [a for a in self.accts if a.model == mo.name and a.state == "live"]
            for a in live:
                if a.test is not None or fortresses >= 3:
                    continue
                running = {x.test.vert for x in live if x.test is not None}
                sig = (d, mo.name, frozenset(running), frozenset(mo.failed), frozenset(mo.passed), len(self.verts),
                       frozenset(mo.pop_retry - mo.pop_used))
                if self._order_sig != sig:
                    self._order_sig = sig
                    self._order = POL.stage_a_order(mo.name, {k: {"usable": v.usable} for k, v in self.verts.items()},
                                                    mo.failed, mo.passed | set(mo.production), running, mo.pop_retry - mo.pop_used)
                order = self._order
                if not order:
                    self.k["bank_empty"][d] += 1
                    continue
                vid = order[0]
                if vid in mo.pop_retry:
                    mo.pop_used.add(vid)
                self.test_n += 1
                t = Test(self.test_n, mo.name, a, vid, "stage_a", d)
                t.due_short = self._due_short(d)
                carry = self._carry.pop((a.id, vid), 0) if self.s.get("carry_voided") else 0
                if carry:
                    self.inv.setdefault(a.id, {})[t.id] = carry
                    t.made = carry
                rows = self._carry_rows.pop((a.id, vid), []) if self.s.get("carry_posted") else []
                if rows:                                            # simfix-1202 "never lost": its posted Reels (each read at its own
                    t.rows = list(rows)[:t.need]                    # 48 h) count for the next test on the same vertical
                    t.made += len(t.rows)
                    t.last_post = max(x["day"] for x in t.rows)
                    if len(t.rows) >= t.need:
                        t.status = "reading"
                a.test = t
                self.events.append((d, mo.name, "stage_a_open", vid))

    def _due_short(self, d: int) -> float:
        """The R-NORESULT "short of Reels" day of a test opened on day d. clock_fix (simfix-1202 SIM-1, real test_close.written_due):
        start + the limit (short_days, default 10); clock_from_6th: no clock until the 6th approved Reel; else the old written clock."""
        if self.s.get("clock_fix"):
            return POL.short_due_day(d, self.s.get("short_days"))
        if self.s.get("clock_from_6th"):
            return float("inf")
        return POL.written_due_day(d) + float(self.s.get("clock_extra_days", 0))

    # ------------------------------------------------------------------ 3 making
    def _job(self, d: int, a: Acct, purpose, test: Test | None, remake: bool = False) -> float:
        p, r = self.p, self.rng
        jm = math.exp(r.normal(p["job_ln_mu"], p["job_ln_sd"])) * (2.0 if self.fault(d, "job_time_x2") else 1.0)
        if r.random() < p["p_job_complete"] and not self.fault(d, "gemini"):
            c = math.exp(r.normal(p["credit_ln_mu"], p["credit_ln_sd"]))
            lag = p["review_lag_days"] + (2 if self.fault(d, "review_lag") else 0)
            self.queue_review.append((d + lag, a, purpose, test, remake))
            self.k["jobs_done"][d] += 1
        else:
            c = math.exp(r.normal(3.335, 0.5657)) if r.random() < p["p_fail_spends"] else 0.0
        self.balance -= c
        self.month_credits += c
        self.k["credits"][d] += c
        self.k["jobs_started"][d] += 1
        kind = "remake" if remake else ("qual" if purpose in ("qual", "qual_master") else "prod" if purpose == "prod" else "stage_a")
        self.k[f"jobs_{kind}"][d] += 1
        self.k[f"credits_{kind}"][d] += c
        if kind != "prod":
            self.month_tests += c
        return jm

    def _queued_today(self, a: Acct) -> int:
        """SIM-3: Reels this account has posted or queued to post on this NY day (core/post_cap_count: posted + planned), counted when
        the job starter runs: what autopost queues today from the approved Reels waiting (the same split step_posting posts)."""
        cap = int(self.caps["post_cap"])
        inv = self.inv.get(a.id, {})
        if a.state == "qualifying":
            return min(2, inv.get("qual", 0), cap)
        if a.state != "live":
            return 0
        n, t = 0, a.test
        if t is not None and t.status == "open":
            n = max(0, min(self.caps["stage_a_per_day"], inv.get(t.id, 0), t.need - len(t.rows), cap))
        if self.models[a.model].production:
            n += max(0, min(cap - n, inv.get("prod", 0)))
        return n

    def _test_room(self, d: int, est_today: float = 0.0):
        """simupdate-1202 SIM-4/4b (real): job_starter.credit_room(kind="test")["n"] through the fast path tested equal to it. Production
        keeps its share of the day cap while a proven vertical has open slots (any live account of a model with Production verticals
        that has fewer Reels posted or queued today than the post cap: job_starter._production_open). None = no credit limit."""
        cap = self.caps["post_cap"]
        open_ = any(a.state == "live" and self.models[a.model].production and self._queued_today(a) < cap for a in self.accts)
        return POL.test_room_fast(float(self.k["credits"][d]), self.month_credits, est_today, self.month_est,
                                  int(self.k["jobs_started"][d]), 0, int(self.k["jobs_prod"][d]), open_, self.caps)

    def step_qual_copies(self, d: int):
        """simfix2-1202 SIM-8 (R-QUAL-BANK / R-QUAL-FLOW): a qualifying account of a model with a bank gets BOTH copies of bank Reels as
        its own set: zero credits, no Higgsfield job, no Review; the Producer attaches them to its Test (qual_flow config auto_attach
        is off), on its Test qual_copy_lag_days later; the post gate (R-POST-GATE, Analyst read) still applies, a copy that fails it
        is replaced by another the next day. Credits, the balance and Gemini never stop it; a Producer stall does."""
        if self.s.get("qual_renders_all"):
            return                                                 # the modelling before simfix2-1202 (paid renders, step_making)
        p, r = self.p, self.rng
        due = [c for c in self.copies if c[0] <= d]
        self.copies = [c for c in self.copies if c[0] > d]
        for (_, a) in due:
            if a.state == "qualifying" and r.random() < p["p_post_gate"]:
                inv = self.inv.setdefault(a.id, {})
                inv["qual"] = inv.get("qual", 0) + 1
        if self.fault(d, "producer"):
            return
        lag = max(0, int(round(p["qual_copy_lag_days"])))
        for a in self.accts:
            if a.state != "qualifying" or a.qual_need <= 0 or not self.models[a.model].bank:
                continue
            have = self.inv.setdefault(a.id, {}).get("qual", 0) + sum(1 for c in self.copies if c[1] is a)
            for _ in range(max(0, a.qual_need - have)):
                self.copies.append((d + lag, a))
                self.k["qual_copies"][d] += 1

    def _make_masters(self, d: int):
        """simfix2-1202 SIM-8 (R-QUAL-EMPTY-BANK): a model with an empty bank and an account qualifying renders qual_masters Reels ONCE
        through the paid job path and Review (no credit room asked: core/slot_plan's empty-bank part orders them); its approved
        masters become its bank, from which every account gets copies."""
        need = int(self.p["qual_masters"])
        for mo in self.models.values():
            if mo.bank:
                continue
            waiting = [a for a in self.accts if a.model == mo.name and a.state == "qualifying" and a.qual_need > 0]
            if not waiting:
                continue
            pending = sum(1 for q in self.queue_review if q[2] == "qual_master" and q[1].model == mo.name)
            for _ in range(max(0, need - mo.masters - pending)):
                if self.balance <= 0:
                    break
                self._job(d, waiting[0], "qual_master", None)

    def step_making(self, d: int):
        p, r, caps = self.p, self.rng, self.caps
        if d % 30 == 0 and d > 0:
            self.month_credits, self.month_est, self.month_tests = 0.0, 0.0, 0.0
            if caps.get("monthly_topup_to_cap"):
                self.balance = max(self.balance, float(caps["credits_month"]))
        if self.fault(d, "hf_out") or self.fault(d, "producer") or self.balance <= 0:
            if self.balance <= 0:
                self.k["no_balance"][d] += 1
            return                                                 # nothing is claimed / nothing can render
        # Producer-sent work (a bot): an empty-bank model's qualification masters (once, no credit room), Stage A and repair Reels
        # (one hand-out a day sized to the real test credit room, SIM-7), remakes (step_review, no credit room). A bank model's
        # qualification Reels are BOTH copies (step_qual_copies), never a job (SIM-8).
        old_qual = bool(self.s.get("qual_renders_all"))
        if not old_qual:
            self._make_masters(d)
        for a in self.accts:
            inv = self.inv.setdefault(a.id, {})
            if old_qual and a.state == "qualifying" and a.qual_need > 0:
                have = inv.get("qual", 0) + sum(1 for q in self.queue_review if q[1] is a and q[2] == "qual")
                for _ in range(max(0, a.qual_need - have)):
                    if self.balance <= 0:
                        break
                    self._job(d, a, "qual", None)
            t = a.test
            if a.state == "live" and t is not None and t.status == "open":
                pending = t.made + sum(1 for q in self.queue_review if q[3] is t)
                missing = t.need - pending
                if missing > 0:
                    room = self._test_room(d)
                    if room is not None and room <= 0:
                        self.k["test_room_held"][d] += 1            # MAKE_REELS held: "no test credit room today" (R-CREDIT-FLOOR)
                    elif r.random() < p["producer_pickup"]:
                        # simfix2-1202 SIM-7: the hand-out carries the room (max_reels): at most that many, the rest wait a day
                        ask = missing if room is None or self.s.get("handout_unsized") else min(missing, int(room))
                        made = 0
                        for _ in range(ask):
                            if self.balance <= 0:
                                break
                            self._job(d, a, t.id, t)
                            made += 1
                        if room is not None:
                            self.k["test_jobs_over_room"][d] += max(0, made - room)   # 0 since SIM-7 (handout_unsized: the old code)
                            self.k["test_reels_wait_room"][d] += missing - ask
                    else:
                        self.k["producer_skipped"][d] += 1
        # the job starter's production slots (switched on at launch), real caps
        items = {}
        for a in self.accts:
            if a.state != "live" or not self.models[a.model].production or self._supply_left(self.models[a.model]) < 1:
                continue
            prod_slots = caps["post_cap"] - (caps["stage_a_per_day"] if a.test is not None and a.test.status == "open" else 0)
            inv = self.inv.setdefault(a.id, {})
            buffer = inv.get("prod", 0) + sum(1 for q in self.queue_review if q[1] is a and q[2] == "prod")
            want = max(0, 2 * prod_slots - buffer)
            if want:
                items[a.id] = want
        self.k["demand_jobs"][d] += sum(items.values())
        if not items:
            return
        self.running_until = [x for x in self.running_until if x > d]
        mins = math.exp(self.p["job_ln_mu"]) * (2.0 if self.fault(d, "job_time_x2") else 1.0)
        rounds = max(1, int(caps["max_running"] * 1440 / mins / max(1, caps["max_running"])))   # timer runs through the day
        by = {a.id: a for a in self.accts}
        queued = {aid: self._queued_today(by[aid]) for aid in items}   # posted or queued today (fixed within the day: review is later)
        started_total, est_today, prod_today = 0, 0.0, {}
        for _ in range(rounds):
            if not items:
                break
            fn = POL.starter_real if self.real_starter else POL.starter_fast
            other = int(self.k["jobs_started"][d]) - sum(prod_today.values())
            got = fn(items, float(self.k["credits"][d]), self.month_credits, est_today, self.month_est, 0,
                     prod_today, caps, posts_today_by_acct=queued, other_jobs_today=other, unmeasured=0)
            n = sum(got.values())
            if n == 0:
                need = sum(items.values())
                used_d, used_m = POL.JS.credits_used(float(self.k["credits"][d]), self.month_credits, est_today, self.month_est, 0, 0)
                if all(queued.get(aid, 0) >= caps["post_cap"] or prod_today.get(aid, 0) >= caps["job_ceiling"] for aid in items):
                    self.k["starter_refused_post_cap"][d] += need
                elif POL.JS.fits(caps["credits_day"], used_d) <= 0:
                    self.k["starter_refused_credit"][d] += need
                elif POL.JS.fits(caps["credits_month"], used_m) <= 0:
                    self.k["starter_refused_month"][d] += need
                else:
                    self.k["starter_refused_running"][d] += need
                break
            for aid, k in got.items():
                for _ in range(k):
                    if self.balance <= 0:
                        break
                    self._job(d, by[aid], "prod", None)
                    est_today += POL.JS.EST_CREDITS_PER_JOB
                    self.month_est += POL.JS.EST_CREDITS_PER_JOB
                    prod_today[aid] = prod_today.get(aid, 0) + 1
                    started_total += 1
                items[aid] -= k
                if items[aid] <= 0:
                    items.pop(aid)

    # ------------------------------------------------------------------ 4 review
    def step_review(self, d: int):
        p, r = self.p, self.rng
        due = [q for q in self.queue_review if q[0] <= d]
        rest = [q for q in self.queue_review if q[0] > d]
        cap = int(p["review_cap_day"])
        later = due[cap:]
        for (_, a, purpose, test, remake) in due[:cap]:
            u = r.random()
            if remake:
                ok = u < p["p_remake_posts"]
            elif u < p["p_approve"]:
                ok = True
            elif u < p["p_approve"] + p["p_sendback"]:
                if self.balance > 0 and not self.fault(d, "producer"):     # remakes ask no credit room (reads as, Dec 2)
                    self._job(d, a, purpose, test, remake=True)     # R-REMAKE-OK: one render more (R-RENDER-CAP 2)
                continue
            else:
                ok = False                                          # rejected: dropped for good (R-REEL-REVIEW)
            if purpose == "qual_master":                            # SIM-8: an approved master joins her bank (never posted itself)
                mo = self.models[a.model]
                if ok and not mo.bank:
                    mo.masters += 1
                    mo.bank = mo.masters >= int(p["qual_masters"])
                    self.k["approved"][d] += 1
                continue
            if ok and r.random() < p["p_post_gate"]:
                inv = self.inv.setdefault(a.id, {})
                key = purpose
                inv[key] = inv.get(key, 0) + 1
                if test is not None:
                    test.made += 1
                    if self.s.get("clock_from_6th") and test.made >= test.need and test.due_short == float("inf"):
                        test.due_short = POL.written_due_day(d)      # the written clock starts at the 6th approved Reel
                self.k["approved"][d] += 1
        self.queue_review = rest + later
        self.k["review_backlog"][d] = len(self.queue_review)

    # ------------------------------------------------------------------ 5+6 posting and reads, 8 money
    def step_posting(self, d: int):
        p, r, caps = self.p, self.rng, self.caps
        zernio_down = self.fault(d, "zernio")
        for a in self.accts:
            if a.state not in ("live", "qualifying"):
                continue
            self.k["slots"][d] += caps["post_cap"]
            if zernio_down:
                continue
            inv = self.inv.setdefault(a.id, {})
            left = caps["post_cap"]
            if a.state == "qualifying":
                n = min(2, inv.get("qual", 0), left)
                for _ in range(n):
                    inv["qual"] -= 1
                    if r.random() < p["p_publish"]:
                        a.qual_need -= 1
                        self.k["posted"][d] += 1
                if a.qual_need <= 0 and a.qual_read is None:
                    a.qual_read = a.t_next = d + max(2.0, p["qual_days"] - 3)
                continue
            t = a.test
            if t is not None and t.status == "open":
                n = min(caps["stage_a_per_day"], inv.get(t.id, 0), t.need - len(t.rows), left)
                for _ in range(n):
                    inv[t.id] -= 1
                    left -= 1
                    if r.random() < p["p_publish"]:
                        row = self._views(a, t.vert, d, t)
                        t.rows.append(row)
                        t.last_post = d
                        self._count(a.model, d, row["views"])
                    else:
                        t.made -= 1                                 # a failed post: the Test is one Reel short again
                if len(t.rows) >= t.need:
                    t.status = "reading"
            mo = self.models[a.model]
            if mo.production:
                n = min(left, inv.get("prod", 0))
                for _ in range(n):
                    inv["prod"] -= 1
                    vid = self._prod_vertical(mo)
                    if vid is None:
                        break
                    if r.random() < p["p_publish"]:
                        row = self._views(a, vid, d, None)
                        self._count(a.model, d, row["views"])

    def _supply_left(self, mo: Model) -> float:
        return sum(max(0.0, self.verts[v].usable * self.p["source_uses"] - self.verts[v].used) for v in mo.production)

    def _prod_vertical(self, mo: Model):
        """A Production Reel uses one source use of a Production vertical with uses left (R-PROD: 4 uses a source)."""
        best = None
        for vid in mo.production:
            v = self.verts[vid]
            left = v.usable * self.p["source_uses"] - v.used
            if left >= 1 and (best is None or left > best[1]):
                best = (vid, left)
        if best is None:
            return None
        self.verts[best[0]].used += 1
        return best[0]

    def _count(self, model: str, d: int, views: float):
        self.k["posted"][d] += 1
        self.k["views"][d] += views
        taps, subs = self._money(model, d, views)
        self.k["taps"][d] += taps
        self.k["subs"][d] += subs

    # ------------------------------------------------------------------ 7 verdicts
    def step_verdicts(self, d: int):
        p, r = self.p, self.rng
        for a in self.accts:
            t = a.test
            if t is None:
                continue
            mo = self.models[a.model]
            if t.status == "open":
                if self.s.get("clock_fix"):   # simfix-1202 SIM-1: fewer Reels MADE (approved: queued or posted) than the design past
                    short = t.made < t.need and d >= t.due_short   # the limit (real code: posted + sent + made and waiting)
                else:
                    short = len(t.rows) < t.need and d > t.due_short + 1
                if short:
                    self._close(t, a, mo, d, "NO_RESULT", "Reels never made: Making (R-NORESULT, simfix-1202)" if self.s.get("clock_fix")
                                else "short of Reels past its written time (R-NORESULT)")
                    continue
            if t.status != "reading" or t.last_post is None or d < t.last_post + 2:
                continue
            if self.fault(d, "zernio"):
                continue                                           # views not read
            if self.fault(d, "phone"):
                if d > t.last_post + 2 + 7:
                    self._close(t, a, mo, d, "NO_RESULT", "phone read missing 7 days past due (R-US-GATE)")
                continue
            age_frac = lambda row: min(1.0, p["views_48h_frac"] + (1 - p["views_48h_frac"]) * max(0.0, (d - row["day"] - 2) / 5.0))
            rows = [{**x, "views": x["views"] * age_frac(x), "reach": x["reach"] * age_frac(x)} for x in t.rows[:t.need]]
            v = POL.stage_a_verdict(rows, a.base_views, a.base_reach, t.kind)
            gate, kpi, act = v["gate_status"], v["first_failed_kpi"], v["next_action"]
            if gate == "PASS":
                self._close(t, a, mo, d, "PASS", "attention + US passed")
                mo.passed.add(t.vert)
                if t.vert not in mo.production:
                    mo.production.append(t.vert)
                continue
            if gate == "WAIT":
                if t.wait_since is None:
                    t.wait_since = d
                if (self.s.get("reach_close") and any("combined reach" in str(m) for m in v.get("missing") or [])
                        and POL.reach_close(t.last_post, sum(x["reach"] for x in rows), d, self.s.get("reach_wait_days"))):
                    self.k["reach_close_fail"][d] += 1             # simfix-1202 SIM-2 (real test_close.reach_floor_due)
                    if POL.attention_ok_without_floor(rows, a.base_views, a.base_reach, t.kind):
                        self.k["reach_close_attn_ok"][d] += 1      # report only: the floor alone made it a fail
                    self._close(t, a, mo, d, "FAIL", "attention fail: under the reach floor 7 days after the last Reel (simfix-1202)")
                    self._fail(mo, t, a)
                    continue
                self.k["stage_a_waiting_reach"][d] += 1             # AWAIT_REACH: real code keeps waiting, no rule closes it
                if self.s.get("void_wait_after") and d - t.wait_since >= self.s["void_wait_after"]:
                    self._close(t, a, mo, d, "NO_RESULT", "stub: reach under 3,000 voided")
                elif self.s.get("weak_fail_after") and d - t.wait_since >= self.s["weak_fail_after"]:
                    self._close(t, a, mo, d, "FAIL", "weak batch: reach under 3,000 for 7 days (simfix-1202)")
                    self._fail(mo, t, a)
                continue
            if kpi == "ATTENTION":
                self._close(t, a, mo, d, "FAIL", "attention fail: swap (R-STAGEA-SWAP)")
                self._fail(mo, t, a)
                continue
            fx = POL.fix_size(rows, t.repairs_used)
            if fx["size"] in ("one_part", "full") and t.repairs_used == 0:
                self._close(t, a, mo, d, "REPAIR", f"US {fx.get('us_share')}%: {fx['size']} repair (R-FIX-SIZE)")
                self.test_n += 1
                nt = Test(self.test_n, mo.name, a, t.vert, "usr_repair", d, repairs_used=1,
                          fix_mult=p["cue_repair_mult"] if fx["size"] == "one_part" else p["usr_repair_mult"])
                nt.due_short = self._due_short(d)
                a.test = nt
            else:
                self._close(t, a, mo, d, "FAIL", f"US miss closes ({fx['size']}, R-FIX-SIZE)")
                self._fail(mo, t, a)

    def _fail(self, mo: Model, t: Test, a: Acct):
        mo.failed.add(t.vert)
        if t.vert not in mo.pop_used and POL.pop_winners(t.rows, a.base_views):
            mo.pop_retry.add(t.vert)                               # R-STAGEA-POP-RETRY: one more try with fresh sources

    def _close(self, t: Test, a: Acct, mo: Model, d: int, outcome: str, why: str):
        if outcome == "NO_RESULT" and t.status == "open" and t.rows:   # simfix-1202: a short-of-Reels close keeps its posted Reels
            self._carry_rows[(a.id, t.vert)] = list(t.rows)           # for the next test on the same vertical (carry_posted)
        t.status, t.outcome = "done", outcome
        a.test = None
        inv = self.inv.setdefault(a.id, {})
        left = inv.pop(t.id, 0)
        if outcome == "NO_RESULT" and left:
            self._carry[(a.id, t.vert)] = self._carry.get((a.id, t.vert), 0) + left
            self.k["voided_reels"][d] += left
        self.events.append((d, mo.name, f"stage_a_{outcome.lower()}", f"{t.vert} {why}"))
        if outcome == "NO_RESULT":
            mo.no_result[t.vert] = mo.no_result.get(t.vert, 0) + 1

    # ------------------------------------------------------------------ supply
    def step_supply(self, d: int):
        p, r = self.p, self.rng
        if d % 7 == 0 and d > 0 and not self.fault(d, "gemini"):   # the label reader (Gemini) sorts new sources
            for v in self.verts.values():
                v.usable += r.poisson(max(0.0, v.growth))
            for _ in range(r.poisson(p["births_per_week"])):
                vid = f"V-{len(self.verts) + 1}"
                self.verts[vid] = Vert(vid, r.normal(0, p["vert_attn_sd"]), r.normal(0, p["us_vert_sd"]),
                                       max(18, r.normal(p["new_vert_usable"], 4)), max(4, r.normal(p["new_vert_growth"], 2)), born=d)

    # ------------------------------------------------------------------ run
    def run(self) -> dict:
        for d in range(self.days):
            self.step_accounts(d)
            self.step_supply(d)
            self.step_stage_a_open(d)
            self.step_qual_copies(d)
            self.step_making(d)
            self.step_review(d)
            self.step_posting(d)
            self.step_verdicts(d)
            self.k["live_accts"][d] = sum(1 for a in self.accts if a.state == "live")
            self.k["stage_a_open"][d] = sum(1 for a in self.accts if a.test is not None)
            for name, arr in self.rev.items():
                if name not in self.first_5k and d >= 29 and arr[d - 29:d + 1].sum() >= 5000:
                    self.first_5k[name] = d
        return self.summary()

    def net30(self, model: str | None = None) -> np.ndarray:
        arr = sum(self.rev.values()) if model is None else self.rev[model]
        c = np.concatenate([[0.0], np.cumsum(arr[:self.days])])
        out = np.zeros(self.days)
        for d in range(self.days):
            out[d] = c[d + 1] - c[max(0, d - 29)]
        return out

    def summary(self) -> dict:
        tot = self.net30()
        first_20k = next((d for d in range(self.days) if tot[d] >= 20000), None)
        outs = {}
        for e in self.events:
            if e[2].startswith("stage_a_") and e[2] != "stage_a_open":
                outs[e[2]] = outs.get(e[2], 0) + 1
        return {"first_5k": dict(self.first_5k), "first_20k": first_20k,
                "net30_end": {m: float(self.net30(m)[-1]) for m in self.models}, "net30_total_end": float(tot[-1]),
                "net30_total_series_weekly": [float(tot[d]) for d in range(6, self.days, 7)],
                "k": {k: v.tolist() for k, v in self.k.items()}, "stage_a_outcomes": outs,
                "opened": sum(1 for e in self.events if e[2] == "stage_a_open"),
                "proven": {m: sorted(mo.passed) for m, mo in self.models.items()},
                "accounts_live_end": {m: sum(1 for a in self.accts if a.model == m and a.state == "live") for m in self.models},
                "balance_end": self.balance}
