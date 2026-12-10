"""Money views for the hole.fm dashboard (PC Claude 2026-11-07). READ-ONLY: never writes a file, never changes money data, caps or rules.

Why: the Nov 7 gap review found no screen for money out (spend vs the R-SPEND caps) and none for fans (whales, renewals,
Instagram buyers), although the data exists. Vincent: "use /ui-ux-pro-max". Page: #money/spend and #money/fans (hf-money.js/.css),
plus a compact Spend tile beside NET on Conquer CEO.

spend(): money out against R-SPEND ($50 a day, $200 a month, $30 a job), by service, by UTC day this month, per finished Reel, and
         profit = NET (R-NET: Stacked calendar month ICT, the Goals banner number) minus spend; R-RETURNS scale holds.
fans():  new subscribers and first buyers this month, whales (R-WHALE), Instagram buyers (R-IG-BUYER), renewals (R-RENEWAL),
         revenue per active fan per channel.

Sources (read-only):
- caps + cap spend: capcheck.view() over /var/lib/hfm-spend/caps.json = exactly what the bridge job blocker enforces (UTC day/month).
- job stage reports in the dot-bridge queue (variables.cost_usd, deduped like core/money.py v181; higgsfield_credits).
- WaveSpeed paid ledger, /var/lib/hfm-spend/kling.jsonl (Kling MCP credits), state/reel_labels.json (Gemini label spend),
  HoleAI workspace usage + job cost (chat AI model calls), state/costs.json (the owner's monthly bills).
- state/stacked_month.json (NET), state/stacked_net.json, state/stacked_fans.json, the Stacked read helper /net_ledger (fan ids are
  hashed by the helper; one ~2 s call, cached 10 min), HoleAI's Stacked fan lists (the Whales list size), state/scale_holds.json.
A missing input is None and the page shows it grey as "not tracked" (R-TRACKER). Nothing is estimated or invented."""
from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = ROOT / "state"
ICT = ZoneInfo("Asia/Bangkok")
BRIDGE_DB = Path("/var/lib/dot-bridge/queue.sqlite")
PAID_LEDGER = Path("/var/lib/hole-mcp/production-workflow/paid-ledger.sqlite")
KLING_LEDGER = Path("/var/lib/hfm-spend/kling.jsonl")
HOLEAI_DB = Path("/opt/holeai/data/workspace.sqlite")
HELPER = "http://127.0.0.1:8798/net_ledger"
TOKEN = Path("/opt/hole-mcp/private/stacked-read.token")
CAPS = {"day": 50.0, "month": 200.0, "job": 30.0}          # R-SPEND (shown when the live snapshot is missing; never enforced here)
WHALE_USD = 200.0                                            # R-WHALE
IG_SHARE = 0.5                                               # R-IG-BUYER
RENEWAL_DAYS = 30                                            # R-RENEWAL / R-CAPACITY (first paying cohort 30 days old)
TERMINAL = {"done", "accepted", "rejected", "failed"}
TEST_TIERS = {"test"}
SPEND_TTL, FANS_TTL = 60, 600
_lock = threading.Lock()
_cache: dict = {}
_building: set = set()


# ---------------------------------------------------------------------------------------------------------------- helpers
def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):     # e.g. "UNVERIFIED (226 Kling credits)": no USD to count
        return 0.0


def _ts(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _ro(p: Path):
    return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=3)


def _r(x, n=2):
    return None if x is None else round(float(x), n)


def _ict(d: datetime) -> str:
    return d.astimezone(ICT).strftime("%a %d %b %H:%M ICT")


def _channel(acct: str) -> str:
    a = str(acct or "")
    if a.startswith("ig_"):
        return "Instagram"
    if a.startswith(("facebook_", "bonus_fa_", "fb_")):
        return "Facebook"
    if "telegram" in a:
        return "Telegram"
    if "snap" in a:
        return "Snapchat"
    return "Other"


def _cached(key: str, ttl: int, fn):
    """Serve a fresh copy; past ttl serve the stale copy at once and rebuild in the background (one build at a time)."""
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        busy = key in _building
        if hit and not busy:
            _building.add(key)
    if hit:
        if not busy:
            def bg():
                try:
                    v = fn()
                    with _lock:
                        _cache[key] = (time.time(), v)
                except Exception:  # noqa: BLE001  keep the stale copy
                    pass
                finally:
                    with _lock:
                        _building.discard(key)
            threading.Thread(target=bg, name=f"money-{key}", daemon=True).start()
        return hit[1]
    v = fn()
    with _lock:
        _cache[key] = (time.time(), v)
    return v


# ---------------------------------------------------------------------------------------------------------------- spend
def _capcheck():
    try:
        sys.path.insert(0, "/usr/local/lib/hfm-spend")
        import capcheck as C  # noqa: PLC0415
        return C
    except Exception:  # noqa: BLE001
        return None


