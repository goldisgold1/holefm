"""Owner money: this month's profit and loss, and runway (Vincent, Dec 1 2026: "the guess are enough, we just need rough estimates").

OWNER ONLY. Vincent's numbers. Never shown to the COO: no page, API, feed, card or bot reads state/owner_pnl.json or
state/owner_finance.json (both root, 0600); tests/test_owner_pnl_1201.py scans core/ and dashboard/ to keep it that way. The timer
prints no money (journald is not owner-only); only `show`, run by root, prints amounts.

What it is for: one place where he sees, for the current ICT calendar month, what came in, what went out, what is left, and how long
his cash lasts. It adds no fact of its own: every number is read from the store that owns it.
  Revenue   Stacked NET this month (state/stacked_month.json, hourly :30, the Goals banner number). The Telegram channel row is shown
            apart, as an ESTIMATE (state/stacked_net.json by_month: sales traced to the Telegram channel link); it is inside NET.
  Fixed     state/costs.json items (the owner's bills list) at their full monthly price. The label job's own line on that list
            ("Gemini labels ...", written by core/reel_labels.log_cost) is usage, counted once under Gemini, never as a bill.
  Usage     per service, this month, from each service's own log:
              generation   state/unit_money.json business spend (per job the larger of factory stage reports and the WaveSpeed ledger)
              upscale      state/rv_upscale.json log, cost_usd_est per billed 1080p run (direct WaveSpeed, not in the paid ledger)
              gemini       the larger of the callers' own records (reel_labels spend, reel_compare reads priced by face_gemini.cost,
                           face_gemini reads, reel_observations) and state/gemini_fallback_log.jsonl (OpenRouter answers). Both
                           see the same fallback answers, so the larger is a floor, never a double count
              speech       state/asr_hosted_log.jsonl (OpenRouter Whisper)
              apify        state/apify_usage.json days
              higgsfield   credits from state/higgsfield_ledger_mirror.jsonl: inside the plan on the bills list, no $ per credit
              chat_ai      NOT LOGGED here: its cost sits in the chat app's own database, which this job never opens
            A store that is missing or unreadable = "not logged" (None), never 0. An event log that is written on every event and
            does not exist yet (fallback, speech, face check) = no events (0).
  Profit    so far = NET - fixed (full month) - usage so far. Month end = an ESTIMATE: NET and usage on a straight line from the days
            gone, fixed in full; none in the month's first day (break-even then uses usage so far).
  Per model state/unit_money.json (NET, spend, NET minus spend per model); fixed bills are business-wide, never split.
  Runway    state/owner_finance.json (his cash, debt and personal costs; he edits it; seeded ONCE "as told Dec 1"). Business fixed
            costs come from costs.json, never from that file. Money out this month = personal + card installment + this month's
            landlord payment + fixed + usage (month-end estimate). Break-even NET = money out. NET to also clear the card = money out +
            what is left on the card after this month's installment. Runway = cash / (money out - pace), pace = the last 30 days of
            Stacked NET (same ledger). VND -> USD uses ONE fixed rate in his file (VND_PER_USD, an ASSUMPTION he can change).
Flow: stacked_net :12 -> unit_money :20 -> this, reels-owner-pnl.timer :25 (hourly) -> state/owner_pnl.json. stacked_month :30.
Fails: a source missing = that line None with its name in "missing"; a stale source (> STALE_H) = a warning; bad owner input = that
line None with a "problems" note. Nothing is sent, spent or posted; no outside call.
CLI (run as root from the repo): python -m core.owner_pnl show | write [--out PATH] | seed"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:          # run as `python -m core.owner_pnl`: siblings import by plain name
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
OUT_NAME = "owner_pnl.json"
FIN_NAME = "owner_finance.json"
STALE_H = 2.0                          # every source here is rewritten hourly: older than 2 h = a warning, never hidden
MIN_ELAPSED_D = 1.0                    # GUESS: under a full day of data a straight line multiplies noise (x744 after 1 hour)
LABELS_ITEM = "Gemini labels (Sourcing, month to date)"   # core/reel_labels.COST_ITEM: label usage on the bills list
TELEGRAM_IDS = {"channel_telegram"}    # stacked_net's account id for the Telegram channel link
VND_PER_USD = 25_400                   # ASSUMPTION seeded into his file; the file's value is the one used
OWNER_ONLY = "Vincent only: never shown to the COO (no page, API, feed, card or bot reads this file)"
AS_TOLD = "as told Dec 1 2026"


class Refused(Exception):
    pass


# ------------------------------------------------------------------ small readers (never raise)
def _load(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _rows(p: Path) -> list | None:
    """A .jsonl event log: rows, [] when the file does not exist yet (no events), None when it cannot be read."""
    p = Path(p)
    if not p.exists():
        return []
    try:
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
        return out
    except OSError:
        return None


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _month_of(at) -> str | None:
    """The ICT month of a timestamp (ISO string or unix seconds)."""
    try:
        if isinstance(at, (int, float)):
            d = datetime.fromtimestamp(float(at), timezone.utc)
        else:
            d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(ICT).strftime("%Y-%m")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _age_h(at, now: datetime) -> float | None:
    try:
        d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return round((now - d).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return None


def _r(x, n=2):
    return None if x is None else round(float(x), n)


def _sum(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals), 6) if vals else None


# ------------------------------------------------------------------ sources
SOURCES = ("stacked_month.json", "stacked_net.json", "unit_money.json", "costs.json", "reel_labels.json", "reel_compare.json",
           "face_gemini.json", "reel_observations.json", "apify_usage.json", "rv_upscale.json", FIN_NAME,
           "job_starter.json")     # money2-1202 C-MN03: the one Higgsfield credit cap (the job starter's)
LOGS = ("gemini_fallback_log.jsonl", "asr_hosted_log.jsonl", "higgsfield_ledger_mirror.jsonl",
        "whale_log.jsonl",         # money2-1202 C-MN04: R-WHALE-LOG, his hand log of whale sales on the other platform
        "gemini_spend.jsonl",      # wrapup-1202 C-MN13: every production Google call with caller + cost (clients/gemini_route)
        "gemini_test_spend.jsonl")  # wrapup-1202 C-MN13: Gemini test runs (answer-key scoring, posmap), shown apart
GEMINI_CALLERS = (("reel_labels", "Reel labels"), ("reel_compare", "Source compare"), ("face_gemini", "Face and body check"),
                  ("reel_flaws", "Glitch check"), ("reel_vars", "Variables card"), ("reel_director", "Smart prompter"),
                  ("us_fit", "US-fit read (code)"), ("usfit", "US-fit read (code)"), ("reel_observ", "Reel observations"))


def _caller_name(caller) -> str:
    c = str(caller or "")
    return next((name for key, name in GEMINI_CALLERS if c.startswith(key)), c.split(".")[0] or "caller not named")


def _ts(at):
    try:
        if isinstance(at, (int, float)):
            return datetime.fromtimestamp(float(at), timezone.utc)
        d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


SPEND_SNAPSHOT = Path("/var/lib/hfm-spend/caps.json")   # lights3-1202 C-MN15: core/spend_caps writes it every minute (root)


def load_sources(now: datetime, state: Path | None = None) -> dict:
    """Read every source once (read only). A missing file is None (a .jsonl log not written yet is [])."""
    live = state is None or Path(state).resolve() == STATE.resolve()
    snap = SPEND_SNAPSHOT if live else Path(state) / "caps.json"   # tests: the snapshot sits in their temp state
    state = Path(state or STATE)
    src = {n: _load(state / n) for n in SOURCES}
    src["spend_snapshot"] = _load(snap)   # lights3-1202 C-MN15: the one Higgsfield credit source (bridge reports, UTC)
    src["face_gemini.json.exists"] = (state / "face_gemini.json").exists()
    for n in LOGS:
        src[n] = _rows(state / n)
    return src


# ------------------------------------------------------------------ revenue
def revenue(src: dict, month: str, now: datetime) -> dict:
    sm = src.get("stacked_month.json") if isinstance(src.get("stacked_month.json"), dict) else None
    m = ((sm or {}).get("months") or {}).get(month) if sm else None
    net = _num((m or {}).get("net")) if isinstance(m, dict) else None
    sn = src.get("stacked_net.json") if isinstance(src.get("stacked_net.json"), dict) else None
    tg = None
    if sn:
        ids = set(TELEGRAM_IDS) | {str(r.get("account_id")) for r in sn.get("by_account") or []
                                   if isinstance(r, dict) and "telegram" in str(r.get("account") or r.get("account_id") or "").lower()}
        try:
            import unit_money as UM
            blk = UM._month_block(sn, month)     # read-and-empty month = 0, month the read has not reached = None
        except Exception:  # noqa: BLE001
            blk = None
        if isinstance(blk, dict):
            tg = round(sum(_num(v) or 0.0 for k, v in (blk.get("by_account") or {}).items() if k in ids), 2)
    pace = _num(((sm or {}).get("rolling_30d") or {}).get("net"))
    wl = src.get("whale_log.jsonl")
    if wl is None:
        off = {"usd": None, "rows": None}
    else:
        gone = {r.get("removes") for r in wl if r.get("kind") == "removal"}
        mine = [r for r in wl if r.get("kind") == "sale" and r.get("id") not in gone and str(r.get("date") or "").startswith(month)]
        off = {"usd": round(sum(_num(r.get("usd")) or 0.0 for r in mine), 2), "rows": len(mine)}
    return {"net": _r(net), "sales": (m or {}).get("count") if isinstance(m, dict) else None,
            "read_ict": (sm or {}).get("read_ict"), "read_at": (sm or {}).get("read_at"),
            "source": "Stacked, calendar month, Thai time (state/stacked_month.json, the Goals banner number)",
            "telegram_channel": {"net": tg, "label": "estimate: Stacked sales traced to the Telegram channel link (signup or click day), "
                                                     "already inside NET, not added on top; chat sales on Telegram go to the link the fan "
                                                     "joined through"},
            "last_30_days_net": _r(pace),
            "off_platform_whales": {**off, "label": "whale sales on the other platform, from your log (R-WHALE-LOG): not in NET, "
                                                    "shown beside it so NET can be checked against the real money",
                                    "source": "state/whale_log.jsonl (python -m core.whale_log add ...)"}}


# ------------------------------------------------------------------ costs
def fixed(src: dict) -> dict:
    c = src.get("costs.json")
    if not isinstance(c, dict):
        return {"rows": [], "total": None, "source": "state/costs.json", "missing": "state/costs.json not read"}
    rows = []
    for i in c.get("items") or []:
        if not isinstance(i, dict) or str(i.get("name") or "") == LABELS_ITEM:
            continue
        rows.append({"name": str(i.get("name") or ""), "usd": _r(_num(i.get("usd_month"))), "kind": i.get("kind") or "tools"})
    for u in c.get("unknown_items") or []:
        if isinstance(u, dict) and u.get("name"):
            rows.append({"name": str(u["name"]), "usd": None, "kind": u.get("kind") or "tools", "note": u.get("note") or "price unknown"})
    return {"rows": rows, "total": _r(_sum(r["usd"] for r in rows)) if rows else 0.0,
            "unknown_price": [r["name"] for r in rows if r["usd"] is None],
            "source": "state/costs.json (the bills list), full monthly price; the label job's own line is counted under Gemini"}


def _row(rid, name, usd, status, how, **kw) -> dict:
    return {"id": rid, "name": name, "usd": None if usd is None else round(float(usd), 6), "status": status, "how": how, **kw}


def _sum_log(rows, month, key="cost_usd", at="at"):
    if rows is None:
        return None
    return round(sum(_num(r.get(key)) or 0.0 for r in rows if _month_of(r.get(at)) == month), 6)


def usage(src: dict, month: str) -> dict:
    out = []
    # Reel generation: unit_money's business spend for the month (its own rule; None = not read)
    um = src.get("unit_money.json")
    mrow = next((m for m in (um or {}).get("months") or [] if isinstance(m, dict) and m.get("month") == month), None) \
        if isinstance(um, dict) else None
    gen = _num(((mrow or {}).get("business") or {}).get("spend")) if mrow else None
    out.append(_row("generation", "Reel generation (factory reports, WaveSpeed ledger)", gen,
                    "logged" if gen is not None else "not logged",
                    "state/unit_money.json: per job the larger of the factory stage reports and the WaveSpeed paid ledger"
                    if gen is not None else "state/unit_money.json has no spend for this month",
                    partial=bool((mrow or {}).get("spend_partial"))))
    # 1080p upscale: direct WaveSpeed runs (not in the paid ledger), estimate per clip
    rv = src.get("rv_upscale.json")
    log = (rv or {}).get("log") if isinstance(rv, dict) else None
    if isinstance(log, list):
        up = round(sum(_num(e.get("cost_usd_est")) or 0.0 for e in log if isinstance(e, dict) and _month_of(e.get("at")) == month), 6)
        first = min((str(e.get("at")) for e in log if isinstance(e, dict) and e.get("at")), default=None)
        part = bool(first and len(log) >= 200 and _month_of(first) == month and not str(first)[8:10] == "01")
        out.append(_row("upscale", "WaveSpeed 1080p upscale", up, "estimate",
                        "state/rv_upscale.json: the store's own estimate per billed run" + ("; the log keeps the last 200 runs and "
                        "starts after the 1st, so this is part of the month" if part else ""), partial=part))
    else:
        out.append(_row("upscale", "WaveSpeed 1080p upscale", None, "not logged", "state/rv_upscale.json not read"))
    # Gemini: the larger of the callers' own records and the OpenRouter fallback log; wrapup-1202 C-MN13: from the first row of
    # state/gemini_spend.jsonl on, that log is the record of Google's side (every caller), plus the fallback answers after it
    glog = src.get("gemini_spend.jsonl")
    start = min((d for d in (_ts(r.get("at")) for r in glog or []) if d), default=None) if glog else None
    before = (lambda at: (_ts(at) is not None and _ts(at) < start)) if start else (lambda at: True)
    sday = start.astimezone(ICT).strftime("%Y-%m-%d") if start else None
    parts = []
    rl = src.get("reel_labels.json")
    lab = round(sum(_num(v) or 0.0 for k, v in ((rl or {}).get("spend") or {}).items() if str(k).startswith(month)
                    and (sday is None or str(k) < sday)), 6) if isinstance(rl, dict) else None
    parts.append({"name": "Reel labels", "usd": lab, "how": "state/reel_labels.json spend (Thai days)"})
    rc = src.get("reel_compare.json")
    cmp_usd, how = None, "state/reel_compare.json not read"
    if isinstance(rc, dict):
        try:
            import face_gemini as FG
            reads = [r for r in (rc.get("reads") or {}).values() if isinstance(r, dict) and isinstance(r.get("usage"), dict)
                     and _month_of(r.get("at")) == month and before(r.get("at"))]
            cmp_usd = round(sum(FG.cost(r["usage"]) for r in reads), 6)
            how = f"{len(reads)} reads in state/reel_compare.json, priced from their tokens by face_gemini.cost (rough)"
        except Exception as exc:  # noqa: BLE001
            how = f"reel_compare reads could not be priced ({type(exc).__name__})"
    parts.append({"name": "Source compare", "usd": cmp_usd, "how": how})
    fgs = src.get("face_gemini.json")
    if isinstance(fgs, dict):
        fg = round(sum(_num(r.get("usd")) or 0.0 for r in (fgs.get("reads") or {}).values()
                       if isinstance(r, dict) and _month_of(r.get("at")) == month and before(r.get("at"))), 6)
        parts.append({"name": "Face check", "usd": fg, "how": "state/face_gemini.json reads"})
    elif not src.get("face_gemini.json.exists"):
        parts.append({"name": "Face check", "usd": 0.0, "how": "no state/face_gemini.json yet: the store is written before every live call"})
    else:
        parts.append({"name": "Face check", "usd": None, "how": "state/face_gemini.json unreadable"})
    ro = src.get("reel_observations.json")
    obs = round(sum(_num(r.get("cost_usd")) or 0.0 for r in ((ro or {}).get("records") or {}).values()
                    if isinstance(r, dict) and _month_of(r.get("analyzed_at")) == month and before(r.get("analyzed_at"))), 6) \
        if isinstance(ro, dict) else None
    parts.append({"name": "Reel observations", "usd": obs, "how": "state/reel_observations.json cost_usd"})
    callers = _sum(p["usd"] for p in parts)
    fbrows = src.get("gemini_fallback_log.jsonl")
    fb = _sum_log([r for r in fbrows if before(r.get("at"))] if fbrows is not None else None, month)
    parts.append({"name": "OpenRouter fallback answers", "usd": fb, "how": "state/gemini_fallback_log.jsonl (Google out of credit)"})
    if lab is None and cmp_usd is None and obs is None:     # no caller store read: Google's side is unknown, never $0
        gem = fb if fb else None
    else:
        gem = max([v for v in (callers, fb) if v is not None], default=None)
    gaps = [p["name"] for p in parts if p["usd"] is None]
    how = "the larger of the callers' own records and the OpenRouter fallback log (both see the same fallback answers)"
    if start:   # wrapup-1202 C-MN13: Google's side from the spend log (every caller), the fallback answers after it on top
        pre, gparts = gem, [{**p, "name": p["name"] + " (before the spend log)"} for p in parts]
        mine = [r for r in glog if _month_of(r.get("at")) == month]
        by: dict = {}
        for r in mine:
            k = _caller_name(r.get("caller"))
            by[k] = by.get(k, 0.0) + (_num(r.get("cost_usd")) or 0.0)
        for k in sorted(by, key=lambda x: -by[x]):
            gparts.append({"name": k, "usd": round(by[k], 6), "how": "state/gemini_spend.jsonl (Google, per call)",
                           "calls": sum(1 for r in mine if _caller_name(r.get("caller")) == k)})
        fb_after = _sum_log([r for r in fbrows if not before(r.get("at"))] if fbrows is not None else None, month)
        gparts.append({"name": "OpenRouter fallback answers (after the spend log started)", "usd": fb_after,
                       "how": "state/gemini_fallback_log.jsonl"})
        google = round(sum(by.values()), 6)
        gem = _sum([pre if start.astimezone(ICT).strftime("%Y-%m") == month else 0.0, google, fb_after])
        parts = gparts
        how = (f"Google calls from state/gemini_spend.jsonl (every caller, since {start.astimezone(ICT).strftime('%b %d %H:%M')} ICT) "
               "+ OpenRouter fallback answers after that; before it, the larger of the callers' own records and the fallback log")
        gaps = [p["name"] for p in parts if p["usd"] is None and "before the spend log" not in p["name"]]
        if pre is None and start.astimezone(ICT).strftime("%Y-%m") == month:   # the month began before the log: unknown part
            gaps.append("callers before the spend log")
    out.append(_row("gemini", "Gemini (Google, OpenRouter fallback)", gem, "logged" if gem is not None else "not logged",
                    how, parts=[{**p, "usd": _r(p["usd"], 4)} for p in parts], partial=bool(gaps)))
    tl = src.get("gemini_test_spend.jsonl")   # wrapup-1202 C-MN13: test runs (gemini_route test pass), their own line
    if tl is None:
        out.append(_row("gemini_test", "Gemini test runs (scoring, shown apart)", None, "not logged",
                        "state/gemini_test_spend.jsonl unreadable"))
    else:
        runs: dict = {}
        for r in tl:
            if _month_of(r.get("at")) == month:
                k = str(r.get("run") or "run not named")
                runs[k] = runs.get(k, 0.0) + (_num(r.get("cost_usd")) or 0.0)
        out.append(_row("gemini_test", "Gemini test runs (scoring, shown apart)", round(sum(runs.values()), 6), "logged",
                        "state/gemini_test_spend.jsonl: answer-key scoring and other capped test runs, not production",
                        parts=[{"name": k, "usd": _r(v, 4)} for k, v in sorted(runs.items(), key=lambda kv: -kv[1])]))
    sp = _sum_log(src.get("asr_hosted_log.jsonl"), month)
    out.append(_row("speech", "OpenRouter speech (Whisper)", sp, "logged" if sp is not None else "not logged",
                    "state/asr_hosted_log.jsonl"))
    ap = src.get("apify_usage.json")
    apu = round(sum(_num((v or {}).get("usd")) or 0.0 for k, v in ((ap or {}).get("days") or {}).items()
                    if str(k).startswith(month) and isinstance(v, dict)), 6) if isinstance(ap, dict) else None
    out.append(_row("apify", "Apify (scrapes)", apu, "logged" if apu is not None else "not logged",
                    "state/apify_usage.json days (as the log keys them)" if apu is not None else "state/apify_usage.json not read"))
    # lights3-1202 C-MN15: ONE credit source for the P&L, the spend snapshot and the job starter: the bridge job stage reports, UTC
    # month, as core/spend_caps counts them into the spend snapshot. A snapshot of another month (the first hours of an ICT month are
    # still last month in UTC) or none = not read, never a number from another month or source.
    snap = src.get("spend_snapshot") if isinstance(src.get("spend_snapshot"), dict) else {}
    hfs = snap.get("higgsfield") if isinstance(snap.get("higgsfield"), dict) else {}
    cr = _num(hfs.get("month_credits")) if str(snap.get("at") or "")[:7] == month and not hfs.get("error") else None
    js = src.get("job_starter.json") if isinstance(src.get("job_starter.json"), dict) else {}
    capm = js.get("monthly_credit_limit")
    capm = capm if isinstance(capm, (int, float)) and not isinstance(capm, bool) and capm > 0 else None
    out.append(_row("higgsfield", "Higgsfield (renders)", None, "in a plan",
                    "credits used this UTC month (bridge job reports, the spend snapshot: the one source the job starter reads too) "
                    "against the job starter's monthly credit cap "
                    "(state/job_starter.json, the one credit cap); paid by the plan on the bills list, no $ per credit on record",
                    credits=None if cr is None else round(cr, 2), cap_month=capm,
                    cap_month_pct=None if cr is None or not capm else round(100 * cr / capm, 1)))
    out.append(_row("chat_ai", "HoleAI chat AI (the chatbot's model calls)", None, "not logged",
                    "billed by OpenRouter; the cost sits in the chat app's own database, which this job never opens"))
    total = _sum(r["usd"] for r in out)
    return {"rows": out, "total": _r(total, 4),
            "not_logged": [r["name"] for r in out if r["status"] == "not logged"],
            "partial": [r["name"] for r in out if r.get("partial")],
            "note": "usage is a floor: services marked not logged or partial are missing from it"}


# ------------------------------------------------------------------ per model
def models(src: dict, month: str) -> dict:
    um = src.get("unit_money.json")
    m = next((x for x in (um or {}).get("months") or [] if isinstance(x, dict) and x.get("month") == month), None) \
        if isinstance(um, dict) else None
    if not m:
        return {"rows": [], "missing": "state/unit_money.json has no line for this month"}
    keep = ("name", "net", "spend", "net_minus_spend")
    return {"rows": [{k: r.get(k) for k in keep} for r in m.get("models") or [] if isinstance(r, dict)],
            "not_traced": {k: (m.get("not_traced") or {}).get(k) for k in keep[1:]},
            "built_at": um.get("built_at"),
            "rule": "state/unit_money.json: a model's NET = her accounts' traced NET; spend = generation $; fixed bills are never split"}


# ------------------------------------------------------------------ runway (owner input)
def _fin_num(fin: dict, path: tuple, problems: list, what: str, minimum: float = 0.0):
    v = fin
    for k in path:
        v = v.get(k) if isinstance(v, dict) else None
    n = _num(v)
    if n is None or n < minimum:
        problems.append(f"{what} ({'.'.join(path)}) is not a number of at least {minimum:g}: left out")
        return None
    return n


def runway(fin, month: str, net_so_far, fixed_total, usage_est, pace) -> dict:
    if not isinstance(fin, dict):
        return {"missing": f"state/{FIN_NAME} not found or unreadable: run python -m core.owner_pnl seed, then edit it",
                "break_even_net": None, "clear_card_net": None, "runway_months": None, "money_out": {"total": None}}
    pr: list = []
    rate = _fin_num(fin, ("vnd_per_usd", "value"), pr, "VND per USD", 1000)
    cash = _fin_num(fin, ("cash_usd", "value"), pr, "cash")
    personal = _fin_num(fin, ("personal_usd_month", "value"), pr, "personal rent and food")
    bal = _fin_num(fin, ("card", "balance_usd"), pr, "card balance")
    left = _fin_num(fin, ("card", "installments_left"), pr, "card installments left")
    inst = None if bal is None or left is None else (bal / left if left >= 1 else 0.0)
    owed = _fin_num(fin, ("landlord", "owed_vnd"), pr, "landlord owed")
    land = None
    ll = fin.get("landlord") if isinstance(fin.get("landlord"), dict) else {}
    if owed == 0:
        land = 0.0
    elif ll.get("paying_month") == month:
        pay = _fin_num(fin, ("landlord", "paying_vnd"), pr, "landlord payment")
        land = None if pay is None or rate is None else min(pay, owed if owed is not None else pay) / rate
    else:   # a payment is a plan he sets per month: none set for this month = none planned, said out loud
        land = 0.0
        pr.append(f"landlord: no payment set for {month} (set landlord.paying_month and paying_vnd, or owed_vnd 0): counted as $0")
    parts = {"personal": personal, "card_installment": inst, "landlord": land, "business_fixed": fixed_total,
             "business_usage_estimate": usage_est}
    total = None if any(v is None for v in parts.values()) else sum(parts.values())
    clear = None if total is None or bal is None or inst is None else total + max(0.0, bal - inst)
    gap = None if total is None or net_so_far is None else total - net_so_far
    burn = None if total is None or pace is None else total - pace
    months, note = None, ""
    if burn is not None and cash is not None:
        if burn > 0:
            months = cash / burn
            note = (f"cash / (money out - last 30 days NET): about {months:.1f} months at this pace, if every month costs what "
                    f"this one does (card installment and landlord payment included; rough)")
        else:
            note = "cash does not shrink at this pace: the last 30 days of NET cover this month's money out"
    else:
        note = "not worked out: a line above is missing"
    told = _num((fin.get("debt_total_usd") or {}).get("value")) if isinstance(fin.get("debt_total_usd"), dict) else None
    items = None if bal is None or owed is None or rate is None else bal + owed / rate
    debt = {"told_total_usd": told, "items_usd": _r(items),
            "note": (f"card + landlord at the fixed rate = ${items:,.2f}, ${items - told:+,.2f} against the ${told:,.0f} told"
                     if items is not None and told is not None and abs(items - told) >= 1 else "")}
    return {"as_told": fin.get("as_told"), "updated": fin.get("updated"),
            "vnd_per_usd": {"value": rate, "label": "ASSUMPTION", "note": "one fixed rate, change it in the file"},
            "cash_usd": _r(cash), "debt": debt,
            "money_out": {"total": _r(total), **{k: _r(v) for k, v in parts.items()},
                          "note": "this month: personal + card installment + this month's landlord payment + business fixed (full) "
                                  "+ business usage (month-end estimate; usage so far while under a day of data)"},
            "break_even_net": _r(total), "clear_card_net": _r(clear),
            "gap_to_break_even": _r(gap), "pace_net_30d": _r(pace), "runway_months": _r(months, 1), "runway_note": note,
            "problems": pr}


# ------------------------------------------------------------------ the whole picture (pure)
def build(now: datetime, src: dict) -> dict:
    now = now.astimezone(timezone.utc)
    loc = now.astimezone(ICT)
    month = loc.strftime("%Y-%m")
    start = datetime(loc.year, loc.month, 1, tzinfo=ICT)
    nxt = datetime(loc.year + (loc.month == 12), loc.month % 12 + 1, 1, tzinfo=ICT)
    days = (nxt - start).days
    gone = max(0.0, min(days, (now - start).total_seconds() / 86400))
    rev, fx, us = revenue(src, month, now), fixed(src), usage(src, month)
    net, ft, ut = rev["net"], fx["total"], us["total"]
    so_far = None if net is None or ft is None or ut is None else net - ft - ut
    f = days / gone if gone >= MIN_ELAPSED_D else None
    net_e = None if net is None or f is None else net * f
    use_e = None if f is None or ut is None else ut * f
    prof_e = None if net_e is None or ft is None or use_e is None else net_e - ft - use_e
    line = (f"estimate: NET and usage on a straight line from {gone:.1f} of {days} days, fixed bills in full" if f is not None else
            f"no estimate yet: under a day of data ({gone:.2f} of {days} days); break-even uses usage so far")
    warnings, missing = [], []
    for name, at in (("stacked_month.json", rev.get("read_at")), ("stacked_net.json", (src.get("stacked_net.json") or {}).get("at")
                                                                     if isinstance(src.get("stacked_net.json"), dict) else None),
                     ("unit_money.json", (src.get("unit_money.json") or {}).get("built_at")
                      if isinstance(src.get("unit_money.json"), dict) else None)):
        a = _age_h(at, now)
        if a is None:
            missing.append(f"state/{name}: no read time")
        elif a > STALE_H:
            warnings.append(f"state/{name} is {a} h old (hourly): its numbers may be behind")
    if net is None:
        missing.append(f"state/stacked_month.json has no NET for {month}")
    if ft is None:
        missing.append(fx.get("missing") or "state/costs.json not read")
    rw = runway(src.get(FIN_NAME), month, net, ft, use_e if use_e is not None else ut, _num(rev.get("last_30_days_net")))
    return {"built_at": now.isoformat(timespec="seconds"), "built_ict": loc.strftime("%a %d %b %H:%M ICT"), "month": month,
            "month_label": loc.strftime("%B %Y"), "owner_only": OWNER_ONLY,
            "revenue": rev, "fixed": fx, "usage": us,
            "profit": {"net_so_far": net, "fixed": ft, "usage_so_far": ut, "so_far": _r(so_far),
                       "so_far_note": "NET so far - fixed bills (full month) - usage so far (a floor: see usage.not_logged)",
                       "month_end_estimate": {"net": _r(net_e), "usage": _r(use_e), "fixed": ft, "profit": _r(prof_e),
                                              "days_gone": round(gone, 2), "days_in_month": days, "label": line}},
            "models": models(src, month), "runway": rw, "warnings": warnings, "missing": missing}


# ------------------------------------------------------------------ writes (root, 0600)
def _write_private(path: Path, data: dict) -> None:
    """Atomic 0600 write. state/ is world-writable, so the temp file gets a random name created exclusively (mkstemp: O_EXCL,
    0600): a link planted beside it is never followed; os.replace swaps the name itself, never a link's target."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write(now: datetime | None = None, path: Path | None = None, state: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    state = Path(state or STATE)
    doc = build(now, load_sources(now, state))
    _write_private(Path(path) if path else state / OUT_NAME, doc)
    return doc


