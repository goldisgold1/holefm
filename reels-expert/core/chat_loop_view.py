"""chatloop-1122: the chat loop on hole.fm (Vincent Nov 22: "add relevant huds to today and birdseye so i can see the chatting
systems", then "even tho we look for PMF shouldnt pmf also have a first ppv buyer, repeat ppv buyer and fans count + revenue
threshold within time period? ... our current pmf are more like VIEWS MARKET FIT").

Read-only. The chat app (HoleAI) writes one counts-only summary row per model (meta `chat_loop_summary:<creatorId>`, never a
message); this reads it from the sqlite file with mode=ro, like system_tracker._chatbot, memoised 300 s.

- card():      the Board card, per model: path split, first PPV, repeat in three stats (all / human chatter / AI alone), whales,
               revenue, human score, what the loop did, review due. Elle: "Chat is Vincent's" (no numbers).
- money_fit(): PMF's money gate per position version. Fans are stamped by the week they arrived; every week since the position
               went live counts for it. Gate = fans who chatted >= N, first PPV >= 12% (R-FUNNEL), repeat >= 30%, revenue >= $X
               inside Y days. N, X and Y are Vincent's to set (state/pmf_money_gate.json); until then: "line not set".
- station():   Bird's-eye "Chat & sales" (Vincent only).
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("CHATLOOP_STATE_DIR") or ROOT / "state")
DB = os.environ.get("CHATLOOP_DB") or "/opt/holeai/data/workspace.sqlite"
GATE = STATE / "pmf_money_gate.json"
NA = "not on record"
MEMO_S = 300
FIRST_MARK, REPEAT_MARK = 0.12, 0.30
_MEMO: dict = {}
OPENS = {"n": 0}


def _stat(n: int, d: int, need: int) -> dict:
    if d < need:
        return {"n": n, "d": d, "need": need, "state": "collecting", "text": f"still collecting {d}/{need}"}
    r = round(n / d, 4)
    return {"n": n, "d": d, "need": need, "rate": r, "state": "read", "text": f"{n} of {d} ({round(r * 100, 1)}%)"}


def summaries(path: str | None = None, now=time.time) -> list:
    path = path or DB   # lights2-1202 C-LH20: read when called, so a sandbox that points DB elsewhere is obeyed (never /opt/holeai/data)
    hit = _MEMO.get(path)
    if hit and now() - hit[0] < MEMO_S:
        return hit[1]
    rows: list = []
    if os.path.exists(path):
        try:
            OPENS["n"] += 1
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
            try:
                for (data,) in db.execute("select data from records where kind='meta' and id like 'chat_loop_summary:%'"):
                    try:
                        rows.append(json.loads(data))
                    except ValueError:
                        pass
            finally:
                db.close()
        except sqlite3.Error:
            rows = []
    _MEMO[path] = (now(), rows)
    return rows


def _json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def creator_models() -> dict:
    """HoleAI creator id -> {model, name}, from core/model_pages.py's record (a model's page in the chat app)."""
    mp = _json(STATE / "model_pages.json", {})
    names = dict(mp.get("models_key") or [])
    reg = (_json(STATE / "models.json", {}).get("models") or {})
    return {str(p.get("holeai_id")): {"model": mid, "name": (reg.get(mid) or {}).get("name") or names.get(mid) or mid}
            for mid, p in (mp.get("pages") or {}).items() if isinstance(p, dict) and p.get("holeai_id")}


WINDOWS = (7, 14, 30)      # the per-fan windows the chat app counts (his first 7 / 14 / 30 days)
WHALE_USD = 200            # R-WHALE
WHALES_MIN = 2             # Vincent Nov 22: one whale is luck; multiple whales validate a position
LEVELS = ["no_fit", "one_whale", "buyer_fit", "whale_fit", "full_fit"]


def gate_line() -> dict:
    """Vincent Nov 22: "after it proves the positioning for views it needs to prove money as well: a sample size, how many fans buy
    in a period of time and how much per fan, and if there's a whale we need to think about that". His three numbers: fans (the
    sample), days (each fan's own window from his first message), dollars per fan. Not set = null."""
    g = _json(GATE, {})
    line = {"fans_min": g.get("fans_min"), "window_days": g.get("window_days"), "per_fan_usd": g.get("per_fan_usd"),
            "first_ppv": g.get("first_ppv", FIRST_MARK), "repeat": g.get("repeat", REPEAT_MARK), "whale_cap": g.get("whale_cap", WHALE_USD),
            "set_by": g.get("set_by")}
    line["set"] = (isinstance(line["fans_min"], (int, float)) and line["fans_min"] > 0 and line["window_days"] in WINDOWS
                   and isinstance(line["per_fan_usd"], (int, float)) and line["per_fan_usd"] > 0)
    return line


def _monday(day: str) -> str:
    d = datetime.fromisoformat(day[:10])
    return (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")


def money_fit(summary: dict | None, pos: dict | None, line: dict, now: datetime | None = None) -> dict:
    """The money side of PMF for the position live now (`pos`: {pos, live_at}). Judged on fans who arrived since it went live and
    whose own window (his first Y days) is over: the share who bought, money per fan with each fan capped at the whale line (one
    whale can't pass a position), repeat. Whales are shown apart (count, per 100 fans, their dollars) as a bonus signal."""
    now = now or datetime.now(timezone.utc)
    if not summary:
        return {"pos": (pos or {}).get("pos"), "verdict": NA, "text": "no chat app summary for this model yet"}
    if not pos or not pos.get("live_at"):
        return {"pos": None, "verdict": "no position live", "text": "money is read per position version once one is live"}
    since = "" if pos.get("first") else str(pos["live_at"])[:10]   # moneywin-1123: her first position owns all her fans
    win = int(line["window_days"]) if line.get("window_days") in WINDOWS else 30
    cap = float(line.get("whale_cap") or WHALE_USD)
    key = f"u{win}"
    cut = (now - timedelta(days=win)).strftime("%Y-%m-%d")
    arrived = [r for r in summary.get("fanRows") or [] if str(r.get("arrived")) >= since]
    matured = [r for r in arrived if str(r.get("arrived")) <= cut]
    usd = [float(r.get(key) or 0) for r in matured]
    buyers = [r for r in matured if float(r.get(key) or 0) > 0]
    whales = [u for u in usd if u > cap]
    need = int(line["fans_min"]) if line.get("set") else 50
    per_fan = round(sum(min(u, cap) for u in usd) / len(usd), 2) if usd else None
    out = {"pos": pos.get("pos"), "since": since or "her first position: all fans", "window_days": win, "fans": len(arrived), "matured": len(matured),
           "first_ppv": _stat(len(buyers), len(matured), need), "repeat": _stat(sum(1 for r in buyers if r.get("repeat14")), len(buyers), 30),
           "per_fan_usd": per_fan, "per_fan_raw_usd": round(sum(usd) / len(usd), 2) if usd else None, "revenue_usd": round(sum(usd), 2),
           "whales": {"n": len(whales), "per100": round(100 * len(whales) / len(matured), 1) if matured else None, "usd": round(sum(whales), 2)},
           "line": line}
    # Vincent Nov 22: "show the money and fans thingy": this position's fans and money so far, before any fan reaches his window
    so_usd = round(sum(float(r.get(key) or 0) for r in arrived), 2)
    out["so_far"] = {"fans": len(arrived), "bought": sum(1 for r in arrived if float(r.get(key) or 0) > 0), "usd": so_usd,
                     "per_fan_usd": round(so_usd / len(arrived), 2) if arrived else None, "whales": sum(1 for r in arrived if r.get("whale"))}
    pf = f"${per_fan:,.0f}/fan" if per_fan is not None else "no fan past his window yet"
    if not line.get("set"):
        out.update(verdict="line not set", text=f"{len(buyers)} of {len(matured)} fans bought in {win} d · {pf} · {len(whales)} whale(s); set fans / days / $ per fan")
        return out
    if len(matured) < need:
        out.update(verdict="collecting", text=f"{len(matured)}/{need} fans past their {win} days" + (f" · {pf} so far" if per_fan is not None else ""))
        return out
    # The hierarchy (Vincent Nov 22: "if it just 1 whale it fail, if it multiple whale thats a validation, we need a heirarchy"):
    #   no_fit < one_whale (luck, not proof) < buyer_fit (12%+ bought, $ per fan over the line with whales capped)
    #   < whale_fit (2+ whales: his money counted in full) < full_fit (both).
    fr, rr = out["first_ppv"].get("rate") or 0, out["repeat"].get("rate")
    buyer_ok = fr >= line["first_ppv"] and (per_fan or 0) >= float(line["per_fan_usd"]) and (rr is None or rr >= line["repeat"])
    whale_ok = len(whales) >= WHALES_MIN
    level = "full_fit" if buyer_ok and whale_ok else "buyer_fit" if buyer_ok else "whale_fit" if whale_ok else "one_whale" if whales else "no_fit"
    bought = f"{round(fr * 100)}% bought (line {round(line['first_ppv'] * 100)}%)"
    text = {"full_fit": f"{out['pos']} full fit: {bought}, {pf}, {len(whales)} whales (${sum(whales):,.0f})",
            "buyer_fit": f"{out['pos']} buyer fit: {bought}, {pf} (whales capped)",
            "whale_fit": f"{out['pos']} whale fit: {len(whales)} whales paid ${sum(whales):,.0f} in their first {win} days",
            "one_whale": f"{out['pos']} missed: 1 whale only (${sum(whales):,.0f}) is luck, not proof; {bought}, {pf}",
            "no_fit": f"{out['pos']} missed: {bought}, {pf} (line ${line['per_fan_usd']})"}[level]
    out.update(level=level, verdict="pass" if level in ("buyer_fit", "whale_fit", "full_fit") else "fail", text=text)
    return out


def _renewal() -> dict:
    b = (_json(STATE / "retention_snapshot.json", {}).get("build") or {})
    due, ren = b.get("due"), b.get("renewed")
    if not isinstance(due, (int, float)):
        return {"text": NA}
    return {"due": due, "renewed": ren, "text": f"{ren or 0} of {int(due)} due" + ("" if due >= 30 else " (rate at 30 due)"),
            **({"rate": round((ren or 0) / due, 4)} if due >= 30 else {})}


def _positions(flight: dict | None) -> dict:
    out = {p.get("model"): dict(p) for p in (flight or {}).get("positioning") or [] if isinstance(p, dict)}
    # moneywin-1123: a position the steering cockpit ADOPTED (her first one, no history) is marked first: it owns all her fans
    try:
        st = _json(STATE / "steer.json", {})
        reg = _json(STATE / "models.json", {})
        for mid, m in (reg.get("models") or {}).items():
            slot = st if m.get("offer_source") == "business_state" else ((st.get("models") or {}).get(mid) or {})
            live = slot.get("live") or {}
            name = m.get("name") or mid
            if name in out and live and (live.get("adopted") or not slot.get("history")) and out[name].get("pos") == live.get("pos"):
                out[name]["first"] = True
    except Exception:  # noqa: BLE001
        pass
    return out


def card(person: str | None, rows: list, renewal: dict | None = None, flight: dict | None = None, now: datetime | None = None) -> dict:
    if person == "Elle":
        return {"models": [], "viewer": "coo", "note": "Chat is Vincent's"}
    names, pos, line = creator_models(), _positions(flight), gate_line()
    models = []
    for s in rows:
        who = names.get(str(s.get("creatorId"))) or {"model": None, "name": NA + ": which model"}
        h, lp = s.get("human") or {}, s.get("loop") or {}
        models.append({"model": who["model"], "name": who["name"], "path": s.get("fans"), "first_ppv": s.get("firstPpv"),
                       "repeat": {"all": (s.get("repeat") or {}).get("all"), "human": (s.get("repeat") or {}).get("human"), "ai_alone": (s.get("repeat") or {}).get("aiAlone")},
                       "whales": (s.get("whales") or {}).get("n"), "revenue": s.get("revenue"), "cost": s.get("cost"),
                       "human": {"blind": h.get("blind"), "judge_trusted": bool((h.get("judge") or {}).get("calibrated")), "style": h.get("style"), "bot_asks": h.get("botAsksPer1000")},
                       "loop": {**{k: lp.get(k) for k in ("changesThisWeek", "trials", "lostThisWeek", "proposals", "lastCycleAt")}, "reviewDue": _due(lp)},
                       "lost": s.get("lost"), "readable": s.get("readable"), "renewal": renewal or {"text": NA},
                       "money_fit": money_fit(s, pos.get(who["name"]), line, now)})
    return {"models": models, "viewer": "ceo", "line": line, "review_url": "https://ai.holeacquisition.com/api/chat-loop/review"}


def _due(lp: dict) -> bool:
    """chatdue-1123: the weekly review is a task only when a proposal waits for Vincent's yes."""
    return bool((lp or {}).get("reviewDue")) and int((lp or {}).get("proposals") or 0) > 0


def station(rows: list) -> dict:
    """Bird's-eye 'Chat & sales': first PPV buyers of the fans who chatted, all models together."""
    if not rows:
        return {"n": "?", "unit": "", "sub": NA, "state": "na"}
    n = sum(int((r.get("firstPpv") or {}).get("n") or 0) for r in rows)
    d = sum(int((r.get("firstPpv") or {}).get("d") or 0) for r in rows)
    ai = sum(int((r.get("firstPpv") or {}).get("byAi") or 0) for r in rows)
    st = _stat(n, d, 50)
    state = "na" if st["state"] == "collecting" else ("ok" if st["rate"] >= FIRST_MARK else "red")
    due = any(_due(r.get("loop") or {}) for r in rows)
    return {"n": str(n), "unit": f"of {d}", "sub": f"first PPV · AI sold {ai}" + (" · review due" if due else ""), "state": state}


def api_get(person: str | None) -> tuple:
    if person not in ("Vincent", "Elle"):
        return {"ok": False, "error": "sign in as Vincent or Elle"}, 403
    flight = None
    if person == "Vincent":
        try:
            import tests_flight as TF
            flight, _ = TF.api_get("Vincent")
        except Exception:  # noqa: BLE001  the card still shows without positions
            flight = None
    body = card(person, summaries() if person == "Vincent" else [], _renewal(), flight)
    return {"ok": True, "person": person, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **body}, 200