def _charges(since: float) -> tuple[list[dict] | None, list[dict]]:
    """$ charges from the bridge stage reports since a unix time, one charge counted once (core/money.py v181 rule), and the
    Higgsfield credit charges (higgsfield_credits, deduped by the Higgsfield job id)."""
    if not BRIDGE_DB.is_file():
        return None, []
    try:
        db = _ro(BRIDGE_DB)
        rows = db.execute("SELECT job_id, ts, data FROM events WHERE kind = 'stage' AND ts >= ? ORDER BY id", (since,)).fetchall()
        db.close()
    except sqlite3.Error:
        return None, []
    pending, out, hf, seen_hf = {}, [], [], set()

    def charge(job, ts, cu, v, stage):
        eng = str(v.get("engine") or v.get("model") or "").lower()
        return {"job": job, "ts": ts, "usd": cu, "stage": stage, "provider": str(v.get("provider") or "").lower() or None,
                "kling": bool(v.get("kling_credits") or "kling" in eng)}
    for job, ts, data in rows:
        try:
            d = json.loads(data)
            v = d.get("variables") or {}
        except (TypeError, ValueError):
            continue
        if not isinstance(d, dict) or not isinstance(v, dict):
            continue
        stage, status = d.get("stage"), d.get("status")
        if v.get("higgsfield_credits") not in (None, ""):
            k = v.get("higgsfield_job_id") or (job, stage, d.get("ec") or d.get("reel"), str(v.get("higgsfield_credits")))
            if k not in seen_hf:
                seen_hf.add(k)
                hf.append({"job": job, "ts": ts, "credits": _f(v.get("higgsfield_credits")), "model": v.get("model")})
        if stage == "final_qa":
            continue
        cu = _f(v.get("cost_usd"))
        if not cu:
            continue
        key = (job, stage, d.get("ec") or d.get("reel"))
        if status == "generating":
            pending.setdefault(key, []).append((cu, ts, v))
            continue
        if status in TERMINAL:
            waiting = pending.get(key) or []
            for i, (p, _, _) in enumerate(waiting):
                if abs(p - cu) < 1e-9:
                    waiting.pop(i)
                    break
            out.append(charge(job, ts, cu, v, stage))
    for (job, stage, _), waiting in pending.items():
        for cu, ts, v in waiting:
            out.append(charge(job, ts, cu, v, stage))
    return out, hf


def _ledger_days(month: str) -> dict | None:
    if not PAID_LEDGER.is_file():
        return None
    try:
        db = _ro(PAID_LEDGER)
        rows = db.execute("SELECT substr(created_at,1,10), COALESCE(SUM(price_micros),0), COUNT(*) FROM runs WHERE substr(created_at,1,7)=? "
                          "AND status NOT IN ('failed','error','cancelled') GROUP BY 1", (month,)).fetchall()
        db.close()
    except sqlite3.Error:
        return None
    return {d: {"usd": round(int(m) / 1e6, 4), "runs": n} for d, m, n in rows}


def _kling_days(month: str, usd_per_credit: float) -> dict:
    out = defaultdict(lambda: {"credits": 0.0, "usd": 0.0})
    try:
        lines = KLING_LEDGER.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        t = str(r.get("t") or "")
        if r.get("kind") == "charge" and t.startswith(month):
            out[t[:10]]["credits"] += _f(r.get("credits"))
            out[t[:10]]["usd"] += _f(r.get("credits")) * usd_per_credit
    return dict(out)


def _chat_ai_days(m0: datetime) -> dict | None:
    """HoleAI's model-call cost (OpenRouter USD on its usage + job records), by UTC day since the month start."""
    if not HOLEAI_DB.is_file():
        return None
    try:
        db = _ro(HOLEAI_DB)
        rows = db.execute("SELECT date(json_extract(data,'$.createdAt')/1000,'unixepoch'), SUM(json_extract(data,'$.cost')), COUNT(*) "
                          "FROM records WHERE kind IN ('job','usage') AND json_extract(data,'$.createdAt') >= ? GROUP BY 1",
                          (int(m0.timestamp() * 1000),)).fetchall()
        db.close()
    except sqlite3.Error:
        return None
    return {d: {"usd": float(s or 0), "calls": n} for d, s, n in rows if d}


def _finished_reels(since: float) -> list[dict] | None:
    """Reel jobs (a job with Reel cards) that completed since a unix time; image / Story jobs are not Reels."""
    if not BRIDGE_DB.is_file():
        return None
    try:
        db = _ro(BRIDGE_DB)
        rows = db.execute("SELECT job_id, updated_at, json_array_length(json_extract(payload,'$.reel_cards')) FROM jobs "
                          "WHERE state = 'completed' AND updated_at >= ?", (since,)).fetchall()
        db.close()
    except sqlite3.Error:
        return None
    return [{"job": j, "at": u, "reels": int(n or 0)} for j, u, n in rows if n]


def _jsonl(p: Path) -> list | None:
    """Rows of a JSON-lines log; None = the file is missing or unreadable (never an empty month)."""
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    out = []
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


LABELS_ITEM = "Gemini labels (Sourcing, month to date)"   # core/reel_labels.COST_ITEM: label usage on the bills list


