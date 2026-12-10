"""[lanes-1111] The report's numbers per model, and the rule that says which numbers may never be blended.

Read-only. Owner of ONE question: "for each model, what is HER value of every number the Morning Report and Conquer show".
It computes nothing new: every value is read from the same saved reads the business total uses, kept to her accounts, her
Tests and her clusters (core/models says whose they are):
  state/volume_regulator.json   Production Reels posted vs planned, per Test
  state/zernio_reel_reads.json  views per Reel and profile visits, per account
  state/insights_reader.json    US share, per account
  state/supply_need.json        weeks of sources and working creators, per cluster
  state/back_plan.json "offers" link visits per account (core/account_funnel)
  core/model_board              her NET this month, her goal, her open Tests

SCOPE is the contract (Vincent 2026-11-11: "even if unify it need a better divisions cause these will confuse me"):
  business = one number for the whole company, shown once at the top
  model    = belongs to one model; with 2+ launched models it is shown ONLY under her name, never as a blend
  machine  = the shared factory (server, bots, queues, people's approvals)
A key that is not in SCOPE is a bug: check() names it, and the page treats it as business.

A cluster with no Test of any model (sources collected before a Test exists) counts for the first model, the same way a
creator from before the second model does. A model that is not launched has no numbers: one line says what is still open.
"""
from __future__ import annotations

import json
import os
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MK_STATE_DIR") or ROOT / "state")
SCOPE = {
    "net_month": "business", "net_week": "business", "ig_buyers": "business", "path": "business", "profit": "business",
    "prod_posted": "model", "views_per_reel": "model", "us_share": "model", "profile_visits": "model", "link_rate": "model",
    "supply": "model", "handles": "model", "net_model": "model", "tests_open": "model", "jobs_model": "model", "spend_model": "model",
    "new_creators": "machine", "tests": "machine", "posts": "machine", "approvals": "machine", "spares": "machine", "setup": "machine",
    "reviewed": "machine", "held": "machine", "jobs": "machine", "queue": "machine", "pixel": "machine",
}
ORDER = ("net_model", "prod_posted", "views_per_reel", "us_share", "link_rate", "profile_visits", "supply", "handles", "jobs_model", "spend_model")
LABEL = {"net_model": "NET this month", "prod_posted": "Production Reels posted", "views_per_reel": "Views per Reel (median, 30 days)",
         "us_share": "US share of the audience", "link_rate": "Link visits per 1,000 views", "profile_visits": "Profile visits per view",
         "jobs_model": "Factory jobs stuck (24 hours)", "spend_model": "Generation spend this month",
         "supply": "Weeks of sources left (her lowest cluster)", "handles": "Working creators per Production cluster (her lowest)"}
MIN_REELS = 5        # GUESS: fewer Reels than this in 30 days is not a median worth judging
MIN_VIEWS = 1000     # TARGET (rule 4 of the method): a rate needs 1,000+ views
SUPPLY_WEEKS = 2.0   # R-SUPPLY (core/back_plan)
CREATORS = 10        # week scorecard: 10 working creators per Production cluster
US_TARGET = 30
LAUNCHED = ("live", "launching")


def _j(name, default=None, files=None):
    if files is not None and name in files:
        return files[name]
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _ts(v):
    try:
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(float(v), timezone.utc)
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _age_h(v, now):
    t = _ts(v)
    return None if t is None else (now - t).total_seconds() / 3600.0


def _k(key, value, target, value_label, target_label, status, word, note="", unit="", n=None, expected=None):
    return {"key": key, "label": LABEL.get(key, key), "scope": SCOPE.get(key, "business"), "value": value, "target": target,
            "value_label": value_label, "target_label": target_label, "status": status, "word": word, "note": note, "unit": unit,
            "n": n, "expected": expected}


def _none(key, why, target=None, target_label=""):
    return _k(key, None, target, "Not measured", target_label, "grey", "Not measured", why)


def _pace(value, expected, target):
    bar = expected if expected else target
    if value is None or not bar:
        return "grey", "Not measured" if value is None else "No target"
    r = value / bar
    return ("green", "On pace") if r >= 1 else (("yellow", "A bit behind") if r >= 0.7 else ("red", "Behind"))


