"""Account demand per model (coohud-1122, R-ACCOUNT-DEMAND pending). Vincent Nov 22: "is the account system when i set it like we
need 5 accoiunt qualifies it will prompt her to make 5 more accounts and qualifies it until we reach 5 accounts yet? , and there should
be a button for her to start creating new accounts ( like it open the checklist when she do it"; "we never know how much account get
qualifies its random , so elle decide the number?"; "ok good"; "Approve, build it".

  need = target - qualified;  make = ceil(need / pass rate) - on the way, never below 0  (integer math: Fraction, never floats)
  pass rate = passed / (passed + failed) over the model's last 20 qualification verdicts since R-QUAL-FLOW (Nov 8); a labelled
           50% GUESS ("too few results") until 5 exist; floor 10%. Setup failures (ban, disable, Zernio connect, login) and results
           before Nov 8 are shown beside it, never counted.
  target = Vincent's own number for the model, else her goal path by R-CAPACITY (core/steer.accounts_plan: accounts in Production,
           larger of this month and next). The Goals accounts_qualified number is shown beside it, never used.
  cap    = the verticals in work (steer.accounts_plan clusters_in_work, the number capacity_check reads) fill
           ceil(verticals / 3) accounts (R-CAPACITY: 3 per account); the Stage A ready accounts still wanted never pass that room.
  Elle (or Vincent) may override make (who / when / why kept); a new failure or a changed need clears the override.
  Counted every hour (reels-account-demand.timer: `python3 core/account_demand.py`); target reached = no card.
accounts1-1203 (Vincent Dec 3: "ok fix that"; brief audit-room/brief-accounts-one-number.md): one owner and one number. The warm-up lead
(LEAD_DAYS = 9, a guess) is gone; the pace runs to the month end minus the qualification test's own length (lead_time()).

One number for Elle's COO HUD card and Vincent's cockpit (steer.accounts_plan rows carry `demand`; their new_accounts_* fields are this
make, so capacity_check republishes it, never its own). [+ Start new account] =
start(): one new Instagram account in Setup through the pinned funnels.create_profile (call only), idempotent by request_id.
Store: state/account_demand.json {targets, overrides, snapshot, log, starts}; ACCOUNT_DEMAND_STATE_DIR overrides the folder.
UNPINNED (new Nov 22)."""
from __future__ import annotations

import contextlib
import fcntl
import json

import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_RESULTS = 5                  # accounts1-1203 brief: under 5 current verdicts = "too few results" (was 10, all-time)
WINDOW = 20                      # Vincent Nov 22: "Last 20" (was 10)
# Vincent Nov 22: "some account got ban cuz of one mistake": a ban / disable is not a qualification read
BAN_WORDS = re.compile(r"\b(disabled?|ban(ned)?|suspend(ed)?|restrict(ed)?|checkpoint|locked|deactivated)\b", re.I)
# accounts1-1203: an account that never got connected or logged in failed its setup, not a qualification read (ig_19, Nov 28)
SETUP_WORDS = re.compile(r"zernio|can(?:not|'t|\s+not)\s+connect|log\s?-?in|password|2fa|two.factor|verif(?:y|ication)", re.I)
QUAL_FLOW_SINCE = "2026-11-08"   # R-QUAL-FLOW (Vincent 2026-11-08 ~12:55 ICT): the current qualification process starts here
DEFAULT_RATE = Fraction(1, 2)    # GUESS, labelled on every line it is used ("too few results")
QUAL_REELS, QUAL_PER_DAY, QUAL_READ_DAYS = 6, 2, 2   # R-QUAL: 6 Reels, read 48 h after the last; R-QUAL-FLOW: scheduled 2 a day
RATE_FLOOR = Fraction(1, 10)
MAX_MAKE = 200
STARTERS = ("Elle", "Vincent")
REQ_RE = re.compile(r"^[A-Za-z0-9_.:-]{6,120}$")
IG_NUM = re.compile(r"(?i)(?:^|[^a-z])ig[ _]?(\d+)")
ON_WAY = ("not_started", "qualifying")


# ---------------------------------------------------------------- pure math (Task 2)

def pass_rate(passed: int, failed: int) -> dict:
    passed, failed = max(0, int(passed or 0)), max(0, int(failed or 0))
    n = passed + failed
    if n < MIN_RESULTS:
        rate, source = DEFAULT_RATE, "guess"
    else:
        rate, source = Fraction(passed, n), "measured"
        if rate < RATE_FLOOR:
            rate, source = RATE_FLOOR, "floor"
    return {"rate": rate, "pct": int(round(rate * 100)), "source": source, "passed": passed, "failed": failed}


def _accounts(n: int) -> str:
    return f"{n} new account" + ("" if n == 1 else "s")