def _gemini_month(month: str) -> dict:
    """wrapup2-1202 WR-2: Gemini spend per UTC day (the caps' day) from the ONE spend log, state/gemini_spend.jsonl (every production
    Google call with its caller and cost, written by clients/gemini_route; the $5 a day cap and the owner P&L read it too), plus the
    OpenRouter fallback answers (state/gemini_fallback_log.jsonl), the same sum as gemini_route.prod_spent_today. Days before the
    log's first day keep the older records: the label runs or the fallback log, the larger per day (both see the same fallback
    answers). No spend log at all = the label runs only, exactly as before."""
    labels = {str(d): _f(x) for d, x in ((_load(STATE / "reel_labels.json", {}) or {}).get("spend") or {}).items()
              if str(d).startswith(month)}
    log = _jsonl(STATE / "gemini_spend.jsonl")
    if not log:
        return {"days": labels, "usd": round(sum(labels.values()), 2), "from_log": False, "partial": False,
                "what": "trend labels on Sourcing Reels", "how": "label runs, month to date (core/reel_labels.py)", "parts": None}
    start = min((str(r.get("at") or "")[:10] for r in log if str(r.get("at") or "")[:4].isdigit()), default=None)
    fb = defaultdict(float)
    for r in _jsonl(STATE / "gemini_fallback_log.jsonl") or []:
        d = str(r.get("at") or "")[:10]
        if d.startswith(month):
            fb[d] += _f(r.get("cost_usd"))
    days, by, calls = defaultdict(float), defaultdict(float), defaultdict(int)
    for r in log:
        d = str(r.get("at") or "")[:10]
        if not d.startswith(month) or (start and d < start):
            continue
        name = str(r.get("caller") or "").split(".")[0].replace("_", " ").strip().capitalize() or "Caller not named"
        days[d] += _f(r.get("cost_usd"))
        by[name] += _f(r.get("cost_usd"))
        calls[name] += 1
    pre = 0.0
    for d in sorted(set(labels) | set(fb)):
        if start and d < start:
            v = max(labels.get(d, 0.0), fb.get(d, 0.0))
            days[d] += v
            pre += v
        else:
            days[d] += fb.get(d, 0.0)
    parts = [{"name": k, "usd": round(by[k], 4), "calls": calls[k], "how": "state/gemini_spend.jsonl (Google, per call)"}
             for k in sorted(by, key=lambda x: -by[x])]
    parts.append({"name": "OpenRouter fallback answers", "usd": round(sum(v for d, v in fb.items() if not start or d >= start), 4),
                  "how": "state/gemini_fallback_log.jsonl (Google could not answer)"})
    if pre:
        parts.append({"name": "Before the spend log (label runs or fallback, the larger per day)", "usd": round(pre, 4),
                      "how": "state/reel_labels.json spend / state/gemini_fallback_log.jsonl"})
    return {"days": dict(days), "usd": round(sum(days.values()), 2), "from_log": True,
            "partial": bool(start and start[:7] == month),   # the month began before the log: its first hours are a floor
            "what": "every Gemini call: labels, source compare, face and glitch checks, variables cards, the smart prompter",
            "how": f"every caller, per call, from state/gemini_spend.jsonl (the log the $5 a day cap reads, since {start} UTC) "
                   "+ the OpenRouter fallback answers; days before it: the label runs or the fallback log, the larger",
            "parts": parts}


def _net_month(now: datetime) -> dict:
    """R-NET: the Stacked calendar-month NET (ICT) the Goals banner shows (core/stacked_month.py)."""
    sm = _load(STATE / "stacked_month.json", {})
    key = now.astimezone(ICT).strftime("%Y-%m")
    m = (sm.get("months") or {}).get(key) or {}
    if m.get("net") is None:
        return {"net": None, "label": f"NET {now.astimezone(ICT).strftime('%b %Y')}", "read": None, "why": "Stacked month read missing"}
    return {"net": round(float(m["net"]), 2), "label": f"NET {now.astimezone(ICT).strftime('%b %Y')}", "read": m.get("read_ict"),
            "sales": m.get("count"), "by_type": m.get("by_type") or {}, "source": "Stacked, calendar month, ICT (the Goals banner number)"}