def _rate(value, target, yellow_from, higher=True):
    if value is None:
        return "grey", "Not measured"
    if value >= target:
        return "green", "On target"
    return ("yellow", "Close") if value >= yellow_from else ("red", "Behind")


QUEUE = "/var/lib/dot-bridge/queue.sqlite"


def factory(now, files=None) -> dict | None:
    """Read-only: the bridge jobs that are blocked or failed in the last 24 hours, and this month's $ charges per job.
    None when the queue cannot be read (the numbers then say Not measured, never 0). A test passes files["__factory__"]."""
    if files is not None and "__factory__" in files:
        return files["__factory__"]
    try:
        import sqlite3
        db = sqlite3.connect(f"file:{QUEUE}?mode=ro", uri=True, timeout=3)
        stuck = [{"state": st, "payload": json.loads(pl or "{}"), "result": res} for st, pl, res in db.execute(
            "select state, payload, result from jobs where state in ('blocked','failed') and archived_at is null and updated_at > ?", (now.timestamp() - 86400,))]
        loc = now.astimezone(timezone(timedelta(hours=7)))
        m0 = loc.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
        import money_views as MV
        ch, _hf = MV._charges(m0)
        charges = []
        if ch:
            ids = sorted({str(c.get("job")) for c in ch if c.get("job")})
            pay = {}
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                for jid, pl in db.execute("select job_id, payload from jobs where job_id in (%s)" % ",".join("?" * len(part)), part):
                    try:
                        pay[jid] = json.loads(pl or "{}")
                    except ValueError:
                        pay[jid] = {}
            charges = [{"usd": float(c.get("usd") or 0), "payload": pay.get(str(c.get("job")))} for c in ch]
        db.close()
        try:
            import job_failures as JF
            for j in stuck:
                j["quality"] = bool(j["state"] == "failed" and JF.is_quality(j.get("result")))
        except Exception:  # noqa: BLE001
            pass
        return {"stuck": stuck, "charges": charges if ch is not None else None}
    except Exception:  # noqa: BLE001
        return None


def who(files=None) -> dict:
    """Whose account, Test and cluster is it. One read of core/models for the whole build."""
    import models as M
    d = M.load()
    accs = {str(a.get("profile_id") or a.get("id")): a.get("model") for a in M.accounts(d)}
    tests = {str(c.get("id")): M.of_test(str(c.get("id")), d) for c in M._campaigns()}
    ms = [{"id": mid, "name": m.get("name") or mid, "status": m.get("status"), "first": M._is_first(m),
           "goal_month_usd": m.get("goal_month_usd"), "team": (m.get("team") or {}).get("executor") or "claude"} for mid, m in d["models"].items()]
    import re as _re   # bonus-once-1111: "Facebook 2" and "( FB2)" are ONE page recorded under two names: count the page once
    bonus = {}
    for a in M.accounts(d):
        if a.get("role") == "bonus":
            pid = str(a.get("profile_id") or a.get("id"))
            hit = _re.search(r"(?:fb|facebook)\s*(\d+)", str(a.get("handle") or "").lower())
            bonus[pid] = f"{a.get('platform')}:{hit.group(1)}" if hit else pid
    return {"models": ms, "accounts": accs, "bonus": bonus, "tests": tests, "first": M.default(d), "of_job": lambda payload: M.of_job(payload or {}, d),
            "of_account": lambda pid: M.of_account(pid, d)}   # goal-models-1111 part 2: archived / replaced accounts too


def _clusters(mid, w, supply):
    """Her clusters: any cluster with one of her Tests; a cluster with no Test of anybody goes to the first model."""
    out = {}
    for cid, v in sorted((supply or {}).items()):
        owners = {w["tests"].get(str(t)) for t in v.get("tests") or []} - {None}
        if mid in owners or (not owners and mid == w["first"]):
            out[cid] = v
    return out