def _ceil_div(n: int, rate: Fraction) -> int:
    return -(-n * rate.denominator // rate.numerator)     # integer ceil(n / rate), never floats


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def demand(target, qualified, on_way, passed, failed, override: dict | None = None, cap: dict | None = None,
           ctx: dict | None = None) -> dict:
    """Pure. cap = {"clusters": verticals in work or None (not read), "per": verticals per account (R-CAPACITY)}.
    ctx (words only): since, before_passed, before_failed, setup, goal_label, other."""
    r = pass_rate(passed, failed)
    ctx = ctx or {}
    qualified, on_way = max(0, int(qualified or 0)), max(0, int(on_way or 0))
    need = max(0, int(target) - qualified) if target is not None else 0
    raw = _ceil_div(need, r["rate"])
    uncapped = max(0, raw - on_way)
    c = None
    want = need
    if cap and cap.get("clusters") is not None:
        per = max(1, int(cap.get("per") or 3))
        clusters = max(0, int(cap["clusters"]))
        fills = -(-clusters // per)
        room = max(0, fills - qualified)
        want = min(need, room)
        c = {"clusters": clusters, "per": per, "accounts": fills, "room": room}
    make = max(0, _ceil_div(want, r["rate"]) - on_way)
    capped = c is not None and make < uncapped
    ov = dict(override) if override and need else None
    if ov:
        make = max(0, min(MAX_MAKE, int(ov["make"])))
    show = target is not None and need > 0 and make > 0
    since = ctx.get("since") or "Nov 8"
    n = r["passed"] + r["failed"]
    if r["source"] == "measured":
        rate_w = f"pass rate {r['pct']}% ({r['passed']} of {n} since {since})"
    elif r["source"] == "floor":
        rate_w = f"pass rate {r['pct']}% (floor: {r['passed']} of {n} since {since})"
    else:
        rate_w = f"too few results ({r['passed']} of {n} since {since}), guess {r['pct']}%"
    by = f" by {ctx['goal_label']}" if ctx.get("goal_label") else ""
    made = f"{raw} − {on_way} on the way = {uncapped}" if on_way else f"{uncapped}"
    head = (f"need {need} more ({target}{by} − {qualified} qualified) · {rate_w} → {made}"
            if target is not None else "no account target")
    if c is None:
        cap_w = "verticals in work not read: no cap"
    else:
        cap_w = (f"{_plural(c['clusters'], 'vertical')} in work fill {_plural(c['accounts'], 'account')} ({c['per']} each), "
                 f"{qualified} qualified already")
    tail = f"capped at {make}: {cap_w}" if capped else cap_w
    line = f"Make {make} · {head} · {tail}"
    if ov:
        line += f" · {ov.get('by') or 'Someone'} set {make}: {ov.get('why') or ''}".rstrip(": ")
    bp, bf, st = int(ctx.get("before_passed") or 0), int(ctx.get("before_failed") or 0), int(ctx.get("setup") or 0)
    math_line = line + "."
    if bp or bf or st:
        math_line += (f" Not in the pass rate: {_plural(bp + bf, 'result')} before {since} ({bp} passed), "
                      f"{_plural(st, 'setup failure')} (ban, disable, Zernio connect).")
    if ctx.get("other"):
        math_line += " " + str(ctx["other"])
    wayt = f"{on_way} on the way" if on_way else "none on the way"
    title = f"Make {_accounts(make)} (target {target}: {qualified} qualified, {wayt})" if target is not None else "No account target"
    return {"target": target, "qualified": qualified, "on_way": on_way, "need": need, "rate": r, "raw": raw, "make": make,
            "uncapped": uncapped, "capped": capped, "cap": c, "override": ov, "show": bool(show), "title": title, "line": line,
            "math": math_line}


# ---------------------------------------------------------------- the daily pace (elle-1125, reworked accounts1-1203)
# elle-1125 (Vincent Nov 25) spread the make number over the days left before a goal month ends. accounts1-1203: the target is the
# R-CAPACITY goal path (accounts in Production this month and next; "new accounts start a month early"), so every account wanted must
# be qualified by the end of THIS month. The last start = month end minus the qualification test's own length (lead_time()); the old
# warm-up lead (LEAD_DAYS = 9, a guess Vincent dropped) is gone.
ICT = timezone(timedelta(hours=7))
PACE_V = "accounts1-1203"   # an even-pace anchor from before this build (the old 35 to Dec 22) is not carried over


def today_ict(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(ICT).date()


def _month_end(month: str) -> date:
    y, m = int(month[:4]), int(month[5:7])
    return date(y + (m == 12), 1 if m == 12 else m + 1, 1) - timedelta(days=1)


def lead_time(tests: list) -> dict:
    """Pure. Days a qualification test takes, from its Test's creation to its verdict (qualification_read.decision.at), median over
    the current tests given; under MIN_RESULTS = the R-QUAL length as a labelled GUESS: 6 Reels at 2 a day + the 48 h read."""
    days = []
    for t in tests or []:
        a, b = _ts((t or {}).get("created")), _ts(_decision(t or {}).get("at"))
        if a and b and b >= a:
            days.append(-(-int((b - a).total_seconds()) // 86400))
    guess = -(-QUAL_REELS // QUAL_PER_DAY) + QUAL_READ_DAYS
    if len(days) < MIN_RESULTS:
        return {"days": guess, "source": "guess", "n": len(days),
                "why": f"guess: {QUAL_REELS} Reels at {QUAL_PER_DAY} a day + {QUAL_READ_DAYS * 24} h read"
                       + (f" ({len(days)} measured so far)" if days else "")}
    days.sort()
    mid = days[len(days) // 2] if len(days) % 2 else -(-(days[len(days) // 2 - 1] + days[len(days) // 2]) // 2)
    return {"days": mid, "source": "measured", "n": len(days), "why": f"median of {len(days)} qualification tests"}


def goal_label(month: str | None) -> str | None:
    return date.fromisoformat(f"{month}-01").strftime("%b") if month and re.fullmatch(r"\d{4}-\d\d", str(month)) else None


def other_goal(okrs: dict | None, months: list) -> str:
    """Words only: the Goals accounts_qualified number for these months (shown beside R-CAPACITY's number, never used)."""
    out = []
    for mk in months:
        best = None
        for o in ((okrs or {}).get(mk) or {}).get("objectives") or []:
            for k in (o or {}).get("krs") or []:
                if isinstance(k, dict) and k.get("metric") == "accounts_qualified" and k.get("target") is not None:
                    best = max(best or 0, int(float(k["target"])))
        if best is not None:
            out.append(f"{best} qualified by {_month_end(mk).strftime('%b %-d')}")
    return ("Goals also say " + " and ".join(out) + " (accounts_qualified); this number uses accounts in Production (R-CAPACITY)."
            if out else "")


def daily(make: int, today: date, last_start: date, started_today: int = 0, anchor: dict | None = None,
          started_since: int | None = None) -> dict:
    """Pure. make (still to start, today's starts already counted out) spread over the days left. A missed day spreads over the
    rest; behind = starts an even pace from the anchor day expected by yesterday minus the starts made before today."""
    make, started_today = max(0, int(make or 0)), max(0, int(started_today or 0))
    days_left = max(1, (last_start - today).days + 1)
    morning = make + started_today
    per_day = -(-morning // days_left) if morning else 0
    today_left = max(0, per_day - started_today)
    behind = 0
    if anchor and anchor.get("date") and started_since is not None:
        a = date.fromisoformat(str(anchor["date"]))
        total, elapsed = (last_start - a).days + 1, (today - a).days
        if total > 0 and elapsed > 0:
            expected = -(-int(anchor.get("make") or 0) * min(elapsed, total) // total)
            behind = max(0, expected - max(0, int(started_since) - started_today))
    by = last_start.strftime("%b %-d")
    head = f"Start {today_left} today" if today_left else (f"Today's {per_day} started" if per_day else "Nothing to start")
    line = f"{head} · {make} to go by {by} · " + (f"behind by {behind}" if behind else "on track")
    return {"days_left": days_left, "per_day": per_day, "today_left": today_left, "started_today": started_today,
            "make_morning": morning, "behind": behind, "line": line}


def started_counts(store: dict, model: str, today: date, since: str | None = None) -> tuple:
    """(started today, started since the anchor day) from the store's starts (ICT days)."""
    t = s = 0
    for r in (store.get("starts") or {}).values():
        if not isinstance(r, dict) or r.get("model") != model:
            continue
        at = _ts(r.get("at"))
        if not at:
            continue
        d = at.astimezone(ICT).date()
        t += d == today
        s += bool(since) and d >= date.fromisoformat(since)
    return t, s


# ---------------------------------------------------------------- store

def _dir() -> Path:
    return Path(os.environ.get("ACCOUNT_DEMAND_STATE_DIR") or ROOT / "state")


def _path() -> Path:
    return _dir() / "account_demand.json"


@contextlib.contextmanager
def _locked():
    _dir().mkdir(parents=True, exist_ok=True)
    with open(_dir() / ".account_demand.lock", "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    for k in ("targets", "overrides", "starts", "excluded", "pace_anchor"):
        d.setdefault(k, {})
    d.setdefault("log", [])
    d.setdefault("snapshot", None)
    return d


def _save(d: dict) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    d["log"] = (d.get("log") or [])[-500:]
    fd, tmp = tempfile.mkstemp(dir=str(_dir()), prefix=".account_demand.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, _path())


def _z(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> datetime | None:
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- live counts (Task 3)

def counts(accounts: list, model_of) -> dict:
    """{model: {qualified, on_way}} from portfolio_engine.build()['accounts'] (live Instagram accounts only).
    Qualified = ever qualified; on the way = Setup (not_started) or qualifying; failed_qualification counts in neither."""
    out: dict = {}
    for a in accounts or []:
        m = model_of(a.get("profile_id"))
        if not m:
            continue
        c = out.setdefault(m, {"qualified": 0, "on_way": 0})
        if a.get("qualified"):
            c["qualified"] += 1
        elif a.get("state") in ON_WAY:
            c["on_way"] += 1
    return out


def _decision(t: dict) -> dict:
    qr = t.get("qualification_read") or {}
    d = qr.get("decision") or {}
    return d if isinstance(d, dict) else {}


def _result_at(p: dict, quals: list, passed: bool) -> datetime | None:
    if passed:
        ts = [_ts(_decision(t).get("at")) for t in quals if _decision(t).get("value") == "QUALIFY"]
        ts = [t for t in ts if t] or [_ts(t.get("created")) for t in quals if _ts(t.get("created"))] or [_ts(p.get("created"))]
        return min([t for t in ts if t], default=None)
    qf = p.get("qualification_failure")
    ts = [_ts(qf.get("at")) if isinstance(qf, dict) else None,
          _ts((p.get("discarded") or {}).get("at")) if isinstance(p.get("discarded"), dict) else None]
    for t in quals:
        f = t.get("failed")
        ts.append(_ts(f.get("at")) if isinstance(f, dict) else None)
        ts.append(_ts(_decision(t).get("at")))
    ts = [t for t in ts if t] or [_ts(t.get("created")) for t in quals if _ts(t.get("created"))] or [_ts(p.get("created"))]
    return max([t for t in ts if t], default=None)


def history(profiles: list, tests: list, model_of, first: str | None = None, classify=None, window: int = WINDOW,
            excluded: set | None = None, since: str | None = None) -> dict:
    """{model: {passed, failed, passed_all, failed_all, results, left_out, setup, marked, before_passed, before_failed, lead_tests}}
    over every Instagram profile ever (archived included). passed = qualified ever; failed = had a qualification Test or a
    qualification_failure, never passed, not qualifying now. passed / failed = the last `window` counted results by date; *_all = every
    counted result. Bonus channels and Facebook never count.
    accounts1-1203: a ban / disable / setup failure (SETUP_WORDS: Zernio connect, login) is `setup`, an account Vincent or Elle marked is
    `marked` (left_out = both, never counted). With `since` (R-QUAL-FLOW, Nov 8) a result whose qualification Test opened before it
    (no Test: its result date) is `before_*`, shown and never counted. lead_tests = the counted results' qualification Tests."""
    if classify is None:
        import account_stage as AST
        ov = AST._overrides()
        classify = lambda p, ts: AST.classify(p, ts, {}, [], ov)   # noqa: E731
    cut = _ts(since) if since else None
    res: dict = {}
    side: dict = {}
    for p in profiles or []:
        if (p.get("platform") or "instagram") != "instagram" or p.get("bonus_of"):
            continue
        pid = p.get("id")
        quals = [t for t in tests or [] if t.get("profile_id") == pid and t.get("ofm_stage") == "account_qualification"]
        s = classify(p, tests or [])
        passed = bool(s.get("qualified_ever"))
        failed = (bool(quals) or bool(p.get("qualification_failure"))) and not passed and s.get("stage") != "qualifying"
        if not (passed or failed):
            continue
        m = model_of(pid) or first
        if not m:
            continue
        if excluded is None:
            excluded = set((load().get("excluded") or {}).keys())
        sd = side.setdefault(m, {"setup": 0, "marked": 0, "before_passed": 0, "before_failed": 0})
        qf = p.get("qualification_failure")
        why = str(qf.get("reason") if isinstance(qf, dict) else qf or "")
        if not passed and pid in excluded:
            sd["marked"] += 1
            continue
        if not passed and (BAN_WORDS.search(why) or SETUP_WORDS.search(why) or p.get("banned") or p.get("ban")):
            sd["setup"] += 1
            continue
        at = _result_at(p, quals, passed) or datetime(1970, 1, 1, tzinfo=timezone.utc)
        if cut:
            opened = max([t for t in (_ts(q.get("created")) for q in quals) if t], default=None)
            if (opened or at) < cut:
                sd["before_passed" if passed else "before_failed"] += 1
                continue
        res.setdefault(m, []).append((at, pid, passed, quals))
    out = {}
    for m in set(res) | set(side):
        rows = res.get(m, [])
        rows.sort(key=lambda r: (r[0], r[1]))
        last = rows[-window:] if window else rows
        sd = side.get(m) or {"setup": 0, "marked": 0, "before_passed": 0, "before_failed": 0}
        out[m] = {"passed": sum(1 for r in last if r[2]), "failed": sum(1 for r in last if not r[2]),
                  "passed_all": sum(1 for r in rows if r[2]), "failed_all": sum(1 for r in rows if not r[2]),
                  "results": len(rows), "left_out": sd["setup"] + sd["marked"], **sd,
                  "lead_tests": [q for r in last for q in r[3] if _decision(q).get("at")]}
    return out


def set_excluded(person: str, pid: str, on: bool, why: str, now: datetime | None = None) -> dict:
    """Vincent or Elle mark an account "does not count" for the pass rate (lost to a one-off mistake, not a qualification read)."""
    if person not in ("Vincent", "Elle"):
        raise PermissionError("only Vincent or Elle mark an account")
    if len(str(why or "").strip()) < 3:
        raise ValueError("say why it does not count")
    with _locked():
        d = load()
        ex = d.setdefault("excluded", {})
        if on:
            ex[str(pid)] = {"by": person, "at": _z(now), "why": str(why).strip()[:300]}
        else:
            ex.pop(str(pid), None)
        d["log"].append({"at": _z(now), "model": "", "line": f"{person} {'left out' if on else 'counts again'} {pid}: {str(why)[:120]}"})
        _save(d)
    return {"ok": True, "excluded": sorted(d["excluded"])}


def resolve_target(model: str, store: dict, plan_row: dict | None) -> dict:
    """Vincent's own number, else R-CAPACITY's goal path (accounts in Production, the larger of this month and next; "new accounts
    start a month early"). accounts1-1203: the pool target and the dated accounts_qualified goal are no longer targets (one place).
    which = "now" | "next": the month the goal number belongs to."""
    t = (store.get("targets") or {}).get(model) or {}
    if t.get("n") is not None:
        return {"n": int(t["n"]), "source": "vincent", "basis": "Vincent's target", "by": t.get("by"), "at": t.get("at"), "which": None}
    r = plan_row or {}
    now, nxt = r.get("accounts_target"), r.get("accounts_target_next")
    nums = [int(x) for x in (now, nxt) if x is not None]
    if nums:
        which = "next" if nxt is not None and (now is None or int(nxt) >= int(now)) else "now"
        return {"n": max(nums), "source": "goals", "basis": "goal path: accounts in Production (R-CAPACITY)", "by": None, "at": None,
                "which": which}
    return {"n": None, "source": "none", "basis": "no target", "by": None, "at": None, "which": None}


def set_target(person: str, model: str, n, words: str, now: datetime | None = None) -> dict:
    """Vincent only. n=None clears his number (the Goals number applies again). His words are kept with it."""
    if person != "Vincent":
        raise PermissionError("only Vincent sets the account target")
    if n is not None:
        n = int(n)
        if not 0 <= n <= 100:
            raise ValueError("target is 0-100 accounts")
        if len(str(words or "").strip()) < 3:
            raise ValueError("write your words for the target")
    with _locked():
        d = load()
        if n is None:
            d["targets"].pop(model, None)
            line = f"{model}: Vincent cleared his target"
        else:
            d["targets"][model] = {"n": n, "by": person, "at": _z(now), "words": str(words).strip()[:500]}
            line = f"{model}: Vincent set the target to {n}"
        d["log"].append({"at": _z(now), "model": model, "line": line})
        _save(d)
    return {"ok": True, "model": model, "target": d["targets"].get(model)}


def set_override(person: str, model: str, make, why: str, now: datetime | None = None, src: dict | None = None) -> dict:
    """Elle or Vincent change 'make N' with a reason; kept until a qualification fails or the need changes."""
    if person not in STARTERS:
        raise PermissionError("only Elle or Vincent change the number")
    if len(str(why or "").strip()) < 3:
        raise ValueError("say why (3+ characters)")
    make = int(make)
    if not 0 <= make <= MAX_MAKE:
        raise ValueError(f"make is 0-{MAX_MAKE}")
    row = _row(model, src)
    if row is None:
        raise ValueError(f"no account demand for model {model}")
    with _locked():
        d = load()
        d["overrides"][model] = {"make": make, "by": person, "at": _z(now), "why": str(why).strip()[:300],
                                 "basis": {"need": row["need"], "failed": row["failed_all"], "on_way": row["on_way"]}}
        d["log"].append({"at": _z(now), "model": model, "line": f"{person} set make to {make} (was {max(0, row['raw'] - row['on_way'])}): {str(why).strip()[:120]}"})
        _save(d)
    return {"ok": True, "model": model, "override": d["overrides"][model]}


# ---------------------------------------------------------------- view + hourly run

def sources(accounts=None, plan=None, model_of=None) -> dict:
    """Live inputs. steer.accounts_plan passes its own accounts / rows (no second build, no recursion)."""
    import models as M
    d = M.load()
    mo = model_of or (lambda pid: M.of_account(str(pid), d))
    if accounts is None:
        import portfolio_engine as PE
        accounts = (PE.build() or {}).get("accounts") or []
    if plan is None:
        import steer as ST
        plan = (ST.accounts_plan(demand=False) or {}).get("models") or []
    import funnels as F
    import state as S
    profiles = F.profiles(include_archived=True, include_bonus=True)
    tests = [t for t in S.get_campaigns() if isinstance(t, dict)]
    statuses = {m["id"]: m.get("status") for m in M.all_models(d)}
    names = {m["id"]: m.get("name") or m["id"] for m in M.all_models(d)}
    try:   # accounts1-1203: the Goals accounts_qualified numbers, shown beside R-CAPACITY's number (never the target)
        okrs = (json.loads((ROOT / "state" / "goals.json").read_text(encoding="utf-8")) or {}).get("okrs") or {}
    except (OSError, ValueError):
        okrs = None
    return {"accounts": accounts, "plan": plan, "model_of": mo, "profiles": profiles, "tests": tests,
            "first": M.default(d) if hasattr(M, "default") else d.get("default"),
            "statuses": statuses, "names": names, "okrs": okrs, "per_account": _per_account()}


def _per_account() -> int | None:
    """R-CAPACITY's verticals per account, from its one home (core/steer.LIMITS). None = not read (then no cap, said on the line)."""
    try:
        import steer as ST
        return int(ST.LIMITS["clusters_per_account"])
    except Exception:  # noqa: BLE001
        return None


def _next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + (m == 12)}-{m % 12 + 1:02d}"


def _fresh_override(ov: dict | None, need: int, failed_all: int) -> bool:
    b = (ov or {}).get("basis") or {}
    return bool(ov) and b.get("need") == need and b.get("failed") == failed_all


def view(now: datetime | None = None, src: dict | None = None, store: dict | None = None) -> dict:
    src = src if src is not None else sources()
    store = store if store is not None else load()
    mo = src["model_of"]
    first = src.get("first")
    today = date.fromisoformat(str(src["today"])) if src.get("today") else today_ict(now)
    month = today.strftime("%Y-%m")
    since_w = date.fromisoformat(QUAL_FLOW_SINCE).strftime("%b %-d")
    per = src.get("per_account") if "per_account" in src else _per_account()
    cnt = counts(src.get("accounts") or [], lambda pid: mo(pid) or first)
    hist = history(src.get("profiles") or [], src.get("tests") or [], mo, first, classify=src.get("classify"), since=QUAL_FLOW_SINCE)
    rows = []
    for pr in src.get("plan") or []:
        m = pr.get("model")
        if not m or pr.get("stage") == "draft" or (src.get("statuses") or {}).get(m) == "draft":
            continue
        tg = resolve_target(m, store, pr)
        c = cnt.get(m) or {"qualified": 0, "on_way": 0}
        h = hist.get(m) or {"passed": 0, "failed": 0, "passed_all": 0, "failed_all": 0, "results": 0, "lead_tests": []}
        need = max(0, tg["n"] - c["qualified"]) if tg["n"] is not None else 0
        ov = (store.get("overrides") or {}).get(m)
        stale = bool(ov) and not _fresh_override(ov, need, h["failed_all"])
        if ov and not stale:   # an account started since the override counts it down (Elle's 6 -> 5 after one Start)
            was = (ov.get("basis") or {}).get("on_way")
            started = max(0, c["on_way"] - int(was)) if was is not None else 0
            ov = dict(ov, make=max(0, int(ov["make"]) - started), started_since=started)
        gm = {"now": month, "next": _next_month(month)}.get(tg.get("which"))
        clusters = pr.get("clusters_in_work")
        cap = {"clusters": clusters if per and clusters is not None else None, "per": per}
        ctx = {"since": since_w, "before_passed": h.get("before_passed"), "before_failed": h.get("before_failed"),
               "setup": h.get("setup"), "goal_label": goal_label(gm),
               "other": other_goal(src.get("okrs"), [month, _next_month(month)]) if tg["source"] != "none" else ""}
        d = demand(tg["n"], c["qualified"], c["on_way"], h["passed"], h["failed"], override=None if stale else ov, cap=cap, ctx=ctx)
        lt = lead_time(h.get("lead_tests") or [])
        d["lead"] = lt
        d["pace"] = None
        if d["make"] > 0 and tg["n"] is not None:   # every account wanted must be qualified by this month's end (R-CAPACITY)
            end = _month_end(month)
            last = max(today, end - timedelta(days=lt["days"]))
            anchor = ((store.get("pace_anchor") or {}).get(m))
            anchor = anchor if anchor and anchor.get("month") == month and anchor.get("v") == PACE_V else None
            st, since = started_counts(store, m, today, (anchor or {}).get("date"))
            d["pace"] = {"month": month, "goal": tg["n"], "month_end": end.isoformat(), "last_start": last.isoformat(),
                         "label": end.strftime("%b %-d"), "lead_days": lt["days"], "lead_source": lt["source"], "lead_why": lt["why"],
                         "need": d["need"], "raw": d["raw"], "make": d["make"], "rate_pct": d["rate"]["pct"],
                         **daily(d["make"], today, last, st, anchor, since if anchor else None)}
            d["math"] += (f" Start by {last.strftime('%b %-d')}: a qualification test takes {lt['days']} days ({lt['why']}), "
                          f"so it is read by {end.strftime('%b %-d')}.")
        sample = (f"Pass rate from qualification verdicts since {since_w}: {h['passed']} passed, {h['failed']} failed "
                  f"({d['rate']['source']}). Not counted: {h.get('before_passed', 0) + h.get('before_failed', 0)} before {since_w}, "
                  f"{h.get('setup', 0)} setup failures, {h.get('marked', 0)} marked.")
        rows.append(_jsonable({"model": m, "name": pr.get("name") or (src.get("names") or {}).get(m) or m, **d,
                               "target_source": tg["source"], "target_basis": tg["basis"], "target_by": tg["by"],
                               "target_at": tg["at"], "target_month": gm, "passed_all": h["passed_all"], "failed_all": h["failed_all"],
                               "results": h["results"], "left_out": h.get("left_out", 0), "setup": h.get("setup", 0),
                               "before_passed": h.get("before_passed", 0), "before_failed": h.get("before_failed", 0),
                               "since": QUAL_FLOW_SINCE, "window": WINDOW, "override_stale": stale, "sample": sample}))
    return {"at": _z(now), "models": rows}


def _row(model: str, src: dict | None = None) -> dict | None:
    return next((r for r in view(src=src)["models"] if r["model"] == model), None)


def _jsonable(v: dict) -> dict:
    return json.loads(json.dumps(v, default=lambda o: f"{o.numerator}/{o.denominator}" if isinstance(o, Fraction) else str(o)))


def run(now: datetime | None = None, dry: bool = False, src: dict | None = None) -> dict:
    src = src if src is not None else sources()
    with _locked():
        d = load()
        v = view(now, src, d)
        cleared = []
        for r in v["models"]:
            ov = d["overrides"].get(r["model"])
            if ov and r["override_stale"]:
                b = ov.get("basis") or {}
                why = ("a qualification failed" if r["failed_all"] != b.get("failed") else "the need changed")
                cleared.append(r["model"])
                d["overrides"].pop(r["model"], None)
                d["log"].append({"at": _z(now), "model": r["model"], "line": f"override cleared: {why}"})
        anc = d.setdefault("pace_anchor", {})   # elle-1125: the even-pace start point per goal month (behind / on track)
        moved = False
        for r in v["models"]:
            p = r.get("pace")
            a0 = anc.get(r["model"]) or {}
            if p and (a0.get("month") != p["month"] or a0.get("v") != PACE_V):
                anc[r["model"]] = {"month": p["month"], "date": today_ict(now).isoformat(), "make": p["make_morning"], "v": PACE_V}
                d["log"].append({"at": _z(now), "model": r["model"], "line": f"pace starts: {p['make_morning']} to start by {p['last_start']}"})
                moved = True
        if cleared or moved:
            v = view(now, src, d)
        before = {r["model"]: r.get("make") for r in ((d.get("snapshot") or {}).get("models") or [])}
        for r in v["models"]:
            if before.get(r["model"]) != r["make"]:
                d["log"].append({"at": _z(now), "model": r["model"],
                                 "line": f"make {before.get(r['model'])} -> {r['make']} ({r['math']})"})
        d["snapshot"] = _jsonable(v)
        if not dry:
            _save(d)
    return {"ok": True, "dry": dry, "cleared": cleared, "snapshot": d["snapshot"]}


# ---------------------------------------------------------------- [+ Start new account] (Task 4)

def next_number(profiles: list) -> int:
    hi = 0
    for p in profiles or []:
        for s in (p.get("label"), p.get("id")):
            for m in IG_NUM.finditer(str(s or "")):
                hi = max(hi, int(m.group(1)))
    return hi + 1


def start(person: str, model: str, request_id: str, create=None, assign=None, profiles=None, src: dict | None = None,
          now: datetime | None = None) -> dict:
    """One new Instagram account in Setup for `model`, through the pinned funnels.create_profile (call only): the row gets
    account_origin fresh + its fresh_setup checklist on write. Same request_id again = the first result, never a second account."""
    if person not in STARTERS:
        raise PermissionError("only Elle or Vincent start a new account")
    if not REQ_RE.match(str(request_id or "")):
        raise ValueError("request_id looks wrong")
    with _locked():
        d = load()
        hit = d["starts"].get(request_id)
        if hit:
            return {"ok": True, "profile_id": hit["profile_id"], "label": hit.get("label"), "replayed": True,
                    "checklist": f"/api/account-setup?profile_id={hit['profile_id']}"}
        row = _row(model, src)
        if row is None:
            raise ValueError(f"no account demand for model {model}")
        if not row["show"] or row["make"] <= 0:
            if row.get("capped") and row.get("need"):   # accounts1-1203: no verticals to run it; Elle's own number (override) still can
                raise ValueError("no new account now: " + str(row.get("line") or "capped by the verticals in work")
                                 + ". To start one anyway, set your number with a reason.")
            raise ValueError("target reached: no new account needed")
        if profiles is None:
            import funnels as F
            profiles = F.profiles(include_archived=True, include_bonus=True)
        n = next_number(profiles)
        payload = {"id": f"ig_{n}", "label": f"IG{n} {row['name']} (new)", "platform": "instagram"}
        if create is None:
            import funnels as F
            create = F.create_profile
        made = create(payload) or {}
        pid = made.get("id") or payload["id"]
        rec = {"profile_id": pid, "label": made.get("label") or payload["label"], "by": person, "at": _z(now), "model": model}
        try:
            if assign is None:
                import models as M
                assign = M.set_account
            assign(pid, person, model=model)
        except Exception as exc:  # noqa: BLE001 - the account exists; never create a second one on retry
            rec["model_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        d["starts"][request_id] = rec
        d["log"].append({"at": _z(now), "model": model, "line": f"{person} started {rec['label']}"})
        _save(d)
    return {"ok": True, "profile_id": pid, "label": rec["label"], "replayed": False,
            "checklist": f"/api/account-setup?profile_id={pid}", **({"model_error": rec["model_error"]} if "model_error" in rec else {})}


# ---------------------------------------------------------------- dashboard dispatch (dashboard/app.py calls these; no route logic there)

def _first_model(src: dict | None) -> str:
    if src and src.get("first"):
        return src["first"]
    try:
        import models as M
        return M.default(M.load())
    except Exception:  # noqa: BLE001
        return "M1"


def api_get(viewer: str | None, src: dict | None = None) -> tuple:
    """GET /api/account-demand/v1: the hourly snapshot (computed now when there is none yet). Elle and Vincent only."""
    if viewer not in STARTERS:
        return {"error": "sign in as Elle or Vincent"}, 401
    try:
        snap = None if src is not None else load().get("snapshot")
        v = snap or view(src=src)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"account demand not readable ({type(exc).__name__})"}, 500
    return {"ok": True, "viewer": viewer, "can_set_target": viewer == "Vincent", "at": v.get("at"),
            "models": v.get("models") or []}, 200


def api_post(viewer: str | None, body: dict, src: dict | None = None, create=None, assign=None, profiles=None) -> tuple:
    """POST /api/account-demand/v1  {action: start_account | override | set_target, model, ...}."""
    if viewer not in STARTERS:
        return {"error": "sign in as Elle or Vincent"}, 401
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "")
    model = str(body.get("model") or _first_model(src))
    try:
        if action == "start_account":
            out = start(viewer, model, str(body.get("request_id") or ""), create=create, assign=assign, profiles=profiles, src=src)
        elif action == "override":
            out = set_override(viewer, model, body.get("make"), str(body.get("why") or ""), src=src)
        elif action == "set_target":
            n = body.get("n")
            out = set_target(viewer, model, None if n in (None, "") else n, str(body.get("words") or ""))
        elif action == "exclude":
            out = set_excluded(viewer, str(body.get("profile_id") or ""), bool(body.get("on", True)), str(body.get("why") or ""))
        else:
            return {"error": "action is start_account, override, set_target or exclude"}, 400
    except PermissionError as exc:
        return {"error": str(exc)}, 403
    except (ValueError, TypeError) as exc:
        return {"error": str(exc)[:300]}, 400
    try:   # the card shows the new number at once (the hourly run does the same)
        out["models"] = run(src=src)["snapshot"]["models"]
    except Exception:  # noqa: BLE001
        pass
    return out, 200


def main(argv: list) -> int:
    dry = "--dry" in argv
    out = run(dry=dry)
    for r in (out["snapshot"] or {}).get("models") or []:
        print(f"{r['name']}: {r['title']} | {r['math']} | target from {r['target_basis']}")
    if out["cleared"]:
        print("overrides cleared:", ", ".join(out["cleared"]))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "core"))
    raise SystemExit(main(sys.argv[1:]))
