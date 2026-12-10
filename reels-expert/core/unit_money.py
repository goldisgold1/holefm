"""ap1128 Phase 8, the unit number (owner D3: the money truth is Stacked signups). Per account and per model, per ICT calendar month:
  dollars in   generation spend: per bridge job, the larger of the factory stage reports (variables.cost_usd, each charge once, the
               core/money.factory_spend rule) and the WaveSpeed paid ledger (runs by budget_key = job id, failed runs excluded),
               the same "larger of" rule money.month uses, applied per job
  credits in   Higgsfield credits (stage reports, one charge per Higgsfield job id, the spend_caps record) and Kling credits
               (stage reports); no $ per credit is on record, so credits stay credits
  dollars out  NET traced to the account in that month (state/stacked_net.json by_month; a model's NET = her accounts' NET)
Job -> account: the job's own account (payload account / plan.account: a profile id, or a handle that names exactly ONE profile),
else the job's test_id -> that Test's account. Anything else (shared Stories jobs, a handle two profiles share, a ledger run with no
bridge job) stays in not_traced, never spread.
Missing data stays empty (None), never zero. Fixed monthly tool costs (state/costs.json) are business-wide: shown, never split.
build() is a pure read. Dec 1 2026 (owner: NET per calendar month, per model, minus spend): month_summary() turns one month into
NET, spend and NET minus spend per model (a source that was read and holds nothing = 0; a source not read = None), and write() keeps
every month from stacked_net's first through the current ICT month in state/unit_money.json (reels-unit-money.timer, hourly at :20,
after the :12 stacked_net read). No screen. Owner only: the COO never receives these numbers (no feed, no page, no API reads the file).
CLI: python core/unit_money.py [YYYY-MM]  (one month, printed)  |  python core/unit_money.py --write [--out PATH]  (the timer)"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
PAID_LEDGER = Path("/var/lib/hole-mcp/production-workflow/paid-ledger.sqlite")
ICT = ZoneInfo("Asia/Bangkok")
TERMINAL = {"done", "accepted", "rejected", "failed"}
WS_SKIP = {"failed", "error", "cancelled"}
OUT_NAME = "unit_money.json"       # in STATE; written only by write() (the timer)
STALE_H = 2.0                      # stacked_net reads hourly at :12: an older read is flagged in warnings, never hidden
MONTHS_MAX = 36                    # the month loop never runs past this many months
OWNER_ONLY = "Vincent only: never shown to the COO (no feed, no page, no API reads this file)"


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):     # e.g. "UNVERIFIED (226 Kling credits)": no number to count
        return 0.0


def _month_ts(ts) -> str | None:
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).astimezone(ICT).strftime("%Y-%m")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _month_iso(s) -> str | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(ICT).strftime("%Y-%m")
    except (TypeError, ValueError):
        return None


def _day_iso(s) -> str | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(ICT).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _norm(h) -> str:
    h = str(h or "").strip().lower()
    h = h.split(" (")[0].strip()
    return h.lstrip("@").strip()


# ------------------------------------------------------------------ job -> account
def _resolver(profiles: list[dict], tests: list[dict], models: list[dict]):
    ids = {str(p.get("id")) for p in profiles if p.get("id")}
    by_handle = defaultdict(set)
    for p in profiles:
        for k in ("ig_handle", "handle"):
            if p.get(k):
                by_handle[_norm(p[k])].add(str(p["id"]))
    for m in models or []:
        for a in m.get("accounts") or []:
            if a.get("id") and a.get("handle"):
                ids.add(str(a["id"]))
                by_handle[_norm(a["handle"])].add(str(a["id"]))
    test_acct = {t.get("id"): t.get("profile_id") or (t.get("profile_ids") or [None])[0] for t in tests or [] if isinstance(t, dict)}

    def account(payload: dict | None) -> str | None:
        pl = payload if isinstance(payload, dict) else {}
        a = pl.get("account") or (pl.get("plan") or {}).get("account")
        if a:
            if str(a) in ids:
                return str(a)
            hit = by_handle.get(_norm(a)) or set()
            if len(hit) == 1:
                return next(iter(hit))
            return None                    # a shared / unknown / ambiguous account name: not traced
        tid = pl.get("test_id") or pl.get("marketing_test")
        return test_acct.get(tid) if tid else None
    return account


# ------------------------------------------------------------------ spend per job and month
def stage_spend(stage_rows: list) -> dict:
    """(job, month) -> {"usd", "hf", "kling"} from the bridge stage reports. Cost: result rows count; a 'generating' row counts only
    when no later result row of the same job + stage + EC reports the same cost; final_qa is a summary (money.factory_spend)."""
    out = defaultdict(lambda: {"usd": 0.0, "hf": 0.0, "kling": 0.0, "usd_n": 0, "hf_n": 0, "kling_n": 0})
    pending, seen_hf = defaultdict(list), set()

    def add(job, ts, cu, v):
        r = out[(job, _month_ts(ts))]
        r["usd"] += cu
        r["usd_n"] += 1
        if v.get("kling_credits") not in (None, ""):
            r["kling"] += _num(v.get("kling_credits"))
            r["kling_n"] += 1
    for job, ts, d in stage_rows:
        if not isinstance(d, dict):
            continue
        v = d.get("variables") or {}
        if not isinstance(v, dict):
            continue
        if v.get("higgsfield_credits") not in (None, ""):
            try:
                c = float(v.get("higgsfield_credits"))
            except (TypeError, ValueError):
                c = None
            k = v.get("higgsfield_job_id") or (job, d.get("stage"), d.get("ec") or d.get("reel"), c)
            if c is not None and k not in seen_hf:
                seen_hf.add(k)
                r = out[(job, _month_ts(ts))]
                r["hf"] += c
                r["hf_n"] += 1
        if d.get("stage") == "final_qa":
            continue
        cu = _num(v.get("cost_usd"))
        if not cu:
            continue
        key = (job, d.get("stage"), d.get("ec") or d.get("reel") or d.get("ec_id"))
        if d.get("status") == "generating":
            pending[key].append((cu, ts, v))
            continue
        if d.get("status") in TERMINAL:
            w = pending.get(key) or []
            for i, (p, _t, _v) in enumerate(w):
                if abs(p - cu) < 1e-9:
                    w.pop(i)
                    break
            add(job, ts, cu, v)
    for key, w in pending.items():
        for cu, ts, v in w:
            add(key[0], ts, cu, v)
    return out


def ws_spend(ws_rows: list) -> dict:
    out = defaultdict(float)
    for r in ws_rows:
        if str(r.get("status") or "").lower() in WS_SKIP:
            continue
        out[(r.get("budget_key"), _month_iso(r.get("created_at")))] += int(r.get("price_micros") or 0) / 1e6
    return out


def _sum(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals), 2) if vals else None


def _credits(rows):
    return {k: _sum(r["credits_in"][k] for r in rows) for k in ("higgsfield", "kling")}


def _month_block(sn, month: str) -> dict | None:
    """stacked_net's by_month block for the month. A month the read covers (made in or after that ICT month) with no sale in it is a
    measured zero; a month the read has not reached, or a file with no by_month, is None (unknown)."""
    if not isinstance(sn, dict) or not isinstance(sn.get("by_month"), dict):
        return None
    if isinstance(sn["by_month"].get(month), dict):
        return sn["by_month"][month]
    at = _month_iso(sn.get("at"))
    if at and at >= month:
        return {"net": 0.0, "traced_account": 0.0, "not_traced": 0.0, "by_account": {}}
    return None


def build(month: str, stage_rows: list | None, ws_rows: list | None, jobs: dict, profiles: list[dict], tests: list[dict],
          models: list[dict], sn: dict | None, costs: dict | None = None, spend_from: str | None = None) -> dict:
    """Pure. stage_rows = [(job_id, ts, stage dict)] or None when unreadable; ws_rows = [{budget_key, price_micros, status,
    created_at}] or None; jobs = {job_id: payload}; sn = stacked_net.json (by_month); spend_from = the ICT day of the first spend
    record (None = not known): a month before it has no spend record (unknown, not 0), the month it falls in is partial."""
    missing = []
    if stage_rows is None:
        missing.append("bridge stage reports unreadable (/var/lib/dot-bridge/queue.sqlite): no factory $ or credits")
    if ws_rows is None:
        missing.append("WaveSpeed paid ledger unreadable: no WaveSpeed $")
    spend_read, spend_partial = stage_rows is not None and ws_rows is not None, False
    if spend_read and spend_from and month < str(spend_from)[:7]:
        spend_read = False
        missing.append(f"no spend record before {spend_from} (bridge and WaveSpeed ledger start then): {month} spend unknown")
    elif spend_read and spend_from and month == str(spend_from)[:7] and str(spend_from)[8:10] != "01":
        spend_partial = True
        missing.append(f"spend records start {spend_from}: {month} spend covers part of the month only")
    acct_of = _resolver(profiles, tests, models)
    st = stage_spend(stage_rows or [])
    ws = ws_spend(ws_rows or [])
    per = defaultdict(lambda: {"usd": None, "hf": None, "kling": None, "jobs": set()})
    nt_jobs = set()
    for job in sorted({j for j, m in st if m == month} | {j for j, m in ws if m == month}, key=str):
        s, w = st.get((job, month)), ws.get((job, month))
        usd = None
        if (s and s["usd_n"]) or w is not None:
            usd = max((s["usd"] if s and s["usd_n"] else 0.0), (w or 0.0))
        acct = acct_of(jobs.get(job)) if job in jobs else None
        k = acct or "__not_traced__"
        if not acct:
            nt_jobs.add(job)
        r = per[k]
        r["jobs"].add(job)
        if usd is not None:
            r["usd"] = (r["usd"] or 0.0) + usd
        if s and s["hf_n"]:
            r["hf"] = (r["hf"] or 0.0) + s["hf"]
        if s and s["kling_n"]:
            r["kling"] = (r["kling"] or 0.0) + s["kling"]
    bm = _month_block(sn, month)
    if bm is None:
        missing.append(f"stacked_net.json has no by_month for {month}: dollars out unknown")
    out_by = (bm or {}).get("by_account") or {}
    # Dec 2 (PC Claude under Vincent's delegation): a model's NET = all money on HER Stacked page = her accounts + the Telegram seller
    # and channel rows of her page (stacked_net by_model). The account rows stay as they are; channel_models files a channel row
    # under the one model whose page sold it.
    by_model = (bm or {}).get("by_model") if isinstance((bm or {}).get("by_model"), dict) else None
    chm = (bm or {}).get("channel_models") or {}
    model_of = {}
    for m in models or []:
        for a in m.get("accounts") or []:
            if a.get("id"):
                model_of.setdefault(str(a["id"]), m.get("id"))
    names = {str(p.get("id")): p.get("handle") or p.get("ig_handle") for p in profiles if p.get("id")}
    for m in models or []:
        for a in m.get("accounts") or []:
            if a.get("id") and a.get("handle"):
                names.setdefault(str(a["id"]), a["handle"])
    acct_ids = sorted((set(per) - {"__not_traced__"}) | set(out_by) | set(model_of))
    rows = []
    for a in acct_ids:
        r = per.get(a) or {"usd": None, "hf": None, "kling": None, "jobs": set()}
        o = out_by.get(a)
        rows.append({"account_id": a, "account": names.get(a) or a, "model": model_of.get(a) or chm.get(a),
                     "dollars_in": None if r["usd"] is None else round(r["usd"], 2),
                     "credits_in": {"higgsfield": None if r["hf"] is None else round(r["hf"], 2),
                                    "kling": None if r["kling"] is None else round(r["kling"], 2)},
                     "dollars_out": None if (bm is None or not o) else round(float(o), 2),
                     "jobs": len(r["jobs"]) or None})
    rows.sort(key=lambda x: (-(x["dollars_out"] or 0), -(x["dollars_in"] or 0), x["account_id"]))
    mrows = []
    for m in models or []:
        mine = [r for r in rows if r["model"] == m.get("id")]
        mrows.append({"model_id": m.get("id"), "name": m.get("name"), "accounts": len(mine),
                      "dollars_in": _sum(r["dollars_in"] for r in mine), "credits_in": _credits(mine),
                      "dollars_out": (round(float(by_model.get(m.get("id")) or 0.0), 2) if by_model is not None
                                      else _sum(r["dollars_out"] for r in mine))})
    nomodel = [r for r in rows if not r["model"]]
    if nomodel:
        mrows.append({"model_id": None, "name": "no model (channels, retired accounts)", "accounts": len(nomodel),
                      "dollars_in": _sum(r["dollars_in"] for r in nomodel), "credits_in": _credits(nomodel),
                      "dollars_out": (round(sum(float(v or 0) for v in out_by.values()) - sum(float(v or 0) for v in by_model.values()), 2)
                                      if by_model is not None else _sum(r["dollars_out"] for r in nomodel))})
    nt = per.get("__not_traced__") or {"usd": None, "hf": None, "kling": None}
    nt_out = (bm or {}).get("not_traced") if bm is not None else None
    fixed = None
    if isinstance(costs, dict) and costs.get("items"):
        fixed = round(sum(_num(i.get("usd_month")) for i in costs["items"] if isinstance(i, dict)), 2)
    return {"month": month, "month_basis": "ICT calendar month (NET calendar-month rule)",
            "stacked_net_at": (sn or {}).get("at") if isinstance(sn, dict) else None,
            "accounts": rows, "models": mrows,
            "not_traced": {"dollars_in": None if nt["usd"] is None else round(nt["usd"], 2),
                           "credits_in": {"higgsfield": None if nt["hf"] is None else round(nt["hf"], 2),
                                          "kling": None if nt["kling"] is None else round(nt["kling"], 2)},
                           "dollars_out": None if nt_out is None else round(float(nt_out), 2), "jobs": sorted(nt_jobs, key=str)},
            "totals": {"dollars_in": _sum([*(r["dollars_in"] for r in rows), nt["usd"]]),
                       "dollars_out": (bm or {}).get("net") if bm is not None else None},
            "fixed_tools_month_usd": fixed,
            "missing": missing,
            "read": {"net": bm is not None, "spend": spend_read, "spend_partial": spend_partial},
            "rule": "dollars in = per job the larger of factory stage reports and the WaveSpeed ledger; credits have no $ on record; "
                    "dollars out = Stacked NET traced to the account (stacked_net); not traced stays not traced; empty = no record"}


# ------------------------------------------------------------------ read the live sources (read only)
def _ro(p: Path):
    return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)


def load_sources(month: str) -> dict:
    y, m = (int(x) for x in month.split("-"))
    start = datetime(y, m, 1, tzinfo=ICT).timestamp() - 86400
    stage_rows = jobs = ws_rows = None
    firsts = []                         # the first spend record of each source, as an ICT day
    try:
        db = _ro(BRIDGE_DB)
        t0 = db.execute("SELECT min(ts) FROM events WHERE kind = 'stage'").fetchone()[0]
        if t0 is not None:
            firsts.append(datetime.fromtimestamp(float(t0), timezone.utc).astimezone(ICT).strftime("%Y-%m-%d"))
        raw = db.execute("SELECT job_id, ts, data FROM events WHERE kind = 'stage' AND ts >= ? ORDER BY id", (start,)).fetchall()
        stage_rows = []
        for job, ts, data in raw:
            try:
                stage_rows.append((job, ts, json.loads(data)))
            except (TypeError, ValueError):
                continue
        jobs = {}
        for job, pl in db.execute("SELECT job_id, payload FROM jobs"):
            try:
                jobs[job] = json.loads(pl) if pl else {}
            except (TypeError, ValueError):
                jobs[job] = {}
        db.close()
    except sqlite3.Error:
        stage_rows, jobs = None, {}
    try:
        db = _ro(PAID_LEDGER)
        ws_rows = [{"budget_key": a, "price_micros": b, "status": c, "created_at": d}
                   for a, b, c, d in db.execute("SELECT budget_key, price_micros, status, created_at FROM runs")]
        db.close()
        days = [d for d in (_day_iso(r["created_at"]) for r in ws_rows) if d]
        if days:
            firsts.append(min(days))
    except sqlite3.Error:
        ws_rows = None
    profiles = [p for p in (_load(STATE / "accounts.json", {}) or {}).get("profiles") or [] if isinstance(p, dict) and p.get("id")]
    camps = (_load(STATE / "campaigns.json", {}) or {}).get("campaigns") or []
    camps = list(camps.values()) if isinstance(camps, dict) else camps
    try:
        import goal_models as GM
        models = GM.models()
    except Exception:  # noqa: BLE001  no model split, accounts still shown
        models = []
    return {"stage_rows": stage_rows, "ws_rows": ws_rows, "jobs": jobs or {}, "profiles": profiles,
            "tests": [t for t in camps if isinstance(t, dict)], "models": models,
            "sn": _load(STATE / "stacked_net.json", {}), "costs": _load(STATE / "costs.json", {}),
            "spend_from": min(firsts) if firsts else None}


def run(month: str | None = None) -> dict:
    month = month or datetime.now(ICT).strftime("%Y-%m")
    return build(month, **load_sources(month))


# ------------------------------------------------------------------ Dec 1 2026: the owner's month line, kept by the hourly timer
def month_summary(o: dict) -> dict:
    """Pure. One build() month as NET, spend (generation $) and NET minus spend per model, then the NET and spend no account owns
    (not traced), then the whole business. Read and empty = 0; not read = None, and then NET minus spend is None too. Credits
    (Higgsfield, Kling) have no $ on record: listed beside spend, never in it. Fixed tool costs: business line only, never split."""
    rd = o.get("read") or {}

    def line(net, spend, **kw):
        n = round(float(net or 0), 2) if rd.get("net") else None
        s = round(float(spend or 0), 2) if rd.get("spend") else None
        return {**kw, "net": n, "spend": s, "net_minus_spend": None if n is None or s is None else round(n - s, 2)}
    nt, tot = o.get("not_traced") or {}, o.get("totals") or {}
    return {"month": o.get("month"),
            "models": [line(m.get("dollars_out"), m.get("dollars_in"), model_id=m.get("model_id"), name=m.get("name"),
                            accounts=m.get("accounts"), credits_not_in_spend=m.get("credits_in")) for m in o.get("models") or []],
            "not_traced": line(nt.get("dollars_out"), nt.get("dollars_in"), credits_not_in_spend=nt.get("credits_in")),
            "business": line(tot.get("dollars_out"), tot.get("dollars_in"), fixed_tools_month_usd=o.get("fixed_tools_month_usd")),
            "spend_partial": bool(rd.get("spend_partial")), "missing": o.get("missing") or []}


def months_through(sn, now: datetime) -> list[str]:
    """Every ICT month from the first one stacked_net has through the current ICT month (gap months included), at most MONTHS_MAX."""
    cur = now.astimezone(ICT).strftime("%Y-%m")
    bm = sn.get("by_month") if isinstance(sn, dict) else None
    keys = [k for k in (bm or {}) if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(k))] if isinstance(bm, dict) else []
    y, m = (int(x) for x in min(keys + [cur]).split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= cur:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out[-MONTHS_MAX:]


def write(now: datetime | None = None, path: Path | None = None, src: dict | None = None) -> dict:
    """reels-unit-money.timer: every month's line into state/unit_money.json in one atomic write. The sources are read once (from the
    first month on) and reused for every month. A missing source still writes, with the gap named; a failed write fails the unit."""
    now = now or datetime.now(timezone.utc)
    path = Path(path) if path else STATE / OUT_NAME
    if src is None:
        sn = _load(STATE / "stacked_net.json", {})
        months = months_through(sn, now)
        src = {**load_sources(months[0]), "sn": sn}
    else:
        months = months_through(src.get("sn"), now)
    sn = src.get("sn") if isinstance(src.get("sn"), dict) else {}
    warnings = []
    try:
        age_h = round((now - datetime.fromisoformat(str(sn.get("at")).replace("Z", "+00:00"))).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        age_h = None
    if age_h is None:
        warnings.append("stacked_net.json has no read time: NET unknown")
    elif age_h > STALE_H:
        warnings.append(f"stacked_net.json read is {age_h} h old (hourly at :12): NET may be behind")
    if not src.get("models"):
        warnings.append("no model list read (goal_models): every account sits under no model")
    res = {"built_at": now.isoformat(timespec="seconds"), "month_basis": "ICT calendar month (NET calendar-month rule)",
           "stacked_net_at": sn.get("at"), "stacked_net_age_h": age_h, "warnings": warnings, "owner_only": OWNER_ONLY,
           "months": [month_summary(build(m, **src)) for m in months],
           "rule": "NET = Stacked NET traced to the account (stacked_net by_month), a model's NET = her accounts' NET; spend = generation "
                   "$ per job (the larger of factory stage reports and the WaveSpeed ledger), unknown before the first spend record and "
                   "flagged partial in the month it starts; NET minus spend only when both were read; "
                   "not traced stays not traced, never spread; fixed tools are business-wide, never split"}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return res


def main(argv: list[str]) -> int:
    if "--write" in argv:
        out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
        res = write(path=out)
        print(f"unit_money: {len(res['months'])} months written to {out or STATE / OUT_NAME}; "
              f"{sum(len(m['missing']) for m in res['months'])} missing-source notes; {len(res['warnings'])} warnings")   # no money
        return 0
    arg = next((a for a in argv if re.fullmatch(r"\d{4}-\d{2}", a)), None)
    print(json.dumps(run(arg), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