def for_model(m, w, now, files=None, board_row=None) -> dict:
    mid = m["id"]
    mine = {p for p, x in w["accounts"].items() if x == mid}
    k = {}
    # --- NET this month: the NET traced to her accounts (core/model_board), against her own goal
    net, goal = (board_row or {}).get("month_net"), m.get("goal_month_usd")
    if net is None:
        k["net_model"] = _none("net_model", "NET per model shows after the next money read", goal, f"${goal:,.0f}" if goal else "")
    else:
        loc = now.astimezone(timezone(timedelta(hours=7)))
        days = ((loc.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)).day
        exp = goal * (loc.day - 1 + loc.hour / 24) / days if goal else None
        st = _pace(net, exp, goal) if goal else ("grey", "No goal set")
        k["net_model"] = _k("net_model", net, goal, f"${net:,.0f}", f"${goal:,.0f}" if goal else "no goal set", st[0], st[1],
                            "Stacked NET traced to her accounts, calendar month", "$", expected=exp)
    # --- Production Reels posted this week
    v = _j("volume_regulator.json", {}, files) or {}
    rows = [r for r in v.get("rows") or [] if r.get("stage") == "production"
            and (w["tests"].get(str(r.get("test"))) or w["accounts"].get(str(r.get("profile_id")))) == mid]
    age = _age_h(v.get("at"), now)
    if age is None or age > 3:
        k["prod_posted"] = _none("prod_posted", "the weekly volume read is old")
    elif not rows:
        k["prod_posted"] = _k("prod_posted", None, None, "No Production cluster yet", "", "grey", "Not started", "none of her Tests is in Production")
    else:
        plan = sum(int(r.get("plan") or 0) for r in rows)
        done = sum(int(r.get("posted_or_scheduled") or 0) for r in rows)   # same count as the business total (core/volume_regulator)
        live = sum(int(r.get("posted") or 0) for r in rows)
        exp = sum(float(r.get("expected_by_now") or 0) for r in rows)
        st = _pace(done, exp, plan)
        k["prod_posted"] = _k("prod_posted", done, plan, f"{done} of {plan}", f"{plan} this week", st[0], st[1],
                              (f"{live} posted · " + " · ".join(f"{r.get('cluster')} {r.get('posted_or_scheduled') or 0}/{r.get('plan') or 0}" for r in rows))[:160],
                              n=len(rows), expected=exp)
    # --- views per Reel and profile visits (per account reads)
    z = _j("zernio_reel_reads.json", {}, files) or {}
    views30, v7 = [], [0, 0, 0, 0]
    for pid, reels in z.items():
        if pid not in mine:
            continue
        for r in (reels or {}).values():
            pub, lat = _ts((r or {}).get("published_at")), (r or {}).get("latest") or {}
            if not pub or lat.get("views") is None:
                continue
            if now - pub <= timedelta(days=30):
                views30.append(int(lat.get("views") or 0))
            if now - pub <= timedelta(days=7):
                v7[0] += 1; v7[1] += int(lat.get("views") or 0)
                if lat.get("profileViews"):
                    v7[2] += 1; v7[3] += int(lat["profileViews"])
    cap = _j("capacity_check.json", {}, files) or {}
    cur = now.astimezone(timezone(timedelta(hours=7))).strftime("%Y-%m")
    need = (next((x for x in cap.get("months") or [] if x.get("month") == cur), {}) or {}).get("views_per_reel_at_cap")
    tl = f"{need:,.0f} needed" if need else ""
    if len(views30) < MIN_REELS:
        k["views_per_reel"] = _k("views_per_reel", None, need, "Not enough data", tl, "grey", "Not enough data",
                                 f"{len(views30)} Reels read in 30 days, {MIN_REELS} needed", n=len(views30))
    else:
        med = statistics.median(views30)
        st = _rate(med, need, need * 0.5) if need else ("grey", "No target")
        k["views_per_reel"] = _k("views_per_reel", med, need, f"{med:,.0f}", tl, st[0], st[1], f"{len(views30)} Reels read in 30 days", n=len(views30))
    if not v7[0] or not v7[2] or v7[1] < MIN_VIEWS:
        k["profile_visits"] = _none("profile_visits", ("no Reels posted in the last 7 days" if not v7[0] else
                                                       "Zernio shows 0 profile visits; the Pixel's reads are the real number" if not v7[2] else
                                                       f"{v7[1]:,} views in 7 days, {MIN_VIEWS:,} needed"), 2.5, "2.5%+")
    else:
        p = round(100 * v7[3] / v7[1], 2)
        st = _rate(p, 2.5, 1.5)
        k["profile_visits"] = _k("profile_visits", p, 2.5, f"{p}%", "2.5%+", st[0], st[1], f"{v7[3]:,} visits / {v7[1]:,} views, {v7[0]} Reels in 7 days", "%", n=v7[0])
    # --- US share: her best account with a fresh read
    ins = (_j("insights_reader.json", {}, files) or {}).get("accounts") or {}
    best = None
    for pid, a in ins.items():
        age_a = _age_h(a.get("at"), now)
        if pid in mine and age_a is not None and age_a <= 48 and a.get("us_pct_est") is not None:
            if best is None or a["us_pct_est"] > best[0]:
                best = (a["us_pct_est"], pid, a.get("engaged_total"))
    if best is None:
        k["us_share"] = _none("us_share", "Instagram needs 100+ engagements a week to give a country split", US_TARGET, f"{US_TARGET}%+")
    else:
        st = _rate(best[0], US_TARGET, 20)
        k["us_share"] = _k("us_share", round(best[0]), US_TARGET, f"{best[0]:.0f}%", f"{US_TARGET}%+", st[0], st[1], "her best account, 7-day engaged audience (small sample)", "%")
    # --- link visits per 1,000 views (core/account_funnel rows in the back-plan)
    off = next((x for x in ((_j("back_plan.json", {}, files) or {}).get("offers") or {}).get("models") or [] if x.get("id") == mid), {})
    ar = [a for a in off.get("accounts") or [] if a.get("views")]
    vw, lv = sum(int(a.get("views") or 0) for a in ar), sum(int(a.get("link_visits") or 0) for a in ar)
    if vw < MIN_VIEWS:
        k["link_rate"] = _none("link_rate", f"{vw:,} views read on her accounts, {MIN_VIEWS:,} needed")
    else:
        r = round(1000 * lv / vw, 2)
        k["link_rate"] = _k("link_rate", r, None, f"{r:g}", "measured, no target yet", "grey", "Measured", f"{lv:,} link visits / {vw:,} views, 30 days", n=len(ar))
    # --- sources and creators (her clusters)
    cl = _clusters(mid, w, (_j("supply_need.json", {}, files) or {}).get("clusters") or {})
    act = {c: x for c, x in cl.items() if x.get("kind") in ("production", "in_test")}
    if not act:
        k["supply"] = _k("supply", None, SUPPLY_WEEKS, "No cluster yet", "2+ weeks", "grey", "Not started", "she has no cluster in a Test or in Production")
    else:
        lo = min(act, key=lambda c: float(act[c].get("weeks_left") or 0))
        wk = float(act[lo].get("weeks_left") or 0)
        st = _rate(wk, SUPPLY_WEEKS, 1)
        k["supply"] = _k("supply", wk, SUPPLY_WEEKS, f"{lo}: {wk:g} wk", "2+ weeks", st[0], st[1],
                         " · ".join(f"{c} {float(x.get('weeks_left') or 0):g}" for c, x in act.items()), "wk", n=len(act))
    prod = {c: x for c, x in cl.items() if x.get("kind") == "production"}
    if not prod:
        k["handles"] = _k("handles", None, CREATORS, "No Production cluster yet", f"{CREATORS} per cluster", "grey", "Not started", "")
    else:
        lo = min(prod, key=lambda c: int(prod[c].get("assigned_handles") or 0))
        n = int(prod[lo].get("assigned_handles") or 0)
        st = _rate(n, CREATORS, 7)
        k["handles"] = _k("handles", n, CREATORS, f"{lo}: {n} of {CREATORS}", f"{CREATORS} per cluster", st[0], st[1],
                          " · ".join(f"{c} {int(x.get('assigned_handles') or 0)}" for c, x in prod.items()), n=len(prod))
    # --- her factory: jobs stuck in 24 hours and this month's $ charges, by the job's own model (core/models.of_job)
    fac, of_job = (files or {}).get("__fac__"), w.get("of_job")
    if fac is None or of_job is None:
        k["jobs_model"] = _none("jobs_model", "the job queue could not be read")
        k["spend_model"] = _none("spend_model", "the job queue could not be read")
    else:
        mine_j = [j for j in fac.get("stuck") or [] if of_job(j.get("payload")) == mid]
        b = sum(1 for j in mine_j if j.get("state") == "blocked")
        q = sum(1 for j in mine_j if j.get("quality"))
        f = sum(1 for j in mine_j if j.get("state") == "failed") - q
        k["jobs_model"] = _k("jobs_model", b + f, 0, f"{b + f} stuck" if b + f else "0 stuck", "0", "red" if b + f else "green", "Stuck" if b + f else "Clear",
                             f"{b} blocked · {f} failed" + (f" · {q} in Review" if q else ""), n=len(mine_j))
        if fac.get("charges") is None:
            k["spend_model"] = _none("spend_model", "the charges could not be read")
        else:
            usd = round(sum(c["usd"] for c in fac["charges"] if c.get("payload") is not None and of_job(c["payload"]) == mid), 2)
            k["spend_model"] = _k("spend_model", usd, None, f"${usd:,.2f}", "measured, no target", "grey", "Measured",
                                  "$ charges of her jobs this month; Higgsfield credits are not priced and shared bills are business costs", "$")
    return k