def seed(path: Path | None = None, now: datetime | None = None) -> dict:
    """Write Vincent's Dec 1 numbers ONCE. Refused when the file exists: his edits are never overwritten."""
    path = Path(path) if path else STATE / FIN_NAME
    if path.exists():
        raise Refused(f"{path} already exists: edit it by hand; seed never overwrites it")
    now = now or datetime.now(timezone.utc)
    t = AS_TOLD
    doc = {"owner_only": OWNER_ONLY, "as_told": t, "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "by": "core/owner_pnl.py seed (Vincent's own numbers, as told Dec 1 2026)",
           "how_to_update": "change any value and keep the shape; the hourly owner P&L reads it. Business fixed costs are not here: "
                            "they come from state/costs.json.",
           "vnd_per_usd": {"value": VND_PER_USD, "label": "ASSUMPTION",
                           "note": "one fixed rate for every VND amount here; not worked out from the rent figure; change it any time"},
           "cash_usd": {"value": 2300, "note": t},
           "debt_total_usd": {"value": 1700, "note": t},
           "card": {"balance_usd": 1538, "installments_left": 6, "note": f"{t}: paid over 6 monthly installments (about $256 a month); "
                                                                         "lower installments_left and balance_usd as you pay"},
           "personal_usd_month": {"value": 600, "what": "rent and food", "rent_vnd": 9_000_000, "note": t},
           "landlord": {"owed_vnd": 7_000_000, "paying_vnd": 5_000_000, "paying_month": "2026-12",
                        "note": f"{t}: owed 7,000,000 VND, paying 5,000,000 VND this month; set paying_month and paying_vnd each month "
                                "(owed_vnd 0 when cleared)"}}
    _write_private(path, doc)
    return doc


# ------------------------------------------------------------------ the plain summary
def _usd(v, sign=False) -> str:
    if v is None:
        return "not known"
    return (f"{'-' if v < 0 else '+' if sign else ''}${abs(v):,.2f}")


def summary_lines(d: dict) -> list[str]:
    rev, p, us, fx, rw = d["revenue"], d["profit"], d["usage"], d["fixed"], d["runway"]
    e = p["month_end_estimate"]
    tg = rev["telegram_channel"]["net"]
    hf = next((r for r in us["rows"] if r["id"] == "higgsfield"), {})
    L = [f"Owner money, {d['month_label']} (Thai time), built {d['built_ict']}. Vincent only.",
         f"NET so far        {_usd(rev['net'])}  ({rev.get('sales') if rev.get('sales') is not None else '?'} sales; Stacked read "
         f"{rev.get('read_ict') or 'not read'}); of it the Telegram channel {_usd(tg)} (estimate)",
         f"Whale sales on the other platform (your log, not in NET): {_usd(rev['off_platform_whales'].get('usd'))} "
         f"({rev['off_platform_whales'].get('rows') if rev['off_platform_whales'].get('rows') is not None else '?'} rows)",
         f"Costs so far      fixed bills {_usd(fx['total'])} (full month) + usage {_usd(us['total'])}"
         + (f"; not logged: {', '.join(us['not_logged'])}" if us["not_logged"] else "")
         + (f"; part of the month only: {', '.join(us['partial'])}" if us.get("partial") else "")
         + (f"; bills with no price: {', '.join(fx['unknown_price'])}" if fx.get("unknown_price") else ""),
         f"                  Higgsfield credits used this month: "
         f"{'not read' if hf.get('credits') is None else format(hf['credits'], ',.0f')}"
         + (f" of the job starter's {hf['cap_month']:,.0f} a month" if hf.get("cap_month") else " (no credit cap set)")
         + " (the plan's dollars are on the bills list)",
         f"Profit so far     {_usd(p['so_far'])}",
         (f"Month end (estimate, straight line from {e['days_gone']:.1f} of {e['days_in_month']} days): NET {_usd(e['net'])}, "
          f"usage {_usd(e['usage'])}, profit {_usd(e['profit'])}") if e.get("net") is not None or e.get("usage") is not None
         else f"Month end: {e['label']}"]
    for r in d["models"].get("rows") or []:
        L.append(f"  {r.get('name')}: NET {_usd(_num(r.get('net')))}, spend {_usd(_num(r.get('spend')))}, "
                 f"NET minus spend {_usd(_num(r.get('net_minus_spend')))}")
    if rw.get("missing"):
        L.append(f"Runway: {rw['missing']}")
    else:
        mo = rw["money_out"]
        L += [f"Money out this month {_usd(mo['total'])} (personal {_usd(mo['personal'])}, card {_usd(mo['card_installment'])}, "
              f"landlord {_usd(mo['landlord'])}, business fixed {_usd(mo['business_fixed'])}, usage est. "
              f"{_usd(mo['business_usage_estimate'])})",
              f"Break-even NET     {_usd(rw['break_even_net'])}; NET so far is "
              + ("not known" if rw["gap_to_break_even"] is None else
                 f"{_usd(abs(rw['gap_to_break_even']))} {'short' if rw['gap_to_break_even'] > 0 else 'above it'}"),
              f"NET to also clear the card {_usd(rw['clear_card_net'])}",
              f"Cash {_usd(rw['cash_usd'])} ({rw.get('as_told') or 'his file'}); {rw['runway_note']} "
              f"(last 30 days NET {_usd(rw['pace_net_30d'])}; "
              + ("VND per USD not set" if rw["vnd_per_usd"].get("value") is None
                 else f"{rw['vnd_per_usd']['value']:,.0f} VND per USD, assumed") + ")"]
        if rw["debt"].get("note"):
            L.append(f"Check: {rw['debt']['note']}")
        L += [f"Owner input: {x}" for x in rw.get("problems") or []]
    L += [f"Warning: {w}" for w in d.get("warnings") or []] + [f"Missing: {m}" for m in d.get("missing") or []]
    return L


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "show"
    if cmd == "write":
        i = argv.index("--out") if "--out" in argv else -1
        if i >= 0 and i + 1 >= len(argv):
            print("owner_pnl write: --out needs a path")
            return 2
        out = Path(argv[i + 1]) if i >= 0 else None
        d = write(path=out)
        print(f"owner_pnl: {d['month']} written to {out or STATE / OUT_NAME} (0600); {len(d['missing'])} missing, "
              f"{len(d['warnings'])} warnings, {len(d['usage']['not_logged'])} services not logged")   # no money in the journal
        return 0
    if cmd == "seed":
        try:
            seed()
        except Refused as exc:
            print(f"owner_pnl seed: {exc}")
            return 1
        print(f"owner_pnl seed: {STATE / FIN_NAME} written (0600), as told Dec 1 2026")
        return 0
    if cmd == "show":
        now = datetime.now(timezone.utc)
        print("\n".join(summary_lines(build(now, load_sources(now)))))
        return 0
    print(__doc__.splitlines()[-1])
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
