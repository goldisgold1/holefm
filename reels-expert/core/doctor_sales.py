"""The doctor's Sales section (wrapup-1202 C-MN10, decision A45 under Vincent's Dec 2 delegation: "Sales section in the doctor (Stacked
numbers, owner-only)"; spec /root/ap1129/AUDIT_ENG/launch1202/releases/C-MN10.md).

OWNER ONLY. Vincent's numbers: written to state/doctor_sales.json (root, 0600), never into state/doctor.json (the doctor's shared
output) and never into any view Elle can open (LAUNCH_BRIEF: never show Elle money). state/read_access_policy.json lists the file
owner-only, so core/read_access reports it if it ever opens up.

Each row reads its one home and adds no fact of its own (missing = "not read", grey, never 0 and never green):
  net        NET this calendar month (state/stacked_month.json, the Goals banner number) against the live models' monthly goals
             (state/models.json goal_month_usd: Vincent Nov 26, "4 models that each do 5k per months"), pro-rata to the day
  traced     how this month's NET is traced (state/stacked_net.json coverage_month.by_basis): words only, not a gate (A46)
  health     the Stacked read itself (state/stacked_net_health.json ok / unread links, and its age): unread or older than 2 h = grey
  telegram   the Telegram seller's share of NET this month (stacked_net by_month): words only (part N)
  first_ppv / repeat / money_fit / ai_today   from the chat app's counts-only summary row, as core/chat_loop_view reads it for the
             Board card (R-FUNNEL marks 12% first PPV, 30% repeat; R-MONEY-FIT levels). Not read = grey.
Troubleshooting order (the doctor's): read health first (outside: Stacked analytics down), then traffic, then first PPV, repeat,
whales; upstream before downstream.
CLI (root): python -m core.doctor_sales show | write"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
OUT = STATE / "doctor_sales.json"
ICT = ZoneInfo("Asia/Bangkok")
FRESH_H = 2.0          # TARGET (spec): a Stacked read older than 2 h is "not read"
FIRST_MARK, REPEAT_MARK = 0.12, 0.30   # R-FUNNEL
ORDER = ["health", "net", "traced", "telegram", "first_ppv", "repeat", "money_fit", "ai_today"]
TROUBLESHOOT = ("Read health first (outside: Stacked analytics down), then traffic (new Stacked members), then first PPV, then repeat,"
                " then whales; upstream before downstream.")
OWNER_ONLY = "Vincent only: never in doctor.json, never in Elle's views"


def _load(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num(v):
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _age_h(at, now: datetime):
    try:
        d = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        return round((now - d).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return None


def _row(rid, label, value, state, line, source, **kw) -> dict:
    return {"id": rid, "label": label, "value": value, "state": state, "line": line, "source": source, **kw}


def load_sources(state: Path | None = None) -> dict:
    s = Path(state or STATE)
    return {n: _load(s / n) for n in ("stacked_month.json", "stacked_net.json", "stacked_net_health.json", "models.json",
                                       "pmf_money_gate.json")}


def build(src: dict, now: datetime | None = None, chat: dict | None = None) -> dict:
    """Pure. src = load_sources(); chat = core/chat_loop_view card body for Vincent ({"models": [...]}) or None (not read)."""
    now = now or datetime.now(timezone.utc)
    loc = now.astimezone(ICT)
    month = loc.strftime("%Y-%m")
    import calendar
    share = loc.day / calendar.monthrange(loc.year, loc.month)[1]
    rows = []
    # health first (the doctor's order: outside first)
    h = src.get("stacked_net_health.json")
    hage = _age_h((h or {}).get("at"), now) if isinstance(h, dict) else None
    if not isinstance(h, dict) or hage is None:
        rows.append(_row("health", "Stacked read", None, "grey", "not read: state/stacked_net_health.json missing", "stacked_net_health.json"))
    elif hage > FRESH_H:
        rows.append(_row("health", "Stacked read", None, "grey", f"not read for {hage:.0f} h (older than {FRESH_H:g} h)", "stacked_net_health.json"))
    elif not h.get("ok") or int(h.get("unread_links") or 0):
        rows.append(_row("health", "Stacked read", int(h.get("unread_links") or 0), "red",
                         f"{int(h.get('unread_links') or 0)} link(s) unread: NET below may be short", "stacked_net_health.json"))
    else:
        rows.append(_row("health", "Stacked read", 0, "ok", f"every link read ({hage:.1f} h ago)", "stacked_net_health.json"))
    # NET vs the live models' goals, pro-rata
    sm = src.get("stacked_month.json")
    m = ((sm or {}).get("months") or {}).get(month) if isinstance(sm, dict) else None
    net = _num((m or {}).get("net")) if isinstance(m, dict) else None
    mods = ((src.get("models.json") or {}).get("models") or {}) if isinstance(src.get("models.json"), dict) else {}
    live = {k: v for k, v in mods.items() if isinstance(v, dict) and v.get("status") == "live"}
    goals = [_num(v.get("goal_month_usd")) for v in live.values()]
    goal = sum(g for g in goals if g and g > 0) if any(g and g > 0 for g in goals) else None
    to_date = round(goal * share) if goal else None
    sage = _age_h((sm or {}).get("read_at"), now) if isinstance(sm, dict) else None
    if net is None:
        rows.append(_row("net", "NET this month", None, "grey", "not read: no Stacked month on record", "stacked_month.json"))
    elif goal is None:
        rows.append(_row("net", "NET this month", round(net, 2), "grey", "no monthly goal on record for a live model", "stacked_month.json + models.json"))
    else:
        st = "grey" if sage is None or sage > FRESH_H else ("ok" if net >= to_date else "red")
        rows.append(_row("net", "NET this month", round(net, 2), st,
                         f"${net:,.0f} of ${goal:,.0f} (${to_date:,.0f} on pace today)" + ("; read is old" if st == "grey" else ""),
                         "stacked_month.json + models.json goal_month_usd", goal=goal, pace=to_date))
    # how it is traced (words only)
    sn = src.get("stacked_net.json") if isinstance(src.get("stacked_net.json"), dict) else None
    bb = ((sn or {}).get("coverage_month") or {}).get("by_basis") if sn else None
    if isinstance(bb, dict):
        tot = sum(_num(v) or 0.0 for v in bb.values())
        words = {"exact": "exact", "paid_link": "paid link (Telegram seller)", "signup_guess": "signup guess",
                 "visitor_estimate": "estimate (visitor share), low", "not_traced": "not traced"}
        parts = [f"{words.get(k, k)} ${_num(v) or 0:,.0f}" for k, v in bb.items() if (_num(v) or 0) > 0]
        rows.append(_row("traced", "How NET is traced", round(tot, 2), "info", "; ".join(parts) or "nothing to trace yet this month",
                         "stacked_net.json coverage_month.by_basis"))
    else:
        rows.append(_row("traced", "How NET is traced", None, "grey", "not read", "stacked_net.json"))
    # Telegram seller share (words only)
    bm = ((sn or {}).get("by_month") or {}).get(month) if sn else None
    if isinstance(bm, dict) and bm:
        tg = _num((bm.get("by_account") or {}).get("telegram_seller")) or 0.0
        mn = _num(bm.get("net")) or 0.0
        rows.append(_row("telegram", "Telegram seller share", round(tg, 2), "info",
                         f"${tg:,.0f} of ${mn:,.0f}" + (f" ({100 * tg / mn:.0f}%)" if mn else ""), "stacked_net.json by_month"))
    else:
        rows.append(_row("telegram", "Telegram seller share", None, "grey", "no month block yet" if sn else "not read", "stacked_net.json by_month"))
    # chat app rows (Stacked fans only, counts)
    cm = [x for x in ((chat or {}).get("models") or []) if isinstance(x, dict) and x.get("model") in live] if chat else []
    if not cm:
        why = "not read: the chat app's summary row (core/chat_loop_view) was not read in this build" if chat is None else "no live model in the chat app's summary"
        for rid, label in (("first_ppv", "First PPV"), ("repeat", "Repeat buyers"), ("money_fit", "Money fit"), ("ai_today", "AI sold alone today")):
            rows.append(_row(rid, label, None, "grey", why, "core/chat_loop_view"))
    else:
        c = cm[0]
        fp = c.get("first_ppv") or {}
        rate = _num(fp.get("rate"))
        rows.append(_row("first_ppv", "First PPV", rate, "grey" if rate is None or fp.get("state") == "collecting" else ("ok" if rate >= FIRST_MARK else "red"),
                         f"{fp.get('n', '?')} of {fp.get('d', '?')} fans bought (mark {FIRST_MARK:.0%})", "core/chat_loop_view card"))
        rp = ((c.get("repeat") or {}).get("all") or {})
        rr = _num(rp.get("rate"))
        rows.append(_row("repeat", "Repeat buyers", rr, "grey" if rr is None or rp.get("state") == "collecting" else ("ok" if rr >= REPEAT_MARK else "red"),
                         f"{rp.get('n', '?')} of {rp.get('d', '?')} buyers again (mark {REPEAT_MARK:.0%})", "core/chat_loop_view card"))
        mf = c.get("money_fit") or {}
        lvl = mf.get("level")
        rows.append(_row("money_fit", "Money fit", lvl or mf.get("verdict"),
                         "ok" if mf.get("verdict") == "pass" else "red" if mf.get("verdict") == "fail" else "grey",
                         str(mf.get("text") or mf.get("verdict") or "not read")[:200], "core/chat_loop_view money_fit (R-MONEY-FIT)"))
        ai = c.get("ai_today") or {}
        rows.append(_row("ai_today", "AI sold alone today", _num(ai.get("usd")), "red" if ai.get("alarm") else ("ok" if ai else "grey"),
                         (f"${_num(ai.get('usd')) or 0:,.0f} in {ai.get('sales', 0)} sale(s)" if ai else "not in the summary row yet"),
                         "chat app summary aiToday"))
    rows.sort(key=lambda r: ORDER.index(r["id"]))
    first = next((r for r in rows if r["state"] in ("red", "grey")), None)
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "month": month, "owner_only": OWNER_ONLY, "rows": rows,
            "first_problem": first["id"] if first else None, "troubleshoot": TROUBLESHOOT,
            "money_fit_line": src.get("pmf_money_gate.json") if isinstance(src.get("pmf_money_gate.json"), dict) else None}


def live_chat():
    """Production only (the doctor, as root): the chat app card the Board reads (core/chat_loop_view.api_get, counts only)."""
    try:
        import chat_loop_view as CL
        body, code = CL.api_get("Vincent")
        return body if code == 200 else None
    except Exception:  # noqa: BLE001  not read = grey rows, never a stop
        return None


def write(now: datetime | None = None, out: Path = OUT, chat=None) -> dict:
    doc = build(load_sources(), now, chat if chat is not None else live_chat())
    out = Path(out)
    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, out)
    return doc


EVERY_MIN = 55   # TARGET: the doctor runs every 10 min; the Sales rows (Stacked reads hourly :12/:30) are rebuilt about hourly


def maybe_write(now: datetime | None = None, out: Path = OUT) -> dict | None:
    """For the doctor's run: rebuild when the file is missing or older than EVERY_MIN minutes. Never raises."""
    try:
        if Path(out).exists() and (datetime.now(timezone.utc).timestamp() - Path(out).stat().st_mtime) < EVERY_MIN * 60:
            return None
        return write(now, out)
    except Exception as exc:  # noqa: BLE001  the Sales rows never stop the doctor
        print("doctor sales not written:", type(exc).__name__, str(exc)[:160])
        return None


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "write":
        d = write()
        print(f"doctor sales: {len(d['rows'])} rows, first problem {d['first_problem']} (amounts only in {OUT}, owner-only)")
    else:
        print(json.dumps(build(load_sources(), chat=None), indent=1, ensure_ascii=False))