def build(now: datetime | None = None, files: dict | None = None, w: dict | None = None, board: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    w = w or who(files)
    if board is None:
        try:
            import model_board as MB
            board = MB.build(now)
        except Exception:  # noqa: BLE001  her NET then says "not measured"; nothing else depends on the board
            board = {}
    brow = {m.get("id"): m for m in board.get("models") or []}
    files = dict(files or {})
    files["__fac__"] = factory(now, files)
    out = []
    for m in w["models"]:
        launched = bool(m.get("first")) or m.get("status") in LAUNCHED
        b = brow.get(m["id"]) or {}
        row = {"id": m["id"], "name": m["name"], "status": m.get("status"), "launched": launched, "team": m.get("team"),
               "accounts": sum(1 for p_, x in w["accounts"].items() if x == m["id"] and p_ not in (w.get("bonus") or ())),
               "accounts_bonus": len({(w.get("bonus") or {}).get(p_) for p_, x in w["accounts"].items() if x == m["id"] and p_ in (w.get("bonus") or ())}),
               "tests_open": b.get("tests_open"),
               "verdict": b.get("verdict"), "open_steps": [] if launched else [x for x in [b.get("why_not")] if x],
               "clusters": sorted(_clusters(m["id"], w, (_j("supply_need.json", {}, files) or {}).get("clusters") or {})) if launched else []}
        if launched:
            row["kpis"] = for_model(m, w, now, files, b)
            bad = [row["kpis"][x] for x in ORDER if row["kpis"][x]["status"] == "red"]
            row["behind"] = [x["key"] for x in bad]
            row["status_word"] = "Behind" if bad else ("On track" if any(row["kpis"][x]["status"] == "green" for x in ORDER) else "Not enough data")
        else:
            row["kpis"] = {}
            row["behind"] = []
            row["status_word"] = "Not launched"
        out.append(row)
    n_launched = sum(1 for r in out if r["launched"])
    return {"v": 1, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "many": len(out) > 1, "split": n_launched > 1, "launched": n_launched,
            "order": list(ORDER), "labels": LABEL, "scope": SCOPE, "models": out}


def check(keys, board: dict) -> list[str]:
    """The contract test. `keys` = the KPI keys a page is about to show as one business number. Returns what is wrong:
    a key nobody gave a scope, or (with 2+ launched models) a model-scope key shown as a blend, or a launched model with
    no value at all for a model-scope key."""
    bad = [f"{k}: no scope set in model_kpis.SCOPE" for k in keys if k not in SCOPE]
    if not board.get("split"):
        return bad
    bad += [f"{k}: belongs to one model, never show it as one blended number" for k in keys if SCOPE.get(k) == "model"]
    for m in board.get("models") or []:
        if m.get("launched"):
            bad += [f"{m['name']}: no value for {k}" for k in ORDER if k not in (m.get("kpis") or {})]
    return bad


_CL = __import__("re").compile(r"^(V-[0-9]+|N?C[0-9]+)")


def report_block(mk: dict, back: dict | None = None, money: bool = True, moves_each: int = 2) -> dict | None:
    """What the Morning Report and Conquer draw: the compare table (one column per model) and one lane per launched model.
    None with one model on the server (the page stays as it is). money=False drops every money number (the COO report).
    A move belongs to a model when the back-plan tagged it with her id, or when it starts with one of her clusters."""
    if not mk or not mk.get("many"):
        return None
    back = back or {}
    order = [k for k in mk.get("order") or ORDER if money or k != "net_model"]
    cand = [dict(r, _m=r.get("model")) for r in back.get("rows") or [] if r.get("status") == "behind" and r.get("text")]
    cand += [dict(r, _m=r.get("model")) for r in back.get("moves") or [] if r.get("text")]
    models = []
    for m in mk.get("models") or []:
        row = {x: m.get(x) for x in ("id", "name", "status", "launched", "team", "accounts", "accounts_bonus", "tests_open", "verdict", "status_word", "open_steps", "clusters")}
        row["kpis"] = [dict((m.get("kpis") or {})[k]) for k in order if k in (m.get("kpis") or {})]
        row["behind"] = [k for k in m.get("behind") or [] if k in order]
        seen, mv = set(), []
        for r in cand:
            c = _CL.match(str(r.get("text") or ""))
            owner = r.get("_m") or (m["id"] if c and c.group(1) in (m.get("clusters") or []) else None)
            if owner != m["id"] or r["text"] in seen or not m.get("launched"):
                continue
            seen.add(r["text"])
            mv.append({"text": str(r["text"])[:220], "owner": r.get("owner"), "stage": r.get("stage")})
        row["moves"] = mv[:moves_each]
        models.append(row)
    return {"at": mk.get("at"), "split": bool(mk.get("split")), "launched": mk.get("launched"), "order": order,
            "labels": {k: (mk.get("labels") or LABEL).get(k, k) for k in order}, "models": models,
            "rule": "A number under a model's name is hers alone. Business totals are shown once, at the top."}


def tag_rows(obj, w: dict | None = None) -> int:
    """[lanes-1111] Conquer cards: every row that names an account (its "ref" = the account id) gets the model's name, so the
    page can write whose row it is. Only with 2+ launched models (one model = nothing changes). A row whose account belongs to
    nobody gets no tag: never a guess."""
    w = w or who()
    names = {m["id"]: m["name"] for m in w["models"]}
    if len(w["models"]) < 2:   # goal-models-1111: was "2+ launched"; a draft second model is enough to need the name
        return 0
    n = 0
    stack = [obj]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            mid = w["accounts"].get(str(x.get("ref"))) if isinstance(x.get("ref"), str) else None
            if mid is None and isinstance(x.get("ref"), str) and w.get("of_account"):
                try:
                    mid = w["of_account"](x["ref"])
                except Exception:  # noqa: BLE001
                    mid = None
            if mid in names:
                x["model"], x["model_id"] = names[mid], mid
                n += 1
            stack.extend(v for v in x.values() if isinstance(v, (dict, list)))
        elif isinstance(x, list):
            stack.extend(v for v in x if isinstance(v, (dict, list)))
    return n


def cached(max_age_h: float = 2.0, now: datetime | None = None) -> dict | None:
    """What the hourly back-plan run stored (state/back_plan.json "model_kpis"); None when missing or old, so a page says
    'not read yet' and never computes it inside a request."""
    now = now or datetime.now(timezone.utc)
    d = (_j("back_plan.json", {}) or {}).get("model_kpis")
    age = _age_h(d.get("at"), now) if isinstance(d, dict) else None
    if age is None or age > max_age_h:
        return None
    return d


if __name__ == "__main__":
    import sys
    sys.path[:0] = [str(ROOT / "core")]
    b = build()
    for m in b["models"]:
        print(f"{m['name']} ({m['status']}, {m['status_word']}, {m['accounts']} accounts)")
        for key in b["order"]:
            x = (m.get("kpis") or {}).get(key)
            if x:
                print(f"   {x['label']:<52} {x['value_label']:<22} {x['word']:<16} {x['note'][:70]}")