def build_spend(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    m0 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    d0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    C = _capcheck()
    v = C.view(now) if C else None
    snap = (C.snapshot() if C else None) or {}
    caps = (snap.get("caps") or {}) if snap else {}
    usd_per_credit = float(getattr(C, "KLING_USD_PER_CREDIT", 0.01)) if C else 0.01
    charges, hf = _charges(m0.timestamp())
    ledger = _ledger_days(month)
    kling = _kling_days(month, usd_per_credit)
    gem = _gemini_month(month)   # wrapup2-1202 WR-2: every caller, from the one spend log
    gem_days = gem["days"]
    chat = _chat_ai_days(m0)
    reels = _finished_reels(m0.timestamp())

    # per UTC day (the caps' day): the same "larger of" rule the cap check uses = max(job reports, WaveSpeed ledger + Kling)
    fac_day, jobs = defaultdict(float), defaultdict(lambda: {"usd": 0.0, "first": None, "hf_credits": 0.0})
    fac_month = fac_kling = 0.0
    for c in charges or []:
        day = datetime.fromtimestamp(c["ts"], timezone.utc).strftime("%Y-%m-%d")
        fac_day[day] += c["usd"]
        fac_month += c["usd"]
        fac_kling += c["usd"] if c["kling"] else 0.0
        j = jobs[c["job"]]
        j["usd"] += c["usd"]
        j["first"] = min(filter(None, [j["first"], c["ts"]]))
    hf_month = sum(h["credits"] for h in hf)
    hf_jobs = defaultdict(float)
    for h in hf:
        hf_jobs[h["job"]] += h["credits"]
        jobs[h["job"]]["hf_credits"] += h["credits"]
        jobs[h["job"]]["first"] = min(filter(None, [jobs[h["job"]]["first"], h["ts"]]))
    hf_usd_reported = round(sum(c["usd"] for c in charges or [] if c["provider"] == "higgsfield"), 2)
    days = []
    for i in range((d0 - m0).days + 1):
        dd = (m0 + timedelta(days=i)).strftime("%Y-%m-%d")
        led = (ledger or {}).get(dd, {}).get("usd", 0.0)
        kl = kling.get(dd, {}).get("usd", 0.0)
        gen = max(fac_day.get(dd, 0.0), led + kl)
        days.append({"day": dd, "generation": round(gen, 2), "gemini": round(gem_days.get(dd, 0.0), 2),
                     "chat_ai": round((chat or {}).get(dd, {}).get("usd", 0.0), 2), "today": dd == d0.strftime("%Y-%m-%d")})
    led_month = round(sum(x["usd"] for x in (ledger or {}).values()), 2) if ledger is not None else None
    kl_month = sum(x["usd"] for x in kling.values())
    kl_credits = sum(x["credits"] for x in kling.values())
    today_cap = _r(v["today_usd"]) if v else _r(max(fac_day.get(d0.strftime("%Y-%m-%d"), 0.0),
                                                    (ledger or {}).get(d0.strftime("%Y-%m-%d"), {}).get("usd", 0.0)))
    month_cap = _r(v["month_usd"]) if v else _r(max(fac_month, (led_month or 0.0) + kl_month))
    big = max(jobs.items(), key=lambda kv: kv[1]["usd"], default=None)
    big_hf = max(jobs.items(), key=lambda kv: kv[1]["hf_credits"], default=None)
    blocked = C.reasons(v, jobs_today=snap.get("jobs_today"), new_job=True) if C else ["cap check module missing"]
    cap = {
        "day": {"used": today_cap, "cap": float(caps.get("daily_usd") or CAPS["day"]), "label": f"today (UTC {d0.strftime('%b %d')})"},
        "month": {"used": month_cap, "cap": float(caps.get("monthly_usd") or CAPS["month"]), "label": f"{now.strftime('%B')} (UTC month)"},
        "job": {"used": _r(big[1]["usd"]) if big and big[1]["usd"] else 0.0, "cap": CAPS["job"],
                "job_id": big[0] if big and big[1]["usd"] else None,
                "when": _ict(datetime.fromtimestamp(big[1]["first"], timezone.utc)) if big and big[1]["first"] and big[1]["usd"] else None,
                "hf_credits": round(big[1]["hf_credits"], 2) if big else 0.0, "jobs_counted": sum(1 for j in jobs.values() if j["usd"]),
                "label": "largest job this month"},
        "jobs_today": snap.get("jobs_today"), "jobs_cap": caps.get("jobs_per_day"),
        "new_jobs": "allowed" if not blocked else "refused", "blocked": blocked,
        "live": v is not None, "snapshot_at": snap.get("at"),
        "how": "The same numbers the bridge job blocker uses (/var/lib/hfm-spend/caps.json, every minute): the larger of the job "
               "reports and the WaveSpeed bill + Kling credits. Days and months are UTC, like the blocker.",
    }
    # services (this month)
    bills = (_load(STATE / "costs.json", {}) or {}).get("items") or []
    bills_total = round(sum(_f(b.get("usd_month")) for b in bills), 2)
    gem_month = gem["usd"]
    chat_month = round(sum(x["usd"] for x in chat.values()), 4) if chat is not None else None
    services = [
        {"id": "higgsfield", "name": "Higgsfield", "what": "first frames + Reel videos", "usd": None,
         "amount": f"{hf_month:,.2f} credits" if hf else "0 credits", "status": "not_tracked",
         "how": f"credits from {len(hf_jobs)} job{'s' if len(hf_jobs) != 1 else ''}' reports; the plan's price per credit is not on record, "
                f"so its $ is not counted" + (f" (jobs also wrote ${hf_usd_reported:.2f} on some Higgsfield steps, counted in Reel generation)"
                                             if hf_usd_reported else "")},
        {"id": "wavespeed", "name": "WaveSpeed", "what": "image edits, 1080p upscale, fallback", "usd": led_month,
         "status": "tracked" if led_month is not None else "not_tracked",
         "how": f"billed runs ({sum(x['runs'] for x in (ledger or {}).values())}) in the paid ledger" if ledger is not None else "paid ledger unreadable"},
        {"id": "gemini", "name": "Gemini", "what": gem["what"], "usd": gem_month, "status": "tracked", "how": gem["how"],
         **({"parts": gem["parts"], "partial": gem["partial"]} if gem["from_log"] else {})},
        {"id": "chat_ai", "name": "HoleAI chat AI", "what": "the AI chatter's model calls", "usd": chat_month,
         "status": "tracked" if chat_month is not None else "not_tracked",
         "how": f"{sum(x['calls'] for x in (chat or {}).values())} model calls (OpenRouter cost in HoleAI)" if chat is not None else "HoleAI database unreadable"},
        {"id": "kling", "name": "Kling", "what": "Reel video (Reels are made on Higgsfield now)", "usd": None, "status": "not_tracked",
         "amount": f"{kl_credits:,.0f} credits" if kl_credits else "no record",
         "how": "the Kling ledger has no entries this month, so any Kling use is not counted; the Kling plan is still on the bills list"
                if not kl_credits else "credits used through the Kling MCP this month; paid by the Kling plan on the bills list"},
    ]
    bill_rows = []
    for b in bills:
        name = str(b.get("name") or "")
        low = name.lower()
        row = {"name": name, "usd": _r(b.get("usd_month")), "kind": b.get("kind") or "tools", "note": None}
        if "gemini" in low:
            row["note"] = ("usage, counted in the Gemini row with every other caller: not added twice" if gem["from_log"] and name == LABELS_ITEM
                           else "kept up to date by the label runs (same money as the Gemini row)")
        elif "grok" in low:
            row["note"] = "Grok is retired (R-NO-GROK, Nov 6) but this bill is still on the list"
        elif "kling" in low:
            row["note"] = "the Kling plan (covers its credits)"
        bill_rows.append(row)
    for u in (_load(STATE / "costs.json", {}) or {}).get("unknown_items") or []:   # bills whose price is not known (never guessed)
        bill_rows.append({"name": str(u.get("name") or ""), "usd": None, "kind": u.get("kind") or "tools", "unknown": True,
                          "note": u.get("note") or "price unknown"})
    not_tracked = [
        {"name": "Higgsfield $", "why": f"{hf_month:,.0f} credits used this month, but no plan price or $ per credit is on record. "
                                         "Add the plan to the bills list (Settings) to count it."},
        {"name": "HoleBot bots (Claude)", "why": "the bots' AI use has no spend record on hole.fm and no line on the bills list."},
    ]
    if not kl_credits:
        not_tracked.append({"name": "Kling", "why": "the Kling ledger is empty, so Kling use (if any) is not counted. Reels are made on Higgsfield."})
    for u in (_load(STATE / "costs.json", {}) or {}).get("unknown_items") or []:
        if u.get("name") and not any(str(u["name"]).lower().split()[0] in x["name"].lower() for x in not_tracked):
            not_tracked.append({"name": str(u["name"]), "why": f"on the bills list with an unknown price{': ' + u['note'] if u.get('note') else ''}."})
    if led_month is None:
        not_tracked.append({"name": "WaveSpeed", "why": "the paid ledger could not be read"})
    if chat_month is None:
        not_tracked.append({"name": "HoleAI chat AI", "why": "the HoleAI database could not be read"})
    # profit (R-NET): NET minus Reel generation (money.py v182: the larger of the job reports without their Kling steps and the
    # WaveSpeed bill; Kling credits are inside the Kling plan) minus the monthly bills minus the chat AI
    gen_profit = round(max(fac_month - fac_kling, led_month or 0.0), 2)
    net = _net_month(now)
    spend_total = round(gen_profit + bills_total + (chat_month or 0.0), 2)
    if gem["from_log"]:   # wrapup2-1202 WR-2: Gemini once, every caller; the label line on the bills list is part of it
        spend_total = round(gen_profit + bills_total - sum(_f(b.get("usd_month")) for b in bills if b.get("name") == LABELS_ITEM)
                            + gem_month + (chat_month or 0.0), 2)
    profit = round(net["net"] - spend_total, 2) if net["net"] is not None else None
    n_reels = sum(r["reels"] for r in reels or [])
    holds = _load(STATE / "scale_holds.json", {}) or {}
    return {
        "at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": _ict(now), "month": month, "month_label": now.astimezone(ICT).strftime("%B %Y"),
        "caps": cap, "days": days, "services": services, "bills": {"items": bill_rows, "total": bills_total},
        "not_tracked": not_tracked,
        "coverage": {"floor": True, "untracked": [x["name"] for x in not_tracked],
                     "note": f"Spend on this page is a floor, not the full cost: {', '.join(x['name'] for x in not_tracked)} "
                             f"{'are' if len(not_tracked) > 1 else 'is'} not in it, so real spend is higher and real profit lower. "
                             f"The caps can't see Higgsfield either: its {hf_month:,.0f} credits have no $ price."},
        "reels": {"finished": n_reels if reels is not None else None, "jobs": len(reels or []),
                  "cost_per_reel": round(gen_profit / n_reels, 2) if n_reels else None,
                  "hf_credits_per_reel": round(hf_month / n_reels, 1) if n_reels and hf else None,
                  "how": "Reel jobs completed this UTC month; $ = Reel generation only (Higgsfield credits are not priced)"},
        "profit": {"net": net, "generation": gen_profit, "bills": bills_total, "chat_ai": chat_month, "spend": spend_total, "profit": profit,
                   **({"gemini": gem_month} if gem["from_log"] else {}),
                   "how": "NET this month minus: Reel generation so far, the monthly bills (full monthly prices) and the chat AI. "
                          "Kling credits are inside the Kling plan, so they are not added twice."
                          + (" Gemini counts once, every caller from its spend log (its label line on the bills list is part of it)."
                             if gem["from_log"] else "")},
        "returns": {"holds": [{"cluster": k, **(x if isinstance(x, dict) else {"note": str(x)})} for k, x in (holds.get("clusters") or {}).items()],
                    "read": holds.get("at"), "rule": "R-RETURNS: a Production cluster whose extra Reels return less traced NET than their job "
                                                       "cost for 2 weeks running holds its scaling; two paying weeks lift the hold."},
        "higgsfield": {"credits": round(hf_month, 2), "jobs": len(hf_jobs),
                       "largest": {"job": big_hf[0], "credits": round(big_hf[1]["hf_credits"], 2)} if big_hf and big_hf[1]["hf_credits"] else None},
        "rules": {"R-SPEND": "Spend caps: $50 a day, $200 a month, $30 a job. Job budgets change only through the COS.",
                  "R-NET": "NET = Stacked, calendar month, ICT, the number hole.fm shows (Goals banner)."},
    }


# ---------------------------------------------------------------------------------------------------------------- fans
def _fetch_ledger() -> dict | None:
    try:
        req = urllib.request.Request(HELPER, headers={"x-stacked-read-token": TOKEN.read_text().strip()})
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001  the page says the live read is missing
        return None


def _whales_list_size() -> int | None:
    """Size of the team's 'Whales' fan list as HoleAI last read it from Stacked (the list holds Stacked user ids, which the ledger
    hashes, so names cannot be matched here)."""
    if not HOLEAI_DB.is_file():
        return None
    try:
        db = _ro(HOLEAI_DB)
        rows = db.execute("SELECT data FROM records WHERE kind = 'lists' ORDER BY updated_at DESC LIMIT 25").fetchall()
        db.close()
    except sqlite3.Error:
        return None
    best = None
    for (d,) in rows:
        try:
            items = json.loads(d)
        except ValueError:
            continue
        for it in items if isinstance(items, list) else (items.get("lists") or []):
            if isinstance(it, dict) and str(it.get("name") or "").strip().lower() == "whales":
                best = max(best or 0, int(it.get("count") or 0))
        if best is not None:
            return best
    return best


def build_fans(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    li = now.astimezone(ICT)
    m0 = li.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sn = _load(STATE / "stacked_net.json", {}) or {}
    sf = _load(STATE / "stacked_fans.json", {}) or {}
    data = _fetch_ledger()
    labels = {}
    for ln in sn.get("by_link") or []:
        for aid, an in zip(ln.get("account_ids") or [], ln.get("accounts") or []):
            labels[aid] = an
    for a in sn.get("by_account") or []:
        if a.get("account_id"):
            labels[a["account_id"]] = a.get("account") or labels.get(a["account_id"])
    lm = (_load(STATE / "stacked_link_map.json", {}) or {}).get("links") or {}
    for mp in lm.values():
        if mp.get("owner") and mp.get("label"):
            labels.setdefault(mp["owner"], mp["label"])
    snf = {f["fan"]: f for f in sn.get("fans") or [] if f.get("fan")}
    members, txs, no_buyer = {}, [], []
    if data:
        for c in data.get("creators") or []:
            for m in c.get("members") or []:
                if m.get("fan"):
                    members[m["fan"]] = m
            for t in c.get("transactions") or []:
                (txs if t.get("fan") else no_buyer).append(t)
    test = {fid for fid, m in members.items() if str(m.get("tier") or "").lower() in TEST_TIERS}
    test |= {fid for fid, f in snf.items() if f.get("test_member")}
    by_fan = defaultdict(list)
    for t in txs:
        if t["fan"] not in test:
            by_fan[t["fan"]].append(t)

    def acct_of(fid):
        return (snf.get(fid) or {}).get("account_ids") or {}

    def chan_split(fid):
        out = defaultdict(float)
        for a, s in acct_of(fid).items():
            out[_channel(a)] += float(s or 0)
        tot = sum(out.values())
        if tot < 0.999:
            out["No link"] += 1 - tot
        return dict(out)

    # this month (ICT)
    def in_month(s):
        t = _ts(s)
        return bool(t and t >= m0)
    live = data is not None
    if live:
        new_subs = sorted(fid for fid, m in members.items() if fid not in test and in_month(m.get("joinedAt")))
        first = {fid: min(_ts(t["at"]) for t in ts if _ts(t["at"])) for fid, ts in by_fan.items()}
        first_buyers = sorted(fid for fid, at in first.items() if at and at >= m0)
        trials = sum(1 for fid in new_subs if str(members[fid].get("status") or "").lower() == "trialing")
    else:
        days = {d: r for d, r in (sf.get("days") or {}).items() if d >= m0.strftime("%Y-%m-%d")}
        new_subs, first_buyers = None, None
        trials = sum(int(r.get("trials") or 0) for r in days.values())
    month_counts = {"new_subscribers": len(new_subs) if new_subs is not None else
                    sum(int(r.get("new_members") or 0) for d, r in (sf.get("days") or {}).items() if d >= m0.strftime("%Y-%m-%d")),
                    "first_buyers": len(first_buyers) if first_buyers is not None else
                    sum(int(r.get("first_buyers") or 0) for d, r in (sf.get("days") or {}).items() if d >= m0.strftime("%Y-%m-%d")),
                    "trials": trials, "members_now": sum(1 for fid in members if fid not in test) if live else None,
                    "source": "Stacked (live read)" if live else f"Stacked fan counts, read {sf.get('built_ict') or '—'}",
                    "limits": "Stacked lists current members only: a fan who joined and left has no join day."}

    # whales (R-WHALE)
    fans_all = set(by_fan) | {fid for fid, f in snf.items() if not f.get("test_member") and float(f.get("net") or 0) > 0}
    whales = []
    for fid in fans_all:
        f, ts = snf.get(fid) or {}, by_fan.get(fid) or []
        net_total = round(sum(float(t.get("net") or 0) for t in ts), 2) if ts else float(f.get("net") or 0)
        m = members.get(fid) or {}
        spend = float(m["spend"]) if m.get("spend") is not None else None
        if not ((spend is not None and spend > WHALE_USD) or net_total > WHALE_USD):
            continue
        last = max((t["at"] for t in ts if t.get("at")), default=None)
        accts = acct_of(fid)
        whales.append({"fan": fid, "spend": _r(spend), "spend_known": spend is not None, "net": net_total, "purchases": len(ts) or f.get("tx"),
                       "first_purchase": min((t["at"] for t in ts if t.get("at")), default=f.get("first_tx")), "last_purchase": last,
                       "days_since": (now - _ts(last)).days if last else None,
                       "member": bool(m), "status": m.get("status") if m else "not a member now",
                       "types": sorted({t.get("type") for t in ts if t.get("type")}) or f.get("types") or [],
                       "accounts": [{"id": a, "label": labels.get(a, a), "share": round(float(s), 3), "channel": _channel(a)} for a, s in
                                    sorted(accts.items(), key=lambda kv: -kv[1])],
                       "channel": max(chan_split(fid).items(), key=lambda kv: kv[1])[0] if accts else "No link",
                       "why": f"spent ${spend:,.2f} on Stacked" if spend is not None and spend > WHALE_USD else
                              f"${net_total:,.2f} NET from this fan (spend is at least that)"})
    whales.sort(key=lambda w: -(w["spend"] or w["net"]))

    # Instagram buyers (R-IG-BUYER) and attribution
    buyers = [fid for fid in fans_all if (by_fan.get(fid) or float((snf.get(fid) or {}).get("net") or 0) > 0)]
    ig, near = [], []
    for fid in buyers:
        f = snf.get(fid) or {}
        share = sum(float(s or 0) for a, s in acct_of(fid).items() if _channel(a) == "Instagram")
        if share <= 0:
            continue
        accts = [{"id": a, "label": labels.get(a, a), "share": round(float(s), 3)} for a, s in acct_of(fid).items() if _channel(a) == "Instagram"]
        row = {"fan": fid, "ig_share": round(share, 3), "accounts": accts, "clusters": list((f.get("clusters") or {}).keys()),
               "joined": f.get("joined"), "first_purchase": f.get("first_tx"), "net": f.get("net"),
               "reels": f.get("reels") or [], "method": f.get("method"), "confidence": f.get("confidence")}
        (ig if share >= IG_SHARE else near).append(row)
    none = [fid for fid in buyers if (snf.get(fid) or {}).get("method") in (None, "none")]
    net_by = {fid: (sum(float(t.get("net") or 0) for t in by_fan.get(fid) or []) or float((snf.get(fid) or {}).get("net") or 0)) for fid in buyers}
    cov = sn.get("coverage") or {}
    nb = cov.get("no_buyer_id") or {}
    all_time = None
    if cov.get("net_total"):
        unt = round(float(cov["net_total"]) - float(cov.get("net_traced_account") or 0), 2)
        all_time = {"net": cov["net_total"], "untraced": unt, "untraced_pct": round(100 * unt / float(cov["net_total"]), 1),
                    "ig": round(sum(float(a.get("net") or 0) for a in sn.get("by_account") or [] if _channel(a.get("account_id")) == "Instagram"), 2)}
    attribution = {"buyers": len(buyers), "no_link": len(none), "no_link_share": round(100 * len(none) / len(buyers), 1) if buyers else None,
                   "no_link_net": round(sum(net_by[f] for f in none), 2), "net": round(sum(net_by.values()), 2),
                   "no_link_fans": [{"fan": fid, "net": round(net_by[fid], 2), "why": (snf.get(fid) or {}).get("why_no_signal")} for fid in none],
                   "no_buyer_id": {"net": nb.get("net"), "sales": nb.get("tx"), "first": nb.get("first"), "last": nb.get("last")},
                   "all_time": all_time, "ig_buyers_ever": len(ig),
                   "read": sn.get("built_ict"), "reel_rule": sn.get("reel_rule")}

    # renewals (R-RENEWAL): the first paying cohort turns 30 days old -> month-1 renewal share
    paying_members = [(fid, _ts(m.get("joinedAt"))) for fid, m in members.items()
                      if fid not in test and _ts(m.get("joinedAt")) and by_fan.get(fid)]
    if not paying_members:
        paying_members = [(fid, _ts(f.get("joined"))) for fid, f in snf.items()
                          if f.get("member") and not f.get("test_member") and _ts(f.get("joined")) and float(f.get("net") or 0) > 0]
    paying_members.sort(key=lambda x: x[1])
    renew = {"due": None, "days_left": None, "cohort": [], "share": None, "rule": "R-RENEWAL: once the first paying cohort is 30 days "
             "old, the Analyst reads month-1 renewal share and revenue per active fan per channel every Monday."}
    if paying_members:
        start = paying_members[0][1]
        due = start + timedelta(days=RENEWAL_DAYS)
        cohort = [fid for fid, j in paying_members if j < start + timedelta(days=RENEWAL_DAYS)]
        joined_window = sum(1 for fid, m in members.items() if fid not in test and _ts(m.get("joinedAt"))
                            and _ts(m.get("joinedAt")) < start + timedelta(days=RENEWAL_DAYS)) if live else None
        renew.update({"cohort_start": start.isoformat(), "due": due.isoformat(), "due_ict": due.astimezone(ICT).strftime("%a %d %b"),
                      "days_left": max(0, (due.astimezone(ICT).date() - li.date()).days), "cohort_size": len(cohort),
                      "members_in_window": joined_window})
    try:   # one definition everywhere: core/retention.stacked_build (Stacked ledger, due 35 d after the first membership payment)
        import retention as RT  # noqa: PLC0415
        rb = RT.stacked_build(now, data) if live else None
    except Exception:  # noqa: BLE001
        rb = None
    if rb and rb.get("status") != "not_connected":
        renew["read"] = {k: rb.get(k) for k in ("paying_members", "due", "renewed", "renewal_pct", "min_due", "next_due", "note", "rule")}
        renew["share"] = rb.get("renewal_pct")
        if rb.get("next_due"):
            renew["read"]["next_due_ict"] = _ts(rb["next_due"]).astimezone(ICT).strftime("%a %d %b")

    # revenue per active fan per channel (this ICT month)
    chans = defaultdict(lambda: {"net": 0.0, "fans": 0.0})
    for fid, ts in by_fan.items():
        mt = [t for t in ts if in_month(t.get("at"))]
        if not mt:
            continue
        net = sum(float(t.get("net") or 0) for t in mt)
        for ch, s in chan_split(fid).items():
            chans[ch]["net"] += net * s
            chans[ch]["fans"] += s
    nb_month = sum(float(t.get("net") or 0) for t in no_buyer if in_month(t.get("at")))
    order = ["Instagram", "Facebook", "Telegram", "Snapchat", "Other", "No link"]
    channels = [{"channel": ch, "net": round(chans[ch]["net"], 2), "active_fans": round(chans[ch]["fans"], 2),
                 "per_fan": round(chans[ch]["net"] / chans[ch]["fans"], 2) if chans[ch]["fans"] else None}
                for ch in order if ch in chans or ch in ("Instagram", "Facebook", "Telegram")] if live else None
    net = _net_month(now)
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "built_ict": _ict(now), "live": live,
            "live_note": None if live else "The live Stacked read did not answer; counts come from the hourly fan file, last purchases are missing.",
            "month_label": li.strftime("%B %Y"), "month": month_counts, "net": net,
            "paying_fans_month": sum(1 for ts in by_fan.values() if any(in_month(t.get("at")) for t in ts)) if live else None,
            "whales": whales, "whales_list": _whales_list_size(), "whale_line": WHALE_USD,
            "ig_buyers": ig, "ig_near": near, "attribution": attribution, "renewals": renew,
            "channels": channels, "no_buyer_month": round(nb_month, 2) if live else None,
            "ids": "Fan IDs are Stacked's user ids, hashed by the read helper (no names, emails or contact details)."}


# ---------------------------------------------------------------------------------------------------------------- API
def _warm(key: str, fn) -> None:
    """Start one background build when nothing is cached yet (the dashboard restarts often; the Stacked read is a network call)."""
    with _lock:
        if key in _cache or key in _building:
            return
        _building.add(key)

    def bg():
        try:
            v = fn()
            with _lock:
                _cache[key] = (time.time(), v)
        except Exception:  # noqa: BLE001  the next request tries again
            pass
        finally:
            with _lock:
                _building.discard(key)
    threading.Thread(target=bg, name=f"money-warm-{key}", daemon=True).start()


def spend() -> dict:
    v = _cached("spend", SPEND_TTL, build_spend)
    _warm("fans", build_fans)          # the CEO tile reads spend on every Conquer load: have Fans ready before anyone opens it
    return v


def fans() -> dict:
    with _lock:
        hit = "fans" in _cache
    if hit:
        return _cached("fans", FANS_TTL, build_fans)
    _warm("fans", build_fans)
    for _ in range(80):                # cold: wait up to 8 s for the background read, then let the page retry
        time.sleep(0.1)
        with _lock:
            if "fans" in _cache:
                return _cache["fans"][1]
    return {"building": True, "note": "Reading Stacked; the page retries in a few seconds."}


def api_get(path: str, q: dict | None = None) -> tuple[dict, int]:
    """GET /api/money/v1/spend | /api/money/v1/fans (behind the dashboard login; read-only)."""
    tail = path[len("/api/money/v1/"):].strip("/")
    try:
        if tail == "spend":
            return spend(), 200
        if tail == "fans":
            f = fans()
            return f, (202 if f.get("building") else 200)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"money view failed: {type(exc).__name__}: {str(exc)[:200]}"}, 500
    return {"error": "unknown money view", "views": ["spend", "fans"]}, 404


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "spend"
    print(json.dumps(build_fans() if arg == "fans" else build_spend(), indent=1, default=str)[:12000])
